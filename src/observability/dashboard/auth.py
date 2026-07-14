"""Dashboard login gate: shared password + per-operator code."""

from __future__ import annotations

import os
import re
import secrets
from typing import Optional

import streamlit as st
import yaml

from src.core.settings import resolve_path

AUTH_CONFIG_PATH = resolve_path("config/dashboard_auth.yaml")
ENV_PASSWORD_KEY = "DASHBOARD_PASSWORD"

SESSION_AUTHENTICATED = "dashboard_authenticated"
SESSION_OPERATOR_ID = "operator_id"
SESSION_OPERATOR_DISPLAY = "operator_display"

_OPERATOR_ID_RE = re.compile(r"^[a-z0-9_-]{1,32}$")


def normalize_operator_id(raw: str) -> Optional[str]:
    """Normalize operator code; return None if invalid."""
    value = str(raw or "").strip().lower()
    if not value or not _OPERATOR_ID_RE.fullmatch(value):
        return None
    return value


def load_shared_password() -> str:
    """Prefer env DASHBOARD_PASSWORD; fall back to dashboard_auth.yaml."""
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


def is_authenticated() -> bool:
    return bool(st.session_state.get(SESSION_AUTHENTICATED)) and bool(
        st.session_state.get(SESSION_OPERATOR_ID)
    )


def current_operator_id() -> str:
    operator_id = str(st.session_state.get(SESSION_OPERATOR_ID) or "").strip()
    if not operator_id:
        raise RuntimeError("Dashboard operator_id is not set; login required")
    return operator_id


def logout() -> None:
    for key in (SESSION_AUTHENTICATED, SESSION_OPERATOR_ID, SESSION_OPERATOR_DISPLAY):
        st.session_state.pop(key, None)


def _render_sidebar_user() -> None:
    display = str(
        st.session_state.get(SESSION_OPERATOR_DISPLAY)
        or st.session_state.get(SESSION_OPERATOR_ID)
        or ""
    )
    with st.sidebar:
        st.caption(f"运营：{display}")
        if st.button("退出登录", key="btn_dashboard_logout", width="stretch"):
            logout()
            st.rerun()


_LOGIN_SCALE_CSS = """
<style>
section[data-testid="stMain"] h1 {
  font-size: 2.75rem !important;
  margin-bottom: 0.35rem !important;
}
section[data-testid="stMain"] [data-testid="stCaptionContainer"],
section[data-testid="stMain"] [data-testid="stCaption"] {
  font-size: 1.15rem !important;
  line-height: 1.55 !important;
}
section[data-testid="stMain"] div[data-testid="stForm"] {
  max-width: 720px;
  padding: 1.25rem 1.5rem !important;
}
section[data-testid="stMain"] div[data-testid="stForm"] label p {
  font-size: 1.15rem !important;
}
section[data-testid="stMain"] div[data-testid="stForm"] input {
  min-height: 3.25rem !important;
  font-size: 1.15rem !important;
}
section[data-testid="stMain"] div[data-testid="stForm"] .stButton > button {
  min-height: 3.25rem !important;
  font-size: 1.2rem !important;
  padding: 0.6rem 1.5rem !important;
}
section[data-testid="stMain"] [data-testid="stAlert"] {
  font-size: 1.05rem !important;
  max-width: 720px;
}
</style>
"""


def require_login() -> None:
    """Block Dashboard navigation until operator code + shared password succeed."""
    if is_authenticated():
        _render_sidebar_user()
        return

    st.markdown(_LOGIN_SCALE_CSS, unsafe_allow_html=True)
    st.title("Dashboard 登录")
    st.caption("请填写运营代号与共享密码。每人请固定使用同一代号，互不影响工作历史。")

    with st.form("dashboard_login_form"):
        operator_raw = st.text_input(
            "运营代号",
            placeholder="例如 zhangsan（字母/数字/_/-，最多 32 位）",
        )
        password = st.text_input("共享密码", type="password")
        submitted = st.form_submit_button("登录", type="primary")

    if submitted:
        operator_id = normalize_operator_id(operator_raw)
        if operator_id is None:
            st.error("运营代号无效：请使用 1–32 位小写字母、数字、下划线或连字符。")
        elif not verify_password(password):
            st.error("共享密码不正确。")
        else:
            st.session_state[SESSION_AUTHENTICATED] = True
            st.session_state[SESSION_OPERATOR_ID] = operator_id
            st.session_state[SESSION_OPERATOR_DISPLAY] = str(operator_raw or "").strip()
            st.rerun()

    st.stop()

