"""Pydantic v2 schemas for restaurants, menus, carts, and orders."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import DishSchema, OrderStatus, RestaurantSchema


class RestaurantWithETA(RestaurantSchema):
    distance_km: Optional[float] = None
    estimated_eta_minutes: int


class CartItemAddRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(gt=0, le=50)
    offer_id: Optional[int] = Field(default=None, gt=0)


class CartItemUpdateRequest(BaseModel):
    quantity: int = Field(gt=0, le=50)


class CartItemDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dish_id: str
    dish_name: str
    restaurant_id: str
    quantity: int
    unit_price: float
    original_unit_price: Optional[float] = None
    offer_id: Optional[int] = None
    image_url: Optional[str] = None
    line_total: float


class CartResponse(BaseModel):
    id: int
    user_id: int
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    items: List[CartItemDetail] = Field(default_factory=list)
    total_amount: float = 0.0


class OrderPreviewRequest(BaseModel):
    delivery_address: Optional[str] = Field(default=None, min_length=1, max_length=500)


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: List[CartItemDetail]
    total_amount: float
    estimated_eta_minutes: int


class OrderConfirmRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=128)


class OrderItemDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class OrderDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    restaurant_id: str
    restaurant_name: Optional[str] = None
    total_amount: float
    delivery_address: str
    status: OrderStatus
    created_at: datetime
    items: List[OrderItemDetail] = Field(default_factory=list)
