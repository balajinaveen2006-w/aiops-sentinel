"""Environment configuration loader for AIOps Sentinel."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(ENV_PATH)


@dataclass(frozen=True)
class Settings:
    """Centralized configuration shared across Django and FastAPI."""

    base_dir: Path = BASE_DIR
    db_engine: str = os.getenv("DB_ENGINE", "sqlite").strip().lower()
    db_name: str = os.getenv("DB_NAME", "aiops_sentinel").strip()
    db_user: str = os.getenv("DB_USER", "postgres").strip()
    db_password: str = os.getenv("DB_PASSWORD", "").strip()
    db_host: str = os.getenv("DB_HOST", "127.0.0.1").strip()
    db_port: str = os.getenv("DB_PORT", "5432").strip()
    sqlite_path: Path = BASE_DIR / "web_portal" / "db.sqlite3"

    service_api_token: str = os.getenv("SERVICE_API_TOKEN", "dev-service-token-change-me").strip()
    fastapi_base_url: str = (
        os.getenv("FASTAPI_BASE_URL", "http://127.0.0.1:8001").strip().rstrip("/")
        if os.getenv("FASTAPI_BASE_URL", "http://127.0.0.1:8001").strip().startswith(("http://", "https://"))
        else f"http://{os.getenv('FASTAPI_BASE_URL', '').strip().rstrip('/')}"
    )

    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()

    anomaly_zscore_threshold: float = float(os.getenv("ANOMALY_ZSCORE_THRESHOLD", "2.2"))
    anomaly_contamination: float = float(os.getenv("ANOMALY_CONTAMINATION", "0.12"))

    def get_sqlalchemy_url(self) -> str:
        """Return SQLAlchemy connection URI matching Django's active database."""
        if self.db_engine == "postgresql":
            return (
                f"postgresql+psycopg://{self.db_user}:{self.db_password}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
        return f"sqlite:///{self.sqlite_path.as_posix()}"


settings = Settings()
