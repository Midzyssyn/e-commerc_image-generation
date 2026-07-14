"""Persistent storage for Listing Optimizer generation history (SQLite)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.core.settings import resolve_path

LISTING_SESSIONS_DB_PATH = resolve_path("data/db/listing_sessions.db")
LISTING_HISTORY_UI_LIMIT = 30
DEFAULT_LISTING_TITLE = "未命名 Listing"


def create_listing_session_id() -> str:
    return uuid.uuid4().hex[:12]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _require_operator_id(operator_id: str) -> str:
    value = str(operator_id or "").strip()
    if not value:
        raise ValueError("operator_id is required")
    return value


def _ensure_db() -> None:
    LISTING_SESSIONS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(LISTING_SESSIONS_DB_PATH) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS listing_sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                operator_id TEXT NOT NULL DEFAULT ''
            )
            """
        )
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(listing_sessions)").fetchall()
        }
        if "operator_id" not in columns:
            conn.execute(
                "ALTER TABLE listing_sessions ADD COLUMN operator_id TEXT NOT NULL DEFAULT ''"
            )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_listing_sessions_updated
            ON listing_sessions(updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_listing_sessions_operator_updated
            ON listing_sessions(operator_id, updated_at DESC)
            """
        )
        conn.commit()


@dataclass
class ListingSessionRecord:
    id: str
    title: str
    created_at: str
    updated_at: str
    operator_id: str = ""
    snapshot: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "operator_id": self.operator_id,
            **self.snapshot,
        }


def save_listing_session(
    snapshot: Dict[str, Any],
    *,
    operator_id: str,
) -> ListingSessionRecord:
    """Insert a new listing generation record."""
    owner = _require_operator_id(operator_id)
    _ensure_db()
    session_id = str(snapshot.get("id") or create_listing_session_id())
    now = _utc_now_iso()
    created_at = str(snapshot.get("created_at") or now)
    updated_at = str(snapshot.get("updated_at") or now)
    title = str(snapshot.get("title") or DEFAULT_LISTING_TITLE)

    snapshot = dict(snapshot)
    snapshot["id"] = session_id
    snapshot["created_at"] = created_at
    snapshot["updated_at"] = updated_at
    snapshot_json = json.dumps(snapshot, ensure_ascii=False)

    with sqlite3.connect(LISTING_SESSIONS_DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO listing_sessions
                (id, title, created_at, updated_at, snapshot_json, operator_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, title, created_at, updated_at, snapshot_json, owner),
        )
        conn.commit()

    return ListingSessionRecord(
        id=session_id,
        title=title,
        created_at=created_at,
        updated_at=updated_at,
        operator_id=owner,
        snapshot=snapshot,
    )


def get_listing_session(
    session_id: str,
    *,
    operator_id: str,
) -> Optional[ListingSessionRecord]:
    owner = _require_operator_id(operator_id)
    _ensure_db()
    with sqlite3.connect(LISTING_SESSIONS_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT id, title, created_at, updated_at, snapshot_json, operator_id
            FROM listing_sessions
            WHERE id = ? AND operator_id = ?
            """,
            (session_id, owner),
        ).fetchone()
    if row is None:
        return None
    snapshot = json.loads(row["snapshot_json"])
    return ListingSessionRecord(
        id=row["id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        operator_id=row["operator_id"],
        snapshot=snapshot,
    )


def list_listing_sessions(
    *,
    operator_id: str,
    limit: int = LISTING_HISTORY_UI_LIMIT,
) -> List[ListingSessionRecord]:
    owner = _require_operator_id(operator_id)
    _ensure_db()
    with sqlite3.connect(LISTING_SESSIONS_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, title, created_at, updated_at, snapshot_json, operator_id
            FROM listing_sessions
            WHERE operator_id = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (owner, limit),
        ).fetchall()
    records: List[ListingSessionRecord] = []
    for row in rows:
        snapshot = json.loads(row["snapshot_json"])
        records.append(
            ListingSessionRecord(
                id=row["id"],
                title=row["title"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                operator_id=row["operator_id"],
                snapshot=snapshot,
            )
        )
    return records


def delete_listing_session(session_id: str, *, operator_id: str) -> None:
    owner = _require_operator_id(operator_id)
    _ensure_db()
    with sqlite3.connect(LISTING_SESSIONS_DB_PATH) as conn:
        conn.execute(
            "DELETE FROM listing_sessions WHERE id = ? AND operator_id = ?",
            (session_id, owner),
        )
        conn.commit()


def clear_listing_sessions() -> None:
    _ensure_db()
    with sqlite3.connect(LISTING_SESSIONS_DB_PATH) as conn:
        conn.execute("DELETE FROM listing_sessions")
        conn.commit()
