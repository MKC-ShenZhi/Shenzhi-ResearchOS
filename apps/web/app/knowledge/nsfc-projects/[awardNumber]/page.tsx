import { NsfcProjectDetail } from "@/features/knowledge/nsfc-projects/NsfcProjectDetail";


export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ awardNumber: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ awardNumber }, query] = await Promise.all([params, searchParams]);
  const layout = query.indexLayout;
  if (query.from === "funding-preview" && (layout === "tree" || layout === "steps" || layout === "drawer")) {
    const preview = new URLSearchParams();
    for (const key of ["source", "category", "keyword", "startYear", "status", "sidebar"]) {
      const values = query[key];
      for (const value of Array.isArray(values) ? values : values ? [values] : []) {
        preview.append(key, value);
      }
    }
    const backHref = `/knowledge/funding/index-preview/${layout}?${preview}#project-${encodeURIComponent(awardNumber.toUpperCase())}`;
    return <NsfcProjectDetail awardNumber={awardNumber} backHref={backHref} />;
  }
  const filters = new URLSearchParams();
  for (const key of ["q", "keyword", "program", "year", "status", "institution", "order", "papers", "size", "page"]) {
    const value = query[key];
    if (typeof value === "string" && value) filters.set(key === "q" ? "projectQuery" : key, value);
  }
  const backHref = filters.size ? `/knowledge/funding?${filters}` : "/knowledge/funding";
  return <NsfcProjectDetail awardNumber={awardNumber} backHref={`${backHref}#project-${encodeURIComponent(awardNumber.toUpperCase())}`} />;
}
