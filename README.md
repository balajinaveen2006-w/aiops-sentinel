# AIOps Sentinel — Autonomous AI Agent for Root Cause Analysis and Incident Resolution

An enterprise-grade, research-oriented Python Full Stack AIOps web application featuring **Django**, **FastAPI**, **Bootstrap 5**, **Chart.js**, **PostgreSQL / SQLite**, **Scikit-learn**, **LangGraph (7 Specialized Agents)**, and **Google Gemini API** — built natively for Windows **without Docker, RAG, or Vector Databases**.

---

## Core Architecture
- **Web Control Plane (`web_portal/`, Django 5.x on `:8000`):** Authentication, PBKDF2 password hashing, RBAC (`ADMIN` / `MONITORING_USER`), CSRF, Application onboarding, Incident queue, Human-in-the-loop Resolution Approval & Safe Execution, Audit Trail, Notifications, and CSV/Excel/PDF exports.
- **AI & Telemetry Service (`ai_service/`, FastAPI on `:8001`):** High-throughput authenticated REST log ingestion (`X-App-API-Key`), rate limiting, Drain-style log parsing, hybrid Z-score + `IsolationForest` anomaly detection, custom **WTC-IPRCR** prioritization & root-cause ranking, and 7-agent LangGraph execution.
- **Core Intelligence Engine (`core_engine/`):**
  1. `log_parser.py` — Deterministic structural template extraction & severity/timestamp parsing.
  2. `anomaly_detector.py` — Sliding-window statistical Z-score/EWMA + Scikit-learn `IsolationForest`.
  3. `prioritization_rca.py` — Custom **WTC-IPRCR** mathematical scoring & candidate ranking.
  4. `safe_remediation.py` — Strict allowlist-only non-destructive action execution & post-check verification.
  5. `multi_agent_graph.py` — LangGraph `StateGraph` coordinating all 7 specialized AI agents + Gemini API.

---

## Quick Start on Windows (PowerShell)

```powershell
# 1. Create & activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
Copy-Item .env.example .env
# (Optional) Edit .env to add GEMINI_API_KEY or switch DB_ENGINE=postgresql

# 4. Run database migrations & seed clearly labeled sample testing data
python web_portal\manage.py migrate
python web_portal\manage.py seed_demo_data --password ChangeMe123!

# 5. Launch both Django (:8000) and FastAPI (:8001) with one command
.\run_app.ps1
```

Then open:
- **Web Dashboard:** http://127.0.0.1:8000/
- **FastAPI Docs:** http://127.0.0.1:8001/docs

---

## Running Automated Tests & Research Benchmark
```powershell
.\.venv\Scripts\pytest.exe -v
```
