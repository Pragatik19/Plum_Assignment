"""High-level semantic operations used by the agents.

This is the boundary between "fuzzy" work (best handled by an LLM) and the
deterministic rules engine. Each operation has:

* an **LLM path** (Groq) used when a key is configured and online mode is on, and
* a **deterministic heuristic fallback** used offline, on LLM failure, or in CI.

Because every operation degrades to a heuristic, the whole system - including the
12-case eval suite - runs correctly with no API key, while real uploads benefit
from the vision/reasoning models when a key is present.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from pydantic import BaseModel, Field

from ..models.documents import ExtractedDocument, LineItem
from ..models.enums import DocumentQuality, DocumentType
from .client import GroqClient, LLMError, get_groq_client

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Heuristic keyword maps (used offline and as LLM fallback)
# --------------------------------------------------------------------------- #
WAITING_CONDITION_SYNONYMS: dict[str, list[str]] = {
    "diabetes": ["diabetes", "diabetic", "t2dm", "t1dm", "mellitus"],
    "hypertension": ["hypertension", "htn", "high blood pressure"],
    "thyroid_disorders": ["thyroid", "hypothyroid", "hyperthyroid"],
    "joint_replacement": ["joint replacement", "knee replacement", "hip replacement", "arthroplasty"],
    "maternity": ["maternity", "pregnancy", "delivery", "obstetric", "antenatal"],
    "mental_health": ["mental health", "depression", "anxiety", "psychiatric", "bipolar"],
    "obesity_treatment": ["obesity", "bariatric", "weight loss"],
    "hernia": ["hernia"],
    "cataract": ["cataract"],
}

EXCLUSION_KEYWORDS: dict[str, list[str]] = {
    "Self-inflicted injuries": ["self-inflicted", "self inflicted"],
    "War or nuclear hazard": ["war injury", "nuclear"],
    "Substance abuse treatment": ["substance abuse", "drug abuse", "alcohol abuse", "de-addiction"],
    "Experimental treatments": ["experimental"],
    "Infertility and assisted reproduction": ["infertility", "ivf", "assisted reproduction"],
    "Obesity and weight loss programs": [
        "obesity",
        "weight loss",
        "diet program",
        "diet plan",
        "nutrition program",
        "bariatric",
    ],
    "Bariatric surgery": ["bariatric"],
    "Cosmetic or aesthetic procedures": ["cosmetic", "aesthetic"],
    "Vaccination (non-medically necessary)": ["vaccination", "vaccine"],
    "Health supplements and tonics": ["supplement", "tonic"],
}


class _WaitingMap(BaseModel):
    condition_key: Optional[str] = None
    confidence: float = 1.0


class _ExclusionMatch(BaseModel):
    matched_exclusion: Optional[str] = None
    confidence: float = 1.0


class _DocClassification(BaseModel):
    doc_type: str = "UNKNOWN"
    quality: str = "GOOD"
    patient_name: Optional[str] = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class SemanticService:
    def __init__(self, client: Optional[GroqClient] = None):
        self.client = client or get_groq_client()

    @property
    def online(self) -> bool:
        return self.client.enabled

    # ------------------------------------------------------------------ #
    # Free-text diagnosis -> policy waiting-period key
    # ------------------------------------------------------------------ #
    def map_waiting_condition(
        self, *, diagnosis: str, treatment: str, valid_keys: list[str]
    ) -> Optional[str]:
        text = f"{diagnosis} {treatment}".strip()
        if not text:
            return None

        if self.online:
            try:
                res = self.client.structured_completion(
                    schema=_WaitingMap,
                    system_prompt=(
                        "You map a medical diagnosis/treatment to exactly one waiting-period "
                        "condition key from the allowed list, or null if none apply. "
                        f"Allowed keys: {valid_keys}."
                    ),
                    user_prompt=f"Diagnosis/treatment: {text!r}. Which key applies?",
                )
                if res.condition_key in valid_keys:
                    return res.condition_key
                if res.condition_key in (None, "null", ""):
                    return None
            except LLMError as e:
                logger.warning("map_waiting_condition LLM failed, using heuristic: %s", e)

        return self._heuristic_waiting(text, valid_keys)

    @staticmethod
    def _heuristic_waiting(text: str, valid_keys: list[str]) -> Optional[str]:
        t = text.lower()
        for key in valid_keys:
            for kw in WAITING_CONDITION_SYNONYMS.get(key, [key.replace("_", " ")]):
                # Whole-word match so e.g. "hernia" does not match "herniation"
                # ("Lumbar Disc Herniation" must not trigger the hernia wait, TC007).
                if re.search(rf"\b{re.escape(kw)}\b", t):
                    return key
        return None

    # ------------------------------------------------------------------ #
    # Free-text diagnosis/treatment -> policy exclusion
    # ------------------------------------------------------------------ #
    def match_exclusion(
        self, *, diagnosis: str, treatment: str, exclusions: list[str]
    ) -> Optional[str]:
        text = f"{diagnosis} {treatment}".strip()
        if not text:
            return None

        if self.online:
            try:
                res = self.client.structured_completion(
                    schema=_ExclusionMatch,
                    system_prompt=(
                        "Decide whether a diagnosis/treatment falls under any policy exclusion. "
                        "Return the exact matching exclusion string or null. "
                        f"Exclusions: {exclusions}."
                    ),
                    user_prompt=f"Diagnosis/treatment: {text!r}. Matching exclusion?",
                )
                if res.matched_exclusion in exclusions:
                    return res.matched_exclusion
                if res.matched_exclusion in (None, "null", ""):
                    return None
            except LLMError as e:
                logger.warning("match_exclusion LLM failed, using heuristic: %s", e)

        return self._heuristic_exclusion(text, exclusions)

    @staticmethod
    def _heuristic_exclusion(text: str, exclusions: list[str]) -> Optional[str]:
        t = text.lower()
        for exc in exclusions:
            keywords = EXCLUSION_KEYWORDS.get(exc)
            if keywords is None:
                # generic fallback: significant words from the exclusion name
                keywords = [w for w in re.findall(r"[a-z]+", exc.lower()) if len(w) > 4]
            if any(kw in t for kw in keywords):
                return exc
        return None

    # ------------------------------------------------------------------ #
    # Vision: classify + extract a real uploaded document
    # ------------------------------------------------------------------ #
    def classify_document_image(self, *, image_data_url: str) -> _DocClassification:
        """Classify a real uploaded image into a DocumentType + quality.

        Only meaningful when online; raises LLMError otherwise so the caller can
        fall back to the submitted ``actual_type`` hint.
        """
        return self.client.structured_completion(
            schema=_DocClassification,
            system_prompt=(
                "You are a medical-document classifier. Identify the document type "
                f"(one of {[t.value for t in DocumentType]}), assess legibility as one of "
                f"{[q.value for q in DocumentQuality]}, and read the patient name if visible."
            ),
            user_prompt="Classify this document and assess whether it is readable.",
            image_data_url=image_data_url,
        )

    def extract_document_image(
        self, *, image_data_url: str, doc_type: DocumentType
    ) -> ExtractedDocument:
        """Run vision OCR to extract structured fields from a real upload."""
        raw = self.client.structured_completion(
            schema=_VisionExtraction,
            system_prompt=(
                "You extract structured fields from an Indian medical document. "
                "Read handwriting and stamped text best-effort. For any field you "
                "cannot read confidently, leave it null and lower its confidence."
            ),
            user_prompt=f"Extract all relevant fields from this {doc_type.value}.",
            image_data_url=image_data_url,
        )
        return raw.to_extracted(doc_type)


class _VisionExtraction(BaseModel):
    patient_name: Optional[str] = None
    doctor_name: Optional[str] = None
    doctor_registration: Optional[str] = None
    diagnosis: Optional[str] = None
    treatment: Optional[str] = None
    medicines: list[str] = Field(default_factory=list)
    tests_ordered: list[str] = Field(default_factory=list)
    hospital_name: Optional[str] = None
    date: Optional[str] = None
    line_items: list[dict] = Field(default_factory=list)
    total: Optional[float] = None
    overall_confidence: float = 0.7
    unreadable_fields: list[str] = Field(default_factory=list)

    def to_extracted(self, doc_type: DocumentType) -> ExtractedDocument:
        items = []
        for it in self.line_items:
            try:
                items.append(LineItem(description=str(it.get("description", "")), amount=float(it.get("amount", 0))))
            except (TypeError, ValueError):
                continue
        return ExtractedDocument(
            file_id="",
            doc_type=doc_type,
            patient_name=self.patient_name,
            doctor_name=self.doctor_name,
            doctor_registration=self.doctor_registration,
            diagnosis=self.diagnosis,
            treatment=self.treatment,
            medicines=self.medicines,
            tests_ordered=self.tests_ordered,
            hospital_name=self.hospital_name,
            date=self.date,
            line_items=items,
            total=self.total,
            overall_confidence=self.overall_confidence,
            unreadable_fields=self.unreadable_fields,
        )


_default_semantic: Optional[SemanticService] = None


def get_semantic_service() -> SemanticService:
    global _default_semantic
    if _default_semantic is None:
        _default_semantic = SemanticService()
    return _default_semantic
