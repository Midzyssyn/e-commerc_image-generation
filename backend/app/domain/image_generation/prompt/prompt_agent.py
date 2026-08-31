"""Prompt agent: assemble title, subtitle, and image generation prompt."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_path, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import ProductAnalysis, PromptAgentResult, StyleProfile, TemplateField
from backend.app.domain.image_generation.utils.json_utils import extract_json_object
from backend.app.domain.image_generation.registry.marketplace_registry import get_marketplace
from backend.app.domain.image_generation.template.template_copy import build_copy_section, merge_copy_into_prompt

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/prompt_agent.txt"
REVISE_PROMPT_PATH = "config/prompts/prompt_revise.txt"
ZH_REVISE_PROMPT_PATH = "config/prompts/prompt_zh_revise.txt"
SUMMARY_REVISE_PROMPT_PATH = "config/prompts/plan_description_revise_from_summary.txt"
MIN_PROMPT_WORDS = 80


def _load_prompt_file(relative_path: str) -> str:
    path = resolve_path(relative_path)
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def _load_prompt() -> str:
    return _load_prompt_file(PROMPT_PATH)


def _word_count(text: str) -> int:
    return len(text.split())


def _apply_user_copy(
    prompt_text: str,
    template_inputs: Dict[str, Any],
    template_fields: List[TemplateField],
) -> str:
    if not template_fields:
        return prompt_text
    copy_block = build_copy_section(template_inputs, template_fields)
    return merge_copy_into_prompt(prompt_text, copy_block, template_inputs, template_fields)


class PromptAgent:
    """Generate copy and detailed image prompt for a single planned image."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._prompt_template = _load_prompt()
        self._revise_template = _load_prompt_file(REVISE_PROMPT_PATH)
        self._zh_revise_template = _load_prompt_file(ZH_REVISE_PROMPT_PATH)
        self._summary_revise_template = _load_prompt_file(SUMMARY_REVISE_PROMPT_PATH)

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            from backend.app.domain.shared.settings import load_settings

            self._settings = load_settings()
        return self._settings

    @property
    def llm(self) -> BaseLLM:
        if self._llm is None:
            self._llm = LLMFactory.create(self.settings)
        return self._llm

    def run(
        self,
        product_analysis: ProductAnalysis,
        image_type: str,
        *,
        style_profile: Optional[StyleProfile] = None,
        template_type: str = "",
        template_inputs: Optional[Dict[str, Any]] = None,
        rendered_template_prompt: str = "",
        template_fields: Optional[List[TemplateField]] = None,
        persona: str = "",
        scene: str = "",
        product_name: str = "",
        plan_description: str = "",
        visual_identity_brief: str = "",
        human_revision_notes: str = "",
        forbidden_elements: str = "",
        reference_mode: str = "detail",
        marketplace_site_id: str = "amazon_us",
        photo_panel_count: int = 0,
        panel_content_locked: bool = False,
    ) -> PromptAgentResult:
        identity = visual_identity_brief or product_analysis.visual_identity_brief
        profile = style_profile or StyleProfile()
        inputs = dict(template_inputs or {})
        fields = list(template_fields or [])
        marketplace = get_marketplace(marketplace_site_id)
        panel_count = max(0, int(photo_panel_count or 0))
        content_locked = bool(panel_content_locked) and panel_count >= 2
        context = {
            "marketplace": marketplace.to_dict(),
            "product_name": product_name,
            "product_analysis": product_analysis.to_dict(),
            "visual_identity_brief": identity,
            "style_profile": profile.to_dict(),
            "template_type": template_type,
            "template_inputs": inputs,
            "rendered_template_prompt": rendered_template_prompt,
            "persona": persona,
            "scene": scene,
            "image_type": image_type,
            "plan_description": plan_description,
            "human_revision_notes": (human_revision_notes or "").strip(),
            "forbidden_elements": (forbidden_elements or "").strip(),
            "reference_mode": (reference_mode or "detail").strip(),
            "photo_panel_count": panel_count,
            "panel_content_locked": content_locked,
        }
        user_content = f"{self._prompt_template}\n{json.dumps(context, ensure_ascii=False, indent=2)}"

        response = self.llm.chat(
            [
                Message(role="system", content="你是亚马逊商品摄影创意总监，输出详细中文标题/副标题与超长英文生图 Prompt。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.6,
            max_tokens=4096,
        )
        parsed = extract_json_object(response.content or "")
        prompt_text = str(parsed.get("prompt") or "").strip()

        if _word_count(prompt_text) < MIN_PROMPT_WORDS:
            retry_content = (
                f"{user_content}\n\n"
                f"上次生成的 prompt 仅 {_word_count(prompt_text)} 个英文单词，不足 {MIN_PROMPT_WORDS}。"
                "请重新生成，prompt 必须至少120个英文单词，包含 PRODUCT FIDELITY LOCK 段落。"
            )
            response = self.llm.chat(
                [
                    Message(role="system", content="你是亚马逊商品摄影创意总监。"),
                    Message(role="user", content=retry_content),
                ],
                temperature=0.5,
                max_tokens=4096,
            )
            parsed = extract_json_object(response.content or "")
            prompt_text = str(parsed.get("prompt") or prompt_text).strip()

        prompt_text = _apply_user_copy(prompt_text, inputs, fields)

        return PromptAgentResult(
            title=str(parsed.get("title") or "").strip(),
            subtitle=str(parsed.get("subtitle") or "").strip(),
            prompt=prompt_text,
            image_type=image_type,
        )

    def revise(self, existing_prompt: str, revision_notes: str) -> str:
        """LLM-based smart merge: rewrite prompt incorporating employee revision notes."""
        notes = (revision_notes or "").strip()
        base = (existing_prompt or "").strip()
        if not notes:
            return base
        if not base:
            return notes

        context = {
            "existing_prompt": base,
            "revision_notes": notes,
        }
        user_content = f"{self._revise_template}\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        response = self.llm.chat(
            [
                Message(role="system", content="你是亚马逊商品摄影创意总监，输出修订后的英文生图 Prompt。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.4,
            max_tokens=4096,
        )
        parsed = extract_json_object(response.content or "")
        revised = str(parsed.get("prompt") or "").strip()
        return revised or base

    def revise_from_zh(self, existing_prompt: str, edited_chinese_prompt: str) -> str:
        """Rewrite English image prompt from employee-edited Chinese full text."""
        chinese = (edited_chinese_prompt or "").strip()
        base = (existing_prompt or "").strip()
        if not chinese:
            return base
        if not base:
            return chinese

        context = {
            "existing_english_prompt": base,
            "edited_chinese_prompt": chinese,
        }
        user_content = f"{self._zh_revise_template}\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        response = self.llm.chat(
            [
                Message(
                    role="system",
                    content="你是亚马逊商品摄影创意总监，根据员工中文修订输出完整英文生图 Prompt。",
                ),
                Message(role="user", content=user_content),
            ],
            temperature=0.4,
            max_tokens=4096,
        )
        parsed = extract_json_object(response.content or "")
        revised = str(parsed.get("prompt") or "").strip()
        return revised or base

    def revise_description_from_summary(
        self,
        existing_description: str,
        edited_summary: str,
    ) -> str:
        """Smart-merge employee-edited 画面概览 into five-section 完整创意描述."""
        summary = (edited_summary or "").strip()
        base = (existing_description or "").strip()
        if not summary:
            return base
        if not base:
            return summary

        context = {
            "existing_description": base,
            "edited_summary": summary,
        }
        user_content = (
            f"{self._summary_revise_template}\n"
            f"{json.dumps(context, ensure_ascii=False, indent=2)}"
        )
        response = self.llm.chat(
            [
                Message(
                    role="system",
                    content="你是亚马逊商品摄影创意总监，将画面概览少删合并进完整创意描述。",
                ),
                Message(role="user", content=user_content),
            ],
            temperature=0.4,
            max_tokens=4096,
        )
        try:
            parsed = extract_json_object(response.content or "")
        except (ValueError, TypeError) as exc:
            logger.warning("revise_description_from_summary JSON parse failed: %s", exc)
            return base
        revised = str(parsed.get("description") or "").strip()
        return revised or base
