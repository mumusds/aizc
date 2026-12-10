# REST API 设计与使用契约

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 统一约定

基路径 `/api/v1`，机器契约 `contracts/openapi.yaml`，JSON Schema 2020-12 语义。中文仅用于显示，JSON 字段保持英文。所有私有接口要求会话或 Bearer；Cookie 的状态修改需 CSRF 校验与 Origin 检查。工作区从身份得出，不接受伪造 workspace_id。

Scopes：`ingest:write`、`resource:read`、`resource:write`、`resource:delete`、`search:read`、`jobs:read`、`export:write`、`settings:admin`、`vault:read`、`vault:write`、`reminder:read`、`reminder:write`、`import:write`、`usage:read`；`instance:admin` 只来自管理员的浏览器会话，数据库约束也不允许把它写进令牌。不使用一个万能“AI API key”。只读、收藏写入、管理令牌分别创建；密钥只创建时显示一次。

错误统一：`{"error":{"code":"...","message":"中文安全提示","retryable":false,"trace_id":"...","details":{}}}`。401 未登录；403 无 scope；404 不存在或跨工作区；409 幂等冲突；412 revision 不匹配；413 超限；415 类型不支持；422 格式/业务校验失败；429 配额；503 暂不可用。不得将错误包装成 200。

`createIngestion` 的 input_text（含 MCP 的 save_knowledge）是短输入（不超过 5 行且不超过 300 个字符）且命中强敏感规则时，返回 422，错误码 `secret_in_plaintext`：不保存、不入队、不在任何日志里留正文，提示调用方改在知藏的命令栏或扩展里存。弱信号（单独的 IP、邮箱）不拒绝。服务端不替调用方加密，见 [保险箱与加密](32_VAULT_ENCRYPTION.md) 第 5 节。

## 2. 收藏写入

`POST /ingestions`，要求 `ingest:write` 与 `Idempotency-Key`。一个统一入口承载自然语言、链接、文章与已上传文件。

```json
{
  "input_text": "#记忆 以后研究它的实现 https://github.com/example/agent",
  "asset_ids": [],
  "source_kind": "api",
  "hints": {"tags": [], "note": null, "category_ids": [], "type_hint": "project"},
  "command": "open_source",
  "options": {"discovery_policy": "suggest", "archive_policy": "clean_and_raw"}
}
```

`source_kind=ai_generated` 时可提供 `generated_content`，包含 title、markdown、producer、source_resource_ids。输入文字原样保留；generated_content 不能声称为第三方原文。生成的内容总是一篇文章：同时带要拆项的 `options.link_extract`（`any`、`github`）、只收藏网址的 `options.fetch_content=false` 或 `options.archive_policy=link_only`、非 `article` 的 `hints.type_hint` 或 `hints.subtype`、不为空的 `asset_ids`，或文本含 U+0000 的，422（字段为出错的那一个）；标题与正文也按明文密钥的强信号规则检查。首次提交时引用的 `source_resource_ids` 都必须是本工作区的资源且不是密文，否则整次请求 422（`invalid_request`，字段 `body.generated_content.source_resource_ids`，不说是哪一个）；这个检查排在幂等判定之后，并发时只由占住幂等键的那个请求检查，不合就整体回滚。生成的文章到 worker 建文时仍在的每个引用资源各有一条 `derived_from` 关系（来源在那之前被永久删除，文章照样建、原件保留）；引用了资源的文章 AI 策略是显式的 `disabled`，由使用者自己放开（ADR-039）。结构化 hints 是显式用户/调用方意图，优先级高于自由文本推断。

返回 202：`ingestion_id`、`job_id`、`status=accepted`、`status_url`。同 key 同规范化 payload 在保留期返回同一收据；同 key 不同 payload 为 409。幂等记录至少保留 30 天；URL/仓库身份去重长期独立存在。`createVaultItem`、`createReminder`、`createImport` 同样要求 Idempotency-Key：键与请求体哈希记在新建的那条记录上（`idempotency_key`、`payload_hash` 列），同键同体返回同一条，同键异体 409；记录被删除后键可以再用。202 表示保存原输入与持久任务，不是提取完成。输入文字里的 #标签（例子里的 `#记忆`）与 `hints.tags` 一起存为每一项的用户标签，链接与 #标签之外的文字作为备注，接着 `hints.note`（ADR-044 第 1 条）；`getIngestion` 的每一项带 `tags`：建成以后是它的资源的用户标签，之前为 null，与 `title` 一样只给浏览器会话（ADR-044 第 2 条）。

