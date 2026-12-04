"""Custom Research Contribution:
Weighted Temporal-Causal Incident Prioritization and Root-Cause Ranking (WTC-IPRCR).

Formulation:
1) Incident Priority Score P(I) in [0, 100]:
   P(I) = 100 * (w_f*F_norm + w_s*S_norm + w_r*R_norm + w_n*N_norm + w_t*T_decay + w_h*(1 - H_success))
   where:
     - F_norm: normalized error/failure frequency using log scaling log(1+f)/log(1+f_max)
     - S_norm: max/mean weighted severity factor in [0, 1]
     - R_norm: recurrence ratio across historical/recent windows in [0, 1]
     - N_norm: normalized count of distinct impacted services (blast radius)
     - T_decay: exponential recency/temporal burst density exp(-lambda * age_minutes)
     - H_success: historical resolution success rate for similar template/service (higher past failure -> higher priority)

2) Root-Cause Candidate Ranking Score C(e_k | I) in [0, 1]:
   C(e_k | I) = alpha * Precedence(e_k) + beta * SeverityShare(e_k) + gamma * FanOutImpact(e_k) + delta * HistMatch(e_k)
   where:
     - Precedence(e_k): temporal earliness within the fault propagation window (earlier upstream faults score higher)
     - SeverityShare(e_k): severity-weighted occurrence concentration of template e_k
     - FanOutImpact(e_k): fraction of downstream services/errors following e_k within lag window Delta_t
     - HistMatch(e_k): empirical prior success rate from historical root-cause resolutions
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional

from core_engine.log_parser import ParsedLogEvent

# Default normalized weights (sum = 1.0)
PRIORITY_WEIGHTS = {
    "frequency": 0.22,
    "severity": 0.25,
    "recurrence": 0.14,
    "blast_radius": 0.18,
    "temporal": 0.12,
    "historical_risk": 0.09,
}

RCA_WEIGHTS = {
    "precedence": 0.34,
    "severity_share": 0.26,
    "fan_out": 0.24,
    "historical_match": 0.16,
}

SEVERITY_SCORE_MAP = {
    "DEBUG": 0.05,
    "INFO": 0.10,
    "WARNING": 0.40,
    "ERROR": 0.78,
    "CRITICAL": 1.00,
}


@dataclass
class PrioritizationResult:
    """Structured output of the WTC-IPRCR incident prioritization computation."""

    priority_score: float
    severity_label: str
    factor_breakdown: Dict[str, float]


@dataclass
class RootCauseCandidate:
    """Ranked candidate root cause extracted from correlated log templates."""

    rank: int
    template_id: str
    template: str
    service_name: str
    confidence_score: float
    precedence_score: float
    severity_share: float
    fan_out_score: float
    historical_match: float
    occurrence_count: int
    first_seen: str
    evidence_samples: List[str]
    probable_cause_category: str


def _infer_cause_category(template_text: str) -> str:
    """Map structural template keywords to standard operational fault taxonomy."""
    lower = template_text.lower()
    if any(k in lower for k in ["pool", "connection refused", "econnrefused", "deadlock", "database", "sql", "postgres", "sqlite"]):
        return "Database / Connection Pool Exhaustion"
    if any(k in lower for k in ["timeout", "etimedout", "timed out", "deadline", "gateway", "504", "502"]):
        return "Network / Upstream Timeout Cascade"
    if any(k in lower for k in ["oom", "out of memory", "memory", "heap", "gc overhead", "allocation"]):
        return "Memory / Resource Exhaustion"
    if any(k in lower for k in ["unauthorized", "401", "403", "token", "auth", "brute", "invalid credentials", "jwt"]):
        return "Authentication / Security Policy Failure"
    if any(k in lower for k in ["disk", "space", "permission denied", "ioerror", "file not found"]):
        return "Storage / Filesystem I/O Fault"
    if any(k in lower for k in ["null", "keyerror", "typeerror", "exception", "500", "traceback"]):
        return "Application Logic / Unhandled Exception"
    return "Service Degradation / Configuration Drift"


def compute_incident_priority(
    events: List[ParsedLogEvent],
    recurrence_count: int = 1,
    total_monitored_services: int = 5,
    historical_resolution_rate: float = 0.70,
    age_minutes: float = 0.0,
) -> PrioritizationResult:
    """Compute WTC-IPRCR priority score in [0, 100] and mapped severity label."""
    failing = [e for e in events if e.level in {"WARNING", "ERROR", "CRITICAL"}]
    if not failing:
        return PrioritizationResult(
            priority_score=10.0,
            severity_label="LOW",
            factor_breakdown={k: 0.0 for k in PRIORITY_WEIGHTS},
        )

    # 1. Frequency factor (logarithmically damped saturation at ~50 failing events)
    f_norm = min(1.0, math.log1p(len(failing)) / math.log1p(50.0))

    # 2. Severity factor (70% peak severity + 30% mean severity)
    sev_values = [SEVERITY_SCORE_MAP.get(e.level, 0.2) for e in failing]
    s_norm = min(1.0, 0.70 * max(sev_values) + 0.30 * (sum(sev_values) / len(sev_values)))

    # 3. Recurrence factor (1..5+ repeated episodes)
    r_norm = min(1.0, max(0, recurrence_count - 1) / 4.0) if recurrence_count > 1 else 0.15

    # 4. Blast radius (distinct affected services)
    affected_services = {e.service_name for e in failing}
    n_norm = min(1.0, len(affected_services) / max(1, total_monitored_services))

    # 5. Temporal recency & burst compactness (exponential decay, lambda=0.03/min)
    t_decay = math.exp(-0.03 * max(0.0, age_minutes))

    # 6. Historical resolution risk (lower past success -> higher urgency)
    h_risk = min(1.0, max(0.0, 1.0 - historical_resolution_rate))

    weighted_sum = (
        PRIORITY_WEIGHTS["frequency"] * f_norm
        + PRIORITY_WEIGHTS["severity"] * s_norm
        + PRIORITY_WEIGHTS["recurrence"] * r_norm
        + PRIORITY_WEIGHTS["blast_radius"] * n_norm
        + PRIORITY_WEIGHTS["temporal"] * t_decay
        + PRIORITY_WEIGHTS["historical_risk"] * h_risk
    )
    score = round(min(100.0, max(0.0, weighted_sum * 100.0)), 2)

    if score >= 75.0 or any(e.level == "CRITICAL" for e in failing) and len(affected_services) >= 2:
        label = "CRITICAL"
    elif score >= 55.0:
        label = "HIGH"
    elif score >= 32.0:
        label = "MEDIUM"
    else:
        label = "LOW"

    return PrioritizationResult(
        priority_score=score,
        severity_label=label,
        factor_breakdown={
            "frequency": round(f_norm, 4),
            "severity": round(s_norm, 4),
            "recurrence": round(r_norm, 4),
            "blast_radius": round(n_norm, 4),
            "temporal": round(t_decay, 4),
            "historical_risk": round(h_risk, 4),
        },
    )


def rank_root_causes(
    events: List[ParsedLogEvent],
    historical_template_priors: Optional[Dict[str, float]] = None,
    top_k: int = 5,
) -> List[RootCauseCandidate]:
    """Rank candidate root-cause event templates using Temporal Precedence + Fan-Out + Severity."""
    failing = sorted([e for e in events if e.level in {"WARNING", "ERROR", "CRITICAL"}], key=lambda x: x.timestamp)
    if not failing:
        return []

    priors = historical_template_priors or {}
    t_min = failing[0].timestamp.timestamp()
    t_max = failing[-1].timestamp.timestamp()
    span = max(1.0, t_max - t_min)

    # Group failing events by (template_id, service_name)
    groups: Dict[tuple[str, str], List[ParsedLogEvent]] = {}
    for evt in failing:
        groups.setdefault((evt.template_id, evt.service_name), []).append(evt)

    total_sev_weight = sum(SEVERITY_SCORE_MAP.get(e.level, 0.4) for e in failing) or 1.0
    all_services = {e.service_name for e in failing}

    candidates: List[RootCauseCandidate] = []
    for (tpl_id, svc), grp in groups.items():
        first_evt = grp[0]
        first_ts = first_evt.timestamp.timestamp()

        # Temporal precedence: events occurring closer to t_min score near 1.0
        precedence = 1.0 - ((first_ts - t_min) / span) if span > 1.0 else 1.0
        # Slight boost for ERROR/CRITICAL over early minor WARNING
        if first_evt.level == "WARNING" and any(e.level in {"ERROR", "CRITICAL"} for e in failing):
            precedence *= 0.85

        # Severity share
        grp_sev = sum(SEVERITY_SCORE_MAP.get(e.level, 0.4) for e in grp)
        severity_share = min(1.0, grp_sev / total_sev_weight)

        # Downstream fan-out: how many distinct OTHER services failed AFTER first_evt within 120s
        downstream_services = {
            e.service_name
            for e in failing
            if e.service_name != svc and 0.0 <= (e.timestamp.timestamp() - first_ts) <= 120.0
        }
        other_svc_total = max(1, len(all_services - {svc}))
        fan_out = min(1.0, len(downstream_services) / other_svc_total) if len(all_services) > 1 else 0.35

        # Historical outcome prior (default neutral 0.50 if unseen)
        hist_match = float(priors.get(tpl_id, 0.50))

        confidence = (
            RCA_WEIGHTS["precedence"] * precedence
            + RCA_WEIGHTS["severity_share"] * severity_share
            + RCA_WEIGHTS["fan_out"] * fan_out
            + RCA_WEIGHTS["historical_match"] * hist_match
        )
        # Boost confidence when cause keywords explicitly appear
        category = _infer_cause_category(first_evt.template)
        if category != "Service Degradation / Configuration Drift":
            confidence = min(0.99, confidence + 0.08)

        candidates.append(
            RootCauseCandidate(
                rank=0,
                template_id=tpl_id,
                template=first_evt.template,
                service_name=svc,
                confidence_score=round(min(0.99, max(0.05, confidence)), 4),
                precedence_score=round(precedence, 4),
                severity_share=round(severity_share, 4),
                fan_out_score=round(fan_out, 4),
                historical_match=round(hist_match, 4),
                occurrence_count=len(grp),
                first_seen=first_evt.timestamp.isoformat(),
                evidence_samples=[e.raw_line for e in grp[:3]],
                probable_cause_category=category,
            )
        )

    candidates.sort(key=lambda c: (-c.confidence_score, c.first_seen))
    for i, cand in enumerate(candidates[:top_k], start=1):
        cand.rank = i
    return candidates[:top_k]
