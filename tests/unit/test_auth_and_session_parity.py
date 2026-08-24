"""Auth + session list/delete/reset parity smoke tests."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.repositories.db import init_db


def test_auth_login_and_models():
    init_db()
    client = TestClient(app)
    with patch("backend.app.api.routes_auth.load_shared_password", return_value="secret"):
        with patch("backend.app.domain.shared.auth.load_shared_password", return_value="secret"):
            bad = client.post("/api/v1/auth/login", json={"operator_id": "op1", "password": "x"})
            assert bad.status_code == 401
            ok = client.post(
                "/api/v1/auth/login",
                json={"operator_id": "op1", "password": "secret"},
            )
            assert ok.status_code == 200, ok.text
            assert ok.json()["operator_id"] == "op1"
    models = client.get("/api/v1/auth/models")
    assert models.status_code == 200


def test_session_list_delete_reset():
    init_db()
    client = TestClient(app)
    op = "parity_op"
    created = client.post(
        "/api/v1/image-sessions/",
        json={"product_name": "Parity Mug", "operator_id": op},
    )
    assert created.status_code == 200, created.text
    sid = created.json()["id"]

    listed = client.get(f"/api/v1/image-sessions?operator_id={op}")
    assert listed.status_code == 200
    assert any(i["id"] == sid for i in listed.json())

    reset = client.post(f"/api/v1/image-sessions/{sid}/reset?operator_id={op}")
    assert reset.status_code == 200
    assert reset.json()["status"] == "draft"

    deleted = client.delete(f"/api/v1/image-sessions/{sid}?operator_id={op}")
    assert deleted.status_code == 200
    listed2 = client.get(f"/api/v1/image-sessions?operator_id={op}")
    assert all(i["id"] != sid for i in listed2.json())


def test_catalog_and_layout_routes_exist():
    init_db()
    client = TestClient(app)
    assert client.get("/api/v1/marketplaces").status_code == 200
    assert client.get("/api/v1/styles").status_code == 200
    assert client.get("/api/v1/size-profiles").status_code == 200
    assert client.get("/api/v1/hints").status_code == 200
    assert client.get("/api/v1/layout-assets?operator_id=api").status_code == 200