`POST /ingestions/preview`（ADR-082）：与创建同样的请求体与检查，只读，逐项说会新增、合并进已有的还是与前面的项重复；命令栏多于 20 项的存入先预览。超过 200 个链接时预览与创建都回 422，`details.limit` 为 `batch_max_items`。

`GET /ingestions/{id}`：逐项状态、resource_id（有时为空）、这一项写的链接（只给浏览器会话）、用户可理解的警告和计数。`POST /ingestions/{id}/cancel`：停止后续工作；不删除已存在或多来源复用资源，只回退本次存入新建、没有其他来源指向、使用者也没有动过的产物，而且调用方要有 `resource:delete`（M1 里没有已提交的，ADR-040）。

## 3. 文件上传与媒体

`POST /assets` 用 multipart/form-data，字段 file、purpose。先检查限制和文件签名，再创建私有 artifact；返回 Asset：id、size_bytes、media_type、purpose。单文件上限 25 MiB，单批最多 20 文件，批次合计 ≤ 100 MiB；JSON/文本请求 ≤ 2 MiB，超长文章改用文件上传。

`GET /assets/{id}` 先鉴权后流式读取，Content-Type 服务端决定；原始 HTML 以 attachment 下载或隔离站点显示。SVG 默认作为下载附件，不以内联可执行内容显示。既没有被 ingestion 引用、也没有被导入会话的文件登记（`import_files.artifact_id`）引用的暂存文件 24h 后回收。

## 4. 资源与阅读

`GET /resources` 支持 type、library_state、tag、category、sort、cursor；默认 saved。`GET /resources/{id}` 返回元数据与 revision。`GET /resources/{id}/content?version_id=...&format=ast|markdown` 返回指定版本；默认 current_version。

`PATCH /resources/{id}` 要求 `resource:write` 和 `If-Match: "revision"`；仅允许 title/user_note/user_tags/category_ids/library_state/is_favorite 等用户可写字段，不接受 stars、repository_id、AI confidence。删除用独立 DELETE（移到回收站），永久删除另需显式确认且审计。

`GET /resources/{id}/relations` 返回有权限的相关资源与证据位置。`POST /resources/{id}/annotations` 写锚点、高亮、笔记；`PATCH/DELETE /annotations/{id}` 使用版本检查。

## 5. 搜索

`POST /search`，要求 `search:read`。固定契约：

```json
{
  "query": "我以前收藏的 Agent memory 实现",
  "filters": {"library_states": ["saved"], "types": [], "tag_ids": [], "category_ids": []},
  "mode": "hybrid",
  "answer": false,
  "limit": 10,
  "cursor": null
}
```

显式 filters 优先，AI 不得扩展到调用者没授权的范围。mode=`keyword|hybrid`；answer=true 时仍先返回检索结果，回答可作为可选字段。回答带 `status`：`answered` 至少一条引用，`no_evidence`（收藏里没有依据）与 `vault_only`（问的是保险箱里的内容）不带引用；无 provider 返回 degraded_reasons，不让搜索完全失败。

`answer_sources` 取 `all`（默认）或 `remote_allowed_only`，后者只用允许云端（remote_allowed）的内容回答，界面文案是“只用公开内容回答”。连接器离线、而回答需要 local_only 内容时，先返回检索结果，answer 为 null，degraded_reasons 带 `connector_offline`；界面提示并给出“只用公开内容回答”，用 `answer_sources=remote_allowed_only` 重问。ai_policy=disabled 的内容（含全部密文）在任何情况下都不进入回答的上下文，只出现在结果列表里。

SearchHit 至少含 resource_id、title、resource_type、original_url、snippet、content_version_id、block_ids、rank_score、match_reasons。rank_score 不展示为概率百分比。回答 citation 包含 resource_id、version_id、block_id、quote、display_label；服务端验证 quote 确为指定版本的子串。

