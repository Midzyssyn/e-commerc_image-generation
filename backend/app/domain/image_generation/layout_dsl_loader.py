"""Load Layout DSL assets from config/style_dsl/layouts/ and user storage."""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.dto import LayoutAsset, layout_variant_label

BUILTIN_LAYOUTS_DIR = "config/style_dsl/layouts"
USER_LAYOUTS_DIR = "data/visual_assets/layouts"
USER_IMAGES_DIR = "data/visual_assets/images"
_ASSET_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_OPERATOR_ID_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_logger = logging.getLogger(__name__)

LAYOUT_ZH_SECTIONS: List[tuple[str, str]] = [
    ("layout", "版式"),
    ("product_zone", "产品区"),
    ("scene_zone", "场景区"),
    ("text_hierarchy", "文字层级"),
    ("visual_flow", "视觉动线"),
    ("other", "其他说明"),
]

LAYOUT_ZH_SECTION_HELP: Dict[str, str] = {
    "layout": "整体构图、分栏比例、左右/上下结构。",
    "product_zone": "产品位置、尺寸占比、摆放方式与机位。",
    "scene_zone": "人物或场景区域的布置与视角。",
    "text_hierarchy": "只描述文字区域位置与层级，不写具体商品文案。",
    "visual_flow": "视线引导顺序，如：标题→产品→场景。",
    "other": "留白、对比、禁止网格线等补充说明。",
}

_SECTION_LABELS_PATTERN = "|".join(re.escape(label) for _, label in LAYOUT_ZH_SECTIONS)
_SECTION_SPLIT_RE = re.compile(rf"({_SECTION_LABELS_PATTERN})[：:]\s*")


def parse_prompt_fragment_zh_sections(text: str) -> Dict[str, str]:
    """Split prompt_fragment_zh into labeled Chinese sections for Dashboard editing."""
    result = {key: "" for key, _ in LAYOUT_ZH_SECTIONS}
    source = (text or "").strip()
    if not source:
        return result

    matches = list(_SECTION_SPLIT_RE.finditer(source))
    if not matches:
        result["layout"] = source
        return result

    label_to_key = {label: key for key, label in LAYOUT_ZH_SECTIONS}
    for index, match in enumerate(matches):
        label = match.group(1)
        key = label_to_key.get(label)
        if not key:
            continue
        content_start = match.end()
        content_end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        result[key] = source[content_start:content_end].strip()
    return result


def compose_prompt_fragment_zh(sections: Dict[str, str]) -> str:
    """Join section fields back into a single prompt_fragment_zh string."""
    parts: List[str] = []
    for key, label in LAYOUT_ZH_SECTIONS:
        value = (sections.get(key) or "").strip()
        if value:
            parts.append(f"{label}：{value}")
    if not parts:
        raise ValueError("排版描述各小节不能全部为空")
    return "\n".join(parts)


def normalize_prompt_fragment_zh(text: str) -> str:
    """Reformat inline labeled sections to one line per label; pass through legacy text."""
    source = (text or "").strip()
    if not source or not _SECTION_SPLIT_RE.search(source):
        return source
    return compose_prompt_fragment_zh(parse_prompt_fragment_zh_sections(source))


def _builtin_root() -> Path:
    return resolve_path(BUILTIN_LAYOUTS_DIR)


def _normalize_operator_id(operator_id: Optional[str]) -> str:
    value = str(operator_id or "").strip().lower()
    if not value or not _OPERATOR_ID_RE.fullmatch(value):
        return ""
    return value


def legacy_user_layouts_root() -> Path:
    """Flat pre-isolation layouts directory (data/visual_assets/layouts/*.yaml)."""
    return resolve_path(USER_LAYOUTS_DIR)


def user_layouts_root(operator_id: Optional[str] = None) -> Path:
    """Per-operator user layouts root; empty operator_id returns legacy flat root."""
    root = resolve_path(USER_LAYOUTS_DIR)
    normalized = _normalize_operator_id(operator_id)
    if not normalized:
        return root
    return root / normalized


def user_images_root(operator_id: Optional[str] = None) -> Path:
    root = resolve_path(USER_IMAGES_DIR)
    normalized = _normalize_operator_id(operator_id)
    if not normalized:
        return root
    return root / normalized


def _parse_layout_asset(data: dict, source: str = "builtin") -> LayoutAsset:
    asset = LayoutAsset.from_dict(data)
    if not asset.source or asset.source == "builtin":
        asset.source = source
    if not asset.display_name:
        label = layout_variant_label(asset.layout_variant)
        asset.display_name = label or asset.asset_id
    return asset


