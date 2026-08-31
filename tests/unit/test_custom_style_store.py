"""Unit tests for custom_style_store."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from backend.app.domain.image_generation.style import custom_style_store as store
from backend.app.domain.image_generation.dto import StyleReferenceEditState


@pytest.fixture
def style_roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    styles = tmp_path / "styles"
    images = tmp_path / "images"
    styles.mkdir()
    images.mkdir()

    def _resolve(path: str):
        text = str(path).replace("\\", "/")
        if text.endswith("visual_assets/styles") or text.endswith("visual_assets/styles/"):
            return styles
        if text.endswith("style_references/custom") or text.endswith("style_references/custom/"):
            return images
        return Path(path)

    monkeypatch.setattr(store, "resolve_path", _resolve)
    return styles, images


def _sample_item(**overrides):
    base = {
        "id": "style_abc123",
        "title": "My Style",
        "description": "Clean / Soft / Smooth",
        "base_style_id": "shop_a",
        "edit_state": StyleReferenceEditState(
            title="My Style",
            palette=["#111111", "#222222", "#333333", "#444444", "#555555", "#666666"],
            typography="Clean sans editorial",
            lighting="Bright balanced studio light",
            material="Smooth product-grade surfaces",
            density="rich",
        ).to_dict(),
    }
    base.update(overrides)
    return base


class TestCustomStyleStore:
    def test_save_list_delete(self, style_roots) -> None:
        saved = store.save_custom_style("alice", _sample_item())
        assert saved["id"] == "style_abc123"
        assert Path(saved["image_path"]).exists()

        listed = store.list_custom_styles("alice")
        assert len(listed) == 1
        assert listed[0]["title"] == "My Style"

        assert store.delete_custom_style("alice", "style_abc123") is True
        assert store.list_custom_styles("alice") == []

    def test_operator_isolation(self, style_roots) -> None:
        store.save_custom_style("alice", _sample_item(id="alice_only"))
        store.save_custom_style("bob", _sample_item(id="bob_only", title="Bob Style"))

        alice_ids = {item["id"] for item in store.list_custom_styles("alice")}
        bob_ids = {item["id"] for item in store.list_custom_styles("bob")}
        assert alice_ids == {"alice_only"}
        assert bob_ids == {"bob_only"}

    def test_upsert_updates_existing(self, style_roots) -> None:
        store.save_custom_style("alice", _sample_item(id="shared", title="V1"))
        store.upsert_custom_styles(
            "alice",
            [_sample_item(id="shared", title="V2"), _sample_item(id="new_one", title="New")],
        )
        listed = {item["id"]: item for item in store.list_custom_styles("alice")}
        assert listed["shared"]["title"] == "V2"
        assert "new_one" in listed

    def test_rebuild_missing_image(self, style_roots) -> None:
        saved = store.save_custom_style("alice", _sample_item(id="needs_img"))
        image_path = Path(saved["image_path"])
        image_path.unlink()
        assert not image_path.exists()

        repaired = store.rebuild_missing_style_image("alice", saved)
        assert Path(repaired["image_path"]).exists()

    def test_list_rebuilds_missing_image_from_yaml(self, style_roots) -> None:
        styles_root, _ = style_roots
        op_dir = styles_root / "alice"
        op_dir.mkdir(parents=True)
        item = _sample_item(id="from_yaml", image_path="/nonexistent/path.png")
        (op_dir / "from_yaml.yaml").write_text(
            yaml.dump(item, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        listed = store.list_custom_styles("alice")
        assert len(listed) == 1
        assert Path(listed[0]["image_path"]).exists()
