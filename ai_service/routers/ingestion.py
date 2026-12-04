"""Public authenticated REST ingestion endpoints for monitored applications."""

from __future__ import annotations

from typing import Dict

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from ai_service.auth import enforce_rate_limit, verify_application_api_key
from ai_service.db import get_db
from ai_service.routers.analysis import persist_and_run_pipeline
from ai_service.schemas import AnalysisResponse, LogIngestRequest

router = APIRouter(prefix="/api/v1/logs", tags=["Log Ingestion"])


@router.post("/ingest", response_model=AnalysisResponse, dependencies=[Depends(enforce_rate_limit)])
def ingest_logs(
    payload: LogIngestRequest,
    app_info: Dict[str, object] = Depends(verify_application_api_key),
    db: Session = Depends(get_db),
):
    """Stream raw log lines from any external service using X-App-API-Key."""
    return persist_and_run_pipeline(
        db=db,
        application_id=int(app_info["id"]),
        application_name=str(app_info["name"]),
        raw_lines=payload.raw_lines,
        source_type=payload.source_type,
    )


@router.post("/upload", response_model=AnalysisResponse, dependencies=[Depends(enforce_rate_limit)])
async def upload_log_file(
    file: UploadFile = File(...),
    app_info: Dict[str, object] = Depends(verify_application_api_key),
    db: Session = Depends(get_db),
):
    """Upload a .log/.txt/.json file directly to the FastAPI telemetry service."""
    raw_bytes = await file.read()
    lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
    return persist_and_run_pipeline(
        db=db,
        application_id=int(app_info["id"]),
        application_name=str(app_info["name"]),
        raw_lines=lines,
        source_type="API_FILE_UPLOAD",
    )
