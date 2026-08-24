# Backend (FastAPI)

Primary HTTP API for the React product-image workbench.

```bash
# from repo root
python scripts/start_backend.py
# → http://127.0.0.1:8000/docs
```

## Main flow

`POST /auth/login` → `POST /image-sessions` → configure (styles / layout-assets / shop / brand-palette) → `POST .../plan` → edit via `form-schema` / `template-inputs` / `refill-copy` → `POST .../generate` → gallery `PATCH .../revision` → history `GET/DELETE /image-sessions`.

Generate uses stored plan + `template_inputs_map` via `ProductImageWorkflow.generate_images` (does not re-run creative planning). Supports `preview`, `image_types`, `variant_indices`, `batch_sets`, `human_revision`.

Static previews: `/media/images`, `/media/uploads`, `/media/sessions`.

## Layout

- `app/domain/image_generation/` — product image domain (unchanged algorithms)
- `app/domain/shared/` — settings + LLM + auth
- `app/api/` — HTTP routers (`routes_image_sessions`, `routes_auth`, `routes_catalog`, `routes_layout_assets`, …)
- `app/steps/image/session_flow.py` — session snapshot contract + plan/generate
- `app/repositories/` — jobs / stage snapshots (SQLite default)
