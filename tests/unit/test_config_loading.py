"""Tests for settings loading and validation."""

from __future__ import annotations

from pathlib import Path
import textwrap

import pytest

from backend.app.domain.shared.settings import SettingsError, load_settings


def _write_yaml(path: Path, content: str) -> None:
    path.write_text(textwrap.dedent(content).strip() + "\n", encoding="utf-8")


def _minimal_config(*, api_key: str = "test-key") -> str:
    # Avoid f-strings so placeholders like ${VAR} are not interpreted.
    return """
    llm:
      provider: openai
      model: gpt-4o-mini
      temperature: 0.0
      max_tokens: 1024
      api_key: "%s"
    vision_llm:
      enabled: true
      provider: openai
      model: qwen-vl-max
      max_image_size: 2048
      api_key: "%s"
    observability:
      log_level: INFO
      trace_enabled: false
      trace_file: ./logs/traces.jsonl
      structured_logging: true
    image_generation:
      provider: gpt_image
      model: gpt-image-2
      size: 1024x1024
      output_collection: product_generation
      api_key: "%s"
    """ % (api_key, api_key, api_key)


def test_load_settings_success(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.yaml"
    _write_yaml(settings_path, _minimal_config())

    settings = load_settings(settings_path)

    assert settings.llm.provider == "openai"
    assert settings.vision_llm.model == "qwen-vl-max"
    assert settings.vision_llm.timeout == 180.0
    assert settings.vision_llm.max_tokens is None
    assert settings.image_generation.provider == "gpt_image"
    assert settings.observability.log_level == "INFO"


def test_vision_timeout_and_max_tokens_from_yaml(tmp_path: Path) -> None:
    config = """
    llm:
      provider: openai
      model: gpt-4o-mini
      temperature: 0.0
      max_tokens: 1024
      api_key: "test-key"
    vision_llm:
      enabled: true
      provider: openai
      model: qwen-vl-max
      max_image_size: 1024
      timeout: 240
      max_tokens: 2048
      api_key: "test-key"
    observability:
      log_level: INFO
      trace_enabled: false
      trace_file: ./logs/traces.jsonl
      structured_logging: true
    image_generation:
      provider: gpt_image
      model: gpt-image-2
      size: 1024x1024
      output_collection: product_generation
      api_key: "test-key"
    """
    settings_path = tmp_path / "settings.yaml"
    _write_yaml(settings_path, config)
    settings = load_settings(settings_path)
    assert settings.vision_llm.timeout == 240.0
    assert settings.vision_llm.max_tokens == 2048
    assert settings.vision_llm.max_image_size == 1024


def test_missing_required_field_raises_error(tmp_path: Path) -> None:
    config = """
    llm:
      provider: openai
      model: gpt-4o-mini
      temperature: 0.0
      max_tokens: 1024
    observability:
      log_level: INFO
      trace_enabled: false
      trace_file: ./logs/traces.jsonl
      structured_logging: true
    image_generation:
      provider: gpt_image
      model: gpt-image-2
      size: 1024x1024
      output_collection: product_generation
    """
    settings_path = tmp_path / "settings.yaml"
    _write_yaml(settings_path, config)

    with pytest.raises(SettingsError, match="vision_llm"):
        load_settings(settings_path)


def test_resolve_env_placeholders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "resolved-from-env")
    settings_path = tmp_path / "settings.yaml"
    _write_yaml(settings_path, _minimal_config(api_key="${DEEPSEEK_API_KEY}"))

    settings = load_settings(settings_path)

    assert settings.llm.api_key == "resolved-from-env"
    assert settings.image_generation.api_key == "resolved-from-env"


def test_missing_env_placeholder_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_MISSING_SETTINGS_KEY", raising=False)
    settings_path = tmp_path / "settings.yaml"
    _write_yaml(settings_path, _minimal_config(api_key="${TEST_MISSING_SETTINGS_KEY}"))

    with pytest.raises(SettingsError, match="TEST_MISSING_SETTINGS_KEY"):
        load_settings(settings_path)


def test_vision_placeholder_api_key_raises(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.yaml"
    _write_yaml(settings_path, _minimal_config(api_key="sk-xxxx"))

    with pytest.raises(SettingsError, match="占位符"):
        load_settings(settings_path)
