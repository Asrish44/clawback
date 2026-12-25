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


def test_hindsight_url_resolution_and_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve HINDSIGHT_BASE_URL, fallback to HINDSIGHT_API_URL, else https://api.hindsight.ai."""
    monkeypatch.delenv("HINDSIGHT_BASE_URL", raising=False)
    monkeypatch.delenv("HINDSIGHT_API_URL", raising=False)
    assert main._resolve_hindsight_url() == "https://api.hindsight.ai"

    monkeypatch.setenv("HINDSIGHT_API_URL", "https://custom.hindsight.example/")
    assert main._resolve_hindsight_url() == "https://custom.hindsight.example"

    monkeypatch.setenv("HINDSIGHT_BASE_URL", "https://primary.hindsight.example/")
    assert main._resolve_hindsight_url() == "https://primary.hindsight.example"


def test_health_and_playbook_explicit_fallback() -> None:
    """When Hindsight is unconfigured, /health and /playbook report sqlite fallback honestly."""
    main.hindsight._cloud_cooldown_until = 0.0
    main.hindsight._health_checked_at = 0.0
    main.hindsight.last_error = None

    health = main.health_check(force=True)
    assert health["memory_backend"] == "sqlite"
    assert health["hindsight_reachable"] is False
    assert health["hindsight_key_configured"] is False
    assert "api_key" not in health
    assert "hsk_" not in str(health)
    assert "gsk_" not in str(health)

    playbook = main.get_playbook(issuer_bin="411111", reason_code="10.4", card_network="Visa")
    assert playbook["memory_backend"] == "sqlite_fallback"
    assert playbook["source"] == "sqlite_fallback"
    assert playbook["reflect_available"] is False
    assert playbook["playbook"] is None
    assert len(playbook["stored_facts"]) > 0


def test_retain_passes_document_id_timestamp_context_tags(monkeypatch: pytest.MonkeyPatch) -> None:
    """retain() forwards idempotent document_id, ISO timestamp, context, tags, and metadata."""
    captured: dict = {"retain_calls": []}

    class _FakeRetainRes:
        operation_id = "op_1234567890"

    class _FakeClient:
        def create_bank(self, **kwargs):
            captured["bank"] = kwargs

        def retain(self, **kwargs):
            captured["retain_calls"].append(kwargs)
            return _FakeRetainRes()

        def close(self):
            pass

    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_mock_key")
    monkeypatch.setattr(main.hindsight, "_get_client", lambda **kwargs: _FakeClient())
    main.hindsight._initialized_banks.clear()

    res = main.log_outcome(
        main.DisputeOutcome(
            dispute_id="DSP-TEST-0042",
            issuer_bin="411111",
            reason_code="10.4",
            decision="LOST",
            submitted_fields=["carrier_tracking_id"],
            bank_rejection_reason="Missing carrier GPS",
        )
    )

    assert res["backend"] == "hindsight"
    assert captured["bank"]["mission"]
    assert len(captured["retain_calls"]) == 2
    merchant_call, shared_call = captured["retain_calls"]
    assert merchant_call["bank_id"] == "clawback-merchant-mrc-88410"
    assert merchant_call["document_id"] == "bin-411111-rc-10.4-DSP-TEST-0042"
    assert "T" in merchant_call["timestamp"]
    assert "BIN 411111" in merchant_call["context"]
    assert "bin:411111" in merchant_call["tags"]
    assert "rc:10.4" in merchant_call["tags"]
    assert shared_call["bank_id"] == "clawback-issuer-intel"
    assert shared_call["document_id"] == "shared-bin-411111-rc-10.4-DSP-TEST-0042"


