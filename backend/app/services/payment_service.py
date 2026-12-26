"""Simulated payment gateway service for TwiggyGenie."""

import secrets
from typing import List

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models.order import OrderConfirmation
from app.models.payment import Payment
from app.models.user import User
from app.schemas.payment import (
    MockPaymentRequest,
    PaymentHistoryResponse,
    PaymentResponse,
)
from app.services.order_service import _validate_cart_for_order


def _serialize_payment(payment: Payment) -> PaymentResponse:
    """Convert a database payment into an API response."""

    method = payment.razorpay_order_id.split("_")[1].upper()

    return PaymentResponse(
        id=payment.id,
        confirmation_id=payment.confirmation_id,
        transaction_reference=payment.razorpay_payment_id,
        amount=round(payment.amount_paise / 100, 2),
        currency=payment.currency,
        method=method,
        status=payment.status,
        order_id=payment.order_id,
        created_at=payment.created_at,
        paid_at=payment.paid_at,
    )


def create_mock_payment(
    db: Session,
    user: User,
    payload: MockPaymentRequest,
) -> PaymentResponse:
    """Validate an order preview and create a simulated payment."""

    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.confirmation_id == payload.confirmation_id,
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
            detail="This order confirmation has already been used.",
        )

    if confirmation.expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmation expired. Please preview your order again.",
        )

    snapshot = confirmation.cart_snapshot

    _, restaurant, items, total_amount, _, _ = _validate_cart_for_order(
        db,
        user,
        override_address=snapshot.get("delivery_address"),
    )

    current_signature = [
        (item.dish_id, item.quantity) for item in items
    ]
    snapshot_signature = [
        (item["dish_id"], item["quantity"])
        for item in snapshot.get("items", [])
    ]

    if (
        restaurant.id != snapshot.get("restaurant_id")
        or current_signature != snapshot_signature
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cart contents changed. Please preview your order again.",
        )

    amount_paise = int(round(total_amount * 100))
    snapshot_amount = int(
        round(float(snapshot.get("total_amount", 0)) * 100)
    )

    if amount_paise <= 0 or amount_paise != snapshot_amount:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order amount changed. Please preview your order again.",
        )

    existing_payments = db.scalars(
        select(Payment).where(
            Payment.confirmation_id == confirmation.confirmation_id,
            Payment.user_id == user.id,
        )
    ).all()

    if any(payment.status == "PAID" for payment in existing_payments):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This order already has a successful payment.",
        )

    if any(
        payment.status == "CREATED"
        and payment.razorpay_order_id.startswith("mock_cod_")
        for payment in existing_payments
    ) and payload.method == "COD":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A COD payment is already registered for this order.",
        )

    transaction_id = secrets.token_hex(12)

    payment_status = (
        "CREATED"
        if payload.method == "COD"
        else (
            "PAID"
            if payload.simulate_outcome == "SUCCESS"
            else "FAILED"
        )
    )

    payment = Payment(
        user_id=user.id,
        confirmation_id=confirmation.confirmation_id,
        razorpay_order_id=f"mock_{payload.method.lower()}_{transaction_id}",
        razorpay_payment_id=(
            f"mock_pay_{transaction_id}"
            if payment_status == "PAID"
            else None
        ),
        amount_paise=amount_paise,
        currency="INR",
        status=payment_status,
        paid_at=utc_now() if payment_status == "PAID" else None,
    )

    db.add(payment)
    db.commit()
    db.refresh(payment)

    return _serialize_payment(payment)


def get_payment_history(
    db: Session,
    user: User,
) -> PaymentHistoryResponse:
    """Return payment history belonging only to the authenticated user."""

    payments: List[Payment] = db.scalars(
        select(Payment)
        .where(Payment.user_id == user.id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
    ).all()

    return PaymentHistoryResponse(
        payments=[_serialize_payment(payment) for payment in payments],
        total=len(payments),
    )


def get_payment(
    db: Session,
    user: User,
    payment_id: int,
) -> PaymentResponse:
    """Retrieve one payment belonging to the authenticated user."""

    payment = db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.user_id == user.id,
        )
    )

    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found.",
        )

    return _serialize_payment(payment)