import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import type { ProjectSummary } from "@/clients/knowledge/nsfc-projects";

type CardProject = Pick<ProjectSummary, "name"> & Partial<Omit<ProjectSummary, "name">> & { startDate?: string };

export function ProjectCard({ project, detailQuery = "", heading: Heading = "h2", linkEnabled = true }: { project: CardProject; detailQuery?: string; heading?: "h2" | "h3"; linkEnabled?: boolean }) {
  const href = project.awardNumber
    ? '/knowledge/nsfc-projects/' + encodeURIComponent(project.awardNumber) + detailQuery
    : undefined;
  const metadata = [
    ["批准号", project.awardNumber],
    ["批准年份", project.awardYear ? project.awardYear + " 年" : ""],
    ["开始年份", project.startDate ? project.startDate.slice(0, 4) + " 年" : ""],
  ];
  const facts = [
    ["依托单位", project.institutions?.join("、")],
    ["项目负责人", project.principalInvestigators?.join("、")],
    ["项目状态", project.status],
    ["收录论文", project.paperCount == null ? "" : `${project.paperCount} 篇`],
  ];

  const content = (
    <>
      <div className="min-w-0 space-y-2.5">
        <div className="flex items-start justify-between gap-3">
          <Heading className="min-w-0 break-words text-base font-semibold leading-snug text-ink group-hover:text-primary">
            {project.name}
          </Heading>
          {href && <ArrowUpRight size={16} className="mt-0.5 shrink-0 text-faint group-hover:text-primary" aria-hidden="true" />}
        </div>
        {project.program && <span className="inline-flex rounded-md bg-primary-soft px-2 py-1 text-xs font-semibold text-primary">{project.program}</span>}
        <dl className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {metadata.map(([label, value]) => value && (
            <div key={label} className="flex min-w-0 flex-wrap gap-x-1.5">
              <dt className="text-muted">{label}</dt>
              <dd className={`break-words font-medium text-ink-2 ${label === "批准号" ? "font-mono tabular-nums" : ""}`}>{value}</dd>
            </div>
          ))}
        </dl>
        {project.summary && <p className="line-clamp-2 text-sm leading-relaxed text-muted">{project.summary}</p>}
      </div>
      {facts.some(([, value]) => value) && <dl className="grid min-w-0 grid-cols-2 content-start gap-x-4 gap-y-2 border-t border-line pt-3 text-xs @min-[38rem]:grid-cols-1 @min-[38rem]:border-l @min-[38rem]:border-t-0 @min-[38rem]:pl-5 @min-[38rem]:pt-0">
        {facts.map(([label, value]) => value && (
          <div key={label} className="grid min-w-0 gap-0.5 @min-[38rem]:grid-cols-[4rem_minmax(0,1fr)] @min-[38rem]:gap-2">
            <dt className="text-muted">{label}</dt>
            <dd className={`break-words text-ink-2 ${label === "项目负责人" ? "font-semibold" : "font-medium"}`}>{value}</dd>
          </div>
        ))}
      </dl>}
    </>
  );
  const layout = "grid h-full gap-4 rounded-xl border border-line bg-card p-4 sm:p-5 @min-[38rem]:grid-cols-[minmax(0,1fr)_minmax(13rem,0.46fr)] @min-[38rem]:gap-6";
  return href && linkEnabled ? (
    <Link href={href} className={layout + " group transition-colors hover:border-primary/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"}>{content}</Link>
  ) : (
    <div className={href ? layout : "rounded-xl border border-line bg-card p-4 sm:p-5"}>{content}</div>
  );
}
