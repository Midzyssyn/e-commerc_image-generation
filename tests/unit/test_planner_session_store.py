"""Unit tests for planner session persistence (domain only)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.domain.image_generation.planning.planner_session_store import (
    PLANNER_HISTORY_UI_LIMIT,
    clear_planner_sessions,
    create_planner_session_id,
    delete_planner_session,
    get_planner_session,
    list_planner_sessions,
    normalize_product_image_generated,
    planner_session_dir,
    resolve_generated_image_paths,
    save_planner_session,
    update_planner_session,
)

TEST_OPERATOR = "tester"


@pytest.fixture
def planner_store_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "planner_sessions.db"
    root_path = tmp_path / "planner_sessions"
    monkeypatch.setattr(
        "backend.app.domain.image_generation.planning.planner_session_store.PLANNER_SESSIONS_DB_PATH",
        db_path,
    )
    monkeypatch.setattr(
        "backend.app.domain.image_generation.planning.planner_session_store.PLANNER_SESSIONS_ROOT",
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
