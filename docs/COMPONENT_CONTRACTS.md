# Component Contracts

Each significant component's interface: what it **accepts**, what it **produces**,
and what it can **raise**. Precise enough to reimplement any single component
without reading its code. The data shapes are the Pydantic models in
`backend/app/models/` (the contracts *are* the models).

Convention: agents never raise to the caller in normal operation — the
orchestrator wraps each in `run_stage`, which converts any exception into a
`DEGRADED` trace event and a `None`/default return. "Raises" below therefore means
"may raise internally, caught by the orchestrator" unless stated otherwise.

---

## Orchestrator — `app/orchestrator.py`

- **Accepts:** `ClaimSubmission`, optional `claim_id: str`.
- **Produces:** `PipelineResult` — always. Either `outcome_type=DOCUMENT_ISSUE`
  (with `document_issue_message`, no decision) or `outcome_type=DECISION` (with
  `decision: ClaimDecision`). Always includes `trace: list[TraceEvent]`,
  `degraded`, `degraded_stages`.
- **Raises:** nothing to the caller. Internally degrades every stage.
- **Guarantees:** the two HALT gates short-circuit before adjudication; the trace
  is monotonically sequenced; a decision is always produced unless a HALT gate
  fired.

---

## Intake Agent — `agents/intake.py`

- **Accepts:** `ClaimSubmission` + `Policy` (via context).
- **Produces:** `IntakeResult { member: Member | None, rejection_reasons: [RejectionReason], messages: [str] }`.
- **Checks:** member exists, policy active, amount ≥ minimum, category covered.
- **Raises (internal):** none expected; defends against missing member.

## Verification Agent — `agents/verification.py`  *(HALT gate)*

- **Accepts:** `list[Document]` + claim category (via context).
- **Produces:** `VerificationOutcome { status, member_message?, required_types, provided_types, missing_types, unreadable_files }`.
  - `status ∈ {OK, WRONG_DOCUMENT, MISSING_DOCUMENT, UNREADABLE}`.
- **Behaviour:** resolves each doc's type from `actual_type` hint or Groq vision
  classification (real uploads); checks required-docs presence, then readability.
  On non-`OK`, the orchestrator halts and returns a `DOCUMENT_ISSUE`.
- **Raises (internal):** `LLMError` from vision classification (falls back to `UNKNOWN`).

## Extraction Agent — `agents/extraction.py`  *(degradable)*

- **Accepts:** `list[Document]`.
- **Produces:** `list[ExtractedDocument]` (per-doc fields + `field_confidences`,
  `unreadable_fields`, `overall_confidence`, `alteration_flags`).
- **Modes:** structured `content` → `map_structured_content` (deterministic);
  image → Groq vision OCR.
- **Pure helper:** `map_structured_content(Document) -> ExtractedDocument` (no I/O;
  reused by the degraded fallback).
- **Aggregator:** `build_claim_facts(list[ExtractedDocument], claimed_amount) -> ClaimFacts`
  (diagnosis/treatment text, line items, tests, hospital, patient names, min confidence).
- **Raises (internal):** `LLMError` on vision failure → degrades to a hint-only skeleton.

## Consistency Agent — `agents/consistency.py`  *(HALT gate)*

- **Accepts:** `list[ExtractedDocument]` + `Member | None`.
- **Produces:** `ConsistencyOutcome { consistent: bool, member_message?, patient_names_by_file, expected_member_name }`.
- **Behaviour:** pairwise loose name match across documents; on mismatch the
  orchestrator halts with the conflicting names named explicitly.

## Eligibility Agent — `agents/adjudication/eligibility.py`

- **Accepts:** `ClaimFacts` + `Member | None`.
- **Produces:** `EligibilityResult { eligible, rejection_reasons, messages, waiting_period_condition?, eligible_from_date?, matched_exclusion? }`.
- **Uses:** `SemanticService.match_exclusion`, `SemanticService.map_waiting_condition`,
  `engine.waiting_period_check`, `engine.pre_auth_required`.
- **Note:** an excluded condition is terminal and short-circuits the remaining checks.

## Coverage Agent — `agents/adjudication/coverage.py`

- **Accepts:** `ClaimFacts`.
- **Produces:** `CoverageResult { category_covered, line_items: [LineItemDecision], covered_amount, excluded_amount, rejection_reasons, messages, per_claim_limit, sub_limit }`.
- **Uses:** `engine.classify_line_items`, `engine.check_per_claim_limit`.

## Financial Agent — `agents/adjudication/financial.py`

