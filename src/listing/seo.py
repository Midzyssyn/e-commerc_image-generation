"""Heuristic SEO scoring for listing drafts."""

from __future__ import annotations

import re
from typing import Any, Dict, List


def _parse_keywords(keywords: str) -> List[str]:
    if not keywords or not keywords.strip():
        return []
    return [k.strip().lower() for k in re.split(r"[,;，、\s]+", keywords) if k.strip()]


def score_seo(
    keywords: str,
    titles: List[str],
    bullets: List[str],
    description: str,
) -> Dict[str, Any]:
    """Return title_score, keyword_coverage, suggestions (each 0-10 scale for scores)."""
    kw_list = _parse_keywords(keywords)
    all_text = " ".join(titles + bullets + [description]).lower()
    first_title = (titles[0] if titles else "").strip()

    if kw_list:
        hits = sum(1 for k in kw_list if k in all_text)
        keyword_coverage = min(10, round(10 * hits / len(kw_list)))
    else:
        keyword_coverage = 5

    title_score = 5
    suggestions: List[str] = []

    if not first_title:
        title_score = 0
        suggestions.append("缺少标题候选，请生成至少 1 条标题。")
    else:
        length = len(first_title)
        if 80 <= length <= 180:
            title_score += 2
        elif length < 50:
            suggestions.append("首条标题偏短，可补充核心卖点与关键词。")
            title_score += 1
        elif length > 200:
            suggestions.append("首条标题超过 Amazon 200 字符限制风险。")
        else:
            title_score += 1

        if kw_list and any(k in first_title.lower() for k in kw_list):
            title_score += 2
        else:
            suggestions.append("建议在首条标题前部放入主关键词。")

        if re.search(r"\b[A-Z]{5,}\b", first_title):
            suggestions.append("标题可能存在过多大写，影响可读性。")
            title_score = max(0, title_score - 1)
        else:
            title_score += 1

    title_score = min(10, title_score)

    if keyword_coverage < 6 and kw_list:
        suggestions.append("五点或描述中补充未覆盖的关键词。")
    if len(bullets) < 5:
        suggestions.append("五点描述不足 5 条，影响信息完整度。")

    if not suggestions:
        suggestions.append("整体结构完整，可 A/B 测试不同标题候选。")

    return {
        "title_score": title_score,
        "keyword_coverage": keyword_coverage,
        "suggestions": suggestions,
    }
