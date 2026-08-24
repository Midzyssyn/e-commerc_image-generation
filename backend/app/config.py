"""Backend configuration from environment."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path, override=False)
    except ImportError:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


@lru_cache
def get_database_url() -> str:
    """MySQL via DATABASE_URL when set; otherwise local SQLite for dev fallback."""
    _load_dotenv()
    url = (os.getenv("DATABASE_URL") or "").strip()
    if url:
        return url
    data_dir = REPO_ROOT / "data" / "backend"
    data_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{data_dir / 'jobs.db'}"


@lru_cache
def get_cors_origins() -> list[str]:
    raw = (os.getenv("CORS_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173").strip()
    return [o.strip() for o in raw.split(",") if o.strip()]


@lru_cache
def get_api_prefix() -> str:
    return (os.getenv("API_PREFIX") or "/api/v1").rstrip("/") or "/api/v1"
