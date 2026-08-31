"""Business stage: build base prompt before rule appenders."""

from __future__ import annotations

from typing import Any, Optional


def run_build_base_prompt(
    *,
    product_name: str,
    image_type: str = "white_bg",
    plan_description: str = "",
    base_prompt: Optional[str] = None,
    use_llm: bool = False,
) -> dict[str, Any]:
    """
    Produce the base prompt string.

    Prefer explicit base_prompt; else offline template; optional LLM path reserved.
    """
    if base_prompt and base_prompt.strip():
        return {
            "mode": "provided",
            "base_prompt": base_prompt.strip(),
            "product_name": product_name,
            "image_type": image_type,
        }

    if use_llm:
        try:
            return _run_prompt_agent(
                product_name=product_name,
                image_type=image_type,
                plan_description=plan_description,
            )
        except Exception as exc:  # noqa: BLE001
            offline = _offline_base(product_name, image_type, plan_description)
            return {
                "mode": "llm_failed",
                "error": str(exc),
                "base_prompt": offline,
                "product_name": product_name,
                "image_type": image_type,
            }

    return {
        "mode": "offline",
        "base_prompt": _offline_base(product_name, image_type, plan_description),
        "product_name": product_name,
        "image_type": image_type,
    }


def _offline_base(product_name: str, image_type: str, plan_description: str) -> str:
    plan = (plan_description or "").strip()
    plan_line = f" Creative intent: {plan}." if plan else ""
    return (
        f"Professional Amazon product image of {product_name}, "
        f"image type {image_type}, photorealistic, sharp focus, "
        f"accurate product geometry, no invented accessories.{plan_line}"
    )


def _run_prompt_agent(
    *,
    product_name: str,
    image_type: str,
    plan_description: str,
) -> dict[str, Any]:
    """Best-effort: if PromptAgent API differs, fall back is handled by caller."""
    from backend.app.domain.image_generation.prompt.prompt_agent import PromptAgent

    agent = PromptAgent()
    # Prefer a simple generate-like method if present
    if hasattr(agent, "run"):
        text = agent.run(  # type: ignore[call-arg]
            product_name=product_name,
            image_type=image_type,
            plan_description=plan_description,
        )
        if isinstance(text, dict):
            prompt = str(text.get("prompt") or text.get("base_prompt") or text)
        else:
            prompt = str(text)
    else:
        prompt = _offline_base(product_name, image_type, plan_description)
    return {
        "mode": "llm",
        "base_prompt": prompt,
        "product_name": product_name,
        "image_type": image_type,
    }
