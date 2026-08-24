"""Load provider capability profiles from YAML and match against runtime settings."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from backend.app.domain.shared.settings import Settings, get_image_generation_settings, resolve_path

PROVIDER_CAPABILITIES_PATH = "config/provider_capabilities.yaml"

DEFAULT_MIN_PIXELS = 3_686_400
DEFAULT_MAX_PIXELS = 4096 * 4096
DEFAULT_MAX_SIDE = 4096
DEFAULT_ALIGN_STEP = 8


@dataclass(frozen=True)
class ProviderCapability:
    provider_id: str
    profile_id: str
    model_patterns: Tuple[str, ...]
    min_pixels: int = DEFAULT_MIN_PIXELS
    max_pixels: int = DEFAULT_MAX_PIXELS
    max_side: int = DEFAULT_MAX_SIDE
    align_step: int = DEFAULT_ALIGN_STEP
    discrete_sizes: Tuple[str, ...] = ()
    supported_ratios: Tuple[str, ...] = ()
    size_param_format: str = "WxH"
    supports_multi_reference: bool = True
    supports_edit_endpoint: bool = True

    def effective_min_pixels(self, settings: Optional[Settings] = None) -> int:
        """YAML min_pixels; seedream_min_pixels override applies only to seedream profile."""
        if settings is None or self.profile_id != "seedream":
            return self.min_pixels
        img_cfg = get_image_generation_settings(settings)
        if img_cfg is None:
            return self.min_pixels
        override = getattr(img_cfg, "seedream_min_pixels", None)
        if isinstance(override, int) and override > 0:
            return override
        return self.min_pixels


def _parse_profile(provider_id: str, profile_id: str, raw: Dict[str, Any]) -> ProviderCapability:
    models = raw.get("models") or []
    if isinstance(models, str):
        models = [models]
    discrete = raw.get("discrete_sizes") or []
    ratios = raw.get("supported_ratios") or []
    return ProviderCapability(
        provider_id=provider_id,
        profile_id=profile_id,
        model_patterns=tuple(str(m).strip() for m in models if str(m).strip()),
        min_pixels=int(raw.get("min_pixels") or DEFAULT_MIN_PIXELS),
        max_pixels=int(raw.get("max_pixels") or DEFAULT_MAX_PIXELS),
        max_side=int(raw.get("max_side") or DEFAULT_MAX_SIDE),
        align_step=int(raw.get("align_step") or DEFAULT_ALIGN_STEP),
        discrete_sizes=tuple(str(s).strip().lower() for s in discrete if str(s).strip()),
        supported_ratios=tuple(str(r).strip() for r in ratios if str(r).strip()),
        size_param_format=str(raw.get("size_param_format") or "WxH"),
        supports_multi_reference=bool(raw.get("supports_multi_reference", True)),
        supports_edit_endpoint=bool(raw.get("supports_edit_endpoint", True)),
    )


def _load_capability_entries(path: Optional[Path] = None) -> List[ProviderCapability]:
    cfg_path = path or resolve_path(PROVIDER_CAPABILITIES_PATH)
    if not cfg_path.is_file():
        return [_default_seedream_capability()]

    with cfg_path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    entries: List[ProviderCapability] = []
    providers = data.get("providers") or {}
    if not isinstance(providers, dict):
        return [_default_seedream_capability()]

    for provider_id, profiles in providers.items():
        if not isinstance(profiles, dict):
            continue
        for profile_id, raw in profiles.items():
            if not isinstance(raw, dict):
                continue
            entries.append(_parse_profile(str(provider_id), str(profile_id), raw))

    return entries or [_default_seedream_capability()]


def _default_seedream_capability() -> ProviderCapability:
    return ProviderCapability(
        provider_id="gpt_image",
        profile_id="seedream",
        model_patterns=("doubao-seedream-*", "seedream*", "doubao-*"),
        min_pixels=DEFAULT_MIN_PIXELS,
        max_pixels=DEFAULT_MAX_PIXELS,
        max_side=DEFAULT_MAX_SIDE,
        align_step=DEFAULT_ALIGN_STEP,
    )


def _model_matches(model: str, patterns: Tuple[str, ...]) -> bool:
    normalized = (model or "").strip().lower()
    if not normalized:
        return False
    for pattern in patterns:
        if fnmatch.fnmatch(normalized, pattern.lower()):
            return True
    return False


def resolve_capability(
    settings: Optional[Settings] = None,
    *,
    provider_id: Optional[str] = None,
    model: Optional[str] = None,
    config_path: Optional[Path] = None,
) -> ProviderCapability:
    """Match capability profile from settings or explicit provider/model."""
    entries = _load_capability_entries(config_path)

    resolved_provider = provider_id or ""
    resolved_model = model or ""
    if settings is not None:
        img_cfg = get_image_generation_settings(settings)
        if img_cfg is not None:
            resolved_provider = resolved_provider or str(img_cfg.provider or "")
            resolved_model = resolved_model or str(img_cfg.model or "")

    provider_key = resolved_provider.strip().lower()
    model_key = resolved_model.strip()

    scoped = [e for e in entries if e.provider_id.lower() == provider_key] if provider_key else entries
    search_pool = scoped or entries

    for entry in search_pool:
        if entry.model_patterns and _model_matches(model_key, entry.model_patterns):
            return entry

    if search_pool:
        return search_pool[0]
    return _default_seedream_capability()
