"""Unit tests for copy_analysis MCP tool and pipeline helpers."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.libs.llm.base_llm import ChatResponse
from src.listing.copy_analysis.copy_pipeline import CopyAnalysisPipeline, run_copy_analysis
from src.listing.copy_analysis.embedded_images import (
    extract_embedded_images_by_row,
    is_dispimg_formula,
    is_image_url,
)
from src.listing.copy_analysis.excel_io import export_result_excel, read_excel
from src.listing.copy_analysis.image_client import ImageFetchResult
from src.mcp_server.protocol_handler import ProtocolHandler
from src.mcp_server.tools.copy_analysis import (
    TOOL_NAME,
    CopyAnalysisTool,
    register_tool,
)


def _write_sample_excel(path: Path, columns: dict) -> None:
    df = pd.DataFrame(columns)
    df.to_excel(path, index=False, engine="openpyxl")


class TestEmbeddedImages:
    def test_is_dispimg_formula(self) -> None:
        assert is_dispimg_formula('=DISPIMG("ID_ABC123",1)')
        assert is_dispimg_formula('=_xlfn.DISPIMG("ID_ABC123",1)')
        assert not is_dispimg_formula("http://img/1.jpg")

    def test_is_image_url(self) -> None:
        assert is_image_url("https://example.com/a.jpg")
        assert not is_image_url('=DISPIMG("ID_ABC",1)')

    def test_extract_embedded_images_real_file(self) -> None:
        real_path = Path("D:/Code/listing-RAG/copywriter数据/菜板数据源.xlsx")
        if not real_path.exists():
            pytest.skip("Real market research Excel not available")
        row_map = extract_embedded_images_by_row(str(real_path))
        assert len(row_map) >= 1
        first = next(iter(row_map.values()))
        assert len(first.data) > 0
        assert first.source == "wps_dispimg"


class TestExcelIO:
    def test_read_excel_chinese_columns(self, tmp_path: Path) -> None:
        xlsx = tmp_path / "input.xlsx"
        _write_sample_excel(
            xlsx,
            {
                "ASIN": ["B001", "B002"],
                "图片链接": ["http://img/1.jpg", "http://img/2.jpg"],
                "子销量": [100, 50],
            },
        )
        records = read_excel(str(xlsx))
        assert len(records) == 2
        assert records[0]["asin"] == "B001"
        assert records[0]["image_url"] == "http://img/1.jpg"
        assert records[0]["sales"] == 100.0

    def test_read_excel_dispimg_embedded_images(self, tmp_path: Path) -> None:
        real_path = Path("D:/Code/listing-RAG/copywriter数据/菜板数据源.xlsx")
        if not real_path.exists():
            pytest.skip("Real market research Excel not available")

        records = read_excel(str(real_path))
        assert len(records) >= 1
        assert records[0].get("image_bytes")
        assert records[0]["image_url"] == ""

    def test_read_excel_english_columns(self, tmp_path: Path) -> None:
        xlsx = tmp_path / "input_en.xlsx"
        _write_sample_excel(
            xlsx,
            {
                "asin": ["A1"],
                "image_url": ["http://img/a.jpg"],
                "sales": [200],
            },
        )
        records = read_excel(str(xlsx))
        assert records[0]["asin"] == "A1"
        assert records[0]["sales"] == 200.0

    def test_read_excel_missing_column_raises(self, tmp_path: Path) -> None:
        xlsx = tmp_path / "bad.xlsx"
        _write_sample_excel(xlsx, {"ASIN": ["B001"], "图片链接": ["http://x"]})
        with pytest.raises(ValueError, match="缺少必填列"):
            read_excel(str(xlsx))

    def test_read_excel_file_not_found(self) -> None:
        with pytest.raises(ValueError, match="文件不存在"):
            read_excel("/nonexistent/path.xlsx")

    def test_export_result_excel_sorted_by_sales_desc(self, tmp_path: Path) -> None:
        rows = [
            {
                "asin": "B001",
                "english_copy": "Hello",
                "chinese_copy": "你好",
                "sales": 10,
                "analysis": "分析1",
            },
            {
                "asin": "B002",
                "english_copy": "World",
                "chinese_copy": "世界",
                "sales": 99,
                "analysis": "分析2",
            },
        ]
        out = tmp_path / "result.xlsx"
        export_result_excel(rows, str(out))
        df = pd.read_excel(out, header=3, engine="openpyxl")
        assert list(df.columns) == [
            "Rank",
            "ASIN",
            "English Copy",
            "Chinese Copy",
            "Sales",
            "AI Analysis",
        ]
        assert df.iloc[0]["Rank"] == 1
        assert df.iloc[0]["ASIN"] == "B002"
        assert df.iloc[0]["Sales"] == 99
        assert df.iloc[1]["ASIN"] == "B001"


class TestCopyAnalysisPipeline:
    def test_process_record_embedded_image(self) -> None:
        mock_vision = MagicMock()
        mock_vision.chat_with_image.return_value = ChatResponse(
            content="Embedded copy text", model="vision-test"
        )
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content="嵌入文案", model="llm-test"),
            ChatResponse(content="功能说明型文案", model="llm-test"),
        ]

        pipeline = CopyAnalysisPipeline(llm=mock_llm, vision_llm=mock_vision)
        with patch("src.listing.copy_analysis.copy_pipeline.fetch_image") as mock_fetch:
            row = pipeline._process_record(
                {
                    "asin": "B001",
                    "image_url": "",
                    "sales": 10,
                    "image_bytes": b"embedded-image",
                    "image_mime_type": "image/jpeg",
                }
            )
        mock_fetch.assert_not_called()
        assert row["english_copy"] == "Embedded copy text"
        assert row["error"] is None

    def test_process_record_success(self) -> None:
        mock_vision = MagicMock()
        mock_vision.chat_with_image.return_value = ChatResponse(
            content="Best gift ever", model="vision-test"
        )
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content="最好的礼物", model="llm-test"),
            ChatResponse(
                content="情感激励型文案；购买者主要为父母",
                model="llm-test",
            ),
        ]

        pipeline = CopyAnalysisPipeline(llm=mock_llm, vision_llm=mock_vision)
        with patch(
            "src.listing.copy_analysis.copy_pipeline.fetch_image",
            return_value=ImageFetchResult(data=b"fake-image", mime_type="image/jpeg"),
        ):
            row = pipeline._process_record(
                {"asin": "B001", "image_url": "http://img/1.jpg", "sales": 10}
            )

        assert row["english_copy"] == "Best gift ever"
        assert row["chinese_copy"] == "最好的礼物"
        assert "情感激励型" in row["analysis"]
        assert row["error"] is None

    def test_process_record_image_fetch_failure(self) -> None:
        pipeline = CopyAnalysisPipeline(llm=MagicMock(), vision_llm=MagicMock())
        with patch(
            "src.listing.copy_analysis.copy_pipeline.fetch_image",
            side_effect=RuntimeError("404"),
        ):
            row = pipeline._process_record(
                {"asin": "B001", "image_url": "http://img/bad.jpg", "sales": 5}
            )
        assert row["error"] is not None
        assert "处理失败" in row["analysis"]

    def test_process_record_dispimg_never_fetches_url(self) -> None:
        pipeline = CopyAnalysisPipeline(llm=MagicMock(), vision_llm=MagicMock())
        with patch("src.listing.copy_analysis.copy_pipeline.fetch_image") as mock_fetch:
            row = pipeline._process_record(
                {
                    "asin": "B001",
                    "image_url": '=DISPIMG("ID_ABC",1)',
                    "sales": 5,
                }
            )
        mock_fetch.assert_not_called()
        assert row["error"] is not None
        assert "无可用图片" in row["analysis"]

    def test_run_end_to_end_mocked(self, tmp_path: Path) -> None:
        xlsx = tmp_path / "input.xlsx"
        _write_sample_excel(
            xlsx,
            {
                "ASIN": ["B001"],
                "图片链接": ["http://img/1.jpg"],
                "子销量": [42],
            },
        )
        out = tmp_path / "out.xlsx"

        mock_vision = MagicMock()
        mock_vision.chat_with_image.return_value = ChatResponse(
            content="Love you", model="vision"
        )
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content="爱你", model="llm"),
            ChatResponse(content="情感型文案；购买者为父母", model="llm"),
        ]

        with patch(
            "src.listing.copy_analysis.copy_pipeline.fetch_image",
            return_value=ImageFetchResult(data=b"img", mime_type="image/png"),
        ):
            result = run_copy_analysis(
                file_path=str(xlsx),
                output_path=str(out),
                llm=mock_llm,
                vision_llm=mock_vision,
            )

        assert result.success is True
        assert result.total_records == 1
        assert result.processed_records == 1
        assert result.failed_records == 0
        assert Path(result.output_file).exists()


class TestCopyAnalysisTool:
    @pytest.mark.asyncio
    async def test_execute_returns_json(self, tmp_path: Path) -> None:
        xlsx = tmp_path / "input.xlsx"
        _write_sample_excel(
            xlsx,
            {
                "ASIN": ["B001"],
                "图片链接": ["http://img/1.jpg"],
                "子销量": [10],
            },
        )
        out = tmp_path / "result.xlsx"

        mock_vision = MagicMock()
        mock_vision.chat_with_image.return_value = ChatResponse(
            content="Gift text", model="vision"
        )
        mock_llm = MagicMock()
        mock_llm.chat.side_effect = [
            ChatResponse(content="礼物文案", model="llm"),
            ChatResponse(content="功能说明型文案", model="llm"),
        ]

        tool = CopyAnalysisTool()
        with (
            patch(
                "src.mcp_server.tools.copy_analysis.run_copy_analysis",
                return_value=run_copy_analysis(
                    file_path=str(xlsx),
                    output_path=str(out),
                    llm=mock_llm,
                    vision_llm=mock_vision,
                ),
            ),
        ):
            result = await tool.execute(file_path=str(xlsx), output_path=str(out))

        assert result.isError is False
        payload = json.loads(result.content[0].text)
        assert payload["success"] is True
        assert payload["total_records"] == 1
        assert "output_file" in payload

    @pytest.mark.asyncio
    async def test_execute_empty_file_path(self) -> None:
        tool = CopyAnalysisTool()
        with pytest.raises(ValueError, match="file_path"):
            await tool.execute(file_path="  ")


class TestMCPRegistration:
    def test_register_tool_adds_copy_analysis(self) -> None:
        handler = ProtocolHandler(server_name="test", server_version="1.0.0")
        register_tool(handler)
        schemas = handler.get_tool_schemas()
        names = [t.name for t in schemas]
        assert TOOL_NAME in names
