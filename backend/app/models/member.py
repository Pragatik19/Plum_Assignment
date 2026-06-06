"""Member/roster contract, parsed from the policy file."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class Member(BaseModel):
    member_id: str
    name: str
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    relationship: Optional[str] = None
    join_date: Optional[date] = None
    primary_member_id: Optional[str] = None
    dependents: list[str] = Field(default_factory=list)
