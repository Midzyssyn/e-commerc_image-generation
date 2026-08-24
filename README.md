# Listing / Image Generation API

主路径：**React (`frontend/`) → FastAPI (`backend/`) → `backend/app/domain/`**。

商品图操作台：登录、风格/排版、方案表单、预览/全量/单槽生图、画廊人审、策划历史。域算法只在 `backend/app/domain/image_generation/`。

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

操作说明见 [操作说明书.md](操作说明书.md)。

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

## 目录

```
backend/app/
  domain/image_generation/   # 生图领域
  domain/shared/             # settings + llm + auth
  steps/ pipelines/ api/     # 阶段、编排、HTTP
frontend/src/
  pages/ features/ api/      # 登录 + 工作台分模块
config/                      # settings、templates、prompts、dashboard_auth
```

环境变量：`DATABASE_URL`、`CORS_ORIGINS`、`DASHBOARD_PASSWORD`、`VITE_API_BASE`、`VITE_ORIGIN_BASE`。
