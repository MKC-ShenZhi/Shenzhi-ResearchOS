# 外部论文 References 元数据补全（2026-12-03）

## 行为

References 继续由工具真实结果预注册、由 Agent 按实际引用组装。网页读取提取声明的标题、作者、日期、期刊/会议与 DOI；arXiv PDF 缺少关键书目信息时按需读取摘要页补全。未知字段省略，最后才用 URL 兜底标题。已获取的书目信息在当前阅读工具实例内有界复用，原候选注册器继续负责历史、断点与最终消息中的来源合并。

## 文件目的

以下路径相对于仓库根目录。

| 文件 | 目的 |
| --- | --- |
| `apps/agent/src/agent_app/capabilities/html.py` | 共用 HTML 元数据提取：citation/Dublin Core/页面标题，限定来源字段并过滤无效年份、DOI。 |
| `apps/agent/src/agent_app/capabilities/fetch_url.py` | 将已抓取网页的书目信息交给既有来源适配，不新增该工具的网络请求。 |
| `apps/agent/src/agent_app/capabilities/read_paper.py` | HTML 元数据提取、arXiv PDF 按需补全、最多 64 篇书目信息缓存；失败保留 PDF 正文，知识库空字段不覆盖有效补全结果。 |
| `apps/agent/src/agent_app/capabilities/reference_adapters.py` | 将明确声明论文元数据的 HTML 结果识别为 paper，继续使用现有 Reference 字段。 |
| `apps/agent/src/agent_app/integrations/paper_resource/agent_sources.py` | 严格识别官方 arXiv abs/PDF 地址，构造版本无关的摘要页元数据地址，兼容旧式 ID。 |
| `apps/agent/tests/unit/test_external_reference_metadata.py` | 新增完全 mock 的提取、复用、补全失败、知识库优先及最终 AIMessage 组装验证。 |
| `docs/agent/message-blocks.md` | 更新当前有效的外部元数据来源、请求限制、缓存和降级约定。 |
| 本文件 | 记录本轮范围、文件用途和验证结果。 |

## 验证

目标测试：`test_external_reference_metadata.py`、`test_reference_candidates.py`、`test_agent_read_paper.py`、`test_message_blocks.py`、`test_agent_knowledge_tools.py`。

结果：**50 passed，22 subtests passed**。HTTP 使用 MockTransport，域名解析使用模拟结果，模型使用 FakeProvider；没有真实联网或模型调用。

覆盖摘要页→PDF 复用且不重复获取摘要；直接 PDF→一次摘要补全→重复 PDF 复用；完整知识库信息不额外请求摘要；知识库空字段保留外部补全；补全超时、HTTP 错误、超限、私网重定向与无论文元数据时仍保留正文；一般 PDF 不猜测摘要地址；同一来源最终只有一个引用记录。

## 边界与交付

- 摘要补全仅自动支持可识别的官方 arXiv URL；其他网站使用已读取页面声明的元数据及 PDF 已有标题，不猜测外部地址或书目字段。
- 补全请求沿用公共抓取安全网关，8 秒请求超时、1 MB 响应上限；失败不影响 PDF 正文读取。
- 没有新增工具、模型调用、依赖、协议字段或数据库迁移；没有改 Agent loop、Web 渲染或 Docker 配置；旧历史消息不会因此自动改写。
- 没有重启服务或提交代码。生效需要让执行 Worker 重新加载代码。
- Git HEAD 保持 `5215276dbe4aff25dd9b2673f68b8818e1e92c73`；未切换或改动指针，保留用户原有的 Web 锁文件改动与两个 Docker JSON 文件。
