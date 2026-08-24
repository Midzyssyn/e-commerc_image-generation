#!/usr/bin/env python
"""One-shot migrate local SQLite / YAML data into DATABASE_URL (MySQL)."""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _parse_dt(value: Any) -> datetime:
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


def _json_load(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default


def _sqlite_rows(db_path: Path, sql: str) -> list[sqlite3.Row]:
    if not db_path.exists():
        print(f"  skip (missing): {db_path}")
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return list(conn.execute(sql).fetchall())
    except sqlite3.Error as exc:
        print(f"  skip ({exc}): {db_path}")
        return []
    finally:
        conn.close()


def migrate_jobs(db) -> tuple[int, int]:
    from backend.app.repositories.models import Job, JobStage

    jobs_db = ROOT / "data" / "backend" / "jobs.db"
    job_rows = _sqlite_rows(jobs_db, "SELECT * FROM jobs")
    stage_rows = _sqlite_rows(jobs_db, "SELECT * FROM job_stages")
    j_count = 0
    s_count = 0
    for row in job_rows:
        job_id = str(row["id"])
        if db.get(Job, job_id) is not None:
            continue
        cols = set(row.keys())
        db.add(
            Job(
                id=job_id,
                pipeline=str(row["pipeline"]),
                status=str(row["status"]),
                operator_id=(
                    str(row["operator_id"])
                    if "operator_id" in cols and row["operator_id"]
                    else None
                ),
                session_id=(
                    str(row["session_id"])
                    if "session_id" in cols and row["session_id"]
                    else None
                ),
                created_at=_parse_dt(row["created_at"] if "created_at" in cols else None),
            )
        )
        j_count += 1
    db.flush()
    for row in stage_rows:
        stage_id = str(row["id"])
        if db.get(JobStage, stage_id) is not None:
            continue
        cols = set(row.keys())
        step_key = "step_id" if "step_id" in cols else "step_id"
        input_key = "input_json" if "input_json" in cols else "input_json"
        output_key = "output_json" if "output_json" in cols else "output_json"
        if step_key not in cols:
            step_key = "step_id" if "step_id" in cols else list(cols)[0]
        # Prefer actual column names present in sqlite
        for candidate in ("step_id", "step_id"):
            if candidate in cols:
                step_key = candidate
                break
        for candidate in ("input_json", "input_json"):
            if candidate in cols:
                input_key = candidate
                break
        for candidate in ("output_json", "output_json"):
            if candidate in cols:
                output_key = candidate
                break
        db.add(
            JobStage(
                id=stage_id,
                job_id=str(row["job_id"]),
                step_id=str(row[step_key]),
                sequence=int(row["sequence"] or 0),
                status=str(row["status"]),
                input_json=str(row[input_key] or "{}"),
                output_json=str(row[output_key] or "{}"),
                error=row["error"] if "error" in cols else None,
            )
        )
        s_count += 1
    return j_count, s_count


def migrate_planner_sessions(db) -> tuple[int, int]:
    from backend.app.repositories.generated_images import replace_generated_images_for_session
    from backend.app.repositories.models import PlannerSession

    sessions_db = ROOT / "data" / "db" / "planner_sessions.db"
    rows = _sqlite_rows(sessions_db, "SELECT * FROM planner_sessions")
    s_count = 0
    g_count = 0
    for row in rows:
        session_id = str(row["id"])
        if db.get(PlannerSession, session_id) is not None:
            continue
        cols = set(row.keys())
        snapshot_raw = row["snapshot_json"] if "snapshot_json" in cols else "{}"
        try:
            snapshot = json.loads(snapshot_raw or "{}")
        except json.JSONDecodeError:
            snapshot = {}
        if not isinstance(snapshot, dict):
            snapshot = {}
        operator_id = str(row["operator_id"] if "operator_id" in cols else "") or ""
        db.add(
            PlannerSession(
                id=session_id,
                operator_id=operator_id,
                title=str(row["title"] or "未命名策划"),
                mode=str(row["mode"] or "main_image"),
                created_at=_parse_dt(row["created_at"]),
                updated_at=_parse_dt(row["updated_at"]),
                snapshot_json=json.dumps(snapshot, ensure_ascii=False),
            )
        )
        g_count += replace_generated_images_for_session(
            db,
            session_id=session_id,
            operator_id=operator_id,
            snapshot=snapshot,
            job_id=str(snapshot.get("last_job_id") or "") or None,
        )
        s_count += 1
    return s_count, g_count


def migrate_visual_assets(db) -> int:
    from backend.app.repositories.models import VisualAssetIndex

    assets_db = ROOT / "data" / "db" / "visual_asset_index.db"
    rows = _sqlite_rows(assets_db, "SELECT * FROM visual_asset_index")
    count = 0
    for row in rows:
        cols = set(row.keys())
        asset_id = str(row["asset_id"])
        operator_id = str(row["operator_id"] if "operator_id" in cols else "") or ""
        if db.get(VisualAssetIndex, (asset_id, operator_id)) is not None:
            continue
        tags = _json_load(row["tags"] if "tags" in cols else None, [])
        image_types = _json_load(row["image_types"] if "image_types" in cols else None, [])
        db.add(
            VisualAssetIndex(
                asset_id=asset_id,
                operator_id=operator_id,
                asset_type=str(row["asset_type"] or "layout"),
                display_name=str(row["display_name"] or asset_id),
                file_path=str(row["file_path"] or ""),
                source=str(row["source"] if "source" in cols else "user") or "user",
                tags=tags if isinstance(tags, list) else [],
                image_types=image_types if isinstance(image_types, list) else [],
                thumbnail_path=(
                    str(row["thumbnail_path"])
                    if "thumbnail_path" in cols and row["thumbnail_path"]
                    else None
                ),
                created_at=_parse_dt(row["created_at"] if "created_at" in cols else None),
            )
        )
        count += 1
    return count


def migrate_shop_packs(db) -> int:
    from backend.app.repositories.models import ShopLayoutPack

    packs_db = ROOT / "data" / "db" / "visual_asset_index.db"
    rows = _sqlite_rows(packs_db, "SELECT * FROM shop_layout_packs")
    count = 0
    for row in rows:
        shop_id = str(row["shop_id"])
        operator_id = str(row["operator_id"] or "")
        if db.get(ShopLayoutPack, (shop_id, operator_id)) is not None:
            continue
        packs = _json_load(row["packs_json"], {})
        if not isinstance(packs, dict):
            packs = {}
        db.add(
            ShopLayoutPack(
                shop_id=shop_id,
                operator_id=operator_id,
                display_name=str(row["display_name"] or shop_id),
                packs_json=packs,
                created_at=_parse_dt(row["created_at"]),
                updated_at=_parse_dt(row["updated_at"]),
            )
        )
        count += 1
    return count


def migrate_custom_styles(db) -> int:
    from backend.app.repositories.models import CustomStyle

    styles_root = ROOT / "data" / "visual_assets" / "styles"
    if not styles_root.exists():
        print(f"  skip (missing): {styles_root}")
        return 0
    count = 0
    for op_dir in styles_root.iterdir():
        if not op_dir.is_dir():
            continue
        operator_id = op_dir.name
        for path in op_dir.glob("*.yaml"):
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                continue
            if not isinstance(data, dict):
                continue
            style_id = str(data.get("id") or path.stem)
            if db.get(CustomStyle, (style_id, operator_id)) is not None:
                continue
            edit_state = data.get("edit_state") if isinstance(data.get("edit_state"), dict) else {}
            db.add(
                CustomStyle(
                    id=style_id,
                    operator_id=operator_id,
                    title=str(data.get("title") or "自定义风格"),
                    description=str(data.get("description") or ""),
                    base_style_id=str(data.get("base_style_id") or ""),
                    edit_state_json=edit_state,
                    image_path=str(data.get("image_path") or ""),
                    created_at=_parse_dt(data.get("created_at")),
                    updated_at=_parse_dt(data.get("updated_at")),
                )
            )
            count += 1
    return count


def main() -> None:
    from sqlalchemy import text

    from backend.app.config import get_database_url
    from backend.app.repositories.db import SessionLocal, init_db

    url = get_database_url()
    display = url
    if "@" in url:
        head, tail = url.split("@", 1)
        if "://" in head:
            scheme, rest = head.split("://", 1)
            user = rest.split(":", 1)[0]
            display = f"{scheme}://{user}:****@{tail}"
    print(f"Target: {display}")
    print("Creating schema if needed...")
    init_db()

    with SessionLocal() as db:
        print("Migrating jobs...")
        j, s = migrate_jobs(db)
        print(f"  jobs inserted: {j}, job_stages inserted: {s}")

        print("Migrating planner_sessions...")
        ps, gi = migrate_planner_sessions(db)
        print(f"  planner_sessions inserted: {ps}, generated_images rows written: {gi}")

        print("Migrating visual_asset_index...")
        va = migrate_visual_assets(db)
        print(f"  visual_asset_index inserted: {va}")

        print("Migrating shop_layout_packs...")
        sp = migrate_shop_packs(db)
        print(f"  shop_layout_packs inserted: {sp}")

        print("Migrating custom_styles from YAML...")
        cs = migrate_custom_styles(db)
        print(f"  custom_styles inserted: {cs}")

        db.commit()

        print("\nRow counts in target DB:")
        for table in (
            "jobs",
            "job_stages",
            "planner_sessions",
            "generated_images",
            "visual_asset_index",
            "shop_layout_packs",
            "custom_styles",
        ):
            n = db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            print(f"  {table}: {n}")

    print("\nMigration finished. Local SQLite files were NOT deleted.")


if __name__ == "__main__":
    main()
