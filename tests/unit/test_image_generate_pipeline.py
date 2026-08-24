"""Tests for image-generate pipeline (dry_run)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.pipelines.image_generate import run_image_generate_pipeline
from backend.app.repositories.db import init_db
from backend.app.schemas.image_flow import ImageGenerateRequest


def test_image_generate_pipeline_dry_run_order():
    stages = run_image_generate_pipeline(
        ImageGenerateRequest(product_name="Dry Mug", dry_run=True)
    )
    assert [s.step_id for s in stages] == ["image.plan", "image.generate"]
    assert all(s.status == "ok" for s in stages)
    assert stages[-1].output.get("skipped_generate") is True


def test_image_generate_api_dry_run():
    init_db()
    client = TestClient(app)
    res = client.post(
        "/api/v1/pipelines/image-generate/run",
        json={"product_name": "API Mug", "dry_run": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["pipeline"] == "image-generate"
    assert len(body["stages"]) == 2
