const API_BASE = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000/api/v1";
const ORIGIN_BASE = import.meta.env.VITE_ORIGIN_BASE ?? "http://127.0.0.1:8000";

export type StageResult = {
  step_id: string;
  status: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
  error?: string | null;
};

export type JobResponse = {
  id: string;
  pipeline: string;
  status: string;
  stages: StageResult[];
};

export type GeneratedImageItem = {
  path: string;
  image_type?: string | null;
  variant_index?: number | null;
  media_url?: string | null;
};

export type BrandPaletteSummary = {
  ready: boolean;
  source_image_path: string;
  source_media_url?: string | null;
  palette: string[];
  palette_count: number;
  background: string;
  text_colors: string[];
  component_colors: string[];
  typography: string;
  extraction_source: string;
  vision_used: boolean;
  warning?: string | null;
  rendered_style_ref_path?: string;
  rendered_style_ref_url?: string | null;
};

export type StyleEditState = {
  title?: string;
  palette?: string[];
  typography?: string;
  lighting?: string;
  material?: string;
  density?: string;
  background?: string;
  text_colors?: string[];
  component_colors?: string[];
  extraction_source?: string;
  source_image_path?: string;
};

export type ImageSessionResponse = {
  id: string;
  title: string;
  mode: string;
  status: string;
  created_at: string;
  updated_at: string;
  operator_id: string;
  request: Record<string, unknown>;
  plan?: Record<string, unknown> | null;
  template_inputs_map: Record<string, Record<string, unknown>>;
  template_overrides: Record<string, string>;
  template_copy_zh_hints_map?: Record<string, Record<string, unknown>>;
  style_edit_state?: Record<string, unknown>;
  brand_palette?: BrandPaletteSummary;
  selected_shop_id?: string;
  selected_layout_assets_by_type?: Record<string, string>;
  human_revision?: Record<string, unknown>;
  fill_warnings: string[];
  fill_errors: string[];
  last_job_id?: string | null;
  generated: GeneratedImageItem[];
  prompts?: Record<string, unknown>[];
  error?: string | null;
  plan_generated_style_digest?: string;
  plan_generated_marketplace_site_id?: string;
  plan_generated_layout_digest?: string;
  plan_generated_selected_shop_id?: string;
  plan_generated_layout_by_type?: Record<string, string>;
  plan_generated_selected_style_ids?: string[];
  plan_generated_style_source_path?: string;
};

export type ImageSessionSummary = {
  id: string;
  title: string;
  mode: string;
  status: string;
  created_at: string;
  updated_at: string;
  operator_id: string;
  product_name: string;
  thumbnail_url?: string | null;
};

export type ImageSessionGenerateResponse = {
  session: ImageSessionResponse;
  job_id?: string | null;
  dry_run: boolean;
  preview: boolean;
};

export type ShopLayoutSlot = {
  image_type: string;
  label: string;
  index: number;
};

export type ShopLayoutSlotsResponse = {
  generation_mode: string;
  required_count: number;
  slots: ShopLayoutSlot[];
};

export type ShopLayoutPack = {
  shop_id: string;
  display_name: string;
  operator_id: string;
  packs: Record<string, Record<string, string>>;
  complete_for_mode?: boolean | null;
  generation_mode?: string | null;
};

export type Marketplace = {
  site_id: string;
  display_name: string;
  language_name: string;
  language_code: string;
};

export type StyleItem = {
  style_id: string;
  name: string;
  description: string;
  palette: string[];
  source: string;
};

export type LayoutRegion = {
  id?: string;
  role?: string;
  shape_type?: string;
  bbox?: { x?: number; y?: number; w?: number; h?: number };
  geometry_notes?: string;
  note?: string;
  content_type?: string;
  z_index?: number;
};

export type LayoutAsset = {
  asset_id?: string;
  id?: string;
  display_name?: string;
  source?: string;
  image_types?: string[];
  reference_images?: string[];
  prompt_fragment?: string;
  prompt_fragment_zh?: string;
  structure_prompt_zh?: string;
  structure_prompt_en?: string;
  rules?: {
    regions?: LayoutRegion[];
    canvas?: Record<string, unknown>;
    global_layout?: string;
    layer_sequence?: string[];
    [key: string]: unknown;
  };
  [key: string]: unknown;
};

export type FormFieldSchema = {
  key: string;
  label: string;
  type: string;
  required: boolean;
  options: string[];
  on_image: boolean;
};

export type FormSlotSchema = {
  image_type: string;
  slot_label: string;
  template_id: string;
  skipped: boolean;
  fields: FormFieldSchema[];
};

export type FormSchemaResponse = {
  session_id: string;
  slots: FormSlotSchema[];
};

export type ModelInfo = {
  llm_provider: string;
  llm_model: string;
  vision_provider: string;
  vision_model: string;
  image_provider: string;
  image_model: string;
};

export type SizeProfile = {
  profile_id?: string;
  label?: string;
  width?: number;
  height?: number;
  [key: string]: unknown;
};

let operatorId = "api";

