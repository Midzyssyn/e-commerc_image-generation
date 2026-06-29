# 合规规则参考（Amazon 为主，可扩展）

> 供 `scripts/compliance_check.py` 规则引擎与 LLM 复审 prompt 共用。  
> 平台政策以官方最新为准；此处为 skill 内置 **可执行底线**，后续可增补。

---

## 1. 字符与格式限制（Amazon）

| 字段 | 限制 | 说明 |
|------|------|------|
| 标题（每条候选） | ≤ 200 字符 | 超长按 error |
| 五点（每条） | ≤ 500 字符 | 建议 200 字以内 |
| 产品描述 | ≤ 2000 字符 | HTML 需符合平台允许标签（若用 HTML） |
| 后端关键词 | ≤ 250 **字节**（UTF-8） | 脚本按字节计 |
| 标题候选数 | 3 | 不足或过多为 warning |
| 五点条数 | 5 | 不足为 error |

---

## 2. 禁用词与高风险模式（规则引擎）

### 2.1 绝对化 / 比较级（英文示例，大小写不敏感）

- best, #1, number one, top rated, perfect, guaranteed, free shipping
- 最便宜、第一、最佳、100% 有效、根治、永久

### 2.2 医疗/健康宣称（无资质则禁止）

- cure, treat, diagnose, FDA approved, medical grade, anti-virus, 治疗、治愈、药用

### 2.3 促销/联系方式

- 价格、折扣、%、$、on sale、limited time
- 邮箱、电话、外链 URL、微信、WhatsApp

### 2.4 侵权与品牌

- 勿含未授权的竞品品牌名（规则库可扩展 `competitor_brands.txt`）
- 勿写 "compatible with X" 除非知识库/用户明确授权

---

## 3. 内容质量（warning 级）

- 标题内重复同一关键词 ≥ 3 次
- 五条 bullet 开头完全相同
- 全大写单词连续超过 4 个字符（SHOUTING）
- 后端词含逗号、句号（Amazon 后端词通常空格分隔）
- 描述与 bullet 完全重复超过 80%

---

## 4. LLM 语义复审检查单（`--llm` 时使用）

将下列项作为 LLM 评判维度，输出 `violations` / `warnings`：

1. **真实性**：宣称是否有用户输入或 RAG 依据；是否虚构评测/销量
2. **类目合规**：是否含该类目禁止的属性（如儿童产品小零件警告缺失）
3. **夸大与承诺**：效果保证、时间保证、对比宣称
4. **敏感品类**：食品、化妆品、电池、武器等是否触发额外声明
5. **知识产权**：商标、专利、版权表述是否越界
6. **歧视/违规内容**：仇恨、成人、违法用途

LLM 输出须为 JSON（由脚本解析），不得改写 Listing 正文，仅评判。

---

## 5. 通过标准

| 级别 | 条件 |
|------|------|
| **可交付** | 无 `error`；`blockers` 为空 |
| **需修订** | 仅有 `warning`，在报告中列出建议 |
| **禁止交付** | 任一 `error` 或 LLM `blocker` |

---

## 6. 扩展方式

- 新增平台：复制本节表格，改 `compliance_check.py` 中 `PLATFORM_LIMITS`
- 新增禁用词：编辑 `scripts/compliance_check.py` 内 `PROHIBITED_PATTERNS` 或外置 `data/prohibited_words.txt`（后续）
- 类目规则：在 `references/` 增加 `category-{name}.md`，检索 + 生成前加载
