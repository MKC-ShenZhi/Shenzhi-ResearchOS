import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const detailPage = readFileSync("features/knowledge/paper/PaperDetailPage.tsx", "utf8");
const abstractView = readFileSync("features/knowledge/paper/components/paper-abstract-view.tsx", "utf8");
const rightPanel = readFileSync("features/knowledge/paper/components/right-panel.tsx", "utf8");
const topbar = readFileSync("features/knowledge/paper/components/paper-topbar.tsx", "utf8");
const styles = readFileSync("styles/globals.css", "utf8");
const infoPanelPath = "features/knowledge/paper/components/paper-info-panel.tsx";
const authorsPath = "features/knowledge/paper/components/paper-authors.tsx";
const sharePath = "features/knowledge/paper/components/paper-share-button.tsx";
const infoPanel = existsSync(infoPanelPath) ? readFileSync(infoPanelPath, "utf8") : "";
const authors = existsSync(authorsPath) ? readFileSync(authorsPath, "utf8") : "";
const shareButton = existsSync(sharePath) ? readFileSync(sharePath, "utf8") : "";

test("论文工具面板使用 P1 四个中文标签", () => {
  for (const label of ["论文信息", "助手", "笔记", "相关"]) {
    assert.ok(rightPanel.includes(`>${label}</TabsTrigger>`), `missing tab ${label}`);
  }
  assert.match(rightPanel, /aria-controls=\{panelIds\.info\}/);
  assert.match(rightPanel, /id=\{panelIds\.info\} role="tabpanel" aria-labelledby=\{tabIds\.info\}/);
});

test("论文摘要页使用可展开作者列表", () => {
  assert.match(abstractView, /PaperAuthors/);
  assert.match(authors, /collapsedCount\s*=\s*6/);
});

test("切换侧栏标签时助手仍保持挂载", () => {
  assert.match(rightPanel, /<PaperAssistantPanel paper=\{paper\} selectionForQuestion=/);
  assert.match(rightPanel, /expandedTranslation \? "hidden"/);
  assert.match(rightPanel, /aria-labelledby=\{tabIds\.assistant\} hidden=\{tab !== "assistant"\}/);
});

test("保留有效阅读和 PDF 延迟加载，末页不再自动标记已读", () => {
  assert.match(detailPage, /hasOpenedPaper/);
  assert.match(detailPage, /ActiveReadTracker/);
  assert.doesNotMatch(detailPage, /"\/papers\/read"|onReachedEnd=\{handleReachedEnd\}/);
  assert.match(detailPage, /publishPaperRead\(userId, loadedPaperId, result\.reading_status\)/);
  assert.match(detailPage, /mobilePanel/);
});

test("摘要页把论文操作放在阅读全文旁，并在左上角保留热度数据", () => {
  assert.match(topbar, /navigateBackFromPaper/);
  assert.match(topbar, /paperHref\(paper\.id, \{ mode: "preserve", returnTo, graph: true \}\)/);
  assert.match(topbar, /paper-resource\/pdf/);
  assert.match(detailPage, /engagement=\{<PaperEngagementCounts paperId=\{paper\.id\} \/>\}/);
  assert.match(abstractView, /<div aria-label="论文操作"/);
  assert.match(detailPage, /<PaperShareButton paper=\{paper\} \/>[\s\S]*aria-label="引用信息"[\s\S]*<CollectionPicker paperId=\{paper\.id\}[^>]*\/>[\s\S]*<PaperLikeButton paperId=\{paper\.id\}[^>]*\/>/);
});

test("信息面板对缺失统计和机构数据不编造值", () => {
  assert.match(infoPanel, /citationCount/);
  assert.match(infoPanel, /referenceCount/);
  assert.match(infoPanel, /!== null/);
  assert.doesNotMatch(infoPanel, /affiliation|institution|avatar/i);
});

