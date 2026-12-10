"use client";

import { PaperSelect, type PaperSelectOption } from "@/features/knowledge/paper/components/paper-select";
import { cn } from "@/lib/utils";

/** 复用已有的自定义下拉交互，统一文献筛选框和选项面板。 */
export function LibrarySelect({ label, value, options, onChange, className, disabled, inlineOptions }: {
  label: string;
  value: string;
  options: readonly PaperSelectOption[];
  onChange: (value: string) => void;
  className?: string;
  disabled?: boolean;
  inlineOptions?: boolean;
}) {
  return (
    <PaperSelect label={label} value={value} options={options} onChange={onChange} disabled={disabled} inlineOptions={inlineOptions} variant="library" className={cn("w-36 min-w-0", className)} />
  );
}
