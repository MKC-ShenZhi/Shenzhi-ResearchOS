"use client";

import { useState } from "react";
import { Download, Quote } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { formatBibTeX, formatCitationText, generateCitationFilename } from "../paper-citation";

export function PaperCitationPanel({ paper }: { paper: KnowledgePaperDetail }) {
  const [feedback, setFeedback] = useState<{ message: string; error: boolean } | null>(null);
  const citation = formatCitationText(paper);
  const bibtex = formatBibTeX(paper);

  const copy = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback({ message: `${label}已复制`, error: false });
    } catch {
      setFeedback({ message: "复制失败，请检查浏览器权限", error: true });
    }
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([bibtex], { type: "application/x-bibtex;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${generateCitationFilename(paper.title)}.bib`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
    setFeedback({ message: "BibTeX 已下载", error: false });
  };

  return (
    <section aria-label="论文引用" className="space-y-3 rounded-lg border border-line bg-background p-3">
      <div className="flex items-center gap-2 text-sm font-medium text-ink">
        <Quote aria-hidden="true" className="size-4 text-primary" />
        引用
      </div>
      <p className="break-words text-xs leading-5 text-muted">{citation}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => void copy(citation, "引用")}
          className="min-h-9 rounded-md border border-line px-3 text-xs text-ink-2 hover:bg-chip">复制引用</button>
        <button type="button" onClick={() => void copy(bibtex, "BibTeX")}
          className="min-h-9 rounded-md border border-line px-3 text-xs text-ink-2 hover:bg-chip">复制 BibTeX</button>
        <button type="button" onClick={download}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-md bg-primary-soft px-3 text-xs text-primary hover:bg-primary/15">
          <Download aria-hidden="true" className="size-3.5" /> 导出 BibTeX
        </button>
      </div>
      {feedback && <p role={feedback.error ? "alert" : "status"} className={feedback.error ? "text-xs text-danger" : "text-xs text-muted"}>{feedback.message}</p>}
    </section>
  );
}