test("论文分享复制规范地址，不唤起可能卡住的系统分享面板", () => {
  assert.match(detailPage, /PaperShareButton paper=\{paper\}/);
  assert.doesNotMatch(shareButton, /navigator\.share/);
  assert.match(shareButton, /navigator\.clipboard\.writeText/);
  assert.match(shareButton, /paperHref\(paper\.id\)/);
  assert.match(shareButton, /role=\{error \? "alert" : "status"\}/);
  assert.match(shareButton, /setCopying\(false\)/);
  assert.match(shareButton, /论文分享链接已复制/);
});

test("论文分享成功与失败提示对普通用户可见", () => {
  assert.match(shareButton, /role=\{error \? "alert" : "status"\}/);
  assert.match(shareButton, /aria-live=\{error \? "assertive" : "polite"\}/);
  assert.doesNotMatch(shareButton, /sr-only/);
  assert.doesNotMatch(shareButton, /role="status" className="sr-only"/);
  assert.doesNotMatch(shareButton, /role="alert" className="sr-only"/);
});

test("作者头像与学者链接使用论文详情返回的数据", () => {
  assert.match(authors, /author\.avatarPath/);
  assert.match(authors, /author\.scholarId/);
  assert.match(authors, /author\.institutions/);
  assert.match(authors, /institution\.name/);
  assert.match(authors, /institution\.path/);
  assert.doesNotMatch(authors, /searchScholarProfiles|useQueries/);
  assert.match(authors, /author\.name/);
  assert.match(authors, /slice\(0, collapsedCount\)/);
  assert.match(authors, /expanded/);
  assert.match(abstractView, /PaperAuthors authors=\{paper\.authorDetails\?\.length \? paper\.authorDetails : paper\.author_details\?\.length \? paper\.author_details : paper\.authors\}/);
  assert.match(authors, /scholarHref\(/);
  assert.match(authors, /<Link[\s\S]*?href=\{scholarHref\(/);
  assert.match(authors, /scholarHref\(author\.scholarId\)/);
  assert.match(authors, /author\.scholarId \? \(/);
  assert.doesNotMatch(authors, /\/knowledge\/scholars\?q=/);
});

test("引用入口切换论文信息标签并定位到 DOI 与引用区", () => {
  assert.match(detailPage, /引用信息/);
  assert.match(detailPage, /onClick=\{focusCitations\}/);
  assert.match(rightPanel, /focusCitationToken/);
  assert.match(infoPanel, /id="paper-citation-information"/);
  assert.match(infoPanel, /scrollIntoView/);
  assert.match(detailPage, /focusCitationToken=\{focusCitationToken\}/);
  const body = detailPage.match(/const focusCitations = \(\) => \{([\s\S]*?)\n  \};/)?.[1];
  assert.ok(body);
  const state = { tab: "assistant", mobile: "reader", collapsed: true, focused: true, expanded: {} as object | null, token: 1 };
  const open = () => runInNewContext(body, {
    setExpandedTranslation: (value: null) => { state.expanded = value; },
    setAssistantCollapsed: (value: boolean) => { state.collapsed = value; },
    setFocusReading: (value: boolean) => { state.focused = value; },
    setRightPanelTab: (value: string) => { state.tab = value; },
    setMobilePanel: (value: string) => { state.mobile = value; },
    setFocusCitationToken: (update: (value: number) => number) => { state.token = update(state.token); },
  });
  open();
  assert.deepEqual(state, { tab: "info", mobile: "assistant", collapsed: false, focused: false, expanded: null, token: 2 });
  open();
  assert.equal(state.token, 3, "repeated clicks must retrigger citation scrolling");
});

test("工作台响应式规则继续限定在论文阅读布局", () => {
  assert.match(styles, /\.paper-detail-layout/);
  assert.match(styles, /data-mobile-panel/);
  assert.match(styles, /paper-layout-resizer/);
  assert.match(styles, /prefers-reduced-motion/);
});
