"use client";

import type { AnnotationColor } from "@/clients/backend/paper-annotations";
import { highlightColors } from "./highlight-colors";

export function HighlightColorPanel({ current, onChoose, onClear, disabled = false }: { current: AnnotationColor; onChoose: (color: AnnotationColor) => void; onClear?: () => void; disabled?: boolean }) {
  return <div role="group" aria-label="高亮颜色" className="w-48 rounded-xl border border-line bg-card p-3 text-ink shadow-lg">
    <p className="mb-2 text-xs font-medium">高亮颜色</p>
    <div className="flex gap-1.5">
      {highlightColors.map((color) => <button key={color.value} type="button" title={color.label} aria-label={`${color.label}高亮`} aria-pressed={current === color.value} disabled={disabled} onClick={() => onChoose(color.value)} className="flex size-7 items-center justify-center rounded-md border border-black/10 transition-transform hover:scale-110 focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50" style={{ backgroundColor: color.swatch, outline: current === color.value ? "2px solid var(--color-primary)" : undefined, outlineOffset: 1 }}>{current === color.value && <span aria-hidden="true" className="text-xs font-bold">✓</span>}</button>)}
    </div>
    {onClear && <button type="button" disabled={disabled} onClick={onClear} className="mt-3 w-full border-t border-line pt-2 text-left text-xs text-danger hover:underline disabled:opacity-50">清除高亮</button>}
  </div>;
}
