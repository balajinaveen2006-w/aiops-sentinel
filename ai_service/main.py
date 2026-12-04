"""Main FastAPI entry point for AIOps Sentinel AI & Telemetry Plane."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ai_service.db import check_db_health
from ai_service.routers import analysis, analytics, ingestion
from core_engine.config import settings

app = FastAPI(
    title="AIOps Sentinel — Telemetry & Multi-Agent AI Service",
    description="FastAPI REST engine for log ingestion, hybrid anomaly detection, WTC-IPRCR ranking, and 7-agent LangGraph orchestration.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingestion.router)
app.include_router(analysis.router)
app.include_router(analytics.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {
        "service": "aiops-sentinel-fastapi",
        "status": "ok",
        "database_connected": check_db_health(),
        "database_engine": settings.db_engine,
        "gemini_configured": bool(settings.gemini_api_key),
    }
