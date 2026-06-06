"""Stage 2 - Extraction agent.

Turns each submitted :class:`Document` into a normalised
:class:`ExtractedDocument`:

* **Structured fallback** - when the document carries pre-extracted ``content``
  (the 12 test cases), map it directly (deterministic, high confidence).
* **Real upload** - when it carries an image and the LLM is online, run Groq
  vision OCR.

``map_structured_content`` is a pure function reused by the orchestrator's
degraded-path fallback, so even if this agent is skipped the pipeline can still
derive facts from the raw submission (TC011).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

from ..llm.client import LLMError
from ..models.documents import Document, ExtractedDocument, LineItem
from ..models.enums import DocumentQuality, DocumentType, TraceStatus
from .base import PipelineContext

STAGE = "extraction"


def _line_items_from_content(content: dict) -> list[LineItem]:
    items: list[LineItem] = []
    for it in content.get("line_items", []) or []:
        try:
            items.append(LineItem(description=str(it.get("description", "")), amount=float(it.get("amount", 0))))
        except (TypeError, ValueError):
            continue
    return items


def map_structured_content(doc: Document, *, confidence: float = 0.97) -> ExtractedDocument:
    """Pure mapping from a document's structured ``content``/hints to an
    :class:`ExtractedDocument`. Safe to call with no ``content`` (returns a
    skeleton carrying only the hints)."""
    content = doc.content or {}
    patient = content.get("patient_name") or doc.patient_name_on_doc
    return ExtractedDocument(
        file_id=doc.file_id,
        doc_type=doc.actual_type or DocumentType.UNKNOWN,
        quality=doc.quality or DocumentQuality.GOOD,
        patient_name=patient,
        doctor_name=content.get("doctor_name"),
        doctor_registration=content.get("doctor_registration"),
        diagnosis=content.get("diagnosis"),
        treatment=content.get("treatment"),
        medicines=list(content.get("medicines", []) or []),
        tests_ordered=list(content.get("tests_ordered", []) or []),
        hospital_name=content.get("hospital_name"),
        date=content.get("date"),
        line_items=_line_items_from_content(content),
        total=content.get("total"),
        overall_confidence=confidence if doc.content else 0.6,
        raw_fields=content,
    )


@dataclass
class ClaimFacts:
    """Aggregated, adjudication-ready view across all extracted documents."""

    diagnosis: str = ""
    treatment: str = ""
    tests_ordered: list[str] = field(default_factory=list)
    line_items: list[tuple[str, float]] = field(default_factory=list)
    bill_total: Optional[float] = None
    hospital_name: Optional[str] = None
    patient_names_by_file: dict[str, str] = field(default_factory=dict)
    doctor_registrations: list[str] = field(default_factory=list)
    min_doc_confidence: float = 1.0


def build_claim_facts(extracted: list[ExtractedDocument], *, claimed_amount: float) -> ClaimFacts:
    facts = ClaimFacts()
    diagnoses: list[str] = []
    treatments: list[str] = []
    line_items: list[tuple[str, float]] = []
    for d in extracted:
        if d.diagnosis:
            diagnoses.append(d.diagnosis)
        if d.treatment:
            treatments.append(d.treatment)
        facts.tests_ordered.extend(d.tests_ordered)
        if d.hospital_name and not facts.hospital_name:
            facts.hospital_name = d.hospital_name
        if d.doctor_registration:
            facts.doctor_registrations.append(d.doctor_registration)
        if d.patient_name:
            facts.patient_names_by_file[d.file_id] = d.patient_name
        if d.total is not None and facts.bill_total is None:
            facts.bill_total = d.total
        for li in d.line_items:
            line_items.append((li.description, li.amount))
        facts.min_doc_confidence = min(facts.min_doc_confidence, d.overall_confidence)

    facts.diagnosis = "; ".join(diagnoses)
    facts.treatment = "; ".join(treatments)

    # Fall back to a single synthetic line item when no itemised bill exists, so
    # downstream coverage/financial math always has something to work on.
    if not line_items:
        amount = facts.bill_total if facts.bill_total is not None else claimed_amount
        line_items = [("Claimed amount", float(amount))]
    facts.line_items = line_items
    return facts


class ExtractionAgent:
    """input: list[Document]  ->  output: list[ExtractedDocument]; raises nothing
    (errors surface via the orchestrator's stage guard)."""

    name = STAGE

    def __init__(self, ctx: PipelineContext):
        self.ctx = ctx

    def run(self, documents: list[Document]) -> list[ExtractedDocument]:
        out: list[ExtractedDocument] = []
        for doc in documents:
            start = time.perf_counter()
            extracted, mode = self._extract_one(doc)
            latency = (time.perf_counter() - start) * 1000
            status = TraceStatus.PASS
            if extracted.unreadable_fields:
                status = TraceStatus.WARN
            self.ctx.emit(
                stage=STAGE,
                check_name="extract_document",
                status=status,
                detail=(
                    f"Extracted {extracted.doc_type.value} for file {doc.file_id} via {mode} "
                    f"(confidence {extracted.overall_confidence:.2f})."
                ),
                evidence={
                    "file_id": doc.file_id,
                    "mode": mode,
                    "patient_name": extracted.patient_name,
                    "diagnosis": extracted.diagnosis,
                    "line_items": [(li.description, li.amount) for li in extracted.line_items],
                    "unreadable_fields": extracted.unreadable_fields,
                },
                confidence_delta=min(0.0, extracted.overall_confidence - 0.95),
                latency_ms=latency,
            )
            out.append(extracted)
        return out

    def _extract_one(self, doc: Document) -> tuple[ExtractedDocument, str]:
        if doc.has_structured_content or not doc.has_image:
            return map_structured_content(doc), "structured-content"
        # Real upload path: vision OCR.
        try:
            data_url = doc.image_base64
            if doc.mime_type and not data_url.startswith("data:"):
                data_url = f"data:{doc.mime_type};base64,{data_url}"
            doc_type = doc.actual_type or DocumentType.UNKNOWN
            extracted = self.ctx.semantic.extract_document_image(
                image_data_url=data_url, doc_type=doc_type
            )
            extracted.file_id = doc.file_id
            if doc.quality:
                extracted.quality = doc.quality
            return extracted, "vision-ocr"
        except LLMError:
            # Vision failed; degrade to the hint-only skeleton rather than crash.
            fallback = map_structured_content(doc)
            fallback.overall_confidence = 0.4
            fallback.unreadable_fields = ["all (vision OCR unavailable)"]
            return fallback, "vision-failed-fallback"
