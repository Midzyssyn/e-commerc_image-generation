"""Helpers for parsing JSON from LLM responses."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional


_LAYOUT_LONG_STRING_FIELDS = (
    "prompt_fragment",
    "prompt_fragment_zh",
    "prompt_fragment_lines",
    "prompt_fragment_zh_lines",
)


def _normalize_json_text(text: str) -> str:
    """Light cleanup before json.loads."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")


def _extract_json_candidate(text: str) -> str:
    """Extract the outermost JSON object from LLM output."""
    cleaned = (text or "").strip()
    if not cleaned:
        return cleaned

    if "```" in cleaned:
        fence_start = cleaned.find("```")
        if fence_start >= 0:
            after_fence = cleaned[fence_start + 3 :]
            if after_fence.startswith("json"):
                after_fence = after_fence[4:]
            cleaned = after_fence.lstrip("\n")

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        return cleaned[start : end + 1].strip()
    return cleaned


def _escape_controls_in_json_strings(text: str) -> str:
    """Escape raw newlines/tabs inside JSON string literals (common LLM bug)."""
    out: list[str] = []
    in_string = False
    escape = False
    for ch in text:
        if escape:
            out.append(ch)
            escape = False
            continue
        if ch == "\\" and in_string:
            out.append(ch)
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            out.append(ch)
            continue
        if in_string:
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                continue
            if ch == "\t":
                out.append("\\t")
                continue
        out.append(ch)
    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    """Remove trailing commas before } or ] (another common LLM JSON bug)."""
    return re.sub(r",(\s*[}\]])", r"\1", text)


def _replace_smart_quotes(text: str) -> str:
    return (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )


def repair_json_text(text: str) -> str:
    """Best-effort repair of common LLM JSON malformations."""
    repaired = _replace_smart_quotes(text)
    repaired = _escape_controls_in_json_strings(repaired)
    repaired = _strip_trailing_commas(repaired)
    return repaired


def _blank_json_field_value(text: str, field: str) -> str:
    """Replace a field's value with an empty placeholder to salvage parse."""
    match = re.search(rf'("{re.escape(field)}"\s*:\s*)', text)
    if not match:
        return text
    value_start = match.end()
    rest = text[value_start:].lstrip()
    lead = len(text[value_start:]) - len(rest)
    abs_start = value_start + lead
    if not rest:
        return text

    if rest[0] == '"':
        # End at first quote that looks like a JSON string terminator.
        for m in re.finditer(r'"(?=\s*[,}\]])', rest[1:]):
            end = abs_start + 1 + m.start() + 1
            return text[:abs_start] + '""' + text[end:]
        return text[:abs_start] + '""'

    if rest[0] in "{[":
        opener = rest[0]
        closer = "}" if opener == "{" else "]"
        depth = 0
        in_string = False
        escape = False
        for i, ch in enumerate(rest):
            if escape:
                escape = False
                continue
            if ch == "\\" and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    end = abs_start + i + 1
                    replacement = "[]" if opener == "[" else "{}"
                    return text[:abs_start] + replacement + text[end:]
        replacement = "[]" if opener == "[" else "{}"
        return text[:abs_start] + replacement

    token_match = re.match(r"[^,\}\]\s]+", rest)
    if token_match:
        end = abs_start + token_match.end()
        return text[:abs_start] + "null" + text[end:]
    return text


def blank_layout_prose_fields(text: str) -> str:
    """Blank fragile layout prose fields so rules can still be parsed."""
    cleaned = text
    for field in _LAYOUT_LONG_STRING_FIELDS:
        cleaned = _blank_json_field_value(cleaned, field)
    return cleaned


def _extract_string_field(raw: str, field: str) -> Optional[str]:
    """Fallback: extract a JSON string field that may contain unescaped newlines."""
    pattern = rf'"{re.escape(field)}"\s*:\s*"'
    match = re.search(pattern, raw)
    if not match:
        return None

    i = match.end()
    chars: list[str] = []
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            chars.append(ch)
            chars.append(raw[i + 1])
            i += 2
            continue
        if ch == '"':
            next_pos = i + 1
            while next_pos < len(raw) and raw[next_pos] in " \t\n\r":
                next_pos += 1
            if next_pos >= len(raw) or raw[next_pos] in ",}":
                break
        chars.append(ch)
        i += 1

    value = "".join(chars)
    try:
        return json.loads(f'"{value}"')
    except json.JSONDecodeError:
        return (
            value.replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace('\\"', '"')
            .replace("\\\\", "\\")
        )


