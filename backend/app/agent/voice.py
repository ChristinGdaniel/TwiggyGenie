"""Gemini Live API bidirectional voice session manager with MCP & shared history."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from typing import Any, Callable, Dict, List, Optional

import httpx2
from fastapi import WebSocket, WebSocketDisconnect
from google.genai import types

from app.agent.genie import (
    MAX_HISTORY_MESSAGES,
    build_system_instruction,
    create_gemini_client,
    get_conversation_lock,
    get_user_session_state,
)
from app.agent.guardrails.safety import (
    record_tool_result_state,
    sanitize_tool_output,
    validate_agent_tool_call,
)
from app.agent.mcp_client import (
    execute_mcp_tool,
    mcp_tools_to_gemini_declarations,
    open_mcp_session,
)
from app.core.config import get_settings
from app.models.user import User, UserProfile

logger = logging.getLogger(__name__)


def detect_script_language(text: str) -> str:
    """Detect English (en), Hindi (hi), or Malayalam (ml) from transcript script."""
    for ch in text or "":
        code = ord(ch)
        if 0x0D00 <= code <= 0x0D7F:
            return "ml"
        if 0x0900 <= code <= 0x097F:
            return "hi"
    return "en"


def build_voice_system_instruction(profile: Optional[UserProfile]) -> str:
    """Extend Genie's standard system instruction with Live Voice rules."""
    base = build_system_instruction(profile)
    return (
        f"{base}\n"
        "LIVE VOICE MODE RULES:\n"
        "- Respond naturally and concisely for spoken conversation.\n"
        "- You support English, Hindi, and Malayalam seamlessly. Automatically detect the "
        "user's language and respond in the same language (switching naturally if they switch).\n"
        "- Never read raw dish IDs or long confirmation hashes aloud unless helpful; summarize "
        "dish names, prices, and totals clearly.\n"
        "- Never bypass preview_order or explicit user confirmation before place_order."
    )


async def _send_ws_json(websocket: WebSocket, payload: Dict[str, Any]) -> None:
    await websocket.send_text(json.dumps(payload, default=str))


