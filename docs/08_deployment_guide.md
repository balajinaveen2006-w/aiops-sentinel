# AIOps Sentinel — Deployment Guide (No Docker)

This guide covers both **Local Windows Server Deployment** and **Cloud / VPS Deployment (Render, Railway, or Linux/Windows VM)** without using Docker.

---

## Option 1: Deploy Locally on Windows (Instant Demo / Lab Server)

1. Open PowerShell in `c:\Users\admin\AIops Sentinel` and run:
   ```powershell
   .\run_app.ps1
   ```
2. Open in browser:
   - **Web App:** `http://127.0.0.1:8000/`
   - **FastAPI Docs:** `http://127.0.0.1:8001/docs`

### Hardening for Production Mode on Windows
1. Edit `.env`:
   - Set `DJANGO_DEBUG=False`
   - Generate a strong `DJANGO_SECRET_KEY` and `SERVICE_API_TOKEN`
   - Set `DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost,your-domain.com`
   - Set `DB_ENGINE=postgresql` with your PostgreSQL 16 credentials
   - Add your real `GEMINI_API_KEY`
2. Collect static files and migrate PostgreSQL:
   ```powershell
   .\.venv\Scripts\python.exe web_portal\manage.py collectstatic --noinput
   .\.venv\Scripts\python.exe web_portal\manage.py migrate
   ```
3. (Optional) Install `waitress` for multi-threaded Windows WSGI serving:
   ```powershell
   .\.venv\Scripts\pip.exe install waitress
   .\.venv\Scripts\waitress-serve.exe --host=0.0.0.0 --port=8000 --chdir=web_portal aiops_sentinel.wsgi:application
   ```

---

## Option 2: Cloud Deployment Without Docker (Render / Railway / VPS)

### A. Managed Python PaaS (Render / Railway)
1. Push this repository to **GitHub** (ensure `.env` and `db.sqlite3` remain excluded via `.gitignore`).
2. Provision a **PostgreSQL** database on Render/Railway and copy its connection details into environment variables:
   - `DB_ENGINE=postgresql`
   - `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
   - `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS=<your-app-domain>`
   - `SERVICE_API_TOKEN`, `GEMINI_API_KEY`
3. Create **two Python Web Services** from the same GitHub repo (no Docker):
   - **Service 1 (FastAPI AI Service):**
     - Build Command: `pip install -r requirements.txt`
     - Start Command: `uvicorn ai_service.main:app --host 0.0.0.0 --port $PORT`
   - **Service 2 (Django Web Portal):**
     - Build Command: `pip install -r requirements.txt && pip install gunicorn whitenoise && python web_portal/manage.py collectstatic --noinput && python web_portal/manage.py migrate`
     - Start Command: `cd web_portal && gunicorn aiops_sentinel.wsgi:application --bind 0.0.0.0:$PORT`
     - Set `FASTAPI_BASE_URL` to Service 1's internal/public URL.

### B. Linux / Windows VPS with Reverse Proxy (Nginx)
- Run FastAPI on `127.0.0.1:8001` (`uvicorn ai_service.main:app --workers 2`)
- Run Django on `127.0.0.1:8000` (`gunicorn` on Linux or `waitress-serve` on Windows)
- Terminate TLS/HTTPS in **Nginx** and proxy `/` to `127.0.0.1:8000` and `/api/v1/` to `127.0.0.1:8001`.
