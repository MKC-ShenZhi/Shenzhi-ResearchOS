# ShenZhi Agent Platform

独立 Agent 服务。Backend 通过 `agent_gateway` 使用 `agent-contracts` 定义的内部协议；Task、Run、事件、配置、Workspace 文件与 Knowledge Adapter 都由共享 Wire Model 校验。Agent PostgreSQL 持有 Task、Run、事件、Outbox 和 Worker Lease。

## 本地运行

```powershell
cd apps/agent
uv sync
```

模型供应商通常只需在 `.env` 填写对应 API Key；型号、能力和默认顺序由 Catalog 维护。
内置白名单、旧变量迁移、OpenLux 实测状态与正式授权步骤见 [Model Provider 指南](../../docs/engineering/llm-api-foundation.md)。
启动 API、Worker 时需显式加载同一 `.env`（例如 `uv run --env-file .env ...`）。仅配置 Key 不自动获得正式 Policy 授权。

Agent API 与 Worker 必须挂载同一个持久化/共享目录并配置 `AGENT_WORKSPACE_ROOT`，否则跨进程与重启后的工作区产物不可见。

启动 Agent API 与 Worker 两个进程前，设置独立数据库和服务凭据并应用迁移：

```powershell
$env:AGENT_DATABASE_URL = 'postgresql+asyncpg://<user>:<password>@<host>/<agent_db>'
$env:AGENT_SERVICE_TOKEN = '<long-random-service-token>'
$env:AGENT_WORKSPACE_ROOT = 'D:\\shenzhi-agent-workspace'
uv run alembic upgrade head
uv run uvicorn agent_app.main:app --host 127.0.0.1 --port 8101
```

在另一个终端启动 Worker：

```powershell
cd apps/agent
$env:AGENT_DATABASE_URL = 'postgresql+asyncpg://<user>:<password>@<host>/<agent_db>'
$env:AGENT_WORKER_TOKEN = '<isolated-worker-token>'
$env:AGENT_WORKSPACE_ROOT = 'D:\\shenzhi-agent-workspace'
uv run python -m agent_app.worker_main
```

Worker 固定使用 V2 协议和独立 `AGENT_WORKER_TOKEN`。Agent 内部 API 按调用角色使用隔离的 Bearer 凭据：Backend Gateway、Service 能力、Worker、Fact Reader 各用其专属凭据；Task/Run/Event/Control 数据不会写入 Backend 数据库。Knowledge Tools 通过受服务凭据保护的 Backend Platform Adapter 调用；附件正文由 Backend 校验后随 Task 提交，`input_ref` 尚未启用。V1 执行接口、Worker 协议分支和旧 Mock 演示入口已移除，旧历史记录不在退役过程中清理。

## 真实图片检索集成测试

普通 pytest 默认排除 `integration` 标记。以下测试仅调用 `image_search_tool()`，不启动 Runtime、LLM 或服务；会向 Exa 发起真实检索并下载至 pytest 临时工作区。须显式选择 integration；未设置 `EXA_API_KEY` 时自动跳过。环境文件不会由测试自动加载。

在 `apps/agent` 执行（API Key 配置在所选本地 env 文件中，不要放进命令或提交）：

```powershell
uv run --env-file ../../infra/docker/env/agent.env python -m pytest -m integration tests/integration/test_image_search_exa.py -v -s
```

查询固定为 `Transformer architecture diagram`，limit 为 2。诊断输出区分 `EXA_CLIENT_SETUP_FAILED`（本机客户端/依赖配置错误）、`EXA_REQUEST_FAILED`（Exa 请求错误）、`NO_IMAGE_LINKS`（响应中无图片 URL）、`IMAGE_LINK_NORMALIZATION_FAILED`（响应含链接但工具未进入下载）、`IMAGE_DOWNLOAD_FAILED`（下载全部失败）和 `IMAGE_CACHE_FAILED`（下载后未正确缓存）。至少成功缓存一张才通过；检查最多两张、实际文件字节、图片格式，以及返回的 `image_url`、`source_url`、`markdown`。不启动资产 HTTP 服务，因此图片访问端点的鉴权/传输不属于本测试范围。

工具通过 `contents.extras.imageLinks` / `richImageLinks` 指定每页图片数量，解析 `results[].extras` 中的字符串/对象列表，兼容顶层旧字段与代表图片 `results[].image`，按 URL 去重。下载使用明确的 ShenZhi User-Agent，仍经过原公共抓取安全网关和图片类型/大小检查。无图返回 `reason=no_image_links`；有链接但尝试下载/缓存均失败时返回 `reason=image_download_or_cache_failed`，不再据此宣称 Exa 不支持图片。
