# 数据库设计、版本与一致性

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 实体关系

工作区是隔离边界；资源是唯一业务根。GitHub 仓库的 article 引用、项目之间相似关系，都用 `relations`，不再同时维护一套与 resources 重叠的通用 Entity 主表。V2 确有需求时再引入非资源技术实体。

```mermaid
erDiagram
  workspaces ||--o{ resources : owns
  resources ||--o{ resource_aliases : identifies
  resources ||--o{ content_versions : versions
  resources ||--o| github_repositories : describes
  github_repositories ||--o{ github_snapshots : samples
  content_versions ||--o{ search_chunks : indexes
  search_chunks ||--o{ chunk_embeddings : embeds
  resources ||--o{ annotations : annotates
  resources ||--o{ relations : references
  ingestions ||--o{ ingestion_items : contains
  ingestion_items ||--o{ jobs : processes
```

完整初始 DDL 见 `database/001_initial.sql`；它是待在 PostgreSQL 17 实机执行的迁移候选，不能把文本检查等同迁移成功。应用迁移由 Alembic 追踪版本，SQL 文件是可审查基线。

## 2. 关键表与字段语义

| 表 | 关键数据与不变量 |
|---|---|
| workspaces/users/memberships | 账户、工作区、成员关系与角色；V1 每个使用者注册时得到一个自己的工作区 |
| sessions/api_tokens | 会话/token 哈希、scope、过期、撤销；不保存明文 token；会话另记设备描述与最近使用时间（ADR-016） |
| resources | type、title、library_state、processing_state、user_note、source_kind、current_version_id、revision |
| resource_aliases | normalized_url、kind、resource_id；同工作区 URL 唯一；存原始 URL 于 source metadata |
| ingestions/ingestion_items | 原输入信封、幂等键/hash、逐项处理状态；不能仅靠内存进度 |
| artifacts | 私有对象 key、MIME、sha256、字节数、存储状态；URL 不是对象访问权限 |
| content_versions | 不可变 AST、原始 artifact、parser/pipeline 版本、content_hash、清洗/保真报告 |
| github_repositories | repository_id、full_name、stars、archived、pushed_at、release 时间、采样时间 |
| github_snapshots | 实际采样的 Stars；无数据不补历史 |
| tags/resource_tags | 规范名、别名；assignment_source=user/ai/rule，用户锁定不被重跑覆盖 |
| categories/resource_categories | 两级受控树、多归属、分类来源；避免 AI 每次创建新目录 |
| relations | source_resource、target_resource、type、source_version、source_block_id、evidence_href |
| annotations | content_version、block_id、选中文字与 prefix/suffix、笔记、重定位状态 |
| embedding_profiles | provider/model/version/dimension/normalization、index 状态；维度固定 1024 |
| search_chunks/chunk_embeddings | 版本化块、预分词文本、FTS、embedding；不同 profile 不混用 |
| jobs | type、payload、dedupe_key、lease_token、lease_expires_at、attempt/max_attempts、next_run_at |
| ai_runs/provider_configs | 模型与提示词版本、预算/实际使用、输入指纹、provider 密钥引用 |
| audit_events/exports | 最小审计事实、导出任务/对象；审计不记录正文与 API Key |

## 3. 必须由数据库承担的约束

- 每个工作区 `resource_aliases.normalized_url` 唯一；GitHub `(workspace_id,repository_id)` 唯一。
- 跨资源关系、内容版本、图片 artifact 的外键包含 workspace_id，阻止跨工作区连线。
- `resources.current_version_id` 必须属于当前 resource：使用 `(workspace_id,id,current_version_id)` 到 content_versions 的复合外键，不只验证版本“存在”。
- 标签关联唯一；Stars/Forks/字节数非负；有限枚举用 CHECK；所有创建/修改时间为 timestamptz。
- HTTP 幂等唯一 `(workspace_id,idempotency_key)`；同键不同 payload_hash 拒绝，不覆盖。
- `job.dedupe_key` 含 pipeline_version，避免升级后重处理被旧记录阻挡。

URL 去重早于网络，仓库 ID 去重晚于 GitHub 响应。并发时以唯一约束兜底，冲突后读已存在记录并增加来源；不能“先 SELECT 再 INSERT”后假设不会撞库。软删除保留身份，重新收藏默认恢复同一资源。

## 4. 事务与对象一致性

对象落盘使用临时 key → fsync/存储确认 → 哈希验证 → 原子更名，再提交数据库引用。数据库事务失败会留下孤儿对象，由延迟 GC 回收。数据库不可先暴露尚未写完的媒体。版本激活必须在同一事务中检查保真、保存相关块、更新 current_version、revision+1。

清洗、embedding、网络请求不持有长事务。搜索只检索当前激活版本；后台重建新版本不可提前混入搜索；切换失败继续用旧版本。

## 5. 行级安全与连接池

