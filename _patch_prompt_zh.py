import re
from pathlib import Path

ROOT = Path(r"d:\Code\RAG-MCP\listing-RAG - 副本")
pim_path = ROOT / "src/observability/dashboard/pages/product_image_manager.py"
text = pim_path.read_text(encoding="utf-8")

# 1. session state default
old = '        "human_revision": {},\n        "upload_widget_nonce": uuid.uuid4().hex,'
new = '        "human_revision": {},\n        "product_image_prompt_zh_cache": {},\n        "upload_widget_nonce": uuid.uuid4().hex,'
if old not in text:
    raise SystemExit("session state anchor not found")
text = text.replace(old, new, 1)

# 2. helper functions after _save_human_revision_to_session
helpers = '''

def _prompt_digest(english_prompt: str) -> str:
    return hashlib.sha256((english_prompt or "").strip().encode("utf-8")).hexdigest()


def _prompt_zh_cache_key(image_type: str, variant_index: int) -> str:
    return f"{image_type}:{variant_index}"


def _read_prompt_zh_cache(cache: Dict[str, Any], key: str, digest: str) -> Optional[str]:
    entry = cache.get(key) or {}
    if entry.get("digest") == digest:
        zh = str(entry.get("zh") or "").strip()
        if zh:
            return zh
    return None


def _write_prompt_zh_cache(cache: Dict[str, Any], key: str, digest: str, zh: str) -> None:
    cache[key] = {"digest": digest, "zh": zh}


def _get_or_translate_prompt_zh(
    image_type: str,
    variant_index: int,
    english_prompt: str,
    *,
    force_refresh: bool = False,
) -> str:
  """Return Chinese translation for review; uses session cache keyed by prompt digest."""
    source = (english_prompt or "").strip()
    if not source:
        return "暂无 Prompt"

    digest = _prompt_digest(source)
    key = _prompt_zh_cache_key(image_type, variant_index)
    cache = st.session_state.setdefault("product_image_prompt_zh_cache", {})

    if not force_refresh:
        cached = _read_prompt_zh_cache(cache, key, digest)
        if cached:
            return cached

    from src.listing.image_generation.prompt_translator import PromptTranslator

    settings = _load_fresh_settings()
    zh = PromptTranslator(settings=settings).translate(source)
    if not zh:
        return "翻译失败，请稍后重试或点击刷新翻译。"
    _write_prompt_zh_cache(cache, key, digest, zh)
    return zh
'''

anchor = 'def _save_human_revision_to_session(revision: HumanRevision) -> None:\n    st.session_state["human_revision"] = revision.to_dict()\n\n\n'
if anchor not in text:
    raise SystemExit("helpers anchor not found")
text = text.replace(anchor, anchor + helpers.strip() + "\n\n\n", 1)

# 3. UI section replacement
old_ui = '''        st.markdown("**生成 Prompt**")
        revision = _human_revision_from_session()
        variant_notes = revision.variant_revision_notes.get(image_type, {}).get(variant_index, "")
        prompt_override = revision.prompt_overrides.get(image_type, {}).get(variant_index)
        display_prompt = prompt_override or item.get("prompt") or ""

        variant_notes = st.text_area(
            "修改意见（本张图片）",
            value=variant_notes,
            placeholder="例：光线再暖一些、产品角度改为 45 度…",
            height=80,
            key=f"variant_rev_{image_type}_{variant_index}",
        )
        edited_prompt = st.text_area(
            "prompt_display",
            value=display_prompt,
            height=180,
            label_visibility="collapsed",
            key=f"prompt_edit_{image_type}_{variant_index}",
        )'''

new_ui = '''        revision = _human_revision_from_session()
        variant_notes = revision.variant_revision_notes.get(image_type, {}).get(variant_index, "")
        prompt_override = revision.prompt_overrides.get(image_type, {}).get(variant_index)
        display_prompt = prompt_override or item.get("prompt") or ""

        zh_header_col, zh_refresh_col = st.columns([4, 1])
        with zh_header_col:
            st.markdown("**Prompt 中文审核**")
        with zh_refresh_col:
            refresh_zh_clicked = st.button(
                "刷新翻译",
                key=f"btn_refresh_zh_{image_type}_{variant_index}",
                width="stretch",
            )

        if refresh_zh_clicked:
            with st.spinner("正在翻译 Prompt…"):
                prompt_zh = _get_or_translate_prompt_zh(
                    image_type,
                    variant_index,
                    display_prompt,
                    force_refresh=True,
                )
        elif display_prompt.strip():
            with st.spinner("正在翻译 Prompt…"):
                prompt_zh = _get_or_translate_prompt_zh(
                    image_type,
                    variant_index,
                    display_prompt,
                )
        else:
            prompt_zh = "暂无 Prompt"

        st.text_area(
            "prompt_zh_display",
            value=prompt_zh,
            height=220,
            disabled=True,
            label_visibility="collapsed",
            key=f"prompt_zh_{image_type}_{variant_index}",
        )

        with st.expander("英文 Prompt（高级编辑）", expanded=False):
            edited_prompt = st.text_area(
                "prompt_display",
                value=display_prompt,
                height=180,
                label_visibility="collapsed",
                key=f"prompt_edit_{image_type}_{variant_index}",
            )

        variant_notes = st.text_area(
            "修改意见（本张图片）",
            value=variant_notes,
            placeholder="例：光线再暖一些、产品角度改为 45 度…",
            height=80,
            key=f"variant_rev_{image_type}_{variant_index}",
        )'''

if old_ui not in text:
    raise SystemExit("UI anchor not found")
text = text.replace(old_ui, new_ui, 1)

pim_path.write_text(text, encoding="utf-8")
print("patched product_image_manager.py")
