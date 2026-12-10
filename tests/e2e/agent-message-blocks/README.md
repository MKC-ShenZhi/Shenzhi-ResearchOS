# Agent Message Blocks 联调

链路：**Mock Agent HTTP → 真实 Backend Gateway/校验/SSE → 真实 Next BFF/Client/状态管理/Renderer**。

只 mock Agent 返回的数据，不替换 Backend 消息校验或前端请求。fixture 预置已经关联 Task/Run 的运行中会话，再走现有 HTTP 恢复/回放流程；不测试任务提交、计费或 LLM。使用 Backend 自带内存会话仓库，历史校验仅代表当前测试进程内的存储/读取，不代表 PostgreSQL 验收。

## 手动查看

在仓库根目录执行（先按仓库说明安装 Web 依赖）：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --serve
```

看到启动信息后打开 **http://127.0.0.1:18100/__e2e__/preview**，选择：

- Image Block 正常：Transformer 架构图与编码器/解码器解读，含说明和来源。
- Image Block 无说明文字：caption 为空，reference_ids 为空列表。
- Image Block 图片加载失败：合法资源 URL 返回 404，保留正文架构解读。
- Paper Card 正常：以 Diffusion Policy 为对照，推荐少步流策略论文并给出阅读重点。
- Paper Card 仅标题：data 使用空对象，保留论文入口。
- Markdown 插卡上下文：嵌套列表中插入学者卡片，引用段中插入论文卡片；卡片后的子列表和引文保留原上下文，真实缩进代码、围栏代码及引用编号保持正常，刷新后结果一致。
- References 悬停与来源面板：正文重复引用内部论文、外部论文和网页；可查看摘要预览、底部汇总和右侧来源面板。
- 其他六个异常校验场景：图片地址不安全、来源缺失、重复标识，以及论文附加字段、来源、年份异常。全部会话仍在侧边栏和预览入口中保留。

场景标题、用户问题和异常兜底文案统一定义在 mock_agent.py 的 SCENARIOS 中；服务启动时创建全部场景会话。标题用来区分用例，正文为预先编写的科研问答，配合真实图片及已记录的论文元数据演示消费者链路，不代表现场模型生成、检索或自动诊断。测试服务与元数据继续标记 Mock，不伪造真实模型调用记录。

FileBlock 新增五个场景：正常下载、通用文件类型、文件不存在、地址不安全、文件类型不合法。选择「File Block 正常下载」，可下载 UTF-8 BOM 的 Transformer 架构 CSV 对照表和 Markdown 阅读笔记；CSV 可用 Excel 等表格工具打开。整张卡片为访问入口，下载文件名与卡片文件名一致。

AuthorCard 提供七个场景：完整信息、英文与零值、头像加载失败、仅标题兼容、未定义字段、非法统计值、头像地址不安全。完整信息可查看中英文姓名、首项机构、三个主题、两行简介和四项统计；英文与零值场景隐藏机构和主题，显示英文简介，保留两个真实的 0，隐藏 null 和缺失指标。头像失败场景应回退姓名首字母；三个非法场景继续由真实 Backend 拒绝结构化消息。学者卡片不带 reference_ids 或来源角标，「学者」标签与姓名同行、位于右上角；PaperCard 的右上角显示同样式的「论文」标签。

`assets/KnowledgeEntity/author-card.json` 是明确虚构的 Mock 学者，不是线上知识底座记录。其 entity_id 原样对应同一个 Mock 服务 `/api/v1/scholars/{scholar_id}` 返回的 scholar_id，不按姓名构造。Mock 同时提供学者详情、空论文分页和头像 SVG 资源，姓名与底部入口仍经现有 scholarHref、真实学者页面、Knowledge BFF/Backend/Adapter 导航，不调用线上知识库。首次 SSE 与刷新历史应一致；手动启动和重启继续使用上述同一套命令，本轮不运行端到端验收，也未接入 Agent 自动生成。

FundingCard 提供八个场景：完整信息与分类去重、零篇论文与缺省分类、缺失论文数、null 论文数、仅标题兼容，以及未定义 data 字段、非法论文数、未定义来源字段三个拒绝场景。科研资助标签与标题同行、位于右上角；分类重复项只展示一次；0 正常显示，缺失或 null 不补 0；类型或分类无数据时隐藏。Funding 不定义 reference_ids，不显示来源角标，也不展示资助金额、项目周期或负责人。

`assets/KnowledgeEntity/funding-card.json` 是明确虚构的 Mock 基金。entity_id/title 原样对应同一个 Mock `/api/retrieval/fundings/search` 返回的 funding_id/name，不按名称构造 ID；128 为预设的作者关系去重论文计数。标题和「查看基金详情」经现有 buildFundingUrl 打开真实基金页面，继续走 Knowledge BFF/Backend/Adapter。Mock 还提供 `/api/retrieval/search/by-funding` 的有限论文预览，该列表不是完整作者关系论文计数，不据此推算 paper_count。以上复用同一套启动和重启命令，不访问线上知识库。真实 Agent 已通过 funding_search 接入候选注册与 LLM 选择；离线单测复用这份 fixture 核对选中后的正式 Block，不启动此 E2E 栈。

`assets/FileBlock/blocks.json` 含全部五个必填字段（本协议没有可选字段），url 中的 session_id 在预置会话创建后替换为真实 Backend 会话 ID。任务/Run 的测试标识携带该 ID，避免同一场景多次创建会话后下载 URL 串到其他会话。文件不经公开静态目录提供，而由同一个 Mock 的 `/internal/v2/sessions/{id}/files` 返回白名单文件的 base64 字节，真实 Backend 会话归属校验、Gateway、BFF 和下载响应头全部沿用生产实现。Mock 内部接口也要求服务令牌、正确 owner 和已发布会话；任意路径不落到本地文件读取。

原先所有报告都返回相同的 final_text，结构化数据被拒绝后因而只显示“Mock 回复已完成”。现每个非法场景在原 final_text 通道提供不同的预设说明，真实 Backend 仍负责拒绝非法 message 并透传旧正文；没有修改生产错误分类或用文案替代字段校验。有效消息的旧正文由预设 Markdown/论文标题组成，不含内部引用键。

这些链接打开真实 `/agents` 页面。首次打开自动续接 Backend SSE；刷新后显示 Backend 保存的历史消息。请直接查看预置回复，不发送新问题，因为本环境没有配置真实 Agent 或计费数据库。保持终端运行，按 Ctrl+C 关闭测试服务。

来源交互手动验收：选择「References 悬停与来源面板」，正文编号应为 1、2、3、1；悬停角标查看两行摘要，点击角标直接访问来源。内部论文进入真实论文详情页，外部论文及网页在新标签打开；本场景外部链接由同一个 Mock 的 `/__e2e__/paper-source`、`/__e2e__/web-source` 回放，便于离线验证导航，不代表真实联网检索。底部「3 个来源」打开侧栏，卡片同样可点击，长摘要可展开。桌面侧栏让主内容缩窄，窄屏使用可由 Escape 关闭的抽屉。旧的底部长列表和角标锚点跳转已替换为上述交互。

默认仅监听本机：Mock Agent 18101、Backend 18100、Web 3311。端口占用时用 `--mock-port`、`--backend-port`、`--web-port` 指定其他端口，预览入口和日志目录以输出为准。测试服务不修改 `.env`，不重启现有 Docker 服务；Web 使用独立 `.next-e2e-agent-message-blocks` 构建目录及 tsconfig.e2e.json，不改开发用 tsconfig.json。

### 启动、停止与重启快捷任务

VS Code / Cursor 的「终端 → 运行任务」中选择：

- **Mock：启动 Block 预览**：就绪后显示 `Mock preview ready.` 和预览入口。
- **Mock：停止 Block 预览**：Windows 下停止当前工作区的预览，等待整套子进程清理。
- **Mock：重启 Block 预览**：按顺序停止再启动，重新载入 Python Mock 数据和新建测试会话。

Windows 也可以在另一终端执行停止命令：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --stop
```