def load_layout_asset_from_path(path: Path, source: str = "builtin") -> LayoutAsset:
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Invalid layout asset YAML: {path}")
    asset = _parse_layout_asset(data, source=source)
    if not asset.asset_id:
        asset.asset_id = path.stem
    return asset


def list_builtin_layout_assets() -> List[LayoutAsset]:
    root = _builtin_root()
    if not root.exists():
        return []
    assets: List[LayoutAsset] = []
    for path in sorted(root.glob("*.yaml")):
        try:
            assets.append(load_layout_asset_from_path(path, source="builtin"))
        except (OSError, ValueError, yaml.YAMLError):
            continue
    return assets


def list_user_layout_assets(operator_id: Optional[str] = None) -> List[LayoutAsset]:
    """List user layout assets for an operator. Without operator_id, returns empty (no shared pool)."""
    normalized = _normalize_operator_id(operator_id)
    if not normalized:
        return []
    root = user_layouts_root(normalized)
    if not root.exists():
        return []
    assets: List[LayoutAsset] = []
    for path in sorted(root.glob("*.yaml")):
        try:
            assets.append(load_layout_asset_from_path(path, source="user"))
        except (OSError, ValueError, yaml.YAMLError):
            continue
    return assets


def list_layout_assets(
    image_type: Optional[str] = None,
    tags: Optional[List[str]] = None,
    include_user: bool = True,
    operator_id: Optional[str] = None,
) -> List[LayoutAsset]:
    """Merge builtin + per-operator user layout assets with optional filters."""
    combined: List[LayoutAsset] = list_builtin_layout_assets()
    if include_user:
        combined.extend(list_user_layout_assets(operator_id))

    normalized_type = (image_type or "").strip().lower()
    normalized_tags = {t.strip().lower() for t in (tags or []) if t.strip()}

    filtered: List[LayoutAsset] = []
    for asset in combined:
        if normalized_type:
            types = {t.lower() for t in asset.image_types}
            if types and normalized_type not in types:
                continue
        if normalized_tags:
            asset_tags = {t.lower() for t in asset.tags}
            if not normalized_tags.intersection(asset_tags):
                continue
        filtered.append(asset)
    return filtered


def get_layout_asset(asset_id: str, operator_id: Optional[str] = None) -> LayoutAsset:
    normalized = (asset_id or "").strip()
    if not normalized:
        raise KeyError("asset_id is required")

    builtin_path = _builtin_root() / f"{normalized}.yaml"
    if builtin_path.exists():
        return load_layout_asset_from_path(builtin_path, source="builtin")

    op = _normalize_operator_id(operator_id)
    if op:
        user_path = user_layouts_root(op) / f"{normalized}.yaml"
        if user_path.exists():
            return load_layout_asset_from_path(user_path, source="user")

    for asset in list_layout_assets(include_user=True, operator_id=op or None):
        if asset.asset_id == normalized:
            return asset
    raise KeyError(f"Layout asset not found: {normalized}")


