"use client";

import { useState } from "react";
import Image from "next/image";
import type { ScholarProfile } from "../types";
import { scholarAvatarSource, scholarInitials } from "../presentation";

export function ScholarAffiliations({ affiliations }: { affiliations: ScholarProfile["affiliations"] }) {
  const [failedImages, setFailedImages] = useState<Record<string, string>>({});
  const visible = (affiliations ?? []).filter((item) => item.institution?.trim() || item.position?.trim());
  if (!visible.length) return null;

  return (
    <div className="mt-5 flex min-w-0 items-center gap-4 overflow-hidden text-sm leading-6" aria-label="关联机构">
      <span className="shrink-0 text-muted">关联机构</span>
      <ul className="flex min-w-0 flex-1 items-center gap-4 overflow-hidden">
        {visible.map((item, index) => {
          const name = item.institution?.trim() || item.position?.trim() || "机构";
          const label = `${item.institution?.trim() ?? ""}${item.position?.trim() ? `${item.institution?.trim() ? " · " : ""}${item.position.trim()}` : ""}`;
          const key = `${name}-${index}`;
          const image = scholarAvatarSource(item.path, failedImages[key]);
          return (
            <li key={key} className="flex min-w-0 max-w-[17rem] flex-[0_1_auto] items-center gap-2" title={label} aria-label={label}>
              <span aria-hidden="true" className="relative inline-flex size-7 shrink-0 items-center justify-center overflow-hidden bg-primary-soft/60 text-[10px] font-semibold text-primary">
                {image ? (
                  <Image src={image} alt="" fill sizes="28px" unoptimized className="object-contain p-0.5" onError={() => setFailedImages((current) => ({ ...current, [key]: image }))} />
                ) : scholarInitials(name)}
                <svg viewBox="0 0 36 40" className="pointer-events-none absolute inset-0 size-full" fill="none">
                  <path d="M18 2.5c-4.4 3-8.8 4.5-14 4.8v12.2c0 8.5 5.2 14.2 14 18 8.8-3.8 14-9.5 14-18V7.3c-5.2-.3-9.6-1.8-14-4.8Z" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
                </svg>
              </span>
              <span className="min-w-0 truncate text-ink-2">{label}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
