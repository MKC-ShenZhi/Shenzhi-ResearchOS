"use client";

import Image from "next/image";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Award, BriefcaseBusiness, ChartNoAxesCombined, GraduationCap, UserRound } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { normalizeInternalReturnTo } from "@/lib/navigation/internal-return-to";
import { knowledgeQueryRetry } from "../retry";
import { useScholarProvider } from "./provider";
import type { ScholarProfile } from "./types";
import { scholarName } from "./presentation";
import { ScholarBiography } from "./components/scholar-biography";
import { AnnualCitations } from "./components/annual-citations";
import { ScholarEmployment } from "./components/scholar-employment";
import { ScholarActions } from "./components/scholar-actions";
import { ScholarAffiliations } from "./components/scholar-affiliations";
import { ScholarProfileTopics } from "./components/scholar-profile-topics";
import { ScholarPublications } from "./components/scholar-publications";
import {
  DemoBadge,
  ScholarAvatar,
  ScholarError,
  ScholarLoading,
  ScholarMetrics,
} from "./components/profile-parts";

export function ScholarDetailPage({
  scholarId,
  returnTo,
}: {
  scholarId: string;
  returnTo?: string | null;
}) {
  const provider = useScholarProvider();
  const safeReturnTo =
    normalizeInternalReturnTo(returnTo) ?? "/knowledge/scholars";
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["scholars-v2", provider.cacheKey, "detail", scholarId],
    retry: knowledgeQueryRetry,
    staleTime: 120_000,
    queryFn: ({ signal }) => provider.detail(scholarId, signal),
  });
  const backLink = (
    <Link
      href={safeReturnTo}
      className="inline-flex items-center gap-2 text-sm text-muted transition-colors hover:text-primary focus-visible:outline-2 focus-visible:outline-primary"
    >
      <ArrowLeft className="size-4" />
      返回学者库
    </Link>
  );

  if (!data && !isPending && !isError)
    return (
      <div className="mx-auto max-w-[1200px] px-5 py-8 sm:px-8 lg:py-10 xl:px-12">
        {backLink}
        <div
          role="status"
          className="my-10 rounded-2xl border border-line bg-card px-6 py-20 text-center"
        >
          <UserRound className="mx-auto size-9 text-faint" />
          <p className="mt-5 text-xs uppercase tracking-widest text-muted">
            Not Found
          </p>
          <h1 className="mt-2 text-xl font-semibold text-ink">未找到该学者</h1>
          <p className="mt-3 text-sm text-muted">
            未找到此学者资料，请返回学者库重新选择。
          </p>
          <Link
            href={safeReturnTo}
            className={buttonVariants({
              variant: "outline",
              className: "mt-6",
            })}
          >
            返回学者库
          </Link>
        </div>
      </div>
    );

  const scholar = data?.scholar;
  const updatedAt =
    scholar?.updated_at && Number.isFinite(Date.parse(scholar.updated_at))
      ? scholar.updated_at
      : null;
  return (
    <div className="@container mx-auto w-full max-w-[1720px] px-5 py-8 sm:px-8 lg:py-10 xl:px-10">
      <div className="flex flex-wrap items-center justify-between gap-4">
        {backLink}
        {provider.isDemo ? <DemoBadge /> : null}
      </div>
      <div className="mt-8 grid min-w-0 items-start gap-5 @min-[1040px]:grid-cols-[minmax(0,7fr)_minmax(20rem,3fr)] @min-[1040px]:gap-x-6">
        <div className="min-w-0 space-y-5" aria-label="学者基本资料">
          {isPending ? (
            <ScholarLoading />
          ) : isError ? (
            <ScholarError onRetry={() => void refetch()} />
          ) : scholar ? (
            <ScholarProfileSections scholar={scholar} />
          ) : null}
        </div>
        {scholar ? <div className="min-w-0 @min-[1040px]:col-start-2 @min-[1040px]:row-span-2 @min-[1040px]:row-start-1"><ScholarSidebar scholar={scholar} /></div> : null}
        {/* Keep publications mounted while profile loading/error state changes. */}
        <div className="min-w-0 rounded-2xl border border-line bg-card p-5 sm:p-6 @min-[1040px]:col-start-1">
          <ScholarPublications key={scholarId} scholarId={scholarId} />
        </div>
      </div>
      {scholar ? <footer className="mt-8 border-t border-line pt-5 text-xs leading-6 text-muted">
        <p>{provider.isDemo ? "人物、机构与学术统计均为虚构演示内容，未经知识底座验证。" : "学者资料来自知识底座。机构关系不代表当前任职；未提供的履历和指标不作推断。"}</p>
        {scholar.citation_meta ? <p>引用来源：{scholar.citation_meta.source || "暂无数据"}；覆盖范围：{scholar.citation_meta.coverage || "暂无数据"}；统计截至：{scholar.citation_meta.as_of || "暂无数据"}</p> : null}
        {updatedAt ? (
          <p>
            资料更新于{" "}
            <time dateTime={updatedAt}>
              {new Date(updatedAt).toLocaleDateString("zh-CN", {
                timeZone: "UTC",
              })}
            </time>
          </p>
        ) : null}
      </footer> : null}
    </div>
  );
}


