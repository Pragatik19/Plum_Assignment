"""Resilience tests: the pipeline must never crash and must degrade visibly."""

from __future__ import annotations

import pytest

from app.models.claim import ClaimSubmission
from app.models.enums import ClaimCategory, Decision


def _base_submission(**overrides):
    data = dict(
        member_id="EMP001", policy_id="PLUM_GHI_2024",
        claim_category=ClaimCategory.CONSULTATION, treatment_date="2024-11-01",
        claimed_amount=1500,
        documents=[
            {"file_id": "F1", "actual_type": "PRESCRIPTION",
             "content": {"patient_name": "Rajesh Kumar", "diagnosis": "Viral Fever"}},
            {"file_id": "F2", "actual_type": "HOSPITAL_BILL",
             "content": {"patient_name": "Rajesh Kumar", "total": 1500,
                         "line_items": [{"description": "Consultation Fee", "amount": 1500}]}},
        ],
    )
    data.update(overrides)
    return ClaimSubmission(**data)


@pytest.mark.parametrize("stage", ["extraction", "eligibility", "coverage", "fraud_detection", "intake"])
def test_any_single_component_failure_does_not_crash(orchestrator, stage):
    sub = _base_submission(simulate_component_failure=True, simulate_failure_stage=stage)
    result = orchestrator.process(sub)  # must not raise
    assert result is not None
    assert result.degraded is True
    assert stage in result.degraded_stages
    # A decision is still produced (never a crash / 500).
    assert result.decision is not None or result.document_issue_message is not None


def test_degradation_lowers_confidence(orchestrator):
    clean = orchestrator.process(_base_submission())
    degraded = orchestrator.process(
        _base_submission(simulate_component_failure=True, simulate_failure_stage="extraction")
    )
    assert degraded.decision.confidence_score < clean.decision.confidence_score
    assert degraded.decision.manual_review_recommended is True


def test_empty_documents_does_not_crash(orchestrator):
    sub = _base_submission(documents=[])
    result = orchestrator.process(sub)
    assert result is not None  # halts on missing docs, no crash
