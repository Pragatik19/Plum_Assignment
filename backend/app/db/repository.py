"""Persistence operations for claims. Keeps SQLAlchemy out of the routes/agents."""

from __future__ import annotations

import json
from datetime import date
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.claim import ClaimHistoryItem, ClaimSubmission
from ..models.decision import PipelineResult
from .models import ClaimRecord


def _json_safe(model) -> dict:
    """Pydantic -> plain JSON-serialisable dict (dates/enums to strings)."""
    return json.loads(model.model_dump_json())


def save_claim(session: Session, *, submission: ClaimSubmission, result: PipelineResult) -> ClaimRecord:
    decision = result.decision
    record = ClaimRecord(
        claim_id=result.claim_id,
        member_id=submission.member_id,
        claim_category=submission.claim_category.value,
        treatment_date=submission.treatment_date,
        claimed_amount=submission.claimed_amount,
        outcome_type=result.outcome_type.value,
        decision=decision.decision.value if decision else None,
        approved_amount=decision.approved_amount if decision else 0.0,
        confidence_score=decision.confidence_score if decision else None,
        degraded=result.degraded,
        submission=_json_safe(submission),
        result=_json_safe(result),
    )
    session.merge(record)
    session.commit()
    return record


def get_claim(session: Session, claim_id: str) -> Optional[ClaimRecord]:
    return session.get(ClaimRecord, claim_id)


def list_claims(session: Session, *, limit: int = 100) -> list[ClaimRecord]:
    stmt = select(ClaimRecord).order_by(ClaimRecord.created_at.desc()).limit(limit)
    return list(session.scalars(stmt))


def claims_history_for_member(
    session: Session, member_id: str, *, exclude_claim_id: Optional[str] = None
) -> list[ClaimHistoryItem]:
    """Prior claims for a member, shaped for the fraud agent. Used to auto-populate
    history on new submissions so same-day/monthly fraud signals work end-to-end."""
    stmt = select(ClaimRecord).where(ClaimRecord.member_id == member_id)
    out: list[ClaimHistoryItem] = []
    for rec in session.scalars(stmt):
        if exclude_claim_id and rec.claim_id == exclude_claim_id:
            continue
        out.append(
            ClaimHistoryItem(
                claim_id=rec.claim_id,
                date=rec.treatment_date,
                amount=rec.claimed_amount,
                provider=None,
            )
        )
    return out
