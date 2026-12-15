import {
  BoxSelect,
  Crosshair,
  FolderPlus,
  Focus,
  Hand,
  Hexagon,
  Layers,
  MousePointerClick,
  Table2,
} from "lucide-react";
import { api } from "../api/client";
import { useStudioStore } from "../store/useStudioStore";
import type { BasemapKind, MapToolMode } from "../types/studio";

const MAP_TOOLS: Array<{ id: MapToolMode; icon: any; label: string }> = [
  { id: "pan", icon: Hand, label: "漫游" },
  { id: "identify", icon: Crosshair, label: "点查" },
  { id: "bbox", icon: BoxSelect, label: "框选" },
  { id: "polygon", icon: Hexagon, label: "绘面" },
  { id: "select_fid", icon: MousePointerClick, label: "点选" },
];

export function RibbonBar() {
  const {
    isTauri,
    layers,
    activeLayerId,
    figures,
    activeTab,
    mapTool,
    basemap,
    leftPaneOpen,
    pickerOpen,
    attachAndAddLayer,
    setActiveTab,
    setMapTool,
    setBasemap,
    setLeftPaneOpen,
    setPickerOpen,
    setAttrLayerPath,
    focusResultLayers,
    setToast,
  } = useStudioStore();

  const activeLayer = layers.find((l) => l.id === activeLayerId) ?? layers[0] ?? null;

  const openData = async () => {
    if (!isTauri) {
      setActiveTab("map");
      setPickerOpen(!pickerOpen);
      return;
    }
    try {
      const paths = await api.pickNativeSpatialFiles();
      for (const p of paths) await attachAndAddLayer(p);
      setActiveTab("map");
    } catch (err: any) {
      setToast(err?.message || "无法打开数据文件");
    }
  };

  return (
    <div className="studio-toolstrip" role="toolbar" aria-label="地图与工作区工具带">
      <div className="strip-group">
        <button className="strip-btn" onClick={() => void openData()} title="从工作目录或本机加载空间数据">
          <FolderPlus size={14} />
          <span>加载数据</span>
        </button>
        <button
          className="strip-btn"
          aria-pressed={leftPaneOpen}
          onClick={() => setLeftPaneOpen(!leftPaneOpen)}
          title="显示或隐藏左侧图层内容栏"
        >
          <Layers size={14} />
          <span>内容栏</span>
        </button>
        <button
          className="strip-btn"
          disabled={!activeLayer || activeLayer.kind !== "vector"}
          onClick={() => {
            if (activeLayer?.kind === "vector") {
              setActiveTab("map");
              setAttrLayerPath(activeLayer.path);
            }
          }}
          title="查看当前选中矢量图层的属性表"
        >
          <Table2 size={14} />
          <span>属性表</span>
        </button>

        <span className="swiss-sep-v mx-1.5" aria-hidden="true" />

        {MAP_TOOLS.map(({ id, icon: Icon, label }) => (
          <button
            key={id}
            className="strip-btn"
            aria-pressed={activeTab === "map" && mapTool === id}
            onClick={() => {
              setActiveTab("map");
              setMapTool(id);
            }}
            title={label}
          >
            <Icon size={14} />
            <span>{label}</span>
          </button>
        ))}

        <button
          className="strip-btn"
          disabled={layers.length === 0}
          onClick={() => {
            setActiveTab("map");
            focusResultLayers();
          }}
          title="缩放到成果或全部图层范围"
        >
          <Focus size={14} />
          <span>全图</span>
        </button>

        <span className="swiss-sep-v mx-1.5" aria-hidden="true" />

        <select
          aria-label="底图"
          value={basemap}
          onChange={(e) => setBasemap(e.target.value as BasemapKind)}
          className="strip-select"
        >
          <option value="offline">底图 · 浅灰</option>
          <option value="positron">底图 · Carto 浅色</option>
          <option value="dark">底图 · Carto 深色</option>
          <option value="osm">底图 · OSM</option>
        </select>
      </div>

      <nav className="strip-tabs" aria-label="主视口切换">
        <button className="stage-tab" aria-pressed={activeTab === "map"} onClick={() => setActiveTab("map")}>
          地图视图
        </button>
        <button className="stage-tab" aria-pressed={activeTab === "figures"} onClick={() => setActiveTab("figures")}>
          <span>成图版面</span>
          {figures.length > 0 && <span className="text-[#86847c] tabular">{figures.length}</span>}
        </button>
        <button className="stage-tab" aria-pressed={activeTab === "code"} onClick={() => setActiveTab("code")}>
          代码证据
        </button>
      </nav>
    </div>
  );
}
