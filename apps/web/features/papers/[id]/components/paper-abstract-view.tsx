"use client";

import { BookOpen, ExternalLink, Quote } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import { Badge } from "@/components/ui/badge";
import { paperDoiUrl } from "@/lib/navigation/paper";
import { PaperAuthors } from "./paper-authors";
import type { PaperTranslationResult, TranslationMode, TranslationStatus } from "../paper-translation";

export function PaperAbstractView({
  paper,
  onOpenPaper,
  translationMode = "original",
  onTranslationModeChange,
  translation,
  translationStatus = "idle",
  translationError,
  onRequestTranslation,
}: {
  paper: KnowledgePaperDetail;
  onOpenPaper?: () => void;
  translationMode?: TranslationMode;
  onTranslationModeChange?: (mode: TranslationMode) => void;
  translation?: PaperTranslationResult | null;
  translationStatus?: TranslationStatus;
  translationError?: string | null;
  onRequestTranslation?: () => void;
}) {
  const doiUrl = paperDoiUrl(paper.doi);
  const abstract = paper.abstract ?? "";
  const hasAbstract = abstract.trim().length > 0;
  // null 表示上游未提供，不显示为 0，也不占位展示“暂无数据”。
  const stats = [
    { label: "被引用", value: paper.citationCount },
    { label: "参考文献", value: paper.referenceCount },
  ].filter((item): item is { label: string; value: number } => item.value !== null && item.value !== undefined);

  return (
    <section
      aria-label={`${paper.title} 摘要`}
      className="mx-auto min-h-full w-full max-w-3xl px-6 py-10 lg:px-10 lg:py-12"
    >
      <header>
        {(paper.venue || paper.year) && (
          <div className="mb-4 flex flex-wrap items-center gap-1.5">
            {paper.venue && <Badge className="px-2.5 py-1">{paper.venue}</Badge>}
            {paper.year && <Badge variant="gray" className="px-2.5 py-1">{paper.year}</Badge>}
          </div>
        )}
        <h1 className="text-2xl font-semibold leading-snug tracking-tight text-ink text-balance lg:text-[1.875rem] lg:leading-[1.3]">
          <LatexRenderer content={paper.title} inline />
        </h1>
        <PaperAuthors authors={paper.authors} />
        {(stats.length > 0 || doiUrl || (onOpenPaper && paper.pdfUrl)) && (
          <div className="mt-6 flex flex-wrap items-center gap-2">
            {onOpenPaper && paper.pdfUrl && (
              <button
                type="button"
                onClick={onOpenPaper}
                className="inline-flex h-9 items-center gap-1.5 rounded-full bg-primary px-4 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary-deep"
              >
                <BookOpen className="size-4" />
                阅读全文
              </button>
            )}
            {doiUrl && (
              <a
                href={doiUrl}
                target="_blank"
                rel="noreferrer"
                title={`DOI：${paper.doi}`}
                className="inline-flex h-9 max-w-full items-center gap-1.5 rounded-full border border-line px-3.5 text-sm text-ink-2 transition-colors hover:border-primary/40 hover:bg-primary-soft hover:text-primary"
              >
                <span className="font-medium">DOI</span>
                <span className="truncate text-muted">{paper.doi}</span>
                <ExternalLink className="size-3.5 shrink-0" />
              </a>
            )}
            {stats.map((item) => (
              <span
                key={item.label}
                className="inline-flex h-9 items-center gap-1.5 rounded-full bg-chip px-3.5 text-sm text-muted"
              >
                <Quote className="size-3.5" />
                {item.label}
                <span className="font-semibold tabular-nums text-ink-2">{item.value.toLocaleString()}</span>
              </span>
            ))}
          </div>
        )}
      </header>

      <div className="mt-10 border-t border-line pt-8">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-ink">
          <span aria-hidden="true" className="h-4 w-1 rounded-full bg-primary" />
          摘要
        </h2>{onTranslationModeChange && <div role="group" aria-label="摘要阅读模式" className="flex gap-1 rounded-lg bg-chip p-1">{([ ["original", "原文"], ["translated", "中文"], ["bilingual", "双语"] ] as const).map(([mode, label]) => <button key={mode} type="button" aria-pressed={translationMode === mode} onClick={() => onTranslationModeChange(mode)} className="min-h-9 rounded-md px-2.5 text-xs text-muted aria-pressed:bg-card aria-pressed:text-primary aria-pressed:shadow-sm">{label}</button>)}</div>}</div>
        {hasAbstract && translationMode !== "original" && translation && (
          <div className="mt-4 rounded-lg border border-primary/15 bg-primary-soft/30 p-4">
            <p className="mb-2 text-xs font-medium text-primary">AI 生成 · {translation.targetLanguage}</p>
            <LatexRenderer content={translation.translatedText} aria-label="论文摘要 AI 译文" className="text-[15px] leading-[1.85] text-ink-2" />
          </div>
        )}
        {hasAbstract && translationMode === "bilingual" && <p className="mb-2 mt-5 text-xs font-medium text-muted">原文</p>}
        {hasAbstract && (translationMode === "original" || translationMode === "bilingual" || (translationMode === "translated" && !translation)) ? (
          <LatexRenderer
            key={abstract}
            content={abstract}
            aria-label="论文摘要内容"
            className="mt-4 text-[15px] leading-[1.85] text-ink-2"
          />
        ) : !hasAbstract ? (
          <p className="mt-4 whitespace-pre-wrap text-[15px] leading-[1.85] text-muted">
            当前论文暂无摘要
          </p>
        ) : null}
        {hasAbstract && translationMode !== "original" && !translation && translationStatus !== "error" && <p role="status" className="mt-3 text-xs text-muted">{translationStatus === "loading" || translationStatus === "streaming" ? "正在翻译摘要…" : "切换到中文或双语后生成译文"}</p>}
        {hasAbstract && translationMode !== "original" && translationError && <p role="alert" className="mt-3 text-xs text-danger">摘要翻译失败，仍可阅读原文。{translationError} <button type="button" onClick={onRequestTranslation} className="ml-1 text-primary underline">重试</button></p>}
      </div>
      {(paper.keywords.length > 0 || paper.subjects.length > 0) && (
        <section className="mt-10 border-t border-line pt-6">
          <h3 className="mb-3 text-sm font-semibold text-ink">关键词与学科</h3>
          <div className="flex flex-wrap gap-2">
            {paper.keywords.map((word) => <Badge key={word} variant="violet">{word}</Badge>)}
            {paper.subjects.map((word) => <Badge key={word} variant="amber">{word}</Badge>)}
          </div>
        </section>
      )}
    </section>
  );
}
