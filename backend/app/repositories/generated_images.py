"""Helpers for generated_images table dual-write."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app.repositories.models import GeneratedImage


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def replace_generated_images_for_session(
    session: Session,
    *,
    session_id: str,
    operator_id: str,
    snapshot: dict[str, Any],
    job_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> int:
    """Replace generated_images rows for a planner session from snapshot data.

    When run_id is set, rows are tagged with that generation run. Rows belonging
    to *other* runs for the same session are left intact; only untagged / same-run
    session rows are replaced when run_id is None (legacy session save path).
    """
    owner = str(operator_id or "").strip()
    resolved_job = job_id or str(snapshot.get("last_job_id") or "").strip() or None
    resolved_run = run_id or str(snapshot.get("last_run_id") or "").strip() or None

    if resolved_run:
        session.execute(delete(GeneratedImage).where(GeneratedImage.run_id == resolved_run))
    else:
        session.execute(
            delete(GeneratedImage).where(
                GeneratedImage.session_id == session_id,
                GeneratedImage.run_id.is_(None),
            )
        )

    rows = 0
    generated = snapshot.get("generated") or []
    if isinstance(generated, list) and generated:
        for entry in generated:
            if not isinstance(entry, dict):
                continue
            path = str(
                entry.get("path")
                or entry.get("file_path")
                or entry.get("storage_path")
                or ""
            ).strip()
            if not path:
                continue
            try:
                variant = int(entry.get("variant_index", 0) or 0)
            except (TypeError, ValueError):
                variant = 0
            try:
                batch = int(entry.get("batch_index", 0) or 0)
            except (TypeError, ValueError):
                batch = 0
            session.add(
                GeneratedImage(
                    session_id=session_id,
                    run_id=resolved_run,
                    job_id=resolved_job,
                    operator_id=owner,
                    image_type=str(entry.get("image_type") or "").strip(),
                    variant_index=variant,
                    batch_index=batch,
                    storage_path=path,
                    media_url=str(entry.get("media_url") or "").strip(),
                    created_at=_utcnow(),
                )
            )
            rows += 1
        return rows

    mode_state = snapshot.get("mode_state") or {}
    product_gen = mode_state.get("product_image_generated") or {}
    if not isinstance(product_gen, dict):
        return 0

    for image_type, slots in product_gen.items():
        if not isinstance(slots, dict):
            continue
        for variant_key, item in slots.items():
            if not isinstance(item, dict):
                continue
            path = str(item.get("file_path") or item.get("path") or "").strip()
            if not path:
                continue
            try:
                variant = int(item.get("variant_index", variant_key))
            except (TypeError, ValueError):
                try:
                    variant = int(variant_key)
                except (TypeError, ValueError):
                    variant = 0
            session.add(
                GeneratedImage(
                    session_id=session_id,
                    run_id=resolved_run,
                    job_id=resolved_job,
                    operator_id=owner,
                    image_type=str(image_type),
                    variant_index=variant,
                    batch_index=0,
                    storage_path=path,
                    media_url=str(item.get("media_url") or "").strip(),
                    created_at=_utcnow(),
                )
            )
            rows += 1
    return rows
