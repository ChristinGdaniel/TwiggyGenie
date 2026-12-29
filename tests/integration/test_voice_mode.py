"""Integration & security tests for Live Voice Mode, shared history, and MCP guardrails."""

from __future__ import annotations

import asyncio
import base64
import json
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent import voice as voice_module  # noqa: E402
from app.agent.genie import _USER_SESSIONS, get_user_session_state, run_genie_turn  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.database.session import create_db_engine, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.catalog import Dish, Restaurant  # noqa: E402
from app.models.user import User  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402


@pytest.fixture()
def voice_env(tmp_path: Path):
    _USER_SESSIONS.clear()
    db_file = tmp_path / "test_voice.db"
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
    _USER_SESSIONS.clear()
    engine.dispose()


class _FakeLiveSession:
    def __init__(self, server_events: List[Any]) -> None:
        self._events = list(server_events)
        self.sent_audio: List[bytes] = []
        self.seeded_turns: List[Any] = []
        self.tool_responses: List[Any] = []

    async def send_realtime_input(self, **kwargs) -> None:
        if kwargs.get("audio") is not None:
            self.sent_audio.append(kwargs["audio"].data)

    async def send_client_content(self, turns=None, turn_complete: bool = True) -> None:
        if turns:
            self.seeded_turns.extend(turns)

    async def send_tool_response(self, function_responses=None) -> None:
        self.tool_responses.append(function_responses)

    async def receive(self):
        for ev in self._events:
            await asyncio.sleep(0.01)
            yield ev
        # Keep open briefly so client messages (audio/stop) can be processed
        await asyncio.sleep(0.15)


class _FakeLiveConnector:
    def __init__(self, fake_session: _FakeLiveSession) -> None:
        self.session = fake_session
        self.models_called: List[str] = []

    @asynccontextmanager
    async def connect(self, model: str, config: Any):
        self.models_called.append(model)
        yield self.session


class _FakeVoiceGeminiClient:
    def __init__(self, server_events: List[Any]) -> None:
        self.live_session = _FakeLiveSession(server_events)
        self.connector = _FakeLiveConnector(self.live_session)
        self.aio = SimpleNamespace(live=self.connector)


def _create_eval_user(SessionLocal, city: str = "Bengaluru"):
    with TestClient(app) as client:
        token = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": city, "budget": 500},
        ).json()["token"]
    with SessionLocal() as db:
        user = db.scalar(select(User).order_by(User.id.desc()))
        assert user is not None
        _ = user.profile
        return user, token


def test_voice_websocket_auth_rejections(voice_env) -> None:
    with TestClient(app) as client:
        # Missing token
        with pytest.raises(WebSocketDisconnect) as exc_missing:
            with client.websocket_connect("/api/voice/ws"):
                pass
        assert exc_missing.value.code == 4401

        # Invalid token
        with pytest.raises(WebSocketDisconnect) as exc_invalid:
            with client.websocket_connect("/api/voice/ws?token=invalid.jwt.token"):
                pass
        assert exc_invalid.value.code == 4401

        # Expired token
        expired = create_access_token(subject=1, expires_delta=timedelta(seconds=-5))
        with pytest.raises(WebSocketDisconnect) as exc_expired:
            with client.websocket_connect(f"/api/voice/ws?token={expired}"):
                pass
        assert exc_expired.value.code == 4401


def test_voice_script_language_detection() -> None:
    assert voice_module.detect_script_language("Order masala dosa") == "en"
    assert voice_module.detect_script_language("मुझे मसाला डोसा चाहिए") == "hi"
    assert voice_module.detect_script_language("എനിക്ക് മസാല ദോശ വേണം") == "ml"


