"""MCP Tool: copy_analysis

End-to-end product copy analysis from market research Excel:
read Excel → download images → VLM extract English copy → LLM translate
→ LLM analyze → export result Excel → return local file path JSON.

Usage via MCP:
    Tool name: copy_analysis
    Input: file_path (required), optional sheet_name, output_path
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict
from typing import Any, Dict, Optional, TYPE_CHECKING

from mcp import types

from src.core.settings import load_settings, Settings
from src.listing.copy_analysis.copy_pipeline import CopyAnalysisResult, run_copy_analysis

if TYPE_CHECKING:
    from src.mcp_server.protocol_handler import ProtocolHandler

logger = logging.getLogger(__name__)

TOOL_NAME = "copy_analysis"
TOOL_DESCRIPTION = """Analyze product marketing copy from market research Excel.

Workflow: read Excel (ASIN, image URL, sales) → download product images →
Vision LLM extracts English copy → LLM translates to Chinese → LLM analyzes
copy characteristics → export sorted result Excel → return local output_file path.

Required: file_path (local Excel absolute path from WorkBuddy).
Optional: sheet_name (default first sheet), output_path (default system temp dir).
"""

TOOL_INPUT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "file_path": {
            "type": "string",
            "description": "本地 Excel 绝对路径，由 WorkBuddy 解析上传文件后传入",
        },
        "sheet_name": {
            "type": "string",
            "description": "工作表名；不传则读取第一个 sheet",
        },
        "output_path": {
            "type": "string",
            "description": "可选，结果 Excel 输出路径；默认写入系统临时目录 copy_analysis_result.xlsx",
        },
    },
    "required": ["file_path"],
}


def _result_to_json(result: CopyAnalysisResult, success: bool = True) -> str:
    payload = asdict(result)
    payload["success"] = success
    return json.dumps(payload, ensure_ascii=False, indent=2)


class CopyAnalysisTool:
    """MCP tool wrapper for copy analysis pipeline."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = load_settings()
        return self._settings

    async def execute(
        self,
        file_path: str,
        sheet_name: Optional[str] = None,
        output_path: Optional[str] = None,
    ) -> types.CallToolResult:
        file_path = (file_path or "").strip()
        if not file_path:
            raise ValueError("file_path 不能为空")

        logger.info("copy_analysis: file_path=%s sheet_name=%s", file_path, sheet_name)

        try:
            result = await asyncio.to_thread(
                run_copy_analysis,
                file_path=file_path,
                sheet_name=sheet_name,
                output_path=output_path,
                settings=self.settings,
            )
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=_result_to_json(result))],
                isError=False,
            )
        except ValueError as e:
            logger.warning("copy_analysis validation error: %s", e)
            error_payload = {
                "success": False,
                "output_file": "",
                "total_records": 0,
                "processed_records": 0,
                "failed_records": 0,
                "message": str(e),
            }
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(error_payload, ensure_ascii=False))],
                isError=True,
            )
        except Exception as e:
            logger.exception("copy_analysis failed")
            error_payload = {
                "success": False,
                "output_file": "",
                "total_records": 0,
                "processed_records": 0,
                "failed_records": 0,
                "message": f"分析失败: {e}",
            }
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(error_payload, ensure_ascii=False))],
                isError=True,
            )


_tool_instance: Optional[CopyAnalysisTool] = None


def get_tool_instance(settings: Optional[Settings] = None) -> CopyAnalysisTool:
    global _tool_instance
    if _tool_instance is None:
        _tool_instance = CopyAnalysisTool(settings=settings)
    return _tool_instance


def register_tool(protocol_handler: ProtocolHandler) -> None:
    tool = get_tool_instance()

    async def handler(
        file_path: str,
        sheet_name: Optional[str] = None,
        output_path: Optional[str] = None,
    ) -> types.CallToolResult:
        try:
            return await tool.execute(
                file_path=file_path,
                sheet_name=sheet_name,
                output_path=output_path,
            )
        except ValueError as e:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"参数错误: {e}")],
                isError=True,
            )

    protocol_handler.register_tool(
        name=TOOL_NAME,
        description=TOOL_DESCRIPTION,
        input_schema=TOOL_INPUT_SCHEMA,
        handler=handler,
    )
    logger.info("Registered MCP tool: %s", TOOL_NAME)
