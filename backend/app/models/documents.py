"""Document-related contracts: raw input documents and extracted content."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from .enums import DocumentQuality, DocumentType


class LineItem(BaseModel):
    """A single billed line item on a hospital/pharmacy bill."""

    description: str
    amount: float = Field(ge=0)


class Document(BaseModel):
    """An uploaded document as submitted with the claim.

    Two ingestion modes are supported through one contract:

    * **Structured fallback** - ``content`` carries pre-extracted fields (this is
      what the 12 test cases provide). When present, the extraction agent uses it
      directly and skips OCR.
    * **Real upload** - ``image_base64`` / ``mime_type`` carry the raw file; the
      extraction agent runs Groq vision OCR over it.

    ``actual_type`` / ``quality`` / ``patient_name_on_doc`` mirror the optional
    hints provided by the test harness and are also produced by the verification
    and extraction agents for real uploads.
    """

    file_id: str
    file_name: Optional[str] = None
    actual_type: Optional[DocumentType] = None
    quality: Optional[DocumentQuality] = None
    patient_name_on_doc: Optional[str] = None
    content: Optional[dict[str, Any]] = None
    image_base64: Optional[str] = None
    mime_type: Optional[str] = None

    @property
    def has_structured_content(self) -> bool:
        return self.content is not None

    @property
    def has_image(self) -> bool:
        return bool(self.image_base64)


class ExtractedDocument(BaseModel):
    """Normalised extraction output for one document.

    Per-field confidences let downstream stages and the trace explain *why*
    overall confidence may be reduced (e.g. a stamp obscured an amount) without
    discarding the whole document.
    """

    file_id: str
    doc_type: DocumentType
    quality: DocumentQuality = DocumentQuality.GOOD
    patient_name: Optional[str] = None
    doctor_name: Optional[str] = None
    doctor_registration: Optional[str] = None
    diagnosis: Optional[str] = None
    treatment: Optional[str] = None
    medicines: list[str] = Field(default_factory=list)
    tests_ordered: list[str] = Field(default_factory=list)
    hospital_name: Optional[str] = None
    date: Optional[str] = None
    line_items: list[LineItem] = Field(default_factory=list)
    total: Optional[float] = None

    field_confidences: dict[str, float] = Field(default_factory=dict)
    unreadable_fields: list[str] = Field(default_factory=list)
    alteration_flags: list[str] = Field(default_factory=list)
    overall_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    raw_fields: dict[str, Any] = Field(default_factory=dict)
