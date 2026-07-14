"""MCP Tool: product_image_generation

Generate Amazon product images from product info:
creative planning → prompt assembly → image generation.

Usage via MCP:
    Tool name: product_image_generation
    Input: product_name (required), product_image (optional)
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict
from typing import Any, Dict, Optional, TYPE_CHECKING

from mcp import types

from src.core.settings import load_settings, Settings
from src.listing.image_generation.product_image_pipeline import run_product_image_generation

if TYPE_CHECKING:
    from src.mcp_server.protocol_handler import ProtocolHandler

logger = logging.getLogger(__name__)

TOOL_NAME = "product_image_generation"
TOOL_DESCRIPTION = """Generate Amazon product images for e-commerce listings.

Workflow: creative planning (product analysis, personas, scenes, image plan)
→ prompt agent (title, subtitle, AI prompt per image type)
→ image generation (Hero, Structure, Detail, Single Person, Multi Person, Use Case).

Required: product_name.
Optional: product_image (local path or URL), task (default: Generate Amazon Product Images).
"""

TOOL_INPUT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "product_name": {
            "type": "string",
            "description": "Product name, e.g. Ergonomic Lumbar Support Pillow",
        },
        "product_image": {
            "type": "string",
            "description": "Optional reference product image path or URL",
        },
        "product_images": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Legacy alias for product_detail_images (close-up / appearance refs)",
        },
        "product_detail_images": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Close-up product reference paths for appearance fidelity (shape, color, material, logo)",
        },
        "product_composition_images": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Medium/wide scene reference paths for lifestyle scale and framing (usage_scenario, product_scene, aplus_usage_scene)",
        },
        "style_reference_images": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Hidden 1024x1024 style board PNG path appended as the last reference image (except white_bg). Auto-rendered from selected_style_ids when omitted.",
        },
        "selected_layout_asset_ids": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Deprecated global layout asset IDs; migrated to matching image types when selected_layout_assets_by_type is omitted.",
        },
        "selected_layout_assets_by_type": {
            "type": "object",
            "description": "Per image_type layout DSL asset ID, e.g. {\"white_bg\": \"pure_white_studio\", \"product_scene\": \"lifestyle_scene_atmosphere\"}.",
        },
        "selected_style_ids": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Shop style IDs from config/styles/ (e.g. amazon for 店铺A). Single shop recommended.",
        },
        "marketplace_site_id": {
            "type": "string",
            "description": "Amazon marketplace site for on-image copy language (e.g. amazon_us, amazon_de, amazon_jp). Default: amazon_us.",
        },
        "template_overrides": {
            "type": "object",
            "description": "Per image_type template override, e.g. {\"white_bg\": \"white_background_banner\"}",
        },
        "template_inputs_map": {
            "type": "object",
            "description": "Per image_type template form inputs",
        },
        "human_revision": {
            "type": "object",
            "description": "Employee intervention: slot_revision_notes, variant_revision_notes, prompt_overrides",
        },
        "forbidden_elements": {
            "type": "string",
            "description": "Optional comma/newline-separated visual elements that must NOT appear in any generated image",
        },
        "task": {
            "type": "string",
            "description": "Optional task description; default depends on generation_mode",
        },
        "generation_mode": {
            "type": "string",
            "description": "Image generation mode: main_image (default) or aplus for Amazon A+ Content modules",
            "enum": ["main_image", "aplus"],
        },
    },
    "required": ["product_name"],
}


def _result_to_json(result: Any, success: bool = True) -> str:
    payload = asdict(result)
    payload["success"] = success
    payload["generated_files"] = [asdict(item) for item in result.generated_files]
    return json.dumps(payload, ensure_ascii=False, indent=2)


class ProductImageGenerationTool:
    """MCP tool wrapper for product image generation pipeline."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = load_settings()
        return self._settings

    async def execute(
        self,
        product_name: str,
        product_image: Optional[str] = None,
        product_images: Optional[list] = None,
        product_detail_images: Optional[list] = None,
        product_composition_images: Optional[list] = None,
        style_reference_images: Optional[list] = None,
        selected_layout_asset_ids: Optional[list] = None,
        selected_layout_assets_by_type: Optional[dict] = None,
        selected_style_ids: Optional[list] = None,
        template_overrides: Optional[dict] = None,
        template_inputs_map: Optional[dict] = None,
        human_revision: Optional[dict] = None,
        forbidden_elements: Optional[str] = None,
        marketplace_site_id: Optional[str] = None,
        task: Optional[str] = None,
        generation_mode: Optional[str] = None,
    ) -> types.CallToolResult:
        product_name = (product_name or "").strip()
        if not product_name:
            raise ValueError("product_name 不能为空")

        logger.info(
            "product_image_generation: product_name=%s",
            product_name,
        )

        try:
            result = await asyncio.to_thread(
                run_product_image_generation,
                product_name=product_name,
                product_image=product_image,
                product_images=product_images,
                product_detail_images=product_detail_images,
                product_composition_images=product_composition_images,
                style_reference_images=style_reference_images,
                selected_layout_asset_ids=selected_layout_asset_ids,
                selected_layout_assets_by_type=selected_layout_assets_by_type,
                selected_style_ids=selected_style_ids,
                template_overrides=template_overrides,
                template_inputs_map=template_inputs_map,
                human_revision=human_revision,
                forbidden_elements=forbidden_elements,
                marketplace_site_id=marketplace_site_id or "amazon_us",
                generation_mode=generation_mode or "main_image",
                task=task or "",
                settings=self.settings,
            )
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=_result_to_json(result))],
                isError=not result.success,
            )
        except ValueError as e:
            logger.warning("product_image_generation validation error: %s", e)
            error_payload = {
                "success": False,
                "images": [],
                "image_plan": [],
                "copy_items": [],
                "prompts": [],
                "generated_files": [],
                "output_dir": "",
                "message": str(e),
                "failed_count": 0,
            }
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(error_payload, ensure_ascii=False))],
                isError=True,
            )
        except Exception as e:
            logger.exception("product_image_generation failed")
            error_payload = {
                "success": False,
                "images": [],
                "image_plan": [],
                "copy_items": [],
                "prompts": [],
                "generated_files": [],
                "output_dir": "",
                "message": f"生成失败: {e}",
                "failed_count": 0,
            }
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(error_payload, ensure_ascii=False))],
                isError=True,
            )


