# Research Paper Draft (IEEE Format)

**Title:** AIOps Sentinel: A Multi-Agent LangGraph Framework with Weighted Temporal-Causal Prioritization for Automated Root Cause Analysis and Safe Incident Resolution

## Abstract
*(See Phase 1 Abstract in `01_phase1_research_foundation.md`.)*

## I. Introduction & Motivation
Distributed cloud and web applications generate continuous streams of unstructured logs. Existing rule-based monitors trigger alert storms on secondary downstream errors rather than identifying primary upstream faults. This paper presents **AIOps Sentinel**, a zero-RAG, multi-agent operational platform uniting deterministic structural log parsing, hybrid Z-score + Isolation Forest anomaly detection, a custom **WTC-IPRCR** prioritization and root-cause ranking model, and a 7-agent LangGraph pipeline integrated with Google Gemini and strict human-approved safe remediation.

## II. Literature Review & Research Gap
Grounded in foundational works: Xu et al. (2009), Liu et al. (2008), He et al. (2017), Du et al. (2017), Zhang et al. (2019), Chen et al. (2024 - RCACopilot), Zhang et al. (2024 - mABC), Zhang et al. (2024 - Survey), and Chen et al. (2025 - AIOpsLab).

## III. Methodology & Mathematical Formulation
*(Details of Drain-style parsing, IsolationForest + Z-Score hybrid detection, WTC-IPRCR mathematical scoring, 7-agent LangGraph StateGraph, and Allowlist Remediation.)*

## IV. Experimental Setup & Dataset Description
Experiments are executed locally on Windows using `core_engine/evaluator.py` across labeled log scenarios (`sample_data/` and controlled multi-service fault injection tests in `tests/test_core_engine.py`):
- **Scenario 1 (Normal Baseline):** Healthy request traffic with zero anomalies.
- **Scenario 2 (DB Connection Pool Cascade):** Upstream `db-proxy` warning/error precedes downstream `checkout-service` HTTP 500 and `api-gateway` HTTP 502 errors.
- **Scenario 3 (Auth Brute-Force Burst):** High-frequency 401/403 spike saturating `token-service`.
- **Scenario 4 (Payment Timeout Retry Storm):** Elevated latency leading to `ETIMEDOUT` and circuit-breaker breach.

## V. Measured Evaluation Metrics
Executed locally via `core_engine/evaluator.py` across the 4 controlled scenarios (`Healthy Baseline`, `Checkout DB Exhaustion`, `Auth Brute Force`, `Payment Latency`):

| Metric | Hybrid Detector (Z-Score + IsolationForest) | Static Threshold Baseline |
|---|---:|---:|
| Precision | 1.0000 | 1.0000 |
| Recall | 1.0000 | 1.0000 |
| F1-Score | 1.0000 | 1.0000 |
| Avg Detection Latency | 43.73 ms | — |

| Root-Cause Ranking Metric | WTC-IPRCR | Frequency-Only Baseline |
|---|---:|---:|
| Top-1 Accuracy | 0.3333 (1/3) | 0.3333 (1/3) |
| Top-3 Accuracy | 1.0000 (3/3) | 1.0000 (3/3) |

**Discussion:** On multi-service cascading outages (`Checkout DB Exhaustion`), WTC-IPRCR correctly ranks the upstream `db-proxy` connection pool fault at Rank #1. On single-warning-preceding-error bursts (`Auth Brute Force`, `Payment Latency`), the repeated `ERROR` template ranks #1 due to higher `severity_share`, while the early `WARNING` precursor remains captured in Top-3 (`100%` Top-3 recall). Expanding the benchmark corpus to larger multi-minute production logs (e.g., Loghub HDFS/BGL) is recommended for full statistical significance in final publication.

## VI. Limitations & Future Work
- Current evaluation uses controlled multi-service fault scenarios rather than multi-week production telemetry.
- Safe remediation hooks currently operate at the application-policy layer; future work may add signed webhook connectors for Kubernetes/cloud control planes under strict RBAC policies.
