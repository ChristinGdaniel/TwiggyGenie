"""Restaurant discovery and menu filtering endpoints."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.commerce import RestaurantWithETA
from app.schemas.domain import DishSchema, VegType
from app.services.catalog_service import (
    get_restaurant_detail,
    get_restaurant_menu,
    list_restaurants,
)

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("", response_model=List[RestaurantWithETA])
def search_restaurants(
    city: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    price_band: Optional[int] = Query(default=None, ge=1, le=4),
    veg_only: Optional[bool] = Query(default=None),
    max_eta: Optional[int] = Query(default=None, gt=0),
    max_dish_price: Optional[float] = Query(default=None, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[RestaurantWithETA]:
    """List restaurants matching filters with Haversine-based delivery ETA."""
    return list_restaurants(
        db=db,
        profile=current_user.profile,
        city=city,
        cuisine=cuisine,
        min_rating=min_rating,
        price_band=price_band,
        veg_only=veg_only,
        max_eta=max_eta,
        max_dish_price=max_dish_price,
    )


@router.get("/{restaurant_id}", response_model=RestaurantWithETA)
def get_restaurant(
    restaurant_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantWithETA:
    """Get details for a specific restaurant."""
    return get_restaurant_detail(
        db=db,
        restaurant_id=restaurant_id,
        profile=current_user.profile,
    )


@router.get("/{restaurant_id}/menu", response_model=List[DishSchema])
def get_menu(
    restaurant_id: str,
    veg_type: Optional[VegType] = Query(default=None),
    jain_friendly: Optional[bool] = Query(default=None),
    spice_level: Optional[int] = Query(default=None, ge=0, le=5),
    max_spice_level: Optional[int] = Query(default=None, ge=0, le=5),
    max_price: Optional[float] = Query(default=None, ge=0),
    exclude_allergens: Optional[List[str]] = Query(default=None),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[DishSchema]:
    """Get filtered menu items for a restaurant."""
    dishes = get_restaurant_menu(
        db=db,
        restaurant_id=restaurant_id,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        spice_level=spice_level,
        max_spice_level=max_spice_level,
        max_price=max_price,
        exclude_allergens=exclude_allergens,
    )
    return [DishSchema.model_validate(d) for d in dishes]