import { useMemo, useState } from "react";
import { mediaUrl, type GeneratedImageItem, type ImageSessionResponse } from "../../api/client";

type Props = {
  session: ImageSessionResponse | null;
  onTranslate: (imageType: string, variantIndex: number, english: string) => void;
  onMerge: (imageType: string, variantIndex: number, english: string, notes: string) => void;
  onApplyZh: (imageType: string, variantIndex: number, english: string, chinese: string) => void;
  onApplyAndRegen: (
    imageType: string,
    variantIndex: number,
    english: string,
    chinese: string,
    notes: string,
    imagePath: string,
  ) => void;
  onSetIterationAndRegen: (imageType: string, variantIndex: number, imagePath: string) => void;
  busy: boolean;
};

export default function GalleryPanel({
  session,
  onTranslate,
  onMerge,
  onApplyZh,
  onApplyAndRegen,
  onSetIterationAndRegen,
  busy,
}: Props) {
  const [active, setActive] = useState<GeneratedImageItem | null>(null);
  const [promptZh, setPromptZh] = useState("");
  const [promptEn, setPromptEn] = useState("");
  const [notes, setNotes] = useState("");
  const [showFramework, setShowFramework] = useState(false);

  const images = session?.generated || [];
  const prompts = session?.prompts || [];

  const grouped = useMemo(() => {
    const map = new Map<string, GeneratedImageItem[]>();
    for (const img of images) {
      const key = String(img.image_type || "unknown");
      const list = map.get(key) || [];
      list.push(img);
      map.set(key, list);
    }
    return Array.from(map.entries());
  }, [images]);

  function open(item: GeneratedImageItem) {
    setActive(item);
    const itype = String(item.image_type || "");
    const v = Number(item.variant_index ?? 0);
    const match = prompts.find(
      (p) => String(p.image_type) === itype && Number(p.variant_index ?? 0) === v,
    );
    const en = String(match?.prompt || "");
    setPromptEn(en);
    const hr = session?.human_revision || {};
    const zhNested = (hr.prompt_zh_overrides || {}) as Record<string, Record<string, string>>;
    const ovNested = (hr.prompt_overrides || {}) as Record<string, Record<string, string>>;
    setPromptZh(zhNested[itype]?.[String(v)] || String(match?.prompt_zh || ""));
    if (ovNested[itype]?.[String(v)]) setPromptEn(ovNested[itype][String(v)]);
    const nested = (hr.variant_revision_notes || {}) as Record<string, Record<string, string>>;
    setNotes(nested[itype]?.[String(v)] || "");
  }

  const activePrompt = useMemo(() => {
    if (!active) return null;
    return prompts.find(
      (p) =>
        String(p.image_type) === String(active.image_type) &&
        Number(p.variant_index ?? 0) === Number(active.variant_index ?? 0),
    );
  }, [active, prompts]);

  return (
    <section className="panel gallery-layout">
      <h2>4. 生成结果</h2>
      {!images.length && <p className="muted">尚无生成图</p>}

      <div className="gallery-main">
        <div className="gallery-groups">
          {grouped.map(([type, items]) => (
            <div key={type} className="gallery-group">
              <h3 className="subhead">{type}</h3>
              <div className="gallery-grid">
                {items.map((img) => {
                  const url = mediaUrl(img.media_url);
                  const selected =
                    active?.path === img.path &&
                    Number(active?.variant_index ?? 0) === Number(img.variant_index ?? 0);
                  return (
                    <button
                      key={`${img.path}-${img.variant_index}`}
                      type="button"
                      className={`gallery-card ${selected ? "on" : ""}`}
                      onClick={() => open(img)}
                    >
                      {url ? <img src={url} alt={img.image_type || ""} /> : <div className="ph" />}
                      <span>#{img.variant_index ?? 0}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>

        {active && (
          <div className="drawer sticky-detail">
            <h3>图片详情</h3>
            <p className="muted">
              {active.image_type} · variant {active.variant_index ?? 0}
            </p>
            {mediaUrl(active.media_url) && (
              <img className="drawer-img" src={mediaUrl(active.media_url)!} alt="" />
            )}
            <p>
              <strong>标题</strong>
              <br />
              {String(activePrompt?.title || "—")}
            </p>
            <p>
              <strong>副标题</strong>
              <br />
              {String(activePrompt?.subtitle || "—")}
            </p>
            <a
              className="link"
              href={mediaUrl(active.media_url) || "#"}
              download
              target="_blank"
              rel="noreferrer"
            >
              下载图片
            </a>

            <button
              type="button"
              className="ghost"
              onClick={() => setShowFramework((v) => !v)}
            >
              {showFramework ? "收起模板渲染框架" : "模板渲染框架（含用户填写字段）"}
            </button>
            {showFramework && (
              <pre className="code-block">
                {String(activePrompt?.template_framework || activePrompt?.rendered_template || "—")}
              </pre>
            )}

            <label>
              Prompt 中文编辑
              <textarea rows={5} value={promptZh} onChange={(e) => setPromptZh(e.target.value)} />
            </label>
            <details>
              <summary>实际发送 Prompt（上次生成，只读）</summary>
              <pre className="code-block">{promptEn || "—"}</pre>
            </details>
            <label>
              变体备注
              <input value={notes} onChange={(e) => setNotes(e.target.value)} />
            </label>
            <div className="actions">
              <button
                type="button"
                disabled={busy || !active.image_type}
                onClick={() =>
                  onApplyAndRegen(
                    String(active.image_type),
                    Number(active.variant_index ?? 0),
                    promptEn,
                    promptZh,
                    notes,
                    active.path,
                  )
                }
              >
                应用修改并重新生成
              </button>
              <button
                type="button"
                disabled={busy || !active.image_type}
                onClick={() =>
                  onMerge(
                    String(active.image_type),
                    Number(active.variant_index ?? 0),
                    promptEn,
                    notes,
                  )
                }
              >
                智能合并 Prompt
              </button>
              <button
                type="button"
                className="ghost"
                disabled={busy || !active.image_type}
                onClick={() =>
                  onTranslate(String(active.image_type), Number(active.variant_index ?? 0), promptEn)
                }
              >
                刷新翻译
              </button>
              <button
                type="button"
                className="ghost"
                disabled={busy || !active.image_type}
                onClick={() =>
                  onApplyZh(
                    String(active.image_type),
                    Number(active.variant_index ?? 0),
                    promptEn,
                    promptZh,
                  )
                }
              >
                仅应用 ZH→EN
              </button>
              <button
                type="button"
                className="ghost"
                disabled={busy || !active.image_type || !active.path}
                onClick={() =>
                  onSetIterationAndRegen(
                    String(active.image_type),
                    Number(active.variant_index ?? 0),
                    active.path,
                  )
                }
              >
                修改图片（以本图为底）
              </button>
              <button type="button" className="ghost" onClick={() => setActive(null)}>
                关闭
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
