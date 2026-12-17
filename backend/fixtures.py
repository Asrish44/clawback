"""Domain fixtures, preset payloads, and seeded memory facts for Clawback."""

from typing import Any

INITIAL_WIN_CURVE: list[dict[str, Any]] = [
    {"label": "Dispute #1", "dispute_number": 1, "win_rate": 28, "tier": "World Facts"},
    {"label": "Dispute #5", "dispute_number": 5, "win_rate": 54, "tier": "Experiences"},
    {"label": "Dispute #20", "dispute_number": 20, "win_rate": 71, "tier": "Mental Models"},
]

SEEDED_MEMORIES: list[dict[str, Any]] = [
    {
        "memory_id": "mem_wf_visa_10_4",
        "tier": "World Facts",
        "issuer_bin": "411111",
        "reason_code": "10.4",
        "min_dispute_number": 1,
        "text": (
            "Visa 10.4 (Card-Absent Fraud) representment accepts Compelling Evidence 3.0 "
            "with 2 prior undisputed orders aged 120-365 days sharing >=2 customer identifiers "
            "(device fingerprint, IP address, email, or shipping address)."
        ),
        "metadata": {
            "rule": "visa_ce_3_0",
            "reason_code": "10.4",
            "tier": "World Facts",
        },
    },
    {
        "memory_id": "mem_wf_vamp_150",
        "tier": "World Facts",
        "issuer_bin": "411111",
        "reason_code": "10.4",
        "min_dispute_number": 1,
        "text": (
            "Visa Acquirer Monitoring Program (VAMP) sets a 1.50% fraud-to-sales ceiling; "
            "qualifying CE 3.0 evidence suppresses TC40 fraud reporting from VAMP ratio calculations."
        ),
        "metadata": {
            "rule": "vamp_ceiling_1_50",
            "reason_code": "10.4",
            "tier": "World Facts",
        },
    },
    {
        "memory_id": "mem_exp_bin411111_gps",
        "tier": "Experiences",
        "issuer_bin": "411111",
        "reason_code": "10.4",
        "min_dispute_number": 5,
        "text": (
            "Retained issuer rejection on BIN 411111 (Visa 10.4): representments with standard "
            "tracking numbers failed due to missing carrier GPS delivery coordinates."
        ),
        "metadata": {
            "issuer_bin": "411111",
            "reason_code": "10.4",
            "rejection_reason": "missing carrier GPS",
            "required_field": "carrier_gps_coordinates",
            "tier": "Experiences",
        },
    },
    {
        "memory_id": "mem_exp_fraud_ring_41d",
        "tier": "Experiences",
        "issuer_bin": "411111",
        "reason_code": "10.4",
        "min_dispute_number": 5,
        "text": (
            "60-day repeat fraud ring match: device fp_7e31c88d and IP 198.51.100.42 appeared "
            "41 days ago on disputed order ORD-86119 under rotated email k.bennett+01@proton.me."
        ),
        "metadata": {
            "device_fingerprint": "fp_7e31c88d",
            "ip_address": "198.51.100.42",
            "prior_email": "k.bennett+01@proton.me",
            "prior_order_id": "ORD-86119",
            "days_ago": 41,
            "tier": "Experiences",
        },
    },
    {
        "memory_id": "mem_mm_bin411111_ce3_mastery",
        "tier": "Mental Models",
        "issuer_bin": "411111",
        "reason_code": "10.4",
        "min_dispute_number": 20,
        "text": (
            "Mental Model [BIN 411111 / Visa 10.4]: Pair 2 CE 3.0 undisputed orders (120-365d) "
            "with carrier GPS coordinates before submitting; block upload slot if carrier GPS "
            "is missing to avoid burning the single representment attempt."
        ),
        "metadata": {
            "issuer_bin": "411111",
            "reason_code": "10.4",
            "required_field": "carrier_gps_coordinates",
            "gate": "block_without_gps",
            "tier": "Mental Models",
        },
    },
    {
        "memory_id": "mem_mm_vamp_tc40_suppression",
        "tier": "Mental Models",
        "issuer_bin": "411111",
        "reason_code": "10.4",
        "min_dispute_number": 20,
        "text": (
            "Mental Model [VAMP TC40 Suppression]: Attaching undisputed orders aged 180d and 245d "
            "on matching device/IP qualifies Visa CE 3.0 and suppresses TC40 under the 1.50% VAMP ceiling."
        ),
        "metadata": {
            "issuer_bin": "411111",
            "reason_code": "10.4",
            "vamp_ceiling": "1.50%",
            "tier": "Mental Models",
        },
    },
]

