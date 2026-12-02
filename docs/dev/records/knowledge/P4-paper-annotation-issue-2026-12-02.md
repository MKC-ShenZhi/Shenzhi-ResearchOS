# P4 论文阅读全文文本标注问题现场记录

## 报告

- 用户反馈：论文阅读全文页面无法进行文本标注。
- 日期：2026-12-02（Asia/Shanghai）。
- 仓库：`D:\工作台\深知-shenzhi\shenzhi`；分支 `feat/paper-reading-iteration`。
- 浏览器：Edge Beta，本地 `http://localhost:3000`，论文 `paper:2605.29475v2`（MOOSE-Copilot）。
- 本记录只记录现场复测和静态代码线索；没有点击“高亮”或“批注”，没有写入用户标注数据。

## 现场复测

| 操作 | 结果 | 证据边界 |
|---|---|---|
| 在全文 PDF 正文拖选跨较长范围文本 | 浏览器产生选中内容，但该次屏幕截图未观察到工具栏 | 自动化拖拽结束时窗口焦点报告落在 Edge 地址栏，不能排除焦点/渲染时序对工具栏观察的影响；不能据此断言产品必现缺陷 |
| 在同一 PDF 正文拖选单页短文本 | 成功选中约一行文本；“论文选区操作”工具栏出现，含“问 AI、翻译、高亮、批注、复制” | 现场确认 PDF text layer 可选，工具栏在该条件下可见 |
| 点击高亮或批注保存 | 未执行 | 当前浏览器身份/登录状态未作写入验证；没有调用标注 API |
| 页面性能 | Edge 标题栏显示该窗口“内存使用量高”，可见约 1.3 GB | 浏览器窗口还有其他标签与 renderer；不能把整个数字归因于此论文或标注功能，也没有稳定 CPU/GPU/帧时序采样 |

## 当前判断

1. “PDF 文本完全不可选”与这次短选区现场不符；该论文至少支持单页短文本选择并展示操作工具条。
2. 用户报告的故障尚未在当前窗口稳定复现。较长选区未出现工具条的那次结果存在焦点和截图时序干扰，暂不能作为已确认 bug。
3. 源码规定选区的起止节点必须落在同一个 `.textLayer`；跨页选择或横跨不同 TextLayer 的范围会被清空。这可能解释某些长选区/跨页选择失败，需用可重复的同页长选区与跨页选区分别确认。
4. 工具条出现后，全局 `pointerdown` 在目标不属于工具条时关闭工具条；窗口滚动/resize 也关闭。若用户先成功看到工具条、随后点击正文或滚动才发现消失，这是当前预期实现行为；若在拖选松开瞬间就不出现，则还需检查事件顺序、选区跨 TextLayer 与浏览器焦点。
5. 另有单独的性能风险：PDF 逐页呈现 Canvas、PDF.js text layer 和标注层；前述本机性能记录在一篇 8 页、约 321 KB PDF 上测得 Edge renderer 工作集约 1.2 GB，但进程归属和 CPU/GPU 尚未精确剖析。这可解释整机负载风险方向，不能直接解释文本标注工具栏缺失，也不可当作本篇 MOOSE PDF 的精确消耗。
6. 当前最准确分类：**待在用户原始交互条件下复现的间歇性标注入口问题；跨 TextLayer 选择是代码上确定的限制；显著内存占用为并行观察到的独立风险。**

## 问题、文件与如何配置/验证

| 阻隔问题 | 文件地址 | 如何配置 / 验证 |
|---|---|---|
| 长选区或跨页选区可能不进入标注状态：处理器只接受同一个 `.textLayer` 内的选区 | `apps/web/features/papers/[id]/components/pdf-document-view.tsx`（`PdfPageFrame` 内 `onMouseUp`，约 117–135 行） | 不需环境配置。逐项比较同页短选区、同页跨列/跨段长选区、跨页选区；观察选区工具条、浏览器 AX 的 Selected text 和工具栏 DOM 状态。若同页长选区也稳定失败，检查 `getSelection()`、start/end TextLayer 和 rect/dimensions 分支。
| 工具条会被正文的后续按下、滚动或窗口变化关闭，用户可能感知为标注入口消失 | `apps/web/features/papers/[id]/annotations/pdf-selection-toolbar.tsx`（约 20–37 行） | 无需配置。选中后先不点击页面，确认工具条出现；再分别点工具条外正文、滚动、resize，记录消失时机。根据预期交互决定是否更改自动关闭策略。
| 标注持久化需要登录及可用后端身份/数据库；当前轮没有写入验证 | `apps/web/features/papers/[id]/annotations/pdf-selection-toolbar.tsx`；`apps/web/.env.local`（Better Auth 配置）；`apps/backend/app/api/paper_annotations.py` | 使用已有本地开发账户登录；仅在明确授权的测试论文/账号上点“高亮”或“批注”，确认列表/笔记侧栏可读回。不要用新账户邮件流替代既有开发登录，也不应在未授权前写真实个人标注。
| 阅读页 renderer 内存较高可能造成操作卡顿，是标注体验的独立风险 | `apps/web/features/papers/[id]/components/pdf-document-view.tsx`；`docs/dev/records/knowledge/P4-local-full-stack-startup-2026-12-02.md` | 无 Provider 配置项。用同一浏览器窗口、同一论文、同一滚动位置采集打开 PDF 前后 CPU、renderer 工作集、帧耗时与活跃页数；需分别测试短/长 PDF 和滚动/缩放。上一份记录中的 1.2 GB 是单次 renderer 采样，不等价于本篇的归因结论。

## 关联既有记录

- `docs/dev/records/knowledge/P1-P4-automated-acceptance-2026-12-02.md` 曾在另一篇公开论文、匿名 Chromium 环境记录 PDF 选区工具条成功；这不能替代当前 Edge 用户会话和 MOOSE PDF 的持久化验收。
- `docs/dev/records/knowledge/P4-local-full-stack-startup-2026-12-02.md` 记录本地服务、外部 Agent 准入阻隔和 PDF renderer 单次内存采样。
- 本记录未变更源码、环境文件、数据库或任何用户标注。
