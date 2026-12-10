"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRefreshPaperInteraction } from "@/features/knowledge/interactions/use-refresh-paper-interaction";
import { FileText, History, LoaderCircle, Network, PanelLeftClose, PanelLeftOpen, Plus, Star, ThumbsUp, X } from "lucide-react";
import { ApiError } from "@/clients/backend/http";
import { fetchMyLikes } from "@/clients/backend/interactions";
import { fetchLibraryItems } from "@/clients/backend/library";
import { useAuth } from "@/components/auth/auth-provider";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useCollections, type CollectionFolderAppearance } from "@/stores/collections";
import { FeatureNavigationLink } from "@/components/common/feature-availability-provider";
import { FolderMoreButton } from "./collection-picker";
import { READING_STATES } from "../constants/folders";
import { getFolderAppearance } from "../constants/folder-appearance";
import { FolderAppearancePicker } from "./folder-appearance-picker";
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
  const [collapsed, setCollapsed] = useState(false);
  const [dialog, setDialog] = useState<"create" | "rename" | "delete" | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [appearance, setAppearance] = useState<CollectionFolderAppearance>({});
  const [dialogBusy, setDialogBusy] = useState(false);
  const [error, setError] = useState("");
  const { session, isPending } = useAuth();
  const sessionUserId = session?.user?.id ?? null;
  const folders = !isPending && identityKey === sessionUserId ? storedFolders.filter((folder) => folder.id > 0) : [];
  const readingFolders = folders.filter((folder) => folder.is_default);
  const customFolders = folders.filter((folder) => !folder.is_default);
  const interactionsActive = interactionTab !== null;
  const countsEnabled = !isPending && Boolean(sessionUserId) && identityKey === sessionUserId;
  const allParams = { page: 1, page_size: 1 };
  const collectionParams = { ...allParams, source_type: "platform" as const };
  const allCount = useQuery({
    queryKey: ["library-items", sessionUserId, allParams],
    queryFn: ({ signal }) => fetchLibraryItems(sessionUserId!, allParams, signal),
    select: (data) => data.total,
    enabled: countsEnabled, staleTime: 30_000, refetchOnWindowFocus: "always", retry: false,
  });
  const collectionCount = useQuery({
    queryKey: ["library-items", sessionUserId, collectionParams],
    queryFn: ({ signal }) => fetchLibraryItems(sessionUserId!, collectionParams, signal),
    select: (data) => data.total,
    enabled: countsEnabled, staleTime: 30_000, refetchOnWindowFocus: "always", retry: false,
  });
  const likeCount = useQuery({
    queryKey: ["my-likes", sessionUserId, 1, 1],
    queryFn: () => fetchMyLikes(sessionUserId!, 1, 1),
    select: (data) => data.total,
    enabled: countsEnabled, staleTime: 30_000, refetchOnWindowFocus: "always", retry: false,
  });
  const counts = {
    all: countsEnabled && !allCount.isError ? allCount.data : undefined,
    collections: countsEnabled && !collectionCount.isError ? collectionCount.data : undefined,
    likes: countsEnabled && !likeCount.isError ? likeCount.data : undefined,
  };

  useEffect(() => {
    if (isPending || identityKey !== sessionUserId) return;
    loadFolders().catch(() => {});
  }, [identityKey, isPending, loadFolders, sessionUserId]);

  function openCreate() { setName(""); setAppearance({}); setEditingId(null); setError(""); setDialog("create"); }
  function openRename(folderId: number, currentName: string) {
    const folder = folders.find((item) => item.id === folderId);
    setEditingId(folderId); setName(currentName);
    setAppearance({ icon_key: folder?.icon_key ?? null, color_key: folder?.color_key ?? null });
    setError(""); setDialog("rename");
  }
  function openDelete(folderId: number) { setEditingId(folderId); setError(""); setDialog("delete"); }

  async function submitDialog() {
    if (dialogBusy) return;
    if (dialog !== "delete" && !name.trim()) { setError("文件夹名称不能为空"); return; }
    setDialogBusy(true);
    setError("");
    try {
      if (dialog === "delete" && editingId !== null) {
        await deleteFolder(editingId);
        // Deleting a folder can remove the last collection of several papers.
        void refreshInteractions();
        if (selectedFolderId === editingId) onFolderClick(folders.find((folder) => folder.id !== editingId)?.id ?? 0);
      } else if (dialog === "create") {
        const folder = await createFolder(name.trim(), appearance);
        onFolderClick(folder.id);
      } else if (dialog === "rename" && editingId !== null) {
        await renameFolder(editingId, name.trim(), appearance);
        void refreshInteractions();
      }
      setDialog(null);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) setError("该功能需要登录后使用，请先登录");
      else setError(reason instanceof ApiError && reason.status === 409 ? "名称已存在，请更换" : "操作失败，请重试");
    } finally { setDialogBusy(false); }
  }

  const preview = getFolderAppearance(appearance.icon_key, appearance.color_key);
  const PreviewIcon = preview.icon;

  return (
    <aside aria-label="我的文献库侧栏" className={cn("flex w-full min-h-0 shrink-0 flex-col self-stretch overflow-hidden border-b border-line bg-card p-3 lg:border-b-0 lg:border-r lg:pb-3 lg:pt-5 transition-[width] duration-200", collapsed ? "lg:w-12 lg:px-2" : "lg:w-52 lg:px-3")}>
      <div className="flex h-9 shrink-0 items-center justify-between gap-1">
        <h2 className={cn("text-sm font-bold text-ink", collapsed && "lg:hidden")}>我的文献库</h2>
        <button type="button" onClick={() => setCollapsed((value) => !value)} aria-expanded={!collapsed} aria-controls="library-navigation" aria-label={collapsed ? "展开文献库侧栏" : "收起文献库侧栏"} title={collapsed ? "展开文献库侧栏" : "收起文献库侧栏"} className="hidden size-8 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-chip hover:text-ink lg:flex">
          {collapsed ? <PanelLeftOpen className="size-4" strokeWidth={1.8} /> : <PanelLeftClose className="size-4" strokeWidth={1.8} />}
        </button>
      </div>

      <nav id="library-navigation" aria-label="文献导航" className={cn("mt-2 max-h-64 min-h-0 space-y-3 overflow-y-auto overflow-x-hidden pr-0.5 lg:max-h-none lg:flex-1", collapsed && "lg:hidden")}>
        <section aria-label="快捷视图">
          <h3 className="mb-1 px-2 text-[11px] text-faint">快捷视图</h3>
          <div className="space-y-0.5">
            <button type="button" onClick={onAllClick} aria-pressed={allActive} className={cn("flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors", allActive ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
              <FileText className="size-4 shrink-0" /><span className="min-w-0 flex-1 truncate">全部文献</span>
              <span className={cn("text-xs tabular-nums", allActive ? "text-primary" : "text-faint")}>{counts.all?.toLocaleString() ?? "—"}</span>
            </button>
            {([
              { id: "collections", label: "已收藏", icon: Star },
              { id: "likes", label: "已点赞", icon: ThumbsUp },
            ] as const).map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" onClick={() => onInteractionsClick(id)} aria-pressed={interactionTab === id} className={cn("flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors", interactionTab === id ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
                <Icon className="size-4 shrink-0" /><span className="min-w-0 flex-1 truncate">{label}</span>
                <span className={cn("text-xs tabular-nums", interactionTab === id ? "text-primary" : "text-faint")}>{counts[id]?.toLocaleString() ?? "—"}</span>
              </button>
            ))}
            <button type="button" onClick={onHistoryClick} aria-pressed={historyActive} className={cn("flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors", historyActive ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
              <History className="size-4 shrink-0" />浏览历史
            </button>
          </div>
        </section>

        {[
          { label: "阅读状态", items: readingFolders },
          { label: "自定义文件夹", items: customFolders },
        ].map(({ label, items: groupFolders }) => (
          <section key={label} aria-label={label} className="border-t border-line pt-2.5">
            <div className="mb-1 flex items-center justify-between px-2">
              <h3 className="text-[11px] text-faint">{label}</h3>
              {label === "自定义文件夹" && <button type="button" onClick={openCreate} aria-label="新建文件夹" title="新建文件夹" className="cursor-pointer rounded-md p-1 text-muted transition-colors hover:bg-chip hover:text-primary"><Plus className="size-4" /></button>}
            </div>
            <ul className="space-y-0.5">
              {loading && <li className="flex items-center justify-center py-4 text-xs text-faint"><LoaderCircle className="size-4 animate-spin" /></li>}
              {!loading && groupFolders.length === 0 && <li className="px-2 py-3 text-xs text-faint">{label === "阅读状态" ? "暂无阅读状态文件夹" : "暂无自定义文件夹"}</li>}
              {groupFolders.map((folder) => {
                const active = !allActive && !historyActive && !interactionsActive && folder.id === selectedFolderId;
                const customAppearance = getFolderAppearance(folder.icon_key, folder.color_key);
                const Icon = folder.is_default ? READING_STATES[folder.system_key ?? "want_to_read"].icon : customAppearance.icon;
                return (
                  <li key={folder.id} className="flex items-center gap-1">
                    <button type="button" onClick={() => onFolderClick(folder.id)} aria-pressed={active} className={cn("flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-[13px] transition-colors", active ? "bg-primary-soft font-medium text-primary" : "text-ink-2 hover:bg-chip")}>
                      <Icon className="size-4 shrink-0" style={folder.is_default ? undefined : { color: customAppearance.color }} />
                      <span className="min-w-0 flex-1 truncate text-left">{folder.name}</span>
                      <span className={cn("text-xs tabular-nums", active ? "text-primary" : "text-faint")}>{folder.paper_count}</span>
                    </button>
                    {!folder.is_default && <FolderMoreButton editLabel="编辑文件夹" onRename={() => openRename(folder.id, folder.name)} onDelete={() => openDelete(folder.id)} />}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </nav>

      <div className="mt-auto shrink-0 border-t border-line pt-2.5">
        <FeatureNavigationLink href="/knowledge/graph" aria-label="关系图谱" title="关系图谱" className={cn("flex items-center gap-2 rounded-lg bg-panel p-2 text-[13px] text-ink-2 transition-colors hover:bg-primary-soft", collapsed && "lg:justify-center")}>
          <Network className="size-4 shrink-0 text-primary" />
          <span className={cn(collapsed && "lg:hidden")}>关系图谱</span>
        </FeatureNavigationLink>
      </div>
      {dialog && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/20 p-4" role="presentation">
          <form className="w-full max-w-md rounded-2xl bg-card p-5 shadow-card sm:p-6" role="dialog" aria-modal="true" aria-labelledby="folder-dialog-title"
            onSubmit={(event) => { event.preventDefault(); void submitDialog(); }} onKeyDown={(event) => { if (event.key === "Escape" && !dialogBusy) setDialog(null); }}>
            <div className="flex items-center justify-between gap-3">
              <h3 id="folder-dialog-title" className="text-lg font-semibold text-ink">{dialog === "delete" ? "删除文件夹" : dialog === "rename" ? "编辑文件夹" : "新建文件夹"}</h3>
              <button type="button" disabled={dialogBusy} onClick={() => setDialog(null)} aria-label="关闭文件夹弹窗" className="rounded-md p-1 text-muted hover:bg-chip"><X className="size-4" /></button>
            </div>
            {dialog === "delete" ? <p className="mt-3 text-sm text-muted">是否确认删除？该操作不可撤回</p> : <>
              <p className="mt-1 text-xs text-muted">按研究主题或项目整理文献</p>
              <label className="mt-5 block text-sm font-medium text-ink">文件夹名称
                <span className="relative mt-2 block">
                  <PreviewIcon aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2" style={{ color: preview.color }} />
                  <input autoFocus required maxLength={255} disabled={dialogBusy} value={name} onChange={(event) => setName(event.target.value)} className="h-10 w-full rounded-lg border border-line bg-background pl-10 pr-3 text-sm font-normal text-ink outline-none focus-visible:border-primary/50 focus-visible:ring-2 focus-visible:ring-primary/10" placeholder="输入文件夹名称" />
                </span>
              </label>
              <FolderAppearancePicker key={dialog} value={appearance} onChange={setAppearance} disabled={dialogBusy} />
            </>}
            {error && <p role="alert" className="mt-3 text-xs text-danger">{error}</p>}
            <div className="mt-6 flex justify-end gap-2"><Button type="button" variant="ghost" disabled={dialogBusy} onClick={() => setDialog(null)}>取消</Button><Button type="submit" variant={dialog === "delete" ? "danger" : "default"} disabled={dialogBusy || (dialog !== "delete" && !name.trim())}>{dialogBusy ? "保存中…" : dialog === "delete" ? "确认删除" : dialog === "create" ? "创建文件夹" : "保存修改"}</Button></div>
          </form>
        </div>
      )}
    </aside>
  );
}
