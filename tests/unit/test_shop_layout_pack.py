"""Unit tests for shop layout pack store/service."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from backend.app.domain.image_generation.dto import LayoutAsset
from backend.app.domain.image_generation.registry.mode_registry import (
    APLUS_IMAGE_TYPES,
    layout_pack_image_types_for_mode,
)
from backend.app.domain.image_generation.layout.shop_layout_pack_service import (
    ShopLayoutPackService,
    expand_selected_shop_layout,
)
from backend.app.domain.image_generation.layout.shop_layout_pack_store import (
    ShopLayoutPackStore,
    is_pack_complete,
    missing_image_types,
    normalize_shop_id,
)
from backend.app.domain.image_generation.layout.visual_asset_storage import VisualAssetStorage


def _fake_extract_from_images(image_paths, display_name="", image_types=None, tags=None):
    image_type = (image_types or ["white_bg"])[0]
    return LayoutAsset(
        asset_id=f"user_{image_type}_{Path(image_paths[0]).stem}",
        display_name=display_name or image_type,
        source="user",
        image_types=[image_type],
        tags=list(tags or []),
        reference_images=list(image_paths),
        rules={
            "canvas": {"orientation": "landscape"},
            "regions": [
                {
                    "id": "product_main",
                    "role": "product",
                    "bbox": {"x": 10, "y": 10, "w": 40, "h": 70},
                }
            ],
        },
        prompt_fragment="Product left 40%.",
        prompt_fragment_zh="版式：产品居左约40%",
    )


@pytest.fixture
def pack_env(tmp_path: Path):
    db_path = str(tmp_path / "visual_asset_index.db")
    store = ShopLayoutPackStore(operator_id="alice", db_path=db_path)
    assets = VisualAssetStorage(
        operator_id="alice",
        db_path=db_path,
        images_root=str(tmp_path / "images" / "alice"),
        layouts_root=str(tmp_path / "layouts" / "alice"),
    )
    extractor = MagicMock()
    extractor.extract_from_images.side_effect = _fake_extract_from_images
    service = ShopLayoutPackService(
        operator_id="alice",
        pack_store=store,
        asset_storage=assets,
        extractor=extractor,
        db_path=db_path,
    )
    return store, assets, service, tmp_path


def test_normalize_shop_id() -> None:
    assert normalize_shop_id("店铺A").startswith("shop_")
    assert normalize_shop_id("Shop_A") == "shop_a"


def test_create_list_get_pack(pack_env) -> None:
    store, _, service, _ = pack_env
    pack = service.create_shop("店铺A")
    assert pack.shop_id
    assert pack.display_name == "店铺A"
    listed = store.list_packs()
    assert len(listed) == 1
    loaded = store.get_pack(pack.shop_id)
    assert loaded.display_name == "店铺A"


def test_is_pack_complete_main_and_aplus() -> None:
    main_types = layout_pack_image_types_for_mode("main_image")
    assert len(main_types) == 8
    assert "product_purpose" in main_types
    mapping = {t: f"user_{t}" for t in main_types}
    assert is_pack_complete(mapping, "main_image")
    # Missing product_purpose must be incomplete
    without_purpose = {t: f"user_{t}" for t in main_types if t != "product_purpose"}
    assert not is_pack_complete(without_purpose, "main_image")
    assert missing_image_types(without_purpose, "main_image") == ["product_purpose"]
    assert not is_pack_complete({main_types[0]: "x"}, "main_image")
    assert missing_image_types({main_types[0]: "x"}, "main_image") == list(main_types[1:])
    aplus_mapping = {t: f"user_{t}" for t in APLUS_IMAGE_TYPES}
    assert is_pack_complete(aplus_mapping, "aplus")


def test_ingest_ordered_templates_binds_by_order(pack_env) -> None:
    _, assets, service, tmp_path = pack_env
    pack = service.create_shop("店铺B")
    image_types = list(layout_pack_image_types_for_mode("main_image"))
    paths = []
    for index, _ in enumerate(image_types):
        path = tmp_path / f"tpl_{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        paths.append(str(path))

    updated = service.ingest_ordered_templates(pack.shop_id, "main_image", paths)
    mapping = updated.packs["main_image"]
    assert is_pack_complete(mapping, "main_image")
    assert "product_purpose" in mapping
    assert set(mapping.keys()) == set(image_types)
    assert service.extractor.extract_from_images.call_count == len(image_types)
    for image_type in image_types:
        asset_id = mapping[image_type]
        assert asset_id.startswith("user_")
        asset = assets.get_layout_asset(asset_id)
        assert asset.reference_images
        assert (asset.prompt_fragment or "").strip()
        assert (asset.prompt_fragment_zh or "").strip()
        assert asset.rules.get("regions")
        assert any(r.get("role") == "product" for r in asset.rules["regions"])

    resolved = service.resolve_mapping(pack.shop_id, "main_image")
    assert resolved == mapping


def test_ingest_wrong_count_raises(pack_env) -> None:
    _, _, service, tmp_path = pack_env
    pack = service.create_shop("店铺C")
    path = tmp_path / "only_one.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    with pytest.raises(ValueError, match="恰好 8 张"):
        service.ingest_ordered_templates(pack.shop_id, "main_image", [str(path)])


def test_ingest_rollback_on_failure(pack_env, tmp_path: Path) -> None:
    store, assets, service, _ = pack_env
    pack_types = layout_pack_image_types_for_mode("main_image")
    pack = service.create_shop("店铺D")
    paths = []
    for index in range(len(pack_types)):
        path = tmp_path / f"fail_{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        paths.append(str(path))

    call_count = {"n": 0}
    original_save = assets.save_layout_asset

    def flaky_save(asset, image_bytes=None, image_index=0):
        call_count["n"] += 1
        if call_count["n"] == 4:
            raise RuntimeError("save failed")
        return original_save(asset, image_bytes=image_bytes, image_index=image_index)

    with patch.object(assets, "save_layout_asset", side_effect=flaky_save):
        with pytest.raises(RuntimeError, match="save failed"):
            service.ingest_ordered_templates(pack.shop_id, "main_image", paths)
    reloaded = store.get_pack(pack.shop_id)
    assert not reloaded.packs.get("main_image")
    assert assets.list_layout_assets(tags=[f"shop:{pack.shop_id}"]) == []


def test_expand_selected_shop_layout_requires_complete(pack_env) -> None:
    store, _, service, tmp_path = pack_env
    pack = service.create_shop("店铺E")
    with pytest.raises(ValueError, match="不完整|请先上传"):
        expand_selected_shop_layout(
            selected_shop_id=pack.shop_id,
            generation_mode="main_image",
            operator_id="alice",
            require_complete=True,
            db_path=str(tmp_path / "visual_asset_index.db"),
        )

    image_types = list(layout_pack_image_types_for_mode("main_image"))
    paths = []
    for index in range(len(image_types)):
        path = tmp_path / f"ok_{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        paths.append(str(path))
    service.ingest_ordered_templates(pack.shop_id, "main_image", paths)
    mapping = expand_selected_shop_layout(
        selected_shop_id=pack.shop_id,
        generation_mode="main_image",
        operator_id="alice",
        require_complete=True,
        db_path=str(tmp_path / "visual_asset_index.db"),
    )
    assert is_pack_complete(mapping, "main_image")
    assert "product_purpose" in mapping


def test_expand_without_shop_requires_complete_by_type(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="请先上传"):
        expand_selected_shop_layout(
            selected_shop_id="",
            generation_mode="main_image",
            operator_id="alice",
            selected_layout_assets_by_type={"white_bg": "user_x"},
            require_complete=True,
            db_path=str(tmp_path / "x.db"),
        )


def test_delete_shop_cascades_assets(pack_env) -> None:
    _, assets, service, tmp_path = pack_env
    pack = service.create_shop("店铺F")
    pack_count = len(layout_pack_image_types_for_mode("main_image"))
    paths = []
    for index in range(pack_count):
        path = tmp_path / f"del_{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        paths.append(str(path))
    service.ingest_ordered_templates(pack.shop_id, "main_image", paths)
    assert service.delete_shop(pack.shop_id) is True
    with pytest.raises(KeyError):
        service.get_shop(pack.shop_id)
    assert assets.list_layout_assets(tags=[f"shop:{pack.shop_id}"]) == []


def test_creative_planning_requires_complete_mapping(monkeypatch) -> None:
    from backend.app.domain.image_generation.planning.creative_planning_tool import CreativePlanningTool
    from backend.app.domain.image_generation.dto import ProductInfo

    tool = CreativePlanningTool()
    with pytest.raises(ValueError, match="请先上传"):
        tool.run(
            ProductInfo(product_name="demo"),
            selected_layout_assets_by_type={"white_bg": "missing"},
            generation_mode="main_image",
        )


def test_creative_planning_injects_layout_briefs_into_description(pack_env, monkeypatch) -> None:
    """Complete pack with fragments fills layout_reference and merges into 【主体位置】."""
    from unittest.mock import MagicMock

    from backend.app.domain.image_generation.planning.creative_planning_tool import CreativePlanningTool
    from backend.app.domain.image_generation.dto import (
        ImagePlanItem,
        ProductAnalysis,
        ProductInfo,
    )

    _, assets, service, tmp_path = pack_env
    monkeypatch.setattr(
        "backend.app.domain.image_generation.layout.layout_dsl_loader.user_layouts_root",
        lambda operator_id: Path(assets.layouts_root),
    )
    monkeypatch.setattr(
        "backend.app.domain.image_generation.layout.layout_dsl_loader.user_images_root",
        lambda operator_id: Path(assets.images_root),
    )
    pack = service.create_shop("店铺Plan")
    image_types = list(layout_pack_image_types_for_mode("main_image"))
    paths = []
    for index, _ in enumerate(image_types):
        path = tmp_path / f"plan_{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        paths.append(str(path))
    service.ingest_ordered_templates(pack.shop_id, "main_image", paths)
    mapping = service.resolve_mapping(pack.shop_id, "main_image")

    original_desc = (
        "【主体位置】\nLLM 自拟构图\n\n【产品展示角度】\n正面\n\n"
        "【背景元素】\n干净背景\n\n【氛围】\n明亮\n\n【人物】\n无"
    )
    mock_analysis = MagicMock()
    mock_analysis._generation_mode = "main_image"
    mock_analysis.run.return_value = (
        ProductAnalysis(category="c", material="m", benefit="b"),
        ["buyer"],
        ["home"],
        [
            ImagePlanItem(
                image_type="white_bg",
                persona="buyer",
                scene="home",
                description=original_desc,
            )
        ],
        "identity",
    )
    mock_analysis._ensure_multi_panel_descriptions.side_effect = (
        lambda plan, *_a, **_k: plan
    )
    mock_analysis._ensure_copy_slot_annotations.side_effect = (
        lambda plan, *_a, **_k: plan
    )
    tool = CreativePlanningTool(product_analysis=mock_analysis)
    result = tool.run(
        ProductInfo(product_name="demo"),
        selected_layout_assets_by_type=mapping,
        generation_mode="main_image",
        operator_id="alice",
    )
    mock_analysis.run.assert_called_once()
    briefs = mock_analysis.run.call_args.kwargs.get("layout_reference_by_type") or {}
    assert briefs.get("white_bg")
    white_slot = briefs["white_bg"]
    assert isinstance(white_slot, dict)
    brief_zh = white_slot["layout_brief_zh"]
    assert "模板描述" in brief_zh
    assert "模板分区" in brief_zh
    assert "x=" in brief_zh or "product_main" in brief_zh
    assert "photo_panel_count" in white_slot
    assert white_slot["photo_panel_count"] >= 1
    assert "【主体位置】" in result.image_plan[0].description
    assert "LLM 自拟构图" in result.image_plan[0].description
    assert "【产品展示角度】" in result.image_plan[0].description
    for image_type, ref in result.layout_reference_by_type.items():
        assert image_type in mapping
        assert ref.source_asset_ids == [mapping[image_type]]
        assert "模板描述" in (ref.layout_reference_brief_zh or "")
        assert "模板分区" in (ref.layout_reference_brief_zh or "")
        assert ref.photo_panel_count >= 0
