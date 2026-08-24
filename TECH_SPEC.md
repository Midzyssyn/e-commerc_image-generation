# TECH_SPEC — 商品图生成

## 架构

```
React 工作台 ──► FastAPI ──► ProductImagePipeline / ProductImageWorkflow
                               ├─ CreativePlanning（LLMFactory + Vision）
                               ├─ PromptAgent（LLMFactory）
                               └─ ImageGenerationTool
                                     └─ ImageProviderFactory.create()
                                          ├─ GPTImageProvider
                                          └─ WanImageProvider
                               ▼
                         data/images/{product|aplus}_generation/
```

## 工厂约定

| 抽象 | Factory | 路径 | 实现 |
|------|---------|------|------|
| `BaseLLM` / `BaseVisionLLM` | `LLMFactory` | `backend/app/domain/shared/llm/` | DeepSeek / OpenAI / Azure / Ollama |
| `BaseImageProvider` | `ImageProviderFactory` | `backend/app/domain/image_generation/providers/` | `gpt_image` / `wan_image` |

扩展生图后端：实现 `BaseImageProvider` → 工厂注册 → `settings.yaml` → `provider_capabilities.yaml`。

## 入口

| 入口 | 命令 |
|------|------|
| HTTP API | `python scripts/start_backend.py` |
| 库 API | `run_product_image_generation(...)` |

## 配置

`config/settings.yaml` 必填：`llm`、`vision_llm`、`image_generation`、`observability`。

相关资产：`config/templates/`、`config/styles/`、`config/style_dsl/`、`config/prompts/`、`config/provider_capabilities.yaml`。
