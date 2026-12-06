# Block Mock 预览退出与任务快捷方式

## 原因与修复

旧退出逻辑依赖直接启动器的 poll() 状态，并且只对仍存活的启动器调用 taskkill。Windows 的 venv Python 重定向器、Next 启动器与实际监听进程并非总是同时退出。启动器结束后可能留下后代，旧端口和旧 Mock 数据因此继续存在。

现在使用本次 Stack 专属的 Windows Job Object（KILL_ON_JOB_CLOSE）统一归属服务树；受控 stdlib 启动器先加入 Job，再执行原命令，避免子进程在登记前逃逸。正常清理关闭 Job；supervisor 异常结束时由系统关闭句柄，清理属于该 Job 的服务。原始 venv/Node 命令和业务环境保持不变，不新增依赖。

Windows 手动预览增加按工作区路径隔离的内核 Mutex 和停止 Event。--stop 只通知同一工作区的手动预览，等待清理结束；没有 PID 文件，不扫描端口查杀，不杀其他项目的 Python/Node。启动前检查端口，避免旧健康接口被误认为新进程就绪。非 Windows 继续支持 Ctrl+C 和独立进程组退出，暂不提供 --stop。

实现参考：[Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)、[VS Code Tasks](https://code.visualstudio.com/docs/debugtest/tasks)。

## 文件用途

| 文件 | 用途 |
| --- | --- |
| .vscode/tasks.json | 增加 Mock 启动、停止、顺序重启任务，保留既有 Docker 任务；此文件按仓库既有规则被 Git 忽略，本次只更新本机配置。 |
| tests/e2e/agent-message-blocks/process_lifecycle.py | 进程树归属与清理、内部登记启动器、Windows 预览单实例与停止控制。 |
| tests/e2e/agent-message-blocks/fixtures.py | 接入进程管理、端口预检查、服务退出诊断和 --stop 命令，输出任务就绪标志；保留原有场景改动。 |
| tests/e2e/agent-message-blocks/test_process_lifecycle.py | 真实本地进程测试：启动器先退出、owner 被强制终止、停止/重启、跨工作区隔离、端口占用与其他服务不受影响。 |
| tests/e2e/agent-message-blocks/README.md | 说明快捷任务、命令和退出机制，以及旧版遗留进程需要首次清理的边界。 |
| 本文件 | 排查、文件用途和验证记录。 |

## 验证与本机操作

- 既有完整 Mock Agent → Backend → Next/BFF/Web：6 项通过。
- 新进程生命周期测试：4 项通过；使用真实本地子进程和监听端口，不只 mock subprocess 调用。
- tasks.json JSON 和 Python AST 语法检查通过，git diff --check 通过。
- 完整预览实际执行启动 → --stop → 立即再次启动 → --stop，均成功。每次重新启动创建新会话，确认最新 11 个场景已加载、paper_minimal 不存在；停止后核实三个默认端口全部释放。
- 对已确认属于当前工作区默认 Mock 的旧版 uv/venv/Next 进程树做了一次性清理；执行前重新核对 PID 和命令。没有扫描所有 Python/Node 进程进行终止，没有修改 Docker 或生产服务。
- 当前受管理预览已停止，用户可直接使用新快捷任务启动。没有写入 Git index、切换分支、提交或更改 Git 指针，没有删除文件或目录。

测试沿用已有完整 backend-test-venv，经 uv run --active --locked --project apps/backend --no-sync 执行；另实际运行了快捷任务采用的普通 uv run --locked --project apps/backend ... --stop 命令。没有在编辑器界面自动点击任务，已校验任务配置及其实际命令。
