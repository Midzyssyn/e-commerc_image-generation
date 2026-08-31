"""Session-backed plan → fill copy → generate_images (no re-plan on generate)."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Optional

from backend.app.domain.image_generation.template.bulk_form_parser import build_slot_form_contexts
from backend.app.domain.image_generation.dto import (
    CreativePlanningResult,
    HumanRevision,
    ProductImageRequest,
    SizeProfile,
    StyleReferenceEditState,
)
from backend.app.domain.image_generation.template.dynamic_form import validate_inputs
from backend.app.domain.image_generation.prompt.human_revision import merge_slot_and_variant_notes
from backend.app.domain.image_generation.style.palette_from_image import (
    EXTRACTION_SOURCE_LOCAL,
    EXTRACTION_SOURCE_VISION,
    extract_brand_ui_palette,
)
from backend.app.domain.image_generation.planning.planner_session_store import (
    create_planner_session_id,
    delete_planner_session,
    get_planner_session,
    list_planner_sessions,
    save_planner_session,
    update_planner_session,
)
from backend.app.domain.image_generation.prompt.prompt_agent import PromptAgent
from backend.app.domain.image_generation.prompt.prompt_translator import PromptTranslator
from backend.app.domain.image_generation.style.style_loader import get_style, has_uploaded_brand_palette
from backend.app.domain.image_generation.style.style_reference_renderer import (
    build_edit_state_from_style_config,
    ensure_style_reference_path,
    sanitize_style_reference_edit_state,
)
from backend.app.domain.image_generation.template.template_form_fill_tool import TemplateFormFillTool
from backend.app.domain.image_generation.workflow import ProductImageWorkflow
from backend.app.domain.shared.settings import load_settings
from backend.app.lib.media_urls import path_to_media_url
from backend.app.schemas.common import StageResult
from backend.app.schemas.image_session import (
    BrandPaletteSummary,
    FormFieldSchema,
    FormSchemaResponse,
    FormSlotSchema,
    GeneratedImageItem,
    ImageSessionCreateRequest,
    ImageSessionGenerateRequest,
    ImageSessionPatchRequest,
    ImageSessionResponse,
    ImageSessionSummary,
    RevisionActionRequest,
    RevisionPatchRequest,
)

logger = logging.getLogger(__name__)

DEFAULT_OPERATOR = "api"

_CORE_INVALIDATE_KEYS = {
    "product_name",
    "generation_mode",
    "marketplace_site_id",
    "product_detail_images",
    "product_composition_images",
    "style_reference_images",
    "selected_shop_id",
    "selected_style_ids",
    "selected_layout_assets_by_type",
    "style_edit_state",
    "size_profiles",
}


def _workflow() -> ProductImageWorkflow:
    return ProductImageWorkflow(settings=load_settings())


def _request_dict(body: ImageSessionCreateRequest | dict[str, Any]) -> dict[str, Any]:
    if isinstance(body, ImageSessionCreateRequest):
        data = body.model_dump()
    else:
        data = dict(body)
    return {
        "product_name": str(data.get("product_name") or "").strip(),
        "product_brief": str(data.get("product_brief") or "").strip(),
        "generation_mode": str(data.get("generation_mode") or "main_image").strip() or "main_image",
        "marketplace_site_id": str(data.get("marketplace_site_id") or "amazon_us").strip()
        or "amazon_us",
        "forbidden_elements": (str(data.get("forbidden_elements") or "").strip() or None),
        "product_detail_images": [str(p) for p in (data.get("product_detail_images") or []) if str(p).strip()],
        "product_composition_images": [
            str(p) for p in (data.get("product_composition_images") or []) if str(p).strip()
        ],
        "style_reference_images": [
            str(p) for p in (data.get("style_reference_images") or []) if str(p).strip()
        ],
        "style_edit_state": dict(data.get("style_edit_state") or {}),
        "selected_style_ids": [str(s) for s in (data.get("selected_style_ids") or []) if str(s).strip()],
        "selected_layout_assets_by_type": {
            str(k): str(v)
            for k, v in dict(data.get("selected_layout_assets_by_type") or {}).items()
            if str(k).strip() and str(v).strip()
        },
        "selected_shop_id": str(data.get("selected_shop_id") or "").strip(),
        "human_revision": dict(data.get("human_revision") or {}),
        "size_profiles": list(data.get("size_profiles") or []),
        "selected_image_types": [str(t) for t in (data.get("selected_image_types") or []) if str(t).strip()],
        "operator_id": str(data.get("operator_id") or DEFAULT_OPERATOR).strip() or DEFAULT_OPERATOR,
        "template_overrides": dict(data.get("template_overrides") or {}),
    }


def _parse_size_profiles(raw: Any) -> list[SizeProfile]:
    out: list[SizeProfile] = []
    for item in raw or []:
        if isinstance(item, SizeProfile):
            out.append(item)
        elif isinstance(item, dict):
            out.append(SizeProfile.from_dict(item))
    return out


def _empty_snapshot(req: dict[str, Any], session_id: str) -> dict[str, Any]:
    title = f"Workbench · {req['product_name'][:40]}"
    return {
        "id": session_id,
        "title": title,
        "mode": req["generation_mode"],
        "status": "draft",
        "request": req,
        "plan": None,
        "template_inputs_map": {},
        "template_overrides": dict(req.get("template_overrides") or {}),
        "template_copy_zh_hints_map": {},
        "style_edit_state": dict(req.get("style_edit_state") or {}),
        "selected_style_ids": list(req.get("selected_style_ids") or []),
        "selected_layout_assets_by_type": dict(req.get("selected_layout_assets_by_type") or {}),
        "selected_shop_id": str(req.get("selected_shop_id") or ""),
        "human_revision": dict(req.get("human_revision") or {}),
        "fill_warnings": [],
        "fill_errors": [],
        "last_job_id": None,
        "generated": [],
        "prompts": [],
        "error": None,
        "mode_state": {},
    }


def _sync_mode_state(snapshot: dict[str, Any]) -> dict[str, Any]:
    snap = dict(snapshot)
    req = dict(snap.get("request") or {})
    inputs = dict(snap.get("template_inputs_map") or {})
    overrides = dict(snap.get("template_overrides") or {})
    plan = snap.get("plan")
    human_revision = dict(snap.get("human_revision") or req.get("human_revision") or {})
    layout_by_type = dict(
        snap.get("selected_layout_assets_by_type")
        or req.get("selected_layout_assets_by_type")
        or {}
    )
    style_ids = list(snap.get("selected_style_ids") or req.get("selected_style_ids") or [])
    style_state = dict(req.get("style_edit_state") or snap.get("style_edit_state") or {})

    # Keep top-level snapshot fields aligned with Dashboard contract
    snap["style_edit_state"] = style_state
    snap["selected_style_ids"] = style_ids
    snap["selected_layout_assets_by_type"] = layout_by_type
    snap["selected_shop_id"] = str(req.get("selected_shop_id") or "")
    snap["human_revision"] = human_revision
    req["style_edit_state"] = style_state
    req["selected_style_ids"] = style_ids
    req["selected_layout_assets_by_type"] = layout_by_type
    req["human_revision"] = human_revision
    snap["request"] = req

    mode_state = dict(snap.get("mode_state") or {})
    mode_state["product_image_request"] = {
        "product_name": req.get("product_name"),
        "product_brief": req.get("product_brief"),
        "product_detail_images": list(req.get("product_detail_images") or []),
        "product_composition_images": list(req.get("product_composition_images") or []),
        "style_reference_images": list(req.get("style_reference_images") or []),
        "style_edit_state": style_state,
        "selected_style_ids": style_ids,
        "selected_layout_assets_by_type": layout_by_type,
        "generation_mode": req.get("generation_mode"),
        "marketplace_site_id": req.get("marketplace_site_id"),
        "forbidden_elements": req.get("forbidden_elements"),
        "selected_shop_id": req.get("selected_shop_id"),
        "operator_id": req.get("operator_id"),
        "template_overrides": overrides,
        "template_inputs_map": inputs,
        "size_profiles": list(req.get("size_profiles") or []),
        "human_revision": human_revision,
        "selected_image_types": list(req.get("selected_image_types") or []),
    }
    mode_state["product_image_plan"] = plan
    mode_state["product_image_generated"] = list(snap.get("generated") or [])
    mode_state["template_inputs_map"] = inputs
    mode_state["human_revision"] = human_revision
    snap["mode_state"] = mode_state
    snap["mode"] = str(req.get("generation_mode") or snap.get("mode") or "main_image")
    if req.get("product_name"):
        snap["title"] = f"Workbench · {str(req['product_name'])[:40]}"
    return snap


def _generated_items(raw: list[Any] | None) -> list[GeneratedImageItem]:
    items: list[GeneratedImageItem] = []
    for entry in raw or []:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get("path") or "").strip()
        if not path:
            continue
        items.append(
            GeneratedImageItem(
                path=path,
                image_type=entry.get("image_type"),
                variant_index=entry.get("variant_index"),
                media_url=entry.get("media_url") or path_to_media_url(path),
            )
        )
    return items


def _brand_summary(
    style_edit_state: dict[str, Any] | None,
    *,
    rendered_ref: str = "",
) -> BrandPaletteSummary:
    state = StyleReferenceEditState.from_dict(style_edit_state or {})
    source = str(state.source_image_path or "")
    extraction = str(state.extraction_source or "")
    vision_used = extraction == EXTRACTION_SOURCE_VISION
    warning = None
    if has_uploaded_brand_palette(state) and extraction == EXTRACTION_SOURCE_LOCAL:
        warning = "未走视觉模型：本次为本地色块聚类回退（local_fallback），请检查 vision_llm 配置后重新上传提色。"
    elif has_uploaded_brand_palette(state) and not extraction:
        warning = "提色来源未知；建议重新上传成品图以触发视觉分析。"
    ref = (rendered_ref or "").strip()
    return BrandPaletteSummary(
        ready=has_uploaded_brand_palette(state),
        source_image_path=source,
        source_media_url=path_to_media_url(source) if source else None,
        palette=[str(c) for c in (state.palette or [])],
        palette_count=len(state.palette or []),
        background=str(state.background or ""),
        text_colors=[str(c) for c in (state.text_colors or [])],
        component_colors=[str(c) for c in (state.component_colors or [])],
        typography=str(state.typography or ""),
        extraction_source=extraction,
        vision_used=vision_used,
        warning=warning,
        rendered_style_ref_path=ref,
        rendered_style_ref_url=path_to_media_url(ref) if ref else None,
    )


def _style_digest(req: dict[str, Any], style_state: dict[str, Any]) -> str:
    payload = {
        "selected_style_ids": list(req.get("selected_style_ids") or []),
        "palette": list(style_state.get("palette") or []),
        "source_image_path": str(style_state.get("source_image_path") or ""),
        "extraction_source": str(style_state.get("extraction_source") or ""),
        "background": str(style_state.get("background") or ""),
        "typography": str(style_state.get("typography") or ""),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _layout_digest(req: dict[str, Any], snap: dict[str, Any]) -> str:
    shop = str(snap.get("selected_shop_id") or req.get("selected_shop_id") or "")
    by_type = dict(
        snap.get("selected_layout_assets_by_type")
        or req.get("selected_layout_assets_by_type")
        or {}
    )
    payload = {"shop": shop, "by_type": {k: by_type[k] for k in sorted(by_type)}}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def snapshot_to_response(record_id: str, snapshot: dict[str, Any], *, operator_id: str) -> ImageSessionResponse:
    req = dict(snapshot.get("request") or {})
    style_state = dict(req.get("style_edit_state") or snapshot.get("style_edit_state") or {})
    rendered = ""
    refs = list(req.get("style_reference_images") or [])
    if refs:
        # Prefer rendered board under style_references when present
        for p in refs:
            if "style_references" in str(p).replace("\\", "/"):
                rendered = str(p)
                break
        if not rendered:
            rendered = str(refs[0])
    return ImageSessionResponse(
        id=record_id,
        title=str(snapshot.get("title") or "Workbench"),
        mode=str(snapshot.get("mode") or "main_image"),
        status=str(snapshot.get("status") or "draft"),
        created_at=str(snapshot.get("created_at") or ""),
        updated_at=str(snapshot.get("updated_at") or ""),
        operator_id=operator_id,
        request=req,
        plan=snapshot.get("plan") if isinstance(snapshot.get("plan"), dict) else None,
        template_inputs_map=dict(snapshot.get("template_inputs_map") or {}),
        template_overrides=dict(snapshot.get("template_overrides") or {}),
        template_copy_zh_hints_map=dict(snapshot.get("template_copy_zh_hints_map") or {}),
        style_edit_state=style_state,
        brand_palette=_brand_summary(style_state, rendered_ref=rendered),
        selected_shop_id=str(
            snapshot.get("selected_shop_id") or req.get("selected_shop_id") or ""
        ),
        selected_layout_assets_by_type=dict(
            snapshot.get("selected_layout_assets_by_type")
            or req.get("selected_layout_assets_by_type")
            or {}
        ),
        human_revision=dict(snapshot.get("human_revision") or req.get("human_revision") or {}),
        fill_warnings=list(snapshot.get("fill_warnings") or []),
        fill_errors=list(snapshot.get("fill_errors") or []),
        last_job_id=snapshot.get("last_job_id"),
        generated=_generated_items(snapshot.get("generated")),
        prompts=list(snapshot.get("prompts") or []),
        error=snapshot.get("error"),
        plan_generated_style_digest=str(snapshot.get("plan_generated_style_digest") or ""),
        plan_generated_marketplace_site_id=str(
            snapshot.get("plan_generated_marketplace_site_id") or ""
        ),
        plan_generated_layout_digest=str(snapshot.get("plan_generated_layout_digest") or ""),
        plan_generated_selected_shop_id=str(
            snapshot.get("plan_generated_selected_shop_id") or ""
        ),
        plan_generated_layout_by_type=dict(
            snapshot.get("plan_generated_layout_by_type") or {}
        ),
        plan_generated_selected_style_ids=[
            str(x) for x in (snapshot.get("plan_generated_selected_style_ids") or [])
        ],
        plan_generated_style_source_path=str(
            snapshot.get("plan_generated_style_source_path") or ""
        ),
    )


def _load(session_id: str, operator_id: str = DEFAULT_OPERATOR):
    record = get_planner_session(session_id, operator_id=operator_id)
    if record is None:
        raise KeyError(f"Image session not found: {session_id}")
    return record


def create_session(body: ImageSessionCreateRequest) -> ImageSessionResponse:
    req = _request_dict(body)
    if not req["product_name"]:
        raise ValueError("product_name is required")
    session_id = create_planner_session_id()
    snapshot = _sync_mode_state(_empty_snapshot(req, session_id))
    record = save_planner_session(snapshot, operator_id=req["operator_id"])
    return snapshot_to_response(record.id, record.snapshot, operator_id=record.operator_id)


def get_session(session_id: str, operator_id: str = DEFAULT_OPERATOR) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    return snapshot_to_response(record.id, record.snapshot, operator_id=record.operator_id)


def list_sessions(operator_id: str = DEFAULT_OPERATOR, limit: int = 50) -> list[ImageSessionSummary]:
    records = list_planner_sessions(operator_id=operator_id, limit=limit)
    out: list[ImageSessionSummary] = []
    for rec in records:
        snap = rec.snapshot or {}
        req = dict(snap.get("request") or {})
        thumb = ""
        for g in snap.get("generated") or []:
            if isinstance(g, dict) and g.get("media_url"):
                thumb = str(g.get("media_url"))
                break
            if isinstance(g, dict) and g.get("path"):
                thumb = path_to_media_url(str(g.get("path"))) or ""
                if thumb:
                    break
        out.append(
            ImageSessionSummary(
                id=rec.id,
                title=rec.title or str(snap.get("title") or "Workbench"),
                mode=rec.mode or str(snap.get("mode") or "main_image"),
                status=str(snap.get("status") or "draft"),
                created_at=rec.created_at,
                updated_at=rec.updated_at,
                operator_id=rec.operator_id,
                product_name=str(req.get("product_name") or ""),
                thumbnail_url=thumb or None,
            )
        )
    return out


def delete_session(session_id: str, operator_id: str = DEFAULT_OPERATOR) -> None:
    delete_planner_session(session_id, operator_id=operator_id)


def reset_session(session_id: str, operator_id: str = DEFAULT_OPERATOR) -> ImageSessionResponse:
    """Clear plan/generated/copy while keeping product/config request fields."""
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    snap["plan"] = None
    snap["template_inputs_map"] = {}
    snap["template_copy_zh_hints_map"] = {}
    snap["generated"] = []
    snap["prompts"] = []
    snap["fill_warnings"] = []
    snap["fill_errors"] = []
    snap["error"] = None
    snap["status"] = "draft"
    snap["human_revision"] = {}
    req["human_revision"] = {}
    snap["request"] = req
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def patch_session(
    session_id: str,
    body: ImageSessionPatchRequest,
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    data = body.model_dump(exclude_unset=True)

    if "template_inputs_map" in data and data["template_inputs_map"] is not None:
        snap["template_inputs_map"] = dict(data.pop("template_inputs_map"))
    if "template_copy_zh_hints_map" in data and data["template_copy_zh_hints_map"] is not None:
        snap["template_copy_zh_hints_map"] = dict(data.pop("template_copy_zh_hints_map"))
    if "template_overrides" in data and data["template_overrides"] is not None:
        overrides = dict(data.pop("template_overrides"))
        snap["template_overrides"] = overrides
        req["template_overrides"] = overrides
    if "plan" in data and data["plan"] is not None:
        snap["plan"] = dict(data.pop("plan"))
        if snap.get("status") == "draft":
            snap["status"] = "planned"
    if "human_revision" in data and data["human_revision"] is not None:
        hr = dict(data.pop("human_revision"))
        snap["human_revision"] = hr
        req["human_revision"] = hr
    if "selected_layout_assets_by_type" in data and data["selected_layout_assets_by_type"] is not None:
        layout = dict(data.pop("selected_layout_assets_by_type"))
        snap["selected_layout_assets_by_type"] = layout
        req["selected_layout_assets_by_type"] = layout
    if "selected_style_ids" in data and data["selected_style_ids"] is not None:
        ids = list(data.pop("selected_style_ids"))
        snap["selected_style_ids"] = ids
        req["selected_style_ids"] = ids
    if "style_edit_state" in data and data["style_edit_state"] is not None:
        req["style_edit_state"] = dict(data.pop("style_edit_state"))
        snap["style_edit_state"] = req["style_edit_state"]

    invalidate = False
    for key, value in data.items():
        if value is not None:
            req[key] = value
            if key in _CORE_INVALIDATE_KEYS:
                invalidate = True

    if invalidate and snap.get("status") in {"planned", "done", "error", "generating"}:
        snap["status"] = "draft"
        snap["plan"] = None
        snap["generated"] = []
        snap["prompts"] = []
        snap["error"] = None

    snap["request"] = req
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def _build_domain_request(req: dict[str, Any], template_inputs_map: dict[str, Any]) -> ProductImageRequest:
    detail = list(req.get("product_detail_images") or [])
    brief = str(req.get("product_brief") or "").strip()
    selling = brief or None
    return ProductImageRequest(
        product_name=str(req.get("product_name") or "").strip(),
        product_image=detail[0] if detail else None,
        product_images=list(detail),
        product_detail_images=detail,
        product_composition_images=list(req.get("product_composition_images") or []),
        style_reference_images=list(req.get("style_reference_images") or []),
        style_edit_state=dict(req.get("style_edit_state") or {}),
        selected_style_ids=list(req.get("selected_style_ids") or []),
        selected_layout_assets_by_type=dict(req.get("selected_layout_assets_by_type") or {}),
        generation_mode=str(req.get("generation_mode") or "main_image"),
        marketplace_site_id=str(req.get("marketplace_site_id") or "amazon_us"),
        forbidden_elements=(str(req.get("forbidden_elements") or "").strip() or None),
        selling_points=selling,
        selected_shop_id=str(req.get("selected_shop_id") or ""),
        operator_id=str(req.get("operator_id") or DEFAULT_OPERATOR),
        template_overrides=dict(req.get("template_overrides") or {}),
        template_inputs_map=dict(template_inputs_map or {}),
        size_profiles=_parse_size_profiles(req.get("size_profiles")),
        human_revision=HumanRevision.from_dict(req.get("human_revision") or {}),
    )


def _apply_style_edit_to_session(
    snap: dict[str, Any],
    edit_state: StyleReferenceEditState,
    *,
    selected_style_ids: list[str] | None = None,
    keep_source_image: bool = True,
) -> dict[str, Any]:
    """Write style_edit_state, render style board, put path into style_reference_images."""
    req = dict(snap.get("request") or {})
    safe = sanitize_style_reference_edit_state(edit_state)
    rendered = ensure_style_reference_path(safe)
    req["style_edit_state"] = safe.to_dict()
    snap["style_edit_state"] = req["style_edit_state"]
    refs: list[str] = [rendered]
    if keep_source_image and safe.source_image_path:
        src = str(safe.source_image_path).strip()
        if src and src != rendered:
            refs.append(src)
    req["style_reference_images"] = refs
    if selected_style_ids is not None:
        req["selected_style_ids"] = list(selected_style_ids)
        snap["selected_style_ids"] = list(selected_style_ids)
    if snap.get("status") in {"planned", "done", "error", "generating"}:
        snap["status"] = "draft"
        snap["plan"] = None
        snap["generated"] = []
        snap["prompts"] = []
        snap["error"] = None
    snap["request"] = req
    return _sync_mode_state(snap)


def apply_brand_palette(
    session_id: str,
    image_path: str,
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    path = str(image_path or "").strip()
    if not path:
        raise ValueError("image_path is required")
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    extraction = extract_brand_ui_palette(path)
    edit_state = extraction.to_edit_state()
    snap = _apply_style_edit_to_session(snap, edit_state, selected_style_ids=[], keep_source_image=True)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def apply_builtin_style(
    session_id: str,
    style_id: str,
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    sid = str(style_id or "").strip()
    if not sid:
        raise ValueError("style_id is required")
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    config = get_style(sid)
    edit_state = build_edit_state_from_style_config(config)
    snap = _apply_style_edit_to_session(
        snap, edit_state, selected_style_ids=[sid], keep_source_image=False
    )
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def apply_style_edit_state(
    session_id: str,
    edit_state_raw: dict[str, Any],
    *,
    selected_style_ids: list[str] | None = None,
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    edit_state = sanitize_style_reference_edit_state(edit_state_raw)
    snap = _apply_style_edit_to_session(
        snap,
        edit_state,
        selected_style_ids=selected_style_ids,
        keep_source_image=True,
    )
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def _slot_contexts_for_snap(snap: dict[str, Any], domain_req: ProductImageRequest) -> list[Any]:
    plan = snap.get("plan") if isinstance(snap.get("plan"), dict) else {}
    req = dict(snap.get("request") or {})
    selected = list(req.get("selected_image_types") or []) or [
        str(i.get("image_type"))
        for i in ((plan or {}).get("image_plan") or [])
        if isinstance(i, dict) and i.get("image_type")
    ] or None
    return build_slot_form_contexts(
        (plan or {}).get("default_template_bindings") or {},
        dict(snap.get("template_overrides") or req.get("template_overrides") or {}),
        selected_image_types=selected,
        generation_mode=domain_req.generation_mode,
    )


def run_session_plan(session_id: str, operator_id: str = DEFAULT_OPERATOR) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    domain_req = _build_domain_request(req, snap.get("template_inputs_map") or {})
    if not domain_req.product_name:
        raise ValueError("product_name is required")

    workflow = _workflow()
    planning = workflow.plan_only(domain_req)
    plan_dict = planning.to_dict()

    from backend.app.domain.image_generation.size.image_size import normalize_plan_dimensions
    from backend.app.domain.image_generation.registry.mode_registry import normalize_generation_mode
    from backend.app.domain.image_generation.size.size_profile_loader import (
        seed_aplus_size_profiles_in_plan,
    )

    if normalize_generation_mode(domain_req.generation_mode) == "aplus":
        plan_dict = seed_aplus_size_profiles_in_plan(plan_dict)
    plan_dict = normalize_plan_dimensions(plan_dict)

    snap["plan"] = plan_dict
    slot_contexts = _slot_contexts_for_snap(snap, domain_req)
    fill_warnings: list[str] = []
    fill_errors: list[str] = []
    inputs_map: dict[str, dict[str, Any]] = {}
    zh_hints: dict[str, dict[str, Any]] = {}
    try:
        fill = TemplateFormFillTool().run(
            request=domain_req,
            planning_result=planning,
            slot_contexts=slot_contexts,
        )
        inputs_map = dict(fill.inputs_map or {})
        fill_warnings = list(fill.warnings or [])
        fill_errors = list(fill.errors or [])
        zh_hints = dict(getattr(fill, "zh_hints_map", None) or {})
    except Exception as exc:  # noqa: BLE001
        logger.warning("Template fill failed for session %s: %s", session_id, exc)
        fill_errors = [str(exc)]

    snap["template_inputs_map"] = inputs_map
    snap["template_copy_zh_hints_map"] = zh_hints
    snap["fill_warnings"] = fill_warnings
    snap["fill_errors"] = fill_errors
    snap["status"] = "planned"
    snap["error"] = None
    snap["generated"] = []
    snap["prompts"] = []
    style_state = dict(req.get("style_edit_state") or snap.get("style_edit_state") or {})
    snap["plan_generated_style_digest"] = _style_digest(req, style_state)
    snap["plan_generated_marketplace_site_id"] = str(req.get("marketplace_site_id") or "")
    snap["plan_generated_layout_digest"] = _layout_digest(req, snap)
    snap["plan_generated_selected_shop_id"] = str(
        snap.get("selected_shop_id") or req.get("selected_shop_id") or ""
    )
    snap["plan_generated_layout_by_type"] = dict(
        snap.get("selected_layout_assets_by_type")
        or req.get("selected_layout_assets_by_type")
        or {}
    )
    snap["plan_generated_selected_style_ids"] = [
        str(x) for x in (req.get("selected_style_ids") or [])
    ]
    snap["plan_generated_style_source_path"] = str(style_state.get("source_image_path") or "")
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def refill_session_copy(
    session_id: str,
    operator_id: str = DEFAULT_OPERATOR,
    image_type: str | None = None,
) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    plan = snap.get("plan")
    if not isinstance(plan, dict):
        raise ValueError("Session must be planned before refill-copy")
    req = dict(snap.get("request") or {})
    domain_req = _build_domain_request(req, snap.get("template_inputs_map") or {})
    planning = CreativePlanningResult.from_dict(plan)
    slot_contexts = _slot_contexts_for_snap(snap, domain_req)
    target = (image_type or "").strip()
    if target:
        slot_contexts = [c for c in slot_contexts if str(c.image_type) == target]
        if not slot_contexts:
            raise ValueError(f"Unknown image_type for refill: {target}")
    fill = TemplateFormFillTool().run(
        request=domain_req,
        planning_result=planning,
        slot_contexts=slot_contexts,
    )
    if target:
        inputs_map = dict(snap.get("template_inputs_map") or {})
        zh_map = dict(snap.get("template_copy_zh_hints_map") or {})
        inputs_map.update(dict(fill.inputs_map or {}))
        zh_map.update(dict(getattr(fill, "zh_hints_map", None) or {}))
        snap["template_inputs_map"] = inputs_map
        snap["template_copy_zh_hints_map"] = zh_map
    else:
        snap["template_inputs_map"] = dict(fill.inputs_map or {})
        snap["template_copy_zh_hints_map"] = dict(getattr(fill, "zh_hints_map", None) or {})
    snap["fill_warnings"] = list(fill.warnings or [])
    snap["fill_errors"] = list(fill.errors or [])
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def get_form_schema(session_id: str, operator_id: str = DEFAULT_OPERATOR) -> FormSchemaResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    domain_req = _build_domain_request(req, snap.get("template_inputs_map") or {})
    contexts = _slot_contexts_for_snap(snap, domain_req)
    slots: list[FormSlotSchema] = []
    for ctx in contexts:
        fields = [
            FormFieldSchema(
                key=str(f.key),
                label=str(getattr(f, "label", f.key) or f.key),
                type=str(getattr(f, "type", "text") or "text"),
                required=bool(getattr(f, "required", False)),
                options=[str(o) for o in (getattr(f, "options", None) or [])],
                on_image=bool(getattr(f, "on_image", True)),
            )
            for f in (ctx.fields or [])
        ]
        slots.append(
            FormSlotSchema(
                image_type=ctx.image_type,
                slot_label=ctx.slot_label,
                template_id=ctx.template_id or "",
                skipped=bool(ctx.skipped),
                fields=fields,
            )
        )
    return FormSchemaResponse(session_id=session_id, slots=slots)


def put_template_inputs(
    session_id: str,
    image_type: str,
    inputs: dict[str, Any],
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    domain_req = _build_domain_request(req, snap.get("template_inputs_map") or {})
    contexts = {c.image_type: c for c in _slot_contexts_for_snap(snap, domain_req)}
    ctx = contexts.get(image_type)
    if ctx is None or ctx.skipped:
        raise ValueError(f"Unknown or skipped image_type: {image_type}")
    try:
        cleaned = validate_inputs(list(ctx.fields), dict(inputs), strict=True)
    except ValueError:
        raise
    inputs_map = dict(snap.get("template_inputs_map") or {})
    inputs_map[image_type] = cleaned
    snap["template_inputs_map"] = inputs_map
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def patch_revision(
    session_id: str,
    body: RevisionPatchRequest,
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    hr = dict(snap.get("human_revision") or req.get("human_revision") or {})
    if body.human_revision:
        hr.update(dict(body.human_revision))

    # Flatten prompt_overrides / variant_notes into HumanRevision nested shape
    if body.prompt_overrides:
        nested = dict(hr.get("prompt_overrides") or {})
        for key, prompt in body.prompt_overrides.items():
            # key format: "image_type" or "image_type:variant"
            if ":" in key:
                itype, v = key.split(":", 1)
                nested.setdefault(itype, {})[str(v)] = prompt
            else:
                nested.setdefault(key, {})["0"] = prompt
        hr["prompt_overrides"] = nested
    if body.variant_notes:
        nested_n = dict(hr.get("variant_revision_notes") or {})
        for key, notes in body.variant_notes.items():
            if ":" in key:
                itype, v = key.split(":", 1)
                nested_n.setdefault(itype, {})[str(v)] = notes
            else:
                nested_n.setdefault(key, {})["0"] = notes
        hr["variant_revision_notes"] = nested_n

    snap["human_revision"] = hr
    req["human_revision"] = hr
    snap["request"] = req
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def run_revision_action(
    session_id: str,
    body: RevisionActionRequest,
    operator_id: str = DEFAULT_OPERATOR,
) -> tuple[ImageSessionResponse, dict[str, Any]]:
    """Domain-backed gallery actions: translate / merge / apply_zh / iteration / layout rules."""
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    req = dict(snap.get("request") or {})
    hr = dict(snap.get("human_revision") or req.get("human_revision") or {})
    action = str(body.action or "").strip().lower()
    image_type = str(body.image_type or "").strip()
    variant_index = int(body.variant_index or 0)
    extra: dict[str, Any] = {"action": action}

    if action == "translate":
        source = (body.english_prompt or "").strip()
        if not source:
            # try last prompts on session
            for p in snap.get("prompts") or []:
                if (
                    isinstance(p, dict)
                    and str(p.get("image_type") or "") == image_type
                    and int(p.get("variant_index") or 0) == variant_index
                ):
                    source = str(p.get("prompt") or "")
                    break
        if not source:
            raise ValueError("english_prompt is required for translate")
        zh = PromptTranslator(settings=load_settings()).translate(source)
        nested = dict(hr.get("prompt_zh_overrides") or {})
        nested.setdefault(image_type, {})[str(variant_index)] = zh
        hr["prompt_zh_overrides"] = nested
        extra["prompt_zh"] = zh

    elif action == "merge":
        base = (body.english_prompt or "").strip()
        notes = (body.revision_notes or "").strip()
        if not base:
            raise ValueError("english_prompt is required for merge")
        slot_notes = str((hr.get("slot_revision_notes") or {}).get(image_type) or "")
        merged_notes = merge_slot_and_variant_notes(slot_notes, notes)
        revised = PromptAgent(settings=load_settings()).revise(base, merged_notes)
        nested = dict(hr.get("prompt_overrides") or {})
        nested.setdefault(image_type, {})[str(variant_index)] = revised
        hr["prompt_overrides"] = nested
        if notes:
            vn = dict(hr.get("variant_revision_notes") or {})
            vn.setdefault(image_type, {})[str(variant_index)] = notes
            hr["variant_revision_notes"] = vn
        extra["prompt"] = revised

    elif action == "apply_zh":
        base = (body.english_prompt or "").strip()
        chinese = (body.chinese_prompt or "").strip()
        if not chinese:
            raise ValueError("chinese_prompt is required for apply_zh")
        revised = PromptAgent(settings=load_settings()).revise_from_zh(base, chinese)
        nested = dict(hr.get("prompt_overrides") or {})
        nested.setdefault(image_type, {})[str(variant_index)] = revised
        hr["prompt_overrides"] = nested
        zh_nested = dict(hr.get("prompt_zh_overrides") or {})
        zh_nested.setdefault(image_type, {})[str(variant_index)] = chinese
        hr["prompt_zh_overrides"] = zh_nested
        extra["prompt"] = revised

    elif action == "set_iteration_base":
        path = str(body.image_path or "").strip()
        if not path:
            raise ValueError("image_path is required for set_iteration_base")
        nested = dict(hr.get("variant_iteration_base") or {})
        nested.setdefault(image_type, {})[str(variant_index)] = path
        hr["variant_iteration_base"] = nested
        extra["iteration_base"] = path

    elif action == "set_layout_rules":
        text = str(body.layout_rules_text or "")
        nested = dict(hr.get("slot_layout_rules_text") or {})
        if text.strip():
            nested[image_type] = text
        else:
            nested.pop(image_type, None)
        hr["slot_layout_rules_text"] = nested
        extra["layout_rules_text"] = text

    elif action == "merge_description_from_summary":
        if not image_type:
            raise ValueError("image_type is required for merge_description_from_summary")
        summary = str(body.description_summary or body.revision_notes or "").strip()
        if not summary:
            raise ValueError("description_summary is required")
        plan = dict(snap.get("plan") or {})
        image_plan = list(plan.get("image_plan") or [])
        found = False
        for idx, raw in enumerate(image_plan):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("image_type") or "") != image_type:
                continue
            item = dict(raw)
            existing = str(item.get("description") or "")
            revised = PromptAgent(settings=load_settings()).revise_description_from_summary(
                existing, summary
            )
            item["description_summary"] = summary
            item["description"] = revised
            image_plan[idx] = item
            found = True
            extra["description"] = revised
            break
        if not found:
            raise ValueError(f"image_type not in plan: {image_type}")
        plan["image_plan"] = image_plan
        snap["plan"] = plan

    elif action == "reset_human_revision":
        hr = {}
        extra["reset"] = True

    else:
        raise ValueError(f"Unknown revision action: {action}")

    snap["human_revision"] = hr
    req["human_revision"] = hr
    snap["request"] = req
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id), extra


def build_session_prompts(
    session_id: str,
    *,
    image_types: Optional[list[str]] = None,
    operator_id: str = DEFAULT_OPERATOR,
) -> ImageSessionResponse:
    """Assemble final generation prompts without calling the image API."""
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    status = str(snap.get("status") or "draft")
    plan = snap.get("plan")
    if status not in {"planned", "done", "generating", "error"} or not isinstance(plan, dict):
        raise ValueError("Session must be planned before build-prompts (call POST .../plan first)")

    req = dict(snap.get("request") or {})
    inputs_map = dict(snap.get("template_inputs_map") or {})
    domain_req = _build_domain_request(req, inputs_map)
    planning = CreativePlanningResult.from_dict(plan)

    types = [t for t in (image_types or []) if str(t).strip()]
    if not types:
        types = [
            str(item.get("image_type") or "").strip()
            for item in (plan.get("image_plan") or [])
            if isinstance(item, dict) and str(item.get("image_type") or "").strip()
        ]

    _generated, _copy, new_prompts, failed_count, errors = _workflow().generate_images(
        request=domain_req,
        planning_result=planning,
        image_types=types or None,
        variant_indices=[0],
        prompt_only=True,
    )
    if failed_count and not new_prompts:
        messages = "; ".join(
            getattr(e, "message", None) or str(e) for e in (errors or [])
        ) or f"{failed_count} slot(s) failed"
        raise ValueError(f"build_prompts_failed: {messages}")

    def _prompt_key(p: dict[str, Any]) -> tuple[str, int]:
        return (
            str(p.get("image_type") or "").strip().lower(),
            int(p.get("variant_index") or 0),
        )

    merged: dict[tuple[str, int], dict[str, Any]] = {}
    for raw in snap.get("prompts") or []:
        if isinstance(raw, dict):
            merged[_prompt_key(raw)] = dict(raw)
    for raw in new_prompts or []:
        if isinstance(raw, dict):
            merged[_prompt_key(raw)] = dict(raw)

    snap["prompts"] = list(merged.values())
    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)
    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id)


def run_session_generate(
    session_id: str,
    body: ImageSessionGenerateRequest,
    operator_id: str = DEFAULT_OPERATOR,
    job_id: str | None = None,
    run_id: str | None = None,
) -> tuple[ImageSessionResponse, list[StageResult]]:
    record = _load(session_id, operator_id)
    snap = dict(record.snapshot)
    status = str(snap.get("status") or "draft")
    plan = snap.get("plan")
    if status not in {"planned", "done", "generating", "error"} or not isinstance(plan, dict):
        raise ValueError("Session must be planned before generate (call POST .../plan first)")

    req = dict(snap.get("request") or {})
    if body.human_revision:
        req["human_revision"] = dict(body.human_revision)
        snap["human_revision"] = req["human_revision"]
    inputs_map = dict(snap.get("template_inputs_map") or {})
    domain_req = _build_domain_request(req, inputs_map)
    stages: list[StageResult] = []

    image_types = [t for t in (body.image_types or []) if str(t).strip()] or list(
        req.get("selected_image_types") or []
    )
    if body.preview and not body.variant_indices:
        variant_indices: Optional[list[int]] = [0]
    elif body.variant_indices:
        variant_indices = list(body.variant_indices)
    else:
        variant_indices = None

    if run_id:
        snap["last_run_id"] = run_id
    if job_id:
        snap["last_job_id"] = job_id

    if body.dry_run:
        stages.append(
            StageResult(
                step_id="image.session_generate",
                status="ok",
                input={
                    "dry_run": True,
                    "preview": body.preview,
                    "session_id": session_id,
                    "image_types": image_types,
                    "variant_indices": variant_indices,
                },
                output={
                    "skipped_generate": True,
                    "plan_keys": list(plan.keys())[:20],
                    "template_input_slots": list(inputs_map.keys()),
                    "images": [],
                },
            )
        )
        snap["status"] = "planned"
        snap["error"] = None
        snap = _sync_mode_state(snap)
        updated = update_planner_session(session_id, snap, operator_id=operator_id)
        if run_id:
            from backend.app.repositories.db import SessionLocal
            from backend.app.repositories.generation_runs import finalize_generation_run

            with SessionLocal() as db:
                finalize_generation_run(
                    db,
                    run_id=run_id,
                    status="ok",
                    prompts=[],
                    generated=[],
                    error=None,
                    replace_images=False,
                )
                db.commit()
        return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id), stages

    from backend.app.domain.image_generation.size.image_size import normalize_plan_dimensions

    plan = normalize_plan_dimensions(dict(plan))
    snap["plan"] = plan

    snap["status"] = "generating"
    snap["error"] = None
    snap = _sync_mode_state(snap)
    update_planner_session(session_id, snap, operator_id=operator_id)

    planning = CreativePlanningResult.from_dict(plan)
    workflow = _workflow()
    progress_events: list[dict[str, Any]] = []

    def _on_progress(stage: str, current: int, total: int, label: str = "") -> None:
        progress_events.append(
            {"stage": stage, "current": current, "total": total, "label": label}
        )
        if job_id:
            try:
                from backend.app.repositories.jobs import update_job_progress

                update_job_progress(job_id, progress_events=progress_events, status="running")
            except Exception:  # noqa: BLE001
                logger.debug("progress update failed for job %s", job_id, exc_info=True)

    all_images: list[dict[str, Any]] = []
    all_prompts: list[dict[str, Any]] = []
    failed_total = 0
    err_payload: list[Any] = []
    batch_sets = max(1, int(body.batch_sets or 1))

    try:
        for batch_i in range(batch_sets):
            generated_files, copy_items, prompts, failed_count, errors = workflow.generate_images(
                request=domain_req,
                planning_result=planning,
                on_progress=_on_progress,
                image_types=image_types or None,
                variant_indices=variant_indices,
            )
            failed_total += int(failed_count or 0)
            for item in generated_files:
                path = getattr(item, "file_path", None) or (
                    item.get("file_path") if isinstance(item, dict) else None
                )
                if not path:
                    continue
                path_str = str(path)
                all_images.append(
                    {
                        "path": path_str,
                        "image_type": getattr(item, "image_type", None)
                        if not isinstance(item, dict)
                        else item.get("image_type"),
                        "variant_index": getattr(item, "variant_index", None)
                        if not isinstance(item, dict)
                        else item.get("variant_index"),
                        "batch_index": batch_i,
                        "media_url": path_to_media_url(path_str),
                    }
                )
            for p in prompts or []:
                if isinstance(p, dict):
                    all_prompts.append(p)
                elif hasattr(p, "to_dict"):
                    all_prompts.append(p.to_dict())
            err_payload.extend(
                e.to_dict() if hasattr(e, "to_dict") else {"error": str(e)} for e in (errors or [])
            )

        # Merge with previous generated when regenerating subset
        if image_types:
            prev = [
                g
                for g in (snap.get("generated") or [])
                if isinstance(g, dict) and str(g.get("image_type") or "") not in set(image_types)
            ]
            merged = prev + all_images
        else:
            merged = all_images

        stages.append(
            StageResult(
                step_id="image.session_generate",
                status="error" if failed_total and not all_images else "ok",
                input={
                    "dry_run": False,
                    "preview": body.preview,
                    "session_id": session_id,
                    "image_types": image_types,
                    "variant_indices": variant_indices,
                    "batch_sets": batch_sets,
                },
                output={
                    "skipped_generate": False,
                    "images": all_images,
                    "prompts": all_prompts,
                    "failed_count": failed_total,
                    "errors": err_payload,
                    "progress": progress_events,
                },
                error=f"{failed_total} slot(s) failed" if failed_total and not all_images else None,
            )
        )
        snap["generated"] = merged
        snap["prompts"] = all_prompts
        snap["status"] = "done" if merged else "error"
        snap["error"] = stages[-1].error
    except Exception as exc:  # noqa: BLE001
        logger.exception("Session generate failed: %s", session_id)
        stages.append(
            StageResult(
                step_id="image.session_generate",
                status="error",
                input={"dry_run": False, "preview": body.preview, "session_id": session_id},
                error=str(exc),
            )
        )
        snap["status"] = "error"
        snap["error"] = str(exc)

    snap = _sync_mode_state(snap)
    updated = update_planner_session(session_id, snap, operator_id=operator_id)

    if run_id:
        from backend.app.repositories.db import SessionLocal
        from backend.app.repositories.generation_runs import finalize_generation_run

        stage_status = stages[-1].status if stages else "error"
        with SessionLocal() as db:
            finalize_generation_run(
                db,
                run_id=run_id,
                status=stage_status,
                prompts=all_prompts,
                generated=all_images,
                error=str(snap.get("error") or "") or None,
            )
            db.commit()

    return snapshot_to_response(updated.id, updated.snapshot, operator_id=updated.operator_id), stages
