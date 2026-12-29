
"""Authenticated conversational AI endpoint for the Genie assistant."""

import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.agent.genie import (
    ChatResponse,
    clear_user_session_state,
    run_genie_turn,
)
from app.api.deps import get_current_user
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])
_bearer_scheme = HTTPBearer(auto_error=False)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

    conversation_id: str = Field(
        default="default",
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    )


@router.post("", response_model=ChatResponse)
async def chat_with_genie(
    payload: ChatRequest,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> ChatResponse:

    return await run_genie_turn(
        user=current_user,
        bearer_token=credentials.credentials,
        user_message=payload.message.strip(),
        conversation_id=payload.conversation_id,
    )


def _sse_event(event_type: str, data: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(data, default=str)}\n\n"


def _get_exception_details(exc: BaseException) -> str:
    """Extract nested exceptions from Python ExceptionGroups."""

    if isinstance(exc, BaseExceptionGroup):
        return " | ".join(
            _get_exception_details(child)
            for child in exc.exceptions
        )

    return f"{type(exc).__name__}: {exc}"


@router.post("/stream")
async def stream_chat_with_genie(
    payload: ChatRequest,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:

    async def event_generator() -> AsyncIterator[str]:
        try:
            logger.info(
                "Genie request started. User ID: %s",
                current_user.id,
            )

            result = await run_genie_turn(
                user=current_user,
                bearer_token=credentials.credentials,
                user_message=payload.message.strip(),
                conversation_id=payload.conversation_id,
            )

            logger.info(
                "Genie request completed. Tool calls: %s",
                len(result.tool_calls),
            )

            for tool in result.tool_calls:
                yield _sse_event("tool_call", tool.model_dump())

            words = result.reply.split(" ")
            chunk_size = 8

            for i in range(0, len(words), chunk_size):
                chunk = " ".join(words[i:i + chunk_size])

                if i + chunk_size < len(words):
                    chunk += " "

                yield _sse_event("token", {"text": chunk})

            yield _sse_event(
                "done",
                {
                    "reply": result.reply,
                    "tool_calls": [
                        tool.model_dump()
                        for tool in result.tool_calls
                    ],
                    "confirmation_id": result.confirmation_id,
                    "cards": result.cards,
                },
            )

        except Exception as exc:
            logger.exception(
                "Genie request failed for user ID %s",
                current_user.id,
            )

            detail = _get_exception_details(exc)

            yield _sse_event(
                "error",
                {
                    "detail": detail,
                    "error_type": type(exc).__name__,
                },
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
    )


@router.delete("/history")
def reset_chat_history(
    conversation_id: str = Query(
        default="default",
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    ),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:

    clear_user_session_state(
        current_user.id,
        conversation_id,
    )

    return {"status": "cleared"}
