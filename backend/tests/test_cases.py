"""Integration tests: all 12 assignment test cases through the full pipeline.

Drives the same eval harness used to generate the report, so a passing suite and
a green eval report mean the same thing.
"""

from __future__ import annotations

import pytest

from eval.harness import evaluate_case, load_test_cases
from app.orchestrator import Orchestrator


@pytest.fixture(scope="module")
def evaluations():
    orch = Orchestrator()
    return {c["case_id"]: evaluate_case(orch, c) for c in load_test_cases()}


@pytest.mark.parametrize("case_id", [f"TC{n:03d}" for n in range(1, 13)])
def test_case_matches_expected(evaluations, case_id):
    ev = evaluations[case_id]
    assert ev.passed, f"{case_id} mismatch: {ev.mismatch_reason}"


def test_every_decision_has_a_trace(evaluations):
    for ev in evaluations.values():
        assert ev.result.trace, f"{ev.case_id} produced no trace"


def test_degraded_case_lowers_confidence_and_recommends_review(evaluations):
    """TC011: component failure -> APPROVED, degraded, lower confidence, review note."""
    ev = evaluations["TC011"]
    d = ev.result.decision
    assert ev.result.degraded is True
    assert d.decision.value == "APPROVED"
    assert d.confidence_score < 0.85
    assert d.manual_review_recommended is True
    assert any("manual review" in n.lower() for n in d.notes)
    assert "extraction" in ev.result.degraded_stages


def test_network_discount_before_copay_breakdown(evaluations):
    """TC010: the breakdown must show discount applied before co-pay."""
    fb = evaluations["TC010"].result.decision.financial_breakdown
    assert fb.is_network_hospital is True
    assert fb.network_discount_amount == 900
    assert fb.amount_after_discount == 3600
    assert fb.copay_amount == 360
    assert fb.approved_amount == 3240


def test_dental_partial_itemises_line_items(evaluations):
    """TC006: PARTIAL with per-line-item reasons."""
    d = evaluations["TC006"].result.decision
    assert d.decision.value == "PARTIAL"
    items = {li.description: li for li in d.line_item_decisions}
    assert items["Root Canal Treatment"].covered is True
    assert items["Teeth Whitening"].covered is False
    assert items["Teeth Whitening"].reason  # has a stated reason


def test_waiting_period_states_eligible_date(evaluations):
    """TC005: rejection must state the eligibility date (2024-11-30)."""
    d = evaluations["TC005"].result.decision
    assert d.decision.value == "REJECTED"
    assert any("2024-11-30" in r for r in d.reasons)


def test_fraud_routes_to_manual_review_with_signals(evaluations):
    """TC009: MANUAL_REVIEW and the triggering signal is surfaced."""
    res = evaluations["TC009"].result
    assert res.decision.decision.value == "MANUAL_REVIEW"
    assert res.fraud.requires_manual_review is True
    assert any(s.name == "same_day_claims" and s.triggered for s in res.fraud.signals)
