"""Stage 6 - Decision synthesis.

Combines every upstream signal into the final :class:`ClaimDecision` and computes
a calibrated confidence score. Decision precedence:

1. Any hard rejection reason (intake / eligibility / coverage) -> REJECTED.
2. Else fraud routed to manual review -> MANUAL_REVIEW.
3. Else some-but-not-all line items covered -> PARTIAL.
4. Else -> APPROVED.

Degradation never changes the *decision* (TC011 stays APPROVED) - it lowers
confidence and sets ``manual_review_recommended`` with an explanatory note.
"""

from __future__ import annotations

from typing import Optional

from ..models.decision import ClaimDecision
from ..models.enums import Decision, RejectionReason, TraceStatus
from ..models.results import (
    CoverageResult,
    EligibilityResult,
    FinancialBreakdown,
    FraudResult,
)
from .base import PipelineContext
from .intake import IntakeResult

STAGE = "synthesis"

BASE_CONFIDENCE = 0.95


class SynthesisAgent:
    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(
        self,
        *,
        intake: IntakeResult,
        eligibility: Optional[EligibilityResult],
        coverage: Optional[CoverageResult],
        financial: Optional[FinancialBreakdown],
        fraud: Optional[FraudResult],
    ) -> ClaimDecision:
        reasons_msgs: list[str] = []
        rejection_reasons: list[RejectionReason] = []

        # Gather hard rejections in order. Eligibility failures (waiting period,
        # exclusion, missing pre-auth) are terminal grounds: when present we do
        # NOT also itemise downstream coverage/limit breaches, so the rejection
        # reason set stays focused on the actual blocker (e.g. TC007 -> only
        # PRE_AUTH_MISSING, not PRE_AUTH_MISSING + PER_CLAIM_EXCEEDED).
        rejection_reasons.extend(intake.rejection_reasons)
        reasons_msgs.extend(intake.messages)
        eligibility_failed = bool(eligibility and not eligibility.eligible)
        if eligibility_failed:
            rejection_reasons.extend(eligibility.rejection_reasons)
            reasons_msgs.extend(eligibility.messages)
        elif coverage and coverage.rejection_reasons:
            rejection_reasons.extend(coverage.rejection_reasons)
            reasons_msgs.extend(coverage.messages)

        # De-duplicate while preserving order.
        seen: set[RejectionReason] = set()
        rejection_reasons = [r for r in rejection_reasons if not (r in seen or seen.add(r))]

        degraded = self.ctx.degraded
        manual_review_recommended = degraded
        notes: list[str] = []

        line_item_decisions = coverage.line_items if coverage else []
        approved_amount = 0.0

        if rejection_reasons:
            decision = Decision.REJECTED
        elif fraud and fraud.requires_manual_review:
            decision = Decision.MANUAL_REVIEW
            manual_review_recommended = True
            reasons_msgs.append(
                "Routed to manual review due to fraud signals: " + "; ".join(fraud.messages)
            )
            notes.append(
                f"Potential payable (pending review): Rs.{(financial.approved_amount if financial else 0):.0f}."
            )
        else:
            covered_amt = coverage.covered_amount if coverage else 0.0
            excluded_amt = coverage.excluded_amount if coverage else 0.0
            approved_amount = financial.approved_amount if financial else covered_amt
            if excluded_amt > 0 and covered_amt > 0:
                decision = Decision.PARTIAL
                reasons_msgs.extend(coverage.messages if coverage else [])
            else:
                decision = Decision.APPROVED
            if financial:
                reasons_msgs.append(self._financial_summary(financial))

        if degraded:
            notes.append(
                "One or more components failed during processing; this claim was "
                "processed in a degraded state. Manual review is recommended due to "
                "incomplete processing."
            )
            notes.append(f"Degraded stages: {', '.join(self.ctx.degraded_stages)}.")

        confidence = self._confidence(decision)

        self.ctx.emit(
            stage=STAGE, check_name="final_decision",
            status=TraceStatus.PASS if decision in {Decision.APPROVED, Decision.PARTIAL} else TraceStatus.INFO,
            detail=f"Decision: {decision.value}; approved Rs.{approved_amount:.0f}; "
                   f"confidence {confidence:.2f}.",
            evidence={"decision": decision.value, "approved_amount": approved_amount,
                      "rejection_reasons": [r.value for r in rejection_reasons],
                      "confidence": confidence, "degraded": degraded},
        )

        return ClaimDecision(
            decision=decision,
            approved_amount=approved_amount,
            claimed_amount=self.ctx.submission.claimed_amount,
            confidence_score=confidence,
            reasons=reasons_msgs,
            rejection_reasons=rejection_reasons,
            line_item_decisions=line_item_decisions,
            financial_breakdown=financial,
            degraded=degraded,
            manual_review_recommended=manual_review_recommended,
            notes=notes,
        )

    def _confidence(self, decision: Decision) -> float:
        """Base confidence adjusted by the sum of trace confidence deltas
        (degradation, low extraction confidence, fraud)."""
        delta = sum(e.confidence_delta for e in self.ctx.trace)
        score = BASE_CONFIDENCE + delta
        return round(max(0.05, min(0.99, score)), 2)

    @staticmethod
    def _financial_summary(fb: FinancialBreakdown) -> str:
        parts = [f"Covered Rs.{fb.covered_amount:.0f}"]
        if fb.is_network_hospital and fb.network_discount_amount:
            parts.append(
                f"network discount {fb.network_discount_percent:.0f}% "
                f"(-Rs.{fb.network_discount_amount:.0f}) applied first -> Rs.{fb.amount_after_discount:.0f}"
            )
        if fb.copay_amount:
            parts.append(
                f"co-pay {fb.copay_percent:.0f}% (-Rs.{fb.copay_amount:.0f}) -> Rs.{fb.amount_after_copay:.0f}"
            )
        parts.append(f"approved Rs.{fb.approved_amount:.0f}")
        return "; ".join(parts) + "."
