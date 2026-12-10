# 我的文献库：收藏与阅读状态

## 数据归属

`CollectionService` 是平台论文和个人 PDF 的统一收藏入口。归属与状态写入在同一个事务内完成，并锁定当前用户的 `collection_user_states` 行，避免并发替换、上传、移动和访问造成多个状态或丢失归属。

| 表 | 当前职责 |
| --- | --- |
| `collection_folders` | 系统文件夹以 `system_key=want_to_read/reading/read` 标识；自定义文件夹的 `system_key` 为 NULL |
| `collection_items` | 以 `(source_type, source_id)` 共同标识文献，记录文件夹归属；同一文件夹内该二元组唯一 |
| `private_papers` | 用户拥有的 PDF 文件及元数据，不再保存 `folder_id`；列表查询不读取二进制内容 |
| `reading_history` | 平台论文最近浏览记录，不再保存 `read_at`，不作为阅读状态来源 |

`source_type` 只接受 `platform` 和 `private_upload`。平台 ID 是不透明字符串；个人 PDF 的 `source_id` 是 `private_papers.id` 的规范十进制字符串。文件所有权始终通过可信身份与 `private_papers.user_id` 校验。相同字符串 ID 的两种来源互不干扰；个人 PDF 不进入知识底座元数据请求、平台收藏人数或推荐画像。

## 自定义文件夹外观

`collection_folders.icon_key` 和 `color_key` 是可空的文本标识，不存储 SVG、图片或任意颜色值。`039_folder_appearance` 在 `038_unified_library` 后添加这两个字段，历史文件夹保持 NULL；系统收藏夹的两个字段必须为 NULL。

- `POST /collections/folders` 与 `PATCH /collections/folders/{id}` 继续接收名称，并可选接收 `icon_key`、`color_key`。仅修改名称时保留旧外观；显式传 NULL 恢复默认图标或颜色。未知预设返回 422，修改其他用户文件夹返回 404，系统收藏夹修改返回 403。
- 图标标识为 `folder/book-open/brain/flask-conical/bot/image/code/microscope/lightbulb/graduation-cap`；颜色标识为 `blue/purple/green/orange/pink/red/teal/gray`。
- 文件夹列表、创建/编辑结果和统一文献接口中的 `folders` 都返回这两个字段。没有设置时，前端使用中性灰的文件夹线框图标。三个系统收藏夹沿用原图标与样式，不显示编辑入口。
- Web 预设与映射在 `features/my-library/constants/folder-appearance.ts`；选择器在 `components/folder-appearance-picker.tsx`。主导航的创建/编辑弹窗默认突出名称输入，图标与颜色收在默认折叠的“外观设置（可选）”中；论文收藏选择器也复用该控件。图标由已有 Lucide 组件绘制，颜色由 CSS 设置。

迁移仅添加可空列和系统外观保护约束，不改动收藏归属。回滚移除外观字段，文件夹名称、文献归属与阅读状态保留；外观选择会丢失。迁移测试使用独立的 `SHENZHI_FOLDER_APPEARANCE_MIGRATION_TEST_URL`，只接受本机空的 `*_migration_test` 数据库。

## 业务规则

- 初始化创建三个系统收藏夹。`(user_id, system_key)` 唯一；默认收藏夹不可删除、不可重命名，前端不提供管理菜单；直接调用删除或重命名接口也返回 403。自定义文件夹仍可正常管理。
- 收藏必须至少有一个自定义文件夹归属，且恰好有一个系统状态归属。首次收藏平台论文时，当前用户对该论文的 `last_viewed_at` 有值则为“在读”，否则为“想读”；不要求访问发生在收藏之后。取消后重新收藏也按此规则初始化。再次增加、替换或移动自定义归属保留当前状态，显式指定的手动状态优先。
- 访问平台论文详情仍记录浏览历史。仅已收藏且为“想读”的论文自动进入“在读”；未收藏论文不获得状态，“已读”再次访问保持“已读”。
- 成功打开个人 PDF 文件会将“想读”推进为“在读”，不会向仅容纳平台论文的浏览历史表写入个人文件 ID。
- 三种状态均可手动设置；“已读”只能由显式修改产生。PDF 末页事件不再调用标记已读接口。
- 取消平台论文最后一个自定义归属时，同事务移除系统状态；浏览历史保留。仅移除一个自定义文件夹不取消其余归属。
- 上传个人 PDF 必须指定当前用户的自定义文件夹，文件保存、自定义收藏和“想读”归属在同事务完成。原 20 MB 单文件和 40 MB 用户总量限制保留。
- 个人 PDF 不能失去最后一个自定义归属。此类移除或文件夹删除返回 409，事务整体回滚；须先移动文件或显式删除 PDF。删除 PDF 会清除该用户下此文件的所有收藏关联。
- 自定义文件夹新增收藏上限为 100 篇，合并统计两种来源；系统状态文件夹没有该上限。旧自定义文件夹若已超限，保留旧归属，但不允许继续新增。
- 平台收藏人数、推荐排除和画像只使用平台论文的自定义收藏事实；已读画像由 `read` 系统归属派生。注销账号显式删除个人 PDF，不再依赖文件夹外键级联。

