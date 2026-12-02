"use client";

import { useState } from "react";
import { ArrowLeft, Copy } from "lucide-react";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import type { PaperTranslationResult } from "../paper-translation";

export function PaperTranslationView({ translation, onClose }: { translation: PaperTranslationResult; onClose: () => void }) {
  const [comparison, setComparison] = useState(true);
  const [copyFeedback, setCopyFeedback] = useState<{ message: string; error: boolean } | null>(null);
  const copy = async () => {
    try { await navigator.clipboard.writeText(translation.translatedText); setCopyFeedback({ message: "译文已复制", error: false }); }
    catch { setCopyFeedback({ message: "复制失败，请检查浏览器权限", error: true }); }
  };
  return <section aria-label="译文展开阅读" className="flex min-h-0 flex-1 flex-col">
    <header className="flex shrink-0 items-center justify-between gap-2 border-b border-line px-4 py-3">
      <button type="button" onClick={onClose} className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-2 text-sm text-muted hover:bg-chip"><ArrowLeft aria-hidden="true" className="size-4" />返回</button>
      <span className="text-xs text-muted">AI 生成 · {translation.targetLanguage}</span>
      <div className="flex items-center gap-1"><button type="button" aria-pressed={comparison} onClick={() => setComparison(true)} className="min-h-9 rounded-md px-2 text-xs aria-pressed:bg-primary-soft aria-pressed:text-primary">原文对照</button><button type="button" aria-pressed={!comparison} onClick={() => setComparison(false)} className="min-h-9 rounded-md px-2 text-xs aria-pressed:bg-primary-soft aria-pressed:text-primary">仅译文</button><button type="button" aria-label="复制译文" onClick={() => void copy()} className="inline-flex size-9 items-center justify-center rounded-md text-muted hover:bg-chip"><Copy aria-hidden="true" className="size-4" /></button></div>
    </header>
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      {comparison && <section><h3 className="mb-2 text-xs font-semibold text-muted">原文{translation.selection ? ` · 第 ${translation.selection.pageNumber} 页` : ""}</h3><LatexRenderer content={translation.sourceText} aria-label="论文原文" className="text-sm leading-6 text-ink-2" /></section>}
      <section><h3 className="mb-2 text-xs font-semibold text-primary">译文 · AI 生成</h3><LatexRenderer content={translation.translatedText} aria-label="展开阅读的译文" className="text-sm leading-7 text-ink-2" /></section>
      {copyFeedback && <p role={copyFeedback.error ? "alert" : "status"} className={copyFeedback.error ? "text-xs text-danger" : "text-xs text-muted"}>{copyFeedback.message}</p>}
    </div>
  </section>;
}
