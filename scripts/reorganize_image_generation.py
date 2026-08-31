"""Finish image_generation reorg: remove duplicate root modules, rewrite imports."""

from __future__ import annotations

import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
IG = REPO / "backend" / "app" / "domain" / "image_generation"

MOVE_MAP: dict[str, str] = {
    "workflow": "",
    "product_image_pipeline": "",
    "dto": "",
    "planner": "",
    "plan_variants": "",
    "prompt_agent": "prompt",
    "prompt_translator": "prompt",
    "product_scale": "prompt",
    "forbidden_elements": "prompt",
    "dimension_annotation_rules": "prompt",
    "human_revision": "prompt",
    "creative_planning_tool": "planning",
    "product_analysis_tool": "planning",
    "style_analysis_tool": "planning",
    "layout_reference_tool": "planning",
    "parallel_vision": "planning",
    "plan_description_format": "planning",
    "product_identity": "planning",
    "planner_session_store": "planning",
    "image_generation_tool": "generation",
    "image_loader": "generation",
    "image_postprocess": "generation",
    "http_image": "generation",
    "reference_image_router": "generation",
    "export_processor": "generation",
    "layout_brief_translator": "layout",
    "layout_composer": "layout",
    "layout_dsl_extractor": "layout",
    "layout_dsl_loader": "layout",
    "layout_prompt_renderer": "layout",
    "layout_regions": "layout",
    "shop_layout_pack_service": "layout",
    "shop_layout_pack_store": "layout",
    "visual_asset_storage": "layout",
    "template_copy": "template",
    "template_copy_hints": "template",
    "template_copy_rules": "template",
    "template_copy_translator": "template",
    "template_form_fill_tool": "template",
    "template_loader": "template",
    "copy_slots": "template",
    "bulk_form_parser": "template",
    "dynamic_form": "template",
    "size_models": "size",
    "size_planner": "size",
    "size_profile_loader": "size",
    "image_size": "size",
    "slot_dimensions": "size",
    "api_size_resolver": "size",
    "provider_capability_loader": "size",
    "style_loader": "style",
    "style_reference_renderer": "style",
    "custom_style_store": "style",
    "palette_from_image": "style",
    "mode_registry": "registry",
    "marketplace_registry": "registry",
    "stage_impact_hints": "registry",
    "json_utils": "utils",
}

BASE = "backend.app.domain.image_generation"


def ensure_packages() -> None:
    for sub in sorted({s for s in MOVE_MAP.values() if s}):
        dest_dir = IG / sub
        dest_dir.mkdir(parents=True, exist_ok=True)
        init = dest_dir / "__init__.py"
        if not init.exists():
            init.write_text(f'"""image_generation.{sub} subpackage."""\n', encoding="utf-8")


def remove_root_duplicates() -> None:
    for stem, sub in MOVE_MAP.items():
        if not sub:
            continue
        root_file = IG / f"{stem}.py"
        sub_file = IG / sub / f"{stem}.py"
        if root_file.exists() and sub_file.exists():
            root_file.unlink()
            print(f"REMOVED duplicate {root_file.relative_to(REPO)}")
        elif root_file.exists() and not sub_file.exists():
            sub_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(root_file), str(sub_file))
            print(f"MOVED {root_file.relative_to(REPO)} -> {sub_file.relative_to(REPO)}")


def rewrite_imports() -> None:
    pairs: list[tuple[str, str]] = []
    for stem in sorted(MOVE_MAP, key=len, reverse=True):
        sub = MOVE_MAP[stem]
        if not sub:
            continue
        pairs.append((f"{BASE}.{stem}", f"{BASE}.{sub}.{stem}"))

    skip_dirs = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache"}
    for path in REPO.rglob("*"):
        if not path.is_file() or path.suffix != ".py":
            continue
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        original = text
        for old, new in pairs:
            text = text.replace(old, new)
        if text != original:
            path.write_text(text, encoding="utf-8")
            print(f"REWROTE {path.relative_to(REPO)}")


def main() -> None:
    ensure_packages()
    remove_root_duplicates()
    rewrite_imports()
    print("Done.")


if __name__ == "__main__":
    main()
