"""Extract embedded images from Excel workbooks (openpyxl anchors + WPS DISPIMG)."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Dict, Optional
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

DISPIMG_PATTERN = re.compile(r'(?:_xlfn\.)?DISPIMG\s*\(\s*"([^"]+)"', re.IGNORECASE)

_WPS_NS = {
    "etc": "http://www.wps.cn/officeDocument/2017/etCustomData",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
_RELS_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}


@dataclass(frozen=True)
class EmbeddedImage:
    """Image bytes extracted from an Excel row."""

    data: bytes
    mime_type: str
    source: str  # "openpyxl" | "wps_dispimg"


def _guess_mime(data: bytes, filename: str = "") -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and len(data) >= 12 and data[8:12] == b"WEBP":
        return "image/webp"
    lower = filename.lower()
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".gif"):
        return "image/gif"
    if lower.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


def _image_anchor_row(image: object) -> Optional[int]:
    """Return 1-based Excel row for an openpyxl worksheet image anchor."""
    anchor = getattr(image, "anchor", None)
    if anchor is None:
        return None
    if hasattr(anchor, "_from"):
        return int(anchor._from.row) + 1
    if hasattr(anchor, "row"):
        return int(anchor.row) + 1
    return None


def _read_openpyxl_image_bytes(image: object) -> Optional[bytes]:
    if hasattr(image, "_data") and callable(image._data):
        return image._data()
    path = getattr(image, "path", None) or getattr(image, "ref", None)
    if path and Path(path).exists():
        return Path(path).read_bytes()
    fp = getattr(image, "fp", None)
    if fp is not None:
        if hasattr(fp, "seek"):
            fp.seek(0)
        if hasattr(fp, "read"):
            return fp.read()
    return None


def _extract_openpyxl_images(file_path: str, sheet_name: Optional[str]) -> Dict[int, EmbeddedImage]:
    """Map 1-based Excel row -> image via worksheet._images."""
    wb = load_workbook(file_path, data_only=False)
    ws = wb[sheet_name] if sheet_name and sheet_name in wb.sheetnames else wb.active
    row_map: Dict[int, EmbeddedImage] = {}

    for image in getattr(ws, "_images", []) or []:
        row = _image_anchor_row(image)
        if row is None:
            continue
        data = _read_openpyxl_image_bytes(image)
        if not data:
            continue
        filename = getattr(image, "path", "") or getattr(image, "ref", "") or ""
        row_map[row] = EmbeddedImage(
            data=data,
            mime_type=_guess_mime(data, str(filename)),
            source="openpyxl",
        )
    return row_map


def _wps_dispimg_id_to_media(file_path: str) -> Dict[str, str]:
    """Parse WPS cellimages.xml -> DISPIMG id to zip media path."""
    with zipfile.ZipFile(file_path) as zf:
        if "xl/cellimages.xml" not in zf.namelist():
            return {}
        rels_root = ET.fromstring(zf.read("xl/_rels/cellimages.xml.rels"))
        rid_to_target = {
            rel.get("Id"): rel.get("Target")
            for rel in rels_root.findall("r:Relationship", _RELS_NS)
        }
        ci_root = ET.fromstring(zf.read("xl/cellimages.xml"))
        id_to_zip_path: Dict[str, str] = {}
        for ci in ci_root.findall(".//etc:cellImage", _WPS_NS):
            pic = ci.find(".//xdr:pic", _WPS_NS)
            if pic is None:
                continue
            nvpr = pic.find(".//xdr:cNvPr", _WPS_NS)
            blip = pic.find(".//a:blip", _WPS_NS)
            if nvpr is None or blip is None:
                continue
            name = nvpr.get("name", "")
            embed = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed", "")
            target = rid_to_target.get(embed, "")
            if name and target and target != "NULL":
                id_to_zip_path[name] = "xl/" + target
        return id_to_zip_path


def _extract_wps_dispimg_images(
    file_path: str,
    sheet_name: Optional[str],
    image_col_index: Optional[int] = None,
) -> Dict[int, EmbeddedImage]:
    """Map 1-based Excel row -> image via DISPIMG formula + cellimages.xml."""
    id_to_media = _wps_dispimg_id_to_media(file_path)
    if not id_to_media:
        return {}

    wb = load_workbook(file_path, data_only=False)
    ws = wb[sheet_name] if sheet_name and sheet_name in wb.sheetnames else wb.active
    row_map: Dict[int, EmbeddedImage] = {}

    with zipfile.ZipFile(file_path) as zf:
        for row in ws.iter_rows(min_row=2):
            if image_col_index is not None:
                if image_col_index >= len(row):
                    continue
                cells = [row[image_col_index]]
            else:
                cells = row

            for cell in cells:
                val = str(cell.value or "")
                match = DISPIMG_PATTERN.search(val)
                if not match:
                    continue
                dispimg_id = match.group(1)
                media_path = id_to_media.get(dispimg_id)
                if not media_path:
                    continue
                data = zf.read(media_path)
                row_map[cell.row] = EmbeddedImage(
                    data=data,
                    mime_type=_guess_mime(data, media_path),
                    source="wps_dispimg",
                )
                break
    return row_map


def extract_embedded_images_by_row(
    file_path: str,
    sheet_name: Optional[str] = None,
    image_col_index: Optional[int] = None,
) -> Dict[int, EmbeddedImage]:
    """Extract embedded images keyed by 1-based Excel row number.

    Tries WPS DISPIMG cellimages.xml, then openpyxl worksheet._images.
    openpyxl results take precedence when both exist for the same row.
    """
    row_map = _extract_wps_dispimg_images(file_path, sheet_name, image_col_index)
    if not row_map and image_col_index is not None:
        row_map = _extract_wps_dispimg_images(file_path, sheet_name, None)
    openpyxl_map = _extract_openpyxl_images(file_path, sheet_name)
    row_map.update(openpyxl_map)
    return row_map


def is_dispimg_formula(value: object) -> bool:
    return bool(DISPIMG_PATTERN.search(str(value or "")))


def is_image_url(value: object) -> bool:
    text = str(value or "").strip().lower()
    return text.startswith(("http://", "https://"))
