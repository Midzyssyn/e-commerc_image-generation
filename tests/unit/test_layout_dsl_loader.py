"""Unit tests for layout_dsl_loader YAML parse/serialize helpers."""

from __future__ import annotations

import pytest

from backend.app.domain.image_generation.dto import LayoutAsset
from backend.app.domain.image_generation.layout.layout_dsl_loader import (
    assert_parsed_asset_id_unchanged,
    compose_prompt_fragment_zh,
    layout_asset_to_yaml_text,
    merge_layout_asset_form_fields,
    merge_user_layout_edits,
    normalize_prompt_fragment_zh,
    parse_layout_asset_yaml,
    parse_prompt_fragment_zh_sections,
)


class TestLayoutAssetYamlHelpers:
    def test_round_trip_preserves_fields(self) -> None:
        asset = LayoutAsset(
            asset_id="user_test_grid",
            display_name="测试网格",
            source="user",
            image_types=["white_bg"],
            layout_variant="user_test_grid",
            tags=["test"],
            prompt_fragment="Grid layout with product left.",
            prompt_fragment_zh="左侧产品网格布局。",
            rules={"grid": {"columns": 2}},
        )
        yaml_text = layout_asset_to_yaml_text(asset)
        parsed = parse_layout_asset_yaml(yaml_text)
        assert parsed.asset_id == asset.asset_id
        assert parsed.display_name == asset.display_name
        assert parsed.image_types == asset.image_types
        assert parsed.prompt_fragment == asset.prompt_fragment
        assert parsed.prompt_fragment_zh == asset.prompt_fragment_zh
        assert parsed.source == "user"

    def test_rejects_invalid_yaml(self) -> None:
        with pytest.raises(ValueError, match="YAML"):
            parse_layout_asset_yaml("{\n  broken: [unclosed")

    def test_rejects_non_mapping_root(self) -> None:
        with pytest.raises(ValueError, match="根节点必须是 YAML 对象"):
            parse_layout_asset_yaml("- just\n- a list")

    def test_rejects_missing_asset_id(self) -> None:
        with pytest.raises(ValueError, match="缺少 asset_id"):
            parse_layout_asset_yaml("display_name: test\nprompt_fragment: hello")

    def test_rejects_invalid_asset_id_format(self) -> None:
        with pytest.raises(ValueError, match="asset_id 格式无效"):
            parse_layout_asset_yaml(
                "asset_id: Bad-ID\nprompt_fragment: hello"
            )

    def test_rejects_empty_fragments(self) -> None:
        with pytest.raises(ValueError, match="不能同时为空"):
            parse_layout_asset_yaml("asset_id: user_empty\nprompt_fragment: ''")

    def test_accepts_zh_only_fragment(self) -> None:
        parsed = parse_layout_asset_yaml(
            "asset_id: user_zh_only\nprompt_fragment_zh: 仅中文排版描述。"
        )
        assert parsed.asset_id == "user_zh_only"
        assert parsed.prompt_fragment_zh == "仅中文排版描述。"


class TestAssertParsedAssetIdUnchanged:
    def test_accepts_same_id(self) -> None:
        assert_parsed_asset_id_unchanged("user_grid", "user_grid")

    def test_rejects_changed_id(self) -> None:
        with pytest.raises(ValueError, match="不能修改 asset_id"):
            assert_parsed_asset_id_unchanged("user_other", "user_grid")


class TestMergeLayoutAssetFormFields:
    def test_fills_empty_fields_from_form(self) -> None:
        asset = LayoutAsset(
            asset_id="user_merge",
            display_name="",
            source="user",
            prompt_fragment="Layout.",
        )
        merged = merge_layout_asset_form_fields(
            asset,
            display_name="表单名称",
            image_types=["white_bg", "product_material"],
            tags=["gift"],
        )
        assert merged.display_name == "表单名称"
        assert merged.image_types == ["white_bg", "product_material"]
        assert merged.tags == ["gift"]

    def test_does_not_override_yaml_values(self) -> None:
        asset = LayoutAsset(
            asset_id="user_merge",
            display_name="YAML 名称",
            source="user",
            image_types=["usage_scenario"],
            tags=["yaml_tag"],
            prompt_fragment="Layout.",
        )
        merged = merge_layout_asset_form_fields(
            asset,
            display_name="表单名称",
            image_types=["white_bg"],
            tags=["form_tag"],
        )
        assert merged.display_name == "YAML 名称"
        assert merged.image_types == ["usage_scenario"]
        assert merged.tags == ["yaml_tag"]


