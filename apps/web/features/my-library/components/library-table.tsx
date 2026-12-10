"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, FileText, Layers, LockKeyhole, MoreHorizontal, Plus, Search, X } from "lucide-react";
import { ApiError } from "@/clients/backend/http";
import { fetchLibraryItems, updateLibraryFolders, updateLibraryReadingStatus, type LibraryItem, type LibraryQuery, type LibraryReadingStatus } from "@/clients/backend/library";
import { deletePrivatePaper, privatePaperFileHref, uploadPrivatePaper } from "@/clients/backend/private-papers";
import { useAuth } from "@/components/auth/auth-provider";
import { PaperThumbnail } from "@/components/common/paper-thumbnail";
import { Button } from "@/components/ui/button";
import { useInteractionIdentity } from "@/features/knowledge/interactions/use-interaction-identity";
import { useRefreshPaperInteraction } from "@/features/knowledge/interactions/use-refresh-paper-interaction";
import { paperHref } from "@/lib/navigation/paper";
import { cn } from "@/lib/utils";
import { useCollections } from "@/stores/collections";
import { READING_STATES } from "../constants/folders";
import { getFolderAppearance } from "../constants/folder-appearance";
import { LibrarySelect } from "./library-select";

const itemKey = (item: LibraryItem) => `${item.source_type}:${item.source_id}`;
type MenuAnchor = { x: number; y: number; align: "start" | "end"; triggerTop?: number };

