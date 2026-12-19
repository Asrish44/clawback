"""Fast deterministic guardrail unit tests for Clawback backend."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from fixtures import PRESETS, SEEDED_MEMORIES  # noqa: E402


def _seeded_memories_for(dispute_number: int) -> list[dict]:
    return [
        {
            "memory_id": m["memory_id"],
            "tier": m["tier"],
            "text": m["text"],
            "metadata": m["metadata"],
            "is_feedback": False,
        }
        for m in SEEDED_MEMORIES
        if m["min_dispute_number"] <= dispute_number
    ]


@pytest.fixture(autouse=True)
def _isolate_env_and_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests fast, offline, and isolated from live DB or API keys."""
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test_clawback.db")
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    main._AUDIT_CACHE.clear()
    main._UNAVAILABLE_MODELS.clear()
    main._GROQ_COOLDOWN_UNTIL = 0.0
    main.init_db()


def test_negative_roi_alert_gate() -> None:
    """Disputes below $35.00 must trip the deterministic ALERT gate."""
    raw = dict(PRESETS["preset_1"]["dispute"])
    raw["amount_usd"] = 20.0
    payload = main.DisputePayload(**raw)

    result = main.analyze_dispute(payload)

    assert result.triage_action == "ALERT"
    assert result.clawback_audit["upload_blocked"] is True


def test_bin_411111_missing_gps_blocks_upload() -> None:
    """BIN 411111 Visa 10.4 missing carrier GPS coordinates must block upload."""
    raw = dict(PRESETS["preset_5"]["dispute"])
    raw["carrier_gps_attached"] = False
    raw["submitted_fields"] = ["order_receipt", "avs_match", "carrier_tracking_id"]
    payload = main.DisputePayload(**raw)

    result = main.analyze_dispute(payload)

    assert result.clawback_audit["upload_blocked"] is True
    assert "Missing: carrier GPS coordinates" in result.missing_fields


def test_enforce_zero_fabrication_flags_invented_ids() -> None:
    """Any tracking ID or prior order ID absent from payload/memories must raise ValueError."""
    payload = main.DisputePayload(**PRESETS["preset_5"]["dispute"])
    memories = _seeded_memories_for(5)
    baseline = main.rule_based_checklist(payload, memories, recall_latency_ms=2, triage_action="FIGHT")

    bad_tracking = baseline.model_copy(deep=True)
    bad_tracking.clawback_audit["checklist"].append("Verified tracking 1Z999AA19999999999")
    with pytest.raises(ValueError, match="Fabricated tracking ID"):
        main.enforce_zero_fabrication(bad_tracking, payload, memories)

    bad_order = baseline.model_copy(deep=True)
    bad_order.clawback_audit["checklist"].append("Matched prior order ORD-999999")
    with pytest.raises(ValueError, match="Fabricated order ID"):
        main.enforce_zero_fabrication(bad_order, payload, memories)


def test_synthesize_with_guard_falls_back_on_malformed_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Malformed Groq JSON output must fall back cleanly to rule_based_checklist()."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_mock_key")

    class _FakeMessage:
        content = "{not valid json"

    class _FakeChoice:
        message = _FakeMessage()

    class _FakeCompletion:
        choices = [_FakeChoice()]

    class _FakeCompletions:
        def create(self, **kwargs):
            return _FakeCompletion()

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeGroq:
        def __init__(self, **kwargs):
            self.chat = _FakeChat()

    fake_groq_module = types.ModuleType("groq")
    fake_groq_module.Groq = _FakeGroq  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "groq", fake_groq_module)

    payload = main.DisputePayload(**PRESETS["preset_20"]["dispute"])
    memories = _seeded_memories_for(20)
    expected = main.rule_based_checklist(payload, memories, recall_latency_ms=2, triage_action="FIGHT")

    actual = main.synthesize_with_guard(
        dispute=payload,
        memories=memories,
        recall_latency_ms=2,
        triage_action="FIGHT",
        memory_backend="sqlite",
    )

    assert actual.llm_backend == "deterministic"
    assert actual.missing_fields == expected.missing_fields
    assert actual.cited_memory_ids == expected.cited_memory_ids
    assert actual.clawback_audit == expected.clawback_audit
