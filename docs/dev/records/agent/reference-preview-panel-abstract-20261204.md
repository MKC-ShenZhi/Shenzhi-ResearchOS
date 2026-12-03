# Reference 预览、来源面板与摘要字段

日期：2026-12-04。

## 范围与结果

用户已确认跨层补齐 abstract，同时支持 paper/webpage，并实施全部 Web 交互。正文、图片及论文实体角标统一支持悬停预览和直接访问来源；底部长列表改为紧凑汇总入口，点击后在右侧展开来源卡片。桌面深知 AI 会话让出侧栏空间，窄屏与论文助手使用抽屉。

共享协议新增可选 Reference.abstract；Backend 沿用共享校验与原样透传，不新增业务路由或数据库字段。内部论文使用知识库原响应的完整摘要，经既有 ToolOutput.references 通道携带；模型可见的摘要截断与检索预算不变。外部 HTML 优先 citation_abstract，其次 Dublin Core/Open Graph/description，无有效 Meta 时读取明确摘要区域；普通网页允许正文首段摘录，PDF 尝试读取前两页中明确的摘要。提取失败留空，不调用 LLM，不改变工具注册或 Agent loop。

## 文件与职责

| 文件 | 修改用途 |
| --- | --- |
| packages/agent-contracts/src/agent_contracts/messages.py | abstract 可选字段及 paper/webpage 类型约束 |
| apps/agent/src/agent_app/capabilities/html.py | Meta、标记正文及 PDF 文本摘要提取函数 |
| apps/agent/src/agent_app/capabilities/read_paper.py | PDF/缓存/已有知识库来源携带摘要 |
| apps/agent/src/agent_app/capabilities/knowledge.py | 完整知识库摘要走已有来源元数据通道 |
| apps/agent/src/agent_app/capabilities/reference_adapters.py | 将真实工具字段映射到 Reference.abstract |
| apps/agent/src/agent_app/execution/references.py | 空摘要不覆盖已有摘要，知识库摘要优先 |
| apps/web/clients/backend/agent-message.ts | Web 同步校验 abstract |
| apps/web/features/agent-chat/components/reference-card.tsx | 共用来源卡片、两行摘要及详情展开、链接 |
| apps/web/features/agent-chat/components/reference-citation.tsx | 角标悬停/聚焦预览、实际链接与无链接兜底 |
| apps/web/features/agent-chat/components/reference-workspace.tsx | 会话级单面板、响应式停靠/抽屉、焦点与关闭管理 |
| apps/web/features/agent-chat/components/references-renderer.tsx | 消息底部汇总按钮及当前来源同步 |
| apps/web/features/agent-chat/components/message-presentation.ts、citation-markers.ts | 来源字段、汇总文案、编号及可用来源数据 |
| apps/web/features/agent-chat/components/message-renderer.tsx、reference-markers.tsx、streamdown-renderer.tsx | 接入共用来源交互，保留原 Markdown 和编号逻辑 |
| apps/web/features/agent-chat/shenzhi-ai-page.tsx | 深知 AI 会话的来源面板布局 |
| apps/web/features/papers/[id]/components/paper-assistant-panel.tsx | 论文助手复用抽屉 |
| packages/agent-contracts/tests/test_messages.py | 可选/null/空值/非法类型契约回归 |
| apps/agent/tests/unit/test_external_reference_metadata.py、test_agent_knowledge_tools.py | 摘要优先级、回退、来源合并和原工具预算验证 |
| apps/backend/tests/test_agent_message_blocks.py | 摘要经校验、SSE、历史保持原样 |
| apps/web/tests/agent/message-blocks.test.ts、message-rendering.test.ts | 字段校验、展示元信息、汇总和跳转规则 |
| tests/e2e/agent-message-blocks/mock_agent.py | 同一服务新增内部论文/外部论文/网页来源预览场景 |
| tests/e2e/agent-message-blocks/test_message_blocks.py | 旧锚点断言适配新行为及交互测试代码 |
| docs/agent/message-blocks.md、docs/engineering/architecture-confirmation.md、tests/e2e/agent-message-blocks/README.md | 当前协议、实现边界及手动验收说明 |

## 验证

- Agent/共享协议：pytest 选择 test_external_reference_metadata、test_reference_candidates、test_agent_knowledge_tools 及共享 test_messages，109 passed，12 subtests passed。
- Backend：既有 test_agent_message_blocks.py，19 tests，OK；使用内存仓库和模拟 Gateway，不连接真实数据库/上游。
- Web：message-blocks、message-rendering、message-stream，36 passed；测试 TypeScript 编译通过。
- 改动 Web 源文件 ESLint、使用 tsconfig.e2e.json 的源码 TypeScript 检查通过。配置名称不代表执行端到端测试。
- 实施早期曾运行已有链路测试：全套 9 项中 8 项通过、新增交互项在窄屏关闭后等待 DOM 的断言失败；补充等待后该新增单项通过。用户随后明确端到端由本人测试，因此最终小改动后未再运行端到端，也不将上述单项结果当作最终整套验收。

沙箱内异步测试曾无进展，停止本次测试进程后以相同模拟测试参数在沙箱外运行通过。未调用真实 LLM 或外部论文服务；Git 指针、暂存内容和既有本地配置未改动，未新增依赖或锁文件变更。

## 手动预览与限制

重启既有 Block 预览服务，再打开 http://127.0.0.1:18100/__e2e__/preview，选择「References 悬停与来源面板」。使用原命令：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --serve
```

检查角标悬停、内部/外部直接访问、底部汇总、右侧卡片链接和展开摘要；窄屏检查抽屉及关闭。该场景外部导航地址由同一个 Mock 回放，不代表线上检索验收。生产使用新字段时 Agent/Backend 需加载新代码；旧消息缺少摘要时隐藏，不自动补抓历史。外部提取为尽力读取，扫描 PDF、异常排版或无摘要标记时允许缺失。标题完整展示，侧栏摘要默认两行并可展开，悬停保持两行。
