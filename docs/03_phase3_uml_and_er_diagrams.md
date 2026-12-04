# Phase 3: System Architecture, UML & ER Diagrams

## 3.1 System Architecture & Multi-Agent Flow

```mermaid
flowchart LR
    Apps["Monitored Apps / Log Upload"] -->|"X-App-API-Key / UI"| FastAPI["FastAPI Service (:8001)"]
    FastAPI --> Parser["Drain-Style Log Parser"]
    Parser --> Anomaly["Z-Score + IsolationForest Detector"]
    Anomaly --> LG["LangGraph 7-Agent Workflow + Gemini"]
    LG --> DB[("PostgreSQL / SQLite")]
    Django["Django Control Plane (:8000)"] <--> DB
    User["Admin / Monitoring User"] <-->|"Bootstrap 5 + Chart.js"| Django
    Django -->|"Safe Allowlist Approval"| SafeExec["Safe Remediation & Verification"]
```

## 3.2 Use-Case Diagram

```mermaid
flowchart TB
    Admin["Administrator"]
    Analyst["Monitoring User"]
    ExternalApp["Monitored Application"]

    ExternalApp --> UC1["Stream Logs via REST API"]
    Analyst --> UC2["View Dashboards & Log Explorer"]
    Analyst --> UC3["View Incidents, RCA & Analytics"]
    Analyst --> UC4["Export CSV / Excel / PDF Reports"]
    Admin --> UC5["Register Apps & Rotate API Keys"]
    Admin --> UC6["Upload Logs & Trigger 7-Agent AI"]
    Admin --> UC7["Approve & Execute Safe Remediation"]
```

## 3.3 Sequence Diagram (Log Ingestion to Safe Resolution)

```mermaid
sequenceDiagram
    participant U as Admin / App
    participant D as Django (:8000)
    participant F as FastAPI (:8001)
    participant G as LangGraph 7 Agents + Gemini
    participant DB as PostgreSQL / SQLite

    U->>F: POST /api/v1/logs/ingest (X-App-API-Key)
    F->>G: Parse logs -> Anomaly Detect -> Run 7 Agents
    G->>DB: Save Logs, Incident, Anomalies, RCA, Recommendations, AgentExecutions
    U->>D: Open Root Cause & Resolutions Page
    D->>DB: Query Ranked RCA & Pending Recommendations
    U->>D: Click Approve & Execute Safe Action
    D->>D: Verify Allowlist & Admin RBAC
    D->>DB: Save ResolutionApproval, ResolutionHistory, AuditLog, Mark Incident RESOLVED
```

## 3.4 Entity-Relationship (ER) Diagram (12 Normalized Tables)

```mermaid
erDiagram
    USERS ||--o{ APPLICATIONS : owns
    USERS ||--o{ INCIDENTS : assigned_to
    USERS ||--o{ RESOLUTION_APPROVALS : reviews
    USERS ||--o{ RESOLUTION_HISTORY : executes
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUDIT_LOGS : performs
    APPLICATIONS ||--o{ APPLICATION_LOGS : emits
    APPLICATIONS ||--o{ INCIDENTS : experiences
    APPLICATIONS ||--o{ ANOMALIES : triggers
    APPLICATIONS ||--o{ AGENT_EXECUTIONS : runs
    INCIDENTS ||--o{ ANOMALIES : groups
    INCIDENTS ||--o{ AGENT_EXECUTIONS : traces
    INCIDENTS ||--o{ ROOT_CAUSE_RESULTS : ranks
    INCIDENTS ||--o{ RESOLUTION_RECOMMENDATIONS : proposes
    INCIDENTS ||--o{ RESOLUTION_HISTORY : records
    RESOLUTION_RECOMMENDATIONS ||--o| RESOLUTION_APPROVALS : requires
    RESOLUTION_RECOMMENDATIONS ||--o{ RESOLUTION_HISTORY : produces
```
