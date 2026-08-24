type Props = {
  open: boolean;
  changes: string[];
  onDismiss: () => void;
};

export default function PlanConfigChangeDialog({ open, changes, onDismiss }: Props) {
  if (!open || !changes.length) return null;
  return (
    <div className="modal-backdrop" role="presentation" onClick={onDismiss}>
      <div className="dialog-card small" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
        <h3>需重新生成创意方案</h3>
        <p>检测到以下配置已变更，请重新点击「生成创意方案」以更新 AI 创意方案：</p>
        <ul>
          {changes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <button type="button" className="primary-btn" onClick={onDismiss}>
          知道了
        </button>
      </div>
    </div>
  );
}
