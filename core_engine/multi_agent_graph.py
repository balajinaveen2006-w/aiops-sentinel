"""LangGraph 7-Agent Autonomous AIOps Orchestration Workflow with Google Gemini API.

Agents:
1. Log Analysis Agent
2. Incident Detection Agent
3. Root Cause Analysis Agent
4. Incident Prioritization Agent
5. Resolution Recommendation Agent
6. Validation Agent
7. Reporting Agent
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, TypedDict

from langgraph.graph import END, StateGraph

from core_engine.anomaly_detector import detect_anomalies
from core_engine.config import settings
from core_engine.log_parser import ParsedLogEvent
from core_engine.prioritization_rca import compute_incident_priority, rank_root_causes
from core_engine.safe_remediation import is_action_allowed, recommend_action_for_cause


class SentinelAgentState(TypedDict, total=False):
    """Shared state passed across all 7 LangGraph agents."""

    application_name: str
    parsed_events: List[ParsedLogEvent]
    historical_resolution_rate: float
    total_monitored_services: int

    # Agent 1 outputs
    log_summary: Dict[str, Any]
    # Agent 2 outputs
    anomaly_report: Dict[str, Any]
    incident_detected: bool
    incident_title: str
    # Agent 3 outputs
    root_cause_candidates: List[Dict[str, Any]]
    rca_narrative: str
    # Agent 4 outputs
    priority_result: Dict[str, Any]
    # Agent 5 outputs
    recommendations: List[Dict[str, Any]]
    # Agent 6 outputs
    validation_passed: bool
    validation_notes: List[str]
    # Agent 7 outputs
    executive_report: str
    # Execution audit trace for AgentExecutions table
    agent_traces: List[Dict[str, Any]]
    used_gemini: bool


def _call_gemini_json(prompt: str) -> Dict[str, Any] | None:
    """Safely invoke Google Gemini API if GEMINI_API_KEY is configured; returns None on fallback."""
    if not settings.gemini_api_key:
        return None
    try:
        from google import genai  # type: ignore

        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
        )
        raw_text = (response.text or "").strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`")
            if raw_text.lower().startswith("json"):
                raw_text = raw_text[4:].strip()
        return json.loads(raw_text)
    except Exception:
        return None


def _record_trace(
    state: SentinelAgentState,
    agent_name: str,
    step_order: int,
    status: str,
    input_summary: str,
    output_summary: str,
    duration_ms: float,
) -> List[Dict[str, Any]]:
    traces = list(state.get("agent_traces", []))
    traces.append(
        {
            "agent_name": agent_name,
            "step_order": step_order,
            "status": status,
            "input_summary": input_summary,
            "output_summary": output_summary,
            "duration_ms": round(duration_ms, 2),
            "executed_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    return traces


def log_analysis_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 1: Aggregates parsed log levels, services, and top error templates."""
    t0 = time.perf_counter()
    events = state.get("parsed_events", [])
    level_counts: Dict[str, int] = {}
    template_counts: Dict[str, Dict[str, Any]] = {}
    services = set()

    for evt in events:
        level_counts[evt.level] = level_counts.get(evt.level, 0) + 1
        services.add(evt.service_name)
        if evt.level in {"WARNING", "ERROR", "CRITICAL"}:
            entry = template_counts.setdefault(
                evt.template_id,
                {"template_id": evt.template_id, "template": evt.template, "count": 0, "level": evt.level},
            )
            entry["count"] += 1

    top_templates = sorted(template_counts.values(), key=lambda x: -x["count"])[:5]
    summary = {
        "total_events": len(events),
        "level_counts": level_counts,
        "services_observed": sorted(services),
        "top_error_templates": top_templates,
    }
    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Log Analysis Agent",
        1,
        "COMPLETED",
        f"Analyzed {len(events)} parsed log events",
        f"Found {level_counts.get('ERROR', 0)} errors, {level_counts.get('CRITICAL', 0)} criticals across {len(services)} services",
        elapsed,
    )
    return {"log_summary": summary, "agent_traces": traces}


