# KnowledgeEntityBlock PaperCard 消费者联调

实现共享协议、Backend 现有校验入口、Web 卡片与独立 Mock 联调；不修改 Agent 的生成逻辑、Prompt、Loop 或工具注册，不新增数据库迁移。只实现论文卡片；author/funding/topic 保留枚举和分发占位，不机械创建空组件。

## 文件用途

| 分类 | 文件 | 用途 |
| --- | --- | --- |
| 协议 | packages/agent-contracts/src/agent_contracts/messages.py | 定义 KnowledgeEntityBlock/PaperCard、严格嵌套字段和年份/引用校验，扩展 ContentBlock。 |
| 协议 | packages/agent-contracts/src/agent_contracts/__init__.py | 导出新增模型。 |
| Web 数据 | apps/web/clients/backend/agent-message.ts | 同步 Zod 模型和类型守卫，已知实体无效时禁止进入未知 Block 降级。 |
| Web 展示 | apps/web/features/agent-chat/components/block-renderer.tsx | 增加 knowledge_entity 类型分发。 |
| Web 展示 | apps/web/features/agent-chat/components/blocks/knowledge-entity-block.tsx | 适配实体协议，当前分发到论文卡片。 |
| Web 展示 | apps/web/features/agent-chat/components/blocks/entities/paper-entity-card.tsx | 类型标签、标题、可选元信息、三行摘要、paperHref 详情入口。 |
| Web 引用 | apps/web/features/agent-chat/components/message-presentation.ts | 实体引用参与跨 Block 首次出现排序和统一编号。 |
| Web 引用 | apps/web/features/agent-chat/components/reference-markers.tsx | 提取图片与实体共用的来源角标、待补全和锚点展示。 |
| Web 引用 | apps/web/features/agent-chat/components/blocks/image-block.tsx | 复用角标组件，保留图片展示及预览行为。 |
| Mock | tests/e2e/agent-message-blocks/mock_agent.py | 增加完整/基础/非法 PaperCard 场景，同进程回放知识库详情快照。 |
| Mock | tests/e2e/agent-message-blocks/fixtures.py | 复用原三个服务，扩展预览入口和会话；知识库上游指向同一个 Mock，清除测试子进程继承的代理。 |
| Mock 数据 | tests/e2e/agent-message-blocks/assets/KnowledgeEntity/paper-card.json | 真实知识库论文 ID，含全部 PaperCard 可选字段。 |
| Mock 数据 | tests/e2e/agent-message-blocks/assets/KnowledgeEntity/paper-detail.json | 同论文的真实详情字段快照，支持离线详情导航。 |
| 测试 | packages/agent-contracts/tests/test_messages.py | 验证严格字段、空/缺省 data、类型与年份、引用关联和 JSON 往返。 |
| 测试 | apps/backend/tests/test_agent_message_blocks.py | 验证 Backend 确实调用共享契约且保留原始卡片字段、拒绝非法载荷。 |
| 测试 | apps/web/tests/agent/message-blocks.test.ts | 验证 Web 解码、严格嵌套 data、完整块事件组装。 |
| 测试 | apps/web/tests/agent/message-rendering.test.ts | 验证 Markdown/图片/论文共用首次引用编号。 |
| E2E | tests/e2e/agent-message-blocks/test_message_blocks.py | 验证 HTTP/SSE/历史字段、拒绝非法卡片、浏览器卡片/引用/刷新/详情跳转；修正刷新时序确认并补全 CDP 错误诊断。 |
| 文档 | tests/e2e/agent-message-blocks/README.md | 说明预览场景、真实 ID 来源、详情快照边界和命令。 |
| 文档 | docs/agent/message-blocks.md | 更新当前协议、年份规则、实体渲染及引用约定。 |
| 文档 | docs/engineering/architecture-confirmation.md | 记录实体适配/卡片分层和复用的 Mock 详情读取链路。 |
| 文档 | 本文件 | 本轮文件用途和验证记录。 |

Backend 的 copy_message、MESSAGE_EVENT_MODELS、Gateway、消息存储和历史读取已统一使用共享模型，不新增重复校验或按实体类型分支的传输实现。消息校验只验证结构、字段和引用，不联网检查实体存在性；生成端负责选择有效实体。

## 验证

- 真实 ID：2026-12-03 通过已配置知识库的检索及详情接口确认 200；ID 为 paper:nt4lmgz7v9_openreview:35ddb0778768，CoRL 2025。快照字段原样取自详情响应，未保存服务地址或密钥。
- 共享消息协议：50 passed。
- Backend 消息校验、传输、历史测试：18 tests OK。
- Web 消息协议、组装、展示规则、SSE 测试：32 passed。
- 既有完整 Mock Agent → Backend → Web 联调：5 tests OK，16.147 秒；包括原 ImageBlock 回归及 PaperCard 标题/底部入口打开真实论文详情页。
- Web ESLint、TypeScript（tsconfig.e2e.json）及 git diff --check 通过。

本地 apps/backend/.venv 缺少 cryptography；未修改其依赖，改用已有完整 backend-test-venv，经 uv run --active --locked --project apps/backend --no-sync 执行。首次详情导航发现子进程继承 SOCKS 代理而报错，fixture 现仅对自身子进程清除代理，避免本地 HTTP 测试依赖额外代理包。生产网络配置没有改动。

详情页读取经过实际 Next 路由、Knowledge BFF、Backend 和上游 Adapter，最后由同一 Mock 服务返回已验证论文的详情快照。自动测试不依赖线上知识库；不覆盖外部 PDF 加载或真实数据库持久化，不做像素验收。

## 手动预览

仓库根目录运行：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --serve
```

打开 http://127.0.0.1:18100/__e2e__/preview，选择完整论文卡片或空 data 基础卡片。真实 Web 页面会自动显示预置回复；无需发送问题。可点击角标、标题或「查看论文详情」，刷新验证历史。保持终端运行，Ctrl+C 停止；若此前已启动旧 fixture，应先停止再启动以加载新增用例。

没有修改 Git HEAD（eded6053a027dc25a68e62752f50a82e744c7713）、暂存或提交；用户两个未跟踪 Docker JSON 文件未动。

## 紧凑布局与重复 Mock 清理

- paper-entity-card.tsx：最大宽度 36rem、内边距 12px、字段间距 6px；缩小标题/标签/元信息，移除独立底部分隔栏，保留三行摘要与详情入口。
- mock_agent.py：移除 paper_minimal，只保留 paper 和 paper_empty 两种有效展示场景。
- fixtures.py：同步移除重复场景的手动预览入口与输出链接。
- test_message_blocks.py：删除重复场景调用，保留完整/空 data 的传输、历史及导航验证。
- README.md、docs/agent/message-blocks.md、本记录：同步当前场景和布局规则。缺省 data 的契约仍受原单元测试覆盖。

本次组件 ESLint 和 TypeScript（tsconfig.e2e.json）通过。完整 E2E 尝试因用户已有 3321 端口 Next 实例占用同一构建目录而未能启动，没有停止该实例；改为复用该 Web 的历史会话进行实际浏览器冒烟检查。1280px 视口下两种卡片均为 576px 宽、12px 内边距、14px 标题，完整卡片约 221px 高、基础卡片 124px 高，两个详情链接仍存在。保留的 Mock 数据通过共享 AIMessage 校验。删除重复预览入口需用户重启原 Mock 服务，样式由 Next 热更新。
