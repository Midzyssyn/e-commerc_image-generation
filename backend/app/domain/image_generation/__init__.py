"""Amazon product image generation workflow.

Package layout:
  workflow.py / product_image_pipeline.py / planner.py  — orchestration entrypoints
  dto.py                                                — shared data models
  prompt/        — Prompt assembly (PromptAgent, rules, human revision)
  planning/      — Creative planning & vision analysis
  generation/    — Image generation tool & reference routing
  layout/        — Layout DSL, regions, shop packs, visual assets
  template/      — Template copy, forms, slot filling
  size/          — Size profiles, planner, provider capabilities
  style/         — Brand styles & palette extraction
  registry/      — Marketplace & generation mode registry
  providers/     — gpt_image / wan_image backends
  utils/         — Shared helpers (json_utils)
"""

from backend.app.domain.image_generation.dto import ProductImageRequest, ProductImageWorkflowResult
from backend.app.domain.image_generation.product_image_pipeline import (
    ProductImagePipeline,
    run_product_image_generation,
)

__all__ = [
    "ProductImageRequest",
    "ProductImageWorkflowResult",
    "ProductImagePipeline",
    "run_product_image_generation",
]
