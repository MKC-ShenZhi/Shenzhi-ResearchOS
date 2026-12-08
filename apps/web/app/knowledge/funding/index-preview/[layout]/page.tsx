import { Suspense } from "react";
import { notFound, redirect } from "next/navigation";
import { FundingIndexDemo } from "@/features/knowledge/funding/FundingIndexDemo";

export default async function Page({ params, searchParams }: {
  params: Promise<{ layout: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { layout } = await params;
  if (layout === "tree" || layout === "drawer") {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(await searchParams)) {
      for (const item of Array.isArray(value) ? value : value === undefined ? [] : [value]) {
        query.append(key, item);
      }
    }
    redirect("/knowledge/funding/index-preview/steps" + (query.size ? "?" + query : ""));
  }
  if (layout !== "steps") notFound();
  return <Suspense fallback={null}><FundingIndexDemo /></Suspense>;
}
