# Phase 4 & 8: Normalized Database Schema, Constraints & PostgreSQL Integration Guide

## 4.1 Normalized 12-Table Relational Schema
Implemented canonically in [models.py](file:///c:/Users/admin/AIops%20Sentinel/web_portal/sentinel/models.py):

1. `users` (`PK: id`, `username` UNIQUE, `role` CHECK/INDEX, `password` PBKDF2 hash)
2. `applications` (`PK: id`, `name` UNIQUE, `api_key` UNIQUE, `FK: owner_id -> users.id`, `status` INDEX)
3. `application_logs` (`PK: id`, `FK: application_id -> applications.id`, composite indexes `(application_id, timestamp)` and `(application_id, level, timestamp)`)
4. `incidents` (`PK: id`, `incident_code` UNIQUE, `FK: application_id`, `FK: assigned_to_id`, composite indexes `(status, severity)` and `(application_id, detected_at)`)
5. `anomalies` (`PK: id`, `FK: application_id`, `FK: incident_id`, index `window_start`, `anomaly_type`)
6. `agent_executions` (`PK: id`, `FK: application_id`, `FK: incident_id`, index `run_id`)
7. `root_cause_results` (`PK: id`, `FK: incident_id`, ordered by `(incident_id, rank)`)
8. `resolution_recommendations` (`PK: id`, `FK: incident_id`, index `approval_status`)
9. `resolution_approvals` (`PK: id`, `1:1 FK: recommendation_id`, `FK: reviewed_by_id`)
10. `resolution_history` (`PK: id`, `FK: incident_id`, `FK: recommendation_id`, `FK: executed_by_id`)
11. `notifications` (`PK: id`, `FK: recipient_id`, `FK: incident_id`, index `is_read`)
12. `audit_logs` (`PK: id`, `FK: actor_id`, indexes `action`, `created_at`)

## 4.2 Switching from SQLite (Default Dev) to PostgreSQL 16 (Windows + pgAdmin)
1. Open **pgAdmin 4** on Windows and create a database named `aiops_sentinel`.
2. Open `.env` in the project root and set:
   ```ini
   DB_ENGINE=postgresql
   DB_NAME=aiops_sentinel
   DB_USER=postgres
   DB_PASSWORD=your_actual_pg_password
   DB_HOST=127.0.0.1
   DB_PORT=5432
   ```
3. Run Django migrations to create all 12 tables and indexes inside PostgreSQL:
   ```powershell
   .\.venv\Scripts\python.exe web_portal\manage.py migrate
   ```
4. FastAPI (`ai_service/db.py`) reads the exact same `.env` variables and automatically connects to PostgreSQL via `psycopg`.
