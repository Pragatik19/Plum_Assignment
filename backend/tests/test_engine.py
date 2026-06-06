"""Unit tests for the deterministic rules engine - the financial/limit/date math
that must be exact and reproducible."""

from __future__ import annotations

from datetime import date

import pytest

from app.models.enums import ClaimCategory
from app.policy import engine


def test_copay_only_consultation(policy):
    """TC004: 1500 consultation, non-network -> 10% co-pay -> 1350."""
    fb = engine.compute_financials(
        policy=policy, category=ClaimCategory.CONSULTATION,
        covered_amount=1500, is_network_hospital=False,
    )
    assert fb.network_discount_amount == 0
    assert fb.copay_amount == 150
    assert fb.approved_amount == 1350


def test_network_discount_applied_before_copay(policy):
    """TC010: 4500 at network -> 20% discount (3600) -> 10% co-pay (360) -> 3240."""
    fb = engine.compute_financials(
        policy=policy, category=ClaimCategory.CONSULTATION,
        covered_amount=4500, is_network_hospital=True,
    )
    assert fb.network_discount_amount == 900
    assert fb.amount_after_discount == 3600
    assert fb.copay_amount == 360
    assert fb.approved_amount == 3240


def test_discount_order_matters(policy):
    """Co-pay-first would give 4500*0.9=4050 then 20% = 3240 too here, but the
    discount/co-pay bases differ in general; assert the labelled order."""
    fb = engine.compute_financials(
        policy=policy, category=ClaimCategory.CONSULTATION,
        covered_amount=4500, is_network_hospital=True,
    )
    labels = [s.label for s in fb.steps]
    assert labels.index("Network discount (20%)") < labels.index("Co-pay (10%)")


def test_per_claim_limit_gate_consultation(policy):
    """TC008: consultation effective cap is max(5000, 2000) = 5000."""
    within, cap = engine.check_per_claim_limit(
        policy=policy, category=ClaimCategory.CONSULTATION, amount=7500
    )
    assert cap == 5000
    assert within is False


def test_per_claim_cap_extends_to_higher_sublimit_dental(policy):
    """TC006: dental sub-limit 10000 > per-claim 5000, so 8000 is within cap."""
    within, cap = engine.check_per_claim_limit(
        policy=policy, category=ClaimCategory.DENTAL, amount=8000
    )
    assert cap == 10000
    assert within is True


def test_waiting_period_diabetes_blocks(policy):
    """TC005: join 2024-09-01 + 90 days = 2024-11-30; treatment 2024-10-15 blocked."""
    eligible, key, eligible_from = engine.waiting_period_check(
        policy=policy, join_date=date(2024, 9, 1),
        treatment_date=date(2024, 10, 15), condition_key="diabetes",
    )
    assert eligible is False
    assert key == "diabetes"
    assert eligible_from == date(2024, 11, 30)


def test_waiting_period_passes_after_window(policy):
    eligible, _, _ = engine.waiting_period_check(
        policy=policy, join_date=date(2024, 4, 1),
        treatment_date=date(2024, 11, 1), condition_key="diabetes",
    )
    assert eligible is True


def test_pre_auth_required_for_high_value_mri(policy):
    """TC007: MRI at 15000 > 10000 threshold requires pre-auth."""
    required, trigger = engine.pre_auth_required(
        policy=policy, category=ClaimCategory.DIAGNOSTIC,
        line_descriptions=["MRI Lumbar Spine"], tests_ordered=["MRI Lumbar Spine"],
        amount=15000,
    )
    assert required is True
    assert trigger == "MRI"


def test_pre_auth_not_required_below_threshold(policy):
    required, _ = engine.pre_auth_required(
        policy=policy, category=ClaimCategory.DIAGNOSTIC,
        line_descriptions=["MRI Brain"], tests_ordered=[], amount=8000,
    )
    assert required is False


def test_line_item_exclusion_dental(policy):
    """TC006: root canal covered, teeth whitening excluded."""
    cov = engine.classify_line_items(
        policy=policy, category=ClaimCategory.DENTAL,
        line_items=[("Root Canal Treatment", 8000), ("Teeth Whitening", 4000)],
    )
    assert cov.covered_amount == 8000
    assert cov.excluded_amount == 4000
    covered = {li.description: li.covered for li in cov.line_items}
    assert covered["Root Canal Treatment"] is True
    assert covered["Teeth Whitening"] is False


def test_annual_opd_cap(policy):
    """Approved is capped by remaining annual OPD limit."""
    fb = engine.compute_financials(
        policy=policy, category=ClaimCategory.PHARMACY,
        covered_amount=10000, is_network_hospital=False, ytd_claims_amount=48000,
    )
    # remaining = 50000 - 48000 = 2000
    assert fb.approved_amount == 2000