function ScholarProfileSections({ scholar }: { scholar: ScholarProfile }) {
  return (
    <>
      <header className="grid min-w-0 gap-6 rounded-2xl border border-primary/10 bg-card p-5 sm:grid-cols-[10.5rem_minmax(0,1fr)] sm:gap-x-7 sm:p-7">
        <div className="flex min-w-0 flex-col items-start sm:pt-1">
          <ScholarAvatar scholar={scholar} large />
          {scholar.external_ids?.orcid ? (
            <a
              href={`https://orcid.org/${scholar.external_ids.orcid}`}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-4 inline-flex max-w-full flex-wrap items-center gap-2 text-sm text-muted hover:text-primary"
            >
              <Image src="/images/orcid-id.gif" alt="" width={16} height={16} unoptimized />
              ORCID
            </a>
          ) : (
            <p className="mt-4 inline-flex items-center gap-2 text-sm text-muted">
              <Image src="/images/orcid-id.gif" alt="" width={16} height={16} unoptimized />
              ORCID：暂无数据
            </p>
          )}
          <div className="mt-4 w-full"><ScholarActions scholarId={scholar.scholar_id} /></div>
        </div>
        <div className="min-w-0">
          <h1 className="break-words text-3xl font-semibold leading-tight tracking-tight text-ink sm:text-[40px]">
            {scholarName(scholar)}
          </h1>
          {scholar.name_zh?.trim() && scholar.name_en?.trim() ? (
            <p className="mt-2 break-words text-lg text-muted sm:text-xl">
              {scholar.name_en}
            </p>
          ) : null}
          <ScholarAffiliations affiliations={scholar.affiliations} />
          {scholar.topics?.length ? (
            <div className="mt-5 min-w-0">
              <ScholarProfileTopics topics={scholar.topics} />
            </div>
          ) : null}
        </div>
      </header>
      <div className="min-w-0 space-y-5">
        <div className="min-w-0 rounded-2xl border border-line bg-card p-5 sm:p-6">
          <ScholarBiography key={scholar.scholar_id} scholar={scholar} />
        </div>
        {scholar.employment?.length ? (
          <div className="min-w-0 rounded-2xl border border-line bg-card px-5 sm:px-6">
            <ScholarEmployment key={`employment-${scholar.scholar_id}`} entries={scholar.employment} />
          </div>
        ) : null}
      </div>
    </>
  );
}

function ScholarSidebar({ scholar }: { scholar: ScholarProfile }) {
  const pendingSections = [
    { title: "学术身份", description: "学术身份资料待补充", icon: GraduationCap },
    { title: "国家人才项目", description: "国家人才项目资料待补充", icon: BriefcaseBusiness },
    { title: "学术奖项", description: "学术奖项资料待补充", icon: Award },
  ];

  return (
    <aside className="min-w-0 space-y-4" aria-label="学者荣誉与学术统计">
      {pendingSections.map(({ title, description, icon: Icon }) => (
        <section key={title} className="rounded-2xl border border-line bg-card p-5 sm:p-6">
          <h2 className="flex items-center gap-2.5 text-lg font-semibold text-ink">
            <Icon aria-hidden="true" className="size-5 shrink-0 text-primary" />
            {title}
          </h2>
          <p className="mt-4 rounded-lg bg-surface px-3.5 py-3 text-sm text-muted">{description}</p>
        </section>
      ))}
      <section className="rounded-2xl border border-line bg-card p-5 sm:p-6" aria-labelledby="scholar-metrics-title">
        <h2 id="scholar-metrics-title" className="mb-5 flex items-center gap-2.5 text-lg font-semibold text-ink">
          <ChartNoAxesCombined aria-hidden="true" className="size-5 shrink-0 text-primary" />
          学术统计
        </h2>
        <ScholarMetrics scholar={scholar} sidebar />
      </section>
      <div className="rounded-2xl border border-line bg-card p-5 sm:p-6">
        <AnnualCitations data={scholar.annual_citations} />
      </div>
    </aside>
  );
}
