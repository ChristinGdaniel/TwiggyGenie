"""Payment model for Razorpay transactions."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, UTCDateTime, utc_now


class Payment(Base):
    """Stores payment transactions linked to customer orders."""

    __tablename__ = "payments"

    __table_args__ = (
        CheckConstraint(
            "amount_paise > 0",
            name="positive_payment_amount",
        ),
        CheckConstraint(
            "status IN ('CREATED', 'PAID', 'FAILED')",
            name="valid_payment_status",
        ),
        UniqueConstraint(
            "razorpay_order_id",
            name="unique_razorpay_order_id",
        ),
        UniqueConstraint(
            "razorpay_payment_id",
            name="unique_razorpay_payment_id",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    confirmation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(
            "order_confirmations.confirmation_id",
            ondelete="RESTRICT",
        ),
        index=True,
        nullable=False,
    )

    razorpay_order_id: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )

    razorpay_payment_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        unique=True,
        nullable=True,
    )

    amount_paise: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(8),
        default="INR",
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(16),
        default="CREATED",
        nullable=False,
    )

    order_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("orders.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        default=utc_now,
        nullable=False,
    )

    paid_at: Mapped[Optional[datetime]] = mapped_column(
        UTCDateTime,
        nullable=True,
    )
