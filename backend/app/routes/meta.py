"""Reference endpoints the UI uses to build the submission form: member roster
and the policy's category/document configuration."""

from __future__ import annotations

import json

from fastapi import APIRouter

from ..config import get_settings
from ..models.member import Member
from ..policy.loader import get_policy

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/test-cases")
def test_cases() -> dict:
    """The 12 assignment scenarios, for one-click demo runs from the UI."""
    return json.loads(get_settings().test_cases_file.read_text(encoding="utf-8"))


@router.get("/members", response_model=list[Member])
def list_members() -> list[Member]:
    return get_policy().members


@router.get("/policy")
def policy_summary() -> dict:
    policy = get_policy()
    categories = {}
    for cat in policy.raw.get("opd_categories", {}):
        from ..models.enums import ClaimCategory

        try:
            c = ClaimCategory(cat.upper())
        except ValueError:
            continue
        categories[c.value] = {
            "covered": policy.is_category_covered(c),
            "sub_limit": policy.sub_limit(c),
            "copay_percent": policy.copay_percent(c),
            "network_discount_percent": policy.network_discount_percent(c),
            "required_documents": [d.value for d in policy.required_documents(c)],
            "optional_documents": [d.value for d in policy.optional_documents(c)],
        }
    return {
        "policy_id": policy.policy_id,
        "policy_name": policy.raw.get("policy_name"),
        "per_claim_limit": policy.per_claim_limit,
        "annual_opd_limit": policy.annual_opd_limit,
        "network_hospitals": policy.network_hospitals,
        "categories": categories,
    }
