"""Persistent storage for product image planner sessions (SQLAlchemy + filesystem refs)."""

from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, select

from backend.app.domain.shared.settings import resolve_path
from backend.app.repositories.db import SessionLocal
from backend.app.repositories.generated_images import replace_generated_images_for_session
from backend.app.repositories.models import PlannerSession
from backend.app.repositories.session_structured import (
    delete_session_structured,
    load_snapshot_from_structured,
    upsert_session_structured,
)

PLANNER_SESSIONS_ROOT = resolve_path("data/planner_sessions")
PLANNER_HISTORY_UI_LIMIT = 30


def create_planner_session_id() -> str:
    return uuid.uuid4().hex[:12]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_dt(value: str | datetime | None) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _dt_to_iso(value: datetime | str) -> str:
    if isinstance(value, str):
        return value
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def planner_session_dir(session_id: str) -> Path:
    return PLANNER_SESSIONS_ROOT / session_id


def _require_operator_id(operator_id: str) -> str:
    value = str(operator_id or "").strip()
    if not value:
        raise ValueError("operator_id is required")
    return value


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


def _row_to_record(row: PlannerSession, db=None) -> PlannerSessionRecord:  # type: ignore[no-untyped-def]
    try:
        snapshot = json.loads(row.snapshot_json or "{}")
    except json.JSONDecodeError:
        snapshot = {}
    if not isinstance(snapshot, dict):
        snapshot = {}
    if db is not None:
        try:
            snapshot = load_snapshot_from_structured(
                db, session_id=row.id, base_snapshot=snapshot
            )
        except Exception:
            pass
    if getattr(row, "status", None):
        snapshot.setdefault("status", row.status)
    if getattr(row, "last_job_id", None):
        snapshot.setdefault("last_job_id", row.last_job_id)
    if getattr(row, "last_run_id", None):
        snapshot.setdefault("last_run_id", row.last_run_id)
    return PlannerSessionRecord(
        id=row.id,
        title=row.title,
        mode=row.mode,
        created_at=_dt_to_iso(row.created_at),
        updated_at=_dt_to_iso(row.updated_at),
        operator_id=row.operator_id or "",
        snapshot=snapshot,
    )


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


def normalize_product_image_generated(raw: Any) -> Dict[str, Dict[int, Dict[str, Any]]]:
    """Normalize generated-image map (domain-owned; no dashboard dependency)."""
    if not isinstance(raw, dict):
        return {}

    normalized: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for image_type, slots in raw.items():
        if not isinstance(slots, dict):
            continue
        slot_map: Dict[int, Dict[str, Any]] = {}
        for variant_key, item in slots.items():
            if not isinstance(item, dict):
                continue
            try:
                variant_index = int(variant_key)
            except (TypeError, ValueError):
                continue
            entry = dict(item)
            try:
                entry["variant_index"] = int(entry.get("variant_index", variant_index))
            except (TypeError, ValueError):
                entry["variant_index"] = variant_index
            slot_map[variant_index] = entry
        if slot_map:
            normalized[str(image_type)] = slot_map
    return normalized


