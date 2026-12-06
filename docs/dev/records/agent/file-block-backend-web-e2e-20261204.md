# FileBlock 协议、渲染与下载联调

实现 FileBlock 的 Backend/Web 消费者能力，复用原 Agent Mock → Backend → BFF → Frontend 测试机制。未修改正式 Agent 的 Prompt、Loop 或 Tool 注册，也没有数据库迁移。

## 文件用途

| 分类 | 文件 | 用途 |
| --- | --- | --- |
| 协议 | packages/agent-contracts/src/agent_contracts/messages.py | 定义 FileBlock 的五个必填字段、MIME/文件名/受保护 URL 校验，加入 ContentBlock；消息内唯一 ID 继续复用现有规则。 |
| 协议 | packages/agent-contracts/src/agent_contracts/__init__.py | 导出 FileBlock。 |
| Web 数据 | apps/web/clients/backend/agent-message.ts | 同步严格 Zod 模型与类型守卫，禁止无效 file 进入未知 Block 降级。 |
| Web 展示 | apps/web/features/agent-chat/components/block-renderer.tsx | 增加 file 分发。 |
| Web 展示 | apps/web/features/agent-chat/components/blocks/file-block.tsx | 紧凑整卡链接，图标、文件名及类型名称，访问原受保护 URL。 |
| Web 展示 | apps/web/features/agent-chat/components/blocks/file-presentation.ts | 纯 MIME 到名称/图标类别映射，未知类型回退通用文件。 |
| 测试环境 | apps/web/.gitignore | 忽略自动测试单轮临时 tsconfig 文件。 |
| Mock | tests/e2e/agent-message-blocks/mock_agent.py | 五类文件场景、自然科研问答；复用原内部会话文件接口返回白名单文件字节，并校验令牌/owner/已发布会话。 |
| Mock | tests/e2e/agent-message-blocks/fixtures.py | 文件任务/Run 绑定当前 Backend 会话 ID；同一个 Stack 为自动测试隔离 Next 缓存与临时配置，避免影响手动预览。 |
| Mock 数据 | tests/e2e/agent-message-blocks/assets/FileBlock/blocks.json | CSV 和 Markdown FileBlock 模板，包含协议全部必填字段，没有额外可选字段。 |
| Mock 文件 | tests/e2e/agent-message-blocks/assets/FileBlock/transformer-architecture.csv | 可实际下载的模块对照表，UTF-8 BOM 便于 Excel 打开中文。 |
| Mock 文件 | tests/e2e/agent-message-blocks/assets/FileBlock/transformer-reading-notes.md | 可实际下载的 Transformer 阅读笔记及原论文链接。 |
| 测试 | packages/agent-contracts/tests/test_messages.py | FileBlock JSON 往返、字段/MIME/URL/重复 ID/额外字段拒绝。 |
| 测试 | apps/backend/tests/test_agent_message_blocks.py | 证明真实 Backend 使用共享契约且保持文件字段原样。 |
| 测试 | apps/web/tests/agent/message-blocks.test.ts | Web 校验、完整块组装、拒绝文本 delta、MIME 类型映射。 |
| E2E | tests/e2e/agent-message-blocks/test_message_blocks.py | HTTP/SSE/历史保真、下载字节与响应头、访问拒绝；真实浏览器实际点击卡片保存 CSV 并核对字节。 |
| 文档 | docs/agent/message-blocks.md | 当前 FileBlock 字段、访问约束及展示规则。 |
| 文档 | docs/engineering/architecture-confirmation.md | 文件卡片与原授权下载边界的职责。 |
| 文档 | tests/e2e/agent-message-blocks/README.md | 新场景、下载演示、Mock 字节通道和自动测试隔离说明。 |
| 文档 | 本文件 | 文件用途与验收记录。 |

## 权限与扩展边界

当前 URL 仅支持 `/api/v2/agent/session/{session_id}/file?path=...`，可选 download=true/false，不接受任意外链或本地路径；后续外部签名文件服务需显式扩展这条访问边界。共享模型只校验结构，下载时 Backend 的既有 session_file 校验会话存在及 owner，再调用 Gateway/Agent 工作区读文件。CSP sandbox、nosniff、private/no-store 和 UTF-8 下载文件名继续复用，生产下载接口无需修改。

FileBlock 走完整 block_start/block_end 和最终快照；历史仓库与状态组装已有通用逻辑，不增加 file 专属通道。Mock 内部文件接口返回现有 SessionFileReadResponseWire 的 base64/media_type；不公开本地 asset 路径，也不新增测试服务。文件不存在仍由原下载接口返回 404，不伪造成功文件。

## 验证

- 共享消息协议：73 passed。
- Backend 消息校验/传输/历史：19 tests OK。
- 既有 Backend 文件接口：1 test OK，包含非 owner、路径越界及删除会话后拒绝读取。
- Web 协议/组装/引用/SSE/类型名称：34 passed。
- 完整 Mock → Backend → BFF → Frontend：8 tests OK（24.492 秒）。浏览器真实鼠标点击第一张文件卡片，将 Transformer架构对照表.csv 保存到本轮临时目录，并逐字节核对；图片和论文原用例通过。
- 测试服务进程生命周期：4 tests OK（2.256 秒）。
- 改动 Web 文件 ESLint、TypeScript（tsconfig.e2e.json）及 git diff --check 通过。

自动测试给 Next 分配同一已忽略构建目录下的独立子目录。临时 TypeScript 配置必须放 Web 根目录，放 distDir 内会被 Turbopack 排除；测试退出仅删除本轮单个临时配置，保留缓存、日志、下载文件，不递归删除。浏览器下载使用真实鼠标事件，避免无用户手势的 JS click 被弹窗策略拦截。既有手动预览没有被停止或复用为本轮测试 Backend。

所有测试使用 Mock Agent、已有隔离环境及内存仓库，没有调用 LLM、真实知识库或业务数据库。没有暂存、提交、移动 Git 指针或修改用户两个 Docker JSON 文件。

## 手动查看

重启原 Block 预览任务，或在仓库根目录执行：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --stop
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --serve
```

打开 http://127.0.0.1:18100/__e2e__/preview，选择「File Block 正常下载」。会话自动显示预设科研问答、CSV 和 Markdown 卡片，点击整张卡片即可下载。其他入口包含通用类型、文件不存在、地址不安全和 MIME 非法场景；不需要发送新问题。

## 正常文件示例补充参考文献

mock_agent.py 仅为 file 正常场景的架构解读及末尾来源说明添加 [[cite:paper_ref]]，消息 references 增加 Attention Is All You Need（作者、NeurIPS 2017、arXiv URL 和 DOI）。不向 FileBlock 增加 reference_ids 或其他字段，其他文件场景不变。

test_message_blocks.py 补充来源事件只发布一次、两个正文角标共用编号 1 且指向同一来源的验证；下载与历史读取继续校验。两项文件 HTTP/浏览器集成测试通过（14.216 秒），实际下载正常，git diff --check 通过。
