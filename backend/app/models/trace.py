"""The observability backbone: a structured trace event.

Every check performed by every agent appends a :class:`TraceEvent`. The ordered
list of events on a result is sufficient to reconstruct *exactly* why a claim got
its decision - which checks ran, what each saw, what passed/failed, and how each
nudged confidence.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from .enums import TraceStatus


class TraceEvent(BaseModel):
    stage: str = Field(description="Pipeline stage / agent name, e.g. 'verification'")
    check_name: str = Field(description="The specific check, e.g. 'required_documents'")
    status: TraceStatus
    detail: str = Field(description="Human-readable explanation of what happened")
    evidence: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured data the check looked at / produced",
    )
    confidence_delta: float = Field(
        default=0.0,
        description="How this check adjusted overall confidence (negative lowers it)",
    )
    latency_ms: Optional[float] = None
    sequence: int = Field(default=0, description="Monotonic order within the trace")
