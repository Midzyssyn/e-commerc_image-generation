"""Unit tests for Copy Analysis Manager dashboard page."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.listing.copy_analysis.copy_pipeline import CopyAnalysisResult


class TestCopyAnalysisManager:
    def test_run_copy_analysis_returns_payload(self, tmp_path: Path) -> None:
        from src.observability.dashboard.pages import copy_analysis_manager as cam

        uploaded = MagicMock()
        uploaded.name = "market.xlsx"
        uploaded.getbuffer.return_value = b"fake-xlsx"

        mock_result = CopyAnalysisResult(
            success=True,
            output_file=str(tmp_path / "out.xlsx"),
            total_records=3,
            processed_records=2,
            failed_records=1,
            message="Analysis completed with 1 failed record(s).",
        )
        (tmp_path / "out.xlsx").write_bytes(b"result-bytes")

        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.listing.copy_analysis.copy_pipeline.run_copy_analysis",
            return_value=mock_result,
        ):
            payload = cam._run_copy_analysis(uploaded, None, progress_bar, status_text)

        assert payload is not None
        assert payload["total_records"] == 3
        assert payload["processed_records"] == 2
        assert payload["failed_records"] == 1
        assert payload["output_bytes"] == b"result-bytes"
        assert payload["download_name"] == "copy_analysis_market_result.xlsx"

    def test_run_copy_analysis_handles_failure(self) -> None:
        from src.observability.dashboard.pages import copy_analysis_manager as cam

        uploaded = MagicMock()
        uploaded.name = "bad.xlsx"
        uploaded.getbuffer.return_value = b"x"

        progress_bar = MagicMock()
        status_text = MagicMock()

        with patch(
            "src.listing.copy_analysis.copy_pipeline.run_copy_analysis",
            side_effect=ValueError("缺少必填列"),
        ):
            payload = cam._run_copy_analysis(uploaded, None, progress_bar, status_text)

        assert payload is None
        status_text.error.assert_called_once()
