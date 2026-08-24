"""Shared password + per-operator code (Dashboard-compatible, no Streamlit)."""

from __future__ import annotations

import os
import re
import secrets
from typing import Optional

import yaml

from backend.app.domain.shared.settings import resolve_path

AUTH_CONFIG_PATH = resolve_path("config/dashboard_auth.yaml")
ENV_PASSWORD_KEY = "DASHBOARD_PASSWORD"
_OPERATOR_ID_RE = re.compile(r"^[a-z0-9_-]{1,32}$")


def normalize_operator_id(raw: str) -> Optional[str]:
    value = str(raw or "").strip().lower()
    if not value or not _OPERATOR_ID_RE.fullmatch(value):
        return None
    return value


def load_shared_password() -> str:
    env_value = os.environ.get(ENV_PASSWORD_KEY)
    if env_value is not None and str(env_value) != "":
        return str(env_value)
    if not AUTH_CONFIG_PATH.is_file():
        return ""
    try:
        data = yaml.safe_load(AUTH_CONFIG_PATH.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ""
    return str(data.get("shared_password") or "")


def verify_password(password: str) -> bool:
    expected = load_shared_password()
    if not expected:
        return False
    return secrets.compare_digest(str(password or ""), expected)


def authenticate(operator_id: str, password: str) -> str:
    """Return normalized operator_id or raise ValueError."""
    op = normalize_operator_id(operator_id)
    if not op:
        raise ValueError("运营码无效：仅小写字母/数字/_/-，长度 1–32")
    if not verify_password(password):
        raise ValueError("密码错误")
    return op
