"""One-time script: run copy_analysis on real Excel data with embedded DISPIMG images."""
import sys
import re
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))

# ── 1. Parse Excel with DISPIMG images ─────────────────────────────────
EXCEL_PATH = "D:/Code/listing-RAG/copywriter数据/菜板数据源.xlsx"
z = zipfile.ZipFile(EXCEL_PATH)

# Parse relationships: rId -> media file
rels_xml = z.read("xl/_rels/cellimages.xml.rels")
rels_ns = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
rels_root = ET.fromstring(rels_xml)
rid_to_target = {}
for rel in rels_root.findall("r:Relationship", rels_ns):
    rid_to_target[rel.get("Id")] = rel.get("Target")

# Parse cellimages.xml: DISPIMG ID -> rId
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

print(f"DISPIMG map entries: {len(dispimg_to_media)}")

# Read the sheet via pandas
df = pd.read_excel(EXCEL_PATH, engine="openpyxl", header=0)
print(f"\nShape: {df.shape}")
print(f"Columns: {list(df.columns)}\n")

# ── 2. Map columns manually ────────────────────────────────────────────
# Col 0: Image (DISPIMG), Col 1: Variant ASIN, Col 2: Parent ASIN
# Col 6: Product title (English copy), Col 9: Monthly sales

records = []
for row_idx in range(len(df)):
    cell_val = str(df.iloc[row_idx, 0])
    m = re.search(r'"([A-F0-9]+)"', cell_val)
    img_id = m.group(1) if m else ""

    asin = str(df.iloc[row_idx, 1]).strip()
    english_copy = str(df.iloc[row_idx, 6]).strip() if pd.notna(df.iloc[row_idx, 6]) else ""
    sales = float(df.iloc[row_idx, 9]) if pd.notna(df.iloc[row_idx, 9]) else 0.0

    # Extract image bytes from media/
    image_bytes = None
    mime_type = "image/jpeg"
    if img_id and img_id in dispimg_to_media:
        media_path = dispimg_to_media[img_id]
        image_bytes = z.read(media_path)
        print(f"  [{row_idx+1}] ASIN={asin} img_bytes={len(image_bytes)} sales={sales}")

    records.append({
        "asin": asin,
        "image_url": f"EMBEDDED:{img_id}",
        "sales": sales,
        "image_bytes": image_bytes,
        "mime_type": mime_type,
        "english_copy": english_copy,
    })

print(f"\nTotal valid records: {len(records)}")

# ── 3. Run full pipeline on first record as a test (mock VLM/LLM) ────
# The English copy is already in col 6, so we can demonstrate the full flow
print("\n=== Simulated pipeline (first 3 records) ===")
for r in records[:3]:
    print(f"\nASIN: {r['asin']}")
    print(f"  Sales: {r['sales']}")
    print(f"  English: {r['english_copy'][:120]}...")
    print(f"  Image bytes: {len(r['image_bytes']) if r['image_bytes'] else 0}")

# ── 4. Export result Excel ──────────────────────────────────────────────
from src.listing.copy_analysis.excel_io import export_result_excel

output_rows = []
for r in records:
    output_rows.append({
        "asin": r["asin"],
        "english_copy": r["english_copy"],
        "chinese_copy": "",       # placeholder — would come from LLM
        "sales": r["sales"],
        "analysis": "",           # placeholder — would come from LLM
    })

out_path = str(Path(tempfile.gettempdir()) / "copy_analysis_real_test.xlsx")
export_result_excel(output_rows, out_path)
print(f"\nResult Excel exported to: {out_path}")

# Verify
result_df = pd.read_excel(out_path, engine="openpyxl")
print(f"Result shape: {result_df.shape}")
print(f"Result columns: {list(result_df.columns)}")
print(f"\nFirst 5 rows:")
for i in range(min(5, len(result_df))):
    print(f"  {result_df.iloc[i]['ASIN']} | Sales={result_df.iloc[i]['Sales']} | Copy={str(result_df.iloc[i]['English Copy'])[:60]}...")
