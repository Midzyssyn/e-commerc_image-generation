"""Excel read/write for copy analysis pipeline."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.listing.copy_analysis.embedded_images import (
    extract_embedded_images_by_row,
    is_dispimg_formula,
    is_image_url,
)

ASIN_ALIASES = {"asin", "ASIN", "子ASIN", "子asin"}
IMAGE_ALIASES = {"图片链接", "图片url", "图片URL", "image_url", "image", "图片", "Image URL", "Image"}
SALES_ALIASES = {"子销量", "子体销量", "sales", "Sales", "销量", "月销量"}

OUTPUT_COLUMNS = [
    "Rank",
    "ASIN",
    "English Copy",
    "Chinese Copy",
    "Sales",
    "AI Analysis",
]

# Amazon-inspired report palette
_COLOR_HEADER_BG = "232F3E"
_COLOR_HEADER_FG = "FFFFFF"
_COLOR_TITLE_ACCENT = "FF9900"
_COLOR_META_FG = "565959"
_COLOR_ROW_ALT = "F7F8F8"
_COLOR_BORDER = "D5D9D9"
_COLOR_TOP1 = "FFF3E0"
_COLOR_TOP2 = "F5F5F5"
_COLOR_TOP3 = "FBF5EE"
_COLOR_ERROR_BG = "FDECEA"
_COLOR_ERROR_FG = "B12704"

_REPORT_TITLE = "Amazon Listing Copy Analysis Report"
_SHEET_NAME = "Copy Analysis"
_HEADER_ROW = 4
_DATA_START_ROW = 5

_COLUMN_WIDTHS = {
    "A": 8,
    "B": 14,
    "C": 42,
    "D": 42,
    "E": 12,
    "F": 52,
}


def _normalize_header(name: str) -> str:
    return str(name).strip()


def _find_column(columns: List[str], aliases: set[str]) -> Optional[str]:
    normalized = {_normalize_header(c): c for c in columns}
    for alias in aliases:
        key = _normalize_header(alias)
        if key in normalized:
            return normalized[key]
    for col in columns:
        if _normalize_header(col).lower() in {a.lower() for a in aliases}:
            return col
    return None


def _detect_dispimg_column(df: pd.DataFrame) -> Optional[str]:
    for col in df.columns:
        sample = df[col].dropna().head(20)
        if any(is_dispimg_formula(v) for v in sample):
            return str(col)
    return None


def _coerce_sales(value: Any) -> float:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def read_excel(file_path: str, sheet_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """Read Excel and return normalized records with optional embedded image bytes."""
    path = Path(file_path)
    if not path.exists():
        raise ValueError(f"文件不存在: {file_path}")

    if sheet_name:
        df = pd.read_excel(path, sheet_name=sheet_name, engine="openpyxl")
    else:
        df = pd.read_excel(path, sheet_name=0, engine="openpyxl")

    if df.empty:
        raise ValueError("Excel 文件为空，无数据行")

    columns = list(df.columns)
    asin_col = _find_column(columns, ASIN_ALIASES)
    image_col = _find_column(columns, IMAGE_ALIASES) or _detect_dispimg_column(df)
    sales_col = _find_column(columns, SALES_ALIASES)

    image_col_index = columns.index(image_col) if image_col else None
    embedded_by_row = extract_embedded_images_by_row(
        file_path,
        sheet_name=sheet_name,
        image_col_index=image_col_index,
    )

    missing = []
    if not asin_col:
        missing.append("ASIN")
    if not sales_col:
        missing.append("子销量/sales")
    if not image_col and not embedded_by_row:
        missing.append("图片/嵌入图片")
    if missing:
        raise ValueError(f"缺少必填列: {', '.join(missing)}；当前列: {columns}")

    records: List[Dict[str, Any]] = []
    for data_idx, (_, row) in enumerate(df.iterrows()):
        asin = str(row[asin_col]).strip() if asin_col and pd.notna(row[asin_col]) else ""
        image_value = ""
        if image_col and pd.notna(row[image_col]):
            image_value = str(row[image_col]).strip()
        if is_dispimg_formula(image_value):
            image_value = ""
        sales = _coerce_sales(row[sales_col]) if sales_col else 0.0

        excel_row = data_idx + 2  # first data row -> Excel row 2 (row 1 is header)
        embedded = embedded_by_row.get(excel_row)
        image_url = image_value if is_image_url(image_value) else ""

        if not asin and not image_value and not embedded:
            continue

        record: Dict[str, Any] = {
            "asin": asin,
            "image_url": image_url,
            "sales": sales,
            "excel_row": excel_row,
        }
        if embedded:
            record["image_bytes"] = embedded.data
            record["image_mime_type"] = embedded.mime_type
            record["image_source"] = embedded.source

        records.append(record)

    if not records:
        raise ValueError("Excel 中无有效数据行")

    return records


def _thin_border() -> Border:
    side = Side(style="thin", color=_COLOR_BORDER)
    return Border(left=side, right=side, top=side, bottom=side)


def _apply_report_styling(ws, total_records: int, data_rows: int) -> None:
    """Apply Amazon-style professional formatting to the report worksheet."""
    last_col = get_column_letter(len(OUTPUT_COLUMNS))
    wrap = Alignment(wrap_text=True, vertical="top")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Title block
    ws.merge_cells(f"A1:{last_col}1")
    title_cell = ws["A1"]
    title_cell.value = _REPORT_TITLE
    title_cell.font = Font(name="Calibri", size=18, bold=True, color=_COLOR_HEADER_BG)
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 34

    ws.merge_cells(f"A2:{last_col}2")
    meta_cell = ws["A2"]
    meta_cell.value = (
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
        f"Total ASINs: {total_records}  |  "
        f"Sorted by Sales (desc)"
    )
    meta_cell.font = Font(name="Calibri", size=10, color=_COLOR_META_FG, italic=True)
    meta_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[2].height = 20

    # Accent line under title
    for col_idx in range(1, len(OUTPUT_COLUMNS) + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.fill = PatternFill("solid", fgColor=_COLOR_TITLE_ACCENT)
    ws.row_dimensions[3].height = 4

    # Header row
    header_fill = PatternFill("solid", fgColor=_COLOR_HEADER_BG)
    header_font = Font(name="Calibri", size=11, bold=True, color=_COLOR_HEADER_FG)
    for col_idx, header in enumerate(OUTPUT_COLUMNS, start=1):
        cell = ws.cell(row=_HEADER_ROW, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center
        cell.border = _thin_border()
    ws.row_dimensions[_HEADER_ROW].height = 28

    # Data rows
    rank_fills = [_COLOR_TOP1, _COLOR_TOP2, _COLOR_TOP3]
    for row_offset in range(data_rows):
        row_num = _DATA_START_ROW + row_offset
        rank = row_offset + 1
        row_fill = PatternFill("solid", fgColor=_COLOR_ROW_ALT) if row_offset % 2 else None

        for col_idx in range(1, len(OUTPUT_COLUMNS) + 1):
            cell = ws.cell(row=row_num, column=col_idx)
            cell.border = _thin_border()
            cell.alignment = wrap if col_idx >= 3 else center

            if col_idx == 1 and rank <= 3:
                cell.fill = PatternFill("solid", fgColor=rank_fills[rank - 1])
                cell.font = Font(name="Calibri", size=11, bold=True, color=_COLOR_HEADER_BG)
            elif row_fill and col_idx != 1:
                cell.fill = row_fill

            if col_idx == 5:
                cell.number_format = "#,##0"

            analysis_text = str(ws.cell(row=row_num, column=6).value or "")
            if col_idx == 6 and analysis_text.startswith("处理失败"):
                cell.fill = PatternFill("solid", fgColor=_COLOR_ERROR_BG)
                cell.font = Font(name="Calibri", size=10, color=_COLOR_ERROR_FG)

        ws.row_dimensions[row_num].height = 72

    # Column widths & freeze
    for col_letter, width in _COLUMN_WIDTHS.items():
        ws.column_dimensions[col_letter].width = width
    ws.freeze_panes = f"A{_DATA_START_ROW}"


def export_result_excel(rows: List[Dict[str, Any]], output_path: str) -> str:
    """Sort by sales descending and write styled report Excel."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    sorted_rows = sorted(rows, key=lambda r: r.get("sales", 0), reverse=True)

    wb = Workbook()
    ws = wb.active
    ws.title = _SHEET_NAME

    for rank, row in enumerate(sorted_rows, start=1):
        excel_row = _DATA_START_ROW + rank - 1
        ws.cell(row=excel_row, column=1, value=rank)
        ws.cell(row=excel_row, column=2, value=row.get("asin", ""))
        ws.cell(row=excel_row, column=3, value=row.get("english_copy", ""))
        ws.cell(row=excel_row, column=4, value=row.get("chinese_copy", ""))
        ws.cell(row=excel_row, column=5, value=row.get("sales", 0))
        ws.cell(row=excel_row, column=6, value=row.get("analysis", ""))

    _apply_report_styling(ws, total_records=len(sorted_rows), data_rows=len(sorted_rows))
    wb.save(path)
    return str(path.resolve())
