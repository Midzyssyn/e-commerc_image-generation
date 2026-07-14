"""Unit tests for Product Image Manager dashboard page."""

from __future__ import annotations

from pathlib import Path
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
            "main_template_inputs_map": {"white_bg": {"headline": "Test"}},
            "main_plan_generated_marketplace_site_id": "amazon_us",
            "pimg_generation_mode": "main_image",
        }
        with patch.object(pim.st, "session_state", session):
            with patch.object(pim.st, "info") as mock_info:
                pim._show_marketplace_change_hint("amazon_de")
        mock_info.assert_called_once()

    def test_show_marketplace_change_hint_skips_when_pending_refill(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "_pending_marketplace_refill": True,
            "main_template_inputs_map": {"white_bg": {"headline": "Test"}},
            "main_plan_generated_marketplace_site_id": "amazon_us",
            "pimg_generation_mode": "main_image",
        }
        with patch.object(pim.st, "session_state", session):
            with patch.object(pim.st, "info") as mock_info:
                pim._show_marketplace_change_hint("amazon_de")
        mock_info.assert_not_called()

    def test_marketplace_picker_sets_pending_refill_on_change(self) -> None:
        from pathlib import Path

        from src.observability.dashboard.pages import product_image_manager as pim

        source = Path(pim.__file__).read_text(encoding="utf-8")
        assert "_pending_marketplace_refill" in source
        assert 'st.session_state["_pending_marketplace_refill"] = True' in source

    def test_process_marketplace_refill_calls_template_fill(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {"image_plan": [{"image_type": "white_bg"}]}
        request = MagicMock(marketplace_site_id="amazon_us")
        session = {
            "_pending_marketplace_refill": True,
            "main_product_image_plan": plan,
            "main_product_image_request": {"product_name": "Mug"},
            "selected_marketplace_site_id": "amazon_us",
            "pimg_generation_mode": "main_image",
        }
        with (
            patch.object(pim.st, "session_state", session),
            patch.object(pim, "mget", side_effect=lambda base, *args, **kwargs: {
                "product_image_plan": plan,
            }.get(base)),
            patch.object(pim, "_sync_request_from_session", return_value=request) as mock_sync,
            patch.object(pim, "_clear_template_copy_zh_translate_cache") as mock_clear_cache,
            patch.object(pim.st, "progress", return_value=MagicMock()),
            patch.object(pim.st, "empty", return_value=MagicMock()),
            patch.object(pim, "_run_auto_template_fill") as mock_fill,
            patch.object(pim, "maybe_update_current_planner_session"),
            patch.object(pim.st, "rerun") as mock_rerun,
        ):
            pim._process_pending_marketplace_refill()

        mock_sync.assert_called_once()
        mock_clear_cache.assert_called_once()
        mock_fill.assert_called_once()
        assert mock_fill.call_args.args[0] is request
        assert mock_fill.call_args.args[1] is plan
        mock_rerun.assert_called_once()
        assert "_pending_marketplace_refill" not in session

    def test_process_marketplace_refill_noop_without_pending(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session: dict = {}
        with (
            patch.object(pim.st, "session_state", session),
            patch.object(pim, "_run_auto_template_fill") as mock_fill,
        ):
            pim._process_pending_marketplace_refill()
        mock_fill.assert_not_called()

    def test_invalidate_generated_images_clears_stale_outputs(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "main_product_image_generated": {
                "white_bg": {0: {"file_path": "/tmp/old.png"}},
            },
            "main_product_image_status": {"white_bg_0": "success"},
            "main_product_image_copy": {"white_bg_0": {"title": "t"}},
            "main_product_image_prompts": {"white_bg_0": {"prompt": "p"}},
            "main_product_image_prompt_zh_cache": {"white_bg_0": {"zh": "z"}},
            "main_human_revision": {
                "variant_iteration_base": {"white_bg": {0: "/tmp/old.png"}},
                "prompt_overrides": {"white_bg": {0: "override"}},
                "prompt_zh_overrides": {"white_bg": {0: "中文"}},
            },
            "pimg_generation_mode": "main_image",
        }
        with patch.object(pim.st, "session_state", session):
            cleared = pim._invalidate_generated_images_after_copy_change()

        assert cleared is True
        assert session["main_product_image_generated"] == {}
        assert session["main_product_image_status"]["white_bg_0"] == "pending"
        assert session["main_product_image_copy"] == {}
        assert session["main_product_image_prompts"] == {}
        assert session["main_product_image_prompt_zh_cache"] == {}
        assert session["main_human_revision"]["variant_iteration_base"] == {}
        assert session["main_human_revision"]["prompt_overrides"] == {}
        assert session["_copy_change_invalidated_images"] is True

    def test_invalidate_generated_images_noop_when_empty(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "main_product_image_generated": {},
            "pimg_generation_mode": "main_image",
        }
        with patch.object(pim.st, "session_state", session):
            cleared = pim._invalidate_generated_images_after_copy_change()

        assert cleared is False
        assert "_copy_change_invalidated_images" not in session

    def test_finalize_restored_planner_state_syncs_marketplace(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "pimg_generation_mode": "main_image",
            "selected_marketplace_site_id": "amazon_us",
            "main_product_image_request": {
                "product_name": "Mug",
                "marketplace_site_id": "amazon_jp",
            },
            "main_selected_layout_assets_by_type": {},
            "main_plan_form_epoch": 2,
        }

        def _sync_side_effect():
            request_dict = dict(session["main_product_image_request"])
            request_dict["marketplace_site_id"] = session["selected_marketplace_site_id"]
            session["main_product_image_request"] = request_dict
            return MagicMock(marketplace_site_id="amazon_us")

        with (
            patch.object(pim.st, "session_state", session),
            patch.object(pim, "mget", side_effect=lambda base, mode=None, default=None: {
                "selected_layout_assets_by_type": session.get("main_selected_layout_assets_by_type", {}),
                "product_image_request": session.get("main_product_image_request"),
                "product_image_plan": None,
                "plan_form_epoch": session.get("main_plan_form_epoch", 0),
            }.get(base, default)),
            patch.object(pim, "mset") as mock_mset,
            patch.object(pim, "_sync_request_from_session", side_effect=_sync_side_effect) as mock_sync,
        ):
            pim.finalize_restored_planner_state("main_image")

        mock_sync.assert_called_once()
        assert session["main_product_image_request"]["marketplace_site_id"] == "amazon_us"
        mock_mset.assert_any_call("plan_form_epoch", 3, "main_image")

    def test_gallery_regen_detects_zh_change(self) -> None:
        from src.listing.image_generation.dto import HumanRevision
        from src.observability.dashboard.pages import product_image_manager as pim

        revision = HumanRevision()
        assert pim._gallery_regen_has_substantive_changes(
            revision,
            "white_bg",
            0,
            edited_zh_clean="新的中文 Prompt",
            baseline_zh="旧的中文 Prompt",
            variant_notes="",
            previous_variant_notes="",
        )

    def test_gallery_regen_detects_existing_override_without_zh_change(self) -> None:
        from src.listing.image_generation.dto import HumanRevision
        from src.observability.dashboard.pages import product_image_manager as pim

        revision = HumanRevision(prompt_overrides={"white_bg": {0: "Custom prompt"}})
        assert pim._gallery_regen_has_substantive_changes(
            revision,
            "white_bg",
            0,
            edited_zh_clean="same",
            baseline_zh="same",
            variant_notes="",
            previous_variant_notes="",
        )

    def test_gallery_regen_no_changes_when_unchanged(self) -> None:
        from src.listing.image_generation.dto import HumanRevision
        from src.observability.dashboard.pages import product_image_manager as pim

        revision = HumanRevision()
        assert not pim._gallery_regen_has_substantive_changes(
            revision,
            "white_bg",
            0,
            edited_zh_clean="same text",
            baseline_zh="same text",
            variant_notes="note",
            previous_variant_notes="note",
        )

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

    def test_gallery_visible_image_types_includes_generated_off_selection(self, tmp_path) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_path = tmp_path / "white_bg.png"
        image_path.write_bytes(b"x")
        plan = {"selected_image_types": ["product_scene"]}
        generated = {
            "white_bg": {
                0: {"file_path": str(image_path)},
            }
        }
        with patch.object(pim, "mget", return_value=generated):
            visible = pim._gallery_visible_image_types(plan)

        assert "product_scene" in visible
        assert "white_bg" in visible

    def test_gallery_visible_image_types_selected_only_when_no_generated(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {"selected_image_types": ["white_bg", "product_scene"]}
        with patch.object(pim, "mget", return_value={}):
            visible = pim._gallery_visible_image_types(plan)

        assert visible == ["white_bg", "product_scene"]

    def test_image_types_with_generated_results_skips_missing_files(self, tmp_path) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        existing = tmp_path / "exists.png"
        existing.write_bytes(b"x")
        generated = {
            "white_bg": {
                0: {"file_path": str(existing)},
            },
            "product_scene": {
                0: {"file_path": str(tmp_path / "missing.png")},
            },
        }
        with patch.object(pim, "mget", return_value=generated):
            result = pim._image_types_with_generated_results()

        assert result == ["white_bg"]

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
            "image_plan": [
                {
                    "image_type": "usage_scenario",
                    "persona": "office_worker_female",
                    "scene": "modern_office",
                    "description": "旧创意描述：单场景居中",
                }
            ],
        }
        new_plan = {
            **PLANNING_DICT,
            "layout_reference": {
                "layout_reference_brief_zh": "【排版参考 1】新 VLM 描述",
                "source_image_count": 2,
            },
            "image_plan": [
                {
                    "image_type": "usage_scenario",
                    "persona": "office_worker_female",
                    "scene": "modern_office",
                    "description": "新创意描述：左右分屏双环境",
                }
            ],
        }
        merged = pim._merge_plan_preserving_edits(old_plan, new_plan)
        assert merged["layout_reference"]["layout_reference_brief_zh"] == "【排版参考 1】新 VLM 描述"

        merged_with_layout_change = pim._merge_plan_preserving_edits(
            old_plan,
            new_plan,
            layout_changed=True,
        )
        usage_item = merged_with_layout_change["image_plan"][0]
        assert usage_item["description"] == "新创意描述：左右分屏双环境"
        assert usage_item["persona"] == "office_worker_female"

    def test_merge_plan_preserving_edits_keeps_description_when_layout_unchanged(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "用户手动编辑的旧描述",
                }
            ]
        }
        new_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "new buyer",
                    "scene": "new office",
                    "description": "LLM 新生成描述",
                }
            ]
        }
        merged = pim._merge_plan_preserving_edits(
            old_plan,
            new_plan,
            layout_changed=False,
        )
        assert merged["image_plan"][0]["description"] == "用户手动编辑的旧描述"

    def test_merge_plan_preserving_edits_refreshes_description_when_layout_changed(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "旧排版下的描述",
                }
            ]
        }
        new_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "new buyer",
                    "scene": "new office",
                    "description": "新排版下的描述",
                }
            ]
        }
        merged = pim._merge_plan_preserving_edits(
            old_plan,
            new_plan,
            layout_changed=True,
        )
        assert merged["image_plan"][0]["description"] == "新排版下的描述"
        assert merged["image_plan"][0]["persona"] == "buyer"

    def test_merge_plan_preserving_edits_refreshes_only_changed_slot_layout(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        old_plan = {
            "layout_reference_by_type": {
                "white_bg": {"source_asset_ids": ["pure_white_studio"]},
                "usage_scenario": {"source_asset_ids": ["usage_environment_dual"]},
            },
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "白底旧描述",
                },
                {
                    "image_type": "usage_scenario",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "运用旧描述",
                },
            ],
        }
        new_plan = {
            "layout_reference_by_type": {
                "white_bg": {"source_asset_ids": ["pure_white_studio"]},
                "usage_scenario": {"source_asset_ids": ["lifestyle_scene_atmosphere"]},
            },
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "persona": "new buyer",
                    "scene": "new office",
                    "description": "白底新描述",
                },
                {
                    "image_type": "usage_scenario",
                    "persona": "new buyer",
                    "scene": "new office",
                    "description": "运用新描述：生活方式单场景",
                },
            ],
        }
        merged = pim._merge_plan_preserving_edits(
            old_plan,
            new_plan,
            layout_changed=False,
        )
        by_type = {item["image_type"]: item for item in merged["image_plan"]}
        assert by_type["white_bg"]["description"] == "白底旧描述"
        assert by_type["usage_scenario"]["description"] == "运用新描述：生活方式单场景"

    def test_apply_layout_reference_to_plan_descriptions(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "layout_reference_by_type": {
                "usage_scenario": {
                    "source_asset_ids": ["usage_environment_dual"],
                    "layout_reference_brief_zh": (
                        "布局要求：\n\n"
                        "横版左右分屏，展示同一产品在两种不同运用环境中的使用方式。\n\n"
                        "ON-IMAGE 文案策略（关键）：\n"
                        "- 禁止编造占位文案。"
                    ),
                }
            },
            "image_plan": [
                {
                    "image_type": "usage_scenario",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "",
                }
            ],
        }
        updated = pim._apply_layout_reference_to_plan_descriptions(plan, refresh=True)
        description = updated["image_plan"][0]["description"]
        assert "【主体位置】" in description
        assert "分屏" in description
        assert "ON-IMAGE" not in description

        unchanged = pim._apply_layout_reference_to_plan_descriptions(plan, refresh=False)
        assert unchanged["image_plan"][0]["description"] == ""

    def test_backfill_plan_layout_reference_for_legacy_plan(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        legacy_plan = {
            "image_plan": [
                {
                    "image_type": "usage_scenario",
                    "persona": "buyer",
                    "scene": "office",
                    "description": "",
                }
            ],
            "default_template_bindings": {
                "usage_scenario": "usage_scenario_banner",
            },
        }
        request = {
            "selected_layout_assets_by_type": {"usage_scenario": "usage_environment_dual"},
        }
        filled = pim._backfill_plan_layout_reference(
            legacy_plan,
            request,
            generation_mode="main_image",
            layout_assets_by_type={"usage_scenario": "usage_environment_dual"},
        )
        assert filled.get("layout_reference_by_type")
        ref = filled["layout_reference_by_type"]["usage_scenario"]
        assert ref.get("source_asset_ids") == ["usage_environment_dual"]
        assert "分屏" in (ref.get("layout_reference_brief_zh") or "")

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
        assert request["product_detail_images"] == []
        assert request["product_composition_images"] == []

    def test_append_product_reference_paths_dedupes(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "pimg_generation_mode": "main_image",
            "main_product_image_request": {
                "product_detail_images": ["/tmp/a.jpg"],
                "product_images": ["/tmp/a.jpg"],
                "product_image": "/tmp/a.jpg",
            },
        }
        with patch.object(pim.st, "session_state", session), patch.object(
            pim, "maybe_update_current_planner_session"
        ):
            pim._append_product_reference_paths("detail", ["/tmp/a.jpg", "/tmp/b.jpg"])
        request = session[pim.sk("product_image_request")]
        assert request["product_detail_images"] == ["/tmp/a.jpg", "/tmp/b.jpg"]
        assert request["product_image"] == "/tmp/a.jpg"

    def test_remove_product_reference_at_detail(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "pimg_generation_mode": "main_image",
            "main_product_image_request": {
                "product_detail_images": ["/tmp/a.jpg", "/tmp/b.jpg", "/tmp/c.jpg"],
                "product_images": ["/tmp/a.jpg", "/tmp/b.jpg", "/tmp/c.jpg"],
                "product_image": "/tmp/a.jpg",
            },
        }
        with patch.object(pim.st, "session_state", session), patch.object(
            pim, "maybe_update_current_planner_session"
        ):
            pim._remove_product_reference_at("detail", 1)
        request = session[pim.sk("product_image_request")]
        assert request["product_detail_images"] == ["/tmp/a.jpg", "/tmp/c.jpg"]
        assert request["product_image"] == "/tmp/a.jpg"

    def test_remove_product_reference_at_composition(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session = {
            "pimg_generation_mode": "main_image",
            "main_product_image_request": {
                "product_detail_images": [],
                "product_composition_images": ["/tmp/x.jpg", "/tmp/y.jpg"],
                "product_images": [],
                "product_image": None,
            },
        }
        with patch.object(pim.st, "session_state", session), patch.object(
            pim, "maybe_update_current_planner_session"
        ):
            pim._remove_product_reference_at("composition", 0)
        request = session[pim.sk("product_image_request")]
        assert request["product_composition_images"] == ["/tmp/y.jpg"]
        assert request["product_image"] == "/tmp/y.jpg"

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

    def test_build_request_carries_forbidden_elements(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(
            pim.st.session_state,
            "get",
            side_effect=lambda key, default=None: default,
        ):
            request = pim._build_request(
                "Travel Mug",
                ["/tmp/ref.png"],
                forbidden_elements="竞品 logo、水印",
            )
        assert request.forbidden_elements == "竞品 logo、水印"

        with patch.object(
            pim.st.session_state,
            "get",
            side_effect=lambda key, default=None: default,
        ):
            empty = pim._build_request("Travel Mug", ["/tmp/ref.png"], forbidden_elements="  ")
        assert empty.forbidden_elements is None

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
            patch.object(pim, "_resolved_template_id_for_slot", return_value="white_background_banner"),
            patch.object(pim.st, "progress", return_value=MagicMock()),
            patch.object(pim.st, "empty", return_value=MagicMock()),
            patch.object(pim, "_run_image_generation") as mock_run,
        ):
            pim._launch_slot_preview("white_bg", skip_success=False, planning_dict=plan)

        mock_run.assert_called_once()
        kwargs = mock_run.call_args.kwargs
        assert kwargs["image_types"] == ["white_bg"]
        assert kwargs["variant_indices"] == [0]
        assert kwargs["skip_success"] is False
        assert kwargs["planning_dict"] is plan

    def test_launch_slot_preview_rejects_unselected_slot(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["product_material"],
        }
        with (
            patch.object(pim, "_sync_request_from_session", return_value=MagicMock()),
            patch.object(pim.st, "error") as mock_error,
            patch.object(pim, "_run_image_generation") as mock_run,
        ):
            pim._launch_slot_preview("white_bg", skip_success=True, planning_dict=plan)

        mock_error.assert_called_once()
        mock_run.assert_not_called()

    def test_apply_iteration_base_for_wan_sets_path(self, tmp_path) -> None:
        from src.listing.image_generation.dto import HumanRevision
        from src.observability.dashboard.pages import product_image_manager as pim

        image_path = tmp_path / "gen.png"
        image_path.write_bytes(b"x")
        revision = HumanRevision()
        with patch.object(pim, "_is_wan_image_provider", return_value=True):
            applied = pim._apply_iteration_base_for_wan(
                revision, "white_bg", 0, str(image_path)
            )
        assert applied is True
        assert revision.variant_iteration_base["white_bg"][0] == str(image_path.resolve())

    def test_apply_iteration_base_for_wan_skips_non_wan(self, tmp_path) -> None:
        from src.listing.image_generation.dto import HumanRevision
        from src.observability.dashboard.pages import product_image_manager as pim

        image_path = tmp_path / "gen.png"
        image_path.write_bytes(b"x")
        revision = HumanRevision(
            variant_iteration_base={"white_bg": {0: "/old/path.png"}},
        )
        with patch.object(pim, "_is_wan_image_provider", return_value=False):
            applied = pim._apply_iteration_base_for_wan(
                revision, "white_bg", 0, str(image_path)
            )
        assert applied is False
        assert "white_bg" not in revision.variant_iteration_base

    def test_can_show_modify_image_button_requires_wan_and_file(self, tmp_path) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_path = tmp_path / "gen.png"
        image_path.write_bytes(b"x")
        generated = {
            "white_bg": {
                0: {"file_path": str(image_path)},
            }
        }
        with (
            patch.object(pim, "_is_wan_image_provider", return_value=True),
            patch.object(pim, "mget", return_value=generated),
        ):
            assert pim._can_show_modify_image_button("white_bg", 0) is True
        with patch.object(pim, "_is_wan_image_provider", return_value=False):
            assert pim._can_show_modify_image_button("white_bg", 0) is False

    def test_commit_creative_plan_state_persists_plan_and_templates(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        updated_plan = {
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "description": "用户修改后的创意描述",
                }
            ]
        }
        overrides = {"white_bg": "white_background_banner"}
        inputs_map = {"white_bg": {"title": "New Title"}}
        session: dict = {}

        def _setitem(key, value):
            session[key] = value

        with (
            patch.object(pim.st, "session_state", session),
            patch.object(pim, "sk", side_effect=lambda name: name),
            patch.object(pim, "_sync_request_from_session") as mock_sync,
            patch.object(pim, "maybe_update_current_planner_session") as mock_update,
        ):
            pim._commit_creative_plan_state(
                updated_plan,
                overrides=overrides,
                inputs_map=inputs_map,
            )

        assert session["product_image_plan"] is updated_plan
        assert session["template_overrides"] == overrides
        assert session["template_inputs_map"] == inputs_map
        mock_sync.assert_called_once()
        mock_update.assert_called_once()

    def test_launch_slot_modify_passes_updated_planning_dict(self, tmp_path) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_path = tmp_path / "gen.png"
        image_path.write_bytes(b"x")
        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["white_bg"],
            "image_plan": [
                {
                    "image_type": "white_bg",
                    "description": "修改后的槽位创意描述",
                }
            ],
        }
        request = MagicMock()
        with (
            patch.object(pim, "_sync_request_from_session", return_value=request),
            patch.object(pim, "_resolved_template_id_for_slot", return_value="white_background_banner"),
            patch.object(pim, "_slot_generated_file_path", return_value=str(image_path)),
            patch.object(pim, "_human_revision_from_session", return_value=MagicMock(variant_iteration_base={})),
            patch.object(pim, "_apply_iteration_base_for_wan", return_value=True),
            patch.object(pim, "_save_human_revision_to_session"),
            patch.object(pim.st, "progress", return_value=MagicMock()),
            patch.object(pim.st, "empty", return_value=MagicMock()),
            patch.object(pim, "_run_image_generation") as mock_run,
        ):
            pim._launch_slot_modify("white_bg", planning_dict=plan)

        mock_run.assert_called_once()
        kwargs = mock_run.call_args.kwargs
        assert kwargs["planning_dict"] is plan
        assert kwargs["planning_dict"]["image_plan"][0]["description"] == "修改后的槽位创意描述"

    def test_sync_image_plan_from_widget_state_reads_session(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_plan = [
            {
                "image_type": "white_bg",
                "persona": "old persona",
                "scene": "old scene",
                "description": "old desc",
                "width": 1000,
                "height": 1000,
            }
        ]
        session = {
            "plan_item_persona_white_bg_0_3": "new persona",
            "plan_item_scene_white_bg_0_3": "new scene",
            "plan_item_desc_white_bg_0_3": "【主体位置】\n新描述",
            "plan_item_width_white_bg_0_3": 1200,
            "plan_item_height_white_bg_0_3": 1500,
        }
        with patch.object(pim.st, "session_state", session):
            synced = pim._sync_image_plan_from_widget_state(image_plan, plan_epoch=3)

        assert synced[0]["persona"] == "new persona"
        assert synced[0]["scene"] == "new scene"
        assert "新描述" in synced[0]["description"]
        assert synced[0]["width"] == 1200
        assert synced[0]["height"] == 1500

    def test_clear_gallery_revision_for_slot_clears_overrides_only(self) -> None:
        from src.listing.image_generation.dto import HumanRevision
        from src.observability.dashboard.pages import product_image_manager as pim

        revision = HumanRevision(
            prompt_overrides={"white_bg": {0: "override"}},
            variant_revision_notes={"white_bg": {0: "note"}},
            prompt_zh_overrides={"white_bg": {0: "中文"}},
            slot_layout_rules_text={"white_bg": "layout rules"},
        )
        pim._clear_gallery_revision_for_slot(revision, "white_bg", [0])

        assert revision.prompt_overrides == {}
        assert revision.variant_revision_notes == {}
        assert revision.prompt_zh_overrides == {}
        assert revision.slot_layout_rules_text["white_bg"] == "layout rules"

    def test_launch_slot_modify_clears_revision_and_reruns(self, tmp_path) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        image_path = tmp_path / "gen.png"
        image_path.write_bytes(b"x")
        plan = {
            "default_template_bindings": {"white_bg": "white_background_banner"},
            "selected_image_types": ["white_bg"],
            "image_plan": [{"image_type": "white_bg", "description": "desc"}],
        }
        request = MagicMock()
        revision = MagicMock(variant_iteration_base={})
        with (
            patch.object(pim, "_sync_request_from_session", return_value=request),
            patch.object(pim, "_resolved_template_id_for_slot", return_value="white_background_banner"),
            patch.object(pim, "_slot_generated_file_path", return_value=str(image_path)),
            patch.object(pim, "_human_revision_from_session", return_value=revision),
            patch.object(pim, "_apply_iteration_base_for_wan", return_value=True),
            patch.object(pim, "_clear_gallery_revision_for_slot") as mock_clear,
            patch.object(pim, "_save_human_revision_to_session"),
            patch.object(pim.st, "progress", return_value=MagicMock()),
            patch.object(pim.st, "empty", return_value=MagicMock()),
            patch.object(pim.st, "rerun") as mock_rerun,
            patch.object(pim, "_run_image_generation"),
            patch.object(pim, "current_mode", return_value="main_image"),
        ):
            pim._launch_slot_modify("white_bg", planning_dict=plan)

        mock_clear.assert_called_once_with(revision, "white_bg", [0])
        mock_rerun.assert_called_once()

    def test_render_gallery_has_no_modify_button(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        source = Path(pim.__file__).read_text(encoding="utf-8")
        assert "btn_gallery_modify_" not in source
        assert "if modify_clicked:" not in source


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

    def test_default_batch_set_count_main_image(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="main_image"):
            assert pim._default_batch_set_count() == 5

    def test_batch_set_options_main_image_eight_types(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="main_image"):
            options = pim._batch_set_options(8)
        assert len(options) == 5
        assert options[0] == ("1 套（8 张）", [0])
        assert options[-1] == ("5 套（40 张）", [0, 1, 2, 3, 4])

    def test_batch_set_options_main_image_two_types(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="main_image"):
            options = pim._batch_set_options(2)
        assert options[0] == ("1 套（2 张）", [0])
        assert options[-1] == ("5 套（10 张）", [0, 1, 2, 3, 4])

    def test_batch_set_options_aplus_six_types(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="aplus"):
            options = pim._batch_set_options(6)
        assert len(options) == 2
        assert options[0] == ("1 套（6 张）", [0])
        assert options[1] == ("2 套（12 张）", [0, 1])

    def test_variant_indices_for_batch_set_label(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim, "current_mode", return_value="main_image"):
            indices = pim._variant_indices_for_batch_set_label(8, "3 套（24 张）")
        assert indices == [0, 1, 2]


class TestReferenceImageDisplay:
    def test_resolve_reference_display_sources_prefers_uploaded(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        uploaded = [MagicMock(name="a.jpg"), MagicMock(name="b.jpg")]
        sources = pim._resolve_reference_display_sources(
            uploaded,
            ["/tmp/saved.png"],
            label_prefix="细节",
        )
        assert len(sources) == 2
        assert sources[0][0] == "细节 #1"
        assert sources[0][1] is uploaded[0]

    def test_resolve_reference_display_sources_uses_saved_paths(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        sources = pim._resolve_reference_display_sources(
            None,
            ["/tmp/a.png", "/tmp/b.png", "/tmp/a.png"],
            label_prefix="构图",
        )
        assert sources == [
            ("构图 #1", "/tmp/a.png"),
            ("构图 #2", "/tmp/b.png"),
        ]

    def test_paths_to_display_sources_dedupes(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        sources = pim._paths_to_display_sources(["/tmp/a.png", "/tmp/a.png", ""])
        assert sources == [("参考图 #1", "/tmp/a.png")]

    def test_render_reference_image_grid_calls_st_image(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        mock_col = MagicMock()
        mock_col.__enter__ = MagicMock(return_value=mock_col)
        mock_col.__exit__ = MagicMock(return_value=False)
        mock_path = MagicMock()
        mock_path.is_file.return_value = True
        with (
            patch.object(pim.st, "columns", return_value=[mock_col, mock_col]),
            patch.object(pim.st, "caption"),
            patch.object(pim.st, "image") as mock_image,
            patch.object(pim, "Path", return_value=mock_path),
        ):
            pim._render_reference_image_grid(
                [("细节 #1", "/tmp/a.png"), ("细节 #2", "/tmp/b.png")],
                key_prefix="test_grid",
            )
        assert mock_image.call_count == 2
        assert mock_image.call_args.kwargs["width"] == 120

    def test_apply_pending_workspace_clear_runs_clear_when_flag_set(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session_state = {"_pending_clear_workspace": True}
        with (
            patch.object(pim, "st") as mock_st,
            patch.object(pim, "_clear_current_planner_workspace") as mock_clear,
        ):
            mock_st.session_state = session_state
            applied = pim._apply_pending_workspace_clear("main_image")
        assert applied is True
        mock_clear.assert_called_once_with("main_image")
        assert "_pending_clear_workspace" not in session_state

    def test_apply_pending_workspace_clear_noop_without_flag(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        session_state: dict[str, bool] = {}
        with (
            patch.object(pim, "st") as mock_st,
            patch.object(pim, "_clear_current_planner_workspace") as mock_clear,
        ):
            mock_st.session_state = session_state
            applied = pim._apply_pending_workspace_clear("main_image")
        assert applied is False
        mock_clear.assert_not_called()

    def test_render_reference_image_grid_shows_empty_message(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        with patch.object(pim.st, "caption") as mock_caption:
            pim._render_reference_image_grid(
                [],
                key_prefix="test_empty",
                empty_message="无参考图",
            )
        mock_caption.assert_called_once_with("无参考图")

    def test_save_layout_asset_with_upload_paths_saves_each_index(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.dto import LayoutAsset

        asset = LayoutAsset(asset_id="user_test", display_name="Test")
        with (
            patch.object(pim.Path, "read_bytes", return_value=b"png"),
            patch.object(pim, "VisualAssetStorage") as mock_storage_cls,
        ):
            mock_storage = mock_storage_cls.return_value
            mock_storage.save_layout_asset.side_effect = lambda current, **kwargs: current
            saved = pim._save_layout_asset_with_upload_paths(
                asset,
                ["/tmp/one.png", "/tmp/two.png"],
            )
        assert saved is asset
        assert mock_storage.save_layout_asset.call_count == 2
        assert mock_storage.save_layout_asset.call_args_list[0].kwargs["image_index"] == 0
        assert mock_storage.save_layout_asset.call_args_list[1].kwargs["image_index"] == 1

    def test_planner_session_generated_sources_limits_and_counts_extra(self) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim
        from src.listing.image_generation.planner_session_store import PlannerSessionRecord

        record = PlannerSessionRecord(
            id="abc123",
            title="Test",
            mode="main_image",
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
            snapshot={
                "mode_state": {
                    "product_image_generated": {
                        "white_bg": {
                            0: {"file_path": "/tmp/w0.png"},
                        }
                    }
                }
            },
        )
        with (
            patch.object(
                pim,
                "resolve_generated_image_paths",
                return_value={
                    "white_bg": {
                        i: {"file_path": f"/tmp/w{i}.png"}
                        for i in range(5)
                    }
                },
            ),
            patch.object(pim.Path, "is_file", return_value=True),
        ):
            sources, extra = pim._planner_session_generated_sources(record, max_count=4)
        assert len(sources) == 4
        assert extra == 1
        assert sources[0][0].startswith("白底")

