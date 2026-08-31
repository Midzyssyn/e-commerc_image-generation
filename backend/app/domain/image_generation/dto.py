"""Data transfer objects for product image generation workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

IMAGE_TYPE_LABELS: Dict[str, str] = {
    "white_bg": "白底图",
    "product_dimensions": "产品尺寸",
    "usage_scenario": "产品运用场景",
    "features_attributes": "产品功能和属性",
    "product_material": "产品材质",
    "operation_steps": "解析产品操作步骤",
    "product_purpose": "产品用途",
    "product_scene": "产品场景",
}

DEFAULT_IMAGE_TYPES: Tuple[str, ...] = tuple(IMAGE_TYPE_LABELS.keys())

# UI display labels for template layout_variant (authoritative source is each YAML file)
LAYOUT_VARIANT_LABELS: Dict[str, str] = {
    "pure_white_studio": "纯白底产品棚拍",
    "dimension_annotation": "尺寸标注信息图",
    "usage_environment_dual": "双环境运用场景",
    "feature_attribute_infographic": "功能属性信息图",
    "material_closeup_breakdown": "材质特写拆解",
    "step_by_step_instruction": "分步操作说明",
    "purpose_benefit_focus": "多用途场景信息图",
    "lifestyle_scene_atmosphere": "生活方式场景氛围",
    "aplus_brand_story_layout": "A+ 品牌故事横版",
    "aplus_selling_points_layout": "A+ 卖点信息图横版",
    "aplus_product_details_layout": "A+ 产品细节横版",
    "aplus_advantage_comparison_layout": "A+ 优势对比横版",
    "aplus_usage_scene_layout": "A+ 产品场景横版",
    "aplus_operation_steps_layout": "A+ 操作步骤横版",
}


def layout_variant_label(variant: str) -> str:
    normalized = (variant or "").strip()
    if not normalized:
        return ""
    return LAYOUT_VARIANT_LABELS.get(normalized, normalized)


def _coerce_str_list(value: Any) -> List[str]:
    """Normalize personas/scenes from list or semicolon/comma-separated string."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    if not text:
        return []
    parts = [p.strip() for p in text.replace("；", ";").replace("，", ",").replace(",", ";").split(";")]
    return [p for p in parts if p]


MAX_REFERENCE_IMAGES = 20
MAX_STYLE_REFERENCE_IMAGES = 10
IMAGES_PER_TYPE = 5

PLANNER_STEPS: Tuple[str, ...] = (
    "creative_planning",
    "prompt_agent",
    "image_generation",
)


