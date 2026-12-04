"""FastAPI analysis & persistence router running Parser -> Anomaly Detector -> LangGraph 7-Agent Pipeline."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ai_service.auth import enforce_rate_limit, verify_service_token
from ai_service.db import get_db
from ai_service.schemas import AnalysisResponse, InternalAnalyzeRequest
from core_engine.log_parser import parse_log_batch
from core_engine.multi_agent_graph import run_multi_agent_pipeline

router = APIRouter(prefix="/api/v1/analyze", tags=["Multi-Agent Analysis"])


def persist_and_run_pipeline(
    db: Session,
    application_id: int,
    application_name: str,
    raw_lines: List[str],
    source_type: str = "API",
) -> AnalysisResponse:
    """Shared persistence & 7-agent execution helper used by both external ingestion and Django calls."""
    parsed = parse_log_batch(raw_lines, default_service=application_name)
    now_utc = datetime.now(timezone.utc)
    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

    if not parsed:
        return AnalysisResponse(ingested_count=0, incident_detected=False, run_id=run_id, used_gemini=False)

    for evt in parsed:
        db.execute(
            text(
                """
                INSERT INTO application_logs
                (application_id, timestamp, level, service_name, template_id, template, message, raw_line, error_code, source_type, ingested_at)
                VALUES (:app_id, :ts, :lvl, :svc, :tpl_id, :tpl, :msg, :raw, :code, :src, :ing_at)
                """
            ),
            {
                "app_id": application_id,
                "ts": evt.timestamp,
                "lvl": evt.level,
                "svc": evt.service_name,
                "tpl_id": evt.template_id,
                "tpl": evt.template,
                "msg": evt.message,
                "raw": evt.raw_line,
                "code": evt.error_code,
                "src": source_type,
                "ing_at": now_utc,
            },
        )

    app_count = db.execute(text("SELECT COUNT(*) FROM applications")).scalar() or 1
    total_inc = db.execute(text("SELECT COUNT(*) FROM incidents WHERE application_id = :id"), {"id": application_id}).scalar() or 0
    resolved_inc = db.execute(
        text("SELECT COUNT(*) FROM incidents WHERE application_id = :id AND status IN ('RESOLVED', 'CLOSED')"),
        {"id": application_id},
    ).scalar() or 0
    hist_rate = (resolved_inc / total_inc) if total_inc > 0 else 0.72

    state = run_multi_agent_pipeline(
        application_name=application_name,
        parsed_events=parsed,
        total_monitored_services=int(app_count),
        historical_resolution_rate=float(hist_rate),
    )

    incident_id = None
    incident_code = None

    if state.get("incident_detected"):
        prio = state.get("priority_result", {})
        sev = str(prio.get("severity_label", "MEDIUM"))
        prio_score = float(prio.get("priority_score", 50.0))
        incident_code = f"INC-{now_utc.strftime('%Y%m%d')}-{uuid.uuid4().hex[:5].upper()}"

        result = db.execute(
            text(
                """
                INSERT INTO incidents
                (incident_code, application_id, title, description, severity, status, priority_score, priority_factors_json, affected_services, detected_at, created_at, updated_at)
                VALUES (:code, :app_id, :title, :desc, :sev, 'AWAITING_APPROVAL', :prio, :factors, :svcs, :det_at, :now, :now)
                RETURNING id
                """
            ),
            {
                "code": incident_code,
                "app_id": application_id,
                "title": state.get("incident_title", f"Anomaly detected on {application_name}")[:250],
                "desc": state.get("executive_report", ""),
                "sev": sev,
                "prio": prio_score,
                "factors": json.dumps(prio.get("factor_breakdown", {})),
                "svcs": json.dumps(state.get("log_summary", {}).get("services_observed", [])),
                "det_at": parsed[-1].timestamp,
                "now": now_utc,
            },
        )
        incident_id = int(result.scalar())

        new_status = "CRITICAL" if sev == "CRITICAL" else "DEGRADED"
        new_health = max(15.0, round(100.0 - prio_score * 0.75, 1))
        db.execute(
            text(
                "UPDATE applications SET status = :st, health_score = :hs, last_log_at = :ll, updated_at = :now WHERE id = :id"
            ),
            {"st": new_status, "hs": new_health, "ll": parsed[-1].timestamp, "now": now_utc, "id": application_id},
        )

        for anom in state.get("anomaly_report", {}).get("anomalies", []):
            db.execute(
                text(
                    """
                    INSERT INTO anomalies
                    (application_id, incident_id, window_start, window_end, anomaly_type, anomaly_score, z_score, iforest_score, error_count, warning_count, critical_count, dominant_template_id, dominant_template, summary, created_at)
                    VALUES (:app_id, :inc_id, :ws, :we, :atype, :ascore, :z, :ifs, :err, :warn, :crit, :tpl_id, :tpl, :sum, :now)
                    """
                ),
                {
                    "app_id": application_id,
                    "inc_id": incident_id,
                    "ws": anom.window_start,
                    "we": anom.window_end,
                    "atype": anom.anomaly_type,
                    "ascore": anom.anomaly_score,
                    "z": anom.z_score,
                    "ifs": anom.iforest_score,
                    "err": anom.error_count,
                    "warn": anom.warning_count,
                    "crit": anom.critical_count,
                    "tpl_id": anom.dominant_template_id,
                    "tpl": anom.dominant_template,
                    "sum": anom.summary,
                    "now": now_utc,
                },
            )

        for cand in state.get("root_cause_candidates", []):
            db.execute(
                text(
                    """
                    INSERT INTO root_cause_results
                    (incident_id, rank, template_id, template, service_name, probable_cause_category, confidence_score, precedence_score, severity_share, fan_out_score, historical_match, occurrence_count, explanation, evidence_samples, created_at)
                    VALUES (:inc_id, :rank, :tpl_id, :tpl, :svc, :cat, :conf, :prec, :sev, :fan, :hist, :occ, :exp, :ev, :now)
                    """
                ),
                {
                    "inc_id": incident_id,
                    "rank": cand["rank"],
                    "tpl_id": cand["template_id"],
                    "tpl": cand["template"],
                    "svc": cand["service_name"],
                    "cat": cand["probable_cause_category"],
                    "conf": cand["confidence_score"],
                    "prec": cand["precedence_score"],
                    "sev": cand["severity_share"],
                    "fan": cand["fan_out_score"],
                    "hist": cand["historical_match"],
                    "occ": cand["occurrence_count"],
                    "exp": state.get("rca_narrative", ""),
                    "ev": json.dumps(cand["evidence_samples"]),
                    "now": now_utc,
                },
            )

        val_notes = state.get("validation_notes", [])
        for rec in state.get("recommendations", []):
            db.execute(
                text(
                    """
                    INSERT INTO resolution_recommendations
                    (incident_id, action_code, title, risk_level, target_service, description, steps_json, validation_notes, approval_status, created_at)
                    VALUES (:inc_id, :code, :title, :risk, :svc, :desc, :steps, :vnotes, 'PENDING', :now)
                    """
                ),
                {
                    "inc_id": incident_id,
                    "code": rec["action_code"],
                    "title": rec["title"],
                    "risk": rec["risk_level"],
                    "svc": rec["target_service"],
                    "desc": rec["description"],
                    "steps": json.dumps(rec["steps"]),
                    "vnotes": json.dumps(val_notes),
                    "now": now_utc,
                },
            )
    else:
        db.execute(
            text("UPDATE applications SET status = 'HEALTHY', health_score = 98.0, last_log_at = :ll, updated_at = :now WHERE id = :id"),
            {"ll": parsed[-1].timestamp, "now": now_utc, "id": application_id},
        )

    for trace in state.get("agent_traces", []):
        db.execute(
            text(
                """
                INSERT INTO agent_executions
                (application_id, incident_id, run_id, agent_name, step_order, status, used_gemini, input_summary, output_summary, duration_ms, executed_at)
                VALUES (:app_id, :inc_id, :rid, :aname, :ord, :st, :gem, :ins, :outs, :dur, :ex_at)
                """
            ),
            {
                "app_id": application_id,
                "inc_id": incident_id,
                "rid": run_id,
                "aname": trace["agent_name"],
                "ord": trace["step_order"],
                "st": trace["status"],
                "gem": bool(state.get("used_gemini", False)),
                "ins": trace["input_summary"],
                "outs": trace["output_summary"],
                "dur": trace["duration_ms"],
                "ex_at": now_utc,
            },
        )

    db.commit()
    return AnalysisResponse(
        ingested_count=len(parsed),
        incident_detected=bool(state.get("incident_detected")),
        incident_id=incident_id,
        incident_code=incident_code,
        run_id=run_id,
        used_gemini=bool(state.get("used_gemini", False)),
        priority_result=state.get("priority_result", {}),
        summary=state.get("log_summary", {}),
    )


@router.post("/ingest-and-run", response_model=AnalysisResponse, dependencies=[Depends(enforce_rate_limit), Depends(verify_service_token)])
def internal_ingest_and_run(payload: InternalAnalyzeRequest, db: Session = Depends(get_db)):
    """Internal service endpoint called by Django Control Plane."""
    return persist_and_run_pipeline(
        db=db,
        application_id=payload.application_id,
        application_name=payload.application_name,
        raw_lines=payload.raw_lines,
        source_type=payload.source_type,
    )
