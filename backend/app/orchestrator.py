"""The pipeline orchestrator.

Wires the specialised agents together, owns the trace, enforces the two HALT
gates (document verification, identity consistency), and guarantees graceful
degradation: every stage runs inside :func:`stage_guard`, so a failing component
records a DEGRADED event and the pipeline continues with whatever it has.

Input contract:  :class:`ClaimSubmission`
Output contract: :class:`PipelineResult`  (always - never raises to the caller)
"""

from __future__ import annotations

import logging
import uuid
from typing import Optional

from .agents import (
    ConsistencyAgent,
    CoverageAgent,
    EligibilityAgent,
    ExtractionAgent,
    FinancialAgent,
    FraudAgent,
    IntakeAgent,
    SynthesisAgent,
    VerificationAgent,
    build_claim_facts,
    map_structured_content,
    run_stage,
)
from .agents.base import PipelineContext
from .agents.intake import IntakeResult
from .llm.semantic import SemanticService, get_semantic_service
from .models.claim import ClaimSubmission
from .models.decision import PipelineResult
from .models.documents import ExtractedDocument
from .models.enums import Decision, OutcomeType, TraceStatus
from .policy.loader import Policy, get_policy

logger = logging.getLogger(__name__)


class Orchestrator:
    def __init__(
        self,
        policy: Optional[Policy] = None,
        semantic: Optional[SemanticService] = None,
    ):
        self.policy = policy or get_policy()
        self.semantic = semantic or get_semantic_service()

    def process(self, submission: ClaimSubmission, *, claim_id: Optional[str] = None) -> PipelineResult:
        claim_id = claim_id or f"CLM_{uuid.uuid4().hex[:10]}"
        ctx = PipelineContext(
            claim_id=claim_id,
            submission=submission,
            policy=self.policy,
            semantic=self.semantic,
        )

        # --- Stage 0: Intake ----------------------------------------------------
        intake = run_stage(
            ctx, "intake", lambda: IntakeAgent(ctx).run(),
            default=IntakeResult(member=self.policy.get_member(submission.member_id)),
        )

        # --- Stage 1: Document verification (HALT gate) -------------------------
        verification = run_stage(ctx, "verification", lambda: VerificationAgent(ctx).run())
        if verification is not None and not verification.ok:
            return self._document_issue(ctx, verification.member_message, verification=verification)

        # --- Stage 2: Extraction (degradable; falls back to raw content) --------
        extracted: list[ExtractedDocument] = run_stage(
            ctx, "extraction", lambda: ExtractionAgent(ctx).run(submission.documents), default=[]
        ) or []
        if not extracted:
            # Degraded path: rebuild from raw submission content so adjudication
            # can still proceed ("continue with whatever it has").
            extracted = [map_structured_content(d, confidence=0.6) for d in submission.documents]
            ctx.emit(stage="extraction", check_name="degraded_fallback", status=TraceStatus.DEGRADED,
                     detail="Primary extraction unavailable; using raw submitted content as a "
                            "best-effort fallback.", confidence_delta=0.0)

        facts = build_claim_facts(extracted, claimed_amount=submission.claimed_amount)

        member = intake.member if intake else self.policy.get_member(submission.member_id)

        # --- Stage 3: Consistency / identity (HALT gate) ------------------------
        consistency = run_stage(
            ctx, "consistency", lambda: ConsistencyAgent(ctx).run(extracted, member)
        )
        if consistency is not None and not consistency.consistent:
            return self._document_issue(
                ctx, consistency.member_message, verification=verification, consistency=consistency
            )

        # --- Stage 4: Adjudication (each sub-stage independently degradable) ----
        eligibility = run_stage(ctx, "eligibility", lambda: EligibilityAgent(ctx).run(facts, member))
        coverage = run_stage(ctx, "coverage", lambda: CoverageAgent(ctx).run(facts))

        financial = None
        # Only compute money if not already hard-rejected on coverage and there is
        # something covered.
        if coverage is not None and not coverage.rejection_reasons and coverage.covered_amount > 0:
            financial = run_stage(ctx, "financial", lambda: FinancialAgent(ctx).run(coverage, facts))

        # --- Stage 5: Fraud detection -------------------------------------------
        fraud = run_stage(ctx, "fraud_detection", lambda: FraudAgent(ctx).run(facts))

        # --- Stage 6: Synthesis -------------------------------------------------
        decision = SynthesisAgent(ctx).run(
            intake=intake,
            eligibility=eligibility,
            coverage=coverage,
            financial=financial,
            fraud=fraud,
        )

        return PipelineResult(
            claim_id=claim_id,
            member_id=submission.member_id,
            outcome_type=OutcomeType.DECISION,
            decision=decision,
            verification=verification,
            consistency=consistency,
            eligibility=eligibility,
            coverage=coverage,
            fraud=fraud,
            degraded=ctx.degraded,
            degraded_stages=ctx.degraded_stages,
            trace=ctx.trace,
        )

    def _document_issue(
        self, ctx: PipelineContext, message: Optional[str], **stage_outputs
    ) -> PipelineResult:
        return PipelineResult(
            claim_id=ctx.claim_id,
            member_id=ctx.submission.member_id,
            outcome_type=OutcomeType.DOCUMENT_ISSUE,
            document_issue_message=message,
            degraded=ctx.degraded,
            degraded_stages=ctx.degraded_stages,
            trace=ctx.trace,
            **stage_outputs,
        )


_default_orchestrator: Optional[Orchestrator] = None


def get_orchestrator() -> Orchestrator:
    global _default_orchestrator
    if _default_orchestrator is None:
        _default_orchestrator = Orchestrator()
    return _default_orchestrator