def test_voice_shared_history_mcp_tools_and_confirmation_guardrails(
    voice_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    SessionLocal = voice_env
    user, token = _create_eval_user(SessionLocal)

    with SessionLocal() as db:
        open_veg = db.scalars(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
        ).all()
        safe_dish = next(d for d in open_veg if "peanut" not in d.allergens)

    # 1. Seed shared conversation history via text chat first (conversation_id='default')
    state = get_user_session_state(user.id, "default")
    state.history.append({"role": "user", "text": "Hi, I am vegetarian in Bengaluru"})
    state.history.append({"role": "model", "text": "Got it! I will only suggest vegetarian food."})

    # 2. Script Live API events:
    #    - User speaks: "Add Mysore Masala Dosa and preview"
    #    - Gemini calls add_to_cart + preview_order
    #    - Gemini attempts place_order WITHOUT user saying "confirm" -> MUST be blocked by guardrail!
    #    - Gemini outputs audio + transcript
    #    - Barge-in interruption event
    server_events = [
        SimpleNamespace(
            tool_call=None,
            server_content=SimpleNamespace(
                interrupted=False,
                input_transcription=SimpleNamespace(text="Add a safe dish and preview", finished=True),
                model_turn=None,
                output_transcription=None,
                turn_complete=False,
            ),
        ),
        SimpleNamespace(
            tool_call=SimpleNamespace(
                function_calls=[
                    SimpleNamespace(
                        id="tc-1", name="add_to_cart", args={"dish_id": safe_dish.id, "quantity": 1}
                    ),
                    SimpleNamespace(id="tc-2", name="preview_order", args={}),
                    # Unsafe: must be blocked because user did not explicitly confirm!
                    SimpleNamespace(id="tc-3", name="place_order", args={"confirmation_id": "fake"}),
                ]
            ),
            server_content=None,
        ),
        SimpleNamespace(
            tool_call=None,
            server_content=SimpleNamespace(
                interrupted=False,
                input_transcription=None,
                model_turn=SimpleNamespace(
                    parts=[SimpleNamespace(inline_data=SimpleNamespace(data=b"\x01\x00\x02\x00"))]
                ),
                output_transcription=SimpleNamespace(text="Added to cart. Please confirm to place your order."),
                turn_complete=True,
            ),
        ),
        SimpleNamespace(
            tool_call=None,
            server_content=SimpleNamespace(
                interrupted=True,
                input_transcription=None,
                model_turn=None,
                output_transcription=None,
                turn_complete=False,
            ),
        ),
    ]

    fake_gemini = _FakeVoiceGeminiClient(server_events)

    def http_factory(headers: Dict[str, str]) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app),
            base_url="http://testserver",
            headers=headers,
        )

    async def _patched_run_voice_session(websocket, user, bearer_token, conversation_id="default", **kwargs):
        await orig_run_voice(
            websocket=websocket,
            user=user,
            bearer_token=bearer_token,
            conversation_id=conversation_id,
            gemini_client=fake_gemini,
            mcp_url="http://testserver/mcp",
            http_client_factory=http_factory,
        )

    orig_run_voice = voice_module.run_voice_session
    monkeypatch.setattr("app.api.voice.run_voice_session", _patched_run_voice_session)

    received_events: List[Dict[str, Any]] = []
    with TestClient(app) as client:
        with client.websocket_connect(
            f"/api/voice/ws?token={token}&conversation_id=default"
        ) as ws:
            # Send valid 16kHz PCM16 frame + invalid odd-byte PCM16 frame
            pcm_b64 = base64.b64encode(b"\x00\x00\x10\x00").decode("ascii")
            ws.send_text(json.dumps({"type": "audio", "data": pcm_b64}))
            ws.send_text(json.dumps({"type": "audio", "data": base64.b64encode(b"\x01").decode("ascii")}))

            # Collect streamed events until turn_complete + interrupted
            for _ in range(12):
                msg = json.loads(ws.receive_text())
                received_events.append(msg)
                if msg.get("type") == "interrupted":
                    break

            ws.send_text(json.dumps({"type": "stop"}))

    # Verify prior text history was seeded into Gemini Live
    assert len(fake_gemini.live_session.seeded_turns) == 2
    assert "vegetarian in Bengaluru" in fake_gemini.live_session.seeded_turns[0].parts[0].text

    # Verify audio validation rejected odd-byte PCM16
    assert any(e.get("type") == "error" and "PCM16" in e.get("detail", "") for e in received_events)

    # Verify MCP tools executed and unsafe place_order was blocked by guardrail
    tool_events = [e for e in received_events if e.get("type") == "tool_call"]
    assert [t["tool_name"] for t in tool_events] == ["add_to_cart", "preview_order", "place_order"]
    assert tool_events[0]["is_error"] is False
    assert tool_events[1]["confirmation_id"] is not None
    assert tool_events[2]["blocked_by_guardrail"] is True

    # Verify audio + transcriptions + barge-in interruption arrived
    assert any(e.get("type") == "audio" for e in received_events)
    assert any(e.get("type") == "input_transcript" and e.get("is_final") for e in received_events)
    assert any(e.get("type") == "output_transcript" and e.get("is_final") for e in received_events)
    assert any(e.get("type") == "interrupted" for e in received_events)

    # Verify shared history now contains both original text turns AND finalized voice turns
    updated_history = get_user_session_state(user.id, "default").history
    assert len(updated_history) == 4
    assert updated_history[2]["text"] == "Add a safe dish and preview"
    assert "Please confirm" in updated_history[3]["text"]
