"use client";

import type { usePaperAudioGuide } from "../use-paper-audio-guide";
import { PaperAudioPlayer } from "./paper-audio-player";

type AudioGuide = ReturnType<typeof usePaperAudioGuide>;

export function PaperAudioGuidePanel({ guide, authenticated }: { guide: AudioGuide; authenticated: boolean }) {
  const busy = guide.status === "generating_script" || guide.status === "synthesizing";
  return <section aria-labelledby="paper-audio-guide-title" className="space-y-3">
    <div><h3 id="paper-audio-guide-title" className="text-sm font-semibold text-ink">AI 音频导读</h3>
      <p className="mt-1 text-xs leading-5 text-muted">先根据论文可读取的正文生成中文导读稿，再合成临时音频。图表内容以实际可读取文本为准。</p></div>
    {!guide.script && <button type="button" onClick={() => void guide.generateScript()} disabled={busy} className="min-h-10 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground disabled:opacity-50">{guide.status === "generating_script" ? "正在生成导读稿…" : "生成 AI 音频导读"}</button>}
    {guide.status === "generating_script" && <button type="button" onClick={guide.cancel} className="ml-2 min-h-10 rounded-lg border border-line px-3 text-sm">取消</button>}
    {guide.script && <div className="space-y-3">
      <label className="block text-xs font-medium text-muted" htmlFor="paper-audio-guide-script">导读稿</label>
      <textarea id="paper-audio-guide-script" value={guide.script} readOnly rows={8} className="w-full resize-y rounded-lg border border-line bg-background p-3 text-sm leading-6 text-ink" />
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => void guide.synthesize()} disabled={busy || !authenticated} className="min-h-9 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground disabled:opacity-50">{guide.status === "synthesizing" ? "正在合成音频…" : guide.audioUrl ? "重新合成音频" : "合成音频"}</button>
        <button type="button" onClick={() => void guide.generateScript()} disabled={busy} className="min-h-9 rounded-lg border border-line px-3 text-xs disabled:opacity-50">重新生成导读稿</button>
        {guide.status === "synthesizing" && <button type="button" onClick={guide.cancel} className="min-h-9 rounded-lg border border-line px-3 text-xs">取消</button>}
      </div>
      {!authenticated && <p className="text-xs text-muted">登录后可合成音频。</p>}
      {guide.audioUrl && <PaperAudioPlayer currentTime={guide.currentTime} duration={guide.duration} playbackRate={guide.playbackRate} playing={guide.status === "playing"} onPlay={() => void guide.play()} onPause={guide.pause} onSeek={guide.seek} onRateChange={guide.setRate} />}
      <p className="text-[11px] leading-5 text-muted">音频只在当前页面临时保留，切换论文或离开页面后释放；首期需下载完成后播放。</p>
    </div>}
    {guide.error && <p role="alert" className="text-xs leading-5 text-danger">{guide.error}</p>}
  </section>;
}