## 6. 维护与配置

`GET /jobs/{id}`、`POST /jobs/{id}/retry` 可见任务状态；retry 不绕开次数/预算：使用者的重试只接受失败的存入任务，已做的次数不清零，一个任务一共最多做 12 次（ADR-040）。`POST /resources/{id}/refresh` 更新外部信息，与重做正文/AI区分。`POST /exports` 返回耐久任务，`GET /exports/{id}` 返回私有产物。

`GET/PUT /settings/ai` 和 `POST /settings/ai/test` 仅 settings:admin；GET 从不返回明文 Key。PUT 可以带 `If-Match`（GET 读到的 `revision`），不是当前版本返回 412，什么都不改；网页界面总是带上（[ADR-042](26_ADR.md)）。`POST/GET/DELETE /tokens` 用于管理令牌。初始化/登录/登出/当前用户为独立 auth 接口，不允许第三方 AI 调用初始化取得管理员权限。

## 7. 稳定性与可演进性

响应添加可选字段为兼容变化；重命名、枚举含义改变或 required 字段增加必须发布新版本。第一次发布之前（版本号带 `-spec`），合同按 ADR 在原版本上修订，服务端与客户端在同一个 PR 里一起升级（ADR-037）。未知输入字段默认拒绝，防止客户端拼错后静默丢数据。分页游标需签名并绑定查询/权限快照，过期返回 CURSOR_EXPIRED。搜索结果游标可在短 TTL 内使用稳定结果 ID 快照，排序字段动态变化不能重复/漏页而不说明。


## 8. 审核补充：首次采集隐私与字段边界

`IngestionOptions.ai_policy` 支持 `inherit|disabled|local_only|remote_allowed`，在原始输入首次被任何模型读取之前执行，不能等资源创建后PATCH才保护。`Resource.ai_policy`可读、`ResourcePatch.ai_policy`可改；但API调用者不能通过资源标记放宽管理员全局禁令，也不能把自然语言“允许联网”当成管理员批准。上传文档/私人笔记的inherit不等于允许远程外发。

错误码在OpenAPI逐项列明，并保留default处理未知服务错误。`export:write`只授权发起与查询导出；下载生成的私有artifact还需`resource:read`，创建导出也必须检查所选资源的可见性；常用导出token同时给予这两个scope。

分类API只接受现有工作区的父分类，最大两层并拒绝环。标签API复用TaxonomyWrite时必须要求parent_id为null，业务违例422。用户阅读偏好V1保存在当前浏览器/设备，不额外伪造尚未定义的账户同步API。

<!-- 2.0 增补 -->

## 9. 2.0 增补：113 个操作

### 9.1 三种认证

| 方式 | 用于 | 说明 |
|---|---|---|
| 浏览器会话 | 网页端、管理后台 | HttpOnly Cookie；修改类请求另带 `X-CSRF-Token` |
| 个人访问令牌 | 扩展、命令行、MCP、第三方程序 | Bearer；按 `x-required-scopes` 校验；共 15 种权限，其中 `instance:admin` 不能授予令牌 |
| 连接器令牌 | 内网模型连接器 | Bearer；只能访问 connector-protocol 标签下的三个操作 |

标注 `x-required-scopes` 为空的操作分三种：公开的（声明了空的 security，如登录、注册、健康检查）、只接受会话的（声明了 SessionCookie，如个人偏好、修改密码、设备管理、全部管理接口）、任何已认证主体都可调用的（如命令注册表）。

### 9.2 保险箱接口只传密文

`VaultItemWrite` 没有任何明文字段，`additionalProperties` 为 false：多传一个 `text` 字段会被合同校验拒绝。尺寸在合同、数据库 CHECK 约束、测试向量三处一致：nonce 12 字节、sealed_dek 80 字节、公钥 32 字节。

### 9.3 存入请求的新字段

`hints.type_hint` 与 `hints.subtype`（斜杠命令或扩展动作指定的类型）、`options.read_later`（放进待看，不带提醒）、`options.link_extract`（把输入文字当链接清单；不是 `none` 时带 `asset_ids` 的 422，文本附件按行拆链接要等 T049，ADR-083 第 2 条）、`options.fetch_content`（false 表示只存网址）、`command`（触发的命令，用于审计；`open_source`、`web` 的附件是链接清单，这两个命令带 `asset_ids` 的 422，ADR-083 第 2 条）、`client`。密文不走存入接口，`type_hint` 不接受 secret。

