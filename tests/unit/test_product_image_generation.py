"""Unit tests for product image generation workflow."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from src.libs.llm.base_llm import ChatResponse
from src.listing.image_generation.creative_planning_tool import CreativePlanningTool
from src.listing.image_generation.dto import (
    DEFAULT_IMAGE_TYPES,
    IMAGES_PER_TYPE,
    PLANNER_STEPS,
    ImagePlanItem,
    LayoutReferenceResult,
    ProductImageRequest,
    ProductInfo,
    StyleProfile,
)
from src.listing.image_generation.image_generation_tool import ImageGenerationTool
from src.listing.image_generation.plan_variants import expand_plan_items
from src.listing.image_generation.planner import ProductImagePlanner
from src.listing.image_generation.product_image_pipeline import run_product_image_generation
from src.listing.image_generation.providers.base_image_provider import ImageGenerationResponse
from src.listing.image_generation.workflow import ProductImageWorkflow, _resolve_max_concurrency
from src.mcp_server.protocol_handler import ProtocolHandler
from src.mcp_server.tools.product_image_generation import (
    TOOL_NAME,
    ProductImageGenerationTool,
    register_tool,
)

PLANNING_JSON = json.dumps(
    {
        "product_analysis": {
            "category": "Lumbar Support Pillow",
            "material": "Memory Foam",
            "benefit": "Back Pain Relief",
            "differentiators": "Ergonomic curve design",
        },
        "personas": ["office_worker_male", "office_worker_female"],
        "scenes": ["office", "home_office", "study_room"],
        "image_plan": [
            {
                "image_type": t,
                "persona": "office_worker_female",
                "scene": "modern_office",
                "description": f"Plan for {t}",
            }
            for t in DEFAULT_IMAGE_TYPES
        ],
    }
)

LONG_PROMPT = " ".join(["word"] * 120)

PROMPT_JSON = json.dumps(
    {
        "title": "全天舒适",
        "subtitle": "人体工学腰靠",
        "prompt": LONG_PROMPT,
    }
)


def _make_png(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height), color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _mock_generate_image_response(**kwargs) -> ImageGenerationResponse:
    size = kwargs.get("size") or "1024x1024"
    w_str, h_str = size.lower().split("x", 1)
    return ImageGenerationResponse(
        image_bytes=_make_png(int(w_str), int(h_str)),
        mime_type="image/png",
        provider="gpt_image",
        model="doubao-seedream-4-5",
    )


def _configure_mock_image_provider(mock_provider: MagicMock) -> None:
    mock_provider.generate_image.side_effect = _mock_generate_image_response


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.vision_llm = None
    img_cfg = MagicMock()
    img_cfg.provider = "gpt_image"
    img_cfg.model = "doubao-seedream-4-5-251128"
    img_cfg.size = "1024x1024"
    img_cfg.output_collection = "product_generation"
    img_cfg.api_key = "test-key"
    img_cfg.base_url = "https://api.openai.com/v1"
    img_cfg.max_concurrency = 3
    img_cfg.seedream_min_pixels = 3_686_400
    settings.image_generation = img_cfg
    return settings


class TestProductImagePlanner:
    def test_plan_returns_fixed_steps(self) -> None:
        output = ProductImagePlanner().plan("Generate Amazon Product Images")
        assert output.steps == PLANNER_STEPS

    def test_plan_accepts_aplus_task(self) -> None:
        output = ProductImagePlanner().plan("Generate Amazon A+ Content Images")
        assert output.steps == PLANNER_STEPS

    def test_plan_rejects_unknown_task(self) -> None:
        with pytest.raises(ValueError, match="Unsupported task"):
            ProductImagePlanner().plan("Make coffee")


class TestCreativePlanningTool:
    def test_run_parses_llm_json(self, mock_settings, tmp_path: Path) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=PLANNING_JSON, model="test-llm")

        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        with patch(
            "src.listing.image_generation.product_analysis_tool.ProductAnalysisTool.extract_visual_identity",
            return_value="详细视觉锁定文档",
        ):
            result = tool.run(
                ProductInfo(
                    product_name="Ergonomic Lumbar Support Pillow",
                    product_images=[str(ref)],
                )
            )

        assert result.product_analysis.category == "Lumbar Support Pillow"
        assert len(result.image_plan) == len(DEFAULT_IMAGE_TYPES)
        assert result.visual_identity_brief == "详细视觉锁定文档"
        assert result.default_template_bindings.get("white_bg") == "white_background_banner"
        assert result.default_template_bindings.get("product_scene") == "product_scene_banner"
        assert result.default_template_bindings.get("product_purpose") == "product_purpose_banner"

    def test_run_requires_reference_images(self, mock_settings) -> None:
        tool = CreativePlanningTool(settings=mock_settings, llm=MagicMock())
        with pytest.raises(ValueError, match="参考图"):
            tool.run(ProductInfo(product_name="Pillow"))

    def test_run_includes_style_profile_in_llm_prompt(
        self, mock_settings, tmp_path: Path
    ) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=PLANNING_JSON, model="test-llm")

        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        style_profile = StyleProfile(
            style_ids=["amazon"],
            display_names=["亚马逊电商风"],
            lighting="bright commercial studio light",
            mood="professional",
        )
        with patch(
            "src.listing.image_generation.product_analysis_tool.ProductAnalysisTool.extract_visual_identity",
            return_value="详细视觉锁定文档",
        ):
            tool.run(
                ProductInfo(
                    product_name="Ergonomic Lumbar Support Pillow",
                    product_images=[str(ref)],
                ),
                style_profile=style_profile,
            )

        user_message = mock_llm.chat.call_args[0][0][1].content
        assert "店铺风格配置" in user_message
        assert "bright commercial studio light" in user_message

    def test_run_includes_layout_brief_in_llm_prompt(
        self, mock_settings, tmp_path: Path
    ) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=PLANNING_JSON, model="test-llm")

        ref = tmp_path / "ref.png"
        style_ref = tmp_path / "layout.png"
        ref.write_bytes(b"fake")
        style_ref.write_bytes(b"fake")

        tool = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        with patch(
            "src.listing.image_generation.product_analysis_tool.ProductAnalysisTool.extract_visual_identity",
            return_value="详细视觉锁定文档",
        ):
            with patch.object(
                tool,
                "_get_layout_reference",
            ) as mock_layout_factory:
                mock_layout = MagicMock()
                mock_layout.run.return_value = LayoutReferenceResult(
                    layout_reference_brief="Two-column layout with headline top-left.",
                    source_image_count=1,
                )
                mock_layout_factory.return_value = mock_layout
                tool.run(
                    ProductInfo(
                        product_name="Pillow",
                        product_images=[str(ref)],
                    ),
                    style_reference_images=[str(style_ref)],
                )

        user_message = mock_llm.chat.call_args[0][0][1].content
        assert "layout_reference_by_type" in user_message
        assert "Two-column layout" in user_message

    def test_run_uses_layout_asset_ids_over_style_images(
        self, mock_settings, tmp_path: Path
    ) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=PLANNING_JSON, model="test-llm")

        ref = tmp_path / "ref.png"
        style_ref = tmp_path / "layout.png"
        ref.write_bytes(b"fake")
        style_ref.write_bytes(b"fake")

        tool = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        with patch(
            "src.listing.image_generation.product_analysis_tool.ProductAnalysisTool.extract_visual_identity",
            return_value="详细视觉锁定文档",
        ):
            with patch.object(tool, "_get_layout_reference") as mock_layout_factory:
                mock_layout = MagicMock()
                mock_layout.run.return_value = LayoutReferenceResult(
                    layout_reference_brief="Should not use VLM brief.",
                    source_image_count=1,
                )
                mock_layout_factory.return_value = mock_layout
                result = tool.run(
                    ProductInfo(product_name="Pillow", product_images=[str(ref)]),
                    style_reference_images=[str(style_ref)],
                    selected_layout_asset_ids=["pure_white_studio"],
                )

        mock_layout.run.assert_not_called()
        user_message = mock_llm.chat.call_args[0][0][1].content
        assert "layout_reference_by_type" in user_message
        assert "横版" in user_message or "布局" in user_message
        assert result.layout_reference_by_type
        assert result.layout_reference_by_type["white_bg"].source_asset_ids == ["pure_white_studio"]

    def test_run_applies_layout_brief_to_plan_description(
        self, mock_settings, tmp_path: Path
    ) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=PLANNING_JSON, model="test-llm")

        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        with patch(
            "src.listing.image_generation.product_analysis_tool.ProductAnalysisTool.extract_visual_identity",
            return_value="详细视觉锁定文档",
        ):
            result = tool.run(
                ProductInfo(product_name="Pillow", product_images=[str(ref)]),
                selected_layout_assets_by_type={"usage_scenario": "usage_environment_dual"},
            )

        usage_item = next(
            item for item in result.image_plan if item.image_type == "usage_scenario"
        )
        assert "【主体位置】" in usage_item.description
        assert "分屏" in usage_item.description
        assert "ON-IMAGE" not in usage_item.description

    def test_run_populates_variant_defaults_without_manual_layout_pick(
        self, mock_settings, tmp_path: Path
    ) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.return_value = ChatResponse(content=PLANNING_JSON, model="test-llm")

        ref = tmp_path / "ref.png"
        ref.write_bytes(b"fake")

        tool = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        with patch(
            "src.listing.image_generation.product_analysis_tool.ProductAnalysisTool.extract_visual_identity",
            return_value="详细视觉锁定文档",
        ):
            result = tool.run(
                ProductInfo(product_name="Pillow", product_images=[str(ref)]),
            )

        assert len(result.layout_reference_by_type) == len(DEFAULT_IMAGE_TYPES)
        for image_type in DEFAULT_IMAGE_TYPES:
            ref_entry = result.layout_reference_by_type[image_type]
            assert ref_entry.source_asset_ids
            assert ref_entry.layout_reference_brief_zh or ref_entry.layout_reference_brief


class TestProductImageWorkflow:
    def test_run_end_to_end_with_mocks(self, mock_settings, tmp_path: Path) -> None:
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content=PLANNING_JSON, model="test-llm"),
            *[
                ChatResponse(content=PROMPT_JSON, model="test-llm")
                for _ in range(len(DEFAULT_IMAGE_TYPES) * IMAGES_PER_TYPE)
            ],
        ]

        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)

        creative = CreativePlanningTool(settings=mock_settings, llm=mock_llm)
        from src.listing.image_generation.dto import CreativePlanningResult, ProductAnalysis, ImagePlanItem
        from src.listing.image_generation.prompt_agent import PromptAgent

        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="Pillow",
                material="Foam",
                benefit="Comfort",
                visual_identity_brief="锁定描述",
            ),
            personas=["buyer"],
            scenes=["office"],
            image_plan=[
                ImagePlanItem(image_type=t, persona="buyer", scene="office", description="详细方案")
                for t in DEFAULT_IMAGE_TYPES
            ],
            visual_identity_brief="锁定描述",
            default_template_bindings={
                "white_bg": "white_background_banner",
                "product_dimensions": "product_dimensions_banner",
                "usage_scenario": "usage_scenario_banner",
                "features_attributes": "features_attributes_banner",
                "product_material": "product_material_banner",
                "operation_steps": "operation_steps_banner",
                "product_purpose": "product_purpose_banner",
                "product_scene": "product_scene_banner",
            },
        )

        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        from src.listing.image_generation.image_generation_tool import ImageGenerationTool

        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        ref = tmp_path / "ref.jpg"
        ref.write_bytes(b"fake-jpeg")

        from src.listing.image_generation.dto import ProductImageRequest

        workflow = ProductImageWorkflow(
            settings=mock_settings,
            llm=mock_llm,
            creative_planning=creative,
            prompt_agent=prompt_agent,
            image_generation=image_tool,
            output_dir=tmp_path,
        )

        with patch.object(workflow, "plan_only", return_value=planning):
            result = workflow.run(
                ProductImageRequest(
                    product_name="Ergonomic Lumbar Support Pillow",
                    product_images=[str(ref)],
                    template_overrides={"product_scene": "product_purpose_banner"},
                )
            )

        assert result.success is True
        assert len(result.images) == len(DEFAULT_IMAGE_TYPES)
        assert len(result.generated_files) == len(DEFAULT_IMAGE_TYPES) * IMAGES_PER_TYPE
        assert result.failed_count == 0
        assert mock_provider.generate_image.call_count == len(DEFAULT_IMAGE_TYPES) * IMAGES_PER_TYPE
        filenames = {Path(item.file_path).name for item in result.generated_files}
        assert "white_bg_1.png" in filenames
        assert "white_bg_5.png" in filenames
        assert "usage_scenario_5.png" in filenames


class TestPlanVariants:
    def test_expand_plan_items_preview_variant_zero(self) -> None:
        plan_items = [
            ImagePlanItem(image_type=t, persona="buyer", scene="office", description="plan")
            for t in DEFAULT_IMAGE_TYPES
        ]
        tasks = expand_plan_items(plan_items, count=IMAGES_PER_TYPE, variant_indices={0})
        assert len(tasks) == len(DEFAULT_IMAGE_TYPES)
        assert {task.variant_index for task in tasks} == {0}
        assert {task.plan_item.image_type for task in tasks} == set(DEFAULT_IMAGE_TYPES)


class TestImageGenerationToolPreResolve:
    def test_generate_image_uses_resolved_reference_images_without_loader(
        self, mock_settings, tmp_path: Path
    ) -> None:
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        tool._provider = mock_provider

        resolved = [(b"jpeg-bytes", "image/jpeg")]
        with patch(
            "src.listing.image_generation.image_generation_tool.resolve_product_images"
        ) as mock_resolve:
            tool.generate_image(
                prompt="test prompt",
                resolved_reference_images=resolved,
                output_filename="white_bg_1.png",
            )

        mock_resolve.assert_not_called()
        mock_provider.generate_image.assert_called_once_with(
            prompt="test prompt",
            reference_images=resolved,
            size="1920x1920",
        )


class TestProductImageWorkflowOptimizations:
    def _build_planning(self) -> "CreativePlanningResult":
        from src.listing.image_generation.dto import CreativePlanningResult, ProductAnalysis

        return CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="Pillow",
                material="Foam",
                benefit="Comfort",
                visual_identity_brief="锁定描述",
            ),
            personas=["buyer"],
            scenes=["office"],
            image_plan=[
                ImagePlanItem(image_type="white_bg", persona="buyer", scene="office", description="white bg plan"),
                ImagePlanItem(
                    image_type="usage_scenario",
                    persona="buyer",
                    scene="office",
                    description="usage scenario plan",
                ),
            ],
            visual_identity_brief="锁定描述",
            default_template_bindings={
                "white_bg": "white_background_banner",
                "usage_scenario": "usage_scenario_banner",
            },
        )

    def test_generate_images_skips_variants(self, mock_settings, tmp_path: Path) -> None:
        from src.listing.image_generation.dto import CreativePlanningResult, PromptAgentResult
        from src.listing.image_generation.prompt_agent import PromptAgent

        mock_llm = MagicMock()
        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        ref = tmp_path / "ref.jpg"
        ref.write_bytes(b"fake-jpeg")
        planning = self._build_planning()

        workflow = ProductImageWorkflow(
            settings=mock_settings,
            prompt_agent=prompt_agent,
            image_generation=image_tool,
            output_dir=tmp_path,
        )

        prompt_result = PromptAgentResult(
            title="T",
            subtitle="S",
            prompt=LONG_PROMPT,
            image_type="white_bg",
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result) as mock_prompt_run:
            generated, _, _, failed = workflow.generate_images(
                request=ProductImageRequest(
                    product_name="Pillow",
                    product_images=[str(ref)],
                    template_overrides={"product_scene": "product_purpose_banner"},
                ),
                planning_result=planning,
                variant_indices=[0],
                skip_variants={("white_bg", 0)},
            )

        mock_prompt_run.assert_called_once()
        assert mock_prompt_run.call_args.kwargs["image_type"] == "usage_scenario"
        mock_provider.generate_image.assert_called_once()
        assert len(generated) == 1
        assert generated[0].image_type == "usage_scenario"
        assert failed == 0

    def test_generate_images_uses_slot_dimensions(
        self, mock_settings, tmp_path: Path
    ) -> None:
        from src.listing.image_generation.dto import CreativePlanningResult, ProductAnalysis, PromptAgentResult
        from src.listing.image_generation.prompt_agent import PromptAgent

        mock_llm = MagicMock()
        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        ref = tmp_path / "ref.jpg"
        ref.write_bytes(b"fake-jpeg")
        planning = CreativePlanningResult(
            product_analysis=ProductAnalysis(
                category="Pillow",
                material="Foam",
                benefit="Comfort",
                visual_identity_brief="锁定描述",
            ),
            personas=["buyer"],
            scenes=["office"],
            image_plan=[
                ImagePlanItem(
                    image_type="usage_scenario",
                    persona="buyer",
                    scene="office",
                    description="usage plan",
                    width=1536,
                    height=864,
                ),
            ],
            visual_identity_brief="锁定描述",
            default_template_bindings={"usage_scenario": "usage_scenario_banner"},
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
            prompt=LONG_PROMPT,
            image_type="usage_scenario",
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result):
            generated, _, prompts, failed = workflow.generate_images(
                request=ProductImageRequest(
                    product_name="Pillow",
                    product_images=[str(ref)],
                ),
                planning_result=planning,
                image_types=["usage_scenario"],
                variant_indices=[0],
            )

        assert failed == 0
        assert len(generated) == 1
        call_kwargs = mock_provider.generate_image.call_args.kwargs
        assert call_kwargs["size"] == "2560x1440"
        assert "IMAGE USAGE RULE" not in call_kwargs["prompt"]
        assert "SCENE SCALE LOCK" in call_kwargs["prompt"]
        assert "IMAGE USAGE RULE" not in prompts[0]["prompt"]
        assert "SCENE SCALE LOCK" in prompts[0]["prompt"]

    def test_generate_images_appends_scale_lock_for_scene_not_infographic(
        self, mock_settings, tmp_path: Path
    ) -> None:
        from src.listing.image_generation.dto import PromptAgentResult
        from src.listing.image_generation.prompt_agent import PromptAgent

        mock_llm = MagicMock()
        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        ref = tmp_path / "ref.jpg"
        ref.write_bytes(b"fake-jpeg")
        planning = self._build_planning()

        workflow = ProductImageWorkflow(
            settings=mock_settings,
            prompt_agent=prompt_agent,
            image_generation=image_tool,
            output_dir=tmp_path,
        )

        def _prompt_for_type(**kwargs):
            image_type = kwargs.get("image_type", "white_bg")
            return PromptAgentResult(
                title="T",
                subtitle="S",
                prompt=LONG_PROMPT,
                image_type=image_type,
            )

        with patch.object(prompt_agent, "run", side_effect=_prompt_for_type):
            generated, _, prompts, failed = workflow.generate_images(
                request=ProductImageRequest(
                    product_name="Pillow",
                    product_images=[str(ref)],
                ),
                planning_result=planning,
                image_types=["white_bg", "usage_scenario"],
                variant_indices=[0],
            )

        assert failed == 0
        assert len(generated) == 2
        white_bg_prompt = next(p["prompt"] for p in prompts if p["image_type"] == "white_bg")
        usage_prompt = next(p["prompt"] for p in prompts if p["image_type"] == "usage_scenario")
        assert "MAIN IMAGE SCALE LOCK" in white_bg_prompt
        assert "SCENE SCALE LOCK" in usage_prompt

    def test_generate_images_resolves_reference_images_per_slot(
        self, mock_settings, tmp_path: Path
    ) -> None:
        from src.listing.image_generation.dto import PromptAgentResult
        from src.listing.image_generation.prompt_agent import PromptAgent

        mock_llm = MagicMock()
        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        ref = tmp_path / "ref.jpg"
        ref.write_bytes(b"fake-jpeg")
        planning = self._build_planning()

        workflow = ProductImageWorkflow(
            settings=mock_settings,
            prompt_agent=prompt_agent,
            image_generation=image_tool,
            output_dir=tmp_path,
        )

        prompt_result = PromptAgentResult(
            title="T",
            subtitle="S",
            prompt=LONG_PROMPT,
            image_type="white_bg",
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result):
            with patch(
                "src.listing.image_generation.workflow.resolve_product_images"
            ) as mock_resolve:
                mock_resolve.return_value = [
                    MagicMock(data=b"fake-jpeg", mime_type="image/jpeg"),
                ]
                workflow.generate_images(
                    request=ProductImageRequest(
                        product_name="Pillow",
                        product_images=[str(ref)],
                    ),
                    planning_result=planning,
                    variant_indices=[0],
                )

        mock_resolve.assert_called()
        assert mock_resolve.call_count >= 1
        assert mock_provider.generate_image.call_count == 2

    def test_generate_images_routes_composition_refs_for_usage_scenario(
        self, mock_settings, tmp_path: Path
    ) -> None:
        from src.listing.image_generation.dto import PromptAgentResult
        from src.listing.image_generation.prompt_agent import PromptAgent

        mock_llm = MagicMock()
        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        detail = tmp_path / "detail.jpg"
        composition = tmp_path / "scene.jpg"
        detail.write_bytes(b"detail")
        composition.write_bytes(b"scene")
        planning = self._build_planning()

        workflow = ProductImageWorkflow(
            settings=mock_settings,
            prompt_agent=prompt_agent,
            image_generation=image_tool,
            output_dir=tmp_path,
        )

        prompt_result = PromptAgentResult(
            title="T",
            subtitle="S",
            prompt=LONG_PROMPT,
            image_type="usage_scenario",
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result):
            with patch(
                "src.listing.image_generation.workflow.resolve_product_images"
            ) as mock_resolve:
                mock_resolve.side_effect = lambda paths: [
                    MagicMock(data=path.encode(), mime_type="image/jpeg") for path in paths
                ]
                _, _, prompts, failed = workflow.generate_images(
                    request=ProductImageRequest(
                        product_name="Pillow",
                        product_detail_images=[str(detail)],
                        product_composition_images=[str(composition)],
                    ),
                    planning_result=planning,
                    image_types=["usage_scenario"],
                    variant_indices=[0],
                )

        mock_resolve.assert_called_once_with([str(composition), str(detail)])
        assert failed == 0
        usage_prompt = prompts[0]["prompt"]
        assert "COMPOSITION REFERENCE ROLE (CRITICAL):" in usage_prompt
        assert "DO NOT copy reference framing" not in usage_prompt
        assert "Composition reference image(s) define scene framing" in usage_prompt

    def _setup_workflow(self, mock_settings, tmp_path: Path):
        from src.listing.image_generation.dto import PromptAgentResult
        from src.listing.image_generation.prompt_agent import PromptAgent

        mock_llm = MagicMock()
        prompt_agent = PromptAgent(settings=mock_settings, llm=mock_llm)
        mock_provider = MagicMock()
        _configure_mock_image_provider(mock_provider)
        image_tool = ImageGenerationTool(settings=mock_settings, output_dir=tmp_path)
        image_tool._provider = mock_provider

        ref = tmp_path / "ref.jpg"
        ref.write_bytes(b"fake-jpeg")
        planning = self._build_planning()
        workflow = ProductImageWorkflow(
            settings=mock_settings,
            prompt_agent=prompt_agent,
            image_generation=image_tool,
            output_dir=tmp_path,
        )
        prompt_result = PromptAgentResult(
            title="T",
            subtitle="S",
            prompt=LONG_PROMPT,
            image_type="white_bg",
        )
        return workflow, prompt_agent, prompt_result, mock_provider, ref, planning

    def test_generate_images_serial_with_max_concurrency_one(
        self, mock_settings, tmp_path: Path
    ) -> None:
        workflow, prompt_agent, prompt_result, mock_provider, ref, planning = self._setup_workflow(
            mock_settings, tmp_path
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result) as mock_prompt_run:
            generated, _, prompts, failed = workflow.generate_images(
                request=ProductImageRequest(
                    product_name="Pillow",
                    product_images=[str(ref)],
                ),
                planning_result=planning,
                variant_indices=[0],
                max_concurrency=1,
            )

        assert mock_prompt_run.call_count == 2
        assert mock_provider.generate_image.call_count == 2
        assert len(generated) == 2
        assert len(prompts) == 2
        assert failed == 0

    def test_generate_images_appends_no_copy_rule_when_inputs_empty(
        self, mock_settings, tmp_path: Path
    ) -> None:
        from src.listing.image_generation.template_copy import NO_COPY_MARKER

        workflow, prompt_agent, prompt_result, mock_provider, ref, planning = self._setup_workflow(
            mock_settings, tmp_path
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result):
            _, _, prompts, failed = workflow.generate_images(
                request=ProductImageRequest(
                    product_name="Pillow",
                    product_images=[str(ref)],
                    template_inputs_map={},
                ),
                planning_result=planning,
                variant_indices=[0],
                max_concurrency=1,
            )

        assert failed == 0
        assert prompts
        assert NO_COPY_MARKER in prompts[0]["prompt"]
        assert "may appear WITHOUT captions" not in prompts[0]["prompt"]
        assert "infographic UI overlays" in prompts[0]["prompt"]

    def test_generate_images_parallel_with_max_concurrency_three(
        self, mock_settings, tmp_path: Path
    ) -> None:
        workflow, prompt_agent, prompt_result, mock_provider, ref, planning = self._setup_workflow(
            mock_settings, tmp_path
        )
        with patch.object(prompt_agent, "run", return_value=prompt_result):
            generated, _, prompts, failed = workflow.generate_images(
                request=ProductImageRequest(
                    product_name="Pillow",
                    product_images=[str(ref)],
                ),
                planning_result=planning,
                variant_indices=[0],
                max_concurrency=3,
            )

        assert mock_provider.generate_image.call_count == 2
        assert len(generated) == 2
        assert len(prompts) == 2
        assert failed == 0

    def test_resolve_max_concurrency_clamps(self, mock_settings) -> None:
        mock_settings.image_generation.max_concurrency = 5
        assert _resolve_max_concurrency(mock_settings) == 5
        assert _resolve_max_concurrency(mock_settings, override=99) == 10
        assert _resolve_max_concurrency(mock_settings, override=0) == 1


class TestProductImageGenerationMCP:
    def test_register_tool(self) -> None:
        handler = ProtocolHandler(server_name="test", server_version="1.0.0")
        register_tool(handler)
        assert TOOL_NAME in handler.tools

    @pytest.mark.asyncio
    async def test_execute_returns_json(self, mock_settings) -> None:
        from src.listing.image_generation.dto import GeneratedImageItem, ProductImageWorkflowResult

        fake_result = ProductImageWorkflowResult(
            success=True,
            images=["主图", "结构图"],
            image_plan=[],
            copy_items=[],
            prompts=[],
            generated_files=[
                GeneratedImageItem(
                    image_type="white_bg",
                    title="T",
                    subtitle="S",
                    prompt="P",
                    file_path="/tmp/white_bg.png",
                )
            ],
            output_dir="/tmp/out",
            message="ok",
        )

        tool = ProductImageGenerationTool(settings=mock_settings)
        with patch(
            "src.mcp_server.tools.product_image_generation.run_product_image_generation",
            return_value=fake_result,
        ):
            response = await tool.execute(
                product_name="Pillow",
            )

        assert response.isError is False
        payload = json.loads(response.content[0].text)
        assert payload["success"] is True
        assert payload["images"] == ["主图", "结构图"]
