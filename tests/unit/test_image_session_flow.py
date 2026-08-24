"""Unit tests for image-session API (plan → generate without re-plan)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.app.domain.image_generation.dto import CreativePlanningResult, ProductAnalysis
from backend.app.main import app
from backend.app.repositories.db import init_db


def _stub_plan() -> CreativePlanningResult:
    return CreativePlanningResult(
        product_analysis=ProductAnalysis(
            category="mug",
            material="ceramic",
            benefit="keeps warm",
        ),
        personas=["home"],
        scenes=["kitchen"],
        image_plan=[],
        default_template_bindings={},
        visual_identity_brief="clean white mug",
    )


def test_image_session_create_and_generate_requires_plan():
    init_db()
    client = TestClient(app)
    # Both with/without trailing slash must work (frontend historically hit no-slash).
    created = client.post(
        "/api/v1/image-sessions",
        json={"product_name": "Session Mug", "generation_mode": "main_image"},
    )
    assert created.status_code == 200, created.text
    created_slash = client.post(
        "/api/v1/image-sessions/",
        json={"product_name": "Session Mug Slash", "generation_mode": "main_image"},
    )
    assert created_slash.status_code == 200, created_slash.text
    body = created.json()
    assert body["status"] == "draft"
    assert body["id"]
    sid = body["id"]

    bad = client.post(f"/api/v1/image-sessions/{sid}/generate", json={"dry_run": True})
    assert bad.status_code == 400


def test_image_session_plan_then_dry_run_generate_keeps_inputs():
    init_db()
    client = TestClient(app)
    created = client.post(
        "/api/v1/image-sessions/",
        json={"product_name": "Session Mug", "generation_mode": "main_image"},
    )
    sid = created.json()["id"]

    with (
        patch(
            "backend.app.steps.image.session_flow.ProductImageWorkflow.plan_only",
            return_value=_stub_plan(),
        ),
        patch(
            "backend.app.steps.image.session_flow.TemplateFormFillTool.run",
            return_value=MagicMock(
                inputs_map={"white_bg": {}},
                warnings=[],
                errors=[],
                zh_hints_map={},
                bulk_text="",
            ),
        ),
    ):
        planned = client.post(f"/api/v1/image-sessions/{sid}/plan")
    assert planned.status_code == 200, planned.text
    assert planned.json()["status"] == "planned"
    assert planned.json()["plan"] is not None

    patched = client.patch(
        f"/api/v1/image-sessions/{sid}",
        json={"template_inputs_map": {"usage": {"headline": "EDITED_COPY"}}},
    )
    assert patched.status_code == 200
    assert patched.json()["template_inputs_map"]["usage"]["headline"] == "EDITED_COPY"

    with patch(
        "backend.app.steps.image.session_flow.ProductImageWorkflow.generate_images"
    ) as gen:
        gen.return_value = ([], [], [], 0, [])
        res = client.post(
            f"/api/v1/image-sessions/{sid}/generate",
            json={"dry_run": True, "preview": True},
        )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["dry_run"] is True
    assert payload["job_id"]
    assert payload["session"]["template_inputs_map"]["usage"]["headline"] == "EDITED_COPY"
    # dry_run must not call generate_images
    gen.assert_not_called()

    # Real (non-dry) path must pass the edited inputs into domain request
    with patch(
        "backend.app.steps.image.session_flow.ProductImageWorkflow.generate_images"
    ) as gen2:
        gen2.return_value = ([], [], [], 0, [])
        res2 = client.post(
            f"/api/v1/image-sessions/{sid}/generate?async_mode=false",
            json={"dry_run": False, "preview": True},
        )
    assert res2.status_code == 200, res2.text
    gen2.assert_called_once()
    kwargs = gen2.call_args.kwargs
    assert kwargs["request"].template_inputs_map["usage"]["headline"] == "EDITED_COPY"
    assert isinstance(kwargs["planning_result"], CreativePlanningResult)


def test_listing_routes_removed():
    init_db()
    client = TestClient(app)
    res = client.post(
        "/api/v1/pipelines/listing-draft/run",
        json={"product_name": "x"},
    )
    assert res.status_code == 404
