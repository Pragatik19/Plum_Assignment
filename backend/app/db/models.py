"""ORM model for a persisted claim run.

We store the submission, the full structured result (decision + trace), and a few
denormalised columns for cheap listing/filtering and for same-day fraud lookups.
The full ``PipelineResult`` is kept verbatim as JSON so the trace is always
reconstructable from storage alone.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Date, DateTime, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ClaimRecord(Base):
    __tablename__ = "claims"

    claim_id: Mapped[str] = mapped_column(String, primary_key=True)
    member_id: Mapped[str] = mapped_column(String, index=True)
    claim_category: Mapped[str] = mapped_column(String)
    treatment_date: Mapped[date] = mapped_column(Date, index=True)
    claimed_amount: Mapped[float] = mapped_column(Float)

    outcome_type: Mapped[str] = mapped_column(String)
    decision: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    approved_amount: Mapped[float] = mapped_column(Float, default=0.0)
    confidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    degraded: Mapped[bool] = mapped_column(default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)

    submission: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
