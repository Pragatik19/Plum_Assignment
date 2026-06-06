# Plum — Health Insurance Claims Processing System

An automated, explainable, multi-agent system that adjudicates health-insurance
claims against a policy file. Submit member details + documents → get a decision
(`APPROVED` / `PARTIAL` / `REJECTED` / `MANUAL_REVIEW`) with an approved amount, a
confidence score, and a **full, reconstructable trace** of every check.

Built for the Plum AI Engineer assignment. **All 12 provided test cases pass.**

---

## What it does

1. **Accepts a claim** — member, treatment type, claimed amount, and one or more documents (structured content or real image/PDF uploads).
2. **Catches document problems early** — a HALT gate stops the pipeline before adjudication if the wrong document type was uploaded, a document is unreadable, or documents belong to different patients, with a *specific, actionable* message.
3. **Extracts structured info** — Groq vision OCR for real uploads; structured-content fast path for the test cases. Per-field confidence; partial reads don't fail the whole document.
4. **Makes a decision** — deterministic rules engine (limits, co-pay, network discount order, waiting-period dates) + LLM semantic mapping (diagnosis → waiting condition, diagnosis → exclusion).
5. **Explains every decision** — each agent emits structured `TraceEvent`s; the ordered trace fully reconstructs why any claim got any outcome.
6. **Degrades gracefully** — any component can fail without crashing the pipeline; the failure is recorded, confidence is lowered, and manual review is recommended.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design, [docs/COMPONENT_CONTRACTS.md](docs/COMPONENT_CONTRACTS.md) for per-component interfaces, and [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md) for the full run over all 12 cases.

---

## Architecture at a glance

```
ClaimSubmission
  → Intake           (member / policy / amount / category)
  → Verification     ── HALT gate (wrong / missing / unreadable docs)      [TC001, TC002]
  → Extraction       (Groq vision OCR  |  structured content)              [degradable]
  → Consistency      ── HALT gate (different patients)                     [TC003]
  → Adjudication     Eligibility (waiting / exclusion / pre-auth)          [TC005, TC007, TC012]
                     Coverage   (line-item coverage, per-claim limit)      [TC006, TC008]
                     Financial  (network discount → co-pay → cap)          [TC004, TC010]
  → Fraud detection  (same-day / monthly / high-value → MANUAL_REVIEW)     [TC009]
  → Synthesis        (decision + approved amount + confidence + notes)
→ PipelineResult (+ full trace)  → persisted to SQLite → returned to UI
```

**Design split:** LLMs do *fuzzy* work (classify documents, OCR, map free-text
diagnoses to policy concepts); a **deterministic rules engine** does *math and
rule application* so financial outputs are exact and reproducible. Every stage
runs inside a guard that degrades instead of crashing.

---

## Local setup

Prerequisites: Python 3.10+, Node 18+. ([uv](https://docs.astral.sh/uv/) recommended; plain `venv`/`pip` works too.)

### 1. Backend (FastAPI)

```bash
cd backend
uv venv --python 3.10 .venv && source .venv/bin/activate
uv pip install -e ".[dev]"          # or: pip install -e ".[dev]"

cp .env.example .env                # optional: add GROQ_API_KEY for real OCR
uvicorn app.main:app --reload       # http://localhost:8000  (docs at /docs)
```

> **No Groq key needed to run or evaluate.** With an empty key the system uses
> deterministic offline heuristics, so all tests and all 12 evals pass. Add a key
> to enable real Groq vision OCR on uploaded images and LLM semantic mapping.

### 2. Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev                         # http://localhost:5173  (proxies /api → :8000)
```

Open http://localhost:5173. The **Submit** tab has one-click buttons for all 12
sample cases, a manual claim form, and a file upload (real Groq vision when a key
is set). The **Claims** tab lists processed claims; click any to re-open its full
trace.

---

## Tests & eval

```bash
cd backend && source .venv/bin/activate

pytest -q                # 52 tests: engine units, gates, semantics, 12 integration cases, API, resilience
python -m eval.run --stdout   # runs all 12 cases, writes docs/EVAL_REPORT.md
```

---

## Repository layout

```
backend/
  app/
    models/        Pydantic contracts (the component interfaces)
    policy/        policy_terms.json loader + deterministic rules engine
    llm/           Groq client wrapper + semantic service (with offline fallback)
    agents/        one agent per pipeline stage (+ adjudication/ subpackage)
    orchestrator.py  pipeline coordinator: HALT gates, trace, graceful degradation
    db/            SQLAlchemy models + repository (SQLite)
    routes/        FastAPI routers (claims, meta)
    main.py        app entry point
  data/            policy_terms.json, test_cases.json
  eval/            eval harness + report generator
  tests/           pytest suite
frontend/          React + Vite + TypeScript UI
docs/              ARCHITECTURE.md, COMPONENT_CONTRACTS.md, EVAL_REPORT.md
```

---

## Key trade-offs

- **Deterministic financials, LLM only for semantics** — exact, reproducible money math; LLMs confined to fuzzy classification/mapping where they add value.
- **Per-claim ceiling = `max(per_claim_limit, category_sub_limit)`** — the only reading consistent with all of TC006/TC008/TC010's expected outputs (see [ARCHITECTURE.md](docs/ARCHITECTURE.md) and `app/policy/engine.py`).
- **Offline-capable by design** — every LLM operation has a heuristic fallback, so the system is demoable and testable without an API key and never hard-depends on a flaky external call.
- **SQLite + in-process orchestration** — right for this scope; the 10x path (queues, per-agent workers, trace warehouse) is described in the architecture doc.
