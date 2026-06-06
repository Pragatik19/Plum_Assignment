"""Loads ``policy_terms.json`` into a typed, query-friendly :class:`Policy`.

All business rules (limits, copay, waiting periods, exclusions, document
requirements, fraud thresholds, roster) are read from the file here. Nothing
downstream hardcodes policy values - they ask the :class:`Policy` object.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from ..config import get_settings
from ..models.enums import ClaimCategory, DocumentType
from ..models.member import Member


class Policy:
    """Typed accessor over the raw policy dict.

    Intentionally a thin wrapper rather than a deep Pydantic tree: the policy file
    is the source of truth and we want to fail loudly if an expected key is
    missing, while still allowing the file to carry keys we do not model.
    """

    def __init__(self, raw: dict[str, Any]):
        self.raw = raw
        self._members: dict[str, Member] = {}
        for m in raw.get("members", []):
            member = Member(**m)
            self._members[member.member_id] = member

    # --- identity ---
    @property
    def policy_id(self) -> str:
        return self.raw["policy_id"]

    @property
    def is_active(self) -> bool:
        return self.raw.get("policy_holder", {}).get("renewal_status") == "ACTIVE"

    # --- members ---
    def get_member(self, member_id: str) -> Optional[Member]:
        return self._members.get(member_id)

    @property
    def members(self) -> list[Member]:
        return list(self._members.values())

    # --- categories ---
    def category_config(self, category: ClaimCategory) -> dict[str, Any]:
        key = category.value.lower()
        return self.raw.get("opd_categories", {}).get(key, {})

    def is_category_covered(self, category: ClaimCategory) -> bool:
        return bool(self.category_config(category).get("covered", False))

    # --- limits ---
    @property
    def per_claim_limit(self) -> float:
        return float(self.raw["coverage"]["per_claim_limit"])

    @property
    def annual_opd_limit(self) -> float:
        return float(self.raw["coverage"]["annual_opd_limit"])

    def sub_limit(self, category: ClaimCategory) -> Optional[float]:
        v = self.category_config(category).get("sub_limit")
        return float(v) if v is not None else None

    def copay_percent(self, category: ClaimCategory) -> float:
        return float(self.category_config(category).get("copay_percent", 0))

    def network_discount_percent(self, category: ClaimCategory) -> float:
        return float(self.category_config(category).get("network_discount_percent", 0))

    # --- documents ---
    def required_documents(self, category: ClaimCategory) -> list[DocumentType]:
        req = (
            self.raw.get("document_requirements", {})
            .get(category.value, {})
            .get("required", [])
        )
        return [DocumentType(d) for d in req]

    def optional_documents(self, category: ClaimCategory) -> list[DocumentType]:
        opt = (
            self.raw.get("document_requirements", {})
            .get(category.value, {})
            .get("optional", [])
        )
        return [DocumentType(d) for d in opt]

    # --- waiting periods ---
    @property
    def specific_waiting_periods(self) -> dict[str, int]:
        return self.raw.get("waiting_periods", {}).get("specific_conditions", {})

    @property
    def initial_waiting_period_days(self) -> int:
        return int(self.raw.get("waiting_periods", {}).get("initial_waiting_period_days", 0))

    def waiting_period_days(self, condition_key: str) -> Optional[int]:
        v = self.specific_waiting_periods.get(condition_key)
        return int(v) if v is not None else None

    @staticmethod
    def eligible_from(join_date: date, waiting_days: int) -> date:
        return join_date + timedelta(days=waiting_days)

    # --- exclusions ---
    @property
    def excluded_conditions(self) -> list[str]:
        return self.raw.get("exclusions", {}).get("conditions", [])

    def category_excluded_procedures(self, category: ClaimCategory) -> list[str]:
        return self.category_config(category).get("excluded_procedures", []) or self.category_config(
            category
        ).get("excluded_items", [])

    def category_covered_procedures(self, category: ClaimCategory) -> list[str]:
        return self.category_config(category).get("covered_procedures", []) or self.category_config(
            category
        ).get("covered_items", [])

    # --- pre-authorisation ---
    def high_value_tests_requiring_pre_auth(self, category: ClaimCategory) -> list[str]:
        return self.category_config(category).get("high_value_tests_requiring_pre_auth", [])

    def pre_auth_threshold(self, category: ClaimCategory) -> Optional[float]:
        v = self.category_config(category).get("pre_auth_threshold")
        return float(v) if v is not None else None

    # --- network ---
    @property
    def network_hospitals(self) -> list[str]:
        return self.raw.get("network_hospitals", [])

    def is_network_hospital(self, name: Optional[str]) -> bool:
        if not name:
            return False
        n = name.strip().lower()
        return any(h.strip().lower() in n or n in h.strip().lower() for h in self.network_hospitals)

    # --- submission rules ---
    @property
    def submission_deadline_days(self) -> int:
        return int(self.raw.get("submission_rules", {}).get("deadline_days_from_treatment", 36500))

    @property
    def minimum_claim_amount(self) -> float:
        return float(self.raw.get("submission_rules", {}).get("minimum_claim_amount", 0))

    # --- fraud ---
    @property
    def fraud_thresholds(self) -> dict[str, Any]:
        return self.raw.get("fraud_thresholds", {})


def load_policy(path: Optional[Path] = None) -> Policy:
    settings = get_settings()
    path = path or settings.policy_file
    with open(path, "r", encoding="utf-8") as f:
        return Policy(json.load(f))


@lru_cache
def get_policy() -> Policy:
    """Process-wide cached policy. Call ``get_policy.cache_clear()`` to reload."""
    return load_policy()
