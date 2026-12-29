
"""Catalog search and filtering services for restaurants and menus."""

from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import Dish, Restaurant
from app.models.user import UserProfile
from app.schemas.commerce import RestaurantWithETA
from app.services.eta_service import calculate_delivery_eta
from app.services.image_service import get_dish_image_url, get_restaurant_image_url


def list_restaurants(
    db: Session,
    profile: Optional[UserProfile],
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    min_rating: Optional[float] = None,
    price_band: Optional[int] = None,
    veg_only: Optional[bool] = None,
    max_eta: Optional[int] = None,
    max_dish_price: Optional[float] = None,
) -> List[RestaurantWithETA]:
    """Filter restaurants and attach Haversine distance + estimated delivery ETA."""
    stmt = select(Restaurant)

    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())

    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())

    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)

    if price_band is not None:
        stmt = stmt.where(Restaurant.price_band == price_band)

    if veg_only:
        veg_restaurants = (
            select(Dish.restaurant_id)
            .where(Dish.veg_type == "veg")
            .distinct()
        )
        stmt = stmt.where(Restaurant.id.in_(veg_restaurants))

    # Filter restaurants that have at least one dish within the requested budget.
    if max_dish_price is not None:
        qualifying_dishes = select(Dish.restaurant_id).where(
            Dish.price <= max_dish_price
        )

        if veg_only:
            qualifying_dishes = qualifying_dishes.where(
                Dish.veg_type == "veg"
            )

        stmt = stmt.where(Restaurant.id.in_(qualifying_dishes))

    restaurants = db.scalars(
        stmt.order_by(Restaurant.is_open.desc(), Restaurant.rating.desc(), Restaurant.id.asc())
    ).all()

    if not restaurants:
        return []

    # Precompute fastest dish prep time per restaurant in one query.
    prep_rows = db.execute(
        select(
            Dish.restaurant_id,
            func.min(Dish.prep_minutes),
        ).group_by(Dish.restaurant_id)
    ).all()

    min_prep_by_restaurant = {
        r_id: int(prep) for r_id, prep in prep_rows
    }

    user_lat = profile.latitude if profile else None
    user_lng = profile.longitude if profile else None

    results: List[RestaurantWithETA] = []

    for restaurant in restaurants:
        min_prep = min_prep_by_restaurant.get(restaurant.id, 15)

        distance_km, eta_minutes = calculate_delivery_eta(
            prep_minutes=min_prep,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            user_lat=user_lat,
            user_lng=user_lng,
        )

        if max_eta is not None and eta_minutes > max_eta:
            continue

        results.append(
            RestaurantWithETA(
                id=restaurant.id,
                name=restaurant.name,
                city=restaurant.city,
                cuisine=restaurant.cuisine,
                description=restaurant.description,
                lat=restaurant.lat,
                lng=restaurant.lng,
                rating=restaurant.rating,
                open_hours=restaurant.open_hours,
                is_open=restaurant.is_open,
                price_band=restaurant.price_band,
                image_url=restaurant.image_url or get_restaurant_image_url(restaurant.cuisine),
                distance_km=distance_km,
                estimated_eta_minutes=eta_minutes,
            )
        )

    return results


def get_restaurant_detail(
    db: Session,
    restaurant_id: str,
    profile: Optional[UserProfile],
) -> RestaurantWithETA:
    """Fetch a single restaurant with ETA details."""
    restaurant = db.get(Restaurant, restaurant_id)

    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )

    min_prep = (
        db.scalar(
            select(func.min(Dish.prep_minutes)).where(
                Dish.restaurant_id == restaurant_id
            )
        )
        or 15
    )

    distance_km, eta_minutes = calculate_delivery_eta(
        prep_minutes=int(min_prep),
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=profile.latitude if profile else None,
        user_lng=profile.longitude if profile else None,
    )

    return RestaurantWithETA(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=restaurant.description,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        image_url=restaurant.image_url or get_restaurant_image_url(restaurant.cuisine),
        distance_km=distance_km,
        estimated_eta_minutes=eta_minutes,
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    veg_type: Optional[str] = None,
    jain_friendly: Optional[bool] = None,
    spice_level: Optional[int] = None,
    max_spice_level: Optional[int] = None,
    max_price: Optional[float] = None,
    exclude_allergens: Optional[List[str]] = None,
) -> List[Dish]:
    """Retrieve and filter dishes for a restaurant."""

    if db.get(Restaurant, restaurant_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)

    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)

    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))

    if spice_level is not None:
        stmt = stmt.where(Dish.spice_level == spice_level)

    if max_spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice_level)

    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)

    dishes = list(db.scalars(stmt.order_by(Dish.id.asc())).all())
    for dish in dishes:
        if not dish.image_url:
            dish.image_url = get_dish_image_url(dish.name)

    if exclude_allergens:
        blocked = {
            item.strip().lower()
            for raw in exclude_allergens
            for item in raw.split(",")
            if item.strip()
        }

        dishes = [
            dish
            for dish in dishes
            if not (
                blocked
                & {a.strip().lower() for a in (dish.allergens or [])}
            )
        ]

    return list(dishes)
