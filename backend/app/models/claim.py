"""Claim submission contract - the entry point to the pipeline."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

from .documents import Document
from .enums import ClaimCategory


class ClaimHistoryItem(BaseModel):
    """A prior claim by the same member, used by fraud detection.

    Supplied inline by the test harness; in production this is read from the
    claims store keyed by member.
    """

    claim_id: str
    date: date
    amount: float
    provider: Optional[str] = None


class ClaimSubmission(BaseModel):
    """Everything needed to adjudicate a claim."""

    member_id: str
    policy_id: str
    claim_category: ClaimCategory
    treatment_date: date
    claimed_amount: float = Field(gt=0)
    hospital_name: Optional[str] = None
    ytd_claims_amount: float = 0.0
    claims_history: list[ClaimHistoryItem] = Field(default_factory=list)
    documents: list[Document] = Field(default_factory=list)

    # Test/observability hook (TC011): forces the configured agent to fail so we
    # can exercise graceful degradation. Never set in normal operation.
    simulate_component_failure: bool = False
    simulate_failure_stage: str = "extraction"
