"""Extract brand UI colors (text + components) from finished main/A+ images."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, TYPE_CHECKING

from PIL import Image

from backend.app.domain.shared.settings import Settings, load_settings
from backend.app.domain.shared.llm.base_vision_llm import BaseVisionLLM, ImageInput
from backend.app.domain.shared.llm.llm_factory import LLMFactory
from backend.app.domain.image_generation.dto import StyleReferenceEditState
from backend.app.domain.image_generation.generation.image_loader import resolve_style_images
from backend.app.domain.image_generation.utils.json_utils import extract_json_object
from backend.app.domain.image_generation.style.style_loader import normalize_hex_color

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

PALETTE_SIZE = 6
EXTRACTION_SOURCE_VISION = "vision"
EXTRACTION_SOURCE_LOCAL = "local_fallback"

DEFAULT_TYPOGRAPHY = "简洁无衬线编辑风"

VLM_PALETTE_PROMPT = """Analyze this finished Amazon product main image or A+ creative.
Extract colors used for on-image TEXT and UI COMPONENTS (panels, badges, callout blocks,
icons backgrounds, dividers, buttons), AND describe the on-image typography style.
IGNORE the product itself (material, print, packaging colors) for color extraction.
IGNORE product-body printed logos/type for typography; only describe marketing/UI on-image text.

Return ONLY valid JSON (no markdown):
{
  "background": "#RRGGBB",
  "text_colors": ["#RRGGBB", ...],
  "component_colors": ["#RRGGBB", ...],
  "typography": "用简体中文描述图上标题与正文的字体气质（8–40字）"
}

Rules:
- background: the dominant page/canvas background (one hex).
- text_colors: distinct colors used for titles, body copy, captions, labels (1-4).
- component_colors: distinct colors for panels, badges, swatches, icon chips, bars (1-4).
- typography: MUST be Simplified Chinese (8–40 characters). Describe visible on-image type mood —
  衬线/无衬线、字重、字距、圆润/锋利、全大写/标题大小写、标题与正文对比等。
  Example: "粗体紧缩无衬线标题、字距偏紧；正文更轻的几何无衬线".
  Do NOT name commercial fonts (Helvetica, Arial, Futura, etc.).
  If no on-image text is visible, use "简洁无衬线编辑风".
