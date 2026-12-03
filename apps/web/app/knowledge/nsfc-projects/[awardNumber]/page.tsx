import { NsfcProjectDetail } from "@/features/knowledge/nsfc-projects/NsfcProjectDetail";


export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ awardNumber: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ awardNumber }, query] = await Promise.all([params, searchParams]);
  const filters = new URLSearchParams();
  for (const key of ["q", "keyword", "program", "year", "status", "institution", "order", "papers", "size", "page"]) {
    const value = query[key];
    if (typeof value === "string" && value) filters.set(key === "q" ? "projectQuery" : key, value);
  }
  const backHref = filters.size ? `/knowledge/funding?${filters}` : "/knowledge/funding";
  return <NsfcProjectDetail awardNumber={awardNumber} backHref={`${backHref}#project-${encodeURIComponent(awardNumber.toUpperCase())}`} />;
}
