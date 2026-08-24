"""API-level job persistence smoke (SQLite)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.repositories.db import init_db


def test_image_prompt_job_roundtrip():
    init_db()
    client = TestClient(app)
    res = client.post(
        "/api/v1/pipelines/image-prompt/run",
        json={
            "product_name": "API Mug",
            "layout_en_block": "LAYOUT REQUIREMENTS:\n- Center",
            "use_llm": False,
        },
    )
    assert res.status_code == 200
    body = res.json()
    job_id = body["id"]
    assert body["pipeline"] == "image-prompt"
    got = client.get(f"/api/v1/jobs/{job_id}")
    assert got.status_code == 200
    assert got.json()["id"] == job_id
    assert len(got.json()["stages"]) == 3
