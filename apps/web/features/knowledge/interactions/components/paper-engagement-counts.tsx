"use client";

import { Bookmark, ThumbsUp } from "lucide-react";
import { usePaperInteraction } from "../use-paper-interaction";

export function PaperEngagementCounts({ paperId }: { paperId: string }) {
  const { interaction, isError } = usePaperInteraction(paperId);
  const count = (value: number | undefined) => isError ? "—" : value?.toLocaleString() ?? "…";

  return (
    <div role="group" aria-label={`论文热度：收藏 ${count(interaction?.collectorCount)}，点赞 ${count(interaction?.likeCount)}`} className="flex items-center gap-2.5 text-xs text-muted sm:gap-3">
      <span className="font-medium text-ink-2">热度</span>
      <span title="全平台收藏人数" className="inline-flex items-center gap-1"><Bookmark aria-hidden="true" className="size-3.5" /><span>收藏</span><span className="font-semibold tabular-nums text-ink-2">{count(interaction?.collectorCount)}</span></span>
      <span title="全平台点赞人数" className="inline-flex items-center gap-1"><ThumbsUp aria-hidden="true" className="size-3.5" /><span>点赞</span><span className="font-semibold tabular-nums text-ink-2">{count(interaction?.likeCount)}</span></span>
    </div>
  );
}
