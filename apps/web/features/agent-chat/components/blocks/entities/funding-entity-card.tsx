import Link from "next/link";
import { ArrowUpRight, FileText, HandCoins } from "lucide-react";
import { buildFundingUrl } from "@/features/knowledge/funding/funding-url-state";
import type { FundingData } from "../../../../../clients/backend/agent-message";
import { fundingPresentation } from "./funding-presentation";

export function FundingEntityCard({ title, entityId, data }: {
  title: string; entityId: string; data?: FundingData | null;
}) {
  const href = buildFundingUrl(new URLSearchParams(), "", entityId);
  const view = fundingPresentation(data);
  return (
    <section aria-label="科研资助卡片" className="w-full min-w-0 max-w-xl rounded-lg border border-line bg-card p-3">
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
          <HandCoins aria-hidden className="size-5" />
        </span>
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex items-start justify-between gap-3">
            <h3 className="min-w-0 text-sm leading-6 font-semibold break-words text-ink">
              <Link href={href} prefetch={false} className="hover:text-primary focus-visible:outline-2 focus-visible:outline-primary">{title}</Link>
            </h3>
            <span className="inline-flex shrink-0 rounded-full bg-primary-soft px-2.5 py-0.5 text-xs font-semibold text-primary">科研资助</span>
          </div>
          {view.fundingType && <p className="text-xs leading-5 break-words text-muted">资助类型：{view.fundingType}</p>}
          {view.categories.length > 0 && <ul aria-label="项目分类" className="flex flex-wrap gap-1.5">
            {view.categories.map((category) => <li key={category} className="max-w-full rounded-md border border-primary/20 bg-primary-soft/40 px-2 py-0.5 text-xs leading-5 break-words text-ink-2">{category}</li>)}
          </ul>}
        </div>
      </div>
      <div className="mt-2 flex items-center justify-end gap-3 border-t border-line/70 pt-2">
        {view.paperCount !== null && <p className="mr-auto flex min-w-0 items-center gap-1.5 text-xs leading-5 text-muted">
          <FileText aria-hidden className="size-3.5 shrink-0" />
          <span className="shrink-0">关联论文</span>
          <span className="font-semibold break-all text-ink tabular-nums">{view.paperCount.toLocaleString("en-US")}</span>
        </p>}
        <Link href={href} prefetch={false} className="inline-flex shrink-0 items-center gap-1 text-xs leading-5 text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary">
          查看基金详情<ArrowUpRight aria-hidden className="size-3.5" />
        </Link>
      </div>
    </section>
  );
}
