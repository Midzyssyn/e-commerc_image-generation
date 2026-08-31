#!/usr/bin/env python
"""Backfill structured session_*/generation_*/shop items/custom style columns from legacy JSON."""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def backfill_sessions(db) -> dict[str, int]:  # type: ignore[no-untyped-def]
    from backend.app.repositories.generation_runs import create_generation_run, finalize_generation_run
    from backend.app.repositories.models import GeneratedImage, GenerationRun, PlannerSession
    from backend.app.repositories.session_structured import upsert_session_structured
    from sqlalchemy import select

    stats = {"sessions": 0, "runs": 0, "images_linked": 0}
    rows = db.execute(select(PlannerSession)).scalars().all()
    session_by_id = {row.id: row for row in rows}

    for row in rows:
        try:
            snap = json.loads(row.snapshot_json or "{}")
        except json.JSONDecodeError:
            snap = {}
        if not isinstance(snap, dict):
            snap = {}
        snap.setdefault("status", getattr(row, "status", None) or snap.get("status") or "draft")
        if row.last_job_id:
            snap.setdefault("last_job_id", row.last_job_id)
        upsert_session_structured(db, session_id=row.id, snapshot=snap)
        row.status = str(snap.get("status") or "draft")
        if snap.get("last_job_id"):
            row.last_job_id = str(snap["last_job_id"])
        stats["sessions"] += 1

        has_outputs = bool(snap.get("prompts") or snap.get("generated") or snap.get("last_job_id"))
        if not has_outputs:
            continue
        existing = db.execute(
            select(GenerationRun).where(GenerationRun.session_id == row.id).limit(1)
        ).scalar_one_or_none()
        if existing is not None:
            continue

        run = create_generation_run(
            db,
            session_id=row.id,
            operator_id=row.operator_id or "",
            snapshot=snap,
            job_id=str(snap.get("last_job_id") or "") or None,
            status="ok" if snap.get("generated") else str(snap.get("status") or "ok"),
        )
        finalize_generation_run(
            db,
            run_id=run.id,
            status=run.status,
            prompts=_as_list(snap.get("prompts")),
            generated=_as_list(snap.get("generated")),
            error=str(snap.get("error") or "") or None,
            replace_images=bool(_as_list(snap.get("generated"))),
        )
        row.last_run_id = run.id
        snap["last_run_id"] = run.id
        row.snapshot_json = json.dumps(snap, ensure_ascii=False)
        stats["runs"] += 1

    # Link legacy generated_images (often present even when snapshot.generated is empty)
    image_session_ids = [
        r[0]
        for r in db.execute(
            select(GeneratedImage.session_id).distinct()
        ).all()
    ]
    for session_id in image_session_ids:
        run = db.execute(
            select(GenerationRun)
            .where(GenerationRun.session_id == session_id)
            .order_by(GenerationRun.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        row = session_by_id.get(session_id)
        if run is None and row is not None:
            try:
                snap = json.loads(row.snapshot_json or "{}")
            except json.JSONDecodeError:
                snap = {}
            if not isinstance(snap, dict):
                snap = {}
            run = create_generation_run(
                db,
                session_id=session_id,
                operator_id=row.operator_id or "",
                snapshot=snap,
                job_id=str(snap.get("last_job_id") or row.last_job_id or "") or None,
                status="ok",
            )
            finalize_generation_run(
                db,
                run_id=run.id,
                status="ok",
                prompts=_as_list(snap.get("prompts")),
                generated=[],
                replace_images=False,
            )
            row.last_run_id = run.id
            snap["last_run_id"] = run.id
            row.snapshot_json = json.dumps(snap, ensure_ascii=False)
            stats["runs"] += 1
        if run is None:
            continue
        untagged = db.execute(
            select(GeneratedImage).where(
                GeneratedImage.session_id == session_id,
                GeneratedImage.run_id.is_(None),
            )
        ).scalars().all()
        for img in untagged:
            img.run_id = run.id
            if run.job_id and not img.job_id:
                img.job_id = run.job_id
            stats["images_linked"] += 1
    return stats


def backfill_shop_items(db) -> int:  # type: ignore[no-untyped-def]
    from backend.app.domain.image_generation.registry.mode_registry import normalize_generation_mode
    from backend.app.repositories.models import ShopLayoutPack, ShopLayoutPackItem
    from sqlalchemy import delete, select

    count = 0
    rows = db.execute(select(ShopLayoutPack)).scalars().all()
    for row in rows:
        packs = row.packs_json if isinstance(row.packs_json, dict) else {}
        existing = db.execute(
            select(ShopLayoutPackItem).where(
                ShopLayoutPackItem.shop_id == row.shop_id,
                ShopLayoutPackItem.operator_id == row.operator_id,
            ).limit(1)
        ).scalar_one_or_none()
        if existing is not None:
            continue
        for mode, mapping in packs.items():
            if not isinstance(mapping, dict):
                continue
            mode_key = normalize_generation_mode(str(mode))
            for image_type, asset_id in mapping.items():
                key = str(image_type or "").strip()
                value = str(asset_id or "").strip()
                if not key or not value:
                    continue
                db.add(
                    ShopLayoutPackItem(
                        id=str(uuid.uuid4()),
                        shop_id=row.shop_id,
                        operator_id=row.operator_id,
                        generation_mode=mode_key,
                        image_type=key,
                        asset_id=value,
                    )
                )
                count += 1
    return count


def backfill_custom_styles(db) -> int:  # type: ignore[no-untyped-def]
    from backend.app.repositories.models import CustomStyle
    from backend.app.repositories.session_structured import style_edit_from_dict
    from sqlalchemy import select

    count = 0
    rows = db.execute(select(CustomStyle)).scalars().all()
    for row in rows:
        raw = row.edit_state_json if isinstance(row.edit_state_json, dict) else {}
        # Already flattened if palette column populated from prior backfill
        if row.palette is not None and (row.typography or not raw):
            if row.palette is not None and row.edit_state_json is not None:
                # still ensure columns filled when edit_state exists but columns empty strings
                if raw and not (row.typography or row.lighting or row.material):
                    pass
                else:
                    continue
        if not raw:
            continue
        flat = style_edit_from_dict(raw)
        row.palette = flat["palette"]
        row.typography = flat["typography"]
        row.lighting = flat["lighting"]
        row.material = flat["material"]
        row.density = flat["density"]
        row.background = flat["background"]
        row.text_colors = flat["text_colors"]
        row.component_colors = flat["component_colors"]
        row.extraction_source = flat["extraction_source"]
        row.source_image_path = flat["source_image_path"]
        count += 1
    return count


def backfill_visual_assets(db) -> int:  # type: ignore[no-untyped-def]
    from backend.app.repositories.models import VisualAssetIndex
    from sqlalchemy import select

    count = 0
    rows = db.execute(select(VisualAssetIndex)).scalars().all()
    for row in rows:
        changed = False
        if row.description is None:
            row.description = ""
            changed = True
        if row.updated_at is None:
            row.updated_at = row.created_at or _utcnow()
            changed = True
        if changed:
            count += 1
    return count


def main() -> None:
    from backend.app.config import get_database_url
    from backend.app.repositories.db import SessionLocal, engine, init_db

    # Reuse schema ensure from init script
    sys.path.insert(0, str(ROOT / "scripts"))
    from init_mysql_schema import _ensure_columns  # type: ignore

    url = get_database_url()
    display = url
    if "@" in url:
        head, tail = url.split("@", 1)
        if "://" in head and ":" in head.rsplit("://", 1)[-1]:
            scheme, rest = head.split("://", 1)
            user = rest.split(":", 1)[0]
            display = f"{scheme}://{user}:****@{tail}"
    print(f"Connecting: {display}")
    init_db()
    altered = _ensure_columns(engine)
    if altered:
        print("Altered:", ", ".join(altered))

    with SessionLocal() as db:
        session_stats = backfill_sessions(db)
        shop_count = backfill_shop_items(db)
        style_count = backfill_custom_styles(db)
        visual_count = backfill_visual_assets(db)
        db.commit()

    print("Backfill complete:")
    print(f"  sessions structured: {session_stats['sessions']}")
    print(f"  generation_runs created: {session_stats['runs']}")
    print(f"  generated_images linked: {session_stats['images_linked']}")
    print(f"  shop_layout_pack_items: {shop_count}")
    print(f"  custom_styles flattened: {style_count}")
    print(f"  visual_asset_index touched: {visual_count}")


if __name__ == "__main__":
    main()
