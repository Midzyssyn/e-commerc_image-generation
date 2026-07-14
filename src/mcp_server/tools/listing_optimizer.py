"""MCP Tool: listing_optimizer

End-to-end e-commerce listing generation aligned with listing-optimizer skill:
structured product input → RAG (hybrid search) → LLM draft → compliance → templated output.

Usage via MCP:
    Tool name: listing_optimizer
    Input: product, features, keywords, platform, task, optional collection/top_k
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

from mcp import types

from src.core.response.citation_generator import Citation
from src.core.settings import load_settings, Settings
from src.libs.llm.base_llm import Message
from src.libs.llm.llm_factory import LLMFactory
from src.listing.compliance import format_report, run_compliance
from src.listing.rag_grounding import audit_listing_grounding, extract_rag_constraints
from src.listing.rag_queries import (
    build_category_rag_query,
    build_compliance_rag_query,
    build_copy_rag_query,
    build_listing_rag_query,
    infer_chunk_role,
)
from src.listing.seo import score_seo
from src.mcp_server.tools.query_knowledge_hub import (
    QueryKnowledgeHubTool,
    get_tool_instance as get_query_tool,
)

if TYPE_CHECKING:
    from src.mcp_server.protocol_handler import ProtocolHandler
    from src.libs.llm.base_llm import BaseLLM

logger = logging.getLogger(__name__)

TOOL_NAME = "listing_optimizer"
TOOL_DESCRIPTION = """Generate optimized e-commerce listing copy (Amazon-focused).

Workflow: hybrid RAG retrieval → LLM generation → rule-based compliance check
→ optional LLM compliance review → formatted output (titles, bullets, description,
backend keywords, compliance report, SEO scores).

Required: product, features, keywords.
Optional: platform (default Amazon), task, collection, top_k, compliance_llm (bool),
skip_rag (bool), grounding_audit (bool, default true).
"""

TOOL_INPUT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "product": {
            "type": "string",
            "description": "Product name (Product field).",
        },
        "features": {
            "type": "string",
            "description": "Product features / selling points (Features field).",
        },
        "keywords": {
            "type": "string",
            "description": "Target SEO keywords, comma or space separated.",
        },
        "platform": {
            "type": "string",
            "description": "Target marketplace, e.g. Amazon.",
            "default": "Amazon",
        },
        "task": {
            "type": "string",
            "description": "Generation task description.",
            "default": "Generate Amazon listing (title, bullets, description)",
        },
        "collection": {
            "type": "string",
            "description": "Knowledge base collection for RAG. Defaults to settings vector_store.collection_name.",
        },
        "top_k": {
            "type": "integer",
            "description": "RAG results per query (default 5).",
            "default": 5,
            "minimum": 1,
            "maximum": 20,
        },
        "compliance_llm": {
            "type": "boolean",
            "description": "Run LLM semantic compliance review after rules pass (default false).",
            "default": False,
        },
        "skip_rag": {
            "type": "boolean",
            "description": "Skip knowledge base retrieval (not recommended).",
            "default": False,
        },
        "grounding_audit": {
            "type": "boolean",
            "description": "Run post-generation RAG grounding audit (warnings only, default true).",
            "default": True,
        },
    },
    "required": ["product", "features", "keywords"],
}

GENERATION_SYSTEM_PROMPT = """你是专业电商 Listing 文案专家。根据用户提供的商品信息与知识库参考撰写上架文案。

