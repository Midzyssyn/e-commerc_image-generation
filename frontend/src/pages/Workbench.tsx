import { useCallback, useEffect, useMemo, useState } from "react";
import {
  applyBrandPalette,
  applyStyleEdit,
  buildImageSessionPrompts,
  createImageSession,
  createShopLayout,
  deleteImageSession,
  deleteShopLayout,
  fetchFormSchema,
  fetchHints,
  fetchMarketplaces,
  fetchModels,
  fetchSizeProfiles,
  generateImageSession,
  getImageSession,
  getJob,
  getShopLayoutSlots,
  ingestShopLayout,
  listImageSessions,
  listLayoutAssets,
  listShopLayouts,
  mediaUrl,
  patchImageSession,
  planImageSession,
  refillCopy,
  resetImageSession,
  revisionAction,
  uploadImage,
  type FormSlotSchema,
  type ImageSessionResponse,
  type ImageSessionSummary,
  type JobResponse,
  type LayoutAsset,
  type Marketplace,
  type ModelInfo,
  type ShopLayoutPack,
  type ShopLayoutSlot,
  type StyleEditState,
} from "../api/client";
import ErrorDialog from "../features/common/ErrorDialog";
import PlanConfigChangeDialog from "../features/common/PlanConfigChangeDialog";
import ConfigPanel from "../features/config/ConfigPanel";
import GalleryPanel from "../features/gallery/GalleryPanel";
import GeneratePanel from "../features/generate/GeneratePanel";
import HistorySidebar from "../features/history/HistorySidebar";
import PlanPanel from "../features/plan/PlanPanel";
import { useSessionAutoSave } from "../features/plan/useSessionAutoSave";

type ErrorDialogState = {
  open: boolean;
  title: string;
  errors: Record<string, string> | string[];
};

type Step = 1 | 2 | 3 | 4;
const STEPS: { id: Step; label: string }[] = [
  { id: 1, label: "配置" },
  { id: 2, label: "方案" },
  { id: 3, label: "生图" },
  { id: 4, label: "画廊" },
];

type AnalysisFields = {
  category?: string;
  material?: string;
  benefit?: string;
  differentiation?: string;
  forbidden?: string;
  persona?: string;
  scene?: string;
};

type Props = { operatorId: string; onLogout: () => void };

