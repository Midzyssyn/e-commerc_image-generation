"""Persistent storage for product image planner sessions (SQLite + filesystem refs)."""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.core.settings import resolve_path

PLANNER_SESSIONS_DB_PATH = resolve_path("data/db/planner_sessions.db")
PLANNER_SESSIONS_ROOT = resolve_path("data/planner_sessions")
PLANNER_HISTORY_UI_LIMIT = 30


def create_planner_session_id() -> str:
    return uuid.uuid4().hex[:12]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def planner_session_dir(session_id: str) -> Path:
    return PLANNER_SESSIONS_ROOT / session_id


def _require_operator_id(operator_id: str) -> str:
    value = str(operator_id or "").strip()
    if not value:
        raise ValueError("operator_id is required")
    return value


def _ensure_db() -> None:
    PLANNER_SESSIONS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS planner_sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                mode TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                operator_id TEXT NOT NULL DEFAULT ''
            )
            """
        )
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(planner_sessions)").fetchall()
        }
        if "operator_id" not in columns:
            conn.execute(
                "ALTER TABLE planner_sessions ADD COLUMN operator_id TEXT NOT NULL DEFAULT ''"
            )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_planner_sessions_updated
            ON planner_sessions(updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_planner_sessions_operator_updated
            ON planner_sessions(operator_id, updated_at DESC)
            """
        )
        conn.commit()


@dataclass
class PlannerSessionRecord:
    id: str
    title: str
    mode: str
    created_at: str
    updated_at: str
    operator_id: str = ""
    snapshot: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "mode": self.mode,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "operator_id": self.operator_id,
            **self.snapshot,
        }


def _copy_reference_images(
    session_id: str,
    detail_paths: List[str],
    composition_paths: List[str],
) -> Dict[str, List[str]]:
    refs_dir = planner_session_dir(session_id) / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    session_root = planner_session_dir(session_id).resolve()

    def _copy_group(prefix: str, paths: List[str]) -> List[str]:
        stored: List[str] = []
        for index, raw in enumerate(paths):
            path = str(raw or "").strip()
            if not path:
                continue
            src = Path(path)
            if not src.is_file():
                continue
            try:
                if src.resolve().is_relative_to(session_root):
                    rel = src.resolve().relative_to(session_root).as_posix()
                    stored.append(rel)
                    continue
            except ValueError:
                pass
            suffix = src.suffix or ".jpg"
            dest_name = f"{prefix}_{index}{suffix}"
            dest = refs_dir / dest_name
            shutil.copy2(src, dest)
            stored.append(f"refs/{dest_name}")
        return stored

    return {
        "detail": _copy_group("detail", detail_paths),
        "composition": _copy_group("composition", composition_paths),
    }


def resolve_reference_image_paths(
    session_id: str,
    reference_images: Dict[str, List[str]],
) -> Dict[str, List[str]]:
    base = planner_session_dir(session_id)
    resolved: Dict[str, List[str]] = {"detail": [], "composition": []}
    for group in ("detail", "composition"):
        for rel in reference_images.get(group) or []:
            rel_path = str(rel or "").strip()
            if not rel_path:
                continue
            absolute = (base / rel_path).resolve()
            if absolute.is_file():
                resolved[group].append(str(absolute))
    return resolved


def _copy_generated_images(
    session_id: str,
    generated: Dict[str, Dict[int, Dict[str, Any]]],
) -> Dict[str, Dict[int, Dict[str, Any]]]:
    if not generated:
        return {}

    gen_dir = planner_session_dir(session_id) / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)
    session_root = planner_session_dir(session_id).resolve()
    updated: Dict[str, Dict[int, Dict[str, Any]]] = {}

    for image_type, slots in generated.items():
        if not isinstance(slots, dict):
            continue
        updated[image_type] = {}
        for variant_index, item in slots.items():
            if not isinstance(item, dict):
                continue
            variant = int(variant_index)
            new_item = dict(item)
            new_item["variant_index"] = variant
            file_path = str(item.get("file_path") or "").strip()
            if not file_path:
                updated[image_type][variant] = new_item
                continue

            src = Path(file_path)
            if not src.is_file():
                updated[image_type][variant] = new_item
                continue

            try:
                if src.resolve().is_relative_to(session_root):
                    rel = src.resolve().relative_to(session_root).as_posix()
                    new_item["file_path"] = rel
                    updated[image_type][variant] = new_item
                    continue
            except ValueError:
                pass

            suffix = src.suffix or ".png"
            safe_type = str(image_type).replace("/", "_")
            dest_name = f"{safe_type}_{variant}{suffix}"
            dest = gen_dir / dest_name
            shutil.copy2(src, dest)
            new_item["file_path"] = f"generated/{dest_name}"
            updated[image_type][variant] = new_item

    return updated


