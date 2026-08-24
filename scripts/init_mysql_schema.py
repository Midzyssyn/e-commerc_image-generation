#!/usr/bin/env python
"""Create all ORM tables and apply additive column alters on DATABASE_URL."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import inspect, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# (table, column, ddl_fragment) — MySQL / SQLite compatible enough for ADD COLUMN
_ADDITIVE_COLUMNS: list[tuple[str, str, str]] = [
    ("jobs", "generation_run_id", "VARCHAR(36) NULL"),
    ("planner_sessions", "status", "VARCHAR(32) NOT NULL DEFAULT 'draft'"),
    ("planner_sessions", "last_job_id", "VARCHAR(36) NULL"),
    ("planner_sessions", "last_run_id", "VARCHAR(36) NULL"),
    ("generated_images", "run_id", "VARCHAR(36) NULL"),
    ("generated_images", "batch_index", "INTEGER NOT NULL DEFAULT 0"),
    ("generated_images", "width", "INTEGER NULL"),
    ("generated_images", "height", "INTEGER NULL"),
    ("visual_asset_index", "description", "TEXT NULL"),
    ("visual_asset_index", "updated_at", "DATETIME NULL"),
    ("custom_styles", "palette", "JSON NULL"),
    ("custom_styles", "typography", "VARCHAR(256) NOT NULL DEFAULT ''"),
    ("custom_styles", "lighting", "VARCHAR(256) NOT NULL DEFAULT ''"),
    ("custom_styles", "material", "VARCHAR(256) NOT NULL DEFAULT ''"),
    ("custom_styles", "density", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("custom_styles", "background", "VARCHAR(512) NOT NULL DEFAULT ''"),
    ("custom_styles", "text_colors", "JSON NULL"),
    ("custom_styles", "component_colors", "JSON NULL"),
    ("custom_styles", "extraction_source", "VARCHAR(256) NOT NULL DEFAULT ''"),
    ("custom_styles", "source_image_path", "VARCHAR(1024) NOT NULL DEFAULT ''"),
]


def _ensure_columns(engine) -> list[str]:  # type: ignore[no-untyped-def]
    applied: list[str] = []
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, column, ddl in _ADDITIVE_COLUMNS:
            if table not in existing_tables:
                continue
            cols = {c["name"] for c in insp.get_columns(table)}
            if column in cols:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
            applied.append(f"{table}.{column}")
            # refresh inspector cache for subsequent checks on same table
            insp = inspect(engine)
            existing_tables = set(insp.get_table_names())
    return applied


def main() -> None:
    from backend.app.config import get_database_url
    from backend.app.repositories.db import Base, engine, init_db
    from backend.app.repositories import models  # noqa: F401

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
        print("Altered columns:")
        for name in altered:
            print(f"  + {name}")
    else:
        print("No column alters needed.")
    tables = sorted(Base.metadata.tables.keys())
    print(f"Tables ready ({len(tables)}):")
    for name in tables:
        print(f"  - {name}")
    print("Done.")


if __name__ == "__main__":
    main()