所有内容表启用 RLS，并用 `FORCE ROW LEVEL SECURITY`；普通 API 数据库角色必须是非 owner、非 superuser、无 BYPASSRLS。每个事务开始由认证中间件设置 `SET LOCAL app.workspace_id`，不得从客户端 JSON 直接采信。

迁移角色和运行角色分离。后台任务从已验证 job 中取得工作区并设置同一上下文；不要为省事给普通 worker 超级用户。账号认证/调度扫描可以使用最小权限的独立查询路径，不能为一条扫描解除所有业务表隔离。

连接池复用必须测试无上下文时默认拒绝、提交后 SET LOCAL 不泄露；缓存 key 包含工作区、权限范围、版本和 profile。

## 6. 索引与查询

资源列表：`(workspace_id,library_state,created_at desc,id)`；仓库排行：`(workspace_id,stars desc,resource_id)`。FTS GIN 针对 `search_chunks.search_vector`；trigram 针对受控标题与检索文本。初期向量精确查询先过滤工作区、当前版本和 profile，后计算距离。

ANN 必须有单 profile 物理边界或 profile 专用索引，并验证过滤后 Recall@10。不能在全库混合模型 HNSW 上随意 `WHERE profile_id=... LIMIT 10` 后宣称质量不变。

## 7. 删除、保留与迁移

回收站 30 天；删除立即从检索/推荐排除。永久删除事务先处理引用和标注，随后对象 GC 按仍存活的数据库引用决定；共享对象不能被连带删除。全量备份包括表、对象、版本配置和密钥恢复材料，向量可重建但 profile 需保留。

迁移采用 expand → backfill → validate → contract；AI 不允许无人值守运行生产破坏性迁移。任何新增 NOT NULL 字段先填充，索引大表并发构建另行处理，生产索引命令不可塞入一个隐含事务。


## 8. 审核补充：身份键、版本键与索引切换

URL物理唯一约束采用`(workspace_id,url_hash)`避免长URL超过B-tree索引项限制；发生hash冲突还必须比较完整normalized_url，冲突则报错而不是错误合并。文中“URL唯一”指这一逻辑语义，不是另建超长文本唯一索引。

`source_hash`是该次解析/编辑输入的指纹：抓取版本取原件hash，人工编辑取编辑输入AST的规范hash。不能人工改文后仍复用原始网页hash，导致版本唯一键挡住新内容。不同pipeline_version可重跑；真正同内容复用旧版本。

`search_chunks.chunk_key`必须包含source版本或元数据/user_revision：例如`body:<version_id>:<chunker_version>:0001`、`metadata:<revision>:0001`。否则新旧正文并存重建时会撞`(workspace_id,resource_id,chunk_key)`。激活版本时同事务切换可搜索的版本/元数据revision，不能同时返回过时chunk；旧块按版本保留或回收策略处理。

`version_artifacts`登记AST图片与附件引用，`resources.source_artifact_id`、`content_versions.raw_artifact_id`、ingestion_items.asset_id（捕获项的只在项进行中时算，ADR-084）、exports.artifact_id、import_files.artifact_id均计入GC活引用。永久删除先取消相关任务/处理nullable引用并清空current_version，事务中删除资源关联，再延迟GC；禁止仅扫描正文JSON推断图片无人使用。

jobs的item必须属于同一ingestion：使用`(workspace_id,ingestion_id,item_id)`复合外键和item非空时ingestion必须非空的CHECK。无ingestion的刷新任务可两者皆空，不允许混入其他批次的item。

<!-- 2.0 增补 -->

## 9. 2.0 增补：45 张表

建表脚本 `database/001_initial.sql` 在 2.0 扩充到 45 张表。2.0 时在 PostgreSQL 16.15 加 pgvector 0.8.7 上执行通过；2.1 勘误（[ADR-011](26_ADR.md)）后在 PostgreSQL 17.12 加 pgvector 0.8.7 上执行通过，`validation/test_database_live.py` 的 28 个用例检验隔离与约束，其中一个检查服务器是 PostgreSQL 17。应用层的集成测试仍属于 T000 与 G3。

### 9.1 类型与子类型

（决定 D07）`resources.type` 七种：project、article、website、document、note、image、secret。`resources.subtype` 四种：memo 与 snippet 只能配 note，bookmark 与 video 只能配 website，由 CHECK 约束保证。界面用词与内部类型的对照见 [功能规格](02_FUNCTIONAL_SPEC.md) 第 1 节。

待看是 `resources.read_later_at` 与 `read_later_done_at` 两列；提醒是 `reminders` 表，不引用 `resources`（2.1 起去掉了 `resource_id`）。它们不是类型，也互不相干。

类型为 secret 的资源，CHECK 约束只管到 `resources` 这一行自己的列：`ai_policy='disabled'`、`current_version_id` 为空、`ai_summary` 为空。它挡不住别的表（如 `content_versions`、`search_chunks`）里出现属于密文资源的行；密文不产生正文版本、不分块、不嵌入，由入库路径保证，并由 G6 的安全测试覆盖。

