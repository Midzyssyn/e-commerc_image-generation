"""ORM models for image-generation persistence."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from backend.app.repositories.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class LongText(TypeDecorator):
    """TEXT on SQLite; LONGTEXT on MySQL."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):  # type: ignore[no-untyped-def]
        if dialect.name == "mysql":
            return dialect.type_descriptor(LONGTEXT())
        return dialect.type_descriptor(Text())


# ---------------------------------------------------------------------------
# Jobs (execution audit — not business source of truth)
# ---------------------------------------------------------------------------


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    pipeline: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    operator_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    session_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    generation_run_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    stages: Mapped[list["JobStage"]] = relationship(
        "JobStage",
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobStage.sequence",
    )


class JobStage(Base):
    """Per-step execution log. Prefer generation_* / session_* for business queries."""

    __tablename__ = "job_stages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("jobs.id"), nullable=False)
    step_id: Mapped[str] = mapped_column(String(128), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    input_json: Mapped[str] = mapped_column(LongText, default="{}")
    output_json: Mapped[str] = mapped_column(LongText, default="{}")
    error: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)

    job: Mapped["Job"] = relationship("Job", back_populates="stages")


# ---------------------------------------------------------------------------
# Planner sessions (header + structured draft tables)
# ---------------------------------------------------------------------------


class PlannerSession(Base):
    __tablename__ = "planner_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    operator_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    mode: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    last_job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    last_run_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    # Transition cache — rebuilt from structured tables on write
    snapshot_json: Mapped[str] = mapped_column(LongText, nullable=False)


class SessionRequest(Base):
    __tablename__ = "session_requests"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    marketplace_site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="amazon_us")
    generation_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="main_image")
    selling_points: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    forbidden_elements: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    task: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    product_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    product_detail_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    product_composition_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    style_reference_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    product_image: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)


class SessionSelection(Base):
    __tablename__ = "session_selections"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    selected_style_ids: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_layout_by_type: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_shop_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    selected_image_types: Mapped[Any] = mapped_column(JSON, nullable=True)


class SessionStyleEdit(Base):
    __tablename__ = "session_style_edits"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    palette: Mapped[Any] = mapped_column(JSON, nullable=True)
    typography: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    lighting: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    material: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    density: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    background: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    text_colors: Mapped[Any] = mapped_column(JSON, nullable=True)
    component_colors: Mapped[Any] = mapped_column(JSON, nullable=True)
    extraction_source: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    source_image_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")


class SessionRevision(Base):
    __tablename__ = "session_revisions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slot_revision_notes: Mapped[Any] = mapped_column(JSON, nullable=True)
    variant_revision_notes: Mapped[Any] = mapped_column(JSON, nullable=True)
    prompt_overrides: Mapped[Any] = mapped_column(JSON, nullable=True)
    prompt_zh_overrides: Mapped[Any] = mapped_column(JSON, nullable=True)
    slot_layout_rules_text: Mapped[Any] = mapped_column(JSON, nullable=True)
    variant_iteration_base: Mapped[Any] = mapped_column(JSON, nullable=True)


class SessionTemplateSlot(Base):
    __tablename__ = "session_template_slots"
    __table_args__ = (
        UniqueConstraint("session_id", "image_type", "slot_key", name="uq_session_template_slot"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    image_type: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    slot_key: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    value: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    is_override: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    zh_hint: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)


class SessionPlan(Base):
    __tablename__ = "session_plans"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    plan_json: Mapped[Any] = mapped_column(JSON, nullable=True)
    fill_warnings: Mapped[Any] = mapped_column(JSON, nullable=True)
    fill_errors: Mapped[Any] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)


class SessionPlanFingerprint(Base):
    __tablename__ = "session_plan_fingerprints"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    style_digest: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    marketplace_site_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    layout_digest: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    selected_shop_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    layout_by_type: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_style_ids: Mapped[Any] = mapped_column(JSON, nullable=True)
    style_source_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)


# ---------------------------------------------------------------------------
# One-click generation runs (frozen at click time)
# ---------------------------------------------------------------------------


class GenerationRun(Base):
    __tablename__ = "generation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    operator_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    error: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class GenerationSelection(Base):
    __tablename__ = "generation_selections"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    product_name: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    marketplace_site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    generation_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    selected_style_ids: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_layout_by_type: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_shop_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    selected_image_types: Mapped[Any] = mapped_column(JSON, nullable=True)
    style_edit_state: Mapped[Any] = mapped_column(JSON, nullable=True)


