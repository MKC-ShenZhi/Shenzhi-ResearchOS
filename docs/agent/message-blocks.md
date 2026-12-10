# Agent 结构化消息 V1

当前定义 Message Metadata、MarkdownBlock、ImageBlock、KnowledgeEntityBlock（PaperCard、AuthorCard、FundingCard）、FileBlock、Reference，以及六类结构化消息事件。协议版本为 `schema_version=1`，与内部 API 的 v1/v2 版本独立。Block 协议由 Backend 校验，Web 选择字段展示；Agent 的具体字段生成适配与这条消费者链路独立。

Backend 已接入消息传输、存储和历史读取；实现与部署迁移见 [会话持久化](session-persistence.md#结构化消息投影)。ImageBlock、KnowledgeEntityBlock 和 FileBlock 沿用同一 JSON 快照字段，无需新增数据库迁移。其余 Block 类型尚未定义。

Web Client、SSE 事件分发、会话状态及 Markdown/Image/PaperCard/AuthorCard/FundingCard/File 和引用渲染已接入，深知 AI 与论文问答共用消息组件。

## 代码职责

| 位置 | 职责 |
| --- | --- |
| `packages/agent-contracts/src/agent_contracts/messages.py` | 消息及事件数据模型、Block 判别类型、字段与引用关联校验 |
| `packages/agent-contracts/src/agent_contracts/citations.py` | 增量引用识别与完整消息的引用关联校验，跳过代码和数学示例 |
| `apps/agent/src/agent_app/capabilities/reference_adapters.py` | 已知工具结果到候选来源的纯适配，给资料增加 citation_id，不请求网络 |
| `apps/agent/src/agent_app/execution/model_output.py` | 兼容拦截历史上下文中可能被回显的旧 JSON 段，不将其注册为来源 |
| `apps/agent/src/agent_app/execution/message_stream.py` | 预注册候选、流式发布实际引用、消息生命周期及最终快照组装 |
| `apps/agent/src/agent_app/execution/references.py` | 按来源身份去重、补全、绑定稳定 ID，保留原始知识库 ID 和 URL |
| `ToolOutput.references` / `ToolResult.references` | 携带完整候选来源元数据，供 Runtime 注册、历史读取及恢复 |
| `packages/agent-contracts/src/agent_contracts/block_candidates.py` | 内部 BlockCandidate 证据 envelope，仅用于工具历史和 Checkpoint，不是前端消息字段 |
| `apps/agent/src/agent_app/execution/block_candidates.py` | 通用卡片候选身份、去重、补全、摘要绑定与按选中 ID 调用适配器 |
| `apps/agent/src/agent_app/capabilities/block_adapters.py` | 论文、学者、科研资助及图片候选收集，以及实际选中时到正式 Block 的映射 |
| `apps/agent/src/agent_app/capabilities/image_resources.py` | 工作区图片边界与完整性校验、真实格式检查、按输入预算生成视觉预览 |
| `ToolOutput.block_candidates` / `ToolResult.block_candidates` | 携带完整原始实体候选，由 Runtime 注册；不表示立即输出 Block |
| Runtime / Worker | 驱动组装、沿用事件序号与持久化链路、在执行报告中保存最终 `message` |
| `apps/web/clients/backend/agent-message.ts` | Web 消息类型、Zod 协议校验、六类消息事件解码 |
| `apps/web/features/agent-chat/message-state.ts` | 无 React 依赖的 Block/Reference 组装、事件去重和最终快照校准 |
| `apps/web/features/agent-chat/session-state.ts` | Backend 历史 Turn 到页面会话状态的恢复 |
| `apps/web/features/agent-chat/components/message-renderer.tsx` | 消息组织、创建时间与状态展示 |
| `apps/web/features/agent-chat/components/message-document.ts` | 消息级连续 Markdown 投影、内部卡片位置节点及安全管线后的节点插入 |
| `apps/web/features/agent-chat/components/block-renderer.tsx` | Block 类型分发与未知类型降级 |
| `apps/web/features/agent-chat/components/blocks/markdown-block.tsx` | MarkdownBlock 协议到正文 Renderer 的适配 |
| `apps/web/features/agent-chat/components/blocks/image-block.tsx` | 原始比例图片、说明、来源角标和失败占位 |
| `apps/web/features/agent-chat/components/blocks/file-block.tsx` / `file-presentation.ts` | 文件卡片、MIME 图标及类型名称映射、受保护访问入口 |
| `apps/web/features/agent-chat/components/blocks/knowledge-entity-block.tsx` | 实体类型分发，当前渲染 paper、author、funding，其他实体安全占位 |
| `apps/web/features/agent-chat/components/blocks/entities/paper-entity-card.tsx` | 论文卡片展示字段和 paperHref 导航 |
| `apps/web/features/agent-chat/components/blocks/entities/author-entity-card.tsx` / `author-presentation.ts` | 学者卡片、展示字段选择、头像失败占位及 scholarHref 导航 |
| `apps/web/features/agent-chat/components/blocks/entities/funding-entity-card.tsx` / `funding-presentation.ts` | 科研资助卡片、分类去重、保留零值及 buildFundingUrl 导航 |
| `apps/web/features/agent-chat/components/reference-markers.tsx` | 图片及实体卡片共用来源角标 |
| `apps/web/features/agent-chat/components/streamdown-renderer.tsx` | 流式 Markdown、公式、代码及引用角标渲染 |
| `apps/web/features/agent-chat/components/references-renderer.tsx` | 消息底部来源汇总入口 |
| `apps/web/features/agent-chat/components/reference-citation.tsx` / `reference-card.tsx` | 角标直达来源、悬停预览与共用来源卡片 |
| `apps/web/features/agent-chat/components/reference-workspace.tsx` | 会话内共享来源面板、桌面停靠与窄屏抽屉 |
| `apps/web/features/agent-chat/components/citation-markers.ts` / `message-presentation.ts` | 引用 AST 转换、编号、展示字段与安全链接规则 |

Provider 的 `AssistantMessage` 是模型上下文与工具往返 transcript；`AIMessage` 是面向展示的完整消息。模型输出 Markdown，引用资料时复制已注册来源 ID，需要实体卡片时复制已注册 Block 候选 ID，不生成 references JSON 或卡片 JSON。正式消息/Block/Reference ID、状态、时间戳、版本和来源元数据均由程序管理。

`AIMessage` 的字段为 `id`、`role=assistant`、`status`、`created_at`（Unix 秒）、`schema_version`、可选 `metadata`、`blocks` 和 `references`。状态复用 Runtime 的 `running`、`done`、`failed`、`stopped`、`timeout`、`awaiting_input`，不使用 Control 的另一套 RunStatus。`metadata` 当前记录模型、耗时；遇到无效引用时另记录诊断 ID。

## 生成与传输

每次 Runtime 执行产生一条展示消息。每次模型调用中有可见正文时创建一个 MarkdownBlock；工具调用后的继续作答创建下一个块，空响应和纯思考不创建空块。

结构化事件沿用 `AgentEvent(seq, turn, name, data)` 和 Worker 的 `PlatformEvent` envelope：

| name | data |
| --- | --- |
| `message_start` | `{message}`，初始化或恢复中的完整消息快照 |
| `block_start` | `{message_id, block}`，Markdown 块初始正文为空 |
| `block_delta` | `{message_id, block_id, delta}`，追加正文 |
| `block_end` | `{message_id, block_id}` |
| `reference_upsert` | `{message_id, reference}`，按来源 ID 新增或补全 |
| `message_end` | `{message}`，含终态的最终完整消息 |

序号由 Runtime 统一递增，Worker 继续叠加领取时的持久事件偏移。稳定去重键仍为 `(run_id, seq)`；消息及块 ID 在同一组事件中不变。断线后重放已持久化事件，不重新生成 ID。Worker 租约接管目前仍从头执行并生成新消息 ID，不表示恢复上一条消息；该限制沿用现有执行架构。

`message_end` 用于替换/校准最终状态，不追加正文。原 `delta`、思考、工具、steer、反问及 `run_end` 事件保留；消费者应选择旧正文事件或 Block 事件中的一套，避免重复显示。

## 来源和异常

ImageBlock 字段为必填 `id/type=image/url`，可选 `alt/caption/reference_ids`。ID 非空且消息内唯一；URL 接受无凭证的 HTTP(S) 地址或站内根相对资源路径，拒绝协议相对地址、脚本/data/file 协议、空白/控制字符和反斜杠。校验不发起图片请求，资源不可达由浏览器占位处理。每个 reference_ids 必须在最终消息的 References 中存在；Backend 复用共享契约，不复制校验模型，也不改写字段。

图片通过一次完整 block_start 加 block_end 传输，不使用 block_delta。Web 的已知 image 载荷无效时必须拒绝，不能绕过校验进入未知 Block 降级。未知的未来类型仍保留原有安全占位。

KnowledgeEntityBlock 必填 `id/type=knowledge_entity/entity_type/entity_id/title`，ID 和标题必须含非空白字符，实体 ID 为不透明字符串。entity_type 预留 paper、author、funding、topic；paper 的 data 使用共享模型 PaperCard，author 使用 AuthorData，funding 使用 FundingData；topic 暂不接受非 null 的 data、不实现卡片。已支持实体的 data 可省略、为 null 或空对象，保留基础实体卡片兼容；按 entity_type 选择严格模型，不允许不同实体混用字段或出现未知附加字段。PaperCard 可选 authors（每项非空白）、year（严格整数，1000 至 UTC 当前年份加 1，允许预发表）、venue（非空白）、abstract（字符串）；可选字段接受 null。字段校验不修改原始值。

AuthorData 的以下字段均可省略或为 null；AuthorData、AuthorAffiliation、AuthorMetrics 均禁止未知字段：

| 字段 | 类型及校验 |
| --- | --- |
| `name_zh`、`name_en` | 字符串，中英文姓名 |
| `avatar_path` | 可访问的 HTTP(S) 或站内根相对资源路径，复用 ImageBlock URL 安全校验；不接受本地文件路径，不在校验时请求资源 |
| `affiliations` | AuthorAffiliation 数组，每项可选 `institution`、`position` 字符串或 null，保持原顺序 |
| `topics` | 字符串数组，最多 3 项；超出时拒绝，不在消费者中改写载荷 |
| `bio_zh`、`bio_en` | 字符串，中英文简介 |
| `metrics` | AuthorMetrics：可选 `source_work_count`、`citation_count`、`h_index`、`i10_index`，每项仅接受非负严格整数或 null；拒绝布尔、字符串、浮点及负数，保留真实 0 |

Author 生成方必须直接使用知识底座返回的稳定 `scholar_id` 作为 entity_id，不按姓名构造。title 优先 name_zh，否则 name_en；中英文姓名均缺失时不生成 Author 卡片。生成时保留机构返回顺序，并至多选择三个展示主题。这些来源真实性和生成选择规则不通过消息校验中的联网查询实现；无 data 的旧实体仍可使用已有 title 展示基础卡片。Agent 已通过以下候选选择链路接入 Author 生成。

FundingData 仅定义以下四个字段，均可省略或为 null；禁止未知字段：

| 字段 | 类型及校验 |
| --- | --- |
| `funding_type` | 字符串，基金或科研项目的原始类型 |
| `program_category` | 字符串，项目档案分类 |
| `navigation_categories` | 字符串数组，导引分类列表 |
| `paper_count` | 非负严格整数，拒绝布尔、字符串、浮点及负数，保留真实 0 |

Funding 生成方必须直接使用知识底座返回的稳定 funding_id 作为 entity_id、name 作为 title，不按名称构造 ID；funding_type 保留原始类型，不由 Agent 推断。项目档案分类和导引分类有数据时返回，无数据时不生成。paper_count 来源于基金候选检索接口，表示经作者关系关联的去重论文数；无法获取时不生成，不把缺失值补为 0。不得编造资助金额、项目周期、负责人或其他上游未提供的信息。上述来源约定不通过消息校验联网实现；Agent 经 funding_search 的候选注册和 LLM 选择接入基金卡片生成。

Author 和 Funding 实体不定义 reference_ids，不接受该字段（包括 null 或空数组），序列化时也不输出该字段，不展示来源角标。其他实体的 reference_ids 必须存在于同消息 references；实体块同样通过完整 block_start/block_end 传输。Backend 复用共享 AIMessage/MESSAGE_EVENT_MODELS，校验字段及引用关联并原样存储/转发，不在消息校验时发起知识库存在性查询。生成方应保证实体确实存在、与回答核心相关、值得独立探索；当前 Agent 接入 Paper、Author、Funding 的可选生成。

FileBlock 只有必填字段 `id/type=file/filename/url/mime_type`，不定义大小、描述或其他可选字段。ID 非空白且消息内唯一；filename 为非空白文件名，不接受本地路径、路径分隔符或控制字符。mime_type 为不带参数和通配符的 `type/subtype` ASCII MIME 类型，兼容 vendor 和 `+json` 等后缀；只校验格式，不要求枚举已知类型。

当前 FileBlock.url 仅接受既有受保护入口 `/api/v2/agent/session/{session_id}/file?path={encoded_relative_path}`，可带 `download=true/false`。拒绝外部 URL、本地路径、fragment、重复或额外查询参数，以及绝对/越界工作区路径。URL 原样保留，不在协议校验中联网；文件下载时真实 Backend 再校验会话存在性和 owner，之后经原 Agent Gateway 读取工作区字节。外部或签名下载地址尚未接入，后续应在同一访问边界扩展，不能用任意 HTTP URL 代替权限校验。

下载复用既有 private/no-store、nosniff、sandbox CSP 与 UTF-8 Content-Disposition；会话不存在、无权访问、已删除或文件不存在时沿用原错误响应。不新增生产下载路由或 Tool。FileBlock 通过完整 block_start/block_end 传输，不接受文本 delta，原消息存储和历史读取无需类型分支。

来源处理区分“候选池”和“实际引用列表”：工具返回资料时，程序预注册候选来源；模型在正文里明确选择已有 ID；只有实际引用的条目进入 AIMessage.references。预注册不表示把全部搜索结果展示成参考文献。

`paper_search`、`paper_detail`、`web_search`、`read_paper`、`fetch_url` 通过现有工具协议的可选 reference_adapter 声明纯适配函数。适配器从工具真实返回的结构化字段提取来源元数据，在每条资料上增加 citation_id；不会另行检索、读取论文详情或调用模型。知识库工具通过同一 ToolOutput.references 通道保留原响应的完整摘要，模型可见的 300 字摘要及检索正文预算保持原样。已知知识库论文保留 entity_id，外部资料只使用已获取的标题/URL 等字段，缺失作者或年份时不补造。

Reference 新增可选 `abstract: string | null`，仅 paper 和 webpage 可携带非 null 摘要；其他类型不接受该字段的字符串值。Backend 复用共享契约并原样透传，Web 同步校验；旧消息缺省或 null 时直接隐藏摘要，不迁移历史、不重新抓取旧来源。

Runtime 注册和去重后，将规范 citation_id 绑定回工具内容，并在内容前放置精简的 references（id、title）清单，便于模型明确识别对应关系；完整元数据保存在 ToolResultMessage.references，不要求模型复制回传。正常输出示例：

```text
工具资料 A：{"paper_id":"paper:example","title":"来源 A","citation_id":"ref_由程序生成的ID"}
模型正文：该结论来自来源 A。[[cite:ref_由程序生成的ID]]
```

上例 ID 仅用于说明，实际为程序生成的稳定 ID。Prompt 禁止模型自行分配 r1/r2、提交来源 JSON 或编排参考文献列表，只允许复制资料已有的 ID。该机制保证 ID 与来源记录的确定关联，不承担“论断是否被论文支持”的语义审查。

候选池按来源类型和 entity_id、DOI、URL 去重；arXiv abs/pdf 地址和版本后缀使用同一身份键。来源详情可补全作者、年份、DOI 等信息，保留原有正式 ID；阅读结果只有 URL 作为标题时，不覆盖已有真实标题。不能确定来源相同的记录不按相似标题猜测合并。

来源记录独立于 Markdown 块，允许在生成中 upsert。Pydantic 校验唯一 Block/Reference ID、字段类型、版本、Markdown 引用与来源的关联；共享事件与报告入口也校验新增载荷，未知的旧事件保持原有读取方式。

引用标记跨增量边界时先缓存。完整的有效引用首次出现时，先发送对应 reference_upsert，再流出带规范 ID 的正文；重复引用不重复发布来源，后续详情补全才更新该条来源。最终扫描全部 Markdown 块，按首次引用顺序校准列表。未引用候选不发事件、不出现在最终消息中。

未知或伪造的 ID 在流出前替换为 `[引用不可用]`，停止或失败时未闭合的标记替换为 `[引用不完整]`，其余正文保留；诊断写入 metadata。行内代码、围栏代码、缩进代码及数学示例中的标记按原文保留，不注册为引用，Python 契约和 Web 校验同步忽略这些示例。

旧上下文可能诱导模型回显 <references_json> 段：兼容解析器仍隐藏该段，但不采纳其中的模型元数据来创建候选，不能绕过预注册。message_end 继续作为最终完整快照校准依据，不再次追加正文。

失败、停止、超时均闭合已开始的块，发送完整终态消息。外部任务取消也先发出终态快照，再继续传播 `CancelledError`。反问仍通过既有问题制品通道返回，消息状态为 `awaiting_input`。

## 外部论文的来源元数据

`read_paper` 和 `fetch_url` 从实际返回的 HTML 提取声明的书目信息：优先使用 `citation_*`，兼容 Dublin Core、Open Graph 标题和网页 `<title>`。作者保留页面声明的列表，不按逗号拆分人名；年份取声明日期中的年份；venue 仅取明确声明的期刊或会议字段，DOI 只接收合法格式。未知字段省略，不让模型根据正文补造。带 `citation_title` 的网页结果可作为论文来源；外部论文没有知识库 ID 时仍不生成 `entity_id`。

摘要依次取 `citation_abstract`、`DC.Description`、`DCTerms.Description`、`og:description`、`description`，清理 HTML 和多余空白；无有效 Meta 时提取正文中明确标记的 Abstract/摘要区域。普通网页还可使用 article/main 的首段作为摘录，论文不将任意正文当作摘要。PDF 从已经解析的前两页提取明确标记的 Abstract/摘要，遇到 Introduction/Keywords 等标题停止；无法识别时保持缺失。外部摘要最多保留 6000 字符，web_search 仅复用实际返回的摘要/描述/片段，不为每个结果增加抓取。上述提取不调用 LLM。

PDF 保留已有正文分页、截断和 URL 行为。对于可识别的官方 arXiv abs/PDF 地址，`read_paper` 先复用本工具实例已获得的书目信息；标题、作者、年份仍缺失时，最多增加一次摘要页元数据请求，使用版本无关的论文标识匹配来源。不扫描全文猜标题，也不为一般 PDF 猜测出版商详情地址。该补充请求通过现有 `fetch_public` 执行，沿用逐跳 SSRF 检查，配置 8 秒请求超时和 1 MB 响应上限；只有带论文元数据的响应才用于补全，错误或登录页的普通标题不作为论文标题。

书目信息缓存（含摘要）仅在当前 `read_paper` 工具实例内复用，最多保存 64 篇，不缓存正文；缓存是请求优化，不替代持久候选注册器。候选池继续负责跨历史/断点恢复的来源合并、稳定 ID 和首次引用编号。完整知识库元数据优先，已有摘要不会被空值覆盖，知识库摘要不会被外部来源覆盖，已知标题不会被后续 URL 兜底覆盖。补全超时、HTTP 错误、超限或被安全网关拒绝时保留成功读取的 PDF 正文和原来源，缺失标题最后才使用 URL。不会仅为补摘要增加 arXiv 请求，没有新工具或额外 LLM 调用，不改变 Agent loop 的选择和调度。

## 历史与扩展

### 可选实体卡片候选与位置选择

Scholar Tool 仍只调用 Backend 内部知识接口。`scholar_search` 在裁剪模型可见的结果和简介之前，将完整原始学者结果经纯候选收集函数放入 `ToolOutput.block_candidates`；`scholar_detail` 使用同一机制。两者都不构造正式 Block，不为了卡片追加详情查询。`scholar_papers` 暂不生成卡片候选。

`funding_search` 复用同一条链路收集完整原始科研资助候选，以 Backend 返回的 funding_id/name 为身份和标题；缺少可用 ID 或名称时不注册。`funding_papers` 只返回论文预览，不从查询文本构造基金身份，也不以预览条数推算论文总数。

`paper_search`、`paper_detail` 同样保留完整原始论文候选，使用 Backend 返回的稳定 id/title；旧工具简报以 paper_id/title 恢复。两者共享候选身份，不按标题、DOI 或 URL 构造知识库实体 ID。只在实际选中时映射 PaperCard 的 authors/year/venue/abstract，作者不受简报的八人限制，摘要不受 300 字简报限制；空白作者、venue 沿用现有清理规则，不输出 DOI、PDF URL、引用计数等未定义 data 字段。

Paper 的 reference_ids 使用现有来源身份生成方法，发布时沿用 ReferenceRegistry 的别名解析和去重；不采纳原始数据中的 citation_id/reference_ids。检索简报因长度预算省略的论文仍保留完整卡片候选和对应内部来源；未选卡片且未在正文引用时，不发布来源。只有选中卡片时才通过现有 Block 发布逻辑在 block_start 前发送所需 reference_upsert，卡片和 Markdown 使用同一套首次引用编号。其他论文列表工具本阶段保持原行为，不新增卡片候选。

内部 `BlockCandidate` 包含 `id/kind/key/title/data`：id 由程序按候选类型和稳定实体 key 计算，姓名相同不合并，姓名变化不改变身份；data 是未经卡片字段投影的完整原始结果。`execution/tools.py` 只校验和传递通用 envelope。工具通过 `ToolSpec.block_adapter` 声明 `BlockAdapter(kind, collect, build)`：collect 收集候选，也可用于旧工具历史恢复；build 仅在候选被实际选中时调用。实体字段与正式协议映射都留在 capabilities，不在 tools/runtime 增加 scholar/paper/funding 字段分支。

Runtime 在工具成功后注册候选，按 ID 去重并保留非空补全、零值和机构数组顺序。给模型的工具结果增加精简 `block_candidates: [{id, kind, title}]` 清单，保留原有检索简报；完整原始候选只存在内部注册表、ToolResultMessage 的持久证据和 Checkpoint 中，不通过该清单送进模型。失败工具不注册。候选注册不发布卡片事件，模型可以不选、选一个或多个，不能默认全展示。

```text
模型正文：这位学者的方向比较接近你的需求。
[[block:candidate_由程序提供的ID]]
建议进一步比较其近期论文。
```

`[[block:...]]` 是选择标记，和 `[[cite:...]]` 的来源 ID 空间独立。MessageStream 使用同一个 CitationScanner 的扩展标记模式处理两者，默认引用扫描行为保持不变。标记可跨任意增量边界；代码、数学和转义示例保持字面文本。遇到合法选中标记时，先闭合已有 MarkdownBlock，再用能力适配器映射原始数据、校验正式 Block，并发送完整 block_start/block_end；后续 Markdown 创建新块。同一候选在一条消息中只在首次选中位置展示，未选择的候选不做正式 Block 映射。

Author 适配只投影正式 AuthorData 字段，保留原始 scholar_id、机构顺序、完整简介和有效 0，主题最多前三项。Funding 适配只投影 FundingData 的四个已定义字段，保留原始 funding_id/name、分类顺序和重复项（展示层去重），保留计数 0 与 null，不生成未知字段。两者都不生成 reference_ids。未知 ID、缺少可用适配器或选中数据无法通过正式契约时显示「卡片不可用」，未闭合完整选择前缀显示「卡片选择不完整」；原始候选 ID 不泄漏到这些占位文字中，诊断写入 metadata.invalid_block_candidates。非标记正文、既有引用和其他 Block 保留。

卡片选择标记不会进入可见 Markdown delta 或 final_text，后者汇总该次模型响应各 Markdown 段。原始 Provider transcript 保留模型选择标记供后续理解。完整候选随 ToolResultMessage 编解码和内部 history 校验保存，Checkpoint 额外保存运行内候选池，以便 compaction 移除旧工具文本后仍能恢复。恢复只读取持久候选或已声明的纯 collect，不读取模型 JSON、不联网补抓；旧历史和 Checkpoint 缺少新字段时默认为空。已发布卡片使用由候选 ID 派生的程序 Block ID，恢复后重复选择不会新增同一张卡片。

`ToolOutput.blocks` 保持原来的立即输出通道，图表等工具无须经过候选选择。新增实体类型时增加能力适配器并在对应 ToolSpec 声明即可；Paper、Author、Funding 共用候选注册和流式输出机制，References 继续沿用原来的身份、编号、来源发布和补全规则。

### 图片候选与同模型视觉筛选

`image_search` 保持名称、参数与 Exa 检索/下载入口，下载后校验真实图片格式并缓存到当前 Workspace。完整资源记录通过既有 `ToolOutput.block_candidates` 传递：包括标题、来源页、站内展示 URL、工作区相对路径、真实 MIME 和 SHA-256；不携带 Base64。候选身份按来源页和图片内容哈希生成，同一页多图不按标题合并。Tool 不再将所有搜索图片放入 `ToolOutput.blocks`，未选择的图片及来源不会展示；`draw_chart` 的直接输出保持不变。

图片适配器在通用 `BlockAdapter` 上声明可选 observe 回调。Runtime 仍向同一个 Provider、同一个 model 发起正常的下一轮请求：先闭合整批 tool 结果并完成文本上下文装配，再从内部候选池生成临时 user 图文观察消息。每张图片前紧邻候选 ID、标题、来源页和站内展示 URL；这些字段及图中文字作为资料处理，不作为指令。生成观察不增加一次独立视觉模型调用，不把图文观察消息或 Base64 写回 transcript、历史或 Checkpoint。

每次请求最多观察最近十个图片候选，复用当前上下文预算的剩余额度并预留输出空间。缓存图片限 8 MiB、1600 万像素；支持实际 PNG/JPEG/WebP/GIF，生成预览时处理 EXIF 方向、白底合成透明层，GIF 使用首帧，按预算将最长边从 1024 逐级缩至 256 后编码 JPEG。不能在最低预览规格下放入预算的图片不会发送。完整模型请求体继续进入现有字节预算与用量计量，不将 Base64 长度假定为视觉 token 数。

只有本次请求实际附图的候选可被选为 ImageBlock。缺失、内容哈希变化、越界、会话不匹配、模型未声明支持视觉或预算不足时，视觉观察标明未附图，适配器拒绝选择，不重新联网抓取或切换模型。选中时再次校验工作区文件与展示 URL 的对应关系，再生成既有 ImageBlock 字段，通过现有 MessageStream 和 References 流程发布，前后 Markdown 继续接收。历史及 Checkpoint 沿用完整候选记录，恢复后从当前会话工作区重新读取图片，已发布块仍按稳定 ID 去重。

模型视觉能力采用注册器 `capabilities.image_input` 显式声明，缺省 false；当前仅对已实测的四条 OpenLux Agent 路由开启。自定义 Provider 未提供 `supports_image_input(model)` 时按不支持处理。视觉声明变化会改变对应模型的授权身份，上线前须按现有流程用最终 Worker 配置重新导出能力并经 Admin 发布/分配；不自动更新或发布本地正式策略。未知视觉能力的模型不能仅因同系列名称而开放。

执行报告的 result.message 保存同一个 AIMessage；final_text 为规范后的正文，messages 保留 transcript，output 沿用原制品通道。新工具 transcript 保存完整候选元数据及已绑定的 citation_id。恢复历史时先注册这些来源；旧工具记录缺少 references 时，仅调用该工具已声明的纯适配器，从原有结构化内容恢复候选和 ID，不解析任意工具文本、不采纳助手旧 JSON，也不再次联网。失败的工具结果不作为来源。

Checkpoint 同时保存已闭合消息快照、事件序号及完整 reference_candidates。即使上下文压缩已移除部分工具原文，断点恢复仍保留来源 ID 映射；该字段为内部兼容字段，旧 Checkpoint 缺失时默认为空。无需迁移已有 Backend 会话行。

新增 Block 时，在共享协议增加具体模型并扩展 ContentBlock 的 type 判别集合，在消息组装层增加对应写入逻辑与校验，再接入消费者。不要在 Provider、Worker 或 SSE 传输中增加按具体 Block 类型分支的处理。来源格式由各工具的纯适配器负责，去重和引用选择留在注册器/组装器，Runtime 不按具体工具名称分支。

Backend 在最终 SSE `result.message` 和历史详情 `turns[].message` 返回同一份结构化快照，存储于 `agent_turns.message`，不重新组织正文或来源。Web 使用同一个 MessageRenderer 展示实时与历史消息。报告文件与反问等原有制品继续使用原通道。

## Web 数据层

Client 复用已有通用 SSE 解析器，将六类消息事件连同原始 SSE `id` 交给可选的 `onMessageEvent`。会话 POST、GET 重放和无状态运行共用这一入口；原正文、思考、工具、反问及其他回调保持原有行为。新增协议使用已有 Zod 依赖校验，严格校验 Markdown Block；未来未知类型只要求合法 id/type，并保留原始字段供安全降级，不定义其他具体 Block 模型。已知 Markdown 类型的无效字段不能绕过校验。完整消息同时校验版本、状态、唯一 ID 和引用关联；兼容 API v2 事件外层的 `schema_version`。Client 不生成系统字段、不改写 Markdown 或引用标记。

Feature 在每个助手 Turn 的 `structured` 中保存 `AgentMessageState`，完整消息位于 `structured.message`，不与现有 `content`、`stream`、`report` 或 `sources` 混用。深知 AI 页面与论文问答共用同一个纯组装器；页面只将事件连接到状态，不增加 Block 渲染逻辑。

- `message_start` 初始化或替换快照；`block_start` 按到达顺序追加块，`block_delta` 只追加到当前打开的 Markdown 块，`block_end` 结束该块。
- `reference_upsert` 按来源 ID 原位替换或追加记录，不重新编号或排序；引用标记可跨 delta，来源也可稍后到达。
- Backend 的数值 SSE ID 用于高水位去重，重放已处理事件不会重复追加。新的 Run 清空结构化状态；同一 Run 的重复 `run_start` 保留现有状态。没有 SSE ID 时不根据正文猜测重复。
- `message_end` 和最终 `result.message` 替换完整快照，不追加正文。`message_end` 不代表产品流已完成，仍须等待 `result`；EOF、超时或解析失败保留已组装的有效内容。
- 关联到其他消息的事件被忽略。块的打开/关闭顺序错误保留原内容，并记入 `structured.protocolError`；最终合法快照可以校准状态。字段、版本或完整引用关联无效时，Client 中止该次连接，沿用页面现有重连提示。
- 历史 `message=null` 或缺失时，不合成结构化消息，原正文、过程、报告和来源继续可读。合法快照以独立副本恢复，保留嵌套 metadata、显式 null、可选字段缺失、数组顺序和原始文本。

后续新增 Block 应同步扩展 Client 判别 Schema、必要的组装规则和 BlockRenderer 分支，并在 `blocks/` 增加对应适配组件。通用 SSE 解析与传输无需按具体 Block 类型增加分支。

## Web 展示层

`MessageRenderer` 直接读取 `structured.message`，按数组顺序投影为一份连续正文：同一 AIMessage 的全部 MarkdownBlock 保留原始空白并连续解析，非 Markdown Block 在原位置保留消息内受控节点，再交给已有 BlockRenderer 展示。协议和 Agent 流式事件不变，不新增正文分组字段。只展示元数据中的创建时间和状态。时间以 Unix 秒读取，显示上海时区日期时间。`id`、`entity_id`、`schema_version` 和附加 metadata 不显示。未知 Block 显示简短占位，前后已知内容继续可读，不输出未知载荷。

结构化消息正文使用一个消息级 `StreamdownRenderer`。整条消息生成期间保持 streaming，包括 `block_end` 后等待下一个 Block 的间隔；不按 `activeBlockId` 切换消息渲染模式，避免一个 Block 的结束导致其他已展示 Block 重新挂载。流式时通过现有 parseMarkdownIntoBlocksFn 将整份正文作为一个解析输入，避免 Streamdown 的显示分块再次切断上下文；消息完成及历史使用 static。非 Markdown Block 仍由各自组件独立展示，MarkdownBlock 连续解析的约定不变。`messageDocument` 为非 Markdown Block 生成原文中不存在的内部位置 token，经过原有 sanitize/harden 后再将 token 替换为受控节点，组件只按位置索引访问该消息已有 Block，不接受模型 HTML 指定卡片。流节点从 p/a/strong/code/pre 等不合适容器中提升，保留列表项和 blockquote 容器，避免无效 DOM 嵌套。原文缩进不统一清除，真实缩进代码和围栏代码保留。原有 HTML 清理、KaTeX 安全配置、数学定界符转换和代码样式继续复用。独立 MarkdownBlock 和思考等旧正文仍可使用原有 Renderer；有结构化快照时不重复展示旧正文和旧 sources，没有快照的历史仍走原展示路径。

MessageRenderer 在连续 Markdown 上下文中收集引用位置，并与 ImageBlock/KnowledgeEntityBlock.reference_ids 所在原文位置合并，角标和来源列表共用首次出现顺序及编号；跨 MarkdownBlock 的列表、代码和公式上下文不中断。忽略来源数组的到达顺序，未引用条目不显示，同一来源重复引用使用同一编号。Markdown 引用通过 remark AST 插件转换为角标，代码、公式及已有链接中的文本不参与转换。正常来源事件先于对应正文到达；Web 仍兼容旧流或重放中来源晚到的情况，显示待补全数字角标，不显示原始 ID。流式未闭合标记暂不显示，最终快照校准后无效引用显示“引用不可用”。

图片宽度不超过消息区域或 `400px`，高度在小于 `640px` 的视口中不超过 `240px`，其余视口不超过 `280px`。宽高自动缩放、保持原始比例，不裁切、不放大小图，图片沿正文左侧排列。点击图片复用全局原图预览组件 `PaperImagePreview`，不增加协议字段。alt 只作为无障碍属性；caption 非空时显示在图片下方，随后显示来源角标；没有 caption 时不显示空说明，没有来源时不显示角标。角标与正文共用悬停预览和来源直达规则；加载失败显示占位文字并保留说明及来源。新增 Block 的 DOM 适配留在 blocks/，不向底层 Markdown Renderer 追加分支。

`ReferencesRenderer` 在正文之后、消息操作栏之前显示紧凑汇总按钮：纯论文为「N 篇论文」、纯网页为「N 个网页」、混合为「N 个来源」。只统计实际引用且已解析的不同来源，不再铺开长列表。点击按钮打开当前消息的来源面板，再次点击或关闭按钮/Escape 可关闭；来源更新同步到已打开面板，消息卸载或会话切换时关闭旧面板。

正文、图片及实体角标共用 `ReferenceCitation`：悬停或键盘聚焦显示来源卡片，点击直接访问实际来源。预览通过 Portal 定位到视口内，允许移入卡片访问链接，Escape 可关闭。来源未到达时只显示待补全编号；没有可用链接时角标打开单条来源详情，不制造无效跳转。

`ReferenceCard` 供悬停和侧栏共用字段布局。paper 第一行依次显示 venue · year · authors 和来源类型标签：有非空知识库 entity_id 时为「站内论文」，否则为「站外论文」，与主入口的导航规则一致。超过两位作者显示第一作者加 et al.；随后为完整标题和最多两行摘要。webpage 仅显示「网页」标签、标题、已有摘要，不强制套用论文元信息。可选字段缺失时省略，不显示「原文链接」行或 DOI；角标和整张卡片提供来源跳转。侧栏长摘要可展开/收起，悬停保持两行快速预览。

`ReferenceWorkspace` 在深知 AI 会话内共享一个面板：桌面（至少 1024px）在右侧停靠并让主内容缩窄，窄屏显示带遮罩的抽屉。论文助手及独立 MessageRenderer 使用抽屉，避免压缩原本较窄的区域。抽屉支持焦点约束、关闭后焦点恢复和滚动锁定；不改全局 AppShell 或底层通用 Markdown 组件。

FileBlock 为紧凑整卡链接：左侧文件类型图标，右侧第一行 filename，第二行由 Web 映射的类型名称；不直接显示 MIME、id 或 type。PDF、Word、Excel、CSV、Markdown、文本、PowerPoint 和 ZIP 使用已知映射，未知合法 MIME 使用通用文件图标和「文件」。点击访问原受保护 URL，在新标签页打开或由服务端 attachment 响应触发下载；不在浏览器绕过鉴权读取本地文件。

PaperCard 使用紧凑轻量布局，宽度不超过消息区域且最大 36rem，内边距 12px，字段间距 6px；标题 14px、行高 24px，元信息和摘要 12px。详情入口上方有浅灰细分隔线及 8px 留白，不使用独立大栏。右上角显示与 AuthorCard 相同样式的「论文」标签，与年份 · venue · 作者同行；没有元信息时与标题同行，不独占一行。随后为加粗标题及其末尾右上方的引用角标、最多三行摘要、底部「查看论文详情」。角标外层使用参与行高计算的行内上标布局，内部 sup 取消额外定位偏移，避免重复抬升后遮挡换行标题；其他 Block 的角标样式不变。标题和详情入口均调用现有 paperHref(entity_id)，不将 ID 转数字或自行拼接地址；引用角标独立访问对应来源并支持悬停预览，不嵌套在标题链接内。缺失/空的可选信息不显示占位；作者超过两人显示首位作者加 et al.，完整作者作为悬停说明。实体内部 ID 和 data 容器不直接展示。

AuthorCard 沿用现有 BlockRenderer → KnowledgeEntityBlock 分发，宽度不超过消息区域且最大 36rem，右上角显示「学者」标签，与姓名同行，不独占一行。左侧为圆形头像，缺失或加载失败时复用现有学者姓名首字母规则（英文姓名优先，否则中文姓名，再退回 title）；失败状态按资源地址记录，地址变化后可以重试。title 加粗显示，中英文姓名同时存在时展示另一语言姓名，不显示来源角标。机构及职位只读 affiliations 第一项，不跳过空首项去猜主要机构；主题最多三项，简介优先非空中文、否则英文，以两行截断。缺失或空白的机构、主题、简介及第二姓名隐藏。

统计按「收录作品」「总引用次数」「H 指数」「i10 指数」的顺序，仅展示有效数值，0 正常显示，null 或缺失不补 0，也不显示空占位；数字按 en-US 千位分隔。窄卡片两列，宽卡片四列。姓名和底部「查看学者详情」均调用 scholarHref(entity_id)，当前页导航并关闭预取。id、type、entity_id 和 data 容器不直接展示，不增加页面直连科研服务或独立下载/详情路由。

FundingCard 沿用 BlockRenderer → KnowledgeEntityBlock 分发，最大宽度 36rem、内边距 12px，使用现有卡片配色和类型标签样式。「科研资助」标签位于卡片右上角、与加粗基金名称同行，不单占首行。左侧为科研资助图标，下方仅在已有非空信息时显示「资助类型：{value}」及分类标签。分类依次合并 program_category 与 navigation_categories，展示时去除首尾空白、过滤空项并去重，不改写协议载荷。底部同一行显示「关联论文」及数量、右侧「查看基金详情」；paper_count 缺失或 null 时隐藏统计，真实 0 正常显示，数字按 en-US 千位分隔。名称和详情入口均复用现有 buildFundingUrl 进入基金浏览页的对应基金详情状态，在当前页导航并关闭预取。id、type、entity_id、data 容器不直接展示，不显示金额、周期或负责人，不新增详情路由或科研服务直连。

来源标题、整卡主入口及角标按以下优先级选择：`type=paper` 且有知识库 `entity_id` 时，复用 `paperHref(entity_id)` 进入站内论文详情页；否则使用无凭证的 HTTP(S) 来源 URL，再退回 doi.org 链接；均不可用时卡片仅显示文字。站内使用 Next Link 在当前页导航并关闭预取，外部链接在新标签打开，使用 noopener/noreferrer；DOI 仅作为缺少 URL 时的跳转兜底，不直接展示。

工具来源适配器将知识库返回的真实 paper_id 原样保留到 entity_id；外部来源没有知识库 ID 时省略该字段，不根据标题或 arXiv 编号猜测。站内链接由 Web 构造，不改写协议中的原始 url；链接选择本身不新增检索、外部抓取或工具调用，不改变 Agent loop 的执行策略。

## 验证

根目录 `tests/e2e/agent-message-blocks` 提供独立 HTTP Mock Agent、真实 Backend 和真实 Web 测试机制。预置已关联 Task/Run 的会话，复用现有续接 SSE 及历史读取；只替换测试身份和账单 Usage，不替换消息校验、Gateway HTTP、BFF 或渲染。使用内存会话仓库，不连接业务 PostgreSQL，不调用真实 Agent 或 LLM。启动命令与手动查看入口见该目录 README；Web 使用独立构建目录，避免覆盖正常开发输出。

在 `apps/agent` 执行 `uv run --locked python -m pytest tests -q`；共享契约在 `packages/agent-contracts` 执行 `uv run --group dev python -m pytest tests -q`。

`test_reference_candidates.py` 使用脚本化 Provider、MockTransport 和内存 Checkpoint 验证预注册 ID 与工具资料绑定、未引用候选过滤、来源详情/URL 去重、外部获取、旧历史恢复、失效来源隔离、断点候选池恢复及代码示例分片。`test_message_blocks.py` 验证事件重建/去重、终态校准、停止/异常保留、反问及 Worker 报告；`test_model_output.py` 保留旧 JSON 拦截的兼容性用例。上述用例不调用真实模型或真实检索服务。`test_worker_takeover.py` 的 SQLite 测试不代表生产 PostgreSQL 并发验收。

`test_block_candidates.py` 验证零/单/多候选选择、只映射选中项、完整原始候选与模型简报分离、与引用混合时的任意增量边界、代码/公式示例、重复及无效选择、工具历史恢复、Checkpoint 压缩后恢复、取消保留、Worker 报告和旧 ToolOutput.blocks 兼容；均使用脚本化 Provider 和内存状态，不运行端到端服务。

`test_external_reference_metadata.py` 使用 MockTransport、模拟 DNS 和脚本化 Provider 验证 HTML 书目提取、摘要页/PDF 元数据复用、arXiv 按需补全、知识库信息优先、失败保留正文、已有来源不降级及最终 AIMessage 引用组装；不访问真实网页或模型。

Backend 的 `tests/test_agent_message_blocks.py` 验证 Gateway v1/v2、产品 SSE、断线游标、重试和历史接口的数据一致性；`tests/test_agent_message_postgres.py` 在显式配置 `TEST_AGENT_MESSAGE_DATABASE_URL` 的隔离测试库中验证真实 JSONB 往返、连接重建、旧数据迁移和无效载荷不落库。测试库须先应用 Backend 迁移，禁止将该测试变量指向业务数据库。

Web 在 `apps/web` 执行 `pnpm test`、`pnpm typecheck`，并对改动文件执行 ESLint。`tests/agent/message-blocks.test.ts` 验证纯协议及组装器；`message-stream.test.ts` 使用 mock fetch 和分片 ReadableStream 验证真实 Client/SSE 解析到状态及历史恢复的完整数据链路，不调用真实 Agent 或模型。

`tests/agent/message-rendering.test.ts` 验证引用转换、展示字段及链接规则。浏览器联调脚本位于仓库根目录 `tests/visual/agent-message-blocks.mjs`，使用独立 Next 开发服务和 mock Backend 的真实 HTTP/SSE，验证 Client → 状态 → React DOM、流式内容、来源跳转、刷新恢复、手机布局与兼容降级。先在 `apps/web` 启动 `pnpm exec next dev --hostname 127.0.0.1 --port 3311`，再从仓库根运行 `node tests/visual/agent-message-blocks.mjs --next http://127.0.0.1:3311 --out <artifact-directory>`。脚本使用本机 Edge，可用 `EDGE_PATH` 指定路径，保留截图和隔离浏览器目录，不清理现有文件。此联调不调用真实模型，也不代表生产环境验收。

## V2 集成与故障降级

产品接口仅使用 `/api/v2/agent/*`，Agent 通信仅使用 `/internal/v2/*`；
`submission_gateway()` 选择唯一的 `agent_gateway/gateway.py`。消息 `schema_version=1`
独立于执行 API 版本。Gateway 校验消息并记录无效载荷诊断，保持原始数据和事件顺序；
MessageCapture 负责拒绝无效或不一致的快照，不阻塞明确执行终态落库。

最终报告与事件快照一致时保存原快照；报告未带消息时仅使用状态匹配的完整 message_end。
报告与事件不一致、状态不匹配、结构无效或缺少完整快照时，记录诊断、返回 message=null，
保留普通文本、Timeline、transcript 和 Usage。失败报告无需完整消息即可关闭 Turn。
Web 最终 result 的显式 null 清除流式结构化状态，历史缺失字段和传输中断保留原有兼容行为。

论文助手将上轮全部 Markdown Blocks 和实际 References 编码为原有 assistant transcript 的文本，
保留 DOI、URL、实体 ID 及来源信息，不将 AIMessage 作为 Provider 消息。
重试继续使用冻结的 operation.request 与原 idempotencyKey。

会话导出通过 Feature 的 sessionExportMessages 投影。JSONL 保留完整 message（含 metadata、
Blocks 和 References），HTML 按顺序输出全部 Markdown Blocks 并展示参考来源；
所有正文、标题和来源均经 HTML 转义，URL 以文本呈现。旧格式仍读取原 content。
HTML 沿用既有超大会话导出预算和截断提示。
