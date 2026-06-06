"""API-level tests for the FastAPI app, using an isolated in-memory database via
a dependency override."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_session
from app.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _override():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"


def test_members_and_policy(client):
    assert len(client.get("/api/members").json()) == 12
    pol = client.get("/api/policy").json()
    assert pol["policy_id"] == "PLUM_GHI_2024"
    assert "CONSULTATION" in pol["categories"]


def test_submit_clean_consultation(client):
    payload = {
        "member_id": "EMP001", "policy_id": "PLUM_GHI_2024",
        "claim_category": "CONSULTATION", "treatment_date": "2024-11-01",
        "claimed_amount": 1500, "ytd_claims_amount": 5000,
        "documents": [
            {"file_id": "F1", "actual_type": "PRESCRIPTION",
             "content": {"patient_name": "Rajesh Kumar", "diagnosis": "Viral Fever"}},
            {"file_id": "F2", "actual_type": "HOSPITAL_BILL",
             "content": {"patient_name": "Rajesh Kumar",
                         "line_items": [{"description": "Consultation Fee", "amount": 1500}],
                         "total": 1500}},
        ],
    }
    r = client.post("/api/claims", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["decision"]["decision"] == "APPROVED"
    assert body["decision"]["approved_amount"] == 1350
    assert body["trace"]

    claim_id = body["claim_id"]
    assert client.get(f"/api/claims/{claim_id}").status_code == 200
    assert len(client.get("/api/claims").json()) == 1


def test_wrong_document_halts_via_api(client):
    payload = {
        "member_id": "EMP001", "policy_id": "PLUM_GHI_2024",
        "claim_category": "CONSULTATION", "treatment_date": "2024-11-01",
        "claimed_amount": 1500,
        "documents": [
            {"file_id": "F1", "actual_type": "PRESCRIPTION"},
            {"file_id": "F2", "actual_type": "PRESCRIPTION"},
        ],
    }
    body = client.post("/api/claims", json=payload).json()
    assert body["outcome_type"] == "DOCUMENT_ISSUE"
    assert "HOSPITAL_BILL" in body["document_issue_message"]


def test_missing_claim_404(client):
    assert client.get("/api/claims/NOPE").status_code == 404
