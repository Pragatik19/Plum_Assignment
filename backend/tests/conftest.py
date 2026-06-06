"""Shared test fixtures. Forces deterministic offline LLM mode for all tests."""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.llm.semantic import SemanticService
from app.orchestrator import Orchestrator
from app.policy.loader import load_policy


@pytest.fixture(autouse=True)
def _offline():
    get_settings().llm_offline_mode = True
    yield


@pytest.fixture
def policy():
    return load_policy()


@pytest.fixture
def orchestrator(policy):
    return Orchestrator(policy=policy, semantic=SemanticService())
