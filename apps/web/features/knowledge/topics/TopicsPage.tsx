"use client";

import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { CuratedCatalogue } from "./curated-catalogue-view";

const TopicMap = dynamic(() => import("./TopicMap").then(module => module.TopicMap));

export function TopicsPage() {
  const params = useSearchParams();
  return params.get("map") === "1" ? <TopicMap /> : <CuratedCatalogue />;
}
