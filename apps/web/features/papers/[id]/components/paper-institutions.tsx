"use client";

import { useState } from "react";
import Image from "next/image";
import type { KnowledgePaperInstitution } from "@/clients/knowledge";
import { scholarAvatarSource, scholarInitials } from "@/features/knowledge/scholars/presentation";

export function PaperInstitutions({ institutions }: { institutions?: KnowledgePaperInstitution[] | null }) {
  const [failedImages, setFailedImages] = useState<Record<string, string>>({});
  if (!institutions?.length) return null;

  return (
    <ul aria-label="论文署名机构" className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5">
      {institutions.map((institution, index) => {
        const key = `${institution.id ?? institution.name}:${index}`;
        const image = scholarAvatarSource(institution.path, failedImages[key] ?? null);
        const tone = index % 2 === 0 ? "text-violet-600" : "text-blue-700";
        return (
          <li key={key} aria-label={institution.name} className="inline-flex min-w-0 max-w-full items-center gap-1.5 text-xs text-ink-2">
            <span aria-hidden="true" className={`relative inline-flex size-7 shrink-0 items-center justify-center overflow-hidden bg-primary-soft/60 text-[10px] font-semibold tracking-wide ${tone}`}>
              {image ? (
                <Image
                  src={image}
                  alt=""
                  fill
                  sizes="28px"
                  unoptimized
                  className="object-contain p-1 [clip-path:polygon(50%_2%,94%_14%,92%_52%,80%_76%,50%_98%,20%_76%,8%_52%,6%_14%)]"
                  onError={() => setFailedImages((current) => ({ ...current, [key]: image }))}
                />
              ) : (
                <span className="pb-0.5">{scholarInitials(institution.name)}</span>
              )}
              <svg viewBox="0 0 36 40" className="pointer-events-none absolute inset-0 size-full" fill="none">
                <path d="M18 2.5c-4.4 3-8.8 4.5-14 4.8v12.2c0 8.5 5.2 14.2 14 18 8.8-3.8 14-9.5 14-18V7.3c-5.2-.3-9.6-1.8-14-4.8Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
                <path d="M18 6.5c-3.5 2.1-7.2 3.3-10.3 3.7v9.1c0 6.3 3.7 10.8 10.3 13.9 6.6-3.1 10.3-7.6 10.3-13.9v-9.1C25.2 9.8 21.5 8.6 18 6.5Z" stroke="currentColor" strokeOpacity=".32" strokeWidth=".8" strokeLinejoin="round" />
              </svg>
            </span>
            <span title={institution.name} className="max-w-[7.5rem] truncate">{institution.name}</span>
          </li>
        );
      })}
    </ul>
  );
}
