"""The multi-agent pipeline: one specialised agent per pipeline stage."""

from .adjudication import CoverageAgent, EligibilityAgent, FinancialAgent
from .base import ComponentFailure, PipelineContext, run_stage
from .consistency import ConsistencyAgent
from .extraction import ClaimFacts, ExtractionAgent, build_claim_facts, map_structured_content
from .fraud import FraudAgent
from .intake import IntakeAgent, IntakeResult
from .synthesis import SynthesisAgent
from .verification import VerificationAgent

__all__ = [
    "PipelineContext",
    "run_stage",
    "ComponentFailure",
    "IntakeAgent",
    "IntakeResult",
    "VerificationAgent",
    "ExtractionAgent",
    "ClaimFacts",
    "build_claim_facts",
    "map_structured_content",
    "ConsistencyAgent",
    "EligibilityAgent",
    "CoverageAgent",
    "FinancialAgent",
    "FraudAgent",
    "SynthesisAgent",
]
