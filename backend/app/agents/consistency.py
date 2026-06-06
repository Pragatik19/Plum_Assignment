"""Stage 3 - Cross-document identity/consistency gate.

The second HALT gate. After extraction, confirm all documents belong to the same
patient and that the patient is the claiming member (or a dependent). Surfaces
the specific names found on each document (TC003).
"""

from __future__ import annotations

import re
from typing import Optional

from ..models.documents import ExtractedDocument
from ..models.enums import TraceStatus, VerificationStatus
from ..models.member import Member
from ..models.results import ConsistencyOutcome
from .base import PipelineContext

STAGE = "consistency"


def _normalise(name: str) -> str:
    return re.sub(r"[^a-z ]", "", name.lower()).strip()


def _names_match(a: str, b: str) -> bool:
    """Loose match: identical, or one is contained in the other, or they share a
    surname/given-name token. Tolerates 'Dr.' prefixes and ordering."""
    na, nb = _normalise(a), _normalise(b)
    if not na or not nb:
        return True
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = set(na.split()), set(nb.split())
    # Require a meaningful shared token (length > 2) to count as a match.
    return any(len(t) > 2 for t in ta & tb)


class ConsistencyAgent:
    """input: list[ExtractedDocument] + Member  ->  output: ConsistencyOutcome."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self, extracted: list[ExtractedDocument], member: Optional[Member]) -> ConsistencyOutcome:
        names_by_file = {d.file_id: d.patient_name for d in extracted if d.patient_name}
        expected = member.name if member else None

        distinct = list({_normalise(n): n for n in names_by_file.values()}.values())

        # Compare every pair of patient names found across documents.
        mismatch_pair: Optional[tuple[str, str]] = None
        for i in range(len(distinct)):
            for j in range(i + 1, len(distinct)):
                if not _names_match(distinct[i], distinct[j]):
                    mismatch_pair = (distinct[i], distinct[j])
                    break
            if mismatch_pair:
                break

        if mismatch_pair:
            msg = (
                f"The uploaded documents appear to belong to different people: "
                f"one document is for '{mismatch_pair[0]}' and another is for "
                f"'{mismatch_pair[1]}'. All documents in a claim must be for the same "
                f"patient. Please check and re-upload the correct documents."
            )
            self.ctx.emit(stage=STAGE, check_name="patient_identity", status=TraceStatus.HALT,
                          detail=msg, evidence={"names_by_file": names_by_file})
            return ConsistencyOutcome(
                consistent=False,
                member_message=msg,
                patient_names_by_file=names_by_file,
                expected_member_name=expected,
            )

        # Optional: warn if the single patient does not match the member roster.
        if expected and distinct and not any(_names_match(expected, n) for n in distinct):
            self.ctx.emit(stage=STAGE, check_name="member_match", status=TraceStatus.WARN,
                          detail=f"Patient name(s) {distinct} do not clearly match the claiming "
                                 f"member '{expected}'. Proceeding (may be a covered dependent).",
                          evidence={"expected": expected, "found": distinct})
        else:
            self.ctx.emit(stage=STAGE, check_name="patient_identity", status=TraceStatus.PASS,
                          detail="All documents are consistent with a single patient.",
                          evidence={"names_by_file": names_by_file})

        return ConsistencyOutcome(
            consistent=True,
            patient_names_by_file=names_by_file,
            expected_member_name=expected,
        )