def incident_detection_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 2: Runs hybrid Z-Score + IsolationForest anomaly detection to decide if an incident occurred."""
    t0 = time.perf_counter()
    events = state.get("parsed_events", [])
    anomaly_report = detect_anomalies(events)
    anomalies = anomaly_report["anomalies"]

    lvl_counts = state.get("log_summary", {}).get("level_counts", {})
    err_total = lvl_counts.get("ERROR", 0) + lvl_counts.get("CRITICAL", 0)
    incident_detected = len(anomalies) > 0 or err_total >= 2

    if anomalies:
        top_a = max(anomalies, key=lambda a: a.anomaly_score)
        title = f"[{top_a.anomaly_type}] {state.get('application_name', 'App')} — {top_a.dominant_template[:75]}"
    elif incident_detected:
        title = f"[ERROR_SURGE] {state.get('application_name', 'App')} — Elevated failure rate ({err_total} errors)"
    else:
        title = f"Normal Telemetry — {state.get('application_name', 'App')}"

    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Incident Detection Agent",
        2,
        "COMPLETED",
        f"Evaluated {anomaly_report['summary']['total_windows']} time windows",
        f"Detected {len(anomalies)} anomalous windows; incident_detected={incident_detected}",
        elapsed,
    )
    return {
        "anomaly_report": anomaly_report,
        "incident_detected": incident_detected,
        "incident_title": title,
        "agent_traces": traces,
    }


def root_cause_analysis_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 3: Computes ranked root causes via WTC-IPRCR and enriches explanation via Gemini API."""
    t0 = time.perf_counter()
    events = state.get("parsed_events", [])
    candidates = rank_root_causes(events, top_k=5)

    cand_dicts = [
        {
            "rank": c.rank,
            "template_id": c.template_id,
            "template": c.template,
            "service_name": c.service_name,
            "confidence_score": c.confidence_score,
            "precedence_score": c.precedence_score,
            "severity_share": c.severity_share,
            "fan_out_score": c.fan_out_score,
            "historical_match": c.historical_match,
            "occurrence_count": c.occurrence_count,
            "first_seen": c.first_seen,
            "evidence_samples": c.evidence_samples,
            "probable_cause_category": c.probable_cause_category,
        }
        for c in candidates
    ]

    used_gemini = bool(state.get("used_gemini", False))
    narrative = ""
    if cand_dicts:
        top = cand_dicts[0]
        prompt = (
            "You are a Senior Site Reliability Engineer AI. Given the ranked root-cause telemetry below, "
            "return a strict JSON object with key 'narrative' (max 4 sentences explaining the primary root cause, "
            "temporal propagation, and supporting evidence). Do not suggest destructive OS commands.\n"
            f"Application: {state.get('application_name')}\n"
            f"Top Candidates: {json.dumps(cand_dicts[:3], default=str)}"
        )
        llm_json = _call_gemini_json(prompt)
        if llm_json and isinstance(llm_json.get("narrative"), str):
            narrative = llm_json["narrative"]
            used_gemini = True
        else:
            narrative = (
                f"Primary root cause ({top['confidence_score'] * 100:.1f}% confidence): "
                f"{top['probable_cause_category']} originating in service '{top['service_name']}' "
                f"at {top['first_seen']} ({top['occurrence_count']} matching events). "
                f"Temporal precedence ({top['precedence_score']:.2f}) and downstream fan-out ({top['fan_out_score']:.2f}) "
                f"indicate this template preceded subsequent cascading errors."
            )
    else:
        narrative = "No significant failure root cause patterns detected in the current log window."

    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Root Cause Analysis Agent",
        3,
        "COMPLETED",
        f"Ranked {len(cand_dicts)} candidate templates via WTC-IPRCR",
        narrative[:180],
        elapsed,
    )
    return {
        "root_cause_candidates": cand_dicts,
        "rca_narrative": narrative,
        "used_gemini": used_gemini,
        "agent_traces": traces,
    }


