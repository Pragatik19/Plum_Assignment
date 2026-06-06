"""FastAPI application entry point.

    uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db.database import init_db
from .routes import claims, meta

logging.basicConfig(level=logging.INFO)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Plum Claims Processing System",
    version="0.1.0",
    description=(
        "Multi-agent health-insurance claims adjudication. Submit a claim and "
        "receive an explainable decision with a full, reconstructable trace."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {
        "status": "ok",
        "llm_enabled": settings.llm_enabled,
        "text_model": settings.groq_text_model,
        "vision_model": settings.groq_vision_model,
    }


app.include_router(claims.router)
app.include_router(meta.router)

# Serve the built frontend (single-service deployment). Mounted LAST so the
# /api/* routes above always take precedence. No-op in local dev if not built.
if settings.static_dir.exists():
    app.mount("/", StaticFiles(directory=str(settings.static_dir), html=True), name="frontend")
