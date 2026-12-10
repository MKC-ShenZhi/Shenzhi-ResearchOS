import Link from "next/link";
import { ArrowUpRight, Building2, BriefcaseBusiness } from "lucide-react";
import { scholarHref } from "@/lib/navigation/scholar";
import type { ScholarProfile } from "../types";
import { scholarName } from "../presentation";
import { ScholarAvatar, ScholarMetrics } from "./profile-parts";
import { ScholarProfileTopics } from "./scholar-profile-topics";

export function ScholarCard({
  scholar,
  returnTo,
}: {
  scholar: ScholarProfile;
  returnTo: string;
}) {
  const affiliation = scholar.affiliations?.find((item) => item.institution?.trim() || item.position?.trim());
  const employment = scholar.employment?.find((item) => item.organization?.trim() || item.role_title?.trim());
  const institution = affiliation?.institution?.trim() || employment?.organization?.trim();
  const position = affiliation?.position?.trim() || employment?.role_title?.trim();

  return (
    <Link
      href={scholarHref(scholar.scholar_id, returnTo)}
      className="@container/scholar-card group flex min-w-0 flex-col rounded-2xl border border-line bg-card p-4 shadow-[0_3px_14px_rgba(25,65,110,0.045)] transition-[border-color,box-shadow,transform] duration-200 hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-[0_10px_28px_rgba(25,65,110,0.11)] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary @min-[480px]/scholar-card:p-5 @min-[760px]/scholar-card:p-6"
    >
      <div className="flex min-w-0 items-start gap-3.5 sm:gap-4">
        <ScholarAvatar scholar={scholar} />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <h2 className="break-words text-lg font-semibold leading-6 tracking-tight text-ink transition-colors group-hover:text-primary sm:text-xl sm:leading-7">
              {scholarName(scholar)}
            </h2>
            <ArrowUpRight
              aria-hidden="true"
              className="mt-0.5 size-[18px] shrink-0 text-primary transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5"
            />
          </div>
          <div className="mt-1.5 flex min-w-0 items-center gap-x-2 overflow-hidden text-xs leading-5 text-ink-2 sm:text-sm" title={[institution, position].filter(Boolean).join(" | ")}>
            <Building2 aria-hidden="true" className="size-3.5 shrink-0 text-primary/75" />
            <span className="min-w-0 truncate">{institution || "机构信息暂无数据"}</span>
            {position ? <>
              <span aria-hidden="true" className="shrink-0 text-faint">|</span>
              <BriefcaseBusiness aria-hidden="true" className="size-3.5 shrink-0 text-muted" />
              <span className="shrink-0 truncate text-muted">{position}</span>
            </> : null}
          </div>
        </div>
      </div>
      <section className="mt-3 min-h-7 min-w-0 content-start" aria-label="研究主题">
        {scholar.topics?.length ? <ScholarProfileTopics topics={scholar.topics.slice(0, 3)} compact /> : <p className="pt-1 text-xs text-muted">研究主题暂无数据</p>}
      </section>
      <div className="pt-3">
        <div className="border-t border-line pt-3">
          <ScholarMetrics scholar={scholar} compact />
        </div>
      </div>
    </Link>
  );
}
