"""Listing compliance: rule engine + optional LLM semantic review."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from src.libs.llm.base_llm import BaseLLM

PLATFORM_LIMITS: Dict[str, Dict[str, int]] = {
    "amazon": {
        "title_max_chars": 200,
        "bullet_max_chars": 500,
        "description_max_chars": 2000,
        "backend_max_bytes": 250,
        "title_count": 3,
        "bullet_count": 5,
    },
}

PROHIBITED_PATTERNS = [
    (r"\bbest\b", "绝对化用语: best"),
    (r"\b#1\b", "绝对化用语: #1"),
    (r"\bnumber\s+one\b", "绝对化用语: number one"),
    (r"\bguaranteed\b", "承诺性用语: guaranteed"),
    (r"\bfree\s+shipping\b", "促销用语: free shipping"),
    (r"\bon\s+sale\b", "促销用语: on sale"),
    (r"\bfda\s+approved\b", "医疗宣称: FDA approved"),
    (r"\bcure\b", "医疗宣称: cure"),
    (r"\btreat\b", "医疗宣称: treat"),
    (r"100\s*%", "绝对化: 100%"),
    (r"第一|最佳|最便宜|根治|永久", "中文绝对化/承诺用语"),
    (r"治疗|治愈|药用", "中文医疗宣称"),
    (r"[\w.-]+@[\w.-]+\.\w+", "联系方式: 邮箱"),
    (r"https?://", "外链 URL"),
    (r"\$\d+", "价格信息"),
    (r"\d+\s*%", "折扣百分比"),
]

EMAIL_PHONE = re.compile(
    r"(\+?\d[\d\s\-]{8,}\d)|(\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b)",
    re.I,
)

COMPLIANCE_SYSTEM_PROMPT = """你是电商平台 Listing 合规审核员。只评判合规性，不修改文案。
输出必须是合法 JSON，格式：
{
  "passed": boolean,
  "blockers": [{"field": string, "issue": string}],
  "warnings": [{"field": string, "issue": string}],
  "violations": [{"field": string, "issue": string, "severity": "blocker"|"warning"}],
  "summary": string
}
blockers 表示必须修改才能上架的问题；warnings 为建议改进。"""


@dataclass
class Finding:
    level: str
    field: str
    message: str


@dataclass
class ComplianceResult:
    platform: str
    findings: list[Finding] = field(default_factory=list)
    llm_review: dict[str, Any] | None = None

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "warning"]

    def passed(self) -> bool:
        if self.errors:
            return False
        if self.llm_review and self.llm_review.get("blockers"):
            return False
        return True


def _platform_key(platform: str) -> str:
    return (platform or "amazon").strip().lower()


def _check_length(text: str, max_len: int, field: str, result: ComplianceResult) -> None:
    if len(text) > max_len:
        result.findings.append(
            Finding("error", field, f"超过长度限制: {len(text)} > {max_len}")
        )


def _check_prohibited(text: str, field: str, result: ComplianceResult) -> None:
    lower = text.lower()
    for pattern, desc in PROHIBITED_PATTERNS:
        if re.search(pattern, lower if pattern.isascii() else text, re.I):
            result.findings.append(Finding("error", field, desc))


def _check_warnings_titles(titles: list[str], result: ComplianceResult) -> None:
    for i, t in enumerate(titles):
        words = re.findall(r"\b\w+\b", t.lower())
        for w in set(words):
            if words.count(w) >= 3 and len(w) > 2:
                result.findings.append(
                    Finding("warning", f"titles[{i}]", f"关键词 '{w}' 在标题中重复过多")
                )
        if re.search(r"\b[A-Z]{5,}\b", t):
            result.findings.append(
                Finding("warning", f"titles[{i}]", "可能存在全大写（SHOUTING）")
            )


def _check_warnings_bullets(bullets: list[str], result: ComplianceResult) -> None:
    if len(bullets) >= 2:
        prefixes = [b.split()[0] if b.split() else "" for b in bullets]
        if len(set(prefixes)) == 1 and prefixes[0]:
            result.findings.append(
                Finding("warning", "bullets", "多条五点描述开头相同")
            )


def _backend_bytes(s: str) -> int:
    return len(s.encode("utf-8"))


def run_rules(payload: dict[str, Any]) -> ComplianceResult:
    platform = _platform_key(payload.get("platform", "amazon"))
    limits = PLATFORM_LIMITS.get(platform, PLATFORM_LIMITS["amazon"])
    result = ComplianceResult(platform=platform)

    titles = payload.get("titles") or []
    bullets = payload.get("bullets") or []
    description = payload.get("description") or ""
    backend = payload.get("backend_keywords") or ""

    if len(titles) != limits["title_count"]:
        result.findings.append(
            Finding(
                "warning",
                "titles",
                f"标题候选数量为 {len(titles)}，建议 {limits['title_count']} 条",
            )
        )
    if len(bullets) != limits["bullet_count"]:
        lvl = "error" if len(bullets) < limits["bullet_count"] else "warning"
        result.findings.append(
            Finding(
                lvl,
                "bullets",
                f"五点数量为 {len(bullets)}，要求 {limits['bullet_count']} 条",
            )
        )

    for i, t in enumerate(titles):
        if not t.strip():
            result.findings.append(Finding("error", f"titles[{i}]", "标题为空"))
        _check_length(t, limits["title_max_chars"], f"titles[{i}]", result)
        _check_prohibited(t, f"titles[{i}]", result)
        if EMAIL_PHONE.search(t):
            result.findings.append(Finding("error", f"titles[{i}]", "含电话/联系方式"))

    for i, b in enumerate(bullets):
        if not b.strip():
            result.findings.append(Finding("error", f"bullets[{i}]", "五点为空"))
        _check_length(b, limits["bullet_max_chars"], f"bullets[{i}]", result)
        _check_prohibited(b, f"bullets[{i}]", result)

    if description:
        _check_length(
            description, limits["description_max_chars"], "description", result
        )
        _check_prohibited(description, "description", result)
    else:
        result.findings.append(Finding("error", "description", "产品描述为空"))

    if backend:
        if _backend_bytes(backend) > limits["backend_max_bytes"]:
            result.findings.append(
                Finding(
                    "error",
                    "backend_keywords",
                    f"后端关键词超过 {limits['backend_max_bytes']} 字节",
                )
            )
        if re.search(r"[,.;，。；]", backend):
            result.findings.append(
                Finding("warning", "backend_keywords", "后端关键词含标点，建议空格分隔")
            )
        _check_prohibited(backend, "backend_keywords", result)
    else:
        result.findings.append(Finding("warning", "backend_keywords", "后端关键词为空"))

    _check_warnings_titles(titles, result)
    _check_warnings_bullets(bullets, result)

    return result


def _build_review_user_prompt(payload: dict[str, Any], rule_result: ComplianceResult) -> str:
    listing_text = json.dumps(
        {
            "platform": payload.get("platform", "Amazon"),
            "titles": payload.get("titles"),
            "bullets": payload.get("bullets"),
            "description": payload.get("description"),
            "backend_keywords": payload.get("backend_keywords"),
        },
        ensure_ascii=False,
        indent=2,
    )
    return f"""审核以下 Listing 草稿（平台: {payload.get('platform', 'Amazon')}）。

