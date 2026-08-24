"""Unit tests for plan variant expansion."""

from __future__ import annotations

from backend.app.domain.image_generation.dto import DEFAULT_IMAGE_TYPES, IMAGES_PER_TYPE, ImagePlanItem
from backend.app.domain.image_generation.plan_variants import expand_plan_items


class TestExpandPlanItems:
    def test_expands_six_types_to_thirty_tasks(self) -> None:
        plan_items = [
            ImagePlanItem(image_type=t, persona="buyer", scene="office", description="plan")
            for t in DEFAULT_IMAGE_TYPES
        ]
        tasks = expand_plan_items(plan_items)
        assert len(tasks) == len(DEFAULT_IMAGE_TYPES) * IMAGES_PER_TYPE

    def test_variant_indices_are_zero_based_per_type(self) -> None:
        plan_items = [
            ImagePlanItem(image_type="hero", persona="buyer", scene="office", description="plan")
        ]
        tasks = expand_plan_items(plan_items, count=5)
        assert [t.variant_index for t in tasks] == [0, 1, 2, 3, 4]
        assert all(t.plan_item.scene == "office" for t in tasks)

    def test_filters_variant_indices(self) -> None:
        plan_items = [
            ImagePlanItem(image_type="hero", persona="buyer", scene="office", description="plan")
        ]
        tasks = expand_plan_items(plan_items, count=5, variant_indices={2})
        assert len(tasks) == 1
        assert tasks[0].variant_index == 2
