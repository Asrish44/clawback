<div align="center">

# Clawback

**Payment Chargeback & Dispute Defense Workbench powered by Vectorize Hindsight**

*Stop burning Stripe's single upload slot on generic representment letters. Remember every issuer's unwritten habits, isolate merchant PII, suppress TC40 fraud counts, and prove every claim.*

<p>
  <a href="https://clawback-murex.vercel.app"><img alt="Live App" src="https://img.shields.io/badge/Live%20Workbench-Vercel-000000?style=flat-square&logo=vercel" /></a>
  <a href="https://clawback-xj39.onrender.com/health"><img alt="API Status" src="https://img.shields.io/badge/API-Render-46E3B7?style=flat-square&logo=render&logoColor=0F172A" /></a>
  <img alt="Memory" src="https://img.shields.io/badge/Memory-Hindsight%20Cloud-132642?style=flat-square" />
  <img alt="LLM" src="https://img.shields.io/badge/LLM-Groq%20gpt--oss--120b-F55036?style=flat-square" />
  <img alt="Eval" src="https://img.shields.io/badge/Live%20A%2FB%20Eval-16%2F20%20vs%209%2F20-059669?style=flat-square" />
  <img alt="Tests" src="https://img.shields.io/badge/Logic%20Tests-11%2F11%20Passing-059669?style=flat-square" />
</p>