@dataclass
class SizeProfile:
    profile_id: str
    label: str
    width: int
    height: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "label": self.label,
            "width": self.width,
            "height": self.height,
        }

    def to_delivery_target(self) -> "DeliveryTarget":
        from backend.app.domain.image_generation.size.size_models import DeliveryTarget

        return DeliveryTarget.from_size_profile(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> SizeProfile:
        raw = data or {}
        return cls(
            profile_id=str(raw.get("profile_id") or "").strip(),
            label=str(raw.get("label") or "").strip(),
            width=int(raw.get("width") or 0),
            height=int(raw.get("height") or 0),
        )


@dataclass
class ProductInfo:
    product_name: str
    product_image: Optional[str] = None
    product_images: List[str] = field(default_factory=list)
    product_detail_images: List[str] = field(default_factory=list)
    product_composition_images: List[str] = field(default_factory=list)
    selling_points: Optional[str] = None
    forbidden_elements: Optional[str] = None
    visual_identity_brief: str = ""

    def all_reference_paths(self) -> List[str]:
        from backend.app.domain.image_generation.generation.reference_image_router import all_analysis_reference_paths

        return all_analysis_reference_paths(self)


@dataclass
class HumanRevision:
    """Employee intervention notes and prompt overrides across workflow stages."""

    slot_revision_notes: Dict[str, str] = field(default_factory=dict)
    slot_layout_rules_text: Dict[str, str] = field(default_factory=dict)
    variant_revision_notes: Dict[str, Dict[int, str]] = field(default_factory=dict)
    prompt_overrides: Dict[str, Dict[int, str]] = field(default_factory=dict)
    prompt_zh_overrides: Dict[str, Dict[int, str]] = field(default_factory=dict)
    variant_iteration_base: Dict[str, Dict[int, str]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slot_revision_notes": dict(self.slot_revision_notes),
            "slot_layout_rules_text": {
                str(image_type): str(text)
                for image_type, text in self.slot_layout_rules_text.items()
                if str(text or "").strip()
            },
            "variant_revision_notes": {
                image_type: {str(variant_index): notes for variant_index, notes in inner.items()}
                for image_type, inner in self.variant_revision_notes.items()
            },
            "prompt_overrides": {
                image_type: {str(variant_index): prompt for variant_index, prompt in inner.items()}
                for image_type, inner in self.prompt_overrides.items()
            },
            "prompt_zh_overrides": {
                image_type: {str(variant_index): prompt for variant_index, prompt in inner.items()}
                for image_type, inner in self.prompt_zh_overrides.items()
            },
            "variant_iteration_base": {
                image_type: {
                    str(variant_index): path
                    for variant_index, path in inner.items()
                    if str(path or "").strip()
                }
                for image_type, inner in self.variant_iteration_base.items()
                if inner
            },
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> HumanRevision:
        if not data:
            return cls()

        def _nested_str_to_int(raw: Any) -> Dict[str, Dict[int, str]]:
            if not isinstance(raw, dict):
                return {}
            result: Dict[str, Dict[int, str]] = {}
            for image_type, inner in raw.items():
                if not isinstance(inner, dict):
                    continue
                result[str(image_type)] = {
                    int(variant_index): str(notes)
                    for variant_index, notes in inner.items()
                }
            return result

        slot_notes_raw = data.get("slot_revision_notes") or {}
        slot_revision_notes = {
            str(image_type): str(notes)
            for image_type, notes in slot_notes_raw.items()
            if str(notes or "").strip()
        }
        layout_text_raw = data.get("slot_layout_rules_text") or {}
        slot_layout_rules_text = {
            str(image_type): str(text)
            for image_type, text in layout_text_raw.items()
            if str(text or "").strip()
        }
        return cls(
            slot_revision_notes=slot_revision_notes,
            slot_layout_rules_text=slot_layout_rules_text,
            variant_revision_notes=_nested_str_to_int(data.get("variant_revision_notes")),
            prompt_overrides=_nested_str_to_int(data.get("prompt_overrides")),
            prompt_zh_overrides=_nested_str_to_int(data.get("prompt_zh_overrides")),
            variant_iteration_base=_nested_str_to_int(data.get("variant_iteration_base")),
        )


@dataclass
class ProductImageRequest:
    product_name: str
    product_image: Optional[str] = None
    product_images: List[str] = field(default_factory=list)
    product_detail_images: List[str] = field(default_factory=list)
    product_composition_images: List[str] = field(default_factory=list)
    selling_points: Optional[str] = None
    forbidden_elements: Optional[str] = None
    generation_mode: str = "main_image"
    task: str = "Generate Amazon Product Images"
    style_reference_images: List[str] = field(default_factory=list)
    selected_layout_asset_ids: List[str] = field(default_factory=list)
    selected_layout_assets_by_type: Dict[str, str] = field(default_factory=dict)
    selected_shop_id: str = ""
    operator_id: str = ""
    selected_style_ids: List[str] = field(default_factory=list)
    style_edit_state: Dict[str, Any] = field(default_factory=dict)
    marketplace_site_id: str = "amazon_us"
    template_overrides: Dict[str, str] = field(default_factory=dict)
    template_inputs_map: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    size_profiles: List[SizeProfile] = field(default_factory=list)
    human_revision: HumanRevision = field(default_factory=HumanRevision)

    def to_product_info(self) -> ProductInfo:
        from backend.app.domain.image_generation.generation.reference_image_router import (
            detail_reference_paths_from_request,
            normalize_product_reference_paths,
        )

        detail, composition = normalize_product_reference_paths(
            product_images=self.product_images,
            product_image=self.product_image,
            product_detail_images=self.product_detail_images,
            product_composition_images=self.product_composition_images,
        )
        legacy_images = list(self.product_images)
        if not legacy_images and self.product_image:
            legacy_images = [self.product_image]
        primary = (
            (detail[0] if detail else None)
            or (composition[0] if composition else None)
            or self.product_image
            or (legacy_images[0] if legacy_images else None)
        )
        return ProductInfo(
            product_name=self.product_name,
            product_image=primary,
            product_images=legacy_images or detail,
            product_detail_images=detail_reference_paths_from_request(self),
            product_composition_images=composition,
            selling_points=self.selling_points,
            forbidden_elements=(self.forbidden_elements or "").strip() or None,
        )


@dataclass
class PlannerOutput:
    steps: Tuple[str, ...]
    task: str


@dataclass
class ProductAnalysis:
    category: str
    material: str
    benefit: str
    differentiators: str = ""
    visual_identity_brief: str = ""
    forbidden_elements: str = ""
    personas: List[str] = field(default_factory=list)
    scenes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "material": self.material,
            "benefit": self.benefit,
            "differentiators": self.differentiators,
            "visual_identity_brief": self.visual_identity_brief,
            "forbidden_elements": self.forbidden_elements,
            "personas": list(self.personas),
            "scenes": list(self.scenes),
        }


@dataclass
class ImagePlanItem:
    image_type: str
    persona: str
    scene: str
    description: str = ""
    description_summary: str = ""
    width: int = 0
    height: int = 0
    size_profiles: List[SizeProfile] = field(default_factory=list)
    size_mode: str = "auto"
    size_tier: str = ""
    size_ratio: str = ""
    size_b_width: int = 0
    size_b_height: int = 0

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "image_type": self.image_type,
            "persona": self.persona,
            "scene": self.scene,
            "description": self.description,
            "description_summary": self.description_summary,
            "width": self.width,
            "height": self.height,
        }
        if self.size_mode and self.size_mode != "auto":
            payload["size_mode"] = self.size_mode
        if self.size_tier:
            payload["size_tier"] = self.size_tier
        if self.size_ratio:
            payload["size_ratio"] = self.size_ratio
        if self.size_b_width > 0:
            payload["size_b_width"] = self.size_b_width
        if self.size_b_height > 0:
            payload["size_b_height"] = self.size_b_height
        if self.size_profiles:
            payload["size_profiles"] = [profile.to_dict() for profile in self.size_profiles]
        return payload


