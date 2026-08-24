"""Configuration loading and validation for the product image generation API."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Union

import yaml

_ENV_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

# ---------------------------------------------------------------------------
# Repo root & path resolution
# ---------------------------------------------------------------------------
# Anchored to this file: <repo>/backend/app/domain/shared/settings.py → parents[4]
REPO_ROOT: Path = Path(__file__).resolve().parents[4]

# Default absolute path to settings.yaml
DEFAULT_SETTINGS_PATH: Path = REPO_ROOT / "config" / "settings.yaml"


def resolve_path(relative: Union[str, Path]) -> Path:
    """Resolve a repo-relative path to an absolute path.

    If *relative* is already absolute it is returned as-is.  Otherwise
    it is resolved against :data:`REPO_ROOT`.
    """
    p = Path(relative)
    if p.is_absolute():
        return p
    return (REPO_ROOT / p).resolve()


class SettingsError(ValueError):
    """Raised when settings validation fails."""


def _require_mapping(data: Dict[str, Any], key: str, path: str) -> Dict[str, Any]:
    value = data.get(key)
    if value is None:
        raise SettingsError(f"Missing required field: {path}.{key}")
    if not isinstance(value, dict):
        raise SettingsError(f"Expected mapping for field: {path}.{key}")
    return value


def _require_value(data: Dict[str, Any], key: str, path: str) -> Any:
    if key not in data or data.get(key) is None:
        raise SettingsError(f"Missing required field: {path}.{key}")
    return data[key]


def _require_str(data: Dict[str, Any], key: str, path: str) -> str:
    value = _require_value(data, key, path)
    if not isinstance(value, str) or not value.strip():
        raise SettingsError(f"Expected non-empty string for field: {path}.{key}")
    return value


def _require_int(data: Dict[str, Any], key: str, path: str) -> int:
    value = _require_value(data, key, path)
    if not isinstance(value, int):
        raise SettingsError(f"Expected integer for field: {path}.{key}")
    return value


def _require_number(data: Dict[str, Any], key: str, path: str) -> float:
    value = _require_value(data, key, path)
    if not isinstance(value, (int, float)):
        raise SettingsError(f"Expected number for field: {path}.{key}")
    return float(value)


def _require_bool(data: Dict[str, Any], key: str, path: str) -> bool:
    value = _require_value(data, key, path)
    if not isinstance(value, bool):
        raise SettingsError(f"Expected boolean for field: {path}.{key}")
    return value


@dataclass(frozen=True)
class LLMSettings:
    provider: str
    model: str
    temperature: float
    max_tokens: int
    # Azure/OpenAI-specific optional fields
    api_key: Optional[str] = None
    api_version: Optional[str] = None
    azure_endpoint: Optional[str] = None
    deployment_name: Optional[str] = None
    # Ollama-specific optional fields
    base_url: Optional[str] = None


@dataclass(frozen=True)
class ObservabilitySettings:
    log_level: str
    trace_enabled: bool
    trace_file: str
    structured_logging: bool


@dataclass(frozen=True)
class VisionLLMSettings:
    enabled: bool
    provider: str
    model: str
    max_image_size: int
    vlm_max_concurrency: int = 3
    timeout: float = 180.0
    max_tokens: Optional[int] = None
    api_key: Optional[str] = None
    api_version: Optional[str] = None
    azure_endpoint: Optional[str] = None
    deployment_name: Optional[str] = None
    base_url: Optional[str] = None


@dataclass(frozen=True)
class ImageGenerationSettings:
    provider: str
    model: str
    size: str
    output_collection: str
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    edit_model: Optional[str] = None  # 参考图编辑生图模型，dall-e-3 不支持 edits 时用 dall-e-2
    quality: Optional[str] = None  # gpt-image: low | medium | high | auto
    max_concurrency: int = 2
    seedream_min_pixels: int = 3_686_400
    watermark: bool = False
    thinking_mode: bool = True
    n: int = 1
    reference_strength: Optional[float] = None  # Seedream 图生图主体保真 0~1
    guidance_scale: Optional[float] = None  # Seedream CFG 1~16
    seed: Optional[int] = None  # 可选复现种子；有值才下发


@dataclass(frozen=True)
class Settings:
    llm: LLMSettings
    observability: ObservabilitySettings
    vision_llm: VisionLLMSettings
    image_generation: ImageGenerationSettings

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Settings":
        if not isinstance(data, dict):
            raise SettingsError("Settings root must be a mapping")

        llm = _require_mapping(data, "llm", "settings")
        observability = _require_mapping(data, "observability", "settings")
        vision_llm = _require_mapping(data, "vision_llm", "settings")
        image_gen = _require_mapping(data, "image_generation", "settings")

        raw_concurrency = int(image_gen.get("max_concurrency", 3))
        max_concurrency = max(1, min(raw_concurrency, 10))
        raw_n = int(image_gen.get("n", 1))
        raw_ref_strength = image_gen.get("reference_strength")
        reference_strength = (
            float(raw_ref_strength) if raw_ref_strength is not None else None
        )
        raw_guidance = image_gen.get("guidance_scale")
        guidance_scale = float(raw_guidance) if raw_guidance is not None else None
        raw_seed = image_gen.get("seed")
        seed = int(raw_seed) if raw_seed is not None and str(raw_seed).strip() != "" else None
        raw_quality = image_gen.get("quality")
        quality = str(raw_quality).strip() if raw_quality is not None else None
        if quality == "":
            quality = None

        raw_vlm_concurrency = int(vision_llm.get("vlm_max_concurrency", 3))
        vlm_max_concurrency = max(1, min(raw_vlm_concurrency, 10))
        raw_vlm_timeout = vision_llm.get("timeout", 180)
        vlm_timeout = max(30.0, min(float(raw_vlm_timeout), 600.0))
        raw_vision_max_tokens = vision_llm.get("max_tokens")
        vision_max_tokens = (
            int(raw_vision_max_tokens)
            if raw_vision_max_tokens is not None and str(raw_vision_max_tokens).strip() != ""
            else None
        )

        return cls(
            llm=LLMSettings(
                provider=_require_str(llm, "provider", "llm"),
                model=_require_str(llm, "model", "llm"),
                temperature=_require_number(llm, "temperature", "llm"),
                max_tokens=_require_int(llm, "max_tokens", "llm"),
                api_key=llm.get("api_key"),
                api_version=llm.get("api_version"),
                azure_endpoint=llm.get("azure_endpoint"),
                deployment_name=llm.get("deployment_name"),
                base_url=llm.get("base_url"),
            ),
            observability=ObservabilitySettings(
                log_level=_require_str(observability, "log_level", "observability"),
                trace_enabled=_require_bool(observability, "trace_enabled", "observability"),
                trace_file=_require_str(observability, "trace_file", "observability"),
                structured_logging=_require_bool(
                    observability, "structured_logging", "observability"
                ),
            ),
            vision_llm=VisionLLMSettings(
                enabled=_require_bool(vision_llm, "enabled", "vision_llm"),
                provider=_require_str(vision_llm, "provider", "vision_llm"),
                model=_require_str(vision_llm, "model", "vision_llm"),
                max_image_size=_require_int(vision_llm, "max_image_size", "vision_llm"),
                vlm_max_concurrency=vlm_max_concurrency,
                timeout=vlm_timeout,
                max_tokens=vision_max_tokens,
                api_key=vision_llm.get("api_key"),
                api_version=vision_llm.get("api_version"),
                azure_endpoint=vision_llm.get("azure_endpoint"),
                deployment_name=vision_llm.get("deployment_name"),
                base_url=vision_llm.get("base_url"),
            ),
            image_generation=ImageGenerationSettings(
                provider=_require_str(image_gen, "provider", "image_generation"),
                model=_require_str(image_gen, "model", "image_generation"),
                size=_require_str(image_gen, "size", "image_generation"),
                output_collection=_require_str(
                    image_gen, "output_collection", "image_generation"
                ),
                api_key=image_gen.get("api_key"),
                base_url=image_gen.get("base_url"),
                edit_model=image_gen.get("edit_model"),
                quality=quality,
                max_concurrency=max_concurrency,
                seedream_min_pixels=int(image_gen.get("seedream_min_pixels", 3_686_400)),
                watermark=bool(image_gen.get("watermark", False)),
                thinking_mode=bool(image_gen.get("thinking_mode", True)),
                n=max(1, min(raw_n, 4)),
                reference_strength=reference_strength,
                guidance_scale=guidance_scale,
                seed=seed,
            ),
        )


def get_image_generation_settings(settings: Settings) -> Optional[ImageGenerationSettings]:
    """Safely read image_generation config (tolerates stale Settings instances)."""
    return getattr(settings, "image_generation", None)


def resolve_vlm_max_concurrency(settings: Settings) -> int:
    """Read vision_llm.vlm_max_concurrency (default 3, clamped 1–10)."""
    vision_cfg = getattr(settings, "vision_llm", None)
    if not vision_cfg:
        return 3
    value = getattr(vision_cfg, "vlm_max_concurrency", 3)
    return max(1, min(int(value), 10))


_PLACEHOLDER_API_KEYS = frozenset(
    {
        "sk-xxxx",
        "xxxx",
        "your_key",
        "change_me",
        "changeme",
        "<your_key_here>",
        "your-api-key",
    }
)


def _is_placeholder_api_key(value: Optional[str]) -> bool:
    """Return True when *value* looks like an unset example/placeholder key."""
    if value is None:
        return False
    normalized = value.strip().strip('"').strip("'")
    if not normalized:
        return True
    lowered = normalized.lower()
    if lowered in _PLACEHOLDER_API_KEYS:
        return True
    if "xxxx" in lowered:
        return True
    if lowered.startswith("your_") or lowered.startswith("<your"):
        return True
    return False


def validate_settings(settings: Settings) -> None:
    """Validate settings and raise SettingsError if invalid."""

    if not settings.llm.provider:
        raise SettingsError("Missing required field: llm.provider")
    if not settings.vision_llm.provider:
        raise SettingsError("Missing required field: vision_llm.provider")
    if not settings.image_generation.provider:
        raise SettingsError("Missing required field: image_generation.provider")
    if not settings.observability.log_level:
        raise SettingsError("Missing required field: observability.log_level")
    if settings.vision_llm.enabled and _is_placeholder_api_key(settings.vision_llm.api_key):
        raise SettingsError(
            "vision_llm.api_key 仍是占位符（如 sk-xxxx）。"
            "请在仓库根目录 .env 填写真实的 DASHSCOPE_API_KEY（百炼/Model Studio），"
            "并确保该 Key 与 vision_llm.base_url 属于同一区域/工作空间后重启服务。"
        )


def _load_env_file() -> None:
    """Load repo-root .env into os.environ without overriding existing vars."""
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path, override=False)
    except ImportError:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def _resolve_env_string(value: str) -> str:
    """Replace ``${VAR}`` placeholders in *value* using ``os.environ``."""

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in os.environ:
            raise SettingsError(
                f"Environment variable '{name}' is not set "
                f"(referenced as ${{{name}}} in settings)"
            )
        return os.environ[name]

    return _ENV_PLACEHOLDER_RE.sub(_replace, value)


def _resolve_env_placeholders(data: Any) -> Any:
    """Recursively resolve ``${VAR}`` placeholders in a YAML-loaded structure."""
    if isinstance(data, dict):
        return {key: _resolve_env_placeholders(value) for key, value in data.items()}
    if isinstance(data, list):
        return [_resolve_env_placeholders(item) for item in data]
    if isinstance(data, str):
        return _resolve_env_string(data)
    return data


def load_settings(path: str | Path | None = None) -> Settings:
    """Load settings from a YAML file and validate required fields.

    Args:
        path: Path to settings YAML.  Defaults to
            ``<repo>/config/settings.yaml`` (absolute, CWD-independent).
    """
    _load_env_file()
    settings_path = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    if not settings_path.is_absolute():
        settings_path = resolve_path(settings_path)
    if not settings_path.exists():
        raise SettingsError(f"Settings file not found: {settings_path}")

    with settings_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)

    data = _resolve_env_placeholders(data or {})
    settings = Settings.from_dict(data)
    validate_settings(settings)
    return settings
