"""Pydantic contracts for the claims pipeline.

These models ARE the component contracts: each agent declares an input model and
an output model from this package. See ``docs/COMPONENT_CONTRACTS.md``.
"""

from .claim import ClaimHistoryItem, ClaimSubmission
from .decision import ClaimDecision, PipelineResult
from .documents import Document, ExtractedDocument, LineItem
from .enums import (
    ClaimCategory,
    Decision,
    DocumentQuality,
    DocumentType,
    OutcomeType,
    RejectionReason,
    TraceStatus,
    VerificationStatus,
)
from .member import Member
from .results import (
    ConsistencyOutcome,
    CoverageResult,
    EligibilityResult,
    FinancialBreakdown,
    FinancialStep,
    FraudResult,
    FraudSignal,
    LineItemDecision,
    VerificationOutcome,
)
from .trace import TraceEvent

__all__ = [
    "ClaimHistoryItem",
    "ClaimSubmission",
    "ClaimDecision",
    "PipelineResult",
    "Document",
    "ExtractedDocument",
    "LineItem",
    "ClaimCategory",
    "Decision",
    "DocumentQuality",
    "DocumentType",
    "OutcomeType",
    "RejectionReason",
    "TraceStatus",
    "VerificationStatus",
    "Member",
    "ConsistencyOutcome",
    "CoverageResult",
    "EligibilityResult",
    "FinancialBreakdown",
    "FinancialStep",
    "FraudResult",
    "FraudSignal",
    "LineItemDecision",
    "VerificationOutcome",
    "TraceEvent",
]
