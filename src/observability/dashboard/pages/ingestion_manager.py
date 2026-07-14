"""Ingestion Manager page – upload files, trigger ingestion, delete documents.

Layout:
1. File uploader + collection selector
2. Ingest button → progress bar (using on_progress callback)
3. Document list with delete buttons
"""

from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile

import streamlit as st

from src.observability.dashboard.services.data_service import DataService


def _run_ingestion(
    uploaded_file: "st.runtime.uploaded_file_manager.UploadedFile",
    collection: str,
    replace_same_name: bool,
    force_reingest: bool,
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
) -> None:
    """Save the uploaded file to a temp location and run the pipeline."""
    from src.core.settings import load_settings
    from src.core.trace import TraceContext, TraceCollector
    from src.ingestion.pipeline import IngestionPipeline

    settings = load_settings()
    logical_name = uploaded_file.name

    suffix = Path(uploaded_file.name).suffix
    with NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getbuffer())
        tmp_path = tmp.name

    _STAGE_LABELS = {
        "integrity": "🔍 Checking file integrity…",
        "load": "📄 Loading document…",
        "split": "✂️ Chunking document…",
        "transform": "🔄 Transforming chunks (LLM refine + enrich)…",
        "embed": "🔢 Encoding vectors…",
        "upsert": "💾 Storing to database…",
    }

    def on_progress(stage: str, current: int, total: int) -> None:
        frac = (current - 1) / total
        label = _STAGE_LABELS.get(stage, stage)
        progress_bar.progress(frac, text=f"[{current}/{total}] {label}")
        status_text.caption(label)

    trace = TraceContext(trace_type="ingestion")
    trace.metadata["source_path"] = logical_name
    trace.metadata["collection"] = collection
    trace.metadata["source"] = "dashboard"

    try:
        if replace_same_name:
            svc = DataService()
            existing = svc.find_by_logical_name(logical_name, collection)
            if existing:
                status_text.info(
                    f"Replacing existing document **{logical_name}** "
                    f"({existing.get('chunk_count', 0)} chunks)…"
                )
                delete_result = svc.delete_document(
                    source_path=existing["source_path"],
                    collection=collection,
                    source_hash=existing.get("source_hash"),
                )
                if not delete_result.success:
                    status_text.warning(
                        f"Partial delete before replace: {delete_result.errors}"
                    )

        pipeline = IngestionPipeline(
            settings,
            collection=collection,
            force=force_reingest,
        )
        result = pipeline.run(
            file_path=tmp_path,
            trace=trace,
            on_progress=on_progress,
            logical_name=logical_name,
        )
        progress_bar.progress(1.0, text="✅ Complete")

        skipped = result.stages.get("integrity", {}).get("skipped", False)
        if skipped:
            status_text.warning(
                f"**{logical_name}** was skipped (identical content already indexed). "
                "Enable **Force re-ingest** to rebuild the index."
            )
        else:
            status_text.success(
                f"Successfully ingested **{logical_name}** into collection **{collection}**."
            )
    except Exception as exc:
        status_text.error(f"Ingestion failed: {exc}")
    finally:
        TraceCollector().collect(trace)
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except Exception:
            pass


def render() -> None:
    """Render the Ingestion Manager page."""
    st.header("📥 Ingestion Manager")

    st.subheader("📤 Upload & Ingest")

    col1, col2 = st.columns([3, 1])
    with col1:
        uploaded = st.file_uploader(
            "Select a file to ingest",
            type=["pdf", "txt", "md", "docx"],
            key="ingest_uploader",
        )
    with col2:
        collection = st.text_input("Collection", value="default", key="ingest_collection")

    effective_collection = collection.strip() or "default"
    replace_same_name = st.checkbox(
        "Replace same-name document",
        value=True,
        key="ingest_replace_same_name",
        help="Before ingesting, delete any existing document with the same filename in this collection.",
    )
    force_reingest = st.checkbox(
        "Force re-ingest",
        value=False,
        key="ingest_force_reingest",
        help="Re-process even when file content hash is unchanged (rebuilds vectors and BM25).",
    )

    if uploaded is not None:
        if replace_same_name:
            try:
                existing = DataService().find_by_logical_name(
                    uploaded.name,
                    effective_collection,
                )
                if existing:
                    st.info(
                        f"An existing document **{uploaded.name}** "
                        f"({existing.get('chunk_count', 0)} chunks) will be replaced on ingest."
                    )
            except Exception:
                pass

        if st.button("🚀 Start Ingestion", key="btn_ingest"):
            progress_bar = st.progress(0, text="Preparing…")
            status_text = st.empty()
            _run_ingestion(
                uploaded,
                effective_collection,
                replace_same_name,
                force_reingest,
                progress_bar,
                status_text,
            )

    st.divider()

    st.subheader("🛠️ Index Maintenance")

    maint_col1, maint_col2 = st.columns([3, 1])
    with maint_col1:
        st.caption(
            "If sparse retrieval logs warnings about missing chunk IDs, "
            "repair the BM25 index to remove orphan postings."
        )
    with maint_col2:
        if st.button("Repair BM25", key="btn_repair_bm25"):
            try:
                result = DataService().repair_bm25_index(effective_collection)
                removed = result.get("orphan_postings_removed", 0)
                st.success(f"Removed {removed} orphan BM25 posting(s).")
            except Exception as exc:
                st.error(f"BM25 repair failed: {exc}")

    st.divider()

    st.subheader("🗑️ Manage Documents")

    try:
        svc = DataService()
        docs = svc.list_documents()
    except Exception as exc:
        st.error(f"Failed to load documents: {exc}")
        return

    if not docs:
        st.info(
            "**No documents ingested yet.** "
            "Upload a PDF, TXT, MD, or DOCX file above and click \"Start Ingestion\" to begin."
        )
        return

    for idx, doc in enumerate(docs):
        display_name = doc.get("logical_name") or Path(doc["source_path"]).name
        col_info, col_btn = st.columns([4, 1])
        with col_info:
            st.markdown(
                f"**{display_name}** — "
                f"collection: `{doc.get('collection', '—')}` | "
                f"chunks: {doc['chunk_count']} | "
                f"images: {doc['image_count']}"
            )
            if doc.get("logical_name") and doc.get("source_path") != doc.get("logical_name"):
                st.caption(f"stored path: `{doc['source_path']}`")
        with col_btn:
            if st.button("🗑️ Delete", key=f"del_{idx}"):
                try:
                    result = svc.delete_document(
                        source_path=doc["source_path"],
                        collection=doc.get("collection", "default"),
                        source_hash=doc.get("source_hash"),
                    )
                    if result.success:
                        st.success(
                            f"Deleted: {result.chunks_deleted} chunks, "
                            f"{result.images_deleted} images removed."
                        )
                        st.rerun()
                    else:
                        st.warning(f"Partial delete. Errors: {result.errors}")
                except Exception as exc:
                    st.error(f"Delete failed: {exc}")
