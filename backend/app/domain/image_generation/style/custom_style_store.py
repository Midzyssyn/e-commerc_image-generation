"""Persistent storage for custom brand styles (SQLAlchemy + filesystem images)."""

from __future__ import annotations

import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.style.style_reference_renderer import (
    ensure_style_reference_path,
    get_custom_style_reference_description,
    render_style_reference_png,
    sanitize_style_reference_edit_state,
)
from backend.app.repositories.db import SessionLocal
from backend.app.repositories.models import CustomStyle

USER_STYLES_DIR = "data/visual_assets/styles"
CUSTOM_STYLE_IMAGES_DIR = "data/style_references/custom"
_OPERATOR_ID_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_STYLE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def _normalize_operator_id(operator_id: Optional[str]) -> str:
    value = str(operator_id or "").strip().lower()
    if not value or not _OPERATOR_ID_RE.fullmatch(value):
        raise ValueError(f"Invalid operator_id: {operator_id!r}")
    return value


def _normalize_style_id(style_id: Optional[str]) -> str:
    value = str(style_id or "").strip()
    if not value or not _STYLE_ID_RE.fullmatch(value):
        raise ValueError(f"Invalid style_id: {style_id!r}")
    return value


def custom_styles_root(operator_id: str) -> Path:
    return resolve_path(USER_STYLES_DIR) / _normalize_operator_id(operator_id)


def custom_style_images_root(operator_id: str) -> Path:
    return resolve_path(CUSTOM_STYLE_IMAGES_DIR) / _normalize_operator_id(operator_id)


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


def _ensure_image_path(operator_id: str, style_id: str, edit_state: Any, image_path: str = "") -> str:
    images_root = custom_style_images_root(operator_id)
    images_root.mkdir(parents=True, exist_ok=True)
    target = images_root / f"{style_id}.png"
    source = str(image_path or "").strip()
    if source:
        src_path = Path(source)
        if src_path.exists() and src_path.is_file():
            if src_path.resolve() != target.resolve():
                shutil.copy2(src_path, target)
            return str(target.resolve())
    safe = sanitize_style_reference_edit_state(edit_state)
    return render_style_reference_png(safe, target)


def _edit_state_columns(edit_state: Dict[str, Any]) -> Dict[str, Any]:
    safe = sanitize_style_reference_edit_state(edit_state)
    data = safe.to_dict()
    return {
        "palette": list(data.get("palette") or []),
        "typography": str(data.get("typography") or ""),
        "lighting": str(data.get("lighting") or ""),
        "material": str(data.get("material") or ""),
        "density": str(data.get("density") or ""),
        "background": str(data.get("background") or ""),
        "text_colors": list(data.get("text_colors") or []),
        "component_colors": list(data.get("component_colors") or []),
        "extraction_source": str(data.get("extraction_source") or ""),
        "source_image_path": str(data.get("source_image_path") or ""),
        "edit_state_json": data,
    }


def _item_from_row(row: CustomStyle) -> Dict[str, Any]:
    if row.edit_state_json and isinstance(row.edit_state_json, dict):
        edit_state = dict(row.edit_state_json)
    else:
        edit_state = {
            "title": row.title or "",
            "palette": row.palette or [],
            "typography": row.typography or "",
            "lighting": row.lighting or "",
            "material": row.material or "",
            "density": row.density or "",
            "background": row.background or "",
            "text_colors": row.text_colors or [],
            "component_colors": row.component_colors or [],
            "extraction_source": row.extraction_source or "",
            "source_image_path": row.source_image_path or "",
        }
    if not edit_state.get("title"):
        edit_state["title"] = row.title or "自定义风格"
    return {
        "id": row.id,
        "title": row.title,
        "description": row.description or "",
        "base_style_id": row.base_style_id or "",
        "edit_state": edit_state,
        "image_path": row.image_path or "",
        "created_at": _dt_to_iso(row.created_at),
        "updated_at": _dt_to_iso(row.updated_at),
    }


