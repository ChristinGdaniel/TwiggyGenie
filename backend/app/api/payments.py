"""Authenticated payment gateway endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.payment import (
    MockPaymentRequest,
    PaymentHistoryResponse,
    PaymentResponse,
)
from app.services.payment_service import (
    create_mock_payment,
    get_payment,
    get_payment_history,
)

router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.post("/mock", response_model=PaymentResponse)
def process_mock_payment(
    payload: MockPaymentRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    """Process a simulated payment without charging real money."""
    return create_mock_payment(db, current_user, payload)


@router.get("", response_model=PaymentHistoryResponse)
def read_payment_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentHistoryResponse:
    """Get payment history for the authenticated user."""
    return get_payment_history(db, current_user)


@router.get("/{payment_id}", response_model=PaymentResponse)
def read_payment(
    payment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    """Get one payment belonging to the authenticated user."""
    return get_payment(db, current_user, payment_id)