def migrate_legacy_layout_assets(operator_id: str) -> int:
    """Move flat layouts/*.yaml into layouts/{operator_id}/ when operator dir is empty.

    Returns number of YAML files moved. First operator to open the library inherits
    legacy global assets (single-machine upgrade path).
    """
    op = _normalize_operator_id(operator_id)
    if not op:
        return 0

    legacy_root = legacy_user_layouts_root()
    target_root = user_layouts_root(op)
    if target_root.exists() and any(target_root.glob("*.yaml")):
        return 0
    if not legacy_root.exists():
        return 0

    legacy_yamls = sorted(
        p for p in legacy_root.glob("*.yaml") if p.is_file() and p.parent == legacy_root
    )
    if not legacy_yamls:
        return 0

    target_root.mkdir(parents=True, exist_ok=True)
    images_target = user_images_root(op)
    images_target.mkdir(parents=True, exist_ok=True)
    legacy_images = resolve_path(USER_IMAGES_DIR)
    moved = 0

    for yaml_path in legacy_yamls:
        dest = target_root / yaml_path.name
        if dest.exists():
            continue
        try:
            asset = load_layout_asset_from_path(yaml_path, source="user")
        except (OSError, ValueError, yaml.YAMLError):
            shutil.move(str(yaml_path), str(dest))
            moved += 1
            continue

        new_refs: List[str] = []
        for ref in asset.reference_images:
            ref_path = Path(ref)
            if not ref_path.is_absolute():
                ref_path = resolve_path(ref)
            if ref_path.exists() and legacy_images in ref_path.parents:
                dest_img = images_target / ref_path.name
                if not dest_img.exists():
                    shutil.move(str(ref_path), str(dest_img))
                new_refs.append(str(dest_img.resolve()))
            else:
                new_refs.append(str(ref_path) if ref_path.exists() else ref)
        asset.reference_images = new_refs
        dest.write_text(
            yaml.dump(layout_asset_to_yaml_dict(asset), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        yaml_path.unlink(missing_ok=True)
        moved += 1

    _logger.info("Migrated %s legacy layout assets to operator %s", moved, op)
    return moved


def layout_asset_to_yaml_dict(asset: LayoutAsset) -> Dict[str, Any]:
    return asset.to_dict()


def layout_asset_to_yaml_text(asset: LayoutAsset) -> str:
    """Serialize LayoutAsset to YAML text for Dashboard editing."""
    return yaml.dump(layout_asset_to_yaml_dict(asset), allow_unicode=True, sort_keys=False)


def _validate_layout_asset(asset: LayoutAsset) -> None:
    asset_id = (asset.asset_id or "").strip()
    if not asset_id:
        raise ValueError("DSL 缺少 asset_id，请填写小写 snake_case 英文 ID")
    if not _ASSET_ID_RE.match(asset_id):
        raise ValueError(
            f"asset_id 格式无效：{asset_id!r}，须为小写 snake_case（如 user_grid_banner）"
        )
    if not (asset.prompt_fragment or "").strip() and not (asset.prompt_fragment_zh or "").strip():
        raise ValueError("prompt_fragment 与 prompt_fragment_zh 不能同时为空")


def assert_parsed_asset_id_unchanged(parsed_id: str, expected_id: str) -> None:
    """Reject asset_id changes when editing an existing user layout asset."""
    parsed = (parsed_id or "").strip()
    expected = (expected_id or "").strip()
    if parsed != expected:
        raise ValueError(f"不能修改 asset_id（当前资产应为 {expected!r}）")


def parse_layout_asset_yaml(yaml_text: str) -> LayoutAsset:
    """Parse and validate user-edited layout asset YAML from Dashboard."""
    text = (yaml_text or "").strip()
    if not text:
        raise ValueError("DSL 内容为空，请填写 YAML")

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML 解析失败：{exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("DSL 根节点必须是 YAML 对象（mapping）")

    asset = LayoutAsset.from_dict(data)
    asset.source = "user"
    if not asset.layout_variant:
        asset.layout_variant = asset.asset_id
    _validate_layout_asset(asset)
    return asset


def merge_layout_asset_form_fields(
    asset: LayoutAsset,
    *,
    display_name: str = "",
    image_types: Optional[List[str]] = None,
    tags: Optional[List[str]] = None,
) -> LayoutAsset:
    """Fill empty YAML fields from upload form values before save."""
    if not (asset.display_name or "").strip() and (display_name or "").strip():
        asset.display_name = display_name.strip()
    if not asset.image_types and image_types:
        asset.image_types = [str(t) for t in image_types if str(t).strip()]
    if not asset.tags and tags:
        asset.tags = [str(t) for t in tags if str(t).strip()]
    if not (asset.display_name or "").strip():
        asset.display_name = asset.asset_id
    return asset


def merge_user_layout_edits(
    existing: LayoutAsset,
    *,
    display_name: str = "",
    prompt_fragment_zh: str = "",
) -> LayoutAsset:
    """Apply Dashboard Chinese-form edits onto an existing layout asset."""
    merged = LayoutAsset(
        asset_id=existing.asset_id,
        display_name=existing.display_name,
        asset_type=existing.asset_type,
        version=existing.version,
        source=existing.source,
        image_types=list(existing.image_types),
        layout_variant=existing.layout_variant,
        tags=list(existing.tags),
        reference_images=list(existing.reference_images),
        rules=dict(existing.rules),
        prompt_fragment=existing.prompt_fragment,
        prompt_fragment_zh=existing.prompt_fragment_zh,
        structure_prompt_en=existing.structure_prompt_en,
        structure_prompt_zh=existing.structure_prompt_zh,
    )
    zh = (prompt_fragment_zh or "").strip()
    merged.prompt_fragment_zh = zh
    # Keep Structure Prompt ZH in sync with Dashboard layout prose edits.
    if zh:
        merged.structure_prompt_zh = zh
    normalized_name = (display_name or "").strip()
    if normalized_name:
        merged.display_name = normalized_name
    _validate_layout_asset(merged)
    return merged
