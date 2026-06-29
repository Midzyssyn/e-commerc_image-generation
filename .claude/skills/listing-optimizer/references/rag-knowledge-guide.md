# RAG 知识库使用指南（Listing Optimizer）

> **本文件不含实时检索结果**。检索内容仅通过 MCP 工具 `query_knowledge_hub` 动态获取。  
> 本文件定义：何时检索、如何构造 query、集合/类目策略、以及生成时如何使用检索块。

---

## 1. 何时触发 RAG

在以下情况 **必须** 调用 `query_knowledge_hub`：

- 生成任意平台 Listing（Amazon 为默认）
- 用户提到合规、类目、A+、Search Terms、标题长度等平台规则
- 需要竞品话术风格、类目关键词布局等「知识库内」素材

以下情况 **可跳过** RAG（需在回复中说明）：

- 用户明确「不要查知识库，仅按给定信息写」
- MCP 不可用且用户接受纯 LLM 草稿

---

## 2. MCP 调用约定

| 参数 | 建议 |
|------|------|
| `query` | 英文或中英混合短句，80–200 字符为宜；包含平台 + 类目 + 意图 |
| `top_k` | 默认 `5`；规则/合规类问题可 `3`；复杂类目 `8` |
| `collection` | 见下表；未配置时省略，使用服务端默认集合 |

### 推荐 collection 映射（按项目知识库实际名称调整）

| 场景 | collection 建议 | query 侧重点 |
|------|-----------------|--------------|
| Amazon 通用 Listing | `amazon-listing` 或默认 | title bullets description backend keywords SEO |
| 合规/禁用表述 | `amazon-compliance` 或 `policy` | prohibited claims superlatives medical |
| 类目深度（如家居/电子） | `{category}-listing` | category-specific attributes template |

> 若 `list_collections` 可用，先列举再选最匹配集合。

---

## 3. 检索 Query 构造（包装 prompt）

**原则**：给检索器的句子要「像搜文档」，不像写文案。不要粘贴用户整段 Features 不加裁剪。

### 模板 A — 生成向

```
{platform} listing copy best practices {category}: 
product={product_name}; key_features={top_3_features}; 
keywords={keywords}; output=title bullets description search terms
```

### 模板 B — 合规向（可与 A 并行第二次检索）

```
{platform} seller policy prohibited claims title bullet rules: 
category={category}; product_type={product_name}
```

### 模板 C — 类目向

```
{category} attribute requirements and common listing mistakes on {platform}
```

从用户 `Features` 中取 **最多 3 条** 最短卖点填入 `top_3_features`，避免 query 过长稀释检索。

---

## 4. 检索结果的使用方式

将 MCP 返回的每条结果整理为：

```
[来源: {source_file or title}] (score: {score})
{excerpt — 保留与规则/话术/属性相关的句子，单条不超过 300 字}
```

**生成时**：

- 规则/限制类片段 → 约束 LLM（必须遵守）
- 话术/结构类片段 → 风格与结构参考（可改写，勿照抄竞品品牌名）
- 参数/认证类片段 → 仅当用户输入或 RAG 明确提供时才可写入 Listing

**禁止**：编造 RAG 未出现且用户未提供的认证（FDA、CE、UL 等）、销量排名、「最好/第一」等绝对化表述（除非合规检索明确允许且符合事实）。

---

## 5. 多轮检索策略（可选）

| 轮次 | 目的 | query 类型 |
|------|------|------------|
| 1 | 文案结构与 SEO | 模板 A |
| 2 | 合规红线 | 模板 B |
| 3 | 类目属性 | 模板 C（类目明确时） |

轮次合并去重后再传入 LLM，控制总上下文约 **2k–4k 字**。

---

## 6. 与「用户输入优化」的边界

- **RAG 服务端** 若已对 query 做扩展/重写，本 skill **不再** 改写用户 Product/Features/Keywords。
- 本文件中的「包装」仅指 **传给 `query_knowledge_hub` 的检索句**，不是修改用户可见输入。

---

## 7. 故障处理

| 现象 | 处理 |
|------|------|
| 空结果 | 放宽 query（去掉类目）；或换 collection；告知用户知识库可能未收录 |
| 低分结果 | 仍可作为弱参考，但标注「低置信」；合规类禁止仅凭低分片段放宽 |
| MCP 超时 | 重试一次；失败则仅用用户输入 + compliance-rules 生成，并标注未使用 RAG |
