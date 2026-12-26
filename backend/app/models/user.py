"""User and UserProfile ORM models with user-level data isolation."""

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import CheckConstraint, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.cart import Cart
    from app.models.order import Order, OrderConfirmation

JSONList = JSON().with_variant(JSONB(), "postgresql")


class User(Base):
    """Registered platform user."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )

    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        default=utc_now,
        nullable=False,
    )

    profile: Mapped[Optional["UserProfile"]] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    cart: Mapped[Optional["Cart"]] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    orders: Mapped[List["Order"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )

    confirmations: Mapped[List["OrderConfirmation"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserProfile(Base):
    """User delivery, dietary, and allergen preferences."""

    __tablename__ = "user_profiles"

    __table_args__ = (
        CheckConstraint(
            "diet IN ('veg', 'nonveg', 'jain', 'eggetarian', 'everything')",
            name="valid_diet",
        ),
        CheckConstraint(
            "default_budget IS NULL OR default_budget >= 0",
            name="non_negative_default_budget",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    full_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    address: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
    )

    city: Mapped[Optional[str]] = mapped_column(
        String(100),
        index=True,
        nullable=True,
    )

    latitude: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )

    longitude: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )

    diet: Mapped[str] = mapped_column(
        String(20),
        default="veg",
        nullable=False,
    )

    allergens: Mapped[List[str]] = mapped_column(
        JSONList,
        default=list,
        nullable=False,
    )

    default_budget: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )

    user: Mapped["User"] = relationship(
        back_populates="profile",
    )