class TestMergeUserLayoutEdits:
    def _sample_asset(self) -> LayoutAsset:
        return LayoutAsset(
            asset_id="user_sample",
            display_name="原名称",
            source="user",
            image_types=["product_purpose"],
            tags=["gift"],
            reference_images=["/data/ref.png"],
            rules={"grid": {"columns": 2}, "text_hierarchy": [{"content": "Hello"}]},
            prompt_fragment="English layout rules.",
            prompt_fragment_zh="原中文排版描述。",
        )

    def test_updates_zh_only_preserves_hidden_fields(self) -> None:
        existing = self._sample_asset()
        merged = merge_user_layout_edits(
            existing,
            display_name="",
            prompt_fragment_zh="新中文排版描述。",
        )
        assert merged.prompt_fragment_zh == "新中文排版描述。"
        assert merged.display_name == "原名称"
        assert merged.prompt_fragment == "English layout rules."
        assert merged.rules == existing.rules
        assert merged.reference_images == ["/data/ref.png"]
        assert merged.image_types == ["product_purpose"]

    def test_updates_display_name_when_non_empty(self) -> None:
        existing = self._sample_asset()
        merged = merge_user_layout_edits(
            existing,
            display_name="新展示名",
            prompt_fragment_zh="原中文排版描述。",
        )
        assert merged.display_name == "新展示名"

    def test_rejects_empty_zh_and_en(self) -> None:
        existing = self._sample_asset()
        existing.prompt_fragment = ""
        with pytest.raises(ValueError, match="不能同时为空"):
            merge_user_layout_edits(existing, prompt_fragment_zh="")


class TestPromptFragmentZhSections:
    _INLINE_SAMPLE = (
        "版式：左右分栏构图。左侧占40%宽度，为产品展示区。"
        "右侧占60%宽度，为家庭场景图。"
        "文字层级：左上角主标题，黑色粗体大号字。"
        "视觉动线：标题→左侧产品→右侧场景→手中产品。"
        "无网格线，左右清晰对比。"
    )

    def test_parses_inline_labeled_sections(self) -> None:
        sections = parse_prompt_fragment_zh_sections(self._INLINE_SAMPLE)
        assert "左右分栏" in sections["layout"]
        assert "家庭场景" in sections["layout"]
        assert "主标题" in sections["text_hierarchy"]
        assert "标题→" in sections["visual_flow"]
        assert sections["product_zone"] == ""

    def test_compose_omits_empty_sections(self) -> None:
        composed = compose_prompt_fragment_zh(
            {
                "layout": "左右分栏构图。",
                "text_hierarchy": "左上角主标题区。",
                "visual_flow": "标题→产品→场景。",
            }
        )
        assert composed.splitlines() == [
            "版式：左右分栏构图。",
            "文字层级：左上角主标题区。",
            "视觉动线：标题→产品→场景。",
        ]

    def test_round_trip_preserves_section_content(self) -> None:
        initial = parse_prompt_fragment_zh_sections(self._INLINE_SAMPLE)
        composed = compose_prompt_fragment_zh(initial)
        round_trip = parse_prompt_fragment_zh_sections(composed)
        assert round_trip["layout"] == initial["layout"]
        assert round_trip["text_hierarchy"] == initial["text_hierarchy"]
        assert round_trip["visual_flow"] == initial["visual_flow"]

    def test_legacy_text_without_labels_goes_to_layout(self) -> None:
        sections = parse_prompt_fragment_zh_sections("纯段落描述，没有小节标签。")
        assert sections["layout"] == "纯段落描述，没有小节标签。"
        assert sections["text_hierarchy"] == ""

    def test_compose_rejects_all_empty_sections(self) -> None:
        with pytest.raises(ValueError, match="不能全部为空"):
            compose_prompt_fragment_zh({})


class TestNormalizePromptFragmentZh:
    _INLINE_SAMPLE = TestPromptFragmentZhSections._INLINE_SAMPLE

    def test_splits_inline_sections_onto_separate_lines(self) -> None:
        normalized = normalize_prompt_fragment_zh(self._INLINE_SAMPLE)
        assert "\n" in normalized
        lines = normalized.splitlines()
        assert lines[0].startswith("版式：")
        assert any(line.startswith("文字层级：") for line in lines)
        assert any(line.startswith("视觉动线：") for line in lines)

    def test_legacy_text_without_labels_unchanged(self) -> None:
        legacy = "纯段落描述，没有小节标签。"
        assert normalize_prompt_fragment_zh(legacy) == legacy

    def test_already_multiline_round_trip_unchanged(self) -> None:
        multiline = compose_prompt_fragment_zh(
            {
                "layout": "左右分栏构图。",
                "text_hierarchy": "左上角主标题区。",
                "visual_flow": "标题→产品→场景。",
            }
        )
        assert normalize_prompt_fragment_zh(multiline) == multiline