同一工作区只允许一个受管理的手动预览，即使换端口也不能重复启动。停止命令无需记 PID 或端口，只通知当前工作区的预览；未运行时直接返回。Python 数据修改后用重启任务，再从新打印的预览链接打开场景；Web 样式仍可热更新。非 Windows 平台沿用 Ctrl+C，暂不支持 `--stop` 快捷任务。

Windows 通过系统 Job Object 的 `KILL_ON_JOB_CLOSE` 管理测试服务树。内部启动器先加入 Job 再启动原命令，覆盖 venv Python 重定向器、Next 启动器及它们的后代；Ctrl+C、任务终止或 supervisor 被强制结束时，系统会清理归属该 Job 的服务。正常退出不以直接启动器是否存活为清理条件，不按进程名称或端口批量终止服务。实现依据见 [Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)。

启动前会检查三个端口是否空闲；占用即报错，不接受旧进程的健康响应，也不擅自终止占用者。旧版脚本已遗留、尚未纳入 Job 的进程，需要在首次切换时清理一次，之后新任务不再依赖手动 taskkill。服务和日志仍为独立测试环境，不清理构建目录或日志文件。

## 自动链路测试

```powershell
uv run --locked --project apps/backend python -m unittest discover -s tests/e2e/agent-message-blocks -v
```

自动选择空闲端口，启动三个独立服务，并通过 Chromium/Edge 验证少量 DOM 行为，不做截图或像素验收。Windows 默认使用已安装的 Edge；其他路径设置 `E2E_BROWSER_PATH`。依赖使用 Backend 现有 uvicorn[standard]/httpx 和 Web 现有 Next/Node，不新增浏览器自动化依赖。

