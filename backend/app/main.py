"""FastAPI application entrypoint (database initialization + healthcheck)."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from mcp.server.transport_security import TransportSecuritySettings

from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.chat import router as chat_router
from app.api.eval import router as eval_router
from app.api.offers import router as offers_router
from app.api.orders import router as orders_router
from app.api.payments import router as payments_router
from app.api.profile import router as profile_router
from app.api.restaurants import router as restaurants_router
from app.api.voice import router as voice_router
from app.api.weather import router as weather_router
from app.core.config import get_settings
from app.database.session import get_db, init_db
from app.mcp.auth import MCPBearerAuthMiddleware, set_db_dependency_resolver
from app.mcp.server import mcp_server

settings = get_settings()

_mcp_holder: dict = {"app": None}


_MCP_TRANSPORT_SECURITY = TransportSecuritySettings(
    enable_dns_rebinding_protection=False
)


async def _mcp_dispatcher(scope, receive, send) -> None:
    """Delegate /mcp requests to the active lifespan-managed MCP ASGI app."""
    if _mcp_holder["app"] is None:
        _mcp_holder["app"] = MCPBearerAuthMiddleware(
            mcp_server.streamable_http_app(
                streamable_http_path="/",
                stateless_http=True,
                transport_security=_MCP_TRANSPORT_SECURITY,
            )
        )
    await _mcp_holder["app"](scope, receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database tables and a fresh MCP session manager on startup."""
    init_db()
    mcp_server._session_manager = None
    _mcp_holder["app"] = MCPBearerAuthMiddleware(
        mcp_server.streamable_http_app(
            streamable_http_path="/",
            stateless_http=True,
            transport_security=_MCP_TRANSPORT_SECURITY,
        )
    )
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(payments_router)
app.include_router(eval_router)
app.include_router(chat_router)
app.include_router(weather_router)
app.include_router(offers_router)
app.include_router(voice_router)

# Mount authenticated MCP Streamable HTTP server at /mcp
set_db_dependency_resolver(lambda: app.dependency_overrides.get(get_db, get_db))
app.mount("/mcp", _mcp_dispatcher)


@app.get("/health", tags=["system"])
def healthcheck(db: Session = Depends(get_db)) -> dict[str, str]:
    """Verify API and database connectivity."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "app": settings.APP_NAME}