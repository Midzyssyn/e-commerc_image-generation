# DEV_SPEC — 商品图生成（精简版）

本项目已收束为**纯商品图生成**产品。完整历史 RAG / Listing / 广告排期不再维护。

## 当前范围

1. 商品图 / A+ 三阶段流水线（规划 → Prompt → 生图）
2. React 工作台 + FastAPI HTTP API
3. 可插拔工厂：`LLMFactory`、`ImageProviderFactory`

## 非目标

- RAG 检索、摄取、评估
- Listing 文案优化、竞品文案分析、广告诊断
- MCP 服务、Streamlit Dashboard

## 验收

- `load_settings()` 成功
- `ImageProviderFactory.create` / `LLMFactory.create` 可实例化
- FastAPI `/docs` 可访问，主要 image-session 路由可用
- 生图相关 unit 测试通过