def test_scrub_pii_strips_sensitive_fields_and_preserves_signals() -> None:
    """scrub_pii() removes emails, phones, PANs, addresses, and names while keeping BIN/RC signals."""
    from pii import scrub_pii

    raw = (
        "Cardholder: Jane Doe emailed jane.doe@example.com from (415) 555-0199 "
        "about card 4111 1111 2222 3333 shipped to 742 Evergreen Terrace, Austin, TX 78701. "
        "BIN 411111 Visa 10.4 requires carrier GPS coordinates for ORD-90488."
    )
    cleaned = scrub_pii(raw, extra_names=["Jane Doe"])

    assert "jane.doe@example.com" not in cleaned
    assert "415" not in cleaned and "555-0199" not in cleaned
    assert "2222 3333" not in cleaned
    assert "742 Evergreen" not in cleaned
    assert "Jane Doe" not in cleaned
    assert "BIN 411111" in cleaned
    assert "Visa 10.4" in cleaned
    assert "carrier GPS coordinates" in cleaned
    assert "ORD-90488" in cleaned


def test_two_bank_isolation_never_sends_pii_to_shared_bank(monkeypatch: pytest.MonkeyPatch) -> None:
    """log_outcome() writes case details to merchant bank and scrubbed patterns to shared bank."""
    calls: list[dict] = []

    class _FakeClient:
        def create_bank(self, **kwargs):
            pass

        def retain(self, **kwargs):
            calls.append(kwargs)
            return types.SimpleNamespace(operation_id=f"op_{len(calls)}")

        def close(self):
            pass

    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_mock_key")
    monkeypatch.setattr(main.hindsight, "_get_client", lambda **kwargs: _FakeClient())
    main.hindsight._initialized_banks.clear()

    res = main.log_outcome(
        main.DisputeOutcome(
            dispute_id="DSP-PII-100",
            merchant_id="MRC-999",
            issuer_bin="411111",
            reason_code="10.4",
            decision="LOST",
            submitted_fields=["carrier_tracking_id"],
            bank_rejection_reason=(
                "Cardholder: Alice Smith (alice.smith@proton.me, 415-555-0142, "
                "4111-1111-2222-4444, 1201 3rd Ave, Seattle, WA 98101) missing carrier GPS"
            ),
        )
    )

    assert res["merchant_bank_id"] == "clawback-merchant-mrc-999"
    assert res["shared_bank_id"] == "clawback-issuer-intel"
    shared_calls = [c for c in calls if c["bank_id"] == "clawback-issuer-intel"]
    assert len(shared_calls) == 1
    shared_content = shared_calls[0]["content"]
    assert "alice.smith@proton.me" not in shared_content
    assert "415-555-0142" not in shared_content
    assert "2222-4444" not in shared_content
    assert "1201 3rd Ave" not in shared_content
    assert "Alice Smith" not in shared_content
    assert "missing carrier GPS" in shared_content


def test_policy_supersession_and_analyze_visibility() -> None:
    """Teaching a new rule supersedes the previous active rule and surfaces both in /analyze."""
    res = main.teach_policy(
        main.PolicyUpdateRequest(
            issuer_bin="411111",
            reason_code="10.4",
            rule_key="delivery_proof",
            rule_text="BIN 411111 Visa 10.4 requires GPS within 25m plus signed porch photo.",
        )
    )
    assert res["status"] == "superseded_and_retained"
    assert res["active_rule"]["status"] == "active"
    assert res["active_rule"]["version"] == 2
    assert len(res["superseded_rules"]) == 1
    assert res["superseded_rules"][0]["status"] == "superseded"
    assert res["superseded_rules"][0]["superseded_by"] == res["active_rule"]["rule_id"]

    audit = main.analyze_dispute(main.DisputePayload(**PRESETS["preset_5"]["dispute"]))
    assert any(p["version"] == 2 and p["status"] == "active" for p in audit.active_policies)
    assert any(p["version"] == 1 and p["status"] == "superseded" for p in audit.superseded_policies)


def test_smoke_eval_rate_limit_and_honest_backend() -> None:
    """POST /eval/smoke reports sqlite_fallback honestly offline and rate-limits after 5 runs/60s."""
    from fastapi import HTTPException

    main._SMOKE_CALL_TIMESTAMPS.clear()
    res = main.run_smoke_eval()
    assert res["total_cases"] == 4
    assert res["memory_backend"] == "sqlite_fallback"
    assert res["hindsight_reachable"] is False

    for _ in range(4):
        main.run_smoke_eval()
    with pytest.raises(HTTPException) as exc:
        main.run_smoke_eval()
    assert exc.value.status_code == 429