def _persist_generated_images(session_id: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    snapshot = dict(snapshot)
    mode_state = dict(snapshot.get("mode_state") or {})
    generated = normalize_product_image_generated(mode_state.get("product_image_generated"))
    mode_state["product_image_generated"] = _copy_generated_images(session_id, generated)
    snapshot["mode_state"] = mode_state
    return snapshot


def _prepare_snapshot(
    snapshot: Dict[str, Any],
    *,
    session_id: str,
    created_at: str,
    updated_at: str,
) -> Dict[str, Any]:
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
    return _persist_generated_images(session_id, snapshot)


def save_planner_session(
    snapshot: Dict[str, Any],
    *,
    operator_id: str,
) -> PlannerSessionRecord:
    """Insert a new planner session; always creates a new row."""
    owner = _require_operator_id(operator_id)
    session_id = str(snapshot.get("id") or create_planner_session_id())
    now = _utc_now_iso()
    created_at = str(snapshot.get("created_at") or now)
    updated_at = str(snapshot.get("updated_at") or now)
    title = str(snapshot.get("title") or "未命名策划")
    mode = str(snapshot.get("mode") or "main_image")

    snapshot = _prepare_snapshot(
        snapshot,
        session_id=session_id,
        created_at=created_at,
        updated_at=updated_at,
    )
    planner_session_dir(session_id).mkdir(parents=True, exist_ok=True)
    snapshot_json = json.dumps(snapshot, ensure_ascii=False)

    with SessionLocal() as db:
        row = PlannerSession(
            id=session_id,
            operator_id=owner,
            title=title,
            mode=mode,
            status=str(snapshot.get("status") or "draft"),
            last_job_id=str(snapshot.get("last_job_id") or "") or None,
            last_run_id=str(snapshot.get("last_run_id") or "") or None,
            created_at=_parse_dt(created_at),
            updated_at=_parse_dt(updated_at),
            snapshot_json=snapshot_json,
        )
        db.add(row)
        upsert_session_structured(db, session_id=session_id, snapshot=snapshot)
        # Session-level index keeps untagged rows; per-run images are written by finalize_generation_run
        replace_generated_images_for_session(
            db,
            session_id=session_id,
            operator_id=owner,
            snapshot=snapshot,
            job_id=str(snapshot.get("last_job_id") or "") or None,
            run_id=None,
        )
        db.commit()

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
    existing = get_planner_session(session_id, operator_id=owner)
    if existing is None:
        raise KeyError(f"Planner session not found: {session_id}")

    now = _utc_now_iso()
    title = str(snapshot.get("title") or existing.title)
    mode = str(snapshot.get("mode") or existing.mode)
    created_at = str(snapshot.get("created_at") or existing.created_at)

    snapshot = _prepare_snapshot(
        snapshot,
        session_id=session_id,
        created_at=created_at,
        updated_at=now,
    )
    snapshot_json = json.dumps(snapshot, ensure_ascii=False)

    with SessionLocal() as db:
        row = db.get(PlannerSession, session_id)
        if row is None or (row.operator_id or "") != owner:
            raise KeyError(f"Planner session not found: {session_id}")
        row.title = title
        row.mode = mode
        row.status = str(snapshot.get("status") or row.status or "draft")
        row.last_job_id = str(snapshot.get("last_job_id") or "") or None
        row.last_run_id = str(snapshot.get("last_run_id") or "") or None
        row.updated_at = _parse_dt(now)
        row.snapshot_json = snapshot_json
        upsert_session_structured(db, session_id=session_id, snapshot=snapshot)
        replace_generated_images_for_session(
            db,
            session_id=session_id,
            operator_id=owner,
            snapshot=snapshot,
            job_id=str(snapshot.get("last_job_id") or "") or None,
            run_id=None,
        )
        db.commit()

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
    with SessionLocal() as db:
        row = db.execute(
            select(PlannerSession).where(
                PlannerSession.id == session_id,
                PlannerSession.operator_id == owner,
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return _row_to_record(row, db)


def list_planner_sessions(
    *,
    operator_id: str,
    limit: int = PLANNER_HISTORY_UI_LIMIT,
) -> List[PlannerSessionRecord]:
    owner = _require_operator_id(operator_id)
    with SessionLocal() as db:
        rows = db.execute(
            select(PlannerSession)
            .where(PlannerSession.operator_id == owner)
            .order_by(PlannerSession.updated_at.desc())
            .limit(limit)
        ).scalars().all()
        return [_row_to_record(row, db) for row in rows]


def delete_planner_session(session_id: str, *, operator_id: str) -> None:
    owner = _require_operator_id(operator_id)
    existing = get_planner_session(session_id, operator_id=owner)
    if existing is None:
        return
    with SessionLocal() as db:
        delete_session_structured(db, session_id)
        db.execute(
            delete(PlannerSession).where(
                PlannerSession.id == session_id,
                PlannerSession.operator_id == owner,
            )
        )
        replace_generated_images_for_session(
            db,
            session_id=session_id,
            operator_id=owner,
            snapshot={"generated": []},
        )
        db.commit()
    session_path = planner_session_dir(session_id)
    if session_path.exists():
        shutil.rmtree(session_path, ignore_errors=True)


def clear_planner_sessions() -> None:
    with SessionLocal() as db:
        db.execute(delete(PlannerSession))
        db.commit()
    if PLANNER_SESSIONS_ROOT.exists():
        shutil.rmtree(PLANNER_SESSIONS_ROOT, ignore_errors=True)
    PLANNER_SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
