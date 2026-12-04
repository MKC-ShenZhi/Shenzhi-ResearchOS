"use client";

import { useState } from "react";
import { ChevronDown, Copy, Download, Quote } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { formatBibTeX, formatCitationText, generateCitationFilename } from "../paper-citation";

export function PaperCitationPanel({ paper }: { paper: KnowledgePaperDetail }) {
  const [feedback, setFeedback] = useState<{ message: string; error: boolean } | null>(null);
  const [format, setFormat] = useState<"text" | "bibtex">("bibtex");
  const citationText = formatCitationText(paper);
  const bibtex = formatBibTeX(paper);
  const citation = format === "bibtex" ? bibtex : citationText;
  const author = paper.authors.find((item) => item.trim())?.trim();
  const authorSummary = author
    ? paper.authors.filter((item) => item.trim()).length > 1 ? `${author} 等` : author
    : "作者未知";
  const publication = [paper.venue, paper.year].filter((item) => item !== null && item !== undefined).join(" ");
  const citationMeta = [authorSummary, publication].filter(Boolean).join(" · ");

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
    <section aria-label="引用论文" className="space-y-3 rounded-lg border border-line bg-background p-3">
      <div className="flex items-center justify-between gap-2">
        <h4 className="inline-flex items-center gap-2 text-sm font-medium text-ink">
          <Quote aria-hidden="true" className="size-4 text-primary" />
          引用论文
        </h4>
        <label className="sr-only" htmlFor="paper-citation-format">引用格式</label>
        <div className="relative inline-flex">
          <label className="sr-only" htmlFor="paper-citation-format">引用格式</label>
          <select
            id="paper-citation-format"
            value={format}
            onChange={(event) => setFormat(event.target.value as "text" | "bibtex")}
            className="min-h-9 appearance-none rounded-full border border-primary/25 bg-primary-soft py-1.5 pl-3 pr-8 text-xs font-medium text-primary transition-colors hover:border-primary/45 hover:bg-primary/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            <option value="bibtex">BibTeX</option>
            <option value="text">文本引用</option>
          </select>
          <ChevronDown aria-hidden="true" className="pointer-events-none absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 text-primary" />
        </div>
      </div>
      <p className="text-xs leading-5 text-muted">复制时会按所选格式生成当前论文的完整引用。</p>
      <div className="space-y-1.5">
        {citationMeta && <p className="truncate text-xs leading-5 text-muted" title={citationMeta}>{citationMeta}</p>}
        <p className="line-clamp-3 break-words text-sm leading-5 text-ink" title={paper.title}>{paper.title}</p>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <button type="button" onClick={() => void copy(citation, format === "bibtex" ? "BibTeX" : "引用")}
          className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-md border border-line px-2 text-xs text-ink-2 hover:bg-chip focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          <Copy aria-hidden="true" className="size-3.5" />{format === "bibtex" ? "复制 BibTeX" : "复制引用"}
        </button>
        <button type="button" onClick={download}
          className="inline-flex min-h-9 items-center justify-center gap-1.5 rounded-md bg-primary-soft px-2 text-xs text-primary hover:bg-primary/15 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          <Download aria-hidden="true" className="size-3.5" /> 导出 BibTeX
        </button>
      </div>
      {feedback && <p role={feedback.error ? "alert" : "status"} className={feedback.error ? "text-xs text-danger" : "text-xs text-muted"}>{feedback.message}</p>}
    </section>
  );
}
