"""Load Amazon marketplace site definitions for on-image copy language."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

import yaml

from backend.app.domain.shared.settings import resolve_path

MARKETPLACES_PATH = "config/marketplaces.yaml"


@dataclass(frozen=True)
class MarketplaceConfig:
    site_id: str
    display_name: str
    language_code: str
    language_name: str
    on_image_copy_language: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "site_id": self.site_id,
            "display_name": self.display_name,
            "language_code": self.language_code,
            "language_name": self.language_name,
            "on_image_copy_language": self.on_image_copy_language,
        }


def _marketplaces_path() -> Path:
    return resolve_path(MARKETPLACES_PATH)


def _parse_marketplace(data: dict) -> MarketplaceConfig:
    return MarketplaceConfig(
        site_id=str(data.get("site_id") or ""),
        display_name=str(data.get("display_name") or data.get("site_id") or ""),
        language_code=str(data.get("language_code") or "en"),
        language_name=str(data.get("language_name") or "英语"),
        on_image_copy_language=str(data.get("on_image_copy_language") or "English"),
    )


@lru_cache(maxsize=1)
def _load_marketplace_data() -> tuple[str, Dict[str, MarketplaceConfig], List[MarketplaceConfig]]:
    path = _marketplaces_path()
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    default_site_id = str(raw.get("default_site_id") or "amazon_us")
    entries = raw.get("marketplaces") or []
    by_id: Dict[str, MarketplaceConfig] = {}
    ordered: List[MarketplaceConfig] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        config = _parse_marketplace(item)
        if not config.site_id:
            continue
        by_id[config.site_id] = config
        ordered.append(config)

    if default_site_id not in by_id and ordered:
        default_site_id = ordered[0].site_id

    return default_site_id, by_id, ordered


def default_marketplace_site_id() -> str:
    default_site_id, _, _ = _load_marketplace_data()
    return default_site_id


def list_marketplaces() -> List[MarketplaceConfig]:
    _, _, ordered = _load_marketplace_data()
    return list(ordered)


def get_marketplace(site_id: str) -> MarketplaceConfig:
    normalized = (site_id or "").strip()
    _, by_id, ordered = _load_marketplace_data()
    if normalized in by_id:
        return by_id[normalized]
    default_id = default_marketplace_site_id()
    if default_id in by_id:
        return by_id[default_id]
    if ordered:
        return ordered[0]
    return MarketplaceConfig(
        site_id="amazon_us",
        display_name="亚马逊美国站",
        language_code="en",
        language_name="英语",
        on_image_copy_language="English",
    )


def resolve_on_image_language(site_id: str) -> str:
    return get_marketplace(site_id).on_image_copy_language
