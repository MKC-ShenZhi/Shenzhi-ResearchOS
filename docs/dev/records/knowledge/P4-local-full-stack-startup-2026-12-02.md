# P4 论文阅读本地全栈启动与人工测试前阻隔记录

## 环境与分支

- 日期：2026-12-02（Asia/Shanghai）
- 仓库：`D:\工作台\深知-shenzhi\shenzhi`
- 分支：`feat/paper-reading-iteration`；检查时 HEAD 与 `origin/feat/paper-reading-iteration` 对齐，工作区干净。
- 启动方式：已存在的 Windows 原生开发服务；未创建 Docker 容器。Docker Desktop Linux Engine 不可用，故本次没有切换 Compose。

## 启动状态

| 服务 | 地址/监听 | 检查结果 |
|---|---|---|
| Next.js Web | http://localhost:3000 | 首页 HTTP 200；论文详情页 HTTP 200 |
| FastAPI Backend | http://127.0.0.1:8000 | `/health` HTTP 200，`{"status":"ok"}` |
| Agent API | http://127.0.0.1:8101 | `/internal/v2/health` HTTP 200 |
| Agent Worker | 原生进程 | `agent_app.worker_main` 进程存在 |
| Agent Usage Worker | 原生进程 | `agent_app.usage_worker` 进程存在 |
| PostgreSQL 16 | 127.0.0.1:5432 | Windows 服务正在运行，认证与双业务库连接配置已存在 |

首页同源 BFF `GET /api/v1/discovery/papers?limit=1` 返回 HTTP 200；身份 bootstrap `GET /api/v1/identity/bootstrap` 返回 HTTP 200。以 `paper:2605.15916v1` 验证同源 PDF 流，返回 `application/pdf`，约 11 MB。未使用真实登录账户执行个人数据写操作，也未创建测试用户或修改数据。

浏览器访问：`http://localhost:3000/papers/paper%3A2605.15916v1`（也可由首页点入论文）。

## 阻隔项与配置表

| 阻隔问题 | 文件地址 | 如何配置 / 影响 |
|---|---|---|
| Docker 路线暂不可用（非当前原生服务启动阻隔） | `infra/docker/README.md`；`infra/docker/compose.yml`、`compose.dev.yml` | 当前 Docker Desktop Linux Engine pipe 不存在。若需要容器全栈，先启动 Docker Desktop 并切到 Linux containers / WSL2 backend，确认 `docker version` Server 可用，再按 README 运行 `python infra/docker/prepare-env.py --from-local` 和 full dev Compose 命令。当前原生服务已可供人工测试，无需为此重启容器。 |
| Web 用户级操作依赖真实登录会话；当前未进行登录态验收 | `apps/web/.env.local`；`apps/web/lib/auth`；`apps/backend/app/api/history.py`、`paper_annotations.py` | Better Auth Secret、URL、数据库和 DirectMail 凭据均已配置。请用既有开发账号登录后测试批注、笔记和阅读记录；新邮箱验证码登录须确认 DirectMail 区域、Endpoint、发件地址在阿里云已验证且账号有发送权限。环境项已设置不代表外部邮件投递已实测。登录还需数据库中存在可用账户。 |
| 邮箱验证码人机验证可能阻止新账号流程（配置状态需人工确认） | `apps/web/.env.local`；`apps/web/.env.example` | 检查 `TURNSTILE_ENABLED`。关闭时仅适合本地调试；若开启，须为 `NEXT_PUBLIC_TURNSTILE_SITE_KEY` 与 `TURNSTILE_SECRET_KEY` 配置匹配的有效开发凭据和允许主机名。禁止把 Secret 放在 `NEXT_PUBLIC_*`。 |
| Backend 明确关闭 Agent V2 新任务准入；论文问答、选段翻译、摘要翻译等 Agent 依赖功能预计无法开始新任务 | `apps/backend/.env` (`AGENT_V2_ADMISSION`、`AGENT_OBSERVATION_ADMISSION_REVISION`)；`apps/backend/app/services/agent_gateway/gateway.py`；`docs/agent/entitlements.md` | 当前 `AGENT_V2_ADMISSION=disabled`，revision 空。经项目负责人批准本地试验政策后，可走 observation-only：在 Backend development 环境设 `ENVIRONMENT=development`、`AGENT_V2_ADMISSION=observation_only`、填非空 `AGENT_OBSERVATION_ADMISSION_REVISION`，并在权益库安装/审批相应的 test-only policy 与用户 assignment，同时 `AGENT_ALLOW_TEST_POLICY=true`。按文档管理命令要求提供 operation id、操作人和审批引用；然后重启 Backend。不要直接改成 `authorized`，不要跳过策略、分配或授权。当前 Agent API/Worker 存活并不代表 Backend 接受新任务。 |
| 在线模型与科研检索能力未做端到端确认；已检测到 Agent `.env` 有 DeepSeek Key，但未确认模型可用性/余额/路由，其他 Provider 与外部搜索 Key 多为空 | `apps/agent/.env` (`DEEPSEEK_API_KEY`、模型与 Registry 项、搜索 Provider 项)；`apps/agent/README.md`；`docs/engineering/llm-api-foundation.md` | 设置已授权 Provider 的 Key，并确保 Catalog 中模型/能力映射和 Agent policy capability 一致。需要 Web Search 时还需按选用的 provider 配置搜索 Key/Base URL。环境已有 Key 仅说明非空，不代表网络、额度、模型路由、调用或正式授权通过。修改后重启 Agent API、Worker、Usage Worker。 |
| 持久化批注/阅读记录验收需要用户身份；匿名访问不满足 `require_user` | `apps/backend/app/api/history.py`、`apps/backend/app/api/paper_annotations.py`；`apps/web/.env.local` 的 Better Auth / DATABASE_URL | 以已有用户登录，然后操作 PDF 选区批注、侧栏笔记与已读状态。仅启动匿名首页和 PDF 预览不会验证个人数据读写。数据库连接已配置，但本次未查阅或导出账户数据。 |
| OpenReview 受限资源无法凭当前 env 认证（是否遇到取决于所测论文） | `apps/backend/.env` (`OPENREVIEW_USERNAME`、`OPENREVIEW_PASSWORD`)；`apps/backend/app/integrations/paper_resource/openreview.py` | 两项目前为空。只在测试需要受限 OpenReview PDF 时配置获准账号；公开 arXiv PDF 本次已通过，不需要这组账号。 |
| 知识底座及上游服务成功性未逐项实测；配置有 URL 仅代表存在值 | `apps/backend/.env` (`KNOWLEDGE_BASE_API_URL`)；`apps/backend/app/integrations/knowledge/`；`docs/engineering/deployment.md` | 该 URL 应从 Backend 进程可达。具体检索/论文详情由对应上游支持，遇到某篇不存在或上游超时按服务日志/响应定位。不要把上游地址写入仓库或发送到浏览器。首页 fallback 数据与 arXiv PDF 已可用于当前基础阅读验证。 |

