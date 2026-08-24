import { mediaUrl, type ImageSessionSummary } from "../../api/client";

type Props = {
  items: ImageSessionSummary[];
  activeId?: string | null;
  onRestore: (id: string) => void;
  onDelete: (id: string) => void;
  onRefresh: () => void;
};

export default function HistorySidebar({
  items,
  activeId,
  onRestore,
  onDelete,
  onRefresh,
}: Props) {
  return (
    <aside className="history-side">
      <div className="history-head">
        <h3>策划历史</h3>
        <button type="button" className="ghost" onClick={onRefresh}>
          刷新
        </button>
      </div>
      <ul>
        {items.length === 0 && <li className="muted">暂无会话</li>}
        {items.map((it) => {
          const thumb = mediaUrl(it.thumbnail_url);
          return (
            <li key={it.id} className={it.id === activeId ? "active" : ""}>
              <button type="button" className="linkish" onClick={() => onRestore(it.id)}>
                {thumb && <img className="hist-thumb" src={thumb} alt="" />}
                <strong>{it.product_name || it.title}</strong>
                <span>
                  {it.status} · {it.mode}
                </span>
                <span className="muted">{it.updated_at?.slice(0, 19)}</span>
              </button>
              <button type="button" className="danger-text" onClick={() => onDelete(it.id)}>
                删
              </button>
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
