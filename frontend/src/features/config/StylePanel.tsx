import { mediaUrl, type BrandPaletteSummary } from "../../api/client";

type Props = {
  brandPalette?: BrandPaletteSummary | null;
  busy: boolean;
  onUploadExtract: (file: File) => void;
  onClearPalette: () => void;
  previewUrl?: string | null;
  hint?: string;
};

function RoleSwatches({
  background,
  textColors,
  componentColors,
  palette,
}: {
  background?: string;
  textColors?: string[];
  componentColors?: string[];
  palette?: string[];
}) {
  const rows: { label: string; colors: string[] }[] = [
    { label: "背景", colors: background ? [background] : [] },
    { label: "字体", colors: textColors || [] },
    { label: "组件", colors: componentColors || [] },
  ];
  const hasRoles = rows.some((r) => r.colors.length > 0);
  if (!hasRoles && palette?.length) {
    return (
      <div className="role-swatches">
        <div className="role-row">
          <span>色板</span>
          <div className="swatches large">
            {palette.map((c, idx) => (
              <i key={`${c}-${idx}`} style={{ background: c }} title={c} />
            ))}
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="role-swatches">
      {rows.map((r) =>
        r.colors.length ? (
          <div key={r.label} className="role-row">
            <span>{r.label}</span>
            <div className="swatches large">
              {r.colors.map((c, idx) => (
                <i key={`${r.label}-${c}-${idx}`} style={{ background: c }} title={c} />
              ))}
            </div>
          </div>
        ) : null,
      )}
    </div>
  );
}

export default function StylePanel({
  brandPalette,
  busy,
  onUploadExtract,
  onClearPalette,
  previewUrl,
  hint,
}: Props) {
  return (
    <div className="style-panel">
      <h3 className="subhead">品牌氛围</h3>
      {hint && <p className="hint">{hint}</p>}

      <div className="vision-extract-box">
        <strong>上传品牌配色参考图 → 视觉提色</strong>
        <p className="muted">上传已有主图/A+ 成品，提取图上文案与 UI 组件色（非商品本体色）。</p>
        <div className="row-actions">
          <label className="file-row inline">
            选择图片并提色
            <input
              type="file"
              accept="image/*"
              disabled={busy}
              onChange={(e) => e.target.files?.[0] && onUploadExtract(e.target.files[0])}
            />
          </label>
          {brandPalette?.ready && (
            <button type="button" className="ghost" disabled={busy} onClick={onClearPalette}>
              清除配色
            </button>
          )}
        </div>
        {brandPalette?.ready && (
          <div className="extract-result">
            <div className="extract-meta dual">
              {mediaUrl(brandPalette.source_media_url) && (
                <div>
                  <p className="muted">原图</p>
                  <img
                    className="extract-thumb"
                    src={mediaUrl(brandPalette.source_media_url)!}
                    alt="提色源图"
                  />
                </div>
              )}
              {(previewUrl || mediaUrl(brandPalette.rendered_style_ref_url)) && (
                <div>
                  <p className="muted">风格板</p>
                  <img
                    className="extract-thumb"
                    src={previewUrl || mediaUrl(brandPalette.rendered_style_ref_url)!}
                    alt="风格参考"
                  />
                </div>
              )}
              <div>
                <p>
                  来源：{" "}
                  <strong className={brandPalette.vision_used ? "ok" : "warn"}>
                    {brandPalette.extraction_source || "unknown"}
                  </strong>
                  {brandPalette.vision_used ? "（视觉模型）" : "（非视觉）"}
                </p>
                {brandPalette.warning && <p className="banner">{brandPalette.warning}</p>}
                <p className="muted">字体：{brandPalette.typography || "—"}</p>
                <RoleSwatches
                  background={brandPalette.background}
                  textColors={brandPalette.text_colors}
                  componentColors={brandPalette.component_colors}
                  palette={brandPalette.palette}
                />
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
