"""Shopping cart endpoints scoped strictly to the authenticated user."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.commerce import CartItemAddRequest, CartItemUpdateRequest, CartResponse
from app.services.cart_service import (
    add_item_to_cart,
    clear_cart,
    get_cart,
    remove_cart_item,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartResponse)
def read_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Get the authenticated user's shopping cart."""
    return get_cart(db, current_user)


@router.post("/items", response_model=CartResponse)
def add_cart_item(
    payload: CartItemAddRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Add a dish to the authenticated user's shopping cart."""
    return add_item_to_cart(db, current_user, payload.dish_id, payload.quantity, payload.offer_id)


@router.put("/items/{item_id}", response_model=CartResponse)
def update_item(
    item_id: int,
    payload: CartItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Update quantity of a cart item."""
    return update_cart_item(db, current_user, item_id, payload.quantity)


@router.delete("/items/{item_id}", response_model=CartResponse)
def delete_item(
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Delete a single item from the cart."""
    return remove_cart_item(db, current_user, item_id)


@router.delete("", response_model=CartResponse)
def empty_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Clear all items from the cart."""
    return clear_cart(db, current_user)
