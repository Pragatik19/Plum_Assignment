# Architecture — Plum Claims Processing System

## 1. The problem, restated

Adjudicating a health-insurance claim means answering, defensibly: *did the right
documents come in, are they internally consistent, is this member/treatment
eligible under the policy, how much is payable, and is anything suspicious?* The
manual process is slow and inconsistent. The system must automate it while being
**reliable** (never crash), **explainable** (reconstruct any decision), and
**intelligent** (handle messy real-world documents).

## 2. Guiding principles

1. **Separate fuzzy from exact.** LLMs are excellent at reading messy documents
   and mapping free text to concepts, and unreliable at arithmetic and rule
   precedence. So LLMs do classification / OCR / semantic mapping; a
   **deterministic rules engine** does every number and date. Financial outputs
   are therefore exact and reproducible (and unit-tested), not model-dependent.
2. **Fail soft, never hard.** Every stage runs inside a guard. A failing
   component is recorded, skipped, and the pipeline continues with what it has;
   confidence drops and manual review is flagged. A claim never 500s.
3. **The trace is the product.** Observability isn't a log added afterwards — the
   trace *is* how the system communicates. Every check appends a structured
   `TraceEvent`. The ordered list is sufficient to reconstruct the decision.
4. **Policy lives in the file, not the code.** All limits, waiting periods,
   exclusions, document requirements, and thresholds are read from
   `policy_terms.json`. The engine is generic over the policy.

## 3. Component map

```
                         ┌──────────────────────────────────────────────┐
   ClaimSubmission ─────▶│                 Orchestrator                   │
                         │  owns trace · HALT gates · graceful degrade    │
                         └──────────────────────────────────────────────┘
        │ run_stage(...) wraps every call: catch → DEGRADED event → continue
        ▼
  ┌───────────┐  ┌──────────────┐  ┌────────────┐  ┌─────────────┐
  │  Intake   │  │ Verification │  │ Extraction │  │ Consistency │   ← agents
  └───────────┘  └──────┬───────┘  └─────┬──────┘  └──────┬──────┘
                        │ HALT            │                │ HALT
                        ▼                 ▼                ▼
                 ┌──────────────────────────────────────────────┐
                 │             Adjudication agents                │
                 │  Eligibility · Coverage · Financial            │
                 └──────────────────────────────────────────────┘
                        │
                        ▼
                  ┌───────────┐      ┌────────────┐
                  │   Fraud   │ ───▶ │  Synthesis │ ──▶ ClaimDecision
                  └───────────┘      └────────────┘

  Shared services:  Policy (typed loader over policy_terms.json)
                    SemanticService (Groq + offline heuristic fallback)
                    Rules engine (pure deterministic functions)
                    Repository (SQLite persistence)
```

### Agents (one responsibility each)
- **Intake** — member exists, policy active, amount ≥ minimum, category covered. Cheap gate; needs no document content.
- **Verification** *(HALT gate)* — resolves each document's type (hint, or Groq vision for real uploads), checks required-docs presence, then readability. Produces the specific member message on failure. → **TC001, TC002**
- **Extraction** *(degradable)* — `Document → ExtractedDocument`. Structured-content fast path or Groq vision OCR, with per-field confidence. The pure `map_structured_content` is reused by the orchestrator's degraded fallback so adjudication can still run if this agent fails. → **TC011**
- **Consistency** *(HALT gate)* — cross-document patient-identity match; surfaces the specific conflicting names. → **TC003**
- **Eligibility** — exclusions (semantic match → terminal reject), waiting periods (semantic diagnosis→key, deterministic date math), pre-authorisation (high-value test thresholds). → **TC005, TC007, TC012**
- **Coverage** — per-line-item coverage (drives PARTIAL), per-claim limit gate. → **TC006, TC008**
- **Financial** — network discount → co-pay → annual cap, in that fixed order, with a labelled step list. → **TC004, TC010**
- **Fraud** — same-day/monthly counts, high-value, alteration flags → score → MANUAL_REVIEW (routes, never auto-rejects). → **TC009**
- **Synthesis** — combines all signals into the final decision + calibrated confidence + notes.

### Shared services
- **`Policy`** (`app/policy/loader.py`) — typed accessors over the raw policy dict; the single place that knows the file's shape.
- **Rules engine** (`app/policy/engine.py`) — pure functions: `compute_financials`, `check_per_claim_limit`, `waiting_period_check`, `pre_auth_required`, `classify_line_items`. No I/O, no state.
- **`SemanticService`** (`app/llm/semantic.py`) — high-level fuzzy ops, each with a Groq path **and** a deterministic heuristic fallback (used offline / on LLM error / in CI).
- **`GroqClient`** (`app/llm/client.py`) — enforces JSON structured output validated against a Pydantic schema, with bounded retries (validation errors fed back to the model) and timeouts.

