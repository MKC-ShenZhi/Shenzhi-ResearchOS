"use client";

import type { AnnotationColor } from "@/clients/backend/paper-annotations";
import { highlightColors } from "./highlight-colors";

export function HighlightColorPanel({ current, onChoose, onClear, disabled = false }: { current: AnnotationColor; onChoose: (color: AnnotationColor) => void; onClear?: () => void; disabled?: boolean }) {
  return <div role="group" aria-label="高亮颜色" className="w-48 rounded-xl border border-line bg-card p-2.5 text-ink shadow-lg">
    <div className="flex items-center justify-between gap-1">
      {highlightColors.map((color) => <button key={color.value} type="button" title={color.label} aria-label={`${color.label}高亮`} aria-pressed={current === color.value} disabled={disabled} onClick={() => onChoose(color.value)} className="flex size-7 shrink-0 items-center justify-center rounded-full border border-black/5 transition-transform hover:scale-110 focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50" style={{ backgroundColor: color.swatch, boxShadow: current === color.value ? "0 0 0 2px var(--color-primary)" : undefined }}>{current === color.value && <span aria-hidden="true" className="text-sm font-bold text-ink">✓</span>}</button>)}
    </div>
    {onClear && <button type="button" disabled={disabled} onClick={onClear} className="mt-2 w-full border-t border-line pt-2 text-center text-xs text-ink-2 hover:text-danger disabled:opacity-50">清除高亮</button>}
  </div>;
}
