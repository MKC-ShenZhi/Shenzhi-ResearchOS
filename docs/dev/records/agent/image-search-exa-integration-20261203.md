# image_search 独立真实 API 集成测试（2026-12-03）

## 范围与文件

直接创建 `image_search_tool(workspace_root=tmp_path, session_id=...)`，校验参数后调用工具的 `execute`。不启动 Agent Runtime、API、Worker 或 LLM，不使用模拟 HTTP 响应，不修改 Tool 注册或现有工具行为。

| 文件 | 目的 |
| --- | --- |
| `apps/agent/tests/integration/test_image_search_exa.py` | 固定查询、数量 2 的真实 Exa 检索；观察原始图片字段、下载结果；校验返回 JSON 与临时工作区文件。 |
| `apps/agent/pyproject.toml` | 注册 integration 标记并默认排除，普通测试不自动调用真实图片检索。 |
| `apps/agent/README.md` | 说明显式执行命令、Key 缺失跳过、故障分类与测试边界。 |
| `apps/agent/src/agent_app/integrations/web_search/exa_images.py` | 修正 extras 请求参数，补齐图片字段/字符串解析与 URL 去重，下载设置程序 User-Agent。 |
| `apps/agent/src/agent_app/capabilities/chart_tools.py` | 区分搜索无图片链接与下载/缓存失败；Tool 注册和调用方式保持不变。 |
| `apps/agent/tests/unit/test_exa_images.py` | mock 验证请求体、兼容解析、去重、实际工具落盘与失败分类。 |
| 本文件 | 记录实测证据及未能验证的环节。 |

## 执行与结果（修复前）

从已有本地 `infra/docker/env/agent.env` 向测试子进程加载真实 Key，没有输出或保存 Key。第一次执行在客户端初始化时因继承的 SOCKS ALL_PROXY 缺少 socksio 而失败，尚未发送 Exa 请求；随后仅在测试子进程移除 ALL_PROXY，保留现有 HTTP/HTTPS 代理，未安装依赖或修改机器配置。

实际发出的请求由原工具构造：查询 `Transformer architecture diagram`，`numResults=2`，`contents.richImageLinks=true`。

真实结果：

```json
{"exa_http_status":200,"results":2,"richImageLinks":0,"imageLinks":0,"extras.richImageLinks":0,"raw_image_urls":0,"download_attempts":0,"download_successes":0}
```

集成测试以 **NO_IMAGE_LINKS** 失败：本次 Exa 搜索成功返回两条结果，但预期字段中没有可用图片 URL，工具没有进入下载阶段。这不是图片下载失败，也不能据此声称所有 Exa 查询都无法返回图片。

由于没有图片 URL，本次实测无法验证真实下载、缓存与最终成功响应的 image_url/source_url/markdown；测试中已实现这些成功路径断言，没有将未走到的环节报告为通过。

另行验证：

- 未配置 `EXA_API_KEY`：1 skipped，原因明确。
- 配置 Key 但不显式指定 integration：该测试被默认排除（1 deselected），不产生 API 请求。
- 现有 `test_agent_fast_search.py` 与 `test_web_search_provider.py`：7 passed，9 subtests passed。

## 修复与真实复测

直接对照同一查询的真实响应后发现两处适配缺陷：请求把 richImageLinks 放在 contents 直属字段，而应放在 contents.extras 并指定数量；解析器漏掉代表图片 image、extras.imageLinks 以及字符串形式链接。已有请求虽然返回 HTTP 200，但代表图片没有被程序读取，不能解释为 Exa 完全不提供图片。

修正后观察到 extras.richImageLinks 和 extras.imageLinks 各 4 条，以及 1 条代表图片；这些观测计数包含同一 URL 在不同字段中重复出现。工具统一解析并按 URL 去重，最终最多下载两张。

第一次修复后复测已得到链接，但下载失败。检查真实源站响应发现 Wikimedia 返回 HTTP 403，正文明确要求设置 User-Agent。给下载客户端增加明确的 ShenZhi 程序标识后再次运行同一集成测试，通过：

```json
{"exa_http_status":200,"results":2,"image":1,"richImageLinks":0,"imageLinks":0,"extras.richImageLinks":4,"extras.imageLinks":4,"raw_image_urls":9,"download_attempts":2,"download_successes":2}
```

结果 **1 passed**：两张图片成功缓存到临时工作区，通过图片格式、文件大小/数量、下载与缓存 SHA256、image_url/source_url/markdown 校验。相关 mock 单元回归为 **13 passed，9 subtests passed**。未启动 Runtime、LLM 或服务；Tool 注册、Agent Loop、Git 指针均未改动。

## 检查边界

测试只观察真实 HTTP 返回，没有替换数据。原始响应有图片链接而工具未尝试下载时，报 IMAGE_LINK_NORMALIZATION_FAILED；尝试下载全部失败时，报 IMAGE_DOWNLOAD_FAILED。下载成功后检查最多两张图片、工作区文件数量/位置/大小/格式、下载与缓存的 SHA256 一致、图片 URL 属于本地资产端点、source_url 为 HTTP(S)，以及 Markdown 与实际 URL 一致。

不启动资产 HTTP 服务，因此端点鉴权与 HTTP 文件传输不在本测试中验收。真实 API 无结果和下载失败会使测试失败，不转换为跳过或使用 mock 补足。

没有提交、暂存或移动 Git 指针；HEAD 保持 `8b344912cfab2d9206ab6a1409703394d09ea8b1`，用户原有两个 Docker JSON 文件未动。