export function setOperatorId(id: string) {
  operatorId = (id || "api").trim() || "api";
}

export function getOperatorId() {
  return operatorId;
}

function withOp(path: string): string {
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}operator_id=${encodeURIComponent(operatorId)}`;
}

async function parseError(res: Response): Promise<Error> {
  const text = await res.text();
  try {
    const json = JSON.parse(text) as { detail?: unknown; message?: string };
    if (typeof json.detail === "string") return new Error(json.detail);
    if (typeof json.message === "string") return new Error(json.message);
  } catch {
    /* plain text */
  }
  return new Error(`${res.status} ${text}`);
}

async function requestJson<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const postJson = <T>(path: string, body: unknown) => requestJson<T>("POST", path, body);
const patchJson = <T>(path: string, body: unknown) => requestJson<T>("PATCH", path, body);
const putJson = <T>(path: string, body: unknown) => requestJson<T>("PUT", path, body);
const getJson = <T>(path: string) => requestJson<T>("GET", path);
const deleteJson = <T>(path: string) => requestJson<T>("DELETE", path);

export function mediaUrl(pathOrUrl?: string | null): string | null {
  if (!pathOrUrl) return null;
  if (pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")) return pathOrUrl;
  if (pathOrUrl.startsWith("/media/")) return `${ORIGIN_BASE}${pathOrUrl}`;
  const norm = pathOrUrl.replace(/\\/g, "/");
  const markers: [string, string][] = [
    ["/data/uploads/", "/media/uploads/"],
    ["/data/images/", "/media/images/"],
    ["/data/planner_sessions/", "/media/sessions/"],
    ["/data/style_references/", "/media/style-references/"],
  ];
  const lower = norm.toLowerCase();
  for (const [marker, prefix] of markers) {
    const idx = lower.indexOf(marker);
    if (idx >= 0) return `${ORIGIN_BASE}${prefix}${norm.slice(idx + marker.length)}`;
  }
  return null;
}

export function login(operator_id: string, password: string) {
  return postJson<{ operator_id: string; display: string }>("/auth/login", {
    operator_id,
    password,
  });
}

export function fetchModels() {
  return getJson<ModelInfo>("/auth/models");
}

export function fetchMarketplaces() {
  return getJson<Marketplace[]>("/marketplaces");
}

export function fetchStyles() {
  return getJson<StyleItem[]>("/styles");
}

export function fetchCustomStyles() {
  return getJson<Record<string, unknown>[]>(withOp("/styles/custom"));
}

export function saveCustomStyle(body: Record<string, unknown>) {
  return postJson<Record<string, unknown>>(withOp("/styles/custom"), body);
}

export function deleteCustomStyle(styleId: string) {
  return deleteJson<{ deleted: boolean }>(withOp(`/styles/custom/${styleId}`));
}

export function fetchSizeProfiles(generationMode = "aplus") {
  return getJson<{ generation_mode: string; profiles: SizeProfile[] }>(
    `/size-profiles?generation_mode=${encodeURIComponent(generationMode)}`,
  );
}

export type SizeResolveResult = {
  image_type: string;
  item: Record<string, unknown>;
  label: string;
  presets: {
    tiers: string[];
    ratios: string[];
    tier_budgets: Record<string, number>;
  };
  draft: Record<string, unknown>;
};

export function resolveSizeProfile(imageType: string, draft: Record<string, unknown> = {}) {
  return postJson<SizeResolveResult>("/size-profiles/resolve", {
    image_type: imageType,
    draft,
  });
}

export function fetchHints() {
  return getJson<Record<string, string>>("/hints");
}

export function listLayoutAssets(imageType?: string) {
  const q = imageType
    ? withOp(`/layout-assets?image_type=${encodeURIComponent(imageType)}`)
    : withOp("/layout-assets");
  return getJson<LayoutAsset[]>(q);
}

export function extractLayoutAsset(body: {
  image_paths?: string[];
  brief_zh?: string;
  image_types?: string[];
  display_name?: string;
}) {
  return postJson<LayoutAsset>(withOp("/layout-assets/extract"), body);
}

export function saveLayoutAsset(asset: Record<string, unknown>, imagePath = "") {
  return postJson<LayoutAsset>(withOp("/layout-assets"), { asset, image_path: imagePath });
}

export function deleteLayoutAsset(assetId: string) {
  return deleteJson<{ deleted: boolean }>(withOp(`/layout-assets/${assetId}`));
}

export function createImageSession(body: Record<string, unknown>) {
  return postJson<ImageSessionResponse>("/image-sessions/", {
    ...body,
    operator_id: operatorId,
  });
}

export function listImageSessions() {
  return getJson<ImageSessionSummary[]>(withOp("/image-sessions"));
}

export function getImageSession(sessionId: string) {
  return getJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}`));
}

export function deleteImageSession(sessionId: string) {
  return deleteJson<{ deleted: boolean }>(withOp(`/image-sessions/${sessionId}`));
}