检查：夸大宣传、无依据的认证/医疗宣称、侵权、敏感品类违规、价格促销、联系方式。
规则引擎已发现 {len(rule_result.errors)} 个 error, {len(rule_result.warnings)} 个 warning，供参考。

--- LISTING ---
{listing_text}
"""


def _parse_llm_json(content: str) -> dict[str, Any]:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def run_llm_review(
    payload: dict[str, Any],
    rule_result: ComplianceResult,
    llm: Optional[BaseLLM] = None,
) -> dict[str, Any]:
    """Semantic compliance review via project LLM or OpenAI-compatible env API."""
    user_prompt = _build_review_user_prompt(payload, rule_result)

    if llm is not None:
        from src.libs.llm.base_llm import Message

        response = llm.chat(
            [
                Message(role="system", content=COMPLIANCE_SYSTEM_PROMPT),
                Message(role="user", content=user_prompt),
            ],
            temperature=0,
        )
        try:
            return _parse_llm_json(response.content)
        except json.JSONDecodeError:
            return {
                "passed": False,
                "blockers": [{"field": "llm", "issue": "LLM 返回非 JSON"}],
                "warnings": [],
                "summary": response.content[:500],
            }

    api_key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return {
            "skipped": True,
            "reason": "OpenAI or DeepSeek API key not set",
            "blockers": [],
            "warnings": [],
            "violations": [],
        }

    try:
        from openai import OpenAI
    except ImportError:
        return {
            "skipped": True,
            "reason": "openai package not installed",
            "blockers": [],
            "warnings": [],
            "violations": [],
        }

    base_url = os.environ.get("OPENAI_BASE_URL") or os.environ.get("DEEPSEEK_BASE_URL")
    client = OpenAI(api_key=api_key, base_url=base_url or None)
    model = os.environ.get("COMPLIANCE_LLM_MODEL", "gpt-4o-mini")

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": COMPLIANCE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        response_format={"type": "json_object"},
    )
    content = resp.choices[0].message.content or "{}"
    return json.loads(content)


def apply_llm_blockers(result: ComplianceResult) -> None:
    if not result.llm_review:
        return
    for b in result.llm_review.get("blockers") or []:
        result.findings.append(
            Finding(
                "error",
                b.get("field", "llm"),
                f"LLM blocker: {b.get('issue', '')}",
            )
        )


def format_report(result: ComplianceResult) -> str:
    lines = ["【合规检测报告】", ""]
    status = "通过" if result.passed() else "未通过"
    lines.append(f"**总体状态**: {status}（平台: {result.platform}）")
    lines.append("")

    if result.errors:
        lines.append("### 错误（必须修复）")
        for f in result.errors:
            lines.append(f"- [{f.field}] {f.message}")
        lines.append("")

    if result.warnings:
        lines.append("### 警告（建议修复）")
        for f in result.warnings:
            lines.append(f"- [{f.field}] {f.message}")
        lines.append("")

    if result.llm_review:
        lr = result.llm_review
        if lr.get("skipped"):
            lines.append(f"### LLM 语义复审\n- 已跳过: {lr.get('reason', 'unknown')}")
        else:
            lines.append("### LLM 语义复审")
            lines.append(f"- 摘要: {lr.get('summary', 'N/A')}")
            for b in lr.get("blockers") or []:
                lines.append(f"- [BLOCKER][{b.get('field', '?')}] {b.get('issue', '')}")
            for w in lr.get("warnings") or []:
                lines.append(f"- [WARN][{w.get('field', '?')}] {w.get('issue', '')}")
        lines.append("")

    if not result.errors and not result.warnings and result.passed():
        lines.append("规则检查未发现 error/warning。")

    return "\n".join(lines)


def run_compliance(
    payload: dict[str, Any],
    *,
    use_llm: bool = False,
    llm: Optional[BaseLLM] = None,
) -> ComplianceResult:
    """Run rules and optionally LLM review."""
    result = run_rules(payload)
    if use_llm and not result.errors:
        result.llm_review = run_llm_review(payload, result, llm=llm)
        apply_llm_blockers(result)
    elif use_llm and result.errors:
        result.llm_review = {
            "skipped": True,
            "reason": "rule errors present; fix before LLM review",
        }
    return result
