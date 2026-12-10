"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, FileText, MessageSquareText, Trash2 } from "lucide-react";
import { ApiError } from "@/clients/backend/http";
import { fetchPaperAnnotations, fetchPaperAnnotationOverlay, paperAnnotationsQueryKey, type AnnotationItem } from "@/clients/backend/paper-annotations";
import { useAuth } from "@/components/auth/auth-provider";
import { usePaperAnnotations } from "./paper-annotations-context";
import { highlightColor } from "./highlight-colors";
import { PaperSelect, type PaperSelectOption } from "../components/paper-select";
import { normalizePdfSelectionText } from "../paper-translation";

const NOTE_FILTER_OPTIONS = [
  { value: "all", label: "全部" },
  { value: "note", label: "有批注" },
  { value: "highlight", label: "仅高亮" },
] as const satisfies readonly PaperSelectOption[];

function PaperNoteCard({ item, onLocate, focused = false }: { item: AnnotationItem; onLocate: (item: AnnotationItem) => void; focused?: boolean }) {
  const { fingerprint, update, remove, userId, paperId, hoveredItemId, setHoveredItemId } = usePaperAnnotations();
  const [draft, setDraft] = useState(item.note_content ?? "");
  const [current, setCurrent] = useState(item);
  const [editing, setEditing] = useState(false);
  const [originalExpanded, setOriginalExpanded] = useState(false);
  const [status, setStatus] = useState<"saved" | "dirty" | "saving" | "error" | "conflict">("saved");
  const pending = useRef<Promise<unknown> | null>(null);
  const latest = useRef(draft);
  const currentRef = useRef(current);
  const excerptText = normalizePdfSelectionText(item.selected_text);
  useEffect(() => { currentRef.current = current; }, [current]);
  const enqueue = <T,>(operation: () => Promise<T>): Promise<T> => {
    const previous = pending.current ?? Promise.resolve();
    const next = previous.catch(() => undefined).then(operation);
    pending.current = next;
    void next.finally(() => { if (pending.current === next) pending.current = null; }).catch(() => undefined);
    return next;
  };
  const persistDraft = async (): Promise<boolean> => {
    if (latest.current === (currentRef.current.note_content ?? "")) return true;
    setStatus("saving");
    try {
      const sent = latest.current;
      const next = await update(currentRef.current, { note_content: sent });
      currentRef.current = next;
      setCurrent(next);
      setStatus(latest.current === sent ? "saved" : "dirty");
      return true;
    } catch (reason) {
      setStatus(reason instanceof ApiError && reason.code === 20008 ? "conflict" : "error");
      return false;
    }
  };
  const save = () => enqueue(persistDraft);
  const saveAndClose = async () => {
    if (await save()) setEditing(false);
  };
  const cancelEdit = () => {
    if (status === "saving") return;
    latest.current = currentRef.current.note_content ?? "";
    setDraft(latest.current);
    setStatus("saved");
    setEditing(false);
  };
  const deleteItem = () => enqueue(async () => {
    if (!(await persistDraft())) return;
    try { await remove(currentRef.current); }
    catch (reason) { setStatus(reason instanceof ApiError && reason.code === 20008 ? "conflict" : "error"); }
  });
  const reloadServer = async () => {
    if (!userId) return;
    try {
      const result = await fetchPaperAnnotationOverlay(userId, paperId, item.page_number);
      const latestItem = result.items.find((candidate) => candidate.id === item.id);
      if (!latestItem) { setStatus("error"); return; }
      currentRef.current = latestItem;
      latest.current = latestItem.note_content ?? "";
      setCurrent(latestItem);
      setDraft(latest.current);
      setStatus("saved");
    } catch { setStatus("error"); }
  };
  useEffect(() => {
    if (status !== "dirty" || !editing) return;
    const timer = window.setTimeout(() => { void save(); }, 700);
    return () => window.clearTimeout(timer);
  // save reads refs and the current value at fire time.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft, status, editing]);
  const changedPdf = !fingerprint || !item.document_fingerprint || fingerprint !== item.document_fingerprint;
  const color = highlightColor(current.color);
  const statusLabel = status === "saved" ? "已保存" : status === "dirty" ? "待保存" : status === "saving" ? "保存中" : status === "conflict" ? "版本冲突" : "保存失败";
  const isHovered = hoveredItemId === item.id;

  return <article
    aria-label={`${item.kind === "note" ? "批注" : "高亮"}，第 ${item.page_number} 页`}
    onMouseEnter={() => setHoveredItemId(item.id)}
    onMouseLeave={() => setHoveredItemId(hoveredItemId === item.id ? null : hoveredItemId)}
    onFocus={() => setHoveredItemId(item.id)}
    onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setHoveredItemId(hoveredItemId === item.id ? null : hoveredItemId); }}
    data-paper-note-id={item.id}
    className={`space-y-3 rounded-xl border bg-card p-4 transition-colors ${focused ? "border-primary ring-2 ring-primary/20 ring-offset-2" : isHovered ? "border-primary/50 bg-primary-soft/10" : "border-line"}`}
  >
    <header className="flex items-center justify-between gap-3 border-b border-line/70 pb-3">
      <div className="flex min-w-0 items-center gap-2">
        <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: color.swatch }} aria-hidden="true" />
        <span className="truncate text-sm font-semibold text-ink">{item.kind === "note" ? "批注笔记" : "原文高亮"}</span>
        <span className="shrink-0 text-xs tabular-nums text-muted">第 {item.page_number} 页</span>
      </div>
      <span role="status" className={`shrink-0 text-[11px] ${status === "error" || status === "conflict" ? "text-danger" : "text-muted"}`}>{statusLabel}</span>
    </header>

    <section aria-label="论文原文" className="space-y-2.5">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink"><FileText aria-hidden="true" className="size-4 text-primary" />原文摘录</h3>
      <blockquote className={`rounded-lg border border-line/70 bg-chip/60 px-3.5 py-3 ${originalExpanded ? "" : "max-h-[7rem] overflow-clip"}`}>
        <div className={`break-words text-sm leading-6 text-ink-2 ${originalExpanded ? "whitespace-pre-wrap" : "line-clamp-4"}`}>{excerptText}</div>
      </blockquote>
      {excerptText.length > 180 && <button type="button" aria-expanded={originalExpanded} onClick={() => setOriginalExpanded((value) => !value)} className="min-h-8 rounded px-1 text-xs text-primary underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-primary">{originalExpanded ? "收起原文" : "展开原文"}</button>}
    </section>

    {item.kind === "note" && <section aria-label="我的笔记" className="space-y-2.5 rounded-lg border border-primary/20 bg-primary-soft/25 p-3">
      <div className="flex items-center justify-between gap-2"><h3 className="flex items-center gap-2 text-sm font-semibold text-ink"><MessageSquareText aria-hidden="true" className="size-4 text-primary" />我的笔记</h3>{!editing && <button type="button" onClick={() => setEditing(true)} className="min-h-8 rounded-md border border-primary/20 bg-card px-2.5 text-xs font-medium text-primary hover:bg-primary-soft focus-visible:outline-2 focus-visible:outline-primary">编辑</button>}</div>
      {editing ? <>
        <textarea autoFocus aria-label="批注内容" value={draft} maxLength={20000} onChange={(event) => { latest.current = event.target.value; setDraft(event.target.value); setStatus("dirty"); }} className="min-h-24 w-full resize-y rounded-lg border border-line bg-background p-3 text-sm leading-6 text-ink outline-none focus:border-primary focus:ring-2 focus:ring-primary/15" />
        <div className="flex flex-wrap items-center justify-end gap-2"><button type="button" disabled={status === "saving"} onClick={cancelEdit} className="min-h-9 rounded-lg px-3 text-xs text-muted hover:bg-chip disabled:opacity-50">取消</button><button type="button" disabled={status === "saving"} onClick={() => void saveAndClose()} className="min-h-9 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground disabled:opacity-50">{status === "saving" ? "正在保存…" : "保存笔记"}</button></div>
      </> : draft.trim() ? <p className="whitespace-pre-wrap break-words text-[15px] leading-7 text-ink">{draft}</p> : <p className="text-sm text-muted">还没有笔记</p>}
    </section>}

    {changedPdf && <p className="rounded-md bg-chip/70 px-2.5 py-2 text-xs text-muted">PDF 版本未知或已变化，标注位置待确认</p>}
    {(status === "error" || status === "conflict") && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-danger/5 px-3 py-2 text-xs text-danger"><span>{status === "conflict" ? "其他位置已更新；本地草稿仍在此页。" : "保存失败，内容仍在此页。"}</span>{status === "error" && <button type="button" onClick={() => void save()} className="underline underline-offset-2">重试</button>}{status === "conflict" && <button type="button" onClick={() => void reloadServer()} className="underline underline-offset-2">载入服务端内容</button>}<button type="button" onClick={() => void navigator.clipboard.writeText(draft)} className="underline underline-offset-2">复制内容</button></div>}

    <footer className="grid grid-cols-2 gap-2 border-t border-line/70 pt-3">
      <button type="button" onClick={() => onLocate(current)} className="inline-flex min-h-10 min-w-0 items-center justify-center gap-1 rounded-lg bg-primary-soft px-1.5 text-xs font-semibold text-primary hover:bg-primary-soft/70 focus-visible:outline-2 focus-visible:outline-primary">定位原文 <ArrowUpRight aria-hidden="true" className="size-3.5 shrink-0" /></button>
      <button type="button" disabled={status === "saving"} onClick={() => void deleteItem()} className="inline-flex min-h-10 min-w-0 items-center justify-center gap-1 rounded-lg px-1 text-xs font-medium text-danger hover:bg-danger/5 focus-visible:outline-2 focus-visible:outline-danger disabled:opacity-50"><Trash2 aria-hidden="true" className="size-3.5 shrink-0" />删除</button>
    </footer>
  </article>;
}