规则：
- 知识库中的规则/合规片段必须遵守，不得违反；话术/结构片段应优先对齐标题长度、bullet 句式与描述结构。
- 参数、认证、功效仅当用户输入或知识库片段明确出现时才可写入；禁止捏造认证、医疗功效、销量排名。
- 若知识库与用户输入在合规上冲突，以知识库合规规则为准；用户卖点可改写但不可违规。
- 生成前先在内部归纳从知识库采纳的要点，再写入 JSON（归纳内容不要输出给用户）。
- 仅使用用户输入或知识库中明确出现的事实与参数。
- 输出必须是合法 JSON，且仅包含以下字段：
{
  "titles": ["title1", "title2", "title3"],
  "bullets": ["b1", "b2", "b3", "b4", "b5"],
  "description": "long description text",
  "backend_keywords": "word1 word2 word3"
}
- titles 恰好 3 条；bullets 恰好 5 条；语言与平台匹配（Amazon 默认英文）。"""

RAG_USAGE_INSTRUCTION = (
    "以下片段来自知识库检索。你必须在 titles/bullets/description 中体现其中与当前商品相关的"
    "规则与话术要点；若无相关内容则在内部判断未采用原因（不要写入 JSON）。"
)

RAG_SNIPPET_MAX = 600
RAG_CONTEXT_MAX = 4000
GENERATION_TEMPERATURE = 0.0


@dataclass
class ListingDraft:
    titles: List[str]
    bullets: List[str]
    description: str
    backend_keywords: str

    def to_compliance_payload(self, platform: str) -> Dict[str, Any]:
        return {
            "platform": platform,
            "titles": self.titles,
            "bullets": self.bullets,
            "description": self.description,
            "backend_keywords": self.backend_keywords,
        }


@dataclass
class RagEvidence:
    query: str
    collection: str
    hit_count: int
    chunks: List[Dict[str, Any]]
    skipped: bool
    llm_context: str = ""
    queries: List[str] = field(default_factory=list)
    extracted_constraints: Optional[Dict[str, Any]] = None
    grounding_warnings: Optional[List[Dict[str, str]]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "queries": self.queries or ([self.query] if self.query else []),
            "collection": self.collection,
            "hit_count": self.hit_count,
            "chunks": self.chunks,
            "skipped": self.skipped,
            "llm_context": self.llm_context,
            "extracted_constraints": self.extracted_constraints,
            "grounding_warnings": self.grounding_warnings,
        }


@dataclass
class ListingOptimizerResult:
    text: str
    rag_evidence: RagEvidence
    is_error: bool

    def to_call_tool_result(self) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=self.text)],
            isError=self.is_error,
        )


@dataclass
class ListingOptimizerConfig:
    default_top_k: int = 5
    default_platform: str = "Amazon"
    default_task: str = "Generate Amazon listing (title, bullets, description)"


class ListingOptimizerTool:
    """Orchestrates RAG + LLM + compliance for listing generation."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        config: Optional[ListingOptimizerConfig] = None,
        query_tool: Optional[QueryKnowledgeHubTool] = None,
        llm: Optional[BaseLLM] = None,
    ) -> None:
        self._settings = settings
        self.config = config or ListingOptimizerConfig()
        self._query_tool = query_tool
        self._llm = llm

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = load_settings()
        return self._settings

    @property
    def query_tool(self) -> QueryKnowledgeHubTool:
        if self._query_tool is None:
            self._query_tool = get_query_tool(self.settings)
        return self._query_tool

    @property
    def llm(self) -> BaseLLM:
        if self._llm is None:
            self._llm = LLMFactory.create(self.settings)
        return self._llm

    def _default_collection(self) -> str:
        try:
            return getattr(
                self.settings.vector_store,
                "collection_name",
                "default",
            )
        except AttributeError:
            return "default"

    async def _retrieve(
        self,
        query: str,
        collection: str,
        top_k: int,
        query_kind: str,
    ) -> List[Dict[str, Any]]:
        response = await self.query_tool.execute(
            query=query,
            top_k=top_k,
            collection=collection,
            source="listing_optimizer",
        )
        if response.is_empty:
            return []
        return self._citations_to_chunks(response.citations, query_kind)

    @staticmethod
    def _citations_to_chunks(
        citations: List[Citation],
        query_kind: str,
    ) -> List[Dict[str, Any]]:
        chunks: List[Dict[str, Any]] = []
        for citation in citations:
            snippet = (citation.text_snippet or "")[:RAG_SNIPPET_MAX]
            chunks.append(
                {
                    "source": citation.source,
                    "score": round(citation.score, 4),
                    "snippet": snippet,
                    "role": infer_chunk_role(citation.source, query_kind),
                    "query_kind": query_kind,
                }
            )
        return chunks

    @staticmethod
    def _merge_chunks(chunk_lists: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        merged: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for chunks in chunk_lists:
            for chunk in chunks:
                key = (chunk["source"], chunk["snippet"][:80])
                existing = merged.get(key)
                if existing is None or chunk["score"] > existing["score"]:
                    merged[key] = chunk
        return sorted(merged.values(), key=lambda item: item["score"], reverse=True)

    @staticmethod
    def _build_rag_evidence(
        queries: List[str],
        collection: str,
        chunks: List[Dict[str, Any]],
        *,
        skipped: bool = False,
        extracted_constraints: Optional[Dict[str, Any]] = None,
        grounding_warnings: Optional[List[Dict[str, str]]] = None,
    ) -> RagEvidence:
        if skipped:
            return RagEvidence(
                query=queries[0] if queries else "",
                queries=queries,
                collection=collection,
                hit_count=0,
                chunks=[],
                skipped=True,
                llm_context="",
                extracted_constraints=extracted_constraints,
                grounding_warnings=grounding_warnings,
            )
        query_summary = " | ".join(queries[:2])
        if len(queries) > 2:
            query_summary = f"{query_summary} | …"
        return RagEvidence(
            query=query_summary,
            queries=queries,
            collection=collection,
            hit_count=len(chunks),
            chunks=chunks,
            skipped=False,
            llm_context="",
            extracted_constraints=extracted_constraints,
            grounding_warnings=grounding_warnings,
        )

    @staticmethod
    def _format_llm_rag_block(rag_context: str) -> str:
        """Text block under ``## 知识库参考（RAG）`` in the LLM user prompt."""
        return f"{RAG_USAGE_INSTRUCTION}\n\n{rag_context}"

    @staticmethod
    def _finalize_rag_evidence(
        evidence: RagEvidence,
        rag_context: str,
    ) -> RagEvidence:
        return replace(
            evidence,
            llm_context=ListingOptimizerTool._format_llm_rag_block(rag_context),
        )

    @staticmethod
    def _format_rag_context_from_chunks(chunks: List[Dict[str, Any]]) -> str:
        if not chunks:
            return "(No RAG results.)"
        blocks: List[str] = []
        total_len = 0
        for chunk in chunks:
            role = chunk.get("role") or "STYLE"
            snippet = chunk.get("snippet") or ""
            source = chunk.get("source") or "—"
            score = chunk.get("score") or 0.0
            block = f"[{role}|来源: {source}] (score: {score:.4f})\n{snippet}"
            if total_len + len(block) > RAG_CONTEXT_MAX:
                break
            blocks.append(block)
            total_len += len(block)
        return "\n\n".join(blocks)

    @staticmethod
    def _format_rag_context(content: str, citations: List[Citation]) -> str:
        if citations:
            chunks = ListingOptimizerTool._citations_to_chunks(citations, "copy")
            return ListingOptimizerTool._format_rag_context_from_chunks(chunks)
        return content[:RAG_CONTEXT_MAX]

    async def _fetch_rag_context(
        self,
        product: str,
        features: str,
        keywords: str,
        platform: str,
        task: str,
        collection: str,
        top_k: int,
    ) -> tuple[str, RagEvidence]:
        query_plan: List[tuple[str, str]] = [
            ("copy", build_copy_rag_query(product, features, keywords, platform, task)),
            ("compliance", build_compliance_rag_query(product, platform, product)),
        ]
        if features.strip():
            query_plan.append(
                ("category", build_category_rag_query(product, features, platform))
            )

        retrieval_results = await asyncio.gather(
            *[
                self._retrieve(query, collection, top_k, query_kind)
                for query_kind, query in query_plan
            ]
        )
        queries = [query for _, query in query_plan]
        merged_chunks = self._merge_chunks(list(retrieval_results))
        context_body = self._format_rag_context_from_chunks(merged_chunks)
        evidence = self._build_rag_evidence(queries, collection, merged_chunks)
        return (f"### Listing 文案 / SEO / 合规参考\n{context_body}", evidence)

    @staticmethod
    def _parse_json_content(content: str) -> Dict[str, Any]:
        text = (content or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        return json.loads(text)

    def _generate_draft(
        self,
        product: str,
        features: str,
        keywords: str,
        platform: str,
        task: str,
        rag_context: str,
        constraints: Optional[Dict[str, Any]] = None,
    ) -> ListingDraft:
        constraints_json = json.dumps(constraints or {}, ensure_ascii=False, indent=2)
        user_prompt = f"""## 已抽取约束（必须遵守，不得超出 allowed_facts 写参数/认证）
{constraints_json}

## 用户输入
Product: {product}
Features: {features}
Keywords: {keywords}
Platform: {platform}
Task: {task}

## 知识库参考（补充，不得与约束冲突）
{RAG_USAGE_INSTRUCTION}

{rag_context}

请生成符合平台要求的 Listing JSON。"""

        response = self.llm.chat(
            [
                Message(role="system", content=GENERATION_SYSTEM_PROMPT),
                Message(role="user", content=user_prompt),
            ],
            temperature=GENERATION_TEMPERATURE,
        )
        data = self._parse_json_content(response.content)
        titles = data.get("titles") or []
        bullets = data.get("bullets") or []
        if isinstance(titles, str):
            titles = [titles]
        if isinstance(bullets, str):
            bullets = [bullets]
        return ListingDraft(
            titles=[str(t) for t in titles],
            bullets=[str(b) for b in bullets],
            description=str(data.get("description") or ""),
            backend_keywords=str(data.get("backend_keywords") or ""),
        )

    @staticmethod
    def format_final_output(
        draft: ListingDraft,
        compliance_report: str,
        seo: Dict[str, Any],
    ) -> str:
        lines = ["【标题】"]
        titles = draft.titles[:3]
        for i in range(3):
            if i < len(titles):
                lines.append(f"{i + 1}. {titles[i]}")
            else:
                lines.append(f"{i + 1}. ")
        lines.append("")
        lines.append("【五点描述】")
        for b in draft.bullets[:5]:
            lines.append(f"⭐️ {b}")
        for _ in range(max(0, 5 - len(draft.bullets))):
            lines.append("⭐️ ")
        lines.append("")
        lines.append("【产品描述】")
        lines.append(draft.description or "")
        lines.append("")
        lines.append("【后端关键词】")
        lines.append(draft.backend_keywords or "")
        lines.append("")
        lines.append(compliance_report)
        lines.append("")
        lines.append("【SEO评分】")
        lines.append(f"- 标题优化度：{seo['title_score']}/10")
        lines.append(f"- 关键词覆盖度：{seo['keyword_coverage']}/10")
        suggestions = seo.get("suggestions") or []
        lines.append(f"- 建议：{'；'.join(suggestions)}")
        return "\n".join(lines)

    async def execute(
        self,
        product: str,
        features: str,
        keywords: str,
        platform: Optional[str] = None,
        task: Optional[str] = None,
        collection: Optional[str] = None,
        top_k: Optional[int] = None,
        compliance_llm: bool = False,
        skip_rag: bool = False,
        grounding_audit: bool = True,
    ) -> ListingOptimizerResult:
        product = (product or "").strip()
        features = (features or "").strip()
        keywords = (keywords or "").strip()

        if not product:
            raise ValueError("product 不能为空")
        if not features:
            raise ValueError("features 不能为空")
        if not keywords:
            raise ValueError("keywords 不能为空")

        effective_platform = platform or self.config.default_platform
        effective_task = task or self.config.default_task
        effective_collection = collection or self._default_collection()
        effective_top_k = top_k or self.config.default_top_k
        rag_queries = [
            build_copy_rag_query(
                product, features, keywords, effective_platform, effective_task
            ),
            build_compliance_rag_query(product, effective_platform, product),
        ]
        if features.strip():
            rag_queries.append(
                build_category_rag_query(product, features, effective_platform)
            )
        legacy_rag_query = build_listing_rag_query(
            product, features, keywords, effective_platform, effective_task
        )

        logger.info(
            "listing_optimizer: product=%s platform=%s collection=%s queries=%d",
            product[:40],
            effective_platform,
            effective_collection,
            len(rag_queries),
        )

        try:
            constraints: Dict[str, Any] = {}
            if skip_rag:
                rag_context = "(RAG skipped by request.)"
                rag_evidence = self._build_rag_evidence(
                    [legacy_rag_query],
                    effective_collection,
                    [],
                    skipped=True,
                )
            else:
                rag_context, rag_evidence = await self._fetch_rag_context(
                    product,
                    features,
                    keywords,
                    effective_platform,
                    effective_task,
                    effective_collection,
                    effective_top_k,
                )
                constraints = await asyncio.to_thread(
                    extract_rag_constraints,
                    self.llm,
                    product,
                    features,
                    keywords,
                    effective_platform,
                    rag_context,
                )
                rag_evidence = replace(
                    rag_evidence,
                    extracted_constraints=constraints,
                )

            rag_evidence = self._finalize_rag_evidence(
                rag_evidence,
                rag_context,
            )

            draft = await asyncio.to_thread(
                self._generate_draft,
                product,
                features,
                keywords,
                effective_platform,
                effective_task,
                rag_context,
                constraints if constraints else None,
            )

            payload = draft.to_compliance_payload(effective_platform)
            compliance_result = await asyncio.to_thread(
                run_compliance,
                payload,
                use_llm=compliance_llm,
                llm=self.llm if compliance_llm else None,
            )

            if grounding_audit and not skip_rag:
                rag_snippets = [
                    str(chunk.get("snippet") or "")
                    for chunk in rag_evidence.chunks
                    if chunk.get("snippet")
                ]
                grounding_findings = await asyncio.to_thread(
                    audit_listing_grounding,
                    self.llm,
                    payload,
                    constraints,
                    product,
                    features,
                    keywords,
                    rag_snippets,
                )
                compliance_result.findings.extend(grounding_findings)
                if grounding_findings:
                    rag_evidence = replace(
                        rag_evidence,
                        grounding_warnings=[
                            {"field": finding.field, "issue": finding.message}
                            for finding in grounding_findings
                        ],
                    )
            compliance_report = format_report(compliance_result)

            seo = score_seo(
                keywords,
                draft.titles,
                draft.bullets,
                draft.description,
            )

            output = self.format_final_output(draft, compliance_report, seo)
            is_error = not compliance_result.passed()

            return ListingOptimizerResult(
                text=output,
                rag_evidence=rag_evidence,
                is_error=is_error,
            )

        except json.JSONDecodeError as e:
            logger.exception("listing_optimizer JSON parse failed")
            error_evidence = self._build_rag_evidence(
                [legacy_rag_query], effective_collection, [], skipped=skip_rag
            )
            return ListingOptimizerResult(
                text=f"## Listing 生成失败\n\nLLM 返回无法解析为 JSON: {e}",
                rag_evidence=self._finalize_rag_evidence(
                    error_evidence,
                    "(RAG skipped by request.)" if skip_rag else "",
                ),
                is_error=True,
            )
        except Exception as e:
            logger.exception("listing_optimizer failed")
            error_evidence = self._build_rag_evidence(
                [legacy_rag_query], effective_collection, [], skipped=skip_rag
            )
            return ListingOptimizerResult(
                text=self._format_error(e, product, effective_platform),
                rag_evidence=self._finalize_rag_evidence(
                    error_evidence,
                    "(RAG skipped by request.)" if skip_rag else "",
                ),
                is_error=True,
            )

    @staticmethod
    def _format_error(error: Exception, product: str, platform: str) -> str:
        return (
            f"## Listing 优化失败\n\n"
            f"商品: **{product}**\n"
            f"平台: `{platform}`\n\n"
            f"**错误:** {error}\n\n"
            "请检查 LLM 配置、知识库集合是否已入库，以及网络/API 密钥。"
        )


_tool_instance: Optional[ListingOptimizerTool] = None


def get_tool_instance(settings: Optional[Settings] = None) -> ListingOptimizerTool:
    global _tool_instance
    if _tool_instance is None:
        _tool_instance = ListingOptimizerTool(settings=settings)
    return _tool_instance


async def listing_optimizer_handler(
    product: str,
    features: str,
    keywords: str,
    platform: str = "Amazon",
    task: str = "Generate Amazon listing (title, bullets, description)",
    collection: Optional[str] = None,
    top_k: int = 5,
    compliance_llm: bool = False,
    skip_rag: bool = False,
    grounding_audit: bool = True,
) -> types.CallToolResult:
    tool = get_tool_instance()
    result = await tool.execute(
        product=product,
        features=features,
        keywords=keywords,
        platform=platform,
        task=task,
        collection=collection,
        top_k=top_k,
        compliance_llm=compliance_llm,
        skip_rag=skip_rag,
        grounding_audit=grounding_audit,
    )
    return result.to_call_tool_result()


def register_tool(protocol_handler: ProtocolHandler) -> None:
    tool = get_tool_instance()

    async def handler(
        product: str,
        features: str,
        keywords: str,
        platform: str = "Amazon",
        task: str = "Generate Amazon listing (title, bullets, description)",
        collection: Optional[str] = None,
        top_k: int = 5,
        compliance_llm: bool = False,
        skip_rag: bool = False,
        grounding_audit: bool = True,
    ) -> types.CallToolResult:
        try:
            result = await tool.execute(
                product=product,
                features=features,
                keywords=keywords,
                platform=platform,
                task=task,
                collection=collection,
                top_k=top_k,
                compliance_llm=compliance_llm,
                skip_rag=skip_rag,
                grounding_audit=grounding_audit,
            )
            return result.to_call_tool_result()
        except ValueError as e:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"参数错误: {e}")],
                isError=True,
            )

    protocol_handler.register_tool(
        name=TOOL_NAME,
        description=TOOL_DESCRIPTION,
        input_schema=TOOL_INPUT_SCHEMA,
        handler=handler,
    )
    logger.info("Registered MCP tool: %s", TOOL_NAME)
