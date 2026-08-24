import { useEffect, useMemo, useState } from "react";
import type { FormSlotSchema, ImageSessionResponse } from "../../api/client";
import SlotSizeFields from "./SlotSizeFields";

type AnalysisFields = {
  category?: string;
  material?: string;
  benefit?: string;
  differentiation?: string;
  forbidden?: string;
  persona?: string;
  scene?: string;
};

type PlanEdit = {
  persona?: string;
  scene?: string;
  description?: string;
  description_full?: string;
};

type Props = {
  session: ImageSessionResponse | null;
  formSlots: FormSlotSchema[];
  selectedTypes: string[];
  toggleType: (t: string) => void;
  fieldValues: Record<string, Record<string, string>>;
  setField: (imageType: string, key: string, value: string) => void;
  planEdits: Record<string, PlanEdit>;
  setPlanEdit: (imageType: string, key: keyof PlanEdit, value: string) => void;
  analysisEdits: AnalysisFields;
  setAnalysisField: (key: keyof AnalysisFields, value: string) => void;
  layoutRules: Record<string, string>;
  setLayoutRule: (imageType: string, text: string) => void;
  saveStatusLabel?: string;
  onPlan: () => void;
  onRefill: () => void;
  onRefillSlot: (imageType: string) => void;
  onMergeDescription: (imageType: string) => void;
  onResetRevision: () => void;
  onApplySlotSize: (imageType: string, patch: Record<string, unknown>) => void;
  onSlotPreview: (imageType: string) => void;
  onBuildPrompt: (imageType: string) => void;
  canPlan: boolean;
  busy: boolean;
  hints: Record<string, string>;
  showJson: boolean;
  setShowJson: (v: boolean) => void;
};

