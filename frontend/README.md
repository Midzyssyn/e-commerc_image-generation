# Frontend (React + Vite)

Product-image workbench: configure → plan → confirm copy → generate.

```bash
npm install
npm run dev
```

Requires the FastAPI backend (`python scripts/start_backend.py`).

| Env | Default |
|-----|---------|
| `VITE_API_BASE` | `http://127.0.0.1:8000/api/v1` |
| `VITE_ORIGIN_BASE` | `http://127.0.0.1:8000` (for `/media/...` image previews) |
