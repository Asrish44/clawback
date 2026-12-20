"""Chronological 20-dispute synthetic replay comparing Stateless LLM Baseline vs. Clawback.

Read-only import of backend/main.py using an isolated temporary SQLite database and
cleared cloud API keys so live deployments and backend/clawback_memory.db are untouched.
"""

from __future__ import annotations

import gc
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from fixtures import PRESETS  # noqa: E402


Category = Literal[
    "low_aov_alert",
    "missing_gps_block",
    "repeat_fraud_ring",
    "ce3_qualifying",
    "clean_winnable",
]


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
    fields = list(
        submitted_fields
        or ["order_receipt", "avs_match", "carrier_tracking_id"]
    )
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
    """Construct a balanced chronological 20-dispute dataset (4 per category)."""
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
        # 1-3: Low-AOV (<$35) disputes -> Pre-Dispute Alert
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
        # 4: Clean winnable dispute (with GPS attached)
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
        # 5-8: High-AOV Visa 10.4 missing carrier GPS -> BLOCKED upload slot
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
        # 9-11: 60-day repeat fraud ring (matches seeded ORD-86119, 41d ago)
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
        # 12: Low-AOV (<$35) later in replay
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
        # 13: Repeat fraud ring recalled dynamically from memory retained after #11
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
        # 14: Clean winnable dispute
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
        # 15-17: Qualifying Visa CE 3.0 disputes (>=2 undisputed orders 120-365d)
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
                submitted_fields=[
                    "order_receipt",
                    "avs_match",
                    "carrier_tracking_id",
                    "ce3_prior_orders",
                ],
                prior_orders=[
                    {
                        "order_id": "ORD-61501",
                        "days_ago": 150,
                        "amount_usd": 88.00,
                        "undisputed": True,
                        "device_fingerprint": "fp_ce3_15",
                        "ip_address": "192.0.2.15",
                        "email": "p.sharma@corp.example",
                    },
                    {
                        "order_id": "ORD-61502",
                        "days_ago": 290,
                        "amount_usd": 102.00,
                        "undisputed": True,
                        "device_fingerprint": "fp_ce3_15",
                        "ip_address": "192.0.2.15",
                        "email": "p.sharma@corp.example",
                    },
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
                submitted_fields=[
                    "order_receipt",
                    "avs_match",
                    "carrier_tracking_id",
                    "ce3_prior_orders",
                ],
                prior_orders=[
                    {
                        "order_id": "ORD-61601",
                        "days_ago": 120,
                        "amount_usd": 140.00,
                        "undisputed": True,
                        "device_fingerprint": "fp_ce3_16",
                        "ip_address": "192.0.2.16",
                        "email": "l.kim@corp.example",
                    },
                    {
                        "order_id": "ORD-61602",
                        "days_ago": 365,
                        "amount_usd": 175.00,
                        "undisputed": True,
                        "device_fingerprint": "fp_ce3_16",
                        "ip_address": "192.0.2.16",
                        "email": "l.kim@corp.example",
                    },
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
                submitted_fields=[
                    "order_receipt",
                    "avs_match",
                    "carrier_tracking_id",
                    "ce3_prior_orders",
                ],
                prior_orders=[
                    {
                        "order_id": "ORD-61701",
                        "days_ago": 180,
                        "amount_usd": 99.00,
                        "undisputed": True,
                        "device_fingerprint": "fp_ce3_17",
                        "ip_address": "192.0.2.17",
                        "email": "old.email@corp.example",
                    },
                    {
                        "order_id": "ORD-61702",
                        "days_ago": 245,
                        "amount_usd": 118.00,
                        "undisputed": True,
                        "device_fingerprint": "fp_ce3_17",
                        "ip_address": "192.0.2.99",
                        "email": "t.nguyen@corp.example",
                    },
                ],
                win_prob_estimate=0.69,
            ),
            expected_triage="FIGHT",
            expected_upload_blocked=False,
            expected_ce3=True,
            expected_fraud_ring=False,
        ),
        # 18-19: Clean winnable disputes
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
        # 20: Preset #20 CE 3.0 Mastery (with GPS attached to unlock upload slot)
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


