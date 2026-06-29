"""Unit tests for Product Image Manager dashboard page."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.listing.image_generation.dto import DEFAULT_IMAGE_TYPES


PLANNING_DICT = {
    "product_analysis": {
        "category": "Pillow",
        "material": "Memory Foam",
        "benefit": "Back Pain Relief",
        "differentiators": "Ergonomic",
    },
    "personas": ["office_worker_female"],
    "scenes": ["modern_office"],
    "image_plan": [
        {
            "image_type": t,
            "persona": "office_worker_female",
            "scene": "modern_office",
            "description": f"Plan {t}",
        }
        for t in DEFAULT_IMAGE_TYPES
    ],
    "default_template_bindings": {
        "white_bg": "white_background_banner",
        "product_dimensions": "product_dimensions_banner",
        "usage_scenario": "usage_scenario_banner",
        "features_attributes": "features_attributes_banner",
        "product_material": "product_material_banner",
        "operation_steps": "operation_steps_banner",
        "product_purpose": "product_purpose_banner",
        "product_scene": "product_scene_banner",
    },
}


class TestProductImageManager:
    def test_run_creative_plan_success(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.dto import CreativePlanningResult, ProductAnalysis, ImagePlanItem

        mock_planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="Pillow",
                material="Foam",
                benefit="Comfort",
            ),
            personas=["buyer"],
            scenes=["home"],
            image_plan=[
                ImagePlanItem(image_type="white_bg", persona="buyer", scene="home"),
            ],
        )

        request = pim._build_request("Pillow\n39.99 soft", ["/tmp/ref.png"])
        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.listing.image_generation.workflow.ProductImageWorkflow.plan_only",
            return_value=mock_planning,
        ):
            result = pim._run_creative_plan(request, progress_bar, status_text)

        assert result is not None
        assert result["product_analysis"]["category"] == "Pillow"

    def test_run_creative_plan_handles_failure(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        request = pim._build_request("Pillow", ["/tmp/ref.png"])
        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.listing.image_generation.workflow.ProductImageWorkflow.plan_only",
            side_effect=RuntimeError("LLM error"),
        ):
            result = pim._run_creative_plan(request, progress_bar, status_text)

        assert result is None
        status_text.error.assert_called_once()

    def test_run_plan_and_template_fill_chains_plan_and_fill(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.dto import CreativePlanningResult, ProductAnalysis, ImagePlanItem
        from src.listing.image_generation.template_form_fill_tool import TemplateFormFillResult

        mock_planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="Pillow",
                material="Foam",
                benefit="Comfort",
            ),
            personas=["buyer"],
            scenes=["home"],
            image_plan=[
                ImagePlanItem(image_type="white_bg", persona="buyer", scene="home"),
            ],
        )
        fill_result = TemplateFormFillResult(
            inputs_map={"white_bg": {"headline": "Soft Comfort"}},
            bulk_text="[white_bg]\nheadline: Soft Comfort",
        )

        request = pim._build_request("Pillow\n39.99 soft", ["/tmp/ref.png"])
        progress_bar = MagicMock()
        status_text = MagicMock()
        session: dict = {
            "pimg_generation_mode": "main_image",
            "template_overrides": {},
            "template_form_epoch": 0,
        }

        with patch.object(pim.st, "session_state", session):
            with patch(
                "src.listing.image_generation.workflow.ProductImageWorkflow.plan_only",
                return_value=mock_planning,
            ):
                with patch(
                    "src.listing.image_generation.template_form_fill_tool.TemplateFormFillTool"
                ) as mock_tool_cls:
                    mock_tool_cls.return_value.run.return_value = fill_result
                    result = pim._run_plan_and_template_fill(request, progress_bar, status_text)

        assert result is not None
        assert result["product_analysis"]["category"] == "Pillow"
        mock_tool_cls.return_value.run.assert_called_once()
        assert session[pim.sk("template_inputs_map")] == {"white_bg": {"headline": "Soft Comfort"}}
        status_text.success.assert_called()
        success_message = status_text.success.call_args[0][0]
        assert "创意方案与模板文案已就绪" in success_message

    def test_run_plan_and_template_fill_skips_fill_when_plan_fails(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        request = pim._build_request("Pillow", ["/tmp/ref.png"])
        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.listing.image_generation.workflow.ProductImageWorkflow.plan_only",
            side_effect=RuntimeError("LLM error"),
        ):
            with patch.object(pim, "_run_auto_template_fill") as mock_fill:
                result = pim._run_plan_and_template_fill(request, progress_bar, status_text)

        assert result is None
        mock_fill.assert_not_called()

    def test_sync_bulk_text_from_inputs_if_changed_updates_session(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.bulk_form_parser import (
            SlotFormContext,
            inputs_map_digest,
        )

        slot_contexts = [
            SlotFormContext(
                image_type="white_bg",
                slot_label="Hero",
                template_id="white_background_banner",
                fields=[],
            )
        ]
        inputs_map = {"white_bg": {"headline": "Comfort"}}
        session: dict = {"pimg_generation_mode": "main_image", "template_inputs_sync_digest": ""}

        with patch.object(pim.st, "session_state", session):
            changed = pim._sync_bulk_text_from_inputs_if_changed(slot_contexts, inputs_map)

        assert changed is True
        assert session[pim.sk("template_bulk_form_text")]
        assert session[pim.sk("template_inputs_sync_digest")] == inputs_map_digest(inputs_map)

        with patch.object(pim.st, "session_state", session):
            changed_again = pim._sync_bulk_text_from_inputs_if_changed(slot_contexts, inputs_map)

        assert changed_again is False

    def test_status_icon(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _status_icon

        assert _status_icon("success") == "✓"
        assert _status_icon("failed") == "✗"
        assert _status_icon("pending") == "○"

    def test_build_request_defaults_to_shop_a(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(
            pim.st.session_state,
            "get",
            side_effect=lambda key, default=None: default,
        ):
            request = pim._build_request("Pillow\n39.99 soft", ["/tmp/ref.png"])
        assert request.selected_style_ids == ["amazon"]
        assert request.marketplace_site_id == "amazon_us"

    def test_build_request_uses_selected_marketplace(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {"selected_marketplace_site_id": "amazon_de"}
        with patch.object(pim.st, "session_state", session):
            request = pim._build_request("Pillow\n39.99 soft", ["/tmp/ref.png"])
        assert request.marketplace_site_id == "amazon_de"

    def test_show_marketplace_change_hint_when_site_differs(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "template_inputs_map": {"white_bg": {"headline": "Test"}},
            "plan_generated_marketplace_site_id": "amazon_us",
        }
        with patch.object(pim.st, "session_state", session):
            with patch.object(pim.st, "info") as mock_info:
                pim._show_marketplace_change_hint("amazon_de")
        mock_info.assert_called_once()

    def test_show_shop_style_change_hint_when_style_differs(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "product_image_plan": PLANNING_DICT,
            "plan_generated_style_id": "amazon",
        }
        with patch.object(pim.st, "session_state", session):
            with patch.object(pim.st, "info") as mock_info:
                pim._show_shop_style_change_hint("luxury")
        mock_info.assert_called_once()

    def test_show_shop_style_change_hint_skips_when_no_plan(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim.st, "session_state", {}):
            with patch.object(pim.st, "info") as mock_info:
                pim._show_shop_style_change_hint("luxury")
        mock_info.assert_not_called()

    def test_show_layout_change_hint_when_digest_differs(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "product_image_plan": PLANNING_DICT,
            "plan_generated_layout_digest": "abc123",
        }
        with patch.object(pim.st, "session_state", session):
            with patch.object(pim.st, "info") as mock_info:
                pim._show_layout_change_hint("different")
        mock_info.assert_called_once()

    def test_request_to_dict_includes_template_and_style_fields(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.dto import ProductImageRequest

        request = ProductImageRequest(
            product_name="Pillow",
            product_images=["/tmp/ref.png"],
            style_reference_images=["/tmp/style.png"],
            selected_layout_asset_ids=["pure_white_studio"],
            selected_style_ids=["minimal"],
            marketplace_site_id="amazon_jp",
            template_overrides={"white_bg": "product_purpose_banner"},
            template_inputs_map={"white_bg": {"headline": "Test"}},
        )
        payload = pim._request_to_dict(request)
        assert payload["style_reference_images"] == ["/tmp/style.png"]
        assert payload["selected_layout_asset_ids"] == ["pure_white_studio"]
        assert payload["selected_style_ids"] == ["minimal"]
        assert payload["marketplace_site_id"] == "amazon_jp"
        assert payload["template_overrides"]["white_bg"] == "product_purpose_banner"
        assert payload["template_inputs_map"]["white_bg"]["headline"] == "Test"
        assert "image_usage" not in payload

    def test_layout_reference_digest_by_type(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        d1 = pim._layout_reference_digest_by_type({"white_bg": "pure_white_studio"})
        d2 = pim._layout_reference_digest_by_type(
            {
                "white_bg": "pure_white_studio",
                "product_scene": "editorial_brand_system",
            }
        )
        assert d1 != d2
        assert pim._layout_reference_digest_by_type({}) == ""

    def test_layout_reference_digest_includes_assets(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        d1 = pim._layout_reference_digest(["pure_white_studio"])
        d2 = pim._layout_reference_digest(["editorial_brand_system"])
        assert d1 != d2
        assert d1 == pim._layout_reference_digest(["pure_white_studio"])
        assert pim._layout_reference_digest([]) == ""

    def test_merge_plan_preserving_edits_keeps_slot_dimensions(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "old desc",
                    "width": 2000,
                    "height": 2000,
                }
            ]
        }
        new_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "new buyer",
                    "scene": "new office",
                    "description": "new desc",
                    "width": 1024,
                    "height": 1024,
                }
            ]
        }
        merged = pim._merge_plan_preserving_edits(old_plan, new_plan)
        slot = merged["image_plan"][0]
        assert slot["width"] == 2000
        assert slot["height"] == 2000
        assert slot["persona"] == "buyer"
        assert slot["description"] == "old desc"

    def test_sync_personas_scenes_from_image_plan(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "personas": ["stale"],
            "scenes": ["stale scene"],
            "image_plan": [
                {"image_type": "white_bg", "persona": "buyer", "scene": "office"},
                {"image_type": "product_material", "persona": "buyer", "scene": "home"},
                {"image_type": "usage_scenario", "persona": "parent", "scene": "office"},
            ],
        }
        pim._sync_personas_scenes_from_image_plan(plan)
        assert plan["personas"] == ["buyer", "parent"]
        assert plan["scenes"] == ["office", "home"]

    def test_merge_plan_preserving_edits_derives_personas_scenes_from_slots(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {
            "personas": ["old global persona"],
            "scenes": ["old global scene"],
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "edited buyer",
                    "scene": "edited office",
                    "description": "keep",
                }
            ],
        }
        new_plan = {
            "personas": ["llm persona"],
            "scenes": ["llm scene"],
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "llm buyer",
                    "scene": "llm office",
                    "description": "new",
                },
                {
                    "image_type": "product_material",
                    "persona": "llm detail persona",
                    "scene": "llm detail scene",
                    "description": "product_material",
                },
            ],
        }
        merged = pim._merge_plan_preserving_edits(old_plan, new_plan)
        assert merged["personas"] == ["edited buyer", "llm detail persona"]
        assert merged["scenes"] == ["edited office", "llm detail scene"]

    def test_resolved_template_id_uses_default_binding(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {"default_template_bindings": {"white_bg": "white_background_banner"}}
        assert pim._resolved_template_id_for_slot(plan, "white_bg") == "white_background_banner"

    def test_resolved_template_id_falls_back_to_first_compatible(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {"default_template_bindings": {"product_scene": ""}}
        resolved = pim._resolved_template_id_for_slot(plan, "product_scene")
        assert resolved
        compatible = pim.list_templates_for_image_type("product_scene")
        assert resolved == compatible[0].template_id

    def test_template_expander_label_unmatched_template(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _template_expander_label

        assert "未匹配模板" in _template_expander_label("white_bg", "")

    def test_template_expander_label_includes_layout(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _template_expander_label

        label = _template_expander_label("product_scene", "product_scene_banner")
        assert "产品场景" in label
        assert "生活方式场景氛围" in label

    def test_validate_template_selection_detects_missing(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["white_bg", "product_material"],
        }

        def fake_resolve(_plan_dict: dict, image_type: str) -> str:
            return "white_background_banner" if image_type == "white_bg" else ""

        with patch.object(pim, "_resolved_template_id_for_slot", side_effect=fake_resolve):
            missing = pim._validate_template_selection(plan)
        assert "product_material" in missing
        assert "white_bg" not in missing

    def test_get_selected_image_types_defaults_to_all(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        assert pim._get_selected_image_types({}) == list(DEFAULT_IMAGE_TYPES)
        assert pim._get_selected_image_types(None) == list(DEFAULT_IMAGE_TYPES)

    def test_get_selected_image_types_filters_invalid(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {"selected_image_types": ["white_bg", "invalid_type", "product_material"]}
        assert pim._get_selected_image_types(plan) == ["white_bg", "product_material"]

    def test_validate_template_selection_ignores_unselected_types(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["white_bg"],
        }
        with patch.object(pim.st.session_state, "get", return_value={}):
            missing = pim._validate_template_selection(plan)
        assert missing == []

    def test_merge_plan_preserving_edits_keeps_selected_image_types(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {**PLANNING_DICT, "selected_image_types": ["white_bg", "product_material"]}
        new_plan = dict(PLANNING_DICT)
        merged = pim._merge_plan_preserving_edits(old_plan, new_plan)
        assert merged["selected_image_types"] == ["white_bg", "product_material"]

    def test_merge_plan_without_old_plan_sets_default_selected_types(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        merged = pim._merge_plan_preserving_edits(None, dict(PLANNING_DICT))
        assert merged["selected_image_types"] == list(DEFAULT_IMAGE_TYPES)

    def test_build_skip_variants_when_skip_disabled(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_types = list(DEFAULT_IMAGE_TYPES)
        variants = [0]
        status = {pim._variant_status_key(t, 0): "success" for t in image_types}
        with patch.object(pim.st, "session_state", {"pimg_generation_mode": "main_image", "product_image_status": status}):
            skipped = pim._build_skip_variants(image_types, variants, skip_success=False)
        assert skipped == set()

    def test_build_skip_variants_skips_all_successful_preview_slots(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_types = list(DEFAULT_IMAGE_TYPES)
        variants = [0]
        status = {pim._variant_status_key(t, 0): "success" for t in image_types}
        with patch.object(pim.st, "session_state", {"pimg_generation_mode": "main_image", "product_image_status": status}):
            skipped = pim._build_skip_variants(image_types, variants, skip_success=True)
        assert skipped == {(t, 0) for t in image_types}

    def test_pending_generation_slots_for_regenerate_preview(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_types = list(DEFAULT_IMAGE_TYPES)
        variants = [0]
        pending = pim._pending_generation_slots(image_types, variants, skip_variants=set())
        assert pending == [(t, 0) for t in image_types]

    def test_merge_plan_preserving_edits_uses_new_layout_reference_on_regen(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {
            **PLANNING_DICT,
            "layout_reference": {
                "layout_reference_brief_zh": "旧描述",
                "source_image_count": 1,
            },
        }
        new_plan = {
            **PLANNING_DICT,
            "layout_reference": {
                "layout_reference_brief_zh": "【排版参考 1】新 VLM 描述",
                "source_image_count": 2,
            },
        }
        merged = pim._merge_plan_preserving_edits(old_plan, new_plan)
        assert merged["layout_reference"]["layout_reference_brief_zh"] == "【排版参考 1】新 VLM 描述"

    def test_init_session_state_sets_upload_nonces(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session: dict = {}
        with patch.object(pim.st, "session_state", session):
            pim._init_session_state()
        product_nonce = session.get("product_upload_nonce")
        assert isinstance(product_nonce, str)
        assert len(product_nonce) > 0
        assert "upload_widget_nonce" not in session
        assert "selected_layout_asset_ids" in session

    def test_init_session_state_migrates_legacy_upload_widget_nonce(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {"upload_widget_nonce": "legacy-nonce"}
        with patch.object(pim.st, "session_state", session):
            pim._init_session_state()
        assert session.get("product_upload_nonce") == "legacy-nonce"
        assert "upload_widget_nonce" not in session

    def test_init_session_state_preserves_existing_upload_nonces(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "product_upload_nonce": "product-nonce",
        }
        with patch.object(pim.st, "session_state", session):
            pim._init_session_state()
        assert session["product_upload_nonce"] == "product-nonce"

    def test_clear_product_reference_images_resets_nonce_and_request(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "pimg_generation_mode": "main_image",
            "product_upload_nonce": "old-product",
            "product_image_request": {
                "product_images": ["/tmp/a.jpg", "/tmp/b.jpg"],
                "product_image": "/tmp/a.jpg",
            },
        }
        with patch.object(pim.st, "session_state", session):
            pim._clear_product_reference_images()
        assert session["product_upload_nonce"] != "old-product"
        request = session[pim.sk("product_image_request")]
        assert request["product_images"] == []
        assert request["product_image"] is None

    def test_clear_layout_asset_selection_resets_ids(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "pimg_generation_mode": "main_image",
            "selected_layout_asset_ids": ["pure_white_studio"],
            "layout_asset_gallery_nonce": "old-nonce",
            "product_image_request": {
                "selected_layout_asset_ids": ["pure_white_studio"],
                "style_reference_images": ["/tmp/layout.jpg"],
            },
        }
        with patch.object(pim.st, "session_state", session):
            pim._clear_layout_asset_selection()
        assert session["selected_layout_asset_ids"] == []
        assert session["layout_asset_gallery_nonce"] != "old-nonce"
        request = session[pim.sk("product_image_request")]
        assert request["selected_layout_asset_ids"] == []
        assert request["style_reference_images"] == []

    def test_parse_product_info_uses_first_line_as_name(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _parse_product_info

        name, full = _parse_product_info("保温杯\n材质：316 不锈钢")
        assert name == "保温杯"
        assert full == "保温杯\n材质：316 不锈钢"

    def test_parse_product_info_single_line(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _parse_product_info

        name, full = _parse_product_info("  Ergonomic Pillow  ")
        assert name == "Ergonomic Pillow"
        assert full == "Ergonomic Pillow"

    def test_format_product_info_for_ui_prefers_selling_points(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _format_product_info_for_ui

        text = _format_product_info_for_ui("Cup", "Cup\n12h heat retention")
        assert text == "Cup\n12h heat retention"

    def test_format_product_info_for_ui_falls_back_to_product_name(self) -> None:
        from src.observability.dashboard.pages.product_image_manager import _format_product_info_for_ui

        assert _format_product_info_for_ui("Cup", None) == "Cup"
        assert _format_product_info_for_ui("Cup", "") == "Cup"

    def test_build_request_parses_product_info(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(
            pim.st.session_state,
            "get",
            side_effect=lambda key, default=None: default,
        ):
            request = pim._build_request("Travel Mug\nKeeps drinks hot", ["/tmp/ref.png"])
        assert request.product_name == "Travel Mug"
        assert request.selling_points == "Travel Mug\nKeeps drinks hot"

    def test_prompt_digest_changes_when_prompt_changes(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        assert pim._prompt_digest("alpha") != pim._prompt_digest("beta")
        assert pim._prompt_digest(" same ") == pim._prompt_digest("same")

    def test_read_prompt_zh_cache_hit_and_miss(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        cache = {}
        digest = pim._prompt_digest("english prompt")
        key = pim._prompt_zh_cache_key("white_bg", 0)
        assert pim._read_prompt_zh_cache(cache, key, digest) is None
        pim._write_prompt_zh_cache(cache, key, digest, "中文")
        assert pim._read_prompt_zh_cache(cache, key, digest) == "中文"
        assert pim._read_prompt_zh_cache(cache, key, "other-digest") is None

    def test_slot_preview_button_config_pending(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        label, skip = pim._slot_preview_button_config("pending")
        assert label == "生成首图"
        assert skip is True

    def test_slot_preview_button_config_success(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        label, skip = pim._slot_preview_button_config("success")
        assert label == "重新生成首图"
        assert skip is False

    def test_slot_preview_button_config_failed(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        label, skip = pim._slot_preview_button_config("failed")
        assert label == "重新生成首图"
        assert skip is False

    def test_slot_preview_status_reads_variant_zero(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        status = {pim._variant_status_key("white_bg", 0): "success"}
        with patch.object(pim.st, "session_state", {"pimg_generation_mode": "main_image", "product_image_status": status}):
            assert pim._slot_preview_status("white_bg") == "success"
            assert pim._slot_preview_status("product_material") == "pending"

    def test_launch_slot_preview_calls_run_with_single_slot(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["white_bg"],
        }
        request = MagicMock()
        with (
            patch.object(pim, "_sync_request_from_session", return_value=request),
            patch.object(pim, "_current_plan_dict", return_value=plan),
            patch.object(pim, "_resolved_template_id_for_slot", return_value="white_background_banner"),
            patch.object(pim.st, "progress", return_value=MagicMock()),
            patch.object(pim.st, "empty", return_value=MagicMock()),
            patch.object(pim, "_run_image_generation") as mock_run,
        ):
            pim._launch_slot_preview("white_bg", skip_success=False)

        mock_run.assert_called_once()
        kwargs = mock_run.call_args.kwargs
        assert kwargs["image_types"] == ["white_bg"]
        assert kwargs["variant_indices"] == [0]
        assert kwargs["skip_success"] is False

    def test_launch_slot_preview_rejects_unselected_slot(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["product_material"],
        }
        with (
            patch.object(pim, "_sync_request_from_session", return_value=MagicMock()),
            patch.object(pim, "_current_plan_dict", return_value=plan),
            patch.object(pim.st, "error") as mock_error,
            patch.object(pim, "_run_image_generation") as mock_run,
        ):
            pim._launch_slot_preview("white_bg", skip_success=True)

        mock_error.assert_called_once()
        mock_run.assert_not_called()


class TestAplusSizeProfiles:
    def test_current_images_per_type_aplus(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="aplus"):
            assert pim._current_images_per_type() == 2

    def test_current_images_per_type_main_image(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.dto import IMAGES_PER_TYPE

        with patch.object(pim, "current_mode", return_value="main_image"):
            assert pim._current_images_per_type() == IMAGES_PER_TYPE

    def test_build_request_no_global_size_profiles(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with (
            patch.object(pim, "current_mode", return_value="aplus"),
            patch.object(pim, "_selected_layout_assets_by_type", return_value={}),
            patch.object(pim, "default_shop_style_id", return_value=""),
            patch.object(pim.st, "session_state", {"selected_style_ids": [], "selected_marketplace_site_id": "amazon_us"}),
        ):
            request = pim._build_request("保温杯", ["/tmp/ref.png"])

        assert request.size_profiles == []

    def test_variant_display_label_from_plan_item(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "image_plan": [
                {
                    "image_type": "aplus_selling_points",
                    "size_profiles": [
                        {"profile_id": "size_a", "label": "970×600", "width": 970, "height": 600},
                        {"profile_id": "size_b", "label": "1464×600", "width": 1464, "height": 600},
                    ],
                }
            ]
        }
        with (
            patch.object(pim, "current_mode", return_value="aplus"),
            patch.object(pim, "mget", return_value=plan),
        ):
            assert pim._variant_display_label(1, "aplus_selling_points") == "1464×600"

    def test_keep_plan_slot_open_adds_image_type(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        open_slots: list[str] = []
        with (
            patch.object(pim, "mget", return_value=open_slots),
            patch.object(pim, "mset") as mock_mset,
        ):
            pim._keep_plan_slot_open("aplus_selling_points")

        mock_mset.assert_called_once_with("open_plan_slots", ["aplus_selling_points"])

    def test_preview_variant_indices_aplus(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="aplus"):
            assert pim._preview_variant_indices() == [0, 1]

    def test_preview_variant_indices_main_image(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="main_image"):
            assert pim._preview_variant_indices() == [0]

