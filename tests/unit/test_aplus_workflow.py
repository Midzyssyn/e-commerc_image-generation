"""Unit tests for A+ mode workflow wiring."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.listing.image_generation.dto import ImagePlanItem, ProductImageRequest, SizeProfile
from src.listing.image_generation.image_generation_tool import ImageGenerationTool
from src.listing.image_generation.mode_registry import APLUS_IMAGE_TYPES, images_per_type_for_mode
from src.listing.image_generation.plan_variants import expand_plan_items
from src.listing.image_generation.product_image_pipeline import ProductImagePipeline
from src.listing.image_generation.workflow import ProductImageWorkflow


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.vision_llm = None
    img_cfg = MagicMock()
    img_cfg.provider = "gpt_image"
    img_cfg.model = "test-model"
    img_cfg.size = "1024x1024"
    img_cfg.output_collection = "product_generation"
    img_cfg.max_concurrency = 1
    img_cfg.seedream_min_pixels = 3_686_400
    settings.image_generation = img_cfg
    return settings


def test_aplus_request_uses_aplus_output_collection(mock_settings):
    workflow = ProductImageWorkflow(settings=mock_settings)
    request = ProductImageRequest(
        product_name="Test Mug",
        product_images=["/tmp/ref.png"],
        generation_mode="aplus",
    )
    output_dir = workflow._ensure_output_dir(request.generation_mode)
    assert "aplus_generation" in str(output_dir)


def test_pipeline_passes_generation_mode(mock_settings):
    pipeline = ProductImagePipeline(settings=mock_settings)
    with patch.object(ProductImageWorkflow, "run") as mock_run:
        mock_run.return_value = MagicMock(success=True, failed_count=0)
        pipeline.run(
            product_name="Test",
            product_images=["/tmp/ref.png"],
            generation_mode="aplus",
        )
        request = mock_run.call_args.kwargs["request"]
        assert request.generation_mode == "aplus"
        assert request.task == "Generate Amazon A+ Content Images"


def test_aplus_image_type_count():
    assert len(APLUS_IMAGE_TYPES) == 6


def test_aplus_expand_plan_items_dual_size():
    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=970, height=600),
        SizeProfile(profile_id="size_b", label="B", width=1464, height=600),
    ]
    per_type = images_per_type_for_mode("aplus", size_profile_count=len(profiles))
    assert per_type == 2
    plan_items = [
        ImagePlanItem(image_type=image_type, persona="", scene="")
        for image_type in APLUS_IMAGE_TYPES
    ]
    tasks = expand_plan_items(plan_items, count=per_type)
    assert len(tasks) == 6 * 2


def test_aplus_plan_item_slot_size_profiles(mock_settings):
    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=970, height=600),
        SizeProfile(profile_id="size_b", label="B", width=1464, height=600),
    ]
    plan_item = ImagePlanItem(
        image_type="aplus_selling_points",
        persona="",
        scene="",
        size_profiles=profiles,
    )
    request = ProductImageRequest(
        product_name="Test Mug",
        product_images=["/tmp/ref.png"],
        generation_mode="aplus",
    )
    from src.listing.image_generation.workflow import _slot_size_profiles

    resolved = _slot_size_profiles(plan_item, request)
    assert len(resolved) == 2
    assert resolved[1].width == 1464


def test_aplus_generate_images_one_api_call_per_slot(mock_settings, tmp_path):
    import io

    from PIL import Image

    from src.listing.image_generation.api_size_resolver import resolve_api_canvas
    from src.listing.image_generation.dto import (
        CreativePlanningResult,
        ProductAnalysis,
        PromptAgentResult,
    )
    from src.listing.image_generation.image_generation_tool import ImageGenerationTool
    from src.listing.image_generation.prompt_agent import PromptAgent
    from src.listing.image_generation.providers.base_image_provider import ImageGenerationResponse

    api_w, api_h, api_size, _ = resolve_api_canvas(970, 600)
    img = Image.new("RGB", (api_w, api_h), color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    api_png = buf.getvalue()

    mock_provider = MagicMock()
    mock_provider.generate_image.return_value = ImageGenerationResponse(
        image_bytes=api_png,
        mime_type="image/png",
        provider="gpt_image",
        model="seedream",
    )

    ref = tmp_path / "ref.jpg"
    ref.write_bytes(b"fake-jpeg")

    prompt_agent = PromptAgent(settings=mock_settings, llm=MagicMock())
    image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
    image_tool._provider = mock_provider

    profiles = [
        SizeProfile(profile_id="size_a", label="A", width=970, height=600),
        SizeProfile(profile_id="size_b", label="B", width=1464, height=600),
    ]
    planning = CreativePlanningResult(
        product_analysis=ProductAnalysis(
            category="Mug",
            material="Steel",
            benefit="Heat",
            visual_identity_brief="brief",
        ),
        personas=["buyer"],
        scenes=["desk"],
        image_plan=[
            ImagePlanItem(
                image_type="aplus_selling_points",
                persona="buyer",
                scene="desk",
                description="plan",
                size_profiles=profiles,
            )
        ],
        visual_identity_brief="brief",
        default_template_bindings={
            "aplus_selling_points": "aplus_selling_points_banner",
        },
    )

    workflow = ProductImageWorkflow(
        settings=mock_settings,
        prompt_agent=prompt_agent,
        image_generation=image_tool,
        output_dir=tmp_path,
    )

    prompt_result = PromptAgentResult(
        title="T",
        subtitle="S",
        prompt="A+ prompt body",
        image_type="aplus_selling_points",
    )

    with patch.object(prompt_agent, "run", return_value=prompt_result):
        generated, _, _, failed = workflow.generate_images(
            request=ProductImageRequest(
                product_name="Mug",
                product_images=[str(ref)],
                generation_mode="aplus",
            ),
            planning_result=planning,
            image_types=["aplus_selling_points"],
        )

    assert failed == 0
    assert len(generated) == 2
    mock_provider.generate_image.assert_called_once()
    called_size = mock_provider.generate_image.call_args.kwargs["size"]
    expected_size = resolve_api_canvas(970, 600)[2]
    assert called_size == expected_size
