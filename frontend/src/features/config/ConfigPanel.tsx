import { useMemo, useState } from "react";
import {
  mediaUrl,
  type BrandPaletteSummary,
  type LayoutAsset,
  type Marketplace,
  type ShopLayoutPack,
  type ShopLayoutSlot,
} from "../../api/client";
import StylePanel from "./StylePanel";

type Props = {
  productName: string;
  setProductName: (v: string) => void;
  productBrief: string;
  setProductBrief: (v: string) => void;
  generationMode: string;
  setGenerationMode: (v: string) => void;
  marketplace: string;
  setMarketplace: (v: string) => void;
  marketplaces: Marketplace[];
  forbidden: string;
  setForbidden: (v: string) => void;
  brandPalette?: BrandPaletteSummary | null;
  stylePreviewUrl: string | null;
  onUploadExtract: (file: File) => void;
  onClearPalette: () => void;
  detailPaths: string[];
  compositionPaths: string[];
  onDetailUpload: (files: FileList | null) => void;
  onCompositionUpload: (files: FileList | null) => void;
  onRemoveDetail: (path: string) => void;
  onRemoveComposition: (path: string) => void;
  onClearDetailRefs: () => void;
  shops: ShopLayoutPack[];
  selectedShopId: string;
  setSelectedShopId: (v: string) => void;
  layoutSlots: ShopLayoutSlot[];
  layoutAssets: LayoutAsset[];
  newShopName: string;
  setNewShopName: (v: string) => void;
  onCreateShop: () => void;
  onIngestShop: (files: FileList | null) => void;
  onDeleteShop: () => void;
  sizeProfiles: { profile_id?: string; label?: string; width?: number; height?: number }[];
  selectedSizeIds: string[];
  toggleSize: (id: string) => void;
  hints: Record<string, string>;
  banner: string | null;
  onCreateOrSync: () => void;
  onResetWorkspace: () => void;
  busy: boolean;
  hasSession: boolean;
  planReady: boolean;
};

function RefGrid({
  paths,
  onRemove,
}: {
  paths: string[];
  onRemove: (path: string) => void;
}) {
  if (!paths.length) return null;
  return (
    <div className="ref-grid">
      {paths.map((p) => {
        const url = mediaUrl(p);
        return (
          <div key={p} className="ref-thumb">
            {url ? <img src={url} alt="" /> : <div className="ph" />}
            <button type="button" className="danger-text" onClick={() => onRemove(p)}>
              删除
            </button>
          </div>
        );
      })}
    </div>
  );
}

function layoutTemplateDescription(asset: LayoutAsset | undefined): string {
  if (!asset) return "";
  return (
    String(asset.structure_prompt_zh || "").trim() ||
    String(asset.prompt_fragment_zh || "").trim() ||
    String(asset.prompt_fragment || "").trim() ||
    String(asset.structure_prompt_en || "").trim()
  );
}

function formatRegionLine(region: {
  id?: string;
  role?: string;
  shape_type?: string;
  bbox?: { x?: number; y?: number; w?: number; h?: number };
  geometry_notes?: string;
}): string {
  const bbox = region.bbox || {};
  const shape = region.shape_type || "rect";
  const nums = [bbox.x, bbox.y, bbox.w, bbox.h].map((n) =>
    typeof n === "number" && Number.isFinite(n) ? String(n) : "?",
  );
  let line = `${region.id || "?"}[${region.role || "?"}/${shape}]: x=${nums[0]} y=${nums[1]} w=${nums[2]} h=${nums[3]}`;
  const notes = String(region.geometry_notes || "").trim();
  if (notes) line += `；${notes}`;
  return line;
}

