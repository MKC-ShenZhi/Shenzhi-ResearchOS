# ImageBlock：Backend / Web 与独立联调（2026-12-03）

## 交付行为

新增 ImageBlock，并由 Backend 现有共享契约入口校验。Web 负责按协议展示图片、说明及来源角标，不依赖 Agent 如何生成字段。只有 MarkdownBlock 和 ImageBlock 两种具体 Block；未定义其他未来类型。

URL 接受无凭证 HTTP(S) 与站内根相对资源路径；禁止脚本、data、file、协议相对、空白/控制字符与反斜杠。校验不抓取图片，浏览器处理加载失败。Block ID 非空且消息内唯一，reference_ids 必须能关联最终 References。Web 已知 image 不可落入未知类型的宽松分支。

图片保持原始比例且宽度不超过消息区；alt 仅为无障碍属性；caption 之后显示角标，和 Markdown 共用首次引用编号及消息底部 Reference 锚点。空说明不占空白区域，加载失败保留说明/来源并显示占位。

## 逐文件目的

路径相对于仓库根目录。

| 文件 | 目的 |
| --- | --- |
| `packages/agent-contracts/src/agent_contracts/messages.py` | 定义 ImageBlock、扩展 Block 判别联合，增加 URL 和图片引用关联规则，供真实 Backend 复用。 |
| `packages/agent-contracts/src/agent_contracts/__init__.py` | 导出 ImageBlock。 |
| `packages/agent-contracts/tests/test_messages.py` | 验证联合类型、字段保真、非法 URL、重复块和缺失来源。 |
| `apps/backend/tests/test_agent_message_blocks.py` | 验证 Backend 原校验入口接受图片并完整保留字段、拒绝非法数据。 |
| `apps/web/clients/backend/agent-message.ts` | 新增 ImageBlock 类型、严格 Schema 和来源关联校验，保留未来未知类型兼容。 |
| `apps/web/features/agent-chat/components/blocks/image-block.tsx` | 图片、无障碍 alt、说明、引用角标、加载失败占位的协议适配组件。 |
| `apps/web/features/agent-chat/components/block-renderer.tsx` | 增加 image 分发，图片 URL 改变时重置加载状态。 |
| `apps/web/features/agent-chat/components/message-presentation.ts` | 将图片来源纳入全消息统一引用编号。 |
| `apps/web/features/agent-chat/message-state.ts` | 接受完整图片块组装；图片块不接受 Markdown 文本增量。 |
| `apps/web/features/papers/[id]/paper-agent.ts` | 对历史文本提取使用 Markdown 类型守卫，避免新增图片联合类型后读取不存在的 content。 |
| `apps/web/tests/agent/message-blocks.test.ts` | 新增图片字段、来源与 SSE 组装校验；旧断言使用类型守卫。 |
| `apps/web/tests/agent/message-rendering.test.ts` | 验证图片与 Markdown 共用引用编号。 |
| `apps/web/tests/agent/message-stream.test.ts` | 旧 Markdown 断言显式收窄类型，兼容新增 ImageBlock。 |
| `apps/web/next.config.mjs` | 可选独立构建目录/TS 配置，默认开发行为保持原值。 |
| `apps/web/tsconfig.e2e.json` | 隔离测试生成类型，避免污染原 tsconfig。 |
| `apps/web/.gitignore` | 忽略独立 E2E Next 构建缓存。 |
| `tests/e2e/agent-message-blocks/mock_agent.py` | 模拟真实 Agent V2 读取接口，返回预设消息/事件并提供原始 PNG；不在 Mock 内提前校验消息。 |
| `tests/e2e/agent-message-blocks/fixtures.py` | 启动隔离 Mock、真实 Backend 和 Next，预置会话、管理进程、提供手动预览入口。 |
| `tests/e2e/agent-message-blocks/test_message_blocks.py` | HTTP/SSE/历史保真、拒绝非法快照、真实浏览器图片与角标/刷新/失败场景测试。 |
| `tests/e2e/agent-message-blocks/assets/transformer-architecture.png` | 用户提供的原图，SHA256 与附件相同，通过测试 HTTP 服务提供真实 URL。 |
| `tests/e2e/agent-message-blocks/README.md` | 自动测试、手动查看、隔离边界和扩展方法。 |
| `docs/agent/message-blocks.md` | 更新现行协议、渲染、引用与测试约定。 |
| `docs/engineering/architecture-confirmation.md` | 明确 ImageBlock 消费者边界和独立 HTTP 联调机制。 |
| 本文件 | 本轮文件用途和验收记录。 |

## 测试结果

- 共享协议：33 passed。
- Backend 消息传输/存储/历史及图片校验：17 tests OK。
- Web 协议/组装/引用/SSE：29 passed。
- 独立 Mock Agent → 真实 Backend → 真实 BFF/Client/Feature/Renderer：3 tests OK。
- Web TypeScript（tsconfig.e2e.json）及改动文件 ESLint 通过；git diff --check 通过。

E2E 包含：完整 ImageBlock block_start → block_end → message_end → result；Backend 保存/历史读取保持全部字段；SSE 游标回放；图片响应与原始 PNG 字节一致；浏览器实际 naturalWidth>0、宽度不越界、说明和角标、引用锚点、刷新恢复；无说明/无来源；图片 404 占位；非法 URL、缺失引用、重复 Block ID 拒绝最终快照。

测试未调用真实 Agent 或 LLM，未访问业务数据库。Backend 仅用现有内存会话仓库，预置已关联 Task/Run 的会话，通过真实 Agent HTTP 读取边界与原有恢复投影处理；身份固定、Usage 查询在 fixture 进程内替代，不验收登录、计费或任务提交。没有把完整 Backend 换成 fake，也没有绕开生产消息校验。

自动测试结束后关闭本次启动的进程，保留临时日志，不递归删除目录。普通 `.next` 原有缓存未清理；测试有独立构建和类型配置。

## 手动查看

仓库根目录：

```powershell
uv run --locked --project apps/backend python tests/e2e/agent-message-blocks/fixtures.py --serve
```

服务启动后打开 `http://127.0.0.1:18100/__e2e__/preview`。选完整图片、空说明或加载失败场景，会打开真实 `/agents` 页面，自动接收预置回复；无需发送问题。保持终端运行，Ctrl+C 关闭。端口、环境及浏览器选项见 E2E README。

没有改 Agent 输出、Prompt、Loop、真实工具或注册逻辑，没有数据库迁移、重建镜像或重启现有 Docker 服务。没有暂存或提交，Git HEAD 保持 `0795ee175600f7084456851e49484a94059e3edf`；用户原先暂存的两个 Docker JSON 文件未动。

## 图片展示高度调整

- `apps/web/features/agent-chat/components/blocks/image-block.tsx`：图片最大高度为 `min(60vh, 480px)`，自动等比缩放；点击复用现有 `PaperImagePreview`，保留说明、引用角标及失败占位。
- `tests/e2e/agent-message-blocks/test_message_blocks.py`：补充浏览器高度限制、原始比例、打开和关闭预览检查。
- `docs/agent/message-blocks.md`：记录当前限高及预览约定；本记录补充文件用途和验证结果。

本次重新执行完整 Mock 链路，3 tests OK（12.953 秒）；组件 ESLint、TypeScript（tsconfig.e2e.json）及 git diff --check 通过。沿用原始 Transformer Mock 图片，没有改协议或 Git 指针。
