"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/clients/backend/http";
import { fetchPaperAnnotations, fetchPaperAnnotationOverlay, paperAnnotationsQueryKey, type AnnotationColor, type AnnotationItem } from "@/clients/backend/paper-annotations";
import { useAuth } from "@/components/auth/auth-provider";
import { usePaperAnnotations } from "./paper-annotations-context";

const colors: { value: AnnotationColor; label: string; swatch: string }[] = [
  { value: "yellow", label: "黄色", swatch: "bg-amber-300" },
  { value: "green", label: "绿色", swatch: "bg-emerald-300" },
  { value: "blue", label: "蓝色", swatch: "bg-sky-300" },
  { value: "pink", label: "粉色", swatch: "bg-pink-300" },
  { value: "purple", label: "紫色", swatch: "bg-violet-300" },
];

function PaperNoteCard({ item, onLocate }: { item: AnnotationItem; onLocate: (item: AnnotationItem) => void }) {
  const { fingerprint, update, remove, userId, paperId, hoveredItemId, setHoveredItemId } = usePaperAnnotations();
  const [draft, setDraft] = useState(item.note_content ?? "");
  const [current, setCurrent] = useState(item);
  const [editing, setEditing] = useState(false);
  const [originalExpanded, setOriginalExpanded] = useState(false);
  const [status, setStatus] = useState<"saved" | "dirty" | "saving" | "error" | "conflict">("saved");
  const pending = useRef<Promise<unknown> | null>(null);
  const latest = useRef(draft);
  const currentRef = useRef(current);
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
  const changeColor = (color: AnnotationColor) => enqueue(async () => {
    if (!(await persistDraft())) return;
    try {
      const next = await update(currentRef.current, { color });
      currentRef.current = next;
      setCurrent(next);
      setStatus("saved");
    } catch (reason) { setStatus(reason instanceof ApiError && reason.code === 20008 ? "conflict" : "error"); }
  });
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
  const color = colors.find((entry) => entry.value === current.color) ?? colors[0];
  const statusLabel = status === "saved" ? "已保存" : status === "dirty" ? "待保存" : status === "saving" ? "保存中" : status === "conflict" ? "版本冲突" : "保存失败";
  const isHovered = hoveredItemId === item.id;

  return <article
    aria-label={`${item.kind === "note" ? "批注" : "高亮"}，第 ${item.page_number} 页`}
    onMouseEnter={() => setHoveredItemId(item.id)}
    onMouseLeave={() => setHoveredItemId(hoveredItemId === item.id ? null : hoveredItemId)}
    onFocus={() => setHoveredItemId(item.id)}
    onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setHoveredItemId(hoveredItemId === item.id ? null : hoveredItemId); }}
    className={`space-y-3 rounded-xl border bg-card p-4 transition-colors ${isHovered ? "border-primary/40" : "border-line"}`}
  >
    <header className="flex items-center justify-between gap-3">
      <div className="flex min-w-0 items-center gap-2">
        <span className={`size-2.5 shrink-0 rounded-full ${color.swatch}`} aria-hidden="true" />
        <span className="truncate text-xs font-medium text-ink-2">{item.kind === "note" ? "批注笔记" : "原文高亮"}</span>
        <span className="shrink-0 rounded-full bg-chip px-2 py-0.5 text-[11px] text-muted">第 {item.page_number} 页</span>
      </div>
      <span role="status" className={`shrink-0 text-[11px] ${status === "error" || status === "conflict" ? "text-danger" : "text-muted"}`}>{statusLabel}</span>
    </header>

    <section aria-label="论文原文" className="space-y-1.5">
      <h3 className="text-[11px] font-medium text-muted">原文摘录</h3>
      <blockquote className={`break-words border-l-2 border-line pl-3 text-sm leading-6 text-ink-2 ${originalExpanded ? "whitespace-pre-wrap" : "line-clamp-3"}`}>{item.selected_text}</blockquote>
      {item.selected_text.length > 180 && <button type="button" aria-expanded={originalExpanded} onClick={() => setOriginalExpanded((value) => !value)} className="min-h-8 rounded px-1 text-xs text-primary underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-primary">{originalExpanded ? "收起原文" : "展开原文"}</button>}
    </section>

    {item.kind === "note" && <section aria-label="我的笔记" className="space-y-1.5 border-t border-line/70 pt-3">
      <div className="flex items-center justify-between gap-2"><h3 className="text-[11px] font-medium text-muted">我的笔记</h3>{!editing && <button type="button" onClick={() => setEditing(true)} className="min-h-8 rounded px-2 text-xs font-medium text-primary hover:bg-primary-soft focus-visible:outline-2 focus-visible:outline-primary">编辑笔记</button>}</div>
      {editing ? <>
        <textarea autoFocus aria-label="批注内容" value={draft} maxLength={20000} onChange={(event) => { latest.current = event.target.value; setDraft(event.target.value); setStatus("dirty"); }} className="min-h-24 w-full resize-y rounded-lg border border-line bg-background p-3 text-sm leading-6 text-ink outline-none focus:border-primary focus:ring-2 focus:ring-primary/15" />
        <div className="flex flex-wrap items-center justify-end gap-2"><button type="button" disabled={status === "saving"} onClick={cancelEdit} className="min-h-9 rounded-lg px-3 text-xs text-muted hover:bg-chip disabled:opacity-50">取消</button><button type="button" disabled={status === "saving"} onClick={() => void saveAndClose()} className="min-h-9 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground disabled:opacity-50">{status === "saving" ? "正在保存…" : "保存笔记"}</button></div>
      </> : draft.trim() ? <p className="line-clamp-3 whitespace-pre-wrap break-words text-sm leading-6 text-ink">{draft}</p> : <p className="text-sm text-muted">还没有笔记</p>}
    </section>}

    {changedPdf && <p className="rounded-md bg-chip/70 px-2.5 py-2 text-xs text-muted">PDF 版本未知或已变化，标注位置待确认</p>}
    {(status === "error" || status === "conflict") && <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-danger/5 px-3 py-2 text-xs text-danger"><span>{status === "conflict" ? "其他位置已更新；本地草稿仍在此页。" : "保存失败，内容仍在此页。"}</span>{status === "error" && <button type="button" onClick={() => void save()} className="underline underline-offset-2">重试</button>}{status === "conflict" && <button type="button" onClick={() => void reloadServer()} className="underline underline-offset-2">载入服务端内容</button>}<button type="button" onClick={() => void navigator.clipboard.writeText(draft)} className="underline underline-offset-2">复制内容</button></div>}

    <footer className="flex items-center justify-between border-t border-line/70 pt-2">
      <button type="button" onClick={() => onLocate(item)} className="min-h-9 rounded-lg px-2 text-xs font-medium text-primary hover:bg-primary-soft focus-visible:outline-2 focus-visible:outline-primary">定位到原文</button>
      <details className="group relative">
        <summary className="flex min-h-9 cursor-pointer list-none items-center rounded-lg px-3 text-xs text-muted hover:bg-chip focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">更多操作<span aria-hidden="true" className="ml-1 transition-transform group-open:rotate-180">⌄</span></summary>
        <div className="absolute bottom-full right-0 z-20 mb-1 w-44 space-y-3 rounded-xl border border-line bg-card p-3 shadow-card">
          <label className="block space-y-1.5 text-xs text-muted"><span>标注颜色</span><select aria-label="标注颜色" value={current.color} onChange={(event) => { void changeColor(event.target.value as AnnotationColor); }} className="min-h-9 w-full rounded-md border border-line bg-background px-2 text-ink">{colors.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}</select></label>
          <button type="button" className="min-h-9 w-full rounded-md px-2 text-left text-xs text-danger hover:bg-danger/5 focus-visible:outline-2 focus-visible:outline-danger" onClick={() => { if (window.confirm("删除这条标注？")) void deleteItem(); }}>删除标注</button>
        </div>
      </details>
    </footer>
  </article>;
}

