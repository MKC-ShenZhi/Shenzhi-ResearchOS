# Agent Message Blocks 联调

链路：**Mock Agent HTTP → 真实 Backend Gateway/校验/SSE → 真实 Next BFF/Client/状态管理/Renderer**。

只 mock Agent 返回的数据，不替换 Backend 消息校验或前端请求。fixture 预置已经关联 Task/Run 的运行中会话，再走现有 HTTP 恢复/回放流程；不测试任务提交、计费或 LLM。使用 Backend 自带内存会话仓库，历史校验仅代表当前测试进程内的存储/读取，不代表 PostgreSQL 验收。

## 手动查看

在仓库根目录执行（先按仓库说明安装 Web 依赖）：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --serve
```

看到启动信息后打开 **http://127.0.0.1:18100/__e2e__/preview**，选择：

- 完整图片、说明和来源角标：你提供的 Transformer 图，含 ImageBlock 所有字段。
- 无说明、无来源：caption 为空，reference_ids 为空列表。
- 图片加载失败占位：合法资源 URL 返回 404。
- 完整论文卡片、引用和详情跳转：含所有字段，Markdown 与卡片共用引用编号。
- 基础论文卡片：data 使用空对象；无元信息、摘要或来源占位。

这些链接打开真实 `/agents` 页面。首次打开自动续接 Backend SSE；刷新后显示 Backend 保存的历史消息。请直接查看预置回复，不发送新问题，因为本环境没有配置真实 Agent 或计费数据库。保持终端运行，按 Ctrl+C 关闭测试服务。

默认仅监听本机：Mock Agent 18101、Backend 18100、Web 3311。端口占用时用 `--mock-port`、`--backend-port`、`--web-port` 指定其他端口，预览入口和日志目录以输出为准。测试服务不修改 `.env`，不重启现有 Docker 服务；Web 使用独立 `.next-e2e-agent-message-blocks` 构建目录及 tsconfig.e2e.json，不改开发用 tsconfig.json。

## 自动链路测试

```powershell
uv run --locked --project apps/backend python -m unittest discover -s tests/e2e/agent-message-blocks -v
```

自动选择空闲端口，启动三个独立服务，并通过 Chromium/Edge 验证少量 DOM 行为，不做截图或像素验收。Windows 默认使用已安装的 Edge；其他路径设置 `E2E_BROWSER_PATH`。依赖使用 Backend 现有 uvicorn[standard]/httpx 和 Web 现有 Next/Node，不新增浏览器自动化依赖。

覆盖：有效 ImageBlock 的字段完整性、内部 Agent API 实际请求、Backend SSE 和事件序号回放、历史读取、图片可达、引用跳转、刷新恢复、空说明及加载失败占位；非法 URL、无对应 Reference 和重复 Block ID 必须使 Backend 拒绝最终结构化快照。其余旧文本沿用现有降级规则。

PaperCard 额外覆盖：完整/空 data 经真实 Backend 校验、SSE 和历史读取保持原样；未知 data 字段、非法年份、缺失引用拒绝；浏览器卡片与 Markdown 共用首次引用编号、摘要三行截断、刷新恢复、标题及底部入口进入实际论文详情页。缺省 data 的协议支持继续由单元测试覆盖，不再提供重复的手动预览场景。

`assets/KnowledgeEntity/paper-card.json` 使用真实知识库 ID `paper:nt4lmgz7v9_openreview:35ddb0778768`，标题为 Fast Flow-based Visuomotor Policies via Conditional Optimal Transport Couplings（CoRL 2025）。2026-12-03 已通过现有知识库检索及 `/api/kg/paper?paperId=...` 详情接口确认 200；展示字段取自详情响应，不把 arXiv 编号猜作知识库 ID。Attention Is All You Need 仅是视觉示例，本 fixture 选用已确认可访问的记录。

详情数据在 `paper-detail.json` 保存为最小快照。同一个 Mock 服务额外回放上游 `/api/kg/paper`，fixture 的 KNOWLEDGE_BASE_API_URL 仅指向这个本机服务；真实论文页面继续调用原 Knowledge BFF、Backend 路由与 Adapter。不访问线上知识库、外部 PDF 或真实数据库；这是详情导航及消费者集成测试，不代表测试时重新验证线上知识库可用性。需要线上复验时，在正常开发环境用相同实体 ID 打开详情即可。不为此增加独立服务或生产 API。

仅在 fixture 进程中使用固定测试身份，并将账单 Usage 查询替换为空结果；其余 Gateway 读取仍通过真实 HTTP，Backend 校验和转发逻辑保持原实现。这不是生产鉴权或计费测试，不要将这些 fixture 服务部署到公网。

## 文件

- `mock_agent.py`：现有 `/internal/v2` 的配置、Task/Run、事件接口及测试图片资源。
- `fixtures.py`：准备预置会话，管理隔离环境、服务进程和手动预览入口。
- `test_message_blocks.py`：完整 HTTP/SSE/历史及真实 Web 冒烟验证。
- `assets/transformer-architecture.png`：用户提供的原始架构图，测试不依赖外部图床。
- `assets/KnowledgeEntity/paper-card.json`：包含全部可选字段的真实论文卡片 Mock。
- `assets/KnowledgeEntity/paper-detail.json`：同论文的上游详情快照，用于离线详情页导航验证。

后续 Block 可以扩展 mock 消息和用例，继续复用这套服务边界；不需要复制一套 Backend 或 Renderer。
