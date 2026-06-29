---
name: listing-optimizer
description: "电商 Listing 优化：解析用户商品输入 → MCP RAG 检索知识库 → 结合检索结果调用 LLM 生成 Amazon 等平台文案 → 合规校验 → 按模板输出（标题/五点/描述/后端词/SEO）。Use when user says 'listing', 'Listing优化', '亚马逊文案', 'Amazon listing', '商品描述', '五点描述', 'generate listing', or provides Product/Features/Keywords/Platform structured input."
---

# Listing Optimizer

端到端工作流：**结构化用户输入 → RAG 检索（MCP）→ LLM 生成 → 合规校验 → 模板化输出**。

> **不做**「优化用户输入」环节——上游 RAG 流程已包含 query 优化；本 skill 只负责包装检索 query、编排生成与校验。

---

## 渐进式加载（c/d 阶段）

| 阶段 | 加载内容 |
|------|----------|
| **c**（触发后） | 仅本 `SKILL.md` 正文 |
| **d**（执行中按需） | `references/rag-knowledge-guide.md` — 检索策略与类目规则 |
| **d** | `references/compliance-rules.md` — 规则校验清单（脚本/人工对照） |
| **d** | `assets/amazon-listing-output-template.md` — 最终输出骨架 |
| **d** | `scripts/compliance_check.py` — 确定性规则 + 可选 LLM 语义校验 |

---

## 标准输入格式

用户应提供（或从对话中整理为）以下结构：

```
Product: {product_name}
Features: {features}
Keywords: {keywords}
Platform: {platform}
Task: Generate Amazon listing (title, bullets, description)
```

字段缺失时：向用户确认；`Platform` 默认 `Amazon`；`Task` 可按平台调整。

---

## 工作流程

### Phase 1: 解析输入

1. 从用户消息提取 `Product` / `Features` / `Keywords` / `Platform` / `Task`。
2. **不要**对用户原文做二次「润色/扩写」——直接用于下游。

### Phase 2: RAG 检索（MCP，实时）

1. 读取 [references/rag-knowledge-guide.md](references/rag-knowledge-guide.md)，按平台与类目构造 **检索 query**（短 prompt，非生成用）。
2. 调用 MCP 工具 **`query_knowledge_hub`**（或端到端 **`listing_optimizer`**，已内置 RAG+生成+合规；勿把检索结果写入 reference 文件）：
   - `query`: 按 guide 组装的检索句（含产品名、核心卖点、关键词、平台/类目意图）
   - `top_k`: 默认 `5`；复杂类目可 `8`
   - `collection`: 若 guide 或用户指定了知识库集合，传入 `collection`
3. 将返回的 chunks 整理为 **RAG 上下文块**（来源 + 摘要/原文片段），供 Phase 3 使用。

**检索 query 包装示例**（仅用于 RAG，不是给用户的最终文案）：

```
Amazon listing guidelines and copy patterns for {category_hint}: 
product="{product_name}", features={features}, keywords={keywords}, 
platform={platform}, task={task}
```

`category_hint` 从 Product/Features 推断，或 guide 中的默认类目。

### Phase 3: LLM 生成

将以下内容拼成 **单次生成 prompt**（可用项目配置的 LLM，不必是本 skill 脚本）：

| 区块 | 内容 |
|------|------|
| 系统/角色 | 专业电商 Listing 文案；遵守平台规则；引用 RAG 事实，不捏造认证/参数 |
| 用户原始输入 | Phase 1 完整结构化字段 |
| RAG 上下文 | Phase 2 检索结果（标注来源） |
| 输出约束 | 须包含：3 个标题候选、5 条 bullet、长描述、后端关键词；语言与平台匹配 |

生成后得到 **原始 Listing 草稿**（尚未合规、尚未套模板）。

### Phase 4: 合规校验

1. 读取 [references/compliance-rules.md](references/compliance-rules.md)。
2. 将草稿保存为临时 JSON 或传入脚本（见下方「脚本用法」）。
3. 运行：

```bash
python .claude/skills/listing-optimizer/scripts/compliance_check.py --stdin
# 或
python .claude/skills/listing-optimizer/scripts/compliance_check.py --file draft.json
```

4. **默认**：仅规则引擎（字符限制、禁用词、格式）；**加 `--llm`** 时追加 LLM 语义合规（需环境变量，见脚本 `--help`）。
5. 将脚本输出的 **【合规检测报告】** 并入最终交付；若有 `blockers`，在回复中说明并提示用户修改后重跑 Phase 3–4。

**为何用大模型做校验？** 规则擅长长度/禁用词；**夸大宣传、医疗宣称、侵权暗示、绝对化用语**等需语义判断。推荐 **规则优先 + LLM 复审**（脚本已实现）：规则未通过则不必调 LLM；规则通过后由 LLM 输出结构化 `violations` / `warnings` / `passed`。

### Phase 5: SEO 评分与模板输出

1. 基于 Keywords 与生成内容，由 agent 评估（或后续专用脚本）：
   - 标题优化度：X/10
   - 关键词覆盖度：X/10
   - 建议：简短可执行条目
2. 读取 [assets/amazon-listing-output-template.md](assets/amazon-listing-output-template.md)，将 Phase 3 草稿 + Phase 4 报告 + SEO 分填入，**严格保持章节标题与 emoji 格式**。

---

## 标准输出格式

交付给用户的内容须符合模板（见 `assets/amazon-listing-output-template.md`），结构如下：

```
【标题】
1. [Title candidate 1]
2. [Title candidate 2]
3. [Title candidate 3]
【五点描述】
⭐️ [Bullet point 1]
…
【产品描述】
[Long description]
【后端关键词】
[keyword1 keyword2 ...]
【合规检测报告】
[来自 compliance_check.py 或等价结构化报告]
【SEO评分】
- 标题优化度：X/10
- 关键词覆盖度：X/10
- 建议：[Suggestions]
```

---

## 脚本：`compliance_check.py`

**输入 JSON 字段**（stdin 或 `--file`）：

```json
{
  "platform": "Amazon",
  "titles": ["...", "...", "..."],
  "bullets": ["...", "...", "...", "...", "..."],
  "description": "...",
  "backend_keywords": "word1 word2"
}
```

**输出**：stdout 为 Markdown 格式的【合规检测报告】；stderr 为 JSON 摘要（便于 agent 解析 `exit_code`）。

| 模式 | 说明 |
|------|------|
| 默认 | 规则：长度、禁用词、重复、空字段 |
| `--llm` | 在规则通过后调用 LLM，检查宣称/合规语义（需 `OPENAI_API_KEY` 或项目 LLM 配置） |

---

## 反模式

- 跳过 RAG，仅凭模型常识写平台规则
- 把 MCP 检索结果写入 `references/`（references 只放静态规范与模板说明）
- 在 skill 内对用户输入做「优化/改写」再检索（与 RAG 职责重复）
- 合规未通过仍原样交付且不标注风险

---

## 迭代说明

本 skill 为初版骨架：类目规则、禁用词表、LLM prompt、SEO 算法均可逐步充实。扩展时优先改 `references/` 与 `scripts/`，保持 `SKILL.md` 流程稳定。
