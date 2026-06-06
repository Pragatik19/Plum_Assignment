"""Stage 4c - Financial calculation.

Thin agent over the deterministic engine: applies network discount then co-pay
then the annual cap, in that fixed order (TC004, TC010), and traces the labelled
breakdown.
"""

from __future__ import annotations

from ...models.enums import TraceStatus
from ...models.results import CoverageResult, FinancialBreakdown
from ...policy import engine
from ..base import PipelineContext
from ..extraction import ClaimFacts

STAGE = "financial"


class FinancialAgent:
    """input: covered amount + ClaimFacts  ->  output: FinancialBreakdown."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self, coverage: CoverageResult, facts: ClaimFacts) -> FinancialBreakdown:
        policy = self.ctx.policy
        sub = self.ctx.submission

        hospital = sub.hospital_name or facts.hospital_name
        is_network = policy.is_network_hospital(hospital)

        breakdown = engine.compute_financials(
            policy=policy,
            category=sub.claim_category,
            covered_amount=coverage.covered_amount,
            is_network_hospital=is_network,
            ytd_claims_amount=sub.ytd_claims_amount,
        )

        detail = (
            f"Covered Rs.{breakdown.covered_amount:.0f}"
            + (f" - {breakdown.network_discount_percent:.0f}% network discount "
               f"(Rs.{breakdown.network_discount_amount:.0f})" if is_network else "")
            + (f" - {breakdown.copay_percent:.0f}% co-pay (Rs.{breakdown.copay_amount:.0f})"
               if breakdown.copay_percent else "")
            + f" = approved Rs.{breakdown.approved_amount:.0f}."
        )
        self.ctx.emit(stage=STAGE, check_name="financial_calculation", status=TraceStatus.INFO,
                      detail=detail, evidence={
                          "hospital": hospital, "is_network_hospital": is_network,
                          "steps": [s.model_dump() for s in breakdown.steps],
                          "approved_amount": breakdown.approved_amount})
        return breakdown
