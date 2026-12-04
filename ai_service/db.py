"""SQLAlchemy database bridge connecting FastAPI to the canonical PostgreSQL/SQLite schema."""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from core_engine.config import settings

connect_args = {"check_same_thread": False} if settings.db_engine != "postgresql" else {}

engine = create_engine(
    settings.get_sqlalchemy_url(),
    connect_args=connect_args,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_health() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