**[Open Live Workbench](https://clawback-murex.vercel.app)** &nbsp;·&nbsp; **[Live API Health](https://clawback-xj39.onrender.com/health)** &nbsp;·&nbsp; **[Pitch Deck](docs/Clawback_CodeCorps_Deck.pptx)** &nbsp;·&nbsp; **[Eval Output](backend/eval_results.json)**

</div>

---

## The Problem

Unwritten issuing-bank evidence preferences drive a **>35-point win-rate spread** across identical chargeback reason codes. Merchants get **one representment upload slot** on Stripe, and every lost fraud dispute pushes them closer to **Visa's 1.50% VAMP fraud-to-sales ceiling**. Stateless LLMs draft polite letters that miss BIN-specific rejection quirks, misclassify Visa CE 3.0 eligibility, miss repeat fraud rings, and can fabricate tracking or order IDs.

**Clawback** closes the loop with **Vectorize Hindsight persistent memory** across four tiers (`World Facts`, `Experiences`, `Observations`, `Mental Models`)—combining deterministic ROI/upload gates, two-bank PII isolation, versioned policy supersession, real `reflect()` playbooks, and zero-fabrication Pydantic guardrails.

---

## Live Demo & Workbench UI

- **Frontend:** https://clawback-murex.vercel.app
- **Backend API:** https://clawback-xj39.onrender.com
- **Health Probe:** https://clawback-xj39.onrender.com/health?force=true

### UI Panels & Interactive Controls

| Panel / Control | What It Does |
| --- | --- |
| **Header Status Pill** | Driven live by `GET /health` — renders **`Hindsight Cloud ● Live`** only when cloud `recall()` succeeds, or **`Local SQLite Fallback (Hindsight Unreachable)`** with an error tooltip. Never hardcoded. |
| **Live Dispute Simulator** | Switch presets (`#1`, `#5`, `#20`), adjust amount (`$20` vs. `$125` flips `FIGHT` ↔ `ALERT (NEGATIVE ROI)`), and toggle **Carrier GPS Coordinates** (`BLOCKED: UPLOAD SLOT PROTECTED` ↔ `READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED`). |
| **`+ Custom Dispute` Modal** | Test any arbitrary dispute ID, issuer BIN, reason code (`10.4` Visa / `4837` Mastercard), amount, device fingerprint, IP, tracking ID, and GPS status live against `POST /analyze`. |
| **Issuer Defense Playbook · `reflect()`** | Calls `GET/POST /playbook` (Hindsight `reflect(..., include_facts=True)`) to synthesize an evidence-backed defense playbook with cited memory UUIDs and explicit fallback flag. |
| **Teach New Issuer Rule · Policy Supersession** | Submits a new rule via `POST /policies/teach` (with a 1-click BIN `411111` sample). Scrubs PII, retains the update under a deterministic `document_id`, and renders the prior rule struck through with a `SUPERSEDED` badge. |
| **Compare: Memory OFF vs. ON** | Calls `POST /compare` to run the same Groq model against empty memory vs. recalled Hindsight Cloud memories and display the verdict/evidence/citation diff side by side. |
| **Memory Bank (`N`) Drawer** | Calls `GET /memories` to inspect persisted memories and live `store_mode` (`hindsight_cloud` / `sqlite_fallback`) across refreshes. |
| **Live Hindsight Trace Drawer** | Calls `GET /trace` to show the rolling log of `recall()`, `reflect()`, and `retain()` calls with real `bank_id`, backend, ms latency, and returned memory IDs. |
| **Verify Live Memory Modal** | Calls rate-limited `POST /eval/smoke` (5 runs / 60s) across 4 representative disputes and returns real backend, latency, and per-case pass/fail JSON. |
| **Packet Export & Theme** | When unlocked, exports a verified representment dossier via **Download JSON** or **Print / Save PDF** (`window.print()`). Includes a persistent Light/Dark mode toggle. |

---

## Architecture & Two-Bank Isolation

```mermaid
flowchart LR
    UI["Next.js Workbench<br/>(Vercel)"] -->|REST / CORS| API["FastAPI Backend<br/>(Render)"]
    BAND["Band AI Agent<br/>@vhaneesh2/clawback"] -->|/analyze, /memories| API

    API --> GATE["Deterministic Gates<br/>ROI < $35 · GPS Slot Lock"]
    API --> PII["scrub_pii()<br/>Emails · PANs · Phones<br/>Addresses · Names"]

    API -->|"case specifics<br/>(per-merchant)"| MB["Hindsight Bank 1<br/>clawback-merchant-{merchant_id}"]
    PII -->|"anonymized patterns<br/>(cross-merchant)"| SB["Hindsight Bank 2<br/>clawback-issuer-intel"]

    MB & SB -->|"recall() / reflect() / retain()"| LLM["Groq Synthesis<br/>openai/gpt-oss-120b"]
    LLM --> GUARD["enforce_zero_fabrication()<br/>Strict Pydantic AuditResponse"]

    API -.->|"explicit error log<br/>never disguised"| SQL["SQLite Fallback<br/>+ rule_based_checklist()"]
```

### Shared Bank vs. Merchant Bank

| Bank ID | Scope | What Is Stored | PII Protection |
| --- | --- | --- | --- |
| `clawback-merchant-{merchant_id}` | Single merchant | Case-specific dispute outcomes, submitted evidence lists, and internal audit context (`POST /feedback`). | Isolated per `merchant_id`; never queried by other merchants. |
| `clawback-issuer-intel` | Shared across merchants | Cross-merchant issuer BIN habits, reason-code rejection patterns, CE 3.0 rules, and versioned issuer policies (`/analyze`, `/policies/teach`, `/compare`, `/feedback`). | Every `retain()` passes through deterministic `scrub_pii()` in `backend/pii.py`, stripping emails, phone numbers, card PANs, street addresses, and cardholder names while preserving BINs, reason codes, order IDs, and tracking terms. |

---

## How Vectorize Hindsight Is Used

`HindsightBridge` in `backend/main.py` connects via the official `hindsight-client` Python SDK (resolving `HINDSIGHT_BASE_URL`, then `HINDSIGHT_API_URL`, defaulting to `https://api.hindsight.ai`):

| SDK Call | Where It Runs | Parameters & Purpose |
| --- | --- | --- |
| `client.create_bank()` | `ensure_bank()` (once per bank) | Initializes each bank with `name="Clawback Dispute Ops"`, `mission=BANK_MISSION`, and strict factual disposition (`disposition_skepticism=4`, `disposition_literalism=5`, `disposition_empathy=1`). |
| `client.recall()` | `POST /analyze`, `POST /compare`, `GET /health`, `POST /eval/smoke` | Synchronous retrieval scoped by `tags=[f"bin:{issuer_bin}", f"rc:{reason_code}"]`, returning real Hindsight memory UUIDs, text, tier, and latency. Also serves as the live probe for `/health`. |
| `client.retain()` | `POST /feedback`, `POST /policies/teach` | Writes structured outcomes and policy updates with idempotent `document_id`, ISO-8601 UTC `timestamp`, `context`, `metadata` (stringified dict including `status: "active"` / `"superseded"`), and `tags` (`bin:<issuer>`, `rc:<reason_code>`). |
| `client.reflect()` | `GET /playbook`, `POST /playbook` | Calls `reflect(..., budget=budget, context=context, tags=tags, include_facts=True)` to synthesize an issuer defense playbook grounded in cited memory UUIDs (`based_on`). Returns `memory_backend: "sqlite_fallback"` (`reflect_available: false`) if unreachable. |
| `client.list_memories()` | `GET /memories` | Hydrates the **Memory Bank (`N`)** drawer with persisted cloud memories and real `store_mode`. |

All cloud exceptions are logged via `_safe_error_summary()` (extracting status, reason, and body without exposing headers or keys). Every `recall()`, `reflect()`, and `retain()` call is appended to the rolling trace returned by `GET /trace`.

---

## Live 20-Dispute Same-Model A/B Evaluation

Full raw results: [`backend/eval_results.json`](backend/eval_results.json) (`run_id=70ea1292`, timestamp `2026-12-25T14:30:12Z`).

- **Design:** Balanced 20-dispute replay across 5 categories (4 `low_aov_alert`, 4 `missing_gps_block`, 4 `repeat_fraud_ring`, 4 `ce3_qualifying`, 4 `clean_winnable`).
- **Same model, same prompt:** Both arms run **`openai/gpt-oss-120b` on Groq** (`20/20` live LLM calls each, **0 deterministic fallbacks**) with the identical prompt template.
- **Arms:** Stateless baseline uses an **empty throwaway Hindsight Cloud bank** (`clawback-eval-empty-70ea1292`); treatment uses a **populated live Hindsight Cloud eval bank** (`clawback-eval-mem-70ea1292`). Both banks are deleted via `delete_bank()` after the run (`cleaned_up: true`).
- **Command:** `python backend/eval_replay.py --live --delay 3.0` (`--delay 3.0` + `max_retries=2` to pace Groq burst rate limits).

| Metric | Stateless Groq Baseline (`openai/gpt-oss-120b`, Empty Bank) | Clawback + Live Hindsight Cloud (`openai/gpt-oss-120b`) | Delta |
| --- | :---: | :---: | :---: |
| **Memory Backend** | `hindsight_empty_bank: 20` | `hindsight_cloud: 20` | Live Cloud |
| **LLM Backend** | `openai/gpt-oss-120b: 20` | `openai/gpt-oss-120b: 20` | Identical |
| **Exact Match (all 4 checks)** | `9/20` (`45%`) | **`16/20` (`80%`)** | **`+7`** |
| **Bad Uploads Blocked** | `4/8` *(low-AOV only; `0/4` missing GPS)* | **`8/8`** *(low-AOV + all `4/4` missing GPS)* | **`+4`** |
| **60d Repeat Fraud Rings Flagged** | `0/4` | **`4/4`** | **`+4`** |
| **CE 3.0 Recall** | `4/4` | `4/4` | `0` |
| **CE 3.0 Precision (False Positives)** | `4/13` (`30.8%`, **9 FPs**) | **`4/4` (`100%`, 0 FPs)** | **`+69.2 pp`** |
| **Valid / Total Cited Memory UUIDs** | `0/0` | **`61/61` (`100%`)** | Live citations |
| **Triage Accuracy** | `20/20` (`100%`) | `16/20` (`80%`) | **`-4`** *(see below)* |
| **Avg Recall Latency** | `1,040.2 ms` | `1,196.0 ms` | `+155.8 ms` |
| **Avg Total Latency** | `2,782.1 ms` | `14,351.1 ms` | `+11,569.0 ms` |

### Why Triage Accuracy Was `16/20` vs. `20/20`
On all four `missing_gps_block` disputes (`#5`, `#6`, `#7`, `#8`), the treatment LLM read the BIN `411111` GPS-block memories, **correctly** set `upload_blocked: true` and `missing_fields: ["carrier_gps_coordinates"]`, and then conservatively returned `triage_action: "ALERT"` instead of `"FIGHT"` because the upload cannot proceed yet. The replay rubric expects `triage_action: "FIGHT"` + `upload_blocked: true` (worth fighting *once* GPS is attached). In the live workbench (`POST /analyze`), deterministic ROI/readiness gates separate economic triage (`FIGHT` vs. `ALERT`) from the upload-slot lock.

### Live Render Production Smoke Checks (`https://clawback-xj39.onrender.com`)

| Endpoint | HTTP | Observed Live Output |
| --- | :---: | --- |
| `GET /health?force=true` | `200` | `memory_backend: "hindsight"`, `hindsight_reachable: true`, `hindsight_base_url: "https://api.hindsight.ai"`, `hindsight_error: null`, `llm_backend: "openai/gpt-oss-120b"` |
| `GET /playbook?bin=411111&reason_code=10.4&card_network=Visa` | `200` | `memory_backend: "hindsight"`, `source: "hindsight_reflect"`, `reflect_available: true`, `19` cited memories (`5,854 ms`) |
| `POST /eval/smoke` | `200` | `4/4` passed, `memory_backend: "hindsight"`, `hindsight_reachable: true` (`7,220 ms`) |

---

## Honest Limitations

- **Synthetic evaluation dataset:** The 20-dispute replay in `backend/eval_replay.py` uses synthetic scenarios focused on Visa `10.4` / BIN `411111` (4 cases per category). It validates memory retrieval, citation grounding, fraud-ring recall, and rule adherence—it is **not** a benchmark on historical production chargeback settlements.
- **Triage vs. upload-block conflation without post-gate:** In the raw LLM A/B eval (`run_id=70ea1292`), memory caused the model to shift `#5, #6, #7, #8` from `FIGHT` to `ALERT` (`-4` triage accuracy) even though it correctly blocked upload and identified `carrier_gps_coordinates`. Keeping deterministic triage and readiness gates separate from LLM synthesis is required in production.
- **Groq latency & burst rate limits:** Treatment avg latency jumped from `2,782.1 ms` to `14,351.1 ms` during `eval_replay.py --live`, largely driven by larger recalled-memory prompts and Groq `429` retry backoff (`max_retries=2`, `--delay 3.0`).
- **Fallback model availability:** On the current Groq organization, the configured secondary model (`qwen/qwen3-32b`) returns HTTP `404 model_not_found`. All 40/40 live eval calls ran on `openai/gpt-oss-120b`.
- **Deterministic logic tests ≠ LLM benchmark:** `pytest backend/test_guards.py` and `rule_based_checklist()` are **deterministic logic tests** verifying safety gates, PII scrubbing, policy supersession, and malformed-JSON fallback—never treat them as LLM accuracy scores.
- **Cloud fallback & cold starts:** If `HINDSIGHT_API_KEY` is missing, exhausted (`402`), or unreachable, the backend intentionally drops to local SQLite and labels responses `sqlite` / `sqlite_fallback` (with `reflect_available: false`). The Render free-tier instance may also take ~30–50 seconds to wake after idle periods.
- **Single-tenant demo auth:** The workbench is an operational MVP without full OAuth/RBAC tenant login or live Stripe webhook ingestion.

---

## API Reference

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Probes live Hindsight Cloud `recall()` reachability and reports backend/LLM status safely (no keys leaked). |
| `GET` | `/presets` | Returns the 3 Visa `10.4` dispute presets (`#1`, `#5`, `#20`) and live win-rate learning curve. |
| `POST` | `/analyze` | Deterministic ROI/upload gate + two-bank Hindsight `recall()` + guarded Groq synthesis + active/superseded policies. |
| `POST` | `/feedback` | Dual-bank `retain()` (`clawback-merchant-*` + PII-scrubbed `clawback-issuer-intel`) with idempotent `document_id`. |
| `GET` | `/memories` | Lists persisted memories and current `store_mode` (`hindsight_cloud` / `sqlite_fallback`). |
| `GET` | `/policies` | Returns active and superseded versioned issuer rules for a `bin` and `reason_code`. |
| `POST` | `/policies/teach` | Scrubs PII, supersedes the prior rule, and retains the updated version under a deterministic `document_id`. |
| `GET` / `POST` | `/playbook` | Runs live Hindsight `reflect()` to synthesize an issuer defense playbook with cited memory UUIDs. |
| `POST` | `/compare` | Runs the same Groq model side by side with empty memory vs. recalled memory. |
| `GET` | `/trace` | Returns the rolling trace of `recall()`, `reflect()`, and `retain()` calls with bank IDs, latency, and IDs. |
| `POST` | `/eval/smoke` | Rate-limited (5 runs / 60s) live verification across 4 representative disputes returning real pass/fail JSON. |

---

## Deterministic Logic Tests vs. Live Replay Eval

```bash
# Deterministic logic tests (NOT an LLM benchmark): 11 fast unit tests
pytest backend/test_guards.py -v

# Live same-model A/B replay eval against Hindsight Cloud + Groq
python backend/eval_replay.py --live --delay 3.0
python backend/eval_replay.py --live --limit 6
python backend/eval_replay.py --live --no-cleanup
```

Coverage in `backend/test_guards.py` (deterministic logic tests):
- Negative-ROI gate (`amount_usd=20.0` → `ALERT`)
- BIN `411111` Visa `10.4` missing `carrier_gps_coordinates` upload block
- `enforce_zero_fabrication()` rejection of invented tracking (`1Z...`) and order (`ORD-...`) IDs
- `synthesize_with_guard()` fallback to `rule_based_checklist()` on malformed Groq JSON
- Hindsight URL resolution (`HINDSIGHT_BASE_URL` → `HINDSIGHT_API_URL` → `https://api.hindsight.ai`)
- Honest `/health` and `/playbook` `sqlite_fallback` reporting with zero credential leakage
- `retain()` forwarding `document_id`, ISO-8601 `timestamp`, `context`, `tags`, and bank `mission`
- `scrub_pii()` removal of emails, phone numbers, PANs, street addresses, and cardholder names
- Two-bank isolation proving PII never reaches `clawback-issuer-intel`
- Policy supersession versioning and visibility in `POST /analyze`
- `POST /eval/smoke` honest fallback reporting and `429` rate limiting (5 runs / 60s)

---

## Band AI Remote Agent

`backend/band_agent.py` connects Clawback as **`@vhaneesh2/clawback`** on Band AI using Groq's OpenAI-compatible API and live tool calls to `/analyze` and `/memories`:
- `@Clawback Analyze preset_20 on BIN 411111`
- `@Clawback What memories do we have for BIN 411111?`

---

## Local Quickstart

### 1. Backend

```bash
cd backend
cp .env.example .env
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

### 2. Frontend

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

### Environment Variables

| Variable | Location | Required | Default / Notes |
| --- | --- | :---: | --- |
| `HINDSIGHT_API_KEY` | Backend / Render | Optional* | Funded Hindsight Cloud key (or self-hosted). *Falls back transparently to SQLite if unset/unreachable.* |
| `HINDSIGHT_BASE_URL` | Backend / Render | Optional | Also accepts `HINDSIGHT_API_URL`; defaults to `https://api.hindsight.ai`. |
| `HINDSIGHT_BANK_ID` | Backend / Render | Optional | Default bank ID (`clawback-dispute-ops`). |
| `GROQ_API_KEY` | Backend / Render | Optional* | Powers `openai/gpt-oss-120b` synthesis and A/B eval. *Falls back to `rule_based_checklist()`.* |
| `ALLOWED_ORIGINS` | Backend / Render | Optional | Defaults to `*`; `https://*.vercel.app` is also matched by regex. |
| `NEXT_PUBLIC_API_URL` | Frontend / Vercel | Optional | Defaults to `http://localhost:8000` (set to `https://clawback-xj39.onrender.com` on Vercel). |

---

## References

- [Hindsight GitHub](https://github.com/vectorize-io/hindsight)
- [Hindsight Docs](https://hindsight.vectorize.io/)
- [Vectorize Agent Memory](https://vectorize.io/what-is-agent-memory)

## Team CodeCorps

- **Asrish Varma** (Team Lead)
- **Jayathi Naidu**
- **Vignesh Vasanth**
- **Haasini Mullapudi**
- **Haneesh Vudhayagiri**
