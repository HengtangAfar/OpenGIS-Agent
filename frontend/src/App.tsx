import { useEffect, useState } from "react";
import { Loader2, MessagesSquare, X } from "lucide-react";
import { CodeEvidencePanel } from "./components/CodeEvidencePanel";
import { ContentsPane } from "./components/ContentsPane";
import { FigureWorkbench } from "./components/FigureWorkbench";
import { MapCanvas } from "./components/MapCanvas";
import { RibbonBar } from "./components/RibbonBar";
import { RightDock } from "./components/RightDock";
import { SettingsModal } from "./components/SettingsModal";
import { TopBar } from "./components/TopBar";
import { useStudioStore } from "./store/useStudioStore";

export default function App() {
  const {
    ready,
    initError,
    activeTab,
    leftPaneOpen,
    rightPaneOpen,
    toast,
    setToast,
    bootstrap,
  } = useStudioStore();

  const [figurePath, setFigurePath] = useState<string | undefined>();
  const [leftWidth, setLeftWidth] = useState(252);
  const [rightWidth, setRightWidth] = useState(372);
  const [mobileChat, setMobileChat] = useState(false);
  const [folderOpen, setFolderOpen] = useState(false);

  const clampLeft = (w: number) => setLeftWidth(Math.max(200, Math.min(380, w)));
  const clampRight = (w: number) => setRightWidth(Math.max(300, Math.min(540, w)));

  useEffect(() => {
    void bootstrap();
  }, []);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(id);
  }, [toast]);

  if (!ready) {
    return (
      <div className="h-screen w-screen flex flex-col items-center justify-center bg-[#fbfbfa] text-[#181817] gap-3">
        {initError ? (
          <div className="max-w-md text-center space-y-3 p-6 bg-white rounded border border-[#dfded8]">
            <div className="text-[#b52a24] font-medium">无法启动 OpenGIS Studio</div>
            <div className="text-xs text-[#575650]">{initError}</div>
            <button
              onClick={() => void bootstrap()}
              className="mt-2 px-4 py-1.5 rounded bg-[#b52a24] text-white text-xs font-medium cursor-pointer"
            >
              重试连接
            </button>
          </div>
        ) : (
          <>
            <Loader2 className="w-6 h-6 animate-spin text-[#575650]" />
            <span className="text-xs text-[#575650]">正在连接本地空间引擎…</span>
          </>
        )}
      </div>
    );
  }

  return (
    <div
      className="studio-shell"
      style={{
        "--left-width": `${leftWidth}px`,
        "--right-width": `${rightWidth}px`,
      } as React.CSSProperties}
      data-left-open={leftPaneOpen}
      data-right-open={rightPaneOpen}
      data-mobile-chat={mobileChat}
    >
      <TopBar folderOpen={folderOpen} setFolderOpen={setFolderOpen} />
      <RibbonBar />

      <main className="studio-body">
        <ContentsPane />

        <div
          className="pane-splitter splitter-left"
          role="separator"
          tabIndex={0}
          aria-label="左侧内容栏宽度"
          aria-orientation="vertical"
          aria-valuenow={leftWidth}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
              e.preventDefault();
              clampLeft(leftWidth + (e.key === "ArrowLeft" ? -16 : 16));
            }
          }}
          onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
          onPointerMove={(e) => {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) clampLeft(e.clientX);
          }}
        />

        <section className="studio-center relative">
          <button
            className="md:hidden absolute top-2 right-2 z-30 px-2.5 py-1 bg-white border border-[#dfded8] rounded text-xs text-[#181817] flex items-center gap-1"
            onClick={() => setMobileChat((v) => !v)}
          >
            <MessagesSquare size={12} />
            <span>{mobileChat ? "返回视口" : "对话"}</span>
          </button>

          <div className="flex-1 min-h-0 relative">
            <div className={activeTab === "map" ? "h-full" : "hidden"}>
              <MapCanvas onSwitchFolder={() => setFolderOpen(true)} />
            </div>
            {activeTab === "figures" && <FigureWorkbench selectedPath={figurePath} onSelect={setFigurePath} />}
            {activeTab === "code" && <CodeEvidencePanel />}
          </div>
        </section>

        <div
          className="pane-splitter splitter-right"
          role="separator"
          tabIndex={0}
          aria-label="右侧面板宽度"
          aria-orientation="vertical"
          aria-valuenow={rightWidth}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
              e.preventDefault();
              clampRight(rightWidth + (e.key === "ArrowLeft" ? 16 : -16));
            }
          }}
          onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
          onPointerMove={(e) => {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) {
              clampRight(window.innerWidth - e.clientX);
            }
          }}
        />

        <RightDock
          onOpenResult={(path) => {
            setFigurePath(path);
            setMobileChat(false);
          }}
        />
      </main>

      <SettingsModal />

      {toast && (
        <div className="fixed bottom-8 left-1/2 -translate-x-1/2 z-50 bg-[#181817] text-[#fbfbfa] text-xs px-4 py-2 rounded border border-[#575650]/40 flex items-center gap-2.5">
          <span>{toast}</span>
          <button onClick={() => setToast(null)} className="text-[#86847c] hover:text-white cursor-pointer">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
