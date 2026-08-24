"""Shared domain primitives (settings, LLM factories)."""

from backend.app.domain.shared.settings import (
    REPO_ROOT,
    Settings,
    load_settings,
    resolve_path,
)

__all__ = [
    "REPO_ROOT",
    "Settings",
    "load_settings",
    "resolve_path",
]
