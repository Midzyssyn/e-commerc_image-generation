"""Load and render template definitions from config/templates/."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from backend.app.domain.shared.settings import resolve_path
from backend.app.domain.image_generation.dto import TemplateDefinition, TemplateField
from backend.app.domain.image_generation.planning.plan_description_format import strip_pixel_dimensions
from backend.app.domain.image_generation.registry.mode_registry import defaults_yaml_for_mode

TEMPLATES_DIR = "config/templates"
DEFAULTS_FILE = "_defaults.yaml"
_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")
_LAYOUT_START_MARKERS = ("Layout Requirements:", "LAYOUT REQUIREMENTS:", "Layout requirements:")
_LAYOUT_END_MARKERS = (
    "NON-DEPENDENCY RULE (CRITICAL):",
    "NON-DEPENDENCY RULE:",
    "NON-DEPENDENCY RULE",
)


def _templates_root() -> Path:
    return resolve_path(TEMPLATES_DIR)


def _parse_field(raw: dict) -> TemplateField:
    return TemplateField(
        key=str(raw.get("key") or ""),
        label=str(raw.get("label") or raw.get("key") or ""),
        type=str(raw.get("type") or "text"),
        required=bool(raw.get("required", False)),
        options=[str(o) for o in (raw.get("options") or [])],
        on_image=bool(raw.get("on_image", True)),
    )


def _parse_template(data: dict) -> TemplateDefinition:
    fields = [_parse_field(f) for f in (data.get("fields") or []) if isinstance(f, dict)]
    return TemplateDefinition(
        template_id=str(data.get("template_id") or ""),
        display_name=str(data.get("display_name") or data.get("template_id") or ""),
        fields=fields,
        prompt_template=str(data.get("prompt_template") or ""),
        image_types=[str(t) for t in (data.get("image_types") or [])],
        layout_variant=str(data.get("layout_variant") or "").strip(),
    )


def _load_defaults(generation_mode: str | None = None) -> Dict[str, str]:
    defaults_file = defaults_yaml_for_mode(generation_mode)
    path = _templates_root() / defaults_file
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    raw = data.get("image_type_defaults") or {}
    return {str(k): str(v) for k, v in raw.items()}


def list_templates() -> List[TemplateDefinition]:
    root = _templates_root()
    templates: List[TemplateDefinition] = []
    skip_files = {DEFAULTS_FILE, "_aplus_defaults.yaml"}
    for path in sorted(root.glob("*.yaml")):
        if path.name in skip_files:
            continue
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        if isinstance(data, dict) and data.get("template_id"):
            templates.append(_parse_template(data))
    return templates


def list_templates_for_image_type(image_type: str) -> List[TemplateDefinition]:
    normalized = (image_type or "").strip().lower()
    compatible: List[TemplateDefinition] = []
    for template in list_templates():
        if not template.image_types or normalized in {t.lower() for t in template.image_types}:
            compatible.append(template)
    return compatible


def get_template(template_id: str) -> TemplateDefinition:
    normalized = (template_id or "").strip()
    for template in list_templates():
        if template.template_id == normalized:
            return template
    raise KeyError(f"Template not found: {template_id}")


def get_default_template_id(image_type: str, generation_mode: str | None = None) -> Optional[str]:
    defaults = _load_defaults(generation_mode)
    template_id = defaults.get((image_type or "").strip().lower(), "")
    return template_id or None


def resolve_for_image_type(
    image_type: str,
    override_id: Optional[str] = None,
    generation_mode: str | None = None,
) -> TemplateDefinition:
    if override_id:
        return get_template(override_id)
    template_id = get_default_template_id(image_type, generation_mode)
    if not template_id:
        label = image_type or "unknown"
        raise ValueError(f"槽位 {label} 未配置默认模板，请手动选择模板")
    return get_template(template_id)


def _format_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        lines = [str(item).strip() for item in value if str(item).strip()]
        return "\n".join(f"- {line}" for line in lines) if lines else ""
    return str(value).strip()


def render_prompt_template(
    template: TemplateDefinition,
    inputs: Dict[str, object],
) -> str:
    text = template.prompt_template

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return _format_value(inputs.get(key, ""))

    return _PLACEHOLDER_RE.sub(_replace, text).strip()


def _layout_section_bounds(text: str) -> tuple[int, int]:
    source = text or ""
    start = -1
    for marker in _LAYOUT_START_MARKERS:
        idx = source.find(marker)
        if idx >= 0:
            start = idx
            break
    if start < 0:
        return -1, -1

    end = len(source)
    for marker in _LAYOUT_END_MARKERS:
        idx = source.find(marker, start + 1)
        if idx >= 0:
            end = min(end, idx)
    return start, end


def strip_layout_section(text: str) -> str:
    """Remove Layout Requirements block; keep headline/copy sections."""
    source = text or ""
    start, end = _layout_section_bounds(source)
    if start < 0:
        return source.strip()
    return (source[:start] + source[end:]).strip()


def sanitize_layout_rules_text(text: str) -> str:
    """Remove WxH pixel phrases from layout rules shown in UI and PromptAgent."""
    return strip_pixel_dimensions(text)


def resolve_base_layout_rules(
    *,
    layout_reference_brief_zh: str = "",
    layout_reference_brief: str = "",
    template_prompt: str = "",
    layout_variant: str = "",
) -> str:
    """Default layout text: plan brief, else layout_variant zh, else template Layout Requirements."""
    brief = sanitize_layout_rules_text(
        (layout_reference_brief_zh or layout_reference_brief or "").strip()
    )
    if brief:
        return brief
    variant = (layout_variant or "").strip()
    if variant:
        from backend.app.domain.image_generation.layout.layout_composer import compose_layout_from_variant

        composed = compose_layout_from_variant(variant)
        variant_brief = sanitize_layout_rules_text(
            (
                composed.layout_reference_brief_zh or composed.layout_reference_brief or ""
            ).strip()
        )
        if variant_brief:
            return variant_brief
    return sanitize_layout_rules_text(extract_fixed_layout_preview(template_prompt))


def extract_fixed_layout_preview(prompt_template: str, max_chars: int = 2400) -> str:
    text = prompt_template or ""
    start, end = _layout_section_bounds(text)
    if start < 0:
        return ""

    preview = text[start:end].strip()
    if len(preview) > max_chars:
        return preview[: max_chars - 3].rstrip() + "..."
    return preview


def strip_empty_copy_headers(text: str) -> str:
    """Remove copy section headers (e.g. Headline:) that have no rendered content."""
    source = (text or "").strip()
    if not source:
        return ""

    def _is_separator(line: str) -> bool:
        stripped = line.strip()
        return bool(stripped) and set(stripped) <= {"-", "─", "—", "=", " "}

    lines = source.split("\n")
    result: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        is_header = stripped.endswith(":") and not any(
            stripped.startswith(marker.rstrip(":")) for marker in _LAYOUT_START_MARKERS
        )
        if is_header and stripped != "Layout Requirements:":
            j = i + 1
            content_lines: List[str] = []
            while j < len(lines):
                next_line = lines[j]
                next_stripped = next_line.strip()
                if any(next_stripped.startswith(marker) for marker in _LAYOUT_START_MARKERS):
                    break
                if next_stripped.endswith(":") and next_stripped:
                    break
                content_lines.append(next_line)
                j += 1
            meaningful = [
                item for item in content_lines if item.strip() and not _is_separator(item)
            ]
            if meaningful:
                result.append(line)
                result.extend(content_lines)
            i = j
            continue
        result.append(line)
        i += 1
    return "\n".join(result).strip()


def resolve_effective_layout_rules(
    rendered_prompt: str,
    layout_reference_brief: str,
) -> tuple[str, str]:
    """Return (layout_rules_for_display, template_copy_context) for PromptAgent."""
    brief = sanitize_layout_rules_text((layout_reference_brief or "").strip())
    rendered = (rendered_prompt or "").strip()
    if brief:
        return brief, strip_empty_copy_headers(strip_layout_section(rendered))

    layout_rules = sanitize_layout_rules_text(extract_fixed_layout_preview(rendered))
    if layout_rules:
        return layout_rules, strip_empty_copy_headers(rendered)
    return "", strip_empty_copy_headers(rendered)


def default_bindings_for_image_types(
    image_types: List[str],
    generation_mode: str | None = None,
) -> Dict[str, str]:
    defaults = _load_defaults(generation_mode)
    bindings: Dict[str, str] = {}
    for image_type in image_types:
        bindings[image_type] = defaults.get(image_type, "")
    return bindings
