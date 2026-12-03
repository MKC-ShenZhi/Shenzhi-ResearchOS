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

这些链接打开真实 `/agents` 页面。首次打开自动续接 Backend SSE；刷新后显示 Backend 保存的历史消息。请直接查看预置回复，不发送新问题，因为本环境没有配置真实 Agent 或计费数据库。保持终端运行，按 Ctrl+C 关闭测试服务。

默认仅监听本机：Mock Agent 18101、Backend 18100、Web 3311。端口占用时用 `--mock-port`、`--backend-port`、`--web-port` 指定其他端口，预览入口和日志目录以输出为准。测试服务不修改 `.env`，不重启现有 Docker 服务；Web 使用独立 `.next-e2e-agent-message-blocks` 构建目录及 tsconfig.e2e.json，不改开发用 tsconfig.json。

## 自动链路测试

```powershell
uv run --locked --project apps/backend python -m unittest discover -s tests/e2e/agent-message-blocks -v
```

自动选择空闲端口，启动三个独立服务，并通过 Chromium/Edge 验证少量 DOM 行为，不做截图或像素验收。Windows 默认使用已安装的 Edge；其他路径设置 `E2E_BROWSER_PATH`。依赖使用 Backend 现有 uvicorn[standard]/httpx 和 Web 现有 Next/Node，不新增浏览器自动化依赖。

覆盖：有效 ImageBlock 的字段完整性、内部 Agent API 实际请求、Backend SSE 和事件序号回放、历史读取、图片可达、引用跳转、刷新恢复、空说明及加载失败占位；非法 URL、无对应 Reference 和重复 Block ID 必须使 Backend 拒绝最终结构化快照。其余旧文本沿用现有降级规则。

仅在 fixture 进程中使用固定测试身份，并将账单 Usage 查询替换为空结果；其余 Gateway 读取仍通过真实 HTTP，Backend 校验和转发逻辑保持原实现。这不是生产鉴权或计费测试，不要将这些 fixture 服务部署到公网。

## 文件

- `mock_agent.py`：现有 `/internal/v2` 的配置、Task/Run、事件接口及测试图片资源。
- `fixtures.py`：准备预置会话，管理隔离环境、服务进程和手动预览入口。
- `test_message_blocks.py`：完整 HTTP/SSE/历史及真实 Web 冒烟验证。
- `assets/transformer-architecture.png`：用户提供的原始架构图，测试不依赖外部图床。

后续 Block 可以扩展 mock 消息和用例，继续复用这套服务边界；不需要复制一套 Backend 或 Renderer。
