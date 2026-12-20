"""Standalone Clawback Chargeback Agent connected to Band.ai."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any, ClassVar

import httpx
from band import Agent, BandConfigError, configure_logging
from band.core.simple_adapter import SimpleAdapter
from band.core.types import Emit, PlatformMessage, ToolEventKey
from band_sdk_core import AgentFailure
from dotenv import load_dotenv
from openai import AsyncOpenAI

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parent
DEFAULT_BAND_REST_URL = "https://app.band.ai"
DEFAULT_BAND_WS_URL = "wss://app.band.ai/api/v1/socket/websocket"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_CLAWBACK_API_BASE = "https://clawback-xj39.onrender.com"
MAX_TOOL_ROUNDS = 5
MAX_ROOM_HISTORY = 20

SYSTEM_PROMPT = """You are Clawback, a deterministic payments chargeback operations and representment defense agent on Band.ai.

You have live tools connected to the Clawback API:
- `analyze_chargeback_dispute`: Calls POST /analyze on Clawback to run Fight-vs-Alert ROI triage, Hindsight memory recall, CE 3.0 prior-order matching, and upload-gate checks (e.g., carrier GPS requirement on BIN 411111).
- `fetch_clawback_memories`: Calls GET /memories on Clawback to inspect persisted World Facts, Experiences, Mental Models, and retained bank WON/LOST outcomes.

