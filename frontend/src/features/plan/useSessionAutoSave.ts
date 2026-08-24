import { useCallback, useEffect, useRef, useState } from "react";
import type { FormSlotSchema, ImageSessionResponse } from "../../api/client";
import {
  hasDirtyEdits,
  persistAllDirtyEdits,
  type AnalysisFields,
  type PlanEdit,
  type SaveStatus,
} from "./sessionPersist";

const DEBOUNCE_MS = 800;

type Args = {
  session: ImageSessionResponse | null;
  formSlots: FormSlotSchema[];
  analysisEdits: AnalysisFields;
  planEdits: Record<string, PlanEdit>;
  selectedTypes: string[];
  layoutRules: Record<string, string>;
  fieldValues: Record<string, Record<string, string>>;
  onHydrate: (session: ImageSessionResponse) => void;
  onError: (message: string) => void;
};

export function useSessionAutoSave({
  session,
  formSlots,
  analysisEdits,
  planEdits,
  selectedTypes,
  layoutRules,
  fieldValues,
  onHydrate,
  onError,
}: Args) {
  const [saveStatus, setSaveStatus] = useState<SaveStatus>("idle");
  const skipSaveRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saveChainRef = useRef<Promise<void>>(Promise.resolve());
  const savedFadeRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const editArgs = {
    session,
    formSlots,
    analysisEdits,
    planEdits,
    selectedTypes,
    layoutRules,
    fieldValues,
  };

  const markHydrating = useCallback(() => {
    skipSaveRef.current = true;
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const executeSave = useCallback(async () => {
    if (!session || !hasDirtyEdits(editArgs)) return;
    setSaveStatus("saving");
    try {
      const updated = await persistAllDirtyEdits({
        session,
        formSlots,
        analysisEdits,
        planEdits,
        selectedTypes,
        layoutRules,
        fieldValues,
      });
      markHydrating();
      onHydrate(updated);
      setSaveStatus("saved");
      if (savedFadeRef.current) clearTimeout(savedFadeRef.current);
      savedFadeRef.current = setTimeout(() => setSaveStatus("idle"), 2000);
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setSaveStatus("error");
      onError(msg);
      throw e;
    }
  }, [
    session,
    formSlots,
    analysisEdits,
    planEdits,
    selectedTypes,
    layoutRules,
    fieldValues,
    onHydrate,
    onError,
    markHydrating,
  ]);

  const flushAutoSave = useCallback(async () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    if (!session || !hasDirtyEdits(editArgs)) return;
    const run = async () => {
      await executeSave();
    };
    saveChainRef.current = saveChainRef.current.then(run, run);
    await saveChainRef.current;
  }, [session, formSlots, analysisEdits, planEdits, selectedTypes, layoutRules, fieldValues, executeSave]);

  useEffect(() => {
    if (skipSaveRef.current) {
      skipSaveRef.current = false;
      return;
    }
    if (!session || !hasDirtyEdits(editArgs)) return;

    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      const run = async () => {
        await executeSave();
      };
      saveChainRef.current = saveChainRef.current.then(run, run);
    }, DEBOUNCE_MS);

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [
    session,
    formSlots,
    analysisEdits,
    planEdits,
    selectedTypes,
    layoutRules,
    fieldValues,
    executeSave,
  ]);

  useEffect(
    () => () => {
      if (savedFadeRef.current) clearTimeout(savedFadeRef.current);
    },
    [],
  );

  const saveStatusLabel =
    saveStatus === "saving"
      ? "保存中…"
      : saveStatus === "saved"
        ? "已自动保存"
        : saveStatus === "error"
          ? "自动保存失败"
          : "";

  return { saveStatus, saveStatusLabel, flushAutoSave, markHydrating };
}
