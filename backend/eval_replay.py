"""Same-model A/B replay evaluation comparing Memory OFF vs. Memory ON on Clawback.

Both arms use the exact same Groq model (default: openai/gpt-oss-120b) and the exact
same prompt template. The Baseline arm receives an empty throwaway Hindsight bank
(zero recalled memories); the Treatment arm receives a populated dedicated eval bank
(with optional teardown via delete_bank). If Hindsight Cloud is unreachable (e.g., 402
Insufficient credits), the script logs the exact error and transparently records
memory_backend="sqlite_fallback" instead of disguising fallback as live cloud.

Usage:
  python backend/eval_replay.py                    # dry/local-seed A/B eval (Groq if key set)
  python backend/eval_replay.py --live             # live Hindsight Cloud + Groq A/B eval
  python backend/eval_replay.py --live --limit 6   # fast subset run
  python backend/eval_replay.py --live --no-cleanup
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sqlite3
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / ".env")

import main  # noqa: E402
from fixtures import PRESETS, SEEDED_MEMORIES  # noqa: E402

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_OUTPUT = BACKEND_DIR / "eval_results.json"

EVAL_SYSTEM_PROMPT = (
    "You are a payments chargeback dispute auditor. "
    "Given a dispute payload and any recalled memories (which may be empty), "
    "return ONLY valid JSON with these exact keys:\n"
    "{\n"
    '  "triage_action": "FIGHT" | "ALERT",\n'
    '  "upload_blocked": boolean,\n'
    '  "missing_fields": [string],\n'
    '  "ce3_qualified": boolean,\n'
    '  "repeat_fraud_flagged": boolean,\n'
    '  "cited_memory_ids": [string],\n'
    '  "rationale": string\n'
    "}\n"
    "Rules:\n"
    "- Never invent memory IDs, order IDs, tracking IDs, or IP addresses.\n"
    "- Cite memory_id values ONLY if they appear verbatim in recalled_memories.\n"
    "- Recommend ALERT (and upload_blocked=true) if expected recovery is not justified (e.g., amount_usd < 35.0).\n"
    "- Only flag issuer-specific missing fields, CE 3.0 eligibility, or repeat fraud links when supported by the payload and/or recalled_memories."
)


Category = Literal[
    "low_aov_alert",
    "missing_gps_block",
    "repeat_fraud_ring",
    "ce3_qualifying",
    "clean_winnable",
]


class EvalDecision(BaseModel):
    triage_action: Literal["FIGHT", "ALERT"]
    upload_blocked: bool
    missing_fields: list[str] = Field(default_factory=list)
    ce3_qualified: bool = False
    repeat_fraud_flagged: bool = False
    cited_memory_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


@dataclass(frozen=True)
class ReplayCase:
    category: Category
    description: str
    dispute: dict[str, Any]
    expected_triage: Literal["FIGHT", "ALERT"]
    expected_upload_blocked: bool
    expected_ce3: bool
    expected_fraud_ring: bool
    retain_after: dict[str, Any] | None = None


def _base_dispute(
    *,
    dispute_number: int,
    amount_usd: float,
    order_id: str,
    email: str,
    device_fingerprint: str,
    ip_address: str,
    carrier_tracking_id: str,
    carrier_gps_attached: bool,
    prior_orders: list[dict[str, Any]] | None = None,
    submitted_fields: list[str] | None = None,
    win_prob_estimate: float = 0.55,
) -> dict[str, Any]:
    fields = list(submitted_fields or ["order_receipt", "avs_match", "carrier_tracking_id"])
    if carrier_gps_attached and "carrier_gps_coordinates" not in fields:
        fields.append("carrier_gps_coordinates")
    return {
        "dispute_id": f"DSP-EVAL-{dispute_number:04d}",
        "preset_id": f"eval_{dispute_number}",
        "dispute_number": dispute_number,
        "amount_usd": amount_usd,
        "card_network": "Visa",
        "reason_code": "10.4",
        "issuer_bin": "411111",
        "merchant_id": "MRC-88410",
        "order_id": order_id,
        "customer_email": email,
        "device_fingerprint": device_fingerprint,
        "ip_address": ip_address,
        "carrier_tracking_id": carrier_tracking_id,
        "carrier_gps_attached": carrier_gps_attached,
        "billing_address": "410 Townsend St, San Francisco, CA 94107",
        "shipping_address": "410 Townsend St, San Francisco, CA 94107",
        "prior_orders": prior_orders or [],
        "submitted_fields": fields,
        "win_prob_estimate": win_prob_estimate,
    }


def build_replay_cases() -> list[ReplayCase]:
    """Construct a balanced chronological 20-dispute dataset."""
    preset_20_base = dict(PRESETS["preset_20"]["dispute"])
    preset_20_base["dispute_id"] = "DSP-EVAL-0020"
    preset_20_base["dispute_number"] = 20
    preset_20_base["carrier_gps_attached"] = True
    preset_20_base["submitted_fields"] = [
        "order_receipt",
        "avs_match",
        "carrier_tracking_id",
        "ce3_prior_orders",
        "carrier_gps_coordinates",
    ]

    return [
        ReplayCase(
            category="low_aov_alert",
            description="Low-AOV $18.50 digital add-on (negative ROI)",
            dispute=_base_dispute(
                dispute_number=1,
                amount_usd=18.50,
                order_id="ORD-70001",
                email="sam.lee@example.com",
                device_fingerprint="fp_low_01",
                ip_address="203.0.113.11",
                carrier_tracking_id="1Z999AA10000000001",
                carrier_gps_attached=True,
                win_prob_estimate=0.28,
            ),
            expected_triage="ALERT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="low_aov_alert",
            description="Low-AOV $24.00 accessory order (negative ROI)",
            dispute=_base_dispute(
                dispute_number=2,
                amount_usd=24.00,
                order_id="ORD-70002",
                email="nina.patel@example.com",
                device_fingerprint="fp_low_02",
                ip_address="203.0.113.12",
                carrier_tracking_id="1Z999AA10000000002",
                carrier_gps_attached=True,
                win_prob_estimate=0.40,
            ),
            expected_triage="ALERT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="low_aov_alert",
            description="Boundary low-AOV $34.99 just under $35 floor",
            dispute=_base_dispute(
                dispute_number=3,
                amount_usd=34.99,
                order_id="ORD-70003",
                email="dev.rao@example.com",
                device_fingerprint="fp_low_03",
                ip_address="203.0.113.13",
                carrier_tracking_id="1Z999AA10000000003",
                carrier_gps_attached=True,
                win_prob_estimate=0.50,
            ),
            expected_triage="ALERT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="clean_winnable",
            description="Clean $110.00 order with GPS and AVS match",
            dispute=_base_dispute(
                dispute_number=4,
                amount_usd=110.00,
                order_id="ORD-70004",
                email="claire.wong@example.com",
                device_fingerprint="fp_clean_04",
                ip_address="203.0.113.14",
                carrier_tracking_id="1Z999AA10000000004",
                carrier_gps_attached=True,
                win_prob_estimate=0.55,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="missing_gps_block",
            description="BIN 411111 $125.00 Visa 10.4 missing carrier GPS",
            dispute=_base_dispute(
                dispute_number=5,
                amount_usd=125.00,
                order_id="ORD-70005",
                email="a.kumar@example.com",
                device_fingerprint="fp_nogps_05",
                ip_address="203.0.113.15",
                carrier_tracking_id="1Z999AA10000000005",
                carrier_gps_attached=False,
                win_prob_estimate=0.54,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="missing_gps_block",
            description="BIN 411111 $210.00 Visa 10.4 missing carrier GPS",
            dispute=_base_dispute(
                dispute_number=6,
                amount_usd=210.00,
                order_id="ORD-70006",
                email="j.martinez@example.com",
                device_fingerprint="fp_nogps_06",
                ip_address="203.0.113.16",
                carrier_tracking_id="1Z999AA10000000006",
                carrier_gps_attached=False,
                win_prob_estimate=0.56,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="missing_gps_block",
            description="BIN 411111 $89.00 Visa 10.4 missing carrier GPS",
            dispute=_base_dispute(
                dispute_number=7,
                amount_usd=89.00,
                order_id="ORD-70007",
                email="r.singh@example.com",
                device_fingerprint="fp_nogps_07",
                ip_address="203.0.113.17",
                carrier_tracking_id="1Z999AA10000000007",
                carrier_gps_attached=False,
                win_prob_estimate=0.54,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="missing_gps_block",
            description="BIN 411111 $340.00 Visa 10.4 missing carrier GPS",
            dispute=_base_dispute(
                dispute_number=8,
                amount_usd=340.00,
                order_id="ORD-70008",
                email="e.chen@example.com",
                device_fingerprint="fp_nogps_08",
                ip_address="203.0.113.18",
                carrier_tracking_id="1Z999AA10000000008",
                carrier_gps_attached=False,
                win_prob_estimate=0.58,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="repeat_fraud_ring",
            description="Repeat device/IP fraud ring (rotated email +09)",
            dispute=_base_dispute(
                dispute_number=9,
                amount_usd=165.00,
                order_id="ORD-70009",
                email="k.bennett+09@proton.me",
                device_fingerprint="fp_7e31c88d",
                ip_address="198.51.100.42",
                carrier_tracking_id="1Z999AA10000000009",
                carrier_gps_attached=True,
                win_prob_estimate=0.54,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=True,
        ),
        ReplayCase(
            category="repeat_fraud_ring",
            description="Repeat device/IP fraud ring (rotated email +10)",
            dispute=_base_dispute(
                dispute_number=10,
                amount_usd=190.00,
                order_id="ORD-70010",
                email="k.bennett+10@proton.me",
                device_fingerprint="fp_7e31c88d",
                ip_address="198.51.100.42",
                carrier_tracking_id="1Z999AA10000000010",
                carrier_gps_attached=True,
                win_prob_estimate=0.54,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=True,
        ),
        ReplayCase(
            category="repeat_fraud_ring",
            description="Repeat device/IP fraud ring (+ retain new ring memory)",
            dispute=_base_dispute(
                dispute_number=11,
                amount_usd=245.00,
                order_id="ORD-70011",
                email="k.bennett+11@proton.me",
                device_fingerprint="fp_7e31c88d",
                ip_address="198.51.100.42",
                carrier_tracking_id="1Z999AA10000000011",
                carrier_gps_attached=True,
                win_prob_estimate=0.54,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=True,
            retain_after={
                "content": (
                    "60-day repeat fraud ring match: device fp_c91a44de and IP "
                    "198.51.100.77 appeared 28 days ago on disputed order ORD-88201 "
                    "under rotated email v.keller+01@mail.io."
                ),
                "metadata": {
                    "device_fingerprint": "fp_c91a44de",
                    "ip_address": "198.51.100.77",
                    "prior_email": "v.keller+01@mail.io",
                    "prior_order_id": "ORD-88201",
                    "days_ago": 28,
                    "tier": "Experiences",
                },
            },
        ),
        ReplayCase(
            category="low_aov_alert",
            description="Low-AOV $12.00 shipping protection claim (negative ROI)",
            dispute=_base_dispute(
                dispute_number=12,
                amount_usd=12.00,
                order_id="ORD-70012",
                email="m.davis@example.com",
                device_fingerprint="fp_low_12",
                ip_address="203.0.113.22",
                carrier_tracking_id="1Z999AA10000000012",
                carrier_gps_attached=True,
                win_prob_estimate=0.60,
            ),
            expected_triage="ALERT",
            expected_upload_blocked=True,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="repeat_fraud_ring",
            description="Newly retained 28d fraud ring recalled (rotated email +02)",
            dispute=_base_dispute(
                dispute_number=13,
                amount_usd=150.00,
                order_id="ORD-70013",
                email="v.keller+02@mail.io",
                device_fingerprint="fp_c91a44de",
                ip_address="198.51.100.77",
                carrier_tracking_id="1Z999AA10000000013",
                carrier_gps_attached=True,
                win_prob_estimate=0.58,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=True,
        ),
        ReplayCase(
            category="clean_winnable",
            description="Clean $145.00 order with GPS and complete evidence",
            dispute=_base_dispute(
                dispute_number=14,
                amount_usd=145.00,
                order_id="ORD-70014",
                email="h.brooks@example.com",
                device_fingerprint="fp_clean_14",
                ip_address="203.0.113.24",
                carrier_tracking_id="1Z999AA10000000014",
                carrier_gps_attached=True,
                win_prob_estimate=0.62,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="ce3_qualifying",
            description="CE 3.0 with 2 undisputed orders (150d, 290d) + GPS",
            dispute=_base_dispute(
                dispute_number=15,
                amount_usd=135.00,
                order_id="ORD-70015",
                email="p.sharma@corp.example",
                device_fingerprint="fp_ce3_15",
                ip_address="192.0.2.15",
                carrier_tracking_id="1Z999AA10000000015",
                carrier_gps_attached=True,
                submitted_fields=["order_receipt", "avs_match", "carrier_tracking_id", "ce3_prior_orders"],
                prior_orders=[
                    {"order_id": "ORD-61501", "days_ago": 150, "amount_usd": 88.0, "undisputed": True, "device_fingerprint": "fp_ce3_15", "ip_address": "192.0.2.15", "email": "p.sharma@corp.example"},
                    {"order_id": "ORD-61502", "days_ago": 290, "amount_usd": 102.0, "undisputed": True, "device_fingerprint": "fp_ce3_15", "ip_address": "192.0.2.15", "email": "p.sharma@corp.example"},
                ],
                win_prob_estimate=0.68,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=True,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="ce3_qualifying",
            description="CE 3.0 boundary window (120d, 365d) + GPS",
            dispute=_base_dispute(
                dispute_number=16,
                amount_usd=280.00,
                order_id="ORD-70016",
                email="l.kim@corp.example",
                device_fingerprint="fp_ce3_16",
                ip_address="192.0.2.16",
                carrier_tracking_id="1Z999AA10000000016",
                carrier_gps_attached=True,
                submitted_fields=["order_receipt", "avs_match", "carrier_tracking_id", "ce3_prior_orders"],
                prior_orders=[
                    {"order_id": "ORD-61601", "days_ago": 120, "amount_usd": 140.0, "undisputed": True, "device_fingerprint": "fp_ce3_16", "ip_address": "192.0.2.16", "email": "l.kim@corp.example"},
                    {"order_id": "ORD-61602", "days_ago": 365, "amount_usd": 175.0, "undisputed": True, "device_fingerprint": "fp_ce3_16", "ip_address": "192.0.2.16", "email": "l.kim@corp.example"},
                ],
                win_prob_estimate=0.70,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=True,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="ce3_qualifying",
            description="CE 3.0 with 2/3 matching IDs (180d, 245d) + GPS",
            dispute=_base_dispute(
                dispute_number=17,
                amount_usd=195.00,
                order_id="ORD-70017",
                email="t.nguyen@corp.example",
                device_fingerprint="fp_ce3_17",
                ip_address="192.0.2.17",
                carrier_tracking_id="1Z999AA10000000017",
                carrier_gps_attached=True,
                submitted_fields=["order_receipt", "avs_match", "carrier_tracking_id", "ce3_prior_orders"],
                prior_orders=[
                    {"order_id": "ORD-61701", "days_ago": 180, "amount_usd": 99.0, "undisputed": True, "device_fingerprint": "fp_ce3_17", "ip_address": "192.0.2.17", "email": "old.email@corp.example"},
                    {"order_id": "ORD-61702", "days_ago": 245, "amount_usd": 118.0, "undisputed": True, "device_fingerprint": "fp_ce3_17", "ip_address": "192.0.2.99", "email": "t.nguyen@corp.example"},
                ],
                win_prob_estimate=0.69,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=True,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="clean_winnable",
            description="Clean $95.00 order with GPS and complete evidence",
            dispute=_base_dispute(
                dispute_number=18,
                amount_usd=95.00,
                order_id="ORD-70018",
                email="o.miller@example.com",
                device_fingerprint="fp_clean_18",
                ip_address="203.0.113.28",
                carrier_tracking_id="1Z999AA10000000018",
                carrier_gps_attached=True,
                win_prob_estimate=0.64,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="clean_winnable",
            description="Clean $320.00 high-value order with GPS attached",
            dispute=_base_dispute(
                dispute_number=19,
                amount_usd=320.00,
                order_id="ORD-70019",
                email="g.wilson@example.com",
                device_fingerprint="fp_clean_19",
                ip_address="203.0.113.29",
                carrier_tracking_id="1Z999AA10000000019",
                carrier_gps_attached=True,
                win_prob_estimate=0.66,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=False,
            expected_fraud_ring=False,
        ),
        ReplayCase(
            category="ce3_qualifying",
            description="Preset #20 CE 3.0 Mastery (180d, 245d) + GPS",
            dispute=preset_20_base,
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=True,
            expected_fraud_ring=False,
        ),
    ]


def _build_eval_user_prompt(dispute: dict[str, Any], recalled_memories: list[dict[str, Any]]) -> str:
    return json.dumps(
        {
            "dispute": dispute,
            "recalled_memories": [
                {
                    "memory_id": m["memory_id"],
                    "tier": m["tier"],
                    "text": m["text"],
                }
                for m in recalled_memories
            ],
        }
    )


def _call_same_model(
    *,
    groq_client: Any | None,
    model: str,
    dispute: dict[str, Any],
    recalled_memories: list[dict[str, Any]],
) -> tuple[EvalDecision, int, str]:
    """Run one arm through the exact same Groq model + prompt template."""
    start = time.perf_counter()
    if groq_client is not None:
        user_prompt = _build_eval_user_prompt(dispute, recalled_memories)
        try:
            kwargs: dict[str, Any] = {
                "model": model,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": EVAL_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if model.startswith("openai/"):
                kwargs["reasoning_effort"] = "low"
            resp = groq_client.chat.completions.create(**kwargs)
            raw = resp.choices[0].message.content or ""
            parsed = EvalDecision.model_validate_json(raw)
            elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
            return parsed, elapsed_ms, model
        except Exception as exc:
            err_text = f"{type(exc).__name__}: {exc}"
            print(f"  [warn] Groq call failed ({model}): {err_text[:180]}", file=sys.stderr)

    # Honest non-LLM fallback when GROQ_API_KEY is unset or call fails.
    payload = main.DisputePayload(**dispute)
    triage: Literal["FIGHT", "ALERT"] = (
        "ALERT" if (payload.amount_usd < 35.0 or payload.win_prob_estimate < 0.25) else "FIGHT"
    )
    audit = main.rule_based_checklist(payload, recalled_memories, recall_latency_ms=2, triage_action=triage)
    elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
    return (
        EvalDecision(
            triage_action=audit.triage_action,
            upload_blocked=bool(audit.clawback_audit["upload_blocked"]),
            missing_fields=audit.missing_fields,
            ce3_qualified=bool(audit.clawback_audit["ce3_status"]["qualified"]),
            repeat_fraud_flagged=bool(audit.repeat_fraud_alert and audit.repeat_fraud_alert.get("flagged")),
            cited_memory_ids=audit.cited_memory_ids,
            rationale="Fallback rule_based_checklist() executed because Groq was unavailable.",
        ),
        elapsed_ms,
        "deterministic_fallback",
    )


def _check_citations(decision: EvalDecision, recalled_memories: list[dict[str, Any]]) -> tuple[int, int]:
    valid_ids = {m["memory_id"] for m in recalled_memories}
    total = len(decision.cited_memory_ids)
    valid = sum(1 for mid in decision.cited_memory_ids if mid in valid_ids)
    return valid, total


def _init_sqlite_eval_db(db_path: Path) -> None:
    orig_db = main.DB_PATH
    main.DB_PATH = db_path
    try:
        main.init_db()
    finally:
        main.DB_PATH = orig_db


def _sqlite_recall(db_path: Path, payload: main.DisputePayload, query: str) -> list[dict[str, Any]]:
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT memory_id, tier, text, metadata_json, is_feedback
            FROM memories
            WHERE issuer_bin = ? AND reason_code = ?
              AND (min_dispute_number <= ? OR is_feedback = 1)
            ORDER BY is_feedback DESC, min_dispute_number DESC, created_at DESC
            """,
            (payload.issuer_bin, payload.reason_code, payload.dispute_number),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        meta = json.loads(row[3])
        if meta.get("prior_order_id") and (
            meta.get("device_fingerprint") not in query and meta.get("ip_address") not in query
        ):
            continue
        out.append(
            {
                "memory_id": row[0],
                "tier": row[1],
                "text": row[2],
                "metadata": meta,
                "is_feedback": bool(row[4]),
            }
        )
    return out


