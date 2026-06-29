"""Extract Layout DSL from VLM layout brief via LLM."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import List, Optional, TYPE_CHECKING

from src.core.settings import resolve_path, Settings
from src.libs.llm.base_llm import Message
from src.libs.llm.llm_factory import LLMFactory
from src.listing.image_generation.dto import LayoutAsset
from src.listing.image_generation.json_utils import extract_json_object
from src.listing.image_generation.layout_reference_tool import LayoutReferenceTool

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_PATH = "config/prompts/layout_dsl_extraction.txt"
_ASSET_ID_RE = re.compile(r"[^a-z0-9_]+")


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
            from src.core.settings import load_settings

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

        user_content = (
            f"{self._prompt_template}\n\n"
            f"用户指定展示名: {display_name or '(自动生成)'}\n"
            f"适用槽位: {json.dumps(image_types or [], ensure_ascii=False)}\n"
            f"标签: {json.dumps(tags or [], ensure_ascii=False)}\n\n"
            f"排版参考图 VLM 分析结果:\n{brief}"
        )
        response = self.llm.chat(
            [
                Message(role="system", content="你是排版结构化专家，只输出合法 JSON。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.2,
            max_tokens=4096,
        )
        parsed = extract_json_object(response.content or "")
        asset_id = _normalize_asset_id(str(parsed.get("asset_id") or ""))
        layout_variant = str(parsed.get("layout_variant") or asset_id).strip()
        rules_raw = parsed.get("rules") or {}
        rules = dict(rules_raw) if isinstance(rules_raw, dict) else {}

        return LayoutAsset(
            asset_id=asset_id,
            display_name=str(parsed.get("display_name") or display_name or asset_id).strip(),
            asset_type="layout",
            version="1.0",
            source="user",
            image_types=[str(t) for t in (parsed.get("image_types") or image_types or [])],
            layout_variant=layout_variant,
            tags=[str(t) for t in (parsed.get("tags") or tags or [])],
            rules=rules,
            prompt_fragment=str(parsed.get("prompt_fragment") or brief).strip(),
            prompt_fragment_zh=str(parsed.get("prompt_fragment_zh") or brief).strip(),
        )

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
