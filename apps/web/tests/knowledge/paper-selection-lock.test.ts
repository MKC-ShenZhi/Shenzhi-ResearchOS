import assert from "node:assert/strict";
import test from "node:test";
import { runSelectionSaveOnce } from "../../features/knowledge/paper/annotations/selection-save-lock";

test("同一选区保存过程中拒绝重复提交，完成后允许再次提交", async () => {
  const lock = { current: false };
  let releaseFirst: (() => void) | undefined;
  let calls = 0;
  const first = runSelectionSaveOnce(lock, async () => {
    calls += 1;
    await new Promise<void>((resolve) => { releaseFirst = resolve; });
  });
  const duplicate = await runSelectionSaveOnce(lock, async () => { calls += 1; });

  assert.equal(duplicate, false);
  assert.equal(calls, 1);
  releaseFirst?.();
  assert.equal(await first, true);
  assert.equal(await runSelectionSaveOnce(lock, async () => { calls += 1; }), true);
  assert.equal(calls, 2);
  assert.equal(lock.current, false);
});

test("保存失败时释放选区提交锁", async () => {
  const lock = { current: false };
  await assert.rejects(runSelectionSaveOnce(lock, async () => { throw new Error("save failed"); }), /save failed/);
  assert.equal(lock.current, false);
});
