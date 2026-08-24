#!/usr/bin/env python
"""Clear business rows; keep shop_layout_* and visual_asset_index."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KEEP_TABLES = (
    "shop_layout_packs",
    "shop_layout_pack_items",
    "visual_asset_index",
)

CLEAR_TABLES = (
    # children / leaf first (also disable FK checks)
    "job_stages",
    "jobs",
    "generation_prompts",
    "generated_images",
    "generation_revisions",
    "generation_selections",
    "generation_records",
    "generation_runs",
    "session_template_slots",
    "session_plan_fingerprints",
    "session_plans",
    "session_revisions",
    "session_style_edits",
    "session_selections",
    "session_requests",
    "planner_sessions",
    "custom_styles",
)


def _display_url(url: str) -> str:
    if "@" not in url:
        return url
    head, tail = url.split("@", 1)
    if "://" in head and ":" in head.rsplit("://", 1)[-1]:
        scheme, rest = head.split("://", 1)
        user = rest.split(":", 1)[0]
        return f"{scheme}://{user}:****@{tail}"
    return url


def _table_counts(db, tables: tuple[str, ...]) -> dict[str, int]:  # type: ignore[no-untyped-def]
    from sqlalchemy import text

    out: dict[str, int] = {}
    for name in tables:
        try:
            out[name] = int(db.execute(text(f"SELECT COUNT(*) FROM `{name}`")).scalar() or 0)
        except Exception as exc:  # noqa: BLE001
            out[name] = -1
            print(f"  warn: count {name}: {exc}")
    return out


def _print_counts(label: str, counts: dict[str, int]) -> None:
    print(label)
    for name, n in counts.items():
        print(f"  {name}: {n}")


def main() -> None:
    from sqlalchemy import text

    from backend.app.config import get_database_url
    from backend.app.domain.shared.settings import resolve_path
    from backend.app.repositories.db import SessionLocal, init_db

    url = get_database_url()
    print(f"Connecting: {_display_url(url)}")
    init_db()

    watch = CLEAR_TABLES + KEEP_TABLES
    with SessionLocal() as db:
        before = _table_counts(db, watch)
        _print_counts("Before:", before)

        dialect = db.get_bind().dialect.name
        if dialect == "mysql":
            db.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        try:
            for name in CLEAR_TABLES:
                if before.get(name, -1) < 0:
                    continue
                db.execute(text(f"DELETE FROM `{name}`"))
                print(f"  cleared: {name}")
        finally:
            if dialect == "mysql":
                db.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        db.commit()

        after = _table_counts(db, watch)
        _print_counts("After:", after)

    # Disk: planner sessions only
    sessions_root = resolve_path("data/planner_sessions")
    if sessions_root.exists():
        shutil.rmtree(sessions_root, ignore_errors=True)
        sessions_root.mkdir(parents=True, exist_ok=True)
        print(f"Cleared disk: {sessions_root}")
    else:
        print(f"No planner_sessions dir: {sessions_root}")

    # Sanity
    ok = True
    for name in CLEAR_TABLES:
        if after.get(name, 0) not in (0, -1):
            print(f"FAIL: {name} still has {after[name]} rows")
            ok = False
    for name in KEEP_TABLES:
        if before.get(name, 0) != after.get(name, -1):
            print(
                f"FAIL: {name} count changed {before.get(name)} -> {after.get(name)}"
            )
            ok = False
    if ok:
        print("OK: business cleared; shop_* + visual_asset_index preserved.")
    else:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
