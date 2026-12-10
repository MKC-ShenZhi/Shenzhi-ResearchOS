# ShenZhi Payment

Java 21、Maven 3.9、JDK HTTP Server；无数据库、用户或权益逻辑。
支付宝 precreate 与微信 Native 使用官方 SDK，复用 Abyter 的渠道接入方式。
配置、接口、历史订单、隔离测试与上线条件见 [Billing](../../docs/billing/README.md)。

```text
src/main/java/cn/shenzhi/payment/
  Main.java            HTTP、认证、限流、请求上限、错误标准化
  Contracts.java       整数分订单、统一事实、原始 UUID 订单号
  Settings.java        环境变量和运行时密钥文件
  AlipayGateway.java   precreate、查单、RSA2 通知验签
  WechatGateway.java   Native、查单、通知验签与 AES-GCM 解密
```

在本目录执行 `mvn verify`、`mvn package`。注入本地环境变量后运行
`java -jar target/payment.jar`，`java -jar target/payment.jar healthcheck` 检查本机 8090。
不会自动加载 `.env`；未启用渠道时无需商户配置，但始终要求内部服务 token。
不要在正在运行的进程下替换 jar；使用不可变镜像并重新创建容器。

仓库根目录构建：`docker build -f apps/payment/Dockerfile -t shenzhi/payment:local .`。
运行镜像使用 UID/GID 65532，凭据通过只读挂载安全加载，不进入镜像。
默认 Compose 服务不发布任何宿主端口，只有 Backend 可通过内部 HTTP 调用。

SDK HTTP 超时：连接 5 秒、读取 15 秒；Backend 内部请求超时 20 秒。
HTTP 请求／响应时间限制 25 秒；最多 256 个连接、64 个并发渠道操作，单请求体最多 1 MiB。
微信通知接受 ±5 分钟签名时间窗口；幂等由 Backend 的付款与权益事务保证。
错误不输出上游原始响应或异常内容。生产运行不得启用 SDK／HTTP 调试日志。
支付宝初始化显式校验 ALIPAY_SANDBOX 为 true／false，避免配置拼写错误切向正式网关。
锁定 SDK 初始化对 JVM 证书算法策略的副作用在创建 HTTP 客户端前恢复，保留系统证书安全限制。

`prepare-test-env.py` 仅生成全新临时测试密钥，不读取商户文件。离线测试使用平台公钥模式，
避免自动平台证书模式在初始化时访问官方接口。测试生成目录已被 Git 与 Docker 构建上下文忽略。
