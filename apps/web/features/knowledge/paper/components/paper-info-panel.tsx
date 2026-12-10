import { useEffect, useRef, type ReactNode } from "react";
import { BookOpen, ExternalLink, Fingerprint, Languages, Quote } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { Badge } from "@/components/ui/badge";
import { paperDoiUrl, paperExternalUrl } from "@/lib/navigation/paper";
import type { TranslationMode } from "../paper-translation";
import { PaperCitationPanel } from "./paper-citation-panel";

function InfoSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-b border-line/70 px-4 py-4 last:border-b-0">
      <h3 className="mb-3 text-xs font-semibold tracking-wide text-muted">{title}</h3>
      {children}
    </section>
  );
}

export function PaperInfoPanel({ paper, focusCitationToken = 0, focusAudioToken = 0, audioGuide, translationMode, onTranslationModeChange }: {
  paper: KnowledgePaperDetail; focusCitationToken?: number;
  focusAudioToken?: number; audioGuide?: ReactNode;
  translationMode: TranslationMode; onTranslationModeChange: (mode: TranslationMode) => void;
}) {
  const citationSectionRef = useRef<HTMLElement>(null);
  const audioGuideRef = useRef<HTMLElement>(null);
  const doiUrl = paperDoiUrl(paper.doi);
  const pdfUrl = paperExternalUrl(paper.pdfUrl);
  const stats = [
    { label: "被引用", value: paper.citationCount },
    { label: "参考文献", value: paper.referenceCount },
  ].filter((item): item is { label: string; value: number } => item.value !== null);

  useEffect(() => {
    if (focusCitationToken > 0) citationSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focusCitationToken]);

  useEffect(() => {
    if (focusAudioToken > 0) audioGuideRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focusAudioToken]);

  return (
    <div aria-label="论文信息" className="min-h-full">
      <InfoSection title="论文详情">
        <div className="overflow-hidden rounded-lg border border-line bg-background">
          <dl className="divide-y divide-line/70 px-3">
            <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-3 py-2.5 text-sm">
              <dt className="text-muted">来源</dt>
              <dd className="min-w-0 break-words text-ink-2">{paper.venue || "暂无数据"}</dd>
            </div>
            <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-3 py-2.5 text-sm">
              <dt className="text-muted">年份</dt>
              <dd className="min-w-0 text-ink-2">{paper.year ?? "暂无数据"}</dd>
            </div>
            <div className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-start gap-3 py-2.5 text-sm">
              <dt className="pt-0.5 text-muted">DOI</dt>
              <dd className="min-w-0">
                {doiUrl ? (
                  <a href={doiUrl} target="_blank" rel="noreferrer" aria-label={`打开 DOI ${paper.doi}（新标签页）`} className="inline-flex max-w-full items-start gap-1.5 break-all text-primary hover:underline">
                    <Fingerprint aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                    <span>{paper.doi}</span>
                    <ExternalLink aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
                  </a>
                ) : <span className="text-ink-2">{paper.doi || "暂无数据"}</span>}
              </dd>
            </div>
          </dl>
        </div>
      </InfoSection>

      <section ref={citationSectionRef} id="paper-citation-information" className="scroll-mt-4 border-b border-line/70 px-4 py-4 last:border-b-0">
        <h3 className="mb-3 text-xs font-semibold tracking-wide text-muted">引用信息</h3>
        <div className="space-y-3 text-sm">
          {stats.map((item) => (
            <p key={item.label} className="flex items-center justify-between gap-3 text-muted">
              <span className="inline-flex items-center gap-1.5"><Quote aria-hidden="true" className="size-3.5" />{item.label}</span>
              <span className="font-medium tabular-nums text-ink-2">{item.value.toLocaleString()}</span>
            </p>
          ))}
          <PaperCitationPanel paper={paper} />
        </div>
      </section>

      <section ref={audioGuideRef} id="paper-audio-guide" className="scroll-mt-4 border-b border-line/70 px-4 py-4 last:border-b-0">
        <div className="rounded-lg border border-line bg-background p-3">
          <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-ink">
            <BookOpen aria-hidden="true" className="size-4 text-primary" />
            阅读工具
          </h3>
          <div className="mt-3 divide-y divide-line/70">
            {audioGuide && <div className="pb-3">{audioGuide}</div>}
            <div className="flex items-center justify-between gap-3 pt-3">
              <div className="flex min-w-0 items-start gap-2.5">
                <Languages aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-ink-2" />
                <div className="min-w-0">
                  <p className="text-sm font-medium text-ink">双语阅读</p>
                  <p className="mt-0.5 text-xs leading-5 text-muted">在摘要中对照原文与译文</p>
                </div>
              </div>
              <button
                type="button"
                aria-pressed={translationMode === "bilingual"}
                disabled={!paper.abstract?.trim()}
                onClick={() => onTranslationModeChange(translationMode === "bilingual" ? "original" : "bilingual")}
                className="min-h-9 shrink-0 rounded-full border border-primary/15 bg-primary-soft px-3 text-xs font-medium text-primary hover:bg-primary/15 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-50"
              >
                {translationMode === "bilingual" ? "关闭" : "开启"}
              </button>
            </div>
          </div>
        </div>
      </section>

      {(doiUrl || pdfUrl) && (
        <InfoSection title="相关资源">
          <div className="flex flex-col items-start gap-2">
            {doiUrl && <a href={doiUrl} target="_blank" rel="noreferrer" aria-label={`打开 DOI ${paper.doi}（新标签页）`} className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline">
              <Fingerprint aria-hidden="true" className="size-4" /> DOI 原文 <ExternalLink aria-hidden="true" className="size-3.5" />
            </a>}
            {pdfUrl && <a href={pdfUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline">
              <BookOpen aria-hidden="true" className="size-4" /> PDF 原文 <ExternalLink aria-hidden="true" className="size-3.5" />
            </a>}
          </div>
        </InfoSection>
      )}

      {paper.keywords.length > 0 && (
        <InfoSection title="关键词">
          <div className="flex flex-wrap gap-1.5">
            {paper.keywords.map((keyword, index) => <Badge key={`${keyword}-${index}`} variant="violet">{keyword}</Badge>)}
          </div>
        </InfoSection>
      )}

      {paper.subjects.length > 0 && (
        <InfoSection title="学科">
          <div className="flex flex-wrap gap-1.5">
            {paper.subjects.map((subject, index) => <Badge key={`${subject}-${index}`} variant="amber">{subject}</Badge>)}
          </div>
        </InfoSection>
      )}

    </div>
  );
}
