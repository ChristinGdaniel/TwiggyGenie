"""Tests for database schema, seeding integrity, and user data isolation."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.base import Base, utc_now  # noqa: E402
from app.database.session import create_db_engine, init_db  # noqa: E402
from app.models import (  # noqa: E402
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
    UserProfile,
)
from scripts.seed_database import seed_database  # noqa: E402


@pytest.fixture()
def db_session(tmp_path: Path):
    """Create an isolated temporary SQLite database for each test."""
    db_file = tmp_path / "test_twiggy.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with TestingSessionLocal() as session:
        yield session
    engine.dispose()


def test_database_connection(db_session: Session) -> None:
    """1. Verify database connection executes queries."""
    result = db_session.execute(text("SELECT 1")).scalar_one()
    assert result == 1


def test_all_tables_created(db_session: Session) -> None:
    """2. Verify all 9 required tables are created."""
    inspector = inspect(db_session.get_bind())
    tables = set(inspector.get_table_names())
    expected = {
        "users",
        "user_profiles",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "orders",
        "order_items",
        "order_confirmations",
    }
    assert expected.issubset(tables)


def test_seed_imports_120_restaurants_and_3000_dishes_idempotently(db_session: Session) -> None:
    """3, 4, 5, 6, 7. Verify full seed counts, no duplicates, no orphans, and closed restaurants."""
    first_run = seed_database(db_session)
    assert first_run["restaurants_inserted"] == 120
    assert first_run["dishes_inserted"] == 3000
    assert first_run["total_restaurants"] == 120
    assert first_run["total_dishes"] == 3000
    assert first_run["closed_restaurants"] == 9

    # Running seed again must not create duplicates
    second_run = seed_database(db_session)
    assert second_run["restaurants_inserted"] == 0
    assert second_run["dishes_inserted"] == 0
    assert second_run["total_restaurants"] == 120
    assert second_run["total_dishes"] == 3000

    # Verify unique IDs and preserved original IDs
    restaurant_ids = db_session.scalars(select(Restaurant.id)).all()
    dish_ids = db_session.scalars(select(Dish.id)).all()
    assert len(set(restaurant_ids)) == 120
    assert len(set(dish_ids)) == 3000
    assert "R001" in restaurant_ids
    assert "D0001" in dish_ids

    # Verify no orphaned dishes
    orphan_count = db_session.scalar(
        select(func.count())
        .select_from(Dish)
        .outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.id.is_(None))
    )
    assert orphan_count == 0

    # Verify closed restaurants and spice_level=0 dishes are preserved
    closed_count = db_session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
    )
    assert closed_count == 9

    spice_zero_count = db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.spice_level == 0)
    )
    assert spice_zero_count == 430

    # Verify allergen arrays preserved
    d0001 = db_session.get(Dish, "D0001")
    assert d0001 is not None
    assert isinstance(d0001.allergens, list)


def test_user_records_remain_isolated(db_session: Session) -> None:
    """8. Verify user-level data isolation across profiles, carts, orders, and confirmations."""
    seed_database(db_session)

    user_a = User(email="alice@example.com", hashed_password="hashed_pw_a")
    user_b = User(email="bob@example.com", hashed_password="hashed_pw_b")
    db_session.add_all([user_a, user_b])
    db_session.flush()

    db_session.add_all(
        [
            UserProfile(
                user_id=user_a.id,
                full_name="Alice",
                city="Bengaluru",
                diet="veg",
                allergens=["peanut"],
                default_budget=350.0,
            ),
            UserProfile(
                user_id=user_b.id,
                full_name="Bob",
                city="Mumbai",
                diet="nonveg",
                allergens=["shellfish"],
                default_budget=500.0,
            ),
        ]
    )

    cart_a = Cart(user_id=user_a.id)
    cart_b = Cart(user_id=user_b.id)
    db_session.add_all([cart_a, cart_b])
    db_session.flush()

    dish = db_session.get(Dish, "D0001")
    assert dish is not None
    db_session.add(CartItem(cart_id=cart_a.id, dish_id=dish.id, quantity=2, unit_price=dish.price))

    order_a = Order(
        user_id=user_a.id,
        restaurant_id=dish.restaurant_id,
        total_amount=dish.price * 2,
        delivery_address="12 MG Road, Bengaluru",
        status="PLACED",
    )
    db_session.add(order_a)
    db_session.flush()
    db_session.add(
        OrderItem(order_id=order_a.id, dish_id=dish.id, quantity=2, unit_price=dish.price)
    )

    conf_a = OrderConfirmation(
        confirmation_id="conf-alice-123",
        user_id=user_a.id,
        cart_snapshot={"items": [{"dish_id": dish.id, "quantity": 2}]},
        expires_at=utc_now() + timedelta(minutes=10),
    )
    db_session.add(conf_a)
    db_session.commit()

    # Timezone-aware timestamps preserved
    assert isinstance(conf_a.created_at, datetime)
    assert conf_a.created_at.tzinfo == timezone.utc

    # Querying scoped to user_b must see zero items, orders, or confirmations from user_a
    bob_cart_items = db_session.scalars(
        select(CartItem).join(Cart).where(Cart.user_id == user_b.id)
    ).all()
    bob_orders = db_session.scalars(select(Order).where(Order.user_id == user_b.id)).all()
    bob_confs = db_session.scalars(
        select(OrderConfirmation).where(OrderConfirmation.user_id == user_b.id)
    ).all()
    assert bob_cart_items == []
    assert bob_orders == []
    assert bob_confs == []

    # Deleting user_a cascades only user_a's records, leaving user_b intact
    db_session.delete(user_a)
    db_session.commit()

    assert db_session.get(User, user_b.id) is not None
    assert db_session.get(UserProfile, user_b.id) is not None
    assert db_session.scalar(select(Cart).where(Cart.user_id == user_b.id)) is not None


def test_negative_quantity_and_price_rejected(db_session: Session) -> None:
    """Verify DB check constraints block negative quantities and prices."""
    seed_database(db_session)
    user = User(email="check@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    cart = Cart(user_id=user.id)
    db_session.add(cart)
    db_session.flush()

    with pytest.raises(IntegrityError):
        db_session.add(CartItem(cart_id=cart.id, dish_id="D0001", quantity=0, unit_price=100.0))
        db_session.commit()
    db_session.rollback()

    with pytest.raises(IntegrityError):
        db_session.add(CartItem(cart_id=cart.id, dish_id="D0001", quantity=1, unit_price=-10.0))
        db_session.commit()
    db_session.rollback()