export function PaperNotesPanel({ onLocate }: { onLocate: (item: AnnotationItem) => void }) {
  const { userId, paperId, canUndo, undo } = usePaperAnnotations();
  const { requireAuth } = useAuth();
  const [queryInput, setQueryInput] = useState("");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("all");
  const [page, setPage] = useState(1);
  useEffect(() => { const timer = window.setTimeout(() => { setQuery(queryInput.trim()); setPage(1); }, 250); return () => window.clearTimeout(timer); }, [queryInput]);
  const result = useQuery({ queryKey: paperAnnotationsQueryKey(userId ?? "", paperId, page, 50, query, kind), queryFn: () => fetchPaperAnnotations(userId!, paperId, { page, pageSize: 50, query, kind }), enabled: Boolean(userId) });
  if (!userId) return <div className="p-5 text-sm text-muted">登录后可保存高亮和批注。<button type="button" className="ml-2 text-primary" onClick={() => requireAuth()}>登录</button></div>;
  return <div className="space-y-3 p-4">
    <div className="flex items-center justify-between gap-3"><span className="text-sm font-medium text-ink">笔记与高亮 <span className="text-muted">{result.data?.total ?? 0}</span></span>{canUndo && <button type="button" className="min-h-8 rounded px-2 text-xs text-primary hover:bg-primary-soft" onClick={() => void undo()}>撤销上一步</button>}</div>
    <input aria-label="搜索笔记" placeholder="搜索原文或批注" value={queryInput} onChange={(event) => setQueryInput(event.target.value)} className="min-h-10 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm" />
    <div className="flex items-center justify-between gap-2"><span className="text-xs text-muted">筛选内容</span><select aria-label="筛选标注" value={kind} onChange={(event) => { setKind(event.target.value); setPage(1); }} className="min-h-9 rounded-lg border border-line bg-card px-2 text-xs"><option value="all">全部</option><option value="note">有批注</option><option value="highlight">仅高亮</option></select></div>
    {result.isPending && <p role="status" className="text-sm text-muted">正在加载笔记…</p>}
    {result.isError && <p role="alert" className="text-sm text-danger">笔记加载失败。<button type="button" onClick={() => void result.refetch()}>重试</button></p>}
    {result.data?.items.length === 0 && <p className="rounded-lg border border-dashed border-line px-3 py-6 text-center text-sm text-muted">当前没有匹配的标注。</p>}
    {result.data?.items.map((item) => <PaperNoteCard key={item.id} item={item} onLocate={onLocate} />)}
    {result.data && result.data.total > 50 && <div className="flex justify-between text-sm"><button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>上一页</button><span>{page} / {Math.ceil(result.data.total / 50)}</span><button type="button" disabled={page * 50 >= result.data.total} onClick={() => setPage(page + 1)}>下一页</button></div>}
  </div>;
}
