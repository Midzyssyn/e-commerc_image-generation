import { useEffect, useRef, useState } from "react";
import { resolveSizeProfile } from "../../api/client";

type Props = {
  imageType: string;
  item?: Record<string, unknown>;
  disabled?: boolean;
  onApply: (itemPatch: Record<string, unknown>) => void;
};

function isAplus(imageType: string): boolean {
  return imageType.startsWith("aplus_");
}

function num(v: unknown, fallback: number): number {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function profileDim(
  item: Record<string, unknown> | undefined,
  index: number,
): { width: number; height: number } | null {
  const profiles = item?.size_profiles;
  if (!Array.isArray(profiles) || !profiles[index] || typeof profiles[index] !== "object") {
    return null;
  }
  const p = profiles[index] as Record<string, unknown>;
  const w = Number(p.width || 0);
  const h = Number(p.height || 0);
  if (w > 0 && h > 0) return { width: w, height: h };
  return null;
}

function readDims(imageType: string, item?: Record<string, unknown>) {
  const first = profileDim(item, 0);
  const second = profileDim(item, 1);
  if (isAplus(imageType)) {
    return {
      width: num(item?.width ?? first?.width, 600),
      height: num(item?.height ?? first?.height, 450),
      widthB: num(item?.size_b_width ?? second?.width, 1464),
      heightB: num(item?.size_b_height ?? second?.height, 600),
    };
  }
  return {
    width: num(item?.width, 1200),
    height: num(item?.height, 1500),
    widthB: 1464,
    heightB: 600,
  };
}

function dimsKey(d: { width: number; height: number; widthB: number; heightB: number }) {
  return `${d.width}x${d.height}|${d.widthB}x${d.heightB}`;
}

/** Inline width/height editors for one plan slot (main: 1 pair, A+: 2 pairs). */
export default function SlotSizeFields({ imageType, item, disabled, onApply }: Props) {
  const aplus = isAplus(imageType);
  const initial = readDims(imageType, item);
  const [width, setWidth] = useState(initial.width);
  const [height, setHeight] = useState(initial.height);
  const [widthB, setWidthB] = useState(initial.widthB);
  const [heightB, setHeightB] = useState(initial.heightB);
  const [error, setError] = useState<string | null>(null);
  const [applying, setApplying] = useState(false);
  const lastSent = useRef(dimsKey(initial));
  const onApplyRef = useRef(onApply);
  onApplyRef.current = onApply;

  useEffect(() => {
    const current = { width, height, widthB, heightB };
    const key = dimsKey(current);
    if (key === lastSent.current) return;
    if (disabled) return;

    const t = window.setTimeout(() => {
      void (async () => {
        setApplying(true);
        setError(null);
        try {
          const draft: Record<string, unknown> = {
            size_mode: "custom",
            width,
            height,
          };
          if (aplus) {
            draft.size_b_width = widthB;
            draft.size_b_height = heightB;
          }
          const res = await resolveSizeProfile(imageType, draft);
          const resolved = readDims(imageType, res.item as Record<string, unknown>);
          lastSent.current = dimsKey(resolved);
          setWidth(resolved.width);
          setHeight(resolved.height);
          setWidthB(resolved.widthB);
          setHeightB(resolved.heightB);
          onApplyRef.current(res.item);
        } catch (e) {
          setError(e instanceof Error ? e.message : String(e));
        } finally {
          setApplying(false);
        }
      })();
    }, 400);
    return () => window.clearTimeout(t);
  }, [imageType, aplus, width, height, widthB, heightB, disabled]);

  return (
    <div className="slot-size-fields">
      <p className="sp-section-label">图片尺寸{applying ? "（保存中…）" : ""}</p>
      {aplus ? (
        <>
          <p className="muted size-pair-label">手机端</p>
          <div className="sp-custom-input">
            <label>
              宽
              <input
                type="number"
                min={256}
                max={4096}
                disabled={disabled}
                value={width}
                onChange={(e) => setWidth(Number(e.target.value) || 600)}
              />
            </label>
            <label>
              高
              <input
                type="number"
                min={256}
                max={4096}
                disabled={disabled}
                value={height}
                onChange={(e) => setHeight(Number(e.target.value) || 450)}
              />
            </label>
          </div>
          <p className="muted size-pair-label">电脑端</p>
          <div className="sp-custom-input">
            <label>
              宽
              <input
                type="number"
                min={256}
                max={4096}
                disabled={disabled}
                value={widthB}
                onChange={(e) => setWidthB(Number(e.target.value) || 1464)}
              />
            </label>
            <label>
              高
              <input
                type="number"
                min={256}
                max={4096}
                disabled={disabled}
                value={heightB}
                onChange={(e) => setHeightB(Number(e.target.value) || 600)}
              />
            </label>
          </div>
        </>
      ) : (
        <div className="sp-custom-input">
          <label>
            宽
            <input
              type="number"
              min={512}
              max={4096}
              disabled={disabled}
              value={width}
              onChange={(e) => setWidth(Number(e.target.value) || 1200)}
            />
          </label>
          <label>
            高
            <input
              type="number"
              min={512}
              max={4096}
              disabled={disabled}
              value={height}
              onChange={(e) => setHeight(Number(e.target.value) || 1500)}
            />
          </label>
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