export default function PlanPanel({
  session,
  formSlots,
  selectedTypes,
  toggleType,
  fieldValues,
  setField,
  planEdits,
  setPlanEdit,
  analysisEdits,
  setAnalysisField,
  layoutRules,
  setLayoutRule,
  saveStatusLabel,
  onPlan,
  onRefill,
  onRefillSlot,
  onMergeDescription,
  onResetRevision,
  onApplySlotSize,
  onSlotPreview,
  onBuildPrompt,
  canPlan,
  busy,
  hints,
  showJson,
  setShowJson,
}: Props) {
  const [activeType, setActiveType] = useState<string | null>(null);

  const planItems = useMemo(() => {
    const map: Record<string, Record<string, unknown>> = {};
    for (const raw of (session?.plan?.image_plan as Array<Record<string, unknown>>) || []) {
      const t = String(raw.image_type || "");
      if (t) map[t] = raw;
    }
    return map;
  }, [session?.plan]);

  useEffect(() => {
    if (!formSlots.length) {
      setActiveType(null);
      return;
    }
    const ids = formSlots.map((s) => s.image_type);
    if (activeType && ids.includes(activeType)) return;
    const preferred = formSlots.find((s) => !s.skipped) || formSlots[0];
    setActiveType(preferred?.image_type ?? null);
  }, [formSlots, activeType]);

  const activeSlot = useMemo(
    () => formSlots.find((s) => s.image_type === activeType) || null,
    [formSlots, activeType],
  );

  const pe = activeType ? planEdits[activeType] || {} : {};
  const item = activeType ? planItems[activeType] : undefined;
  const zh = activeType ? (session?.template_copy_zh_hints_map || {})[activeType] || {} : {};
  const activePrompt = useMemo(() => {
    if (!activeType) return "";
    const prompts = session?.prompts || [];
    const match =
      prompts.find(
        (p) =>
          String(p.image_type || "") === activeType && Number(p.variant_index ?? 0) === 0,
      ) || prompts.find((p) => String(p.image_type || "") === activeType);
    return String(match?.prompt || "").trim();
  }, [activeType, session?.prompts]);

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>2. AI 创意方案</h2>
        {saveStatusLabel ? <span className="muted save-status">{saveStatusLabel}</span> : null}
      </div>
      {hints.plan && <p className="hint">{hints.plan}</p>}
      <div className="actions">
        <button type="button" onClick={onPlan} disabled={busy || !canPlan}>
          生成创意方案
        </button>
        <button type="button" onClick={onRefill} disabled={busy || !session?.plan}>
          重新填充模板文案
        </button>
        <button type="button" className="ghost" onClick={onResetRevision} disabled={busy || !session}>
          重置人工修改
        </button>
      </div>
      {!canPlan && (
        <p className="banner">请先完成品牌提色、细节参考图与完整店铺套装，再生成创意方案。</p>
      )}

      {session?.fill_warnings?.length ? (
        <ul className="warn-list">
          {session.fill_warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}
      {session?.fill_errors?.length ? (
        <ul className="error-list">
          {session.fill_errors.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}

      {session?.plan && (
        <div className="analysis-box">
          <h3>商品分析</h3>
          <div className="grid-2">
            {(
              [
                ["category", "品类"],
                ["material", "材质"],
                ["benefit", "卖点"],
                ["differentiation", "差异"],
                ["forbidden", "禁用"],
                ["persona", "画像"],
                ["scene", "场景"],
              ] as const
            ).map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  value={analysisEdits[key] || ""}
                  onChange={(e) => setAnalysisField(key, e.target.value)}
                />
              </label>
            ))}
          </div>
        </div>
      )}

      <h3 className="subhead">图片规划</h3>
      {formSlots.length === 0 ? (
        <p className="muted">暂无图片类型，请先生成创意方案。</p>
      ) : (
        <div className="plan-split">
          <nav className="plan-type-nav" aria-label="图片类型">
            {formSlots.map((slot) => {
              const label = slot.slot_label || slot.image_type;
              const active = activeType === slot.image_type;
              return (
                <div
                  key={slot.image_type}
                  className={`plan-type-item${active ? " active" : ""}`}
                >
                  <label className="inline-check" onClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={selectedTypes.includes(slot.image_type)}
                      onChange={() => toggleType(slot.image_type)}
                    />
                  </label>
                  <button
                    type="button"
                    className="plan-type-select"
                    onClick={() => setActiveType(slot.image_type)}
                  >
                    <span className="plan-type-label">
                      {label}
                      {slot.skipped ? <em className="muted">（跳过）</em> : null}
                    </span>
                  </button>
                </div>
              );
            })}
          </nav>

          <div className="plan-type-detail">
            {!activeSlot || !activeType ? (
              <p className="muted">请选择图片类型</p>
            ) : (
              <>
                <h4 className="plan-type-detail-title">
                  {activeSlot.slot_label || activeSlot.image_type}
                </h4>
                <div className="slot-dual">
                  <div className="slot-col">
                    <h4>创意规划</h4>
                    {hints[`slot_${activeType}`] && (
                      <p className="hint">{hints[`slot_${activeType}`]}</p>
                    )}
                    <label>
                      画面概览
                      <textarea
                        rows={2}
                        value={pe.description || ""}
                        onChange={(e) => setPlanEdit(activeType, "description", e.target.value)}
                      />
                    </label>
                    <button
                      type="button"
                      className="ghost"
                      disabled={busy}
                      onClick={() => onMergeDescription(activeType)}
                    >
                      智能合并到完整描述
                    </button>
                    <label>
                      完整创意描述
                      <textarea
                        rows={5}
                        value={pe.description_full || String(item?.description || "")}
                        onChange={(e) =>
                          setPlanEdit(activeType, "description_full", e.target.value)
                        }
                      />
                    </label>
                    <div className="grid-2">
                      <label>
                        Persona
                        <input
                          value={pe.persona || ""}
                          onChange={(e) => setPlanEdit(activeType, "persona", e.target.value)}
                        />
                      </label>
                      <label>
                        Scene
                        <input
                          value={pe.scene || ""}
                          onChange={(e) => setPlanEdit(activeType, "scene", e.target.value)}
                        />
                      </label>
                    </div>
                    <SlotSizeFields
                      key={activeType}
                      imageType={activeType}
                      item={item}
                      disabled={busy}
                      onApply={(patch) => onApplySlotSize(activeType, patch)}
                    />
                  </div>

                  <div className="slot-col">
                    <h4>模板文案</h4>
                    {!activeSlot.skipped &&
                      activeSlot.fields.map((f) => (
                        <label key={f.key}>
                          {f.label}
                          {f.required ? " *" : ""}
                          {f.type === "select" ? (
                            <select
                              value={fieldValues[activeType]?.[f.key] || ""}
                              onChange={(e) => setField(activeType, f.key, e.target.value)}
                            >
                              <option value="">—</option>
                              {f.options.map((o) => (
                                <option key={o} value={o}>
                                  {o}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <input
                              value={fieldValues[activeType]?.[f.key] || ""}
                              onChange={(e) => setField(activeType, f.key, e.target.value)}
                            />
                          )}
                          {zh[f.key] != null && (
                            <span className="zh-hint">中文：{String(zh[f.key])}</span>
                          )}
                        </label>
                      ))}
                    <details>
                      <summary>固定布局规则</summary>
                      <textarea
                        rows={3}
                        value={layoutRules[activeType] || ""}
                        onChange={(e) => setLayoutRule(activeType, e.target.value)}
                      />
                    </details>
                    <div className="actions">
                      <button
                        type="button"
                        className="ghost"
                        disabled={busy || activeSlot.skipped}
                        onClick={() => onRefillSlot(activeType)}
                      >
                        仅重填本槽文案
                      </button>
                    </div>
                  </div>
                </div>

                <div className="actions">
                  <button
                    type="button"
                    disabled={busy || activeSlot.skipped || !session?.plan}
                    onClick={() => onSlotPreview(activeType)}
                  >
                    预览 / 重新预览
                  </button>
                </div>

                <div className="final-prompt-box">
                  <div className="final-prompt-head">
                    <h4>生图总 Prompt</h4>
                    <button
                      type="button"
                      className="ghost"
                      disabled={busy || activeSlot.skipped || !session?.plan}
                      onClick={() => onBuildPrompt(activeType)}
                    >
                      {activePrompt ? "刷新总 Prompt" : "生成总 Prompt"}
                    </button>
                  </div>
                  {activePrompt ? (
                    <pre className="code-block copyable">{activePrompt}</pre>
                  ) : (
                    <p className="muted">
                      点击上方按钮组装本槽即将用于生图的英文终稿（会调用 PromptAgent，不真正生图）。
                    </p>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      )}

      <button type="button" className="ghost" onClick={() => setShowJson(!showJson)}>
        {showJson ? "收起 JSON" : "高级：查看 JSON"}
      </button>
      {showJson && session?.plan && (
        <pre className="code-block">{JSON.stringify(session.plan, null, 2)}</pre>
      )}
    </section>
  );
}