class GenerationRevision(Base):
    __tablename__ = "generation_revisions"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    slot_revision_notes: Mapped[Any] = mapped_column(JSON, nullable=True)
    variant_revision_notes: Mapped[Any] = mapped_column(JSON, nullable=True)
    prompt_overrides: Mapped[Any] = mapped_column(JSON, nullable=True)
    prompt_zh_overrides: Mapped[Any] = mapped_column(JSON, nullable=True)
    slot_layout_rules_text: Mapped[Any] = mapped_column(JSON, nullable=True)
    variant_iteration_base: Mapped[Any] = mapped_column(JSON, nullable=True)


class GenerationPrompt(Base):
    __tablename__ = "generation_prompts"
    __table_args__ = (
        UniqueConstraint("run_id", "image_type", "variant_index", name="uq_generation_prompt_slot"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    image_type: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    variant_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    final_prompt: Mapped[str] = mapped_column(LongText, nullable=False, default="")
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    subtitle: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    size_profile_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")


class GeneratedImage(Base):
    __tablename__ = "generated_images"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    operator_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    image_type: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    variant_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    batch_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    media_url: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class GenerationRecord(Base):
    """Wide table: one row per generation click (run_id = generation_runs.id)."""

    __tablename__ = "generation_records"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    operator_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    session_title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    session_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    session_status_at_click: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    product_name: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    marketplace_site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    generation_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    selling_points: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    forbidden_elements: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    task: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    product_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    product_detail_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    product_composition_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    style_reference_images: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_style_ids: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_layout_by_type: Mapped[Any] = mapped_column(JSON, nullable=True)
    selected_shop_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    selected_image_types: Mapped[Any] = mapped_column(JSON, nullable=True)
    style_edit_state: Mapped[Any] = mapped_column(JSON, nullable=True)
    slot_revision_notes: Mapped[Any] = mapped_column(JSON, nullable=True)
    variant_revision_notes: Mapped[Any] = mapped_column(JSON, nullable=True)
    prompt_overrides: Mapped[Any] = mapped_column(JSON, nullable=True)
    prompt_zh_overrides: Mapped[Any] = mapped_column(JSON, nullable=True)
    slot_layout_rules_text: Mapped[Any] = mapped_column(JSON, nullable=True)
    variant_iteration_base: Mapped[Any] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    error: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    prompts_json: Mapped[Any] = mapped_column(JSON, nullable=True)
    images_json: Mapped[Any] = mapped_column(JSON, nullable=True)


# ---------------------------------------------------------------------------
# Visual assets / shop packs / custom styles
# ---------------------------------------------------------------------------


class VisualAssetIndex(Base):
    __tablename__ = "visual_asset_index"

    asset_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    operator_id: Mapped[str] = mapped_column(String(64), primary_key=True, default="")
    asset_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="user")
    tags: Mapped[Any] = mapped_column(JSON, nullable=True)
    image_types: Mapped[Any] = mapped_column(JSON, nullable=True)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ShopLayoutPack(Base):
    __tablename__ = "shop_layout_packs"

    shop_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    operator_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(512), nullable=False)
    # Transition compatibility — business truth is shop_layout_pack_items
    packs_json: Mapped[Any] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ShopLayoutPackItem(Base):
    __tablename__ = "shop_layout_pack_items"
    __table_args__ = (
        UniqueConstraint(
            "shop_id",
            "operator_id",
            "generation_mode",
            "image_type",
            name="uq_shop_layout_pack_item",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    shop_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    operator_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    generation_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    image_type: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    asset_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")


class CustomStyle(Base):
    __tablename__ = "custom_styles"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    operator_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    base_style_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    # Flattened StyleReferenceEditState (truth); edit_state_json kept for transition
    palette: Mapped[Any] = mapped_column(JSON, nullable=True)
    typography: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    lighting: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    material: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    density: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    background: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    text_colors: Mapped[Any] = mapped_column(JSON, nullable=True)
    component_colors: Mapped[Any] = mapped_column(JSON, nullable=True)
    extraction_source: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    source_image_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    edit_state_json: Mapped[Any] = mapped_column(JSON, nullable=True)
    image_path: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
