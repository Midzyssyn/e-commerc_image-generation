# 电商商品图 / A+ 生图工作台

面向运营侧落地的 **AI 生图产品**：React 操作台 + FastAPI，把「创意方案 → Prompt → 出图 → 人审返工」做成可重复交付的流水线。

主路径：**React (`frontend/`) → FastAPI (`backend/`) → `backend/app/domain/image_generation/`**。

---

## FDE 工作（Forward Deployed Engineering）

本仓库体现的是 **驻场 / 前线工程** 交付，而不是只交模型 Demo：

| 维度 | 做什么 | 在仓库里的落点 |
|------|--------|----------------|
| **贴业务** | 主图 / A+、站点尺寸、品牌风格、店铺排版套装 | `config/templates/` · `styles/` · `size-profiles` · shop-layouts API |
| **可运营** | 运营码登录、按槽编辑文案、预览/全量/单槽重跑、画廊人审 | 工作台页面 + `/image-sessions` · `/revision` |
| **可配置** | 换 LLM / Vision / 生图 Provider，不改核心编排 | `LLMFactory` · `ImageProviderFactory` · `config/settings.yaml` |
| **可验收** | 阶段可观测（plan / generate job 快照）、结果落盘 | `/jobs/{id}` · `data/images/*_generation/` |

FDE 的目标：运营能在工作台里 **自助跑通一轮生图**，工程师通过配置与模板迭代，而不是每次改业务逻辑硬编码。

---

## 沟通与协作闭环

落地时沟通对象主要是 **运营 / 品牌侧**，不是只对内写接口：

```text
需求澄清（主图 vs A+、槽位、禁区文案）
    → 配置资产（模板 / 风格 / 排版素材 / 店铺套装）
    → 工作台试跑（方案 → 改表单 → 预览）
    → 人审反馈（改 ZH Prompt / 备注 → revision 重生）
    → 固化为可复用配置，进入下一 SKU / 店铺
```

| 沟通点 | 产品行为 |
|--------|----------|
| 「这张构图不对」 | 画廊人审：`PATCH .../revision`，带上一张图当画布迭代 |
| 「文案要改、槽位要勾选」 | 方案阶段表单：`form-schema` / `template-inputs` / `refill-copy` |
| 「这家店排版固定」 | 店铺套装一键填槽：`/shop-layouts` + layout-assets |
| 「模型 / 尺寸能力换了」 | 只读模型摘要 + `provider_capabilities.yaml`，重启后端生效 |

详细操作步骤见 [操作说明书.md](操作说明书.md)。

---

## AI 工作流（代码逻辑）

核心是 **三阶段 + 人在环**，编排在 pipeline / workflow，算法在 domain：

```text
┌─────────────┐    ┌──────────────┐    ┌──────────────────┐
│ 1. 创意规划  │ →  │ 2. Prompt    │ →  │ 3. 图像生成       │
│ Creative    │    │ PromptAgent  │    │ ImageGeneration  │
│ Planning    │    │ (+ 中英对照)  │    │ Provider Factory │
│ + Vision    │    │              │    │ gpt_image / wan  │
└─────────────┘    └──────────────┘    └────────┬─────────┘
       ↑                                        │
       │         人审 revision / 单槽重跑         │
       └────────────────────────────────────────┘
```

| 阶段 | 职责 | 主要代码 |
|------|------|----------|
| **Plan** | Vision 看参考图；LLM 出创意方案与槽位文案草案 | `steps/image/plan.py` · `planner.py` · `product_analysis_tool.py` |
| **Prompt** | 方案 + 模板输入 → 可投喂生图模型的 Prompt | `prompt_agent.py` · `pipelines/image_prompt.py` · `finalize_prompt` |
| **Generate** | 按槽 / 预览 / 全量调用生图 Provider；支持 dry-run | `steps/image/generate.py` · `workflow.py` · `providers/` |
| **人审** | 运营改备注或 ZH Prompt，以上一张为画布重生 | `human_revision.py` · `PATCH .../revision` |

HTTP 侧会话契约：`POST /image-sessions` → `.../plan` → 编辑 → `.../generate` → 画廊 revision。  
Generate **复用已存方案**，默认不再重跑创意规划（见 `backend/README.md`）。

可插拔工厂：

| 抽象 | Factory | 实现示例 |
|------|---------|----------|
| LLM / Vision | `LLMFactory` | DeepSeek / OpenAI / Azure / Ollama |
| 生图 | `ImageProviderFactory` | `gpt_image` / `wan_image` |

---

## 快速开始

```bash
# 依赖
pip install -e ".[dev]"

# 配置：config/settings.yaml、.env API Key、config/dashboard_auth.yaml（或 DASHBOARD_PASSWORD）

# 后端 — http://127.0.0.1:8000/docs
python scripts/start_backend.py

# 前端 — http://127.0.0.1:5173
cd frontend
npm install
npm run dev
```

操作说明见 [操作说明书.md](操作说明书.md)。架构细节见 [TECH_SPEC.md](TECH_SPEC.md)。

---

## 主要 API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/auth/login` | 运营码 + 共享密码 |
| GET | `/api/v1/auth/models` | 当前 LLM/Vision/Image 只读摘要 |
| GET | `/api/v1/marketplaces` / `/styles` / `/size-profiles` / `/hints` | 配置目录 |
| GET/POST/DELETE | `/api/v1/layout-assets` | 按槽排版素材库 |
| GET/POST | `/api/v1/shop-layouts` | 店铺套装（一键填槽） |
| POST/GET/PATCH/DELETE | `/api/v1/image-sessions` | 会话 CRUD / list |
| POST | `.../plan` · `.../refill-copy` · `.../generate` · `.../reset` | 方案与生图 |
| GET | `.../form-schema` · PUT `.../template-inputs/{type}` · PATCH `.../revision` | 表单与人审 |
| POST | `/api/v1/uploads/image` | 上传参考图 |
| GET | `/api/v1/jobs/{id}` | 任务与阶段快照 |

---

## 目录

```
backend/app/
  domain/image_generation/   # 生图领域（规划 / Prompt / Provider / 人审）
  domain/shared/             # settings + llm + auth
  steps/ pipelines/ api/     # 阶段、编排、HTTP
frontend/src/
  pages/ features/ api/      # 登录 + 工作台分模块
config/                      # settings、templates、prompts、dashboard_auth
```

环境变量：`DATABASE_URL`、`CORS_ORIGINS`、`DASHBOARD_PASSWORD`、`VITE_API_BASE`、`VITE_ORIGIN_BASE`。  
密钥只放本地 `.env`，勿提交；模板见 `.env.example`。
