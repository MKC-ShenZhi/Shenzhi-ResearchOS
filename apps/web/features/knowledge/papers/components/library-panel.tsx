"use client";

import { useEffect, useState } from "react";
import { useRefreshPaperInteraction } from "@/features/knowledge/interactions/use-refresh-paper-interaction";
import { Bookmark, BookOpen, CircleCheck, FileText, Folder, History, LoaderCircle, Network, Plus, Star, ThumbsUp } from "lucide-react";
import { ApiError } from "@/clients/backend/http";
import { useAuth } from "@/components/auth/auth-provider";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useCollections } from "@/stores/collections";
import { FeatureNavigationLink } from "@/components/common/feature-availability-provider";
import { FolderMoreButton } from "./collection-picker";
import type { SavedInteractionsTab } from "./saved-interactions";

/** 我的文献库导航：快捷视图、阅读状态与自定义文件夹。 */
export function LibraryPanel({
  allActive,
  onAllClick,
  historyActive,
  interactionTab,
  onInteractionsClick,
  onHistoryClick,
  selectedFolderId,
  onFolderClick,
}: {
  allActive: boolean;
  onAllClick: () => void;
  historyActive: boolean;
  interactionTab: SavedInteractionsTab | null;
  onInteractionsClick: (tab: "collections" | "likes") => void;
  onHistoryClick: () => void;
  selectedFolderId: number | null;
  onFolderClick: (folderId: number) => void;
}) {
  const { folders: storedFolders, loading, loadFolders, createFolder, renameFolder, deleteFolder } = useCollections();
  const refreshInteractions = useRefreshPaperInteraction();
  const identityKey = useCollections((state) => state.identityKey);
  const [dialog, setDialog] = useState<"create" | "rename" | "delete" | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const { session, isPending } = useAuth();
  const sessionUserId = session?.user?.id ?? null;
  const folders = !isPending && identityKey === sessionUserId ? storedFolders.filter((folder) => folder.id > 0) : [];
  const readingFolders = folders.filter((folder) => folder.is_default);
  const customFolders = folders.filter((folder) => !folder.is_default);
  const interactionsActive = interactionTab !== null;

  useEffect(() => {
    if (isPending || identityKey !== sessionUserId) return;
    loadFolders().catch(() => {});
  }, [identityKey, isPending, loadFolders, sessionUserId]);

  function openCreate() { setName(""); setError(""); setDialog("create"); }
  function openRename(folderId: number, currentName: string) { setEditingId(folderId); setName(currentName); setError(""); setDialog("rename"); }
  function openDelete(folderId: number) { setEditingId(folderId); setError(""); setDialog("delete"); }

  async function submitDialog() {
    if (dialog === "delete" && editingId !== null) {
      try {
        await deleteFolder(editingId);
        // Deleting a folder can remove the last collection of several papers.
        void refreshInteractions();
        if (selectedFolderId === editingId) onFolderClick(folders.find((folder) => folder.id !== editingId)?.id ?? 0);
        setDialog(null);
      }
      catch (reason) { setError(reason instanceof ApiError && reason.status === 401 ? "该功能需要登录后使用，请先登录" : "删除失败，请重试"); }
      return;
    }
    if (!name.trim()) { setError("文件夹名称不能为空"); return; }
    try {
      if (dialog === "create") {
        const folder = await createFolder(name);
        onFolderClick(folder.id);
      } else if (dialog === "rename" && editingId !== null) {
        await renameFolder(editingId, name);
      }
      setDialog(null);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) setError("该功能需要登录后使用，请先登录");
      else setError(reason instanceof ApiError && reason.status === 409 ? "名称已存在，请更换" : "操作失败，请重试");
    }
  }

  return (
    <aside className="flex w-full min-h-0 shrink-0 flex-col self-stretch overflow-hidden border-b border-line bg-card p-4 lg:w-60 lg:border-b-0 lg:border-r lg:p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-[15px] font-bold text-ink">我的文献库</h2>
      </div>

      <nav aria-label="文献导航" className="mt-5 max-h-72 min-h-0 space-y-4 overflow-y-auto overflow-x-hidden pr-1 lg:max-h-none lg:flex-1">
        <section aria-label="快捷视图">
          <h3 className="mb-2 px-2 text-xs text-faint">快捷视图</h3>
          <div className="space-y-0.5">
            <button type="button" onClick={onAllClick} aria-pressed={allActive} className={cn("flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 py-2 text-left text-sm transition-colors", allActive ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
              <FileText className="size-4 shrink-0" />全部文献
            </button>
            {([
              { id: "collections", label: "已收藏", icon: Star },
              { id: "likes", label: "已点赞", icon: ThumbsUp },
            ] as const).map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" onClick={() => onInteractionsClick(id)} aria-pressed={interactionTab === id} className={cn("flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 py-2 text-left text-sm transition-colors", interactionTab === id ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
                <Icon className="size-4 shrink-0" />{label}
              </button>
            ))}
            <button type="button" onClick={onHistoryClick} aria-pressed={historyActive} className={cn("flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2 py-2 text-left text-sm transition-colors", historyActive ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
              <History className="size-4 shrink-0" />浏览历史
            </button>
          </div>
        </section>

        {[
          { label: "阅读状态", items: readingFolders },
          { label: "自定义文件夹", items: customFolders },
        ].map(({ label, items: groupFolders }) => (
          <section key={label} aria-label={label} className="border-t border-line pt-4">
            <div className="mb-2 flex items-center justify-between px-2">
              <h3 className="text-xs text-faint">{label}</h3>
              {label === "自定义文件夹" && <button type="button" onClick={openCreate} aria-label="新建文件夹" title="新建文件夹" className="cursor-pointer rounded-md p-1 text-muted transition-colors hover:bg-chip hover:text-primary"><Plus className="size-4" /></button>}
            </div>
            <ul className="space-y-0.5">
              {loading && <li className="flex items-center justify-center py-4 text-xs text-faint"><LoaderCircle className="size-4 animate-spin" /></li>}
              {!loading && groupFolders.length === 0 && <li className="px-2 py-3 text-xs text-faint">{label === "阅读状态" ? "暂无阅读状态文件夹" : "暂无自定义文件夹"}</li>}
              {groupFolders.map((folder) => {
                const active = !allActive && !historyActive && !interactionsActive && folder.id === selectedFolderId;
                const Icon = !folder.is_default ? Folder : folder.system_key === "reading" ? BookOpen : folder.system_key === "read" ? CircleCheck : Bookmark;
                return (
                  <li key={folder.id} className="flex items-center gap-1">
                    <button type="button" onClick={() => onFolderClick(folder.id)} aria-pressed={active} className={cn("flex min-w-0 flex-1 cursor-pointer items-center gap-2.5 rounded-lg px-2 py-2 text-sm transition-colors", active ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
                      <Icon className="size-4 shrink-0" />
                      <span className="min-w-0 flex-1 truncate text-left">{folder.name}</span>
                      <span className={cn("text-xs tabular-nums", active ? "text-primary" : "text-faint")}>{folder.paper_count}</span>
                    </button>
                    {!folder.is_default && <FolderMoreButton onRename={() => openRename(folder.id, folder.name)} onDelete={() => openDelete(folder.id)} />}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </nav>

      <div className="mt-auto shrink-0 border-t border-line pt-4">
        <FeatureNavigationLink href="/knowledge/graph" className="flex items-center gap-2.5 rounded-lg bg-panel p-2.5 text-sm text-ink-2 transition-colors hover:bg-primary-soft">
          <Network className="size-4 text-primary" />
          关系图谱
        </FeatureNavigationLink>
      </div>
      {dialog && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/20 p-4" role="presentation">
          <div className="w-full max-w-sm rounded-2xl bg-card p-5 shadow-card" role="dialog" aria-modal="true">
            <h3 className="text-base font-semibold text-ink">{dialog === "delete" ? "删除文件夹" : dialog === "rename" ? "重命名文件夹" : "新建文件夹"}</h3>
            {dialog === "delete" ? <p className="mt-3 text-sm text-muted">是否确认删除？该操作不可撤回</p> : <input autoFocus value={name} onChange={(event) => setName(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") void submitDialog(); }} className="mt-4 h-10 w-full rounded-lg border border-line bg-background px-3 text-sm text-ink outline-none focus-visible:border-primary/50" placeholder="文件夹名称" />}
            {error && <p className="mt-2 text-xs text-danger">{error}</p>}
            <div className="mt-5 flex justify-end gap-2"><Button type="button" variant="ghost" onClick={() => setDialog(null)}>取消</Button><Button type="button" variant={dialog === "delete" ? "danger" : "default"} onClick={() => void submitDialog()}>{dialog === "delete" ? "确认删除" : "确认"}</Button></div>
          </div>
        </div>
      )}
    </aside>
  );
}