export function LibraryTable({ title = "全部文献", folderId, readingStatus, platformOnly = false }: {
  title?: string;
  folderId?: number;
  readingStatus?: LibraryReadingStatus;
  platformOnly?: boolean;
}) {
  const { identityKey, isSessionPending } = useInteractionIdentity();
  const { openLogin } = useAuth();
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [source, setSource] = useState<"" | "platform" | "private_upload">("");
  const [status, setStatus] = useState<"" | LibraryReadingStatus>("");
  const [sort, setSort] = useState("added_at:desc");
  const [menu, setMenu] = useState<string | null>(null);
  const [menuAnchor, setMenuAnchor] = useState<MenuAnchor | null>(null);
  const [foldersExpanded, setFoldersExpanded] = useState(false);
  const [selectedFolderIds, setSelectedFolderIds] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFolderId, setUploadFolderId] = useState<number | null>(null);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadError, setUploadError] = useState("");
  const menuRoot = useRef<HTMLDivElement>(null);
  const menuTrigger = useRef<HTMLButtonElement | null>(null);
  const dialogRoot = useRef<HTMLDivElement>(null);
  const uploadTrigger = useRef<HTMLButtonElement>(null);
  const collectionState = useCollections();
  const folders = collectionState.identityKey === (identityKey || null)
    ? collectionState.folders.filter((folder) => folder.id > 0 && !folder.is_default) : [];
  const refreshInteractions = useRefreshPaperInteraction();

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(draft.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [draft]);

  useEffect(() => {
    if (!menu) return;
    const close = (event: PointerEvent) => {
      if (!menuRoot.current?.contains(event.target as Node) && !menuTrigger.current?.contains(event.target as Node)) setMenu(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { setMenu(null); menuTrigger.current?.focus(); }
    };
    const closeOnScroll = (event: Event) => {
      if (event.target instanceof Node && menuRoot.current?.contains(event.target)) return;
      setMenu(null);
    };
    const closeOnResize = () => setMenu(null);
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    window.addEventListener("scroll", closeOnScroll, true);
    window.addEventListener("resize", closeOnResize);
    return () => {
      document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", escape);
      window.removeEventListener("scroll", closeOnScroll, true); window.removeEventListener("resize", closeOnResize);
    };
  }, [menu]);

  useLayoutEffect(() => {
    const element = menuRoot.current;
    if (!menu || !menuAnchor || !element) return;
    const position = () => {
      const { width, height } = element.getBoundingClientRect();
      const left = menuAnchor.align === "end" ? menuAnchor.x - width : menuAnchor.x;
      let top = menuAnchor.y;
      if (top + height > window.innerHeight - 8 && menuAnchor.triggerTop !== undefined && menuAnchor.triggerTop - height - 6 >= 8) {
        top = menuAnchor.triggerTop - height - 6;
      }
      element.style.left = `${Math.max(8, Math.min(left, window.innerWidth - width - 8))}px`;
      element.style.top = `${Math.max(8, Math.min(top, window.innerHeight - height - 8))}px`;
    };
    position();
    element.querySelector<HTMLElement>("select, button, input")?.focus({ preventScroll: true });
    const observer = new ResizeObserver(position);
    observer.observe(element);
    return () => observer.disconnect();
  }, [menu, menuAnchor]);

  useEffect(() => {
    if (!uploadOpen) return;
    const trigger = uploadTrigger.current;
    dialogRoot.current?.querySelector<HTMLElement>("select, button")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) setUploadOpen(false);
      if (event.key !== "Tab") return;
      const controls = [...(dialogRoot.current?.querySelectorAll<HTMLElement>('button:not(:disabled), select:not(:disabled), input:not(:disabled)') ?? [])];
      const first = controls[0], last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => { document.removeEventListener("keydown", onKeyDown); trigger?.focus(); };
  }, [busy, uploadOpen]);

  const [sortBy, order] = sort.split(":") as [NonNullable<LibraryQuery["sort_by"]>, NonNullable<LibraryQuery["order"]>];
  const params: LibraryQuery = {
    page, page_size: pageSize, folder_id: folderId, query, sort_by: sortBy, order,
    source_type: platformOnly ? "platform" : source || undefined,
    reading_status: readingStatus ?? (status || undefined),
  };
  const documents = useQuery({
    queryKey: ["library-items", identityKey, params],
    queryFn: ({ signal }) => fetchLibraryItems(identityKey, params, signal),
    enabled: !isSessionPending && Boolean(identityKey),
    refetchOnWindowFocus: "always",
    retry: false,
  });
  const data = documents.data;
  const pageCount = Math.max(1, Math.ceil((data?.total ?? 0) / pageSize));
  const needsLogin = !isSessionPending && (!identityKey || (documents.error instanceof ApiError && documents.error.status === 401));
  const filterClass = "h-10 min-w-0 rounded-xl border border-line/70 bg-card px-3 text-[13px] text-ink outline-none transition-colors hover:border-primary/30 focus-visible:border-primary/60 focus-visible:outline-1 focus-visible:outline-offset-2 focus-visible:outline-primary/40";

  function openItemMenu(item: LibraryItem, anchor: MenuAnchor, trigger: HTMLButtonElement | null) {
    if (busy) return;
    menuTrigger.current = trigger;
    setMenu(itemKey(item));
    setMenuAnchor(anchor);
    setFoldersExpanded(false);
    setSelectedFolderIds(item.folders.filter((folder) => folder.system_key === null).map((folder) => folder.id));
  }

  async function refreshFacts() {
    if (useCollections.getState().identityKey !== identityKey) return;
    try {
      await Promise.all([collectionState.loadFolders(), refreshInteractions()]);
    } catch {
      setError("文献已更新，列表刷新失败，请刷新页面重试");
    }
  }

  async function mutate(action: () => Promise<unknown>) {
    if (busy || !identityKey) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await action();
      setMenu(null); setPage(1);
      await refreshFacts();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "操作失败，请重试");
    } finally { setBusy(false); }
  }

  function openUpload() {
    if (!identityKey) { openLogin({ notice: "登录后即可添加文献" }); return; }
    setUploadFolderId(folderId ?? folders[0]?.id ?? null);
    setUploadFile(null); setUploadError(""); setMenu(null); setUploadOpen(true);
  }

  async function upload() {
    if (!uploadFile || !uploadFolderId || busy) return;
    if (!uploadFile.name.toLowerCase().endsWith(".pdf")) { setUploadError("仅支持 PDF 文件"); return; }
    setBusy(true); setUploadError("");
    try {
      await uploadPrivatePaper(uploadFolderId, uploadFile);
      setUploadOpen(false); setPage(1);
      setNotice(`已添加到「${folders.find((folder) => folder.id === uploadFolderId)?.name ?? "自定义文件夹"}」`);
      await refreshFacts();
    } catch (reason) { setUploadError(reason instanceof ApiError ? reason.message : "上传失败，请重试"); }
    finally { setBusy(false); }
  }

  return (
    <section className="min-w-0 flex-1 overflow-y-auto overflow-x-hidden p-4 sm:p-5 lg:h-full lg:min-h-0 lg:p-8" aria-label={title}>
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-xl font-bold text-ink">{title}</h1><p className="mt-1 text-xs text-muted">{data ? `共 ${data.total} 篇文献` : "管理你的平台收藏与个人 PDF"}</p></div>
        <Button ref={uploadTrigger} type="button" className="rounded-xl" disabled={isSessionPending} onClick={openUpload}><Plus className="size-4" />添加文献</Button>
      </header>

      <div className="mt-5 flex flex-wrap items-center gap-2.5" aria-label="文献查询条件">
        <label className="group relative min-w-[200px] flex-1"><span className="sr-only">搜索文献</span><Search aria-hidden="true" className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-faint transition-colors group-focus-within:text-primary" /><input type="search" value={draft} onChange={(event) => { setDraft(event.target.value); setPage(1); }} placeholder="搜索标题、作者或会议" className={`${filterClass} w-full pl-10 pr-3 placeholder:text-faint`} /></label>
        {!platformOnly && <LibrarySelect label="文献来源" value={source} onChange={(value) => { setSource(value as typeof source); setPage(1); }} options={[{ value: "", label: "全部来源" }, { value: "platform", label: "平台收藏" }, { value: "private_upload", label: "个人上传" }]} />}
        {!readingStatus && <LibrarySelect label="阅读状态筛选" value={status} onChange={(value) => { setStatus(value as typeof status); setPage(1); }} options={[{ value: "", label: "全部阅读状态" }, ...Object.entries(READING_STATES).map(([value, state]) => ({ value, label: state.label }))]} />}
        <LibrarySelect label="文献排序" value={sort} onChange={(value) => { setSort(value); setPage(1); }} options={[{ value: "added_at:desc", label: "最近添加" }, { value: "added_at:asc", label: "最早添加" }, { value: "year:desc", label: "年份从新到旧" }, { value: "year:asc", label: "年份从旧到新" }, { value: "title:asc", label: "标题升序" }, { value: "title:desc", label: "标题降序" }]} />
      </div>
      {error && <p role="alert" className="mt-4 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger">{error}</p>}
      {notice && <p role="status" className="mt-4 text-sm text-success">{notice}</p>}
      <div className="mt-4 rounded-2xl bg-card p-3 shadow-card sm:p-5" aria-busy={documents.isFetching}>
        <div className="hidden grid-cols-[minmax(0,1fr)_100px_170px_36px] gap-4 border-b border-line px-2 pb-3 text-xs text-faint lg:grid"><span>论文</span><span>添加时间</span><span>来源</span><span>操作</span></div>
        {needsLogin ? <div className="py-12 text-center text-sm text-muted">登录后可查看自己的文献库。<button type="button" onClick={() => openLogin()} className="ml-2 text-primary underline">登录</button></div>
          : isSessionPending || documents.isPending ? <p role="status" className="py-12 text-center text-sm text-muted">正在加载文献…</p>
          : documents.isError ? <div role="alert" className="py-12 text-center text-sm text-danger">{documents.error instanceof ApiError ? documents.error.message : "文献加载失败，请稍后重试"}<button type="button" onClick={() => void documents.refetch()} className="ml-2 underline">重试</button></div>
          : !data?.items.length ? <p className="py-12 text-center text-sm text-faint">{query || source || status || readingStatus || folderId ? "没有符合条件的文献" : "暂无文献，可收藏平台论文或添加个人 PDF"}</p>
          : <div className="divide-y divide-line">{data.items.map((item) => {
            const state = READING_STATES[item.reading_status];
            const customFolders = item.folders.filter((folder) => folder.system_key === null);
            const key = itemKey(item), open = menu === key;
            const folderOptions = [
              ...customFolders.filter((folder) => !folders.some((option) => option.id === folder.id)),
              ...folders,
            ].sort((a, b) => {
              const priority = (id: number) => id === folderId ? 0 : customFolders.some((folder) => folder.id === id) ? 1 : 2;
              return priority(a.id) - priority(b.id);
            });
            const foldersChanged = selectedFolderIds.length !== customFolders.length || customFolders.some((folder) => !selectedFolderIds.includes(folder.id));
            const needsPrivateFolder = item.source_type === "private_upload" && selectedFolderIds.length === 0;
            const href = item.source_type === "platform" ? paperHref(item.source_id, { mode: "create", source: "/knowledge/papers" }) : privatePaperFileHref(Number(item.source_id));
            const titleNode = <span title={item.title} className="block min-w-0 truncate text-sm font-semibold leading-6 text-ink">{item.title}</span>;
            const sourceIdentity = { source_type: item.source_type, source_id: item.source_id };
            return <article key={key} onContextMenu={(event) => {
              if (busy) return;
              event.preventDefault();
              const rect = event.currentTarget.getBoundingClientRect();
              const keyboard = event.clientX === 0 && event.clientY === 0;
              openItemMenu(item, { x: keyboard ? rect.left + 12 : event.clientX, y: keyboard ? rect.bottom : event.clientY, align: "start" }, event.currentTarget.querySelector<HTMLButtonElement>("[data-library-menu-trigger]"));
            }} className={cn("grid grid-cols-[minmax(0,1fr)_36px] items-center gap-x-3 gap-y-1.5 rounded-lg px-2 py-2.5 transition-colors hover:bg-panel lg:grid-cols-[minmax(0,1fr)_100px_170px_36px] lg:gap-x-4", open && "bg-panel")}>
              <div className="flex min-w-0 items-center gap-2.5">
                {item.thumbnail_url ? <PaperThumbnail src={item.thumbnail_url} title={item.title} aspectRatio={3 / 4} className="w-8 shrink-0 rounded-md" /> : <span className="flex h-10 w-8 shrink-0 items-center justify-center rounded-md bg-primary-soft text-primary">{item.source_type === "private_upload" ? <LockKeyhole className="size-4" /> : <FileText className="size-4" />}</span>}
                <div className="min-w-0 flex-1">
                  <div className="flex min-w-0 items-center gap-2">
                    {!item.is_available ? titleNode : item.source_type === "platform" ? <Link href={href} className="min-w-0 hover:underline">{titleNode}</Link> : <a href={href} target="_blank" rel="noopener noreferrer" className="min-w-0 hover:underline">{titleNode}</a>}
                    <span className={cn("inline-flex shrink-0 items-center justify-center rounded-md px-2 py-1 text-xs font-semibold leading-none text-white", state.tone)}>{state.label}</span>
                  </div>
                  {(item.year || item.venue) && <p className="mt-1 truncate text-xs text-faint">{[item.venue, item.year].filter(Boolean).join(" · ")}</p>}
                  {!item.is_available && <p className="mt-1 text-xs text-faint">暂不可用</p>}
                </div>
              </div>
              <time dateTime={item.added_at} className="col-start-1 pl-[42px] text-xs text-muted lg:col-auto lg:pl-0">{new Date(item.added_at).toLocaleDateString("zh-CN")}</time>
              <div className="col-start-1 min-w-0 pl-[42px] text-xs text-muted lg:col-auto lg:pl-0"><span className="inline-flex items-center gap-1 rounded-md bg-chip px-2 py-1">{item.source_type === "private_upload" ? <LockKeyhole className="size-3" aria-label="仅自己可见" /> : <Layers className="size-3" aria-hidden="true" />}{item.source_type === "platform" ? "平台收藏" : "个人上传"}</span>{folderId === undefined && <p className="mt-1 truncate" title={customFolders.map((folder) => folder.name).join(" · ")}>{customFolders.map((folder) => folder.name).join(" · ")}</p>}</div>
              <div className="relative col-start-2 row-start-1 self-start lg:col-auto lg:row-auto lg:self-center">
                <button type="button" data-library-menu-trigger aria-label={`${item.title}的文献操作`} aria-haspopup="dialog" aria-expanded={open} disabled={busy} onClick={(event) => {
                  if (open) { setMenu(null); return; }
                  const rect = event.currentTarget.getBoundingClientRect();
                  openItemMenu(item, { x: rect.right, y: rect.bottom + 6, align: "end", triggerTop: rect.top }, event.currentTarget);
                }} className="rounded-md p-2 text-faint hover:bg-chip"><MoreHorizontal className="size-4" /></button>
                {open && createPortal(<div ref={menuRoot} role="dialog" aria-label={`${item.title}的文献操作`} onContextMenu={(event) => event.stopPropagation()} className="fixed left-0 top-0 z-50 max-h-[calc(100dvh-1rem)] w-60 max-w-[calc(100vw-1rem)] overflow-y-auto rounded-xl border border-line bg-card p-2 shadow-card">
                  <div className="px-2 py-1 text-xs text-faint">
                    <p>阅读状态</p>
                    <LibrarySelect label="修改阅读状态" value={item.reading_status} disabled={busy} inlineOptions className="mt-1 w-full"
                      onChange={(value) => void mutate(() => updateLibraryReadingStatus(identityKey, sourceIdentity, value as LibraryReadingStatus))}
                      options={Object.entries(READING_STATES).map(([value, reading]) => ({ value, label: reading.label }))} />
                  </div>
                  <div className="px-2 py-1">
                    <button type="button" aria-expanded={foldersExpanded} disabled={busy} onClick={() => setFoldersExpanded((value) => !value)} className="flex w-full items-center justify-between gap-2 rounded-lg border border-line px-2 py-2 text-left text-xs text-ink hover:bg-chip">
                      <span>所属文件夹<span className="ml-2 text-faint">已选 {selectedFolderIds.length} 个</span></span>
                      <ChevronDown className={cn("size-3.5 shrink-0 transition-transform", foldersExpanded && "rotate-180")} />
                    </button>
                    {foldersExpanded && <div className="mt-2" role="group" aria-label="所属文件夹（可多选）">
                      <div className="max-h-48 space-y-0.5 overflow-y-auto">
                        {folderOptions.map((folder) => {
                          const appearance = getFolderAppearance(folder.icon_key, folder.color_key);
                          const Icon = appearance.icon;
                          return <label key={folder.id} className="flex cursor-pointer items-center gap-2 rounded-md px-1 py-2 text-xs text-ink-2 hover:bg-chip">
                            <input type="checkbox" checked={selectedFolderIds.includes(folder.id)} disabled={busy} onChange={(event) => {
                              const checked = event.target.checked;
                              setSelectedFolderIds((current) => checked ? [...new Set([...current, folder.id])] : current.filter((id) => id !== folder.id));
                            }} className="size-3.5 shrink-0 accent-primary" />
                            <Icon className="size-3.5 shrink-0" style={{ color: appearance.color }} />
                            <span className="min-w-0 flex-1 truncate" title={folder.name}>{folder.name}</span>
                            {folder.id === folderId && <span className="shrink-0 text-[11px] text-faint">当前</span>}
                          </label>;
                        })}
                      </div>
                      {selectedFolderIds.length === 0 && <p className="mt-2 text-[11px] text-faint">{needsPrivateFolder ? "个人 PDF 至少保留一个自定义文件夹" : "取消全部勾选将取消收藏"}</p>}
                      <div className="mt-2 flex justify-end gap-2 border-t border-line pt-2">
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => { setSelectedFolderIds(customFolders.map((folder) => folder.id)); setFoldersExpanded(false); }}>取消</Button>
                        <Button type="button" size="sm" disabled={busy || !foldersChanged || needsPrivateFolder} onClick={() => void mutate(() => updateLibraryFolders(identityKey, sourceIdentity, selectedFolderIds))}>{busy ? "保存中…" : "确认"}</Button>
                      </div>
                    </div>}
                  </div>
                  {(item.source_type === "platform" || folderId !== undefined) && <button type="button" disabled={busy} onClick={() => void mutate(() => updateLibraryFolders(identityKey, sourceIdentity, folderId ? customFolders.filter((folder) => folder.id !== folderId).map((folder) => folder.id) : []))} className="mt-1 block w-full rounded-md px-2 py-2 text-left text-xs text-danger hover:bg-danger-soft">{folderId ? "移出文件夹" : "取消收藏"}</button>}
                  {item.source_type === "private_upload" && <button type="button" disabled={busy} onClick={() => { if (window.confirm("删除这篇个人 PDF 及其全部收藏关联？")) void mutate(() => deletePrivatePaper(Number(item.source_id))); }} className="mt-1 block w-full rounded-md px-2 py-2 text-left text-xs text-danger hover:bg-danger-soft">删除个人 PDF</button>}
                </div>, document.body)}
              </div>
            </article>;
          })}</div>}
      </div>
      {data && <footer className="mt-4 flex flex-wrap items-center justify-between gap-3 text-xs text-muted"><label>每页 <select aria-label="每页文献数量" value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} className="rounded-lg border border-line bg-card p-1.5">{[20, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}</select> 篇，共 {data.total} 篇</label><div className="flex items-center gap-3"><button type="button" disabled={page <= 1 || documents.isFetching} onClick={() => setPage((value) => value - 1)} className="rounded-lg px-3 py-2 hover:bg-card disabled:opacity-40">上一页</button><span>{page} / {pageCount}</span><button type="button" disabled={page >= pageCount || documents.isFetching} onClick={() => setPage((value) => value + 1)} className="rounded-lg px-3 py-2 hover:bg-card disabled:opacity-40">下一页</button></div></footer>}
      {uploadOpen && <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/20 p-4" role="presentation"><div ref={dialogRoot} role="dialog" aria-modal="true" aria-labelledby="add-library-title" className="w-full max-w-md rounded-2xl bg-card p-5 shadow-card">
        <div className="flex items-center justify-between"><h2 id="add-library-title" className="text-base font-semibold text-ink">添加文献</h2><button type="button" aria-label="关闭添加文献" disabled={busy} onClick={() => setUploadOpen(false)} className="rounded-lg p-1 text-muted hover:bg-chip"><X className="size-4" /></button></div>
        <p className="mt-2 text-xs leading-5 text-muted">上传个人 PDF，仅自己可见。文件需放入自定义文件夹，单个文件不超过 20 MB。</p>
        {folders.length ? <><label className="mt-4 block text-sm text-ink">保存到<select aria-label="上传目标文件夹" value={uploadFolderId ?? ""} onChange={(event) => setUploadFolderId(Number(event.target.value))} disabled={busy} className={`${filterClass} mt-2 w-full`}>{folders.map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select></label><input type="file" aria-label="选择个人 PDF" accept=".pdf,application/pdf" disabled={busy} onChange={(event) => setUploadFile(event.target.files?.[0] ?? null)} className="mt-4 block w-full rounded-lg border border-line p-2 text-sm text-muted file:mr-3 file:rounded-md file:border-0 file:bg-primary-soft file:px-3 file:py-1 file:text-primary" /></> : <p className="mt-4 rounded-xl bg-panel p-4 text-sm text-muted">请先在左侧新建自定义文件夹，再添加文献。</p>}
        {uploadError && <p role="alert" className="mt-3 text-sm text-danger">{uploadError}</p>}
        <div className="mt-5 flex justify-end gap-2"><Button type="button" variant="ghost" disabled={busy} onClick={() => setUploadOpen(false)}>取消</Button><Button type="button" disabled={busy || !uploadFile || !uploadFolderId} onClick={() => void upload()}>{busy ? "上传中…" : "确认添加"}</Button></div>
      </div></div>}
    </section>
  );
}
