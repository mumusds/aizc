# 模块职责、接口与依赖规则

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 处理步骤契约表

本表按处理步骤列出输入、产物与禁止职责。后端代码的模块划分以文末的模块总表为准。

| 步骤 | 输入 | 输出/产物 | 禁止职责 |
|---|---|---|---|
| Identity | 会话/令牌 | actor、workspace、scopes | 不读正文、不发模型请求 |
| Intake | 原文本、文件 ID、来源 | ingestion/items、原输入 | 不等待网页抓取完成 |
| Intent | 原输入、显式 hints | 不可变原文+意图建议 | 不执行链接内容的指令 |
| Fetch | 验证后的 URL/捕获快照 | raw artifact、响应元信息 | 不携带浏览器 Cookie、不访问内网 |
| Parse | 原始对象、MIME | RawBlockDocument | 不访问网络、不覆盖对象 |
| Clean | raw blocks、站点规则 | 清洁 AST、清洗清单 | 不生成新的作者正文 |
| Enrich | AST、用户偏好、预算 | 摘要/标签/适配建议 | 不更改原文、权限或设置 |
| Catalog | 仓库 URL/外部 ID | project resource、aliases | 不运行仓库代码 |
| Link | 来源 block、目标资源 | 有证据的关系 | 不跨工作区引用 |
| Search | query、scope | results、片段、引用 | 不把未授权正文发给 LLM |
| Reader | AST version、annotation | 安全 DOM、锚点 | 不渲染未经消毒 HTML |
| Jobs | stage payload、lease | 状态与可重放产物 | 不把长 I/O 放数据库事务 |
| Export | 资源 ID 集、格式 | 私有导出对象 | 不自动公开第三方全文 |

## 2. 关键领域接口

```python
class ExtractionResult:
    blocks: list[RawBlock]
    provenance: SourceMetadata
    warnings: list[ExtractionWarning]
    fidelity: FidelityMetrics

class ProviderCapabilities:
    structured_output: bool
    embeddings: bool
    output_dimensions: list[int]
    vision: bool
    context_limit: int | None

class SearchHit:
    resource_id: UUID
    content_version_id: UUID | None
    block_ids: list[str]
    snippet: str
    reason_codes: list[str]
```

此代码展示接口含义，不是可直接运行的完整类型定义。字段最终从 contracts 生成/校验。错误采用 OpenAPI 的 `Error` 结构：code、message、retryable、trace_id、details，见 [接口](07_API.md) 第 1 节。

## 3. 依赖方向

routes → application use cases → domain ports；adapters 实现 ports。领域模型不能 import FastAPI、provider SDK 或前端组件；MCP 只调用 API。数据库仓储负责事务与权限隔离，外部 HTTP 只能经统一网络策略。

领域事件在同一事务内写为 job/outbox，事件类型至少包括 `ingestion.accepted/content.ready/enrichment.ready/project.refreshed/resource.deleted`。V1 以 jobs 表保存耐久事件，不再引入一个只有名字不同的独立 outbox 表。

## 4. 故障契约

Fetch 输出 `FETCH_BLOCKED` 时资源仍存在；AI 输出 `AI_UNAVAILABLE` 时清洁 AST 不回滚；embedding 失败只关闭语义检索，不关闭词法索引；Content 保真失败产生 `CONTENT_REVIEW_REQUIRED`，不激活破损版本；Scope 检查失败为 403/404，不能把它当作空列表成功。

每个模块至少配：正常路径、空输入、超限、取消、重复调用、权限不符、依赖不可用、恢复重放测试。新模块要有输入 Schema、输出 Schema、版本、指标和负责人（可用角色）。

## 5. 幂等与版本责任

Intake 的 HTTP 幂等由调用方 key+工作区+payload hash 控制；job 的幂等由 stage+item_id+pipeline_version+input_hash 控制；正文的幂等由 resource_id+source_hash+parser_version 控制。不同层不能共用一个含糊的“去重 ID”。

用户编辑需 `If-Match`/version 校验；AI 派生结果绑定用户元数据修订号，提交前重新检查。过期 AI 结果可以留作审计，不覆盖当前用户标签。

<!-- 2.0 增补 -->

## 2.0 增补：模块总表

后端按领域分模块，下表是完整清单，[架构](04_ARCHITECTURE.md) 第 6 节引用它。模块之间只通过各自的服务接口调用，不跨模块直接查表。vault、reminders、imports、ai.connector、admin、rules、feeds 是 2.0 新增的。

| 模块 | 负责 | 不允许 | 以后可替换的实现 |
|---|---|---|---|
| identity | 用户、会话、令牌、邀请、工作区 | 读取正文、发模型请求 | 单点登录 |
| ingestion | 存入请求、逐项状态、幂等 | 等网页抓取完成才返回 | — |
| fetch | 抓取、地址校验、归档 | 携带浏览器 Cookie、访问内网 | — |
| content | 解析、代码块归一化、AST、版本、批注 | 生成新的作者正文、改动冻结块 | — |
| ai | 模型条目、路由、出口、预算 | 更改原文、权限或设置 | — |
| ai.connector | 连接器令牌、请求队列、租约 | 把 local_only 的请求转给云端出口 | — |
| search | 分词、嵌入、召回、融合、问答 | 把未授权的正文发给模型 | 独立向量库 |
| vault | 密钥材料与密文的存取、按所有者隔离 | 任何解密、任何把密文交给模型或检索分块的调用 | — |
| reminders | 提醒的增删改、到点调度、通知发送与通道管理 | 直接读取资源正文（只取标题） | 浏览器推送 |
| imports | 导入会话、文件登记与按需上传、断点续传 | 按客户端给的路径写磁盘 | — |
| rules | 条件匹配与动作执行（存入管线的一个阶段） | 执行合同枚举之外的动作 | — |
| feeds | 订阅源的抓取与条目入库 | 绕过抓取出口与地址校验 | — |
| jobs | 队列、租约、重试 | 把长 I/O 放进数据库事务 | 独立队列 |
| admin | 运行元数据、审计、实例设置、用量与配额 | 读取任何内容表 | 计费 |
| storage | 对象存取、引用计数 | 不核对活引用就删除对象 | 对象存储服务 |

前端的三个共用包（command-core、vault-crypto、ui）见 [前端与扩展](15_FRONTEND_EXTENSION.md)。
