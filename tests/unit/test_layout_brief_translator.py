"""Unit tests for layout brief resolution with fresh asset reads."""

from __future__ import annotations

from backend.app.domain.image_generation.dto import (
    CreativePlanningResult,
    ImagePlanItem,
    LayoutReferenceResult,
    ProductAnalysis,
)
from backend.app.domain.image_generation.layout.layout_brief_translator import resolve_layout_brief_for_image_type


def _minimal_planning(
    layout_by_type: dict | None = None,
) -> CreativePlanningResult:
    return CreativePlanningResult(
        product_analysis=ProductAnalysis(
            category="test",
            material="mat",
            benefit="benefit",
        ),
        personas=[],
        scenes=[],
        image_plan=[
            ImagePlanItem(
                image_type="white_bg",
                persona="buyer",
                scene="home",
                description="plan",
            )
        ],
        layout_reference_by_type=layout_by_type or {},
    )


class TestResolveLayoutBriefForImageType:
    def test_returns_empty_for_image_generation(self) -> None:
        planning = _minimal_planning(
            {
                "white_bg": LayoutReferenceResult(
                    layout_reference_brief_zh="中文排版",
                    layout_reference_brief="Manual EN",
                    source_asset_ids=["user_test"],
                )
            }
        )
        result = resolve_layout_brief_for_image_type(
            planning,
            "white_bg",
            selected_asset_id="user_test",
        )
        assert result == ""

    def test_returns_empty_without_planning_layout(self) -> None:
        planning = _minimal_planning()
        assert resolve_layout_brief_for_image_type(planning, "white_bg") == ""