PRESETS: dict[str, dict[str, Any]] = {
    "preset_1": {
        "preset_id": "preset_1",
        "title": "Dispute #1 · Cold Start",
        "subtitle": "Tier 1 World Facts only · Baseline checklist",
        "dispute_number": 1,
        "dispute": {
            "dispute_id": "DSP-2026-0001",
            "preset_id": "preset_1",
            "dispute_number": 1,
            "amount_usd": 125.00,
            "card_network": "Visa",
            "reason_code": "10.4",
            "issuer_bin": "411111",
            "merchant_id": "MRC-88410",
            "order_id": "ORD-90112",
            "customer_email": "alex.rivera@example.com",
            "device_fingerprint": "fp_4a10f92b",
            "ip_address": "203.0.113.19",
            "carrier_tracking_id": "1Z999AA10123456784",
            "carrier_gps_attached": False,
            "billing_address": "410 Townsend St, San Francisco, CA 94107",
            "shipping_address": "410 Townsend St, San Francisco, CA 94107",
            "prior_orders": [],
            "submitted_fields": ["order_receipt", "avs_match", "carrier_tracking_id"],
            "win_prob_estimate": 0.28,
        },
    },
    "preset_5": {
        "preset_id": "preset_5",
        "title": "Dispute #5 · Learned Quirk",
        "subtitle": "BIN 411111 GPS rejection + 41d repeat fraud ring",
        "dispute_number": 5,
        "dispute": {
            "dispute_id": "DSP-2026-0005",
            "preset_id": "preset_5",
            "dispute_number": 5,
            "amount_usd": 125.00,
            "card_network": "Visa",
            "reason_code": "10.4",
            "issuer_bin": "411111",
            "merchant_id": "MRC-88410",
            "order_id": "ORD-90488",
            "customer_email": "k.bennett+05@proton.me",
            "device_fingerprint": "fp_7e31c88d",
            "ip_address": "198.51.100.42",
            "carrier_tracking_id": "1Z999AA10198234112",
            "carrier_gps_attached": False,
            "billing_address": "742 Evergreen Ter, Austin, TX 78701",
            "shipping_address": "742 Evergreen Ter, Austin, TX 78701",
            "prior_orders": [],
            "submitted_fields": ["order_receipt", "avs_match", "carrier_tracking_id"],
            "win_prob_estimate": 0.54,
        },
    },
    "preset_20": {
        "preset_id": "preset_20",
        "title": "Dispute #20 · Mastery",
        "subtitle": "CE 3.0 TC40 suppression + GPS upload gate",
        "dispute_number": 20,
        "dispute": {
            "dispute_id": "DSP-2026-0020",
            "preset_id": "preset_20",
            "dispute_number": 20,
            "amount_usd": 125.00,
            "card_network": "Visa",
            "reason_code": "10.4",
            "issuer_bin": "411111",
            "merchant_id": "MRC-88410",
            "order_id": "ORD-91940",
            "customer_email": "m.tanaka@corp-mail.io",
            "device_fingerprint": "fp_2b90e44a",
            "ip_address": "192.0.2.88",
            "carrier_tracking_id": "1Z999AA10255110931",
            "carrier_gps_attached": False,
            "billing_address": "1201 3rd Ave, Seattle, WA 98101",
            "shipping_address": "1201 3rd Ave, Seattle, WA 98101",
            "prior_orders": [
                {
                    "order_id": "ORD-782104",
                    "days_ago": 180,
                    "amount_usd": 94.00,
                    "undisputed": True,
                    "device_fingerprint": "fp_2b90e44a",
                    "ip_address": "192.0.2.88",
                    "email": "m.tanaka@corp-mail.io",
                },
                {
                    "order_id": "ORD-769441",
                    "days_ago": 245,
                    "amount_usd": 112.50,
                    "undisputed": True,
                    "device_fingerprint": "fp_2b90e44a",
                    "ip_address": "192.0.2.88",
                    "email": "m.tanaka@corp-mail.io",
                },
            ],
            "submitted_fields": [
                "order_receipt",
                "avs_match",
                "carrier_tracking_id",
                "ce3_prior_orders",
            ],
            "win_prob_estimate": 0.71,
        },
    },
}
