"""Eval harness: run the 12 test cases and compare against expected outcomes.

Shared by the CLI report generator (``eval/run.py``) and the integration tests
(``tests/test_cases.py``) so there is a single source of truth for "what counts
as a match".
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.config import get_settings
from app.models.claim import ClaimSubmission
from app.models.decision import PipelineResult
from app.models.enums import OutcomeType
from app.orchestrator import Orchestrator


@dataclass
class CaseEvaluation:
    case_id: str
    case_name: str
    expected: dict[str, Any]
    result: PipelineResult
    passed: bool
    checks: list[tuple[str, bool, str]] = field(default_factory=list)  # (label, ok, detail)
    mismatch_reason: Optional[str] = None


def load_test_cases(path: Optional[Path] = None) -> list[dict]:
    path = path or get_settings().test_cases_file
    return json.loads(Path(path).read_text(encoding="utf-8"))["test_cases"]


def _confidence_threshold(spec: str) -> float:
    # e.g. "above 0.85" -> 0.85
    return float(spec.strip().lower().replace("above", "").strip())


def evaluate_case(orch: Orchestrator, case: dict) -> CaseEvaluation:
    expected = case["expected"]
    submission = ClaimSubmission(**case["input"])
    result = orch.process(submission, claim_id=case["case_id"])
    checks: list[tuple[str, bool, str]] = []

    exp_decision = expected.get("decision", "__missing__")

    # Document-issue cases (expected decision is null).
    if exp_decision is None:
        is_issue = result.outcome_type == OutcomeType.DOCUMENT_ISSUE
        checks.append((
            "Halted before any claim decision",
            is_issue,
            f"outcome_type={result.outcome_type.value}",
        ))
        has_msg = bool(result.document_issue_message)
        checks.append((
            "Produced a specific member-facing message",
            has_msg,
            (result.document_issue_message or "")[:120],
        ))
    else:
        decision = result.decision
        got = decision.decision.value if decision else None
        ok_decision = got == exp_decision
        checks.append((f"Decision == {exp_decision}", ok_decision, f"got {got}"))

        if "approved_amount" in expected:
            exp_amt = expected["approved_amount"]
            got_amt = decision.approved_amount if decision else None
            ok_amt = decision is not None and abs(got_amt - exp_amt) < 0.01
            checks.append((f"Approved amount == {exp_amt}", ok_amt, f"got {got_amt}"))

        if "rejection_reasons" in expected:
            exp_reasons = set(expected["rejection_reasons"])
            got_reasons = {r.value for r in decision.rejection_reasons} if decision else set()
            ok_reasons = exp_reasons.issubset(got_reasons)
            checks.append((
                f"Rejection reasons include {sorted(exp_reasons)}",
                ok_reasons,
                f"got {sorted(got_reasons)}",
            ))

        if "confidence_score" in expected and isinstance(expected["confidence_score"], str):
            thr = _confidence_threshold(expected["confidence_score"])
            got_conf = decision.confidence_score if decision else 0.0
            ok_conf = got_conf > thr
            checks.append((f"Confidence > {thr}", ok_conf, f"got {got_conf}"))

    passed = all(ok for _, ok, _ in checks)
    mismatch = None if passed else "; ".join(f"{lbl} ({d})" for lbl, ok, d in checks if not ok)
    return CaseEvaluation(
        case_id=case["case_id"],
        case_name=case["case_name"],
        expected=expected,
        result=result,
        passed=passed,
        checks=checks,
        mismatch_reason=mismatch,
    )


def run_all(*, offline: bool = True) -> list[CaseEvaluation]:
    if offline:
        get_settings().llm_offline_mode = True
    orch = Orchestrator()
    return [evaluate_case(orch, c) for c in load_test_cases()]
