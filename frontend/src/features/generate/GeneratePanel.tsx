import { useMemo } from "react";
import type { ImageSessionResponse, JobResponse } from "../../api/client";

type Props = {
  dryRun: boolean;
  setDryRun: (v: boolean) => void;
  batchSets: number;
  setBatchSets: (n: number) => void;
  selectedTypes: string[];
  onPreview: () => void;
  onFull: () => void;
  onSlotPreview: (imageType: string) => void;
  onSlotRerun: (imageType: string) => void;
  busy: boolean;
  job: JobResponse | null;
  session: ImageSessionResponse | null;
  hints: Record<string, string>;
  canGenerate: boolean;
  onShowErrors?: (errors: Record<string, string>) => void;
};

function slotStatus(
  session: ImageSessionResponse | null,
  job: JobResponse | null,
  imageType: string,
): { label: string; cls: string } {
  const gens = (session?.generated || []).filter((g) => g.image_type === imageType);
  const err = session?.error || "";
  if (job?.status === "running") return { label: "生成中", cls: "st-run" };
  if (err && err.toLowerCase().includes(imageType.toLowerCase())) {
    return { label: "失败", cls: "st-fail" };
  }
  if (gens.length) return { label: `成功 ${gens.length}`, cls: "st-ok" };
  return { label: "未生成", cls: "st-idle" };
}

export default function GeneratePanel({
  dryRun,
  setDryRun,
  batchSets,
  setBatchSets,
  selectedTypes,
  onPreview,
  onFull,
  onSlotPreview,
  onSlotRerun,
  busy,
  job,
  session,
  hints,
  canGenerate,
  onShowErrors,
}: Props) {
  const stage = job?.stages?.[0];
  const progress = (stage?.output?.progress as Array<Record<string, unknown>>) || [];
  const last = progress[progress.length - 1];
  const pct =
    last && Number(last.total) > 0
      ? Math.round((Number(last.current) / Number(last.total)) * 100)
      : job?.status === "running"
        ? 5
        : job?.status === "ok"
          ? 100
          : 0;

  const hasPreview = Boolean(session?.generated?.length);
  const errorMap = useMemo(() => {
    const map: Record<string, string> = {};
    if (session?.error) map.session = session.error;
    for (const s of job?.stages || []) {
      if (s.error) map[s.step_id] = s.error;
    }
    return map;
  }, [session?.error, job?.stages]);

  return (
    <section className="panel">
      <h2>3. 生图</h2>
      {hints.generate && <p className="hint">{hints.generate}</p>}
      <label className="inline-check">
        <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
        Dry-run（不真正调用生图）
      </label>
      <label>
        套数
        <input
          type="number"
          min={1}
          max={5}
          value={batchSets}
          onChange={(e) => setBatchSets(Number(e.target.value) || 1)}
        />
      </label>
      <div className="actions">
        <button type="button" onClick={onPreview} disabled={busy || !canGenerate}>
          {hasPreview ? `重新预览（${selectedTypes.length || 0} 槽）` : `预览生成（${selectedTypes.length || 0} 槽）`}
        </button>
        <button type="button" onClick={onFull} disabled={busy || !canGenerate}>
          全量生成
        </button>
      </div>

      <h3 className="subhead">生成状态</h3>
      <div className="status-strip">
        {selectedTypes.map((t) => {
          const st = slotStatus(session, job, t);
          return (
            <div key={t} className={`status-row ${st.cls}`}>
              <strong>{t}</strong>
              <span>{st.label}</span>
            </div>
          );
        })}
      </div>
      {Object.keys(errorMap).length > 0 && (
        <button type="button" className="ghost" onClick={() => onShowErrors?.(errorMap)}>
          查看错误详情
        </button>
      )}

      <h3 className="subhead">按槽</h3>
      <div className="chip-row">
        {selectedTypes.map((t) => (
          <span key={t} className="slot-gen">
            {t}
            <button type="button" disabled={busy} onClick={() => onSlotPreview(t)}>
              预览
            </button>
            <button type="button" disabled={busy} onClick={() => onSlotRerun(t)}>
              重跑
            </button>
          </span>
        ))}
      </div>
      {job && (
        <div className="progress-box">
          <p>
            Job {job.id.slice(0, 8)}… · {job.status}
            {stage?.status ? ` · stage ${stage.status}` : ""}
          </p>
          <div className="progress-bar">
            <i style={{ width: `${pct}%` }} />
          </div>
          {last && (
            <p className="muted">
              {String(last.stage)} {String(last.current)}/{String(last.total)}{" "}
              {String(last.label || "")}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
