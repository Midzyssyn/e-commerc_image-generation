"""Tests for SizePlanner layered size pipeline."""

from __future__ import annotations

from src.listing.image_generation.api_size_resolver import (
    DEFAULT_SEEDREAM_MIN_PIXELS,
    resolve_api_canvas,
)
from src.listing.image_generation.export_processor import ExportProcessor
from src.listing.image_generation.provider_capability_loader import resolve_capability
from src.listing.image_generation.size_models import (
    DeliveryConfig,
    ExportStrategy,
    ImageUsage,
)
from src.listing.image_generation.size_planner import SizePlanner, apply_pipeline


def _planner() -> SizePlanner:
    return SizePlanner(resolve_capability(provider_id="gpt_image", model="doubao-seedream-4-5"))


def test_plan_single_1464x600_matches_api_resolver():
    delivery = DeliveryConfig.from_dimensions(
        ImageUsage(mode="main_image", slot="usage_scenario"),
        1464,
        600,
    )
    pipeline = _planner().plan_single(delivery)
    api_w, api_h, api_size, needs_crop = resolve_api_canvas(1464, 600)
    assert pipeline.generation.width == api_w
    assert pipeline.generation.height == api_h
    assert pipeline.generation.size_param == api_size
    assert pipeline.generation.needs_export is needs_crop
    assert len(pipeline.export_plans) == 1
    if needs_crop:
        assert pipeline.export_plans[0].steps[0].strategy == ExportStrategy.FIT_AND_PAD


def test_plan_single_1536x864_scales_up_and_fits():
    delivery = DeliveryConfig.from_dimensions(
        ImageUsage(mode="main_image", slot="product_scene"),
        1536,
        864,
    )
    pipeline = _planner().plan_single(delivery)
    assert pipeline.generation.needs_export is True
    assert pipeline.generation.size_param == "2560x1440"
    assert pipeline.export_plans[0].steps[0].strategy == ExportStrategy.FIT_AND_PAD


def test_plan_multi_aplus_profiles():
    usage = ImageUsage(mode="aplus", slot="aplus_brand_story")
    delivery = DeliveryConfig.from_multi_targets(
        usage,
        [
            ("size_a.png", 970, 600),
            ("size_b.png", 1464, 600),
        ],
    )
    pipeline = _planner().plan_multi(delivery)
    content_w, content_h = delivery.content_canvas or (0, 0)
    api_w, api_h, _, _ = resolve_api_canvas(content_w, content_h)
    assert pipeline.generation.width == api_w
    assert pipeline.generation.height == api_h
    assert pipeline.generation.width * pipeline.generation.height >= DEFAULT_SEEDREAM_MIN_PIXELS
    assert len(pipeline.export_plans) == 2
    assert pipeline.shared_export_steps[0].strategy == ExportStrategy.FIT_AND_PAD
    assert pipeline.export_plans[1].steps[0].strategy == ExportStrategy.CENTER_PAD


def test_from_plan_item_main_image():
    item = {
        "image_type": "white_bg",
        "size_mode": "auto",
    }
    pipeline = SizePlanner.from_plan_item(item)
    assert pipeline.delivery.targets[0].width == 1024
    assert pipeline.delivery.targets[0].height == 1024


def test_apply_pipeline_single_crop(tmp_path):
    from PIL import Image
    import io

    delivery = DeliveryConfig.from_dimensions(ImageUsage(mode="main_image", slot=""), 970, 600)
    pipeline = _planner().plan_single(delivery)
    pipeline = pipeline.__class__(
        delivery=pipeline.delivery,
        generation=pipeline.generation,
        export_plans=(
            pipeline.export_plans[0].__class__(
                steps=pipeline.export_plans[0].steps,
                output_filename="out.png",
                delivery=pipeline.export_plans[0].delivery,
            ),
        ),
        shared_export_steps=pipeline.shared_export_steps,
    )

    buf = io.BytesIO()
    Image.new("RGB", (pipeline.generation.width, pipeline.generation.height), "red").save(
        buf, format="PNG"
    )
    exported = apply_pipeline(ExportProcessor(), buf.getvalue(), pipeline)
    with Image.open(io.BytesIO(exported["out.png"])) as img:
        assert img.size == (970, 600)
