import { useState } from "react";
import { Send } from "lucide-react";
import { useStudioStore } from "../store/useStudioStore";
import { BASEMAP_OPTIONS } from "../types/studio";
import { missingBasemapProvider } from "../utils/basemap";

export function LayoutComposerPane() {
  const { layers, selectedLayerPaths, sendMessage, setRightPaneTab, busy, basemap, basemapLabels, hillshadeOverlay, basemapConfig } = useStudioStore();
  const [includeBasemap, setIncludeBasemap] = useState(false);
  const missingProvider = missingBasemapProvider(basemap, basemapConfig);
  const basemapLabel = BASEMAP_OPTIONS.find(([id]) => id === basemap)?.[1] ?? basemap;
  const availableBasemap = !missingProvider && (basemap !== "offline" || hillshadeOverlay);
  const [skeleton, setSkeleton] = useState("study_area");
  const [palette, setPalette] = useState("pub_dem_terrain");
  const [northStyle, setNorthStyle] = useState("compass_star");
  const [scaleStyle, setScaleStyle] = useState("cartographic");
  const [lang, setLang] = useState("全图中文");
  const [title, setTitle] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const skMap: Record<string, string> = {
      study_area: "三联研究区区位图 (create_study_area_layout)",
      thematic: "专题图 (create_thematic_layout)",
      composite: "主图+统计复合图 (create_composite_layout)",
    };
    const targetLayers = selectedLayerPaths.length
      ? selectedLayerPaths
      : layers.filter((l) => l.visible).map((l) => l.path);
    const parts = [
      `按以下规格绘制出版级地图：`,
      `- 版式骨架：${skMap[skeleton]}`,
      `- 色板偏好：${palette}`,
      `- 指北针/比例尺：${northStyle} + ${scaleStyle}`,
      `- 注记语言：${lang}`,
      title.trim() ? `- 标题：${title.trim()}` : null,
      includeBasemap && availableBasemap
        ? `- 将当前底图纳入主图框底层。设置主图框范围和 CRS 后调用 add_tile_basemap(ax, crs, basemap="${basemap}", labels=${basemapLabels ? "True" : "False"}, hillshade=${hillshadeOverlay ? "True" : "False"})，密钥从工作台设置读取。保留上层矢量和文字可编辑。`
        : null,
      includeBasemap && !availableBasemap ? "- 当前底图不可用，跳过在线底图。" : null,
      targetLayers.length ? `- 优先使用当前图层：${targetLayers.join(", ")}` : null,
      `完成后导出 PNG 与 SVG，并确保 layout_diagnostics 告警清零。`,
    ].filter(Boolean);
    setRightPaneTab("chat");
    await sendMessage(parts.join("\n"));
  };

  return (
    <form onSubmit={handleSubmit} className="flex-1 overflow-y-auto p-3 space-y-3 text-xs">
      <div className="space-y-1">
        <label className="block text-[11px] font-medium text-[#4b5b63]">版式骨架</label>
        <select value={skeleton} onChange={(e) => setSkeleton(e.target.value)} className="w-full h-7 px-2 rounded border border-[#d8e0dc] bg-white">
          <option value="study_area">三联研究区 (宏观+区域+主区)</option>
          <option value="thematic">专题分布图 (单/多面板)</option>
          <option value="composite">地图 + 统计复合版面</option>
        </select>
      </div>

      <div className="space-y-1">
        <label className="block text-[11px] font-medium text-[#4b5b63]">推荐色板</label>
        <select value={palette} onChange={(e) => setPalette(e.target.value)} className="w-full h-7 px-2 rounded border border-[#d8e0dc] bg-white">
          <option value="pub_dem_terrain">pub_dem_terrain (地形高程)</option>
          <option value="nordic_snow">nordic_snow (冷雪/降水)</option>
          <option value="slate_teal">slate_teal (青灰连续)</option>
          <option value="carto_oryel">carto_oryel (暖橙强度/流向)</option>
          <option value="pub_lulc">pub_lulc (土地利用分类)</option>
        </select>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <div className="space-y-1">
          <label className="block text-[11px] font-medium text-[#4b5b63]">指北针</label>
          <select value={northStyle} onChange={(e) => setNorthStyle(e.target.value)} className="w-full h-7 px-1.5 rounded border border-[#d8e0dc] bg-white">
            <option value="compass_star">罗盘星</option>
            <option value="sleek_needle">细针</option>
            <option value="chevron">斜角箭头</option>
            <option value="line_arrow">极简线框</option>
          </select>
        </div>
        <div className="space-y-1">
          <label className="block text-[11px] font-medium text-[#4b5b63]">比例尺</label>
          <select value={scaleStyle} onChange={(e) => setScaleStyle(e.target.value)} className="w-full h-7 px-1.5 rounded border border-[#d8e0dc] bg-white">
            <option value="cartographic">黑白棋盘格</option>
            <option value="ticked">刻度线</option>
            <option value="double_box">双段方格</option>
          </select>
        </div>
      </div>

      <div className="space-y-1">
        <label className="block text-[11px] font-medium text-[#4b5b63]">图面语言</label>
        <select value={lang} onChange={(e) => setLang(e.target.value)} className="w-full h-7 px-2 rounded border border-[#d8e0dc] bg-white">
          <option value="全图中文">全图中文</option>
          <option value="全图英文">全图英文</option>
        </select>
      </div>

      <div className="space-y-1">
        <label className="block text-[11px] font-medium text-[#4b5b63]">主标题（可选）</label>
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="留空则按数据自动命名"
          className="w-full h-7 px-2 rounded border border-[#d8e0dc] bg-white focus:outline-none focus:border-[#0f766e]"
        />
      </div>

      <div className="space-y-1">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={includeBasemap} onChange={(e) => setIncludeBasemap(e.target.checked)} />
          将当前底图纳入成图地图框
        </label>
        {includeBasemap && <div className="pl-5 text-slate-600">
          <p>当前底图 · {basemapLabel} · 注记{basemapLabels ? "开启" : "关闭"} · 山体阴影{hillshadeOverlay ? "开启" : "关闭"}</p>
          {!availableBasemap && <p role="status" className="text-amber-700">
            {missingProvider ? `缺少 ${missingProvider} 密钥，将跳过在线底图。` : "当前为离线底图，将跳过在线底图。"}
          </p>}
        </div>}
      </div>

      <button
        type="submit"
        disabled={busy}
        className="w-full h-8 rounded bg-[#0f766e] hover:bg-[#115e59] disabled:opacity-40 text-white font-medium flex items-center justify-center gap-1.5"
      >
        <Send size={13} />
        <span>交给 Agent 出图</span>
      </button>
    </form>
  );
}
