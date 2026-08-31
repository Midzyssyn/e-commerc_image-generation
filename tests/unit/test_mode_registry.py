"""Unit tests for image generation mode registry."""

from __future__ import annotations

from backend.app.domain.image_generation.dto import DEFAULT_IMAGE_TYPES
from backend.app.domain.image_generation.registry.mode_registry import (
    APLUS_IMAGE_TYPES,
    creative_prompt_path_for_mode,
    defaults_yaml_for_mode,
    image_types_for_mode,
    images_per_type_for_mode,
    labels_for_mode,
    normalize_generation_mode,
    output_collection_for_mode,
)
from backend.app.domain.image_generation.size.slot_dimensions import default_dimensions_for_type
from backend.app.domain.image_generation.template.template_loader import (
    get_default_template_id,
    list_templates,
)


def test_normalize_generation_mode_defaults_to_main_image():
    assert normalize_generation_mode(None) == "main_image"
    assert normalize_generation_mode("") == "main_image"
    assert normalize_generation_mode("aplus") == "aplus"


def test_image_types_for_each_mode():
    assert image_types_for_mode("main_image") == DEFAULT_IMAGE_TYPES
    assert len(image_types_for_mode("aplus")) == 6
    assert "aplus_selling_points" in APLUS_IMAGE_TYPES


def test_aplus_labels_and_output_collection():
    labels = labels_for_mode("aplus")
    assert labels["aplus_brand_story"] == "品牌故事"
    assert output_collection_for_mode("aplus") == "aplus_generation"
    assert defaults_yaml_for_mode("aplus") == "_aplus_defaults.yaml"
    assert creative_prompt_path_for_mode("aplus").endswith("creative_planning_aplus.txt")


def test_aplus_slot_dimensions():
    width, height = default_dimensions_for_type("aplus_selling_points")
    assert (width, height) == (1464, 600)


def test_aplus_templates_registered():
    template_ids = {t.template_id for t in list_templates()}
    assert "aplus_selling_points_banner" in template_ids
    assert get_default_template_id("aplus_selling_points", "aplus") == "aplus_selling_points_banner"


def test_main_image_templates_unchanged():
    assert get_default_template_id("white_bg", "main_image") == "white_background_banner"


def test_images_per_type_for_mode():
    from backend.app.domain.image_generation.dto import IMAGES_PER_TYPE

    assert images_per_type_for_mode("main_image") == IMAGES_PER_TYPE
    assert images_per_type_for_mode("aplus") == 2
    assert images_per_type_for_mode("aplus", size_profile_count=3) == 3
