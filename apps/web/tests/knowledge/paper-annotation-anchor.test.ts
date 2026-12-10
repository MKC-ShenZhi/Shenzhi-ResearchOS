import assert from "node:assert/strict";
import test from "node:test";
import { getSelectionToolbarPosition, mergeSelectionRects, normalizeSelectionRects, validateAnchor } from "../../features/knowledge/paper/annotations/anchor";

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

test("同一视觉行只合并相邻片段，不跨选区中的明显空白", () => {
  const rects = mergeSelectionRects([
    { x: .1, y: .2, width: .12, height: .02 },
    { x: .222, y: .2, width: .08, height: .02 },
    { x: .34, y: .2, width: .1, height: .02 },
  ]);
  assert.equal(rects.length, 2);
  assert.ok(Math.abs(rects[0].x - .1) < 1e-9);
  assert.ok(Math.abs(rects[0].width - .202) < 1e-9);
  assert.ok(Math.abs(rects[1].x - .34) < 1e-9);
});

test("视觉行归组容忍轻微的斜体基线偏差", () => {
  const rects = mergeSelectionRects([
    { x: .1, y: .2, width: .1, height: .02 },
    { x: .202, y: .204, width: .1, height: .02 },
  ]);
  assert.equal(rects.length, 1);
  assert.ok(Math.abs(rects[0].width - .202) < 1e-9);
});

test("选区工具条位置随页面滚动重新映射到选区锚点", () => {
  const selectionRect = { x: 0.2, y: 0.3, width: 0.4, height: 0.02 };
  const toolbarSize = { width: 300, height: 40 };
  const viewport = { width: 1000, height: 800 };
  assert.deepEqual(
    getSelectionToolbarPosition(selectionRect, { left: 100, top: 200, width: 600, height: 800 }, toolbarSize, viewport),
    { left: 220, top: 392 },
  );
  assert.deepEqual(
    getSelectionToolbarPosition(selectionRect, { left: 100, top: 100, width: 600, height: 800 }, toolbarSize, viewport),
    { left: 220, top: 292 },
  );
});

test("选区靠近视口上缘时工具条显示在下方并限制在可视区域", () => {
  assert.deepEqual(
    getSelectionToolbarPosition(
      { x: 0.9, y: 0.01, width: 0.05, height: 0.01 },
      { left: 500, top: 0, width: 600, height: 800 },
      { width: 300, height: 40 },
      { width: 1000, height: 800 },
    ),
    { left: 692, top: 24 },
  );
});
