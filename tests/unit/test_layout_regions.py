"""Unit tests for bbox% layout regions."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.layout.layout_regions import (
    COORDINATE_GRID_MARKER,
    count_photo_panels,
    format_paired_layout_brief_zh,
    format_regions_summary_zh,
    list_photo_panel_ids,
    normalize_regions_rules,
    render_regions_to_layout_en,
    render_structure_prompts,
    validate_regions_rules,
)


def _sample_rules(**overrides):
    rules = {
        "canvas": {"orientation": "landscape"},
        "regions": [
            {
                "id": "product_main",
                "role": "product",
                "bbox": {"x": 5, "y": 12, "w": 42, "h": 70},
                "z_index": 1,
            },
            {
                "id": "headline",
                "role": "text",
                "bbox": {"x": 52, "y": 10, "w": 43, "h": 14},
                "text_level": 1,
            },
        ],
    }
    rules.update(overrides)
    return rules


def _curved_rules():
    return {
        "canvas": {
            "orientation": "landscape",
            "aspect_ratio": "21:9",
            "background": "light_ivory",
        },
        "global_layout": "错落交错排布",
        "layer_sequence": ["panel_a", "panel_b", "headline"],
        "regions": [
            {
                "id": "panel_a",
                "role": "product",
                "content_type": "photo_panel",
                "bbox": {"x": 5, "y": 20, "w": 30, "h": 55},
                "z_index": 1,
                "shape_type": "curved_panel",
                "corner_radius": 0,
                "geometry_notes": "上下边缘平缓外凸弧形，轻微悬浮",
                "text_style": "dark_translucent_bar",
            },
            {
                "id": "panel_b",
                "role": "panel",
                "content_type": "photo_panel",
                "bbox": {"x": 40, "y": 15, "w": 25, "h": 65},
                "z_index": 2,
                "shape_type": "curved_panel",
                "geometry_notes": "弧形浮层卡片",
                "text_style": "overlay_plain",
            },
            {
                "id": "headline",
                "role": "text",
                "content_type": "text_header",
                "bbox": {"x": 20, "y": 2, "w": 60, "h": 12},
                "z_index": 3,
                "shape_type": "rect",
                "text_level": 1,
            },
        ],
    }


class TestLayoutRegions:
    def test_normalize_clamps_and_trims_overflow(self) -> None:
        normalized = normalize_regions_rules(
            {
                "regions": [
                    {
                        "id": "product_main",
                        "role": "product",
                        "bbox": {"x": 80, "y": 10, "w": 50, "h": 200},
                    }
                ]
            }
        )
        bbox = normalized["regions"][0]["bbox"]
        assert bbox["x"] == 80
        assert bbox["w"] == 20
        assert bbox["h"] == 90
        assert bbox["x"] + bbox["w"] <= 100
        assert bbox["y"] + bbox["h"] <= 100

    def test_normalize_preserves_geometry_fields(self) -> None:
        normalized = normalize_regions_rules(_curved_rules())
        region = normalized["regions"][0]
        assert region["shape_type"] == "curved_panel"
        assert region["corner_radius"] == 0
        assert "弧形" in region["geometry_notes"]
        assert region["content_type"] == "photo_panel"
        assert region["text_style"] == "dark_translucent_bar"
        assert normalized["global_layout"] == "错落交错排布"
        assert normalized["layer_sequence"] == ["panel_a", "panel_b", "headline"]
        assert normalized["canvas"]["aspect_ratio"] == "21:9"
        assert normalized["canvas"]["background"] == "light_ivory"

    def test_normalize_defaults_shape_and_derives_layer_sequence(self) -> None:
        normalized = normalize_regions_rules(_sample_rules())
        product = normalized["regions"][0]
        assert product["shape_type"] == "rect"
        assert product["corner_radius"] == 0
        assert product["content_type"] == "photo_panel"
        assert normalized["layer_sequence"][0] == "product_main"
        assert "headline" in normalized["layer_sequence"]

    def test_validate_requires_product_region(self) -> None:
        with pytest.raises(ValueError, match="product"):
            validate_regions_rules(
                {
                    "regions": [
                        {
                            "id": "headline",
                            "role": "text",
                            "bbox": {"x": 10, "y": 10, "w": 40, "h": 20},
                        }
                    ]
                }
            )

    def test_validate_empty_regions_fails(self) -> None:
        with pytest.raises(ValueError, match="regions"):
            validate_regions_rules({"regions": []})

    def test_render_contains_coordinate_grid(self) -> None:
        block = render_regions_to_layout_en(_sample_rules())
        assert COORDINATE_GRID_MARKER in block
        assert "LAYOUT REQUIREMENTS (MUST FOLLOW EXACTLY):" in block
        assert "x=5" in block
        assert "w=42" in block
        assert "[product] product_main" in block
        assert "[text] headline" in block
        assert "shape=rect" in block

    def test_render_includes_shape_and_layer_sequence(self) -> None:
        block = render_regions_to_layout_en(_curved_rules())
        assert "shape=curved_panel" in block
        assert "Layer sequence" in block
        assert "panel_a → panel_b → headline" in block
        assert "Global layout" in block
        assert "curved_panel must keep soft bowed edges" in block

    def test_structure_prompts_describe_curves(self) -> None:
        en, zh = render_structure_prompts(_curved_rules())
        assert "curved_panel" in en
        assert "错落" in zh
        assert "弧形" in zh
        assert "Layer sequence" in en

    def test_summary_zh(self) -> None:
        summary = format_regions_summary_zh(_sample_rules())
        assert "product_main" in summary
        assert "headline" in summary

    def test_paired_layout_brief_includes_description_and_regions(self) -> None:
        brief = format_paired_layout_brief_zh(
            prompt_fragment_zh="版式：横版分栏",
            rules=_sample_rules(),
        )
        assert "模板描述:" in brief
        assert "横版分栏" in brief
        assert "模板分区:" in brief
        assert "product_main[product" in brief
        assert "x=5" in brief
        assert "headline[text" in brief

    def test_paired_brief_prefers_structure_prompt(self) -> None:
        brief = format_paired_layout_brief_zh(
            prompt_fragment_zh="旧散文",
            structure_prompt_zh="STRUCTURE：弧形浮层错落",
            rules=_curved_rules(),
        )
        assert "弧形浮层错落" in brief
        assert "旧散文" not in brief

    def test_count_photo_panels_prefers_content_type(self) -> None:
        assert count_photo_panels(_curved_rules()) == 2
        assert list_photo_panel_ids(_curved_rules()) == ["panel_a", "panel_b"]

    def test_count_photo_panels_falls_back_to_roles(self) -> None:
        # sample rules infer content_type=photo_panel for product; text excluded
        assert count_photo_panels(_sample_rules()) == 1
        assert list_photo_panel_ids(_sample_rules()) == ["product_main"]

    def test_count_photo_panels_four_grid(self) -> None:
        rules = {
            "canvas": {"orientation": "landscape"},
            "regions": [
                {
                    "id": f"photo_panel_{i}",
                    "role": "product",
                    "content_type": "photo_panel",
                    "bbox": {"x": 6 + (i - 1) * 21, "y": 15, "w": 17, "h": 35},
                }
                for i in range(1, 5)
            ]
            + [
                {
                    "id": "top_title",
                    "role": "text",
                    "content_type": "text_header",
                    "bbox": {"x": 15, "y": 5, "w": 70, "h": 5},
                }
            ],
        }
        assert count_photo_panels(rules) == 4
        assert list_photo_panel_ids(rules) == [
            "photo_panel_1",
            "photo_panel_2",
            "photo_panel_3",
            "photo_panel_4",
        ]
