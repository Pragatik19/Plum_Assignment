"""Unit tests for the semantic heuristics (offline fallback paths)."""

from __future__ import annotations

from app.llm.semantic import SemanticService

WAITING_KEYS = [
    "diabetes", "hypertension", "thyroid_disorders", "joint_replacement",
    "maternity", "mental_health", "obesity_treatment", "hernia", "cataract",
]
EXCLUSIONS = [
    "Obesity and weight loss programs", "Bariatric surgery",
    "Cosmetic or aesthetic procedures", "Experimental treatments",
]


def test_diabetes_maps_to_waiting_key():
    s = SemanticService()
    assert s._heuristic_waiting("Type 2 Diabetes Mellitus", WAITING_KEYS) == "diabetes"


def test_herniation_does_not_match_hernia():
    """Whole-word match: 'Lumbar Disc Herniation' must NOT map to hernia (TC007)."""
    s = SemanticService()
    assert s._heuristic_waiting("Suspected Lumbar Disc Herniation", WAITING_KEYS) is None


def test_viral_fever_has_no_waiting_condition():
    s = SemanticService()
    assert s._heuristic_waiting("Viral Fever", WAITING_KEYS) is None


def test_obesity_matches_exclusion():
    s = SemanticService()
    assert s._heuristic_exclusion("Morbid Obesity - BMI 37", EXCLUSIONS) == (
        "Obesity and weight loss programs"
    )


def test_bariatric_matches_exclusion():
    s = SemanticService()
    matched = s._heuristic_exclusion("Bariatric Consultation and Customised Diet Plan", EXCLUSIONS)
    assert matched in ("Obesity and weight loss programs", "Bariatric surgery")


def test_clean_diagnosis_matches_no_exclusion():
    s = SemanticService()
    assert s._heuristic_exclusion("Acute Bronchitis", EXCLUSIONS) is None
