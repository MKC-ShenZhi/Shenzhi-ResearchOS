import type { Branch } from "../../../clients/knowledge/curated";

export function indexTopics(roots: Branch[]) {
  const positions = new Map<string, {
    node: Branch; parent: string | null; children: string[]; path: string[];
  }>();
  const byTopic = new Map<string, string[]>();

  function visit(node: Branch, parent: string | null, ancestors: string[]) {
    const key = node.occurrenceId;
    if (!key || !node.id || positions.has(key)) throw new Error("主题目录位置缺失或重复");
    const path = [...ancestors, key];
    const children = (node.children ?? []).filter(n => n.enabled !== false);
    positions.set(key, {node, parent, children: children.map(n => n.occurrenceId), path});
    const locations = byTopic.get(node.id) ?? [];
    locations.push(key);
    byTopic.set(node.id, locations);
    for (const child of children) visit(child, key, path);
  }
  for (const root of roots) if (root.enabled !== false) visit(root, null, []);

  function leaves(key: string) {
    const ids = new Set<string>();
    const stack = [key];
    while (stack.length) {
      const item = positions.get(stack.pop()!);
      if (!item) throw new Error("主题目录位置不存在");
      if (item.children.length) stack.push(...[...item.children].reverse());
      else ids.add(item.node.id);
    }
    return [...ids].map(id => ({id, locations: [...byTopic.get(id)!]}));
  }
  return {positions, byTopic, leaves};
}
