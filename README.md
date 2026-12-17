# Clawback — Chargeback Evidence Workbench

Unwritten issuing-bank evidence preferences drive a >35-point win-rate spread across representments, leaving teams one bad submission away from burning Stripe's single upload slot or breaching Visa's 1.50% VAMP fraud-to-sales ceiling. Clawback uses Vectorize Hindsight persistent memory across four tiers—World Facts, Experiences, Observations, and Mental Models—to recall issuer-specific quirks, attach qualifying CE 3.0 orders that suppress TC40 reporting, block incomplete packets, and retain bank outcomes into future disputes.

## Stack & Core API

| Layer | Implementation | Role |
| --- | --- | --- |
| Frontend | Next.js (App Router, TypeScript, Tailwind CSS) | Split-screen baseline vs. Clawback audit workbench, live simulator, memory inspector, and win-rate curve |
| Backend API | FastAPI (`/presets`, `/analyze`, `/feedback`) | Deterministic Fight-vs.-Alert gating, memory recall/retain orchestration, and CORS-enabled REST API |
| LLM Synthesis | Groq (`openai/gpt-oss-120b` primary / `qwen/qwen3-32b` fallback) | Structured `AuditResponse` synthesis over recalled memories and dispute metadata |
| Persistent Memory | Vectorize Hindsight (`hindsight-client`) | Multi-tier `recall()` and `retain()` across World Facts, Experiences, Observations, and Mental Models |
| Guardrails | Pydantic (`AuditResponse.model_validate_json()`, `enforce_zero_fabrication()`) | Rejects any cited memory ID, tracking ID, IP address, or prior order absent from raw payload/memories |
| Offline Fallback | Local SQLite (`clawback_memory.db`) + `rule_based_checklist()` | Seamless degradation when `HINDSIGHT_API_KEY` or `GROQ_API_KEY` is unset or times out |

## Local Quickstart

### 1. Backend

```bash
cd backend
cp .env.example .env
# Optional: set HINDSIGHT_API_KEY, HINDSIGHT_BASE_URL, and GROQ_API_KEY in .env
# Leave blank to run on local SQLite + deterministic rules
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Backend listens on `http://127.0.0.1:8000`.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend listens on `http://127.0.0.1:3000`.

## References

- [Hindsight GitHub](https://github.com/vectorize-io/hindsight)
- [Hindsight Docs](https://hindsight.vectorize.io/)
- [Vectorize Agent Memory](https://vectorize.io/what-is-agent-memory)

## Team The Mavericks

- **Asrish Varma** (Team Lead)
- **Jayathi Naidu**
- **Vignesh Vasanth**
- **Haasini Mullapudi**
- **Haneesh Vudhayagiri**
