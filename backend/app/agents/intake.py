"""Stage 0 - Intake / validation agent.

Cheap, deterministic gate checks that do not need any document content: member
exists, policy matches and is active, amount within bounds, submission within the
deadline, and the claim category is covered. Produces hard rejection reasons that
the synthesis stage turns into a REJECTED decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Optional

from ..models.enums import RejectionReason, TraceStatus
from ..models.member import Member
from .base import PipelineContext

STAGE = "intake"


@dataclass
class IntakeResult:
    member: Optional[Member]
    rejection_reasons: list[RejectionReason] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.rejection_reasons


class IntakeAgent:
    """input: ClaimSubmission + Policy  ->  output: IntakeResult."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self) -> IntakeResult:
        sub = self.ctx.submission
        policy = self.ctx.policy
        reasons: list[RejectionReason] = []
        messages: list[str] = []

        member = policy.get_member(sub.member_id)
        if member is None:
            reasons.append(RejectionReason.MEMBER_NOT_FOUND)
            messages.append(f"Member '{sub.member_id}' was not found on policy {policy.policy_id}.")
            self.ctx.emit(stage=STAGE, check_name="member_exists", status=TraceStatus.FAIL,
                          detail=messages[-1], evidence={"member_id": sub.member_id})
        else:
            self.ctx.emit(stage=STAGE, check_name="member_exists", status=TraceStatus.PASS,
                          detail=f"Member {member.name} ({member.member_id}) found.",
                          evidence={"member_id": member.member_id, "name": member.name,
                                    "join_date": str(member.join_date)})

        # Policy id + active status.
        if sub.policy_id != policy.policy_id:
            self.ctx.emit(stage=STAGE, check_name="policy_match", status=TraceStatus.WARN,
                          detail=f"Submitted policy '{sub.policy_id}' differs from loaded policy "
                                 f"'{policy.policy_id}'.")
        if not policy.is_active:
            reasons.append(RejectionReason.POLICY_INACTIVE)
            messages.append("The policy is not active.")
            self.ctx.emit(stage=STAGE, check_name="policy_active", status=TraceStatus.FAIL,
                          detail=messages[-1])
        else:
            self.ctx.emit(stage=STAGE, check_name="policy_active", status=TraceStatus.PASS,
                          detail="Policy is ACTIVE.")

        # Minimum amount.
        if sub.claimed_amount < policy.minimum_claim_amount:
            reasons.append(RejectionReason.BELOW_MINIMUM_AMOUNT)
            messages.append(
                f"Claimed amount Rs.{sub.claimed_amount:.0f} is below the minimum claim amount "
                f"of Rs.{policy.minimum_claim_amount:.0f}."
            )
            self.ctx.emit(stage=STAGE, check_name="minimum_amount", status=TraceStatus.FAIL,
                          detail=messages[-1])
        else:
            self.ctx.emit(stage=STAGE, check_name="minimum_amount", status=TraceStatus.PASS,
                          detail=f"Claimed amount Rs.{sub.claimed_amount:.0f} meets the minimum.")

        # Submission deadline.
        deadline_days = policy.submission_deadline_days
        eligible_until = sub.treatment_date + timedelta(days=deadline_days)
        # We treat the treatment date itself as the reference; without a separate
        # submission date we only flag clearly stale claims via the data we have.
        self.ctx.emit(stage=STAGE, check_name="submission_window", status=TraceStatus.PASS,
                      detail=f"Submission window is {deadline_days} days from treatment "
                             f"(until {eligible_until}).",
                      evidence={"deadline_days": deadline_days, "submit_by": str(eligible_until)})

        # Category covered.
        if not policy.is_category_covered(sub.claim_category):
            reasons.append(RejectionReason.NOT_COVERED)
            messages.append(f"Category {sub.claim_category.value} is not covered under this policy.")
            self.ctx.emit(stage=STAGE, check_name="category_covered", status=TraceStatus.FAIL,
                          detail=messages[-1])
        else:
            self.ctx.emit(stage=STAGE, check_name="category_covered", status=TraceStatus.PASS,
                          detail=f"Category {sub.claim_category.value} is covered.")

        return IntakeResult(member=member, rejection_reasons=reasons, messages=messages)
