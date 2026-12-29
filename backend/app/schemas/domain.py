"""Pydantic v2 schemas for core domain models and input validation."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


DietType = Literal[
    "veg",
    "nonveg",
    "jain",
    "eggetarian",
    "everything",
]

VegType = Literal["veg", "egg", "nonveg"]

OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


class UserProfileSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    full_name: str = Field(min_length=1, max_length=120)
    address: Optional[str] = Field(default=None, max_length=500)
    city: Optional[str] = Field(default=None, max_length=100)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    default_budget: Optional[float] = Field(default=None, ge=0)


class RestaurantSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    cuisine: str = Field(min_length=1, max_length=100)
    description: str
    lat: float
    lng: float
    rating: float = Field(ge=0, le=5)
    open_hours: str = Field(min_length=1, max_length=32)
    is_open: bool
    price_band: int = Field(ge=1, le=4)
    image_url: Optional[str] = None


class DishSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str = Field(min_length=1, max_length=16)
    restaurant_id: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=200)
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: List[str] = Field(default_factory=list)
    price: float = Field(ge=0)
    prep_minutes: int = Field(ge=0)
    rating: float = Field(ge=0, le=5)
    image_url: Optional[str] = None


class CartItemSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cart_id: int
    dish_id: str
    quantity: int = Field(gt=0)
    unit_price: float = Field(ge=0)


class OrderSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    restaurant_id: str
    total_amount: float = Field(ge=0)
    delivery_address: str = Field(min_length=1, max_length=500)
    status: OrderStatus
    created_at: datetime


class OrderConfirmationSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    confirmation_id: str
    user_id: int
    cart_snapshot: Dict[str, Any]
    expires_at: datetime
    used_at: Optional[datetime] = None
    created_at: datetime