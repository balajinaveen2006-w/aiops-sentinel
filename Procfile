web: cd web_portal && gunicorn aiops_sentinel.wsgi:application --bind 0.0.0.0:$PORT
ai_service: uvicorn ai_service.main:app --host 0.0.0.0 --port 8001
