"""Stage 5 - Fraud detection.

Deterministic signal scoring against the policy's ``fraud_thresholds``. Triggered
signals route the claim to MANUAL_REVIEW rather than auto-rejecting (TC009), and
the specific signals are recorded for the trace.
"""

from __future__ import annotations

from ..models.enums import TraceStatus
from ..models.results import FraudResult, FraudSignal
from .base import PipelineContext
from .extraction import ClaimFacts

STAGE = "fraud_detection"


class FraudAgent:
    """input: ClaimSubmission + ClaimFacts  ->  output: FraudResult."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self, facts: ClaimFacts) -> FraudResult:
        sub = self.ctx.submission
        th = self.ctx.policy.fraud_thresholds
        signals: list[FraudSignal] = []

        same_day_limit = int(th.get("same_day_claims_limit", 10**9))
        monthly_limit = int(th.get("monthly_claims_limit", 10**9))
        high_value = float(th.get("high_value_claim_threshold", 10**12))
        auto_review_above = float(th.get("auto_manual_review_above", 10**12))
        score_threshold = float(th.get("fraud_score_manual_review_threshold", 1.0))

        # Same-day claims (history + this one).
        same_day = sum(1 for h in sub.claims_history if h.date == sub.treatment_date) + 1
        signals.append(FraudSignal(
            name="same_day_claims",
            triggered=same_day > same_day_limit,
            detail=f"{same_day} claim(s) on {sub.treatment_date} (limit {same_day_limit}).",
            weight=0.5 if same_day > same_day_limit else 0.0,
        ))

        # Monthly claims (same year-month as treatment).
        ym = (sub.treatment_date.year, sub.treatment_date.month)
        monthly = sum(1 for h in sub.claims_history if (h.date.year, h.date.month) == ym) + 1
        signals.append(FraudSignal(
            name="monthly_claims",
            triggered=monthly > monthly_limit,
            detail=f"{monthly} claim(s) in {ym[0]}-{ym[1]:02d} (limit {monthly_limit}).",
            weight=0.3 if monthly > monthly_limit else 0.0,
        ))

        # High-value claim.
        signals.append(FraudSignal(
            name="high_value_claim",
            triggered=sub.claimed_amount > high_value,
            detail=f"Claimed Rs.{sub.claimed_amount:.0f} vs high-value threshold "
                   f"Rs.{high_value:.0f}.",
            weight=0.4 if sub.claimed_amount > high_value else 0.0,
        ))

        # Document alteration flags surfaced during extraction.
        alteration = any(
            "ALTERATION" in flag or "alteration" in flag
            for e in self.ctx.trace
            for flag in e.evidence.get("alteration_flags", [])
        )
        signals.append(FraudSignal(
            name="document_alteration",
            triggered=alteration,
            detail="Document alteration markers detected." if alteration else "No alteration markers.",
            weight=0.5 if alteration else 0.0,
        ))

        score = min(1.0, sum(s.weight for s in signals))
        requires_review = (
            any(s.triggered for s in signals if s.name in {"same_day_claims", "monthly_claims"})
            or sub.claimed_amount > auto_review_above
            or score >= score_threshold
        )

        messages = [s.detail for s in signals if s.triggered]
        result = FraudResult(
            fraud_score=score,
            signals=signals,
            requires_manual_review=requires_review,
            messages=messages,
        )

        status = TraceStatus.WARN if requires_review else TraceStatus.PASS
        self.ctx.emit(
            stage=STAGE, check_name="fraud_signals", status=status,
            detail=(f"Fraud score {score:.2f}. "
                    + ("Routing to manual review: " + "; ".join(messages) if requires_review
                       else "No fraud signals triggered.")),
            evidence={"fraud_score": score,
                      "triggered": [s.name for s in result.triggered_signals],
                      "signals": [s.model_dump() for s in signals]},
            confidence_delta=-0.1 if requires_review else 0.0,
        )
        return result
