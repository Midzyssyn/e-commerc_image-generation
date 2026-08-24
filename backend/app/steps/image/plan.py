"""Business stage: creative planning via domain workflow."""

from __future__ import annotations

from typing import Any, Optional

from backend.app.schemas.image_flow import ImagePlanRequest, ImagePlanResponse


def run_plan(
    *,
    product_name: str,
    image_type: str = "white_bg",
    plan_description: str = "",
    use_llm: bool = False,
    generation_mode: str = "main_image",
    marketplace_site_id: str = "amazon_us",
    forbidden_elements: Optional[str] = None,
    product_detail_images: Optional[list[str]] = None,
    product_composition_images: Optional[list[str]] = None,
    style_reference_images: Optional[list[str]] = None,
    selected_shop_id: str = "",
    operator_id: str = "api",
) -> dict[str, Any]:
    """
    Return a planning snapshot.

    When use_llm=True, calls ProductImageWorkflow.plan_only.
    Default / offline path is deterministic for local/dev without API keys.
    """
    if use_llm:
        try:
            return _run_plan_llm(
                product_name=product_name,
                generation_mode=generation_mode,
                marketplace_site_id=marketplace_site_id,
                forbidden_elements=forbidden_elements,
                product_detail_images=product_detail_images or [],
                product_composition_images=product_composition_images or [],
                style_reference_images=style_reference_images or [],
                selected_shop_id=selected_shop_id,
                operator_id=operator_id,
                image_type=image_type,
            )
        except Exception as exc:  # noqa: BLE001
            return {
                "mode": "llm_failed",
                "error": str(exc),
                "product_name": product_name,
                "image_type": image_type,
                "plan_description": plan_description
                or f"Hero product shot for {product_name} ({image_type})",
            }

    description = plan_description or (
        f"Clean ecommerce hero for '{product_name}', slot={image_type}, "
        "accurate product identity, marketplace-safe composition."
    )
    return {
        "mode": "offline",
        "product_name": product_name,
        "image_type": image_type,
        "plan_description": description,
        "slots": [{"image_type": image_type, "intent": "primary_visual"}],
    }


def run_plan_request(req: ImagePlanRequest) -> ImagePlanResponse:
    out = run_plan(
        product_name=req.product_name,
        use_llm=req.use_llm,
        generation_mode=req.generation_mode,
        marketplace_site_id=req.marketplace_site_id,
        forbidden_elements=req.forbidden_elements,
        product_detail_images=req.product_detail_images,
        product_composition_images=req.product_composition_images,
        style_reference_images=req.style_reference_images,
        selected_shop_id=req.selected_shop_id,
        operator_id=req.operator_id,
    )
    return ImagePlanResponse(
        mode=str(out.get("mode") or "unknown"),
        plan=out.get("plan") if isinstance(out.get("plan"), dict) else out,
        error=out.get("error"),
    )


def _run_plan_llm(
    *,
    product_name: str,
    generation_mode: str,
    marketplace_site_id: str,
    forbidden_elements: Optional[str],
    product_detail_images: list[str],
    product_composition_images: list[str],
    style_reference_images: list[str],
    selected_shop_id: str,
    operator_id: str,
    image_type: str,
) -> dict[str, Any]:
    from backend.app.domain.image_generation.dto import ProductImageRequest
    from backend.app.domain.image_generation.workflow import ProductImageWorkflow

    detail = list(product_detail_images)
    request = ProductImageRequest(
        product_name=product_name,
        product_image=detail[0] if detail else None,
        product_images=detail,
        product_detail_images=detail,
        product_composition_images=list(product_composition_images),
        style_reference_images=list(style_reference_images),
        generation_mode=generation_mode,
        marketplace_site_id=marketplace_site_id,
        forbidden_elements=(forbidden_elements or "").strip() or None,
        selected_shop_id=selected_shop_id,
        operator_id=operator_id,
    )
    workflow = ProductImageWorkflow()
    result = workflow.plan_only(request)
    plan = result.to_dict() if hasattr(result, "to_dict") else {"raw": str(result)}
    return {
        "mode": "llm",
        "product_name": product_name,
        "image_type": image_type,
        "plan": plan,
        "plan_description": _summarize_plan(plan),
    }


def _summarize_plan(plan: dict[str, Any]) -> str:
    items = plan.get("image_plan") or []
    types = [str(i.get("image_type") or "") for i in items if isinstance(i, dict)]
    types = [t for t in types if t]
    if types:
        return "Slots: " + ", ".join(types[:12])
    return str(plan.get("visual_identity_brief") or "")[:500]
