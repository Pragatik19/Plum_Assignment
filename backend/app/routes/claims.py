"""Claim submission and retrieval endpoints."""

from __future__ import annotations

import base64
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db.database import get_session
from ..db.repository import claims_history_for_member, get_claim, list_claims, save_claim
from ..models.claim import ClaimSubmission
from ..models.decision import PipelineResult
from ..models.documents import Document
from ..models.enums import ClaimCategory
from ..orchestrator import get_orchestrator

router = APIRouter(prefix="/api/claims", tags=["claims"])


def _process_and_store(session: Session, submission: ClaimSubmission) -> PipelineResult:
    orch = get_orchestrator()
    # Auto-enrich fraud history from prior stored claims when the caller did not
    # supply it explicitly (the test cases supply it inline).
    if not submission.claims_history:
        submission.claims_history = claims_history_for_member(session, submission.member_id)
    result = orch.process(submission)
    save_claim(session, submission=submission, result=result)
    return result


@router.post("", response_model=PipelineResult)
def submit_claim(submission: ClaimSubmission, session: Session = Depends(get_session)) -> PipelineResult:
    """Submit a claim as structured JSON (member details + documents with
    ``content`` and/or ``image_base64``)."""
    return _process_and_store(session, submission)


@router.post("/upload", response_model=PipelineResult)
async def submit_claim_with_files(
    member_id: str = Form(...),
    policy_id: str = Form(...),
    claim_category: ClaimCategory = Form(...),
    treatment_date: date = Form(...),
    claimed_amount: float = Form(...),
    hospital_name: Optional[str] = Form(None),
    ytd_claims_amount: float = Form(0.0),
    simulate_component_failure: bool = Form(False),
    files: list[UploadFile] = File(default_factory=list),
    session: Session = Depends(get_session),
) -> PipelineResult:
    """Submit a claim with real uploaded files (images/PDFs). Each file is
    base64-encoded and handed to the vision extraction path."""
    documents: list[Document] = []
    for idx, f in enumerate(files):
        raw = await f.read()
        documents.append(
            Document(
                file_id=f"UP{idx + 1:03d}",
                file_name=f.filename,
                mime_type=f.content_type or "image/jpeg",
                image_base64=base64.b64encode(raw).decode("ascii"),
            )
        )
    submission = ClaimSubmission(
        member_id=member_id,
        policy_id=policy_id,
        claim_category=claim_category,
        treatment_date=treatment_date,
        claimed_amount=claimed_amount,
        hospital_name=hospital_name,
        ytd_claims_amount=ytd_claims_amount,
        simulate_component_failure=simulate_component_failure,
        documents=documents,
    )
    return _process_and_store(session, submission)


class ClaimSummary(BaseModel):
    claim_id: str
    member_id: str
    claim_category: str
    treatment_date: date
    claimed_amount: float
    outcome_type: str
    decision: Optional[str]
    approved_amount: float
    confidence_score: Optional[float]
    degraded: bool


@router.get("", response_model=list[ClaimSummary])
def get_claims(session: Session = Depends(get_session)) -> list[ClaimSummary]:
    return [
        ClaimSummary(
            claim_id=r.claim_id,
            member_id=r.member_id,
            claim_category=r.claim_category,
            treatment_date=r.treatment_date,
            claimed_amount=r.claimed_amount,
            outcome_type=r.outcome_type,
            decision=r.decision,
            approved_amount=r.approved_amount,
            confidence_score=r.confidence_score,
            degraded=r.degraded,
        )
        for r in list_claims(session)
    ]


@router.get("/{claim_id}", response_model=PipelineResult)
def get_claim_detail(claim_id: str, session: Session = Depends(get_session)) -> PipelineResult:
    rec = get_claim(session, claim_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_id}' not found")
    return PipelineResult.model_validate(rec.result)
