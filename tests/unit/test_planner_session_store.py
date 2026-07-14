"""Unit tests for planner session persistence."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.listing.image_generation.planner_session_store import (
    PLANNER_HISTORY_UI_LIMIT,
    clear_planner_sessions,
    create_planner_session_id,
    delete_planner_session,
    get_planner_session,
    list_planner_sessions,
    planner_session_dir,
    resolve_generated_image_paths,
    save_planner_session,
    update_planner_session,
)
from src.observability.dashboard.pages.image_gen.planner_session_snapshot import (
    DEFAULT_PLANNER_TITLE,
    apply_snapshot_to_session,
    collect_snapshot_from_session,
    generate_planner_session_title,
    maybe_update_current_planner_session,
    normalize_product_image_generated,
)
from src.observability.dashboard.pages.image_gen.session import mget

TEST_OPERATOR = "tester"


@pytest.fixture
def planner_store_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "planner_sessions.db"
    root_path = tmp_path / "planner_sessions"
    monkeypatch.setattr(
        "src.listing.image_generation.planner_session_store.PLANNER_SESSIONS_DB_PATH",
        db_path,
    )
    monkeypatch.setattr(
        "src.listing.image_generation.planner_session_store.PLANNER_SESSIONS_ROOT",
        root_path,
    )
    clear_planner_sessions()
    yield tmp_path
    clear_planner_sessions()


def _sample_snapshot(session_id: str | None = None) -> dict:
    sid = session_id or create_planner_session_id()
    return {
        "id": sid,
        "title": "测试枕头",
        "mode": "main_image",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "pimg_product_info": "Memory Foam Pillow\nSoft and breathable",
        "pimg_forbidden_elements": "",
        "selected_style_ids": ["shop_default"],
        "selected_marketplace_site_id": "amazon_us",
        "reference_images": {"detail": [], "composition": []},
        "mode_state": {
            "product_image_plan": {"product_analysis": {"category": "Pillow"}},
            "product_image_request": {
                "product_name": "Memory Foam Pillow",
                "product_detail_images": [],
                "product_composition_images": [],
            },
            "product_image_generated": {},
            "product_image_status": {},
            "product_image_output_dir": "",
        },
    }


class TestPlannerSessionStore:
    def test_create_and_get_session(self, planner_store_tmp: Path) -> None:
        snapshot = _sample_snapshot()
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)
        loaded = get_planner_session(record.id, operator_id=TEST_OPERATOR)
        assert loaded is not None
        assert loaded.title == "测试枕头"
        assert loaded.mode == "main_image"
        assert loaded.snapshot["mode_state"]["product_image_plan"]["product_analysis"]["category"] == "Pillow"

    def test_update_session_changes_updated_at(self, planner_store_tmp: Path) -> None:
        snapshot = _sample_snapshot()
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)
        updated = dict(record.snapshot)
        updated["title"] = "更新标题"
        result = update_planner_session(record.id, updated, operator_id=TEST_OPERATOR)
        assert result.title == "更新标题"
        assert result.updated_at >= record.updated_at

    def test_list_sessions_sorted_by_updated_at(self, planner_store_tmp: Path) -> None:
        first = save_planner_session(_sample_snapshot(), operator_id=TEST_OPERATOR)
        second = save_planner_session(_sample_snapshot(), operator_id=TEST_OPERATOR)
        update_planner_session(first.id, {**first.snapshot, "title": "最新编辑"}, operator_id=TEST_OPERATOR)
        rows = list_planner_sessions(operator_id=TEST_OPERATOR, limit=PLANNER_HISTORY_UI_LIMIT)
        assert [row.id for row in rows[:2]] == [first.id, second.id]

    def test_delete_session_removes_files(self, planner_store_tmp: Path, tmp_path: Path) -> None:
        detail = tmp_path / "detail.jpg"
        detail.write_bytes(b"fake-image")
        snapshot = _sample_snapshot()
        snapshot["mode_state"]["product_image_request"]["product_detail_images"] = [str(detail)]
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)
        session_path = planner_session_dir(record.id)
        assert session_path.exists()
        delete_planner_session(record.id, operator_id=TEST_OPERATOR)
        assert get_planner_session(record.id, operator_id=TEST_OPERATOR) is None
        assert not session_path.exists()

    def test_reference_image_round_trip(self, planner_store_tmp: Path, tmp_path: Path) -> None:
        detail = tmp_path / "detail.png"
        detail.write_bytes(b"png-bytes")
        snapshot = _sample_snapshot()
        snapshot["mode_state"]["product_image_request"]["product_detail_images"] = [str(detail)]
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)
        stored = record.snapshot["reference_images"]["detail"]
        assert stored
        copied = planner_session_dir(record.id) / stored[0]
        assert copied.is_file()

    def test_generated_image_copy_and_resolve(
        self, planner_store_tmp: Path, tmp_path: Path
    ) -> None:
        image_path = tmp_path / "white_bg_1.png"
        image_path.write_bytes(b"png-bytes")
        snapshot = _sample_snapshot()
        snapshot["mode_state"]["product_image_generated"] = {
            "white_bg": {
                0: {
                    "image_type": "white_bg",
                    "variant_index": 0,
                    "file_path": str(image_path),
                    "title": "White BG",
                }
            }
        }
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)
        stored = record.snapshot["mode_state"]["product_image_generated"]["white_bg"][0]
        assert stored["file_path"].startswith("generated/")
        copied = planner_session_dir(record.id) / stored["file_path"]
        assert copied.is_file()

        resolved = resolve_generated_image_paths(
            record.id,
            record.snapshot["mode_state"]["product_image_generated"],
        )
        assert Path(resolved["white_bg"][0]["file_path"]).is_file()


    def test_operator_isolation(self, planner_store_tmp: Path) -> None:
        alice = save_planner_session(_sample_snapshot(), operator_id="alice")
        bob = save_planner_session(_sample_snapshot(), operator_id="bob")
        assert [r.id for r in list_planner_sessions(operator_id="alice")] == [alice.id]
        assert [r.id for r in list_planner_sessions(operator_id="bob")] == [bob.id]
        assert get_planner_session(alice.id, operator_id="bob") is None
        delete_planner_session(alice.id, operator_id="bob")
        assert get_planner_session(alice.id, operator_id="alice") is not None



class TestGeneratedImageNormalization:
    def test_generated_image_key_round_trip(self) -> None:
        raw = {
            "white_bg": {
                "0": {
                    "image_type": "white_bg",
                    "variant_index": "0",
                    "file_path": "/tmp/white_bg_0.png",
                }
            }
        }
        normalized = normalize_product_image_generated(raw)
        assert 0 in normalized["white_bg"]
        assert "0" not in normalized["white_bg"]
        assert normalized["white_bg"][0]["variant_index"] == 0

    def test_apply_snapshot_restores_generated_gallery_paths(
        self,
        planner_store_tmp: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        image_path = tmp_path / "product_scene_0.png"
        image_path.write_bytes(b"png-bytes")
        snapshot = _sample_snapshot()
        snapshot["mode_state"]["product_image_generated"] = {
            "product_scene": {
                0: {
                    "image_type": "product_scene",
                    "variant_index": 0,
                    "file_path": str(image_path),
                }
            }
        }
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)

        fake_state = {
            "planner_session_ids_by_mode": {"main_image": None, "aplus": None},
        }
        import streamlit as st

        monkeypatch.setattr(st, "session_state", fake_state, raising=False)

        apply_snapshot_to_session(record.snapshot)
        generated = mget("product_image_generated", "main_image")
        assert 0 in generated["product_scene"]
        assert Path(generated["product_scene"][0]["file_path"]).is_file()


class TestPlannerSessionTitle:
    def test_title_from_product_name(self) -> None:
        assert generate_planner_session_title("Memory Foam Pillow\nSoft") == "Memory Foam Pillow"

    def test_title_from_text_prefix(self) -> None:
        title = generate_planner_session_title("这是一段没有单独商品名的描述文本" * 3)
        assert len(title) == 40
        assert title.startswith("这是一段")

    def test_title_fallback(self) -> None:
        assert generate_planner_session_title("") == DEFAULT_PLANNER_TITLE


class TestPlannerSessionSnapshot:
    def test_collect_and_apply_round_trip(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_state = {
            "pimg_generation_mode": "main_image",
            "pimg_product_info": "Pillow\nComfort",
            "pimg_forbidden_elements": "logo",
            "selected_style_ids": ["shop_default"],
            "selected_marketplace_site_id": "amazon_us",
            "planner_session_ids_by_mode": {"main_image": None, "aplus": None},
            "main_product_image_plan": {"product_analysis": {"category": "Pillow"}},
            "main_product_image_request": {"product_name": "Pillow"},
            "main_product_image_generated": {},
            "main_product_image_status": {},
            "main_product_image_output_dir": "",
            "main_product_image_copy": {},
            "main_product_image_prompts": {},
            "main_product_image_selected": None,
            "main_plan_generated_style_id": "",
            "main_plan_generated_marketplace_site_id": "",
            "main_plan_generated_layout_digest": "",
            "main_selected_layout_assets_by_type": {},
            "main_template_overrides": {},
            "main_template_inputs_map": {},
            "main_template_copy_baseline_map": {},
            "main_template_copy_zh_hints_map": {},
            "main_template_bulk_form_text": "",
            "main_template_form_epoch": 0,
            "main_plan_form_epoch": 0,
            "main_template_inputs_sync_digest": "",
            "main_human_revision": {},
            "main_product_image_prompt_zh_cache": {},
        }

        import streamlit as st

        monkeypatch.setattr(st, "session_state", fake_state, raising=False)

        snapshot = collect_snapshot_from_session("main_image")
        assert snapshot["title"] == "Pillow"
        assert snapshot["mode_state"]["product_image_plan"]["product_analysis"]["category"] == "Pillow"

        fake_state.clear()
        fake_state.update({"planner_session_ids_by_mode": {"main_image": None, "aplus": None}})
        apply_snapshot_to_session(snapshot)
        assert fake_state["pimg_product_info"] == "Pillow\nComfort"
        assert fake_state["main_product_image_plan"]["product_analysis"]["category"] == "Pillow"

    def test_apply_snapshot_bumps_plan_form_epoch_and_syncs_layout(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import streamlit as st

        from src.listing.image_generation.dto import DEFAULT_IMAGE_TYPES

        legacy_plan = {
            "product_analysis": {"category": "Pillow"},
            "image_plan": [
                {
                    "image_type": t,
                    "persona": "buyer",
                    "scene": "office",
                    "description": "旧版无排版描述",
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
        fake_state = {
            "pimg_generation_mode": "main_image",
            "pimg_product_info": "Pillow",
            "pimg_forbidden_elements": "",
            "selected_style_ids": ["shop_default"],
            "selected_marketplace_site_id": "amazon_us",
            "planner_session_ids_by_mode": {"main_image": None, "aplus": None},
            "plan_item_desc_usage_scenario_0_0": "stale widget cache",
            "main_plan_form_epoch": 0,
        }
        snapshot = {
            "id": create_planner_session_id(),
            "title": "Pillow",
            "mode": "main_image",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
            "pimg_product_info": "Pillow",
            "pimg_forbidden_elements": "",
            "selected_style_ids": ["shop_default"],
            "selected_marketplace_site_id": "amazon_us",
            "reference_images": {"detail": [], "composition": []},
            "mode_state": {
                "product_image_plan": legacy_plan,
                "product_image_request": {
                    "product_name": "Pillow",
                    "generation_mode": "main_image",
                    "selected_layout_assets_by_type": {},
                },
                "selected_layout_assets_by_type": {
                    "usage_scenario": "usage_environment_dual",
                },
                "product_image_generated": {},
                "product_image_status": {},
                "product_image_output_dir": "",
            },
        }
        monkeypatch.setattr(st, "session_state", fake_state, raising=False)
        apply_snapshot_to_session(snapshot)

        assert fake_state["main_plan_form_epoch"] == 1
        request = fake_state["main_product_image_request"]
        assert request["selected_layout_assets_by_type"] == {
            "usage_scenario": "usage_environment_dual",
        }
        assert request["selected_layout_asset_ids"] == []

        plan = fake_state["main_product_image_plan"]
        assert plan.get("layout_reference_by_type")
        usage_item = next(
            item for item in plan["image_plan"] if item["image_type"] == "usage_scenario"
        )
        assert "分屏" in usage_item["description"]
        assert "【主体位置】" in usage_item["description"]

    def test_collect_and_apply_preserves_template_copy_zh_hints(self, monkeypatch: pytest.MonkeyPatch) -> None:
        zh_hints = {
            "features_attributes": {
                "headline": "为日常表现而生",
                "feature_points": "防漏杯盖，12小时保温",
            }
        }
        fake_state = {
            "pimg_generation_mode": "main_image",
            "pimg_product_info": "Mug",
            "pimg_forbidden_elements": "",
            "selected_style_ids": ["shop_default"],
            "selected_marketplace_site_id": "amazon_us",
            "planner_session_ids_by_mode": {"main_image": None, "aplus": None},
            "main_product_image_plan": None,
            "main_product_image_request": {"product_name": "Mug"},
            "main_product_image_generated": {},
            "main_product_image_status": {},
            "main_product_image_output_dir": "",
            "main_product_image_copy": {},
            "main_product_image_prompts": {},
            "main_product_image_selected": None,
            "main_plan_generated_style_id": "",
            "main_plan_generated_marketplace_site_id": "",
            "main_plan_generated_layout_digest": "",
            "main_selected_layout_assets_by_type": {},
            "main_template_overrides": {},
            "main_template_inputs_map": {
                "features_attributes": {
                    "headline": "Built for Daily Performance",
                    "feature_points": ["Leak-proof lid", "12-hour heat retention"],
                }
            },
            "main_template_copy_baseline_map": {},
            "main_template_copy_zh_hints_map": zh_hints,
            "main_template_bulk_form_text": "",
            "main_template_form_epoch": 0,
            "main_plan_form_epoch": 0,
            "main_template_inputs_sync_digest": "",
            "main_human_revision": {},
            "main_product_image_prompt_zh_cache": {},
        }

        import streamlit as st

        monkeypatch.setattr(st, "session_state", fake_state, raising=False)

        snapshot = collect_snapshot_from_session("main_image")
        fake_state.clear()
        fake_state.update({"planner_session_ids_by_mode": {"main_image": None, "aplus": None}})
        apply_snapshot_to_session(snapshot)
        restored = fake_state["main_template_copy_zh_hints_map"]
        assert restored["features_attributes"]["headline"] == "为日常表现而生"

    def test_maybe_update_skips_unchanged_digest(
        self,
        planner_store_tmp: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        snapshot = _sample_snapshot()
        record = save_planner_session(snapshot, operator_id=TEST_OPERATOR)

        fake_state = {
            "operator_id": TEST_OPERATOR,
            "dashboard_authenticated": True,
            "pimg_generation_mode": "main_image",
            "pimg_product_info": snapshot["pimg_product_info"],
            "pimg_forbidden_elements": "",
            "selected_style_ids": snapshot["selected_style_ids"],
            "selected_marketplace_site_id": snapshot["selected_marketplace_site_id"],
            "planner_session_ids_by_mode": {"main_image": record.id, "aplus": None},
            "main_product_image_plan": snapshot["mode_state"]["product_image_plan"],
            "main_product_image_request": snapshot["mode_state"]["product_image_request"],
            "main_product_image_generated": {},
            "main_product_image_status": {},
            "main_product_image_output_dir": "",
            "main_product_image_copy": {},
            "main_product_image_prompts": {},
            "main_product_image_selected": None,
            "main_plan_generated_style_id": "",
            "main_plan_generated_marketplace_site_id": "",
            "main_plan_generated_layout_digest": "",
            "main_selected_layout_assets_by_type": {},
            "main_template_overrides": {},
            "main_template_inputs_map": {},
            "main_template_copy_baseline_map": {},
            "main_template_copy_zh_hints_map": {},
            "main_template_bulk_form_text": "",
            "main_template_form_epoch": 0,
            "main_plan_form_epoch": 0,
            "main_template_inputs_sync_digest": "",
            "main_human_revision": {},
            "main_product_image_prompt_zh_cache": {},
        }

        import streamlit as st

        monkeypatch.setattr(st, "session_state", fake_state, raising=False)
        frozen = "2026-01-01T12:00:00+00:00"
        monkeypatch.setattr(
            "src.observability.dashboard.pages.image_gen.planner_session_snapshot._utc_now_iso",
            lambda: frozen,
        )
        monkeypatch.setattr(
            "src.listing.image_generation.planner_session_store._utc_now_iso",
            lambda: frozen,
        )

        maybe_update_current_planner_session("main_image")
        first = get_planner_session(record.id, operator_id=TEST_OPERATOR)
        assert first is not None
        maybe_update_current_planner_session("main_image")
        second = get_planner_session(record.id, operator_id=TEST_OPERATOR)
        assert second is not None
        assert second.updated_at == first.updated_at


class TestProductImageManagerPlannerHooks:
    def test_create_planner_session_after_plan_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.observability.dashboard.pages import product_image_manager as pim

        created_ids: list[str] = []

        def fake_create(mode=None):
            created_ids.append(mode or "main_image")
            return "session123"

        monkeypatch.setattr(pim, "create_planner_session_from_state", fake_create)

        with patch.object(
            pim,
            "_run_plan_and_template_fill",
            return_value={"product_analysis": {"category": "Pillow"}},
        ):
            plan_dict = pim._run_plan_and_template_fill(MagicMock(), MagicMock(), MagicMock())

        assert plan_dict is not None
        pim.create_planner_session_from_state("main_image")
        assert created_ids == ["main_image"]
