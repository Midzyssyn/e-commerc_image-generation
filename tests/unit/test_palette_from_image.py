"""Unit tests for brand UI palette extraction from finished creatives."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from backend.app.domain.image_generation.dto import ProductImageRequest, StyleReferenceEditState
from backend.app.domain.image_generation.style.palette_from_image import (
    EXTRACTION_SOURCE_LOCAL,
    BrandUiPaletteExtraction,
    brand_ui_color_palette_description,
    build_palette_from_roles,
    extract_palette_local,
    parse_palette_extraction_json,
)
from backend.app.domain.image_generation.prompt.product_scale import style_reference_role_prompt
from backend.app.domain.image_generation.style.style_loader import (
    has_uploaded_brand_palette,
    merge_styles_with_edit_state,
)
from backend.app.domain.image_generation.workflow import _style_profile_for_request


def _write_two_tone_png(path: Path) -> None:
    image = Image.new("RGB", (64, 64), (255, 255, 255))
    for x in range(64):
        for y in range(32, 64):
            image.putpixel((x, y), (17, 24, 39))
    image.save(path)


class TestPaletteFromImage:
    def test_build_palette_from_roles_pads_by_cycling(self) -> None:
        palette = build_palette_from_roles(
            background="#FFFFFF",
            text_colors=["#111827"],
            component_colors=["#2563EB"],
        )
        assert len(palette) == 6
        assert palette[0] == "#FFFFFF"
        assert "#111827" in palette
        assert "#2563EB" in palette
        assert all(c.startswith("#") and len(c) == 7 for c in palette)

    def test_parse_palette_extraction_json(self) -> None:
        background, texts, comps, typography = parse_palette_extraction_json(
            {
                "background": "#fafafa",
                "text_colors": ["#111111", "#111111", "bad"],
                "component_colors": ["2563eb", "#F97316"],
                "typography": "粗体紧缩无衬线标题，字距偏紧",
            }
        )
        assert background == "#FAFAFA"
        assert texts == ["#111111"]
        assert comps == ["#2563EB", "#F97316"]
        assert "无衬线" in typography

    def test_to_edit_state_includes_typography(self) -> None:
        extraction = BrandUiPaletteExtraction(
            background="#FFFFFF",
            text_colors=["#111827"],
            component_colors=["#2563EB"],
            palette=build_palette_from_roles(
                background="#FFFFFF",
                text_colors=["#111827"],
                component_colors=["#2563EB"],
            ),
            typography="粗体紧缩无衬线标题，字距偏紧",
            extraction_source="vision",
        )
        state = extraction.to_edit_state()
        assert state.typography == "粗体紧缩无衬线标题，字距偏紧"
        assert state.title == "上传品牌 UI 色板"

    def test_extract_palette_local_keeps_default_typography(self, tmp_path: Path) -> None:
        image_path = tmp_path / "tone.png"
        _write_two_tone_png(image_path)
        extraction = extract_palette_local(str(image_path))
        assert extraction.extraction_source == EXTRACTION_SOURCE_LOCAL
        assert len(extraction.palette) == 6
        assert extraction.background.startswith("#")
        assert extraction.text_colors
        assert "LOCK:" in extraction.color_palette_description
        assert extraction.typography == "简洁无衬线编辑风"

    def test_brand_ui_description_marks_text_and_component(self) -> None:
        extraction = BrandUiPaletteExtraction(
            background="#FFFFFF",
            text_colors=["#111827"],
            component_colors=["#2563EB"],
            palette=build_palette_from_roles(
                background="#FFFFFF",
                text_colors=["#111827"],
                component_colors=["#2563EB"],
            ),
        )
        description = brand_ui_color_palette_description(extraction)
        assert "text" in description
        assert "component" in description
        assert "LOCK:" in description


class TestBrandPaletteWorkflow:
    def test_has_uploaded_brand_palette(self) -> None:
        assert not has_uploaded_brand_palette(StyleReferenceEditState())
        assert has_uploaded_brand_palette(
            StyleReferenceEditState(
                palette=["#FFFFFF"] * 6,
                extraction_source="vision",
                text_colors=["#111827"],
            )
        )

    def test_merge_styles_with_edit_state_empty_style_ids(self) -> None:
        edit_state = StyleReferenceEditState(
            palette=["#FFFFFF", "#111827", "#2563EB", "#111827", "#2563EB", "#FFFFFF"],
            background="#FFFFFF",
            text_colors=["#111827"],
            component_colors=["#2563EB"],
            typography="bold condensed sans-serif titles, tight tracking",
            extraction_source="vision",
        )
        profile = merge_styles_with_edit_state([], edit_state)
        assert profile.palette_hex[0] == "#FFFFFF"
        assert "#111827" in profile.palette_hex
        assert "on-image text" in profile.color_palette
        assert "LOCK:" in profile.color_palette
        assert profile.typography == "bold condensed sans-serif titles, tight tracking"
        assert profile.to_dict()["typography"] == profile.typography

    def test_style_profile_for_request_uses_upload_without_shop_fallback(self) -> None:
        request = ProductImageRequest(
            product_name="Mug",
            selected_style_ids=[],
            style_edit_state={
                "title": "Uploaded",
                "palette": ["#FFFFFF", "#111827", "#2563EB", "#111827", "#2563EB", "#FFFFFF"],
                "background": "#FFFFFF",
                "text_colors": ["#111827"],
                "component_colors": ["#2563EB"],
                "typography": "rounded friendly retail type",
                "extraction_source": "local_fallback",
            },
        )
        profile = _style_profile_for_request(request)
        assert profile.palette_hex[0] == "#FFFFFF"
        assert "LOCK:" in profile.color_palette
        assert profile.typography == "rounded friendly retail type"
    def test_style_profile_for_request_raises_without_palette(self) -> None:
        request = ProductImageRequest(product_name="Mug", selected_style_ids=[])
        with pytest.raises(ValueError, match="品牌配色参考图"):
            _style_profile_for_request(request)

    def test_style_profile_for_request_ignores_style_ids_without_upload(self) -> None:
        request = ProductImageRequest(
            product_name="Mug",
            selected_style_ids=["amazon"],
        )
        with pytest.raises(ValueError, match="品牌配色参考图"):
            _style_profile_for_request(request)

    def test_style_reference_role_prompt_locks_ui_colors(self) -> None:
        text = style_reference_role_prompt()
        assert "BRAND UI COLOR BOARD" in text
        assert "MUST use ONLY the hex colors" in text
        assert "NEVER render color-code markers" in text
        assert "#RRGGBB" in text
        assert "do not paint the color codes themselves" in text