- Use uppercase #RRGGBB only for colors.
- Do not invent colors that are not visibly used for text/UI.
"""


@dataclass
class BrandUiPaletteExtraction:
    background: str = "#FFFFFF"
    text_colors: List[str] = field(default_factory=list)
    component_colors: List[str] = field(default_factory=list)
    palette: List[str] = field(default_factory=list)
    typography: str = DEFAULT_TYPOGRAPHY
    extraction_source: str = EXTRACTION_SOURCE_LOCAL
    source_image_path: str = ""
    color_palette_description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "background": self.background,
            "text_colors": list(self.text_colors),
            "component_colors": list(self.component_colors),
            "palette": list(self.palette),
            "typography": self.typography,
            "extraction_source": self.extraction_source,
            "source_image_path": self.source_image_path,
            "color_palette_description": self.color_palette_description,
        }

    def to_edit_state(self, *, title: str = "上传品牌 UI 色板") -> StyleReferenceEditState:
        return StyleReferenceEditState(
            title=title,
            palette=list(self.palette),
            typography=(self.typography or DEFAULT_TYPOGRAPHY).strip() or DEFAULT_TYPOGRAPHY,
            background=self.background,
            text_colors=list(self.text_colors),
            component_colors=list(self.component_colors),
            extraction_source=self.extraction_source,
            source_image_path=self.source_image_path,
        )


def _dedupe_hex(values: Sequence[str], *, fallback: str = "#111827") -> List[str]:
    seen: set[str] = set()
    result: List[str] = []
    for raw in values:
        hex_value = normalize_hex_color(str(raw), "")
        if not hex_value or not hex_value.startswith("#"):
            continue
        if hex_value in seen:
            continue
        seen.add(hex_value)
        result.append(hex_value)
    if not result:
        result.append(normalize_hex_color(fallback, "#111827"))
    return result


def build_palette_from_roles(
    *,
    background: str,
    text_colors: Sequence[str],
    component_colors: Sequence[str],
) -> List[str]:
    """Merge role colors into a fixed 6-slot palette; pad by cycling extracted colors only."""
    bg = normalize_hex_color(background, "#FFFFFF")
    texts = _dedupe_hex(text_colors, fallback="#111827")
    comps = _dedupe_hex(component_colors, fallback=texts[0] if texts else "#2563EB")
    ordered = _dedupe_hex([bg, *texts, *comps], fallback=bg)
    if not ordered:
        ordered = [bg]
    palette: List[str] = []
    for index in range(PALETTE_SIZE):
        palette.append(ordered[index % len(ordered)])
    return palette


def brand_ui_color_palette_description(extraction: BrandUiPaletteExtraction) -> str:
    parts = [f"C1 background {extraction.background} (page background)"]
    slot = 2
    for color in extraction.text_colors:
        if slot > PALETTE_SIZE:
            break
        parts.append(f"C{slot} text {color} (on-image text ONLY)")
        slot += 1
    for color in extraction.component_colors:
        if slot > PALETTE_SIZE:
            break
        parts.append(f"C{slot} component {color} (UI panels/badges/callouts ONLY)")
        slot += 1
    while slot <= PALETTE_SIZE:
        color = extraction.palette[slot - 1] if slot - 1 < len(extraction.palette) else extraction.background
        parts.append(f"C{slot} brand_ui {color} (reuse from extracted text/component colors)")
        slot += 1
    lock = (
        "LOCK: all on-image text and UI components must use ONLY these hex colors; "
        "do not invent new brand colors; product body colors stay from product references."
    )
    return "; ".join(parts) + ". " + lock


def normalize_typography(value: Any, *, fallback: str = DEFAULT_TYPOGRAPHY) -> str:
    """Sanitize VLM typography; drop commercial font names; keep style descriptors."""
    text = " ".join(str(value or "").strip().split())
    if not text:
        return fallback
    # Strip common commercial font name drops without inventing a new style.
    banned = (
        "helvetica",
        "arial",
        "futura",
        "roboto",
        "inter",
        "montserrat",
        "gilroy",
        "proxima",
        "times new roman",
        "comic sans",
    )
    lowered = text.lower()
    if any(name in lowered for name in banned):
        # Keep weight/serif cues if present; otherwise fall back.
        cleaned = text
        for name in banned:
            cleaned = re.sub(re.escape(name), "", cleaned, flags=re.IGNORECASE)
        cleaned = " ".join(cleaned.split()).strip(" ,;/-")
        return cleaned or fallback
    return text


def parse_palette_extraction_json(
    raw: Dict[str, Any],
) -> tuple[str, List[str], List[str], str]:
    background = normalize_hex_color(str(raw.get("background") or ""), "#FFFFFF")
    text_raw = raw.get("text_colors") if isinstance(raw.get("text_colors"), list) else []
    comp_raw = raw.get("component_colors") if isinstance(raw.get("component_colors"), list) else []
    text_colors = _dedupe_hex([str(c) for c in text_raw], fallback="#111827")
    component_colors = _dedupe_hex([str(c) for c in comp_raw], fallback="#2563EB")
    typography = normalize_typography(raw.get("typography"))
    return background, text_colors, component_colors, typography


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(value: int) -> float:
        s = value / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = channel(rgb[0]), channel(rgb[1]), channel(rgb[2])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la = _relative_luminance(a)
    lb = _relative_luminance(b)
    lighter = max(la, lb)
    darker = min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def extract_palette_local(image_path: str) -> BrandUiPaletteExtraction:
    """Fallback: dominant-color clustering when Vision is unavailable."""
    path = Path(image_path)
    image = Image.open(path).convert("RGB")
    image = image.resize((96, 96), Image.Resampling.BILINEAR)
    quantized = image.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    palette_data = quantized.getpalette() or []
    counts = quantized.getcolors() or []
    colors: List[tuple[int, tuple[int, int, int]]] = []
    for count, index in counts:
        if not isinstance(index, int):
            continue
        base = index * 3
        if base + 2 >= len(palette_data):
            continue
        rgb = (palette_data[base], palette_data[base + 1], palette_data[base + 2])
        colors.append((count, rgb))
    colors.sort(key=lambda item: item[0], reverse=True)
    if not colors:
        colors = [(1, (255, 255, 255)), (1, (17, 24, 39))]

    bg_rgb = colors[0][1]
    background = _rgb_to_hex(bg_rgb)
    remaining = [rgb for _, rgb in colors[1:]] or [(17, 24, 39)]
    remaining_sorted = sorted(
        remaining,
        key=lambda rgb: _contrast_ratio(bg_rgb, rgb),
        reverse=True,
    )
    text_hex = [_rgb_to_hex(remaining_sorted[0])]
    component_hex = [_rgb_to_hex(rgb) for rgb in remaining_sorted[1:4]] or [text_hex[0]]
    palette = build_palette_from_roles(
        background=background,
        text_colors=text_hex,
        component_colors=component_hex,
    )
    extraction = BrandUiPaletteExtraction(
        background=background,
        text_colors=text_hex,
        component_colors=component_hex,
        palette=palette,
        typography=DEFAULT_TYPOGRAPHY,
        extraction_source=EXTRACTION_SOURCE_LOCAL,
        source_image_path=str(path),
    )
    extraction.color_palette_description = brand_ui_color_palette_description(extraction)
    return extraction


def _extract_with_vision(
    vision_llm: BaseVisionLLM,
    image_path: str,
) -> BrandUiPaletteExtraction:
    resolved = resolve_style_images([image_path])[0]
    response = vision_llm.chat_with_image(
        text=VLM_PALETTE_PROMPT,
        image=ImageInput(data=resolved.data, mime_type=resolved.mime_type),
    )
    parsed = extract_json_object(response.content or "")
    background, text_colors, component_colors, typography = parse_palette_extraction_json(parsed)
    palette = build_palette_from_roles(
        background=background,
        text_colors=text_colors,
        component_colors=component_colors,
    )
    extraction = BrandUiPaletteExtraction(
        background=background,
        text_colors=text_colors,
        component_colors=component_colors,
        palette=palette,
        typography=typography,
        extraction_source=EXTRACTION_SOURCE_VISION,
        source_image_path=str(image_path),
    )
    extraction.color_palette_description = brand_ui_color_palette_description(extraction)
    return extraction


def extract_brand_ui_palette(
    image_path: str,
    *,
    settings: Optional[Settings] = None,
    vision_llm: Optional[BaseVisionLLM] = None,
) -> BrandUiPaletteExtraction:
    """Prefer Vision extraction; fall back to local clustering on failure."""
    path = str(image_path or "").strip()
    if not path or not Path(path).exists():
        raise FileNotFoundError(f"品牌配色参考图不存在: {image_path}")

    cfg = settings or load_settings()
    llm = vision_llm
    if llm is None and cfg.vision_llm and cfg.vision_llm.enabled:
        try:
            llm = LLMFactory.create_vision_llm(cfg)
        except Exception as exc:
            logger.warning("Vision LLM unavailable for palette extract: %s", exc)
            llm = None

    if llm is not None:
        try:
            return _extract_with_vision(llm, path)
        except Exception as exc:
            logger.warning("Vision palette extract failed, using local fallback: %s", exc)

    return extract_palette_local(path)
