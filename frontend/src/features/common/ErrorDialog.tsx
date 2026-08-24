type Props = {
  open: boolean;
  title?: string;
  errors: Record<string, string> | string[];
  onClose: () => void;
};

export default function ErrorDialog({ open, title = "错误详情", errors, onClose }: Props) {
  if (!open) return null;
  const lines = Array.isArray(errors)
    ? errors
    : Object.entries(errors).map(([k, v]) => `${k}: ${v}`);
  const text = lines.join("\n");

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <div className="dialog-card" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
        <h3>{title}</h3>
        {!lines.length && <p className="muted">暂无错误详情</p>}
        <pre className="code-block copyable">{text || "—"}</pre>
        <div className="actions">
          <button
            type="button"
            onClick={() => void navigator.clipboard?.writeText(text)}
            disabled={!text}
          >
            复制
          </button>
          <button type="button" className="ghost" onClick={onClose}>
            关闭
          </button>
        </div>
      </div>
    </div>
  );
}
