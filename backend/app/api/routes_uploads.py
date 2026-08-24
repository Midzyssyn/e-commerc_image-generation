"""Upload reference images for image generation."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, UploadFile

from backend.app.domain.shared.settings import REPO_ROOT

router = APIRouter(prefix="/uploads", tags=["uploads"])

UPLOAD_ROOT = REPO_ROOT / "data" / "uploads"


@router.post("/image")
async def upload_image(file: UploadFile = File(...)) -> dict:
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "upload.bin").suffix or ".bin"
    name = f"{uuid.uuid4().hex}{suffix}"
    dest = UPLOAD_ROOT / name
    content = await file.read()
    dest.write_bytes(content)
    return {
        "path": str(dest.resolve()),
        "filename": file.filename,
        "bytes": len(content),
    }
