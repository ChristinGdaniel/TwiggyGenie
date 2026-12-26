"""Integration and security tests for M1 authentication and user profile endpoints."""

from __future__ import annotations

import sys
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

from app.core.security import create_access_token, decode_access_token, verify_password  # noqa: E402
from app.database.session import create_db_engine, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402


@pytest.fixture()
def client_and_session(tmp_path: Path):
    """Provide a FastAPI TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_auth.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        with TestingSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _register_payload(email: str = "alice@example.com", **overrides):
    data = {
        "full_name": "Alice Sharma",
        "email": email,
        "password": "StrongPass1",
        "city": "Bengaluru",
        "address": "12 MG Road",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "diet": "veg",
        "allergens": ["Peanut", "dairy", "peanut"],
        "default_budget": 450.0,
    }
    data.update(overrides)
    return data


def test_successful_registration_and_password_hashing(client_and_session) -> None:
    client, SessionLocal = client_and_session
    res = client.post("/api/auth/register", json=_register_payload())
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == "alice@example.com"
    assert "hashed_password" not in body
    assert "password" not in body
    assert body["profile"]["diet"] == "veg"
    assert body["profile"]["allergens"] == ["peanut", "dairy"]
    assert body["profile"]["default_budget"] == 450.0

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "alice@example.com"))
        assert user is not None
        assert user.hashed_password != "StrongPass1"
        assert user.hashed_password.startswith("$argon2")
        assert verify_password("StrongPass1", user.hashed_password)


def test_duplicate_email_rejected(client_and_session) -> None:
    client, _ = client_and_session
    res1 = client.post("/api/auth/register", json=_register_payload())
    assert res1.status_code == 201

    res2 = client.post("/api/auth/register", json=_register_payload(email="ALICE@example.com"))
    assert res2.status_code == 409


def test_registration_validation_errors(client_and_session) -> None:
    client, _ = client_and_session
    # Weak password
    assert client.post("/api/auth/register", json=_register_payload(password="weak")).status_code == 422
    # Invalid diet
    assert client.post("/api/auth/register", json=_register_payload(diet="keto")).status_code == 422
    # Non-positive default_budget
    assert client.post("/api/auth/register", json=_register_payload(default_budget=0)).status_code == 422


def test_successful_login_and_jwt_validation(client_and_session) -> None:
    client, _ = client_and_session
    client.post("/api/auth/register", json=_register_payload())

    login_res = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "StrongPass1"},
    )
    assert login_res.status_code == 200
    token_data = login_res.json()
    assert token_data["token_type"] == "bearer"
    payload = decode_access_token(token_data["access_token"])
    assert "sub" in payload
    assert "exp" in payload


def test_invalid_password_rejected(client_and_session) -> None:
    client, _ = client_and_session
    client.post("/api/auth/register", json=_register_payload())

    res = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword9"},
    )
    assert res.status_code == 401


def test_expired_and_invalid_tokens_rejected(client_and_session) -> None:
    client, _ = client_and_session
    reg = client.post("/api/auth/register", json=_register_payload())
    user_id = reg.json()["id"]

    expired_token = create_access_token(subject=user_id, expires_delta=timedelta(seconds=-5))
    res_expired = client.get("/api/profile", headers={"Authorization": f"Bearer {expired_token}"})
    assert res_expired.status_code == 401

    res_tampered = client.get("/api/profile", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert res_tampered.status_code == 401

    res_missing = client.get("/api/profile")
    assert res_missing.status_code == 401


def test_profile_retrieval_update_and_user_isolation(client_and_session) -> None:
    client, _ = client_and_session
    client.post("/api/auth/register", json=_register_payload(email="alice@example.com"))
    client.post(
        "/api/auth/register",
        json=_register_payload(
            email="bob@example.com",
            full_name="Bob Rao",
            city="Mumbai",
            diet="jain",
            allergens=["gluten"],
            default_budget=600.0,
        ),
    )

    alice_token = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "StrongPass1"},
    ).json()["access_token"]
    bob_token = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "StrongPass1"},
    ).json()["access_token"]

    # Retrieve own profile
    alice_prof = client.get("/api/profile", headers={"Authorization": f"Bearer {alice_token}"})
    assert alice_prof.status_code == 200
    assert alice_prof.json()["full_name"] == "Alice Sharma"
    assert alice_prof.json()["diet"] == "veg"

    # Update Alice's profile
    upd = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"diet": "eggetarian", "allergens": ["Soy", "Peanut"], "default_budget": 550.0},
    )
    assert upd.status_code == 200
    assert upd.json()["diet"] == "eggetarian"
    assert upd.json()["allergens"] == ["soy", "peanut"]
    assert upd.json()["default_budget"] == 550.0

    # Bob's profile remains completely isolated and unchanged
    bob_prof = client.get("/api/profile", headers={"Authorization": f"Bearer {bob_token}"})
    assert bob_prof.status_code == 200
    assert bob_prof.json()["full_name"] == "Bob Rao"
    assert bob_prof.json()["diet"] == "jain"
    assert bob_prof.json()["allergens"] == ["gluten"]
    assert bob_prof.json()["default_budget"] == 600.0
