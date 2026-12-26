"""Order preview, confirmation, tracking, and cancellation endpoints."""

from typing import List

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.commerce import (
    OrderConfirmRequest,
    OrderDetailResponse,
    OrderPreviewRequest,
    OrderPreviewResponse,
)
from app.services.order_service import (
    cancel_order,
    confirm_order,
    get_order,
    list_orders,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewResponse)
def create_order_preview(
    payload: OrderPreviewRequest = OrderPreviewRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    """Validate cart and issue a short-lived confirmation ID."""
    return preview_order(db, current_user, payload.delivery_address)


@router.post(
    "/confirm",
    response_model=OrderDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def place_confirmed_order(
    payload: OrderConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    """Place an order only after validating a single-use confirmation ID."""
    return confirm_order(db, current_user, payload.confirmation_id)


@router.get("", response_model=List[OrderDetailResponse])
def read_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[OrderDetailResponse]:
    """List orders for the authenticated user."""
    return list_orders(db, current_user)


@router.get("/{order_id}", response_model=OrderDetailResponse)
def read_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    """Retrieve a specific order belonging to the authenticated user."""
    return get_order(db, current_user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderDetailResponse)
def cancel_user_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    """Cancel an order belonging to the authenticated user."""
    return cancel_order(db, current_user, order_id)
