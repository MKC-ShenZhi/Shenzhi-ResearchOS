"use client";

import { Headphones } from "lucide-react";

export function PaperAudioGuidePanel() {
  return <section aria-labelledby="paper-audio-guide-title" className="space-y-3">
    <div className="flex items-center justify-between gap-3">
      <div className="flex min-w-0 items-start gap-2.5">
        <Headphones aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-ink-2" />
        <div className="min-w-0"><h4 id="paper-audio-guide-title" className="text-sm font-medium text-ink">音频导读</h4>
          <p className="mt-0.5 text-xs leading-5 text-muted">音频生成服务暂未配置。</p></div>
      </div>
      <button type="button" disabled title="音频生成服务暂未配置" className="min-h-9 shrink-0 cursor-not-allowed rounded-full border border-line bg-chip/60 px-3 text-xs font-medium text-muted">暂未开放</button>
    </div>
  </section>;
}
