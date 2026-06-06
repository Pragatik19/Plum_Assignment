"""Stage 4b - Coverage: per-line-item coverage + per-claim limit gate.

Uses the deterministic engine to split line items into covered/excluded (driving
PARTIAL approvals, TC006) and to apply the per-claim ceiling (TC008).
"""

from __future__ import annotations

from ...models.enums import RejectionReason, TraceStatus
from ...models.results import CoverageResult
from ...policy import engine
from ..base import PipelineContext
from ..extraction import ClaimFacts

STAGE = "coverage"


class CoverageAgent:
    """input: ClaimFacts  ->  output: CoverageResult."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self, facts: ClaimFacts) -> CoverageResult:
        policy = self.ctx.policy
        category = self.ctx.submission.claim_category

        result = engine.classify_line_items(
            policy=policy, category=category, line_items=facts.line_items
        )

        # Trace each line-item verdict (line-item level explainability, TC006).
        for li in result.line_items:
            self.ctx.emit(
                stage=STAGE,
                check_name="line_item_coverage",
                status=TraceStatus.PASS if li.covered else TraceStatus.FAIL,
                detail=f"{'Covered' if li.covered else 'Rejected'}: '{li.description}' "
                       f"(Rs.{li.amount:.0f}) - {li.reason}",
                evidence={"description": li.description, "amount": li.amount, "covered": li.covered},
            )

        if result.excluded_amount > 0 and result.covered_amount > 0:
            result.messages.append(
                f"Rs.{result.excluded_amount:.0f} of the bill is for excluded items; "
                f"Rs.{result.covered_amount:.0f} is covered."
            )

        # No covered line items at all -> nothing to pay.
        if result.covered_amount <= 0:
            result.rejection_reasons.append(RejectionReason.NO_COVERED_LINE_ITEMS)
            result.messages.append("None of the billed items are covered under the policy.")

        # Per-claim limit gate on the covered amount.
        within, cap = engine.check_per_claim_limit(
            policy=policy, category=category, amount=result.covered_amount
        )
        if not within:
            result.rejection_reasons.append(RejectionReason.PER_CLAIM_EXCEEDED)
            msg = (
                f"The claimed amount Rs.{self.ctx.submission.claimed_amount:.0f} exceeds the "
                f"per-claim limit of Rs.{policy.per_claim_limit:.0f} for this policy. "
                f"This claim cannot be auto-approved at the submitted amount."
            )
            result.messages.append(msg)
            self.ctx.emit(stage=STAGE, check_name="per_claim_limit", status=TraceStatus.FAIL,
                          detail=msg, evidence={"covered_amount": result.covered_amount,
                                                "claimed_amount": self.ctx.submission.claimed_amount,
                                                "per_claim_limit": policy.per_claim_limit,
                                                "effective_cap": cap})
        else:
            self.ctx.emit(stage=STAGE, check_name="per_claim_limit", status=TraceStatus.PASS,
                          detail=f"Covered amount Rs.{result.covered_amount:.0f} is within the "
                                 f"effective per-claim cap of Rs.{cap:.0f}.",
                          evidence={"covered_amount": result.covered_amount, "effective_cap": cap})

        return result