async def run_voice_session(
    websocket: WebSocket,
    user: User,
    bearer_token: str,
    *,
    conversation_id: str = "default",
    gemini_client: Any | None = None,
    mcp_url: str | None = None,
    http_client_factory: Callable[[Dict[str, str]], httpx2.AsyncClient] | None = None,
) -> None:
    """Run a bidirectional Gemini Live voice session bridged to MCP and shared history."""
    settings = get_settings()
    client = gemini_client or create_gemini_client()
    resolved_mcp_url = mcp_url or settings.MCP_SERVER_URL
    conv_lock = get_conversation_lock(user.id, conversation_id)

    # Snapshot recent shared history under a short lock (never hold lock for WS lifetime)
    async with conv_lock:
        state = get_user_session_state(user.id, conversation_id)
        history_snapshot = list(state.history[-MAX_HISTORY_MESSAGES:])

    system_instruction = build_voice_system_instruction(user.profile)

    async with open_mcp_session(
        bearer_token=bearer_token,
        mcp_url=resolved_mcp_url,
        http_client_factory=http_client_factory,
    ) as mcp_session:
        tools_result = await mcp_session.list_tools()
        declarations = mcp_tools_to_gemini_declarations(tools_result.tools)
        gemini_tools = [types.Tool(function_declarations=declarations)]

        live_config = types.LiveConnectConfig(
                http_options=types.HttpOptions(api_version="v1beta"),
            response_modalities=["AUDIO"],
            system_instruction=types.Content(
                role="user",
                parts=[types.Part.from_text(text=system_instruction)],
            ),
            tools=gemini_tools,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                interim_transcript_timestamp_enabled=True,
            ),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
                )
            ),
        )

        async with client.aio.live.connect(
            model=settings.GEMINI_LIVE_MODEL,
            config=live_config,
        ) as live_session:
            # Seed prior text/voice turns into the Live session for seamless continuity
            if history_snapshot:
                seed_turns = [
                    types.Content(
                        role="user" if msg["role"] == "user" else "model",
                        parts=[types.Part.from_text(text=msg["text"])],
                    )
                    for msg in history_snapshot
                ]
                await live_session.send_client_content(turns=seed_turns, turn_complete=False)

            await _send_ws_json(
                websocket,
                {
                    "type": "status",
                    "status": "connected",
                    "model": settings.GEMINI_LIVE_MODEL,
                    "conversation_id": conversation_id,
                },
            )

            stop_event = asyncio.Event()
            transcript_state: Dict[str, Any] = {
                "user_buffer": "",
                "user_finalized": False,
                "assistant_buffer": "",
                "last_final_user_text": "",
            }

            async def _finalize_user_transcript_if_needed() -> None:
                text = transcript_state["user_buffer"].strip()
                if text and not transcript_state["user_finalized"]:
                    transcript_state["user_finalized"] = True
                    transcript_state["last_final_user_text"] = text
                    await _send_ws_json(
                        websocket,
                        {
                            "type": "input_transcript",
                            "text": text,
                            "is_final": True,
                            "language": detect_script_language(text),
                        },
                    )

            async def client_to_gemini() -> None:
                window_start = time.monotonic()
                chunk_count = 0

                try:
                    while not stop_event.is_set():
                        raw_msg = await websocket.receive_text()
                        try:
                            data = json.loads(raw_msg)
                        except json.JSONDecodeError:
                            await _send_ws_json(
                                websocket, {"type": "error", "detail": "Invalid JSON message."}
                            )
                            continue

                        msg_type = data.get("type")
                        if msg_type == "audio":
                            # Rate limiting
                            now = time.monotonic()
                            if now - window_start >= 1.0:
                                window_start = now
                                chunk_count = 0
                            chunk_count += 1
                            if chunk_count > settings.VOICE_MAX_CHUNKS_PER_SECOND:
                                await _send_ws_json(
                                    websocket,
                                    {"type": "error", "detail": "Audio rate limit exceeded."},
                                )
                                continue

                            b64_audio = data.get("data")
                            if not isinstance(b64_audio, str) or not b64_audio:
                                continue

                            try:
                                pcm_bytes = base64.b64decode(b64_audio, validate=True)
                            except Exception:
                                await _send_ws_json(
                                    websocket, {"type": "error", "detail": "Invalid base64 audio."}
                                )
                                continue

                            if len(pcm_bytes) > settings.VOICE_MAX_AUDIO_CHUNK_BYTES:
                                await _send_ws_json(
                                    websocket,
                                    {"type": "error", "detail": "Audio chunk exceeds size limit."},
                                )
                                continue

                            # PCM16 mono requires 2-byte alignment
                            if len(pcm_bytes) == 0 or len(pcm_bytes) % 2 != 0:
                                await _send_ws_json(
                                    websocket,
                                    {"type": "error", "detail": "Invalid PCM16 audio frame."},
                                )
                                continue

                            await live_session.send_realtime_input(
                                audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
                            )

                        elif msg_type == "audio_end":
                            await live_session.send_realtime_input(audio_stream_end=True)

                        elif msg_type == "interrupt":
                            await live_session.send_realtime_input(activity_start=types.ActivityStart())
                            await _send_ws_json(websocket, {"type": "interrupted"})

                        elif msg_type == "text":
                            text = str(data.get("text") or "").strip()
                            if text:
                                transcript_state["last_final_user_text"] = text
                                await live_session.send_client_content(
                                    turns=[
                                        types.Content(
                                            role="user",
                                            parts=[types.Part.from_text(text=text)],
                                        )
                                    ],
                                    turn_complete=True,
                                )

                        elif msg_type == "stop":
                            stop_event.set()
                            break

                except WebSocketDisconnect:
                    stop_event.set()
                except Exception as exc:
                    logger.warning("Voice client_to_gemini error for user %s: %s", user.id, exc)
                    stop_event.set()

            async def gemini_to_client() -> None:
                try:
                    async for server_msg in live_session.receive():
                        if stop_event.is_set():
                            break

                        # Handle MCP tool calls from Gemini Live under short conversation lock
                        tool_call = getattr(server_msg, "tool_call", None)
                        if tool_call and getattr(tool_call, "function_calls", None):
                            await _finalize_user_transcript_if_needed()
                            user_utterance = transcript_state["last_final_user_text"]
                            fn_responses: List[types.FunctionResponse] = []
                            issued_conf_id: Optional[str] = None

                            async with conv_lock:
                                state = get_user_session_state(user.id, conversation_id)
                                state.turn_number += 1

                                for fc in tool_call.function_calls:
                                    tool_name = fc.name
                                    args = dict(fc.args or {})

                                    allowed, block_reason = validate_agent_tool_call(
                                        tool_name=tool_name,
                                        args=args,
                                        state=state,
                                        user_message=user_utterance,
                                    )

                                    if not allowed:
                                        payload: Dict[str, Any] = {"error": block_reason}
                                        await _send_ws_json(
                                            websocket,
                                            {
                                                "type": "tool_call",
                                                "tool_name": tool_name,
                                                "arguments": args,
                                                "is_error": True,
                                                "blocked_by_guardrail": True,
                                            },
                                        )
                                    else:
                                        is_error, raw_payload = await execute_mcp_tool(
                                            mcp_session, tool_name, args
                                        )
                                        payload = sanitize_tool_output(tool_name, raw_payload)
                                        if not is_error:
                                            record_tool_result_state(tool_name, payload, state, args)
                                            if (
                                                tool_name == "preview_order"
                                                and isinstance(payload, dict)
                                            ):
                                                issued_conf_id = payload.get("confirmation_id")

                                        await _send_ws_json(
                                            websocket,
                                            {
                                                "type": "tool_call",
                                                "tool_name": tool_name,
                                                "arguments": args,
                                                "is_error": is_error,
                                                "blocked_by_guardrail": False,
                                                "confirmation_id": issued_conf_id,
                                            },
                                        )

                                    fn_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=tool_name,
                                            response=(
                                                payload
                                                if isinstance(payload, dict)
                                                else {"result": payload}
                                            ),
                                        )
                                    )

                            await live_session.send_tool_response(function_responses=fn_responses)
                            continue

                        server_content = getattr(server_msg, "server_content", None)
                        if not server_content:
                            continue

                        if getattr(server_content, "interrupted", False):
                            transcript_state["assistant_buffer"] = ""
                            await _send_ws_json(websocket, {"type": "interrupted"})

                        # User speech transcription
                        in_tx = getattr(server_content, "input_transcription", None)
                        if in_tx and getattr(in_tx, "text", None):
                            if transcript_state["user_finalized"]:
                                transcript_state["user_buffer"] = ""
                                transcript_state["user_finalized"] = False
                            transcript_state["user_buffer"] += in_tx.text
                            is_fin = bool(getattr(in_tx, "finished", False))
                            if is_fin:
                                await _finalize_user_transcript_if_needed()
                            else:
                                await _send_ws_json(
                                    websocket,
                                    {
                                        "type": "input_transcript",
                                        "text": transcript_state["user_buffer"].strip(),
                                        "is_final": False,
                                        "language": detect_script_language(
                                            transcript_state["user_buffer"]
                                        ),
                                    },
                                )

                        # Model audio chunks
                        model_turn = getattr(server_content, "model_turn", None)
                        if model_turn and getattr(model_turn, "parts", None):
                            await _finalize_user_transcript_if_needed()
                            for part in model_turn.parts:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    b64_out = base64.b64encode(inline.data).decode("ascii")
                                    await _send_ws_json(
                                        websocket,
                                        {
                                            "type": "audio",
                                            "data": b64_out,
                                            "sample_rate": 24000,
                                        },
                                    )

                        # Model speech transcription
                        out_tx = getattr(server_content, "output_transcription", None)
                        if out_tx and getattr(out_tx, "text", None):
                            await _finalize_user_transcript_if_needed()
                            transcript_state["assistant_buffer"] += out_tx.text
                            await _send_ws_json(
                                websocket,
                                {
                                    "type": "output_transcript",
                                    "text": transcript_state["assistant_buffer"].strip(),
                                    "is_final": False,
                                    "language": detect_script_language(
                                        transcript_state["assistant_buffer"]
                                    ),
                                },
                            )

                        if getattr(server_content, "turn_complete", False):
                            await _finalize_user_transcript_if_needed()
                            final_user = transcript_state["user_buffer"].strip()
                            final_assistant = transcript_state["assistant_buffer"].strip()

                            if final_assistant:
                                await _send_ws_json(
                                    websocket,
                                    {
                                        "type": "output_transcript",
                                        "text": final_assistant,
                                        "is_final": True,
                                        "language": detect_script_language(final_assistant),
                                    },
                                )

                            # Mutate shared conversation history under short lock
                            if final_user or final_assistant:
                                async with conv_lock:
                                    state = get_user_session_state(user.id, conversation_id)
                                    if final_user:
                                        state.history.append({"role": "user", "text": final_user})
                                    if final_assistant:
                                        state.history.append(
                                            {"role": "model", "text": final_assistant}
                                        )

                            transcript_state["user_buffer"] = ""
                            transcript_state["user_finalized"] = False
                            transcript_state["assistant_buffer"] = ""
                            await _send_ws_json(websocket, {"type": "turn_complete"})

                except WebSocketDisconnect:
                    stop_event.set()
                except Exception as exc:
                    logger.warning("Voice gemini_to_client error for user %s: %s", user.id, exc)
                    if not stop_event.is_set():
                        try:
                            await _send_ws_json(
                                websocket, {"type": "error", "detail": f"Voice session error: {exc}"}
                            )
                        except Exception:
                            pass
                    stop_event.set()

            await asyncio.gather(client_to_gemini(), gemini_to_client())