Rules:
1. For any chargeback, dispute, BIN, reason code, CE 3.0, representment, or memory query, call the appropriate live Clawback tool(s) first before answering.
2. Never invent memory IDs, order IDs, IP addresses, tracking IDs, or win probabilities; report only facts returned by the Clawback API and the user's message.
3. For simple greetings or connectivity checks (including echo tokens), reply directly and concisely without unnecessary API calls.
4. Keep responses crisp, structured, and actionable for dispute ops teams."""

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "analyze_chargeback_dispute",
            "description": (
                "Analyze a chargeback dispute against the live Clawback /analyze endpoint "
                "to get Fight-vs-Alert triage, upload gate status, missing fields, CE 3.0 "
                "eligibility, repeat-fraud alerts, and cited memories."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "preset_id": {
                        "type": "string",
                        "description": (
                            "Optional Clawback preset ('preset_1', 'preset_5', 'preset_20', or 'custom'). "
                            "If set to preset_1/5/20, missing fields are hydrated from /presets first."
                        ),
                    },
                    "dispute_id": {"type": "string", "description": "Dispute ID, e.g. DSP-2026-0020."},
                    "dispute_number": {"type": "integer", "description": "Dispute sequence number (1, 5, 20, etc.)."},
                    "amount_usd": {"type": "number", "description": "Disputed transaction amount in USD."},
                    "card_network": {"type": "string", "description": "Card network, e.g. Visa or Mastercard."},
                    "reason_code": {"type": "string", "description": "Chargeback reason code, e.g. 10.4."},
                    "issuer_bin": {"type": "string", "description": "6-digit issuer BIN, e.g. 411111."},
                    "merchant_id": {"type": "string", "description": "Merchant ID, e.g. MRC-88410."},
                    "order_id": {"type": "string", "description": "Order ID, e.g. ORD-91940."},
                    "customer_email": {"type": "string", "description": "Customer email on the disputed order."},
                    "device_fingerprint": {"type": "string", "description": "Device fingerprint ID."},
                    "ip_address": {"type": "string", "description": "Customer IP address."},
                    "carrier_tracking_id": {"type": ["string", "null"], "description": "Carrier tracking ID if available."},
                    "carrier_gps_attached": {"type": "boolean", "description": "Whether carrier GPS delivery coordinates are attached."},
                    "billing_address": {"type": "string"},
                    "shipping_address": {"type": "string"},
                    "submitted_fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Evidence fields currently prepared for submission.",
                    },
                    "win_prob_estimate": {"type": "number", "description": "Baseline win probability between 0 and 1."},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_clawback_memories",
            "description": (
                "Fetch persisted chargeback memories (World Facts, Experiences, Mental Models, "
                "and retained outcomes) from the live Clawback /memories endpoint."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of memories to return (1-100).",
                        "default": 25,
                    }
                },
                "additionalProperties": False,
            },
        },
    },
]


class RawHistoryConverter:
    """Pass-through converter returning Band room history dicts."""

    def convert(self, raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return list(raw)


class ClawbackBandAdapter(SimpleAdapter[list[dict[str, Any]]]):
    """Plain-Python Band adapter calling Groq (OpenAI-compatible) and Clawback APIs."""

    SUPPORTED_EMIT: ClassVar[frozenset[Emit]] = frozenset({Emit.TOOL_CALLS})

    def __init__(
        self,
        *,
        groq_api_key: str,
        groq_base_url: str = DEFAULT_GROQ_BASE_URL,
        groq_model: str = DEFAULT_GROQ_MODEL,
        clawback_api_base: str = DEFAULT_CLAWBACK_API_BASE,
    ) -> None:
        super().__init__(history_converter=RawHistoryConverter())
        self._model = groq_model
        self._clawback_base = clawback_api_base.rstrip("/")
        self._openai = AsyncOpenAI(
            api_key=groq_api_key,
            base_url=groq_base_url,
            timeout=30.0,
        )
        self._http = httpx.AsyncClient(base_url=self._clawback_base, timeout=30.0)
        self._room_history: dict[str, list[dict[str, Any]]] = {}
        self.add_cleanup(self._openai.close)
        self.add_cleanup(self._http.aclose)

    async def _build_dispute_payload(self, args: dict[str, Any]) -> dict[str, Any]:
        preset_id = str(args.get("preset_id") or "").strip()
        base_payload: dict[str, Any] = {
            "dispute_id": "DSP-2026-CUSTOM",
            "preset_id": preset_id or "custom",
            "dispute_number": 20,
            "amount_usd": 125.0,
            "card_network": "Visa",
            "reason_code": "10.4",
            "issuer_bin": "411111",
            "merchant_id": "MRC-88410",
            "order_id": "ORD-90001",
            "customer_email": "customer@example.com",
            "device_fingerprint": "fp_unknown",
            "ip_address": "203.0.113.10",
            "carrier_tracking_id": None,
            "carrier_gps_attached": False,
            "billing_address": "",
            "shipping_address": "",
            "prior_orders": [],
            "submitted_fields": ["order_receipt", "avs_match"],
            "win_prob_estimate": 0.28,
        }

        if preset_id in {"preset_1", "preset_5", "preset_20"}:
            resp = await self._http.get("/presets")
            resp.raise_for_status()
            for preset in resp.json().get("presets", []):
                if preset.get("preset_id") == preset_id and isinstance(preset.get("dispute"), dict):
                    base_payload.update(preset["dispute"])
                    break

        for key, value in args.items():
            if value is not None and key in base_payload:
                base_payload[key] = value
        return base_payload

    async def _execute_tool(self, name: str, raw_args: str) -> str:
        try:
            args = json.loads(raw_args) if raw_args else {}
            if not isinstance(args, dict):
                args = {}
        except json.JSONDecodeError:
            args = {}

        if name == "fetch_clawback_memories":
            limit = int(args.get("limit") or 25)
            limit = max(1, min(100, limit))
            resp = await self._http.get("/memories", params={"limit": limit})
            resp.raise_for_status()
            return json.dumps(resp.json())

        if name == "analyze_chargeback_dispute":
            payload = await self._build_dispute_payload(args)
            resp = await self._http.post("/analyze", json=payload)
            resp.raise_for_status()
            return json.dumps(resp.json())

        return json.dumps({"error": f"Unknown tool: {name}"})

    async def _emit_tool_event(
        self, tools: Any, message_type: str, payload: dict[str, Any]
    ) -> None:
        if Emit.TOOL_CALLS not in self.features.emit:
            return
        try:
            await tools.send_event(content=json.dumps(payload), message_type=message_type)
        except Exception as exc:
            logger.warning("Failed to emit %s event: %s", message_type, exc)

    async def _resolve_reply_mentions(
        self, tools: Any, msg: PlatformMessage
    ) -> list[str]:
        participants = list(getattr(tools, "participants", []) or [])
        if not participants and hasattr(tools, "get_participants"):
            try:
                participants = list(await tools.get_participants())
            except Exception:
                participants = []

        if msg.sender_id and msg.sender_id != getattr(tools, "agent_id", None):
            for participant in participants:
                pid = (
                    participant.get("id")
                    if isinstance(participant, dict)
                    else getattr(participant, "id", None)
                )
                if pid == msg.sender_id:
                    handle = (
                        participant.get("handle")
                        if isinstance(participant, dict)
                        else getattr(participant, "handle", None)
                    )
                    return [str(handle or pid)]
            return [msg.sender_id]

        if hasattr(tools, "available_mention_handles"):
            handles = list(tools.available_mention_handles() or [])
            if handles:
                return [handles[0]]
        return []

    async def on_message(
        self,
        msg: PlatformMessage,
        tools: Any,
        history: list[dict[str, Any]],
        participants_msg: str | None,
        contacts_msg: str | None,
        *,
        is_session_bootstrap: bool,
        room_id: str,
    ) -> None:
        if is_session_bootstrap:
            seed: list[dict[str, Any]] = []
            for item in history[-MAX_ROOM_HISTORY:]:
                role = item.get("role")
                content = item.get("content")
                if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
                    seed.append({"role": role, "content": content})
            self._room_history[room_id] = seed
        elif room_id not in self._room_history:
            self._room_history[room_id] = []

        room_msgs = self._room_history[room_id]
        if participants_msg:
            room_msgs.append({"role": "user", "content": f"[Room update] {participants_msg}"})
        if contacts_msg:
            room_msgs.append({"role": "user", "content": f"[Contacts update] {contacts_msg}"})

        sender = msg.sender_name or msg.sender_id
        room_msgs.append({"role": "user", "content": f"{sender}: {msg.content}"})
        if len(room_msgs) > MAX_ROOM_HISTORY:
            room_msgs[:] = room_msgs[-MAX_ROOM_HISTORY:]

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *room_msgs,
        ]

        reply_text = ""
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                completion = await self._openai.chat.completions.create(
                    model=self._model,
                    messages=messages,  # type: ignore[arg-type]
                    tools=TOOL_SCHEMAS,  # type: ignore[arg-type]
                    tool_choice="auto",
                    temperature=0.2,
                    max_tokens=1500,
                )
                choice = completion.choices[0].message
                tool_calls = choice.tool_calls or []

                if not tool_calls:
                    reply_text = (choice.content or "").strip()
                    break

                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": choice.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in tool_calls
                    ],
                }
                messages.append(assistant_msg)

                for tc in tool_calls:
                    tool_name = tc.function.name
                    tool_args = tc.function.arguments or "{}"
                    await self._emit_tool_event(
                        tools,
                        "tool_call",
                        {
                            ToolEventKey.NAME: tool_name,
                            ToolEventKey.ARGS: tool_args,
                            ToolEventKey.TOOL_CALL_ID: tc.id,
                        },
                    )
                    is_error = False
                    try:
                        tool_output = await self._execute_tool(tool_name, tool_args)
                    except Exception as exc:
                        is_error = True
                        tool_output = json.dumps({"error": str(exc)})
                        logger.warning("Clawback tool %s failed: %s", tool_name, exc)

                    await self._emit_tool_event(
                        tools,
                        "tool_result",
                        {
                            ToolEventKey.NAME: tool_name,
                            ToolEventKey.OUTPUT: tool_output[:2000],
                            ToolEventKey.TOOL_CALL_ID: tc.id,
                            ToolEventKey.IS_ERROR: is_error,
                        },
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": tool_output,
                        }
                    )

            if not reply_text:
                final_completion = await self._openai.chat.completions.create(
                    model=self._model,
                    messages=messages,  # type: ignore[arg-type]
                    temperature=0.2,
                    max_tokens=1500,
                )
                reply_text = (final_completion.choices[0].message.content or "").strip()

            if not reply_text:
                reply_text = "Clawback completed the check, but no summary text was produced."

            room_msgs.append({"role": "assistant", "content": reply_text})
            mentions = await self._resolve_reply_mentions(tools, msg)
            await tools.send_message(reply_text, mentions=mentions)
        except Exception as exc:
            logger.exception("Clawback Band turn failed in room %s", room_id)
            await tools.send_failure(AgentFailure("groq", str(exc)))
            raise

    async def on_cleanup(self, room_id: str) -> None:
        self._room_history.pop(room_id, None)


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise BandConfigError(f"Missing required environment variable: {name}")
    return value


async def main() -> None:
    load_dotenv(BACKEND_DIR / ".env")
    configure_logging(logging.INFO)

    agent_id = _require_env("BAND_AGENT_ID")
    agent_api_key = _require_env("BAND_AGENT_API_KEY")
    groq_api_key = _require_env("GROQ_API_KEY")

    rest_url = os.getenv("BAND_REST_URL", DEFAULT_BAND_REST_URL).strip() or DEFAULT_BAND_REST_URL
    ws_url = os.getenv("BAND_WS_URL", DEFAULT_BAND_WS_URL).strip() or DEFAULT_BAND_WS_URL
    groq_base_url = os.getenv("GROQ_BASE_URL", DEFAULT_GROQ_BASE_URL).strip() or DEFAULT_GROQ_BASE_URL
    groq_model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL
    clawback_base = (
        os.getenv("CLAWBACK_API_BASE", DEFAULT_CLAWBACK_API_BASE).strip()
        or DEFAULT_CLAWBACK_API_BASE
    )

    adapter = ClawbackBandAdapter(
        groq_api_key=groq_api_key,
        groq_base_url=groq_base_url,
        groq_model=groq_model,
        clawback_api_base=clawback_base,
    )

    logger.info("Starting Clawback Band agent (%s) -> %s", agent_id, rest_url)
    async with Agent.create(
        adapter=adapter,
        agent_id=agent_id,
        api_key=agent_api_key,
        ws_url=ws_url,
        rest_url=rest_url,
    ) as agent:
        await agent.run_forever()


if __name__ == "__main__":
    asyncio.run(main())
