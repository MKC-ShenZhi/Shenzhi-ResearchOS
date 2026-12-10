"use client";

export function PaperAudioPlayer({ currentTime, duration, playbackRate, playing, onPlay, onPause, onSeek, onRateChange }: {
  currentTime: number; duration: number; playbackRate: number; playing: boolean;
  onPlay: () => void; onPause: () => void; onSeek: (value: number) => void; onRateChange: (value: number) => void;
}) {
  const formatTime = (value: number) => {
    if (!Number.isFinite(value) || value < 0) return "0:00";
    const seconds = Math.floor(value);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  };
  return <section aria-label="音频播放器" className="space-y-3 rounded-xl border border-line bg-background p-3">
    <div className="flex items-center gap-3">
      <button type="button" onClick={playing ? onPause : onPlay} className="min-h-10 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground">{playing ? "暂停" : "播放"}</button>
      <label className="flex min-w-0 flex-1 items-center gap-2 text-xs text-muted">
        <span>{formatTime(currentTime)}</span>
        <input aria-label="音频进度" type="range" min={0} max={Math.max(duration, 0)} step={0.1} value={Math.min(currentTime, duration || 0)} onChange={(event) => onSeek(Number(event.target.value))} className="min-w-0 flex-1 accent-primary" />
        <span>{formatTime(duration)}</span>
      </label>
    </div>
    <label className="flex items-center gap-2 text-xs text-muted">播放速度
      <select aria-label="播放速度" value={playbackRate} onChange={(event) => onRateChange(Number(event.target.value))} className="min-h-8 rounded-md border border-line bg-card px-2 text-ink">
        {[0.75, 1, 1.25, 1.5, 2].map((rate) => <option key={rate} value={rate}>{rate}×</option>)}
      </select>
    </label>
  </section>;
}
