"""Special offers, discount calculation, validation, and dashboard recommendations."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.catalog import Dish, Restaurant
from app.models.offer import Offer
from app.models.user import UserProfile
from app.schemas.domain import DishSchema
from app.services.image_service import get_dish_image_url
from app.services.safety_service import check_dish_safety
from app.services.weather_service import WeatherInfo, get_weather_for_profile


class OfferDetail(BaseModel):
    id: int
    restaurant_id: str
    restaurant_name: str
    city: str
    dish_id: str
    dish_name: str
    veg_type: str
    image_url: str
    title: str
    description: str
    offer_type: str
    discount_percent: float
    original_price: float
    discounted_price: float
    expires_at: datetime


class DashboardRecommendations(BaseModel):
    weather: WeatherInfo
    recommended_for_you: List[DishSchema]
    popular_food: List[DishSchema]


def calculate_offer_unit_price(original_price: float, offer: Offer, quantity: int = 1) -> float:
    """Compute authoritative discounted unit price for an offer."""
    if offer.offer_type == "BOGO":
        if quantity >= 2:
            paid_units = (quantity // 2) + (quantity % 2)
            return round((paid_units * original_price) / quantity, 2)
        return round(original_price, 2)

    factor = max(0.0, 1.0 - (float(offer.discount_percent) / 100.0))
    return round(original_price * factor, 2)


def validate_offer_for_dish(db: Session, offer_id: int, dish: Dish) -> Offer:
    """Validate that an offer exists, is active, is unexpired, and matches the dish."""
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Offer {offer_id} not found.",
        )
    if not offer.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Offer '{offer.title}' is no longer active.",
        )
    if offer.expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Offer '{offer.title}' has expired.",
        )
    if offer.dish_id != dish.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Offer '{offer.title}' does not apply to dish '{dish.name}'.",
        )
    return offer


def seed_sample_offers(db: Session) -> int:
    """Idempotently seed realistic sample offers using existing open restaurants & dishes."""
    existing = db.scalar(select(func.count()).select_from(Offer)) or 0
    if existing > 0:
        return 0

    # Pick open restaurants across cities so every city has real offers
    open_restaurants = db.scalars(
        select(Restaurant).where(Restaurant.is_open.is_(True)).order_by(Restaurant.id.asc())
    ).all()
    if not open_restaurants:
        return 0

    offer_templates = [
        ("PERCENT_20", 20.0, "20% OFF Chef's Special", "Flat 20% off today on this bestseller."),
        ("PERCENT_30", 30.0, "30% OFF Super Saver", "Limited-time 30% discount on freshly prepared dish."),
        ("BOGO", 50.0, "Buy 1 Get 1 Free", "Order 2 servings and pay for just 1!"),
        ("PERCENT_10", 10.0, "10% OFF Welcome Deal", "Enjoy 10% off your meal from this kitchen."),
        ("COMBO", 25.0, "Special Combo Offer", "25% off value combo prepared fresh to order."),
        ("LIMITED_TIME", 15.0, "Flash Hour 15% OFF", "Grab 15% off before this flash deal expires."),
        ("EXCLUSIVE", 20.0, "Restaurant Exclusive 20% OFF", "Exclusive partner discount only on TwiggyGenie."),
    ]

    now = utc_now()
    inserted = 0
    # Seed up to 18 active offers across cities + 1 expired offer for validation
    for idx, restaurant in enumerate(open_restaurants[:18]):
        dish = db.scalar(
            select(Dish)
            .where(Dish.restaurant_id == restaurant.id, Dish.veg_type == "veg")
            .order_by(Dish.rating.desc(), Dish.id.asc())
        ) or db.scalar(
            select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id.asc())
        )
        if dish is None:
            continue
        offer_type, pct, title, desc = offer_templates[idx % len(offer_templates)]
        db.add(
            Offer(
                restaurant_id=restaurant.id,
                dish_id=dish.id,
                title=title,
                description=desc,
                offer_type=offer_type,
                discount_percent=pct,
                expires_at=now + timedelta(days=7),
                is_active=True,
            )
        )
        inserted += 1

    # Add 1 clearly expired offer for automated/manual expiry validation
    first_rest = open_restaurants[0]
    first_dish = db.scalar(select(Dish).where(Dish.restaurant_id == first_rest.id))
    if first_dish is not None:
        db.add(
            Offer(
                restaurant_id=first_rest.id,
                dish_id=first_dish.id,
                title="Expired Weekend Deal",
                description="This promotional offer has already ended.",
                offer_type="LIMITED_TIME",
                discount_percent=25.0,
                expires_at=now - timedelta(days=1),
                is_active=True,
            )
        )
        inserted += 1

    db.commit()
    return inserted


def list_active_offers(
    db: Session,
    profile: Optional[UserProfile] = None,
    city: Optional[str] = None,
    limit: int = 12,
) -> List[OfferDetail]:
    """Return active, unexpired, safe offers filtered by city and user preferences."""
    seed_sample_offers(db)
    now = utc_now()

    stmt = (
        select(Offer, Restaurant, Dish)
        .join(Restaurant, Offer.restaurant_id == Restaurant.id)
        .join(Dish, Offer.dish_id == Dish.id)
        .where(
            Offer.is_active.is_(True),
            Offer.expires_at > now,
            Restaurant.is_open.is_(True),
        )
        .order_by(Offer.discount_percent.desc(), Offer.id.asc())
    )
    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())

    rows = db.execute(stmt).all()
    results: List[OfferDetail] = []
    for offer, restaurant, dish in rows:
        is_safe, _ = check_dish_safety(dish, profile)
        if not is_safe:
            continue
        original_price = round(float(dish.price), 2)
        preview_qty = 2 if offer.offer_type == "BOGO" else 1
        discounted_price = calculate_offer_unit_price(original_price, offer, quantity=preview_qty)
        results.append(
            OfferDetail(
                id=offer.id,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                city=restaurant.city,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                image_url=dish.image_url or get_dish_image_url(dish.name),
                title=offer.title,
                description=offer.description,
                offer_type=offer.offer_type,
                discount_percent=offer.discount_percent,
                original_price=original_price,
                discounted_price=discounted_price,
                expires_at=offer.expires_at,
            )
        )
        if len(results) >= limit:
            break

    return results


def get_dashboard_recommendations(
    db: Session,
    profile: Optional[UserProfile],
) -> DashboardRecommendations:
    """Return weather + personalized & popular safe dishes for the dashboard."""
    weather = get_weather_for_profile(profile)
    city = profile.city if profile and profile.city else None
    budget = profile.default_budget if profile and profile.default_budget else None

    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.is_open.is_(True))
        .order_by(Dish.rating.desc(), Dish.id.asc())
    )
    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())

    rows = db.execute(stmt.limit(150)).all()
    safe_dishes: List[Dish] = []
    for dish, _rest in rows:
        is_safe, _ = check_dish_safety(dish, profile)
        if not is_safe:
            continue
        if not dish.image_url:
            dish.image_url = get_dish_image_url(dish.name)
        safe_dishes.append(dish)

    # Personalize by budget + weather keywords
    weather_keywords = [kw.lower() for kw in weather.suggested_foods]
    personalized: List[Dish] = []
    for dish in safe_dishes:
        if budget is not None and dish.price > budget:
            continue
        name_lower = dish.name.lower()
        if any(any(part in name_lower for part in kw.split()) for kw in weather_keywords):
            personalized.append(dish)

    if len(personalized) < 6:
        seen_ids = {d.id for d in personalized}
        for dish in safe_dishes:
            if budget is not None and dish.price > budget:
                continue
            if dish.id not in seen_ids:
                personalized.append(dish)
                seen_ids.add(dish.id)
            if len(personalized) >= 6:
                break

    popular = safe_dishes[:8]
    return DashboardRecommendations(
        weather=weather,
        recommended_for_you=[DishSchema.model_validate(d) for d in personalized[:6]],
        popular_food=[DishSchema.model_validate(d) for d in popular],
    )