@dataclass
class TemplateField:
    key: str
    label: str
    type: str = "text"
    required: bool = False
    options: List[str] = field(default_factory=list)
    on_image: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "required": self.required,
            "options": list(self.options),
            "on_image": bool(self.on_image),
        }


@dataclass
class TemplateDefinition:
    template_id: str
    display_name: str
    fields: List[TemplateField] = field(default_factory=list)
    prompt_template: str = ""
    image_types: List[str] = field(default_factory=list)
    layout_variant: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "template_id": self.template_id,
            "display_name": self.display_name,
            "fields": [f.to_dict() for f in self.fields],
            "prompt_template": self.prompt_template,
            "image_types": list(self.image_types),
            "layout_variant": self.layout_variant,
        }


PALETTE_ROLE_LABELS: Tuple[str, ...] = (
    "background",
    "soft",
    "accent",
    "ink",
    "muted",
    "highlight",
)


@dataclass
class StyleReferenceEditState:
    title: str = "自定义风格"
    palette: List[str] = field(default_factory=list)
    typography: str = "简洁无衬线编辑风"
    lighting: str = "柔和均衡棚拍光"
    material: str = "光滑产品级表面"
    density: str = "rich"
    # Brand UI extraction metadata (from finished main/A+ image)
    background: str = ""
    text_colors: List[str] = field(default_factory=list)
    component_colors: List[str] = field(default_factory=list)
    extraction_source: str = ""
    source_image_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "palette": list(self.palette),
            "typography": self.typography,
            "lighting": self.lighting,
            "material": self.material,
            "density": self.density,
            "background": self.background,
            "text_colors": list(self.text_colors),
            "component_colors": list(self.component_colors),
            "extraction_source": self.extraction_source,
            "source_image_path": self.source_image_path,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "StyleReferenceEditState":
        if not isinstance(data, dict):
            return cls()
        palette_raw = data.get("palette") if isinstance(data.get("palette"), list) else []
        text_raw = data.get("text_colors") if isinstance(data.get("text_colors"), list) else []
        comp_raw = (
            data.get("component_colors") if isinstance(data.get("component_colors"), list) else []
        )
        density = str(data.get("density") or "rich").strip().lower()
        return cls(
            title=str(data.get("title") or "自定义风格"),
            palette=[str(c) for c in palette_raw],
            typography=str(data.get("typography") or "简洁无衬线编辑风"),
            lighting=str(data.get("lighting") or "柔和均衡棚拍光"),
            material=str(data.get("material") or "光滑产品级表面"),
            density="minimal" if density == "minimal" else "rich",
            background=str(data.get("background") or ""),
            text_colors=[str(c) for c in text_raw],
            component_colors=[str(c) for c in comp_raw],
            extraction_source=str(data.get("extraction_source") or ""),
            source_image_path=str(data.get("source_image_path") or ""),
        )