export default function Workbench({ operatorId, onLogout }: Props) {
  const [step, setStep] = useState<Step>(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [session, setSession] = useState<ImageSessionResponse | null>(null);
  const [job, setJob] = useState<JobResponse | null>(null);
  const [history, setHistory] = useState<ImageSessionSummary[]>([]);
  const [models, setModels] = useState<ModelInfo | null>(null);
  const [hints, setHints] = useState<Record<string, string>>({});

  const [productName, setProductName] = useState("Ceramic Coffee Mug");
  const [productBrief, setProductBrief] = useState("");
  const [generationMode, setGenerationMode] = useState("main_image");
  const [marketplace, setMarketplace] = useState("amazon_us");
  const [marketplaces, setMarketplaces] = useState<Marketplace[]>([]);
  const [forbidden, setForbidden] = useState("No watermark, no logo overlay");
  const [selectedStyleIds, setSelectedStyleIds] = useState<string[]>([]);
  const [styleEditState, setStyleEditState] = useState<StyleEditState>({});
  const [stylePreviewUrl, setStylePreviewUrl] = useState<string | null>(null);
  const [detailPaths, setDetailPaths] = useState<string[]>([]);
  const [compositionPaths, setCompositionPaths] = useState<string[]>([]);

  const [shops, setShops] = useState<ShopLayoutPack[]>([]);
  const [selectedShopId, setSelectedShopId] = useState("");
  const [layoutSlots, setLayoutSlots] = useState<ShopLayoutSlot[]>([]);
  const [layoutAssets, setLayoutAssets] = useState<LayoutAsset[]>([]);
  const [newShopName, setNewShopName] = useState("");
  const [sizeProfiles, setSizeProfiles] = useState<
    { profile_id?: string; label?: string; width?: number; height?: number }[]
  >([]);
  const [selectedSizeIds, setSelectedSizeIds] = useState<string[]>([]);

  const [formSlots, setFormSlots] = useState<FormSlotSchema[]>([]);
  const [selectedTypes, setSelectedTypes] = useState<string[]>([]);
  const [fieldValues, setFieldValues] = useState<Record<string, Record<string, string>>>({});
  const [planEdits, setPlanEdits] = useState<
    Record<
      string,
      { persona?: string; scene?: string; description?: string; description_full?: string }
    >
  >({});
  const [analysisEdits, setAnalysisEdits] = useState<AnalysisFields>({});
  const [layoutRules, setLayoutRules] = useState<Record<string, string>>({});
  const [showJson, setShowJson] = useState(false);
  const [dryRun, setDryRun] = useState(false);
  const [batchSets, setBatchSets] = useState(1);
  const [configDialogOpen, setConfigDialogOpen] = useState(false);
  const [configChanges, setConfigChanges] = useState<string[]>([]);
  const [dismissedFp, setDismissedFp] = useState("");
  const [errorDialog, setErrorDialog] = useState<ErrorDialogState>({
    open: false,
    title: "错误详情",
    errors: [],
  });

  const openErrorDialog = useCallback(
    (title: string, errors: Record<string, string> | string[]) => {
      setErrorDialog({ open: true, title, errors });
    },
    [],
  );

  const closeErrorDialog = useCallback(() => {
    setErrorDialog((prev) => ({ ...prev, open: false }));
  }, []);

  const reportSessionSoftFail = useCallback(
    (s: ImageSessionResponse, title = "规划未完全成功") => {
      const lines: string[] = [];
      if (s.error) lines.push(s.error);
      for (const fe of s.fill_errors || []) lines.push(fe);
      if (lines.length) openErrorDialog(title, lines);
    },
    [openErrorDialog],
  );

  const withBusy = useCallback(
    async (fn: () => Promise<void>) => {
      setBusy(true);
      setError(null);
      try {
        await fn();
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        setError(msg);
        openErrorDialog("操作失败", [msg]);
      } finally {
        setBusy(false);
      }
    },
    [openErrorDialog],
  );

  const refreshHistory = useCallback(async () => {
    setHistory(await listImageSessions());
  }, []);

  const loadCatalogs = useCallback(async () => {
    const [m, h, modelsInfo, slots, assets, sizes] = await Promise.all([
      fetchMarketplaces(),
      fetchHints().catch(() => ({})),
      fetchModels().catch(() => null),
      getShopLayoutSlots(generationMode),
      listLayoutAssets().catch(() => []),
      fetchSizeProfiles("aplus").catch(() => ({ profiles: [] })),
    ]);
    setMarketplaces(m);
    setHints(h);
    setModels(modelsInfo);
    setLayoutSlots(slots.slots || []);
    setLayoutAssets(assets);
    setSizeProfiles(sizes.profiles || []);
    setShops(await listShopLayouts(generationMode).catch(() => []));
  }, [generationMode]);

  useEffect(() => {
    void loadCatalogs().catch((e) => {
      const msg = String(e);
      setError(msg);
      openErrorDialog("目录加载失败", [msg]);
    });
    void refreshHistory().catch(() => undefined);
  }, [loadCatalogs, refreshHistory, openErrorDialog]);

  useEffect(() => {
    void getShopLayoutSlots(generationMode)
      .then((r) => setLayoutSlots(r.slots || []))
      .catch(() => undefined);
    void listShopLayouts(generationMode)
      .then(setShops)
      .catch(() => undefined);
  }, [generationMode]);

  const brandReady = Boolean(session?.brand_palette?.ready || styleEditState.palette?.length);
  const selectedShop = shops.find((s) => s.shop_id === selectedShopId);
  const shopComplete = Boolean(selectedShopId && selectedShop?.complete_for_mode === true);
  const canPlan = Boolean(brandReady && detailPaths.length >= 1 && shopComplete && productName.trim());

  useEffect(() => {
    if (!session?.plan) {
      setConfigChanges([]);
      setConfigDialogOpen(false);
      return;
    }
    const changes: string[] = [];
    const genSite = session.plan_generated_marketplace_site_id || "";
    if (genSite && marketplace && genSite !== marketplace) {
      const from = marketplaces.find((m) => m.site_id === genSite)?.display_name || genSite;
      const to = marketplaces.find((m) => m.site_id === marketplace)?.display_name || marketplace;
      changes.push(`应用站点（${from} → ${to}）`);
    }

    const planShop = String(session.plan_generated_selected_shop_id || "");
    if (planShop && planShop !== selectedShopId) {
      changes.push("店铺排版套装");
    }

    const planStyleIds = (session.plan_generated_selected_style_ids || []).join(",");
    const nowStyleIds = selectedStyleIds.join(",");
    const planSrc = String(session.plan_generated_style_source_path || "");
    const nowSrc = String(
      styleEditState.source_image_path || session.brand_palette?.source_image_path || "",
    );
    if (planStyleIds !== nowStyleIds || (planSrc && nowSrc && planSrc !== nowSrc)) {
      changes.push("品牌氛围");
    }

    const fp = changes.join("|");
    setConfigChanges(changes);
    if (changes.length && fp !== dismissedFp) setConfigDialogOpen(true);
    else if (!changes.length) setConfigDialogOpen(false);
  }, [
    session,
    marketplace,
    marketplaces,
    selectedStyleIds,
    styleEditState,
    selectedShopId,
    dismissedFp,
  ]);

  async function pollJob(jobId: string) {
    for (let i = 0; i < 600; i++) {
      const j = await getJob(jobId);
      setJob(j);
      if (j.status === "ok" || j.status === "error" || j.status === "empty") return j;
      await new Promise((r) => setTimeout(r, 1500));
    }
    return getJob(jobId);
  }

  const applySessionToState = useCallback((s: ImageSessionResponse) => {
    setSession(s);
    const req = s.request || {};
    setProductName(String(req.product_name || ""));
    setProductBrief(String(req.product_brief || ""));
    setGenerationMode(String(req.generation_mode || "main_image"));
    setMarketplace(String(req.marketplace_site_id || "amazon_us"));
    setForbidden(String(req.forbidden_elements || ""));
    setDetailPaths((req.product_detail_images as string[]) || []);
    setCompositionPaths((req.product_composition_images as string[]) || []);
    setSelectedStyleIds((req.selected_style_ids as string[]) || []);
    setSelectedShopId(String(s.selected_shop_id || req.selected_shop_id || ""));
    setStyleEditState((s.style_edit_state || {}) as StyleEditState);
    if (s.brand_palette?.rendered_style_ref_url) {
      setStylePreviewUrl(mediaUrl(s.brand_palette.rendered_style_ref_url));
    }
    const sizes = (req.size_profiles as Array<{ profile_id?: string }>) || [];
    setSelectedSizeIds(sizes.map((p) => String(p.profile_id || "")).filter(Boolean));
    setSelectedTypes((req.selected_image_types as string[]) || []);
    const fv: Record<string, Record<string, string>> = {};
    for (const [k, v] of Object.entries(s.template_inputs_map || {})) {
      fv[k] = Object.fromEntries(
        Object.entries(v || {}).map(([fk, fv2]) => [
          fk,
          Array.isArray(fv2) ? fv2.join(", ") : String(fv2 ?? ""),
        ]),
      );
    }
    setFieldValues(fv);
    const pe: typeof planEdits = {};
    for (const item of (s.plan?.image_plan as Array<Record<string, unknown>>) || []) {
      const t = String(item.image_type || "");
      if (!t) continue;
      pe[t] = {
        persona: String(item.persona || ""),
        scene: String(item.scene || ""),
        description: String(item.description_summary || ""),
        description_full: String(item.description || ""),
      };
    }
    setPlanEdits(pe);
    const pa = (s.plan?.product_analysis || {}) as Record<string, unknown>;
    const joinList = (v: unknown): string => {
      if (Array.isArray(v)) return v.map((x) => String(x || "").trim()).filter(Boolean).join(", ");
      return String(v || "").trim();
    };
    setAnalysisEdits({
      category: String(pa.category || ""),
      material: String(pa.material || ""),
      benefit: String(pa.benefit || ""),
      differentiation: String(pa.differentiators || pa.differentiation || ""),
      forbidden: String(pa.forbidden_elements || pa.forbidden || ""),
      persona: joinList(pa.personas ?? pa.persona),
      scene: joinList(pa.scenes ?? pa.scene),
    });
    const hr = s.human_revision || {};
    setLayoutRules((hr.slot_layout_rules_text as Record<string, string>) || {});
  }, []);

  const { saveStatusLabel, flushAutoSave, markHydrating } = useSessionAutoSave({
    session,
    formSlots,
    analysisEdits,
    planEdits,
    selectedTypes,
    layoutRules,
    fieldValues,
    onHydrate: applySessionToState,
    onError: (msg) => openErrorDialog("自动保存失败", [msg]),
  });

  const hydrateFromSession = useCallback(
    (s: ImageSessionResponse) => {
      markHydrating();
      applySessionToState(s);
    },
    [applySessionToState, markHydrating],
  );

  async function syncFormSchema(sessionId: string) {
    const schema = await fetchFormSchema(sessionId);
    setFormSlots(schema.slots);
    if (!selectedTypes.length) {
      setSelectedTypes(schema.slots.filter((x) => !x.skipped).map((x) => x.image_type));
    }
  }

  async function ensureSession(): Promise<ImageSessionResponse> {
    if (session) return session;
    const created = await createImageSession({
      product_name: productName || "Untitled",
      product_brief: productBrief,
      generation_mode: generationMode,
      marketplace_site_id: marketplace,
      forbidden_elements: forbidden,
      product_detail_images: detailPaths,
      product_composition_images: compositionPaths,
      selected_style_ids: selectedStyleIds,
      selected_layout_assets_by_type: {},
      selected_shop_id: selectedShopId,
      style_edit_state: styleEditState,
    });
    hydrateFromSession(created);
    return created;
  }

  async function syncSessionCore(): Promise<ImageSessionResponse> {
    const size_profiles = sizeProfiles.filter((p) =>
      selectedSizeIds.includes(String(p.profile_id || "")),
    );
    const payload = {
      product_name: productName,
      product_brief: productBrief,
      generation_mode: generationMode,
      marketplace_site_id: marketplace,
      forbidden_elements: forbidden,
      product_detail_images: detailPaths,
      product_composition_images: compositionPaths,
      selected_style_ids: selectedStyleIds,
      selected_layout_assets_by_type: {},
      selected_shop_id: selectedShopId,
      selected_image_types: selectedTypes,
      style_edit_state: styleEditState,
      size_profiles,
    };
    const s = session
      ? await patchImageSession(session.id, payload)
      : await createImageSession(payload);
    hydrateFromSession(s);
    setBanner(null);
    await refreshHistory();
    return s;
  }

  async function runGenerate(body: Parameters<typeof generateImageSession>[1]) {
    if (!session) return;
    await flushAutoSave();
    const res = await generateImageSession(session.id, body);
    setJob(res.job_id ? { id: res.job_id, pipeline: "", status: "running", stages: [] } : null);

    const collectFailMap = (
      j: JobResponse | null | undefined,
      s: ImageSessionResponse | null | undefined,
    ): Record<string, string> => {
      const map: Record<string, string> = {};
      if (s?.error) map.session = s.error;
      for (const stage of j?.stages || []) {
        if (stage.error) map[stage.step_id] = stage.error;
      }
      if (j?.status === "error" && !Object.keys(map).length) {
        map.job = `Job ${j.id} 失败`;
      }
      return map;
    };

    if (res.job_id && !body.dry_run) {
      const j = await pollJob(res.job_id);
      const fresh = await getImageSession(session.id);
      hydrateFromSession(fresh);
      const failMap = collectFailMap(j, fresh);
      if (Object.keys(failMap).length > 0 || j.status === "error") {
        openErrorDialog("生图失败", Object.keys(failMap).length ? failMap : { job: `Job ${j.id} 失败` });
        setStep(3);
        return;
      }
      setStep(4);
      return;
    }

    hydrateFromSession(res.session);
    const failMap = collectFailMap(null, res.session);
    if (Object.keys(failMap).length > 0) {
      openErrorDialog("生图失败", failMap);
      setStep(3);
      return;
    }
    setStep(4);
  }

  const canGenerate = Boolean(session && session.plan && session.status !== "draft");
  const modelLine = useMemo(() => {
    if (!models) return "";
    return `LLM ${models.llm_provider}/${models.llm_model} · Vision ${models.vision_provider}/${models.vision_model} · Image ${models.image_provider}/${models.image_model}`;
  }, [models]);

  return (
    <div className="workbench">
      <header className="wb-header">
        <div>
          <h1>{generationMode === "aplus" ? "A+ 图生成" : "商品图生成"}</h1>
          <p className="sub">运营码 {operatorId}</p>
          {modelLine && <p className="meta">{modelLine}</p>}
        </div>
        <button type="button" className="ghost" onClick={onLogout}>
          退出
        </button>
      </header>

      <div className="wb-body">
        <HistorySidebar
          items={history}
          activeId={session?.id}
          onRefresh={() => void refreshHistory()}
          onRestore={(id) =>
            void withBusy(async () => {
              const s = await getImageSession(id);
              hydrateFromSession(s);
              if (s.plan) await syncFormSchema(s.id);
              setStep(s.plan ? 2 : 1);
              setDismissedFp("");
            })
          }
          onDelete={(id) =>
            void withBusy(async () => {
              await deleteImageSession(id);
              if (session?.id === id) setSession(null);
              await refreshHistory();
            })
          }
        />

        <main>
          <nav className="steps">
            {STEPS.map((s) => (
              <button
                key={s.id}
                type="button"
                className={step === s.id ? "active" : ""}
                onClick={() => setStep(s.id)}
              >
                {s.label}
              </button>
            ))}
          </nav>
          {error && <p className="error">{error}</p>}
          {session && (
            <p className="meta">
              会话 {session.id.slice(0, 8)}… · {session.status}
              {session.error ? ` · ${session.error}` : ""}
            </p>
          )}

          {step === 1 && (
            <ConfigPanel
              productName={productName}
              setProductName={setProductName}
              productBrief={productBrief}
              setProductBrief={setProductBrief}
              generationMode={generationMode}
              setGenerationMode={setGenerationMode}
              marketplace={marketplace}
              setMarketplace={setMarketplace}
              marketplaces={marketplaces}
              forbidden={forbidden}
              setForbidden={setForbidden}
              brandPalette={session?.brand_palette}
              stylePreviewUrl={stylePreviewUrl}
              onUploadExtract={(file) =>
                void withBusy(async () => {
                  const sess = await ensureSession();
                  const up = await uploadImage(file);
                  const s = await applyBrandPalette(sess.id, up.path);
                  hydrateFromSession(s);
                  setBanner(
                    s.brand_palette?.vision_used
                      ? "视觉模型提色完成。"
                      : s.brand_palette?.warning || "提色完成（请核验是否走了视觉模型）。",
                  );
                  setSelectedStyleIds([]);
                  setDismissedFp("");
                })
              }
              onClearPalette={() =>
                void withBusy(async () => {
                  const sess = await ensureSession();
                  const cleared: StyleEditState = {
                    ...styleEditState,
                    palette: [],
                    background: "",
                    text_colors: [],
                    component_colors: [],
                    source_image_path: "",
                    extraction_source: "",
                  };
                  const s = await applyStyleEdit(sess.id, cleared, []);
                  hydrateFromSession(s);
                  setStylePreviewUrl(null);
                  setBanner("已清除品牌配色。");
                })
              }
              detailPaths={detailPaths}
              compositionPaths={compositionPaths}
              onDetailUpload={(files) =>
                void withBusy(async () => {
                  if (!files) return;
                  const paths: string[] = [];
                  for (const f of Array.from(files)) paths.push((await uploadImage(f)).path);
                  setDetailPaths((p) => [...p, ...paths]);
                })
              }
              onCompositionUpload={(files) =>
                void withBusy(async () => {
                  if (!files) return;
                  const paths: string[] = [];
                  for (const f of Array.from(files)) paths.push((await uploadImage(f)).path);
                  setCompositionPaths((p) => [...p, ...paths]);
                })
              }
              onRemoveDetail={(path) => setDetailPaths((p) => p.filter((x) => x !== path))}
              onRemoveComposition={(path) =>
                setCompositionPaths((p) => p.filter((x) => x !== path))
              }
              onClearDetailRefs={() => setDetailPaths([])}
              shops={shops}
              selectedShopId={selectedShopId}
              setSelectedShopId={(v) => {
                setSelectedShopId(v);
                setDismissedFp("");
              }}
              layoutSlots={layoutSlots}
              layoutAssets={layoutAssets}
              newShopName={newShopName}
              setNewShopName={setNewShopName}
              onCreateShop={() =>
                void withBusy(async () => {
                  const pack = await createShopLayout(newShopName || "My Shop");
                  setSelectedShopId(pack.shop_id);
                  setShops(await listShopLayouts(generationMode));
                })
              }
              onIngestShop={(files) =>
                void withBusy(async () => {
                  if (!files || !selectedShopId) throw new Error("请先选择店铺");
                  const paths: string[] = [];
                  for (const f of Array.from(files)) paths.push((await uploadImage(f)).path);
                  await ingestShopLayout(selectedShopId, {
                    generation_mode: generationMode,
                    image_paths: paths,
                    replace_existing: true,
                  });
                  const [nextShops, nextAssets] = await Promise.all([
                    listShopLayouts(generationMode),
                    listLayoutAssets().catch(() => [] as LayoutAsset[]),
                  ]);
                  setShops(nextShops);
                  setLayoutAssets(nextAssets);
                })
              }
              onDeleteShop={() =>
                void withBusy(async () => {
                  if (!selectedShopId) return;
                  await deleteShopLayout(selectedShopId);
                  setSelectedShopId("");
                  setShops(await listShopLayouts(generationMode));
                })
              }
              sizeProfiles={sizeProfiles}
              selectedSizeIds={selectedSizeIds}
              toggleSize={(id) =>
                setSelectedSizeIds((prev) =>
                  prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
                )
              }
              hints={hints}
              banner={banner}
              onCreateOrSync={() => void withBusy(() => syncSessionCore().then(() => undefined))}
              onResetWorkspace={() =>
                void withBusy(async () => {
                  if (!session) return;
                  hydrateFromSession(await resetImageSession(session.id));
                  setFormSlots([]);
                  setBanner("工作区已清空，请重新生成方案。");
                })
              }
              busy={busy}
              hasSession={Boolean(session)}
              planReady={canPlan}
            />
          )}

          {step === 2 && (
            <PlanPanel
              session={session}
              formSlots={formSlots}
              selectedTypes={selectedTypes}
              toggleType={(t) =>
                setSelectedTypes((prev) =>
                  prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t],
                )
              }
              fieldValues={fieldValues}
              setField={(imageType, key, value) =>
                setFieldValues((prev) => ({
                  ...prev,
                  [imageType]: { ...(prev[imageType] || {}), [key]: value },
                }))
              }
              planEdits={planEdits}
              setPlanEdit={(imageType, key, value) =>
                setPlanEdits((prev) => ({
                  ...prev,
                  [imageType]: { ...(prev[imageType] || {}), [key]: value },
                }))
              }
              analysisEdits={analysisEdits}
              setAnalysisField={(key, value) =>
                setAnalysisEdits((prev) => ({ ...prev, [key]: value }))
              }
              layoutRules={layoutRules}
              setLayoutRule={(imageType, text) =>
                setLayoutRules((prev) => ({ ...prev, [imageType]: text }))
              }
              saveStatusLabel={saveStatusLabel}
              onPlan={() =>
                void withBusy(async () => {
                  if (!canPlan) throw new Error("请完成品牌提色、细节参考图与完整店铺套装");
                  const synced = await syncSessionCore();
                  const s = await planImageSession(synced.id);
                  hydrateFromSession(s);
                  await syncFormSchema(synced.id);
                  setDismissedFp("");
                  setConfigDialogOpen(false);
                  setStep(2);
                  reportSessionSoftFail(s, "规划未完全成功");
                })
              }
              onRefill={() =>
                void withBusy(async () => {
                  if (!session) return;
                  const s = await refillCopy(session.id);
                  hydrateFromSession(s);
                  await syncFormSchema(session.id);
                  reportSessionSoftFail(s, "文案回填未完全成功");
                })
              }
              onRefillSlot={(imageType) =>
                void withBusy(async () => {
                  if (!session) return;
                  const s = await refillCopy(session.id, imageType);
                  hydrateFromSession(s);
                  await syncFormSchema(session.id);
                  reportSessionSoftFail(s, "文案回填未完全成功");
                })
              }
              onMergeDescription={(imageType) =>
                void withBusy(async () => {
                  if (!session) return;
                  await flushAutoSave();
                  const summary = planEdits[imageType]?.description || "";
                  const res = await revisionAction(session.id, {
                    action: "merge_description_from_summary",
                    image_type: imageType,
                    description_summary: summary,
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                })
              }
              onResetRevision={() =>
                void withBusy(async () => {
                  if (!session) return;
                  const res = await revisionAction(session.id, {
                    action: "reset_human_revision",
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                })
              }
              onApplySlotSize={(imageType, patch) =>
                void withBusy(async () => {
                  if (!session?.plan) return;
                  const plan = structuredClone(session.plan) as Record<string, unknown>;
                  const items = (plan.image_plan as Array<Record<string, unknown>>) || [];
                  for (let i = 0; i < items.length; i++) {
                    if (String(items[i].image_type || "") !== imageType) continue;
                    items[i] = { ...items[i], ...patch, image_type: imageType };
                  }
                  plan.image_plan = items;
                  hydrateFromSession(await patchImageSession(session.id, { plan }));
                })
              }
              onSlotPreview={(imageType) =>
                void withBusy(async () => {
                  if (!session) return;
                  await runGenerate({
                    dry_run: dryRun,
                    preview: true,
                    image_types: [imageType],
                  });
                })
              }
              onBuildPrompt={(imageType) =>
                void withBusy(async () => {
                  if (!session) return;
                  await flushAutoSave();
                  hydrateFromSession(await buildImageSessionPrompts(session.id, [imageType]));
                })
              }
              canPlan={canPlan}
              busy={busy}
              hints={hints}
              showJson={showJson}
              setShowJson={setShowJson}
            />
          )}

          {step === 3 && (
            <GeneratePanel
              dryRun={dryRun}
              setDryRun={setDryRun}
              batchSets={batchSets}
              setBatchSets={setBatchSets}
              selectedTypes={selectedTypes}
              session={session}
              onPreview={() =>
                void withBusy(async () => {
                  await runGenerate({
                    dry_run: dryRun,
                    preview: true,
                    image_types: selectedTypes,
                    batch_sets: 1,
                  });
                })
              }
              onFull={() =>
                void withBusy(async () => {
                  await runGenerate({
                    dry_run: dryRun,
                    preview: false,
                    image_types: selectedTypes,
                    batch_sets: batchSets,
                  });
                })
              }
              onSlotPreview={(imageType) =>
                void withBusy(() =>
                  runGenerate({ dry_run: dryRun, preview: true, image_types: [imageType] }),
                )
              }
              onSlotRerun={(imageType) =>
                void withBusy(() =>
                  runGenerate({ dry_run: dryRun, preview: false, image_types: [imageType] }),
                )
              }
              busy={busy}
              job={job}
              hints={hints}
              canGenerate={canGenerate}
              onShowErrors={(errs) => openErrorDialog("错误详情", errs)}
            />
          )}

          {step === 4 && (
            <GalleryPanel
              session={session}
              busy={busy}
              onTranslate={(imageType, variantIndex, english) =>
                void withBusy(async () => {
                  if (!session) return;
                  const res = await revisionAction(session.id, {
                    action: "translate",
                    image_type: imageType,
                    variant_index: variantIndex,
                    english_prompt: english,
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                })
              }
              onMerge={(imageType, variantIndex, english, notes) =>
                void withBusy(async () => {
                  if (!session) return;
                  const res = await revisionAction(session.id, {
                    action: "merge",
                    image_type: imageType,
                    variant_index: variantIndex,
                    english_prompt: english,
                    revision_notes: notes,
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                })
              }
              onApplyZh={(imageType, variantIndex, english, chinese) =>
                void withBusy(async () => {
                  if (!session) return;
                  const res = await revisionAction(session.id, {
                    action: "apply_zh",
                    image_type: imageType,
                    variant_index: variantIndex,
                    english_prompt: english,
                    chinese_prompt: chinese,
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                })
              }
              onApplyAndRegen={(imageType, variantIndex, english, chinese, notes, imagePath) =>
                void withBusy(async () => {
                  if (!session) return;
                  if (chinese.trim()) {
                    await revisionAction(session.id, {
                      action: "apply_zh",
                      image_type: imageType,
                      variant_index: variantIndex,
                      english_prompt: english,
                      chinese_prompt: chinese,
                    });
                  } else if (notes.trim()) {
                    await revisionAction(session.id, {
                      action: "merge",
                      image_type: imageType,
                      variant_index: variantIndex,
                      english_prompt: english,
                      revision_notes: notes,
                    });
                  }
                  const res = await revisionAction(session.id, {
                    action: "set_iteration_base",
                    image_type: imageType,
                    variant_index: variantIndex,
                    image_path: imagePath,
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                  await runGenerate({
                    dry_run: dryRun,
                    preview: false,
                    image_types: [imageType],
                    human_revision: (res.session as ImageSessionResponse).human_revision,
                  });
                })
              }
              onSetIterationAndRegen={(imageType, variantIndex, imagePath) =>
                void withBusy(async () => {
                  if (!session) return;
                  const res = await revisionAction(session.id, {
                    action: "set_iteration_base",
                    image_type: imageType,
                    variant_index: variantIndex,
                    image_path: imagePath,
                  });
                  hydrateFromSession(res.session as ImageSessionResponse);
                  await runGenerate({
                    dry_run: dryRun,
                    preview: false,
                    image_types: [imageType],
                    human_revision: (res.session as ImageSessionResponse).human_revision,
                  });
                })
              }
            />
          )}
        </main>
      </div>

      <PlanConfigChangeDialog
        open={configDialogOpen}
        changes={configChanges}
        onDismiss={() => {
          setDismissedFp(configChanges.join("|"));
          setConfigDialogOpen(false);
        }}
      />
      <ErrorDialog
        open={errorDialog.open}
        title={errorDialog.title}
        errors={errorDialog.errors}
        onClose={closeErrorDialog}
      />
    </div>
  );
}