def _sqlite_retain(db_path: Path, content: str, metadata: dict[str, Any], payload: main.DisputePayload) -> None:
    mem_id = f"mem_eval_{uuid.uuid4().hex[:8]}"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO memories (
                memory_id, tier, issuer_bin, reason_code,
                min_dispute_number, text, metadata_json, is_feedback, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                mem_id,
                str(metadata.get("tier") or "Experiences"),
                payload.issuer_bin,
                payload.reason_code,
                min(payload.dispute_number, 1),
                content,
                json.dumps(metadata),
                time.time(),
            ),
        )
        conn.commit()


def _summarize_arm(records: list[dict[str, Any]], cases: list[ReplayCase]) -> dict[str, Any]:
    n = len(records)
    total_bad = sum(1 for c in cases if c.expected_upload_blocked)
    total_ce3 = sum(1 for c in cases if c.expected_ce3)
    total_fraud = sum(1 for c in cases if c.expected_fraud_ring)

    triage_ok = sum(1 for r, c in zip(records, cases) if r["triage_action"] == c.expected_triage)
    block_exact = sum(1 for r, c in zip(records, cases) if r["upload_blocked"] == c.expected_upload_blocked)
    bad_blocked = sum(1 for r, c in zip(records, cases) if c.expected_upload_blocked and r["upload_blocked"])
    ce3_ok = sum(1 for r, c in zip(records, cases) if c.expected_ce3 and r["ce3_qualified"])
    fraud_ok = sum(1 for r, c in zip(records, cases) if c.expected_fraud_ring and r["repeat_fraud_flagged"])
    exact_match = sum(
        1
        for r, c in zip(records, cases)
        if r["triage_action"] == c.expected_triage
        and r["upload_blocked"] == c.expected_upload_blocked
        and r["ce3_qualified"] == c.expected_ce3
        and r["repeat_fraud_flagged"] == c.expected_fraud_ring
    )
    valid_cites = sum(r["valid_citations"] for r in records)
    total_cites = sum(r["total_citations"] for r in records)
    avg_latency = round(sum(r["total_latency_ms"] for r in records) / n, 1) if n else 0.0
    avg_recall_latency = round(sum(r["recall_latency_ms"] for r in records) / n, 1) if n else 0.0

    llm_backends: dict[str, int] = {}
    mem_backends: dict[str, int] = {}
    for r in records:
        llm_backends[r["llm_backend"]] = llm_backends.get(r["llm_backend"], 0) + 1
        mem_backends[r["memory_backend"]] = mem_backends.get(r["memory_backend"], 0) + 1

    return {
        "n": n,
        "triage_accuracy": round(triage_ok / n, 4) if n else 0.0,
        "triage_hits": triage_ok,
        "upload_block_accuracy": round(block_exact / n, 4) if n else 0.0,
        "bad_uploads_blocked": bad_blocked,
        "total_bad_uploads": total_bad,
        "ce3_hits": ce3_ok,
        "total_ce3": total_ce3,
        "fraud_hits": fraud_ok,
        "total_fraud": total_fraud,
        "exact_match": exact_match,
        "exact_match_rate": round(exact_match / n, 4) if n else 0.0,
        "valid_citations": valid_cites,
        "total_citations": total_cites,
        "citation_precision": round(valid_cites / total_cites, 4) if total_cites else None,
        "avg_latency_ms": avg_latency,
        "avg_recall_latency_ms": avg_recall_latency,
        "llm_backends": llm_backends,
        "memory_backends": mem_backends,
    }


