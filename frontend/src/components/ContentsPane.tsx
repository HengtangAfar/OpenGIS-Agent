import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  Eye,
  EyeOff,
  FolderPlus,
  Layers,
  Maximize2,
  Palette,
  Search,
  Table2,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useStudioStore } from "../store/useStudioStore";
import { isValidWgs84Bbox } from "../utils/layerOrder";
import type { LayerItem, LayerRole } from "../types/studio";

const ROLE_SECTIONS: Array<{ role: LayerRole; title: string }> = [
  { role: "result", title: "最终成果" },
  { role: "input", title: "原始输入" },
  { role: "intermediate", title: "中间过程" },
];

const RAMP_CSS: Record<string, string> = {
  pub_dem_terrain: "linear-gradient(90deg, #4b8f53, #d9ca82, #b8783e, #6d3a24, #f0eded)",
  nordic_snow: "linear-gradient(90deg, #eff6fb, #9ccae5, #3d82b8, #194873)",
  slate_teal: "linear-gradient(90deg, #edf4f4, #90c3c2, #2b7b7d, #114348)",
  carto_oryel: "linear-gradient(90deg, #f6d2a9, #f19c7c, #dd686c, #a83c5d)",
  terrain: "linear-gradient(90deg, #333399, #009966, #cccc66, #996633, #ffffff)",
  viridis: "linear-gradient(90deg, #440154, #31688e, #35b779, #fde725)",
  RdYlBu: "linear-gradient(90deg, #a50026, #fdae61, #ffffbf, #abd9e9, #313695)",
  magma: "linear-gradient(90deg, #000004, #721f81, #f1605d, #fcfdbf)",
  cividis: "linear-gradient(90deg, #00204d, #575c6e, #a69d75, #ffea46)",
};

function LayerSwatch({ layer }: { layer: LayerItem }) {
  if (layer.kind === "raster") {
    const bg = RAMP_CSS[layer.colormap] || RAMP_CSS.viridis;
    return (
      <div className="mt-1 pl-5 pr-1">
        <div className="h-2.5 w-full rounded-[2px] border border-[#cbd5d0]" style={{ background: bg }} />
      </div>
    );
  }
  const gtype = (layer.geometryType || "").toLowerCase();
  if (layer.styleField && layer.palette.length > 0) {
    return (
      <div className="mt-1 pl-5 pr-1 flex items-center gap-1">
        <div className="flex-1 h-2 rounded-[2px] overflow-hidden flex border border-[#cbd5d0]">
          {layer.palette.slice(0, 5).map((hex, i) => (
            <span key={i} className="flex-1 h-full" style={{ background: hex }} />
          ))}
        </div>
        <span className="text-[10px] text-[#849299] truncate max-w-[70px]">{layer.styleField}</span>
      </div>
    );
  }
  if (gtype.includes("point")) {
    return (
      <div className="mt-1 pl-5 flex items-center gap-1.5 text-[10px] text-[#849299]">
        <span className="w-2.5 h-2.5 rounded-full border border-white shadow-xs shrink-0" style={{ background: layer.color }} />
        <span>点要素</span>
      </div>
    );
  }
  if (gtype.includes("line")) {
    return (
      <div className="mt-1 pl-5 flex items-center gap-1.5 text-[10px] text-[#849299]">
        <span className="w-4 h-[2.5px] rounded-full shrink-0" style={{ background: layer.color }} />
        <span>线要素</span>
      </div>
    );
  }
  return (
    <div className="mt-1 pl-5 flex items-center gap-1.5 text-[10px] text-[#849299]">
      <span
        className="w-3.5 h-2.5 rounded-[1px] border shrink-0"
        style={{ background: `${layer.color}40`, borderColor: layer.color }}
      />
      <span>面要素</span>
    </div>
  );
}

