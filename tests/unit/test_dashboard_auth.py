"""Unit tests for Dashboard login helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.observability.dashboard import auth


class TestNormalizeOperatorId:
    def test_accepts_lowercase_alnum_and_separators(self) -> None:
        assert auth.normalize_operator_id("Alice_01") == "alice_01"
        assert auth.normalize_operator_id("  bob-2  ") == "bob-2"

    def test_rejects_invalid(self) -> None:
        assert auth.normalize_operator_id("") is None
        assert auth.normalize_operator_id("bad space") is None
        assert auth.normalize_operator_id("中文") is None
        assert auth.normalize_operator_id("x" * 33) is None


class TestSharedPassword:
    def test_env_overrides_yaml(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cfg = tmp_path / "dashboard_auth.yaml"
        cfg.write_text('shared_password: "from-yaml"\n', encoding="utf-8")
        monkeypatch.setattr(auth, "AUTH_CONFIG_PATH", cfg)
        monkeypatch.setenv(auth.ENV_PASSWORD_KEY, "from-env")
        assert auth.load_shared_password() == "from-env"
        assert auth.verify_password("from-env") is True
        assert auth.verify_password("from-yaml") is False

    def test_yaml_password_used_when_env_absent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cfg = tmp_path / "dashboard_auth.yaml"
        cfg.write_text('shared_password: "yaml-secret"\n', encoding="utf-8")
        monkeypatch.setattr(auth, "AUTH_CONFIG_PATH", cfg)
        monkeypatch.delenv(auth.ENV_PASSWORD_KEY, raising=False)
        assert auth.verify_password("yaml-secret") is True
        assert auth.verify_password("wrong") is False
