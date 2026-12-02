# Linux 服务器健康巡检与飞书告警（方案 A）

P0 采用 **Bash + cron**：

- 脚本：`scripts/ops/health-report.sh`（`probe`：仅**新异常**与**恢复**时推送，不刷持续告警）
- 配置：`scripts/ops/ops.env.example`
- 测试群验通：`scripts/verify_feishu_webhook.py`（`docs/logging/README.md` §15）

默认告警阈值：CPU 使用率 ≥ 90%、可用内存 < 10%、Swap 使用率 ≥ 95%、根分区 ≥ 90%、1 分钟负载 > CPU 核数 × 2；HTTP 非成功状态也告警。阈值可通过 `OPS_ALERT_*` 配置。

飞书 Wiki 有完整步骤；正式机摘要见 [deployment.md](./deployment.md#正式服务器宿主机巡检与飞书告警)。
