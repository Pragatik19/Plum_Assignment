"""Application configuration loaded from environment.

All tunables live here so the rest of the codebase never reads ``os.environ``
directly. Policy *business* rules are NOT configured here - those are read from
``policy_terms.json`` at runtime (see :mod:`app.policy`).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime settings. Override any field via an env var of the same name."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Groq / LLM ---
    groq_api_key: str = ""
    groq_text_model: str = "llama-3.3-70b-versatile"
    groq_vision_model: str = "meta-llama/llama-4-scout-17b-16e-instruct"
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    # When true, the LLM layer never calls Groq and uses deterministic local
    # heuristics instead. Auto-enabled when no API key is present so the system
    # (and the eval suite) runs fully offline.
    llm_offline_mode: bool = False

    # --- Data files ---
    policy_file: Path = DATA_DIR / "policy_terms.json"
    test_cases_file: Path = DATA_DIR / "test_cases.json"

    # --- Persistence ---
    database_url: str = f"sqlite:///{BACKEND_DIR / 'claims.db'}"

    # --- API ---
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Built frontend (frontend/dist). When this directory exists it is served at
    # "/", so the whole app runs as a single deployable service in production.
    static_dir: Path = REPO_ROOT / "frontend" / "dist"

    @property
    def llm_enabled(self) -> bool:
        """True when real Groq calls should be attempted."""
        return bool(self.groq_api_key) and not self.llm_offline_mode


@lru_cache
def get_settings() -> Settings:
    return Settings()
