"""Translate short on-image template copy to Chinese for dashboard captions."""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_path, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

TRANSLATION_PROMPT_PATH = "config/prompts/template_copy_translation.txt"


def _load_translation_prompt() -> str:
    path = resolve_path(TRANSLATION_PROMPT_PATH)
    if not path.exists():
        return (
            "将以下电商商品图上的短文案忠实翻译成简洁中文，只输出译文，不要解释。"
            "保留数字与单位；list 多项用中文顿号连接。"
        )
    return path.read_text(encoding="utf-8").strip()


class TemplateCopyTranslator:
    """Field-level en→zh translator for template copy captions."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional["BaseLLM"] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._prompt_template = _load_translation_prompt()

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            from backend.app.domain.shared.settings import load_settings

            self._settings = load_settings()
        return self._settings

    @property
    def llm(self) -> "BaseLLM":
        if self._llm is None:
            self._llm = LLMFactory.create(self.settings)
        return self._llm

    def translate(self, source: str, field_label: str = "") -> str:
        text = (source or "").strip()
        if not text:
            return ""
        label = (field_label or "").strip()
        user_lines = [self._prompt_template, f"字段：{label}" if label else "", f"原文：{text}"]
        user_content = "\n".join(line for line in user_lines if line)
        response = self.llm.chat(
            [
                Message(
                    role="system",
                    content="你是跨境电商商品图文案翻译专家，只输出中文译文。",
                ),
                Message(role="user", content=user_content),
            ],
            temperature=0.2,
            max_tokens=512,
        )
        return (response.content or "").strip()