export function ContentsPane() {
  const {
    isTauri,
    layers,
    activeLayerId,
    soloLayerId,
    orderPinned,
    pickerOpen,
    attachAndAddLayer,
    setLeftPaneOpen,
    setActiveLayerId,
    setActiveTab,
    setRightPaneTab,
    toggleLayerVisible,
    toggleLayerSolo,
    moveLayer,
    resetLayerOrder,
    removeLayer,
    zoomToLayer,
    setAttrLayerPath,
    setPickerOpen,
    setToast,
  } = useStudioStore();

  const [query, setQuery] = useState("");
  const [groupOpen, setGroupOpen] = useState<Record<LayerRole, boolean>>({
    result: true,
    input: true,
    intermediate: true,
  });
  const prevHasResultRef = useRef(false);

  useEffect(() => {
    const hasResult = layers.some((l) => l.role === "result");
    if (hasResult && !prevHasResultRef.current) {
      setGroupOpen((prev) => ({ ...prev, result: true, intermediate: false }));
    } else if (!hasResult && prevHasResultRef.current) {
      setGroupOpen((prev) => ({ ...prev, intermediate: true }));
    }
    prevHasResultRef.current = hasResult;
  }, [layers]);

  const openData = async () => {
    if (!isTauri) {
      setActiveTab("map");
      setPickerOpen(!pickerOpen);
      return;
    }
    try {
      const paths = await api.pickNativeSpatialFiles();
      for (const p of paths) await attachAndAddLayer(p);
    } catch (err: any) {
      setToast(err?.message || "打开数据失败");
    }
  };

  const q = query.trim().toLowerCase();
  const filtered = q ? layers.filter((l) => l.name.toLowerCase().includes(q)) : layers;
  const resolvedActiveId = layers.some((l) => l.id === activeLayerId) ? activeLayerId : layers[0]?.id ?? null;

  return (
    <aside className="studio-left" aria-label="内容图层目录">
      <div className="pane-header">
        <span className="flex items-center gap-2">
          <span>图层内容</span>
          <span className="text-[#86847c] font-normal tabular">{layers.length}</span>
        </span>
        <div className="flex items-center gap-1">
          <button
            onClick={resetLayerOrder}
            title="按制图层级排序 (点 > 线 > 面 > 栅格)"
            className={`p-1.5 rounded hover:bg-[#ecebe7] ${orderPinned ? "text-[#b52a24]" : "text-[#575650]"}`}
          >
            <ArrowUpDown size={13} />
          </button>
          <button
            onClick={() => void openData()}
            title="添加数据"
            className="p-1.5 rounded hover:bg-[#ecebe7] text-[#575650]"
          >
            <FolderPlus size={13} />
          </button>
          <button
            onClick={() => setLeftPaneOpen(false)}
            title="折叠内容栏"
            className="p-1.5 rounded hover:bg-[#ecebe7] text-[#86847c] hover:text-[#181817]"
          >
            <X size={13} />
          </button>
        </div>
      </div>

      {/* Compact search */}
      <div className="px-3.5 py-3 border-b border-[#ecebe6]">
        <div className="relative">
          <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#86847c]" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="筛选图层…"
            className="w-full h-8 pl-8 pr-2.5 text-xs rounded bg-white border border-[#dfded8] text-[#181817] placeholder:text-[#86847c] focus:outline-none focus:border-[#181817]"
          />
        </div>
      </div>

      {/* Layer Tree */}
      <div className="flex-1 overflow-y-auto py-2 space-y-3">
        {layers.length === 0 && (
          <div className="h-full flex flex-col items-center justify-center text-center gap-3 py-12 text-[#86847c] text-xs">
            <Layers size={22} strokeWidth={1.3} />
            <span>暂无图层</span>
            <button
              onClick={() => void openData()}
              className="px-3 py-1.5 rounded text-xs bg-white text-[#181817] border border-[#dfded8] hover:bg-[#ecebe7]"
            >
              + 加载数据
            </button>
          </div>
        )}

        {ROLE_SECTIONS.map(({ role, title }) => {
          const groupLayers = filtered.filter((l) => l.role === role);
          if (!groupLayers.length) return null;
          const isOpen = groupOpen[role];
          return (
            <div key={role} className="space-y-0.5">
              <button
                onClick={() => setGroupOpen((prev) => ({ ...prev, [role]: !prev[role] }))}
                className="w-full flex items-center justify-between px-4 py-1.5 text-[11.5px] text-[#86847c] hover:text-[#181817]"
              >
                <span className="flex items-center gap-1.5">
                  <ChevronDown size={12} className={`transition-transform ${isOpen ? "" : "-rotate-90"}`} />
                  <span>{title}</span>
                </span>
                <span className="tabular">{groupLayers.length}</span>
              </button>

              {isOpen &&
                groupLayers.map((lyr) => {
                  const idx = layers.findIndex((x) => x.id === lyr.id);
                  const isActive = lyr.id === resolvedActiveId;
                  const isSolo = soloLayerId === lyr.id;
                  const validBounds = isValidWgs84Bbox(lyr.fullBboxWgs84 || lyr.bboxWgs84);

                  return (
                    <div
                      key={lyr.id}
                      onClick={() => setActiveLayerId(lyr.id)}
                      className={`group py-2.5 px-4 cursor-pointer transition-colors border-l-2 ${
                        isActive
                          ? "bg-[#e6e5df] border-[#b52a24]"
                          : "border-transparent hover:bg-[#f4f4f1]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5">
                        <div className="flex items-center gap-2 min-w-0">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleLayerVisible(lyr.id);
                            }}
                            title={lyr.visible ? "隐藏图层" : "显示图层"}
                            className="shrink-0"
                          >
                            {lyr.visible ? (
                              <Eye size={13} className="text-[#181817]" />
                            ) : (
                              <EyeOff size={13} className="text-[#86847c]" />
                            )}
                          </button>
                          <span
                            className={`text-[12.5px] truncate ${
                              isActive ? "font-medium text-[#181817]" : "text-[#181817]"
                            }`}
                            title={lyr.path}
                          >
                            {lyr.name}
                          </span>
                        </div>

                        <div className="flex items-center gap-0.5 shrink-0 opacity-0 group-hover:opacity-100 transition-opacity text-[#4b5b63]">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              setActiveLayerId(lyr.id);
                              setRightPaneTab("symbology");
                            }}
                            title="编辑符号"
                            className="p-0.5 rounded hover:bg-white"
                          >
                            <Palette size={11} />
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleLayerSolo(lyr.id);
                            }}
                            title={isSolo ? "退出独显" : "独显"}
                            className={`px-1 rounded text-[10px] font-semibold ${
                              isSolo ? "bg-amber-500 text-white" : "hover:bg-white"
                            }`}
                          >
                            S
                          </button>
                          <button
                            disabled={!validBounds}
                            onClick={(e) => {
                              e.stopPropagation();
                              setActiveTab("map");
                              zoomToLayer(lyr.fullBboxWgs84 || lyr.bboxWgs84);
                            }}
                            title="缩放至此图层"
                            className="p-0.5 rounded hover:bg-white disabled:opacity-30"
                          >
                            <Maximize2 size={11} />
                          </button>
                          {lyr.kind === "vector" && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setActiveTab("map");
                                setAttrLayerPath(lyr.path);
                              }}
                              title="属性表"
                              className="p-0.5 rounded hover:bg-white"
                            >
                              <Table2 size={11} />
                            </button>
                          )}
                          {idx > 0 && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                moveLayer(lyr.id, -1);
                              }}
                              title="上移"
                              className="p-0.5 rounded hover:bg-white"
                            >
                              <ArrowUp size={11} />
                            </button>
                          )}
                          {idx < layers.length - 1 && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                moveLayer(lyr.id, 1);
                              }}
                              title="下移"
                              className="p-0.5 rounded hover:bg-white"
                            >
                              <ArrowDown size={11} />
                            </button>
                          )}
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              removeLayer(lyr.id);
                            }}
                            title="移除"
                            className="p-0.5 rounded hover:bg-white hover:text-rose-600"
                          >
                            <Trash2 size={11} />
                          </button>
                        </div>
                      </div>

                      <LayerSwatch layer={lyr} />
                    </div>
                  );
                })}
            </div>
          );
        })}
      </div>
    </aside>
  );
}
