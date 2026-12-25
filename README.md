<div align="center">

# Clawback

**Payment Chargeback & Dispute Defense Workbench powered by Vectorize Hindsight**

*Stop burning Stripe's single upload slot on generic representment letters. Remember every issuer's unwritten habits, isolate merchant PII, suppress TC40 fraud counts, and prove every claim.*

<p>
  <a href="https://clawback-murex.vercel.app"><img alt="Live App" src="https://img.shields.io/badge/Live%20Workbench-Vercel-000000?style=flat-square&logo=vercel" /></a>
  <a href="https://clawback-xj39.onrender.com/health"><img alt="API Status" src="https://img.shields.io/badge/API-Render-46E3B7?style=flat-square&logo=render&logoColor=0F172A" /></a>
  <img alt="Memory" src="https://img.shields.io/badge/Memory-Hindsight%20Cloud-132642?style=flat-square" />
  <img alt="LLM" src="https://img.shields.io/badge/LLM-Groq%20gpt--oss--120b-F55036?style=flat-square" />
  <img alt="Tests" src="https://img.shields.io/badge/Guard%20Tests-11%2F11%20Passing-059669?style=flat-square" />
</p>

**[Open Live Workbench](https://clawback-murex.vercel.app)** &nbsp;·&nbsp; **[Live API Health](https://clawback-xj39.onrender.com/health)** &nbsp;·&nbsp; **[Pitch Deck](docs/Clawback_CodeCorps_Deck.pptx)** &nbsp;·&nbsp; **[Eval Output](backend/eval_results.json)**

</div>

---

## The Problem

Unwritten issuing-bank evidence preferences drive a **>35-point win-rate spread** across identical chargeback reason codes. Merchants get **one representment upload slot** on Stripe, and every lost fraud dispute pushes them closer to **Visa's 1.50% VAMP fraud-to-sales ceiling**. Stateless LLMs draft polite letters that miss BIN-specific rejection quirks, miss qualifying Visa CE 3.0 orders, miss repeat fraud rings, and can fabricate tracking or order IDs.

**Clawback** closes the loop with **Vectorize Hindsight persistent memory** across four tiers (`World Facts`, `Experiences`, `Observations`, `Mental Models`)—combining deterministic ROI/upload gates, two-bank PII isolation, versioned policy supersession, real `reflect()` playbooks, and zero-fabrication Pydantic guardrails.

---

## Live Demo & 30-Second Walkthrough

- **Frontend:** https://clawback-murex.vercel.app
- **Backend API:** https://clawback-xj39.onrender.com
- **Health Probe:** https://clawback-xj39.onrender.com/health?force=true

| Action | What You'll See |
| --- | --- |
| **1. Check Header Status Pill** | Real backend status driven by `/health` — displays **`Hindsight Cloud ● Live`** only when cloud `recall()` succeeds, never a hardcoded badge. |
| **2. Click `$20` vs. `$125` Simulator** | Amount `< $35` flips triage live from `FIGHT` to `ALERT (NEGATIVE ROI)` and protects the upload slot. |
| **3. Toggle Carrier GPS (Dispute `#5` / `#20`)** | Unchecked → `BLOCKED: UPLOAD SLOT PROTECTED`. Checked → `READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED` + **Download JSON** & **Print / Save PDF** dossier export. |
| **4. Click `Save & Supersede` (Teach It Live)** | Enter a new issuer rule (or use the 1-click sample). The rule is PII-scrubbed, retained under a deterministic `document_id`, and the prior rule renders struck through as `SUPERSEDED`. |
| **5. Click `Compare: Memory OFF vs. ON`** | Runs the **exact same Groq model** and prompt template against empty memory vs. live Hindsight Cloud and renders the verdict/citation diff side by side. |
| **6. Click `Generate Playbook` & `Verify Live Memory`** | Calls live Hindsight `reflect()` for an issuer playbook with UUID citations, opens **Live Hindsight Trace**, and executes `POST /eval/smoke` live. |

---

## Architecture

```mermaid
flowchart LR
    UI["Next.js Workbench<br/>(Vercel)"] -->|REST / CORS| API["FastAPI Backend<br/>(Render)"]
    BAND["Band AI Agent<br/>@vhaneesh2/clawback"] -->|/analyze, /memories| API

    API --> GATE["Deterministic Gates<br/>ROI < $35 · GPS Slot Lock"]
    API --> PII["scrub_pii()<br/>Emails · PANs · Phones<br/>Addresses · Names"]

    API -->|"case specifics"| MB["Hindsight Bank 1<br/>clawback-merchant-{id}"]
    PII -->|"anonymized patterns"| SB["Hindsight Bank 2<br/>clawback-issuer-intel"]

    MB & SB -->|"recall() / reflect() / retain()"| LLM["Groq Synthesis<br/>openai/gpt-oss-120b"]
    LLM --> GUARD["enforce_zero_fabrication()<br/>Strict Pydantic AuditResponse"]

    API -.->|"explicit error log<br/>never disguised"| SQL["SQLite Fallback<br/>+ rule_based_checklist()"]
```

---

## Key Differentiators

| Capability | How It Works |
| --- | --- |
| **Two-Bank PII Isolation** | Splits storage into merchant-scoped banks (`clawback-merchant-{merchant_id}`) for case specifics and a shared anonymized bank (`clawback-issuer-intel`) for cross-merchant BIN intelligence. |
| **Pre-Retain PII Scrubber** | Deterministic `scrub_pii()` in `backend/pii.py` strips emails, phone numbers, card PANs, street addresses, and cardholder names before every `retain()` to `clawback-issuer-intel`, verified by unit tests. |
| **Visible Policy Supersession** | `POST /policies/teach` retains updates with a deterministic `document_id`, ISO-8601 `timestamp`, `context`, and `tags`—marking prior versions `SUPERSEDED` in both metadata and the UI. |
| **Real `reflect()` Playbooks** | `GET/POST /playbook` calls Hindsight `reflect(..., include_facts=True)` and returns cited memory UUIDs; if unreachable, returns explicit `memory_backend: "sqlite_fallback"` (`reflect_available: false`). |
| **Zero-Fabrication Guardrails** | `enforce_zero_fabrication()` rejects any cited memory ID, tracking ID (`1Z...`), order ID (`ORD-...`), or IP address absent from raw input and recalled memories. |
| **Honest Observability** | `GET /health` probes `recall()` directly (exposing `402`/auth errors truthfully without leaking keys), and `GET /trace` streams every `recall()`, `reflect()`, and `retain()` call's real `bank_id`, backend, latency, and IDs. |

---

## Live Production Verification & Same-Model A/B Eval

### Live Render Production Checks (`https://clawback-xj39.onrender.com`)

| Endpoint | HTTP | Observed Live Output |
| --- | --- | --- |
| `GET /health?force=true` | `200` | `memory_backend: "hindsight"`, `hindsight_reachable: true`, `hindsight_error: null`, `llm_backend: "openai/gpt-oss-120b"` |
| `GET /playbook?bin=411111&reason_code=10.4` | `200` | `memory_backend: "hindsight"`, `source: "hindsight_reflect"`, `reflect_available: true`, `19` cited memories (`5854 ms`) |
| `POST /eval/smoke` | `200` | `4/4` passed, `memory_backend: "hindsight"`, `hindsight_reachable: true` (`7220 ms`) |

### Same-Model A/B Evaluation (`backend/eval_replay.py --live --limit 6`)

Both arms run the **exact same Groq model (`openai/gpt-oss-120b`)** and **exact same prompt template**—comparing an empty throwaway Hindsight bank (`hindsight_empty_bank`) against a populated live Hindsight Cloud eval bank (`hindsight_cloud`) with automatic `delete_bank()` teardown. Full raw JSON: [`backend/eval_results.json`](backend/eval_results.json) (`run_id=d2bea642`).

| Metric | Memory OFF (Empty Bank) | Memory ON (Live Hindsight Cloud) | Delta |
| --- | :---: | :---: | :---: |
| **Exact Match (all 4 checks)** | `3/6` | **`5/6`** | **+2** |
| **Bad Uploads Blocked** | `3/5` | **`5/5`** | **+2** |
| **Valid / Total Citations** | `0/0` | **`68/68`** | **100% precision** |
| **Triage Accuracy** | `6/6` | `5/6` | `-1` |
| **Avg Total Latency (ms)** | `1354.5 ms` | `7360.0 ms` | `+6005.5 ms` (burst Groq `429` retries) |
| **Memory Backends** | `hindsight_empty_bank: 6` | `hindsight_cloud: 6` | Live Cloud |

> Note: We report raw uninflated run outputs including latency overhead and fallback counts (`deterministic_fallback` triggered during burst Groq `429` rate limits). Re-run anytime with `python backend/eval_replay.py --live`.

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
| `GET`/`POST` | `/playbook` | Runs live Hindsight `reflect()` to synthesize an issuer defense playbook with cited memory UUIDs. |
| `POST` | `/compare` | Runs the same Groq model side by side with empty memory vs. recalled memory. |
| `GET` | `/trace` | Returns the rolling trace of `recall()`, `reflect()`, and `retain()` calls with bank IDs, latency, and IDs. |
| `POST` | `/eval/smoke` | Rate-limited (5 runs / 60s) live verification across 4 representative disputes returning real pass/fail JSON. |

---

## Automated Tests & Evaluation

```bash
# 11 deterministic guardrail, PII-scrubbing, supersession, and fallback tests
pytest backend/test_guards.py -v

# Live same-model A/B evaluation against Hindsight Cloud + Groq
python backend/eval_replay.py --live
python backend/eval_replay.py --live --limit 6
python backend/eval_replay.py --live --no-cleanup
```

Test coverage in `backend/test_guards.py`:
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
