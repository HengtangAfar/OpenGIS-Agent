import { useEffect, useState } from "react";
import { FolderOpen, Plus, Settings } from "lucide-react";
import { api } from "../api/client";
import { useStudioStore } from "../store/useStudioStore";

export function TopBar({
  folderOpen,
  setFolderOpen,
}: {
  folderOpen: boolean;
  setFolderOpen: (value: boolean) => void;
}) {
  const {
    isTauri,
    projectDir,
    sessions,
    activeSessionId,
    usage,
    env,
    switchProject,
    selectSession,
    createNewSession,
    setSettingsOpen,
    setToast,
  } = useStudioStore();

  const [folderInput, setFolderInput] = useState(projectDir);
  const [newSessPromptOpen, setNewSessPromptOpen] = useState(false);
  const [newSessName, setNewSessName] = useState("");

  useEffect(() => {
    if (folderOpen) setFolderInput(projectDir);
  }, [folderOpen, projectDir]);

  const handleOpenFolder = async () => {
    if (isTauri) {
      const picked = await api.pickNativeFolder();
      if (picked) {
        try {
          await switchProject(picked);
        } catch (err: any) {
          setToast(err?.message || "切换目录失败");
        }
      }
      return;
    }
    setFolderInput(projectDir);
    setFolderOpen(true);
  };

  const handleSubmitFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!folderInput.trim()) return;
    try {
      await switchProject(folderInput.trim());
      setFolderOpen(false);
    } catch (err: any) {
      setToast(err?.message || "目录无效");
    }
  };

  const handleCreateSession = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await createNewSession(newSessName.trim() || undefined);
      setNewSessName("");
      setNewSessPromptOpen(false);
    } catch (err: any) {
      setToast(err?.message || "新建会话失败");
    }
  };

  return (
    <header className="studio-header">
      <div className="flex items-center gap-4 min-w-0">
        <div className="studio-brand">
          <span className="brand-seal" aria-hidden="true" />
          <strong>
            OpenGIS <span>Studio</span>
          </strong>
        </div>

        <span className="swiss-sep-v" aria-hidden="true" />

        <button className="project-button" title={projectDir} onClick={handleOpenFolder}>
          <FolderOpen size={13} className="text-[#575650] shrink-0" />
          <span>{projectDir.split(/[\\/]/).filter(Boolean).pop() || projectDir || "工作目录"}</span>
        </button>
      </div>

      <div className="session-controls">
        <select
          aria-label="分析会话"
          value={activeSessionId}
          onChange={(e) => void selectSession(e.target.value)}
        >
          {sessions.map((session) => (
            <option key={session.session_id} value={session.session_id}>
              {/^[0-9a-f]{12}$/.test(session.session_id)
                ? session.title || `会话 · ${session.session_id.slice(-4)}`
                : session.session_id}
              {session.waiting ? " · 待确认" : session.busy ? " · 运行中" : ""}
            </option>
          ))}
        </select>

        <button className="icon-btn" title="新建会话" aria-label="新建会话" onClick={() => setNewSessPromptOpen(true)}>
          <Plus size={14} />
          <span>新建</span>
        </button>

        <span className="swiss-sep-v" aria-hidden="true" />

        <span
          className="hidden sm:inline-block text-xs text-[#575650] px-1.5 tabular"
          title={`缓存命中 ${(usage.cache_hit_ratio * 100).toFixed(1)}% · 输入 ${usage.prompt_tokens} · 输出 ${usage.completion_tokens}`}
        >
          ¥{usage.estimated_cny.toFixed(2)}
        </span>

        <button
          className="icon-btn"
          aria-label="工作台设置"
          title={env?.credentials.model || "模型与偏好设置"}
          onClick={() => setSettingsOpen(true)}
        >
          <Settings size={14} />
          <span className="hidden sm:inline">设置</span>
        </button>
      </div>

      {folderOpen && (
        <div className="fixed inset-0 bg-black/30 z-50 flex items-center justify-center p-4">
          <form onSubmit={handleSubmitFolder} className="bg-white text-[#181817] rounded border border-[#dfded8] w-full max-w-md p-5 space-y-4">
            <h3 className="font-medium text-sm">切换工作目录</h3>
            <input
              type="text"
              value={folderInput}
              onChange={(e) => setFolderInput(e.target.value)}
              className="w-full border border-[#dfded8] rounded px-3 py-2 text-xs font-mono focus:outline-none focus:border-[#181817]"
              placeholder="输入绝对路径，如 D:/gis_project"
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setFolderOpen(false)} className="px-3.5 py-1.5 text-xs rounded border border-[#dfded8] text-[#575650] hover:bg-[#f4f4f1]">
                取消
              </button>
              <button type="submit" className="px-3.5 py-1.5 text-xs rounded bg-[#b52a24] text-white hover:opacity-90">
                切换
              </button>
            </div>
          </form>
        </div>
      )}

      {newSessPromptOpen && (
        <div className="fixed inset-0 bg-black/30 z-50 flex items-center justify-center p-4">
          <form onSubmit={handleCreateSession} className="bg-white text-[#181817] rounded border border-[#dfded8] w-full max-w-sm p-5 space-y-4">
            <h3 className="font-medium text-sm">新建会话</h3>
            <input
              type="text"
              value={newSessName}
              onChange={(e) => setNewSessName(e.target.value)}
              className="w-full border border-[#dfded8] rounded px-3 py-2 text-xs focus:outline-none focus:border-[#181817]"
              placeholder="名称（可留空）"
            />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setNewSessPromptOpen(false)} className="px-3.5 py-1.5 text-xs rounded border border-[#dfded8] text-[#575650] hover:bg-[#f4f4f1]">
                取消
              </button>
              <button type="submit" className="px-3.5 py-1.5 text-xs rounded bg-[#b52a24] text-white hover:opacity-90">
                创建
              </button>
            </div>
          </form>
        </div>
      )}
    </header>
  );
}
