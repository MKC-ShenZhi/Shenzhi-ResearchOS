import { Suspense } from "react";
import { notFound } from "next/navigation";
import { FundingIndexDemo } from "@/features/knowledge/funding/FundingIndexDemo";

export default async function Page({ params }: { params: Promise<{ layout: string }> }) {
  const { layout } = await params;
  if (layout !== "tree" && layout !== "steps" && layout !== "drawer") notFound();
  return <Suspense fallback={null}><FundingIndexDemo layout={layout} /></Suspense>;
}
