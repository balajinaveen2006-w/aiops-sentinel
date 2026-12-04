"""API Key, Service Token, and Sliding-Window Rate Limiting for FastAPI."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from ai_service.db import get_db
from core_engine.config import settings

_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)
RATE_LIMIT_MAX_REQUESTS = 120
RATE_LIMIT_WINDOW_SEC = 60.0


def enforce_rate_limit(request: Request) -> None:
    """Simple sliding-window rate limiter per client IP."""
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    bucket = _RATE_BUCKETS[client_ip]
    while bucket and (now - bucket[0]) > RATE_LIMIT_WINDOW_SEC:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again shortly.",
        )
    bucket.append(now)


def verify_service_token(x_service_token: str = Header(default="")) -> str:
    """Authenticate internal Django <-> FastAPI requests."""
    if not x_service_token or not secrets.compare_digest(x_service_token, settings.service_api_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Service-Token.",
        )
    return x_service_token


def verify_application_api_key(
    x_app_api_key: str = Header(default=""),
    db: Session = Depends(get_db),
) -> Dict[str, object]:
    """Authenticate external monitored applications via X-App-API-Key."""
    if not x_app_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-App-API-Key header.")
    row = db.execute(
        text("SELECT id, name, environment, status FROM applications WHERE api_key = :api_key"),
        {"api_key": x_app_api_key},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid application API key.")
    return dict(row)
