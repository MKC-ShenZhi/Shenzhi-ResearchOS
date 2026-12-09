import test from "node:test";
import assert from "node:assert/strict";
import type { Branch } from "../../clients/knowledge/curated";
import { indexTopics } from "../../features/knowledge/topics/curated-index";
import { catalogueGroups, filterCatalogue, directorySummary } from "../../features/knowledge/topics/curated-catalogue";

const node = (id: string, occurrenceId: string, nodeKind: string, children: Branch[] = [], nameZh = id): Branch =>
  ({ id, occurrenceId, nodeKind, nameZh, enabled: true, children });

test("branch topics serve as guides and only leaf topics become cards", () => {
  const index = indexTopics([node("root", "r", "navigation", [
    node("empty", "e", "navigation"),
    node("parent", "p", "topic", [node("child", "c", "topic")]),
  ])]);
  const groups = catalogueGroups(index);
  assert.deepEqual(groups.map(g => [g.key, g.cards]), [["p", ["c"]]]);
});

test("sibling duplicate identity prefers its leaf position without losing subtree", () => {
  const index = indexTopics([node("root", "r", "navigation", [
    node("self", "branch", "topic", [node("child", "c", "topic")], "自身的子主题"),
    node("self", "leaf", "topic", [], "自身"),
    node("other", "o", "navigation", [node("self", "another", "topic")]),
  ])]);
  const groups = catalogueGroups(index);
  assert.deepEqual(groups.map(g => g.cards), [["leaf"], ["c"], ["another"]]);
  assert.deepEqual(filterCatalogue(index, groups, "branch", "").flatMap(g => g.cards), ["leaf", "c"]);
  assert.deepEqual(filterCatalogue(index, groups, "o", "").flatMap(g => g.cards), ["another"]);
  assert.deepEqual(filterCatalogue(index, groups, "", "child").flatMap(g => g.cards), ["c"]);
});

test("topic roots remain accessible and disabled branches stay excluded", () => {
  const disabled = { ...node("hidden", "h", "topic"), enabled: false };
  const index = indexTopics([node("root", "r", "topic", [disabled, node("child", "c", "topic")])]);
  assert.deepEqual(catalogueGroups(index).flatMap(g => g.cards), ["c"]);
});


test("directory summary deduplicates leaf topics and does not infer matching from paper counts", () => {
  const index = indexTopics([node("root", "r", "navigation", [
    node("guide", "g", "topic", [
      { ...node("a", "a1", "topic"), matchingEnabled: true },
      { ...node("b", "b", "topic"), matchingEnabled: false, paperCount: 10 },
    ]),
    { ...node("a", "a2", "topic"), matchingEnabled: true },
  ])]);
  assert.deepEqual(directorySummary(index, "r"), { path: ["r"], directions: ["g"], topicCount: 2, matchedCount: 1 });
  assert.deepEqual(directorySummary(index, "g")?.path, ["r", "g"]);
  assert.equal(directorySummary(index, "missing"), null);
});
