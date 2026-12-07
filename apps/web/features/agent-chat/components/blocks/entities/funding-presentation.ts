import type { FundingData } from "../../../../../clients/backend/agent-message";

export function fundingPresentation(data?: FundingData | null) {
  const categories = [data?.program_category, ...(data?.navigation_categories ?? [])]
    .map((category) => category?.trim() ?? "").filter(Boolean);
  return {
    fundingType: data?.funding_type?.trim() ? data.funding_type : null,
    categories: [...new Set(categories)],
    paperCount: data?.paper_count ?? null,
  };
}
