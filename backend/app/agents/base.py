"""Agent infrastructure: the shared pipeline context and trace emission.

Agents are small, single-responsibility units. They never write to the DB or the
network directly except through injected services (policy, semantic). They record
their reasoning by emitting :class:`TraceEvent`s onto the shared
:class:`PipelineContext`, which is what makes every decision reconstructable.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, TypeVar

from ..llm.semantic import SemanticService
from ..models.claim import ClaimSubmission
from ..models.enums import TraceStatus
from ..models.trace import TraceEvent
from ..policy.loader import Policy


@dataclass
class PipelineContext:
    """Carried through every stage of one claim run."""

    claim_id: str
    submission: ClaimSubmission
    policy: Policy
    semantic: SemanticService

    trace: list[TraceEvent] = field(default_factory=list)
    degraded_stages: list[str] = field(default_factory=list)
    _seq: int = 0

    def emit(
        self,
        *,
        stage: str,
        check_name: str,
        status: TraceStatus,
        detail: str,
        evidence: Optional[dict[str, Any]] = None,
        confidence_delta: float = 0.0,
        latency_ms: Optional[float] = None,
    ) -> None:
        self._seq += 1
        self.trace.append(
            TraceEvent(
                stage=stage,
                check_name=check_name,
                status=status,
                detail=detail,
                evidence=evidence or {},
                confidence_delta=confidence_delta,
                latency_ms=latency_ms,
                sequence=self._seq,
            )
        )

    @property
    def degraded(self) -> bool:
        return bool(self.degraded_stages)


class ComponentFailure(RuntimeError):
    """Raised inside a stage to simulate/realise a component failure (TC011)."""


T = TypeVar("T")


def run_stage(
    ctx: PipelineContext,
    stage: str,
    fn: Callable[[], T],
    *,
    default: Optional[T] = None,
) -> Optional[T]:
    """Run a stage body and return its result, degrading instead of crashing.

    Any exception is caught, recorded as a DEGRADED trace event, the stage is
    marked degraded, and ``default`` is returned so the pipeline continues with
    whatever it has. Honours ``submission.simulate_component_failure`` for the
    configured stage so the resilience path is exercisable deterministically
    (TC011).
    """
    start = time.perf_counter()
    sub = ctx.submission
    try:
        if sub.simulate_component_failure and sub.simulate_failure_stage == stage:
            raise ComponentFailure(f"Simulated failure in '{stage}' stage")
        return fn()
    except Exception as exc:  # noqa: BLE001 - deliberate: degrade, never crash
        latency = (time.perf_counter() - start) * 1000
        ctx.degraded_stages.append(stage)
        ctx.emit(
            stage=stage,
            check_name="component_health",
            status=TraceStatus.DEGRADED,
            detail=(
                f"The '{stage}' component failed and was skipped: {exc}. "
                "Processing continued with reduced information; confidence lowered "
                "and manual review recommended."
            ),
            evidence={"error": str(exc), "error_type": type(exc).__name__},
            confidence_delta=-0.3,
            latency_ms=latency,
        )
        return default