### 9.4 操作清单

下表由 `contracts/openapi.json` 生成。

<!-- BEGIN:operations -->
**ingestions**（4）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `createIngestion` | POST `/api/v1/ingestions` | `ingest:write` | 令牌或会话 | 统一收藏与AI文章写入 |
| `previewIngestion` | POST `/api/v1/ingestions/preview` | `ingest:write` | 令牌或会话 | 存入前预览 |
| `getIngestion` | GET `/api/v1/ingestions/{id}` | `jobs:read` | 令牌或会话 | 查看入库进度 |
| `cancelIngestion` | POST `/api/v1/ingestions/{id}/cancel` | `ingest:write` | 令牌或会话 | 取消尚未完成的入库任务 |

**assets**（2）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `uploadAsset` | POST `/api/v1/assets` | `ingest:write` | 令牌或会话 | 上传私有文件 |
| `getAsset` | GET `/api/v1/assets/{id}` | `resource:read` | 令牌或会话 | 下载私有对象 |

**resources**（16）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listResources` | GET `/api/v1/resources` | `resource:read` | 令牌或会话 | 列出资源 |
| `batchUpdateResources` | POST `/api/v1/resources/batch` | `resource:write` | 令牌或会话 | 批量收藏、归档和加标签 |
| `batchDeleteResources` | POST `/api/v1/resources/batch-delete` | `resource:delete` | 令牌或会话 | 批量移到回收站 |
| `getResource` | GET `/api/v1/resources/{id}` | `resource:read` | 令牌或会话 | 读取资源元数据 |
| `updateResource` | PATCH `/api/v1/resources/{id}` | `resource:write` | 令牌或会话 | 修改用户可写字段 |
| `deleteResource` | DELETE `/api/v1/resources/{id}` | `resource:delete` | 令牌或会话 | 移到回收站 |
| `purgeResource` | POST `/api/v1/resources/{id}/purge` | `resource:delete` | 令牌或会话 | 永久删除并排队对象回收 |
| `getContent` | GET `/api/v1/resources/{id}/content` | `resource:read` | 令牌或会话 | 读取指定正文版本 |
| `createContentVersion` | POST `/api/v1/resources/{id}/content` | `resource:write` | 令牌或会话 | 保存用户排版或正文新版本 |
| `listContentVersions` | GET `/api/v1/resources/{id}/versions` | `resource:read` | 令牌或会话 | 列出不可变正文版本 |
| `activateContentVersion` | POST `/api/v1/resources/{id}/versions/{version_id}/activate` | `resource:write` | 令牌或会话 | 切换到已验证正文版本 |
| `listRelations` | GET `/api/v1/resources/{id}/relations` | `resource:read` | 令牌或会话 | 查看有证据的相关资源 |
| `listAnnotations` | GET `/api/v1/resources/{id}/annotations` | `resource:read` | 令牌或会话 | 列出高亮和笔记 |
| `createAnnotation` | POST `/api/v1/resources/{id}/annotations` | `resource:write` | 令牌或会话 | 创建高亮与笔记 |
| `refreshResource` | POST `/api/v1/resources/{id}/refresh` | `resource:write` | 令牌或会话 | 按目标更新元数据或派生内容 |
| `listRelatedResources` | GET `/api/v1/resources/{id}/related` | `resource:read` | 令牌或会话 | 相关的旧收藏（关联回忆） |

**annotations**（2）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `updateAnnotation` | PATCH `/api/v1/annotations/{id}` | `resource:write` | 令牌或会话 | 修改高亮与笔记 |
| `deleteAnnotation` | DELETE `/api/v1/annotations/{id}` | `resource:write` | 令牌或会话 | 删除高亮与笔记 |

**search**（1）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `searchKnowledge` | POST `/api/v1/search` | `search:read` | 令牌或会话 | 统一检索与带引用回答 |

**jobs**（2）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `getJob` | GET `/api/v1/jobs/{id}` | `jobs:read` | 令牌或会话 | 查询作业状态 |
| `retryJob` | POST `/api/v1/jobs/{id}/retry` | `ingest:write` | 令牌或会话 | 有界重试作业 |

**exports**（2）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `createExport` | POST `/api/v1/exports` | `export:write` | 令牌或会话 | 创建MD、JSON或CSV私有导出 |
| `getExport` | GET `/api/v1/exports/{id}` | `export:write` | 令牌或会话 | 查询导出任务与对象 |

**settings**（5）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `getAISettings` | GET `/api/v1/settings/ai` | `settings:admin` | 令牌或会话 | 读取不含密钥的AI设置 |
| `setAISettings` | PUT `/api/v1/settings/ai` | `settings:admin` | 令牌或会话 | 修改AI配置与预算 |
| `testAIProvider` | POST `/api/v1/settings/ai/test` | `settings:admin` | 令牌或会话 | 显式批准一次限额provider测试 |
| `getPreferences` | GET `/api/v1/settings/preferences` | — | 仅会话 | 读取个人偏好 |
| `setPreferences` | PUT `/api/v1/settings/preferences` | — | 仅会话 | 修改个人偏好 |

**tokens**（3）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listTokens` | GET `/api/v1/tokens` | `settings:admin` | 令牌或会话 | 列出API令牌元信息 |
| `createToken` | POST `/api/v1/tokens` | `settings:admin` | 令牌或会话 | 创建限权令牌、明文只返回一次 |
| `revokeToken` | DELETE `/api/v1/tokens/{id}` | `settings:admin` | 令牌或会话 | 立即撤销API令牌 |

