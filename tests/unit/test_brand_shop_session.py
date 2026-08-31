"""Brand palette + shop layout session wiring tests."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.app.domain.image_generation.dto import StyleReferenceEditState
from backend.app.domain.image_generation.style.palette_from_image import BrandUiPaletteExtraction
from backend.app.main import app
from backend.app.repositories.db import init_db
from backend.app.steps.image.session_flow import _build_domain_request


def _client() -> TestClient:
    init_db()
    return TestClient(app)


def test_build_domain_request_includes_style_edit_state():
    req = {
        "product_name": "Mug",
        "style_edit_state": {
            "source_image_path": "/tmp/brand.png",
            "palette": ["#111111", "#ffffff"],
            "extraction_source": "local",
        },
        "selected_shop_id": "shop_demo",
    }
    domain = _build_domain_request(req, {})
    assert domain.style_edit_state["source_image_path"] == "/tmp/brand.png"
    assert domain.selected_shop_id == "shop_demo"


def test_brand_palette_endpoint_writes_session(tmp_path: Path):
    client = _client()
    created = client.post(
        "/api/v1/image-sessions/",
        json={"product_name": "Brand Mug", "generation_mode": "main_image"},
    )
    assert created.status_code == 200, created.text
    sid = created.json()["id"]

    img = tmp_path / "brand.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    extraction = BrandUiPaletteExtraction(
        background="#ffffff",
        text_colors=["#111111"],
        component_colors=["#0f766e"],
        palette=["#ffffff", "#111111", "#0f766e"],
        typography="sans",
        extraction_source="local",
        source_image_path=str(img),
    )
    # ensure to_edit_state works
    assert isinstance(extraction.to_edit_state(), StyleReferenceEditState)

    with patch(
        "backend.app.steps.image.session_flow.extract_brand_ui_palette",
        return_value=extraction,
    ):
        res = client.post(
            f"/api/v1/image-sessions/{sid}/brand-palette",
            json={"image_path": str(img)},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["brand_palette"]["ready"] is True
    assert body["style_edit_state"]["source_image_path"] == str(img)
    assert str(img) in body["request"]["style_reference_images"]


def test_shop_layouts_slots_and_create_list():
    client = _client()
    slots = client.get("/api/v1/shop-layouts/slots", params={"generation_mode": "main_image"})
    assert slots.status_code == 200, slots.text
    payload = slots.json()
    assert payload["required_count"] >= 1
    assert len(payload["slots"]) == payload["required_count"]

    created = client.post(
        "/api/v1/shop-layouts/",
        json={"display_name": f"Test Shop Pack {uuid4().hex[:8]}"},
    )
    assert created.status_code == 200, created.text
    shop_id = created.json()["shop_id"]
    assert shop_id

    listed = client.get("/api/v1/shop-layouts", params={"generation_mode": "main_image"})
    assert listed.status_code == 200
    ids = {row["shop_id"] for row in listed.json()}
    assert shop_id in ids


def test_shop_ingest_calls_service():
    client = _client()
    created = client.post(
        "/api/v1/shop-layouts/",
        json={"display_name": f"Ingest Shop {uuid4().hex[:8]}"},
    )
    shop_id = created.json()["shop_id"]

    fake_pack = MagicMock()
    fake_pack.shop_id = shop_id
    fake_pack.display_name = "Ingest Shop"
    fake_pack.to_dict.return_value = {
        "shop_id": shop_id,
        "display_name": "Ingest Shop",
        "operator_id": "api",
        "packs": {"main_image": {"white_bg": "a1"}},
        "created_at": "",
        "updated_at": "",
    }

    with (
        patch(
            "backend.app.api.routes_shop_layouts.ShopLayoutPackService.ingest_ordered_templates",
            return_value=fake_pack,
        ),
        patch(
            "backend.app.api.routes_shop_layouts.ShopLayoutPackService.has_complete_pack",
            return_value=True,
        ),
    ):
        res = client.post(
            f"/api/v1/shop-layouts/{shop_id}/ingest",
            json={
                "generation_mode": "main_image",
                "image_paths": ["/tmp/1.png", "/tmp/2.png"],
            },
        )
    assert res.status_code == 200, res.text
    assert res.json()["complete_for_mode"] is True
