"use client";

import { Check, ChevronDown, Palette } from "lucide-react";
import type { CollectionFolderAppearance } from "@/stores/collections";
import { cn } from "@/lib/utils";
import { FOLDER_COLORS, FOLDER_ICONS, getFolderAppearance } from "../constants/folder-appearance";

export function FolderAppearancePicker({ value, onChange, disabled = false }: {
  value: CollectionFolderAppearance;
  onChange: (value: CollectionFolderAppearance) => void;
  disabled?: boolean;
}) {
  const selected = getFolderAppearance(value.icon_key, value.color_key);
  return (
    <details className="group/appearance mt-4 rounded-xl bg-panel">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-xl px-3 py-2.5 text-xs text-ink-2 focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
        <Palette className="size-4 shrink-0" />
        <span className="font-medium">外观设置<span className="ml-1 font-normal text-muted">（可选）</span></span>
        <ChevronDown className="size-3.5 shrink-0 transition-transform group-open/appearance:rotate-180" />
        <span className="ml-auto truncate text-[11px] text-faint">{selected.iconLabel} · {selected.colorLabel}</span>
      </summary>
      <div className="space-y-4 px-3 pb-3 pt-1">
        <fieldset disabled={disabled}>
          <legend className="mb-2 text-xs text-muted">图标</legend>
          <div className="grid grid-cols-5 gap-1.5">
            {FOLDER_ICONS.map(({ key, label, icon: Icon }) => (
              <button key={key} type="button" title={label} aria-label={`图标：${label}`} aria-pressed={selected.iconKey === key}
                onClick={() => onChange({ ...value, icon_key: key })}
                className={cn("flex h-9 items-center justify-center rounded-lg border transition-colors focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50", selected.iconKey === key ? "border-primary/50 bg-primary-soft" : "border-transparent hover:bg-chip")}>
                <Icon className="size-[18px]" style={{ color: selected.color }} strokeWidth={1.8} />
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset disabled={disabled}>
          <legend className="mb-2 text-xs text-muted">颜色</legend>
          <div className="grid grid-cols-8 gap-1">
            {FOLDER_COLORS.map(({ key, label, color }) => (
              <button key={key} type="button" title={label} aria-label={`颜色：${label}`} aria-pressed={selected.colorKey === key}
                onClick={() => onChange({ ...value, color_key: key })}
                className={cn("flex size-7 items-center justify-center rounded-full border-2 transition-colors focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50", selected.colorKey === key ? "border-primary" : "border-transparent")}>
                <span className="flex size-5 items-center justify-center rounded-full" style={{ backgroundColor: color }}>{selected.colorKey === key && <Check className="size-3 text-white" strokeWidth={2.5} />}</span>
              </button>
            ))}
          </div>
        </fieldset>
      </div>
    </details>
  );
}