**categories**（3）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listCategories` | GET `/api/v1/categories` | `resource:read` | 令牌或会话 | 列出分类 |
| `createCategories` | POST `/api/v1/categories` | `resource:write` | 令牌或会话 | 创建分类 |
| `updateCategories` | PATCH `/api/v1/categories/{id}` | `resource:write` | 令牌或会话 | 修改分类 |

**tags**（3）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listTags` | GET `/api/v1/tags` | `resource:read` | 令牌或会话 | 列出标签 |
| `createTags` | POST `/api/v1/tags` | `resource:write` | 令牌或会话 | 创建标签 |
| `updateTags` | PATCH `/api/v1/tags/{id}` | `resource:write` | 令牌或会话 | 修改标签 |

**auth**（8）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `bootstrap` | POST `/api/v1/auth/bootstrap` | — | 公开 | 仅初次初始化 |
| `login` | POST `/api/v1/auth/login` | — | 公开 | 登录并写HttpOnly会话cookie |
| `logout` | POST `/api/v1/auth/logout` | — | 令牌或会话 | 登出并撤销当前会话 |
| `currentUser` | GET `/api/v1/auth/me` | — | 令牌或会话 | 当前用户与工作区 |
| `register` | POST `/api/v1/auth/register` | — | 公开 | 凭邀请码注册，自动创建个人工作区 |
| `changePassword` | POST `/api/v1/auth/password` | — | 仅会话 | 修改登录密码（与保险箱主密码无关） |
| `listSessions` | GET `/api/v1/auth/sessions` | — | 仅会话 | 列出已登录的设备 |
| `revokeSession` | DELETE `/api/v1/auth/sessions/{id}` | — | 仅会话 | 让某个设备下线 |

**health**（2）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `liveness` | GET `/health/live` | — | 公开 | 进程存活检查 |
| `readiness` | GET `/health/ready` | — | 公开 | 核心依赖与schema就绪检查 |