## 4. Control flow & the two HALT gates

The orchestrator runs stages in sequence. Two gates can stop the pipeline before
any decision and return an `OutcomeType.DOCUMENT_ISSUE` with a member-facing
message instead of a `ClaimDecision`:

1. **Verification** — wrong/missing/unreadable documents.
2. **Consistency** — documents for different patients.

This models the assignment's "catch document problems early" requirement: no
adjudication happens, and the member is told exactly what to fix.

## 5. Graceful degradation (TC011)

`run_stage(ctx, name, fn)` wraps every agent call. It:
- honours `simulate_component_failure` for a named stage (deterministic resilience testing),
- catches any exception, appends a `DEGRADED` trace event with the error, marks the stage degraded, lowers confidence (−0.3), and returns a default so the pipeline continues.

Extraction has an extra safety net: if it fails entirely, the orchestrator
rebuilds `ExtractedDocument`s from the raw submission content via the pure
`map_structured_content`, so downstream adjudication still has facts to work on.
Synthesis then keeps the computed decision (TC011 stays `APPROVED`) but sets
`manual_review_recommended` and adds an explanatory note.

## 6. Observability model

`TraceEvent { stage, check_name, status, detail, evidence, confidence_delta,
latency_ms, sequence }`. Statuses: `PASS / FAIL / HALT / DEGRADED / WARN / INFO`.
A clean consultation produces ~20 events. Confidence is computed transparently as
`0.95 + Σ(confidence_delta)` clamped — so the trace not only explains the decision
but also *every input to the confidence number*. The full `PipelineResult`
(including trace) is stored verbatim as JSON in SQLite, so any past decision is
reconstructable from storage alone.

## 7. Notable design decisions (considered & rejected)

| Decision | Chosen | Rejected alternative | Why |
|---|---|---|---|
| Money math | Deterministic engine | LLM computes amounts | LLMs miscount; TC004/TC010 need exact, testable figures |
| Policy rules | Read from JSON at runtime | Hardcode in code | Assignment requirement; one engine serves any policy |
| Offline behaviour | Heuristic fallback for every LLM op | Hard-require Groq | Demoable/testable without a key; resilient to API outages |
| Failure handling | Per-stage guard + continue | try/except at top level | Top-level catch loses partial results and can't degrade confidence per-component |
| Doc-issue vs decision | Distinct `OutcomeType` | Reuse REJECTED | A wrong upload is *not* a claim denial — it must read as "fix and resubmit" |
| Pipeline shape | Sequential agents + HALT gates | One big LLM prompt | A monolith is neither explainable nor independently testable; agents give clean contracts + trace |

### The per-claim ceiling interpretation
`per_claim_limit` is 5000, but TC006 (dental) approves 8000 and TC010
(consultation) approves 3240 while TC008 (consultation, 7500) is rejected. The
only reading consistent with all three is
`effective_cap = max(per_claim_limit, category_sub_limit)`: the global limit is
the default ceiling, and a category whose sub-limit is higher extends it. The
category sub-limit is therefore **not** applied as a hard cap on the bundled
total (doing so would contradict TC010's expected 3240). This is documented in
`app/policy/engine.py` and enforced as a rejection gate (TC008), not a silent cap.

## 8. Limitations & the path to 10×

**Current limitations (conscious cuts for the timebox):**
- Single policy loaded process-wide; no multi-tenant policy resolution.
- No auth / RBAC on the API.
- Pre-authorisation is inferred as "missing" for high-value tests because the submission carries no pre-auth reference field; a real system would accept and verify a pre-auth token.
- Fraud uses inline/DB history only; no cross-member provider-collusion graph.
- Vision OCR quality depends on the chosen Groq model; handwriting accuracy is best-effort and flagged via per-field confidence.

**At 10× load (toward the 10M-lives goal):**
- **Decouple ingestion from adjudication** — a queue (SQS/Kafka) in front of stateless worker pools; the orchestrator becomes a worker. Each agent is already a pure unit, easy to scale or split into its own service.
- **Make stages idempotent + checkpointed** — persist intermediate stage outputs (already modelled as typed results) keyed by claim, so a crashed worker resumes mid-pipeline rather than restarting.
- **Batch + cache LLM calls** — document classification/extraction are independent per file → batch through Groq; cache by document hash. Prompt-cache the policy-derived system prompts.
- **Move the trace to a warehouse** — keep SQLite/Postgres for operational state, stream `TraceEvent`s to an analytics store (e.g. ClickHouse/BigQuery) for ops dashboards and model-quality monitoring without bloating the transactional DB.
- **Postgres + read replicas** for the claims store; partition by member/time.
- **Confidence-routed autonomy** — auto-approve above a confidence threshold, route the rest to humans; feed human corrections back as eval data to tune prompts and thresholds. This is how the ops team scales sub-linearly with volume.