自动测试复用同一个 Stack，在已忽略的构建目录中为每轮分配独立 Next 子目录，并生成单个临时 TypeScript 配置（退出时只删除该文件），避免与手动预览抢锁或改写共享 tsconfig。手动 `--serve` 的构建目录和停止机制保持原样，不终止其他预览进程。

FileBlock 验证包含：完整字段经 Backend/SSE/历史保持不变、不同会话 URL 隔离、实际字节/文件类型/下载头一致、无会话/无权限/非法路径拒绝、非法 URL/MIME 拒绝最终消息；浏览器点击真实卡片后经 BFF/Backend 保存 CSV 并逐字节核对，验证未知 MIME 的通用图标/名称及刷新恢复。生产 owner 隔离与删除后拒绝访问还由 Backend 原下载接口测试覆盖。

覆盖：有效 ImageBlock 的字段完整性、内部 Agent API 实际请求、Backend SSE 和事件序号回放、历史读取、图片可达、引用跳转、刷新恢复、空说明及加载失败占位；非法 URL、无对应 Reference 和重复 Block ID 必须使 Backend 拒绝最终结构化快照。其余旧文本沿用现有降级规则。

PaperCard 额外覆盖：完整/空 data 经真实 Backend 校验、SSE 和历史读取保持原样；未知 data 字段、非法年份、缺失引用拒绝；浏览器卡片与 Markdown 共用首次引用编号、摘要三行截断、刷新恢复、标题及底部入口进入实际论文详情页。缺省 data 的协议支持继续由单元测试覆盖，不再提供重复的手动预览场景。

真实 Agent 的 `paper_search`、`paper_detail` 已复用可选候选注册、LLM 选择和流式插卡；离线测试复用现有 `assets/KnowledgeEntity/paper-card.json` 核对正式 Block，并覆盖卡片与正文共用 References、简报省略项的选择和历史/断点恢复。这些离线测试不启动 E2E 栈，也不调用真实模型或知识库。

`assets/KnowledgeEntity/paper-card.json` 使用真实知识库 ID `paper:nt4lmgz7v9_openreview:35ddb0778768`，标题为 Fast Flow-based Visuomotor Policies via Conditional Optimal Transport Couplings（CoRL 2025）。2026-12-03 已通过现有知识库检索及 `/api/kg/paper?paperId=...` 详情接口确认 200；展示字段取自详情响应，不把 arXiv 编号猜作知识库 ID。Attention Is All You Need 仅是视觉示例，本 fixture 选用已确认可访问的记录。

详情数据在 `paper-detail.json` 保存为最小快照。同一个 Mock 服务额外回放上游 `/api/kg/paper`，fixture 的 KNOWLEDGE_BASE_API_URL 仅指向这个本机服务；真实论文页面继续调用原 Knowledge BFF、Backend 路由与 Adapter。不访问线上知识库、外部 PDF 或真实数据库；这是详情导航及消费者集成测试，不代表测试时重新验证线上知识库可用性。需要线上复验时，在正常开发环境用相同实体 ID 打开详情即可。不为此增加独立服务或生产 API。

仅在 fixture 进程中使用固定测试身份，并将账单 Usage 查询替换为空结果；其余 Gateway 读取仍通过真实 HTTP，Backend 校验和转发逻辑保持原实现。这不是生产鉴权或计费测试，不要将这些 fixture 服务部署到公网。

## 文件

- `mock_agent.py`：现有 `/internal/v2` 的配置、Task/Run、事件接口及测试图片资源。
- `fixtures.py`：准备预置会话，管理隔离环境、服务进程和手动预览入口。
- `process_lifecycle.py`：服务进程树归属、Windows 预览单实例锁和停止信号，以及内部受控启动器。
- `test_process_lifecycle.py`：真实子进程回归测试，覆盖启动器提前退出、强制结束 supervisor、停止/重启和其他服务不受影响。
- `test_message_blocks.py`：完整 HTTP/SSE/历史及真实 Web 冒烟验证。
- `assets/transformer-architecture.png`：用户提供的原始架构图，测试不依赖外部图床。
- `assets/KnowledgeEntity/paper-card.json`：包含全部可选字段的真实论文卡片 Mock。
- `assets/KnowledgeEntity/paper-detail.json`：同论文的上游详情快照，用于离线详情页导航验证。

后续 Block 可以扩展 mock 消息和用例，继续复用这套服务边界；不需要复制一套 Backend 或 Renderer。

`assets/markdown-card-context.json` 是上述上下文场景的共用消息数据。Web 的 `message-document.test.ts` 和 `message-document-rendering.test.mjs` 使用同一份数据，在进程内验证实际 MessageRenderer/Streamdown、分片 Mock SSE、历史恢复及受控节点安全边界，不启动浏览器或端到端服务。