**commands**（1）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listCommands` | GET `/api/v1/commands` | — | 令牌或会话 | 斜杠命令注册表 |

**vault**（7）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `getVaultKeys` | GET `/api/v1/vault/keys` | `vault:read` | 令牌或会话 | 读取保险箱密钥材料（包裹后的私钥与公钥） |
| `setVaultKeys` | PUT `/api/v1/vault/keys` | `vault:write` | 令牌或会话 | 首次设置或重新包裹保险箱密钥 |
| `listVaultItems` | GET `/api/v1/vault/items` | `vault:read` | 令牌或会话 | 列出保险箱条目（只有标签与元数据） |
| `createVaultItem` | POST `/api/v1/vault/items` | `vault:write` | 令牌或会话 | 写入一条密文 |
| `getVaultItem` | GET `/api/v1/vault/items/{id}` | `vault:read` | 令牌或会话 | 读取一条密文（客户端解密） |
| `replaceVaultItem` | PUT `/api/v1/vault/items/{id}` | `vault:write` | 令牌或会话 | 用新密文替换 |
| `deleteVaultItem` | DELETE `/api/v1/vault/items/{id}` | `vault:write` | 令牌或会话 | 删除密文（立即不可恢复） |

**reminders**（5）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `parseReminder` | POST `/api/v1/reminders/parse` | `reminder:read` | 令牌或会话 | 把一句话解析成时间与内容（不保存） |
| `listReminders` | GET `/api/v1/reminders` | `reminder:read` | 令牌或会话 | 列出提醒 |
| `createReminder` | POST `/api/v1/reminders` | `reminder:write` | 令牌或会话 | 创建提醒 |
| `updateReminder` | PATCH `/api/v1/reminders/{id}` | `reminder:write` | 令牌或会话 | 改时间、内容，或标记已处理、取消 |
| `deleteReminder` | DELETE `/api/v1/reminders/{id}` | `reminder:write` | 令牌或会话 | 删除提醒 |

**notifications**（6）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listNotificationChannels` | GET `/api/v1/notification-channels` | `reminder:read` | 令牌或会话 | 列出通知通道 |
| `createNotificationChannel` | POST `/api/v1/notification-channels` | `reminder:write` | 令牌或会话 | 添加邮件或 webhook 通道 |
| `deleteNotificationChannel` | DELETE `/api/v1/notification-channels/{id}` | `reminder:write` | 令牌或会话 | 删除通知通道 |
| `testNotificationChannel` | POST `/api/v1/notification-channels/{id}/test` | `reminder:write` | 令牌或会话 | 发送一条测试通知 |
| `listNotifications` | GET `/api/v1/notifications` | `reminder:read` | 令牌或会话 | 应用内通知 |
| `markNotificationsRead` | POST `/api/v1/notifications/read` | `reminder:write` | 令牌或会话 | 标记通知为已读 |

**connectors**（4）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listConnectors` | GET `/api/v1/connectors` | `settings:admin` | 令牌或会话 | 列出内网模型连接器 |
| `createConnector` | POST `/api/v1/connectors` | `settings:admin` | 令牌或会话 | 创建连接器并签发令牌 |
| `revokeConnector` | DELETE `/api/v1/connectors/{id}` | `settings:admin` | 令牌或会话 | 吊销连接器 |
| `rotateConnectorToken` | POST `/api/v1/connectors/{id}/rotate` | `settings:admin` | 令牌或会话 | 轮换连接器令牌，旧令牌立即失效 |

**connector-protocol**（3）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `connectorPoll` | POST `/api/v1/connector/poll` | — | 连接器令牌 | 连接器长轮询领取一个请求 |
| `connectorSubmitResult` | POST `/api/v1/connector/requests/{id}/result` | — | 连接器令牌 | 连接器回传结果 |
| `connectorExtendLease` | POST `/api/v1/connector/requests/{id}/extend` | — | 连接器令牌 | 生成时间较长时续租 |

**rules**（4）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listRules` | GET `/api/v1/rules` | `settings:admin` | 令牌或会话 | 列出自动规则 |
| `createRule` | POST `/api/v1/rules` | `settings:admin` | 令牌或会话 | 创建自动规则 |
| `updateRule` | PATCH `/api/v1/rules/{id}` | `settings:admin` | 令牌或会话 | 修改自动规则 |
| `deleteRule` | DELETE `/api/v1/rules/{id}` | `settings:admin` | 令牌或会话 | 删除自动规则 |

