import {
  patchImageSession,
  putTemplateInputs,
  type FormSlotSchema,
  type ImageSessionResponse,
} from "../../api/client";

export type AnalysisFields = {
  category?: string;
  material?: string;
  benefit?: string;
  differentiation?: string;
  forbidden?: string;
  persona?: string;
  scene?: string;
};

export type PlanEdit = {
  persona?: string;
  scene?: string;
  description?: string;
  description_full?: string;
};

export type SaveStatus = "idle" | "saving" | "saved" | "error";

function splitList(raw: string | undefined): string[] {
  return String(raw || "")
    .split(/[,，、;；|/]+/)
    .map((x) => x.trim())
    .filter(Boolean);
}

function joinList(v: unknown): string {
  if (Array.isArray(v)) return v.map((x) => String(x || "").trim()).filter(Boolean).join(", ");
  return String(v || "").trim();
}

function templateMapFromSession(
  session: ImageSessionResponse,
): Record<string, Record<string, string>> {
  const fv: Record<string, Record<string, string>> = {};
  for (const [k, v] of Object.entries(session.template_inputs_map || {})) {
    fv[k] = Object.fromEntries(
      Object.entries(v || {}).map(([fk, fv2]) => [
        fk,
        Array.isArray(fv2) ? fv2.join(", ") : String(fv2 ?? ""),
      ]),
    );
  }
  return fv;
}

function planEditsFromSession(session: ImageSessionResponse): Record<string, PlanEdit> {
  const pe: Record<string, PlanEdit> = {};
  for (const item of (session.plan?.image_plan as Array<Record<string, unknown>>) || []) {
    const t = String(item.image_type || "");
    if (!t) continue;
    pe[t] = {
      persona: String(item.persona || ""),
      scene: String(item.scene || ""),
      description: String(item.description_summary || ""),
      description_full: String(item.description || ""),
    };
  }
  return pe;
}

function analysisFromSession(session: ImageSessionResponse): AnalysisFields {
  const pa = (session.plan?.product_analysis || {}) as Record<string, unknown>;
  return {
    category: String(pa.category || ""),
    material: String(pa.material || ""),
    benefit: String(pa.benefit || ""),
    differentiation: String(pa.differentiators || pa.differentiation || ""),
    forbidden: String(pa.forbidden_elements || pa.forbidden || ""),
    persona: joinList(pa.personas ?? pa.persona),
    scene: joinList(pa.scenes ?? pa.scene),
  };
}

function arraysEqual(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort();
  const sb = [...b].sort();
  return sa.every((v, i) => v === sb[i]);
}

function recordsEqual(a: Record<string, string>, b: Record<string, string>): boolean {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const k of keys) {
    if ((a[k] || "") !== (b[k] || "")) return false;
  }
  return true;
}

export function isPlanDirty(
  session: ImageSessionResponse,
  analysisEdits: AnalysisFields,
  planEdits: Record<string, PlanEdit>,
  selectedTypes: string[],
): boolean {
  if (!session.plan) return false;
  const savedTypes = ((session.request?.selected_image_types as string[]) || []).map(String);
  if (!arraysEqual(selectedTypes, savedTypes)) return true;
  if (!recordsEqual(analysisFromSession(session) as Record<string, string>, analysisEdits as Record<string, string>)) {
    return true;
  }
  const savedPlanEdits = planEditsFromSession(session);
  const types = new Set([...Object.keys(savedPlanEdits), ...Object.keys(planEdits)]);
  for (const t of types) {
    const a = savedPlanEdits[t] || {};
    const b = planEdits[t] || {};
    if (
      (a.persona || "") !== (b.persona || "") ||
      (a.scene || "") !== (b.scene || "") ||
      (a.description || "") !== (b.description || "") ||
      (a.description_full || "") !== (b.description_full || "")
    ) {
      return true;
    }
  }
  return false;
}

export function isLayoutRulesDirty(
  session: ImageSessionResponse,
  layoutRules: Record<string, string>,
): boolean {
  const saved = (session.human_revision?.slot_layout_rules_text as Record<string, string>) || {};
  return !recordsEqual(saved, layoutRules);
}

export function dirtyTemplateInputSlots(
  session: ImageSessionResponse,
  formSlots: FormSlotSchema[],
  fieldValues: Record<string, Record<string, string>>,
): string[] {
  const saved = templateMapFromSession(session);
  const dirty: string[] = [];
  for (const slot of formSlots) {
    if (slot.skipped) continue;
    const t = slot.image_type;
    if (!recordsEqual(saved[t] || {}, fieldValues[t] || {})) dirty.push(t);
  }
  return dirty;
}

