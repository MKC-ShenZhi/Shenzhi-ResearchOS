# 主题封面生成

从仓库根目录运行。需要 Python 3.10+、支持 WebP 的 Pillow，以及已启动且配置了论文图片代理的 ShenZhi Web。可用 `uv run --no-project --with Pillow` 单独运行工具，无需修改应用依赖。

当前主题广场使用人工目录，补全封面使用 `--curated`；每次从接口读取主题清单，无需手工维护 ID list。`--all` 用于旧 OpenAlex 目录。以下端口按本地 Web 入口调整。

```powershell
uv run --no-project --with Pillow python tools/topic-cover/generate.py --origin http://localhost:3300 --curated --skip-existing
```

工具从 ShenZhi Web 的主题关联论文接口收集候选，再经同源图片代理取图。它会去掉外圈留白，跳过人工排除的图片、疑似整页 PDF、过小的图和重复配图。A1 布局选用 8 张图，按 1／3／3／1 排入四条 −16° 条带，条带之间留 20 px 浅灰绿间隔。

`--all` 从当前启用的主题目录获取 ID。用 `--topic openalex:topic:T10028` 可单独生成一张。默认输出到 `apps/web/public/topic-covers/`，完整 ID 中的 `openalex:topic:` 前缀去掉后得到文件名，如 `T10028.webp`。尺寸为 1440 × 400 px。命令行会列出各条带使用的论文和图片 ID，以及生成、跳过和失败数量。

默认尝试收集 32 张候选，最多扫描 12 页。可用 `--candidates`、`--max-pages` 调整。用 `--origin` 指定 Web 入口，用 `--cache` 指定原图缓存目录，用 `--output-dir` 指定输出目录。批量运行时可用 `--jobs` 调整并发主题数。

地图目录使用 `--curated`，例如本地预览可运行 `uv run --no-project --with Pillow python tools/topic-cover/generate.py --origin http://localhost:3100 --curated --skip-existing`。脚本按主题 ID 去重，跳过未启用匹配或已知论文不足 8 篇的主题。地图文件名为 `map-` 加完整 ID 的 UTF-8 十六进制编码和 `.webp`，兼容中文和 Windows 文件名。缺图时页面沿用备用封面。重新运行可补齐缺图。
