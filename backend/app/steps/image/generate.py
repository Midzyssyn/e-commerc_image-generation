"""Business stage: full product image generation via domain pipeline."""

from __future__ import annotations

from typing import Any

from backend.app.schemas.image_flow import ImageGenerateRequest


def run_generate(req: ImageGenerateRequest) -> dict[str, Any]:
    """Run ProductImagePipeline.run (plan + prompt + generate internally)."""
    if req.dry_run:
        from backend.app.steps.image.plan import run_plan

        plan_out = run_plan(
            product_name=req.product_name,
            use_llm=False,
            generation_mode=req.generation_mode,
            marketplace_site_id=req.marketplace_site_id,
            forbidden_elements=req.forbidden_elements,
            product_detail_images=req.product_detail_images,
            product_composition_images=req.product_composition_images,
            style_reference_images=req.style_reference_images,
            selected_shop_id=req.selected_shop_id,
            operator_id=req.operator_id,
        )
        return {
            "mode": "dry_run",
            "skipped_generate": True,
            "plan": plan_out,
            "images": [],
            "output_dir": None,
        }

    from backend.app.domain.image_generation.product_image_pipeline import ProductImagePipeline

    pipeline = ProductImagePipeline()
    result = pipeline.run(
        product_name=req.product_name,
        product_detail_images=list(req.product_detail_images),
        product_composition_images=list(req.product_composition_images),
        style_reference_images=list(req.style_reference_images),
        selected_shop_id=req.selected_shop_id,
        operator_id=req.operator_id,
        forbidden_elements=req.forbidden_elements,
        marketplace_site_id=req.marketplace_site_id,
        generation_mode=req.generation_mode,
    )
    payload = result.to_dict() if hasattr(result, "to_dict") else {"raw": str(result)}
    images = _extract_image_paths(payload)
    return {
        "mode": "generated",
        "skipped_generate": False,
        "result": payload,
        "images": images,
        "output_dir": payload.get("output_dir") or payload.get("product_image_output_dir"),
    }


def _extract_image_paths(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Best-effort flatten of generated image paths for the frontend gallery."""
    found: list[dict[str, Any]] = []
    generated = payload.get("generated_images") or payload.get("images") or []
    if isinstance(generated, list):
        for item in generated:
            if isinstance(item, dict):
                path = item.get("file_path") or item.get("path") or item.get("url")
                if path:
                    found.append(
                        {
                            "path": str(path),
                            "image_type": item.get("image_type"),
                            "variant_index": item.get("variant_index"),
                        }
                    )
            elif isinstance(item, str) and item.strip():
                found.append({"path": item.strip()})
    # Nested map: image_type → variant → item
    nested = payload.get("product_image_generated") or {}
    if isinstance(nested, dict):
        for image_type, slots in nested.items():
            if not isinstance(slots, dict):
                continue
            for variant, item in slots.items():
                if not isinstance(item, dict):
                    continue
                path = item.get("file_path") or item.get("path")
                if path:
                    found.append(
                        {
                            "path": str(path),
                            "image_type": str(image_type),
                            "variant_index": variant,
                        }
                    )
    return found