## 统一文献查询

查询路由定义在 `apps/backend/app/api/library.py`，请求与响应模型在 `app/schemas/library.py`，复用 `CollectionService.documents`。Web 请求统一封装在 `apps/web/clients/backend/library.ts`。

`GET /api/v1/library/items` 支持以下参数，所有处理均在后端完成：

| 参数 | 默认与约束 |
| --- | --- |
| `page` / `page_size` | 默认 1 / 20；页码至少 1，每页 1–100 |
| `source_type` | 可选 `platform` / `private_upload`，不传查询全部来源 |
| `folder_id` | 可选正整数，必须是当前用户的文件夹 |
| `reading_status` | 可选 `want_to_read` / `reading` / `read` |
| `query` | 最多 200 字符，忽略首尾空白和大小写；匹配标题、作者、会议、个人文件名及来源 ID；多个词要求全部匹配 |
| `sort_by` / `order` | 默认 `added_at` / `desc`；支持 `added_at/year/title` 和 `asc/desc` |

响应为 `{items, total, page, page_size}`。每条记录包含 `source_type`、`source_id`、`title`、`authors`、`year`、`venue`、`added_at`、`reading_status`、`folders`、`thumbnail_url`、`is_available`。`folders` 返回文献的全部当前用户归属（包括唯一状态文件夹），每项为 `{id, name, system_key, icon_key, color_key}`；筛选文件夹不裁剪此信息。

查询先按 `(source_type, source_id)` 聚合并计算自定义归属的最早添加时间，再进行组合筛选、搜索、排序和分页。状态切换和文件夹移动/替换会保留并传播首次添加时间，不以状态关联的创建时间排序。年份缺失始终放在最后，同值以来源二元组稳定排序，避免翻页时顺序漂移。

默认添加时间排序且无关键词时，仅获取当前页的平台元数据；关键词搜索、标题/年份排序需要先补齐完整候选集的元数据再分页，不能对当前页做本地过滤。平台元数据复用既有 Knowledge Service 与详情 TTL 缓存，每批最多 40 篇；大文献库的此类查询仍会受上游响应时间影响，未建立额外搜索索引。只有明确未找到的论文标记为不可用，上游服务失败返回错误，不伪装成空列表。个人 PDF 不读取二进制内容或发送到知识底座，作者/年份等未知字段使用空列表或 NULL。缩略图仅从现有候选池的真实图片路径生成同源图片代理地址，未知时为 NULL。

文献库实现位于 `apps/web/features/my-library/`，由 `MyLibraryPage.tsx` 组合 `components/` 下的导航、列表、浏览历史与点赞面板；`constants/folders.ts` 集中文件夹图标和阅读状态外观。论文详情、阅读状态 Hook 和公共论文卡片属于 `features/knowledge/paper/`。页面 URL 继续使用 `/knowledge/papers` 与 `/papers/[id]`。

前端全部文献、阅读状态、自定义文件夹及已收藏视图共用 `LibraryTable`：

