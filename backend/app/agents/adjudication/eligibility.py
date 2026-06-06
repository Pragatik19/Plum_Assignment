"""Stage 4a - Eligibility: waiting periods, exclusions, pre-authorisation.

Combines LLM/heuristic *semantic mapping* (diagnosis -> waiting condition,
diagnosis/treatment -> exclusion) with the *deterministic* date and threshold
math in :mod:`app.policy.engine`.

Covers TC005 (waiting period), TC007 (pre-auth missing), TC012 (excluded
condition).
"""

from __future__ import annotations

from typing import Optional

from ...models.enums import RejectionReason, TraceStatus
from ...models.member import Member
from ...models.results import EligibilityResult
from ...policy import engine
from ..base import PipelineContext
from ..extraction import ClaimFacts

STAGE = "eligibility"


class EligibilityAgent:
    """input: ClaimFacts + Member  ->  output: EligibilityResult."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self, facts: ClaimFacts, member: Optional[Member]) -> EligibilityResult:
        result = EligibilityResult()
        policy = self.ctx.policy
        sub = self.ctx.submission

        # --- 1. Exclusions (condition-level => full rejection) ---
        matched = self.ctx.semantic.match_exclusion(
            diagnosis=facts.diagnosis,
            treatment=facts.treatment,
            exclusions=policy.excluded_conditions,
        )
        if matched:
            result.eligible = False
            result.matched_exclusion = matched
            result.rejection_reasons.append(RejectionReason.EXCLUDED_CONDITION)
            msg = (
                f"This claim is for '{(facts.diagnosis or facts.treatment).strip()}', which falls "
                f"under the policy exclusion '{matched}'. Excluded conditions are not payable."
            )
            result.messages.append(msg)
            self.ctx.emit(stage=STAGE, check_name="exclusions", status=TraceStatus.FAIL,
                          detail=msg, evidence={"matched_exclusion": matched,
                                                "diagnosis": facts.diagnosis,
                                                "treatment": facts.treatment})
            # An excluded condition is permanently non-payable; the waiting-period
            # and pre-auth checks are moot, so we stop here with a single, focused
            # rejection reason (TC012 -> EXCLUDED_CONDITION only).
            self.ctx.emit(stage=STAGE, check_name="eligibility_short_circuit", status=TraceStatus.INFO,
                          detail="Skipped waiting-period and pre-auth checks: the condition is "
                                 "excluded and never payable.")
            return result
        else:
            self.ctx.emit(stage=STAGE, check_name="exclusions", status=TraceStatus.PASS,
                          detail="Diagnosis/treatment does not match any policy exclusion.",
                          evidence={"diagnosis": facts.diagnosis, "treatment": facts.treatment})

        # --- 2. Waiting periods ---
        condition_key = self.ctx.semantic.map_waiting_condition(
            diagnosis=facts.diagnosis,
            treatment=facts.treatment,
            valid_keys=list(policy.specific_waiting_periods.keys()),
        )
        join_date = member.join_date if member else None
        eligible, used_key, eligible_from = engine.waiting_period_check(
            policy=policy,
            join_date=join_date,
            treatment_date=sub.treatment_date,
            condition_key=condition_key,
        )
        if not eligible:
            result.eligible = False
            result.rejection_reasons.append(RejectionReason.WAITING_PERIOD)
            result.waiting_period_condition = used_key
            result.eligible_from_date = str(eligible_from) if eligible_from else None
            cond_label = (used_key or "this condition").replace("_", " ")
            msg = (
                f"This claim falls within the waiting period for {cond_label}. "
                f"The member (joined {join_date}) becomes eligible for {cond_label}-related "
                f"claims from {eligible_from}. The treatment date {sub.treatment_date} is before that."
            )
            result.messages.append(msg)
            self.ctx.emit(stage=STAGE, check_name="waiting_period", status=TraceStatus.FAIL,
                          detail=msg, evidence={"condition": used_key, "join_date": str(join_date),
                                                "eligible_from": str(eligible_from),
                                                "treatment_date": str(sub.treatment_date)})
        else:
            self.ctx.emit(stage=STAGE, check_name="waiting_period", status=TraceStatus.PASS,
                          detail=f"No waiting-period restriction applies"
                                 f"{f' for {used_key}' if used_key else ''}.",
                          evidence={"condition": used_key, "join_date": str(join_date)})

        # --- 3. Pre-authorisation ---
        line_descs = [d for d, _ in facts.line_items]
        required, trigger = engine.pre_auth_required(
            policy=policy,
            category=sub.claim_category,
            line_descriptions=line_descs,
            tests_ordered=facts.tests_ordered,
            amount=sub.claimed_amount,
        )
        if required:
            # No pre-auth reference is captured in the submission model, so a
            # high-value test without it is treated as missing pre-auth (TC007).
            result.eligible = False
            result.rejection_reasons.append(RejectionReason.PRE_AUTH_MISSING)
            threshold = policy.pre_auth_threshold(sub.claim_category)
            msg = (
                f"'{trigger}' at Rs.{sub.claimed_amount:.0f} requires pre-authorisation "
                f"(mandatory above Rs.{threshold:.0f}), which was not obtained. "
                f"To resubmit: obtain pre-authorisation from the insurer before the procedure, "
                f"then submit the claim with the pre-authorisation reference attached."
            )
            result.messages.append(msg)
            self.ctx.emit(stage=STAGE, check_name="pre_authorisation", status=TraceStatus.FAIL,
                          detail=msg, evidence={"trigger_test": trigger, "amount": sub.claimed_amount,
                                                "threshold": threshold})
        else:
            self.ctx.emit(stage=STAGE, check_name="pre_authorisation", status=TraceStatus.PASS,
                          detail="No pre-authorisation required for this claim.")

        return result
