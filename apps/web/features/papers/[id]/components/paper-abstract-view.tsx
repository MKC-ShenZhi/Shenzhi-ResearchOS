"use client";

import { BookOpen, ExternalLink, Fingerprint, Quote } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import { splitLatexLinks } from "@/components/renderers/latex-links";
import { ExpandableAbstract } from "@/components/common/expandable-abstract";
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
  const projectPage = extractProjectPage(abstract);
  const abstractTooLong = projectPage.body.length > 30_000;
  // null 表示上游未提供，不显示为 0，也不占位展示“暂无数据”。
  const stats = [
    { label: "被引用", value: paper.citationCount },
    { label: "参考文献", value: paper.referenceCount },
  ].filter((item): item is { label: string; value: number } => item.value !== null && item.value !== undefined);

  return (
    <section
      aria-label={`${paper.title} 摘要`}
      className="mx-auto min-h-full w-full max-w-4xl px-5 py-7 sm:px-7 lg:px-10 lg:py-9"
    >
      <header>
        {(paper.venue || paper.year) && (
          <div className="mb-3 flex flex-wrap items-center gap-1.5">
            {paper.venue && <Badge className="px-2.5 py-1">{paper.venue}</Badge>}
            {paper.year && <Badge variant="gray" className="px-2.5 py-1">{paper.year}</Badge>}
          </div>
        )}
        <h1 className="text-[1.65rem] font-semibold leading-[1.2] tracking-[-0.025em] text-ink text-balance sm:text-3xl lg:text-[2.125rem] lg:leading-[1.22]">
          <LatexRenderer content={paper.title} inline />
        </h1>
        <div className="mt-3"><PaperAuthors authors={paper.authors} /></div>
        {(stats.length > 0 || doiUrl || (onOpenPaper && paper.pdfUrl)) && (
          <div className="mt-5 flex flex-wrap items-center gap-2">
            {onOpenPaper && paper.pdfUrl && (
              <button
                type="button"
                onClick={onOpenPaper}
                className="inline-flex h-10 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground shadow-sm shadow-primary/10 transition-colors hover:bg-primary-deep active:translate-y-px"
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
                aria-label={`打开 DOI ${paper.doi}（新标签页）`}
                title={`DOI：${paper.doi}`}
                className="inline-flex h-9 max-w-full items-center gap-1.5 rounded-lg px-2.5 text-sm text-muted transition-colors hover:bg-chip hover:text-primary"
              >
                <Fingerprint aria-hidden="true" className="size-4 shrink-0 text-primary" />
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

      <div className="mt-8 border-t border-line pt-6 sm:mt-9 sm:pt-7">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="flex items-center gap-2 text-base font-semibold tracking-tight text-ink">
          <span aria-hidden="true" className="h-4 w-1 rounded-full bg-primary" />
          摘要
        </h2>{onTranslationModeChange && <div role="group" aria-label="摘要阅读模式" className="flex gap-1 rounded-lg bg-chip p-1">{([ ["original", "原文"], ["translated", "中文"], ["bilingual", "双语"] ] as const).map(([mode, label]) => <button key={mode} type="button" disabled={abstractTooLong && mode !== "original"} aria-pressed={translationMode === mode} onClick={() => onTranslationModeChange(mode)} className="min-h-9 rounded-md px-2.5 text-xs text-muted aria-pressed:bg-card aria-pressed:text-primary aria-pressed:shadow-sm disabled:opacity-50">{label}</button>)}</div>}</div>
        {abstractTooLong && <p role="alert" className="mt-2 text-xs text-danger">摘要超过 30,000 字符，暂不支持翻译。</p>}
        {hasAbstract && projectPage.body.length > 6000 && <p className="mt-2 text-xs leading-5 text-muted">长摘要会拆成多次请求翻译（最多 30,000 字符），按翻译实际接收字符数计费；若中途失败，已完成部分仍可能计费。</p>}
        {hasAbstract && translationMode !== "original" && translation && (
          <div className="mt-4 max-w-[78ch] rounded-lg border border-primary/15 bg-primary-soft/30 p-4">
            <p className="mb-2 text-xs font-medium text-primary">译文</p>
            <ExpandableAbstract
              abstract={translation.translatedText}
              paperId={paper.id}
              userId=""
              className="text-[15px] leading-[1.85] text-ink-2"
              collapsedClassName="line-clamp-10"
              renderLatex
              expandLabel="展开译文"
              collapseLabel="收起译文"
            />
          </div>
        )}
        {hasAbstract && translationMode === "bilingual" && <p className="mb-2 mt-5 text-xs font-medium text-muted">原文</p>}
        {hasAbstract && (translationMode === "original" || translationMode === "bilingual" || (translationMode === "translated" && !translation)) ? (
          <ExpandableAbstract
            abstract={projectPage.body}
            paperId={paper.id}
            userId=""
            className="mt-4 max-w-[78ch] text-[15px] leading-[1.85] text-ink-2"
            collapsedClassName="line-clamp-10"
            renderLatex
            expandLabel="展开摘要"
            collapseLabel="收起摘要"
          />
        ) : !hasAbstract ? (
          <p className="mt-4 max-w-[78ch] whitespace-pre-wrap text-[15px] leading-[1.85] text-muted">
            当前论文暂无摘要
          </p>
        ) : null}
        {projectPage.href && (
          <a
            href={projectPage.href}
            target="_blank"
            rel="noreferrer"
            className="mt-3 inline-flex max-w-full items-center gap-1.5 rounded-md bg-chip/70 px-2.5 py-1.5 text-xs font-medium text-primary transition-colors hover:bg-primary-soft"
          >
            项目主页
            <span className="min-w-0 truncate font-normal text-muted">{new URL(projectPage.href).hostname}</span>
            <ExternalLink aria-hidden="true" className="size-3.5 shrink-0" />
          </a>
        )}
        {hasAbstract && translationMode !== "original" && !translation && translationStatus !== "error" && <p role="status" className="mt-3 text-xs text-muted">{translationStatus === "loading" || translationStatus === "streaming" ? "正在翻译摘要…" : "切换到中文或双语后生成译文"}</p>}
        {hasAbstract && translationMode !== "original" && translationError && <p role="alert" className="mt-3 text-xs text-danger">摘要翻译失败，仍可阅读原文。{translationError} <button type="button" onClick={onRequestTranslation} className="ml-1 text-primary underline">重试</button></p>}
      </div>
      {(paper.keywords.length > 0 || paper.subjects.length > 0) && (
        <section className="mt-8 border-t border-line pt-6">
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

function extractProjectPage(value: string) {
  const match = /(?:\s+)(Project page|Project website|Project homepage|项目主页|项目页面)\s*:\s*(https?:\/\/[^\s]+)\s*$/i.exec(value);
  if (!match) return { body: value, href: null as string | null };
  const url = splitLatexLinks(match[2]).find((part) => part.type === "link");
  if (!url || url.type !== "link") return { body: value, href: null as string | null };
  return { body: value.slice(0, match.index).trimEnd(), href: url.href };
}
