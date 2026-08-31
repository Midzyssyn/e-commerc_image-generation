"""Planner: task understanding and fixed workflow step planning."""

from __future__ import annotations

from backend.app.domain.image_generation.dto import PLANNER_STEPS, PlannerOutput
from backend.app.domain.image_generation.registry.mode_registry import MODE_CONFIG

_LEGACY_TASKS = frozenset(
    {
        "generate amazon product images",
        "generate product images",
        "product image generation",
    }
)

_MODE_TASKS = frozenset(
    str(cfg["task_label"]).strip().lower()
    for cfg in MODE_CONFIG.values()
    if isinstance(cfg.get("task_label"), str) and str(cfg["task_label"]).strip()
)

SUPPORTED_TASKS = _LEGACY_TASKS | _MODE_TASKS


class ProductImagePlanner:
    """Plans execution steps for product image generation workflow."""

    FIXED_STEPS = PLANNER_STEPS

    def plan(self, task: str) -> PlannerOutput:
        normalized = (task or "").strip().lower()
        if normalized and normalized not in SUPPORTED_TASKS:
            raise ValueError(f"Unsupported task: {task}")

        return PlannerOutput(steps=self.FIXED_STEPS, task=task or "Generate Amazon Product Images")