- **Accepts:** `CoverageResult` + `ClaimFacts`.
- **Produces:** `FinancialBreakdown` — covered → network discount → co-pay →
  annual cap → `approved_amount`, with an ordered `steps: [FinancialStep]` list
  and `is_network_hospital`.
- **Invariant:** network discount is always applied before co-pay.

## Fraud Agent — `agents/fraud.py`

- **Accepts:** `ClaimSubmission` + `ClaimFacts` (via context).
- **Produces:** `FraudResult { fraud_score ∈ [0,1], signals: [FraudSignal], requires_manual_review, messages }`.
- **Signals:** same-day claims, monthly claims, high-value, document alteration.
- **Policy:** triggered count signals or `amount > auto_manual_review_above` or
  `score ≥ threshold` → `requires_manual_review` (routes to MANUAL_REVIEW, never auto-rejects).

## Synthesis Agent — `agents/synthesis.py`

- **Accepts:** `IntakeResult`, `EligibilityResult?`, `CoverageResult?`, `FinancialBreakdown?`, `FraudResult?`.
- **Produces:** `ClaimDecision { decision, approved_amount, claimed_amount, confidence_score, reasons, rejection_reasons, line_item_decisions, financial_breakdown?, degraded, manual_review_recommended, notes }`.
- **Precedence:** hard rejection → MANUAL_REVIEW (fraud) → PARTIAL (some items excluded) → APPROVED. Degradation never changes the decision; it lowers confidence and flags review.

---

## Rules engine (pure) — `app/policy/engine.py`

| Function | Accepts | Produces |
|---|---|---|
| `compute_financials` | policy, category, covered_amount, is_network_hospital, ytd_claims_amount | `FinancialBreakdown` |
| `check_per_claim_limit` | policy, category, amount | `(within: bool, effective_cap: float)` |
| `effective_per_claim_cap` | policy, category | `float` (`max(per_claim_limit, sub_limit)`) |
| `waiting_period_check` | policy, join_date, treatment_date, condition_key | `(eligible, used_key, eligible_from)` |
| `pre_auth_required` | policy, category, line_descriptions, tests_ordered, amount | `(required: bool, trigger_test: str?)` |
| `classify_line_items` | policy, category, line_items | `CoverageResult` |

All are deterministic and raise only `KeyError` on a malformed policy file (fail-loud at load).

## SemanticService — `app/llm/semantic.py`

| Method | Accepts | Produces | Fallback |
|---|---|---|---|
| `map_waiting_condition` | diagnosis, treatment, valid_keys | `str?` (a policy waiting key) | keyword/synonym match (whole-word) |
| `match_exclusion` | diagnosis, treatment, exclusions | `str?` (an exclusion) | curated keyword match |
| `classify_document_image` | image_data_url | `{doc_type, quality, patient_name, confidence}` | raises `LLMError` (caller falls back to hint) |
| `extract_document_image` | image_data_url, doc_type | `ExtractedDocument` | raises `LLMError` |

The first two never raise — they degrade to heuristics. The vision methods are
only meaningful online and raise `LLMError` when disabled.

## GroqClient — `app/llm/client.py`

- **`structured_completion(schema, system_prompt, user_prompt, image_data_url?, temperature)`**
  → validated instance of `schema` (a Pydantic model).
- **Raises:** `LLMUnavailable` (disabled/no key), `LLMError` (retries exhausted).
- **Behaviour:** JSON response-format; on validation/JSON error retries up to
  `llm_max_retries`, feeding the error back to the model.

## Persistence — `app/db/repository.py`

| Function | Accepts | Produces / Raises |
|---|---|---|
| `save_claim` | session, submission, result | `ClaimRecord` (upsert) |
| `get_claim` | session, claim_id | `ClaimRecord?` |
| `list_claims` | session, limit | `list[ClaimRecord]` |
| `claims_history_for_member` | session, member_id | `list[ClaimHistoryItem]` (for fraud) |

## HTTP API — `app/routes/`

| Method & path | Accepts | Produces | Errors |
|---|---|---|---|
| `POST /api/claims` | `ClaimSubmission` (JSON) | `PipelineResult` | 422 on invalid body |
| `POST /api/claims/upload` | multipart form + files | `PipelineResult` | 422 on invalid form |
| `GET /api/claims` | — | `list[ClaimSummary]` | — |
| `GET /api/claims/{id}` | path id | `PipelineResult` | 404 if not found |
| `GET /api/members` | — | `list[Member]` | — |
| `GET /api/policy` | — | policy summary | — |
| `GET /api/test-cases` | — | the 12 cases | — |
| `GET /api/health` | — | status + LLM config | — |
