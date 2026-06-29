"""Copy analysis pipeline: VLM extract → LLM translate → LLM analyze."""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

ProgressCallback = Callable[[str, int, int, str], None]

from src.core.settings import load_settings, resolve_path, Settings
from src.libs.llm.base_llm import Message
from src.libs.llm.base_vision_llm import BaseVisionLLM, ImageInput
from src.libs.llm.llm_factory import LLMFactory
from src.listing.copy_analysis.embedded_images import (
    EmbeddedImage,
    extract_embedded_images_by_row,
    is_dispimg_formula,
    is_image_url,
)
from src.listing.copy_analysis.excel_io import export_result_excel, read_excel
from src.listing.copy_analysis.image_client import fetch_image

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

PROMPT_FILES = {
    "extraction": "config/prompts/copy_extraction.txt",
    "translation": "config/prompts/copy_translation.txt",
    "analysis": "config/prompts/copy_analysis.txt",
}


def _load_prompt(name: str) -> str:
    path = resolve_path(PROMPT_FILES[name])
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"Prompt file not found: {path}")


@dataclass
class CopyAnalysisResult:
    success: bool
    output_file: str
    total_records: int
    processed_records: int
    failed_records: int
    message: str


class CopyAnalysisPipeline:
    """Orchestrates Excel read, per-row VLM/LLM processing, and Excel export."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        llm: Optional[BaseLLM] = None,
        vision_llm: Optional[BaseVisionLLM] = None,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._vision_llm = vision_llm
        self._extraction_prompt = _load_prompt("extraction")
        self._translation_prompt = _load_prompt("translation")
        self._analysis_prompt = _load_prompt("analysis")
        self._embedded_by_row: Dict[int, EmbeddedImage] = {}

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = load_settings()
        return self._settings

    @property
    def llm(self) -> BaseLLM:
        if self._llm is None:
            self._llm = LLMFactory.create(self.settings)
        return self._llm

    @property
    def vision_llm(self) -> BaseVisionLLM:
        if self._vision_llm is None:
            if not self.settings.vision_llm or not self.settings.vision_llm.enabled:
                raise ValueError("Vision LLM 未启用，请在 settings.yaml 中配置 vision_llm.enabled=true")
            self._vision_llm = LLMFactory.create_vision_llm(self.settings)
        return self._vision_llm

    def _extract_english_copy(self, image_bytes: bytes, mime_type: str) -> str:
        response = self.vision_llm.chat_with_image(
            text=self._extraction_prompt,
            image=ImageInput(data=image_bytes, mime_type=mime_type),
        )
        return (response.content or "").strip()

    def _translate_copy(self, english_copy: str) -> str:
        if not english_copy or english_copy == "(no English copy detected)":
            return ""
        user_content = f"{self._translation_prompt}\n\n{english_copy}"
        response = self.llm.chat(
            [
                Message(role="system", content="你是专业电商文案翻译专家。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.3,
        )
        return (response.content or "").strip()

    def _analyze_copy(self, chinese_copy: str) -> str:
        if not chinese_copy:
            return "无法分析：无中文文案"
        user_content = f"{self._analysis_prompt}\n\n{chinese_copy}"
        response = self.llm.chat(
            [
                Message(role="system", content="你是电商文案分析专家。"),
                Message(role="user", content=user_content),
            ],
            temperature=0.4,
        )
        return (response.content or "").strip()

    def _resolve_image(self, record: Dict[str, Any]) -> tuple[bytes, str]:
        """Resolve image bytes: embedded Excel image first, then URL download."""
        embedded_bytes = record.get("image_bytes")
        mime_type = record.get("image_mime_type")

        if not embedded_bytes:
            excel_row = record.get("excel_row")
            if excel_row and self._embedded_by_row:
                embedded = self._embedded_by_row.get(int(excel_row))
                if embedded:
                    embedded_bytes = embedded.data
                    mime_type = embedded.mime_type

        if embedded_bytes:
            return embedded_bytes, mime_type or "image/jpeg"

        image_url = (record.get("image_url") or "").strip()
        if is_dispimg_formula(image_url):
            image_url = ""
        if image_url and is_image_url(image_url):
            fetch_result = fetch_image(image_url)
            return fetch_result.data, fetch_result.mime_type

        raise ValueError("无可用图片：未找到嵌入图片或有效图片 URL")

    def _process_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        asin = record["asin"]
        image_url = record.get("image_url", "")
        sales = record["sales"]
        result = {
            "asin": asin,
            "image_url": image_url,
            "sales": sales,
            "english_copy": "",
            "chinese_copy": "",
            "analysis": "",
            "error": None,
        }

        image_bytes: Optional[bytes] = None
        try:
            image_bytes, mime_type = self._resolve_image(record)

            english_copy = self._extract_english_copy(image_bytes, mime_type)
            result["english_copy"] = english_copy

            chinese_copy = self._translate_copy(english_copy)
            result["chinese_copy"] = chinese_copy

            analysis = self._analyze_copy(chinese_copy)
            result["analysis"] = analysis

        except Exception as e:
            logger.warning("Failed to process ASIN %s: %s", asin, e)
            result["error"] = str(e)
            result["analysis"] = f"处理失败：{e}"
        finally:
            if image_bytes is not None and image_bytes is not record.get("image_bytes"):
                del image_bytes

        return result

    def run(
        self,
        file_path: str,
        sheet_name: Optional[str] = None,
        output_path: Optional[str] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> CopyAnalysisResult:
        if on_progress:
            on_progress("read", 0, 1, "")

        self._embedded_by_row = extract_embedded_images_by_row(file_path, sheet_name=sheet_name)
        records = read_excel(file_path, sheet_name=sheet_name)
        total = len(records)
        processed = 0
        failed = 0
        output_rows: List[Dict[str, Any]] = []

        for i, record in enumerate(records, start=1):
            asin = record.get("asin", "")
            logger.info("Processing %d/%d ASIN=%s", i, total, asin)
            if on_progress:
                on_progress("processing", i, total, asin)
            row = self._process_record(record)
            if row.get("error"):
                failed += 1
            else:
                processed += 1
            output_rows.append(row)

        if on_progress:
            on_progress("export", total, total, "")

        if output_path:
            out = Path(output_path)
        else:
            out = Path(tempfile.gettempdir()) / "copy_analysis_result.xlsx"

        output_file = export_result_excel(output_rows, str(out))

        message = "Analysis completed successfully."
        if failed > 0:
            message = f"Analysis completed with {failed} failed record(s)."

        return CopyAnalysisResult(
            success=True,
            output_file=output_file,
            total_records=total,
            processed_records=processed,
            failed_records=failed,
            message=message,
        )


def run_copy_analysis(
    file_path: str,
    sheet_name: Optional[str] = None,
    output_path: Optional[str] = None,
    settings: Optional[Settings] = None,
    llm: Optional[BaseLLM] = None,
    vision_llm: Optional[BaseVisionLLM] = None,
    on_progress: Optional[ProgressCallback] = None,
) -> CopyAnalysisResult:
    """Entry point for copy analysis pipeline."""
    pipeline = CopyAnalysisPipeline(settings=settings, llm=llm, vision_llm=vision_llm)
    return pipeline.run(
        file_path=file_path,
        sheet_name=sheet_name,
        output_path=output_path,
        on_progress=on_progress,
    )
