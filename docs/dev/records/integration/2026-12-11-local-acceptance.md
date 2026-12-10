# 本地统一验收集成记录

- 本地分支：`feat/integration-acceptance`，基于 `origin/dev`（`ef43d9ea`）。未推送远程、未创建 PR、未修改 dev 或原功能分支。
- 工作树：`D:/Projects/worktrees/integration-acceptance/Shenzhi-ResearchOS`。
- 用途：各功能统一手工验收后，再决定是否提交到 dev；本记录不代表验收通过。

## 纳入范围

| 远程分支 | 集成时提交 | 处理 |
|---|---|---|
| `feat/payment-java-migration` | `17e8e1d9` | 已合并 |
| `feat/my-paper-library-iteration` | `01fab758` | 已合并 |
| `feature/paper-library` | `c44919c6` | 已合并 |
| `feat/plan-management-redesign` | `0c00c50f` | 随支付迁移包含，未重复合并 |
| `feat/scholar-showcase` | `5c6d9f8e` | 已合并 |
| `feat/funding-index-review` | `9b945d3b` | 已合并 |

## 集成处理

- 旧论文库分支与 dev 的论文卡片实现重叠；保留 dev 当前卡片、作者机构契约与标签模型，补入会议分类、catalog 跳转及独立字段，避免重复组件与类型。
- 添加 `040_merge_acceptance` 汇合支付套餐、统一论文库和基金快照三个迁移终点。迁移本身无额外 DDL；功能迁移按原历史执行。
- 分类页 URL 会议筛选改为派生值，用户显式选择优先，移除 Effect 中直接设置状态导致的 lint 错误。

## 本地运行

沿用现有 `shenzhi-docker` 项目、数据库及持久卷，从集成工作树构建并重建 Full 开发服务。原工作区与未跟踪文件保留。Docker 本地配置和 secrets 仅复制到被忽略的本地路径，不入库。

- Web：<http://localhost:3300>
- Admin：<http://localhost:3101>，沿用开发入口认证。
- Backend：<http://localhost:8800>
- 数据库升级前备份：`D:/Projects/worktrees/integration-acceptance/backups/shenzhi-pre-acceptance-20261211.sql`（不入库）。
- 运行命令（在本工作树 `infra/docker`）：`docker compose -f compose.yml -f compose.dev.yml --profile full up -d --build --wait`。
- 后续重建、源码操作均应在本集成工作树执行；当前未启动 Compose Watch。

## 已执行检查

- 六个目标远程分支和 dev 均为集成 HEAD 的祖先。
- Compose 配置验证、全部镜像构建、迁移服务成功退出、服务启动健康检查通过；两个 Agent Worker 已运行，无独立业务健康接口。
- Alembic 单一终点：`040_merge_acceptance`。
- Web `pnpm typecheck` 通过；`pnpm lint` 无错误，3 条警告（既有 popover Hook 依赖与 checkout 测试未使用参数）。
- 后端相关测试 79 项：53 通过、26 跳过（未配置专用测试数据库）。
- Web 完整测试（挂载仓库 tests fixtures）：606 项，595 通过、11 失败。详细本地日志：`D:/Projects/worktrees/integration-acceptance/web-tests.log`。
- 失败包括会议 URL/搜索模式断言 2 项、静态图片检查 1 项、论文阅读界面源码断言 7 项、学者 Mock 隔离断言 1 项。尚未逐一修复或认定均为历史问题，提交 dev 前应评估。
- Docker Full smoke 通过：Web/BFF/Backend、认证与业务 schema、BFF 到 Agent 配置，以及缺失凭据和角色隔离拒绝检查。
- 浏览器确认首页与 catalog 到论文分类页面的跳转及筛选入口可渲染；未执行登录后的论文库写操作、真实支付、外部模型/检索/邮件或完整科研任务验收。


## 引用入口恢复与前端失败项复验

本节结果取代上文初次集成时“11 项失败”的未决状态。

- 按用户确认恢复摘要页“引用”入口：取消直接复制；关闭展开译文、退出专注模式、展开工具面板、切换论文信息标签并增加定位 token，连续点击可重复滚动。信息面板仍支持文本引用、BibTeX 复制及 BibTeX 导出。
- 会议导航测试移除默认分类入口必须跳会议的旧预期，新增默认分类不被会议处理器改写的覆盖；显式会议模式的缺失/非法年份归一化仍需通过。
- 摘要三态测试允许 JSX 属性跨行；选段身份、请求状态与完成后操作的断言转向当前 PDF 浮卡；操作按钮断言兼容当前样式；分享提示断言识别动态 role/aria-live；语言选择器测试按浮卡与助手当前职责更新。
- 学者 Mock 原隔离断言逻辑写反，改为对比修改前快照与重新读取的完整返回值，并要求实际存在嵌套作者数据，防止可选链造成空测试。
- Web 开发镜像补入前端测试需要的后端快照和单个仓库级消息 fixture；dockerignore 只为该 fixture 设置例外，无需额外挂载即可运行完整测试。生产 runtime 仍仅复制 standalone、static 和 public。
- 新增引用状态行为回归检查：从助手/收起/专注/展开译文状态恢复到信息面板，并验证连续点击递增定位 token。
- `docker run --rm shenzhi/web:local-dev pnpm test`：607 项通过，0 失败。
- `pnpm typecheck` 通过；`pnpm lint` 0 错误、3 条既有警告。
- Web 已从最终镜像重建并通过健康检查，访问仍为 <http://localhost:3300>。
- 浏览器使用实际论文确认：摘要三态按钮存在；从助手标签点击引用切换到论文信息，引用区位于可见窗口（top=119、bottom=424、viewport=720）；收起面板后点击引用可重新展开并选中信息标签。本次未执行真实翻译供应商请求。
