import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, ExternalLink, FolderOpen, Highlighter, ZoomIn, ZoomOut } from "lucide-react";
import { api, buildAuthedUrl } from "../api/client";
import { useStudioStore } from "../store/useStudioStore";

export function FigureWorkbench({ selectedPath, onSelect }: { selectedPath?: string; onSelect: (path: string) => void }) {
  const { figures, figureAnnotations, addFigureAnnotation, setChatDraft, setRightPaneTab, setToast } = useStudioStore();
  const [comparisonPath, setComparisonPath] = useState("");
  const [inspectOpen, setInspectOpen] = useState(false);
  const [mode, setMode] = useState<"single" | "side" | "swipe">("single");
  const [swipePos, setSwipePos] = useState(50);
  const [zoom, setZoom] = useState(1);
  const [annotating, setAnnotating] = useState(false);
  const [dragBox, setDragBox] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const [pendingBox, setPendingBox] = useState<[number, number, number, number] | null>(null);
  const [noteInput, setNoteInput] = useState("");
  const imgContainerRef = useRef<HTMLDivElement>(null);

  const current = figures.find((fig) => selectedPath && (fig.png_path === selectedPath || fig.svg_path === selectedPath)) ?? figures.at(-1);
  const alternatives = figures.filter((fig) => fig !== current);
  const prevFig = alternatives.find((fig) => fig.directory + "/" + fig.name === comparisonPath) ?? alternatives.at(-1);
  const figurePath = current?.png_path || current?.svg_path || "";

  useEffect(() => {
    setPendingBox(null);
    setDragBox(null);
    setAnnotating(false);
  }, [figurePath]);

  const figureImgUrl = (path: string | null) =>
    path ? buildAuthedUrl("/api/figures/file", { path, _t: figures.length }) : "";

  const startDraw = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!annotating || !imgContainerRef.current) return;
    const rect = imgContainerRef.current.getBoundingClientRect();
    const x = (e.clientX - rect.left) / rect.width;
    const y = (e.clientY - rect.top) / rect.height;
    setDragBox({ x0: x, y0: y, x1: x, y1: y });
  };

  const moveDraw = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!dragBox || !imgContainerRef.current) return;
    const rect = imgContainerRef.current.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setDragBox({ ...dragBox, x1: x, y1: y });
  };

  const endDraw = () => {
    if (!dragBox) return;
    const x0 = Math.min(dragBox.x0, dragBox.x1);
    const y0 = Math.min(dragBox.y0, dragBox.y1);
    const x1 = Math.max(dragBox.x0, dragBox.x1);
    const y1 = Math.max(dragBox.y0, dragBox.y1);
    setDragBox(null);
    if (x1 - x0 > 0.02 && y1 - y0 > 0.02) {
      setPendingBox([
        Number(x0.toFixed(3)),
        Number(y0.toFixed(3)),
        Number(x1.toFixed(3)),
        Number(y1.toFixed(3)),
      ]);
      setNoteInput("");
    }
  };

  const submitAnnotation = (e: React.FormEvent) => {
    e.preventDefault();
    if (!pendingBox || !noteInput.trim() || !current) return;
    addFigureAnnotation({
      id: `${Date.now()}`,
      figure_path: current.png_path || current.svg_path || "",
      norm_bbox: pendingBox,
      note: noteInput.trim(),
    });
    setPendingBox(null);
    setNoteInput("");
    setAnnotating(false);
    setToast("已将图上圈注挂载到对话输入框上方，可直接发送修改");
  };

  if (figures.length === 0) {
    return (
      <div className="h-full flex flex-col items-center justify-center text-slate-400 text-xs p-6">
        <p className="text-sm font-medium text-slate-600 mb-1">暂无成图</p>
        <p>在对话中提交制图任务，生成后可在这里查看版本和添加批注。</p>
      </div>
    );
  }

  const hygiene = current?.layout_diagnostics?.hygiene || {};
  const typography = current?.layout_diagnostics?.typography || {};
  const fixHints: string[] = Array.isArray(current?.layout_diagnostics?.fix_hints)
    ? current!.layout_diagnostics!.fix_hints
    : [];
  const hygieneChecks = [
    { label: "无堆叠副标题", warn: Boolean(hygiene.subtitle_detected_warning) },
    { label: "无白底贴片", warn: Boolean(hygiene.callout_box_warning) },
    { label: "无双刻度重叠", warn: Boolean(hygiene.duplicate_axis_ticks_warning) },
    { label: "中国底图合规", warn: Boolean(hygiene.china_standard_map_warning) },
    { label: "饰件无压盖", warn: Boolean(hygiene.chrome_overlap_warning) },
    { label: "组件无拥挤", warn: Boolean(hygiene.component_crowding_warning) },
    { label: "无文字裁切", warn: Boolean(hygiene.clipped_text_warning || hygiene.frame_overflow_warning) },
    { label: "留白均衡", warn: Boolean(current?.layout_diagnostics?.excessive_margin_warning) },
  ];

  return (
    <div className="h-full flex flex-col bg-[#f4f4f1]">
      {/* Swiss Figure Toolbar */}
      <div className="h-[42px] bg-[#fbfbfa] border-b border-[#ecebe6] px-5 flex items-center justify-between gap-4 shrink-0 text-xs">
        <div className="flex items-center gap-4 overflow-x-auto">
          {figures.map((fig) => (
            <button
              key={fig.id}
              onClick={() => onSelect(fig.png_path || fig.svg_path || "")}
              className={`py-1 shrink-0 cursor-pointer transition-colors ${
                fig === current
                  ? "text-[#181817] font-medium border-b-2 border-[#b52a24]"
                  : "text-[#86847c] hover:text-[#181817]"
              }`}
            >
              v{fig.version} · {fig.name}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <button
            onClick={() => { setMode("single"); setAnnotating((v) => !v); }}
            className={`px-2.5 py-1 rounded flex items-center gap-1.5 cursor-pointer transition-colors ${
              annotating
                ? "bg-[#b52a24] text-white"
                : "text-[#181817] hover:bg-[#ecebe7]"
            }`}
          >
            <Highlighter className="w-3.5 h-3.5" />
            {annotating ? "拖拽画框中…" : "圈注修改"}
          </button>

          {figures.length > 1 && (
            <select
              aria-label="版本对比"
              value={mode}
              onChange={(event) => {
                const value = event.target.value;
                if (value === "single" || value === "side" || value === "swipe") {
                  setMode(value);
                  setAnnotating(false);
                  setPendingBox(null);
                }
              }}
              className="h-7 px-2 rounded border border-[#dfded8] bg-white text-[#575650] text-xs"
            >
              <option value="single">单图</option>
              <option value="side">并排对比</option>
              <option value="swipe">卷帘对比</option>
            </select>
          )}

          {mode !== "single" && prevFig && (
            <select
              aria-label="对照版本"
              value={prevFig.directory + "/" + prevFig.name}
              onChange={(event) => setComparisonPath(event.target.value)}
              className="h-7 px-2 rounded border border-[#dfded8] bg-white text-[#575650] text-xs"
            >
              {alternatives.map((fig) => (
                <option key={fig.directory + "/" + fig.name} value={fig.directory + "/" + fig.name}>
                  对照 v{fig.version}
                </option>
              ))}
            </select>
          )}

          <button
            aria-expanded={inspectOpen}
            onClick={() => setInspectOpen(!inspectOpen)}
            className={`px-2 py-1 rounded cursor-pointer ${inspectOpen ? "bg-[#e6e5df] text-[#181817] font-medium" : "text-[#575650] hover:bg-[#ecebe7]"}`}
          >
            图件详情
          </button>

          <div className="flex items-center gap-1 text-[#575650]">
            <button aria-label="缩小成图" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))} className="p-1 rounded hover:bg-[#ecebe7] cursor-pointer">
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="text-xs w-10 text-center tabular">{Math.round(zoom * 100)}%</span>
            <button aria-label="放大成图" onClick={() => setZoom((z) => Math.min(3, z + 0.25))} className="p-1 rounded hover:bg-[#ecebe7] cursor-pointer">
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      <div className="figure-body flex-1 flex min-h-0">
        {/* Main viewport */}
        <div className="flex-1 overflow-auto p-9 flex items-center justify-center relative">
          {mode === "single" && current && (
            <div
              ref={imgContainerRef}
              onMouseDown={startDraw}
              onMouseMove={moveDraw}
              onMouseUp={endDraw}
              style={{ transform: `scale(${zoom})`, transformOrigin: "center" }}
              className={`relative bg-white p-3 border border-[#dfded8] inline-block transition-transform ${annotating ? "cursor-crosshair" : ""}`}
            >
              <img
                src={figureImgUrl(current.png_path || current.svg_path)}
                alt={current.name}
                className="max-h-[75vh] max-w-full block select-none"
                draggable={false}
              />
              {/* Saved red-box annotations */}
              {figureAnnotations.filter((ann) => ann.figure_path === figurePath).map((ann) => {
                const [x0, y0, x1, y1] = ann.norm_bbox;
                return (
                  <div
                    key={ann.id}
                    style={{ left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` }}
                    className="absolute border-2 border-rose-500 bg-rose-500/15 pointer-events-none"
                  >
                    <span className="bg-rose-600 text-white text-[10px] px-1 py-0.5 rounded-br">{ann.note}</span>
                  </div>
                );
              })}
              {/* Active drag box */}
              {dragBox && (
                <div
                  style={{
                    left: `${Math.min(dragBox.x0, dragBox.x1) * 100}%`,
                    top: `${Math.min(dragBox.y0, dragBox.y1) * 100}%`,
                    width: `${Math.abs(dragBox.x1 - dragBox.x0) * 100}%`,
                    height: `${Math.abs(dragBox.y1 - dragBox.y0) * 100}%`,
                  }}
                  className="absolute border-2 border-dashed border-rose-500 bg-rose-400/20 pointer-events-none"
                />
              )}
            </div>
          )}

          {mode === "side" && current && prevFig && (
            <div className="grid grid-cols-2 gap-4 w-full h-full items-center">
              <div className="bg-white p-2 rounded shadow flex flex-col items-center">
                <span className="text-xs text-slate-500 mb-1">对照 v{prevFig.version}</span>
                <img src={figureImgUrl(prevFig.png_path || prevFig.svg_path)} className="max-h-[68vh] object-contain" />
              </div>
              <div className="bg-white p-2 rounded shadow flex flex-col items-center">
                <span className="text-xs font-medium text-sky-700 mb-1">当前 v{current.version}</span>
                <img src={figureImgUrl(current.png_path || current.svg_path)} className="max-h-[68vh] object-contain" />
              </div>
            </div>
          )}

          {mode === "swipe" && current && prevFig && (
            <div className="relative bg-white shadow-lg inline-block overflow-hidden">
              <img src={figureImgUrl(current.png_path || current.svg_path)} className="max-h-[75vh] block select-none" />
              <div
                style={{ width: `${swipePos}%` }}
                className="absolute inset-y-0 left-0 overflow-hidden border-r-2 border-sky-500"
              >
                <img src={figureImgUrl(prevFig.png_path || prevFig.svg_path)} className="max-h-[75vh] max-w-none block select-none" />
              </div>
              <input
                type="range"
                min={0}
                max={100}
                value={swipePos}
                onChange={(e) => setSwipePos(Number(e.target.value))}
                className="absolute bottom-3 left-4 right-4 z-10 accent-sky-600"
              />
            </div>
          )}

          {pendingBox && (
            <form
              onSubmit={submitAnnotation}
              className="absolute bottom-5 left-1/2 -translate-x-1/2 bg-white shadow-2xl border border-slate-200 rounded-xl p-3 w-96 max-w-[95%] space-y-2 z-20"
            >
              <div className="text-xs font-semibold text-rose-700">添加局部修改批注 [{pendingBox.join(", ")}]</div>
              <input
                autoFocus
                value={noteInput}
                onChange={(e) => setNoteInput(e.target.value)}
                placeholder="例如：苏州无锡注记重叠，将次级标注微移并减字号"
                className="w-full border border-slate-300 rounded px-2.5 py-1.5 text-xs focus:outline-none focus:border-rose-500"
              />
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setPendingBox(null)} className="px-2.5 py-1 text-xs border rounded">
                  取消
                </button>
                <button type="submit" className="px-3 py-1 text-xs rounded bg-rose-600 text-white">
                  挂载批注
                </button>
              </div>
            </form>
          )}
        </div>

        {/* Right inspector sidebar */}
        {current && inspectOpen && (
          <aside className="w-64 bg-white border-l border-slate-200 p-3 overflow-y-auto space-y-4 text-xs shrink-0">
            <div>
              <h4 className="font-semibold text-slate-800 mb-2">版面卫生 5 项质检</h4>
              <div className="space-y-1.5">
                {hygieneChecks.map((chk) => (
                  <div key={chk.label} className="flex items-center gap-1.5">
                    {chk.warn ? (
                      <AlertTriangle className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                    ) : (
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    )}
                    <span className={chk.warn ? "text-amber-700 font-medium" : "text-slate-600"}>{chk.label}</span>
                  </div>
                ))}
              </div>
              {typography.font_sizes_pt?.length > 0 && (
                <div className="mt-2 text-[11px] text-slate-500">
                  字号层级：{typography.font_sizes_pt.join(" / ")} pt
                </div>
              )}
            </div>

            {fixHints.length > 0 && (
              <div className="space-y-1.5">
                <h4 className="font-semibold text-amber-800">修复建议 ({fixHints.length})</h4>
                {fixHints.map((hint, i) => (
                  <div key={i} className="p-2 rounded bg-amber-50 border border-amber-200 space-y-1">
                    <div className="text-[11px] text-amber-900 leading-snug">{hint}</div>
                    <button
                      onClick={() => {
                        setChatDraft(`请修复图 ${current.name}：${hint}`);
                        setRightPaneTab("chat");
                      }}
                      className="px-2.5 py-0.5 rounded bg-[#b52a24] text-white text-[11px]"
                    >
                      填入修复
                    </button>
                  </div>
                ))}
              </div>
            )}

            {current.svg_layers?.length > 0 && (
              <div>
                <h4 className="font-semibold text-slate-800 mb-1.5">SVG 语义图层 ({current.svg_layers.length})</h4>
                <div className="max-h-44 overflow-y-auto space-y-1">
                  {current.svg_layers.map((lyr) => (
                    <div key={lyr.id} className="flex items-center justify-between px-2 py-1 rounded bg-slate-50 font-mono text-[11px]">
                      <span className={lyr.semantic ? "text-sky-700 font-medium" : "text-slate-500"}>{lyr.id}</span>
                      <span className="text-slate-400">{lyr.child_count}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-1.5 pt-2 border-t border-slate-200">
              <button
                onClick={() => void api.revealOrOpen(current.png_path || current.svg_path || "", "reveal")}
                className="w-full py-1.5 px-2.5 rounded border border-slate-300 hover:bg-slate-50 flex items-center justify-center gap-1.5 cursor-pointer"
              >
                <FolderOpen className="w-3.5 h-3.5" /> 在资源管理器中显示
              </button>
              {current.svg_path && (
                <button
                  onClick={() => void api.revealOrOpen(current.svg_path!, "open")}
                  className="w-full py-1.5 px-2.5 rounded bg-sky-50 border border-sky-200 text-sky-700 hover:bg-sky-100 flex items-center justify-center gap-1.5 cursor-pointer"
                >
                  <ExternalLink className="w-3.5 h-3.5" /> 外部软件精修 SVG
                </button>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
