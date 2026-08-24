"""Expand image plan items into multiple generation variants per type."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Set

from backend.app.domain.image_generation.dto import IMAGES_PER_TYPE, ImagePlanItem


@dataclass(frozen=True)
class PlanVariantTask:
    """One generation task: base plan item + variant index."""

    plan_item: ImagePlanItem
    variant_index: int


def expand_plan_items(
    plan_items: List[ImagePlanItem],
    count: int = IMAGES_PER_TYPE,
    variant_indices: Optional[Set[int]] = None,
) -> List[PlanVariantTask]:
    """Duplicate each plan item `count` times with variant_index 0..count-1."""
    tasks: List[PlanVariantTask] = []
    for plan_item in plan_items:
        for variant_index in range(count):
            if variant_indices is not None and variant_index not in variant_indices:
                continue
            tasks.append(PlanVariantTask(plan_item=plan_item, variant_index=variant_index))
    return tasks