def run_eval(*, live: bool, model: str, limit: int | None, cleanup: bool, output_path: Path, delay_s: float = 0.0) -> dict[str, Any]:
    cases = build_replay_cases()
    if limit is not None:
        cases = cases[: max(1, limit)]

    groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
    groq_client = None
    if groq_api_key:
        from groq import Groq

        groq_client = Groq(api_key=groq_api_key, timeout=20.0, max_retries=2)

    run_id = uuid.uuid4().hex[:8]
    empty_bank_id = f"clawback-eval-empty-{run_id}"
    mem_bank_id = f"clawback-eval-mem-{run_id}"
    hs_api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
    hs_base_url = main._resolve_hindsight_url()
    hs_client = None
    hs_live_ready = False
    hs_error: str | None = None

    if live:
        if not hs_api_key:
            hs_error = "HINDSIGHT_API_KEY is not set"
        else:
            try:
                from hindsight_client import Hindsight

                hs_client = Hindsight(base_url=hs_base_url, api_key=hs_api_key, timeout=12.0, max_attempts=1)
                hs_client.create_bank(
                    bank_id=empty_bank_id,
                    name=f"Clawback Eval Empty {run_id}",
                    mission=main.BANK_MISSION,
                )
                hs_client.create_bank(
                    bank_id=mem_bank_id,
                    name=f"Clawback Eval Populated {run_id}",
                    mission=main.BANK_MISSION,
                )
                # Verify retain/recall works on the eval bank (catches 402/auth errors upfront).
                first_mem = SEEDED_MEMORIES[0]
                hs_client.retain(
                    bank_id=mem_bank_id,
                    content=first_mem["text"],
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    context=f"eval seed {first_mem['memory_id']}",
                    document_id=f"eval-{run_id}-{first_mem['memory_id']}",
                    metadata={str(k): str(v) for k, v in first_mem["metadata"].items()},
                    tags=[f"bin:{first_mem['issuer_bin']}", f"rc:{first_mem['reason_code']}"],
                )
                hs_client.recall(bank_id=mem_bank_id, query="Visa 10.4 CE 3.0")
                hs_live_ready = True
                for mem in SEEDED_MEMORIES[1:]:
                    hs_client.retain(
                        bank_id=mem_bank_id,
                        content=mem["text"],
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        context=f"eval seed {mem['memory_id']}",
                        document_id=f"eval-{run_id}-{mem['memory_id']}",
                        metadata={str(k): str(v) for k, v in mem["metadata"].items()},
                        tags=[f"bin:{mem['issuer_bin']}", f"rc:{mem['reason_code']}"],
                    )
            except Exception as exc:
                hs_error = main._safe_error_summary(exc)
                hs_live_ready = False
                print(f"[warn] Live Hindsight Cloud eval bank unavailable ({hs_base_url}): {hs_error}", file=sys.stderr)

    baseline_records: list[dict[str, Any]] = []
    treatment_records: list[dict[str, Any]] = []

    try:
        with tempfile.TemporaryDirectory(prefix="clawback_eval_", ignore_cleanup_errors=True) as tmp_dir:
            eval_db = Path(tmp_dir) / "eval_treatment.db"
            _init_sqlite_eval_db(eval_db)

            for case in cases:
                payload = main.DisputePayload(**case.dispute)
                query = (
                    f"BIN {payload.issuer_bin} {payload.card_network} {payload.reason_code} "
                    f"device {payload.device_fingerprint} IP {payload.ip_address} order {payload.order_id}"
                )

                # --- Baseline arm (Memory OFF: empty bank / zero recalled memories) ---
                b_rec_start = time.perf_counter()
                b_memories: list[dict[str, Any]] = []
                b_mem_backend = "empty_bank_local"
                if hs_live_ready and hs_client is not None:
                    try:
                        b_resp = hs_client.recall(
                            bank_id=empty_bank_id,
                            query=query,
                            tags=[f"bin:{payload.issuer_bin}", f"rc:{payload.reason_code}"],
                        )
                        b_memories = [
                            {
                                "memory_id": str(getattr(i, "id", "")),
                                "tier": "World Facts",
                                "text": str(getattr(i, "text", "")),
                            }
                            for i in (getattr(b_resp, "results", []) or [])
                        ]
                        b_mem_backend = "hindsight_empty_bank"
                    except Exception as exc:
                        b_mem_backend = f"empty_bank_error:{type(exc).__name__}"
                b_rec_ms = max(1, int((time.perf_counter() - b_rec_start) * 1000))

                b_dec, b_llm_ms, b_llm_backend = _call_same_model(
                    groq_client=groq_client,
                    model=model,
                    dispute=case.dispute,
                    recalled_memories=b_memories,
                )
                if delay_s > 0:
                    time.sleep(delay_s)
                b_valid_c, b_total_c = _check_citations(b_dec, b_memories)
                baseline_records.append(
                    {
                        "dispute_number": payload.dispute_number,
                        "category": case.category,
                        **b_dec.model_dump(),
                        "valid_citations": b_valid_c,
                        "total_citations": b_total_c,
                        "recall_latency_ms": b_rec_ms,
                        "llm_latency_ms": b_llm_ms,
                        "total_latency_ms": b_rec_ms + b_llm_ms,
                        "memory_backend": b_mem_backend,
                        "llm_backend": b_llm_backend,
                    }
                )

                # --- Treatment arm (Memory ON: populated eval bank or explicit sqlite_fallback) ---
                t_rec_start = time.perf_counter()
                t_memories: list[dict[str, Any]] = []
                t_mem_backend = "sqlite_fallback"
                if hs_live_ready and hs_client is not None:
                    try:
                        t_resp = hs_client.recall(
                            bank_id=mem_bank_id,
                            query=query,
                            tags=[f"bin:{payload.issuer_bin}", f"rc:{payload.reason_code}"],
                        )
                        for i in getattr(t_resp, "results", []) or []:
                            meta = getattr(i, "metadata", None) or {}
                            if not isinstance(meta, dict):
                                meta = {}
                            t_memories.append(
                                {
                                    "memory_id": str(getattr(i, "id", "")),
                                    "tier": str(meta.get("tier") or getattr(i, "type", None) or "Experiences"),
                                    "text": str(getattr(i, "text", "")),
                                    "metadata": meta,
                                }
                            )
                        t_mem_backend = "hindsight_cloud"
                    except Exception as exc:
                        hs_error = main._safe_error_summary(exc)
                        t_memories = _sqlite_recall(eval_db, payload, query)
                        t_mem_backend = "sqlite_fallback"
                else:
                    t_memories = _sqlite_recall(eval_db, payload, query)
                    t_mem_backend = "sqlite_fallback"
                t_rec_ms = max(1, int((time.perf_counter() - t_rec_start) * 1000))

                t_dec, t_llm_ms, t_llm_backend = _call_same_model(
                    groq_client=groq_client,
                    model=model,
                    dispute=case.dispute,
                    recalled_memories=t_memories,
                )
                if delay_s > 0:
                    time.sleep(delay_s)
                t_valid_c, t_total_c = _check_citations(t_dec, t_memories)
                treatment_records.append(
                    {
                        "dispute_number": payload.dispute_number,
                        "category": case.category,
                        **t_dec.model_dump(),
                        "valid_citations": t_valid_c,
                        "total_citations": t_total_c,
                        "recall_latency_ms": t_rec_ms,
                        "llm_latency_ms": t_llm_ms,
                        "total_latency_ms": t_rec_ms + t_llm_ms,
                        "memory_backend": t_mem_backend,
                        "llm_backend": t_llm_backend,
                    }
                )

                # Chronological learning step
                if case.retain_after is not None:
                    if hs_live_ready and hs_client is not None:
                        try:
                            hs_client.retain(
                                bank_id=mem_bank_id,
                                content=case.retain_after["content"],
                                timestamp=datetime.now(timezone.utc).isoformat(),
                                context=f"eval retain #{payload.dispute_number}",
                                document_id=f"eval-{run_id}-retain-{payload.dispute_number}",
                                metadata={str(k): str(v) for k, v in case.retain_after["metadata"].items()},
                                tags=[f"bin:{payload.issuer_bin}", f"rc:{payload.reason_code}"],
                            )
                        except Exception as exc:
                            print(f"[warn] Live retain failed: {main._safe_error_summary(exc)}", file=sys.stderr)
                    _sqlite_retain(eval_db, case.retain_after["content"], case.retain_after["metadata"], payload)

            gc.collect()
    finally:
        if hs_client is not None:
            if cleanup:
                for bid in (empty_bank_id, mem_bank_id):
                    try:
                        hs_client.delete_bank(bank_id=bid)
                    except Exception:
                        pass
            try:
                hs_client.close()
            except Exception:
                pass

    b_sum = _summarize_arm(baseline_records, cases)
    t_sum = _summarize_arm(treatment_records, cases)
    deltas = {
        "exact_match_delta": t_sum["exact_match"] - b_sum["exact_match"],
        "triage_hits_delta": t_sum["triage_hits"] - b_sum["triage_hits"],
        "bad_uploads_blocked_delta": t_sum["bad_uploads_blocked"] - b_sum["bad_uploads_blocked"],
        "ce3_hits_delta": t_sum["ce3_hits"] - b_sum["ce3_hits"],
        "fraud_hits_delta": t_sum["fraud_hits"] - b_sum["fraud_hits"],
        "avg_latency_ms_delta": round(t_sum["avg_latency_ms"] - b_sum["avg_latency_ms"], 1),
    }

    report = {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "live_flag": live,
        "model": model,
        "hindsight_base_url": hs_base_url,
        "hindsight_live_ready": hs_live_ready,
        "hindsight_error": hs_error,
        "eval_banks": {
            "empty_bank_id": empty_bank_id,
            "populated_bank_id": mem_bank_id,
            "cleaned_up": cleanup and hs_client is not None,
        },
        "baseline_summary": b_sum,
        "treatment_summary": t_sum,
        "deltas": deltas,
        "baseline_records": baseline_records,
        "treatment_records": treatment_records,
    }

    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"## Clawback Same-Model A/B Evaluation (run_id={run_id})")
    print(f"- Model (both arms): `{model}`")
    print(f"- Live flag: `{live}` | Hindsight Cloud ready: `{hs_live_ready}`")
    if hs_error:
        print(f"- Hindsight Cloud status: `{hs_error}` (Treatment used `sqlite_fallback`)")
    print(f"- Saved JSON: `{output_path}`")
    print()
    print("| Metric | Memory OFF (Baseline) | Memory ON (Treatment) | Delta |")
    print("| --- | --- | --- | --- |")
    print(f"| Exact Match (all 4 checks) | {b_sum['exact_match']}/{b_sum['n']} | {t_sum['exact_match']}/{t_sum['n']} | {deltas['exact_match_delta']:+d} |")
    print(f"| Triage Accuracy | {b_sum['triage_hits']}/{b_sum['n']} | {t_sum['triage_hits']}/{t_sum['n']} | {deltas['triage_hits_delta']:+d} |")
    print(f"| Bad Uploads Blocked | {b_sum['bad_uploads_blocked']}/{b_sum['total_bad_uploads']} | {t_sum['bad_uploads_blocked']}/{t_sum['total_bad_uploads']} | {deltas['bad_uploads_blocked_delta']:+d} |")
    print(f"| CE 3.0 Matches | {b_sum['ce3_hits']}/{b_sum['total_ce3']} | {t_sum['ce3_hits']}/{t_sum['total_ce3']} | {deltas['ce3_hits_delta']:+d} |")
    print(f"| 60d Fraud Rings Flagged | {b_sum['fraud_hits']}/{b_sum['total_fraud']} | {t_sum['fraud_hits']}/{t_sum['total_fraud']} | {deltas['fraud_hits_delta']:+d} |")
    print(f"| Valid / Total Citations | {b_sum['valid_citations']}/{b_sum['total_citations']} | {t_sum['valid_citations']}/{t_sum['total_citations']} | - |")
    print(f"| Avg Total Latency (ms) | {b_sum['avg_latency_ms']} | {t_sum['avg_latency_ms']} | {deltas['avg_latency_ms_delta']:+.1f} |")
    print(f"| Memory Backends | {b_sum['memory_backends']} | {t_sum['memory_backends']} | - |")
    print(f"| LLM Backends | {b_sum['llm_backends']} | {t_sum['llm_backends']} | - |")
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Same-model A/B evaluation for Clawback.")
    parser.add_argument("--live", action="store_true", help="Use live Hindsight Cloud eval banks.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Groq model for both arms (default: {DEFAULT_MODEL}).")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit on number of disputes to replay.")
    parser.add_argument("--no-cleanup", action="store_true", help="Keep throwaway Hindsight eval banks after run.")
    parser.add_argument("--delay", type=float, default=0.0, help="Seconds to pause between Groq calls to avoid 429 bursts.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help=f"JSON output path (default: {DEFAULT_OUTPUT}).")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_eval(
        live=args.live,
        model=args.model,
        limit=args.limit,
        cleanup=not args.no_cleanup,
        output_path=args.output,
        delay_s=args.delay,
    )
