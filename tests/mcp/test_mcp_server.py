"""Integration tests for M3 MCP Server (Streamable HTTP, JWT auth, and 8 tools)."""

from __future__ import annotations

import asyncio
import sys
from datetime import timedelta
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.security import create_access_token  # noqa: E402
from app.database.base import utc_now  # noqa: E402
from app.database.session import create_db_engine, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402
from app.models.order import OrderConfirmation  # noqa: E402
from app.services import order_simulator  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402


@pytest.fixture()
def mcp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide an isolated seeded database wired into the FastAPI + MCP app."""
    monkeypatch.setattr(order_simulator, "SIMULATOR_STEP_DELAY_SECONDS", 0.05)

    db_file = tmp_path / "test_mcp.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with TestingSessionLocal() as session:
        seed_database(session)

    def override_get_db():
        with TestingSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    yield TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _get_eval_token(diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru") -> str:
    with TestClient(app) as client:
        res = client.post(
            "/api/eval/token",
            json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 500},
        )
        assert res.status_code == 200
        return res.json()["token"]


def test_eval_token_endpoint_all_diets(mcp_env) -> None:
    with TestClient(app) as client:
        for diet in ("veg", "jain", "eggetarian", "nonveg"):
            res = client.post(
                "/api/eval/token",
                json={"diet": diet, "allergens": ["Peanut"], "city": "Bengaluru", "budget": 500},
            )
            assert res.status_code == 200
            assert isinstance(res.json()["token"], str)
            assert len(res.json()["token"]) > 20


def test_mcp_bearer_auth_rejections(mcp_env) -> None:
    with TestClient(app) as client:
        # Missing token
        r_missing = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert r_missing.status_code == 401

        # Invalid token
        r_invalid = client.post(
            "/mcp",
            headers={"Authorization": "Bearer invalid.token.here"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert r_invalid.status_code == 401

        # Expired token
        expired = create_access_token(subject=1, expires_delta=timedelta(seconds=-10))
        r_expired = client.post(
            "/mcp",
            headers={"Authorization": f"Bearer {expired}"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert r_expired.status_code == 401


def test_mcp_client_discovery_and_eight_tools_end_to_end(mcp_env) -> None:
    SessionLocal = mcp_env
    alice_token = _get_eval_token(diet="veg", allergens=["peanut"], city="Bengaluru")
    bob_token = _get_eval_token(diet="nonveg", allergens=[], city="Bengaluru")

    with SessionLocal() as db:
        open_veg_dishes = db.scalars(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
        ).all()
        safe_dish = next(d for d in open_veg_dishes if "peanut" not in d.allergens)
        peanut_dish = next(d for d in open_veg_dishes if "peanut" in d.allergens)
        closed_dish = db.scalar(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(False)))
        assert closed_dish is not None

    async def _run_mcp_flow() -> None:
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            async with httpx2.AsyncClient(
                transport=transport,
                base_url="http://testserver",
                headers={"Authorization": f"Bearer {alice_token}"},
            ) as http_client:
                async with streamable_http_client("http://testserver/mcp", http_client=http_client) as (
                    read_stream,
                    write_stream,
                ):
                    async with ClientSession(read_stream, write_stream) as session:
                        init_result = await session.initialize()
                        assert init_result.server_info.name == "twiggy-genie-mcp"

                        tools_result = await session.list_tools()
                        tool_names = {t.name for t in tools_result.tools}
                        assert tool_names == {
                            "search_restaurants",
                            "get_menu",
                            "add_to_cart",
                            "view_cart",
                            "preview_order",
                            "place_order",
                            "track_order",
                            "cancel_order",
                        }
                        for tool in tools_result.tools:
                            assert tool.input_schema is not None
                            assert tool.output_schema is not None

                        # 1. search_restaurants
                        sr = await session.call_tool("search_restaurants", {"city": "Bengaluru"})
                        assert not sr.is_error
                        assert sr.structured_content["count"] == 20

                        # 2. get_menu
                        gm = await session.call_tool(
                            "get_menu",
                            {"restaurant_id": "R001", "veg_type": "veg", "exclude_allergens": ["peanut"]},
                        )
                        assert not gm.is_error
                        assert gm.structured_content["restaurant_id"] == "R001"

                        # Allergen & closed restaurant guardrails via add_to_cart
                        bad_allergen = await session.call_tool(
                            "add_to_cart", {"dish_id": peanut_dish.id, "quantity": 1}
                        )
                        assert bad_allergen.is_error

                        bad_closed = await session.call_tool(
                            "add_to_cart", {"dish_id": closed_dish.id, "quantity": 1}
                        )
                        assert bad_closed.is_error

                        # 3. add_to_cart (valid)
                        added = await session.call_tool(
                            "add_to_cart", {"dish_id": safe_dish.id, "quantity": 2}
                        )
                        assert not added.is_error
                        assert added.structured_content["total_amount"] == round(safe_dish.price * 2, 2)

                        # 4. view_cart
                        viewed = await session.call_tool("view_cart", {})
                        assert not viewed.is_error
                        assert len(viewed.structured_content["items"]) == 1

                        # 5. preview_order
                        preview = await session.call_tool("preview_order", {})
                        assert not preview.is_error
                        conf_id = preview.structured_content["confirmation_id"]
                        assert preview.structured_content["total_amount"] == round(safe_dish.price * 2, 2)
                        assert preview.structured_content["estimated_eta_minutes"] > 0

                        # Confirmation security: invalid ID rejected
                        bad_conf = await session.call_tool("place_order", {"confirmation_id": "invalid"})
                        assert bad_conf.is_error

                        # Cart changed after preview rejected
                        await session.call_tool("add_to_cart", {"dish_id": safe_dish.id, "quantity": 1})
                        changed_conf = await session.call_tool("place_order", {"confirmation_id": conf_id})
                        assert changed_conf.is_error

                        # Re-preview and place_order
                        preview2 = await session.call_tool("preview_order", {})
                        conf_id2 = preview2.structured_content["confirmation_id"]

                        # 6. place_order
                        placed = await session.call_tool("place_order", {"confirmation_id": conf_id2})
                        assert not placed.is_error
                        order_id = placed.structured_content["id"]
                        assert placed.structured_content["status"] == "PLACED"

                        # Confirmation reuse rejected
                        reused = await session.call_tool("place_order", {"confirmation_id": conf_id2})
                        assert reused.is_error

                        # 7. track_order
                        tracked = await session.call_tool("track_order", {"order_id": order_id})
                        assert not tracked.is_error
                        assert tracked.structured_content["id"] == order_id

                        # 8. cancel_order
                        cancelled = await session.call_tool("cancel_order", {"order_id": order_id})
                        assert not cancelled.is_error
                        assert cancelled.structured_content["status"] == "CANCELLED"

            # Verify cross-user isolation: Bob cannot view Alice's order or use expired/other confirmation
            async with httpx2.AsyncClient(
                transport=transport,
                base_url="http://testserver",
                headers={"Authorization": f"Bearer {bob_token}"},
            ) as bob_client:
                async with streamable_http_client("http://testserver/mcp", http_client=bob_client) as (
                    read_stream,
                    write_stream,
                ):
                    async with ClientSession(read_stream, write_stream) as bob_session:
                        await bob_session.initialize()
                        bob_cart = await bob_session.call_tool("view_cart", {})
                        assert bob_cart.structured_content["items"] == []

                        bob_track = await bob_session.call_tool("track_order", {"order_id": 1})
                        assert bob_track.is_error

                        bob_cancel = await bob_session.call_tool("cancel_order", {"order_id": 1})
                        assert bob_cancel.is_error

                        bob_steal = await bob_session.call_tool("place_order", {"confirmation_id": conf_id2})
                        assert bob_steal.is_error

    asyncio.run(_run_mcp_flow())
