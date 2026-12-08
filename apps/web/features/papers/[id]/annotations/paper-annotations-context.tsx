"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { createPaperAnnotation, deletePaperAnnotation, updatePaperAnnotation, type AnnotationColor, type AnnotationCreate, type AnnotationItem, type AnnotationUpdate } from "@/clients/backend/paper-annotations";

type Undo = { kind: "created"; item: AnnotationItem } | { kind: "deleted"; item: AnnotationItem } | { kind: "updated"; item: AnnotationItem; oldColor: AnnotationColor; oldNote: string | null };
type Context = {
  userId: string | null; paperId: string; fingerprint: string | null; setFingerprint: (value: string | null) => void;
  recentColor: AnnotationColor; setRecentColor: (value: AnnotationColor) => void;
  create: (input: AnnotationCreate, authenticatedUserId?: string) => Promise<AnnotationItem>;
  update: (item: AnnotationItem, changes: Omit<AnnotationUpdate, "expected_version">) => Promise<AnnotationItem>;
  remove: (item: AnnotationItem) => Promise<void>;
  undo: () => Promise<void>; canUndo: boolean;
  targetItem: AnnotationItem | null; requestLocation: (item: AnnotationItem) => void; clearLocation: () => void;
  hoveredItemId: number | null; setHoveredItemId: (id: number | null) => void;
};
const AnnotationContext = createContext<Context | null>(null);

export function PaperAnnotationsProvider({ userId, paperId, children }: { userId: string | null; paperId: string; children: ReactNode }) {
  const client = useQueryClient();
  const [fingerprint, setFingerprint] = useState<string | null>(null);
  const [recentColor, setRecentColor] = useState<AnnotationColor>("yellow");
  const [undoItem, setUndoItem] = useState<Undo | null>(null);
  const [targetItem, setTargetItem] = useState<AnnotationItem | null>(null);
  const [hoveredItemId, setHoveredItemId] = useState<number | null>(null);
  const previousUser = useRef(userId);
  useEffect(() => {
    if (previousUser.current !== userId) {
      void client.removeQueries({ queryKey: ["paper-annotations", previousUser.current] });
      void client.removeQueries({ queryKey: ["paper-annotation-overlay", previousUser.current] });
      previousUser.current = userId;
    }
    const stored = userId ? localStorage.getItem(`paper-annotation-color:${userId}`) : null;
    const timer = window.setTimeout(() => {
      setUndoItem(null);
      setFingerprint(null);
      setTargetItem(null);
      setHoveredItemId(null);
      setRecentColor(["yellow", "green", "blue", "pink", "purple"].includes(stored ?? "") ? stored as AnnotationColor : "yellow");
    }, 0);
    return () => window.clearTimeout(timer);
  }, [client, userId, paperId]);
  const chooseColor = useCallback((color: AnnotationColor) => {
    setRecentColor(color);
    if (userId) localStorage.setItem(`paper-annotation-color:${userId}`, color);
  }, [userId]);
  const refresh = useCallback(async (pageNumber: number) => {
    await Promise.all([
      client.invalidateQueries({ queryKey: ["paper-annotations", userId, paperId] }),
      client.invalidateQueries({ queryKey: ["paper-annotation-overlay", userId, paperId, pageNumber] }),
    ]);
  }, [client, userId, paperId]);
  const create = useCallback(async (input: AnnotationCreate, authenticatedUserId?: string) => {
    const ownerId = authenticatedUserId ?? userId;
    if (!ownerId || (userId && authenticatedUserId && userId !== authenticatedUserId)) throw new Error("登录状态已变化，请重试");
    const item = await createPaperAnnotation(ownerId, paperId, input);
    setUndoItem({ kind: "created", item });
    await Promise.all([
      client.invalidateQueries({ queryKey: ["paper-annotations", ownerId, paperId] }),
      client.invalidateQueries({ queryKey: ["paper-annotation-overlay", ownerId, paperId, item.page_number] }),
    ]);
    return item;
  }, [client, userId, paperId]);
  const update = useCallback(async (item: AnnotationItem, changes: Omit<AnnotationUpdate, "expected_version">) => {
    if (!userId) throw new Error("请先登录");
    const next = await updatePaperAnnotation(userId, paperId, item.id, { expected_version: item.version, ...changes });
    setUndoItem({ kind: "updated", item: next, oldColor: item.color, oldNote: item.note_content });
    await refresh(item.page_number);
    return next;
  }, [userId, paperId, refresh]);
  const remove = useCallback(async (item: AnnotationItem) => {
    if (!userId) throw new Error("请先登录");
    await deletePaperAnnotation(userId, paperId, item.id, item.version);
    setUndoItem({ kind: "deleted", item });
    await refresh(item.page_number);
  }, [userId, paperId, refresh]);
  const undo = useCallback(async () => {
    if (!userId || !undoItem) return;
    if (undoItem.kind === "created") await deletePaperAnnotation(userId, paperId, undoItem.item.id, undoItem.item.version);
    if (undoItem.kind === "deleted") {
      const { page_number, kind, selected_text, note_content, color, document_fingerprint, anchor } = undoItem.item;
      await create({ page_number, kind, selected_text, note_content, color, document_fingerprint, anchor });
    }
    if (undoItem.kind === "updated") await updatePaperAnnotation(userId, paperId, undoItem.item.id, { expected_version: undoItem.item.version, color: undoItem.oldColor, note_content: undoItem.oldNote });
    await refresh(undoItem.item.page_number);
    setUndoItem(null);
  }, [userId, paperId, undoItem, refresh, create]);
  const value = useMemo(() => ({ userId, paperId, fingerprint, setFingerprint, recentColor, setRecentColor: chooseColor, create, update, remove, undo, canUndo: undoItem !== null, targetItem, requestLocation: setTargetItem, clearLocation: () => setTargetItem(null), hoveredItemId, setHoveredItemId }), [userId, paperId, fingerprint, recentColor, chooseColor, create, update, remove, undo, undoItem, targetItem, hoveredItemId]);
  return <AnnotationContext.Provider value={value}>{children}</AnnotationContext.Provider>;
}

export function usePaperAnnotations() {
  const value = useContext(AnnotationContext);
  if (!value) throw new Error("PaperAnnotationsProvider is missing");
  return value;
}
