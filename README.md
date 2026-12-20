# Clawback — Chargeback Evidence Workbench

Unwritten issuing-bank evidence preferences drive a >35-point win-rate spread across representments, leaving teams one bad submission away from burning Stripe's single upload slot or breaching Visa's 1.50% VAMP fraud-to-sales ceiling. Clawback uses Vectorize Hindsight persistent memory across four tiers—World Facts, Experiences, Observations, and Mental Models—to recall issuer-specific quirks, attach qualifying CE 3.0 orders that suppress TC40 reporting, block incomplete packets, and retain bank outcomes into future disputes.

## Live Demo

- **Frontend:** https://clawback-murex.vercel.app
- **Backend API:** https://clawback-xj39.onrender.com

## Why Clawback

- **20-Dispute Chronological Replay Results:** Beats the Stateless LLM Baseline across every metric — Triage Accuracy `20/20` (vs. `16/20`), Bad Uploads Blocked `8/8` (vs. `0/8`), Zero-Fabrication Probes Rejected `20/20` (vs. `0/20`), Clean Outputs Verified `20/20`, Visa CE 3.0 Matches Caught `4/4` (vs. `0/4`), 60-Day Repeat Fraud Rings Flagged `4/4` (vs. `0/4`), and Overall Pass Rate `20/20` (vs. `4/20`).
- **Live Band AI Remote Agent:** Connected as **`@vhaneesh2/clawback`** via `backend/band_agent.py`, calling the live `/analyze` and `/memories` endpoints inside Band AI chat rooms.
- **Cost-Aware Action Triage:** Automatically routes negative-ROI disputes (`<$35` or low win probability) to Pre-Dispute Alerts while defending high-value claims (`≥$35`).
- **"Teach It Live" Closed Loop:** Log any bank rejection reason via `POST /feedback` (`retain()`) and immediately watch the next `/analyze` recall adapt and lock the upload slot (`enforce_zero_fabrication()`).
- **Resilient Fallback:** Cascades Groq `openai/gpt-oss-120b` → `qwen/qwen3-32b` → deterministic SQLite `rule_based_checklist()` fallback so bad tool calls never fabricate evidence.

What to click in 10 seconds:
- **Try `$20` vs. `$125` gate:** In the Live Dispute Simulator, switch the amount to `$20` to flip triage live from `FIGHT` to `ALERT (NEGATIVE ROI)`, then restore `$125`.
- **Toggle GPS lock:** On Dispute `#5` or `#20`, check **Attach Carrier GPS Coordinates** to unlock the `BLOCKED: UPLOAD SLOT PROTECTED` gate into `READY TO SUBMIT · 1/1 UPLOAD SLOT UNLOCKED`.
- **Click `+ Custom Dispute` & Export Evidence Packet:** Run arbitrary Visa `10.4` or Mastercard `4837` inputs through `POST /analyze`, then export via **Download JSON** or **Print / Save PDF** and inspect persisted entries in **Memory Bank (N)**.

## Stack & Core API

| Layer | Implementation | Role |
| --- | --- | --- |
| Frontend | Next.js (App Router, TypeScript, Tailwind CSS) | Split-screen baseline vs. Clawback audit workbench, live simulator, custom dispute modal, memory bank drawer, and win-rate curve |
| Backend API | FastAPI (`/presets`, `/analyze`, `/feedback`, `/memories`) | Deterministic Fight-vs.-Alert gating, memory recall/retain/list orchestration, and CORS-enabled REST API |
| LLM Synthesis | Groq (`openai/gpt-oss-120b` primary / `qwen/qwen3-32b` fallback) | Structured `AuditResponse` synthesis over recalled memories and dispute metadata |
| Persistent Memory | Vectorize Hindsight (`hindsight-client`) | Multi-tier `recall()`, `retain()`, and `list_memories()` across World Facts, Experiences, Observations, and Mental Models |
| Guardrails | Pydantic (`AuditResponse.model_validate_json()`, `enforce_zero_fabrication()`) | Rejects any cited memory ID, tracking ID, IP address, or prior order absent from raw payload/memories |
| Offline Fallback | Local SQLite (`clawback_memory.db`) + `rule_based_checklist()` | Seamless degradation when `HINDSIGHT_API_KEY` or `GROQ_API_KEY` is unset, uncredited, or times out |

## Verification

Run the deterministic backend guardrail suite:

```bash
pytest backend/test_guards.py
```

Covered edge cases:
1. `amount_usd=20.0` triggers `triage_action == "ALERT"` (negative ROI gate) and blocks upload.
2. BIN `411111` Visa `10.4` missing `carrier_gps_coordinates` blocks upload and lists `"Missing: carrier GPS coordinates"`.
3. `enforce_zero_fabrication()` raises `ValueError` for invented tracking IDs (`1Z...`) or prior order IDs (`ORD-...`) absent from raw payload and recalled memories.
4. `synthesize_with_guard()` falls back cleanly to `rule_based_checklist()` when Groq returns malformed JSON.

## 20-Dispute Chronological Replay Evaluation

Run the standalone replay against an isolated temporary SQLite database (read-only import of `backend/main.py`, live deployments untouched):

```bash
pytest backend/test_guards.py
python backend/eval_replay.py
```

| Metric | Stateless LLM Baseline | Clawback |
| --- | --- | --- |
| Triage Accuracy (<$35 Alert vs. >=$35 Fight) | 16/20 | 20/20 |
| Bad Uploads Blocked (Zero-Fabrication Gate) | 0/8 | 8/8 |
| Zero-Fabrication Probes Rejected (`enforce_zero_fabrication`) | 0/20 | 20/20 |
| Clean Outputs Verified (`enforce_zero_fabrication`) | N/A | 20/20 |
| Visa CE 3.0 Matches Caught | 0/4 | 4/4 |
| 60-Day Repeat Fraud Rings Flagged | 0/4 | 4/4 |
| Overall Pass Rate | 4/20 | 20/20 |

## Band AI Remote Agent Integration

`backend/band_agent.py` connects a standalone Clawback Chargeback Agent to Band AI (registered as **`@vhaneesh2/clawback`**), using Groq's OpenAI-compatible API (`https://api.groq.com/openai/v1`, model `openai/gpt-oss-120b`) and live tool calls to `https://clawback-xj39.onrender.com/analyze` and `/memories` without altering `backend/main.py` or `frontend/`.

Add **Clawback** to a Band AI chat room and try:
- `@Clawback Analyze preset_20 on BIN 411111`
- `@Clawback What memories do we have for BIN 411111?`

## Local Quickstart

### 1. Backend

```bash
cd backend
cp .env.example .env
# Optional: set HINDSIGHT_API_KEY, HINDSIGHT_BASE_URL, GROQ_API_KEY, and ALLOWED_ORIGINS in .env
# Leave keys blank to run on local SQLite + deterministic rules
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Backend listens on `http://localhost:8000` (deploy on Render using root `render.yaml`: `uvicorn main:app --host 0.0.0.0 --port $PORT`).

### 2. Frontend

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Frontend listens on `http://localhost:3000`. On Vercel, set `NEXT_PUBLIC_API_URL` to your deployed backend URL.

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