function ShopSlotPreviewCard({
  label,
  assetId,
  asset,
}: {
  label: string;
  assetId: string;
  asset?: LayoutAsset;
}) {
  const refPath = asset?.reference_images?.[0] || "";
  const thumbUrl = mediaUrl(refPath);
  const desc = layoutTemplateDescription(asset);
  const regions = Array.isArray(asset?.rules?.regions) ? asset!.rules!.regions! : [];
  const regionLines = regions.map(formatRegionLine).filter(Boolean);

  return (
    <div className="shop-slot-card">
      <strong>{label}</strong>
      <span className="muted">{asset?.display_name || assetId || "未配置"}</span>
      {thumbUrl ? (
        <div className="shop-slot-thumb">
          <img src={thumbUrl} alt={asset?.display_name || label} />
        </div>
      ) : assetId ? (
        <div className="shop-slot-thumb empty muted">无参考图</div>
      ) : (
        <div className="shop-slot-thumb empty muted">未配置</div>
      )}
      {desc ? (
        <details className="shop-slot-fold">
          <summary>模板描述 / 排版</summary>
          <pre className="shop-slot-fold-body">{desc}</pre>
        </details>
      ) : null}
      {regionLines.length > 0 ? (
        <details className="shop-slot-fold">
          <summary>模板分区（{regionLines.length}）</summary>
          <ul className="shop-slot-regions">
            {regionLines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      ) : assetId ? (
        <p className="muted tiny">暂无分区分析</p>
      ) : null}
    </div>
  );
}

export default function ConfigPanel(props: Props) {
  const [shopMgmtOpen, setShopMgmtOpen] = useState(false);
  const {
    productName,
    setProductName,
    productBrief,
    setProductBrief,
    generationMode,
    setGenerationMode,
    marketplace,
    setMarketplace,
    marketplaces,
    forbidden,
    setForbidden,
    detailPaths,
    compositionPaths,
    onDetailUpload,
    onCompositionUpload,
    onRemoveDetail,
    onRemoveComposition,
    onClearDetailRefs,
    shops,
    selectedShopId,
    setSelectedShopId,
    layoutSlots,
    layoutAssets,
    newShopName,
    setNewShopName,
    onCreateShop,
    onIngestShop,
    onDeleteShop,
    sizeProfiles,
    selectedSizeIds,
    toggleSize,
    hints,
    banner,
    onCreateOrSync,
    onResetWorkspace,
    busy,
    hasSession,
    planReady,
  } = props;

  const selectedShop = shops.find((s) => s.shop_id === selectedShopId);
  const packMap = useMemo(() => {
    if (!selectedShop) return {} as Record<string, string>;
    return (selectedShop.packs?.[generationMode] || {}) as Record<string, string>;
  }, [selectedShop, generationMode]);

  const packModeLabel = generationMode === "aplus" ? "A+" : "主图";
  const slotOrderHint = useMemo(() => {
    if (!layoutSlots.length) return "";
    const order = layoutSlots
      .map((slot, i) => `${i + 1}.${slot.label || slot.image_type}`)
      .join(" → ");
    return `需按顺序上传 ${layoutSlots.length} 张：${order}`;
  }, [layoutSlots]);

  const siteLang = marketplaces.find((m) => m.site_id === marketplace);

  return (
    <section className="panel">
      <h2>1. 配置</h2>
      {banner && <p className="banner">{banner}</p>}

      <h3 className="subhead">生成类型</h3>
      <div className="mode-row">
        <button
          type="button"
          className={`mode-btn ${generationMode === "main_image" ? "on" : ""}`}
          onClick={() => setGenerationMode("main_image")}
        >
          主图生成
        </button>
        <button
          type="button"
          className={`mode-btn ${generationMode === "aplus" ? "on" : ""}`}
          onClick={() => setGenerationMode("aplus")}
        >
          A+ 图生成
        </button>
      </div>

      <StylePanel
        brandPalette={props.brandPalette}
        busy={busy}
        onUploadExtract={props.onUploadExtract}
        onClearPalette={props.onClearPalette}
        previewUrl={props.stylePreviewUrl}
        hint={hints.brand_style}
      />

      <h3 className="subhead">应用站点</h3>
      {hints.marketplace && <p className="hint">{hints.marketplace}</p>}
      <div className="chip-row site-chips">
        {marketplaces.map((m) => (
          <button
            key={m.site_id}
            type="button"
            className={`chip stretch ${marketplace === m.site_id ? "on primary" : ""}`}
            onClick={() => setMarketplace(m.site_id)}
          >
            {m.display_name || m.site_id}
          </button>
        ))}
      </div>
      {siteLang?.language_name && (
        <p className="muted">图上文案语言：{siteLang.language_name}</p>
      )}

      <h3 className="subhead">商品信息</h3>
      {hints.product_info && <p className="hint">{hints.product_info}</p>}
      <label>
        商品名
        <input value={productName} onChange={(e) => setProductName(e.target.value)} />
      </label>
      <label>
        商品简介 / 卖点（自由填写）
        <textarea rows={4} value={productBrief} onChange={(e) => setProductBrief(e.target.value)} />
      </label>
      <label>
        禁元素
        <input value={forbidden} onChange={(e) => setForbidden(e.target.value)} />
      </label>

      <div className="row-actions">
        <label className="file-row inline">
          外观细节参考图（必填）
          <input type="file" accept="image/*" multiple onChange={(e) => onDetailUpload(e.target.files)} />
        </label>
        <button type="button" className="ghost" onClick={onClearDetailRefs} disabled={!detailPaths.length}>
          清空全部
        </button>
        <button type="button" className="ghost" onClick={onResetWorkspace} disabled={busy || !hasSession}>
          清空工作区
        </button>
      </div>
      <RefGrid paths={detailPaths} onRemove={onRemoveDetail} />

      <label className="file-row">
        构图比例参考图（选填）
        <input
          type="file"
          accept="image/*"
          multiple
          onChange={(e) => onCompositionUpload(e.target.files)}
        />
      </label>
      <RefGrid paths={compositionPaths} onRemove={onRemoveComposition} />

      <h3 className="subhead">店铺排版套装</h3>
      {hints.layout && <p className="hint">{hints.layout}</p>}
      <p className="muted">生成创意方案前请选择完整店铺套装（一键填满各槽排版）。</p>
      <label>
        选择店铺套装
        <select value={selectedShopId} onChange={(e) => setSelectedShopId(e.target.value)}>
          <option value="">— 请选择套装 —</option>
          {shops.map((s) => (
            <option key={s.shop_id} value={s.shop_id}>
              {s.display_name}
              {s.complete_for_mode === false ? "（不完整）" : s.complete_for_mode ? "（完整）" : ""}
            </option>
          ))}
        </select>
      </label>
      {selectedShop && (
        <div className="shop-pack-preview">
          {layoutSlots.map((slot) => {
            const assetId = packMap[slot.image_type] || "";
            const asset = layoutAssets.find(
              (a) => String(a.asset_id || a.id || "") === assetId,
            );
            return (
              <ShopSlotPreviewCard
                key={slot.image_type}
                label={slot.label || slot.image_type}
                assetId={assetId}
                asset={asset}
              />
            );
          })}
          {selectedShop.complete_for_mode === false && (
            <p className="banner">当前模式套装不完整，请入库补齐后再生成方案。</p>
          )}
        </div>
      )}
      <div className="row-actions">
        <button type="button" className="ghost" onClick={() => setShopMgmtOpen((v) => !v)}>
          {shopMgmtOpen ? "收起 · 管理店铺排版套装" : "管理店铺排版套装"}
        </button>
      </div>
      {shopMgmtOpen && (
        <div className="mgmt-panel">
          <p className="muted">入库模式（与上方生成类型同步）</p>
          <div className="mode-row">
            <button
              type="button"
              className={`mode-btn ${generationMode === "main_image" ? "on" : ""}`}
              onClick={() => setGenerationMode("main_image")}
            >
              主图套装
            </button>
            <button
              type="button"
              className={`mode-btn ${generationMode === "aplus" ? "on" : ""}`}
              onClick={() => setGenerationMode("aplus")}
            >
              A+ 套装
            </button>
          </div>
          {slotOrderHint && <p className="muted">{slotOrderHint}</p>}
          <div className="row-actions">
            <input
              placeholder="新店铺名"
              value={newShopName}
              onChange={(e) => setNewShopName(e.target.value)}
            />
            <button type="button" onClick={onCreateShop} disabled={busy}>
              创建店铺
            </button>
            <label className="file-row inline">
              上传{packModeLabel}套装图
              <input
                type="file"
                accept="image/*"
                multiple
                disabled={!selectedShopId || busy}
                onChange={(e) => onIngestShop(e.target.files)}
              />
            </label>
            <button
              type="button"
              className="danger-text"
              disabled={!selectedShopId || busy}
              onClick={onDeleteShop}
            >
              删除当前店铺
            </button>
          </div>
        </div>
      )}

      {generationMode === "aplus" && (
        <>
          <h3 className="subhead">A+ 默认尺寸档案</h3>
          <div className="chip-row">
            {sizeProfiles.map((p) => {
              const id = String(p.profile_id || "");
              return (
                <button
                  key={id}
                  type="button"
                  className={`chip ${selectedSizeIds.includes(id) ? "on" : ""}`}
                  onClick={() => toggleSize(id)}
                >
                  {p.label || id} {p.width}×{p.height}
                </button>
              );
            })}
          </div>
        </>
      )}

      <div className="actions">
        <button type="button" onClick={onCreateOrSync} disabled={busy || !productName.trim()}>
          {hasSession ? "同步配置到会话" : "创建会话"}
        </button>
        {!planReady && (
          <p className="muted">
            生成方案前需：品牌提色完成 · 细节参考图 ≥1 · 店铺套装完整
          </p>
        )}
      </div>
    </section>
  );
}