_tool_instance: Optional[ProductImageGenerationTool] = None


def get_tool_instance(settings: Optional[Settings] = None) -> ProductImageGenerationTool:
    global _tool_instance
    if _tool_instance is None:
        _tool_instance = ProductImageGenerationTool(settings=settings)
    return _tool_instance


def register_tool(protocol_handler: ProtocolHandler) -> None:
    tool = get_tool_instance()

    async def handler(
        product_name: str,
        product_image: Optional[str] = None,
        product_images: Optional[list] = None,
        product_detail_images: Optional[list] = None,
        product_composition_images: Optional[list] = None,
        style_reference_images: Optional[list] = None,
        selected_layout_asset_ids: Optional[list] = None,
        selected_layout_assets_by_type: Optional[dict] = None,
        selected_style_ids: Optional[list] = None,
        template_overrides: Optional[dict] = None,
        template_inputs_map: Optional[dict] = None,
        human_revision: Optional[dict] = None,
        forbidden_elements: Optional[str] = None,
        marketplace_site_id: Optional[str] = None,
        task: Optional[str] = None,
        generation_mode: Optional[str] = None,
    ) -> types.CallToolResult:
        try:
            return await tool.execute(
                product_name=product_name,
                product_image=product_image,
                product_images=product_images,
                product_detail_images=product_detail_images,
                product_composition_images=product_composition_images,
                style_reference_images=style_reference_images,
                selected_layout_asset_ids=selected_layout_asset_ids,
                selected_layout_assets_by_type=selected_layout_assets_by_type,
                selected_style_ids=selected_style_ids,
                template_overrides=template_overrides,
                template_inputs_map=template_inputs_map,
                human_revision=human_revision,
                forbidden_elements=forbidden_elements,
                marketplace_site_id=marketplace_site_id,
                task=task,
                generation_mode=generation_mode,
            )
        except ValueError as e:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"参数错误: {e}")],
                isError=True,
            )

    protocol_handler.register_tool(
        name=TOOL_NAME,
        description=TOOL_DESCRIPTION,
        input_schema=TOOL_INPUT_SCHEMA,
        handler=handler,
    )
    logger.info("Registered MCP tool: %s", TOOL_NAME)
