"""Final decision contract + the full pipeline result returned to callers."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .enums import Decision, OutcomeType, RejectionReason
from .results import (
    ConsistencyOutcome,
    CoverageResult,
    EligibilityResult,
    FinancialBreakdown,
    FraudResult,
    LineItemDecision,
    VerificationOutcome,
)
from .trace import TraceEvent


class ClaimDecision(BaseModel):
    """The adjudication verdict for a claim that cleared the document gates."""

    decision: Decision
    approved_amount: float = 0.0
    claimed_amount: float = 0.0
    confidence_score: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)
    rejection_reasons: list[RejectionReason] = Field(default_factory=list)
    line_item_decisions: list[LineItemDecision] = Field(default_factory=list)
    financial_breakdown: Optional[FinancialBreakdown] = None
    degraded: bool = False
    manual_review_recommended: bool = False
    notes: list[str] = Field(default_factory=list)


class PipelineResult(BaseModel):
    """The complete, self-describing output of one claim run.

    ``outcome_type`` distinguishes the two terminal shapes:

    * ``DOCUMENT_ISSUE`` - halted at a document gate; ``decision`` is ``None`` and
      ``document_issue_message`` carries the actionable member message.
    * ``DECISION`` - fully adjudicated; ``decision`` is populated.

    ``trace`` is always present and always sufficient to reconstruct the run.
    """

    claim_id: str
    member_id: str
    outcome_type: OutcomeType
    document_issue_message: Optional[str] = None

    decision: Optional[ClaimDecision] = None

    # Intermediate stage outputs, surfaced for the ops/review UI.
    verification: Optional[VerificationOutcome] = None
    consistency: Optional[ConsistencyOutcome] = None
    eligibility: Optional[EligibilityResult] = None
    coverage: Optional[CoverageResult] = None
    fraud: Optional[FraudResult] = None

    degraded: bool = False
    degraded_stages: list[str] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