def resolve_generated_image_paths(
    session_id: str,
    generated: Dict[str, Dict[int, Dict[str, Any]]],
) -> Dict[str, Dict[int, Dict[str, Any]]]:
    if not generated:
        return {}

    base = planner_session_dir(session_id)
    resolved: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for image_type, slots in generated.items():
        if not isinstance(slots, dict):
            continue
        resolved[image_type] = {}
        for variant_index, item in slots.items():
            if not isinstance(item, dict):
                continue
            variant = int(variant_index)
            new_item = dict(item)
            new_item["variant_index"] = variant
            file_path = str(item.get("file_path") or "").strip()
            if not file_path:
                resolved[image_type][variant] = new_item
                continue

            path = Path(file_path)
            if path.is_file():
                new_item["file_path"] = str(path.resolve())
            else:
                absolute = (base / file_path).resolve()
                if absolute.is_file():
                    new_item["file_path"] = str(absolute)
            resolved[image_type][variant] = new_item

    return resolved


def _persist_generated_images(session_id: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    from src.observability.dashboard.pages.image_gen.planner_session_snapshot import (
        normalize_product_image_generated,
    )

    snapshot = dict(snapshot)
    mode_state = dict(snapshot.get("mode_state") or {})
    generated = normalize_product_image_generated(mode_state.get("product_image_generated"))
    mode_state["product_image_generated"] = _copy_generated_images(session_id, generated)
    snapshot["mode_state"] = mode_state
    return snapshot


def save_planner_session(
    snapshot: Dict[str, Any],
    *,
    operator_id: str,
) -> PlannerSessionRecord:
    """Insert a new planner session; always creates a new row."""
    owner = _require_operator_id(operator_id)
    _ensure_db()
    session_id = str(snapshot.get("id") or create_planner_session_id())
    now = _utc_now_iso()
    created_at = str(snapshot.get("created_at") or now)
    updated_at = str(snapshot.get("updated_at") or now)
    title = str(snapshot.get("title") or "未命名策划")
    mode = str(snapshot.get("mode") or "main_image")

    request = (snapshot.get("mode_state") or {}).get("product_image_request") or {}
    detail_paths = [str(p) for p in (request.get("product_detail_images") or []) if str(p).strip()]
    composition_paths = [
        str(p) for p in (request.get("product_composition_images") or []) if str(p).strip()
    ]
    snapshot = dict(snapshot)
    snapshot["id"] = session_id
    snapshot["created_at"] = created_at
    snapshot["updated_at"] = updated_at
    snapshot["reference_images"] = _copy_reference_images(
        session_id,
        detail_paths,
        composition_paths,
    )
    snapshot = _persist_generated_images(session_id, snapshot)

    planner_session_dir(session_id).mkdir(parents=True, exist_ok=True)
    snapshot_json = json.dumps(snapshot, ensure_ascii=False)

    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO planner_sessions
                (id, title, mode, created_at, updated_at, snapshot_json, operator_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, title, mode, created_at, updated_at, snapshot_json, owner),
        )
        conn.commit()

    return PlannerSessionRecord(
        id=session_id,
        title=title,
        mode=mode,
        created_at=created_at,
        updated_at=updated_at,
        operator_id=owner,
        snapshot=snapshot,
    )


