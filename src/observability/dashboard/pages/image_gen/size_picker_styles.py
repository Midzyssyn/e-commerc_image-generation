"""CSS for SizePicker dialog — aligned with SizePickerModal.tsx visual language."""

SIZE_PICKER_CSS = """
<style>
/* ── Dialog scope ───────────────────────────────────────── */
div[data-testid="stDialog"] div[data-testid="stVerticalBlock"] {
    gap: 0.35rem;
}

div[data-testid="stDialog"] [data-testid="stMarkdownContainer"] p.sp-section-label {
    font-size: 0.75rem;
    font-weight: 500;
    color: #9ca3af;
    margin: 0 0 0.5rem 0;
}

/* ── Header ─────────────────────────────────────────────── */
.sp-header-title {
    font-size: 1rem;
    font-weight: 600;
    color: #1f2937;
    margin: 0;
}
.sp-header-sub {
    font-size: 0.75rem;
    color: #9ca3af;
    margin: 0.25rem 0 0 0;
}
.sp-header-slot {
    font-size: 0.7rem;
    color: #d1d5db;
    margin: 0.15rem 0 0 0;
}

/* ── Segmented control (radio → pill tabs) ──────────────── */
div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] {
    background: rgba(243, 244, 246, 0.8);
    border-radius: 0.75rem;
    padding: 0.25rem;
}
div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] > div {
    gap: 0 !important;
    flex-direction: row !important;
}
div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] label {
    flex: 1;
    justify-content: center;
    background: transparent !important;
    border: none !important;
    border-radius: 0.5rem !important;
    padding: 0.375rem 0.5rem !important;
    font-size: 0.875rem !important;
    font-weight: 500 !important;
    color: #6b7280 !important;
    margin: 0 !important;
}
div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] label[data-checked="true"],
div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] label:has(input:checked) {
    background: #ffffff !important;
    color: #1f2937 !important;
    box-shadow: 0 1px 2px rgba(0,0,0,0.06) !important;
}
div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] label > div:first-child {
    display: none !important;
}

/* ── Scroll area ────────────────────────────────────────── */
.sp-scroll-area {
    max-height: min(380px, 55vh);
    overflow-y: auto;
    padding-right: 0.25rem;
    margin-bottom: 0.5rem;
}
.sp-scroll-area::-webkit-scrollbar { width: 4px; }
.sp-scroll-area::-webkit-scrollbar-thumb {
    background: #e5e7eb;
    border-radius: 4px;
}

/* ── Auto hero ──────────────────────────────────────────── */
.sp-auto-hero {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 2rem 1rem 1rem;
    min-height: 200px;
}
.sp-auto-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 3rem;
    height: 3rem;
    border-radius: 9999px;
    background: #eff6ff;
    color: #3b82f6;
    margin-bottom: 0.75rem;
}
.sp-auto-title {
    font-size: 0.875rem;
    font-weight: 500;
    color: #1f2937;
    margin: 0;
}
.sp-auto-desc {
    font-size: 0.75rem;
    color: #9ca3af;
    margin: 0.25rem 0 0 0;
    line-height: 1.5;
}

/* ── Grid tier buttons ──────────────────────────────────── */
div[data-testid="stDialog"] .sp-tier-grid [data-testid="stButton"] button {
    border-radius: 0.75rem !important;
    border: 1px solid rgba(229, 231, 235, 0.7) !important;
    background: rgba(255, 255, 255, 0.6) !important;
    color: #4b5563 !important;
    font-size: 0.875rem !important;
    padding: 0.5rem 0.75rem !important;
    transition: all 0.15s ease !important;
}
div[data-testid="stDialog"] .sp-tier-grid [data-testid="stButton"] button:hover {
    background: #f9fafb !important;
}
div[data-testid="stDialog"] .sp-tier-grid [data-testid="stButton"] button[kind="primary"],
div[data-testid="stDialog"] .sp-tier-grid [data-testid="stButton"] button[data-testid="baseButton-primary"] {
    border-color: #60a5fa !important;
    background: #eff6ff !important;
    color: #2563eb !important;
}

/* ── Ratio grid buttons ─────────────────────────────────── */
div[data-testid="stDialog"] .sp-ratio-grid [data-testid="stButton"] button {
    border-radius: 0.75rem !important;
    border: 1px solid rgba(229, 231, 235, 0.7) !important;
    background: rgba(255, 255, 255, 0.6) !important;
    color: #4b5563 !important;
    font-size: 0.75rem !important;
    padding: 0.625rem 0.5rem !important;
    min-height: 3.5rem !important;
    line-height: 1.2 !important;
    white-space: pre-line !important;
    transition: all 0.15s ease !important;
}
div[data-testid="stDialog"] .sp-ratio-grid [data-testid="stButton"] button[kind="primary"],
div[data-testid="stDialog"] .sp-ratio-grid [data-testid="stButton"] button[data-testid="baseButton-primary"] {
    border-color: #60a5fa !important;
    background: #eff6ff !important;
    color: #2563eb !important;
}
div[data-testid="stDialog"] .sp-ratio-custom [data-testid="stButton"] button {
    border-radius: 0.75rem !important;
    border: 1px solid rgba(229, 231, 235, 0.7) !important;
    background: rgba(255, 255, 255, 0.6) !important;
    width: 100% !important;
    font-size: 0.875rem !important;
    padding: 0.5rem !important;
}
div[data-testid="stDialog"] .sp-ratio-custom [data-testid="stButton"] button[kind="primary"],
div[data-testid="stDialog"] .sp-ratio-custom [data-testid="stButton"] button[data-testid="baseButton-primary"] {
    border-color: #60a5fa !important;
    background: #eff6ff !important;
    color: #2563eb !important;
}

/* ── Custom ratio / number inputs ───────────────────────── */
div[data-testid="stDialog"] .sp-custom-input input {
    border-radius: 0.75rem !important;
    border: 1px solid rgba(229, 231, 235, 0.7) !important;
    background: rgba(255, 255, 255, 0.6) !important;
    font-size: 0.875rem !important;
    padding: 0.5rem 0.75rem !important;
}
div[data-testid="stDialog"] .sp-custom-input input:focus {
    border-color: #93c5fd !important;
    box-shadow: none !important;
}
div[data-testid="stDialog"] .sp-custom-input label {
    font-size: 0.75rem !important;
    color: #6b7280 !important;
}

/* ── Info card ──────────────────────────────────────────── */
.sp-info-card {
    border-radius: 0.75rem;
    border: 1px solid rgba(229, 231, 235, 0.8);
    background: rgba(249, 250, 251, 0.8);
    padding: 0.75rem;
    font-size: 0.75rem;
    color: #4b5563;
    line-height: 1.6;
    display: flex;
    gap: 0.5rem;
    align-items: flex-start;
    margin-top: 0.5rem;
}
.sp-info-card svg {
    flex-shrink: 0;
    margin-top: 2px;
    color: #3b82f6;
}

/* ── Preview footer ─────────────────────────────────────── */
.sp-preview-box {
    border-radius: 1rem;
    background: #f9fafb;
    padding: 0.75rem 1rem;
    margin: 0.5rem 0;
}
.sp-preview-label {
    font-size: 0.75rem;
    color: #9ca3af;
    margin: 0;
}
.sp-preview-value {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.25rem;
}
.sp-preview-mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 1.125rem;
    font-weight: 600;
    color: #1f2937;
}
.sp-preview-warn {
    color: #eab308;
    cursor: help;
    display: inline-flex;
}
.sp-readonly {
    font-size: 0.75rem;
    color: #9ca3af;
    opacity: 0.65;
    margin: 0.25rem 0 0 0;
}

/* ── Footer actions ─────────────────────────────────────── */
div[data-testid="stDialog"] .sp-footer [data-testid="stButton"] button {
    border-radius: 0.75rem !important;
    padding: 0.625rem 1rem !important;
    font-size: 0.875rem !important;
}
div[data-testid="stDialog"] .sp-footer-cancel [data-testid="stButton"] button {
    background: #f3f4f6 !important;
    color: #4b5563 !important;
    border: none !important;
}
div[data-testid="stDialog"] .sp-footer-cancel [data-testid="stButton"] button:hover {
    background: #e5e7eb !important;
}
div[data-testid="stDialog"] .sp-footer-confirm [data-testid="stButton"] button[kind="primary"],
div[data-testid="stDialog"] .sp-footer-confirm [data-testid="stButton"] button[data-testid="baseButton-primary"] {
    background: #3b82f6 !important;
    color: #ffffff !important;
    border: none !important;
    font-weight: 500 !important;
}
div[data-testid="stDialog"] .sp-footer-confirm [data-testid="stButton"] button[kind="primary"]:hover {
    background: #2563eb !important;
}

/* ── Slot trigger button (outside dialog) ───────────────── */
.sp-trigger-wrap [data-testid="stButton"] button {
    border-radius: 0.75rem !important;
    border: 1px solid rgba(229, 231, 235, 0.6) !important;
    background: rgba(255, 255, 255, 0.5) !important;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace !important;
    font-size: 0.75rem !important;
    padding: 0.375rem 0.75rem !important;
    box-shadow: 0 1px 2px rgba(0,0,0,0.04) !important;
    transition: all 0.2s ease !important;
    text-align: left !important;
}
.sp-trigger-wrap [data-testid="stButton"] button:hover {
    background: #ffffff !important;
    border-color: #d1d5db !important;
}

.sp-times-icon {
    margin-top: 1.75rem;
    text-align: center;
    color: #d1d5db;
    font-size: 0.875rem;
}

/* ── Dark mode ──────────────────────────────────────────── */
@media (prefers-color-scheme: dark) {
    .sp-header-title { color: #f3f4f6; }
    .sp-header-sub { color: #6b7280; }
    div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] {
        background: rgba(255, 255, 255, 0.04);
    }
    div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] label[data-checked="true"],
    div[data-testid="stDialog"] .sp-segment div[data-testid="stRadio"] label:has(input:checked) {
        background: #374151 !important;
        color: #f3f4f6 !important;
    }
    .sp-auto-icon { background: rgba(59, 130, 246, 0.1); }
    .sp-auto-title { color: #e5e7eb; }
    .sp-preview-box { background: rgba(255, 255, 255, 0.03); }
    .sp-preview-mono { color: #f3f4f6; }
    .sp-info-card {
        background: rgba(255, 255, 255, 0.02);
        border-color: rgba(255, 255, 255, 0.05);
        color: #9ca3af;
    }
    div[data-testid="stDialog"] .sp-tier-grid [data-testid="stButton"] button,
    div[data-testid="stDialog"] .sp-ratio-grid [data-testid="stButton"] button {
        background: rgba(255, 255, 255, 0.03) !important;
        border-color: rgba(255, 255, 255, 0.08) !important;
        color: #d1d5db !important;
    }
    div[data-testid="stDialog"] .sp-tier-grid [data-testid="stButton"] button[kind="primary"],
    div[data-testid="stDialog"] .sp-ratio-grid [data-testid="stButton"] button[kind="primary"] {
        background: rgba(59, 130, 246, 0.1) !important;
        border-color: rgba(59, 130, 246, 0.5) !important;
        color: #93c5fd !important;
    }
}
</style>
"""

SIZE_LIMIT_TEXT = (
    "由于 Seedream 限制，最终输出会自动规整到合法尺寸：\n"
    "宽高均为 8 的倍数，最大边长 4096px，宽高比不超过 3:1，"
    "总像素在 3686400 ~ 16777216 之间。"
)

APLUS_CUSTOM_HINT = "第二档宽、高均不能小于内容画布。"

INFO_ICON_SVG = (
    '<svg width="16" height="16" fill="none" stroke="currentColor" viewBox="0 0 24 24">'
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" '
    'd="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>'
)

AUTO_ICON_SVG = (
    '<svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24">'
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" '
    'd="M13 10V3L4 14h7v7l9-11h-7z"/></svg>'
)

WARN_ICON_SVG = (
    '<svg width="20" height="20" fill="none" stroke="currentColor" viewBox="0 0 24 24">'
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" '
    'd="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>'
)
