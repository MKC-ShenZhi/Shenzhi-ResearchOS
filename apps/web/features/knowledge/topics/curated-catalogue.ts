import type { Branch } from "../../../clients/knowledge/curated";
import type { indexTopics } from "./curated-index";

export type TopicIndex = ReturnType<typeof indexTopics>;
export const nodeTitle = (node: Branch) => node.nameZh || node.nameEn || node.id;
export const isTopic = (node: Branch) => node.nodeKind === "topic";
export type CatalogueGroup = { key: string; title: string; path: string[]; cards: string[] };

export function catalogueGroups(index: TopicIndex): CatalogueGroup[] {
  const groups: CatalogueGroup[] = [];
  for (const [key, entry] of index.positions) {
    if (!entry.parent && !entry.children.length && isTopic(entry.node)) groups.push({ key: key + ":self", title: "研究主题", path: [], cards: [key] });
    const cards = new Map<string, string>();
    // Only leaf positions become cards; branch positions remain directory guides.
    // Stable IDs may still occur as leaves on other paths.
    for (const childKey of entry.children) {
      const child = index.positions.get(childKey)!;
      if (!isTopic(child.node) || child.children.length) continue;
      if (!cards.has(child.node.id)) cards.set(child.node.id, childKey);
    }
    if (cards.size) groups.push({
      key, title: nodeTitle(entry.node).replace(/的子主题$/, ""),
      path: entry.path, cards: [...cards.values()],
    });
  }
  return groups;
}

export function filterCatalogue(index: TopicIndex, groups: CatalogueGroup[], focus: string, query: string) {
  const selected = index.positions.get(focus);
  const q = query.trim().toLocaleLowerCase();
  return groups.flatMap(group => {
    const cards = group.cards.filter(key => {
      const entry = index.positions.get(key)!;
      const inBranch = !selected || entry.path.includes(focus) ||
        (isTopic(selected.node) && entry.node.id === selected.node.id && entry.parent === selected.parent);
      return inBranch && (!q || [entry.node.nameZh, entry.node.nameEn, entry.node.descriptionZh,
        entry.node.descriptionEn, entry.node.id].some(value => value?.toLocaleLowerCase().includes(q)));
    });
    return cards.length ? [{ ...group, cards }] : [];
  });
}

export function directorySummary(index: TopicIndex, position: string) {
  const entry = index.positions.get(position);
  if (!entry) return null;
  const topics = new Map<string, typeof entry.node>();
  const pending = [position];
  while (pending.length) {
    const current = index.positions.get(pending.pop()!)!;
    pending.push(...current.children);
    if (!current.children.length && isTopic(current.node)) topics.set(current.node.id, current.node);
  }
  return {
    path: entry.path,
    directions: entry.children.filter(key => {
      const child = index.positions.get(key)!;
      return child.children.length || !isTopic(child.node);
    }),
    topicCount: topics.size,
    matchedCount: [...topics.values()].filter(node => node.matchingEnabled === true).length,
  };
}