@dataclass
class StyleConfig:
    style_id: str
    display_name: str
    shop_label: str = ""
    lighting: str = ""
    color_palette: str = ""
    mood: str = ""
    background: str = ""
    composition: str = ""
    keywords: List[str] = field(default_factory=list)
    palette: List[str] = field(default_factory=list)
    style_reference: StyleReferenceEditState = field(default_factory=StyleReferenceEditState)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "style_id": self.style_id,
            "display_name": self.display_name,
            "shop_label": self.shop_label,
            "lighting": self.lighting,
            "color_palette": self.color_palette,
            "mood": self.mood,
            "background": self.background,
            "composition": self.composition,
            "keywords": list(self.keywords),
            "palette": list(self.palette),
            "style_reference": self.style_reference.to_dict(),
        }


@dataclass
class StyleProfile:
    style_ids: List[str] = field(default_factory=list)
    display_names: List[str] = field(default_factory=list)
    lighting: str = ""
    color_palette: str = ""
    mood: str = ""
    background: str = ""
    composition: str = ""
    typography: str = ""
    palette_hex: List[str] = field(default_factory=list)
    style_reference_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "style_ids": list(self.style_ids),
            "display_names": list(self.display_names),
            "lighting": self.lighting,
            "color_palette": self.color_palette,
            "mood": self.mood,
            "background": self.background,
            "composition": self.composition,
        }
        if self.typography.strip():
            payload["typography"] = self.typography.strip()
        if self.palette_hex:
            payload["palette_hex"] = list(self.palette_hex)
        if self.style_reference_path:
            payload["style_reference_path"] = self.style_reference_path
        return payload


@dataclass
class LayoutAsset:
    """Structured layout reference asset (Layout DSL)."""

    asset_id: str
    display_name: str
    asset_type: str = "layout"
    version: str = "1.0"
    source: str = "builtin"
    image_types: List[str] = field(default_factory=list)
    layout_variant: str = ""
    tags: List[str] = field(default_factory=list)
    reference_images: List[str] = field(default_factory=list)
    rules: Dict[str, Any] = field(default_factory=dict)
    prompt_fragment: str = ""
    prompt_fragment_zh: str = ""
    structure_prompt_en: str = ""
    structure_prompt_zh: str = ""

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "asset_id": self.asset_id,
            "asset_type": self.asset_type,
            "display_name": self.display_name,
            "version": self.version,
            "source": self.source,
            "image_types": list(self.image_types),
            "layout_variant": self.layout_variant,
            "tags": list(self.tags),
            "reference_images": list(self.reference_images),
            "rules": dict(self.rules),
            "prompt_fragment": self.prompt_fragment,
            "prompt_fragment_zh": self.prompt_fragment_zh,
        }
        if (self.structure_prompt_en or "").strip():
            payload["structure_prompt_en"] = self.structure_prompt_en
        if (self.structure_prompt_zh or "").strip():
            payload["structure_prompt_zh"] = self.structure_prompt_zh
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> LayoutAsset:
        rules_raw = data.get("rules") or {}
        rules = dict(rules_raw) if isinstance(rules_raw, dict) else {}
        return cls(
            asset_id=str(data.get("asset_id") or ""),
            display_name=str(data.get("display_name") or data.get("asset_id") or ""),
            asset_type=str(data.get("asset_type") or "layout"),
            version=str(data.get("version") or "1.0"),
            source=str(data.get("source") or "builtin"),
            image_types=[str(t) for t in (data.get("image_types") or [])],
            layout_variant=str(data.get("layout_variant") or "").strip(),
            tags=[str(t) for t in (data.get("tags") or [])],
            reference_images=[str(p) for p in (data.get("reference_images") or [])],
            rules=rules,
            prompt_fragment=str(data.get("prompt_fragment") or "").strip(),
            prompt_fragment_zh=str(data.get("prompt_fragment_zh") or "").strip(),
            structure_prompt_en=str(data.get("structure_prompt_en") or "").strip(),
            structure_prompt_zh=str(data.get("structure_prompt_zh") or "").strip(),
        )


