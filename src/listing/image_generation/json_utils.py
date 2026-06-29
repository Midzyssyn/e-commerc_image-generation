"""Helpers for parsing JSON from LLM responses."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional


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


def _fallback_extract_fields(raw: str) -> Optional[Dict[str, Any]]:
    """Regex fallback for common PromptAgent / planning fields."""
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
    return None


def extract_json_object(text: str) -> Dict[str, Any]:
    """Parse a JSON object from raw LLM output, tolerating markdown fences and control chars."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("LLM 返回为空，无法解析 JSON")

    candidate = _normalize_json_text(_extract_json_candidate(raw))

    try:
        parsed = json.loads(candidate, strict=False)
    except json.JSONDecodeError as first_exc:
        fallback = _fallback_extract_fields(raw)
        if fallback:
            return fallback
        raise ValueError(f"LLM 返回非合法 JSON: {first_exc}") from first_exc

    if not isinstance(parsed, dict):
        raise ValueError("LLM 返回的 JSON 必须是对象")
    return parsed
