# Technical Specification (TECH_SPEC)

> 版本：1.0 — 技术规格（对应代码快照 2026-07）

## 目录

- [1. 项目概述](#1-项目概述)
- [2. 系统能力](#2-系统能力)
- [3. 技术设计](#3-技术设计)
- [4. 测试方案](#4-测试方案)
- [5. 系统架构与模块设计](#5-系统架构与模块设计)
- [6. 扩展点](#6-扩展点)

---

## 1. 项目概述

**modular-rag-mcp-server** 是一个模块化 RAG（Retrieval-Augmented Generation）知识库 MCP 服务，在标准检索问答能力之上扩展了 Amazon Listing 优化、文案批量分析与商品图/A+ 图 AI 生成流水线。

### 1.1 子系统清单

| 子系统 | 路径 | 职责 |
|--------|------|------|
| Ingestion | `src/ingestion/` | PDF 文档摄取、切分、增强、向量化、存储 |
| Query Engine | `src/core/query_engine/` | 混合检索、融合、重排、响应构建 |
| MCP Server | `src/mcp_server/` | JSON-RPC 2.0 工具暴露，Stdio Transport |
| Listing | `src/listing/` | Listing 文案生成、合规校验、文案分析 |
| Image Generation | `src/listing/image_generation/` | 商品图三阶段 AI 生成流水线 |
| Observability | `src/observability/` | Trace、结构化日志、Streamlit Dashboard |
| Libs | `src/libs/` | LLM / Embedding / VectorStore / Reranker 可插拔抽象 |

### 1.2 运行时依赖

- Python ≥ 3.10
- 主要依赖（见 `pyproject.toml`）：`mcp`、`pyyaml`、`chromadb`、`streamlit`、`langchain-text-splitters`、`markitdown[pdf]`、`jieba`、`ragas`、`pandas`、`openpyxl`

### 1.3 外部服务

所有外部 API 由 [`config/settings.yaml`](config/settings.yaml) 驱动，通过 `src/core/settings.py` 加载为 frozen dataclass：

| 服务类型 | 配置段 | 用途 |
|----------|--------|------|
| 文本 LLM | `llm` | 创意规划、Prompt Agent、Listing 生成、Chunk 增强 |
| Vision LLM | `vision_llm` | 参考图视觉分析、Image Captioning、布局推断 |
| Embedding | `embedding` | Dense 向量编码 |
| 向量库 | `vector_store` | Chroma 持久化存储 |
| 生图 API | `image_generation` | Seedream / DALL-E compatible 图像生成 |
| Rerank | `rerank` | 可选精排（none / cross_encoder / llm） |

路径锚点：`REPO_ROOT` 为 `src/core/settings.py` 上溯两级目录，所有相对路径均基于此解析。

---

## 2. 系统能力

### 2.1 混合检索 RAG

摄取链路：Loader → Splitter → Transform → Embed（Dense + Sparse）→ Upsert。

查询链路：QueryProcessor → Hybrid Search（Dense ∥ Sparse → RRF 融合）→ 可选 Rerank → Response Builder（Citation + 多模态组装）。

### 2.2 可插拔组件

各核心环节定义抽象接口，通过 Factory 根据 `settings.yaml` 实例化具体实现，支持零代码切换 Provider：

- LLM / Vision LLM / Embedding / Splitter / VectorStore / Reranker / Evaluator / ImageProvider

### 2.3 MCP 工具面

| Tool | 文件 | 功能 |
|------|------|------|
| `query_knowledge_hub` | `src/mcp_server/tools/query_knowledge_hub.py` | 混合检索 + Rerank，返回带引用的结构化结果 |
| `list_collections` | `src/mcp_server/tools/list_collections.py` | 列举知识库集合及统计 |
| `get_document_summary` | `src/mcp_server/tools/get_document_summary.py` | 获取文档摘要与元信息 |
| `listing_optimizer` | `src/mcp_server/tools/listing_optimizer.py` | RAG 增强的 Listing 文案生成 |
| `copy_analysis` | `src/mcp_server/tools/copy_analysis.py` | Excel 批量文案分析 |
| `product_image_generation` | `src/mcp_server/tools/product_image_generation.py` | 商品图/A+ 图 AI 生成 |

传输协议：Stdio Transport（JSON-RPC 2.0）。`stdout` 仅输出 MCP 消息；日志写入 `stderr`。

### 2.4 多模态摄取

采用 Image-to-Text 策略：Vision LLM 为文档插图生成 Caption，Caption 缝合进 Chunk 正文或 metadata，复用纯文本 RAG 检索链路实现「搜文出图」。

### 2.5 可观测性

- **TraceContext**：Ingestion 与 Query 双链路追踪，JSON Lines 写入 `logs/traces.jsonl`
- **Dashboard**：Streamlit 多页面管理（系统总览、数据浏览、摄取管理、Trace 查看、评估、文案分析、商品图生成）

### 2.6 Listing 业务

- **Listing Optimizer**：RAG 检索知识库 → LLM 生成标题/五点/描述/后端词 → 合规校验（`compliance.py`）与 SEO 处理（`seo.py`）
- **Copy Analysis**：Excel 批量导入 → 嵌入图片分析 → 结构化输出

### 2.7 商品图生成

固定三阶段流水线（`PLANNER_STEPS`）：

```
creative_planning → prompt_agent → image_generation
```

双模式（`mode_registry.py`）：

| 模式 | image_types 数量 | 每 slot 变体 | 输出 collection |
|------|-----------------|-------------|-----------------|
| `main_image` | 8 | 5 variant | `product_generation` |
| `aplus` | 6 | N 个 size profile | `aplus_generation` |

入口统一：`ProductImagePipeline` / `run_product_image_generation()`，MCP Tool 与 Dashboard 共用。

---

## 3. 技术设计

### 3.1 RAG 摄取流水线

**目标**：构建可配置、可观测的数据摄取流水线，覆盖文档加载、切分、增强、嵌入、去重与批量上载。

#### 3.1.1 Pipeline 框架

自研 Pipeline 框架（设计参考 LlamaIndex 分层思想，不依赖 LlamaIndex 库）：

- 抽象接口：`BaseLoader` / `BaseSplitter` / `BaseTransform` / `BaseEmbedding` / `BaseVectorStore`
- 流程：Loader → Splitter → Transform → Embed → Upsert
- 向量存储：Chroma

**分层职责**：

| 阶段 | 职责 | 当前实现 |
|------|------|----------|
| Loader | 原始文件 → 统一 `Document`（text + metadata） | MarkItDown PDF → Markdown |
| Splitter | Document → Chunk[]，保留定位信息 | LangChain RecursiveCharacterTextSplitter |
| Transform | 增强 Chunk（去噪、元数据注入、Caption） | ChunkRefiner / MetadataEnricher / ImageCaptioner |
| Embed | Dense + Sparse 双路编码 | DenseEncoder + SparseEncoder（BM25） |
| Upsert | 原子写入向量库 + BM25 索引 + 图片存储 | VectorUpserter |

**Loader 输出契约**（`src/core/types.py`）：

- `Document.text`：规范化 Markdown
- `Document.metadata` 至少包含：`source_path`、`doc_type`、`page`、`title/heading_outline`、`images` 引用列表

**前置去重（File Integrity Check）**：

- 解析前计算文件 SHA256
- 查询 `data/db/ingestion_history.db`，若 hash 存在且 `status=success` 则跳过后续处理

```sql
CREATE TABLE ingestion_history (
    file_hash TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    file_size INTEGER,
    status TEXT NOT NULL CHECK(status IN ('success', 'failed', 'processing')),
    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    error_msg TEXT,
    chunk_count INTEGER
);
```

**SQLite 持久化模块**：

| 模块 | 数据库文件 | 用途 |
|------|-----------|------|
| 文件完整性 | `data/db/ingestion_history.db` | SHA256 增量摄取 |
| 图片索引 | `data/db/image_index.db` | image_id → 文件路径 |
| BM25 索引 | `data/db/bm25/` | 倒排索引与 IDF 统计 |
| 规划会话 | `data/db/planner_sessions.db` | 商品图 Dashboard 会话 |

**Transform 增强策略**：

1. **ChunkRefiner**：规则去噪 + 可选 LLM 二次加工，合并在逻辑上相关但被物理切断的段落
2. **MetadataEnricher**：注入 Title / Summary / Tags
3. **ImageCaptioner**：Vision LLM 生成 Caption，写回 text 或 metadata

Transform 设计为原子化、幂等操作，支持单 Chunk 独立重试。

**Embedding 双路编码**：

- **Dense**：Embedding 模型生成语义向量
- **Sparse**：BM25 编码器生成关键词权重向量
- **差量计算**：Content Hash 去重，仅对新内容调用 Embedding API

**Upsert 幂等性**：

- `chunk_id = hash(source_path + section_path + content_hash)`
- Batch 事务写入，All-in-One 存储（Index Data + Payload Data）

**DocumentManager**（`src/ingestion/document_manager.py`）：

- `list_documents(collection?)` — 文档列表与统计
- `get_document_detail(doc_id)` — Chunk 详情
- `delete_document(source_path, collection)` — 协调删除 Chroma / BM25 / ImageStorage / FileIntegrity 四处存储
- `get_collection_stats(collection?)` — 集合级统计

**进度回调**：

```python
def run(self, source_path: str, collection: str = "default",
        on_progress: Callable[[str, int, int], None] | None = None) -> IngestionResult:
```

签名：`on_progress(stage_name: str, current: int, total: int)`。`on_progress=None` 时行为不变。

### 3.2 RAG 检索流水线

**架构**：多阶段过滤（Multi-stage Filtering）。

#### 3.2.1 Query Processing

- 输入：已完成指代消歧的 Standalone Query
- 关键词提取（NLP 去停用词）→ 稀疏检索 Token 列表
- Query Expansion：同义词/别名扩展融入 Sparse Route（OR 逻辑）；Dense Route 保持单次 embedding

#### 3.2.2 Hybrid Search

并行召回：

- **Dense Route**：Query Embedding → VectorStore Cosine Similarity → Top-N
- **Sparse Route**：BM25 倒排索引 → Top-N

融合算法 RRF（Reciprocal Rank Fusion）：

```
Score = 1 / (k + Rank_Dense) + 1 / (k + Rank_Sparse)
```

默认 `rrf_k = 60`（`settings.yaml` retrieval 段）。

#### 3.2.3 Filtering & Reranking

- Metadata Filtering：能前置则 Pre-filter，否则 Post-filter 兜底；缺失字段默认宽松包含
- Rerank 后端（可关闭）：
  1. **None**：直接返回 RRF Top-K
  2. **Cross-Encoder**：`[Query, Chunk]` 对打分
  3. **LLM Rerank**：结构化 JSON 输出 ranked ids
- Fallback：精排失败/超时回退到 RRF 排序

配置项（`settings.yaml`）：

```yaml
retrieval:
  dense_top_k: 20
  sparse_top_k: 20
  fusion_top_k: 10
  rrf_k: 60

rerank:
  enabled: false
  provider: "none"  # none | cross_encoder | llm
  top_k: 5
```

### 3.3 MCP 服务

#### 3.3.1 协议与传输

- 协议：MCP 官方规范（JSON-RPC 2.0）
- 传输：Stdio Transport（Client 以子进程启动 Server）
- SDK：Python 官方 `mcp` 包
- 实现：`ProtocolHandler`（`src/mcp_server/protocol_handler.py`）+ `create_mcp_server()`

约束：

- `stdout` 仅合法 MCP 消息
- 日志统一 `stderr`

#### 3.3.2 工具注册

各 Tool 模块提供 `register_tool(protocol_handler)` 函数，在 `create_mcp_server()` 中按序注册：

1. `query_knowledge_hub`
2. `list_collections`
3. `get_document_summary`
4. `listing_optimizer`
5. `copy_analysis`
6. `product_image_generation`

`product_image_generation.execute()` 通过 `asyncio.to_thread(run_product_image_generation, ...)` 调用同步 Pipeline。

#### 3.3.3 响应与引用

- 结构化引用：`source_file`、`page`、`chunk_id`、`score`
- `content` 数组：Markdown 文本（含 `[1]` 引用标注）+ 可选 ImageContent（Base64）
- `structuredContent`：统一 Citation JSON 格式

### 3.4 可插拔架构

#### 3.4.1 设计原则

- 接口隔离：上层仅依赖抽象接口
- 配置驱动：`settings.yaml` 指定 backend/provider
- 工厂模式：`XxxFactory.create(settings)` 动态实例化
- 优雅降级：首选后端不可用时回退

通用结构：

```
业务代码
  │
  ▼
<Component>Factory.create()  ← 读取配置
  │
  ├─→ ImplementationA()
  ├─→ ImplementationB()
  └─→ ImplementationC()
      │
      ▼
    统一抽象接口
```

#### 3.4.2 抽象接口与 Factory

| 抽象接口 | Factory | 路径 | 当前实现 |
|----------|---------|------|----------|
| `BaseLLM` | `LLMFactory` | `src/libs/llm/` | DeepSeek / OpenAI / Azure / Ollama |
| `BaseVisionLLM` | `LLMFactory` | `src/libs/llm/` | OpenAI-compatible（Qwen-VL） |
| `BaseEmbedding` | `EmbeddingFactory` | `src/libs/embedding/` | Ollama / OpenAI / Azure |
| `BaseSplitter` | `SplitterFactory` | `src/libs/splitter/` | RecursiveCharacterTextSplitter |
| `BaseVectorStore` | `VectorStoreFactory` | `src/libs/vector_store/` | Chroma |
| `BaseReranker` | `RerankerFactory` | `src/libs/reranker/` | None / CrossEncoder / LLM |
| `BaseEvaluator` | `EvaluatorFactory` | `src/observability/evaluation/` | Ragas / Custom |
| `BaseImageProvider` | `ImageProviderFactory` | `src/listing/image_generation/providers/` | GPTImageProvider |

切换流程：修改 `settings.yaml` → 安装依赖/配置凭据 → 重启服务。

#### 3.4.3 检索策略

| 组件 | 当前策略 | 可替换 |
|------|----------|--------|
| 分块 | RecursiveCharacterTextSplitter | Semantic / FixedLen |
| 向量库 | Chroma | Qdrant / Pinecone（接口预留） |
| 编码 | Dense + Sparse 双路 | 纯 Dense / 纯 Sparse |
| 召回 | Hybrid + RRF | 纯 Dense / 纯 Sparse |
| 精排 | None（默认关闭） | CrossEncoder / LLM |

### 3.5 可观测性与 Dashboard

#### 3.5.1 Trace 数据结构

**Query Trace**（`trace_type: "query"`）：

| 阶段 | 记录内容 |
|------|----------|
| Query Processing | 原始/改写 Query、关键词、method、耗时 |
| Dense Retrieval | Top-N 候选及分数、provider、耗时 |
| Sparse Retrieval | Top-N 候选及 BM25 分数、耗时 |
| Fusion | 融合排名、algorithm、耗时 |
| Rerank | 重排后排名、backend、Fallback 标记、耗时 |

**Ingestion Trace**（`trace_type: "ingestion"`）：

| 阶段 | 记录内容 |
|------|----------|
| Load | 文件大小、解析器、图片数、耗时 |
| Split | splitter 类型、chunk 数、耗时 |
| Transform | refined/enriched/captioned 数量、耗时 |
| Embed | provider、batch 数、维度、耗时 |
| Upsert | 后端、upsert 数量、耗时 |

实现：`TraceContext.record_stage()` → `finish()` → JSON Lines 追加写入。

#### 3.5.2 Dashboard 页面

入口：`streamlit run src/observability/dashboard/app.py`（默认端口 8502）

| 页面 | 模块 | 功能 |
|------|------|------|
| 系统总览 | `pages/overview.py` | 组件配置、数据资产统计 |
| 数据浏览器 | `pages/data_browser.py` | 文档/Chunk/图片浏览 |
| Ingestion 管理 | `pages/ingestion_manager.py` | 文件上传、摄取触发、删除 |
| Ingestion 追踪 | `pages/ingestion_traces.py` | 摄取历史、阶段瀑布图 |
| Query 追踪 | `pages/query_traces.py` | 查询历史、Dense/Sparse 对比 |
| 评估面板 | `pages/evaluation_panel.py` | Ragas/Custom 评估 |
| 文案分析 | `pages/copy_analysis_manager.py` | Excel 批量文案分析 |
| 商品图生成 | `pages/product_image_manager.py` | 风格/规划/模板/生图/会话 |

商品图 UI 子模块（`pages/image_gen/`）：

| 模块 | 功能 |
|------|------|
| `session.py` | Streamlit session state、模式切换 |
| `style_picker.py` | 品牌风格选择与 palette 编辑 |
| `size_picker.py` | A+ 尺寸选择 |
| `planner_session_snapshot.py` | 规划会话快照 CRUD |

Dashboard 基于 Trace 中 `method`/`provider` 字段动态渲染，更换可插拔组件后自动适配。

### 3.6 商品图生成流水线

#### 3.6.1 架构概览

```
ProductImagePipeline.run()
  │
  ▼
ProductImageRequest (dto.py)
  │
  ▼
ProductImageWorkflow.run()
  ├── plan_only() → CreativePlanningResult
  │     ├── ProductAnalysisTool (VLM + LLM)
  │     └── LayoutReferenceTool (DSL / VLM)
  │
  └── generate_images() [ThreadPoolExecutor 并行]
        ├── template_loader + layout_dsl
        ├── PromptAgent (LLM)
        ├── _finalize_generation_prompt()
        ├── reference_image_router
        ├── ImageGenerationTool → GPTImageProvider
        └── image_postprocess → PNG
  │
  ▼
ProductImageWorkflowResult
```

核心文件：

| 组件 | 路径 |
|------|------|
| 入口 | `src/listing/image_generation/product_image_pipeline.py` |
| 编排 | `src/listing/image_generation/workflow.py` |
| 规划器 | `src/listing/image_generation/planner.py` |
| 创意规划 | `src/listing/image_generation/creative_planning_tool.py` |
| 产品分析 | `src/listing/image_generation/product_analysis_tool.py` |
| Prompt 生成 | `src/listing/image_generation/prompt_agent.py` |
| 生图 | `src/listing/image_generation/image_generation_tool.py` |
| Provider | `src/listing/image_generation/providers/gpt_image_provider.py` |

#### 3.6.2 双模式配置

`mode_registry.py` 中 `MODE_CONFIG`：

**main_image**：

- image_types：`white_bg`、`product_dimensions`、`usage_scenario`、`features_attributes`、`product_material`、`operation_steps`、`product_purpose`、`product_scene`
- 每 type 5 个 variant（`IMAGES_PER_TYPE = 5`）
- 默认模板绑定：`_defaults.yaml`
- 创意 Prompt：`config/prompts/creative_planning.txt`

**aplus**：

- image_types：`aplus_brand_story`、`aplus_selling_points`、`aplus_product_details`、`aplus_advantage_comparison`、`aplus_usage_scene`、`aplus_operation_steps`
- 每 type N 个 size profile（来自 `config/aplus_size_profiles.yaml`，默认 970×600 + 1464×600）
- 默认模板绑定：`_aplus_defaults.yaml`
- 创意 Prompt：`config/prompts/creative_planning_aplus.txt`

#### 3.6.3 Stage 1：Creative Planning

`CreativePlanningTool.run()` 流程：

1. 解析 layout：用户 `selected_layout_assets_by_type` 或 VLM 从 `style_reference_images` 推断
2. 合并 `default_bindings_for_image_types()` 默认模板绑定
3. `ProductAnalysisTool.run()`：
   - 并行 VLM 分析参考图（`parallel_vision.py`，并发上限 `vision_llm.vlm_max_concurrency`）
   - LLM 输出 `product_analysis`、`personas`、`scenes`、`image_plan[]`
4. `LayoutReferenceTool`：从风格参考图或 Layout DSL 提取布局 brief
5. 合并 StyleProfile（`style_loader.merge_styles()`）
6. 输出 `CreativePlanningResult`

#### 3.6.4 Stage 2：Prompt Agent

对每个 `image_type × variant_index`（A+ 模式为 `image_type × size_profile`）：

1. 加载 template（override 或 default binding）— `template_loader.resolve_for_image_type()`
2. `resolve_slot_inputs()` 填充模板动态表单
3. 合成 layout brief 优先级：人工修订 > 创意规划 brief > template 内置 layout
4. `PromptAgent.run()` → JSON 解析 title / subtitle / prompt
5. `_finalize_generation_prompt()` 追加规则链：

```
append_layout_rule_to_prompt()        # 布局规则（英）
  → append_scale_rule_to_prompt()     # 产品比例
  → append_reference_role_to_prompt() # 参考图角色
  → append_style_reference_role_to_prompt()  # 风格参考（非 white_bg）
  → append_forbidden_elements_to_prompt()    # 禁止元素
  → append_copy_rule_to_prompt()      # 模板文案规则
```

6. `human_revision.resolve_final_prompt()` 支持 prompt 全量覆盖

画面文案语言由 `config/marketplaces.yaml` 中 `marketplace_site_id → on_image_copy_language` 控制。

#### 3.6.5 Stage 3：Image Generation

1. `resolve_generation_ref_paths()` 按 image_type 选 detail / composition 参考图
2. 非 `white_bg` slot 追加隐藏 1024×1024 风格参考板（`style_reference_renderer.py`）
3. **`SizePlanner`** 编排尺寸链：交付尺寸 → API 画布 → 导出策略（见 §3.6.5.1）
4. `GPTImageProvider.generate_image()` → HTTP POST（`/images/generations` 或 `/images/edits`）
5. **`ExportProcessor`** 执行缩放/填充（`fit_and_pad` / `center_pad`；交付链路禁止 `center_crop`）
6. A+ 模式：`generate_image_multi_size()` 一次 prompt 多尺寸输出

**并发**：`ThreadPoolExecutor`，上限 `settings.image_generation.max_concurrency`（默认 2，硬限 10）。

**输出路径**：`data/images/{product_generation|aplus_generation}/{uuid12}/`

**参考图约束**：

- 商品参考图上限：`MAX_REFERENCE_IMAGES = 20`
- 风格参考图上限：`MAX_STYLE_REFERENCE_IMAGES = 10`

#### 3.6.5.1 尺寸分层架构

运营只关心**平台交付尺寸**；模型约束与后处理由分层 pipeline 自动处理：

```
ImageUsage → DeliveryConfig → ProviderCapability → GenerationConfig → Provider → ExportProcessor → Final Image
```

| 层 | 模块 | 职责 |
|----|------|------|
| ImageUsage | `size_models.py` | 用途标识（`main_image`/`aplus` + `image_type`） |
| DeliveryConfig | `size_models.py` + `image_size.py` | 运营/平台目标像素（`SizeProfile`、`SlotSizeResult`） |
| ProviderCapability | `provider_capability_loader.py` + `config/provider_capabilities.yaml` | 模型能力（最小像素、离散尺寸、对齐步长） |
| GenerationConfig | `size_models.py` | API 实际生图画布（由 `compute_generation_canvas` 计算） |
| Provider | `providers/` | HTTP 生图 |
| ExportProcessor | `export_processor.py` | 裁剪/填充至交付尺寸 |
| Final Image | `GeneratedImage` + 写盘 | 运营最终拿到的 PNG |

**编排入口**：`SizePlanner`（`size_planner.py`）输出 `SizePipelinePlan`，`ImageGenerationTool` 统一调用。

**向后兼容**：`api_size_resolver.resolve_api_canvas()` 保留为 thin wrapper，委托 `compute_generation_canvas()`。

**主图单尺寸**：Delivery W×H → Generation（按 capability 放大）→ `fit_and_pad`（等比缩小，保留全部画面）→ 交付 W×H。

**A+ 多尺寸**：content canvas = min(宽)×min(高) → 一次 Generation → `fit_and_pad` → 各 profile `center_pad`。

**导出原则**：交付尺寸适配禁止 `center_crop`；API 画布大于交付时仅允许等比缩小或白边填充。`center_pad` 仅用于 A+ 扩画布。

**Seedream 4.5+ 最小像素**：`config/provider_capabilities.yaml` 中 `gpt_image.seedream.min_pixels = 3686400`（1920×1920）。交付尺寸不足时自动放大 API 画布（如 1536×864 → 2560×1440），再 `fit_and_pad` 等比缩回交付尺寸。可通过 `settings.yaml` 的 `image_generation.seedream_min_pixels` 覆盖。

**模板**（`config/templates/*.yaml`）：

```yaml
template_id: "..."
image_types: [...]
layout_variant: "..."
fields:          # Dashboard 动态表单
  - name: "..."
    type: "text|select|..."
prompt_template: "..."  # Jinja-like {{field}} 占位符
```

默认绑定：`config/templates/_defaults.yaml`（main_image）、`_aplus_defaults.yaml`（aplus）。

**布局 DSL**（`config/style_dsl/layouts/*.yaml`）：

```yaml
asset_id: "..."
layout_variant: "..."
image_types: [...]
prompt_fragment: "..."      # 英文布局规则
prompt_fragment_zh: "..."   # 中文布局规则
```

用户自定义布局存 `data/visual_assets/layouts/`。

**品牌风格**（`config/styles/shop_*.yaml`）：

```yaml
style_id: "shop_a"
lighting: "..."
color_palette: "..."
mood: "..."
palette: [6 色 hex]
style_reference: "..."
```

**A+ 尺寸**（`config/aplus_size_profiles.yaml`）：

```yaml
profiles:
  - profile_id: "standard"
    label: "970×600"
    width: 970
    height: 600
```

**Prompt 模板**（`config/prompts/`）：

| 文件 | 用途 |
|------|------|
| `creative_planning.txt` | main_image 创意规划 |
| `creative_planning_aplus.txt` | A+ 创意规划 |
| `prompt_agent.txt` | 每 slot 生图 prompt |
| `prompt_revise.txt` / `prompt_zh_revise.txt` | 人工修订 |
| `style_analysis.txt` | 风格分析 |
| `layout_dsl_extraction.txt` | 布局 DSL 提取 |

#### 3.6.7 人机协同

`HumanRevision`（`dto.py`）字段：

| 字段 | 用途 |
|------|------|
| `slot_revision_notes` | slot 级备注 |
| `slot_layout_rules_text` | slot 级 layout 文本覆盖 |
| `variant_revision_notes` | variant 级备注 |
| `prompt_overrides` | prompt 全量替换（英） |
| `prompt_zh_overrides` | prompt 全量替换（中） |

#### 3.6.8 会话持久化

`planner_session_store.py`：

- SQLite：`data/db/planner_sessions.db`
- 文件系统：`data/planner_sessions/{session_id}/`
- Dashboard 支持规划会话快照 CRUD（`planner_session_snapshot.py`）

### 3.7 Listing 与文案分析

#### 3.7.1 Listing Optimizer

流程：

```
用户输入（Product/Features/Keywords/Platform）
  → RAG 检索（rag_queries.py）
  → LLM 生成（标题/五点/描述/后端词）
  → compliance.py 合规校验
  → seo.py SEO 处理
  → 模板格式化输出
```

MCP Tool：`src/mcp_server/tools/listing_optimizer.py`

#### 3.7.2 Copy Analysis

流程：

```
Excel 上传
  → excel_io.py 解析
  → copy_pipeline.py 批量处理
  → embedded_images.py / image_client.py 嵌入图片分析
  → 结构化结果输出
```

MCP Tool：`src/mcp_server/tools/copy_analysis.py`
Dashboard：`pages/copy_analysis_manager.py`

---

## 4. 测试方案

### 4.1 测试分层

```
        /\
       /E2E\         ← 关键业务流程
      /------\
     /Integration\   ← 模块协作
    /------------\
   /  Unit Tests  \  ← 单函数/类
  /________________\
```

| 层级 | 目录 | 标记 |
|------|------|------|
| 单元测试 | `tests/unit/` | `@pytest.mark.unit` |
| 集成测试 | `tests/integration/` | `@pytest.mark.integration` |
| 端到端 | `tests/e2e/` | `@pytest.mark.e2e` |
| LLM 依赖 | — | `@pytest.mark.llm` |
| 慢速 | — | `@pytest.mark.slow` |

配置：`pyproject.toml` 中 `testpaths = ["tests"]`，默认 `addopts = "-v --tb=short"`。

### 4.2 单元测试覆盖

| 子系统 | 测试重点 | 代表文件 |
|--------|----------|----------|
| Loader / Splitter | 格式解析、切分边界 | `test_pdf_loader.py`、`test_recursive_splitter.py` |
| Transform | Caption 注入、降级 | `test_image_captioner.py`、`test_chunk_refiner.py` |
| Embedding | 批处理、维度 | `test_embedding_factory.py` |
| Retrieval | Hybrid、RRF、Rerank 回退 | `test_fusion_rrf.py`、`test_hybrid_search.py` |
| MCP | 协议、Tool schema | `test_protocol_handler.py`、`test_product_image_generation.py` |
| Image Generation | Workflow、Prompt、Layout、Size | `test_workflow_*.py`、`test_prompt_agent_*.py`、`test_layout_*.py` |
| Style / Template | YAML 加载、合并 | `test_style_loader.py`、`test_template_copy.py` |
| Reference Router | detail/composition 路由 | `test_reference_image_router.py` |

商品图生成模块单测覆盖 40+ 文件，包括 workflow、prompt_agent、layout_dsl、size_profiles、forbidden_elements、planner_session_store 等。

### 4.3 集成测试

| 场景 | 文件 |
|------|------|
| Ingestion Pipeline | `tests/integration/test_ingestion_pipeline.py` |
| Hybrid Search | `tests/integration/test_hybrid_search.py` |
| MCP Server | `tests/integration/test_mcp_server.py` |

### 4.4 端到端测试

| 场景 | 文件 |
|------|------|
| 数据摄取 | `tests/e2e/test_data_ingestion.py` |
| MCP Client | `tests/e2e/test_mcp_client.py` |
| Dashboard Smoke | `tests/e2e/test_dashboard_smoke.py` |
| 召回 | `tests/e2e/test_recall.py` |

### 4.5 RAG 质量评估

- 评估框架：`src/observability/evaluation/composite_evaluator.py`
- Ragas 集成：`src/observability/evaluation/ragas_evaluator.py`
- 指标：Hit Rate、MRR、Faithfulness、Answer Relevancy、Context Precision
- 黄金测试集：JSON 格式 question-answer-source 对

### 4.6 本地开发命令

```bash
# 单元测试
pytest -m unit

# 集成测试
pytest -m integration

# 排除 LLM 依赖
pytest -m "not llm"

# 覆盖率
pytest --cov=src --cov-report=term-missing
```

---

## 5. 系统架构与模块设计

### 5.1 整体架构图

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                                     MCP Clients (外部调用层)                                  │
│    GitHub Copilot / Claude Desktop / 其他 MCP Agent                                          │
│                                    │  JSON-RPC 2.0 (Stdio)                                  │
└────────────────────────────────────┼────────────────────────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   MCP Server 层 (接口层)                                     │
│    ProtocolHandler → tools/list, tools/call                                                   │
│    ┌──────────────┬──────────────┬──────────────┬──────────────┬──────────────┐              │
│    │query_knowledge│list_collections│get_document│listing_optimizer│copy_analysis│              │
│    │    _hub      │              │  _summary    │              │              │              │
│    └──────────────┴──────────────┴──────────────┴──────────────┴──────────────┘              │
│    ┌──────────────────────────────────────────────────────────────────────────┐              │
│    │              product_image_generation                                     │              │
│    └──────────────────────────────────────────────────────────────────────────┘              │
└────────────────────────────────────────┬────────────────────────────────────────────────────┘
                                         │
         ┌───────────────────────────────┼───────────────────────────────┐
         ▼                               ▼                               ▼
┌─────────────────┐           ┌─────────────────┐           ┌─────────────────┐
│  Query Engine   │           │  Listing 层      │           │ Image Generation│
│  Hybrid Search  │           │  Optimizer      │           │  3-Stage Pipeline│
│  Rerank         │           │  Copy Analysis  │           │  VLM + LLM + API │
│  Response Build │           │  Compliance/SEO │           │                 │
└────────┬────────┘           └─────────────────┘           └─────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   Storage 层                                                 │
│    Chroma DB │ BM25 Index │ Image Store │ SQLite (ingestion/planner/image_index)            │
└─────────────────────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                              Ingestion Pipeline (离线摄取)                                   │
│    Loader → Splitter → Transform → Embed (Dense+Sparse) → Upsert                            │
└─────────────────────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                                Libs 层 (可插拔抽象)                                          │
│    LLM │ Vision LLM │ Embedding │ Splitter │ VectorStore │ Reranker │ Evaluator │ ImageProvider│
└─────────────────────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                             Observability 层                                                 │
│    TraceContext │ JSON Lines │ Streamlit Dashboard (8 pages)                               │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 5.2 目录结构

```
modular-rag-mcp-server/
│
├── main.py                              # MCP 入口
├── config/
│   ├── settings.yaml                    # 主配置
│   ├── marketplaces.yaml                # 站点语言映射
│   ├── aplus_size_profiles.yaml         # A+ 尺寸预设
│   ├── image_scale_presets.yaml         # 产品比例预设
│   ├── prompts/                         # LLM Prompt 模板
│   ├── templates/                       # 商品图 banner 模板
│   ├── style_dsl/layouts/               # 布局 DSL 资产
│   └── styles/                          # 品牌风格 (shop_a ~ shop_f)
│
├── src/
│   ├── core/
│   │   ├── settings.py                  # 配置加载
│   │   ├── types.py                     # Document/Chunk 契约
│   │   ├── query_engine/                # 检索引擎
│   │   ├── response/                    # 响应构建
│   │   └── trace/                       # 追踪
│   │
│   ├── ingestion/
│   │   ├── pipeline.py                  # 摄取编排
│   │   ├── document_manager.py          # 文档生命周期
│   │   ├── chunking/                    # 切分
│   │   ├── transform/                   # 增强
│   │   ├── embedding/                   # 向量化
│   │   └── storage/                     # 存储
│   │
│   ├── listing/
│   │   ├── compliance.py                # 合规校验
│   │   ├── seo.py                       # SEO 处理
│   │   ├── rag_queries.py               # RAG 检索查询
│   │   ├── copy_analysis/               # 文案分析
│   │   └── image_generation/            # 商品图生成 (~48 模块)
│   │       ├── workflow.py              # 三阶段编排
│   │       ├── product_image_pipeline.py
│   │       ├── dto.py                   # 数据契约
│   │       ├── mode_registry.py         # 双模式
│   │       ├── creative_planning_tool.py
│   │       ├── prompt_agent.py
│   │       ├── image_generation_tool.py
│   │       ├── reference_image_router.py
│   │       ├── style_loader.py
│   │       ├── template_loader.py
│   │       ├── layout_dsl_loader.py
│   │       ├── planner_session_store.py
│   │       └── providers/               # 生图 Provider
│   │
│   ├── libs/
│   │   ├── llm/                         # LLM / Vision LLM
│   │   ├── embedding/                   # Embedding
│   │   ├── splitter/                    # Splitter
│   │   ├── vector_store/                # VectorStore
│   │   ├── reranker/                    # Reranker
│   │   └── loader/                      # Loader
│   │
│   ├── mcp_server/
│   │   ├── server.py
│   │   ├── protocol_handler.py
│   │   └── tools/                       # 6 个 MCP Tool
│   │
│   └── observability/
│       ├── logger.py
│       ├── dashboard/
│       │   ├── app.py                   # Streamlit 入口
│       │   ├── pages/                   # 8 个功能页面
│       │   │   └── image_gen/           # 商品图 UI 子模块
│       │   └── services/
│       └── evaluation/
│
├── data/
│   ├── db/                              # SQLite 数据库
│   ├── images/                          # 生成图片输出
│   ├── planner_sessions/                # 规划会话文件
│   └── visual_assets/layouts/           # 用户自定义布局
│
├── tests/
│   ├── unit/                            # 单元测试
│   ├── integration/                     # 集成测试
│   └── e2e/                             # 端到端测试
│
├── scripts/
│   ├── ingest.py                        # 离线摄取 CLI
│   ├── query.py                         # 查询测试 CLI
│   └── start_dashboard.py               # Dashboard 启动
│
├── DEV_SPEC.md                          # 开发规格（含排期与教学资源）
└── TECH_SPEC.md                         # 本文件：纯技术规格
```

### 5.3 模块说明

#### MCP Server 层

| 模块 | 职责 |
|------|------|
| `server.py` | MCP Server 主入口，Stdio Transport |
| `protocol_handler.py` | 工具注册、JSON-RPC 解析、能力协商 |
| `tools/*` | 6 个 Tool 的参数校验与响应格式化 |

#### Core 层

| 模块 | 职责 |
|------|------|
| `settings.py` | 加载 `settings.yaml` 为 frozen dataclass |
| `types.py` | Document / Chunk / ChunkRecord 全链路契约 |
| `query_processor.py` | 关键词提取、Query Expansion、Metadata 解析 |
| `hybrid_search.py` | 并行 Dense/Sparse 召回与 RRF 融合 |
| `dense_retriever.py` | Query Embedding + Cosine Similarity |
| `sparse_retriever.py` | BM25 倒排索引查询 |
| `fusion.py` | RRF 算法 |
| `reranker.py` | CrossEncoder / LLM / None + Fallback |
| `response_builder.py` | MCP 响应格式化 |
| `citation_generator.py` | 结构化引用生成 |
| `multimodal_assembler.py` | Text + Image Base64 组装 |
| `trace_context.py` | trace_id、阶段记录、finish 汇总 |

#### Ingestion 层

| 模块 | 职责 |
|------|------|
| `pipeline.py` | 串行编排，支持 `on_progress` 回调 |
| `document_manager.py` | 跨 4 存储的 list/delete/stats |
| `chunking/document_chunker.py` | Document → Chunks，稳定 Chunk ID |
| `transform/chunk_refiner.py` | 规则去噪 + 可选 LLM 增强 |
| `transform/metadata_enricher.py` | Title/Summary/Tags 注入 |
| `transform/image_captioner.py` | Vision LLM Caption |
| `embedding/dense_encoder.py` | Dense 向量编码 |
| `embedding/sparse_encoder.py` | BM25 稀疏编码 |
| `storage/vector_upserter.py` | Chroma Upsert + BM25 索引更新 |

#### Listing / Image Generation 层

| 模块 | 职责 |
|------|------|
| `product_image_pipeline.py` | 懒加载依赖，构建 Request，调用 Workflow |
| `workflow.py` | 三阶段编排，ThreadPool 并行 slot 生图 |
| `planner.py` | 固定步骤序列返回 |
| `creative_planning_tool.py` | 产品分析 + 布局参考 Facade |
| `product_analysis_tool.py` | VLM 视觉身份 + LLM 创意方案 |
| `layout_reference_tool.py` | VLM/DSL 布局 brief 提取 |
| `prompt_agent.py` | 每 slot title/subtitle/prompt 生成 |
| `image_generation_tool.py` | Provider 抽象 + 尺寸解析 + 后处理 |
| `reference_image_router.py` | detail/composition 参考图路由 |
| `style_reference_renderer.py` | palette → 1024×1024 隐藏风格板 |
| `human_revision.py` | 人工修订合并 |
| `planner_session_store.py` | SQLite 会话持久化 |

#### Libs 层

| 抽象接口 | 当前默认实现 |
|----------|-------------|
| `BaseLLM` | DeepSeek |
| `BaseVisionLLM` | Qwen-VL (DashScope compatible) |
| `BaseEmbedding` | Ollama nomic-embed-text |
| `BaseSplitter` | RecursiveCharacterTextSplitter |
| `BaseVectorStore` | Chroma |
| `BaseReranker` | None |
| `BaseImageProvider` | GPTImageProvider (Seedream) |

#### Observability 层

| 模块 | 职责 |
|------|------|
| `logger.py` | JSON Formatter，JSON Lines 输出 |
| `dashboard/app.py` | Streamlit 多页面导航 |
| `dashboard/services/trace_service.py` | 解析 traces.jsonl |
| `dashboard/services/data_service.py` | ChromaStore/ImageStorage 读取 |
| `evaluation/composite_evaluator.py` | 多后端并行评估 |

### 5.4 数据流

#### 5.4.1 离线摄取流

```
原始文档 (PDF)
      │
      ▼
File Integrity (SHA256) ──未变更──► 结束
      │ 新文件/已变更
      ▼
Loader (MarkItDown) → Document
      ▼
Splitter (Recursive) → Chunks[]
      ▼
Transform (Refiner + Enricher + Captioner) → Enriched Chunks[]
      ▼
Embed (Dense + Sparse) → Vectors
      ▼
Upsert (Chroma + BM25 + ImageStorage)
```

#### 5.4.2 在线查询流

```
MCP Client Query
      ▼
MCP Server (JSON-RPC)
      ▼
Query Processor
      ▼
Hybrid Search (Dense ∥ Sparse → RRF)
      ▼
Reranker (Optional, Fallback to RRF)
      ▼
Response Builder (Citation + Multimodal)
      ▼
MCP Response → Client
```

#### 5.4.3 商品图生成流

```
输入（MCP / Dashboard / 直接调用）
  product_name + 参考图 + 风格/布局/模板 + human_revision
      ▼
ProductImagePipeline.run()
  ├── normalize 参考图路径 (detail/composition)
  ├── normalize layout assets
  ├── parse size_profiles (aplus)
  └── resolve style reference paths（无显式风格图时从 shop style 渲染 PNG）
      ▼
ProductImageRequest
      ▼
ProductImageWorkflow.run()
  ├── plan_only()
  │     ├── VLM: 商品视觉身份
  │     └── LLM: 8/6 slot image_plan
  └── generate_images() [ThreadPool 并行]
        ├── template + layout DSL
        ├── PromptAgent (LLM)
        ├── prompt 后处理链
        ├── reference_image_router + image bytes
        ├── ImageGenerationTool → GPTImageProvider (HTTP)
        └── image_postprocess → PNG
      ▼
ProductImageWorkflowResult
  ├── generated_files[] (path, image_type, variant_index, size)
  ├── copy_items[], prompts[], image_plan[]
  └── Dashboard: 画廊展示 + planner session 持久化
```

### 5.5 配置驱动设计

Settings 加载链：

```
config/settings.yaml
      │
      ▼
load_settings() → Settings (frozen dataclass)
      │
      ├── LLMSettings
      ├── VisionLLMSettings
      ├── EmbeddingSettings
      ├── VectorStoreSettings
      ├── RetrievalSettings
      ├── RerankSettings
      ├── ImageGenerationSettings
      └── ObservabilitySettings
```

YAML 配置资产职责：

| 路径 | 职责 |
|------|------|
| `config/settings.yaml` | 全局运行时配置 |
| `config/prompts/*.txt` | LLM Prompt 模板 |
| `config/templates/*.yaml` | 商品图 banner 模板 |
| `config/style_dsl/layouts/*.yaml` | 布局 DSL |
| `config/styles/shop_*.yaml` | 品牌风格 |
| `config/aplus_size_profiles.yaml` | A+ 多尺寸 |
| `config/provider_capabilities.yaml` | 生图 Provider 能力（最小像素、离散尺寸等） |
| `config/marketplaces.yaml` | 站点语言 |
| `config/image_scale_presets.yaml` | 产品比例预设 |

### 5.6 DTO 与契约

#### Core 层（`src/core/types.py`）

- `Document`：text + metadata
- `Chunk` / `ChunkRecord`：切分片段 + 定位信息
- `ProcessedQuery`：预处理后的查询
- `RetrievalResult`：检索结果

#### Image Generation 层（`src/listing/image_generation/dto.py`）

| 类型 | 用途 |
|------|------|
| `ProductImageRequest` | 流水线输入（商品信息、参考图、风格、模板、修订） |
| `CreativePlanningResult` | Stage 1 输出（image_plan、layout_reference、style_profile） |
| `ProductImageWorkflowResult` | 流水线输出（generated_files、prompts、copy_items） |
| `ImagePlanItem` | 单个 slot 规划（image_type、persona、scene、description） |
| `GeneratedImageItem` | 单张生成结果（path、image_type、variant_index、size） |
| `StyleProfile` | 合并后的品牌风格 |
| `SizeProfile` | A+ 尺寸配置 |
| `HumanRevision` | 人工修订数据 |

**尺寸分层类型**（`size_models.py` / `size_planner.py`）：

| 类型 | 用途 |
|------|------|
| `ImageUsage` | 生图用途（mode + slot） |
| `DeliveryConfig` / `DeliveryTarget` | 平台交付尺寸 |
| `ProviderCapability` | 模型能力（来自 `provider_capabilities.yaml`） |
| `GenerationConfig` | API 生图画布 |
| `ExportPlan` / `ExportStep` | 导出裁剪/填充策略 |
| `SizePipelinePlan` | SizePlanner 完整编排结果 |

固定步骤：

```python
PLANNER_STEPS = ("creative_planning", "prompt_agent", "image_generation")
```

---

## 6. 扩展点

### 6.1 RAG 组件扩展

| 扩展目标 | 步骤 |
|----------|------|
| 新 Loader | 实现 `BaseLoader` → 在 Factory 注册 → `settings.yaml` 配置 |
| 新 Transform | 实现 `BaseTransform` → 插入 Pipeline Transform 链 |
| 新 VectorStore | 实现 `BaseVectorStore` → `VectorStoreFactory` 注册 |
| 新 Reranker | 实现 `BaseReranker` → `RerankerFactory` 注册 |
| 新 Evaluator | 实现 Evaluator 接口 → `CompositeEvaluator` 挂载 |

### 6.2 MCP Tool 扩展

1. 在 `src/mcp_server/tools/` 新建 Tool 模块
2. 实现 `register_tool(protocol_handler: ProtocolHandler)` 函数
3. 在 `create_mcp_server()` 中调用注册

### 6.3 商品图扩展

| 扩展目标 | 步骤 |
|----------|------|
| 新 image_type | 添加 YAML 模板 + layout DSL → 更新 `mode_registry.py` 或 `_defaults.yaml` |
| 新布局 | 添加 `config/style_dsl/layouts/*.yaml` 或用户自定义到 `data/visual_assets/layouts/` |
| 新品牌风格 | 添加 `config/styles/shop_*.yaml` |
| 新 ImageProvider | 实现 `BaseImageProvider` → `ImageProviderFactory` 注册 → `settings.yaml` 配置 → **`config/provider_capabilities.yaml` 补充能力条目** |
| 新 A+ 尺寸 | 编辑 `config/aplus_size_profiles.yaml` |
| 新模型能力 | 编辑 `config/provider_capabilities.yaml`（min_pixels、discrete_sizes 等），无需改 `SizePlanner` / `workflow` |

### 6.4 存储后端迁移

SQLite 模块（ingestion_history、image_index、planner_sessions）遵循统一初始化/查询模式。扩展至 PostgreSQL 或 Redis 时：

1. 实现相同接口的存储适配器
2. 通过配置切换 backend
3. 上层业务逻辑（DocumentManager、PlannerSessionStore）无需修改

### 6.5 Dashboard 页面扩展

1. 在 `src/observability/dashboard/pages/` 新建页面模块，提供 `render()` 函数
2. 在 `app.py` 中注册到 `st.navigation()` 页面列表
