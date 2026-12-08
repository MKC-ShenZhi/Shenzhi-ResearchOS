import { withMapText } from "./map-text";
import { useQuery } from "@tanstack/react-query";
import { curated, type Topic } from "@/clients/knowledge/curated";
import type { KnowledgeTopic } from "@/clients/knowledge";
import { topicHref } from "./topic-url-state";
import { indexTopics } from "./curated-index";

export function mapCover(topic: Pick<Topic, "imagePath" | "nameZh">, direction: string) {
  if (topic.imagePath?.startsWith("/images/topics/") && topic.imagePath !== "/images/topics/default.png") {
    return topic.imagePath;
  }
  // The catalogue currently supplies a missing default image. Reuse local artwork.
  const label = topic.nameZh || "";
  const cover = /翻译/.test(label) ? "translation"
    : /语言|文本|对话/.test(label) ? "language-models"
    : /强化学习/.test(label) ? "reinforcement-learning"
    : /表征|表示学习/.test(label) || direction === "计算机" ? "representation-learning"
    : "deep-learning";
  return "/images/topics/" + cover + "-cover.png";
}

export function mapCardTopic(raw: Topic, ancestors: string[]): KnowledgeTopic {
  const node = withMapText(raw);
  const category = ancestors.at(-1) || "研究主题";
  return {
    id: node.id, nameZh: node.nameZh || node.nameEn || node.id, nameEn: node.nameEn || "",
    descriptionZh: node.descriptionZh || "", descriptionEn: node.descriptionEn || "",
    category: node.parentId || category, categoryName: category,
    imagePath: mapCover(node, ancestors[0]), author: "ShenZhi",
    followersCount: 0, // Compatibility field only. The card reads live interaction counts.
    paperCount: node.paperCount ?? 0, enabled: true, subjectQuery: "",
  };
}

export function useTopicTree(enabled = true) {
  return useQuery({
    queryKey: ["knowledge", "curated-tree"],
    staleTime: 300000,
    queryFn: async ({signal}) => indexTopics((await curated.tree(signal)).tree),
    structuralSharing: false,
    enabled,
  });
}

export function mapDetailHref(id: string, occurrence: string, mapUrl: string) {
  const url = new URL(topicHref(id, mapUrl), "https://local.invalid");
  url.searchParams.set("occurrence", occurrence);
  return url.pathname + url.search;
}
