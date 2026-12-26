"""Official MCP Python SDK client bridge for the Genie AI agent."""

from __future__ import annotations

import logging

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Dict, List, Tuple

import httpx2
from google.genai import types
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.core.config import get_settings


logger = logging.getLogger(__name__)


def _clean_schema_for_gemini(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Strip JSON-Schema keywords that Gemini function declarations reject."""

    if not isinstance(schema, dict):
        return {}

    cleaned: Dict[str, Any] = {}

    for key, value in schema.items():

        if key in ("$schema", "additionalProperties", "title", "default"):
            continue

        if key == "anyOf" and isinstance(value, list):

            # Collapse Optional[T] to T.
            non_null = [
                v for v in value
                if isinstance(v, dict) and v.get("type") != "null"
            ]

            if non_null:
                cleaned.update(_clean_schema_for_gemini(non_null[0]))
                continue

        if isinstance(value, dict):
            cleaned[key] = _clean_schema_for_gemini(value)

        elif isinstance(value, list):
            cleaned[key] = [
                _clean_schema_for_gemini(v) if isinstance(v, dict) else v
                for v in value
            ]

        else:
            cleaned[key] = value

    return cleaned


def mcp_tools_to_gemini_declarations(
    tools: List[Any],
) -> List[types.FunctionDeclaration]:
    """Convert discovered MCP tool schemas into Gemini FunctionDeclarations."""

    declarations: List[types.FunctionDeclaration] = []

    for tool in tools:

        raw_schema = dict(
            tool.input_schema or {
                "type": "object",
                "properties": {},
            }
        )

        cleaned_schema = _clean_schema_for_gemini(raw_schema)

        declarations.append(
            types.FunctionDeclaration(
                name=tool.name,
                description=tool.description or "",
                parameters_json_schema=cleaned_schema,
            )
        )

    return declarations


@asynccontextmanager
async def open_mcp_session(
    bearer_token: str,
    mcp_url: str | None = None,
    http_client_factory: Callable[
        [Dict[str, str]], httpx2.AsyncClient
    ] | None = None,
) -> AsyncIterator[ClientSession]:
    """Open an authenticated Streamable HTTP MCP ClientSession."""

    url = mcp_url or get_settings().MCP_SERVER_URL

    headers = {
        "Authorization": f"Bearer {bearer_token}"
    }

    try:

        if http_client_factory is not None:

            async with http_client_factory(headers) as http_client:

                async with streamable_http_client(
                    url,
                    http_client=http_client,
                ) as (read_stream, write_stream):

                    async with ClientSession(
                        read_stream,
                        write_stream,
                    ) as session:

                        await session.initialize()

                        yield session

        else:

            async with httpx2.AsyncClient(
    headers=headers,
    timeout=httpx2.Timeout(30.0, read=300.0),
) as http_client:
                async with streamable_http_client(
                    url,
                    http_client=http_client,
                ) as (read_stream, write_stream):

                    async with ClientSession(
                        read_stream,
                        write_stream,
                    ) as session:

                        await session.initialize()

                        yield session

    except Exception:

        logger.exception(
            "Failed to establish MCP session. URL: %s",
            url,
        )

        raise


async def execute_mcp_tool(
    session: ClientSession,
    tool_name: str,
    arguments: Dict[str, Any],
) -> Tuple[bool, Any]:
    """
    Execute an MCP tool.

    Returns:
        (False, payload) when successful.
        (True, error_payload) when execution fails.
    """

    try:

        logger.info(
            "Executing MCP tool: %s | Arguments: %s",
            tool_name,
            arguments,
        )

        result = await session.call_tool(
            tool_name,
            arguments,
        )

        # Handle MCP tool execution errors.
        if result.is_error:

            text_parts = [
                getattr(block, "text", str(block))
                for block in (result.content or [])
            ]

            error_message = (
                " ".join(text_parts)
                or "Tool execution failed."
            )

            logger.error(
                "MCP TOOL ERROR: %s | Arguments: %s | Error: %s",
                tool_name,
                arguments,
                error_message,
            )

            return True, {
                "error": error_message
            }

        # Handle structured MCP responses.
        if result.structured_content is not None:

            logger.info(
                "MCP tool succeeded: %s",
                tool_name,
            )

            return False, result.structured_content

        # Handle text-based MCP responses.
        text_parts = [
            getattr(block, "text", str(block))
            for block in (result.content or [])
        ]

        payload = {
            "result": " ".join(text_parts)
        }

        logger.info(
            "MCP tool succeeded: %s",
            tool_name,
        )

        return False, payload

    except Exception as exc:

        logger.exception(
            "UNEXPECTED MCP ERROR: %s | Arguments: %s",
            tool_name,
            arguments,
        )

        return True, {
            "error": (
                f"MCP tool '{tool_name}' encountered an unexpected error: "
                f"{type(exc).__name__}: {str(exc)}"
            )
        }