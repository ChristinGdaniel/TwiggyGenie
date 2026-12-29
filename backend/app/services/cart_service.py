"""Shopping cart service enforcing user isolation, DB pricing, and safety checks."""

from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.user import User
from app.schemas.commerce import CartItemDetail, CartResponse
from app.services.image_service import get_dish_image_url
from app.services.offer_service import calculate_offer_unit_price, validate_offer_for_dish
from app.services.safety_service import check_dish_safety


def _get_or_create_cart(db: Session, user_id: int) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None:
        cart = Cart(user_id=user_id)
        db.add(cart)
        db.flush()
    return cart


def build_cart_response(db: Session, cart: Cart) -> CartResponse:
    """Serialize a user's cart using authoritative database dish prices."""
    items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id.asc())
    ).all()

    details: List[CartItemDetail] = []
    restaurant_id: Optional[str] = None
    total = 0.0

    for item in items:
        dish = db.get(Dish, item.dish_id)
        if dish is None:
            continue
        restaurant_id = dish.restaurant_id
        original_price = round(float(dish.price), 2)
        unit_price = original_price
        if item.offer_id is not None:
            try:
                offer = validate_offer_for_dish(db, item.offer_id, dish)
                unit_price = calculate_offer_unit_price(original_price, offer, item.quantity)
            except HTTPException:
                # Expired/invalid offer falls back to standard price until removed or re-previewed
                unit_price = original_price
        line_total = round(unit_price * item.quantity, 2)
        total += line_total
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

    restaurant = db.get(Restaurant, restaurant_id) if restaurant_id else None

    return CartResponse(
        id=cart.id,
        user_id=cart.user_id,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant.name if restaurant else None,
        items=details,
        total_amount=round(total, 2),
    )


def get_cart(db: Session, user: User) -> CartResponse:
    """Return the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id)
    db.commit()
    return build_cart_response(db, cart)


def add_item_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
    offer_id: Optional[int] = None,
) -> CartResponse:
    """Add a dish to the user's cart after validating availability and safety."""
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dish '{dish_id}' not found.",
        )

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This restaurant is currently closed and cannot accept orders.",
        )

    is_safe, reason = check_dish_safety(dish, user.profile)
    if not is_safe:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    cart = _get_or_create_cart(db, user.id)
    existing_items = db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)).all()

    # Enforce single-restaurant cart
    for existing in existing_items:
        existing_dish = db.get(Dish, existing.dish_id)
        if existing_dish and existing_dish.restaurant_id != dish.restaurant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cart contains items from another restaurant. Clear your cart first.",
            )

    existing_item = next((i for i in existing_items if i.dish_id == dish.id), None)
    new_qty = (existing_item.quantity + quantity) if existing_item is not None else quantity
    active_offer_id = offer_id if offer_id is not None else (existing_item.offer_id if existing_item else None)
    original_price = round(float(dish.price), 2)
    unit_price = original_price

    if active_offer_id is not None:
        offer = validate_offer_for_dish(db, active_offer_id, dish)
        unit_price = calculate_offer_unit_price(original_price, offer, new_qty)

    if existing_item is not None:
        existing_item.quantity = new_qty
        existing_item.unit_price = unit_price
        existing_item.offer_id = active_offer_id
        existing_item.original_unit_price = original_price if active_offer_id else None
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=unit_price,
                offer_id=active_offer_id,
                original_unit_price=original_price if active_offer_id else None,
            )
        )

    cart.updated_at = utc_now()
    db.commit()
    return build_cart_response(db, cart)


def update_cart_item(db: Session, user: User, item_id: int, quantity: int) -> CartResponse:
    """Update quantity of a cart item owned by the authenticated user."""
    cart = _get_or_create_cart(db, user.id)
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart.id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cart item {item_id} not found.",
        )

    dish = db.get(Dish, item.dish_id)
    if dish is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found.")

    is_safe, reason = check_dish_safety(dish, user.profile)
    if not is_safe:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    item.quantity = quantity
    original_price = round(float(dish.price), 2)
    if item.offer_id is not None:
        try:
            offer = validate_offer_for_dish(db, item.offer_id, dish)
            item.unit_price = calculate_offer_unit_price(original_price, offer, quantity)
            item.original_unit_price = original_price
        except HTTPException:
            item.offer_id = None
            item.original_unit_price = None
            item.unit_price = original_price
    else:
        item.unit_price = original_price
    cart.updated_at = utc_now()
    db.commit()
    return build_cart_response(db, cart)


def remove_cart_item(db: Session, user: User, item_id: int) -> CartResponse:
    """Remove a single item from the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id)
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart.id)
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cart item {item_id} not found.",
        )

    db.delete(item)
    cart.updated_at = utc_now()
    db.commit()
    return build_cart_response(db, cart)


def clear_cart(db: Session, user: User) -> CartResponse:
    """Remove all items from the authenticated user's cart."""
    cart = _get_or_create_cart(db, user.id)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.updated_at = utc_now()
    db.commit()
    return build_cart_response(db, cart)
