"""Compute prompt parts by applying appenders one-by-one (private helpers)."""

from __future__ import annotations

from typing import Any, Optional

from backend.app.domain.image_generation.prompt.forbidden_elements import append_forbidden_elements_to_prompt
from backend.app.domain.image_generation.layout.layout_prompt_renderer import append_layout_rule_to_prompt
from backend.app.domain.image_generation.layout.layout_regions import COORDINATE_GRID_MARKER
from backend.app.domain.image_generation.prompt.product_scale import (
    append_creative_plan_update_to_prompt,
    append_iteration_edit_role_to_prompt,
    append_reference_role_to_prompt,
    append_scale_rule_to_prompt,
    append_style_reference_role_to_prompt,
)
from backend.app.domain.image_generation.generation.reference_image_router import ReferencePromptMode


def compute_finalize_parts(
    base_prompt: str,
    image_type: str,
    layout_en_block: str,
    *,
    reference_mode: ReferencePromptMode = "detail",
    forbidden_elements: Optional[str] = None,
    style_reference_attached: bool = False,
    iteration_base_attached: bool = False,
    plan_description: str = "",
    apply_creative_plan_update: bool = True,
    human_revision_active: bool = False,
) -> dict[str, Any]:
    """Return each appender delta plus the final string (for debugging UI)."""
    has_coordinate_grid = COORDINATE_GRID_MARKER in (layout_en_block or "")
    layout_geometry_active = bool(has_coordinate_grid)
    parts: dict[str, Any] = {
        "base_prompt": base_prompt,
        "has_coordinate_grid": has_coordinate_grid,
        "layout_geometry_active": layout_geometry_active,
    }

    current = base_prompt
    after_layout = append_layout_rule_to_prompt(current, layout_en_block)
    parts["layout"] = after_layout[len(current) :] if after_layout.startswith(current) else after_layout
    current = after_layout

    after_scale = append_scale_rule_to_prompt(
        current,
        image_type,
        reference_mode=reference_mode,
        layout_geometry_active=layout_geometry_active,
        has_coordinate_grid=has_coordinate_grid,
    )
    parts["scale"] = after_scale[len(current) :] if after_scale.startswith(current) else after_scale
    current = after_scale

    after_ref = append_reference_role_to_prompt(
        current,
        image_type,
        reference_mode=reference_mode,
        layout_geometry_active=layout_geometry_active,
        has_coordinate_grid=has_coordinate_grid,
    )
    parts["reference"] = after_ref[len(current) :] if after_ref.startswith(current) else after_ref
    current = after_ref

    if iteration_base_attached:
        after_iter = append_iteration_edit_role_to_prompt(
            current,
            human_revision_active=human_revision_active,
        )
        parts["iteration"] = after_iter[len(current) :] if after_iter.startswith(current) else after_iter
        current = after_iter
        if apply_creative_plan_update:
            after_plan = append_creative_plan_update_to_prompt(current, plan_description)
            parts["creative_plan_update"] = (
                after_plan[len(current) :] if after_plan.startswith(current) else after_plan
            )
            current = after_plan
    else:
        parts["iteration"] = ""
        parts["creative_plan_update"] = ""

    if style_reference_attached:
        after_style = append_style_reference_role_to_prompt(current)
        parts["style_reference"] = (
            after_style[len(current) :] if after_style.startswith(current) else after_style
        )
        current = after_style
    else:
        parts["style_reference"] = ""

    after_forbid = append_forbidden_elements_to_prompt(current, forbidden_elements)
    parts["forbidden"] = (
        after_forbid[len(current) :] if after_forbid.startswith(current) else after_forbid
    )
    parts["final_prompt"] = after_forbid
    return parts
