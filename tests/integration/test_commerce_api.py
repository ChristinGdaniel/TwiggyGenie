"""Comprehensive integration tests for M2 Twiggy Commerce API."""

from __future__ import annotations

import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.base import utc_now  # noqa: E402
from app.database.session import create_db_engine, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402
from app.models.order import OrderConfirmation  # noqa: E402
from app.services import order_simulator  # noqa: E402
from app.services.eta_service import calculate_delivery_eta, haversine_km  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402


@pytest.fixture()
def commerce_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Set up an isolated seeded SQLite DB and FastAPI TestClient."""
    monkeypatch.setattr(order_simulator, "SIMULATOR_STEP_DELAY_SECONDS", 0.03)

    db_file = tmp_path / "test_commerce.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with TestingSessionLocal() as session:
        seed_database(session)

    def override_get_db():
        with TestingSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _create_user_token(
    client: TestClient,
    email: str,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    lat: float = 12.9716,
    lng: float = 77.5946,
) -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": email.split("@")[0].title(),
            "email": email,
            "password": "StrongPass1",
            "city": city,
            "address": "100 Main Road",
            "latitude": lat,
            "longitude": lng,
            "diet": diet,
            "allergens": allergens or [],
            "default_budget": 1000.0,
        },
    )
    assert reg.status_code == 201
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass1"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_restaurant_search_filters_and_eta(commerce_env) -> None:
    client, SessionLocal = commerce_env
    headers = _create_user_token(client, "search@example.com")

    # Ensure the test database contains both open and closed Bengaluru restaurants.
    with SessionLocal() as db:
        restaurants = db.scalars(
            select(Restaurant)
            .where(Restaurant.city == "Bengaluru")
            .order_by(Restaurant.id)
            .limit(2)
        ).all()
        assert len(restaurants) == 2
        restaurants[0].is_open = False
        restaurants[1].is_open = True
        db.commit()

    # Open restaurants must appear before closed restaurants.
    availability = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru"},
        headers=headers,
    )
    assert availability.status_code == 200
    availability_data = availability.json()
    assert len(availability_data) > 0
    assert all(isinstance(r["is_open"], bool) for r in availability_data)

    statuses = [r["is_open"] for r in availability_data]
    assert statuses == sorted(statuses, reverse=True)

    # City + cuisine + min_rating filter
    res = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "cuisine": "South Indian", "min_rating": 4.0},
        headers=headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data) > 0
    for r in data:
        assert r["city"] == "Bengaluru"
        assert r["cuisine"] == "South Indian"
        assert r["rating"] >= 4.0
        assert r["distance_km"] is not None
        assert r["estimated_eta_minutes"] > 0

    # Haversine ETA sanity check
    dist = haversine_km(12.9716, 77.5946, 13.04221, 77.61355)
    assert 7.0 < dist < 9.0
    d2, eta = calculate_delivery_eta(10, 13.04221, 77.61355, 12.9716, 77.5946)
    assert d2 == dist
    assert eta == 10 + round((dist / 25.0) * 60) + 5

    # Max ETA filter
    fast = client.get("/api/restaurants", params={"city": "Bengaluru", "max_eta": 30}, headers=headers)
    assert fast.status_code == 200
    assert all(r["estimated_eta_minutes"] <= 30 for r in fast.json())

    # Single restaurant detail
    r001 = client.get("/api/restaurants/R001", headers=headers)
    assert r001.status_code == 200
    assert r001.json()["id"] == "R001"


def test_menu_retrieval_and_dietary_allergen_filters(commerce_env) -> None:
    client, _ = commerce_env
    headers = _create_user_token(client, "menu@example.com")

    # Vegetarian filter
    veg_res = client.get("/api/restaurants/R001/menu", params={"veg_type": "veg"}, headers=headers)
    assert veg_res.status_code == 200
    assert len(veg_res.json()) > 0
    assert all(d["veg_type"] == "veg" for d in veg_res.json())

    # Jain filter
    jain_res = client.get("/api/restaurants/R001/menu", params={"jain_friendly": True}, headers=headers)
    assert jain_res.status_code == 200
    assert all(d["jain_friendly"] is True for d in jain_res.json())

    # Allergen exclusion + spice_level 0..5 support
    no_dairy = client.get(
        "/api/restaurants/R001/menu",
        params={"exclude_allergens": ["dairy", "peanut"], "max_spice_level": 5},
        headers=headers,
    )
    assert no_dairy.status_code == 200
    for d in no_dairy.json():
        assert "dairy" not in d["allergens"]
        assert "peanut" not in d["allergens"]
        assert 0 <= d["spice_level"] <= 5


def test_cart_crud_pricing_safety_and_user_isolation(commerce_env) -> None:
    client, SessionLocal = commerce_env
    # Alice is veg with peanut allergy
    alice_h = _create_user_token(client, "alice_cart@example.com", diet="veg", allergens=["peanut"])
    bob_h = _create_user_token(client, "bob_cart@example.com", diet="nonveg")

    with SessionLocal() as db:
        open_r = db.scalar(select(Restaurant).where(Restaurant.is_open.is_(True)))
        assert open_r is not None
        safe_veg = db.scalar(
            select(Dish).where(Dish.restaurant_id == open_r.id, Dish.veg_type == "veg")
        )
        # Find any dish safe for Alice (no peanut)
        open_dishes = db.scalars(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
        ).all()
        safe_dish = next(d for d in open_dishes if "peanut" not in d.allergens)
        peanut_dish = next(d for d in open_dishes if "peanut" in d.allergens)
        nonveg_dish = db.scalar(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.veg_type == "nonveg")
        )
        assert safe_veg is not None and nonveg_dish is not None

    # Allergen and diet enforcement on cart add
    assert client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers=alice_h).status_code == 400
    assert client.post("/api/cart/items", json={"dish_id": nonveg_dish.id, "quantity": 1}, headers=alice_h).status_code == 400

    # Add valid item and verify DB price calculation
    add_res = client.post("/api/cart/items", json={"dish_id": safe_dish.id, "quantity": 2}, headers=alice_h)
    assert add_res.status_code == 200
    cart = add_res.json()
    assert len(cart["items"]) == 1
    assert cart["restaurant_name"] is not None
    item_id = cart["items"][0]["id"]
    assert cart["items"][0]["unit_price"] == safe_dish.price
    assert cart["total_amount"] == round(safe_dish.price * 2, 2)

    # Update quantity
    upd_res = client.put(f"/api/cart/items/{item_id}", json={"quantity": 3}, headers=alice_h)
    assert upd_res.status_code == 200
    assert upd_res.json()["total_amount"] == round(safe_dish.price * 3, 2)

    # Bob cannot see or modify Alice's cart item
    bob_cart = client.get("/api/cart", headers=bob_h).json()
    assert bob_cart["items"] == []
    assert client.put(f"/api/cart/items/{item_id}", json={"quantity": 1}, headers=bob_h).status_code == 404
    assert client.delete(f"/api/cart/items/{item_id}", headers=bob_h).status_code == 404

    # Delete item and clear cart
    del_res = client.delete(f"/api/cart/items/{item_id}", headers=alice_h)
    assert del_res.status_code == 200
    assert del_res.json()["items"] == []

    client.post("/api/cart/items", json={"dish_id": safe_dish.id, "quantity": 1}, headers=alice_h)
    clr_res = client.delete("/api/cart", headers=alice_h)
    assert clr_res.status_code == 200
    assert clr_res.json()["items"] == []


def test_order_preview_confirm_security_and_lifecycle(commerce_env) -> None:
    client, SessionLocal = commerce_env
    alice_h = _create_user_token(client, "alice_ord@example.com")
    bob_h = _create_user_token(client, "bob_ord@example.com")

    with SessionLocal() as db:
        open_dish = db.scalar(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True))
        )
        assert open_dish is not None

    client.post("/api/cart/items", json={"dish_id": open_dish.id, "quantity": 2}, headers=alice_h)

    # Preview generates confirmation_id
    prev = client.post("/api/orders/preview", json={}, headers=alice_h)
    assert prev.status_code == 200
    prev_data = prev.json()
    conf_id = prev_data["confirmation_id"]
    assert len(conf_id) >= 20
    assert prev_data["total_amount"] == round(open_dish.price * 2, 2)

    # Missing / invalid confirmation rejected
    assert client.post("/api/orders/confirm", json={"confirmation_id": "fake-id"}, headers=alice_h).status_code == 404
    # Bob cannot use Alice's confirmation_id
    assert client.post("/api/orders/confirm", json={"confirmation_id": conf_id}, headers=bob_h).status_code == 404

    # Valid confirmation places order
    conf_res = client.post("/api/orders/confirm", json={"confirmation_id": conf_id}, headers=alice_h)
    assert conf_res.status_code == 201
    order = conf_res.json()
    order_id = order["id"]
    assert order["status"] == "PLACED"
    assert order["restaurant_name"] is not None
    assert order["total_amount"] == round(open_dish.price * 2, 2)

    # Confirmation reuse rejected
    assert client.post("/api/orders/confirm", json={"confirmation_id": conf_id}, headers=alice_h).status_code == 409

    # User order isolation
    assert client.get(f"/api/orders/{order_id}", headers=bob_h).status_code == 404
    assert client.get("/api/orders", headers=bob_h).json() == []

    # Wait for background simulator to progress order to DELIVERED
    time.sleep(0.35)
    final_order = client.get(f"/api/orders/{order_id}", headers=alice_h).json()
    assert final_order["status"] == "DELIVERED"
    assert client.post(f"/api/orders/{order_id}/cancel", headers=alice_h).status_code == 400


def test_expired_confirmation_closed_restaurant_and_cancellation(commerce_env) -> None:
    client, SessionLocal = commerce_env
    headers = _create_user_token(client, "edge_ord@example.com")

    with SessionLocal() as db:
        closed_dish = db.scalar(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(False)))
        open_dish = db.scalar(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True)))
        assert closed_dish is not None and open_dish is not None

    # Closed restaurant rejected at cart add
    assert client.post("/api/cart/items", json={"dish_id": closed_dish.id, "quantity": 1}, headers=headers).status_code == 400

    # Expired confirmation rejected
    client.post("/api/cart/items", json={"dish_id": open_dish.id, "quantity": 1}, headers=headers)
    conf_id = client.post("/api/orders/preview", json={}, headers=headers).json()["confirmation_id"]
    with SessionLocal() as db:
        row = db.scalar(select(OrderConfirmation).where(OrderConfirmation.confirmation_id == conf_id))
        assert row is not None
        row.expires_at = utc_now() - timedelta(minutes=1)
        db.commit()
    assert client.post("/api/orders/confirm", json={"confirmation_id": conf_id}, headers=headers).status_code == 400

    # Cancellation stops simulator progression
    conf_id2 = client.post("/api/orders/preview", json={}, headers=headers).json()["confirmation_id"]
    order_id = client.post("/api/orders/confirm", json={"confirmation_id": conf_id2}, headers=headers).json()["id"]
    cancel_res = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"

    time.sleep(0.3)
    after_wait = client.get(f"/api/orders/{order_id}", headers=headers).json()
    assert after_wait["status"] == "CANCELLED"
