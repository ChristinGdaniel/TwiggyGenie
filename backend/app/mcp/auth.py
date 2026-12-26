"""Bearer JWT authentication middleware and user context for the MCP server."""

from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Generator

from jwt import InvalidTokenError
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.user import User

mcp_current_user_id: ContextVar[int | None] = ContextVar("mcp_current_user_id", default=None)
_db_dependency_resolver: Callable[[], Callable[[], Generator[Session, None, None]]] = lambda: get_db


def set_db_dependency_resolver(
    resolver: Callable[[], Callable[[], Generator[Session, None, None]]],
) -> None:
    """Allow FastAPI app to inject dependency_overrides[get_db] for MCP tools."""
    global _db_dependency_resolver
    _db_dependency_resolver = resolver


@contextmanager
def get_mcp_db() -> Generator[Session, None, None]:
    """Open a scoped SQLAlchemy session for an MCP tool call."""
    dep = _db_dependency_resolver()
    gen = dep()
    db = next(gen)
    try:
        yield db
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def get_authenticated_mcp_user(db: Session) -> User:
    """Return the authenticated User bound to the current MCP request."""
    user_id = mcp_current_user_id.get()
    if user_id is None:
        raise ValueError("Authentication required.")
    user = db.get(User, user_id)
    if user is None:
        raise ValueError("Authenticated user not found.")
    return user


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing Bearer JWT authentication on /mcp."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Normalize mounted root path so POST /mcp does not trigger a 307 redirect
        if scope.get("path", "") == "":
            scope = dict(scope)
            scope["path"] = "/"

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth_header = headers.get(b"authorization", b"").decode("latin-1")

        if not auth_header.lower().startswith("bearer "):
            await self._send_unauthorized(send, "Missing Bearer authorization token.")
            return

        token = auth_header[7:].strip()
        if not token:
            await self._send_unauthorized(send, "Empty Bearer authorization token.")
            return

        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
        except (InvalidTokenError, KeyError, TypeError, ValueError):
            await self._send_unauthorized(send, "Invalid or expired Bearer token.")
            return

        with get_mcp_db() as db:
            user = db.get(User, user_id)
            if user is None:
                await self._send_unauthorized(send, "User not found for token.")
                return

        ctx_token = mcp_current_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            mcp_current_user_id.reset(ctx_token)

    @staticmethod
    async def _send_unauthorized(send: Send, detail: str) -> None:
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"www-authenticate", b"Bearer"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