def _extract_json_subobject(raw: str, field: str) -> Optional[Any]:
    """Extract a nested JSON value for ``field`` after light repair."""
    pattern = rf'"{re.escape(field)}"\s*:\s*'
    match = re.search(pattern, raw)
    if not match:
        return None
    snippet = raw[match.end() :].lstrip()
    if not snippet:
        return None
    # Bound to a balanced object/array or stop at top-level comma.
    if snippet[0] in "{[":
        opener = snippet[0]
        closer = "}" if opener == "{" else "]"
        depth = 0
        in_string = False
        escape = False
        for i, ch in enumerate(snippet):
            if escape:
                escape = False
                continue
            if ch == "\\" and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    candidate = repair_json_text(snippet[: i + 1])
                    try:
                        return json.loads(candidate, strict=False)
                    except json.JSONDecodeError:
                        return None
        return None
    if snippet[0] == '"':
        return _extract_string_field(raw, field)
    return None


def _try_load_dict(candidate: str) -> Optional[Dict[str, Any]]:
    try:
        parsed = json.loads(candidate, strict=False)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _fallback_extract_fields(raw: str) -> Optional[Dict[str, Any]]:
    """Regex fallback for common PromptAgent / planning / layout DSL fields."""
    title = _extract_string_field(raw, "title")
    subtitle = _extract_string_field(raw, "subtitle")
    prompt = _extract_string_field(raw, "prompt")

    if prompt or title or subtitle:
        return {
            "title": title or "",
            "subtitle": subtitle or "",
            "prompt": prompt or "",
        }

    category = _extract_string_field(raw, "category")
    if category:
        return {
            "product_analysis": {
                "category": category,
                "material": _extract_string_field(raw, "material") or "",
                "benefit": _extract_string_field(raw, "benefit") or "",
                "differentiators": _extract_string_field(raw, "differentiators") or "",
                "visual_identity_brief": _extract_string_field(raw, "visual_identity_brief") or "",
            }
        }

    return _layout_rules_only_fallback(raw)


def _layout_rules_only_fallback(raw: str) -> Optional[Dict[str, Any]]:
    """Recover nested rules even when prose fields are broken.

    Deliberately omits prompt_fragment* — broken prose must not override VLM brief.
    """
    rules = _extract_json_subobject(raw, "rules")
    if not isinstance(rules, dict) or not rules.get("regions"):
        return None
    result: Dict[str, Any] = {"rules": rules}
    for key in ("asset_id", "display_name", "layout_variant"):
        value = _extract_string_field(raw, key)
        if value is not None:
            result[key] = value
    for key in ("image_types", "tags"):
        value = _extract_json_subobject(raw, key)
        if isinstance(value, list):
            result[key] = value
    return result


def extract_json_object(text: str) -> Dict[str, Any]:
    """Parse a JSON object from raw LLM output, tolerating markdown fences and control chars."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("LLM 返回为空，无法解析 JSON")

    candidate = _normalize_json_text(_extract_json_candidate(raw))
    attempts = [candidate, repair_json_text(candidate)]

    last_exc: Optional[Exception] = None
    for attempt in attempts:
        try:
            parsed = json.loads(attempt, strict=False)
        except json.JSONDecodeError as exc:
            last_exc = exc
            continue
        if not isinstance(parsed, dict):
            raise ValueError("LLM 返回的 JSON 必须是对象")
        return parsed

    fallback = _fallback_extract_fields(raw)
    if fallback:
        return fallback
    raise ValueError(f"LLM 返回非合法 JSON: {last_exc}") from last_exc


def salvage_layout_dsl(text: str) -> Dict[str, Any]:
    """Parse Layout DSL JSON with hard salvage so broken prose cannot block regions.

    Strategy:
    1) Normal extract_json_object
    2) Blank fragile prose fields, repair, loads
    3) Rules-only regex/subobject recovery (no prose fields)
    """
    raw = (text or "").strip()
    if not raw:
        raise ValueError("LLM 返回为空，无法解析 JSON")

    try:
        return extract_json_object(raw)
    except ValueError:
        pass

    candidate = _normalize_json_text(_extract_json_candidate(raw))
    blanked = blank_layout_prose_fields(candidate)
    for attempt in (blanked, repair_json_text(blanked)):
        parsed = _try_load_dict(attempt)
        if parsed is None:
            continue
        if isinstance(parsed.get("rules"), dict) and parsed["rules"].get("regions"):
            # Prose was blanked; drop empty placeholders so caller falls back to brief.
            for key in _LAYOUT_LONG_STRING_FIELDS:
                value = parsed.get(key)
                if value in ("", [], {}, None):
                    parsed.pop(key, None)
            return parsed
        rules_only = _layout_rules_only_fallback(raw)
        if rules_only:
            merged = {k: v for k, v in parsed.items() if k not in _LAYOUT_LONG_STRING_FIELDS}
            merged["rules"] = rules_only["rules"]
            for meta in ("asset_id", "display_name", "layout_variant", "image_types", "tags"):
                if meta in rules_only:
                    merged[meta] = rules_only[meta]
            return merged

    rules_only = _layout_rules_only_fallback(raw)
    if rules_only:
        return rules_only

    raise ValueError("LLM 返回非合法 JSON，且无法抢救 rules.regions")