- 全部文献不传来源/文件夹/状态筛选；来源列展示平台收藏或个人上传及自定义文件夹名称。
- 阅读状态视图传 `reading_status`，来源列保留自定义文件夹名称。
- 自定义文件夹视图传 `folder_id`，来源列仅展示文献来源。
- 已收藏快捷视图传 `source_type=platform`，保留原平台收藏语义；点赞、主题关注和浏览历史继续使用各自接口。
- 侧栏的全部文献、已收藏、已点赞数量使用无搜索条件的统一文献接口和点赞接口的 `total`，不叠加文件夹数量或使用当前页条数；登录身份隔离缓存，收藏、上传、删除和点赞后沿用现有查询失效机制刷新数量。统计加载中或失败时显示“—”。
- 搜索、来源/状态筛选、排序和分页均请求统一接口，任何条件变化回到第一页。个人文件使用锁图标，打开链接仍是受鉴权的 `/private-papers/{id}/file`。
- 内容区右上角统一提供添加文献弹窗，选择自定义文件夹后复用原 PDF 上传逻辑；默认系统文件夹不能作为上传目标。
- 文献操作菜单的“所属文件夹”使用多选框，已有自定义归属默认全部勾选，当前文件夹视图对应的文件夹置顶。仅点击确认时才提交完整勾选集合，取消或关闭不写入；个人 PDF 至少保留一个自定义归属，平台论文清空全部勾选会取消收藏。
- 文献卡片右键与三点按钮共用同一操作菜单；右键在鼠标处打开，三点按钮在按钮旁打开，菜单随实际尺寸避让窗口边缘。点击外部、按 Escape 或滚动列表时关闭；菜单内部可滚动，文件夹勾选仍只在确认后提交。筛选控件统一使用 `components/library-select.tsx`，复用论文详情的 `PaperSelect` 自定义选项面板；文献库使用无阴影的外框、面板和内缩箭头，选项浅色高亮并标记选中项，支持方向键、Enter、Escape 和点击外部关闭。

## 保留的修改接口与已移除查询

- `GET /collections/folders` 保留文件夹导航及两种来源合并的计数，响应包含 `system_key`；文件夹创建、重命名和删除接口保留默认文件夹保护。
- `PUT /collections/items/folders` 使用 `{source_type, source_id, folder_ids}` 替换自定义归属，可携带最多一个手动系统状态；`PUT /collections/items/reading-status` 使用 `{source_type, source_id, reading_status}` 手动设置阅读状态。
- 既有平台论文收藏读写、移除和移动接口保留；收藏选择器只显示自定义文件夹，个人状态归属不暴露为可单独移除的收藏。
- `/papers/read-status` 保留 `read_paper_ids`、`reading_paper_ids`；“想读”在旧徽章协议中没有徽章，统一列表返回完整状态。
- 详情访问接口返回实际 `reading_status`，前端据此同步状态；`POST /papers/read` 保留为显式已读兼容入口，不再由 PDF 末页自动调用。
- 私有文件上传 `POST /private-papers`、文件读取 `GET /private-papers/{id}/file` 及删除 `DELETE /private-papers/{id}` 保留所有权验证与原配额。

以下旧 GET 路由及对应的查询实现已删除，Web 不再调用：

- `/collections/folders/{folder_id}/papers`
- `/collections/papers`
- `/private-papers`（仅删除 GET，上传 POST 保留）
- 前一轮临时提供的 `/collections/items` 查询也由 `/library/items` 替代；其修改子路由保留。

## 迁移与回滚

迁移 `038_unified_library` 接在 `037_merge_usage_translation` 后，沿用 Alembic 发布流程。新代码与旧表结构不兼容，发布需协调迁移及 Backend/Web 版本，迁移期间停止旧版本写入。

1. 为名称仍是“想读、在读、已读”的旧默认文件夹回填键。已改名旧默认无法可靠判断原语义，按自定义文件夹保留，补建缺失系统文件夹。名称冲突使用系统后缀，不覆盖用户文件夹。
2. 平台 `paper_id` 迁为 `source_id`、来源记为 `platform`；个人 PDF 原文件夹归属迁入同一关联表，文件字节、元数据和创建时间保留。
3. 已收藏平台论文的旧明确已读记录或“已读”归属优先，其次为“在读”归属或任意已有访问，否则“想读”。只有浏览记录的论文不转为收藏。
4. 没有自定义归属的旧收藏和个人文件补入“未分类（迁移）”；名称冲突自动加后缀，每个新建恢复文件夹最多 100 篇。原自定义归属保留。
5. 冲突系统关联归一为一个状态，再移除旧字段，清空可重建的旧推荐画像缓存。

旧结构无法表达一个 PDF 的多自定义归属，也无法同时表达其自定义归属和阅读状态。因此 downgrade 在个人 PDF 不恰好属于一个自定义文件夹，或状态不是“想读”时拒绝执行，不静默舍弃数据。满足条件时恢复旧列、平台已读时间和原始文件内容。回滚只应在明确接受旧模型约束后实施。

迁移测试要求 `SHENZHI_LIBRARY_MIGRATION_TEST_URL` 指向本机空 PostgreSQL 库，库名以 `_migration_test` 结尾；不会隐式拿业务 `CHAT_DATABASE_URL` 执行回滚。业务回归使用显式配置的专用测试 `CHAT_DATABASE_URL`。
