"""Integration tests for food images, live weather, special offers, and AI personalization."""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.genie import build_system_instruction  # noqa: E402
from app.database.base import utc_now  # noqa: E402
from app.database.session import create_db_engine, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402
from app.models.offer import Offer  # noqa: E402
from app.services import weather_service  # noqa: E402
from app.services.image_service import get_dish_image_url  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402


@pytest.fixture()
def upgrade_env(tmp_path: Path):
    weather_service._WEATHER_CACHE.clear()
    db_file = tmp_path / "test_upgrade.db"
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
    weather_service._WEATHER_CACHE.clear()
    engine.dispose()


def _auth_headers(client: TestClient, email: str = "foodie@example.com", diet: str = "veg"):
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Foodie User",
            "email": email,
            "password": "StrongPass1",
            "city": "Bengaluru",
            "address": "12 MG Road",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "diet": diet,
            "allergens": ["peanut"],
            "default_budget": 400.0,
        },
    )
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass1"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_individual_food_images_are_dish_specific(upgrade_env) -> None:
    client, _ = upgrade_env
    headers = _auth_headers(client, "img@example.com")

    img_biryani = get_dish_image_url("Hyderabadi Chicken Biryani (Special)")
    img_dosa = get_dish_image_url("Masala Dosa (Combo)")
    img_paneer = get_dish_image_url("Paneer Butter Masala")
    img_brownie = get_dish_image_url("Chocolate Brownie")

    assert len({img_biryani, img_dosa, img_paneer, img_brownie}) == 4

    menu = client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    dishes = menu.json()
    assert len(dishes) == 25
    assert all(d["image_url"] and d["image_url"].startswith("https://") for d in dishes)


def test_weather_integration_fallback_and_gemini_context(
    upgrade_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = upgrade_env
    headers = _auth_headers(client, "weather@example.com")

    # 1. Live Open-Meteo success (mocked HTTP transport)
    monkeypatch.setattr(
        weather_service,
        "_fetch_open_meteo",
        lambda lat, lng: {"current": {"temperature_2m": 22.5, "weather_code": 61, "is_day": 1}},
    )
    res = client.get("/api/weather", headers=headers)
    assert res.status_code == 200
    w = res.json()
    assert w["available"] is True
    assert w["condition"] == "Rainy"
    assert w["temperature_c"] == 22.5
    assert len(w["suggested_foods"]) > 0

    # 2. Gemini system instruction incorporates weather + offers
    profile = SimpleNamespace(city="Bengaluru", diet="veg", allergens=["peanut"], default_budget=300.0)
    weather_obj = weather_service.WeatherInfo(**w)
    prompt = build_system_instruction(profile, weather=weather_obj)
    assert "LIVE WEATHER (Bengaluru): Rainy" in prompt
    assert "Optional ideas:" in prompt

    # 3. Graceful fallback when Open-Meteo fails
    weather_service._WEATHER_CACHE.clear()

    def _fail_weather(lat, lng):
        raise TimeoutError("Network down")

    monkeypatch.setattr(weather_service, "_fetch_open_meteo", _fail_weather)
    res_fail = client.get("/api/weather", headers=headers)
    assert res_fail.status_code == 200
    assert res_fail.json()["available"] is False
    assert res_fail.json()["condition"] == "Unavailable"


def test_special_offers_discount_calculation_expiry_and_checkout(upgrade_env) -> None:
    client, SessionLocal = upgrade_env
    headers = _auth_headers(client, "offers@example.com", diet="veg")

    # 1. Fetch active offers (excludes expired & unsafe offers)
    offers_res = client.get("/api/offers", headers=headers)
    assert offers_res.status_code == 200
    offers = offers_res.json()
    assert len(offers) > 0
    assert all(o["discounted_price"] <= o["original_price"] for o in offers)
    assert all(o["veg_type"] == "veg" for o in offers)

    # Pick a percentage offer (e.g., 20% or 30% off) and verify exact backend calculation
    pct_offer = next((o for o in offers if o["offer_type"] != "BOGO"), offers[0])
    cart_res = client.post(
        "/api/cart/items",
        json={"dish_id": pct_offer["dish_id"], "quantity": 1, "offer_id": pct_offer["id"]},
        headers=headers,
    )
    assert cart_res.status_code == 200
    cart = cart_res.json()
    assert cart["items"][0]["offer_id"] == pct_offer["id"]
    assert cart["items"][0]["unit_price"] == pct_offer["discounted_price"]
    assert cart["total_amount"] == pct_offer["discounted_price"]

    # 2. Preview & confirm order preserves discounted total
    preview = client.post("/api/orders/preview", json={}, headers=headers)
    assert preview.status_code == 200
    assert preview.json()["total_amount"] == pct_offer["discounted_price"]
    conf_id = preview.json()["confirmation_id"]

    placed = client.post("/api/orders/confirm", json={"confirmation_id": conf_id}, headers=headers)
    assert placed.status_code == 201
    assert placed.json()["total_amount"] == pct_offer["discounted_price"]

    # 3. Expired offer is rejected when adding to cart
    with SessionLocal() as db:
        expired_offer = db.scalar(select(Offer).where(Offer.expires_at < utc_now()))
        assert expired_offer is not None
        expired_id = expired_offer.id
        expired_dish_id = expired_offer.dish_id

    bad_add = client.post(
        "/api/cart/items",
        json={"dish_id": expired_dish_id, "quantity": 1, "offer_id": expired_id},
        headers=headers,
    )
    assert bad_add.status_code == 400
    assert "expired" in bad_add.json()["detail"].lower()

    # 4. Dashboard recommendations endpoint returns weather, recommended_for_you, popular_food
    rec_res = client.get("/api/offers/recommendations", headers=headers)
    assert rec_res.status_code == 200
    rec_data = rec_res.json()
    assert "weather" in rec_data
    assert len(rec_data["recommended_for_you"]) > 0
    assert len(rec_data["popular_food"]) > 0