**feeds**（4）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listFeeds` | GET `/api/v1/feeds` | `resource:read` | 令牌或会话 | 列出订阅源 |
| `createFeed` | POST `/api/v1/feeds` | `resource:write` | 令牌或会话 | 添加订阅源 |
| `updateFeed` | PATCH `/api/v1/feeds/{id}` | `resource:write` | 令牌或会话 | 修改或暂停订阅源 |
| `deleteFeed` | DELETE `/api/v1/feeds/{id}` | `resource:write` | 令牌或会话 | 删除订阅源（已入库的条目保留） |

**imports**（7）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `listImports` | GET `/api/v1/imports` | `import:write` | 令牌或会话 | 列出导入记录 |
| `createImport` | POST `/api/v1/imports` | `import:write` | 令牌或会话 | 创建导入会话 |
| `getImport` | GET `/api/v1/imports/{id}` | `import:write` | 令牌或会话 | 导入进度与报告 |
| `registerImportFiles` | POST `/api/v1/imports/{id}/files` | `import:write` | 令牌或会话 | 登记一批文件，返回哪些需要上传 |
| `uploadImportFile` | PUT `/api/v1/imports/{id}/files/{file_id}/content` | `import:write` | 令牌或会话 | 上传一个已登记文件的内容 |
| `commitImport` | POST `/api/v1/imports/{id}/commit` | `import:write` | 令牌或会话 | 文件传完后开始入库 |
| `cancelImport` | POST `/api/v1/imports/{id}/cancel` | `import:write` | 令牌或会话 | 取消导入（已入库的条目保留） |

**usage**（1）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `getUsage` | GET `/api/v1/usage` | `usage:read` | 令牌或会话 | 当月用量与配额 |

**review**（1）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `getWeeklyReview` | GET `/api/v1/review/weekly` | `resource:read` | 令牌或会话 | 每周回顾 |

**admin**（17）

| 操作 | 方法与路径 | 权限 | 认证 | 说明 |
|---|---|---|---|---|
| `adminOverview` | GET `/api/v1/admin/overview` | `instance:admin` | 仅会话 | 后台总览 |
| `adminListUsers` | GET `/api/v1/admin/users` | `instance:admin` | 仅会话 | 用户列表 |
| `adminUpdateUser` | PATCH `/api/v1/admin/users/{id}` | `instance:admin` | 仅会话 | 停用、启用用户或调整管理员身份 |
| `adminListInvites` | GET `/api/v1/admin/invites` | `instance:admin` | 仅会话 | 邀请列表 |
| `adminCreateInvite` | POST `/api/v1/admin/invites` | `instance:admin` | 仅会话 | 创建邀请 |
| `adminRevokeInvite` | DELETE `/api/v1/admin/invites/{id}` | `instance:admin` | 仅会话 | 撤销未使用的邀请 |
| `adminListWorkspaces` | GET `/api/v1/admin/workspaces` | `instance:admin` | 仅会话 | 工作区、配额与用量 |
| `adminUpdateWorkspace` | PATCH `/api/v1/admin/workspaces/{id}` | `instance:admin` | 仅会话 | 调整配额或停用工作区 |
| `adminUsage` | GET `/api/v1/admin/usage` | `instance:admin` | 仅会话 | 按工作区与月份的用量明细 |
| `adminListJobs` | GET `/api/v1/admin/jobs` | `instance:admin` | 仅会话 | 全实例任务队列（只有状态与错误码） |
| `adminRetryJob` | POST `/api/v1/admin/jobs/{id}/retry` | `instance:admin` | 仅会话 | 重试失败任务 |
| `adminCancelJob` | POST `/api/v1/admin/jobs/{id}/cancel` | `instance:admin` | 仅会话 | 取消排队或卡住的任务 |
| `adminListConnectors` | GET `/api/v1/admin/connectors` | `instance:admin` | 仅会话 | 全实例连接器在线情况 |
| `adminSystem` | GET `/api/v1/admin/system` | `instance:admin` | 仅会话 | 系统状态：版本、数据库、存储、worker、本机模型、备份 |
| `adminListAudit` | GET `/api/v1/admin/audit` | `instance:admin` | 仅会话 | 审计日志 |
| `adminGetSettings` | GET `/api/v1/admin/settings` | `instance:admin` | 仅会话 | 读取实例设置 |
| `adminSetSettings` | PUT `/api/v1/admin/settings` | `instance:admin` | 仅会话 | 修改实例设置 |

共 113 个操作。
<!-- END:operations -->