export function buildPlanPatch(
  session: ImageSessionResponse,
  analysisEdits: AnalysisFields,
  planEdits: Record<string, PlanEdit>,
  selectedTypes: string[],
): Record<string, unknown> {
  const plan = structuredClone(session.plan) as Record<string, unknown>;
  const existingPa = (plan.product_analysis || {}) as Record<string, unknown>;
  plan.product_analysis = {
    category: analysisEdits.category || "",
    material: analysisEdits.material || "",
    benefit: analysisEdits.benefit || "",
    differentiators: analysisEdits.differentiation || "",
    forbidden_elements: analysisEdits.forbidden || "",
    personas: splitList(analysisEdits.persona),
    scenes: splitList(analysisEdits.scene),
    visual_identity_brief:
      String(existingPa.visual_identity_brief || "") ||
      String(plan.visual_identity_brief || "") ||
      "",
  };
  const items = (plan.image_plan as Array<Record<string, unknown>>) || [];
  for (const item of items) {
    const t = String(item.image_type || "");
    const ed = planEdits[t];
    if (!ed) continue;
    if (ed.persona !== undefined) item.persona = ed.persona;
    if (ed.scene !== undefined) item.scene = ed.scene;
    if (ed.description !== undefined) item.description_summary = ed.description;
    if (ed.description_full !== undefined) item.description = ed.description_full;
  }
  plan.image_plan = items;
  return { plan, selected_image_types: selectedTypes };
}

export async function persistPlanEdits(
  session: ImageSessionResponse,
  analysisEdits: AnalysisFields,
  planEdits: Record<string, PlanEdit>,
  selectedTypes: string[],
): Promise<ImageSessionResponse> {
  return patchImageSession(session.id, buildPlanPatch(session, analysisEdits, planEdits, selectedTypes));
}

export async function persistLayoutRules(
  session: ImageSessionResponse,
  layoutRules: Record<string, string>,
): Promise<ImageSessionResponse> {
  return patchImageSession(session.id, {
    human_revision: {
      ...(session.human_revision || {}),
      slot_layout_rules_text: layoutRules,
    },
  });
}

export async function persistTemplateInputs(
  session: ImageSessionResponse,
  imageType: string,
  fieldValues: Record<string, Record<string, string>>,
): Promise<ImageSessionResponse> {
  return putTemplateInputs(session.id, imageType, fieldValues[imageType] || {});
}

export async function persistAllDirtyEdits(args: {
  session: ImageSessionResponse;
  formSlots: FormSlotSchema[];
  analysisEdits: AnalysisFields;
  planEdits: Record<string, PlanEdit>;
  selectedTypes: string[];
  layoutRules: Record<string, string>;
  fieldValues: Record<string, Record<string, string>>;
}): Promise<ImageSessionResponse> {
  let current = args.session;
  if (
    isPlanDirty(current, args.analysisEdits, args.planEdits, args.selectedTypes)
  ) {
    current = await persistPlanEdits(
      current,
      args.analysisEdits,
      args.planEdits,
      args.selectedTypes,
    );
  }
  if (isLayoutRulesDirty(current, args.layoutRules)) {
    current = await persistLayoutRules(current, args.layoutRules);
  }
  for (const imageType of dirtyTemplateInputSlots(current, args.formSlots, args.fieldValues)) {
    current = await persistTemplateInputs(current, imageType, args.fieldValues);
  }
  return current;
}

export function hasDirtyEdits(args: {
  session: ImageSessionResponse | null;
  formSlots: FormSlotSchema[];
  analysisEdits: AnalysisFields;
  planEdits: Record<string, PlanEdit>;
  selectedTypes: string[];
  layoutRules: Record<string, string>;
  fieldValues: Record<string, Record<string, string>>;
}): boolean {
  if (!args.session) return false;
  if (args.session.plan && isPlanDirty(args.session, args.analysisEdits, args.planEdits, args.selectedTypes)) {
    return true;
  }
  if (isLayoutRulesDirty(args.session, args.layoutRules)) return true;
  if (dirtyTemplateInputSlots(args.session, args.formSlots, args.fieldValues).length > 0) return true;
  return false;
}