export function PaperNotesPanel({ onLocate, focusedItemId = null, focusToken = 0 }: { onLocate: (item: AnnotationItem) => void; focusedItemId?: number | null; focusToken?: number }) {
  const { userId, paperId, canUndo, undo } = usePaperAnnotations();
  const { requireAuth } = useAuth();
  const [queryInput, setQueryInput] = useState("");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [page, setPage] = useState(1);
  useEffect(() => { const timer = window.setTimeout(() => { setQuery(queryInput.trim()); setPage(1); }, 250); return () => window.clearTimeout(timer); }, [queryInput]);
  const result = useQuery({ queryKey: paperAnnotationsQueryKey(userId ?? "", paperId, page, 50, query, kind), queryFn: () => fetchPaperAnnotations(userId!, paperId, { page, pageSize: 50, query, kind }), enabled: Boolean(userId) });
  useEffect(() => {
    if (focusedItemId === null || focusToken === 0) return;
    const timer = window.setTimeout(() => {
      setQueryInput("");
      setQuery("");
      setKind("all");
      setPage(1);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [focusedItemId, focusToken]);
  useEffect(() => {
    if (focusedItemId === null || focusToken === 0 || !result.data || result.isFetching) return;
    if (result.data.items.some((item) => item.id === focusedItemId)) {
      const frame = window.requestAnimationFrame(() => {
        document.querySelector<HTMLElement>(`[data-paper-note-id="${focusedItemId}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      return () => window.cancelAnimationFrame(frame);
    }
    if (page * 50 < result.data.total) {
      const timer = window.setTimeout(() => setPage((current) => current + 1), 0);
      return () => window.clearTimeout(timer);
    }
  }, [focusedItemId, focusToken, page, result.data, result.isFetching]);
  if (!userId) return <div className="p-5 text-sm text-muted">登录后可保存高亮和批注。<button type="button" className="ml-2 text-primary" onClick={() => requireAuth()}>登录</button></div>;
  return <div className="space-y-3 p-4">
    <div className="flex items-center justify-between gap-3"><span className="text-sm font-medium text-ink">笔记与高亮 <span className="text-muted">{result.data?.total ?? 0}</span></span>{canUndo && <button type="button" className="min-h-8 rounded px-2 text-xs text-primary hover:bg-primary-soft" onClick={() => void undo()}>撤销上一步</button>}</div>
    <input aria-label="搜索笔记" placeholder="搜索原文或批注" value={queryInput} onChange={(event) => setQueryInput(event.target.value)} className="min-h-10 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm" />
    <div className="flex items-center justify-between gap-2">
      <span className="text-xs text-muted">筛选内容</span>
      <PaperSelect label="筛选标注" value={kind} options={NOTE_FILTER_OPTIONS} onChange={(value) => { setKind(value); setPage(1); }} className="w-28" />
    </div>
    {result.isPending && <p role="status" className="text-sm text-muted">正在加载笔记…</p>}
    {result.isError && <p role="alert" className="text-sm text-danger">笔记加载失败。<button type="button" onClick={() => void result.refetch()}>重试</button></p>}
    {result.data?.items.length === 0 && <p className="rounded-lg border border-dashed border-line px-3 py-6 text-center text-sm text-muted">当前没有匹配的标注。</p>}
    {result.data?.items.map((item) => <PaperNoteCard key={item.id} item={item} onLocate={onLocate} focused={focusedItemId === item.id} />)}
    {result.data && result.data.total > 50 && <div className="flex justify-between text-sm"><button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>上一页</button><span>{page} / {Math.ceil(result.data.total / 50)}</span><button type="button" disabled={page * 50 >= result.data.total} onClick={() => setPage(page + 1)}>下一页</button></div>}
  </div>;
}
