#!/usr/bin/env python
"""Backfill generation_records wide table from normalized generation_* tables."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    from sqlalchemy import select

    from backend.app.config import get_database_url
    from backend.app.repositories.db import SessionLocal, engine, init_db
    from backend.app.repositories.generation_records import upsert_generation_record_from_normalized
    from backend.app.repositories.models import GenerationRun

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

    count = 0
    with SessionLocal() as db:
        run_ids = db.execute(select(GenerationRun.id)).scalars().all()
        for run_id in run_ids:
            if upsert_generation_record_from_normalized(db, str(run_id)):
                count += 1
        db.commit()

    with SessionLocal() as db:
        from sqlalchemy import text

        total = db.execute(text("SELECT COUNT(*) FROM generation_records")).scalar()
        with_prompts = db.execute(
            text(
                "SELECT COUNT(*) FROM generation_records "
                "WHERE prompts_json IS NOT NULL AND JSON_LENGTH(prompts_json) > 0"
            )
        ).scalar()
        with_images = db.execute(
            text(
                "SELECT COUNT(*) FROM generation_records "
                "WHERE images_json IS NOT NULL AND JSON_LENGTH(images_json) > 0"
            )
        ).scalar()

    print(f"Backfill complete: {count} runs processed")
    print(f"  generation_records total: {total}")
    print(f"  rows with prompts_json: {with_prompts}")
    print(f"  rows with images_json: {with_images}")


if __name__ == "__main__":
    main()
