import { useEffect, useRef, type ReactNode } from "react";
import { ExternalLink, Quote } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { Badge } from "@/components/ui/badge";
import { paperDoiUrl } from "@/lib/navigation/paper";
import { PaperAuthors } from "./paper-authors";
import { PaperCitationPanel } from "./paper-citation-panel";
import type { TranslationMode } from "../paper-translation";

function InfoSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-b border-line/70 px-4 py-4 last:border-b-0">
      <h3 className="mb-3 text-xs font-semibold tracking-wide text-muted">{title}</h3>
      {children}
    </section>
  );
}

export function PaperInfoPanel({ paper, focusCitationToken = 0, focusAudioToken = 0, audioGuide, translationMode = "original", onTranslationModeChange }: {
  paper: KnowledgePaperDetail; focusCitationToken?: number; translationMode?: TranslationMode;
  focusAudioToken?: number; audioGuide?: ReactNode;
  onTranslationModeChange?: (mode: TranslationMode) => void;
}) {
  const citationSectionRef = useRef<HTMLElement>(null);
  const audioGuideRef = useRef<HTMLElement>(null);
  const doiUrl = paperDoiUrl(paper.doi);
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
        <h2 className="break-words text-sm font-semibold leading-5 text-ink">{paper.title}</h2>
        {(paper.venue || paper.year) && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {paper.venue && <Badge className="px-2 py-0.5">{paper.venue}</Badge>}
            {paper.year !== null && <Badge variant="gray" className="px-2 py-0.5">{paper.year}</Badge>}
          </div>
        )}
      </InfoSection>

      <InfoSection title="作者">
        <PaperAuthors authors={paper.authors} />
      </InfoSection>

      <section ref={citationSectionRef} id="paper-citation-information" className="scroll-mt-4 border-b border-line/70 px-4 py-4 last:border-b-0">
        <h3 className="mb-3 text-xs font-semibold tracking-wide text-muted">标识与引用</h3>
        <div className="space-y-3 text-sm">
          {doiUrl && (
            <a
              href={doiUrl}
              target="_blank"
              rel="noreferrer"
              className="flex min-w-0 items-start justify-between gap-2 text-primary hover:underline"
            >
              <span className="min-w-0 break-all">DOI：{paper.doi}</span>
              <ExternalLink aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
            </a>
          )}
          {stats.map((item) => (
            <p key={item.label} className="flex items-center justify-between gap-3 text-muted">
              <span className="inline-flex items-center gap-1.5"><Quote aria-hidden="true" className="size-3.5" />{item.label}</span>
              <span className="font-medium tabular-nums text-ink-2">{item.value.toLocaleString()}</span>
            </p>
          ))}
          {!doiUrl && stats.length === 0 && <p className="text-sm text-muted">引用信息暂不可用</p>}
          <PaperCitationPanel paper={paper} />
        </div>
      </section>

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

      {onTranslationModeChange && <InfoSection title="摘要双语阅读">
        <div role="group" aria-label="摘要阅读模式" className="flex gap-1 rounded-lg bg-chip p-1">
          {([ ["original", "原文"], ["translated", "中文"], ["bilingual", "双语"] ] as const).map(([mode, label]) => <button key={mode} type="button" aria-pressed={translationMode === mode} onClick={() => onTranslationModeChange(mode)} className="min-h-9 flex-1 rounded-md px-2 text-xs text-muted aria-pressed:bg-card aria-pressed:text-primary aria-pressed:shadow-sm">{label}</button>)}
        </div>
      </InfoSection>}

      {audioGuide && <section ref={audioGuideRef} id="paper-audio-guide" className="scroll-mt-4 border-b border-line/70 px-4 py-4 last:border-b-0">{audioGuide}</section>}
    </div>
  );
}
