"""Unit tests for image generation mode-scoped session helpers."""

from __future__ import annotations

from unittest.mock import patch

from src.observability.dashboard.pages.image_gen.session import mget, sk


class TestImageGenSession:
    def test_mget_reads_mode_scoped_template_copy_maps(self) -> None:
        session = {
            sk("template_copy_baseline_map", "aplus"): {
                "aplus_selling_points": {"headline": "Built for Daily Performance"},
            },
            sk("template_copy_zh_hints_map", "aplus"): {
                "aplus_selling_points": {"headline": "为日常表现而生"},
            },
            "pimg_generation_mode": "aplus",
        }
        with patch(
            "src.observability.dashboard.pages.image_gen.session.st.session_state",
            session,
        ):
            baseline = mget("template_copy_baseline_map") or {}
            hints = mget("template_copy_zh_hints_map") or {}

        assert baseline["aplus_selling_points"]["headline"] == "Built for Daily Performance"
        assert hints["aplus_selling_points"]["headline"] == "为日常表现而生"

    def test_mget_falls_back_to_legacy_unscoped_key(self) -> None:
        session = {
            "template_copy_zh_hints_map": {
                "features_attributes": {"headline": "为日常表现而生"},
            },
            "pimg_generation_mode": "main_image",
        }
        with patch(
            "src.observability.dashboard.pages.image_gen.session.st.session_state",
            session,
        ):
            hints = mget("template_copy_zh_hints_map") or {}

        assert hints["features_attributes"]["headline"] == "为日常表现而生"
