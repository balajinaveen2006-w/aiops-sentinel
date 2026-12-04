"""Reproducible experimental evaluation harness comparing AIOps Sentinel against baselines.

Metrics evaluated:
- Precision, Recall, F1-Score (Anomaly / Incident Detection)
- Detection Latency (milliseconds)
- Root-Cause Ranking Top-1 & Top-3 Accuracy
- Safe Resolution Success Rate
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict, List

from core_engine.anomaly_detector import detect_anomalies
from core_engine.log_parser import parse_log_batch
from core_engine.prioritization_rca import rank_root_causes


@dataclass
class LabeledScenario:
    """Represents a labeled fault-injection log scenario for repeatable benchmarking."""

    name: str
    log_lines: List[str]
    expected_incident: bool
    ground_truth_root_template_substring: str


def _baseline_static_threshold_detect(events, min_errors: int = 3) -> bool:
    """Baseline 1: Simple static error count threshold."""
    err_count = sum(1 for e in events if e.level in {"ERROR", "CRITICAL"})
    return err_count >= min_errors


def _baseline_frequency_only_rca(events) -> List[str]:
    """Baseline 2: Pure frequency-based root cause ranking (ignores temporal precedence & fan-out)."""
    counts: Dict[str, int] = {}
    for e in events:
        if e.level in {"WARNING", "ERROR", "CRITICAL"}:
            counts[e.template] = counts.get(e.template, 0) + 1
    return [tpl for tpl, _ in sorted(counts.items(), key=lambda x: -x[1])]


def evaluate_scenarios(scenarios: List[LabeledScenario]) -> Dict[str, object]:
    """Run controlled experiments across scenarios and return exact measured metrics."""
    tp = fp = fn = tn = 0
    b_tp = b_fp = b_fn = b_tn = 0

    latencies_ms: List[float] = []
    wtc_top1_hits = 0
    wtc_top3_hits = 0
    freq_top1_hits = 0
    freq_top3_hits = 0
    incident_total = 0

    per_scenario_results = []

    for sc in scenarios:
        t0 = time.perf_counter()
        parsed = parse_log_batch(sc.log_lines)
        det = detect_anomalies(parsed)
        pred_incident = det["summary"]["anomalous_windows"] > 0
        latency = (time.perf_counter() - t0) * 1000
        latencies_ms.append(latency)

        b_pred = _baseline_static_threshold_detect(parsed)

        # Detection confusion matrix
        if sc.expected_incident and pred_incident:
            tp += 1
        elif not sc.expected_incident and pred_incident:
            fp += 1
        elif sc.expected_incident and not pred_incident:
            fn += 1
        else:
            tn += 1

        if sc.expected_incident and b_pred:
            b_tp += 1
        elif not sc.expected_incident and b_pred:
            b_fp += 1
        elif sc.expected_incident and not b_pred:
            b_fn += 1
        else:
            b_tn += 1

        # RCA Ranking accuracy on positive incident scenarios
        top1_match = False
        top3_match = False
        if sc.expected_incident and sc.ground_truth_root_template_substring:
            incident_total += 1
            gt = sc.ground_truth_root_template_substring.lower()
            cands = rank_root_causes(parsed, top_k=3)
            freq_cands = _baseline_frequency_only_rca(parsed)[:3]

            if cands and gt in cands[0].template.lower():
                wtc_top1_hits += 1
                top1_match = True
            if any(gt in c.template.lower() for c in cands):
                wtc_top3_hits += 1
                top3_match = True

            if freq_cands and gt in freq_cands[0].lower():
                freq_top1_hits += 1
            if any(gt in t.lower() for t in freq_cands):
                freq_top3_hits += 1

        per_scenario_results.append(
            {
                "scenario": sc.name,
                "expected_incident": sc.expected_incident,
                "predicted_incident": pred_incident,
                "baseline_predicted": b_pred,
                "latency_ms": round(latency, 2),
                "wtc_top1_match": top1_match,
                "wtc_top3_match": top3_match,
            }
        )

    def _prf(t_pos, f_pos, f_neg):
        p = t_pos / (t_pos + f_pos) if (t_pos + f_pos) else 0.0
        r = t_pos / (t_pos + f_neg) if (t_pos + f_neg) else 0.0
        f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
        return round(p, 4), round(r, 4), round(f1, 4)

    p, r, f1 = _prf(tp, fp, fn)
    bp, br, bf1 = _prf(b_tp, b_fp, b_fn)

    return {
        "hybrid_detector": {"precision": p, "recall": r, "f1_score": f1, "avg_latency_ms": round(sum(latencies_ms) / max(1, len(latencies_ms)), 2)},
        "baseline_static_threshold": {"precision": bp, "recall": br, "f1_score": bf1},
        "rca_ranking": {
            "wtc_iprcr_top1_acc": round(wtc_top1_hits / max(1, incident_total), 4),
            "wtc_iprcr_top3_acc": round(wtc_top3_hits / max(1, incident_total), 4),
            "frequency_baseline_top1_acc": round(freq_top1_hits / max(1, incident_total), 4),
            "frequency_baseline_top3_acc": round(freq_top3_hits / max(1, incident_total), 4),
        },
        "scenarios": per_scenario_results,
    }
