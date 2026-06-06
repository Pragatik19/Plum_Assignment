"""Unit tests for the two HALT gates: document verification and consistency."""

from __future__ import annotations

from app.agents.base import PipelineContext
from app.agents.consistency import ConsistencyAgent
from app.agents.verification import VerificationAgent
from app.llm.semantic import SemanticService
from app.models.claim import ClaimSubmission
from app.models.documents import Document, ExtractedDocument
from app.models.enums import ClaimCategory, DocumentQuality, DocumentType, VerificationStatus


def _ctx(submission, policy):
    return PipelineContext(claim_id="T", submission=submission, policy=policy, semantic=SemanticService())


def test_wrong_document_names_uploaded_and_required(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category=ClaimCategory.CONSULTATION,
        treatment_date="2024-11-01", claimed_amount=1500,
        documents=[
            Document(file_id="F1", actual_type=DocumentType.PRESCRIPTION),
            Document(file_id="F2", actual_type=DocumentType.PRESCRIPTION),
        ],
    )
    out = VerificationAgent(_ctx(sub, policy)).run()
    assert out.status == VerificationStatus.WRONG_DOCUMENT
    assert "PRESCRIPTION" in out.member_message
    assert "HOSPITAL_BILL" in out.member_message  # names what is required


def test_unreadable_document_halts_without_rejecting(policy):
    sub = ClaimSubmission(
        member_id="EMP004", policy_id="PLUM_GHI_2024", claim_category=ClaimCategory.PHARMACY,
        treatment_date="2024-10-25", claimed_amount=800,
        documents=[
            Document(file_id="F3", actual_type=DocumentType.PRESCRIPTION, quality=DocumentQuality.GOOD),
            Document(file_id="F4", file_name="blurry_bill.jpg",
                     actual_type=DocumentType.PHARMACY_BILL, quality=DocumentQuality.UNREADABLE),
        ],
    )
    out = VerificationAgent(_ctx(sub, policy)).run()
    assert out.status == VerificationStatus.UNREADABLE
    assert "blurry_bill.jpg" in out.member_message
    assert "re-upload" in out.member_message.lower()


def test_all_documents_present_and_readable_passes(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category=ClaimCategory.CONSULTATION,
        treatment_date="2024-11-01", claimed_amount=1500,
        documents=[
            Document(file_id="F1", actual_type=DocumentType.PRESCRIPTION),
            Document(file_id="F2", actual_type=DocumentType.HOSPITAL_BILL),
        ],
    )
    assert VerificationAgent(_ctx(sub, policy)).run().ok


def test_consistency_detects_different_patients(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category=ClaimCategory.CONSULTATION,
        treatment_date="2024-11-01", claimed_amount=1500, documents=[],
    )
    extracted = [
        ExtractedDocument(file_id="F5", doc_type=DocumentType.PRESCRIPTION, patient_name="Rajesh Kumar"),
        ExtractedDocument(file_id="F6", doc_type=DocumentType.HOSPITAL_BILL, patient_name="Arjun Mehta"),
    ]
    out = ConsistencyAgent(_ctx(sub, policy)).run(extracted, policy.get_member("EMP001"))
    assert out.consistent is False
    assert "Rajesh Kumar" in out.member_message and "Arjun Mehta" in out.member_message


def test_consistency_allows_same_patient(policy):
    sub = ClaimSubmission(
        member_id="EMP001", policy_id="PLUM_GHI_2024", claim_category=ClaimCategory.CONSULTATION,
        treatment_date="2024-11-01", claimed_amount=1500, documents=[],
    )
    extracted = [
        ExtractedDocument(file_id="F5", doc_type=DocumentType.PRESCRIPTION, patient_name="Rajesh Kumar"),
        ExtractedDocument(file_id="F6", doc_type=DocumentType.HOSPITAL_BILL, patient_name="Rajesh Kumar"),
    ]
    out = ConsistencyAgent(_ctx(sub, policy)).run(extracted, policy.get_member("EMP001"))
    assert out.consistent is True