@dataclass
class ShopLayoutPack:
    """Per-shop layout template packs for main_image and/or aplus modes."""

    shop_id: str
    display_name: str
    operator_id: str
    # mode -> { image_type: asset_id }
    packs: Dict[str, Dict[str, str]] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        packs_out: Dict[str, Dict[str, str]] = {}
        for mode, mapping in (self.packs or {}).items():
            if not isinstance(mapping, dict):
                continue
            packs_out[str(mode)] = {
                str(image_type): str(asset_id)
                for image_type, asset_id in mapping.items()
                if str(image_type).strip() and str(asset_id).strip()
            }
        return {
            "shop_id": self.shop_id,
            "display_name": self.display_name,
            "operator_id": self.operator_id,
            "packs": packs_out,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ShopLayoutPack:
        packs_raw = data.get("packs") or {}
        packs: Dict[str, Dict[str, str]] = {}
        if isinstance(packs_raw, dict):
            for mode, mapping in packs_raw.items():
                if not isinstance(mapping, dict):
                    continue
                packs[str(mode)] = {
                    str(image_type): str(asset_id)
                    for image_type, asset_id in mapping.items()
                    if str(image_type).strip() and str(asset_id).strip()
                }
        return cls(
            shop_id=str(data.get("shop_id") or "").strip(),
            display_name=str(data.get("display_name") or data.get("shop_id") or "").strip(),
            operator_id=str(data.get("operator_id") or "").strip().lower(),
            packs=packs,
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
        )


@dataclass
class LayoutAssetSelection:
    asset_ids: List[str] = field(default_factory=list)
    resolved_paths: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "asset_ids": list(self.asset_ids),
            "resolved_paths": list(self.resolved_paths),
        }


@dataclass
class LayoutReferenceResult:
    layout_reference_brief: str = ""
    layout_reference_brief_zh: str = ""
    source_image_count: int = 0
    source_asset_ids: List[str] = field(default_factory=list)
    photo_panel_count: int = 0
    photo_panel_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "layout_reference_brief": self.layout_reference_brief,
            "layout_reference_brief_zh": self.layout_reference_brief_zh,
            "source_image_count": self.source_image_count,
        }
        if self.source_asset_ids:
            payload["source_asset_ids"] = list(self.source_asset_ids)
        if self.photo_panel_count:
            payload["photo_panel_count"] = int(self.photo_panel_count)
        if self.photo_panel_ids:
            payload["photo_panel_ids"] = list(self.photo_panel_ids)
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> LayoutReferenceResult:
        return cls(
            layout_reference_brief=str(data.get("layout_reference_brief") or ""),
            layout_reference_brief_zh=str(data.get("layout_reference_brief_zh") or ""),
            source_image_count=int(data.get("source_image_count") or 0),
            source_asset_ids=[str(a) for a in (data.get("source_asset_ids") or [])],
            photo_panel_count=int(data.get("photo_panel_count") or 0),
            photo_panel_ids=[str(a) for a in (data.get("photo_panel_ids") or []) if str(a)],
        )


@dataclass
class StyleAnalysisResult:
    detected_style_ids: List[str] = field(default_factory=list)
    style_description: str = ""
    confidence_map: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "detected_style_ids": list(self.detected_style_ids),
            "style_description": self.style_description,
            "confidence_map": dict(self.confidence_map),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> StyleAnalysisResult:
        raw_conf = data.get("confidence_map") or {}
        confidence = {str(k): float(v) for k, v in raw_conf.items() if v is not None}
        return cls(
            detected_style_ids=[str(s) for s in (data.get("detected_style_ids") or [])],
            style_description=str(data.get("style_description") or ""),
            confidence_map=confidence,
        )


