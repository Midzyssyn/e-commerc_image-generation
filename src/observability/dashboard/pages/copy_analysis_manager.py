"""Copy Analysis Manager page – upload Excel, run copy analysis, download results.

Layout:
1. Excel uploader + optional sheet name
2. Start Analysis button → progress bar (on_progress callback)
3. Result summary + download button
"""

from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile

import streamlit as st

_STAGE_LABELS = {
    "read": "📂 Reading Excel…",
    "processing": "🔍 Analyzing copy",
    "export": "📊 Exporting result Excel…",
}


def _run_copy_analysis(
    uploaded_file: "st.runtime.uploaded_file_manager.UploadedFile",
    sheet_name: str | None,
    progress_bar: "st.delta_generator.DeltaGenerator",
    status_text: "st.delta_generator.DeltaGenerator",
) -> dict | None:
    """Save uploaded Excel, run pipeline, return result payload for download."""
    from src.core.settings import load_settings
    from src.listing.copy_analysis.copy_pipeline import run_copy_analysis

    settings = load_settings()

    suffix = Path(uploaded_file.name).suffix or ".xlsx"
    with NamedTemporaryFile(delete=False, suffix=suffix) as tmp_in:
        tmp_in.write(uploaded_file.getbuffer())
        input_path = tmp_in.name

    with NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp_out:
        output_path = tmp_out.name

    def on_progress(stage: str, current: int, total: int, asin: str) -> None:
        if stage == "read":
            progress_bar.progress(0.05, text=_STAGE_LABELS["read"])
            status_text.caption(_STAGE_LABELS["read"])
            return
        if stage == "export":
            progress_bar.progress(0.95, text=_STAGE_LABELS["export"])
            status_text.caption(_STAGE_LABELS["export"])
            return
        if stage == "processing" and total > 0:
            frac = 0.1 + 0.85 * (current / total)
            label = _STAGE_LABELS["processing"]
            detail = f"ASIN {asin}" if asin else ""
            progress_bar.progress(frac, text=f"[{current}/{total}] {label} {detail}".strip())
            status_text.caption(f"{label} — {current}/{total} {detail}".strip())

    try:
        result = run_copy_analysis(
            file_path=input_path,
            sheet_name=sheet_name,
            output_path=output_path,
            settings=settings,
            on_progress=on_progress,
        )
        progress_bar.progress(1.0, text="✅ Complete")
        status_text.success(
            f"Analysis completed: **{result.processed_records}** succeeded, "
            f"**{result.failed_records}** failed (total **{result.total_records}**)."
        )
        output_bytes = Path(result.output_file).read_bytes()
        return {
            "success": result.success,
            "output_file": result.output_file,
            "total_records": result.total_records,
            "processed_records": result.processed_records,
            "failed_records": result.failed_records,
            "message": result.message,
            "output_bytes": output_bytes,
            "download_name": f"copy_analysis_{Path(uploaded_file.name).stem}_result.xlsx",
        }
    except Exception as exc:
        status_text.error(f"Copy analysis failed: {exc}")
        return None
    finally:
        try:
            Path(input_path).unlink(missing_ok=True)
        except Exception:
            pass


def render() -> None:
    """Render the Copy Analysis Manager page."""
    st.header("📋 Copy Analysis Manager")

    st.markdown(
        "Upload a market-research Excel file (ASIN, image URL, sub-sales), "
        "then run VLM extraction → LLM translation → LLM analysis to generate a result spreadsheet."
    )

    # ── Upload section ─────────────────────────────────────────────
    st.subheader("Upload & Analyze")

    col1, col2 = st.columns([3, 1])
    with col1:
        uploaded = st.file_uploader(
            "Select market research Excel (.xlsx)",
            type=["xlsx", "xls"],
            key="copy_analysis_uploader",
        )
    with col2:
        sheet_name = st.text_input(
            "Sheet name (optional)",
            value="",
            key="copy_analysis_sheet",
            help="Leave empty to use the first sheet.",
        )

    effective_sheet = sheet_name.strip() or None

    if uploaded is not None:
        if st.button("🚀 Start Analysis", key="btn_copy_analysis"):
            progress_bar = st.progress(0, text="Preparing…")
            status_text = st.empty()
            payload = _run_copy_analysis(uploaded, effective_sheet, progress_bar, status_text)
            if payload:
                st.session_state["copy_analysis_result"] = payload

    st.divider()

    # ── Result section ─────────────────────────────────────────────
    st.subheader("📥 Download Result")

    result = st.session_state.get("copy_analysis_result")
    if not result:
        st.info(
            "**No analysis result yet.** "
            "Upload an Excel file above and click \"Start Analysis\" to begin."
        )
        return

    col_a, col_b, col_c = st.columns(3)
    col_a.metric("Total Records", result["total_records"])
    col_b.metric("Processed", result["processed_records"])
    col_c.metric("Failed", result["failed_records"])

    st.caption(result.get("message", ""))

    st.download_button(
        label="⬇️ Download Result Excel",
        data=result["output_bytes"],
        file_name=result["download_name"],
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="btn_download_copy_analysis",
    )
