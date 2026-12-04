"""Pydantic schemas for FastAPI REST endpoints."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LogIngestRequest(BaseModel):
    raw_lines: List[str] = Field(..., min_length=1, max_length=5000)
    source_type: str = Field(default="API", max_length=24)
    auto_analyze: bool = True


class InternalAnalyzeRequest(BaseModel):
    application_id: int
    application_name: str
    source_type: str = "FILE_UPLOAD"
    raw_lines: List[str] = Field(..., min_length=1, max_length=10000)


class AnalysisResponse(BaseModel):
    ingested_count: int
    incident_detected: bool
    incident_id: Optional[int] = None
    incident_code: Optional[str] = None
    run_id: str
    used_gemini: bool
    priority_result: Dict[str, Any] = Field(default_factory=dict)
    summary: Dict[str, Any] = Field(default_factory=dict)
