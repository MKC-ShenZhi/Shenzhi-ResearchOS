import type { AuthorData } from "../../../../../clients/backend/agent-message";

const METRICS = [
  ["source_work_count", "收录作品"], ["citation_count", "总引用次数"],
  ["h_index", "H 指数"], ["i10_index", "i10 指数"],
] as const;

/** Display selection only; never fill missing source data or reorder affiliations. */
export function authorPresentation(title: string, data?: AuthorData | null) {
  const zh = data?.name_zh?.trim();
  const en = data?.name_en?.trim();
  const first = data?.affiliations?.[0];
  return {
    secondaryName: zh && en ? (title.trim() === zh ? en : zh) : null,
    avatarName: en || zh || title,
    affiliation: [first?.institution?.trim(), first?.position?.trim()].filter(Boolean).join(" · "),
    topics: (data?.topics ?? []).filter((topic) => topic.trim()).slice(0, 3),
    bio: data?.bio_zh?.trim() || data?.bio_en?.trim() || null,
    metrics: METRICS.flatMap(([key, label]) => {
      const value = data?.metrics?.[key];
      return typeof value === "number" && Number.isInteger(value) && value >= 0
        ? [{ key, label, value: value.toLocaleString("en-US") }] : [];
    }),
  };
}
