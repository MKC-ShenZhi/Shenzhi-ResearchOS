import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const detailPage = readFileSync("features/papers/[id]/PaperDetailPage.tsx", "utf8");
const abstractView = readFileSync("features/papers/[id]/components/paper-abstract-view.tsx", "utf8");
const rightPanel = readFileSync("features/papers/[id]/components/right-panel.tsx", "utf8");
const topbar = readFileSync("features/papers/[id]/components/paper-topbar.tsx", "utf8");
const styles = readFileSync("styles/globals.css", "utf8");
const infoPanelPath = "features/papers/[id]/components/paper-info-panel.tsx";
const authorsPath = "features/papers/[id]/components/paper-authors.tsx";
const infoPanel = existsSync(infoPanelPath) ? readFileSync(infoPanelPath, "utf8") : "";
const authors = existsSync(authorsPath) ? readFileSync(authorsPath, "utf8") : "";

test("论文工具面板使用 P1 四个中文标签", () => {
  for (const label of ["论文信息", "助手", "笔记", "相关"]) {
    assert.ok(rightPanel.includes(`>${label}</TabsTrigger>`), `missing tab ${label}`);
  }
  assert.match(rightPanel, /aria-controls=\{panelIds\.info\}/);
  assert.match(rightPanel, /id=\{panelIds\.info\} role="tabpanel" aria-labelledby=\{tabIds\.info\}/);
});

test("论文信息面板和摘要页复用同一作者组件", () => {
  assert.match(rightPanel, /PaperInfoPanel/);
  assert.match(abstractView, /PaperAuthors/);
  assert.match(infoPanel, /PaperAuthors/);
  assert.match(authors, /collapsedCount\s*=\s*6/);
});

test("切换侧栏标签时助手仍保持挂载", () => {
  assert.match(rightPanel, /<PaperAssistantPanel paper=\{paper\} \/>/);
  assert.match(rightPanel, /aria-labelledby=\{tabIds\.assistant\} hidden=\{tab !== "assistant"\}/);
});

test("P1 保留阅读进度和 PDF 延迟加载边界", () => {
  assert.match(detailPage, /hasOpenedPaper/);
  assert.match(detailPage, /ActiveReadTracker/);
  assert.match(detailPage, /\/papers\/read/);
  assert.match(detailPage, /onReachedEnd=\{handleReachedEnd\}/);
  assert.match(detailPage, /mobilePanel/);
});

test("摘要和全文顶栏保留已有论文操作", () => {
  assert.match(topbar, /navigateBackFromPaper/);
  assert.match(topbar, /paperHref\(paper\.id, \{ mode: "preserve", returnTo, graph: true \}\)/);
  assert.match(topbar, /paper-resource\/pdf/);
  assert.match(detailPage, /PaperLikeButton/);
  assert.match(detailPage, /PaperCollectorCount/);
  assert.match(detailPage, /CollectionPicker/);
});

test("信息面板对缺失统计和机构数据不编造值", () => {
  assert.match(infoPanel, /citationCount/);
  assert.match(infoPanel, /referenceCount/);
  assert.match(infoPanel, /!== null/);
  assert.doesNotMatch(infoPanel, /affiliation|institution|avatar/i);
});

test("工作台响应式规则继续限定在论文阅读布局", () => {
  assert.match(styles, /\.paper-detail-layout/);
  assert.match(styles, /data-mobile-panel/);
  assert.match(styles, /paper-layout-resizer/);
  assert.match(styles, /prefers-reduced-motion/);
});
