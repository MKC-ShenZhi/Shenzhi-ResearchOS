import test from "node:test";
import assert from "node:assert/strict";
import { saveCatalogueBrowse, takeCatalogueBrowse, type CatalogueBrowseState } from "../../features/knowledge/topics/catalogue-browse-state";
const state: CatalogueBrowseState = { savedAt: 1000, limit: 24, expanded: { supervised: true }, occurrence: "leaf:42", scrollTop: 2345, rows: { other: { left: 720, count: 18 } } };
function storage() {
  const items = new Map<string, string>();
  return { getItem: (k: string) => items.get(k) ?? null, setItem: (k: string, v: string) => { items.set(k, v); }, removeItem: (k: string) => { items.delete(k); } };
}
test("browse snapshot preserves loaded groups, expansions and carousel position once per exact URL", () => {
  const store = storage();
  saveCatalogueBrowse(store, "/knowledge/topics?focus=a", state);
  assert.equal(takeCatalogueBrowse(store, "/knowledge/topics?focus=b", 1100), null);
  assert.deepEqual(takeCatalogueBrowse(store, "/knowledge/topics?focus=a", 1100), state);
  assert.equal(takeCatalogueBrowse(store, "/knowledge/topics?focus=a", 1100), null);
});
test("expired or malformed snapshots and unavailable storage do not interrupt browsing", () => {
  const store = storage();
  saveCatalogueBrowse(store, "/knowledge/topics", state);
  assert.equal(takeCatalogueBrowse(store, "/knowledge/topics", 2000000), null);
  saveCatalogueBrowse(store, "/knowledge/topics", { ...state, limit: -1 });
  assert.equal(takeCatalogueBrowse(store, "/knowledge/topics", 1100), null);
  const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, removeItem: () => { throw new Error("blocked"); } };
  assert.doesNotThrow(() => saveCatalogueBrowse(blocked, "/knowledge/topics", state));
  assert.equal(takeCatalogueBrowse(blocked, "/knowledge/topics"), null);
});
