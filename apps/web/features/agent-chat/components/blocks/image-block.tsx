"use client";

import { useState } from "react";
import { ImageOff, Maximize2 } from "lucide-react";
import { PaperImagePreview } from "@/components/common/paper-image-preview";
import type { ImageBlock as ImageBlockData } from "../../../../clients/backend/agent-message";
import type { CitationTarget } from "../citation-markers";

export function ImageBlock({ block, citations }: {
  block: ImageBlockData; citations: readonly CitationTarget[];
}) {
  const [failed, setFailed] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const sources = [...new Set(block.reference_ids ?? [])].flatMap((id) => {
    const citation = citations.find((item) => item.id === id);
    return citation ? [citation] : [];
  });
  const caption = block.caption?.trim() ? block.caption : null;
  return (
    <figure className="min-w-0">
      {failed ? <div role="img" aria-label={block.alt || "图片加载失败"}
        className="flex min-h-32 items-center justify-center gap-2 rounded-lg border border-line bg-chip text-sm text-muted">
        <ImageOff aria-hidden className="size-5" /><span>图片加载失败</span>
      </div> : (
        <button type="button" onClick={() => setPreviewOpen(true)}
          aria-label="查看原图" aria-haspopup="dialog"
          className="group relative block max-w-full cursor-zoom-in rounded-lg focus-visible:outline-2 focus-visible:outline-primary">
          {/* Resource URLs are dynamic and include authenticated workspace assets. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={block.url} alt={block.alt ?? ""} onError={() => setFailed(true)}
            className="block h-auto max-h-[min(60vh,480px)] w-auto max-w-full rounded-lg object-contain" />
          <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-md bg-card/95 px-2 py-1 text-xs text-ink opacity-0 shadow-card transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
            <Maximize2 aria-hidden className="size-3" />查看原图
          </span>
        </button>
      )}
      {!failed && previewOpen && <PaperImagePreview src={block.url} previewSrc={block.url}
        title={caption ?? "图片"} onClose={() => setPreviewOpen(false)} />}
      {(caption || sources.length > 0) && <figcaption className="mt-2 text-sm leading-6 text-muted">
        {caption && <span>{caption}</span>}
        {sources.map((source) => <sup key={source.id} className="ml-1 inline-flex align-super text-[10px] leading-none">
          {source.pending ? <span aria-label={`参考来源 ${source.number} 正在整理`}
            className="inline-flex min-h-5 min-w-5 items-center justify-center rounded-full bg-chip px-1.5">{source.number}</span>
            : <a href={source.href} title={source.title} aria-label={`查看参考来源 ${source.number}：${source.title}`}
              className="inline-flex min-h-5 min-w-5 items-center justify-center rounded-full bg-chip px-1.5 text-ink-2 no-underline hover:text-primary focus-visible:outline-2 focus-visible:outline-primary">
              {source.number}
            </a>}
        </sup>)}
      </figcaption>}
    </figure>
  );
}
