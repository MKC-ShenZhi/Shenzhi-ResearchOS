# 基金导引 · 设计与落地方案

## 用户怎么用

在项目基金库，用户可以按资助体系逐层浏览，也可以输入项目名称或批准号直接查国自然项目。浏览到“地区科学基金项目”，可以查看示例论文，再从论文旁的资助项目链接打开项目详情。目录标记“部分收录”时，页面同步提示覆盖范围。

## 实现与分工

底座提供目录顺序、分类、基金实体及论文和项目的关联 ID。平台按节点读取下一层，把论文 ID 和批准号分别链接到已有详情页。项目卡片展示项目类型、批准号、年份、负责人和依托单位，详情补充资助机构、计划大类与成果论文。

项目检索沿用底座的项目列表及分页。按导引分类检索全部项目，需要能按该分类返回项目和总数的接口；首版导引直接展示底座收录的关联内容。平台无需新建数据库、同步全量项目或另建 ID 映射表。

目录归属与项目数据分类可以不同。地区科学基金项目在目录中属于“环境条件项目系列”，实体的项目数据分类为“研究项目系列”。页面分别标注两个字段，分类修订由底座维护。

## 架构与数据流

<whiteboard type="mermaid">
flowchart TD
  UI["基金导引 · Next.js / React"] --> Client["同源 Knowledge Client"]
  Client --> BFF["Next.js BFF"]
  BFF --> API["FastAPI · KnowledgeService"]
  API --> Adapter["Knowledge Base Client / NSFC Adapter"]
  Adapter --> Tree["底座目录及基金实体"]
  Adapter --> Project["底座项目列表及详情图谱"]
  Tree --> Ref["论文 ID / 资助项目批准号"]
</whiteboard>

TanStack Query 按父节点缓存目录，按实体 ID 缓存基金资料。项目详情仅提取当前项目对机构、计划和论文的出边；旧记录缺少分类时，详情隐藏对应字段。

## 附录 A · 接口

| 用途 | 平台 GET 接口 | 底座 GET 接口 |
| --- | --- | --- |
| 读取目录 | /api/v1/knowledge/funding/navigation，可传 parent_id | /api/v1/navigation/tree，可传 parentId |
| 基金资料 | /api/v1/knowledge/funding/entity，传 target_id | /api/v1/navigation/entities/funding/{编码后的目标 ID} |
| 项目检索 | /api/v1/knowledge/projects | /api/retrieval/projects，支持 q、keyword、limit、offset |
| 项目详情 | /api/v1/knowledge/projects/{批准号} | /api/retrieval/projects/{批准号} |

## 附录 B · 字段

| 平台字段 | 用途 |
| --- | --- |
| id、label、hasChildren | 节点标识、显示名、是否可展开 |
| partial | 当前分类是否只收录部分内容 |
| references[].kind、targetId | funding 查实体，paper 打开论文，supporting_project 打开项目 |
| fundingId、fundingType、name | 资助实体 ID、类型和名称 |
| navigationCategories、programCategory | 导引分类和项目数据分类 |
| programId | 项目自身的完整 program_id |

### 列表与详情共用

| 平台字段 | 类型 | 来源与处理 |
| --- | --- | --- |
| awardNumber | string | award_number，批准号 |
| name | string | name，项目名称 |
| awardYear | integer | award_year |
| status | string | project_status |
| program | string | program_id 去掉 program: 前缀 |
| institutions | string[] | host_institutions 中的 name |
| topics | string[] | research_topics，缺省为空数组 |
| summary | string | summary，缺省为空字符串 |
| principalInvestigators | string[] | principal_investigators 中 role=PI 的 name |
| paperCount | integer 或 null | 列表按 output_papers 去重计数，缺省为 null；详情按成果论文出边去重计数 |

列表外层 items 为上述对象数组，total 为非负整数。

### 详情增加字段

| 平台字段 | 类型 | 来源与处理 |
| --- | --- | --- |
| agencies | string[] | 当前项目 FUNDED_BY_AGENCY 指向 Agency.name，默认空数组 |
| programCategories | string[] | 当前项目 BELONGS_TO_PROGRAM 指向 Program.program_category，默认空数组 |
| startDate / endDate | string | start_date / end_date，缺省为空字符串 |
| sourceUrl | string 或 null | source_url，仅保留通过校验的 HTTPS 地址 |
| members | object[] | principal_investigators，包含 name、role |
| papers | object[] | PRODUCES_PAPER 出边关联的 Paper，包含 id、title、sourceUrl |
