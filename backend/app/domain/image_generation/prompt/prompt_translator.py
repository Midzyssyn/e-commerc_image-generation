"""Translate English image-generation prompts to Chinese for human review."""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from backend.app.domain.shared.settings import resolve_path, Settings
from backend.app.domain.shared.llm.base_llm import Message
from backend.app.domain.shared.llm.llm_factory import LLMFactory

if TYPE_CHECKING:
    from backend.app.domain.shared.llm.base_llm import BaseLLM

TRANSLATION_PROMPT_PATH = "config/prompts/prompt_translation.txt"


def _load_translation_prompt() -> str:
    path = resolve_path(TRANSLATION_PROMPT_PATH)
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


class PromptTranslator:
    """LLM-based translator for image generation prompts (review use only)."""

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

    def translate(self, english_prompt: str) -> str:
        """Translate an English image prompt to Chinese for dashboard review."""
        source = (english_prompt or "").strip()
        if not source:
            return ""

        user_content = f"{self._prompt_template}\n{source}"
        response = self.llm.chat(
            [
                Message(
                    role="system",
                    content="你是专业电商商品摄影 Prompt 翻译专家，只输出中文译文。",
                ),
                Message(role="user", content=user_content),
            ],
            temperature=0.2,
            max_tokens=4096,
        )
        return (response.content or "").strip()
