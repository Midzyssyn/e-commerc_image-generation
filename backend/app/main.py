"""FastAPI entrypoint."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Ensure repo root on sys.path for `backend.*`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.api.errors import unhandled_exception_handler
from backend.app.api.routes_auth import router as auth_router
from backend.app.api.routes_catalog import router as catalog_router
from backend.app.api.routes_health import router as health_router
from backend.app.api.routes_image import pipeline_router as image_pipeline_router
from backend.app.api.routes_image import router as image_steps_router
from backend.app.api.routes_image_sessions import router as image_sessions_router
from backend.app.api.routes_jobs import router as jobs_router
from backend.app.api.routes_layout_assets import router as layout_assets_router
from backend.app.api.routes_shop_layouts import router as shop_layouts_router
from backend.app.api.routes_uploads import router as uploads_router
from backend.app.config import get_api_prefix, get_cors_origins
from backend.app.repositories.db import init_db

API_PREFIX = get_api_prefix()



def _ensure_media_dirs() -> dict[str, Path]:
    images = _REPO_ROOT / "data" / "images"
    uploads = _REPO_ROOT / "data" / "uploads"
    sessions = _REPO_ROOT / "data" / "planner_sessions"
    style_refs = _REPO_ROOT / "data" / "style_references"
    for path in (images, uploads, sessions, style_refs):
        path.mkdir(parents=True, exist_ok=True)
    return {
        "images": images,
        "uploads": uploads,
        "sessions": sessions,
        "style_refs": style_refs,
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    _ensure_media_dirs()
    yield


app = FastAPI(
    title="Product Image Generation API",
    description=(
        "Primary backend for the React product-image workbench. "
        "Domain lives under backend.app.domain; session flow: plan → confirm → generate_images."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(Exception, unhandled_exception_handler)

app.include_router(health_router)
app.include_router(health_router, prefix=API_PREFIX)
app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(catalog_router, prefix=API_PREFIX)
app.include_router(image_steps_router, prefix=API_PREFIX)
app.include_router(image_pipeline_router, prefix=API_PREFIX)
app.include_router(image_sessions_router, prefix=API_PREFIX)
app.include_router(shop_layouts_router, prefix=API_PREFIX)
app.include_router(layout_assets_router, prefix=API_PREFIX)
app.include_router(jobs_router, prefix=API_PREFIX)
app.include_router(uploads_router, prefix=API_PREFIX)

_media = _ensure_media_dirs()
app.mount("/media/images", StaticFiles(directory=str(_media["images"])), name="media-images")
app.mount("/media/uploads", StaticFiles(directory=str(_media["uploads"])), name="media-uploads")
app.mount("/media/sessions", StaticFiles(directory=str(_media["sessions"])), name="media-sessions")
app.mount(
    "/media/style-references",
    StaticFiles(directory=str(_media["style_refs"])),
    name="media-style-refs",
)


def run() -> None:
    import uvicorn

    uvicorn.run(
        "backend.app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )


if __name__ == "__main__":
    run()