@dataclass
class TemplateBinding:
    image_type: str
    template_id: str
    template_inputs: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "image_type": self.image_type,
            "template_id": self.template_id,
            "template_inputs": dict(self.template_inputs),
        }


@dataclass
class AnalysisContext:
    product_analysis: ProductAnalysis
    personas: List[str]
    scenes: List[str]
    image_plan: List[ImagePlanItem]
    visual_identity_brief: str = ""
    default_template_bindings: Dict[str, str] = field(default_factory=dict)
    style_analysis: Optional[StyleAnalysisResult] = None
    layout_reference: Optional[LayoutReferenceResult] = None
    layout_reference_by_type: Dict[str, LayoutReferenceResult] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "product_analysis": self.product_analysis.to_dict(),
            "personas": list(self.personas),
            "scenes": list(self.scenes),
            "image_plan": [item.to_dict() for item in self.image_plan],
            "visual_identity_brief": self.visual_identity_brief,
            "default_template_bindings": dict(self.default_template_bindings),
        }
        if self.style_analysis is not None:
            payload["style_analysis"] = self.style_analysis.to_dict()
        if self.layout_reference is not None:
            payload["layout_reference"] = self.layout_reference.to_dict()
        if self.layout_reference_by_type:
            payload["layout_reference_by_type"] = {
                k: v.to_dict() for k, v in self.layout_reference_by_type.items()
            }
        return payload


