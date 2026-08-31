"""Unit tests for per-slot image dimensions."""

from __future__ import annotations

from backend.app.domain.image_generation.dto import ImagePlanItem
from backend.app.domain.image_generation.size.slot_dimensions import (
    default_dimensions_for_type,
    resolve_slot_dimensions,
)


class TestSlotDimensions:
    def test_default_dimensions_for_white_bg(self) -> None:
        assert default_dimensions_for_type("white_bg") == (1200, 1500)

    def test_default_dimensions_for_operation_steps(self) -> None:
        assert default_dimensions_for_type("operation_steps") == (1200, 1500)

    def test_default_dimensions_for_unknown_type(self) -> None:
        assert default_dimensions_for_type("unknown") == (1200, 1500)

    def test_resolve_slot_dimensions_uses_defaults_when_zero(self) -> None:
        item = ImagePlanItem(image_type="white_bg", persona="buyer", scene="office")
        width, height, api_size = resolve_slot_dimensions(item)
        assert width == 1200
        assert height == 1500
        assert api_size == "1200x1500"

    def test_resolve_slot_dimensions_uses_explicit_values(self) -> None:
        item = ImagePlanItem(
            image_type="white_bg",
            persona="buyer",
            scene="office",
            width=1536,
            height=864,
        )
        width, height, api_size = resolve_slot_dimensions(item)
        assert width == 1536
        assert height == 864
        assert api_size == "1536x864"

    def test_resolve_slot_dimensions_partial_zero_falls_back(self) -> None:
        item = ImagePlanItem(
            image_type="operation_steps",
            persona="buyer",
            scene="office",
            width=2000,
            height=0,
        )
        width, height, api_size = resolve_slot_dimensions(item)
        assert width == 1200
        assert height == 1500
        assert api_size == "1200x1500"
