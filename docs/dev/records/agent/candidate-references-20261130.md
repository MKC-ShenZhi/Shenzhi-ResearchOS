# 工具候选来源与实际引用组装（2026-11-30）

## 本次范围

工具结果先注册来源并绑定程序生成的 `citation_id`，模型只生成 Markdown 并复制已知 ID。Agent 仅发布正文实际引用的来源，按首次出现顺序组装最终 References；重复引用复用记录。候选来源不等于最终参考文献。

保留现有 AIMessage V1 与 SSE 协议、站内论文链接优先级。没有增加工具、额外 LLM 调用或联网补全。Agent 循环、工具调度与上下文压缩的核心控制逻辑保持不变；运行时只增加来源注册、历史恢复与 checkpoint 保存。

## 文件目的

以下路径相对于仓库根目录。

| 文件 | 目的 |
| --- | --- |
| `apps/agent/src/agent_app/capabilities/reference_adapters.py` | 为检索、详情和阅读结果提供无网络调用的来源适配函数，并在对应资料旁附带 citation_id。 |
| `apps/agent/src/agent_app/capabilities/knowledge.py` | 给现有论文检索、详情工具注册来源适配函数。 |
| `apps/agent/src/agent_app/capabilities/web_search.py` | 给现有网页检索工具注册来源适配函数。 |
| `apps/agent/src/agent_app/capabilities/fetch_url.py` | 给现有网页抓取工具注册来源适配函数。 |
| `apps/agent/src/agent_app/capabilities/read_paper.py` | 注册阅读来源适配；复用原有知识库详情请求携带已知论文元数据。 |
| `apps/agent/src/agent_app/execution/tools.py` | 为工具定义增加可选纯来源适配接口，统一校验并复用于旧工具历史。 |
| `apps/agent/src/agent_app/execution/references.py` | 管理候选来源、身份去重、ID 别名、元数据合并，并将规范 ID 绑定到模型可见资料。 |
| `apps/agent/src/agent_app/execution/message_stream.py` | 改为 Markdown-only 提示；解析真实引用，首次使用时发送 reference_upsert，最终仅组装已引用来源。 |
| `apps/agent/src/agent_app/execution/model_output.py` | 明确旧 references JSON 解析器仅用于隐藏历史格式回显，不再作为来源注册入口。 |
| `apps/agent/src/agent_app/execution/runtime.py` | 在现有工具结果、历史恢复与 checkpoint 边界连接候选注册机制。 |
| `apps/agent/src/agent_app/execution/memory.py` | checkpoint 保存尚未引用的候选池，并兼容旧数据缺字段。 |
| `apps/agent/src/agent_app/application/composition.py` | 更新快速模式提示，与 Markdown-only 引用协议一致。 |
| `packages/agent-contracts/src/agent_contracts/citations.py` | 增量识别引用标记；代码、公式和转义文本中的示例保持字面内容。 |
| `packages/agent-contracts/src/agent_contracts/messages.py` | 消息关联校验复用引用扫描器，避免把字面示例当作真实引用。 |
| `apps/web/clients/backend/message-citations.ts` | 提供前端共享引用扫描逻辑，跳过代码、公式等字面标记。 |
| `apps/web/clients/backend/agent-message.ts` | 客户端协议校验复用扫描逻辑，接受合法的引用代码示例。 |
| `apps/web/features/agent-chat/components/message-presentation.ts` | 引用编号复用扫描逻辑，继续按真实正文首次引用排序。 |
| `apps/agent/tests/unit/test_reference_candidates.py` | 新增候选注册、按需发布、去重、流式分片、历史、checkpoint 与外部阅读 mock 测试。 |
| `apps/agent/tests/unit/test_message_blocks.py` | 将结构化消息与 SSE 回放测试迁移到预注册来源方案。 |
| `apps/agent/tests/unit/test_model_output.py` | 保留旧 sidecar 隐藏兼容测试，将消息组装断言改为预注册来源。 |
| `packages/agent-contracts/tests/test_messages.py` | 验证代码、公式和转义示例不会触发来源缺失错误。 |
| `apps/web/tests/agent/message-blocks.test.ts` | 验证客户端接收包含字面引用示例的结构化消息。 |
| `apps/web/tests/agent/message-rendering.test.ts` | 调整旧 JSON 相关测试描述，保留晚到来源的回放兼容验证。 |
| `docs/agent/message-blocks.md` | 维护当前候选来源、流式发布、历史恢复和引用校验约定。 |
| `docs/engineering/architecture-confirmation.md` | 同步 Agent 输出与来源组装的职责边界。 |
| 本文件 | 记录本轮文件目的、mock 验证结果与限制。 |

## 验证

- Agent 相关 mock 单元测试：124 passed，24 subtests passed。
- 共享协议消息测试：24 passed。
- Web 消息、渲染与 SSE 相关测试：24 passed。
- Web TypeScript 检查与改动文件 ESLint 检查通过。
- 静态 AST 对比确认核心 while 循环、工具调度和上下文压缩方法未变。
- `git diff --check` 通过。
- 未调用真实模型或真实上游服务，未重建镜像、未重启业务服务。

## 边界与工作区

真实引用仍须由模型选对已注册 ID；该方案消除末尾来源 JSON 漏条导致的关联丢失，不保证模型选取来源与论断的语义完全正确。未知 ID 继续安全降级，不伪造来源。外部阅读只使用工具实际返回的元数据，缺少标题时以来源 URL 作标题兜底，不臆造作者等字段。

Git HEAD 保持 `5c4e232ce638d1f4f4441ea6d3af837a179adbd0`，没有切换分支、修改指针、暂存或提交。原先暂存的 `infra/docker/formal-capabilities.json`、`infra/docker/formal-plans.json` 未修改。
