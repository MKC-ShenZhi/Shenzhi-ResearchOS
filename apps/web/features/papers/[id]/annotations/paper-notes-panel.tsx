"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/clients/backend/http";
import { fetchPaperAnnotations, fetchPaperAnnotationOverlay, paperAnnotationsQueryKey, type AnnotationColor, type AnnotationItem } from "@/clients/backend/paper-annotations";
import { useAuth } from "@/components/auth/auth-provider";
import { usePaperAnnotations } from "./paper-annotations-context";

const colors: AnnotationColor[] = ["yellow", "green", "blue", "pink", "purple"];

function PaperNoteCard({ item, onLocate }: { item: AnnotationItem; onLocate: (item: AnnotationItem) => void }) {
  const { fingerprint, update, remove, userId, paperId } = usePaperAnnotations();
  const [draft, setDraft] = useState(item.note_content ?? "");
  const [current, setCurrent] = useState(item);
  const [status, setStatus] = useState<"saved" | "dirty" | "saving" | "error" | "conflict">("saved");
  const pending = useRef<Promise<boolean> | null>(null);
  const latest = useRef(draft);
  const currentRef = useRef(current);
  useEffect(() => { currentRef.current = current; }, [current]);
  const save = async (): Promise<boolean> => {
    if (pending.current) await pending.current;
    if (latest.current === (currentRef.current.note_content ?? "")) return true;
    const operation = (async () => {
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
      } finally { /* the pending promise serializes writes */ }
    })();
    pending.current = operation;
    const result = await operation;
    if (pending.current === operation) pending.current = null;
    return result;
  };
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
    if (status !== "dirty") return;
    const timer = window.setTimeout(() => { void save(); }, 700);
    return () => window.clearTimeout(timer);
  // save reads refs and the current value at fire time.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft, status]);
  const changedPdf = !fingerprint || !item.document_fingerprint || fingerprint !== item.document_fingerprint;
  return <article className="space-y-2 rounded-lg border border-line p-3 text-sm">
    <div className="flex items-center justify-between gap-2"><button type="button" className="font-medium text-primary" onClick={() => onLocate(item)}>第 {item.page_number} 页 · 定位</button><span className="text-xs text-muted">{status === "saved" ? "已保存" : status === "dirty" ? "待保存" : status === "saving" ? "保存中" : status === "conflict" ? "版本冲突" : "保存失败"}</span></div>
    <blockquote className="line-clamp-4 border-l-2 border-primary/40 pl-2 text-muted">{item.selected_text}</blockquote>
    {changedPdf && <p className="text-xs text-muted">PDF 版本未知或已变化，标注位置待确认</p>}
    {item.kind === "note" && <textarea aria-label="批注内容" value={draft} maxLength={20000} onChange={(event) => { latest.current = event.target.value; setDraft(event.target.value); setStatus("dirty"); }} onBlur={() => void save()} className="min-h-20 w-full rounded-md border border-line bg-card p-2 text-ink" />}
    {(status === "error" || status === "conflict") && <div role="alert" className="flex gap-2 text-xs text-danger"><span>{status === "conflict" ? "其他位置已更新；本地草稿仍在此页。" : "保存失败，内容仍在此页。"}</span>{status === "error" && <button type="button" onClick={() => void save()}>重试</button>}{status === "conflict" && <button type="button" onClick={() => void reloadServer()}>载入服务端内容</button>}<button type="button" onClick={() => void navigator.clipboard.writeText(draft)}>复制内容</button></div>}
    <div className="flex items-center gap-2"><select aria-label="标注颜色" value={current.color} onChange={(event) => { void save().then((saved) => { if (!saved) return; return update(currentRef.current, { color: event.target.value as AnnotationColor }).then((next) => { currentRef.current = next; setCurrent(next); }); }).catch(() => setStatus("error")); }}>{colors.map((color) => <option key={color} value={color}>{color}</option>)}</select><button type="button" className="text-danger" onClick={() => { if (!window.confirm("删除这条标注？")) return; void save().then((saved) => { if (saved) return remove(currentRef.current); }).catch(() => setStatus("error")); }}>删除</button></div>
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
    <div className="flex items-center justify-between"><span className="text-sm font-medium">笔记与高亮 {result.data?.total ?? 0}</span>{canUndo && <button type="button" className="text-xs text-primary" onClick={() => void undo()}>撤销上一步</button>}</div>
    <input aria-label="搜索笔记" placeholder="搜索原文或批注" value={queryInput} onChange={(event) => setQueryInput(event.target.value)} className="w-full rounded-md border border-line bg-card px-3 py-2 text-sm" />
    <select aria-label="筛选标注" value={kind} onChange={(event) => { setKind(event.target.value); setPage(1); }} className="w-full rounded-md border border-line bg-card px-3 py-2 text-sm"><option value="all">全部</option><option value="note">有批注</option><option value="highlight">仅高亮</option></select>
    {result.isPending && <p role="status" className="text-sm text-muted">正在加载笔记…</p>}
    {result.isError && <p role="alert" className="text-sm text-danger">笔记加载失败。<button type="button" onClick={() => void result.refetch()}>重试</button></p>}
    {result.data?.items.length === 0 && <p className="text-sm text-muted">当前没有匹配的标注。</p>}
    {result.data?.items.map((item) => <PaperNoteCard key={item.id} item={item} onLocate={onLocate} />)}
    {result.data && result.data.total > 50 && <div className="flex justify-between text-sm"><button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>上一页</button><span>{page} / {Math.ceil(result.data.total / 50)}</span><button type="button" disabled={page * 50 >= result.data.total} onClick={() => setPage(page + 1)}>下一页</button></div>}
  </div>;
}
