"""Intermediate per-agent result contracts produced during adjudication."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .documents import ExtractedDocument
from .enums import DocumentType, RejectionReason, VerificationStatus


class VerificationOutcome(BaseModel):
    """Output of the document-verification gate (stage 1)."""

    status: VerificationStatus
    member_message: Optional[str] = Field(
        default=None,
        description="Specific, actionable message shown to the member on a HALT",
    )
    required_types: list[DocumentType] = Field(default_factory=list)
    provided_types: list[DocumentType] = Field(default_factory=list)
    missing_types: list[DocumentType] = Field(default_factory=list)
    unreadable_files: list[str] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == VerificationStatus.OK


class ConsistencyOutcome(BaseModel):
    """Output of the cross-document identity/consistency gate (stage 3)."""

    consistent: bool
    member_message: Optional[str] = None
    patient_names_by_file: dict[str, str] = Field(default_factory=dict)
    expected_member_name: Optional[str] = None


class EligibilityResult(BaseModel):
    """Waiting periods, exclusions, and pre-authorisation checks (stage 4a)."""

    eligible: bool = True
    rejection_reasons: list[RejectionReason] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)
    waiting_period_condition: Optional[str] = None
    eligible_from_date: Optional[str] = None
    matched_exclusion: Optional[str] = None


class LineItemDecision(BaseModel):
    """Per-line-item coverage verdict (drives PARTIAL approvals, TC006)."""

    description: str
    amount: float
    covered: bool
    reason: str


class CoverageResult(BaseModel):
    """Category coverage + per-line-item coverage + limit checks (stage 4b)."""

    category_covered: bool = True
    line_items: list[LineItemDecision] = Field(default_factory=list)
    covered_amount: float = 0.0
    excluded_amount: float = 0.0
    rejection_reasons: list[RejectionReason] = Field(default_factory=list)
    messages: list[str] = Field(default_factory=list)
    per_claim_limit: Optional[float] = None
    sub_limit: Optional[float] = None


class FinancialStep(BaseModel):
    """One labelled step in the money calculation, for full explainability."""

    label: str
    amount: float
    note: Optional[str] = None


class FinancialBreakdown(BaseModel):
    """Exact, ordered money calculation (stage 4c).

    Order is fixed and policy-driven: covered amount -> network discount ->
    co-pay -> sub-limit cap -> approved amount (TC010 requires discount before
    co-pay).
    """

    claimed_amount: float
    covered_amount: float
    network_discount_percent: float = 0.0
    network_discount_amount: float = 0.0
    amount_after_discount: float = 0.0
    copay_percent: float = 0.0
    copay_amount: float = 0.0
    amount_after_copay: float = 0.0
    sub_limit_applied: Optional[float] = None
    approved_amount: float = 0.0
    is_network_hospital: bool = False
    steps: list[FinancialStep] = Field(default_factory=list)


class FraudSignal(BaseModel):
    name: str
    triggered: bool
    detail: str
    weight: float = 0.0


class FraudResult(BaseModel):
    """Fraud-detection output (stage 5)."""

    fraud_score: float = Field(default=0.0, ge=0.0, le=1.0)
    signals: list[FraudSignal] = Field(default_factory=list)
    requires_manual_review: bool = False
    messages: list[str] = Field(default_factory=list)

    @property
    def triggered_signals(self) -> list[FraudSignal]:
        return [s for s in self.signals if s.triggered]
