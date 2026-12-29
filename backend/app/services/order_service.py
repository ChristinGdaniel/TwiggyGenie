"""Order preview, confirmation-gated placement, tracking, and cancellation."""

import secrets
from datetime import timedelta
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.payment import Payment
from app.models.user import User
from app.schemas.commerce import (
    CartItemDetail,
    OrderDetailResponse,
    OrderItemDetail,
    OrderPreviewResponse,
)
from app.services.eta_service import calculate_delivery_eta
from app.services.image_service import get_dish_image_url
from app.services.offer_service import calculate_offer_unit_price, validate_offer_for_dish
from app.services.order_simulator import start_order_simulation
from app.services.safety_service import check_dish_safety

CONFIRMATION_TTL_MINUTES = 10


def _validate_cart_for_order(
    db: Session,
    user: User,
    override_address: Optional[str] = None,
) -> tuple[Cart, Restaurant, List[CartItemDetail], float, str, int]:
    """Validate cart, restaurant availability, safety rules, and DB prices."""
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cart is empty.")

    cart_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id.asc())
    ).all()
    if not cart_items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cart is empty.")

    address = (override_address or (user.profile.address if user.profile else None) or "").strip()
    if not address:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Delivery address is required before ordering.",
        )

    restaurant: Optional[Restaurant] = None
    details: List[CartItemDetail] = []
    total_amount = 0.0
    max_prep_minutes = 0

    for item in cart_items:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Dish '{item.dish_id}' is no longer available.",
            )

        is_safe, reason = check_dish_safety(dish, user.profile)
        if not is_safe:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

        if restaurant is None:
            restaurant = db.get(Restaurant, dish.restaurant_id)
        elif dish.restaurant_id != restaurant.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="All items in an order must belong to the same restaurant.",
            )

        original_price = round(float(dish.price), 2)
        unit_price = original_price
        if item.offer_id is not None:
            offer = validate_offer_for_dish(db, item.offer_id, dish)
            unit_price = calculate_offer_unit_price(original_price, offer, item.quantity)

        line_total = round(unit_price * item.quantity, 2)
        total_amount += line_total
        max_prep_minutes = max(max_prep_minutes, int(dish.prep_minutes))
        details.append(
            CartItemDetail(
                id=item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=dish.restaurant_id,
                quantity=item.quantity,
                unit_price=unit_price,
                original_unit_price=original_price if item.offer_id else None,
                offer_id=item.offer_id,
                image_url=dish.image_url or get_dish_image_url(dish.name),
                line_total=line_total,
            )
        )

    if restaurant is None or not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Restaurant is currently closed and cannot accept orders.",
        )

    _, eta_minutes = calculate_delivery_eta(
        prep_minutes=max_prep_minutes,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user.profile.latitude if user.profile else None,
        user_lng=user.profile.longitude if user.profile else None,
    )

    return cart, restaurant, details, round(total_amount, 2), address, eta_minutes


def preview_order(
    db: Session,
    user: User,
    delivery_address: Optional[str] = None,
) -> OrderPreviewResponse:
    """Create a short-lived, user-bound confirmation token for the current cart."""
    _cart, restaurant, items, total_amount, address, eta_minutes = _validate_cart_for_order(
        db, user, delivery_address
    )

    confirmation_id = secrets.token_urlsafe(32)
    expires_at = utc_now() + timedelta(minutes=CONFIRMATION_TTL_MINUTES)
    snapshot = {
        "restaurant_id": restaurant.id,
        "delivery_address": address,
        "total_amount": total_amount,
        "items": [
            {"dish_id": item.dish_id, "quantity": item.quantity, "unit_price": item.unit_price}
            for item in items
        ],
    }

    db.add(
        OrderConfirmation(
            confirmation_id=confirmation_id,
            user_id=user.id,
            cart_snapshot=snapshot,
            expires_at=expires_at,
        )
    )
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=address,
        items=items,
        total_amount=total_amount,
        estimated_eta_minutes=eta_minutes,
    )


def _serialize_order(db: Session, order: Order) -> OrderDetailResponse:
    order_items = db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id.asc())
    ).all()
    details: List[OrderItemDetail] = []
    for item in order_items:
        dish = db.get(Dish, item.dish_id)
        details.append(
            OrderItemDetail(
                id=item.id,
                dish_id=item.dish_id,
                dish_name=dish.name if dish else item.dish_id,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=round(item.unit_price * item.quantity, 2),
            )
        )
    restaurant = db.get(Restaurant, order.restaurant_id)
    return OrderDetailResponse(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        total_amount=order.total_amount,
        delivery_address=order.delivery_address,
        status=order.status,
        created_at=order.created_at,
        items=details,
    )


def confirm_order(db: Session, user: User, confirmation_id: str) -> OrderDetailResponse:
    """Validate confirmation token, revalidate cart/safety/restaurant, and place order."""
    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.confirmation_id == confirmation_id,
            OrderConfirmation.user_id == user.id,
        )
    )
    if confirmation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid confirmation ID.",
        )

    if confirmation.used_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Confirmation ID has already been used.",
        )

    if confirmation.expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmation ID has expired. Please preview your order again.",
        )

    snapshot = confirmation.cart_snapshot
    cart, restaurant, items, total_amount, address, _eta = _validate_cart_for_order(
        db, user, override_address=snapshot.get("delivery_address")
    )

    current_signature = [(item.dish_id, item.quantity) for item in items]
    snapshot_signature = [(i["dish_id"], i["quantity"]) for i in snapshot.get("items", [])]
    if restaurant.id != snapshot.get("restaurant_id") or current_signature != snapshot_signature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cart contents changed after preview. Please preview your order again.",
        )

    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        total_amount=total_amount,
        delivery_address=address,
        status="PLACED",
    )
    db.add(order)
    db.flush()

    for item in items:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                quantity=item.quantity,
                unit_price=item.unit_price,
                offer_id=item.offer_id,
                original_unit_price=item.original_unit_price,
            )
        )

    payments = db.scalars(select(Payment).where(Payment.confirmation_id == confirmation_id, Payment.user_id == user.id, Payment.order_id.is_(None))).all()
    for payment in payments:
        payment.order_id = order.id

    confirmation.used_at = utc_now()
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    db.commit()
    db.refresh(order)

    start_order_simulation(order.id, db.get_bind())
    return _serialize_order(db, order)


def list_orders(db: Session, user: User) -> List[OrderDetailResponse]:
    """List all orders belonging to the authenticated user."""
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc(), Order.id.desc())
    ).all()
    return [_serialize_order(db, order) for order in orders]


def get_order(db: Session, user: User, order_id: int) -> OrderDetailResponse:
    """Retrieve a single order owned by the authenticated user."""
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
        )
    return _serialize_order(db, order)


def cancel_order(db: Session, user: User, order_id: int) -> OrderDetailResponse:
    """Cancel an active order owned by the authenticated user."""
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
        )

    if order.status == "DELIVERED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Delivered orders cannot be cancelled.",
        )
    if order.status == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order is already cancelled.",
        )

    order.status = "CANCELLED"
    db.commit()
    db.refresh(order)
    return _serialize_order(db, order)