def incident_prioritization_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 4: Assigns mathematical priority score (0-100) and severity classification."""
    t0 = time.perf_counter()
    events = state.get("parsed_events", [])
    prio = compute_incident_priority(
        events=events,
        recurrence_count=max(1, len(state.get("anomaly_report", {}).get("anomalies", []))),
        total_monitored_services=max(1, state.get("total_monitored_services", 5)),
        historical_resolution_rate=state.get("historical_resolution_rate", 0.72),
    )
    prio_dict = {
        "priority_score": prio.priority_score,
        "severity_label": prio.severity_label,
        "factor_breakdown": prio.factor_breakdown,
    }
    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Incident Prioritization Agent",
        4,
        "COMPLETED",
        "Evaluated 6 WTC-IPRCR factors",
        f"Priority Score: {prio.priority_score}/100 | Severity: {prio.severity_label}",
        elapsed,
    )
    return {"priority_result": prio_dict, "agent_traces": traces}


def resolution_recommendation_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 5: Generates step-by-step safe remediation plans mapped to allowlisted actions."""
    t0 = time.perf_counter()
    candidates = state.get("root_cause_candidates", [])
    recommendations: List[Dict[str, Any]] = []

    seen_codes = set()
    for cand in candidates[:2]:
        spec = recommend_action_for_cause(cand["probable_cause_category"])
        if spec.action_code in seen_codes:
            continue
        seen_codes.add(spec.action_code)
        recommendations.append(
            {
                "action_code": spec.action_code,
                "title": spec.title,
                "risk_level": spec.risk_level,
                "description": spec.description,
                "steps": spec.steps,
                "requires_approval": True,
                "target_service": cand["service_name"],
                "linked_cause": cand["probable_cause_category"],
            }
        )

    if not recommendations:
        spec = recommend_action_for_cause("Fallback")
        recommendations.append(
            {
                "action_code": spec.action_code,
                "title": spec.title,
                "risk_level": spec.risk_level,
                "description": spec.description,
                "steps": spec.steps,
                "requires_approval": True,
                "target_service": state.get("application_name", "core-service"),
                "linked_cause": "General Anomaly",
            }
        )

    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Resolution Recommendation Agent",
        5,
        "COMPLETED",
        f"Mapped {len(candidates)} RCA candidates to safe remediation catalog",
        f"Generated {len(recommendations)} approval-gated recommendations",
        elapsed,
    )
    return {"recommendations": recommendations, "agent_traces": traces}


