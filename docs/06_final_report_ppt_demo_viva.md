# Final-Year Project Deliverables: Report Structure, PPT Outline, Demo Script & Viva Q&A

## 1. PowerPoint Presentation (14-Slide Structure)
1. Title Slide (AIOps Sentinel, Team Members, Guide, Department)
2. Problem Statement & Industry Motivation (Alert Fatigue, High MTTR)
3. Literature Review Summary (DeepLog, Drain, IsolationForest, RCACopilot, mABC)
4. Research Gap & Objectives
5. System Architecture (Django Control Plane + FastAPI AI Plane + PostgreSQL)
6. Database Design (12 Normalized Tables & ER Diagram)
7. Intelligent Log Parsing & Hybrid Anomaly Detection (Z-Score + IsolationForest)
8. Multi-Agent AI Architecture (LangGraph 7 Specialized Agents + Gemini API)
9. Research Novelty: WTC-IPRCR Mathematical Model
10. Human-in-the-Loop Safe Remediation & Security Controls
11. Live UI Walkthrough Screenshots (Dashboard, Log Explorer, RCA, Resolutions, Analytics)
12. Experimental Evaluation & Baseline Comparison
13. Conclusion & Future Enhancements
14. References & Q&A

## 2. Live Demonstration Script (5 Minutes)
1. **Login (`http://127.0.0.1:8000/login/`):** Sign in as `sentinel_admin` and show RBAC badge and Dashboard KPIs.
2. **Applications Page:** Show registered apps and upload `sample_data/ecommerce_checkout_outage.log`.
3. **Multi-Agent AI Page:** Inspect the 7 sequential LangGraph agent execution traces (`AgentExecutions`) and detected `Anomalies`.
4. **Root Cause Analysis Page:** Show how WTC-IPRCR ranked `db-proxy` Connection Pool Exhaustion as **Rank #1** ahead of downstream `api-gateway` HTTP 502 symptoms, with raw log evidence.
5. **Resolutions Page:** Click **Approve & Execute Safe Action** on `RECYCLE_DB_CONN_POOL`, show confirmation dialog, post-action verification checks, and incident transitioning to `RESOLVED` (updating application health back to healthy).
6. **Analytics & Reports:** Show Chart.js visualizations and download a live PDF or Excel report.

## 3. Viva Questions & Answers (Top 10)
1. **Q: Why did you use both Django and FastAPI?**  
   **A:** Django provides mature session authentication, RBAC, CSRF protection, ORM migrations, and admin UI rendering, while FastAPI delivers high-throughput async/Pydantic REST APIs for log ingestion and ML/LangGraph execution.
2. **Q: Why didn't you use RAG or a vector database?**  
   **A:** Operational logs require exact temporal ordering, deterministic template grouping, and numerical frequency/severity metrics. Semantic vector similarity can blur distinct error codes and introduce retrieval latency/hallucinations; structured SQL + Drain-style templates + WTC-IPRCR gives exact, explainable evidence.
3. **Q: How does WTC-IPRCR separate root causes from secondary symptoms?**  
   **A:** It weights **Temporal Precedence** ($\alpha=0.34$) and **Downstream Fan-Out** ($\gamma=0.24$) alongside severity and historical priors, so an earlier upstream failure (e.g., DB pool exhaustion) outranks higher-volume downstream HTTP 502 errors.
4. **Q: What are the 7 agents in your LangGraph workflow?**  
   **A:** Log Analysis, Incident Detection, Root Cause Analysis, Incident Prioritization, Resolution Recommendation, Validation, and Reporting Agents.
5. **Q: How do you ensure the AI never runs dangerous commands?**  
   **A:** A strict `SAFE_ACTION_CATALOG` allowlist, regex blocking of destructive command patterns (`rm -rf`, `DROP TABLE`, etc.), a dedicated Validation Agent, and mandatory human Administrator approval before execution.
6. **Q: What happens if the Gemini API key is missing or offline?**  
   **A:** The system gracefully falls back to deterministic template-driven SRE narratives while preserving full anomaly detection, WTC-IPRCR ranking, LangGraph execution, and safe remediation.
7. **Q: Why Isolation Forest plus Z-Score?**  
   **A:** Z-Score/EWMA catches sudden temporal spikes in failure volume, while Isolation Forest detects multi-dimensional deviations across error ratio, template diversity, and service spread in $\mathcal{O}(n)$ time.
8. **Q: How is API ingestion secured?**  
   **A:** External apps authenticate using unique per-app `X-App-API-Key` tokens, Django ↔ FastAPI internal calls use `X-Service-Token`, and FastAPI enforces sliding-window rate limiting.
9. **Q: How do you measure project performance?**  
   **A:** Precision, Recall, F1-Score, average detection latency (ms), Top-1/Top-3 RCA ranking accuracy, and resolution verification rate via `core_engine/evaluator.py`.
10. **Q: Can this run with PostgreSQL instead of SQLite?**  
    **A:** Yes—setting `DB_ENGINE=postgresql` in `.env` switches both Django ORM and FastAPI SQLAlchemy to PostgreSQL seamlessly.
