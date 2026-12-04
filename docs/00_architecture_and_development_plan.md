# AIOps Sentinel — System Architecture & Master Development Plan

**Project Title:** AIOps Sentinel – Autonomous AI Agent for Root Cause Analysis and Incident Resolution  
**Constraints:** Windows-compatible Python Full Stack | **No Docker** | **No RAG / No Vector Databases**

---

## 1. High-Level Modular Architecture

AIOps Sentinel follows a decoupled, dual-backend **modular layered architecture** tailored for reliability, security, and academic research reproducibility without containerization:

1. **Presentation Layer (Enterprise Web UI)**
   - **Tech:** HTML5, CSS3, Vanilla JavaScript (ES6+), Bootstrap 5, Chart.js.
   - **Responsibilities:** Role-based UI views (Login, Admin Dashboard, Application Monitoring, Log Explorer, Incident Management, AI Multi-Agent Analysis, Root Cause Analysis, Resolution Recommendations, Analytics Dashboard, Reports, Profile & Settings), AJAX/Fetch calls, interactive charts, search/filter/pagination, confirmation modals, loading states, and toast notifications.

2. **Web Control Plane & Auth Layer (Django 5.x)**
   - **Responsibilities:** Session-based authentication, PBKDF2/Argon2 password hashing, Role-Based Access Control (`ADMIN`, `MONITORING_USER`), CSRF protection, application registration & API key management, manual resolution approval workflow, notification center, audit logging, CSV/Excel/PDF report export, and Django ORM schema migrations (`makemigrations` / `migrate`).
   - **Port:** `127.0.0.1:8000`

3. **AI & Telemetry Processing Plane (FastAPI + Uvicorn)**
   - **Responsibilities:** High-throughput log ingestion REST API (`POST /api/v1/logs/ingest`, batch log file upload), automated log parsing engine, statistical & Scikit-learn anomaly detection engine, custom Incident Prioritization & Root-Cause Ranking engine, LangGraph 7-agent orchestration workflow, Google Gemini API integration, and analytics aggregation endpoints.
   - **Port:** `127.0.0.1:8001`
   - **Security:** Per-application `X-App-API-Key` authentication for log ingestion and shared `X-Service-Token` / JWT verification for Django ↔ FastAPI service-to-service communication, plus rate limiting and strict Pydantic schema validation.

4. **Core Engines (Pure Python / No RAG / No Vector DB)**
   - **Log Processing Engine:** Drain-inspired structural template extraction & regex-based parser extracting timestamps, severity levels, service names, error codes, and normalized message signatures using deterministic clustering (Levenshtein/token similarity, no vector embeddings).
   - **Anomaly Detection Engine:** Custom sliding-window statistical Z-score / EWMA spike detector combined with Scikit-learn `IsolationForest` on tabular window features (error rate, warning rate, log burst velocity, unique template entropy, inter-arrival variance).
   - **Prioritization & RCA Ranking Engine:** Custom mathematical multi-factor scoring algorithm (`WTC-IPRCR`) fusing error frequency, severity, recurrence, affected service count, temporal causality lag, and historical resolution success rates.
   - **Multi-Agent Orchestration Engine (LangGraph):** Stateful `StateGraph` coordinating 7 specialized agents with conditional routing, validation loops, and structured JSON outputs via Google Gemini API (with deterministic fallback mode if API quota/offline testing is needed).
   - **Analytics Engine:** Pandas/NumPy aggregation pipelines computing MTTR, MTTD, incident trends, root cause distribution, and service health scores.

5. **Relational Persistence Layer (PostgreSQL 16 / SQLite Dev Fallback)**
   - **Responsibilities:** Single normalized relational schema (12 core tables) owned by Django migrations and accessed cleanly by both Django ORM and FastAPI (SQLAlchemy Core/ORM) with proper foreign keys, check constraints, and composite indexes.

---

## 2. Component Communication Flow

