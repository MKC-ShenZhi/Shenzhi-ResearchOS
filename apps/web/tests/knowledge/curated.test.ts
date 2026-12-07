import { test } from "node:test";
import assert from "node:assert/strict";
import { withMapText } from "../../features/knowledge/topics/map-text";
import { indexTopics } from "../../features/knowledge/topics/curated-index";

const a = {id:"same", occurrenceId:"a"};
const b = {id:"same", occurrenceId:"b"};
const root = {id:"root", occurrenceId:"r", children:[
  a, {id:"group", occurrenceId:"g", children:[b]}, {...a, occurrenceId:"hidden", enabled:false},
]};
test("one card retains both locations", () => {
  const index = indexTopics([root]);
  assert.deepEqual(index.leaves("r"), [{id:"same", locations:["a","b"]}]);
  assert.deepEqual(index.positions.get("b")?.path, ["r","g","b"]);
  assert.equal(index.positions.get("b")?.parent, "g");
  assert.equal(index.positions.has("hidden"), false);
});
test("duplicate locations fail", () => assert.throws(() => indexTopics([a,a])));
test("same names with distinct IDs remain distinct", () => {
  const children = [{...a,nameZh:"光"}, {...b,id:"other",nameZh:"光"}];
  assert.equal(indexTopics([{...root,children}]).leaves("r").length,2);
});

test("map copy fills missing text and recognizes repeated detail titles", () => {
  const topic = {id:"sz:topic:bb6228bbef15", nameZh:"多分类学习", nameEn:"多分类学习", descriptionZh:"", paperCount:166};
  const result = withMapText(topic);
  assert.equal(result.nameEn, "Multiclass Classification");
  assert.ok(result.descriptionZh);
  assert.equal(result.paperCount, 166);
  assert.equal(topic.descriptionZh, "");
});

test("reviewed catalog copy respects identity and upstream text", () => {
  const topic = {id:"sz:topic:73f3fdf4a385", nameZh:"半监督学习", nameEn:"", descriptionZh:""};
  assert.equal(withMapText(topic).nameEn, "Semi-Supervised Learning");
  assert.ok(withMapText(topic).descriptionZh);
  for (const other of [{...topic,id:"other"}, {...topic,nameZh:"renamed"}]) {
    assert.deepEqual(withMapText(other), other);
  }
  const live = {...topic, nameEn:"Live title", descriptionEn:"Live description"};
  assert.deepEqual(withMapText(live), live);
});
