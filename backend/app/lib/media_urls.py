"""Map absolute filesystem paths under data/images to /media URLs."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from backend.app.domain.shared.settings import REPO_ROOT

IMAGES_ROOT = (REPO_ROOT / "data" / "images").resolve()
UPLOADS_ROOT = (REPO_ROOT / "data" / "uploads").resolve()
SESSIONS_ROOT = (REPO_ROOT / "data" / "planner_sessions").resolve()
STYLE_REFS_ROOT = (REPO_ROOT / "data" / "style_references").resolve()


def path_to_media_url(path: str | Path | None) -> Optional[str]:
    if not path:
        return None
    try:
        resolved = Path(path).resolve()
    except OSError:
        return None
    if not resolved.is_file() and not resolved.exists():
        # Still map if under known roots (file may appear after generate)
        pass
    for root, prefix in (
        (IMAGES_ROOT, "/media/images"),
        (UPLOADS_ROOT, "/media/uploads"),
        (SESSIONS_ROOT, "/media/sessions"),
        (STYLE_REFS_ROOT, "/media/style-references"),
    ):
        try:
            rel = resolved.relative_to(root)
            return f"{prefix}/{rel.as_posix()}"
        except ValueError:
            continue
    return None