```text
[Monitored Apps / Log Upload]
       │  (HTTPS/HTTP + X-App-API-Key)
       ▼
[FastAPI Ingestion Endpoint] ──► [Log Processing Engine] ──► [PostgreSQL / SQLite]
                                          │
                                          ▼
                             [Anomaly Detection Engine]
                             (Z-Score + IsolationForest)
                                          │ (If Anomaly Score >= Threshold)
                                          ▼
                       [LangGraph 7-Agent Orchestration Graph]
                       1. Log Analysis Agent
                       2. Incident Detection Agent
                       3. Root Cause Analysis Agent (uses WTC-IPRCR + Gemini)
                       4. Incident Prioritization Agent (uses WTC-IPRCR)
                       5. Resolution Recommendation Agent (Allowlisted Safe Actions)
                       6. Validation Agent (Safety & Evidence Check)
                       7. Reporting Agent (Executive Summary & Alerts)
                                          │
                                          ▼
                             [PostgreSQL / SQLite DB]
                                          ▲
                                          │
[User Browser (Bootstrap + Chart.js)] ◄───┴───► [Django Control Plane]
                                                - Auth, RBAC, CSRF, AuditLogs
                                                - Manual Resolution Approval
                                                - Safe Action Execution & Verification
                                                - CSV / Excel / PDF Exports
```

---

## 3. Master 18-Phase Development Plan

| Phase | Title | Key Deliverables & Exit Criteria |
|---|---|---|
| **Phase 1** | Research Foundation & Literature Review | Research background, abstract, problem statement, objectives, scope, verified literature review, testing checklist. |
| **Phase 2** | Problem Analysis & Proposed Methodology | Existing system limitations, proposed architecture advantages, explicit research gap, mathematical formulation of custom ranking/prioritization model. |
| **Phase 3** | System Architecture & UML Modeling | Detailed component interaction, Use-Case, Activity, Sequence, and ER diagrams (Mermaid + documentation). |
| **Phase 4** | Database Schema & Project Structure | Normalized 12-table PostgreSQL/SQLite schema, indexes, constraints, full repository folder layout, `.env.example`, `requirements.txt`. |
| **Phase 5** | Enterprise Frontend Skeleton & UI/UX | Responsive Bootstrap 5 base layout, sidebar, modern login UI, dashboard cards, Chart.js containers, all 11 UI page templates. |
| **Phase 6** | Django Backend & Authentication | Custom User model, RBAC (`ADMIN`, `MONITORING_USER`), registration/login/logout, CSRF, profile settings, audit logging middleware. |
| **Phase 7** | FastAPI Microservice & REST Integration | FastAPI app structure, Pydantic schemas, service-auth middleware, rate limiting, health checks, Django ↔ FastAPI bridge client. |
| **Phase 8** | PostgreSQL Database Integration | Local Windows PostgreSQL setup guide, `psycopg`, SQLAlchemy models synchronized with Django models, migration & connectivity verification. |
| **Phase 9** | Log Collection & Intelligent Parsing | App registration with API keys, log file upload & streaming ingestion API, Drain-style template parser, timestamp/level extraction, Log Explorer UI. |
| **Phase 10** | Anomaly Detection & Custom Algorithms | Sliding-window feature extractor, EWMA/Z-score spike detector, Scikit-learn `IsolationForest`, anomaly classification & scoring persisted to DB. |
| **Phase 11** | Gemini API & LangGraph Multi-Agent System | Secure Gemini API client, LangGraph `TypedDict` state & conditional `StateGraph`, all 7 specialized agents with execution tracing (`AgentExecutions`). |
| **Phase 12** | Root Cause Analysis & Incident Prioritization | Full implementation of `WTC-IPRCR` mathematical ranking & prioritization engine, supporting log evidence linking, RCA UI page. |
| **Phase 13** | Resolution Recommendations & Safe Approval Workflow | Step-by-step remediation generator, allowlisted safe actions registry, manual approval gates (`ResolutionApprovals`), execution & post-check verification. |
| **Phase 14** | Analytics, Notifications & Report Generation | Chart.js analytics endpoints (trends, MTTR, root cause distribution), real-time alert notifications, CSV/Excel (`openpyxl`/`pandas`) & PDF (`reportlab`) exports. |
| **Phase 15** | End-to-End Frontend-Backend Integration | Full wiring of all 11 UI pages to live Django & FastAPI endpoints, pagination, search/filters, loading spinners, error handling, confirmation dialogs. |
| **Phase 16** | Testing, Debugging & Optimization | Unit tests (`pytest` / Django `TestCase`), API integration tests, security & RBAC validation tests, query/index optimization. |
| **Phase 17** | Experimental Evaluation & Research Results | Benchmark datasets (HDFS/BGL-style + synthetic fault injection), baseline comparisons, Precision, Recall, F1, Detection Latency, RCA Top-k Accuracy, MTTR. |
| **Phase 18** | Final Documentation, PPT, Demo & Publication | Complete project report, IEEE-style research paper draft, PPT outline/slides guide, README, installation guide, demo script, viva Q&A. |
