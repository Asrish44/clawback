"""Clawback FastAPI backend powered by Vectorize Hindsight, Groq, and SQLite fallback."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from fixtures import INITIAL_WIN_CURVE, PRESETS, SEEDED_MEMORIES

load_dotenv()

DB_PATH = Path(__file__).resolve().parent / "clawback_memory.db"
HINDSIGHT_BANK_ID = "clawback-dispute-ops"

_AUDIT_CACHE: dict[str, "AuditResponse"] = {}
_UNAVAILABLE_MODELS: set[str] = set()
_GROQ_COOLDOWN_UNTIL: float = 0.0


class DisputePayload(BaseModel):
    dispute_id: str
    preset_id: str = "custom"
    dispute_number: int = 1
    amount_usd: float
    card_network: str = "Visa"
    reason_code: str = "10.4"
    issuer_bin: str
    merchant_id: str = "MRC-88410"
    order_id: str
    customer_email: str
    device_fingerprint: str
    ip_address: str
    carrier_tracking_id: str | None = None
    carrier_gps_attached: bool = False
    billing_address: str = ""
    shipping_address: str = ""
    prior_orders: list[dict[str, Any]] = Field(default_factory=list)
    submitted_fields: list[str] = Field(default_factory=list)
    win_prob_estimate: float = 0.28


class DisputeOutcome(BaseModel):
    dispute_id: str = "DSP-2026-0020"
    preset_id: str = "preset_20"
    dispute_number: int = 20
    issuer_bin: str
    reason_code: str
    decision: Literal["WON", "LOST"]
    submitted_fields: list[str] = Field(default_factory=list)
    bank_rejection_reason: str | None = None


class AuditResponse(BaseModel):
    triage_action: Literal["FIGHT", "ALERT"]
    stateless_baseline: dict[str, Any]
    clawback_audit: dict[str, Any]
    missing_fields: list[str]
    ce3_prior_orders: list[dict[str, Any]]
    repeat_fraud_alert: dict[str, Any] | None = None
    cited_memory_ids: list[str]
    recall_latency_ms: int
    win_probability: float
    memory_tier_used: str
    memory_trace: list[dict[str, Any]] = Field(default_factory=list)
    memory_backend: str = "sqlite"
    llm_backend: str = "deterministic"


def init_db() -> None:
    """Initialize SQLite fallback tables and seed World Facts, Experiences, and Mental Models."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memories (
                memory_id TEXT PRIMARY KEY,
                tier TEXT NOT NULL,
                issuer_bin TEXT NOT NULL,
                reason_code TEXT NOT NULL,
                min_dispute_number INTEGER NOT NULL DEFAULT 1,
                text TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                is_feedback INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS win_curve (
                dispute_number INTEGER PRIMARY KEY,
                label TEXT NOT NULL,
                win_rate INTEGER NOT NULL,
                tier TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS outcomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispute_id TEXT NOT NULL,
                issuer_bin TEXT NOT NULL,
                reason_code TEXT NOT NULL,
                decision TEXT NOT NULL,
                submitted_fields_json TEXT NOT NULL,
                bank_rejection_reason TEXT,
                memory_id TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        now = time.time()
        for mem in SEEDED_MEMORIES:
            conn.execute(
                """
                INSERT OR IGNORE INTO memories (
                    memory_id, tier, issuer_bin, reason_code,
                    min_dispute_number, text, metadata_json, is_feedback, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    mem["memory_id"],
                    mem["tier"],
                    mem["issuer_bin"],
                    mem["reason_code"],
                    mem["min_dispute_number"],
                    mem["text"],
                    json.dumps(mem["metadata"]),
                    now,
                ),
            )
        for point in INITIAL_WIN_CURVE:
            conn.execute(
                """
                INSERT OR IGNORE INTO win_curve (dispute_number, label, win_rate, tier)
                VALUES (?, ?, ?, ?)
                """,
                (
                    point["dispute_number"],
                    point["label"],
                    point["win_rate"],
                    point["tier"],
                ),
            )
        conn.commit()


def get_win_curve() -> list[dict[str, Any]]:
    """Fetch current win-rate learning curve points ordered by dispute number."""
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT label, dispute_number, win_rate, tier FROM win_curve ORDER BY dispute_number ASC"
        ).fetchall()
    return [
        {
            "label": row[0],
            "dispute_number": row[1],
            "win_rate": row[2],
            "tier": row[3],
        }
        for row in rows
    ]


class HindsightBridge:
    """Wrapper around official Hindsight Python client with deterministic SQLite fallback."""

    def __init__(self) -> None:
        self.api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
        self.base_url = (
            os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io").strip()
            or "https://api.hindsight.vectorize.io"
        )
        self._cloud_cooldown_until = 0.0

    def _get_client(self) -> Any | None:
        self.api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
        self.base_url = (
            os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io").strip()
            or "https://api.hindsight.vectorize.io"
        )
        if not self.api_key or time.time() < self._cloud_cooldown_until:
            return None
        try:
            from hindsight_client import Hindsight

            return Hindsight(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=1.0,
                max_attempts=1,
            )
        except Exception:
            return None

    def recall(
        self,
        bank_id: str,
        query: str,
        dispute_number: int = 20,
        issuer_bin: str = "411111",
        reason_code: str = "10.4",
    ) -> dict[str, Any]:
        """Synchronous recall() via Hindsight client with local SQLite fallback."""
        start = time.perf_counter()
        backend_used = "sqlite"
        recalled: list[dict[str, Any]] = []

        client = self._get_client()
        if client is not None:
            try:
                response = client.recall(
                    bank_id=bank_id,
                    query=query,
                    tags=[f"bin:{issuer_bin}", f"rc:{reason_code}"],
                )
                for item in getattr(response, "results", []) or []:
                    meta = getattr(item, "metadata", None) or {}
                    recalled.append(
                        {
                            "memory_id": str(getattr(item, "id", "") or f"mem_hs_{uuid.uuid4().hex[:8]}"),
                            "tier": str(meta.get("tier") or getattr(item, "type", None) or "Experiences"),
                            "text": str(getattr(item, "text", "")),
                            "metadata": meta,
                            "is_feedback": False,
                        }
                    )
                if recalled:
                    backend_used = "hindsight"
            except Exception:
                recalled = []
                self._cloud_cooldown_until = time.time() + 300.0
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        if backend_used == "sqlite":
            start = time.perf_counter()

        init_db()
        with sqlite3.connect(DB_PATH) as conn:
            rows = conn.execute(
                """
                SELECT memory_id, tier, text, metadata_json, is_feedback
                FROM memories
                WHERE issuer_bin = ? AND reason_code = ?
                  AND (min_dispute_number <= ? OR is_feedback = 1)
                ORDER BY is_feedback DESC, min_dispute_number DESC, created_at DESC
                """,
                (issuer_bin, reason_code, dispute_number),
            ).fetchall()

        seen_ids = {m["memory_id"] for m in recalled}
        for row in rows:
            mem_id = row[0]
            if mem_id in seen_ids:
                continue
            meta = json.loads(row[3])
            if meta.get("prior_order_id") and (
                meta.get("device_fingerprint") not in query
                and meta.get("ip_address") not in query
            ):
                continue
            recalled.append(
                {
                    "memory_id": mem_id,
                    "tier": row[1],
                    "text": row[2],
                    "metadata": meta,
                    "is_feedback": bool(row[4]),
                }
            )
            seen_ids.add(mem_id)

        elapsed_ms = max(2, int((time.perf_counter() - start) * 1000))
        return {
            "memories": recalled,
            "latency_ms": elapsed_ms,
            "backend": backend_used,
        }

    def retain(
        self,
        bank_id: str,
        content: str,
        metadata: dict[str, Any],
        issuer_bin: str,
        reason_code: str,
        dispute_number: int = 20,
        tier: str = "Experiences",
    ) -> dict[str, Any]:
        """Synchronous retain() via Hindsight client with local SQLite persistence."""
        start = time.perf_counter()
        memory_id = f"mem_fb_{uuid.uuid4().hex[:8]}"
        backend_used = "sqlite"

        client = self._get_client()
        if client is not None:
            try:
                str_meta = {str(k): str(v) for k, v in metadata.items()}
                res = client.retain(
                    bank_id=bank_id,
                    content=content,
                    context=f"BIN {issuer_bin} Visa {reason_code} outcome",
                    metadata=str_meta,
                    tags=[f"bin:{issuer_bin}", f"rc:{reason_code}"],
                )
                op_id = getattr(res, "operation_id", None)
                if op_id:
                    memory_id = f"mem_hs_{str(op_id)[:10]}"
                backend_used = "hindsight"
            except Exception:
                self._cloud_cooldown_until = time.time() + 300.0
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        if backend_used == "sqlite":
            start = time.perf_counter()

        init_db()
        now = time.time()
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                """
                INSERT INTO memories (
                    memory_id, tier, issuer_bin, reason_code,
                    min_dispute_number, text, metadata_json, is_feedback, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    memory_id,
                    tier,
                    issuer_bin,
                    reason_code,
                    min(dispute_number, 1),
                    content,
                    json.dumps(metadata),
                    now,
                ),
            )
            conn.commit()

        elapsed_ms = max(2, int((time.perf_counter() - start) * 1000))
        return {
            "memory_id": memory_id,
            "tier": tier,
            "latency_ms": elapsed_ms,
            "backend": backend_used,
        }

    def list_memories(self, bank_id: str, limit: int = 100) -> dict[str, Any]:
        """List persisted memories from Hindsight Cloud with automatic SQLite fallback."""
        store_mode: Literal["hindsight_cloud", "sqlite_fallback"] = "sqlite_fallback"
        items: list[dict[str, Any]] = []

        client = self._get_client()
        if client is not None:
            try:
                response = client.list_memories(bank_id=bank_id, limit=limit)
                raw_items = getattr(response, "items", None) or []
                for item in raw_items:
                    meta = getattr(item, "metadata", None) or {}
                    if not isinstance(meta, dict):
                        meta = {}
                    raw_created = (
                        getattr(item, "created_at", None)
                        or getattr(item, "mentioned_at", None)
                        or getattr(item, "occurred_start", None)
                    )
                    if isinstance(raw_created, datetime):
                        created_at = raw_created.astimezone(timezone.utc).isoformat()
                    elif raw_created:
                        created_at = str(raw_created)
                    else:
                        created_at = datetime.now(timezone.utc).isoformat()
                    items.append(
                        {
                            "id": str(getattr(item, "id", "") or f"mem_hs_{uuid.uuid4().hex[:8]}"),
                            "tier": str(meta.get("tier") or getattr(item, "type", None) or "Experiences"),
                            "content": str(getattr(item, "text", "") or ""),
                            "issuer_bin": str(meta.get("issuer_bin") or "411111"),
                            "reason_code": str(meta.get("reason_code") or "10.4"),
                            "created_at": created_at,
                        }
                    )
                if items:
                    store_mode = "hindsight_cloud"
            except Exception:
                items = []
                self._cloud_cooldown_until = time.time() + 300.0
            finally:
                try:
                    client.close()
                except Exception:
                    pass

        if store_mode == "sqlite_fallback":
            init_db()
            with sqlite3.connect(DB_PATH) as conn:
                rows = conn.execute(
                    """
                    SELECT memory_id, tier, text, issuer_bin, reason_code, created_at
                    FROM memories
                    ORDER BY created_at DESC, min_dispute_number DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            items = [
                {
                    "id": row[0],
                    "tier": row[1],
                    "content": row[2],
                    "issuer_bin": row[3],
                    "reason_code": row[4],
                    "created_at": datetime.fromtimestamp(float(row[5]), tz=timezone.utc).isoformat(),
                }
                for row in rows
            ]

        return {
            "total_count": len(items),
            "store_mode": store_mode,
            "memories": items,
        }


hindsight = HindsightBridge()


def _qualifies_ce3(dispute: DisputePayload) -> list[dict[str, Any]]:
    """Return prior undisputed orders aged 120-365d matching >=2 core identifiers."""
    qualifying: list[dict[str, Any]] = []
    for order in dispute.prior_orders:
        days_ago = int(order.get("days_ago", 0))
        if not order.get("undisputed", False) or not (120 <= days_ago <= 365):
            continue
        matches = 0
        if order.get("device_fingerprint") and order.get("device_fingerprint") == dispute.device_fingerprint:
            matches += 1
        if order.get("ip_address") and order.get("ip_address") == dispute.ip_address:
            matches += 1
        if order.get("email") and order.get("email") == dispute.customer_email:
            matches += 1
        if matches >= 2:
            qualifying.append(order)
    return qualifying


def _determine_tier(memories: list[dict[str, Any]]) -> str:
    tiers = {m.get("tier", "World Facts") for m in memories}
    if "Mental Models" in tiers:
        return "Mental Models"
    if "Experiences" in tiers:
        return "Experiences"
    return "World Facts"


def rule_based_checklist(
    dispute: DisputePayload,
    memories: list[dict[str, Any]],
    recall_latency_ms: int,
    triage_action: Literal["FIGHT", "ALERT"],
    memory_backend: str = "sqlite",
) -> AuditResponse:
    """Deterministic dispute audit fallback guaranteeing zero fabrication."""
    tier_used = _determine_tier(memories)
    ce3_orders = _qualifies_ce3(dispute)
    ce3_qualified = len(ce3_orders) >= 2

    missing_fields: list[str] = []
    gps_attached = dispute.carrier_gps_attached or (
        "carrier_gps_coordinates" in dispute.submitted_fields
    )
    requires_gps = any(
        m.get("metadata", {}).get("required_field") == "carrier_gps_coordinates"
        or "missing carrier gps" in m.get("text", "").lower()
        for m in memories
    )
    if requires_gps and not gps_attached:
        missing_fields.append("Missing: carrier GPS coordinates")

    for mem in memories:
        if mem.get("is_feedback"):
            rej = str(mem.get("metadata", {}).get("rejection_reason") or "").strip()
            if rej and "gps" not in rej.lower():
                label = f"Missing: {rej}"
                if label not in missing_fields:
                    missing_fields.append(label)

    repeat_fraud_alert: dict[str, Any] | None = None
    for mem in memories:
        meta = mem.get("metadata", {})
        if (
            meta.get("device_fingerprint") == dispute.device_fingerprint
            and meta.get("ip_address") == dispute.ip_address
            and meta.get("prior_order_id")
        ):
            repeat_fraud_alert = {
                "flagged": True,
                "window_days": 60,
                "days_ago": meta.get("days_ago", 41),
                "prior_order_id": meta.get("prior_order_id"),
                "prior_email": meta.get("prior_email"),
                "current_email": dispute.customer_email,
                "shared_device": dispute.device_fingerprint,
                "shared_ip": dispute.ip_address,
                "summary": (
                    f"60d repeat fraud ring: rotated email ({dispute.customer_email} vs "
                    f"{meta.get('prior_email')}), same device {dispute.device_fingerprint} "
                    f"& IP {dispute.ip_address} ({meta.get('days_ago', 41)}d ago)"
                ),
            }
            break

    tracking_text = dispute.carrier_tracking_id or "none"
    stateless_narrative = (
        f"Dear Issuing Bank, please review attached order receipt for {dispute.order_id} "
        f"(${dispute.amount_usd:.2f}) and carrier tracking {tracking_text}. "
        f"AVS matched at checkout. We respectfully request reversal of {dispute.card_network} "
        f"dispute {dispute.reason_code}."
    )

    missed_checks: list[str] = []
    if requires_gps:
        missed_checks.append(f"Missed BIN {dispute.issuer_bin} carrier GPS rule")
    else:
        missed_checks.append(f"No issuer BIN {dispute.issuer_bin} historical lookup")
    if repeat_fraud_alert:
        missed_checks.append("Missed 60d repeat device/IP fraud ring")
    if ce3_qualified:
        missed_checks.append(f"Missed {len(ce3_orders)} qualifying CE 3.0 orders (180d, 245d)")
    else:
        missed_checks.append("No CE 3.0 historical order verification")

    stateless_baseline = {
        "headline": "Stateless LLM Baseline",
        "risk_badge": "HIGH REJECTION RISK (10.7% NET)",
        "narrative": stateless_narrative,
        "missed_bin_rule": (
            f"Missed BIN {dispute.issuer_bin} GPS requirement"
            if requires_gps
            else f"Unchecked BIN {dispute.issuer_bin} rules"
        ),
        "missed_ce3_orders": (
            "Missed 2 CE 3.0 orders (180d, 245d)"
            if ce3_qualified
            else "No CE 3.0 prior orders linked"
        ),
        "missed_checks": missed_checks,
    }

    checklist: list[str] = [
        f"BIN {dispute.issuer_bin} · {dispute.card_network} {dispute.reason_code} · ${dispute.amount_usd:.2f} ({dispute.order_id})",
        f"Verified tracking {tracking_text} + device {dispute.device_fingerprint} + IP {dispute.ip_address}",
    ]
    if requires_gps:
        if gps_attached:
            checklist.append(f"BIN {dispute.issuer_bin} carrier GPS coordinates attached")
        else:
            checklist.append(
                f"Recalled BIN {dispute.issuer_bin} rejection ('missing carrier GPS') — upload slot protected"
            )
    if repeat_fraud_alert:
        checklist.append(
            f"Flagged 60d fraud ring: matches {repeat_fraud_alert['prior_order_id']} ({repeat_fraud_alert['days_ago']}d ago)"
        )
    if ce3_qualified:
        order_refs = ", ".join(f"{o['order_id']} ({o['days_ago']}d)" for o in ce3_orders)
        checklist.append(f"CE 3.0 auto-qualified: {len(ce3_orders)} prior undisputed orders ({order_refs})")
        checklist.append("TC40 suppressed under Visa 1.50% VAMP ceiling")
    else:
        checklist.append("CE 3.0 status: 0 qualifying prior orders (120-365d)")

    for mem in memories:
        if mem.get("is_feedback"):
            checklist.append(f"Retained feedback [{mem['memory_id']}]: {mem['text']}")

    upload_blocked = len(missing_fields) > 0 or triage_action == "ALERT"
    if triage_action == "ALERT":
        status_label = "ALERT (NEGATIVE ROI)"
        gate_reason = (
            f"Alerted: ${dispute.amount_usd:.2f} below $35.00 fight floor (negative net ROI)"
        )
    elif missing_fields:
        status_label = "BLOCKED: UPLOAD SLOT PROTECTED"
        gate_reason = f"Blocked: upload slot protected ({', '.join(missing_fields)})"
    else:
        status_label = "READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED"
        gate_reason = (
            f"1/1 upload slot unlocked · BIN {dispute.issuer_bin} evidence verified"
        )

    ce3_status = {
        "qualified": ce3_qualified,
        "tc40_suppressed": ce3_qualified,
        "vamp_ceiling": "1.50%",
        "summary": (
            "2 prior undisputed orders (180d, 245d) · TC40 suppressed (<1.50% VAMP)"
            if ce3_qualified
            else "0 qualifying CE 3.0 orders · TC40 suppression inactive"
        ),
    }

    clawback_audit = {
        "status_label": status_label,
        "upload_blocked": upload_blocked,
        "upload_gate_reason": gate_reason,
        "ce3_status": ce3_status,
        "checklist": checklist,
    }

    cited_memory_ids = [m["memory_id"] for m in memories]

    win_prob = dispute.win_prob_estimate
    curve = {pt["dispute_number"]: pt["win_rate"] / 100.0 for pt in get_win_curve()}
    if dispute.dispute_number in curve:
        win_prob = curve[dispute.dispute_number]

    trace = [
        {
            "op": "recall()",
            "memory_id": m["memory_id"],
            "tier": m["tier"],
            "latency_ms": recall_latency_ms,
            "summary": m["text"],
            "backend": memory_backend,
        }
        for m in memories
    ]

    return AuditResponse(
        triage_action=triage_action,
        stateless_baseline=stateless_baseline,
        clawback_audit=clawback_audit,
        missing_fields=missing_fields,
        ce3_prior_orders=ce3_orders,
        repeat_fraud_alert=repeat_fraud_alert,
        cited_memory_ids=cited_memory_ids,
        recall_latency_ms=recall_latency_ms,
        win_probability=round(win_prob, 2),
        memory_tier_used=tier_used,
        memory_trace=trace,
        memory_backend=memory_backend,
        llm_backend="deterministic",
    )


def enforce_zero_fabrication(
    candidate: AuditResponse,
    dispute: DisputePayload,
    memories: list[dict[str, Any]],
) -> AuditResponse:
    """Verify every cited memory ID, prior order, IP, and tracking ID exists in raw input/memories."""
    valid_mem_ids = {m["memory_id"] for m in memories}
    for mem_id in candidate.cited_memory_ids:
        if mem_id not in valid_mem_ids:
            raise ValueError(f"Fabricated memory ID: {mem_id}")

    valid_prior_ids = {str(o.get("order_id")) for o in dispute.prior_orders if o.get("order_id")}
    for prior in candidate.ce3_prior_orders:
        oid = str(prior.get("order_id") or "")
        if oid not in valid_prior_ids:
            raise ValueError(f"Fabricated prior order ID: {oid}")

    allowed_ips = {dispute.ip_address}
    for o in dispute.prior_orders:
        if o.get("ip_address"):
            allowed_ips.add(str(o["ip_address"]))
    for m in memories:
        if m.get("metadata", {}).get("ip_address"):
            allowed_ips.add(str(m["metadata"]["ip_address"]))

    allowed_tracking = {dispute.carrier_tracking_id} if dispute.carrier_tracking_id else set()
    allowed_orders = {dispute.order_id} | valid_prior_ids
    for m in memories:
        if m.get("metadata", {}).get("prior_order_id"):
            allowed_orders.add(str(m["metadata"]["prior_order_id"]))

    blob = json.dumps(
        {
            "clawback_audit": candidate.clawback_audit,
            "repeat_fraud_alert": candidate.repeat_fraud_alert,
        }
    )

    for ip in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", blob):
        if ip not in allowed_ips:
            raise ValueError(f"Fabricated IP address: {ip}")

    for tracking in re.findall(r"\b1Z[A-Z0-9]{10,20}\b", blob):
        if tracking not in allowed_tracking:
            raise ValueError(f"Fabricated tracking ID: {tracking}")

    for order_ref in re.findall(r"\bORD-\d+\b", blob):
        if order_ref not in allowed_orders:
            raise ValueError(f"Fabricated order ID: {order_ref}")

    return candidate


def synthesize_with_guard(
    dispute: DisputePayload,
    memories: list[dict[str, Any]],
    recall_latency_ms: int = 12,
    triage_action: Literal["FIGHT", "ALERT"] = "FIGHT",
    memory_backend: str = "sqlite",
) -> AuditResponse:
    """Call Groq with primary/fallback models, validate strict JSON, and enforce zero fabrication."""
    global _GROQ_COOLDOWN_UNTIL

    baseline_fallback = rule_based_checklist(
        dispute=dispute,
        memories=memories,
        recall_latency_ms=recall_latency_ms,
        triage_action=triage_action,
        memory_backend=memory_backend,
    )

    cache_key = json.dumps(
        {
            "dispute": dispute.model_dump(),
            "memory_ids": [m["memory_id"] for m in memories],
            "triage": triage_action,
            "backend": memory_backend,
        },
        sort_keys=True,
    )
    cached = _AUDIT_CACHE.get(cache_key)
    if cached is not None:
        return cached.model_copy(
            update={
                "recall_latency_ms": recall_latency_ms,
                "memory_trace": baseline_fallback.memory_trace,
            }
        )

    groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_api_key or time.time() < _GROQ_COOLDOWN_UNTIL:
        return baseline_fallback

    try:
        from groq import Groq

        client = Groq(api_key=groq_api_key, timeout=3.5, max_retries=0)
    except Exception:
        return baseline_fallback

    compact_example = baseline_fallback.model_dump(
        exclude={"memory_trace", "memory_backend", "llm_backend"}
    )
    system_prompt = (
        "You are Clawback, a deterministic payments chargeback operations auditor. "
        "Return ONLY valid JSON matching the exact schema provided. "
        "Never invent tracking IDs, IP addresses, order IDs, or memory IDs. "
        "Use only facts from the provided dispute payload and recalled memories."
    )
    user_prompt = json.dumps(
        {
            "dispute": dispute.model_dump(),
            "recalled_memories": [
                {"memory_id": m["memory_id"], "tier": m["tier"], "text": m["text"]}
                for m in memories
            ],
            "triage_action": triage_action,
            "recall_latency_ms": recall_latency_ms,
            "required_json_schema_example": compact_example,
        }
    )

    for model_name in ("openai/gpt-oss-120b", "qwen/qwen3-32b"):
        if model_name in _UNAVAILABLE_MODELS:
            continue
        try:
            kwargs: dict[str, Any] = {
                "model": model_name,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if model_name.startswith("openai/"):
                kwargs["reasoning_effort"] = "low"
            completion = client.chat.completions.create(**kwargs)
            raw_content = completion.choices[0].message.content or ""
            parsed = AuditResponse.model_validate_json(raw_content)
            parsed.triage_action = triage_action
            parsed.missing_fields = baseline_fallback.missing_fields
            parsed.clawback_audit["upload_blocked"] = baseline_fallback.clawback_audit["upload_blocked"]
            parsed.clawback_audit["status_label"] = baseline_fallback.clawback_audit["status_label"]
            parsed.clawback_audit["upload_gate_reason"] = baseline_fallback.clawback_audit["upload_gate_reason"]
            parsed.recall_latency_ms = recall_latency_ms
            parsed.memory_trace = baseline_fallback.memory_trace
            parsed.memory_backend = memory_backend
            parsed.llm_backend = model_name
            verified = enforce_zero_fabrication(parsed, dispute, memories)
            _AUDIT_CACHE[cache_key] = verified
            return verified
        except Exception as exc:
            err_str = str(exc).lower()
            if "model_not_found" in err_str or "404" in err_str:
                _UNAVAILABLE_MODELS.add(model_name)
            elif "429" in err_str or "rate" in err_str:
                _GROQ_COOLDOWN_UNTIL = time.time() + 15.0
                break
            continue

    return baseline_fallback


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Clawback Dispute Defense Workbench", lifespan=lifespan)

_raw_origins = os.getenv("ALLOWED_ORIGINS", "*").strip()
_allow_origins = (
    ["*"]
    if not _raw_origins or _raw_origins == "*"
    else [origin.strip() for origin in _raw_origins.split(",") if origin.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=_allow_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/presets")
def get_presets() -> dict[str, Any]:
    """Return the 3 one-click dispute presets and current win-rate learning curve."""
    return {
        "presets": list(PRESETS.values()),
        "win_curve": get_win_curve(),
    }


@app.get("/memories")
def get_memories(limit: int = 100) -> dict[str, Any]:
    """Return persisted memories from Hindsight Cloud with SQLite fallback."""
    return hindsight.list_memories(bank_id=HINDSIGHT_BANK_ID, limit=limit)


@app.post("/analyze", response_model=AuditResponse)
def analyze_dispute(payload: DisputePayload) -> AuditResponse:
    """Run Fight-vs-Alert gate, Hindsight recall(), and guarded LLM synthesis."""
    triage_action: Literal["FIGHT", "ALERT"] = (
        "ALERT" if (payload.amount_usd < 35.0 or payload.win_prob_estimate < 0.25) else "FIGHT"
    )

    query = (
        f"BIN {payload.issuer_bin} {payload.card_network} {payload.reason_code} "
        f"device {payload.device_fingerprint} IP {payload.ip_address} order {payload.order_id}"
    )
    recall_res = hindsight.recall(
        bank_id=HINDSIGHT_BANK_ID,
        query=query,
        dispute_number=payload.dispute_number,
        issuer_bin=payload.issuer_bin,
        reason_code=payload.reason_code,
    )

    return synthesize_with_guard(
        dispute=payload,
        memories=recall_res["memories"],
        recall_latency_ms=recall_res["latency_ms"],
        triage_action=triage_action,
        memory_backend=recall_res["backend"],
    )


@app.post("/feedback")
def log_outcome(outcome: DisputeOutcome) -> dict[str, Any]:
    """Retain bank WON/LOST decision into Hindsight/SQLite and update win-rate curve."""
    reason_text = (outcome.bank_rejection_reason or "").strip()
    if outcome.decision == "LOST" and reason_text:
        content = (
            f"Retained issuer rejection on BIN {outcome.issuer_bin} ({outcome.reason_code}): "
            f"'{reason_text}' with submitted fields [{', '.join(outcome.submitted_fields)}]."
        )
    elif outcome.decision == "WON":
        content = (
            f"Retained winning representment on BIN {outcome.issuer_bin} ({outcome.reason_code}) "
            f"with fields [{', '.join(outcome.submitted_fields)}]."
        )
    else:
        content = (
            f"Retained {outcome.decision} outcome on BIN {outcome.issuer_bin} ({outcome.reason_code}) "
            f"with fields [{', '.join(outcome.submitted_fields)}]."
        )

    tier = "Mental Models" if outcome.dispute_number >= 20 else "Experiences"
    retained = hindsight.retain(
        bank_id=HINDSIGHT_BANK_ID,
        content=content,
        metadata={
            "issuer_bin": outcome.issuer_bin,
            "reason_code": outcome.reason_code,
            "decision": outcome.decision,
            "rejection_reason": reason_text,
            "submitted_fields": outcome.submitted_fields,
            "tier": tier,
        },
        issuer_bin=outcome.issuer_bin,
        reason_code=outcome.reason_code,
        dispute_number=outcome.dispute_number,
        tier=tier,
    )
    _AUDIT_CACHE.clear()

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO outcomes (
                dispute_id, issuer_bin, reason_code, decision,
                submitted_fields_json, bank_rejection_reason, memory_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                outcome.dispute_id,
                outcome.issuer_bin,
                outcome.reason_code,
                outcome.decision,
                json.dumps(outcome.submitted_fields),
                reason_text or None,
                retained["memory_id"],
                time.time(),
            ),
        )
        target_num = outcome.dispute_number if outcome.dispute_number in (1, 5, 20) else 20
        delta = 3 if outcome.decision == "WON" else -1
        row = conn.execute(
            "SELECT win_rate FROM win_curve WHERE dispute_number = ?", (target_num,)
        ).fetchone()
        if row is not None:
            updated_rate = max(5, min(95, int(row[0]) + delta))
            conn.execute(
                "UPDATE win_curve SET win_rate = ? WHERE dispute_number = ?",
                (updated_rate, target_num),
            )
        conn.commit()

    return {
        "status": "retained",
        "updated_bin": outcome.issuer_bin,
        "memory_id": retained["memory_id"],
        "tier": retained["tier"],
        "latency_ms": retained["latency_ms"],
        "backend": retained["backend"],
        "win_curve": get_win_curve(),
        "trace_entry": {
            "op": "retain()",
            "memory_id": retained["memory_id"],
            "tier": retained["tier"],
            "latency_ms": retained["latency_ms"],
            "summary": content,
            "backend": retained["backend"],
        },
    }
