"""Authenticated WebSocket endpoint for Live Voice Mode."""

from __future__ import annotations

import re
from collections import defaultdict

from fastapi import APIRouter, Depends, Query, WebSocket
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.agent.voice import run_voice_session
from app.core.config import get_settings
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.user import User

router = APIRouter(prefix="/api/voice", tags=["voice"])

_ACTIVE_VOICE_CONNECTIONS: dict[int, int] = defaultdict(int)
_CONV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _extract_ws_token(websocket: WebSocket, query_token: str | None) -> str | None:
    if query_token and query_token.strip():
        return query_token.strip()
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


@router.websocket("/ws")
async def voice_websocket(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    conversation_id: str = Query(default="default"),
    db: Session = Depends(get_db),
) -> None:
    """Bidirectional authenticated WebSocket for Gemini Live Voice Mode."""
    raw_token = _extract_ws_token(websocket, token)
    if not raw_token:
        await websocket.close(code=4401, reason="Missing authentication token.")
        return

    if not _CONV_ID_RE.match(conversation_id):
        await websocket.close(code=4400, reason="Invalid conversation_id.")
        return

    try:
        payload = decode_access_token(raw_token)
        user_id = int(payload["sub"])
    except (InvalidTokenError, KeyError, TypeError, ValueError):
        await websocket.close(code=4401, reason="Invalid or expired token.")
        return

    user = db.get(User, user_id)
    if user is None:
        await websocket.close(code=4401, reason="User not found.")
        return
    # Load the profile, then release the DB connection before the long-lived WebSocket.
    _ = user.profile
    db.close()

    settings = get_settings()
    if _ACTIVE_VOICE_CONNECTIONS[user_id] >= settings.VOICE_MAX_CONNECTIONS_PER_USER:
        await websocket.close(code=4429, reason="Too many active voice connections.")
        return

    await websocket.accept()
    _ACTIVE_VOICE_CONNECTIONS[user_id] += 1
    try:
        await run_voice_session(
            websocket=websocket,
            user=user,
            bearer_token=raw_token,
            conversation_id=conversation_id,
        )
    finally:
        _ACTIVE_VOICE_CONNECTIONS[user_id] = max(0, _ACTIVE_VOICE_CONNECTIONS[user_id] - 1)
        if _ACTIVE_VOICE_CONNECTIONS[user_id] == 0:
            _ACTIVE_VOICE_CONNECTIONS.pop(user_id, None)