## 安全与范围说明

- 所有真实 `.env` 保持原样；本记录不包含 Secret、Token、完整数据库 URL 或上游服务器地址。
- `BACKEND_BFF_SECRET` 在 Web/Backend 已配置并可工作；`BACKEND_ALLOW_INSECURE_LOCAL_BFF=false` 为正常安全状态，不需改成免密。
- `apps/backend/.env` 中 Agent 新任务准入关闭是当前最关键功能阻隔；它是 fail-closed 配置，不应为启动方便绕过授权。
- 当前状态用于开始可访问性、论文页与 PDF 阅读 UI 人工测试；登录用户写入和在线 Agent/翻译端到端尚未通过。
- 停止本地服务时只结束本仓库对应进程或服务；保留 PostgreSQL 数据，不执行 `docker compose down -v`。

## 论文阅读页面资源实测（2026-12-02）

在 Edge Beta 的现有用户窗口中人工打开了 `paper:2607.20450v1`，进入“全文”并等待 PDF 正文出现；没有发送问答、翻译或写入批注。

| 指标 | 观测值 | 备注 |
|---|---:|---|
| PDF 页面数 | 8 页 | 从服务端同源 PDF 响应下载到临时文件，用已安装的 pypdf 读取；临时文件随后删除 |
| PDF 传输体积 | 321,419 字节 | `application/pdf`，响应约 1.68 秒；小文件仍产生较大解码/渲染工作集 |
| Edge 全进程组工作集 | 约 2,227 MB → 2,303 MB | 全文可见后取约 12 秒的六次采样；含其他 Edge 标签与浏览器/GPU/utility 进程，不等于 ShenZhi 单标签归属 |
| Edge 全进程组私有内存 | 约 2,521 MB → 2,653 MB | 同一采样期；采样期间页面仍在加载/绘制，进程组并非稳定基线 |
| PDF renderer 单进程工作集 | 约 1,276 MB | 以 `--type=renderer` PID 37568 采样；该 PID 属于 Edge 的渲染器，但 Chromium renderer 与标签的精确归属未用 DevTools 协议映射，因此不把全量内存增量归因给单篇论文 |
| PDF renderer 私有内存 | 约 1,192 MB | 同 PID 同时刻。PDF 容器和浏览器分摊内存会变化，数值是一次采样 |
| 系统物理内存 | 总可见约 31.4 GB；可用约 13.9 GB → 13.2 GB | 全文采样时下降约 0.7 GB；同时期后台进程、文件缓存会影响结果 |
| 页面可访问树 | PDF 阅读区截断并省略 500 多个子节点 | 其中包含 PDF 正文文本，不是 Canvas 计数；不可据此声称页面 Canvas 精确数量或文档所有页均已绘制 |

### 结论与限制

- 实测确认全文 PDF 阅读器可产生约 1.2 GB 工作集的 Edge renderer，且全文负载出现后系统可用内存同期下降约 0.7 GB；结合源码每页同时渲染 Canvas、PDF.js text layer 和标注 overlay，支持 PDF 页面渲染是显著资源热点的判断。
- PDF 本身只有 8 页且约 321 KB，所以“文件字节数太大”不是当前样本的原因；更可能是页面像素栅格化、PDF.js 解码及文本层 DOM/Canvas 占用。
- 用户描述的整机“几乎无法使用”严重程度未由本轮数值充分解释：CPU 利用率未获得有效样本，系统 RAM 仍有约 13 GB 可用；也未用浏览器 Performance/Memory profiler 测单标签 CPU 长任务、Canvas 尺寸总和、GPU dedicated/shared memory 或滚动期间峰值。因此根因方向已收窄，但仍需在用户卡顿复现时采 CPU/GPU 和帧率时间序列，确定是否还存在驱动、硬件加速或当前页面全部 PDF 页批量渲染问题。
- PDF 退出对照没有完成稳定采样：UI 操作中误触打开了收藏面板，最终仍留在论文页。该次观测是全文阶段绝对值，不可作为严格的前后差分实验。
- 本次未修改应用代码，未改变环境文件或数据库；浏览器仍停留在目标论文页，方便用户继续查看。
