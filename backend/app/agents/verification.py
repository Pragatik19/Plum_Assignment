"""Stage 1 - Document verification gate.

The first HALT gate. Before any extraction or adjudication, confirm the *right*
documents were uploaded for the claim category and that they are *readable*. On a
problem it produces a specific, actionable, member-facing message and the
orchestrator stops the pipeline (no claim decision is made).

Covers TC001 (wrong/missing document) and TC002 (unreadable document).
"""

from __future__ import annotations

from collections import Counter
from typing import Optional

from ..llm.client import LLMError
from ..models.documents import Document
from ..models.enums import DocumentQuality, DocumentType, TraceStatus, VerificationStatus
from ..models.results import VerificationOutcome
from .base import PipelineContext

STAGE = "verification"

_UNREADABLE = {DocumentQuality.UNREADABLE}


def _humanise(types: list[DocumentType]) -> str:
    return ", ".join(t.value for t in types)


class VerificationAgent:
    """input: list[Document] + category  ->  output: VerificationOutcome."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def _doc_type(self, doc: Document) -> tuple[DocumentType, DocumentQuality]:
        """Resolve a document's type/quality, using the submitted hint first and
        Groq vision classification only for real uploads with no hint."""
        if doc.actual_type is not None:
            return doc.actual_type, (doc.quality or DocumentQuality.GOOD)
        if doc.has_image and self.ctx.semantic.online:
            try:
                res = self.ctx.semantic.classify_document_image(image_data_url=self._data_url(doc))
                return DocumentType(res.doc_type), DocumentQuality(res.quality)
            except (LLMError, ValueError):
                pass
        return DocumentType.UNKNOWN, (doc.quality or DocumentQuality.GOOD)

    @staticmethod
    def _data_url(doc: Document) -> str:
        url = doc.image_base64 or ""
        if doc.mime_type and not url.startswith("data:"):
            return f"data:{doc.mime_type};base64,{url}"
        return url

    def run(self) -> VerificationOutcome:
        sub = self.ctx.submission
        category = sub.claim_category
        required = self.ctx.policy.required_documents(category)

        resolved = [(doc, *self._doc_type(doc)) for doc in sub.documents]
        provided_types = [t for _, t, _ in resolved]

        # --- presence / correctness check ---
        provided_counter = Counter(provided_types)
        missing = [t for t in required if provided_counter[t] == 0]

        if missing:
            uploaded_desc = self._describe_uploaded(provided_counter)
            outcome = VerificationOutcome(
                status=VerificationStatus.WRONG_DOCUMENT
                if provided_types
                else VerificationStatus.MISSING_DOCUMENT,
                member_message=(
                    f"You uploaded {uploaded_desc}. A {category.value} claim requires "
                    f"{_humanise(required)}. Please upload the following missing document(s): "
                    f"{_humanise(missing)}."
                ),
                required_types=required,
                provided_types=provided_types,
                missing_types=missing,
            )
            self.ctx.emit(stage=STAGE, check_name="required_documents", status=TraceStatus.HALT,
                          detail=outcome.member_message,
                          evidence={"required": [t.value for t in required],
                                    "provided": [t.value for t in provided_types],
                                    "missing": [t.value for t in missing]})
            return outcome

        self.ctx.emit(stage=STAGE, check_name="required_documents", status=TraceStatus.PASS,
                      detail=f"All required documents present for {category.value}: {_humanise(required)}.",
                      evidence={"required": [t.value for t in required],
                                "provided": [t.value for t in provided_types]})

        # --- readability check ---
        unreadable = [(doc, t) for doc, t, q in resolved if q in _UNREADABLE]
        if unreadable:
            files = [d.file_name or d.file_id for d, _ in unreadable]
            types = [t for _, t in unreadable]
            outcome = VerificationOutcome(
                status=VerificationStatus.UNREADABLE,
                member_message=(
                    f"We could not read your {_humanise(types)} "
                    f"(file: {', '.join(files)}). The image is too blurry/unreadable. "
                    f"Please re-upload a clear photo or scan of this specific document. "
                    f"Your other documents are fine."
                ),
                required_types=required,
                provided_types=provided_types,
                unreadable_files=files,
            )
            self.ctx.emit(stage=STAGE, check_name="document_readability", status=TraceStatus.HALT,
                          detail=outcome.member_message,
                          evidence={"unreadable_files": files,
                                    "unreadable_types": [t.value for t in types]})
            return outcome

        self.ctx.emit(stage=STAGE, check_name="document_readability", status=TraceStatus.PASS,
                      detail="All submitted documents are readable.")

        return VerificationOutcome(
            status=VerificationStatus.OK,
            required_types=required,
            provided_types=provided_types,
        )

    @staticmethod
    def _describe_uploaded(counter: Counter) -> str:
        if not counter:
            return "no documents"
        parts = []
        for t, n in counter.items():
            label = t.value
            parts.append(f"{n} {label} document" + ("s" if n > 1 else ""))
        return " and ".join(parts)