def validation_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 6: Independently verifies log evidence grounding and safe-action allowlist compliance."""
    t0 = time.perf_counter()
    recs = state.get("recommendations", [])
    cands = state.get("root_cause_candidates", [])
    notes: List[str] = []
    passed = True

    if state.get("incident_detected") and not cands:
        passed = False
        notes.append("Validation failed: Incident detected without supporting root-cause evidence.")

    for rec in recs:
        ok, msg = is_action_allowed(rec["action_code"], rec.get("description", ""))
        if not ok:
            passed = False
            notes.append(f"Unsafe recommendation blocked: {msg}")
        else:
            notes.append(f"Allowlist & safety check passed for {rec['action_code']}.")

    if cands and cands[0].get("evidence_samples"):
        notes.append(f"Grounded in {len(cands[0]['evidence_samples'])} raw log evidence lines.")

    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Validation Agent",
        6,
        "COMPLETED" if passed else "WARNING",
        f"Audited {len(recs)} recommendations and {len(cands)} RCA findings",
        f"Validation {'PASSED' if passed else 'FLAGGED'}: {'; '.join(notes[:2])}",
        elapsed,
    )
    return {"validation_passed": passed, "validation_notes": notes, "agent_traces": traces}


def reporting_agent(state: SentinelAgentState) -> SentinelAgentState:
    """Agent 7: Produces executive summary & alert report for dashboard and notifications."""
    t0 = time.perf_counter()
    prio = state.get("priority_result", {"priority_score": 0, "severity_label": "LOW"})
    cands = state.get("root_cause_candidates", [])
    recs = state.get("recommendations", [])

    if not state.get("incident_detected"):
        report = (
            f"System Health Report for {state.get('application_name')}: "
            f"Analyzed {state.get('log_summary', {}).get('total_events', 0)} log events. "
            "No abnormal incident threshold breached."
        )
    else:
        top_cause = cands[0]["probable_cause_category"] if cands else "Undetermined"
        top_conf = f"{cands[0]['confidence_score'] * 100:.1f}%" if cands else "N/A"
        top_action = recs[0]["title"] if recs else "Manual Investigation"
        report = (
            f"INCIDENT REPORT [{prio.get('severity_label')} | Priority {prio.get('priority_score')}/100]\n"
            f"Application: {state.get('application_name')}\n"
            f"Title: {state.get('incident_title')}\n"
            f"Top Root Cause: {top_cause} (Confidence: {top_conf})\n"
            f"RCA Summary: {state.get('rca_narrative')}\n"
            f"Recommended Safe Action (Pending Human Approval): {top_action}\n"
            f"Validation Status: {'VERIFIED SAFE' if state.get('validation_passed') else 'REQUIRES REVIEW'}"
        )

    elapsed = (time.perf_counter() - t0) * 1000
    traces = _record_trace(
        state,
        "Reporting Agent",
        7,
        "COMPLETED",
        "Compiled executive summary from all 6 upstream agents",
        report.splitlines()[0][:180],
        elapsed,
    )
    return {"executive_report": report, "agent_traces": traces}


def _route_after_detection(state: SentinelAgentState) -> str:
    """Conditional LangGraph edge: skip heavy RCA when telemetry is completely healthy."""
    return "root_cause_analysis" if state.get("incident_detected") else "reporting"


def build_sentinel_workflow():
    """Compile the 7-agent LangGraph StateGraph."""
    graph = StateGraph(SentinelAgentState)

    graph.add_node("log_analysis", log_analysis_agent)
    graph.add_node("incident_detection", incident_detection_agent)
    graph.add_node("root_cause_analysis", root_cause_analysis_agent)
    graph.add_node("incident_prioritization", incident_prioritization_agent)
    graph.add_node("resolution_recommendation", resolution_recommendation_agent)
    graph.add_node("validation", validation_agent)
    graph.add_node("reporting", reporting_agent)

    graph.set_entry_point("log_analysis")
    graph.add_edge("log_analysis", "incident_detection")
    graph.add_conditional_edges(
        "incident_detection",
        _route_after_detection,
        {
            "root_cause_analysis": "root_cause_analysis",
            "reporting": "reporting",
        },
    )
    graph.add_edge("root_cause_analysis", "incident_prioritization")
    graph.add_edge("incident_prioritization", "resolution_recommendation")
    graph.add_edge("resolution_recommendation", "validation")
    graph.add_edge("validation", "reporting")
    graph.add_edge("reporting", END)

    return graph.compile()


_COMPILED_WORKFLOW = build_sentinel_workflow()


def run_multi_agent_pipeline(
    application_name: str,
    parsed_events: List[ParsedLogEvent],
    total_monitored_services: int = 5,
    historical_resolution_rate: float = 0.72,
) -> SentinelAgentState:
    """Execute the complete 7-agent LangGraph pipeline over parsed log events."""
    initial_state: SentinelAgentState = {
        "application_name": application_name,
        "parsed_events": parsed_events,
        "total_monitored_services": total_monitored_services,
        "historical_resolution_rate": historical_resolution_rate,
        "agent_traces": [],
        "used_gemini": False,
    }
    return _COMPILED_WORKFLOW.invoke(initial_state)