@dataclass
class CreativePlanningResult:
    product_analysis: ProductAnalysis
    personas: List[str]
    scenes: List[str]
    image_plan: List[ImagePlanItem]
    visual_identity_brief: str = ""
    style_analysis: Optional[StyleAnalysisResult] = None
    layout_reference: Optional[LayoutReferenceResult] = None
    layout_reference_by_type: Dict[str, LayoutReferenceResult] = field(default_factory=dict)
    default_template_bindings: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "product_analysis": self.product_analysis.to_dict(),
            "personas": list(self.personas),
            "scenes": list(self.scenes),
            "image_plan": [item.to_dict() for item in self.image_plan],
            "visual_identity_brief": self.visual_identity_brief,
            "default_template_bindings": dict(self.default_template_bindings),
        }
        if self.style_analysis is not None:
            payload["style_analysis"] = self.style_analysis.to_dict()
        if self.layout_reference is not None:
            payload["layout_reference"] = self.layout_reference.to_dict()
        if self.layout_reference_by_type:
            payload["layout_reference_by_type"] = {
                k: v.to_dict() for k, v in self.layout_reference_by_type.items()
            }
        return payload

    @classmethod
    def from_analysis_context(cls, ctx: AnalysisContext) -> CreativePlanningResult:
        return cls(
            product_analysis=ctx.product_analysis,
            personas=ctx.personas,
            scenes=ctx.scenes,
            image_plan=ctx.image_plan,
            visual_identity_brief=ctx.visual_identity_brief,
            style_analysis=ctx.style_analysis,
            layout_reference=ctx.layout_reference,
            layout_reference_by_type=dict(ctx.layout_reference_by_type),
            default_template_bindings=dict(ctx.default_template_bindings),
        )

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> CreativePlanningResult:
        analysis_raw = data.get("product_analysis") or {}
        personas = _coerce_str_list(analysis_raw.get("personas")) or _coerce_str_list(
            data.get("personas")
        )
        scenes = _coerce_str_list(analysis_raw.get("scenes")) or _coerce_str_list(
            data.get("scenes")
        )
        if not personas:
            personas = ["general_buyer"]
        if not scenes:
            scenes = ["home"]
        product_analysis = ProductAnalysis(
            category=str(analysis_raw.get("category") or ""),
            material=str(analysis_raw.get("material") or ""),
            benefit=str(analysis_raw.get("benefit") or ""),
            differentiators=str(analysis_raw.get("differentiators") or ""),
            visual_identity_brief=str(analysis_raw.get("visual_identity_brief") or data.get("visual_identity_brief") or ""),
            forbidden_elements=str(analysis_raw.get("forbidden_elements") or "").strip(),
            personas=list(personas),
            scenes=list(scenes),
        )
        default_persona = personas[0]
        default_scene = scenes[0]
        image_plan = []
        for item in (data.get("image_plan") or []):
            if not isinstance(item, dict):
                continue
            image_type = str(item.get("image_type") or "")
            from backend.app.domain.image_generation.size.size_profile_loader import (
                normalize_item_size_profiles,
            )

            size_profiles = normalize_item_size_profiles(item, image_type)
            image_plan.append(
                ImagePlanItem(
                    image_type=image_type,
                    persona=default_persona,
                    scene=default_scene,
                    description=str(item.get("description") or ""),
                    description_summary=str(item.get("description_summary") or "").strip(),
                    width=int(item.get("width") or 0),
                    height=int(item.get("height") or 0),
                    size_profiles=size_profiles,
                    size_mode=str(item.get("size_mode") or "auto"),
                    size_tier=str(item.get("size_tier") or ""),
                    size_ratio=str(item.get("size_ratio") or ""),
                    size_b_width=int(item.get("size_b_width") or 0),
                    size_b_height=int(item.get("size_b_height") or 0),
                )
            )
        style_raw = data.get("style_analysis")
        style_analysis = StyleAnalysisResult.from_dict(style_raw) if isinstance(style_raw, dict) else None
        layout_raw = data.get("layout_reference")
        layout_reference = (
            LayoutReferenceResult.from_dict(layout_raw) if isinstance(layout_raw, dict) else None
        )
        layout_by_type_raw = data.get("layout_reference_by_type") or {}
        layout_reference_by_type: Dict[str, LayoutReferenceResult] = {}
        if isinstance(layout_by_type_raw, dict):
            for image_type, ref_raw in layout_by_type_raw.items():
                if isinstance(ref_raw, dict):
                    layout_reference_by_type[str(image_type)] = LayoutReferenceResult.from_dict(ref_raw)
        bindings_raw = data.get("default_template_bindings") or {}
        default_bindings = {str(k): str(v) for k, v in bindings_raw.items()}

        return cls(
            product_analysis=product_analysis,
            personas=list(personas),
            scenes=list(scenes),
            image_plan=image_plan,
            visual_identity_brief=str(data.get("visual_identity_brief") or product_analysis.visual_identity_brief or ""),
            style_analysis=style_analysis,
            layout_reference=layout_reference,
            layout_reference_by_type=layout_reference_by_type,
            default_template_bindings=default_bindings,
        )


@dataclass
class PromptAgentResult:
    title: str
    subtitle: str
    prompt: str
    image_type: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "image_type": self.image_type,
            "title": self.title,
            "subtitle": self.subtitle,
            "prompt": self.prompt,
        }


@dataclass
class GeneratedImage:
    file_path: str
    mime_type: str = "image/png"
    provider: str = ""
    model: str = ""


@dataclass
class GeneratedImageItem:
    image_type: str
    title: str
    subtitle: str
    prompt: str
    file_path: str
    variant_index: int = 0
    size_profile_id: str = ""
    width: int = 0
    height: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "image_type": self.image_type,
            "variant_index": self.variant_index,
            "size_profile_id": self.size_profile_id,
            "width": self.width,
            "height": self.height,
            "title": self.title,
            "subtitle": self.subtitle,
            "prompt": self.prompt,
            "file_path": self.file_path,
        }


@dataclass
class SlotGenerationError:
    """Per-slot failure detail surfaced to API callers."""

    image_type: str
    variant_index: int
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "image_type": self.image_type,
            "variant_index": self.variant_index,
            "message": self.message,
        }


@dataclass
class ProductImageWorkflowResult:
    success: bool
    images: List[str]
    image_plan: List[Dict[str, Any]]
    copy_items: List[Dict[str, str]]
    prompts: List[Dict[str, str]]
    generated_files: List[GeneratedImageItem]
    output_dir: str
    message: str
    failed_count: int = 0
    product_analysis: Optional[Dict[str, str]] = field(default=None)
    errors: List[SlotGenerationError] = field(default_factory=list)