def _item_from_dict(raw: Dict[str, Any], operator_id: str) -> Dict[str, Any]:
    style_id = _normalize_style_id(raw.get("id") or uuid.uuid4().hex[:12])
    edit_state = sanitize_style_reference_edit_state(raw.get("edit_state"))
    image_path = _ensure_image_path(
        operator_id,
        style_id,
        edit_state,
        str(raw.get("image_path") or ""),
    )
    title = str(raw.get("title") or edit_state.title or "自定义风格").strip() or "自定义风格"
    description = str(raw.get("description") or "").strip()
    if not description:
        description = get_custom_style_reference_description(edit_state)
    return {
        "id": style_id,
        "title": title,
        "description": description,
        "base_style_id": str(raw.get("base_style_id") or "").strip(),
        "edit_state": edit_state.to_dict(),
        "image_path": image_path,
        "created_at": str(raw.get("created_at") or _utc_now_iso()),
        "updated_at": str(raw.get("updated_at") or _utc_now_iso()),
    }


def list_custom_styles(operator_id: str) -> List[Dict[str, Any]]:
    op = _normalize_operator_id(operator_id)
    with SessionLocal() as db:
        rows = db.execute(
            select(CustomStyle)
            .where(CustomStyle.operator_id == op)
            .order_by(CustomStyle.updated_at.desc())
        ).scalars().all()
        return [_item_from_row(row) for row in rows]


def get_custom_style(operator_id: str, style_id: str) -> Optional[Dict[str, Any]]:
    op = _normalize_operator_id(operator_id)
    normalized = _normalize_style_id(style_id)
    with SessionLocal() as db:
        row = db.get(CustomStyle, (normalized, op))
        if row is None:
            return None
        return _item_from_row(row)


def save_custom_style(operator_id: str, item: Dict[str, Any]) -> Dict[str, Any]:
    op = _normalize_operator_id(operator_id)
    existing_id = str(item.get("id") or "").strip()
    style_id = _normalize_style_id(existing_id or uuid.uuid4().hex[:12])
    now = _utc_now_iso()
    previous = get_custom_style(op, style_id) if existing_id else None
    payload = dict(item)
    payload["id"] = style_id
    payload["updated_at"] = now
    payload["created_at"] = str((previous or {}).get("created_at") or item.get("created_at") or now)
    saved = _item_from_dict(payload, op)

    with SessionLocal() as db:
        cols = _edit_state_columns(saved["edit_state"])
        row = db.get(CustomStyle, (style_id, op))
        if row is None:
            db.add(
                CustomStyle(
                    id=style_id,
                    operator_id=op,
                    title=saved["title"],
                    description=saved["description"],
                    base_style_id=saved["base_style_id"],
                    image_path=saved["image_path"],
                    created_at=_parse_dt(saved["created_at"]),
                    updated_at=_parse_dt(saved["updated_at"]),
                    **cols,
                )
            )
        else:
            row.title = saved["title"]
            row.description = saved["description"]
            row.base_style_id = saved["base_style_id"]
            row.image_path = saved["image_path"]
            row.updated_at = _parse_dt(saved["updated_at"])
            for key, value in cols.items():
                setattr(row, key, value)
        db.commit()
    return saved


def delete_custom_style(operator_id: str, style_id: str) -> bool:
    op = _normalize_operator_id(operator_id)
    normalized = _normalize_style_id(style_id)
    with SessionLocal() as db:
        row = db.get(CustomStyle, (normalized, op))
        if row is None:
            return False
        db.delete(row)
        db.commit()
    image_path = custom_style_images_root(op) / f"{normalized}.png"
    image_path.unlink(missing_ok=True)
    return True


def upsert_custom_styles(operator_id: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    op = _normalize_operator_id(operator_id)
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            save_custom_style(op, item)
        except (OSError, ValueError):
            continue
    return list_custom_styles(op)


def rebuild_missing_style_image(operator_id: str, item: Dict[str, Any]) -> Dict[str, Any]:
    edit_state = sanitize_style_reference_edit_state(item.get("edit_state"))
    image_path = str(item.get("image_path") or "").strip()
    if image_path and Path(image_path).exists():
        return item
    style_id = _normalize_style_id(item.get("id"))
    repaired = dict(item)
    repaired["image_path"] = ensure_style_reference_path(
        edit_state,
        output_path=custom_style_images_root(operator_id) / f"{style_id}.png",
    )
    return repaired
