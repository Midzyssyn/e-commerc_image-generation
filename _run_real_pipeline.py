"""Full copy_analysis pipeline on real Excel data using real VLM/LLM."""
import sys
import re
import zipfile
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.core.settings import load_settings
from src.libs.llm.base_llm import Message
from src.libs.llm.base_vision_llm import ImageInput
from src.libs.llm.llm_factory import LLMFactory
from src.listing.copy_analysis.excel_io import export_result_excel, read_excel, OUTPUT_COLUMNS
from src.listing.copy_analysis.image_client import ImageFetchResult, fetch_image
from src.listing.copy_analysis.copy_pipeline import _load_prompt
from src.core.settings import resolve_path

import logging
logging.basicConfig(level=logging.INFO)

# ── Load settings & initialize LLMs ────────────────────────────────────
settings = load_settings()
print(f"LLM provider: {settings.llm.provider} model={settings.llm.model}")
print(f"Vision LLM enabled: {settings.vision_llm.enabled if settings.vision_llm else 'N/A'}")

llm = LLMFactory.create(settings)
vision_llm = LLMFactory.create_vision_llm(settings) if (settings.vision_llm and settings.vision_llm.enabled) else None

extraction_prompt = _load_prompt("extraction")
translation_prompt = _load_prompt("translation")
analysis_prompt = _load_prompt("analysis")

# ── 1. Read Excel with DISPIMG support ──────────────────────────────────
EXCEL_PATH = "D:/Code/listing-RAG/copywriter数据/菜板数据源.xlsx"
z = zipfile.ZipFile(EXCEL_PATH)

# Parse cellimages relationships
rels_xml = z.read("xl/_rels/cellimages.xml.rels")
rels_ns = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
rels_root = ET.fromstring(rels_xml)
rid_to_target = {rel.get("Id"): rel.get("Target") for rel in rels_root.findall("r:Relationship", rels_ns)}

# Parse cellimages.xml
cellimages_xml = z.read("xl/cellimages.xml")
ns = {
    "etc": "http://www.wps.cn/officeDocument/2017/etCustomData",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
ci_root = ET.fromstring(cellimages_xml)
dispimg_to_media = {}
for ci in ci_root.findall(".//etc:cellImage", ns):
    pic = ci.find(".//xdr:pic", ns)
    if pic is None:
        continue
    nvpr = pic.find(".//xdr:cNvPr", ns)
    blip = pic.find(".//a:blip", ns)
    if nvpr is None or blip is None:
        continue
    name = nvpr.get("name", "")
    embed = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed", "")
    target = rid_to_target.get(embed, "")
    if target and target != "NULL":
        dispimg_to_media[name] = "xl/" + target

# Read via pandas
df = pd.read_excel(EXCEL_PATH, engine="openpyxl", header=0)

# Col 6 = Title (English copy), Col 1 = Variant ASIN, Col 9 = Monthly sales, Col 0 = DISPIMG image
# Col 4 = Detail description (may contain more English copy)
output_rows = []
total = len(df)

for row_idx in range(total):
    cell_val = str(df.iloc[row_idx, 0])
    m = re.search(r'"([A-F0-9]+)"', cell_val)
    img_id = m.group(1) if m else ""

    asin = str(df.iloc[row_idx, 1]).strip() or str(df.iloc[row_idx, 2]).strip()
    title = str(df.iloc[row_idx, 6]).strip() if pd.notna(df.iloc[row_idx, 6]) else ""
    detail = str(df.iloc[row_idx, 4]).strip() if pd.notna(df.iloc[row_idx, 4]) else ""
    sales = float(df.iloc[row_idx, 9]) if pd.notna(df.iloc[row_idx, 9]) else 0.0

    # Combine title + detail as the full English copy
    full_english = title
    if detail:
        full_english += "\n" + detail

    print(f"\n[{row_idx+1}/{total}] ASIN={asin} sales={sales}")
    print(f"  Title: {title[:100]}...")

    image_bytes = None
    english_copy = ""
    chinese_copy = ""
    analysis = ""
    error_msg = ""

    # Step: Extract image
    if img_id and img_id in dispimg_to_media:
        media_path = dispimg_to_media[img_id]
        image_bytes = z.read(media_path)
        print(f"  Image: {len(image_bytes)} bytes loaded from xlsx")

    if image_bytes:
        # Step: VLM extract English copy from image
        try:
            print("  VLM extracting English copy from image...")
            vision_response = vision_llm.chat_with_image(
                text=extraction_prompt,
                image=ImageInput(data=image_bytes, mime_type="image/jpeg"),
            )
            extracted = (vision_response.content or "").strip()
            print(f"  VLM extracted: {extracted[:120]}...")
            # Use the longer/more relevant one
            if len(extracted) > len(full_english):
                english_copy = extracted
            else:
                english_copy = full_english
        except Exception as e:
            print(f"  VLM failed: {e}, falling back to title text")
            english_copy = full_english
        finally:
            del image_bytes
    else:
        english_copy = full_english

    # Step: Translate
    if english_copy:
        try:
            print("  Translating to Chinese...")
            trans_user = translation_prompt + "\n\n" + english_copy
            trans_resp = llm.chat([
                Message(role="system", content="你是专业电商文案翻译专家。"),
                Message(role="user", content=trans_user),
            ], temperature=0.3)
            chinese_copy = (trans_resp.content or "").strip()
            print(f"  Chinese: {chinese_copy[:120]}...")
        except Exception as e:
            print(f"  Translation failed: {e}")
            chinese_copy = ""

    # Step: Analyze
    if chinese_copy:
        try:
            print("  Analyzing copy...")
            analysis_user = analysis_prompt + "\n\n" + chinese_copy
            analysis_resp = llm.chat([
                Message(role="system", content="你是电商文案分析专家。"),
                Message(role="user", content=analysis_user),
            ], temperature=0.4)
            analysis = (analysis_resp.content or "").strip()
            print(f"  Analysis: {analysis[:120]}...")
        except Exception as e:
            print(f"  Analysis failed: {e}")
            analysis = ""

    output_rows.append({
        "asin": asin,
        "english_copy": english_copy,
        "chinese_copy": chinese_copy,
        "sales": sales,
        "analysis": analysis,
    })

# ── Export ──────────────────────────────────────────────────────────────
out_path = str(Path(tempfile.gettempdir()) / "copy_analysis_full_result.xlsx")
export_result_excel(output_rows, out_path)
print(f"\n{'='*60}")
print(f"Result exported to: {out_path}")

# Verify
result_df = pd.read_excel(out_path, engine="openpyxl")
print(f"\nResult: {len(result_df)} rows, columns: {list(result_df.columns)}")
print("\nPreview:")
for i in range(len(result_df)):
    row = result_df.iloc[i]
    print(f"  {row['ASIN']} | Sales={row['Sales']}")
    print(f"    EN: {str(row['English Copy'])[:80]}...")
    print(f"    CN: {str(row['Chinese Copy'])[:80]}...")
    print(f"    AI: {str(row['AI Analysis'])[:120]}...")
    print()
