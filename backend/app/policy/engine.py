"""Deterministic rules engine.

Pure functions over the typed :class:`Policy`. No LLM calls, no I/O, no global
state - given the same inputs they always produce the same money/date/limit
outputs. This is what makes financial results exact and reproducible (TC004,
TC010) and what the unit tests pin down.

The *fuzzy* mapping (free-text diagnosis -> waiting-period key, diagnosis ->
exclusion) lives in :mod:`app.llm.semantic`; this module consumes the resolved
keys and applies the arithmetic.

Documented interpretation of the per-claim ceiling
--------------------------------------------------
The policy exposes a global ``per_claim_limit`` (5000) and per-category
``sub_limit`` values. The provided expected outputs are only mutually consistent
under one reading:

* TC008 (consultation, claimed 7500) -> REJECTED for exceeding the 5000 limit.
* TC010 (consultation, covered 4500 -> approved 3240) -> the 2000 consultation
  sub-limit does **not** cap the bundled bill.
* TC006 (dental, covered 8000) -> APPROVED, even though 8000 > 5000.

The only ceiling consistent with all three is
``effective_cap = max(per_claim_limit, sub_limit(category))``: the per-claim
limit is the default ceiling, and a category whose sub-limit is higher extends it
to that sub-limit. Exceeding the effective cap rejects the claim (it is a gate,
not a silent cap, per TC008's expected REJECTED). This trade-off is documented in
ARCHITECTURE.md.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from ..models.enums import ClaimCategory, RejectionReason
from ..models.results import (
    CoverageResult,
    FinancialBreakdown,
    FinancialStep,
    LineItemDecision,
)
from .loader import Policy


def _round2(x: float) -> float:
    return round(x + 1e-9, 2)


# --------------------------------------------------------------------------- #
# Waiting periods
# --------------------------------------------------------------------------- #
def waiting_period_check(
    *,
    policy: Policy,
    join_date: Optional[date],
    treatment_date: date,
    condition_key: Optional[str],
) -> tuple[bool, Optional[str], Optional[date]]:
    """Return ``(eligible, condition_key, eligible_from_date)``.

    ``condition_key`` must already be resolved to a key present in the policy's
    ``specific_conditions`` (or ``None`` if the diagnosis maps to no waited
    condition). Also applies the initial waiting period.
    """
    if join_date is None:
        return True, None, None

    # Specific condition waiting period takes precedence when present.
    if condition_key:
        days = policy.waiting_period_days(condition_key)
        if days is not None:
            eligible_from = Policy.eligible_from(join_date, days)
            if treatment_date < eligible_from:
                return False, condition_key, eligible_from

    # Initial waiting period (applies to everything).
    initial = policy.initial_waiting_period_days
    if initial:
        eligible_from = Policy.eligible_from(join_date, initial)
        if treatment_date < eligible_from:
            return False, "initial_waiting_period", eligible_from

    return True, condition_key, None


# --------------------------------------------------------------------------- #
# Pre-authorisation
# --------------------------------------------------------------------------- #
def pre_auth_required(
    *,
    policy: Policy,
    category: ClaimCategory,
    line_descriptions: list[str],
    tests_ordered: list[str],
    amount: float,
) -> tuple[bool, Optional[str]]:
    """Return ``(required, trigger_test)`` for high-value diagnostic tests.

    A test triggers pre-auth when its name matches one of the category's
    ``high_value_tests_requiring_pre_auth`` and the claim amount exceeds the
    category ``pre_auth_threshold`` (TC007: MRI at 15000 > 10000).
    """
    high_value = policy.high_value_tests_requiring_pre_auth(category)
    if not high_value:
        return False, None
    threshold = policy.pre_auth_threshold(category)
    haystack = " ".join(line_descriptions + tests_ordered).lower()
    for test in high_value:
        if test.lower() in haystack:
            if threshold is None or amount > threshold:
                return True, test
    return False, None


# --------------------------------------------------------------------------- #
# Coverage: per-line-item + effective per-claim cap
# --------------------------------------------------------------------------- #
def effective_per_claim_cap(policy: Policy, category: ClaimCategory) -> float:
    """max(global per-claim limit, category sub-limit). See module docstring."""
    sub = policy.sub_limit(category) or 0.0
    return max(policy.per_claim_limit, sub)


def classify_line_items(
    *,
    policy: Policy,
    category: ClaimCategory,
    line_items: list[tuple[str, float]],
) -> CoverageResult:
    """Split line items into covered/excluded using the category's procedure
    lists. Categories without explicit procedure lists (e.g. consultation) treat
    every line item as covered here - condition-level exclusions are handled by
    the eligibility stage, not here.
    """
    excluded_names = [p.lower() for p in policy.category_excluded_procedures(category)]
    covered_names = [p.lower() for p in policy.category_covered_procedures(category)]

    decisions: list[LineItemDecision] = []
    covered_amount = 0.0
    excluded_amount = 0.0

    for desc, amount in line_items:
        d = desc.lower()
        matched_excluded = next((p for p in excluded_names if p in d or d in p), None)
        if matched_excluded:
            decisions.append(
                LineItemDecision(
                    description=desc,
                    amount=amount,
                    covered=False,
                    reason=f"'{desc}' is an excluded {category.value.lower()} procedure under the policy.",
                )
            )
            excluded_amount += amount
            continue

        # If the category defines an explicit covered list and the item is not on
        # it, flag it as not covered; otherwise default to covered.
        if covered_names and not any(p in d or d in p for p in covered_names):
            decisions.append(
                LineItemDecision(
                    description=desc,
                    amount=amount,
                    covered=False,
                    reason=f"'{desc}' is not a covered {category.value.lower()} procedure under the policy.",
                )
            )
            excluded_amount += amount
            continue

        decisions.append(
            LineItemDecision(
                description=desc, amount=amount, covered=True, reason="Covered under policy."
            )
        )
        covered_amount += amount

    return CoverageResult(
        category_covered=policy.is_category_covered(category),
        line_items=decisions,
        covered_amount=_round2(covered_amount),
        excluded_amount=_round2(excluded_amount),
        per_claim_limit=policy.per_claim_limit,
        sub_limit=policy.sub_limit(category),
    )


# --------------------------------------------------------------------------- #
# Financial calculation (order matters: discount -> copay -> annual cap)
# --------------------------------------------------------------------------- #
def compute_financials(
    *,
    policy: Policy,
    category: ClaimCategory,
    covered_amount: float,
    is_network_hospital: bool,
    ytd_claims_amount: float = 0.0,
) -> FinancialBreakdown:
    """Apply network discount, then co-pay, then the remaining annual OPD cap.

    Network discount is applied **before** co-pay (TC010). Every step is recorded
    in ``steps`` for full explainability.
    """
    steps: list[FinancialStep] = [
        FinancialStep(label="Covered amount (after line-item exclusions)", amount=_round2(covered_amount))
    ]

    discount_pct = policy.network_discount_percent(category) if is_network_hospital else 0.0
    discount_amt = _round2(covered_amount * discount_pct / 100.0)
    after_discount = _round2(covered_amount - discount_amt)
    if discount_pct:
        steps.append(
            FinancialStep(
                label=f"Network discount ({discount_pct:.0f}%)",
                amount=-discount_amt,
                note=f"Applied first because treatment was at a network hospital.",
            )
        )
        steps.append(FinancialStep(label="After network discount", amount=after_discount))

    copay_pct = policy.copay_percent(category)
    copay_amt = _round2(after_discount * copay_pct / 100.0)
    after_copay = _round2(after_discount - copay_amt)
    if copay_pct:
        steps.append(
            FinancialStep(
                label=f"Co-pay ({copay_pct:.0f}%)",
                amount=-copay_amt,
                note="Applied after any network discount.",
            )
        )
        steps.append(FinancialStep(label="After co-pay", amount=after_copay))

    approved = after_copay

    # Remaining annual OPD limit cap.
    remaining_annual = policy.annual_opd_limit - ytd_claims_amount
    if approved > remaining_annual:
        approved = _round2(max(0.0, remaining_annual))
        steps.append(
            FinancialStep(
                label="Capped at remaining annual OPD limit",
                amount=approved,
                note=f"Annual OPD limit {policy.annual_opd_limit:.0f} - YTD {ytd_claims_amount:.0f}.",
            )
        )

    approved = _round2(approved)
    steps.append(FinancialStep(label="Approved amount", amount=approved))

    return FinancialBreakdown(
        claimed_amount=_round2(covered_amount),
        covered_amount=_round2(covered_amount),
        network_discount_percent=discount_pct,
        network_discount_amount=discount_amt,
        amount_after_discount=after_discount,
        copay_percent=copay_pct,
        copay_amount=copay_amt,
        amount_after_copay=after_copay,
        sub_limit_applied=policy.sub_limit(category),
        approved_amount=approved,
        is_network_hospital=is_network_hospital,
        steps=steps,
    )


# --------------------------------------------------------------------------- #
# Limit gates
# --------------------------------------------------------------------------- #
def check_per_claim_limit(
    *, policy: Policy, category: ClaimCategory, amount: float
) -> tuple[bool, float]:
    """Return ``(within_limit, effective_cap)`` for the covered amount."""
    cap = effective_per_claim_cap(policy, category)
    return amount <= cap, cap