### 9.2 向量

（决定 D15）`chunk_embeddings.embedding` 固定为 `vector(1024)`。`embedding_profiles` 上有部分唯一索引，保证一个工作区同一时刻只有一个 active 的配置；维度的 CHECK 约束固定为 1024。

### 9.3 三层隔离

| 层 | 表 | 策略 |
|---|---|---|
| 实例级（不启用行级安全） | 见下表中标为“实例级”的 8 张 | 由应用代码按身份访问；其中 sessions、api_tokens 带 workspace_id |
| 工作区级 | 其余全部 | `workspace_id = current_setting('app.workspace_id')`，启用并强制行级安全 |
| 工作区加所有者 | user_keys、vault_items | 另加 `owner_user_id = current_setting('app.user_id')` |

管理接口使用第三个设置 `app.instance_admin`。8 张运行元数据表上有只读策略，但只对表的 owner（迁移角色）生效；应用经由 8 个 `admin_*` 视图读，视图只列元数据列，经视图写入会被触发器拒绝。管理员对任务的重试与取消只能调用 `admin_job_action(job_id, action)`，它只改状态、次数、下次运行时间、租约与错误码。另有一条只允许写入实例级审计事件的策略。见 [管理后台](38_ADMIN_CONSOLE.md)。

连接器协议的请求使用第四个设置 `app.connector_token_hash`：`model_connectors` 上的 `connector_token_lookup` 策略只放行令牌哈希相符的那一行，取得工作区后再设置 `app.workspace_id`。

应用角色与迁移角色分离，示例在 `database/roles.example.sql`。应用角色不是表的所有者、没有 BYPASSRLS。

### 9.4 表清单

下表由建表脚本生成。

<!-- BEGIN:tables -->
| 表 | 隔离方式 | 管理员经 admin_ 视图可读（仅元数据列） |
|---|---|---|
| `schema_metadata` | 实例级 | — |
| `workspaces` | 实例级 | — |
| `users` | 实例级 | — |
| `memberships` | 实例级 | — |
| `invites` | 实例级 | — |
| `instance_settings` | 实例级 | — |
| `sessions` | 实例级 | — |
| `api_tokens` | 实例级 | — |
| `artifacts` | 工作区 | — |
| `resources` | 工作区 | — |
| `resource_aliases` | 工作区 | — |
| `ingestions` | 工作区 | 是 |
| `ingestion_items` | 工作区 | — |
| `resource_sources` | 工作区 | — |
| `content_versions` | 工作区 | — |
| `version_artifacts` | 工作区 | — |
| `github_repositories` | 工作区 | — |
| `github_snapshots` | 工作区 | — |
| `tags` | 工作区 | — |
| `resource_tags` | 工作区 | — |
| `categories` | 工作区 | — |
| `resource_categories` | 工作区 | — |
| `relations` | 工作区 | — |
| `annotations` | 工作区 | — |
| `model_connectors` | 工作区 | 是 |
| `provider_configs` | 工作区 | — |
| `ai_settings` | 工作区 | — |
| `embedding_profiles` | 工作区 | — |
| `search_chunks` | 工作区 | — |
| `chunk_embeddings` | 工作区 | — |
| `jobs` | 工作区 | 是 |
| `ai_runs` | 工作区 | 是 |
| `audit_events` | 工作区 | 是 |
| `exports` | 工作区 | — |
| `user_settings` | 工作区 | — |
| `user_keys` | 工作区加所有者 | — |
| `vault_items` | 工作区加所有者 | — |
| `reminders` | 工作区 | — |
| `notification_channels` | 工作区 | — |
| `notifications` | 工作区 | — |
| `connector_requests` | 工作区 | 是 |
| `rules` | 工作区 | — |
| `feeds` | 工作区 | — |
| `usage_counters` | 工作区 | 是 |
| `import_sessions` | 工作区 | 是 |
| `import_files` | 工作区 | — |

共 46 张表。
<!-- END:tables -->

### 9.5 2.1 勘误补充的列（ADR-011）

| 表 | 列 | 用途 |
|---|---|---|
| `notifications` | `reminder_revision` | 提醒通知按（提醒、revision、通道）去重，稍后提醒让 revision 加一，开始新的一轮；导入与系统通知不参与这个去重 |
| `search_chunks` | `heading_path`、`parent_block_id`、`spans` | 引用定位：标题路径、被切开的代码或表格所属的原块、每个块内的字符区间（代码块另带行范围）。`chunker_version` 是分块器、tokenizer、词法分词 pipeline 的复合版本 |
| `vault_items`、`reminders`、`import_sessions` | `idempotency_key`、`payload_hash` | 三个创建接口的 Idempotency-Key 与规范化请求体哈希；保险箱按所有者唯一，其余按工作区唯一 |
