# Installation Guide, Postman Testing & Test Cases

## 1. Windows Installation Guide (No Docker)
1. Ensure **Python 3.10+** is installed.
2. Open PowerShell in `c:\Users\admin\AIops Sentinel`:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   python web_portal\manage.py migrate
   python web_portal\manage.py seed_demo_data --password YourStrongPassword123!
   .\run_app.ps1
   ```
3. Open `http://127.0.0.1:8000/` and log in with `sentinel_admin` and your chosen password.

## 2. Postman REST API Testing
- **Health Check:** `GET http://127.0.0.1:8001/health`
- **Stream Logs:** `POST http://127.0.0.1:8001/api/v1/logs/ingest`
  - Header: `X-App-API-Key: <copy from Applications page>`
  - Body (`application/json`):
    ```json
    {
      "raw_lines": [
        "2026-12-03T10:00:01Z ERROR [db-proxy] SQLSTATE[08006] Connection pool exhausted",
        "2026-12-03T10:00:05Z CRITICAL [api-gateway] HTTP 502 Bad Gateway cascade"
      ],
      "source_type": "API"
    }
    ```

## 3. Formal Test Case Matrix
| TC-ID | Module | Test Scenario | Expected Outcome |
|---|---|---|---|
| TC-01 | Authentication | Login with valid/invalid credentials | Valid redirects to dashboard; invalid shows error & logs failure |
| TC-02 | RBAC | Monitoring User tries to approve resolution or register app | Blocked with privilege warning; Admin allowed |
| TC-03 | Log Parser | Parse text & JSON logs with IPs, UUIDs, timestamps | Extracts UTC timestamp, level, service, deterministic template |
| TC-04 | Anomaly Detector | Inject burst of errors after healthy baseline | Detects `CRITICAL_CASCADE` / `ERROR_BURST_SPIKE` with score > 0.45 |
| TC-05 | WTC-IPRCR | Upstream DB error followed by downstream HTTP 502 | Upstream DB error ranked Rank #1 over higher-volume symptom |
| TC-06 | LangGraph | Run 7-agent workflow | All 7 agents execute in order and persist `AgentExecutions` |
| TC-07 | Safe Remediation | Attempt disallowed action `DROP_DATABASE` | Blocked by `is_action_allowed()` allowlist check |
| TC-08 | Approval Flow | Admin clicks Approve & Execute on safe action | Creates `ResolutionApproval` + `ResolutionHistory`, marks Incident `RESOLVED` |
| TC-09 | Reports | Export CSV, Excel, and PDF reports | Valid downloadable `.csv`, `.xlsx`, and `.pdf` responses (HTTP 200) |
