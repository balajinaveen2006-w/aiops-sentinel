"""Hybrid log anomaly detection engine (Sliding-Window Z-Score/EWMA + Scikit-learn IsolationForest)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from core_engine.config import settings
from core_engine.log_parser import ParsedLogEvent


@dataclass
class DetectedAnomaly:
    """Represents a detected abnormal log window or pattern."""

    window_start: str
    window_end: str
    anomaly_type: str
    anomaly_score: float
    z_score: float
    iforest_score: float
    error_count: int
    warning_count: int
    critical_count: int
    total_events: int
    affected_services: List[str]
    dominant_template_id: str
    dominant_template: str
    summary: str


def build_window_features(events: List[ParsedLogEvent], window_seconds: int = 60) -> pd.DataFrame:
    """Aggregate parsed log events into fixed-interval tabular feature vectors."""
    if not events:
        return pd.DataFrame()

    rows = [
        {
            "timestamp": evt.timestamp,
            "level": evt.level,
            "severity_rank": evt.severity_rank,
            "service_name": evt.service_name,
            "template_id": evt.template_id,
            "template": evt.template,
            "is_warning": 1 if evt.level == "WARNING" else 0,
            "is_error": 1 if evt.level == "ERROR" else 0,
            "is_critical": 1 if evt.level == "CRITICAL" else 0,
        }
        for evt in events
    ]
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["bucket"] = df["timestamp"].dt.floor(f"{window_seconds}s")

    grouped = []
    for bucket, grp in df.groupby("bucket", sort=True):
        total = len(grp)
        err_cnt = int(grp["is_error"].sum())
        crit_cnt = int(grp["is_critical"].sum())
        warn_cnt = int(grp["is_warning"].sum())
        fail_cnt = err_cnt + crit_cnt
        error_ratio = fail_cnt / total if total else 0.0
        unique_templates = int(grp["template_id"].nunique())
        unique_services = sorted(grp["service_name"].unique().tolist())

        # Dominant failing template (prefer ERROR/CRITICAL if present)
        failing_grp = grp[grp["level"].isin(["ERROR", "CRITICAL", "WARNING"])]
        target_grp = failing_grp if not failing_grp.empty else grp
        top_tpl_id = str(target_grp["template_id"].mode().iloc[0])
        top_tpl_text = str(target_grp[target_grp["template_id"] == top_tpl_id]["template"].iloc[0])

        grouped.append(
            {
                "bucket": bucket,
                "total_events": total,
                "warning_count": warn_cnt,
                "error_count": err_cnt,
                "critical_count": crit_cnt,
                "failure_count": fail_cnt,
                "error_ratio": error_ratio,
                "avg_severity": float(grp["severity_rank"].mean()),
                "unique_templates": unique_templates,
                "service_spread": len(unique_services),
                "affected_services": unique_services,
                "dominant_template_id": top_tpl_id,
                "dominant_template": top_tpl_text,
            }
        )

    return pd.DataFrame(grouped)


def classify_anomaly_type(row: pd.Series, z_score: float) -> str:
    """Classify the anomaly pattern using statistical and structural indicators."""
    if row["critical_count"] >= 2 or (row["critical_count"] >= 1 and row["service_spread"] >= 2):
        return "CRITICAL_CASCADE"
    if z_score >= 3.0 and row["failure_count"] >= 3:
        return "ERROR_BURST_SPIKE"
    if row["service_spread"] >= 3 and row["failure_count"] >= 2:
        return "CROSS_SERVICE_DEGRADATION"
    if row["warning_count"] >= 4 and row["failure_count"] >= 1:
        return "LATENCY_OR_RESOURCE_SATURATION"
    return "STATISTICAL_LOG_DEVIATION"


def detect_anomalies(
    events: List[ParsedLogEvent],
    window_seconds: int = 60,
    z_threshold: float | None = None,
    contamination: float | None = None,
) -> Dict[str, Any]:
    """Run hybrid Z-score + IsolationForest anomaly detection over parsed events."""
    z_thresh = z_threshold if z_threshold is not None else settings.anomaly_zscore_threshold
    contam = contamination if contamination is not None else settings.anomaly_contamination

    feat_df = build_window_features(events, window_seconds=window_seconds)
    if feat_df.empty:
        return {"anomalies": [], "window_metrics": [], "summary": {"total_windows": 0, "anomalous_windows": 0}}

    # 1. Statistical Z-score & EWMA spike calculation on failure_count & avg_severity
    failures = feat_df["failure_count"].astype(float).to_numpy()
    mean_fail = float(np.mean(failures))
    std_fail = float(np.std(failures)) if len(failures) > 1 else 0.0
    ewma_series = feat_df["failure_count"].ewm(span=max(2, min(5, len(feat_df))), adjust=False).mean()

    if std_fail > 1e-6:
        z_scores = (failures - mean_fail) / std_fail
    else:
        # Handle small batches where baseline variance is near zero
        z_scores = np.where(failures >= 2.0, failures * 1.5, 0.0)

    # 2. Scikit-learn Isolation Forest over multi-dimensional telemetry features
    feature_cols = [
        "total_events",
        "warning_count",
        "failure_count",
        "error_ratio",
        "avg_severity",
        "unique_templates",
        "service_spread",
    ]
    X = feat_df[feature_cols].to_numpy(dtype=float)

    if len(feat_df) >= 4:
        clf = IsolationForest(
            n_estimators=100,
            contamination=min(0.49, max(0.05, contam)),
            random_state=42,
        )
        clf.fit(X)
        raw_if_scores = -clf.score_samples(X)  # Higher means more anomalous
        if_preds = clf.predict(X)  # -1 = anomaly, 1 = normal
        # Min-max scale to [0, 1]
        min_s, max_s = float(np.min(raw_if_scores)), float(np.max(raw_if_scores))
        norm_if = (raw_if_scores - min_s) / (max_s - min_s + 1e-9)
    else:
        norm_if = np.clip(feat_df["error_ratio"].to_numpy() * 0.8 + (feat_df["critical_count"].to_numpy() > 0) * 0.2, 0.0, 1.0)
        if_preds = np.where(feat_df["failure_count"].to_numpy() >= 2, -1, 1)

    anomalies: List[DetectedAnomaly] = []
    window_metrics: List[Dict[str, Any]] = []

    for idx, row in feat_df.iterrows():
        z_val = float(z_scores[idx])
        if_val = float(norm_if[idx])
        ewma_val = float(ewma_series.iloc[idx])

        # Hybrid anomaly score in [0, 1]
        z_norm = float(np.clip(max(0.0, z_val) / 4.0, 0.0, 1.0))
        severity_boost = 0.15 if row["critical_count"] > 0 else 0.0
        hybrid_score = float(np.clip(0.45 * z_norm + 0.40 * if_val + severity_boost + 0.15 * float(row["error_ratio"]), 0.0, 1.0))

        is_anomalous = (
            (z_val >= z_thresh and row["failure_count"] >= 2)
            or (if_preds[idx] == -1 and row["failure_count"] >= 2)
            or (row["critical_count"] >= 1 and hybrid_score >= 0.45)
        )

        bucket_start = row["bucket"]
        bucket_end = bucket_start + pd.Timedelta(seconds=window_seconds)

        window_metrics.append(
            {
                "window_start": bucket_start.isoformat(),
                "window_end": bucket_end.isoformat(),
                "total_events": int(row["total_events"]),
                "failure_count": int(row["failure_count"]),
                "ewma_failures": round(ewma_val, 3),
                "z_score": round(z_val, 3),
                "iforest_score": round(if_val, 3),
                "hybrid_score": round(hybrid_score, 4),
                "is_anomalous": bool(is_anomalous),
            }
        )

        if is_anomalous:
            a_type = classify_anomaly_type(row, z_val)
            anomalies.append(
                DetectedAnomaly(
                    window_start=bucket_start.isoformat(),
                    window_end=bucket_end.isoformat(),
                    anomaly_type=a_type,
                    anomaly_score=round(hybrid_score, 4),
                    z_score=round(z_val, 3),
                    iforest_score=round(if_val, 3),
                    error_count=int(row["error_count"]),
                    warning_count=int(row["warning_count"]),
                    critical_count=int(row["critical_count"]),
                    total_events=int(row["total_events"]),
                    affected_services=list(row["affected_services"]),
                    dominant_template_id=str(row["dominant_template_id"]),
                    dominant_template=str(row["dominant_template"]),
                    summary=(
                        f"{a_type}: {int(row['failure_count'])} failures "
                        f"({int(row['critical_count'])} critical, {int(row['error_count'])} error) "
                        f"across {', '.join(row['affected_services'])}; hybrid score={hybrid_score:.2f}"
                    ),
                )
            )

    return {
        "anomalies": anomalies,
        "window_metrics": window_metrics,
        "summary": {
            "total_windows": len(feat_df),
            "anomalous_windows": len(anomalies),
            "max_hybrid_score": round(max((m["hybrid_score"] for m in window_metrics), default=0.0), 4),
        },
    }
