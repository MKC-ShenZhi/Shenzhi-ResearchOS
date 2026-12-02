import assert from "node:assert/strict";
import test from "node:test";
import { mergeSelectionRects, normalizeSelectionRects, validateAnchor } from "../../features/papers/[id]/annotations/anchor";

test("PDF 选区矩形按页面归一化并裁切越界部分", () => {
  const rects = normalizeSelectionRects([
    { left: 110, top: 220, width: 50, height: 10 },
    { left: 190, top: 290, width: 30, height: 20 },
    { left: 10, top: 10, width: 5, height: 5 },
  ], { left: 100, top: 200, width: 100, height: 100 });
  assert.equal(rects.length, 2);
  assert.deepEqual(rects[0], { x: 0.1, y: 0.2, width: 0.5, height: 0.1 });
  assert.deepEqual(rects[1], { x: 0.9, y: 0.9, width: 0.1, height: 0.1 });
});

test("跨行矩形不合并，锚点拒绝越界", () => {
  assert.equal(mergeSelectionRects([
    { x: .1, y: .2, width: .3, height: .02 },
    { x: .1, y: .3, width: .3, height: .02 },
  ]).length, 2);
  assert.equal(validateAnchor({ version: 1, prefix: "", suffix: "", pageWidth: 612, pageHeight: 792, rotation: 0, rects: [{ x: .9, y: .2, width: .2, height: .02 }] }), false);
});