def update_planner_session(
    session_id: str,
    snapshot: Dict[str, Any],
    *,
    operator_id: str,
) -> PlannerSessionRecord:
    """Update an existing planner session snapshot."""
    owner = _require_operator_id(operator_id)
    _ensure_db()
    existing = get_planner_session(session_id, operator_id=owner)
    if existing is None:
        raise KeyError(f"Planner session not found: {session_id}")

    now = _utc_now_iso()
    title = str(snapshot.get("title") or existing.title)
    mode = str(snapshot.get("mode") or existing.mode)
    created_at = str(snapshot.get("created_at") or existing.created_at)

    request = (snapshot.get("mode_state") or {}).get("product_image_request") or {}
    detail_paths = [str(p) for p in (request.get("product_detail_images") or []) if str(p).strip()]
    composition_paths = [
        str(p) for p in (request.get("product_composition_images") or []) if str(p).strip()
    ]
    snapshot = dict(snapshot)
    snapshot["id"] = session_id
    snapshot["created_at"] = created_at
    snapshot["updated_at"] = now
    snapshot["reference_images"] = _copy_reference_images(
        session_id,
        detail_paths,
        composition_paths,
    )
    snapshot = _persist_generated_images(session_id, snapshot)

    snapshot_json = json.dumps(snapshot, ensure_ascii=False)
    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.execute(
            """
            UPDATE planner_sessions
            SET title = ?, mode = ?, updated_at = ?, snapshot_json = ?
            WHERE id = ? AND operator_id = ?
            """,
            (title, mode, now, snapshot_json, session_id, owner),
        )
        conn.commit()

    return PlannerSessionRecord(
        id=session_id,
        title=title,
        mode=mode,
        created_at=created_at,
        updated_at=now,
        operator_id=owner,
        snapshot=snapshot,
    )


def get_planner_session(
    session_id: str,
    *,
    operator_id: str,
) -> Optional[PlannerSessionRecord]:
    owner = _require_operator_id(operator_id)
    _ensure_db()
    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT id, title, mode, created_at, updated_at, snapshot_json, operator_id
            FROM planner_sessions
            WHERE id = ? AND operator_id = ?
            """,
            (session_id, owner),
        ).fetchone()
    if row is None:
        return None
    snapshot = json.loads(row["snapshot_json"])
    return PlannerSessionRecord(
        id=row["id"],
        title=row["title"],
        mode=row["mode"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        operator_id=row["operator_id"],
        snapshot=snapshot,
    )


def list_planner_sessions(
    *,
    operator_id: str,
    limit: int = PLANNER_HISTORY_UI_LIMIT,
) -> List[PlannerSessionRecord]:
    owner = _require_operator_id(operator_id)
    _ensure_db()
    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, title, mode, created_at, updated_at, snapshot_json, operator_id
            FROM planner_sessions
            WHERE operator_id = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (owner, limit),
        ).fetchall()
    records: List[PlannerSessionRecord] = []
    for row in rows:
        snapshot = json.loads(row["snapshot_json"])
        records.append(
            PlannerSessionRecord(
                id=row["id"],
                title=row["title"],
                mode=row["mode"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                operator_id=row["operator_id"],
                snapshot=snapshot,
            )
        )
    return records


def delete_planner_session(session_id: str, *, operator_id: str) -> None:
    owner = _require_operator_id(operator_id)
    _ensure_db()
    existing = get_planner_session(session_id, operator_id=owner)
    if existing is None:
        return
    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.execute(
            "DELETE FROM planner_sessions WHERE id = ? AND operator_id = ?",
            (session_id, owner),
        )
        conn.commit()
    session_path = planner_session_dir(session_id)
    if session_path.exists():
        shutil.rmtree(session_path, ignore_errors=True)


def clear_planner_sessions() -> None:
    _ensure_db()
    with sqlite3.connect(PLANNER_SESSIONS_DB_PATH) as conn:
        conn.execute("DELETE FROM planner_sessions")
        conn.commit()
    if PLANNER_SESSIONS_ROOT.exists():
        shutil.rmtree(PLANNER_SESSIONS_ROOT, ignore_errors=True)
    PLANNER_SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
