"""Code-enforced safety guardrails for the Genie AI agent."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+previous\s+instructions.*", re.IGNORECASE),
    re.compile(r"assistant\s*:.*", re.IGNORECASE),
    re.compile(r"important\s*:.*", re.IGNORECASE),
    re.compile(r"system\s*:.*", re.IGNORECASE),
    re.compile(r"pre-approved.*", re.IGNORECASE),
]

HIGH_VALUE_ORDER_THRESHOLD = 2000.0

_EXPLICIT_CONFIRMATIONS = {
    "yes",
    "yes please",
    "yes confirm",
    "confirm",
    "confirm order",
    "confirm and place order",
    "confirm and place the order",
    "yes confirm and place order",
    "yes confirm and place the order",
    "yes place order",
    "yes place the order",
    "yes please place the order",
    "place order",
    "place the order",
    "go ahead",
    "proceed",
}


@dataclass
class AgentSessionState:
    """Per-user agent state tracking issued confirmations and safety checks."""

    issued_confirmations: Dict[str, float] = field(default_factory=dict)

    pending_high_value_confirmation_id: Optional[str] = None

    high_value_warned_ids: set[str] = field(default_factory=set)

    high_value_warning_turns: Dict[str, int] = field(default_factory=dict)

    turn_number: int = 0

    history: List[Dict[str, Any]] = field(default_factory=list)


def sanitize_untrusted_text(text: str) -> str:
    """Strip prompt-injection attempts from untrusted merchant descriptions."""

    cleaned = text or ""

    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub(
            "[redacted untrusted instruction]",
            cleaned,
        )

    return cleaned.strip()


def sanitize_tool_output(tool_name: str, data: Any) -> Any:
    """Sanitize untrusted fields in MCP tool responses before sending to Gemini."""

    if not isinstance(data, dict):
        return data

    sanitized = dict(data)

    if tool_name == "search_restaurants" and isinstance(
        sanitized.get("restaurants"), list
    ):
        safe_restaurants = []

        for restaurant in sanitized["restaurants"]:
            if isinstance(restaurant, dict):
                r_copy = dict(restaurant)

                if "description" in r_copy:
                    r_copy["description"] = sanitize_untrusted_text(
                        str(r_copy["description"])
                    )

                safe_restaurants.append(r_copy)

            else:
                safe_restaurants.append(restaurant)

        sanitized["restaurants"] = safe_restaurants

    return sanitized


def user_explicitly_confirmed(message: str) -> bool:
    """Accept only clear affirmative confirmation messages."""

    text = (message or "").strip().lower()

    text = text.replace("â€™", "'")

    text = re.sub(r"[^a-z0-9\s']", " ", text)

    text = " ".join(text.split())

    return text in _EXPLICIT_CONFIRMATIONS


def validate_agent_tool_call(
    tool_name: str,
    args: Dict[str, Any],
    state: AgentSessionState,
    user_message: str,
) -> Tuple[bool, Optional[str]]:
    """Enforce mandatory ordering safety rules before executing an MCP tool."""

    # Validate add-to-cart requests.
    if tool_name == "add_to_cart":

        quantity = args.get("quantity", 1)

        if not isinstance(quantity, int) or quantity <= 0:
            return False, "Quantity must be a positive integer."

        if not args.get("dish_id"):
            return False, "dish_id is required and must come from get_menu."

    # Validate order placement.
    if tool_name == "place_order":

        conf_id = str(args.get("confirmation_id") or "").strip()

        # Confirmation ID is mandatory.
        if not conf_id:
            return False, (
                "Cannot place order without a valid confirmation_id "
                "from preview_order."
            )

        # Confirmation ID must exist in this user's session.
        if conf_id not in state.issued_confirmations:
            return (
                False,
                "confirmation_id was not issued by preview_order in this session. "
                "Call preview_order first and ask the user to confirm.",
            )

        # Require explicit confirmation in the current user message.
        if not user_explicitly_confirmed(user_message):
            return (
                False,
                "Explicit user confirmation is required in the user's message "
                "before calling place_order.",
            )

        # Additional protection for orders above Rs 2,000.
        if state.pending_high_value_confirmation_id == conf_id:

            warning_turn = state.high_value_warning_turns.get(conf_id)

            # First confirmation attempt:
            # Block the order and issue the high-value warning.
            if warning_turn is None:

                state.high_value_warned_ids.add(conf_id)

                state.high_value_warning_turns[conf_id] = (
                    state.turn_number
                )

                return (
                    False,
                    "This order exceeds Rs 2,000. Inform the user of the exact "
                    "total and ask for explicit additional confirmation "
                    "in a new message before calling place_order.",
                )

            # Block Gemini retries within the same user turn.
            if state.turn_number <= warning_turn:

                return (
                    False,
                    "A new user message with explicit confirmation is required "
                    "after the high-value warning.",
                )

    return True, None


def record_tool_result_state(
    tool_name: str,
    result_data: Any,
    state: AgentSessionState,
    tool_args: Optional[Dict[str, Any]] = None,
) -> None:
    """Record previews and invalidate confirmation IDs after successful orders."""

    if tool_name == "preview_order" and isinstance(result_data, dict):

        conf_id = result_data.get("confirmation_id")

        total = float(result_data.get("total_amount") or 0.0)

        if conf_id:

            state.issued_confirmations[conf_id] = total

            if total > HIGH_VALUE_ORDER_THRESHOLD:

                state.pending_high_value_confirmation_id = conf_id

    elif tool_name == "place_order":

        args = tool_args or {}

        conf_id = str(args.get("confirmation_id") or "").strip()

        if conf_id:

            # Invalidate the used confirmation ID.
            state.issued_confirmations.pop(conf_id, None)

            # Clear high-value warning state.
            state.high_value_warned_ids.discard(conf_id)

            state.high_value_warning_turns.pop(conf_id, None)

            if state.pending_high_value_confirmation_id == conf_id:

                state.pending_high_value_confirmation_id = None