export function resetImageSession(sessionId: string) {
  return postJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}/reset`), {});
}

export function patchImageSession(sessionId: string, body: Record<string, unknown>) {
  return patchJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}`), body);
}

export function applyBrandPalette(sessionId: string, imagePath: string) {
  return postJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}/brand-palette`), {
    image_path: imagePath,
  });
}

export function applyBuiltinStyle(sessionId: string, styleId: string) {
  return postJson<ImageSessionResponse>(
    withOp(`/image-sessions/${sessionId}/apply-builtin-style`),
    { style_id: styleId },
  );
}

export function applyStyleEdit(
  sessionId: string,
  editState: StyleEditState,
  selectedStyleIds: string[] = [],
) {
  return postJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}/apply-style-edit`), {
    edit_state: editState,
    selected_style_ids: selectedStyleIds,
  });
}

export function fetchBuiltinEditState(styleId: string) {
  return getJson<{ style_id: string; edit_state: StyleEditState; source: string }>(
    `/styles/${encodeURIComponent(styleId)}/edit-state`,
  );
}

export function fetchStyleEditorOptions() {
  return getJson<{
    options: Record<string, Array<{ value: string; label_zh: string }>>;
  }>("/styles/editor-options");
}

export function previewStyle(editState: StyleEditState) {
  return postJson<{ path: string; media_url: string | null; edit_state: StyleEditState }>(
    "/styles/preview",
    { edit_state: editState },
  );
}

export function revisionAction(
  sessionId: string,
  body: {
    action: string;
    image_type?: string;
    variant_index?: number;
    english_prompt?: string;
    chinese_prompt?: string;
    revision_notes?: string;
    image_path?: string;
    layout_rules_text?: string;
    description_summary?: string;
  },
) {
  return postJson<{ session: ImageSessionResponse } & Record<string, unknown>>(
    withOp(`/image-sessions/${sessionId}/revision/action`),
    body,
  );
}

export function planImageSession(sessionId: string) {
  return postJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}/plan`), {});
}

export function buildImageSessionPrompts(sessionId: string, imageTypes?: string[]) {
  return postJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}/build-prompts`), {
    image_types: imageTypes || [],
  });
}

export function refillCopy(sessionId: string, imageType?: string) {
  const q = imageType
    ? withOp(`/image-sessions/${sessionId}/refill-copy?image_type=${encodeURIComponent(imageType)}`)
    : withOp(`/image-sessions/${sessionId}/refill-copy`);
  return postJson<ImageSessionResponse>(q, {});
}

export function fetchFormSchema(sessionId: string) {
  return getJson<FormSchemaResponse>(withOp(`/image-sessions/${sessionId}/form-schema`));
}

export function putTemplateInputs(
  sessionId: string,
  imageType: string,
  inputs: Record<string, unknown>,
) {
  return putJson<ImageSessionResponse>(
    withOp(`/image-sessions/${sessionId}/template-inputs/${encodeURIComponent(imageType)}`),
    { inputs },
  );
}

export function patchRevision(
  sessionId: string,
  body: {
    human_revision?: Record<string, unknown>;
    prompt_overrides?: Record<string, string>;
    variant_notes?: Record<string, string>;
  },
) {
  return patchJson<ImageSessionResponse>(withOp(`/image-sessions/${sessionId}/revision`), body);
}

export function generateImageSession(
  sessionId: string,
  body: {
    dry_run?: boolean;
    preview?: boolean;
    image_types?: string[];
    variant_indices?: number[];
    batch_sets?: number;
    human_revision?: Record<string, unknown>;
  },
) {
  return postJson<ImageSessionGenerateResponse>(
    withOp(`/image-sessions/${sessionId}/generate`),
    body,
  );
}

export function listShopLayouts(generationMode: string) {
  return getJson<ShopLayoutPack[]>(
    withOp(`/shop-layouts?generation_mode=${encodeURIComponent(generationMode)}`),
  );
}

export function createShopLayout(displayName: string) {
  return postJson<ShopLayoutPack>(withOp("/shop-layouts/"), { display_name: displayName });
}

export function getShopLayoutSlots(generationMode: string) {
  return getJson<ShopLayoutSlotsResponse>(
    `/shop-layouts/slots?generation_mode=${encodeURIComponent(generationMode)}`,
  );
}

export function ingestShopLayout(
  shopId: string,
  body: { generation_mode: string; image_paths: string[]; replace_existing?: boolean },
) {
  return postJson<ShopLayoutPack>(withOp(`/shop-layouts/${shopId}/ingest`), body);
}

export function deleteShopLayout(shopId: string) {
  return deleteJson<{ deleted: boolean }>(withOp(`/shop-layouts/${shopId}`));
}

export function getJob(jobId: string) {
  return getJson<JobResponse>(`/jobs/${jobId}`);
}

export async function uploadImage(file: File): Promise<{ path: string; filename: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/uploads/image`, { method: "POST", body: form });
  if (!res.ok) throw await parseError(res);
  return res.json();
}

export function getHealth() {
  return getJson<{ status: string }>("/health");
}