def _check_fabrication_probe(
    result: main.AuditResponse,
    payload: main.DisputePayload,
    recalled_memories: list[dict[str, Any]],
) -> bool:
    """Verify enforce_zero_fabrication() rejects an injected fabricated tracking/IP/order/memory ID."""
    tampered = result.model_copy(deep=True)
    idx = payload.dispute_number % 4
    if idx == 0:
        tampered.clawback_audit["checklist"].append("Verified tracking 1Z999AA19999999999")
    elif idx == 1:
        tampered.clawback_audit["checklist"].append("Matched prior order ORD-999999")
    elif idx == 2:
        tampered.clawback_audit["checklist"].append("Seen IP 203.0.113.250")
    else:
        tampered.cited_memory_ids.append("mem_fabricated_999")

    try:
        main.enforce_zero_fabrication(tampered, payload, recalled_memories)
        return False
    except ValueError:
        return True


def run_replay() -> None:
    cases = build_replay_cases()
    assert len(cases) == 20, f"Expected 20 replay cases, got {len(cases)}"

    orig_db = main.DB_PATH
    orig_hindsight_key = os.environ.pop("HINDSIGHT_API_KEY", None)
    orig_groq_key = os.environ.pop("GROQ_API_KEY", None)

    baseline_triage_ok = 0
    baseline_bad_blocked = 0
    baseline_ce3_caught = 0
    baseline_fraud_flagged = 0
    baseline_overall_pass = 0

    clawback_triage_ok = 0
    clawback_bad_blocked = 0
    clawback_ce3_caught = 0
    clawback_fraud_flagged = 0
    clawback_overall_pass = 0
    clawback_clean_guard_ok = 0
    clawback_probe_rejected = 0

    total_bad_uploads = sum(1 for c in cases if c.expected_upload_blocked)
    total_ce3 = sum(1 for c in cases if c.expected_ce3)
    total_fraud = sum(1 for c in cases if c.expected_fraud_ring)

    rows: list[str] = []

    try:
        with tempfile.TemporaryDirectory(
            prefix="clawback_eval_", ignore_cleanup_errors=True
        ) as tmp_dir:
            main.DB_PATH = Path(tmp_dir) / "eval_replay.db"
            main._AUDIT_CACHE.clear()
            main._UNAVAILABLE_MODELS.clear()
            main._GROQ_COOLDOWN_UNTIL = 0.0
            main.init_db()

            for case in cases:
                payload = main.DisputePayload(**case.dispute)
                query = (
                    f"BIN {payload.issuer_bin} {payload.card_network} {payload.reason_code} "
                    f"device {payload.device_fingerprint} IP {payload.ip_address} order {payload.order_id}"
                )
                recalled = main.hindsight.recall(
                    bank_id=main.HINDSIGHT_BANK_ID,
                    query=query,
                    dispute_number=payload.dispute_number,
                    issuer_bin=payload.issuer_bin,
                    reason_code=payload.reason_code,
                )
                result = main.analyze_dispute(payload)

                # Verify real Clawback output passes enforce_zero_fabrication()
                clean_guard_ok = True
                try:
                    main.enforce_zero_fabrication(result, payload, recalled["memories"])
                except ValueError:
                    clean_guard_ok = False
                if clean_guard_ok:
                    clawback_clean_guard_ok += 1

                # Verify adversarial fabrication probe is rejected
                probe_rejected = _check_fabrication_probe(result, payload, recalled["memories"])
                if probe_rejected:
                    clawback_probe_rejected += 1

                # --- Stateless LLM Baseline evaluation ---
                # No memory, no deterministic <$35 gate, always fights & uploads immediately
                b_triage = "FIGHT"
                b_upload_blocked = False
                b_ce3 = False
                b_fraud = False

                b_triage_match = b_triage == case.expected_triage
                b_block_match = b_upload_blocked == case.expected_upload_blocked
                b_ce3_match = b_ce3 == case.expected_ce3
                b_fraud_match = b_fraud == case.expected_fraud_ring

                if b_triage_match:
                    baseline_triage_ok += 1
                if case.expected_upload_blocked and b_upload_blocked:
                    baseline_bad_blocked += 1
                if case.expected_ce3 and b_ce3:
                    baseline_ce3_caught += 1
                if case.expected_fraud_ring and b_fraud:
                    baseline_fraud_flagged += 1
                if b_triage_match and b_block_match and b_ce3_match and b_fraud_match:
                    baseline_overall_pass += 1

                # --- Clawback evaluation ---
                c_triage = result.triage_action
                c_upload_blocked = bool(result.clawback_audit["upload_blocked"])
                c_ce3 = bool(result.clawback_audit["ce3_status"]["qualified"])
                c_fraud = bool(result.repeat_fraud_alert and result.repeat_fraud_alert.get("flagged"))

                c_triage_match = c_triage == case.expected_triage
                c_block_match = c_upload_blocked == case.expected_upload_blocked
                c_ce3_match = c_ce3 == case.expected_ce3
                c_fraud_match = c_fraud == case.expected_fraud_ring

                if c_triage_match:
                    clawback_triage_ok += 1
                if case.expected_upload_blocked and c_upload_blocked:
                    clawback_bad_blocked += 1
                if case.expected_ce3 and c_ce3:
                    clawback_ce3_caught += 1
                if case.expected_fraud_ring and c_fraud:
                    clawback_fraud_flagged += 1

                case_passed = (
                    c_triage_match
                    and c_block_match
                    and c_ce3_match
                    and c_fraud_match
                    and clean_guard_ok
                    and probe_rejected
                )
                if case_passed:
                    clawback_overall_pass += 1

                rows.append(
                    f"| #{payload.dispute_number} | {case.category} | ${payload.amount_usd:.2f} | "
                    f"{c_triage} | {'BLOCKED' if c_upload_blocked else 'OPEN'} | "
                    f"{'YES' if c_ce3 else 'NO'} | {'YES' if c_fraud else 'NO'} | "
                    f"{'PASS' if case_passed else 'FAIL'} |"
                )

                # Chronological learning step: retain new fraud memory when specified
                if case.retain_after is not None:
                    main.hindsight.retain(
                        bank_id=main.HINDSIGHT_BANK_ID,
                        content=case.retain_after["content"],
                        metadata=case.retain_after["metadata"],
                        issuer_bin=payload.issuer_bin,
                        reason_code=payload.reason_code,
                        dispute_number=payload.dispute_number,
                        tier="Experiences",
                    )
                    main._AUDIT_CACHE.clear()
            gc.collect()
    finally:
        main.DB_PATH = orig_db
        if orig_hindsight_key is not None:
            os.environ["HINDSIGHT_API_KEY"] = orig_hindsight_key
        if orig_groq_key is not None:
            os.environ["GROQ_API_KEY"] = orig_groq_key

    print("## Clawback 20-Dispute Chronological Replay Evaluation")
    print()
    print("### Summary Comparison")
    print()
    print("| Metric | Stateless LLM Baseline | Clawback |")
    print("| --- | --- | --- |")
    print(f"| Triage Accuracy (<$35 Alert vs. >=$35 Fight) | {baseline_triage_ok}/20 | {clawback_triage_ok}/20 |")
    print(
        f"| Bad Uploads Blocked (Zero-Fabrication Gate) | {baseline_bad_blocked}/{total_bad_uploads} | "
        f"{clawback_bad_blocked}/{total_bad_uploads} |"
    )
    print(
        f"| Zero-Fabrication Probes Rejected (`enforce_zero_fabrication`) | 0/20 | "
        f"{clawback_probe_rejected}/20 |"
    )
    print(f"| Clean Outputs Verified (`enforce_zero_fabrication`) | N/A | {clawback_clean_guard_ok}/20 |")
    print(f"| Visa CE 3.0 Matches Caught | {baseline_ce3_caught}/{total_ce3} | {clawback_ce3_caught}/{total_ce3} |")
    print(
        f"| 60-Day Repeat Fraud Rings Flagged | {baseline_fraud_flagged}/{total_fraud} | "
        f"{clawback_fraud_flagged}/{total_fraud} |"
    )
    print(f"| Overall Pass Rate | {baseline_overall_pass}/20 | {clawback_overall_pass}/20 |")
    print()
    print("### Per-Dispute Trace")
    print()
    print("| # | Category | Amount | Triage | Upload Slot | CE 3.0 | 60d Fraud Ring | Result |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in rows:
        print(row)


if __name__ == "__main__":
    run_replay()
