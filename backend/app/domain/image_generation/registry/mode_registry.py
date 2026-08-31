"""Image generation mode registry: main_image vs Amazon A+ content."""

from __future__ import annotations

from typing import Dict, Literal, Tuple

from backend.app.domain.image_generation.dto import DEFAULT_IMAGE_TYPES, IMAGE_TYPE_LABELS, IMAGES_PER_TYPE

ImageGenerationMode = Literal["main_image", "aplus"]

APLUS_IMAGE_TYPE_LABELS: Dict[str, str] = {
    "aplus_brand_story": "品牌故事",
    "aplus_selling_points": "产品卖点",
    "aplus_product_details": "产品细节",
    "aplus_advantage_comparison": "优势对比",
    "aplus_usage_scene": "产品场景",
    "aplus_operation_steps": "操作步骤",
}

APLUS_IMAGE_TYPES: Tuple[str, ...] = tuple(APLUS_IMAGE_TYPE_LABELS.keys())

MODE_CONFIG: Dict[str, Dict[str, str | Tuple[str, ...] | Dict[str, str]]] = {
    "main_image": {
        "image_types": DEFAULT_IMAGE_TYPES,
        "labels": IMAGE_TYPE_LABELS,
        "defaults_yaml": "_defaults.yaml",
        "output_collection": "product_generation",
        "creative_prompt": "config/prompts/creative_planning.txt",
        "task_label": "Generate Amazon Product Images",
    },
    "aplus": {
        "image_types": APLUS_IMAGE_TYPES,
        "labels": APLUS_IMAGE_TYPE_LABELS,
        "defaults_yaml": "_aplus_defaults.yaml",
        "output_collection": "aplus_generation",
        "creative_prompt": "config/prompts/creative_planning_aplus.txt",
        "task_label": "Generate Amazon A+ Content Images",
        "default_size_profiles_path": "config/aplus_size_profiles.yaml",
    },
}


def normalize_generation_mode(mode: str | None) -> ImageGenerationMode:
    normalized = (mode or "").strip().lower()
    if normalized == "aplus":
        return "aplus"
    return "main_image"


def get_mode_config(mode: str | None) -> Dict[str, str | Tuple[str, ...] | Dict[str, str]]:
    return MODE_CONFIG[normalize_generation_mode(mode)]


def image_types_for_mode(mode: str | None) -> Tuple[str, ...]:
    cfg = get_mode_config(mode)
    types = cfg["image_types"]
    assert isinstance(types, tuple)
    return types


# Reserved for modes that exclude some image types from shop layout packs.
_LAYOUT_PACK_EXCLUDED: Dict[str, Tuple[str, ...]] = {
    "main_image": (),
    "aplus": (),
}


def layout_pack_image_types_for_mode(mode: str | None) -> Tuple[str, ...]:
    """Image types that require a shop layout template for the given mode."""
    normalized = normalize_generation_mode(mode)
    excluded = set(_LAYOUT_PACK_EXCLUDED.get(normalized, ()))
    return tuple(t for t in image_types_for_mode(normalized) if t not in excluded)


def is_layout_pack_slot(image_type: str, mode: str | None = None) -> bool:
    """True when this image_type uses a shop layout template in the given mode."""
    return str(image_type or "").strip() in set(layout_pack_image_types_for_mode(mode))


def labels_for_mode(mode: str | None) -> Dict[str, str]:
    cfg = get_mode_config(mode)
    labels = cfg["labels"]
    assert isinstance(labels, dict)
    return labels


def label_for_image_type(image_type: str, mode: str | None = None) -> str:
    labels = labels_for_mode(mode)
    return labels.get(image_type, image_type)


def output_collection_for_mode(mode: str | None) -> str:
    cfg = get_mode_config(mode)
    collection = cfg["output_collection"]
    assert isinstance(collection, str)
    return collection


def creative_prompt_path_for_mode(mode: str | None) -> str:
    cfg = get_mode_config(mode)
    path = cfg["creative_prompt"]
    assert isinstance(path, str)
    return path


def defaults_yaml_for_mode(mode: str | None) -> str:
    cfg = get_mode_config(mode)
    name = cfg["defaults_yaml"]
    assert isinstance(name, str)
    return name


def task_label_for_mode(mode: str | None) -> str:
    cfg = get_mode_config(mode)
    label = cfg["task_label"]
    assert isinstance(label, str)
    return label


def default_size_profiles_path_for_mode(mode: str | None) -> str:
    cfg = get_mode_config(mode)
    path = cfg.get("default_size_profiles_path", "")
    return str(path) if path else ""


def images_per_type_for_mode(
    mode: str | None,
    size_profile_count: int | None = None,
) -> int:
    if normalize_generation_mode(mode) == "aplus":
        if size_profile_count is not None and size_profile_count > 0:
            return size_profile_count
        from backend.app.domain.image_generation.size.size_profile_loader import (
            EXPECTED_APLUS_PROFILE_COUNT,
        )

        return EXPECTED_APLUS_PROFILE_COUNT
    return IMAGES_PER_TYPE
