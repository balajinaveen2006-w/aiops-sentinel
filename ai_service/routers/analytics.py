"""FastAPI analytics & live evaluation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ai_service.auth import enforce_rate_limit
from ai_service.db import get_db

router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])


@router.get("/summary", dependencies=[Depends(enforce_rate_limit)])
def get_analytics_summary(db: Session = Depends(get_db)):
    total_logs = db.execute(text("SELECT COUNT(*) FROM application_logs")).scalar() or 0
    total_incidents = db.execute(text("SELECT COUNT(*) FROM incidents")).scalar() or 0
    open_incidents = db.execute(text("SELECT COUNT(*) FROM incidents WHERE status NOT IN ('RESOLVED', 'CLOSED')")).scalar() or 0
    total_anomalies = db.execute(text("SELECT COUNT(*) FROM anomalies")).scalar() or 0
    total_agent_runs = db.execute(text("SELECT COUNT(DISTINCT run_id) FROM agent_executions")).scalar() or 0

    return {
        "total_logs": int(total_logs),
        "total_incidents": int(total_incidents),
        "open_incidents": int(open_incidents),
        "total_anomalies": int(total_anomalies),
        "total_agent_runs": int(total_agent_runs),
    }
