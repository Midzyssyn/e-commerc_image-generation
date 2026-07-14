"""RAG grounding: constraint extraction and post-generation audit for listing copy."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, TYPE_CHECKING

from src.libs.llm.base_llm import Message
from src.listing.compliance import Finding

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

EMPTY_CONSTRAINTS: Dict[str, List[str]] = {
    "must_follow_rules": [],
    "style_hints": [],
    "allowed_facts": [],
    "forbidden_claims": [],
    "adopted_sources": [],
}

CONSTRAINT_EXTRACTION_SYSTEM = """你是电商 Listing 知识库约束抽取器。
只能从用户输入与知识库检索片段中抽取明确出现的信息，禁止推断、禁止补充未出现的内容。
输出必须是合法 JSON，且仅包含以下字段：
{
  "must_follow_rules": ["必须遵守的规则/限制"],
  "style_hints": ["话术/结构/SEO 参考"],
  "allowed_facts": ["可写入 Listing 的参数/认证/功效事实"],
  "forbidden_claims": ["禁止使用的表述或宣称"],
  "adopted_sources": ["采纳片段的来源文件名"]
}"""

GROUNDING_AUDIT_SYSTEM = """你是 Listing Grounding 审计员。
对照 allowed_facts、用户输入与知识库片段，检查生成文案是否存在未支持的事实/参数/认证/功效宣称。
只输出 warning 级别问题，不修改文案。
输出必须是合法 JSON：
{
  "warnings": [
    {"field": "titles[0]|bullets[1]|description|backend_keywords", "issue": "问题说明", "unsupported_text": "原文片段"}
  ]
}
若无问题，warnings 为空数组。"""


def _parse_json_content(content: str) -> Dict[str, Any]:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def normalize_constraints(data: Dict[str, Any]) -> Dict[str, List[str]]:
    result: Dict[str, List[str]] = {key: [] for key in EMPTY_CONSTRAINTS}
    for key in result:
        value = data.get(key) or []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            continue
        result[key] = [str(item).strip() for item in value if str(item).strip()]
    return result


def extract_rag_constraints(
    llm: BaseLLM,
    product: str,
    features: str,
    keywords: str,
    platform: str,
    rag_context: str,
) -> Dict[str, List[str]]:
    """Stage 1: extract grounded constraints from user input + RAG snippets."""
    user_prompt = f"""## 用户输入
Product: {product}
Features: {features}
Keywords: {keywords}
Platform: {platform}

## 知识库检索片段
{rag_context}

请抽取约束清单。仅使用上述内容中明确出现的信息。"""

    try:
        response = llm.chat(
            [
                Message(role="system", content=CONSTRAINT_EXTRACTION_SYSTEM),
                Message(role="user", content=user_prompt),
            ],
            temperature=0,
        )
        data = _parse_json_content(response.content)
        return normalize_constraints(data)
    except Exception as exc:
        logger.warning("extract_rag_constraints failed: %s", exc)
        return {key: list(values) for key, values in EMPTY_CONSTRAINTS.items()}


def audit_listing_grounding(
    llm: BaseLLM,
    draft: Dict[str, Any],
    constraints: Dict[str, List[str]],
    product: str,
    features: str,
    keywords: str,
    rag_snippets: List[str],
) -> List[Finding]:
    """Post-generation audit: flag unsupported claims as compliance warnings."""
    listing_json = json.dumps(draft, ensure_ascii=False, indent=2)
    constraints_json = json.dumps(constraints, ensure_ascii=False, indent=2)
    snippets_block = "\n---\n".join(rag_snippets[:20]) if rag_snippets else "(无 RAG 片段)"

    user_prompt = f"""## 用户输入
Product: {product}
Features: {features}
Keywords: {keywords}

## 已抽取约束
{constraints_json}

## 知识库片段
{snippets_block}

## 待审计 Listing
{listing_json}

检查 titles/bullets/description/backend_keywords 中是否存在未在约束、用户输入或 RAG 中支持的内容。"""

    try:
        response = llm.chat(
            [
                Message(role="system", content=GROUNDING_AUDIT_SYSTEM),
                Message(role="user", content=user_prompt),
            ],
            temperature=0,
        )
        data = _parse_json_content(response.content)
    except Exception as exc:
        logger.warning("audit_listing_grounding failed: %s", exc)
        return [
            Finding(
                "warning",
                "grounding",
                f"Grounding 审计失败: {exc}",
            )
        ]

    findings: List[Finding] = []
    for item in data.get("warnings") or []:
        field = str(item.get("field") or "grounding")
        issue = str(item.get("issue") or "").strip()
        unsupported = str(item.get("unsupported_text") or "").strip()
        if not issue:
            continue
        message = f"Grounding: {issue}"
        if unsupported:
            message = f"{message} — 「{unsupported}」"
        findings.append(Finding("warning", field, message))
    return findings
