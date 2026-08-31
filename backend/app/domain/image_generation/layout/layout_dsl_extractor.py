"""Extract Layout DSL from VLM layout brief via LLM."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, List, Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_path, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import LayoutAsset
from backend.app.domain.image_generation.utils.json_utils import salvage_layout_dsl
from backend.app.domain.image_generation.planning.layout_reference_tool import LayoutReferenceTool
from backend.app.domain.image_generation.layout.layout_regions import (
    normalize_regions_rules,
    render_structure_prompts,
    validate_regions_rules,
)

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/layout_dsl_extraction.txt"
_ASSET_ID_RE = re.compile(r"[^a-z0-9_]+")
_MAX_REGION_RETRIES = 1
_DSL_MAX_TOKENS = 8192
_RETRY_HINT = (
    "只输出合法 JSON；必须先输出完整 rules.regions（含 bbox、shape_type、至少一个 role=product）；"
    "必须含 rules.layer_sequence（底层→顶层全部 region id）；"
    "每个 region 必须有 shape_type（rect/rounded_rect/slant_rect/curved_panel）与 corner_radius；"
    "非直角面板须写 geometry_notes；文案只用 prompt_fragment_lines / prompt_fragment_zh_lines 短句数组；"
    "禁止多行大字符串、禁止字符串内英文双引号、禁止尾逗号与 markdown。"
)


class LayoutDslParseError(ValueError):
    """LLM output could not be parsed into a Layout DSL JSON object."""


class LayoutDslRegionsError(ValueError):
    """Parsed Layout DSL is missing valid regions/bbox."""


def _load_prompt() -> str:
    path = resolve_path(PROMPT_PATH)
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def _normalize_asset_id(raw: str) -> str:
    normalized = _ASSET_ID_RE.sub("_", (raw or "").strip().lower())
    normalized = normalized.strip("_")
    if not normalized:
        normalized = f"user_layout_{uuid.uuid4().hex[:8]}"
    if not normalized.startswith("user_"):
        normalized = f"user_{normalized}"
    return normalized


def _join_lines(value: Any) -> str:
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if str(item).strip()]
        return "\n".join(parts)
    return str(value or "").strip()


def _resolve_prompt_fragments(parsed: dict, brief: str) -> tuple[str, str]:
    """Prefer *_lines arrays; fall back to legacy string fields, then VLM brief."""
    en = _join_lines(parsed.get("prompt_fragment_lines"))
    if not en:
        en = str(parsed.get("prompt_fragment") or "").strip()
    zh = _join_lines(parsed.get("prompt_fragment_zh_lines"))
    if not zh:
        zh = str(parsed.get("prompt_fragment_zh") or "").strip()
    brief_text = (brief or "").strip()
    return en or brief_text, zh or brief_text


class LayoutDslExtractor:
    """Convert VLM layout brief into structured LayoutAsset."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
        layout_reference: Optional[LayoutReferenceTool] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._layout_reference = layout_reference
        self._prompt_template = _load_prompt()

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

    def _get_layout_reference(self) -> LayoutReferenceTool:
        if self._layout_reference is None:
            self._layout_reference = LayoutReferenceTool(settings=self._settings)
        return self._layout_reference

    def _build_asset(
        self,
        parsed: dict,
        *,
        brief: str,
        display_name: str,
        image_types: Optional[List[str]],
        tags: Optional[List[str]],
    ) -> LayoutAsset:
        asset_id = _normalize_asset_id(str(parsed.get("asset_id") or ""))
        layout_variant = str(parsed.get("layout_variant") or asset_id).strip()
        rules_raw = parsed.get("rules") or {}
        rules = normalize_regions_rules(
            dict(rules_raw) if isinstance(rules_raw, dict) else {}
        )
        try:
            validate_regions_rules(rules)
        except ValueError as exc:
            raise LayoutDslRegionsError(str(exc)) from exc

        structure_en, structure_zh = render_structure_prompts(rules)
        legacy_en, legacy_zh = _resolve_prompt_fragments(parsed, brief)
        # Structure Prompt is authoritative for layout prose; fall back to LLM lines if empty.
        prompt_fragment = structure_en or legacy_en
        prompt_fragment_zh = structure_zh or legacy_zh
        return LayoutAsset(
            asset_id=asset_id,
            display_name=str(parsed.get("display_name") or display_name or asset_id).strip(),
            asset_type="layout",
            version="1.1",
            source="user",
            image_types=[str(t) for t in (parsed.get("image_types") or image_types or [])],
            layout_variant=layout_variant,
            tags=[str(t) for t in (parsed.get("tags") or tags or [])],
            rules=rules,
            prompt_fragment=prompt_fragment,
            prompt_fragment_zh=prompt_fragment_zh,
            structure_prompt_en=structure_en,
            structure_prompt_zh=structure_zh,
        )

    def _parse_asset_from_llm(
        self,
        *,
        brief: str,
        display_name: str,
        image_types: Optional[List[str]],
        tags: Optional[List[str]],
        retry_hint: str = "",
    ) -> LayoutAsset:
        hint_block = f"\n\n上次输出不合规，请修正：{retry_hint}\n" if retry_hint else ""
        user_content = (
            f"{self._prompt_template}\n\n"
            f"用户指定展示名: {display_name or '(自动生成)'}\n"
            f"适用槽位: {json.dumps(image_types or [], ensure_ascii=False)}\n"
            f"标签: {json.dumps(tags or [], ensure_ascii=False)}\n"
            f"{hint_block}\n"
            f"排版参考图 VLM 分析结果:\n{brief}"
        )
        try:
            response = self.llm.chat(
                [
                    Message(
                        role="system",
                        content=(
                            "你是排版结构化专家，只输出合法 JSON 对象。"
                            "必须先输出 rules.regions（含 shape_type）与 layer_sequence；"
                            "文案只用短句数组 *_lines；"
                            "禁止字符串内裸换行与英文双引号；禁止尾逗号与 markdown。"
                        ),
                    ),
                    Message(role="user", content=user_content),
                ],
                temperature=0.2,
                max_tokens=_DSL_MAX_TOKENS,
                thinking_disabled=True,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            raise LayoutDslParseError(f"Layout DSL LLM 调用失败：{exc}") from exc

        raw = response.content or ""
        try:
            parsed = salvage_layout_dsl(raw)
        except ValueError as exc:
            raise LayoutDslParseError(f"Layout DSL 解析失败：{exc}") from exc

        return self._build_asset(
            parsed,
            brief=brief,
            display_name=display_name,
            image_types=image_types,
            tags=tags,
        )

    def extract_from_brief(
        self,
        layout_brief: str,
        display_name: str = "",
        image_types: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
    ) -> LayoutAsset:
        brief = (layout_brief or "").strip()
        if not brief:
            raise ValueError("排版参考描述为空，无法提取 Layout DSL")

        last_error: Optional[Exception] = None
        retry_hint = ""
        for _attempt in range(_MAX_REGION_RETRIES + 1):
            try:
                return self._parse_asset_from_llm(
                    brief=brief,
                    display_name=display_name,
                    image_types=image_types,
                    tags=tags,
                    retry_hint=retry_hint,
                )
            except (LayoutDslParseError, LayoutDslRegionsError) as exc:
                last_error = exc
                retry_hint = f"{_RETRY_HINT} 具体错误：{exc}"
                logger.warning("Layout DSL extraction failed: %s", exc)

        assert last_error is not None
        if isinstance(last_error, LayoutDslParseError):
            raise last_error
        raise LayoutDslRegionsError(
            f"Layout DSL 缺少有效 regions/bbox：{last_error}"
        ) from last_error

    def extract_from_images(
        self,
        image_paths: List[str],
        display_name: str = "",
        image_types: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
    ) -> LayoutAsset:
        layout_result = self._get_layout_reference().run(image_paths)
        brief = layout_result.layout_reference_brief_zh or layout_result.layout_reference_brief
        asset = self.extract_from_brief(
            brief,
            display_name=display_name,
            image_types=image_types,
            tags=tags,
        )
        asset.reference_images = list(image_paths)
        return asset
