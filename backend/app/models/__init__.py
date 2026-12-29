"""ORM model exports so metadata registration is automatic."""

from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.offer import Offer
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.payment import Payment
from app.models.user import User, UserProfile

__all__ = [
    "User",
    "UserProfile",
    "Restaurant",
    "Dish",
    "Offer",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "OrderConfirmation",
    "Payment",
]