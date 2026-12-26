"""Integration tests for the simulated TwiggyGenie payment gateway."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import create_db_engine, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402
from app.models.payment import Payment  # noqa: E402
from app.services import order_simulator  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402


@pytest.fixture()
def payment_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create an isolated database and API client."""
    monkeypatch.setattr(order_simulator, "SIMULATOR_STEP_DELAY_SECONDS", 0.03)

    engine = create_db_engine(f"sqlite:///{(tmp_path / 'payments.db').as_posix()}")
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with SessionLocal() as db:
        seed_database(db)

    def override_get_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, SessionLocal
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def create_user(client: TestClient, email: str) -> dict[str, str]:
    """Register and authenticate a test user."""
    response = client.post(
        "/api/auth/register",
        json={
            "full_name": "Payment Tester",
            "email": email,
            "password": "StrongPass1",
            "city": "Bengaluru",
            "address": "100 Main Road",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "diet": "everything",
            "allergens": [],
            "default_budget": 1000.0,
        },
    )
    assert response.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass1"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def prepare_order(client: TestClient, SessionLocal, headers: dict[str, str]) -> str:
    """Add a seeded dish and create an order preview."""
    with SessionLocal() as db:
        dish = db.scalar(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True))
        )
        assert dish is not None
        dish_id = dish.id

    cart_response = client.post(
        "/api/cart/items",
        json={"dish_id": dish_id, "quantity": 1},
        headers=headers,
    )
    assert cart_response.status_code in (200, 201)

    preview = client.post("/api/orders/preview", json={}, headers=headers)
    assert preview.status_code == 200
    return preview.json()["confirmation_id"]


@pytest.mark.parametrize("method", ["UPI", "CARD"])
def test_successful_mock_payment_and_order_linking(payment_env, method: str) -> None:
    client, SessionLocal = payment_env
    headers = create_user(client, f"{method.lower()}@example.com")
    confirmation_id = prepare_order(client, SessionLocal, headers)

    response = client.post(
        "/api/payments/mock",
        json={
            "confirmation_id": confirmation_id,
            "method": method,
            "simulate_outcome": "SUCCESS",
        },
        headers=headers,
    )
    assert response.status_code == 200
    payment = response.json()
    assert payment["method"] == method
    assert payment["status"] == "PAID"
    assert payment["transaction_reference"].startswith("mock_pay_")
    assert payment["amount"] > 0

    order_response = client.post(
        "/api/orders/confirm",
        json={"confirmation_id": confirmation_id},
        headers=headers,
    )
    assert order_response.status_code == 201
    order_id = order_response.json()["id"]

    payment_detail = client.get(
        f"/api/payments/{payment['id']}", headers=headers
    )
    assert payment_detail.status_code == 200
    assert payment_detail.json()["order_id"] == order_id


def test_failed_payment_cod_history_and_user_isolation(payment_env) -> None:
    client, SessionLocal = payment_env
    alice = create_user(client, "alice_payment@example.com")
    bob = create_user(client, "bob_payment@example.com")
    confirmation_id = prepare_order(client, SessionLocal, alice)

    failed = client.post(
        "/api/payments/mock",
        json={
            "confirmation_id": confirmation_id,
            "method": "UPI",
            "simulate_outcome": "FAILURE",
        },
        headers=alice,
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "FAILED"
    assert failed.json()["transaction_reference"] is None

    cod = client.post(
        "/api/payments/mock",
        json={
            "confirmation_id": confirmation_id,
            "method": "COD",
        },
        headers=alice,
    )
    assert cod.status_code == 200
    assert cod.json()["status"] == "CREATED"
    assert cod.json()["method"] == "COD"

    history = client.get("/api/payments", headers=alice)
    assert history.status_code == 200
    assert history.json()["total"] == 2

    order = client.post(
        "/api/orders/confirm",
        json={"confirmation_id": confirmation_id},
        headers=alice,
    )
    assert order.status_code == 201
    order_id = order.json()["id"]

    with SessionLocal() as db:
        records = db.scalars(
            select(Payment).where(Payment.confirmation_id == confirmation_id)
        ).all()
        assert len(records) == 2
        assert all(record.order_id == order_id for record in records)

    assert client.get(
        f"/api/payments/{failed.json()['id']}", headers=bob
    ).status_code == 404

    assert client.post(
        "/api/payments/mock",
        json={
            "confirmation_id": confirmation_id,
            "method": "UPI",
        },
        headers=bob,
    ).status_code == 404
