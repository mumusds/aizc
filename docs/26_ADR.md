# 架构决策记录 ADR

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## ADR-001｜模块化单体与独立worker｜接受

背景：个人应用需要长任务，但不需要一开始分布式平台。决定：同仓库领域模型，API与worker分进程，PostgreSQL持久队列。代价：自行实现租约/fencing；配套强制数据库集成测试。替代：Celery+Redis、Temporal在出现真实需求后再评估。

## ADR-002｜AST作为清洁正文事实源｜接受

Markdown-only容易丢复杂表格与锚点，HTML-only不安全且阅读不统一。决定：Raw不可变、Canonical AST不可变版本、MD/HTML确定性派生、AI摘要独立。代价：要维护Schema/renderer；收益：保真、可追溯、模板升级不重新改原文。

## ADR-003｜项目是一种Resource，不额外复制Entity｜接受

前期讨论有Resource/Entity双模型重叠风险。决定：项目/文章/网站/文档/笔记统一resources；Github subtype一对一，关系单表。非资源技术概念先用标签，不为泛化图谱提前付成本。

## ADR-004｜中文预分词+PG检索+受控向量｜接受

决定：同一分词词典对query/document预处理，用simple FTS+精确匹配/trigram；1024维profile隔离，先精确向量，必要时HNSW。代价：M0必须建立真实中文评测，不能依赖默认英语配置。

## ADR-005｜保存先行、AI可降级｜接受

决定：202只表示持久接收；基础正文/词法先可用，AI与向量延后；字段有来源与修订。代价：UI须明确partial；收益：不被模型可用性和账单绑架。

## ADR-006｜发现与收藏分离｜接受

文章中链接建立候选和关系，不默认全部进入saved。不递归导入README链接。代价：发现视图要去噪；收益：主动库保持干净、成本有界。

## ADR-007｜Web完整产品，PWA/桌面渐进增强｜接受

优先Firefox/Chromium扩展。PWA分享/原生壳不是V1必需；不承诺微信内置浏览器或iOS有完全一致操作链。

## ADR-008｜REST优先、stdio MCP薄适配｜接受

本地MCP通过API同权限读写；远程MCP OAuth单独版本，不把静态token方案冒充完整远程协议。代价：需要客户端兼容测试，收益：减少鉴权副本。

## ADR-009｜自主开发有界，不等于无限循环｜接受

一个supervisor，任务证据/预算/停止条件/断点状态，真实门禁失败不能降低标准。生产发布需显式授权。独立审计进程不是天然只读沙箱。

## ADR-010｜版本候选与运行验证分开｜接受

外部官方文档核验支持采用技术；只有真实环境执行后才写兼容矩阵PASS。文档包不编造镜像digest、LLM质量或恢复成绩。

新增ADR需写背景、选项、决定、代价、迁移方式、测试和影响文件；关键安全/范围变化需用户批准。

<!-- 2.0 增补 -->

## ADR-2.0｜2.0 规格的决定汇总｜接受

2.0 把全部产品与技术决定收拢成 28 条，锁在 `contracts/decisions.json`，每条注明依据的文档与不得再出现的旧说法（由 `validation/test_drift.py` 检查）。其中与 1.0 不同或新增的要点：

- **独立代码库，不 fork Karakeep**（决定 D01）。Karakeep 的许可证是 AGPL-3.0，修改后作为网络服务提供必须向使用者提供源码，与产品化方向冲突（[S21](30_SOURCES.md#s21)）。吸收它的功能思路，自己实现。
- 从“收藏入口加搜索入口”改为**一个命令栏**。
- 从“个人单工作区”改为**邀请制多用户**，行级隔离从第一次建表开始。
- 从“中文界面”改为**中英文双语**。
- 新增保险箱（客户端加密）、内网模型连接器、提醒与待看、导入与命令行工具、管理后台、设计基准。

下表由 `contracts/decisions.json` 生成。

<!-- BEGIN:decisions -->
| 编号 | 主题 | 决定 | 依据文档 |
|---|---|---|---|
| D01 | 独立代码库 | 知藏是独立代码库。可以参考 Karakeep 的功能与交互，不得复制或改写其源码，不得以 fork 为起点。 | `docs/00_PRODUCT_CHARTER.md`、`docs/26_ADR.md` |
| D02 | 技术栈 | 后端 Python 3.12 + FastAPI + Pydantic + SQLAlchemy/Alembic；数据库 PostgreSQL 17 + pgvector + pg_trgm；前端 React + TypeScript + Vite；浏览器扩展 WebExtension（Firefox、Chromium）。 | `docs/04_ARCHITECTURE.md` |
| D03 | 模块化单体 | API 与 worker 同仓库、同领域模型、分进程运行；任务队列用 PostgreSQL 表加 SKIP LOCKED 与租约。V1 不引入 Redis、独立向量库、消息队列、图数据库、微服务。 | `docs/04_ARCHITECTURE.md`、`docs/16_BACKEND_JOBS.md` |
| D04 | 单输入框 | 首页只有一个输入框（命令栏），存入、搜索、提问、备忘、加密都从这里发起。不存在与之并列的第二个主入口。浏览器扩展的快捷键调出的是同一个输入框。 | `docs/14_UI_UX.md`、`docs/31_COMMAND_BAR.md` |
| D05 | 斜杠命令注册表 | 共 15 个斜杠命令，唯一事实源是 contracts/commands.json。每个命令可用中文名、拼音首字母、全拼、英文名调出，常用命令另有单字母。前后端与扩展都从注册表生成命令菜单，不得各写一份。 | `docs/31_COMMAND_BAR.md` |
| D06 | 自动识别规则 | 不带命令时按固定规则识别模式：命中自动加密规则为加密；带文件、图片或链接为存入；单行且以问号结尾为提问；多行或超过 120 个字符为存入；其余短文本为搜索；使用者可以在设置里把这一条改为存为备忘（short_text_enter=memo），模式标签在回车前照样显示将要执行的动作。规则是确定性的，不调用模型。 | `docs/31_COMMAND_BAR.md` |
| D07 | 界面用词与内部类型 | 界面“笔记”对应内部 document；界面“备忘”“片段”对应内部 note（subtype=memo\|snippet）；“网页”=article；“网址”=website（subtype=bookmark，视频为 subtype=video）；“开源”=project；另有 image 与 secret。 | `docs/06_DATABASE.md`、`docs/02_FUNCTIONAL_SPEC.md` |
| D08 | 待看与提醒各管各的 | 待看是内容上的一个状态：只有“未看”“已看”两种，用 resources.read_later_at 与 read_later_done_at 表示，不带提醒。提醒是独立的一类记录（reminders 表）：一个时间加一段文字，只通过 /提醒 命令或提醒页创建，不挂在任何内容上。备忘不带提醒功能。三者互不依赖。 | `docs/33_REMINDERS_READ_LATER.md` |
| D09 | 视频只存元数据 | 视频链接只保存链接、标题、简介，不下载视频，不做转写。 | `docs/09_INGESTION_PIPELINE.md` |
| D10 | 正文四层 | 原件、抽取、清洁正文（Canonical AST）、AI 派生四层分离。AST 是清洁正文的唯一事实源；AI 只能提出白名单内的结构操作，不得改写正文。 | `docs/10_CONTENT_READER.md` |
| D11 | 代码块归一化 | 正文提取之前先做代码块归一化：识别容器、去行号与装饰、还原换行与缩进、标注语言、冻结。冻结块的任何字符不得被后续清洗或模型改动。 | `docs/36_CODE_BLOCK_FIDELITY.md` |
| D12 | 保险箱加密 | 保险箱内容在客户端加密，服务器只保存密文。信封：随机数据密钥用 AES-256-GCM 加密内容，数据密钥用用户公钥（X25519 sealed box）封装；私钥由主密码经 Argon2id 派生的密钥包裹。存入不需要解锁，读取必须解锁。密文不进入任何模型、向量、全文索引。 | `docs/32_VAULT_ENCRYPTION.md` |
| D13 | 自动加密 | 短输入（不超过 5 行且不超过 300 个字符）命中密钥、账号密码、连接串、IP、邮箱规则时自动加密，不询问，可一键撤销。单独的 IP 或邮箱属于弱信号，默认也加密，用户设置可改为只提示。检测与标签生成全部在客户端用规则完成。 | `docs/32_VAULT_ENCRYPTION.md` |
| D14 | 三处模型与隐私策略 | 模型分三处：第三方云端大模型、云主机本机小模型（嵌入与重排）、用户内网大模型（经连接器）。每个资源有 ai_policy。默认值：project、article、website 为 remote_allowed；document、note、image 为 local_only；secret 恒为 disabled 且不可更改。 | `docs/12_AI_PROVIDERS_PROMPTS.md` |
| D15 | 嵌入在云主机本机 | 嵌入与重排由云主机本机的小模型完成，向量固定 1024 维，一个工作区同一时刻只有一个 active 的 embedding profile。 | `docs/13_SEARCH_RECOMMENDATIONS.md`、`docs/06_DATABASE.md` |
| D16 | 内网模型连接器 | 连接器运行在用户内网，只发起出站 HTTPS 长轮询，只调用配置中写定的一个模型地址，只接受 chat 能力请求。连接器离线时任务排队等待；对 local_only 内容绝不改发云端模型。 | `docs/34_MODEL_CONNECTOR.md` |
| D17 | 多用户地基 | 数据从第一次建表起按工作区行级隔离。V1 为邀请制：实例管理员创建邀请，用户注册后获得自己的工作区。开放注册、计费、单点登录属于 V1.1 以后。 | `docs/17_SECURITY_PRIVACY.md`、`docs/38_ADMIN_CONSOLE.md` |
| D18 | 境外云部署 | 部署在境外云服务器：Docker Compose，Caddy 反向代理提供 HTTPS，数据库只在内部网络，worker 无入站端口。抓取出站必须经过地址校验与出口限制。 | `docs/21_DEPLOYMENT.md` |
| D19 | 中英文双语 | 界面提供简体中文与英文两套文案，从第一行界面代码起使用国际化目录（contracts/i18n）。检索支持中英文混合。AI 生成的简介与标签默认使用用户界面语言。 | `docs/37_I18N.md` |
| D20 | 浏览器扩展 | 扩展提供四种收藏动作（文章、网址、图片、选中内容），支持在弹出的输入框中粘贴或拖入剪贴板文字、图片、文件，并有全局快捷键调出与网页端相同的命令栏。先支持 Firefox 与 Chromium。 | `docs/15_FRONTEND_EXTENSION.md` |
| D21 | 接口与 MCP | REST 优先，机器合同为 contracts/openapi.yaml。V1 提供本地 stdio MCP 薄适配，协议基线 2026-07-28。远程 MCP（Streamable HTTP 加授权）属于 V1.1。 | `docs/08_MCP_INTEGRATION.md` |
| D22 | 发现与收藏分离 | 文章中提到的项目默认进入发现库（library_state=discovered），不自动收藏；/开源 命令显式要求时才全部收藏。 | `docs/09_INGESTION_PIPELINE.md` |
| D23 | 导入 | 网页端 /导入 支持文件与文件夹；大目录用命令行工具分批、断点续传导入。支持 Obsidian 仓库、印象笔记导出目录、浏览器书签文件、链接清单。Markdown 引用的本地图片随文档上传并改写引用。 | `docs/35_IMPORT_CLI.md` |
| D24 | 设计系统与产品名 | design/tokens.css 与 contracts/design-tokens.json 是视觉事实源；design/ 下的三个可用原型（网页端、浏览器扩展、管理后台，清单见 design/pages.json）是界面与交互的验收基准。实现的界面必须使用同一套令牌，结构、文案与操作结果以原型为准。产品全名是“知藏 — AI 智能知识收藏系统”，界面标题与文档标题都这样写；首页口号是“随手存，随时找。” | `docs/39_DESIGN_SYSTEM.md` |
| D25 | 自主开发边界 | 开发由 AI 编程代理在专用虚拟机内以全自动模式执行。虚拟机内不放生产凭据与真实私人数据；代理只推送工作分支，不直接推送主分支；人在 .ai/approvals.json 打开 merge_to_main 后，代理按 docs/40 的条件经 PR 合并，开关关着时由人合并；部署由人完成；里程碑检查点由 .ai/checkpoints.json 控制。 | `docs/40_AUTONOMOUS_DEV_VM.md`、`goal.md`、`AGENTS.md` |
| D26 | 管理后台范围 | V1 管理后台包含：总览、用户与邀请、工作区与用量配额、任务队列、模型与连接器、审计日志、系统设置。管理员只能看到运行元数据，看不到任何工作区的正文、备注与保险箱内容。 | `docs/38_ADMIN_CONSOLE.md` |
| D27 | 提醒通知通道 | 提醒通过应用内通知、邮件、用户配置的 webhook（机器人回调地址）发送。浏览器推送为可选增强，不作为 V1 验收条件。 | `docs/33_REMINDERS_READ_LATER.md` |
| D28 | 范围冻结 | V1 范围以 contracts/requirements.json 中 release=V1 的条目为准。开发中发现的新想法记入 tasks/IDEAS.md，不得直接实现。 | `goal.md` |
<!-- END:decisions -->

以后新增决定：在本文件追加一条 ADR（背景、选项、决定、代价、迁移方式、测试、影响的文件），再改合同。28 条锁定决定的修改需要人批准。

## ADR-011｜2.1 合同勘误｜接受

**背景。** 开工前通读规格（2026-11-29），发现机器合同之间、合同与锁定决定之间有十二处会直接卡住实现的矛盾。这次只让合同符合决定与文档的原意，不改 28 条锁定决定；规格版本仍是 2.1。

**决定。**

1. **提醒通知按轮去重。** `notifications` 加 `reminder_revision`，去重改为部分唯一索引 `notifications_dispatch_once`：同一提醒的同一轮（revision）在同一通道只发一次。原来的唯一约束让“稍后提醒”之后发不出第二次，还让每个工作区只能存一条导入或系统通知。通道被删除时它的投递记录一并删除；原来是置空，置空后会被当成应用内通知。
2. **管理员的边界落到列上（D26）。** 八条 `instance_admin_read` 策略改为只对表的 owner（迁移角色）生效；应用经由八个只列元数据的 `admin_*` 视图读，视图上的触发器拒绝写入。原来整行可读，管理员读得到 `ingestions.raw_payload`、`connector_requests.request`、`ai_runs.result`、`jobs.payload`。重试与取消只经由 `admin_job_action(job_id, action)`：SECURITY DEFINER 函数，只允许 failed → queued 与 queued、retry_wait、running、blocked → cancelled，只改状态类字段，不对 PUBLIC 开放。原来管理员对任务只读，`adminRetryJob`、`adminCancelJob` 无法实现。`AdminJob.stage` 取 `jobs.payload` 里的 `stage`，没有时用 `type`。
3. **令牌不能带 `instance:admin`。** `api_tokens` 加检查约束；`TokenInfo.scopes` 与 `TokenRequest` 一致。原来 `TokenInfo` 只列了 8 种权限，带保险箱权限的令牌列出时不符合合同。
4. **命令注册表。** `links` 加入网址命令的别名（D05：英文名要能调出命令）。每个存入类命令写明不带内容时做什么（`empty_action`，取值见新增的 `empty_actions`），与原型的行为一致；`/备忘` 的方向改为存、取；`/网页` 的说明与 `accepts_files` 一致（txt、md）。命令向量新增三条。
5. **正文来源加 `feed`。** `contracts/content.schema.json` 与 OpenAPI 的 `ContentDocument` 与枚举、建表脚本一致，订阅源抓来的文章能通过校验。
6. **保险箱明文按字节限长。** 真正的上限是序列化后不超过 1,048,560 字节，密文因此不超过 1 MiB；`text` 的字符上限从 700,000 降到 262,144，只作粗筛。原来 70 万个汉字符合格式却存不进去。
7. **R044、T044 的验收引用**改为实际存在的 `contracts/vectors/vault_envelope.json`。
8. **检索块的定位字段。** `search_chunks` 加 `heading_path`、`parent_block_id`、`spans`（每个块内的字符区间，代码块另带行范围）；`chunker_version` 定义为分块器、tokenizer、词法分词 pipeline 的复合版本。原来 A05 要求的定位字段无处存放。
9. **三个创建接口的幂等键。** `vault_items`、`reminders`、`import_sessions` 加 `idempotency_key` 与 `payload_hash`，保险箱按所有者唯一。原来这三个接口要求 Idempotency-Key，却没有地方记录。
10. **回答的状态。** `SearchAnswer` 加 `status`：answered 至少带一条引用；no_evidence（收藏里没有依据）与 vault_only（问的是保险箱里的内容）不带引用。取值放进 `contracts/enums.json` 的 `answer_statuses`。原来至少一条引用是硬性的，提示词要求的“无答案”表达不出来。
11. **冻结哈希不含代码块的语言标注。** `set_code_language` 是模型唯一能做的代码块改动；原来的哈希包含 `language`，改一次语言整个版本就会作废。参考实现新增 `frozen_hash`。
12. **连接器凭令牌找到自己。** `model_connectors` 加 `connector_token_lookup` 策略：认证中间件把令牌哈希写进 `app.connector_token_hash`，只能查到对应的那一行，再按常规设置工作区。原来连接器请求没有工作区上下文，在强制行级安全下查不到自己。

**考虑过的另一个做法。** 管理员边界可以保留整表只读，靠接口代码只取元数据列，同时改掉“数据库策略不放行”的说法。没有采用：D26 写死了管理员看不到内容，管理后台文档也承诺由数据库保证。

**代价。** 建表脚本多了八个视图、两个函数、八个触发器。生产里迁移角色必须是表与视图的 owner；`vector` 不是受信任扩展，由数据库管理员预先建好两个扩展（见 `database/roles.example.sql`）。

**迁移方式。** 还没有任何部署过的数据库，直接改 `database/001_initial.sql`，与 2.1 去掉 `reminders.resource_id` 的做法相同。第一次部署之后，表结构的修改一律追加新的迁移文件。

**测试。** `validation/test_database_live.py` 从 20 个用例增加到 27 个，其中一个按生产的角色关系（owner 没有 BYPASSRLS）另建一个库重跑管理员路径；`validation/test_contracts.py` 新增枚举一致、英文名可调出、`empty_action` 必填、管理员视图与函数的静态检查；`validation/test_reference.py` 新增两个；`contracts/examples.json` 新增 7 个示例。

**影响的文件。** 合同：`database/001_initial.sql`、`database/roles.example.sql`、`contracts/openapi.yaml`（及 `contracts/openapi.json`）、`contracts/commands.json`（及 `design/commands.js`）、`contracts/enums.json`、`contracts/content.schema.json`、`contracts/vault-plaintext.schema.json`、`contracts/vectors/command_match.json`、`contracts/examples.json`、`contracts/requirements.json`、`tasks/BACKLOG.json`。文档：06、07、11、13、16、26、29、31、32、33、34、36、38、04 号文档，`database/README.md`，`prompts/answer.md`。验证：`validation/reference.py` 与三个测试文件，`scripts/gen_docs.py` 的表头。

**这次没有处理的。** 通读报告里其余问题（部署模板里 api 能直接上网、caddy 与 db 没有加固、首页 HTML 拿不到 CSP，`Error.user_action` 与错误信封不一致，若干文档措辞）留待相关任务时按同一流程处理。

## ADR-012｜部署模板加固与发布前的剩余勘误｜接受

**背景。** ADR-011 留下的问题，2026-11-29 经用户授权一并处理。部署模板第一次用真实容器启动验证，又暴露出两个原有的错误。

**决定。**

1. **网络。** 新增 internal 网络 web，只连接 caddy 与 api；api 离开能出网的 edge。api 加入 models 网络，检索时调用本机的嵌入与重排（D15：搜索不依赖用户家里的机器）；生成类模型调用仍然只在 worker。能出网的只剩 caddy（申请证书）与出口代理。
2. **容器全部非 root。** caddy 以 10001 用户运行，用容器内的 sysctl 放开低端口，不需要任何 capability；证书目录 ops/state/caddy 由部署者建好并交给 10001。db 直接以镜像里的 postgres 用户启动，根文件系统只读。Compose 在非 swarm 模式下不支持改密钥文件的属主，密钥文件按容器用户设属主、权限 0400（`docs/21_DEPLOYMENT.md` 第 4 节）。
3. **迁移凭据分开。** 新增一次性的 migrate 服务（ops profile），只拿迁移角色的 `migrator_config`；运行中的 api 与 worker 拿不到它。
4. **Caddyfile。** 原来 `try_files` 在指令顺序里排在 `reverse_proxy` 之前，所有 `/api/*` 请求都被改写成 `/index.html`，改用互斥的 `handle` 分流。前端静态页的内容安全策略由 Caddy 设置（它们不经过 api），接口响应不带这条。请求体上限改为 26 MiB：单个请求最多一个文件（25 MiB）加表单开销，原来的 100MB 既不是上传接口的真实上限，单位也与 MiB 不符。
5. **tmpfs 写法。** 原模板五个服务的 `tmpfs: [/tmp:size=…,mode=1777]` 没加引号，YAML 在逗号处把它拆成两项，容器无法启动。全部加引号，静态测试检查每一项都是绝对路径。
6. **工具。** 参考连接器的 `--check` 原来用子串判断成功，“模型：不可用”也含“可用”，模型不可用时仍返回 0，改为整行比对。db 档加版本检查，不是 PostgreSQL 17 直接判失败（G3 的要求）。`scripts/verify.py` 的结果改写到 `reports/runtime/<run_id>/`，与 `goal.md` 的证据目录一致；文件清单跳过本机编程代理的 `.claude/` 配置，并按勘误后的内容重新生成 `MANIFEST.json`。
7. **错误信封与文档措辞。** 模块合同里的错误字段对齐 OpenAPI 的 `Error`；二十余处文档措辞按“决定 > 合同 > 原型 > 文档”对齐，清单见变更记录。

**验证。** caddy 与 db 用真实容器启动（caddy 2.11.9，pgvector/pgvector:pg17）：两个容器的进程都不是 root，有效 capabilities 为零，NoNewPrivs 为 1，根文件系统只读；静态页带内容安全策略，`/api/*` 与 `/health/*` 到达 api 且不带这条；正好 26 MiB 的请求放行，28 MB 返回 413；按 api 配置启动的替身服务访问外网报网络不可达。应用与本机模型的镜像还不存在，整套拓扑没有完整启动过。

**代价。** 部署多了两步手工准备（证书目录与密钥文件的属主）。部署机的 Docker 客户端不能配置代理，否则代理变量会被注入容器、Caddy 会把转发给 api 的请求送到代理。

**影响的文件。** `ops/compose.production.template.yaml`、`ops/Caddyfile`、`ops/README.md`、`ops/.env.example`、`.gitignore`、`connector/zhicang_connector.py`、`scripts/verify.py`、`MANIFEST.json`、`validation/` 下三个测试文件与 `validation/README.md`，以及部署、架构、数据库、风险等文档。

## ADR-013｜六个待定事项的决定｜接受

**背景。** ADR-012 之后还剩六个需要人拍板的事项。2026-11-29 用户要求先给出有依据的建议、再按建议执行。判断依据有两条：一是“锁定决定 > 合同 > 原型 > 文档”的优先级；二是出错代价是否对称、能否撤回。

**决定。**

1. **短文本回车存为备忘：补全，修订 D06。** 这个设置是 2.0 评审时有意定下的（见变更记录“2.0 制作过程中改正的问题”第 1 条），建表脚本、OpenAPI 的 Preferences 和原型的设置页里都有，只是 D06 漏写了，自动识别、向量与两份实现也没跟上，原型在这个设置下显示“搜索”却存成备忘。删掉它要同时改合同、原型和设置页，等于推翻一个评审过的决定；补全只需要改识别规则、向量、两份实现和原型。补全后仍然满足“回车前就知道结果”。改动：`contracts/enums.json` 的 auto_modes 加入 memo；`contracts/vectors/mode_detect.json` 新增 7 条带 `short_text_enter` 的用例；参考实现与 JavaScript 命令核心实现第 5 条的分支；原型把设置传给识别，Tab 在当前模式与搜索之间切换。D06 的陈述补上这一句，记为 2.1 修订（用户以“按建议执行”批准）。
2. **检索与问答的数值门槛**写进 `docs/19_EVALUATION_DATA.md` 第 4 节。绝对下限：精确名字与网址首位命中 100%（确定性规则），Recall@10 ≥ 0.85，nDCG@10 ≥ 0.70，MRR ≥ 0.65，中、英、跨语言子集 Recall@10 各 ≥ 0.75。相对要求：混合检索的 nDCG@10 高于只用关键词，配对 bootstrap 95% 置信区间下界大于 0。硬约束：must_not_return 为零。问答：无答案的正确拒答 ≥ 0.90，有答案的误拒 ≤ 0.15，引用原文 100% 可校验，人工抽检引用支撑 ≥ 0.90。统计口径：100 条查询时单个比例的置信区间约 ±0.07，所以绝对下限看点估计、比较看置信区间，保留集与开发集相差不超过 0.10。这些是初始目标，改动要有数据并写 ADR。R012、R013、R014 的验收引用这一节。
3. **第一次自动加密时还没设置保险箱。** `docs/32_VAULT_ENCRYPTION.md` 早已规定在第一次存入密文时设置主密码。这里写明：首次设置由使用者自己的存入触发，不是主动引导，所以不违反“不打扰”；也不违反 D13 的“不询问”：从不问要不要加密，也不提供明文退路。设置完成前不发出任何请求；取消就什么都不存，文字留在命令栏；设置完成后自动接着存。原型照此改为取消时把文字交回命令栏。同时写明撤销加密：回执还在时客户端内存里仍有明文，撤销不需要解锁。标签超过 200 个码点时取前 199 个加“…”，两份实现与向量同步。
4. **导入的模型隐私：默认 local_only，导入时可选按类型默认，导入后可整批改回。**
   - 最初的判断是“按类型默认（D14）”，依据之一是“原型的导入页按类型处理”。复核时发现这条依据不对：原型导入页的文案明确写着“导入的内容默认只由内网模型处理”，它导入书签时没套用 local_only，是原型自身前后不一致。`docs/35_IMPORT_CLI.md` 也写的是 local_only，所以原作者的意图是一致的。
   - 实质理由是出错代价不对称。批量导入时没人逐条看，书签里常混着内网地址和“知道链接就能看”的私人文档。把内容发到云端撤不回；先不外发，最多是简介与标签晚一点有，随时可以改回。
   - D14 规定的是逐条存入时的类型默认；导入时的整批选择写在每个资源自己的 ai_policy 上，在取值顺序里排在类型默认之前，不冲突。
   - 改回要便宜，这个决定才站得住：`BatchPatch` 新增 set_ai_policy（一次最多 200 个资源，密文跳过）。ImportCreate 的 ai_policy 默认 local_only；整批选项原来无处保存，`import_sessions` 加 `options` 与 `hints` 两列。原型的导入改为照它自己的文案写 local_only。有效策略的取值顺序写进 `docs/12_AI_PROVIDERS_PROMPTS.md`。
5. **部署演练的授权：现在不批。** 应用还不存在，提前批准没有东西可部署，只会让授权长期敞开。到 T036 时由人按 `docs/21_DEPLOYMENT.md` 的建议临时批准、演练后收回。`.ai/approvals.json` 只能由人修改。
6. **连接器健壮性与规格空白。** 处理会卡住实现或涉及安全的部分：
   - 参考连接器：模型返回的 finish_reason 不是 stop 或 length 时按错误回报；配置的数值、长度、地址按 schema 校验，不合法就拒绝启动。
   - 合同：ConnectorWork 序列化后不超过 1 MiB；`SearchRequest.answer_sources` 支持只用允许云端的内容回答，disabled 的内容从不进入回答。
   - 接口与 MCP 收到短输入里的强信号明文时返回 422 `secret_in_plaintext`，不保存；服务端不代为加密，否则就经手了明文。
   - 连接器请求的领取期限、租约与等待状态；正文少于 500 个字符时降为网址（Mozilla Readability 的默认阈值）；代码围栏至少 3 个反引号（CommonMark）。
   - 敏感规则的每一种前缀与关键字都补了向量（原来有 13 项没有任何用例），完整清单以向量为准。

   其余小空白记进 `docs/25_RISKS_ASSUMPTIONS.md`，留给对应任务。同一工作区成员能看到密文标签的问题，V1 每人一个工作区，碰不到，开放多成员工作区之前必须解决。

**影响的文件。**
- 合同：`contracts/decisions.json`（D06）、`contracts/enums.json`、`contracts/vectors/mode_detect.json`、`contracts/vectors/secret_detect.json`、`contracts/openapi.yaml`（及 json）、`contracts/examples.json`、`contracts/requirements.json`、`tasks/BACKLOG.json`、`database/001_initial.sql`。
- 实现与原型：`validation/reference_v2.py`、`design/command-core.js`、`design/core.js`、`design/web/app.js`、`design/web/app2.js`、`connector/zhicang_connector.py`。
- 测试：`validation/` 下的测试。
- 文档：说明文档十余份。

## ADR-014｜任务状态可以前进；文件清单不收构建产物｜接受

**背景。** 开始 T000 之前核对验证工具，发现两处会挡住实现本身：

1. `validation/test_contracts.py` 断言全部任务的状态都是 planned、`.ai/state.json` 的 completed_tasks 为空、current_task 固定为 T000。这是开发包交付时的快照。但 AGENTS.md 要求每完成一个任务就更新任务状态与 `.ai/state.json`，照做的第一步就会让 docs 档失败。两处规定互相矛盾。
2. `scripts/verify.py` 的文件清单收录磁盘上的全部文件。有了应用工程以后，`dist/`、`.mypy_cache/`、`.ruff_cache/` 这类不进版本库的构建产物也会被收进清单，干净检出后清单就对不上了。

另外，`docs/04_ARCHITECTURE.md` 第 10 节把 tests/ 写在 backend/ 下，`quality/gates.json` 的命令却是仓库根目录的 `tests/unit`、`tests/contract` 等。

**决定。**

- 任务状态取 planned、in_progress、blocked、done 四种。测试不再断言“什么都没做”，改为断言状态前后一致：进行中与已完成的任务，依赖必须全部是 done；`.ai/state.json` 的 completed_tasks 等于状态为 done 的任务；current_task 是一个依赖已满足、尚未完成的任务，全部完成时为空；同时进行的任务不超过 `.ai/budget.json` 的 max_parallel_writers。检查点未批准、`.ai/approvals.json` 全部为否这两条断言原样保留。
- 文件清单跳过 `dist`、`.mypy_cache`、`.ruff_cache` 三类目录。
- 产品测试放在仓库根目录的 `tests/` 下，按 `quality/gates.json` 分目录；`docs/04_ARCHITECTURE.md` 第 10 节照此改写。

**代价。** 状态检查从“固定值”变成“一致性”，代理改错状态时依然会被拦住，但不再能证明“规格包从未被动过”；这一点由 Git 历史与 manifest 档承担。

**影响的文件。** `validation/test_contracts.py`、`scripts/verify.py`、`docs/04_ARCHITECTURE.md`、`docs/40_AUTONOMOUS_DEV_VM.md`。不新增接口、表、命令、类型、枚举值。

## ADR-015｜由代理合并 PR｜接受

**背景。** D25 原来规定代理只推送工作分支，合并与部署都由人做。2026-11-29 用户决定开发期间由 AI 合并 PR，并明确批准修改这条锁定决定。同一天核实：仓库是 GitHub 免费套餐的私有仓库，服务端的分支保护与规则集都用不了（接口返回 403），用户打算以后升级。

**选项。** 一是保持原样，每个 PR 等人合并，人成了每个任务的瓶颈。二是代理直接推送主分支，没有审查点，也没有绑定验证过的提交。三是代理只经 PR 合并，合并前满足固定条件，总开关在人手里。

**决定。** 取第三种。

- D25 改为：代理只推送工作分支，不直接推送主分支；人在 `.ai/approvals.json` 打开 merge_to_main 后，代理按 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节的条件经 PR 合并；开关关着时由人合并；部署仍由人完成。
- 合并条件：用合并提交保留原子提交；在 PR 的最新提交上本轮跑过各档验证与已建立的门禁，接上 CI 后 CI 也要通过；用 `--match-head-commit` 绑定验证过的提交；基于最新主分支；不越过未批准的硬检查点；PR 不夹带代理对授权与批准字段的改动。
- `.ai/approvals.json` 仍只由人修改，代理不把 merge_to_main 改成 true。测试允许它为 true 或 false，其余四项照旧必须为否。
- 主分支保护：升级以后设“只能经 PR 合并、禁止强推与删除、对管理员生效”，接上 CI 后加必需检查；在那之前用虚拟机里的 pre-push 钩子拦住推送与删除主分支。

**代价。** 代理合并的 PR 没有人逐个审阅，问题要靠门禁与硬检查点发现。在服务端保护生效之前，令牌本身仍有越过这些条件的能力，约束靠规则与本机钩子。

**迁移方式。** 用户在 `.ai/approvals.json` 把 merge_to_main 改为 true 之前，代理照旧开 PR 等人合并；本次的 PR #1、#2 由用户在对话中直接指示合并。

**测试。** `validation/test_contracts.py` 检查 merge_to_main 是布尔值、其余授权为否；`validation/test_drift.py` 检查旧说法不再出现在任何文件里。

**影响的文件。** `contracts/decisions.json`（D25）、`AGENTS.md`、`goal.md`、`docs/40_AUTONOMOUS_DEV_VM.md`、`docs/29_REVIEW_CHANGELOG.md`、`validation/test_contracts.py`、`validation/test_drift.py`（修订过的决定加上 D25）。不新增接口、表、命令、类型、枚举值。

## ADR-016｜会话表补两列；数据库归迁移角色所有｜接受

**背景。** 开始 T025 时发现两处合同挡住实现：

1. `contracts/openapi.yaml` 的 Session（listSessions 返回的设备列表）要求 client（由 User-Agent 归纳的设备描述）与 last_seen_at（最近使用时间），`database/001_initial.sql` 的 sessions 表没有这两列。不改表就只能编造这两个值。
2. `database/roles.example.sql` 没给迁移角色在 public 模式建表的权限。PostgreSQL 15 起 public 只对数据库 owner 开放 CREATE，迁移角色照这个文件执行会失败。`validation/test_database_live.py` 自己建库时用的是“数据库归迁移角色所有”，与示例文件不一致。

**选项。** 第一处：加两列，或从接口合同删掉这两个字段。删字段后设备列表只剩登录时间，看不出是哪台设备。第二处：给迁移角色单独授予 public 的 CREATE，或把数据库交给迁移角色。

**决定。** 2026-11-29 用户同意改表（数据库还没有在任何地方部署过，按 `database/README.md` 直接改 `001_initial.sql`）。

- sessions 加 `client text NOT NULL DEFAULT '' CHECK(char_length(client) <= 100)` 与 `last_seen_at timestamptz NOT NULL DEFAULT now()`。schema_metadata 仍是 0001。
- `roles.example.sql` 加 `ALTER DATABASE techvault OWNER TO techvault_migrator`。迁移角色因此能在 public 建表，也能建 alembic 模式存放迁移工具的版本表；运行角色对 alembic 模式没有任何权限，public 里仍然只有合同里的 45 张表。
- 应用配置文件的键写进 `docs/21_DEPLOYMENT.md` 第 4 节。

**代价。** last_seen_at 最多每 5 分钟更新一次，不是精确到每个请求。迁移角色拥有数据库，权限比只拥有表更大；它的凭据只给一次性的 migrate 任务，运行中的 api 与 worker 拿不到。

**迁移方式。** 没有已部署的库，不需要数据迁移。

**测试。** db 档照旧在 PostgreSQL 17 上执行建表脚本；`tests/integration` 在按 `roles.example.sql` 建角色、由迁移角色执行 Alembic 迁移的库上重跑 `validation/test_database_live.py` 的全部用例；`tests/security` 检查设备列表的两个字段来自真实请求。

**影响的文件。** `database/001_initial.sql`、`database/roles.example.sql`、`database/README.md`、`docs/06_DATABASE.md`、`docs/21_DEPLOYMENT.md`、`docs/29_REVIEW_CHANGELOG.md`。不新增接口、命令、类型、枚举值。

## ADR-017｜里程碑按自己的门禁出关；门禁命令可执行；证据摘要入库；清单只收开发包｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 A5、A6、C1、P-H2、P-M10）发现四处让长任务按字面执行不下去：

1. 每个里程碑的退出条件都写“本里程碑涉及的门禁在当前提交上真实通过”，哪些门禁算“涉及”没有定义。唯一的机器映射是需求的 gate 字段，按它推，M0 要 G9（独立审计，T099 才产出），M1 要 G5（真实模型，需要人的授权）。照字面执行，M0 要等到 M7 才能出关。
2. `quality/gates.json` 的命令写 `python`，开发虚拟机里没有这个命令；G1 不含 `npm test`，前端那一份向量实现的测试不在任何门禁里。
3. `.gitignore` 忽略整个 `reports/runtime/`，里程碑报告、任务证据与 G9 要求的 `independent-audit.json` 都在里面：干净检出与 CI 上 G9 永远过不了；回滚虚拟机快照时证据跟着丢；人在代码托管上看不到。
4. `MANIFEST.json` 收录产品代码、锁文件与 `.ai/state.json`，几乎每个提交都要重写它；两个并行工作分支必然在它上面冲突。

**决定。**

- `.ai/checkpoints.json` 每个里程碑加 `gates`：M0 为 G0、G1、G2、G3、G6；M1–M5 加 G4；M6 再加 G7、G8；M7 为 G0–G9。退出条件改为“本里程碑 gates 列出的门禁在当前提交上真实通过”。需求的 gate 字段是发布时证明该需求的门禁，不决定里程碑何时出关；`contracts/requirements.json` 不改。
- `quality/gates.json` 的命令用仓库约定的解释器：规格验证用 `.venv-docs/bin/python scripts/verify.py`，产品测试用 `uv run --frozen python -m pytest … -W error`；G1 加 `npm test`。测试检查这些约定。
- 原始日志仍写 `reports/runtime/`，不进版本库。任务证据摘要写 `reports/evidence/<任务号>/README.md`，里程碑报告写 `reports/evidence/milestone-M?.md`，独立审计写 `reports/evidence/independent-audit.json`，都随提交入库，并列出所引原始日志的 SHA-256。T000、T025 的证据摘要照此补入。
- 清单只收开发包：不再收 `backend/`、`frontend/`、`extension/`、`tests/`、`.github/`、根目录的构建与锁文件、`.ai/state.json`、`reports/evidence/`。产品工程的一致性由 G1–G8 与锁文件保证。人掌握的 `.ai/approvals.json`、`.ai/approvers`、`.ai/budget.json`、`.ai/checkpoints.json` 也不进清单，改由 ADR-018 的签名核验管（PR #7 审核 R12：否则人签名批准后还要重新生成清单）。
- 顺带改正 `START_HERE.md` 第五步第 3 项与 ADR-015 不一致的说法。

**代价。** 清单不再能发现产品代码被意外改动，这本来也不是它的用途。M0–M6 出关不再要求真实模型与独立审计，那两项全部压到发布候选，风险集中在 M7，由审核报告第 7 节的步骤 3（把需要真人与授权的验收单独列出）缓解。

**迁移方式。** 不涉及数据。已有的 `reports/runtime/` 不动。

**测试。** `validation/test_contracts.py` 新增两条：每个里程碑的 gates 合法、单调不减、只在 M7 要求 G5 与 G9，退出条件引用 gates 与 `reports/evidence/`；门禁命令只用 `.venv-docs/bin/python`、`uv run --frozen python`、`npm`，pytest 带 `-W error`，G1 含 `npm test`。

**影响的文件。** `.ai/checkpoints.json`、`quality/gates.json`、`scripts/verify.py`、`validation/test_contracts.py`、`validation/README.md`、`goal.md`、`START_HERE.md`、`docs/40_AUTONOMOUS_DEV_VM.md`、`tasks/BACKLOG.json`（T099 的步骤）、`.ai/state.json`、`reports/evidence/`、`MANIFEST.json`、`docs/29_REVIEW_CHANGELOG.md`。不新增接口、表、命令、类型、枚举值。

## ADR-018｜授权内容只认人签名的提交｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 A2、A3、P-H1）发现：

1. `validation/test_contracts.py` 断言所有检查点的批准字段为空、除 merge_to_main 以外的授权全为否。人按 `START_HERE.md` 批准 M1 或授权真实模型之后，docs 档失败；docs 档是合并条件，之后的 PR 都合并不了。代理只剩停住，或改测试、撤回人的批准。
2. 人与代理用同一个代码托管账号与同一个提交身份，文件也都能写，事后分不清一个批准是谁做的；免费套餐的私有仓库没有服务端保护。

**选项。** 一是保留断言，人批准时临时改测试，等于每次都要人改验证工具。二是只查字段格式，不管是谁改的，代理填上批准也能通过。三是批准只认人签名的提交：签名密钥不进开发虚拟机，代理拿不到。

**决定。** 取第三种。

- 授权内容：`.ai/approvals.json` 与 `.ai/budget.json` 除 notes 以外的值；`.ai/checkpoints.json` 的全部里程碑（检查点类型、gates、退出条件、批准字段）；`.ai/approvers` 的签名人；`contracts/decisions.json`。
- `.ai/approvers` 用 git 的 SSH 签名人文件格式。没有签名人行时按“未配置”处理，沿用原来的规则：除 merge_to_main 以外的授权必须为否，检查点不能批准。
- 历史里只要配置过签名人，就一直按已配置核验，清空或删掉签名人文件不会退回未配置。配置签名人的提交必须由它自己列出的签名人签名，它证明当时的全部授权内容。此后改动授权内容的每个非合并提交都要由改动前的签名人签名；合并提交的授权内容必须等于某个已核验的父提交；工作区里不能有未提交的授权改动；浅克隆无法核验时判违规。有违规时所有授权按否处理。
- 环境变量 `ZC_APPROVER_FINGERPRINTS` 可把签名人固定在仓库之外，CI 从仓库变量传入；设了它，签名人文件里的每把公钥、根提交与之后每个改动授权内容的提交的签名密钥，都必须在其中。
- `scripts/approvals.py` 实现这些规则，`validation/test_contracts.py` 用它替换原来的两条断言；硬检查点集合改为“至少包含 M1、M4、M7”，与检查点文件“人可以把 soft 改成 hard”一致。人的操作写进 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节。

**代价。** 人第一次批准之前要配置一把签名密钥。代码托管网页上的编辑不算签名。代理仍然可以改 `scripts/approvals.py` 本身；这样的改动会出现在 diff 里，服务端保护（审核报告 A2：独立的代理账号、CODEOWNERS）生效后由人审批。

**迁移方式。** 仓库里还没有任何批准，现状（只有 merge_to_main 为 true）在未配置模式下照旧有效。人配置签名人的那个签名提交同时确认 merge_to_main。

**测试。** `validation/test_approvals.py` 在临时仓库里用一次性 SSH 密钥演练：未配置时的旧规则；签名人签名的批准生效；未签名或用代理密钥签名去改批准、预算、硬改软、决定、签名人，都判违规且全部授权失效；授权内容以外的改动不需要签名；根提交必须自签；工作区未提交的改动；合并提交不能凭空改授权；固定指纹；字段格式。对检查器做了 7 处变异，测试都能抓到。该文件加入 docs 档。

**影响的文件。** `scripts/approvals.py`、`.ai/approvers`、`validation/test_approvals.py`、`validation/test_contracts.py`、`scripts/verify.py`、`goal.md`、`START_HERE.md`、`docs/40_AUTONOMOUS_DEV_VM.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值；不改 `.ai/approvals.json` 与 `contracts/decisions.json`。

## ADR-019｜开发虚拟机的实际边界：免密 sudo、出网不限域名、保留一把 SSH 私钥｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 A1）实测这台开发虚拟机与 `docs/40_AUTONOMOUS_DEV_VM.md` 第 1–3 节的要求有三处不符：

1. 代理所用的账户有免密 sudo。
2. 直连外网不通，全部流量经宿主机上的 HTTP 代理，但这个代理放行任意网站。
3. `~/.ssh` 里有一把连接用户自己服务器的私钥。

审核建议改成“sudo 要密码、宿主机代理上配域名白名单、私钥移出虚拟机”。

**决定。** 2026-11-29 用户逐条决定：

- **sudo：保留免密。** 这是专用虚拟机，代理安装系统包方便。docker 组本来就等同 root，sudo 不是隔离边界；真正的边界是虚拟机本身。
- **出网：不做域名白名单。** 维持现状：只能经宿主机代理出网，代理不限域名。
- **SSH 私钥：保留，但代理不能碰。** 这把私钥用户要用。本项目的 `.claude/settings.json` 加 deny 规则（`Read(~/.ssh/**)`、`Edit(~/.ssh/**)`、`ssh`、`scp`、`sftp`、`ssh-add`），并加 PreToolUse 钩子 `.claude/hooks/protect_ssh.py`：工具调用里出现 `~/.ssh` 目录、那把私钥的文件名、那台服务器的主机别名、SSH 客户端命令、`ssh://` 地址或 git 的 SSH 设置，一律拒绝；读不懂钩子输入时也拒绝。`ssh-keygen` 不拦，ADR-018 的签名核验要用它。钩子挂在全部工具上。项目环境另设 `GIT_ALLOW_PROTOCOL=https:file`：git 用 scp 风格或已配置的远端自己发起 SSH 时，在传输层就被拒绝（PR #7 审核 R2-08、R3-07）。
- `docs/40_AUTONOMOUS_DEV_VM.md` 的要求保留为通用建议，并写明本仓库的开发虚拟机按本决定执行；`docs/17_SECURITY_PRIVACY.md`、`docs/20_DEVELOPMENT_GUIDE.md`、`START_HERE.md` 的相应说法同步修改。`docs/20_DEVELOPMENT_GUIDE.md` 里与 ADR-015 矛盾的“不自动推远端”顺带改为“只推送工作分支”。

**代价（剩下的风险）。**

- 被收藏的网页、文档、模型输出里的提示注入，可以让代理把虚拟机里的内容发到任意网站。能被带走的有：代码与规格、GitHub 令牌（只授权本仓库）、代理工具的凭据。
- 钩子与 deny 规则挡的是明显的访问，挡不住拼接字符串、编码这类刻意绕过，也挡不住经 sudo 或 docker 的越权。这把私钥仍然在虚拟机里。
- 缓解办法（由人决定是否采用）：给这把私钥设口令（`ssh-keygen -p`），代理拿到文件也用不了；或者只在人需要时用 ssh-agent 临时加载。

**测试。** `validation/test_guardrails.py` 新增 43 例，用一份假的 SSH 配置（`ZC_SSH_CONFIG`），仓库里不出现真实的主机别名与私钥文件名：19 种访问私钥或发起 SSH 连接的命令被拒（包括用绝对、相对路径调用客户端），8 种日常命令（推送、生成临时密钥、签名核验、安装 openssh-client 等）放行，文件工具按路径而不是按文字内容判断，没有 SSH 配置时通用规则照样生效；读不懂输入、缺必需字段、字段类型不对时拒绝，不认识的工具检查它的全部文字参数。主机别名与私钥文件名由钩子在运行时从 `~/.ssh/config` 读取。另在真实会话里核对过：`ssh -V` 被钩子拒绝，读取 `~/.ssh/config` 被 deny 规则拒绝。

**影响的文件。** `.claude/settings.json`、`.claude/hooks/protect_ssh.py`、`validation/test_guardrails.py`、`docs/40_AUTONOMOUS_DEV_VM.md`、`docs/17_SECURITY_PRIVACY.md`、`docs/20_DEVELOPMENT_GUIDE.md`、`START_HERE.md`、`docs/reviews/2026-11-29-plan-config-autonomy-review.md`、`docs/29_REVIEW_CHANGELOG.md`。不新增接口、表、命令、类型、枚举值；不改锁定的决定（D25 没有涉及 sudo、出网与私钥）。

## ADR-020｜T032 交付门禁执行器；各门禁的测试入口归负责该能力的任务｜接受

**背景。** R032 与 T032 的验收原文是“quality/gates.json 的 G0–G9 各有真实命令；没有用例、全部跳过、未运行都判为未通过”。PR #7 第 2 轮审核（R2-04）指出：T032 标为完成时，G4、G7 的 npm 入口、G5、G8 的测试目录、G9 的审计脚本都还不存在。照字面读，这些入口都得在 M0 建好，可它们测的能力分别在 M1–M7 才实现：G5 要真实模型与人的计费授权，G9 要发布候选的独立审计。M0 只有全部任务完成才能出关，于是 M0 要等到 M7，和 ADR-017 刚解开的死锁是同一种。

**决定。**

- T032 负责门禁的执行与判定：`scripts/run_gates.py` 按 `quality/gates.json` 执行；缺测试目录或入口、没有用例、有跳过、未运行、没有人签名授权的真实模型门禁，都判为未通过。
- 各门禁的测试入口由负责该能力的任务建立：G4 由 T061（第一个界面任务）建，G5 由 T029（模型适配器）建，G7 由 T030 建，G8 由 T021 建，G9 由 T099 建。建立之前，执行器判它们为 NOT_RUN，并挡住列了它们的里程碑出关（ADR-017 的里程碑门禁清单）。
- R032 与 T032 的验收文字改成上面的意思，两处逐字相同。T032 按新的验收已经完成。

**代价。** “每个门禁都有能跑的入口”这件事分散到五个任务里，要靠里程碑门禁挡住遗漏：M1 出关时 G4 必须真实通过，M6 时 G7、G8 必须真实通过，M7 时全部门禁都必须真实通过。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 检查每条需求与它的任务验收逐字相同（PR #7 第 3 轮审核指出原来没有这条断言，R3-10，已补上）；`validation/test_guardrails.py` 检查入口已建立的门禁都在 CI 里运行，建立入口的任务要同时把门禁加进 `.github/workflows/ci.yml`（R3-09）；`validation/test_guardrails.py` 检查执行器把缺入口、没有用例、有跳过、未授权的真实模型门禁都判为未通过；在仓库上实跑，G4、G5、G7、G8、G9 为 NOT_RUN。

**影响的文件。** `contracts/requirements.json`（R032 的验收）、`tasks/BACKLOG.json`（T032 的验收）、由它们生成的 `tasks/TASKS.md` 与 `docs/24_REQUIREMENTS_TRACEABILITY.md`、`reports/evidence/T032/README.md`、`docs/29_REVIEW_CHANGELOG.md`。不新增接口、表、命令、类型、枚举值。

## ADR-021｜硬检查点的批准写明它批准的提交｜接受

**背景。** PR #7 第 6、7 轮审核、收口复核与后续 PR 的两轮审核（R6-02、R7-01、C-04、R1-01、R2-01、R2-02）都落在同一处：批准记录只有 `approved_at` 与 `approved_by`，`scripts/checkpoint.py` 只能沿 git 历史反推“人签名时看到的是哪份代码”。合并、同一记录在两条分支上各签一次、只改里程碑标题、签名根之前的旧提交，每种历史形状都要补一条规则，补完又出现新的形状。

**选项。** 一是继续补历史推断的规则。二是批准记录写明人验收的那份代码的提交号，检查点只做一次比较。

**决定。** 取第二种。

- `.ai/checkpoints.json` 每个里程碑的批准字段是 `approved_at`、`approved_by`、`approved_commit`，三者同时为空或同时填写；`approved_commit` 是完整的提交号。它属于 ADR-018 的授权内容，只认人签名的提交。
- 硬检查点停下时，`scripts/checkpoint.py` 在理由里给出受测提交号；人验收这份代码，把它填进 `approved_commit`，签名提交。
- 批准有效的条件：签名核验通过（ADR-018），并且 `approved_commit` 与受测提交只差证据与任务状态文件。批准从哪个分支、经过怎样的合并进来，都不影响这个判断。
- 批准只覆盖它写明的代码。批准之后改了产品代码、重跑了门禁，受测提交就变了，要人再批准一次。批准时已在目标分支上、但不在 `approved_commit` 里的产品改动属于后面的工作，由后面里程碑的门禁与检查点覆盖。
- 最后一个里程碑例外：它之后没有里程碑，出关时受测提交必须与当前 HEAD 只差证据与任务状态，否则停在它上面，等代理在当前提交上重跑门禁、更新报告，再请人批准。
- 检查点只用 `scripts/approvals.py` 核验时读到的那份里程碑记录；核验之后检查点文件又变了，就停下重跑。`approved_commit` 必须是提交对象。

**代价。** 人批准时多填一个提交号。R6-02 原来的处理（批准合进已有产品改动的分支时，合并结果也要被验收）改为上面最后一条。

**迁移方式。** 仓库里还没有任何批准，`.ai/checkpoints.json` 不用改：没有这个字段等于为空。

**测试。** `validation/test_guardrails.py`：批准只覆盖写明的提交；返工后要重新批准；只改其他字段不算批准新代码；没写或写了不存在的提交都不算；分支合并、同一记录重签后合回旧分支、合并采用另一边的批准记录。`validation/test_approvals.py`：三个字段同时填写，提交号格式。

**影响的文件。** `scripts/checkpoint.py`、`scripts/approvals.py`、`validation/test_guardrails.py`、`validation/test_approvals.py`、`docs/40_AUTONOMOUS_DEV_VM.md`、`START_HERE.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值；不改 `.ai/checkpoints.json`。

## ADR-022｜授权内容的合并按三方合并核对｜接受

**背景。** ADR-018 要求合并提交的授权内容“等于某个已核验的父提交”。后续 PR 第 4 轮审核（R4-01）指出：main 上已签名撤回计费授权，合并一条旧分支时若取了旧分支的授权文件，合并结果等于旧分支那个已核验的父提交，检查照样通过，撤权就这样被一次合并撤销了，没有人重新签名。

**选项。** 一是保留原规则，靠人合并时留意。二是按三方合并核对：以合并基点为准，看每一边改了什么。

**决定。** 取第二种。授权内容分五项，各在一个文件里（approvals、budget、checkpoints、approvers、decisions）。两个父提交都已核验时，用 git 自己的三方合并（`git merge-tree`，交叉合并留下的多个最佳共同祖先也由它处理）：git 能干净合并的文件，合并提交里的这一项必须等于合并结果；有冲突的文件，必须等于其中一边。章鱼合并、有签名根之前的父提交时，每一项都要等于某个已核验的父提交。比较用保留 JSON 类型的规范写法，1 与 true 不相等。历史里解析不了或不是 UTF-8 的授权文件按内容摘要比较，人签名改正之后不再一直判违规；当前生效的内容不是 UTF-8 一律判违规。

**代价。** 两边改了同一个文件里会冲突的地方时，合并只能取其中一边；要合成两边的改动，由人另外签名提交。依赖 git 2.38 以上的 `merge-tree --write-tree`。

**迁移方式。** 仓库里还没有签名人，现有历史不受影响。

**测试。** `validation/test_approvals.py`：合并取旧分支的授权文件撤销 main 上的撤权，判违规；正常合并保留撤权；交叉合并之后保留撤权通过、恢复旧值判违规；两边签名改了同一文件的不同里程碑，干净合并通过；签名的数字 1 被未签名改成 true，判违规；签名提交的损坏文件被未签名提交换成合法内容，仍要签名；签名误存 UTF-16、再签名改回 UTF-8 之后恢复；签名人文件不是 UTF-8，按提交核验也拒绝。

**影响的文件。** `scripts/approvals.py`、`validation/test_approvals.py`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值。

## ADR-023｜理顺任务的依赖倒置，M1 先做标题与原文的搜索｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 P-H3、P-M7）发现：按 ADR-014 的规则（依赖必须全部 done），有些任务的验收要用到依赖它的任务、或更晚里程碑才有的能力，照字面做会死锁：

1. T005 要“由扩展提交当前页面”，扩展是 T028，T028 又依赖 T005。
2. T037（M1）要 `mode_detect.json` 全部通过，其中 secret 模式的用例要加密规则，在 T045（M4，依赖 T037）。
3. T061 要对首页、命令菜单、存入回执三页做截图比对，这三页由 T037、T038、T001 实现，它们都依赖 T061。
4. T054 的步骤要中英文各走一遍存入与搜索，存入与搜索都依赖 T054。
5. T001 的回执要显示模型生成的标签（T009，M3），E2E 要覆盖粘贴图片（T048，M4）。
6. T011 要以 GitHub 仓库 ID 为身份，GitHub 接口客户端在 T004（M3）；T035 要“抓取或解析失败”，抓取与解析在 M2；T045 要 MCP 返回 422，MCP 在 T016（M5）。
7. M1 的范围写着“命令栏能存、能搜到”，M1 却没有任何搜索任务。
8. R062 与 T062 写“更新 decisions.json 或 ADR”，而 `decisions.json` 只能由人改；CI 实际检查的是追加 ADR，并且合同还包括 `database/001_initial.sql` 与 `design/tokens.css`。

**选项。** 一是改依赖，让被依赖的任务提前。这会把 T028、T045、T009、T016 拉进更早的里程碑，范围失控。二是把每条验收挪到真正负责那项能力的任务里，依赖不变。

**决定。** 取第二种，任务的依赖与里程碑都不变。人在 2026-11-29 决定：M1 的命令栏先能按标题与原文搜索。

- T005 只验收服务器看得到的结果：客户端经 `POST /ingestions` 提交捕获的页面内容，走同一清洗管线，来源标注为客户端提交，知藏自己的会话认证照常。点击前不采集、只提交当前页、实际请求里没有来源网站的 Cookie、本地存储、表单值与隐藏字段，以及从失败回执的提示到扩展收藏的完整操作（按规范化链接核对最终只有一个归档资源），归 T028 在真实浏览器里验收。
- 敏感识别与发送前拦截前移到 T037：`detect_secret` 与 `detect_mode` 两份实现逐字段通过 `secret_detect.json` 与 `mode_detect.json`（含 secret 模式与 `prompt_encrypt`），`live_search` 不允许的输入不会自动发出边输边搜请求，回车按当前模式执行（“只提示”的弱信号在搜索模式下回车照常搜索，加密模式回车不发任何请求）；脱敏的 label 与 fallback_kind 也在 T037。这样 M1 的边输边搜不会把敏感输入发到服务器。`POST /ingestions` 收到强信号明文时返回 422，归 T001（复用 T037 的 Python 实现），M1 开放存入接口时就有服务端拦截。T045 只管保险箱：密文入库、撤销、保险箱未设置时的流程；自动识别时复用 T037 的脱敏标签。显式 /加密 的标签怎么生成（`contracts/commands.json` 要第一行作标签，`VaultItemWrite.label` 不得含被加密的值，长正文、跨行内容、第一行本身是密码都要覆盖）留给 T045 开工前的安全 ADR；这里只定不变式：保存的标签与资源标题不含被加密的值。
- T037 做 `POST /search` 的 keyword 模式：先做权限过滤，再按标题与保存的原始输入（`raw_input`）匹配，不调用模型，只命中标题、只命中原始输入各有用例。这是 M1 的最小搜索；T012 扩充关键词检索，混合检索在 T013，问答在 T014。T001 存入之后要能用命令栏搜到。
- 截图比对：T061 建好比对设施；首页与命令菜单两页归 T037（`w02-command-menu` 是首页的一个状态）；T001 在原型与产品上做同一次普通链接存入，比对回执区域；含备忘、提醒、加密、失败回执的 `w03-receipts` 整页比对归 T099。
- “只提示”的弱信号在短文本回车为备忘时直接存成备忘（D06），端到端的存入归 T043。
- 切换语言：T054 用组件测试验收不刷新页面；命令栏里未提交的文字不丢归 T037。真实浏览器里的双语外壳 E2E 归 T061（它建立 G4 的 E2E 入口，ADR-020），存入与搜索的双语 E2E 由 T001、T037 各自覆盖。
- T001 的回执显示按 `url_kind.json` 识别的类型，`classify_url` 在 T001 实现、T060 复用；显式 # 标签的回执显示归 T002（确定性解析在 T002），模型生成的标签显示在回执上归 T009；粘贴图片的 E2E 归 T048。
- T011 只管规范化链接去重与合并；以 GitHub 仓库 ID 为身份、改名与转移归 T004。T035 改为“后续处理失败”，M1 用测试替身让处理任务失败；真实的抓取失败、解析失败后保留原始输入并可重试，分别归 T006、T007。MCP 的 `save_knowledge` 转调 `createIngestion` 后原样传回 T001 的 422，归 T016。
- R062 与 T062 改为“对合同（contracts/、database/001_initial.sql、design/tokens.css）的修改都必须同时追加 ADR”。

需求与任务的验收两处逐字相同（`validation/test_contracts.py` 检查）。

**发现的矛盾。** `docs/14_UI_UX.md` 要求失败回执给出“用扩展收藏”的按钮，交互原型 `design/web/app.js` 的失败回执只有提示文字。按 AGENTS.md 的事实来源顺序，设计优先于文档：失败回执按原型显示提示文字，从提示到扩展收藏的完整操作由 T028 验收；是否给失败回执加按钮，留给改原型与截图基准的设计变更。

**代价。** 有几项能力在 M1 只做了一部分：搜索只有 keyword 模式，回执里还没有模型生成的标签；敏感识别提前到 M1，T037 变大。M1 硬检查点验收时要知道这一点。

**迁移方式。** 不涉及数据。改动的是 `tasks/BACKLOG.json` 与 `contracts/requirements.json` 里 17 个任务与需求的验收和步骤，另有 T048、T060 的步骤与 T099 的验收，T001、R001 增加了 `url_kind.json` 向量，T037、R037 增加了 `secret_detect.json` 向量，`tasks/TASKS.md` 重新生成。

**测试。** `validation/test_contracts.py`：需求与任务的验收逐字相同、向量文件存在；`validation/test_drift.py`；`scripts/gen_docs.py` 的 --check。

**影响的文件。** `contracts/requirements.json`、`tasks/BACKLOG.json`、`tasks/TASKS.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值。

## ADR-024｜登录、账号与令牌界面有任务负责；模型适配与路由前移到 M1；幂等层与存入收据分开验收｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 P-H4、P-M1）与 ADR-023 的审核发现三处：

1. 登录页（`w19-auth` 的登录部分）、设置“偏好”里的账号（修改登录密码、退出登录）、“访问令牌”分区（个人访问令牌、已登录设备）都没有任务的 design、步骤或验收认领。后端接口在 T025 已经交付。M1 的硬检查点要人“实际用一用”却进不去；扩展（T028）与 MCP（T016）没有地方创建令牌。
2. 模型适配器 T029 与路由 T053 在 M3，而 T002（M1）、T007（M2）已经要调用模型。T018（M0）要证明“任何路径下不外发”，那时还没有调用模型的路径。
3. T020（M1）的验收要“同一幂等键加同一载荷返回同一收据”，收据来自 `createIngestion`，而交付它的 T001 依赖 T020。

**选项。** 登录与令牌界面：另开新任务，或并入已有任务。模型：在 T002、T007 里各写一个临时的模型调用，或把适配器与路由前移。幂等：T001 不依赖 T020，或把通用的幂等层与具体接口的收据分开验收。

**决定。** 人在 2026-11-29 决定：登录与账号并入 T061，令牌与设备并入 T015，T029、T053 前移到 M1。

- T061 加上登录页（与 `w19-auth` 的登录部分做截图比对；失败的提示不透露账号是否存在）与“偏好 → 账号”（修改登录密码、退出登录）。凭邀请码注册仍在 T055。
- T015 加上设置的“访问令牌”分区：创建令牌（明文只显示一次）、列出与撤销令牌、列出与撤销已登录的设备；撤销后用它的请求得到 401。扩展与 MCP 用这里创建的令牌。
- T029、T053 与 R029、R053 改到 M1。T029 提供替身模型（fake provider），依赖它的任务在普通开发测试里都走它，不发出真实模型请求、不产生费用；真实模型评测（G5）仍要人签名的计费授权。T029 认领模型设置界面，增加对 T061 的依赖；设置页的测试连接返回任务收据、由 worker 执行，增加对 T019 的依赖；可能计费的探测要用户看到并确认费用上限，这个上限跨重试有效。T002、T007 增加对 T053 的依赖，模型调用一律先过隐私路由。T018 仍用自己的记录端点验收出口；T053 接入后用正式的适配器（不是替身）连本地记录端点复验一次（允许外发的合成请求到达记录端点作为阳性对照，实际请求体里没有私有夹具的片段；关闭工作区或实例的外发总开关后，同一条请求一次都不到达；任务入队之后才关闭开关、或收紧这条资源的 ai_policy 也一样，发送前重新计算有效策略）。T053 增加对 T019 的依赖：连接器离线时进入持久的等待状态，M1 用可控的连接器状态验收；真实的轮询与恢复后补处理（J22）归 T052，T052 增加对 T009 与 T013 的依赖（离线时要能按正文搜到、本机向量照常生成，恢复后要补上简介与标签）。
- T020 的幂等层在每个操作及其数据库唯一约束的范围内比较键与载荷（保险箱按所有者）：同键同规范化载荷只创建一次、返回同一记录的标识，同键不同载荷返回 409；用只在测试里挂载的路由验收，不依赖具体接口；`createIngestion` 的“同键同载荷返回同一收据、同键不同载荷返回 409”、它的 OpenAPI 校验、在真实 PostgreSQL 上的并发与跨工作区验收归 T001，真实 `updateResource` 的 412 归 T009，R020 不再列具体接口。
- `docs/01_PRD.md` 的里程碑表同步：R029、R053 从 M3 移到 M1。

**代价。** M1 变大：多了登录页、账号与令牌界面、模型适配器、隐私路由与本机嵌入服务。`.ai/checkpoints.json` 里 M1 与 M3 的范围说明要由人同步改（这个文件只认人签名的提交）。

**迁移方式。** 不涉及数据。改动的是 `tasks/BACKLOG.json` 与 `contracts/requirements.json` 里 T001、T002、T007、T009、T015、T020、T029、T052、T053、T061 与对应需求的验收、步骤、设计页、接口、依赖或里程碑，`design/pages.json` 里 `w18-settings`、`w19-auth` 反查的需求，`docs/01_PRD.md` 的里程碑表，以及生成的 `tasks/TASKS.md`、`docs/23_ROADMAP_TASKS.md`、`docs/24_REQUIREMENTS_TRACEABILITY.md`。

**测试。** `validation/test_contracts.py`：需求与任务的验收逐字相同、依赖满足 ADR-014、设计页与接口存在；`validation/test_drift.py`：PRD 的里程碑表与需求的里程碑一致；`scripts/gen_docs.py` 的 --check。

**影响的文件。** `contracts/requirements.json`、`tasks/BACKLOG.json`、`design/pages.json`、`docs/01_PRD.md`、`docs/39_DESIGN_SYSTEM.md`、`tasks/TASKS.md`、`docs/23_ROADMAP_TASKS.md`、`docs/24_REQUIREMENTS_TRACEABILITY.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值。

## ADR-025｜开发期验收与发布验收分开；评测集由人提供；独立审计由 Codex 只读核对、人签名确认｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 P-H5、P-H6、P-H7）发现：

1. 需要授权、真人或真实外部环境的条件写在单个任务的验收里，一旦受阻会沿依赖链扩散。T012、T013、T014 要在评测集上达到门槛；T007 的保真评测要有授权的真实网页；T016 要真实的 MCP 客户端；T030 要真实的输入法与真机；T036 要在境外云主机上部署，而代理被禁止部署。
2. `docs/18_TEST_PLAN.md` 第 5 节与 `docs/19_EVALUATION_DATA.md` 要求的语料（公众号快照、MD 与 HTML、DOCX、文本 PDF）、至少 100 条查询与 20% 保留集，没有任何任务负责。代理自己出题、标注、判分，检索门槛就成了自己给自己打分。
3. T099 的“独立审计者（新的上下文、只读权限）”，代理开一个只读的子代理就能满足。

**选项。** 一是保持原样，等人把这些条件一一补齐。二是把每个任务的验收分成两层：开发期验收决定任务是否完成；需要授权、真人或真实环境的部分作为发布验收，集中到 T099。

**决定。** 取第二种。人在 2026-11-29 决定：独立审计由 Codex 只读核对、人签名确认。

- 开发期验收决定任务是否完成，只用代理能在开发虚拟机里取得的证据。
  - T012、T013、T014：在开发评测集（`fixtures/` 与代理生成的合成样本；有授权的真实材料只在 T099 的发布评测里用）上计算并记录指标。确定性的规则在开发期就必须达标（`docs/19_EVALUATION_DATA.md` 第 4.1 节）：T012 的 must_not_return 为零、合成的精确名字与网址用例首位命中，T013 经 hybrid 路径同样首位命中、must_not_return 同样为零，T014 服务端校验 quote 属于所引版本的那一块，编造或错配的 quote 都丢弃整份回答。
  - T016：用 MCP 官方 SDK 的客户端经 stdio 调通全部工具。
  - T030：用组词事件自动化验收中文输入法。
  - T036：在本机隔离的全新虚拟机或容器环境里按 `docs/21_DEPLOYMENT.md` 第 8.1 节的本机演练部署，入口只能从演练环境访问，验证 HTTPS、网络隔离，并演练升级与回滚。
- 发布验收集中到 T099（M7），由人参与。具体的发布流程（冻结、签名、计费授权、云主机演练的限时授权与检查点的配合，声明与汇总证据的格式，最低的设备、浏览器与输入法清单，`quality/release_readiness.json` 与发布证据的关系）由 T099 开工前的发布流程 ADR 定下。这里只定不变式：
  - 三轮完整门禁（G0–G9）在同一个冻结的候选提交、同一份人签名的语料与评测集清单（含保留集划分）、锁定的 prompt、model 与 embedding profile 上连续通过，任一项变化就重新计数。
  - 验证这些证据的程序（发布编排器、G9 入口）与随候选发布的说明在冻结前交付；冻结后只产生证据、签名与任务状态记录。
  - G5 每次运行都要有效的人签名计费授权。语料与评测集由人提供并签名（材料构成按 `docs/18_TEST_PLAN.md` 第 5 节，标注、保留集与指标按 `docs/19_EVALUATION_DATA.md`），代理不出题、不标注、不判分。人对实际输出的抽检（引用；清洗正文里的数字、否定、表格行列与图注；至少 30 个技术页面的代码块逐块核对，`docs/36_CODE_BLOCK_FIDELITY.md` 第 7 节）与自动指标都达标，G5 才算通过。T012（含 must_not_return 为零、精确名字或网址首位命中率 100%）、T013、T014 的门槛与 T007 在真实网页上的保真评测都在这里验收。
  - 独立审计由只读的 Codex 新会话直接核对当前冻结候选的全部发布证据（三轮门禁的原始证据、人的发布验收记录、发布清单要求的依赖扫描、镜像扫描与 SBOM）并给出报告，编排器原样保存为 `reports/evidence/independent-audit.json`；人签名确认绑定候选提交、审计报告与这些证据摘要的声明；G9 逐轮核验证据、审计结论与这份签名，签名缺失、签名人不受信、内容对不上，或任一证据缺失、失败、与摘要不符、属于其他候选，或审计结论未通过，都失败。某一轮只在它的证据通过 G9 后才计数。
  - 发布判定与 M7 出关都采用同一冻结候选经 G9 核验的三轮结果，只登记这些结果不触发新的 G5 调用。代理自己开的子代理不算独立审计。
  - 人的发布验收（真实的桌面 MCP 客户端、真实中文输入法与真机、由人在干净的临时境外云主机上按文档部署、升级与回滚）按清单逐项记录，缺项不通过。部署由人完成（D25），云主机演练限时授权、结束后收回（`docs/21_DEPLOYMENT.md` 第 8.1 节）。人的操作顺序写进 `docs/40_AUTONOMOUS_DEV_VM.md` 第 8 节；第 7 节的 `--record` 重跑只用于 M0–M6。
- 需求的门禁（gate）不变。G5、G9 本来就只在 M7 出关时要求（ADR-017），里程碑出关不受发布验收影响。

**代价。** 发布流程的细节要在 T099 开工前另写 ADR。M7 之前，检索、问答的质量门槛与几项真实环境检查都只有开发期的证据，要到发布前由人补齐语料、核对环境。

**迁移方式。** 不涉及数据。改动的是 `tasks/BACKLOG.json` 与 `contracts/requirements.json` 里 T012、T013、T014、T016、T030、T036 与对应需求的验收，T007、T016、T038、T099 的步骤，T099 的验收，`docs/21_DEPLOYMENT.md` 第 8.1 节，`docs/40_AUTONOMOUS_DEV_VM.md` 第 8 节，以及生成的 `tasks/TASKS.md`。

**测试。** `validation/test_contracts.py`：需求与任务的验收逐字相同、任务图与里程碑；`scripts/gen_docs.py` 的 --check。

**影响的文件。** `contracts/requirements.json`、`tasks/BACKLOG.json`、`tasks/TASKS.md`、`docs/21_DEPLOYMENT.md`、`docs/40_AUTONOMOUS_DEV_VM.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值。

## ADR-026｜授权内容只认 main 第一父链上人签名的提交｜接受

**背景。** ADR-018 在任意 git 历史上核验“授权内容只认人签名的提交”：旁支上的每个非合并提交都要签名，合并提交先要“等于某个已核验的父提交”，后来又改成按三方合并核对（ADR-022）。T062 的两个 PR 审了十几轮，不收敛的意见几乎都落在这里：签名根之前的旁支、合并撤销另一边的撤权、交叉合并的多个基点、`git merge-tree` 失败时的退路、只有说明文字冲突时整份文件被取走。每补一条规则，就会出现新的历史形状。2026-11-30 人决定：按现状合并 PR #7，把核验简化为只认 main 第一父链上人签名的提交，在 M1 第一次批准之前完成。

**选项。** 一是继续在任意历史上补规则。二是只认一条线：main 的第一父链。

**决定。** 取第二种。

- 授权以 main 为准：`origin/main`，没有就本地 `main`，都没有就 `HEAD`。
- main 第一父链上第一个让签名人文件有签名人行的提交是信任根，必须由它自己列出的签名人签名。
- 此后第一父链上每个改动了授权内容的提交，不论是不是合并，都要由改动之前的签名人签名。人直接在 main 上签名提交，或者在本机的 main 上用 `git -c gpg.format=ssh -c user.signingkey=<签名密钥> merge --no-ff -S <分支>` 签名合并（一定要 `--no-ff`，能快进时不加它就不会生成合并提交）；网页上的合并提交不是人签的，带进授权改动就是违规。
- 旁支上的提交不检查，只看它落到第一父链上的结果。
- 不在 main 上的分支（代理的工作分支、PR 的合并预览），授权内容必须与 main 相同，否则判为违规，提示先合入 main；未配置签名人时也一样。代理不改授权文件。核验结果带上所选的 main 引用与提交号，检查点返回继续或完成之前重新选一次 main 再比，变了就停下。
- 推送不能改写第一父链：CI 的 push 事件把推送前的 main 传给 `scripts/approvals.py`（`ZC_PREVIOUS_MAIN`），它必须还在新 main 的第一父链上，否则判违规（否则旧密钥可以把签名人的轮换挤到旁支上，或把签名人配置挤走、退回未配置模式）；未配置签名人时同样核对。main 的每次推送单独跑完 CI，后一次推送取消不了前一次的核验。已知限制：这项检查只在那一次推送的 CI 里发现改写，之后的推送与没有这个变量的核验不再报告（收口复核 C-01 至 C-05 说明，用本机或 CI 的基准去补，会带来新的时序漏洞）。这一层由服务端保护兜底：只有人能推送 main，轮换签名密钥时在代码托管上同时撤掉旧密钥，main 上的授权核验报红时人先处理。按提交核验（`rev`）不做这项检查。人推送前先 fetch，在最新的 main 上签名提交或合并。
- `check(root, rev=提交)` 只核验那个提交自己的第一父链，工作区不参与（G5 启动前核验 origin/main 用它）。
- ADR-022 的三方合并核对取消；ADR-018 的其余规则不变：未配置模式、固定指纹、浅克隆判违规、工作区未提交的授权改动判违规、比较用保留 JSON 类型的规范写法。

**代价。** 人批准与授权时要在自己的机器上签名后直接推到 main，或者签名合并；不能再在网页上合并带授权改动的 PR。main 设了“必须走 PR”的规则集时，绕过权限只能给与代理令牌分开的人的身份；共用一个账号时，改授权前临时停用规则集。分支落后于 main 的授权时，代理要先合入 main 才能继续。

**迁移方式。** 仓库里还没有签名人，现有历史不受影响。

**测试。** `validation/test_approvals.py`：
- 未签名的合并带进授权改动判违规，人签名的合并通过；
- 合并进来的未签名签名人配置不能当信任根，在 main 上签名配置之后合进普通 PR 通过；
- 落后于 main 授权的分支判违规，合入 main 后通过；
- 旁支上未签名、又被撤回的授权改动，合并后不算违规；
- 两边签名改了同一文件的不同里程碑，人签名合并通过；
- 原有的签名、固定指纹、格式与编码用例照旧通过。

修改前的实现有 6 条新用例不通过。

**影响的文件。** `scripts/approvals.py`、`scripts/checkpoint.py`、`.github/workflows/ci.yml`、`validation/test_approvals.py`、`validation/test_guardrails.py`、`docs/40_AUTONOMOUS_DEV_VM.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值。

## ADR-027｜外部驱动与会话上下文钩子｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md` 的 A4）指出没有执行器：一次 Claude Code 会话有上限（用量、终端关掉），会话结束工作就停了，要人手动重开；上下文压缩之后，代理可能凭记忆而不是凭状态文件接着做。

**选项。** 一是人每次手动开会话。二是外部驱动脚本一轮一轮启动无人值守的会话，加一个会话开始时注入状态的钩子。

**决定。** 取第二种。人在 2026-11-30 决定两部分都做，无人值守会话沿用人在这台虚拟机上给代理的权限模式。

- `scripts/drive.py`：每个工作树同时只有一个驱动（运行目录里的进程锁）。每轮：
  - 先看停止条件：人放了 `reports/runtime/drive/STOP` 或驱动收到终止信号；到了 `--rounds`；总时长超过 `max_wall_clock_hours`；连续 `max_consecutive_no_progress_rounds` 轮没有进展；会话因同一根因（退出码加结果的 subtype）连续失败，或同一受阻项在没有进展的轮次里连续出现，达到 `max_same_root_cause_attempts` 次。
  - 进展看 `.ai/state.json`：`last_verified_commit` 变了，或 `completed_tasks` 多了任务；只改迭代号之类的例行更新不算。HEAD 与状态文件的摘要只作记录。其他任务有进展时，受阻的任务不让驱动停下：受阻的任务记为 BLOCKED，代理转做别的独立任务（AGENTS.md、`codex-review` 技能）；当前里程碑全部受阻时由检查点停下。
  - 再跑 `scripts/checkpoint.py`，解析它的 JSON，结论与退出码一致才算数。要求停下、全部完成都停；解析不了、对不上、超时按出错停下。检查点的结论原样写进 `stop.json`。
  - 预算只用检查点核验过的版本：检查点输出它核验的授权摘要，驱动读一次授权内容，摘要一致才用其中的预算，不一致就停。预算的值必须是有限的正数。
  - 然后启动 `claude -p <goal.md 的恢复提示词> --permission-mode bypassPermissions --max-turns <max_iterations_per_session> --output-format json`。会话与检查点都在自己的进程组里运行，环境里带着工作树标记；驱动在会话、检查点与退避期间每秒问一次叫停：STOP、终止信号、总时长到了（含运行中收紧的预算）；超时、结束、叫停时整组终止，并回收所有带标记的进程（另开会话的也算），检查点的进程没回收干净也不开会话。启动命令之前先原子地记下“启动中”，启动之后记下进程组号与组长的启动时刻；驱动被强行终止后，新驱动启动时只回收能核实归属的进程：带标记的进程，以及组长还在、启动时刻一致的进程组。记录损坏、还在“启动中”、没记下启动时刻，或组还在而组长已不在，都无法核实：只回收带标记的进程，保留记录、停下等人，不向可能无关的进程组发信号。叫停一旦生效，就不会因 STOP 随后被删而再开一轮。信号处理器只记下信号，由主流程在这些位置处理。用完轮数（`error_max_turns`）是正常结束，非零退出、超时与启动失败算失败，失败之间按指数退避，退避期间照样响应叫停。
  - 检查点、会话与退避都按同一个截止时间的剩余时间限时，截止时间由核验过的预算定下，每次查询时工作区的预算更严就把它提前；看到过的最早截止时间一直有效，工作区随后改回去也不推迟，推迟要等检查点核验。会话之后的回收与快照，用截止时间之前预留的一段时间。

  每轮的记录与停下的原因写到 `reports/runtime/drive/`，驱动自身出错也先写 `stop.json` 再退出。驱动与钩子运行检查点时不写字节码，驱动本身不改仓库文件。
- `.claude/hooks/session_context.py`（SessionStart，匹配 startup、resume、compact）：把 `.ai/state.json` 的当前任务、下一步、受阻项与检查点的结论注入会话；读不到时只说明，不阻塞会话。只用标准库，用系统的 `python3 -I` 运行。
- 用法写进 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节。

**代价。** 无人值守的会话权限与人给代理的一致，护栏靠项目的 deny 规则、钩子、检查点与 CI；既清掉了环境变量、又另开会话的进程找不到，要整体兜底就用 systemd 运行驱动（KillMode=control-group）。钩子只等检查点 10 秒，超时只注明没有结论，完整核验由驱动在开会话前做。遇到用量限流时，驱动按同一根因的失败退避，到次数上限就停下等人，不在额度窗口里一直重试。驱动停下后要人看记录决定下一步。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_guardrails.py`：
- 检查点要求停下时不启动会话，`stop.json` 保留检查点的结论；结论与退出码对不上、输出解析不了、脚本缺失、超时都算出错；检查点输出它核验的授权摘要；
- 全部完成、连续没有进展（失败的轮也算，只改迭代号不算进展）、同一根因的失败次数（取自预算，根因不同重新计数）、同一受阻项、`error_max_turns` 不算失败；
- 会话的时限与退避按剩余时间截短，第一次检查点按预算缩短；检查点之后重读预算，收紧后按新值停下；检查点之后预算被换掉不启动会话；预算不是有限的正数（含 NaN、Infinity、换算溢出）与命令行时限不是有限正数都停下；
- STOP 文件与终止信号在启动前、检查点与会话运行中都生效，叫停后 STOP 被删也不再开一轮；`--dry-run` 与 `--rounds`；
- 驱动被 SIGKILL 后，新驱动先回收遗留的会话（另开会话但带标记的子进程、留在进程组里但清掉环境变量的子进程），进程号被重用、组长已不在或记录不完整时不误杀，保留记录等人；预算收紧后，正在运行的会话、退避与每轮的轮数上限都按新值，工作区随后改回去也不推迟；退避不睡负数；退避期间读到的 STOP 直接生效；检查点的进程没回收干净时不开会话；
- 会话超时、正常结束与被叫停之后，它派生的子进程都已终止；命令不能执行时按启动失败计；检查点与钩子不写字节码；
- 同一工作树的第二个驱动不启动；驱动收到 SIGTERM 时整组终止会话、记下原因；
- 恢复提示词与 goal.md 一字不差，权限模式与轮数上限正确；
- 钩子注入状态与检查点结论，没有状态文件、状态字段类型不对、检查点慢时都不阻塞，其余字段照常注入；
- 钩子在 startup、resume、compact 时注册。

**影响的文件。** `scripts/drive.py`、`scripts/checkpoint.py`（输出核验的授权摘要）、`.claude/hooks/session_context.py`、`.claude/settings.json`、`validation/test_guardrails.py`、`docs/40_AUTONOMOUS_DEV_VM.md`、`.ai/state.json`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值。

## ADR-028｜T018 开工前：日志不带 SQL 参数、工作区 AI 设置的存储、模型条目的信任边界与出口判定｜接受

**背景。** 2026-11-29 的审核（`docs/reviews/2026-11-29-plan-config-autonomy-review.md`）第 4 节的三条，按 2026-11-30 的分配归 T018，要在它开工前定下：
- S-M7：数据库引擎没开 `hide_parameters`，异常日志会带 SQL 参数，以后就是正文与密文。
- S-M14 的存储部分：`AISettings` 的 `enabled`、`remote_content_policy`、`daily_budget`、`output_locale`、`routing` 在数据库里没有地方存；`remote_content_policy` 的 `public_only`、`explicit_per_resource` 两个取值、`enabled=false` 的效力在文档里没有说。
- S-H4 的信任边界与出口判定：`AIProviderWrite.location` 由使用者随意填写，填 `host` 却指向云端，就绕过了 local_only、disabled 与总开关；出口只看标注、不看实际目的地。

另有一处文档缺口：docs/12 第 3 节的“使用者在偏好里按类型设的默认”，在多人工作区里没有说用谁的偏好（资源没有创建者一列）。

**决定。**

1. **日志不带 SQL 参数（S-M7）。** 数据库引擎以 `hide_parameters=True` 创建。数据库自己的诊断文字也可能带回输入值（例如类型转换失败时），所以 T018 的验收用会被数据库回显的哨兵值，经实际的异常处理路径检查：日志与对外的错误里都没有哨兵。脱敏的具体做法留给实现。
2. **工作区 AI 设置的存储（S-M14）。** 新表 `ai_settings`，每个工作区至多一行，与其他工作区表一样启用并强制行级安全。列：`enabled`、`remote_content_policy`（默认 `disabled`）、`daily_budget`、`output_locale`、四个路由槽位（各以 `(workspace_id, 槽位)` 外键指向 `provider_configs`）、`updated_at`。
   - 没有这一行时，`getAISettings` 照样返回符合 `AISettings` 合同的完整对象：`enabled=false`、`remote_content_policy=disabled`、`daily_budget` 与 `output_locale` 为 null、`embedding_dimension=1024`、`routing` 四个槽位都为 null、`providers` 是这个工作区的模型条目（没有时为空数组）。
   - `setAISettings` 在一个事务里写设置行与模型条目；路由槽位只能指向本工作区、角色与位置都符合 docs/12 第 4 节的条目，否则 422。
   - 出口只读这张表的开关，不读 `provider_configs` 的 `remote_policy` 与 `daily_budget` 两列（它们不在接口里）；这两列的去留归 T029。
3. **两个工作区开关的含义。**
   - `enabled=false`：这个工作区不发起任何生成调用（远程、本机、连接器都不发，已入队的也不发）；本机的嵌入与重排照常，检索不受影响。
   - `remote_content_policy=disabled`：不外发任何内容。`public_only`：有效策略为 `remote_allowed` 的内容可以外发，不论这个值来自资源自己、偏好还是类型默认。`explicit_per_resource`：只有资源自己的 `ai_policy` 写明 `remote_allowed` 才外发；靠偏好或类型默认得到的 `remote_allowed` 按 `local_only` 处理。资源上的 `remote_allowed` 只能来自使用者对确定资源的设置（逐条设置，或 ADR-013 的导入整批选项与批量操作）。不变量：自动规则只能让资源的有效策略不变或更严，不能让它比规则执行前更容易外发（写入 `remote_allowed`，或写入 `inherit` 撤销使用者选的 `local_only`、`disabled`，都不行）；使用者对资源或确定批次选择了不外发，只有使用者随后对同一资源或批次明确放宽才恢复。规则的取值、执行时序（隐私规则要在首次可能外发之前生效）与 `RuleWrite` 的约束，由 T058 开工前的 ADR 定。
4. **偏好用谁的。** 资源的 `ai_policy` 为 `inherit` 时，按类型的默认取这个工作区全体成员里最严的一个（`disabled` 严于 `local_only` 严于 `remote_allowed`）。成员没有偏好行、或偏好里没有这个类型，就按 `contracts/enums.json` 的出厂默认参与比较。个人工作区就是本人的。这样任何成员都不会因为别人放宽了偏好，让自己认为是私人的那类内容外发。
5. **模型条目的信任边界（S-H4）。** `location=host` 的条目整条由实例部署配置定义：地址、适配器、角色与模型名。工作区只能从中选用、启停与放进路由；`setAISettings` 写入的 host 条目与实例配置里的某一条不完全一致（新造的地址，或地址相同而适配器、角色、模型不同），返回 422。`location=connector` 的条目 `base_url` 为空。`location=remote` 的条目由工作区自己填写，受第 6 条约束。
6. **出口判定（S-H4 的出口部分）。** 所有模型调用只经过一个出口模块（docs/12 第 4 节）。每次发送前，出口重新计算并核对下面三项，任何一项不符就不发送，写一条 `ai_runs`（`state=failed`，记原因，不记正文）：
   - 工作区的 `enabled`、目标模型条目自己的 `enabled`、有效策略与两个总开关（docs/12 第 3 节的顺序，加上第 3、4 条）；
   - 目标条目的位置是否允许：发往 `remote` 要求有效策略为 `remote_allowed` 且工作区与实例的开关都允许；`local_only` 只能发往 `connector` 或 `host`；`disabled` 不发给任何生成模型；
   - 最后一跳与标注相符：`host` 只连实例配置里那条的地址，每次发送时实际连接的对端都必须是这台云主机上的模型服务：落在部署配置写明的本机地址范围里（回环，以及本机模型容器所在的网段）；名单里的名称解析到范围以外，即使是别的私网地址，也不发（D15：嵌入与重排在云主机本机完成）；`remote` 的地址解析后不能是回环、私有、链路本地或云元数据地址（与 docs/17 第 2 节同一套判定）。两者都连接绑定校验过的地址，不跟随重定向。`connector` 不直连，只走连接器的请求队列；连接器那一跳由连接器负责：每次发送正文时，实际连接的对端都必须是本机或内网地址（回环、私有、链路本地），连接绑定校验过的地址，不跟随重定向；指向公网地址的配置拒绝启动（参考实现 `connector/zhicang_connector.py` 的这项改动与验收归 T052，验收包括启动之后解析结果变成公网地址的情形）。

   部署配置可以另列放行的地址（默认为空），只给开发与测试里的记录端点用。
7. **验收归属。** T018 用本机受控的记录端点验收第 1、2、3、5、6 条：
   - 允许外发的合成请求到达记录端点（阳性对照）；local_only、disabled 夹具的任何片段都不出现；
   - 同一条已入队的请求，只关掉工作区的 `enabled`、或只停用目标模型条目时，记录端点新增的请求数都为零；
   - 没有设置行时，`getAISettings` 逐项返回第 2 条的默认值；用 `setAISettings` 保存非默认的设置后，另一次读取逐项读回五项设置与四个路由槽位；两次响应都通过 OpenAPI 校验；
   - 第 3 条用一篇 `ai_policy=inherit` 的文章、所有成员都没设偏好来验收：`public_only` 下按出厂默认请求到达（阳性对照）；只把工作区切换为 `explicit_per_resource` 后新增零次；再只把这篇文章显式设为 remote_allowed，请求到达；另用一篇 `inherit` 的文档、所有成员都把文档类型设为 remote_allowed：`public_only` 下请求到达，只切换为 `explicit_per_resource` 后新增零次（成员偏好不算逐资源授权）；
   - 第 4 条单独验收，角色固定：同一篇 `inherit` 的文章在 `public_only` 下由所有者发起请求、远端收到；只由另一名普通成员把文章类型收紧为 local_only 后，所有者再次发起，远端新增零次。另由所有者把文档类型放宽为 remote_allowed、普通成员不设，所有者发起的 `inherit` 文档按 local_only 处理（远端零次）；
   - host 条目与实例配置不一致时 422；名单里的 host 收到一次请求并返回重定向时，第二个端点收到零次，这次调用记为失败；同一个名单名称指向受信的本机服务时收到请求、改为指向本机范围以外的受控私网端点时，那个端点收到零次；标注为 remote 而地址落在私有网段时，目标收到零次。

   T029 的探测与 T053 的正式适配器在各自调用路径上复用同一个出口复验，T052 复验连接器那一跳。

**代价。** 多一张表；多人工作区里，一个成员把某类内容设为 local_only（或没有设、而出厂默认是 local_only），工作区里这个类型、`ai_policy=inherit` 的资源都不外发。本机模型要在部署时配置，工作区不能自己加。连接器不能再转发到公网上的模型。

**迁移方式。** 改 `database/001_initial.sql`（新表与行级安全）；产品还没有发布，没有既有数据。

**影响的文件。** `backend/app/migrate.py`（注释里的表数）、`database/001_initial.sql`、`database/README.md`、`docs/06_DATABASE.md`、`docs/12_AI_PROVIDERS_PROMPTS.md`、`docs/29_REVIEW_CHANGELOG.md`、`docs/34_MODEL_CONNECTOR.md`、`README.md`、`START_HERE.md`、`validation/test_contracts.py`、`validation/test_database_live.py`、`validation/test_drift.py`、`MANIFEST.json`。新增一张表 `ai_settings`；不新增接口、命令、类型、枚举值。

## ADR-029｜驱动：会话的步数上限与进展判断｜接受

**背景。** 2026-12-01 驱动第一次正式运行（`reports/runtime/drive/20261201T113606Z-1688165/`），暴露 ADR-027 的两处设定与 goal.md 对不上：

- 第 1 轮会话 9 分钟就用完了 `--max-turns 40`（41 步，`error_max_turns`），没有提交。ADR-027 把 `max_iterations_per_session` 直接当成工具调用的步数，可 goal.md 说的是“每个会话最多 40 个有实质产出的迭代”：一个迭代是一整轮开发循环（读状态、选任务、读规格、写测试、实现、跑测试、提交、自检），要几十步。40 步连规格都读不完，下一个会话又要从头再读。
- 第 2 轮提交了 T018 第 2 片，跑完了第 1 轮 Codex 审核。但 `last_verified_commit` 与 `completed_tasks` 只在任务验收通过时才变；一个任务要分几片、跨几个会话，驱动会把在做实事的轮次记成“没有进展”，连续 3 轮就停。

**决定。**

1. 传给会话的 `--max-turns` 等于 `max_iterations_per_session` × 25（`scripts/drive.py` 的 `TURNS_PER_ITERATION`）。预算文件的值与含义都不变，仍是迭代数。默认 40 个迭代即 1000 步，这只是兜住失控循环的上限；实际限制单个会话的是单轮时长（默认 120 分钟）与总时长 `max_wall_clock_hours`。
2. 进展多一条：会话之后本地分支（`refs/heads`）与 HEAD 上有会话之前任何引用都够不到的非合并提交，而且改到 `.ai/state.json` 以外的文件。会话前的排除基线是全部引用（本地分支、远端跟踪分支、标签，以及 `refs/prefetch` 等其他命名空间）与 HEAD（快照里的 `known`），会话后的候选是本地分支与 HEAD（`tips`）；用 `git log --no-merges --no-renames --root -z --name-only --stdin` 取新增提交改到的文件，写进每轮记录的 `new_work_files`：提交经标准输入传入，不受命令行长度限制；重命名拆成删与增，原路径也记；根提交与空树比较，不受用户的 `log.showRoot` 影响；路径按原始字节去重，合法 UTF-8 记成字符串，其余记成 `{"bytes_hex": …}`。
   - 以下都不算进展：只改状态文件（例行的迭代号更新，R2-02）；把会话前已经存在的提交合并进来或建分支指向它，不论它当时由哪个引用持有；改了没提交。
   - 查不了时按没有新提交处理，`new_work_files` 记为空值：会话前或会话后的引用没有读全（不当成空集合；git 退出码为 0 却在 stderr 报告了诊断，例如跳过读不了的引用，也算没读全；`for-each-ref` 的输出按 LF 字节切分，有一行不是“提交号 空格 refs/…”也算；任何一个引用指向对象库里没有的对象也算；引用指向 blob 或 tree 不算没读全）、git 出错或超时、记录的提交已经不在。
   - 会话之后的快照与这次查询共用一个 `SNAPSHOT_TIMEOUT_S`（20 秒），仍在 `GRACE_S` 预留的时间之内；会话已被叫停时不再查询。git 在自己的进程组里运行，期间每秒问一次人叫停与终止信号；叫停或到点都整组终止、不再运行后面的查询，但后果不同：
     - 到点：这次快照或查询按查不了处理（`new_work_files` 记为空值），不算叫停，驱动照常按其余停止条件决定是否开下一轮；
     - 叫停（STOP 文件或终止信号）：记住原因，这一轮按叫停处理，驱动停下（STOP 随后被删也不再开一轮）；会话前的快照期间看到叫停，同样不再开会话。
   - 整组终止管到的是 git 运行期间还在它进程组里的进程。驱动只运行 `rev-parse`、`for-each-ref`、`cat-file`、`log` 四种只读查询，它们不派生子进程（用例用 `GIT_TRACE` 核对），所以驱动不另外追踪离开进程组、或在 git 退出后仍在运行的进程（见“代价”）。
3. 其余停止条件不变：受阻项、同一根因、总时长、STOP 文件与终止信号。

**代价。** 单个会话变长，每轮花费随之增加（第 1 轮 41 步约 3.19 美元）。会话自身的模型费用不在 `.ai/budget.json` 的范围内（见 budget.json 的说明），由人另设上限。只看提交算进展，代理可能用无意义的提交拖延驱动停下；但这些提交要过 Codex 审核与 CI，改了哪些文件也记在 `new_work_files` 里，人可以复查。这比让在做实事的驱动停下代价小。已知的边界：会话期间从远端新取来、会话前本机没有任何引用知道的提交（例如别人刚推送的）会被算进去；rebase 重放的提交是新提交，也算；会话里删掉的分支上、已经没有引用的提交不算；git 查询派生的进程如果另开会话、或在 git 退出后仍在运行，驱动不追踪。真实的 git 跑上面四种只读查询不派生子进程，只有被换掉的 git，或部分克隆（partial clone）按需从远端取对象时才会；本仓库不是部分克隆。

**迁移方式。** 不涉及数据。已经在运行的驱动要重启才按新规则：`touch reports/runtime/drive/STOP`，等它停下，删掉 STOP，再启动。

**测试。** `validation/test_guardrails.py`：
- 步数按 25 倍传给会话：含检查点核验过的预算，以及运行中收紧后的新预算；
- 新提交算进展，提交在另开的工作分支上、会话结束时 HEAD 已切回原分支也算；
- 中文与换行的路径原样记进 `new_work_files`；非 UTF-8 路径按字节记，不与字面相近的路径并成一条；重命名的原路径也记，改名成状态文件藏不住原路径；关掉 `log.showRoot` 时孤立分支的根提交照样算；
- 会话后只由新的远端跟踪引用够得到的提交不算，只由分离 HEAD 够得到的新提交算；
- 只提交状态文件、只合并会话前已有的提交（本地分支、远端跟踪分支、附注标签各一例）、改了没提交，都不算进展，照样连续 3 轮后停下；
- 会话前列不出引用时不当成空集合，其他分支上原有的提交不算；git 跳过坏引用、只在 stderr 警告时也一样；会话后的引用指向缺失的对象时快照作废；引用名含 U+2028、U+0085 时快照照常；
- 会话前只由 `refs/prefetch` 持有的提交，会话里建分支指向它不算；先提交代码、最后只提交状态文件，代码那次照样算；记录的提交已经不在时按没有新提交处理；
- 会话之后的 git 查询共用一个截止时间，快照用掉的时间 git log 不能再用，时间用完就终止并不再运行；到点不算叫停；会话已被叫停时不查新增提交；快照期间叫停，git 与仍在它进程组里的子进程在一秒内终止，驱动按叫停停下；会话前的快照期间看到 STOP、随后 STOP 被删，也不开会话；
- 指向 blob、tree 的轻量标签不让快照作废；`for-each-ref` 的输出有空行或缺末尾换行时整份作废；
- 驱动的四种 git 查询不派生子进程：打开 fsmonitor、自动 gc 与维护、签名显示、分页器与颜色等配置，`GIT_TRACE` 里也没有派生子进程的记录。

**影响的文件。** `scripts/drive.py`、`validation/test_guardrails.py`、`docs/40_AUTONOMOUS_DEV_VM.md`、`MANIFEST.json`。不新增接口、表、命令、类型、枚举值；不改 `.ai/budget.json`。

## ADR-030｜T018 第 2 片：每日预算的取值，实例撤下的本机模型条目｜接受

**背景。** T018 第 2 片（工作区 AI 设置的读写接口）审了 8 轮，又做了收口复核，仍剩两处争议，都是合同没写清（分支 `agent/t018-ai-settings` 的提交 `a218d69` 里 `reports/evidence/T018/review.md` 的“第 2 片停审与收口复核”一节；收口复核的原始结果 SHA-256 `f6fc0deccd89d5638672e561077beb3951058f0c773353190c82a579b3e88591`）：

- `AISettings.daily_budget` 只写了非负数。请求里的 JSON 数字由服务端（Python `json`）与浏览器（JavaScript）读成 IEEE 754 双精度；psycopg 把浮点数按 float8 绑定，PostgreSQL 把 float8 转成 numeric 时只留 15 位有效数字。所以合同允许的值，有的存不准（`1.000030517578125`），有的在应用看到之前就变了（`9.9999999999999999` 读成 10）。只限制有效数字的位数收不住：限 15 位会拒绝本来能精确保存的值，而超出双精度的字面量在检查之前就已舍入。
- ADR-028 第 5 条要求 `setAISettings` 写入的 host 条目与实例配置完全一致。实例撤下一个本机模型以后，工作区里那条条目还被路由、嵌入档案、AI 运行记录引用。照字面要求，每次保存都得带上它，于是都会被 422，工作区连关掉外发都存不了（第 2 片第 2 轮的 R2-02，高）。第 2 片的做法是“原样带上且停用就放行”，审核者四次按字面要求指出它不合第 5 条。

**决定。**

1. **每日预算是金额。** `daily_budget` 为 null（没有设），或是 0 到 1,000,000 之间、至多两位小数的有限数，单位是美元（设计原型的预算对话框标的就是美元；`ai_runs.reserved_cost`、`actual_cost` 用同一单位，计费由 T029 落实）。
   - 客户端（包括本产品的界面与设计原型）只发送这样的字面量：不用指数，小数点后至多两位，不超过 1,000,000。对这样的字面量，按双精度读取与按十进制精确读取，得到的结论相同。
   - 服务端把请求里的数字读成 IEEE 754 双精度（RFC 8259 第 6 节说的通行做法），范围与两位小数都按读出的值判断：读出的值必须在 0 到 1,000,000 之间，并且恰好是某个至多两位小数的十进制数最近的双精度值，否则 422。负零按 0；NaN 与无穷不合法。超出上面写法的字面量不在合同之内，服务端照样只按读出的值判断（`9.9999999999999999` 读成 10、`1000000.00000000001` 读成 1000000，都合法），不另设按十进制精确解析的请求校验层。
   - 范围内至多两位小数的数，不超过 9 位有效数字。不超过 15 位有效数字的十进制数转成双精度、再按 15 位有效数字输出，得到的是原数，所以这样的金额能经双精度精确往返。服务端在绑定之前就按读出的双精度值判断，然后以这个十进制数本身（不是 float8）绑定写入，读出后转成 JSON 数字原样返回。请求、存储、响应与浏览器里看到的是同一个金额。
   - 数据库：`ai_settings.daily_budget numeric CHECK(daily_budget>=0 AND daily_budget<=1000000 AND daily_budget=round(daily_budget,2))`，存进去的 numeric 不合规就被拒绝。它只是兜底：约束看到的是转换以后的 numeric，看不到 float8 绑定时已经发生的舍入（例如 float8 的 `0.30000000000000004` 转成 numeric 是 0.3），所以上一条服务端的判断不能省。
   - OpenAPI：`AISettings.daily_budget` 加 `maximum: 1000000`，在说明里写明“美元，至多两位小数”。不用 `multipleOf: 0.01` 表达两位小数：常见的 JSON Schema 校验器用浮点除法判断倍数，会把合法的 0.29 判为不合格（0.29 / 0.01 = 28.999999999999996）。
   - 设计原型的预算对话框同步：只收 0 到 1,000,000、至多两位小数的金额，留空表示不设（null，显示为“未设置”），否则提示错误、保留原来的预算；按回车与点保存走同一条校验。
   - `provider_configs.daily_budget` 不在接口里，去留仍归 T029（ADR-028 第 2 条）。`max_cost` 等其他金额的精度，由 T029 开工前另定。
2. **实例撤下的本机模型。** 工作区里还存着、而实例部署配置里已经没有的 host 条目，下面叫“撤下的条目”。
   - 出口不向它发送：ADR-028 第 6 条要求每次发送前按当前实例配置核对，这一点不变。
   - 它不会被自动删除：AI 运行记录与嵌入档案还引用它。没有被引用的，工作区可以删除；被引用的，删除照旧返回 409。
   - 被 AI 运行记录或嵌入档案引用的条目（不论是否撤下）不能改模型身份：`location`、`role`、`provider_type`、`base_url`、`model_name`、`connector_id` 任何一项变了就返回 409。名称与启停可以改（撤下的 host 条目另受下一条限制）。要换模型就新加一条。这样每条运行记录与嵌入档案指向的，始终是它当时用的那个模型。
   - 每一条按请求里写的 `location` 选校验规则：请求里是 host 的，按 ADR-028 第 5 条核对实例配置；是 remote 或 connector 的，按它们自己的规则（同一个 id 从 host 改成 remote，就按 remote 的规则核对）。ADR-028 第 5 条说的“写入 host 条目”，指请求里 `location` 为 host、而不是原样带上一条已存条目的那些。`setAISettings` 的请求原样带上一条撤下的条目，不算写入，放行。“原样”指：请求里的这一条对应到这条已存条目（带着它的 `id`；或者不带 `id`、按重发对应到它：带 `id` 的条目先占住各自的已存条目，不带 `id` 的按请求里的先后，依次对应到还没被占用、各个写入字段都与它相同的已存条目中 `(created_at, id)` 最早的一条，每条已存条目至多对应一次）；`name`、`location`、`role`、`provider_type`、`base_url`、`model_name`、`connector_id` 都与已存的相同（请求里不写的可选字段按 null 比较）；`api_key` 为 null 或不写；`enabled` 为 false（不论原来是不是启用的）。不满足其中任何一项（例如只改了名称，或者要启用它），就照第 5 条核对，与实例配置不一致就 422。
   - 原来就指向撤下的条目的路由槽位，可以保持不变；用到它的调用在发送前被出口拒绝，记一条失败的 `ai_runs`。把槽位改成指向撤下的条目，返回 422。
   - 判定顺序：先按 ADR-028 第 5 条与其他字段规则（含路由槽位）核对整个请求，不合规就 422；都合规以后，再查被引用条目的模型身份，变了就 409。两种失败都不改动已存的设置。
   - 不合规的条目在 422 的 `error.details.fields` 里以 `body.providers.<序号>` 指出，客户端据此定位到那一条。设置页怎么标出撤下的条目、提示先停用，归 T029（ADR-024 让它认领模型设置界面），由它开工前补进设计原型。
3. 其余照 ADR-028。

**代价。**
- 每日预算只能精确到 0.01 美元，最大 1,000,000 美元。
- 实例撤下的条目如果还是启用的，工作区下一次保存设置时还要留着它，就得在请求里停用它（原样带上、`enabled` 设为 false）；也可以删掉它（没有被引用时）或改成别的条目（不能改模型身份的除外）。界面要提示这一点。
- 被引用的条目（撤下的也一样）一直占着模型条目的名额（`providers` 至多 20 条），既删不掉，也不能改成别的模型；名额满了就加不了新模型。怎么腾出名额（例如给 AI 运行记录定保留期），归 T029。
- 实例在工作区换好嵌入模型之前撤下正在使用的嵌入模型，向量检索会停到工作区按 docs/13 建好新配置、切换完成为止（关键词检索照常）。部署时应先换好、再撤下。

**迁移方式。** 改 `database/001_initial.sql` 里 `ai_settings.daily_budget` 的约束。产品还没有发布，没有既有数据。

**测试。**
- `validation/test_database_live.py`：`ai_settings.daily_budget` 接受 0、0.29、1000000；拒绝 0.295、1000000.01、负数。
- `validation/test_contracts.py`：OpenAPI 里 `daily_budget` 的上限是 1000000，没有 `multipleOf`。
- `validation/test_prototype.py`：原型的预算对话框存得下 0.29（按回车）、0 与 1000000；0.295、1000001、-1、1e3 提示错误，预算不变；留空存为 null，显示“未设置”。
- 接口层的检查与撤下条目的规则，由 T018 第 2 片实现并验收，至少包括：撤下的条目被嵌入档案引用且仍启用时，`enabled=true` 的请求被 422，`body.providers.<序号>` 指向它；停用它、同时关闭外发的请求成功，原来的槽位不变；停用请求里不写 `connector_id` 与写成 null 都成功；随后把它改成实例配置里另一条本机模型（第 5 条合规）返回 409；只被 AI 运行记录引用的条目这样改也返回 409；只改名称或要启用它，返回 422；同一个请求既这样改模型身份、又让 `routing.embedding` 指向生成条目时返回 422（路由），只修正路由后返回 409，两次都不改动已存的设置；一条启用着的撤下 host 条目、路由都为空时，同一个 id 改成字段合法、`enabled=true` 的 remote 条目：有运行记录引用的返回 409，没有引用的成功；两条字段完全相同、都已停用的撤下条目 A（较早，被运行记录引用）与 B，请求里只带一条不带 `id` 的同样条目时，它对应到 A，B 被删除，请求成功。预算：经接口保存 0.29 读回 0.29、0.3 读回 0.3；原样发送字面量 `1000000.00000000001` 的请求体读回 1000000；`0.30000000000000004` 返回 422，已有的预算不变。
- 出口由 T018 验收：实例配置里同一个本机记录端点地址上有 A、B 两个模型，工作区各有一条启用的条目，合成请求先确认两条都能到达；然后只从实例配置里撤下 A，记录端点照样可达，工作区的条目与路由都不变；再次调用时，发给 A 的请求在端点新增零次，并多一条 `state=failed` 的 `ai_runs`，发给 B 的照样到达（出口按整条模型核对，不只看地址）。

**影响的文件。** `contracts/openapi.yaml`、`contracts/openapi.json`（生成）、`contracts/i18n/prototype-strings.json`（生成）、`database/001_initial.sql`、`design/web/app2.js`、`docs/12_AI_PROVIDERS_PROMPTS.md`、`docs/29_REVIEW_CHANGELOG.md`、`validation/test_contracts.py`、`validation/test_database_live.py`、`validation/test_prototype.py`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值。

## ADR-031｜T018 第 5 片：出口在并发与时限上保证到什么程度｜接受

**背景。** ADR-028 第 6 条要求出口每次发送前重新判定，没有说三件事：收紧设置与正在写出的请求谁先谁后；调用的时限管哪些等待；什么情况下一定留下 AI 运行记录。T018 第 5 片（单一出口，分支 `agent/t018-egress` 的提交 `283fae3`）审了 4 轮，高、中级条数是 5、4、5、5，收口复核又有高 1、中 3（记录在该分支 `reports/evidence/T018/review.md` 的“第 5 片”一节，收口复核原始结果 SHA-256 `2c7de1e4e9b32c7b06767c7aa66b49675ba9ecaa56c3e0c9f0c94b2f245bb081`）。出口的主体从第 2 轮起没有新意见，意见都落在这三件事上，每修一层就引出下一层；其中等数据库连接池给连接的时间，SQLAlchemy 不能按次限制。这里按实现定下边界。

**决定。**

1. **范围与两次判定。** 本条只管出口直连的 `host` 与 `remote` 条目。`connector` 条目的请求经连接器的请求队列送达，最后一跳由连接器负责，归 T052、T053（ADR-028 第 6 条）；在那之前，出口在建连之前就拒绝 `connector` 条目，记 `failed`：前面的判定都放行时，原因是 `not_a_direct_target`，否则是前面判定给出的原因。出口按 ADR-028 第 6 条核对目标条目的位置是否允许，不看路由槽位：调用用哪个条目由调用方（T053 的路由）选定；按 docs/12 第 4 节，私有内容只能交给 `generation_private` 槽位的条目、槽位为空就不生成，这一项归 T053：在最后一次判定里，按锁到的 `ai_settings` 行（路由槽位是它的列）核对目标条目仍在有效策略要求的槽位上。这样最后一次判定之前提交的槽位修改会生效，之后的修改要等请求写完；T053 的验收至少包括：名称解析期间清空 `generation_private` 并提交，原来的本机端点收到零次。出口在写运行记录时判定一次；连接建好以后、写出任何字节之前，按同样的规则再判定一次（下面叫“最后一次判定”），并核对目标条目仍是同一个模型（位置、地址、适配器、角色、模型名；直连条目没有 `connector_id`）。最后一次判定不放行，就什么都不写出。
2. **哪些修改排在写出之前。** 最后一次判定对它依据的行加 `FOR SHARE` 锁，按锁到的值判定，锁不到的行按关闭处理：
   - 所有调用：目标模型条目；
   - 生成调用另加：工作区的 `ai_settings` 行、工作区行、调用涉及的资源行；发往 `remote` 的生成调用再加实例的 `allow_remote_providers`。

   嵌入与重排只发往本机（ADR-028 第 3、6 条），只锁条目。锁一直持有到整个请求（含正文）写完，即全部交给操作系统发送。所以对这些行的修改（关开关、停用条目、改条目的模型、收紧资源自己的 `ai_policy`）：在最后一次判定加锁之前提交的，这次调用按新值判定（新值不允许这次调用，或目标模型变了，就不写出；新值仍然允许，例如资源收紧为 local_only 而目标是本机条目，照常写出；这个条目是否也是 `generation_private` 槽位的，按上一条归路由核对）；之后才来的，要等持锁的事务结束才能提交，而事务在请求写完以后才结束；它成功返回以后，不会再有按旧值写出的请求。已经写出的请求收不回。两次判定都在 READ COMMITTED 下进行（不论数据库默认的隔离级别），等到锁以后的读取看得到锁释放之前提交的内容。持锁的数据库会话在写出途中断开（被终止、网络中断）时，锁随之释放，这里的先后不成立；写出照常进行，按第 4 条记为 `unknown` 或停在 `running`。

   成员偏好与工作区成员，由最后一次判定与资源在同一条语句里读出。它们的写入方（`setPreferences` 与成员变动，归最先实现它们的任务）在写之前先对工作区行加 `FOR NO KEY UPDATE` 锁，这样同样排在写出之前；新增的偏好行与成员行事先锁不到，只能靠这一步。外键检查只加 `FOR KEY SHARE`，不受这把锁影响。
3. **`timeout` 管哪些等待。** 一次调用只有一个截止时间，从进入出口算起（`timeout`，默认 60 秒）。它管两次判定里的每次等锁与每条语句（每条之前按剩余时间设 `lock_timeout` 与 `statement_timeout`），以及名称解析、建连、写出与读回复。最后一跳沿用这个截止时间本身，不按剩余秒数重新起算，所以交接前耽误的时间不会顺延它。写出之前按截止时间检查一次，已过就不写出；写出途中截止时间一到，定时器中止连接。最后一次检查与真正写出之间有调度间隔（线程可能恰好在这里被挂起），所以不能排除截止之后才写出，这时按第 4 条记录。截止之后才读完的回复不采用。下面五段不在内，所以一次调用的总时长可以超过 `timeout`：
   - 取得数据库连接：池满时等空位，由引擎的 `pool_timeout` 管（现在是 SQLAlchemy 默认的 30 秒），一次调用最多取三次连接（写运行记录、最后一次判定、写回结果），每次各算；新建连接、取出时的存活探测（`pool_pre_ping`）与每个事务开头设置隔离级别、工作区上下文的两条语句，不受调用的时限约束；
   - 不带资源重写运行记录的那一次：写运行记录在时限内没有完成（资源的键共享锁等不到，或别的锁），或资源在判定之后被删掉时，出口不带资源再写一次，不设时限。这时条目与工作区已经锁住，它只会等 `ai_runs` 表本身的锁，产品里只有迁移会占；
   - 发送之后把结果写回运行记录；
   - 等数据库回包：`lock_timeout` 与 `statement_timeout` 只限数据库服务端等锁与执行，语句已经执行完、回包却迟迟不到（网络阻塞）时，出口这边一直等；服务端事务这时仍持锁的，等它的修改方跟着等（迟到的是 `COMMIT` 的回执时，事务已经结束，锁已释放）；
   - 每个事务结束以后，把连接还给连接池时重置会话的数据库往返（`RESET ALL`、`RESET ROLE`、释放咨询锁）。卡在写运行记录那个事务之后的这一步时，请求都还没有写出：那个事务已经提交的，状态不再变，放行的是 `running`，拒绝的是 `failed` 与原因；已经回滚的（例如等工作区行超时），没有记录。
4. **运行记录。**
   - 不留记录、什么都不发：请求体不能编成合法的 UTF-8 JSON（孤立的代理项、NaN、不是 JSON 的值），在判定之前就拒绝（`bad_payload`）；调用方在交出途中改了资源列表、复制之后还没改回来（出口在复制请求体之前、之后各取一次，两次不一致），同样在判定之前拒绝（`call_changed`）。交给出口的调用（请求体与资源列表）在 `send` 返回之前，调用方不能再改：出口只在交出时复制一次，之后用的都是这份副本；改了又复原的并发改动出口查不出，由调用方保证，归 T053（与“正文与 `resource_ids` 同源”是同一条）；目标条目不在这个工作区；条目与它的工作区没有在时限内锁到并读到；写运行记录时等不到连接池；数据库出错（提交的回执丢失时，记录可能已经写入）。调用以错误结束。这一点细化 ADR-028 第 6 条的“不符就不发送，写一条 `ai_runs`”：条目不存在时，记录无处引用（`provider_config_id` 不能为空）；时限内读不到时，还没有作出判定。
   - 判定与它的运行记录在同一个事务里提交；提交之前进程退出或连接断开，两者一起撤销，没有记录，也什么都没发。这个事务提交以后，判定一定有记录：拒绝记 `failed` 与原因，放行记 `running`；锁到条目与工作区、作出判定以后，这个事务只会因为数据库出错或进程退出而提交不了。调用只涉及一个资源、而这个资源的行没在时限内锁到（例如正在被删），或在判定之后被删掉时，记录不带这个资源。
   - 放行的调用按结果改写：不超过最后一跳回复上限（8 MiB）、知道在哪里结束的完整 2xx 回复，并且读完以后最后一次检查时仍在截止之前，记 `succeeded`；回复收齐了而这次检查已过截止，记 `unknown`（`timed_out`）。“知道在哪里结束”指：响应头读到了结束它的空行，并且正文有 `Content-Length` 且全部收到、用分块传输且读到最后一块（长度为 0）及其后结束整条回复的空行，或按 HTTP 规定没有正文（204）。响应头或分块回复的结尾在空行之前就被对端正常关闭，记 `unknown`（`incomplete_reply`），被连接复位打断的记 `unknown`（`connection_failed`）；正文既没有长度也不分块的，读到连接关闭为止，截断与完整分不出来，2xx 也记 `unknown`（`unframed_reply`）；确定没有写出任何字节（最后一次判定不放行或取不到连接、超时、连不上），或者收到了非 2xx 的最终状态（之后断开也一样），记 `failed`；其余记 `unknown`，即请求已经开始写出、或不能确定没有开始（例如中途被打断，包括最后一次判定时数据库出错），模型可能执行过。最终状态是第一个 200 及以上的状态行，此前的 1xx 都是临时响应。
   - 写回结果时出错（例如等不到连接池、数据库断开）或进程中途退出，记录停在 `running`，含义与 `unknown` 相同；提交的回执丢失时，结果可能已经写入。以库里按运行 id 读到的状态为准。

**代价。**
- 生成请求写出期间，对第 2 条那几行的任何修改都要等，不只是收紧：`setAISettings` 的其他保存、资源的其他修改、对工作区行的修改也一样。要等到持锁的事务结束（提交或回滚）。截止时间一到，最后一跳就中止网络交换，出口随后结束事务；结束之前还有判定的计算与清理，所以修改方可能比截止时间多等一小段；执行调用的线程或进程被挂起时，锁会持有得更久，直到它恢复或会话断开。
- 偏好与成员的写入方要先锁工作区行；不照做的写入，与正在写出的请求之间没有先后保证。
- 调用的总时长不严格受 `timeout` 限制，见第 3 条。
- `unknown` 包括一部分其实没有写出的调用，按从严算。

**测试。** T018 第 5 片的 `tests/security/test_egress.py`，至少包括：
- 第 1 条：已入队的调用在发送时重新判定；名称解析期间关掉实例开关、或把条目改成别的模型，端点都收到零次；`connector` 条目被拒绝、记 `failed`；
- 第 2 条：名称解析期间把调用带的文章从 remote_allowed 收紧为 local_only，发往远端的被拒绝、端点零次，发往本机条目的照常到达（出口只核对位置；槽位由 T053 核对）；偏好的写入方先锁住工作区行、写了还没提交时，调用的最后一次判定等这把锁，写入方提交后读到新的偏好、不写出，出口用的引擎默认为 REPEATABLE READ 也一样；最后一次判定之后用 `setAISettings` 关掉工作区，写出被人为延后时，关闭要等整个请求写完才返回，下一次调用被拒绝；同样的时机把资源自己的 `ai_policy` 收紧为 local_only，或按上面的做法先锁工作区行、再给一名还没有偏好的成员写入收紧的偏好，两者都要等整个请求写完才提交，下一次调用被拒绝；名称解析期间删掉实例开关行，最后一次判定锁不到它之后再插入 true，仍拒绝；本机嵌入不等实例开关行；
- 第 3 条：设置行与条目先后被占时，总时长仍约为 `timeout`；条目被占之后接一个不回完的模型也一样；池里唯一的连接被占时，写运行记录前以超时结束、不留记录；工作区行被占时按时结束、不留记录；
- 第 4 条：复制请求体的同时，调用方清空资源列表，或者加进私有正文与它的资源 id（复制之后没有复原），都拒绝（`call_changed`），没有记录，端点零次；写完运行记录、提交之前中断，没有记录，端点零次；只有状态行就断开的 200、`Content-Length: 0` 之后在空行之前断开的 200、在空行之前断开的 204 记 `unknown`（`incomplete_reply`），没有长度信息的 200 记 `unknown`（`unframed_reply`），完整的 `Content-Length: 0` 的 200 与完整的 204（即使它声明了分块）记 `succeeded`；完整的分块 200 记 `succeeded`，在最后一块之后、在结尾字段中途、或在响应头的空行之前断开的记 `unknown`（`incomplete_reply`）；写完运行记录、交给最后一跳之前耽误到截止时间以后，什么都不写出，记 `failed`（`timed_out`）；含孤立代理项、NaN 或集合的请求体被拒绝（`bad_payload`），没有记录，端点零次；恰好 8 MiB 的 200 回复记 `succeeded`，多 1 字节记 `unknown`（`reply_too_large`）；连不上记 `failed`；写完运行记录以后、最后一次判定取不到连接时记 `failed`（`timed_out`），端点零次；302 的状态行到了而响应没读完，记 `failed`（`http_status`）；只收到 100 或 103 就断开记 `unknown`，103 之后的 200 记 `succeeded`；local_only 资源的行被占时发往远端，按时拒绝，记录是 `failed`/`policy_forbids_remote`，不带资源；判定之后、写记录之前资源被删掉，记录同样保留拒绝原因、不带资源。

**影响的文件。** `docs/12_AI_PROVIDERS_PROMPTS.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`；实现在 T018 第 5 片：`backend/app/ai/egress.py`、`backend/app/ai/outbound.py`（1xx、回复是否完整、沿用调用的截止时间）、`tests/security/test_egress.py`。不新增接口、表、列、命令、类型、枚举值。

## ADR-032｜T061：基础组件、登录页与设置“偏好 → 账号”的文案键｜接受

**背景。** T061 实现基础组件、登录页（`w19-auth` 的登录部分）与设置的“偏好”分区（修改登录密码、退出登录）。界面文案只来自 `contracts/i18n`（D19），这些界面上的句子目录里还没有。docs/37 第 1 节：“目录里还没有的句子从对照表取并起键名”，改目录是改合同。

**决定。** 两份目录同时加 45 个键、改一个键的英文，中文取原型的原句（`contracts/i18n/prototype-strings.json` 里有的），英文取原型的英文：

- 命令栏：`command.label`（命令栏的无障碍名称，原型 `design/core.js` 的 `aria-label`）、`command.placeholder.short`（760 像素及以下的短提示）、`key.enter`（主操作旁的按键名，两种语言都是 Enter）。
- 标签：`tag.by_ai`、`tag.by_user`（悬停与读屏时说明标签是谁加的，原型 `design/core.js` 的 `title`）。
- 应用外壳：`nav.main`（主导航的无障碍名称）、`nav.brand`（品牌标记链回首页的名称）、`nav.notifications`（只有图标的通知按钮的名称），原型 `design/web/app.js` 的 `shell()`。
- 对话框：`common.close`（右上角关闭按钮的无障碍名称，原型 `design/core.js` 的 `dialog()`；命令菜单的 `command.menu.close` 是按键说明，英文小写，不是同一处）、`common.ok`（不另给按钮时的默认确认按钮，好、OK）。
- 状态栏：填进 `statusbar.connector`、`statusbar.remote`、`statusbar.vault` 三个模板的状态词，`statusbar.connector.online`、`.offline`、`.none`，`statusbar.remote.on`、`.off`，`statusbar.vault.locked`、`.unlocked`（原型 `design/web/app.js` 的状态栏）。同一处的 `statusbar.processing` 英文从 `{count} processing` 改为原型的 `Processing {count}`（docs/37：同一处措辞不同以原型为准），中文不变。
- 登录页：`auth.tagline`（左侧的口号；英文在原型里是两行，与首页单行的 `app.tagline` 不同，中文相同）、`auth.pitch.box`、`auth.pitch.private`、`auth.pitch.encrypted`（左侧的三句说明；第一句与首页的 `app.lead` 措辞不同，按原型各用各的）、`auth.invite_only`、`auth.theme`（页脚的“切换主题”，与状态栏图标按钮的 `common.theme` 不是同一处）、`auth.fill`（没填用户名或密码）。
- 设置：`settings.section.prefs`、`settings.pref.language`、`settings.account`、`settings.account.note`、`settings.account.change_password`、`settings.account.sign_out`，修改登录密码对话框的 `settings.password.title`、`.current`、`.new`、`.again`、`.submit`、`.fill_current`、`.too_short`、`.mismatch`、`.changed`。
- 原型没有、接上真实接口才出现的情形，新写的句子：`auth.failed`（用户名或密码不对；不存在的账号与错误的密码是同一句，不透露账号是否存在）、`auth.too_many`（被限流）、`auth.unavailable`（连不上服务器）、`auth.session_ended`（会话失效回到登录页）、`settings.password.wrong_current`（现在的密码不对）、`settings.not_saved`（偏好没有保存）。

**代价。** 目录从 287 个键增加到 332 个。新写的六句没有原型可以对照，措辞以后可以改；改的时候两份同时改。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的目录检查（两份键与顺序一致、键名合乎命名规则、值不为空、占位符一致、英文里没有中文）。T054 第 2 片（PR #34）的前端测试 `frontend/apps/web/src/i18n.test.ts` 还会用国际化库格式化两份目录的每一条；它合并之前，main 上的 `i18n.test.ts` 只核对 `app.full_name`。界面里每种语言用它自己的名字（中文、English）称呼，取自平台的 CLDR 数据（T054 第 2 片的 `ownName`），不进目录。

**影响的文件。** `contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值。

## ADR-033｜T038：命令菜单页脚的按键名｜接受

**背景。** T038 做命令菜单（`w02-command-menu`）。原型的菜单页脚是三组按键说明：`↑ ↓ 移动`、`Enter Tab 选中`、`Esc 关闭`（`design/core.js` 的 `cmdbarHTML`）。说明文字已有键（`command.menu.move`、`.select`、`.close`），按键名只有 `key.enter`（ADR-032）。界面文案只来自 `contracts/i18n`（D19），lint 拒绝写在源码里的任何可见文字，箭头符号也不例外；改目录是改合同。

**决定。** 两份目录在 `key.enter` 之后同时加 4 个键，取原型的按键名，两种语言相同：`key.up`（↑）、`key.down`（↓）、`key.tab`（Tab）、`key.escape`（Esc）。

**代价。** 目录从 332 个键增加到 336 个。按键名不随语言变化，两份目录写同样的值。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的目录检查（两份键与顺序一致、键名合乎命名规则、值不为空、占位符一致、英文里没有中文）。用国际化库格式化两份目录每一条的前端测试来自 T054 第 2 片（PR #34，已合并进 main）；本分支叠在 ADR-032 上、早于它，分支上的 `frontend/apps/web/src/i18n.test.ts` 只核对 `app.full_name`，合并进 main 以后这四个键才经过那项逐条格式化。命令菜单的界面用例在 T038 第 2 片。

**影响的文件。** `contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值。

## ADR-034｜T037：首页与命令菜单的整页截图比对并入 T099｜接受

**背景。** R037 与 T037 的验收要求首页（`w01-home`）与命令菜单（`w02-command-menu`）两页和 `design/web` 的对应页面做截图比对，差异在 docs/39 第 9 节的阈值内（差异像素不超过 2%；T061 的比对设施按 `design/pages.json` 的视口整页比较，两页是 1440×900 与 1440×1100）。ADR-023 把这两页的比对归给 T037，T061 的步骤也这样写。两页的基线除了命令栏与命令菜单，还有：左侧导航（11 个入口，待看与提醒带数字）、右上角的通知与头像、五个可以点的示例、“最近存入”列表（种子数据的星标数、标签、相对时间）、底部状态栏（模型在线状态、保险箱状态）。其中通知中心归 T042（docs/33 第 3 节“通知通道”的“应用内”一行，入口在网页右上角），状态栏组件归 T061，状态栏上的模型与保险箱状态由各自的任务提供；左侧导航、五个示例、“最近存入”列表，以及首页把通知与状态栏接进来，没有任务实现，示例与“最近存入”的文案在 `contracts/i18n` 里也没有键；星标数要来自 GitHub 的真实采样（T004，M3），不能为截图编造。

只比命令栏一块也过不了：原型首页的命令栏用了令牌表里没有的数值（`design/app.css` 的 `.cmd--hero`：外框内边距 14px、圆角 18px、输入字号 18px；`.cmd--hero .cmd__mode` 上下内边距 7px），界面只能用 `design/tokens.css` 的令牌（D24），T061 取了最近的令牌（`--s-3` 12px、`--r-bar` 14px、`--fs-xl` 20px、`--s-2` 8px）。在 T037 第 3 片的分支（`agent/t037-bar`，`7505187`）上，用 Playwright（Chromium）在同一个浏览器里把两边的首页命令栏各自截图：原型是 760×70，界面是 1392×62（首页还没有 760px 的栏宽）；记录见 `reports/evidence/ADR-034/review.md`。

**选项。** 一、T037 补齐导航、示例、最近存入与首页外壳，并造种子数据：超出任务，要新文案，星标不能编造。二、只比命令栏区域，或放宽阈值：docs/39 不许放宽，而命令栏区域在令牌定下之前也比不过。三、两页的整页比对并入 T099：它已负责存入回执页 `w03-receipts` 的整页比对，到那时三页的内容都已实现。

**决定。** 取第三种。T037 不做页面截图比对，它的验收（R037 与任务表）把这一句改为指向 T099；T099 的整页截图比对从存入回执页扩为首页、命令菜单与存入回执页三页；T061 的步骤相应改写。ADR-023 关于“首页与命令菜单两页归 T037”的一点由本条取代。另有两件事要人决定，在实现首页外观的任务开工前按 ADR 定下：左侧导航、五个示例、“最近存入”列表，以及首页接入通知中心（T042）与状态栏（T061 的组件）由哪个任务实现（示例与“最近存入”要先加文案键）；原型 hero 命令栏的四个数值（外框内边距、圆角、输入字号、模式标签的上下内边距）是补进令牌表，还是把原型改用现有令牌。

**代价。** M1 出关时首页与命令菜单没有截图比对。T037 合并以后，它的命令栏行为由组件测试（`frontend/apps/web/src/home.test.tsx`）与三种浏览器引擎的端到端测试（`tests/e2e/search.spec.ts`）覆盖：回车前的模式标签、Tab 切换、边输边搜的防抖与不发送、回车按模式执行、`/` 与 Ctrl/⌘+K、切换语言后文字仍在、首页只有一个主输入框；这些测试在 `agent/t037-bar`（`7505187`）上，本分支没有。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的需求与任务表检查；四档验证与生成文档检查的记录在 `reports/evidence/ADR-034/review.md`；三页的整页比对在 T099 的入口里。

**影响的文件。** `contracts/requirements.json`（R037 的验收）、`tasks/BACKLOG.json`（T037 与 T099 的验收、T061 的步骤）、`tasks/TASKS.md`（生成）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`、`reports/evidence/ADR-034/review.md`。不新增接口、表、列、命令、类型、枚举值。

## ADR-035｜T037：命令栏附件的“移除”与搜索过长的提示｜接受

**背景。** T037 的步骤要求命令栏接受粘贴与拖入的图片和文件（docs/31 第 1 节：“显示为输入框下方的附件条”），附件参与模式识别（D06：显式命令优先；没有命令、也没有触发自动加密时，带附件的输入识别为存入，`mode_detect.json` 的 `has_files` 用例）。原型的附件条每一项带一个移除按钮，按钮的可读名称是“移除 / Remove”（`design/core.js` 的 `mountCmd`）；`contracts/i18n` 里没有这个键（`later.remove` 是“移出”待看，含义不同）。另外，`SearchRequest.query` 最多 4,000 个字符，命令栏用 `/搜` 或 Tab 切到搜索时可能交出更长的文字，界面要在不发请求的同时说明原因，目录里也没有这句话。界面文案只来自 `contracts/i18n`（D19）。

**决定。** 两份目录各加 2 个键：`command.attachment.remove`（“移除” / “Remove”，取原型的写法），放在 `command.label` 之后；`search.too_long`（“要找的文字太长：最多 {limit} 个字。” / “Too long to search: {limit} characters at most.”），放在 `search.empty` 之后，`{limit}` 是 `SearchRequest.query` 的上限。

**代价。** 目录从 336 个键增加到 338 个。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的目录检查（两份键与顺序一致、键名合乎命名规则、值不为空、占位符一致、英文里没有中文）。用到这两个键的界面用例在 T037 第 3 片（分支 `agent/t037-bar`，提交 `e285ac5`）的 `frontend/apps/web/src/home.test.tsx`：粘贴与拖入的附件、移除按钮的可读名称、过长时的提示与不发送；这些用例随第 3 片的 PR 审核，不在本合同的验证范围内。

**影响的文件。** `contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值。

## ADR-036｜T029 开工前：模型密钥、价格与每次调用的费用上限、每日预算、探测、运行记下模型身份、替身模型｜接受

**背景。** T029（模型可插拔与预算）的步骤与验收，以及 ADR-028、ADR-030 留给它的几件事，合同都没有写到能直接实现的程度：

- **模型密钥。** `setAISettings` 要接受 `api_key`，用服务端加密主密钥（docs/21 第 4 节）加密写进 `provider_configs.secret_ciphertext`。还没定的有：主密钥放在哪、用什么算法；更新条目时 `api_key` 为 null 是什么意思；改了地址，旧密钥还留不留（T029 的步骤；在此之前非空的 `api_key` 一律 422）。后端现在没有任何加密库，remote 条目的地址可以是 `http://`。
- **费用上限。** 验收要求探测的 `max_cost` 跨重试有效，单次授权不够时不调用。可是合同里没有价格：发送之前算不出一次调用最多花多少，`max_tokens` 只限制输出的长度，不限制金额。每日预算也一样，只在 ADR-030 定了取值。
- **结算。** 合同没定服务商不报费用时怎么算（docs/12 第 5 节要求记为未知，不记为零），“每日”按哪个时区。原型的模型页显示“已花 / 预算”，`AISettings` 里却没有已花的数。
- **探测。** `testAIProvider` 返回任务收据，由 worker 执行（T019），`status_url` 指向的 `getJob` 还没有实现。还没定的有：
  - `max_cost` 的精度（ADR-030 留给 T029）；
  - 回包丢失后重发，会不会多出一份授权；
  - 入队以后条目被改了，授权会不会用在别的模型上；
  - 探测结果写到哪里：`AIProvider.healthy`、`last_checked_at` 现在恒为 null，`provider_configs` 没有对应的列。
- **名额。** 按 ADR-030 第 2 条，被 AI 运行记录引用的条目不能改模型身份，也删不掉。模型条目至多 20 条，用过的条目一多，工作区就换不了模型；探测也写运行记录，地址填错的条目测一次就锁死了（ADR-030 把腾名额留给 T029）。
- **替身模型。** ADR-024 要 T029 提供替身。依赖它的任务在普通开发测试里都走替身，不发真实请求、不产生费用；验收用记录调用次数的替身检查费用上限。替身怎样与正式条目分开，生产环境怎样保证用不上它，都还没定。
- **两列的去留。** `provider_configs.remote_policy` 与 `daily_budget` 不在接口里，去留归 T029（ADR-028 第 2 条、ADR-030 第 1 条）。

**决定。**

1. **主密钥与加密。**
   - `app_config.json` 增加可选的键 `secret_key`：32 个随机字节的标准 Base64（44 个字符）。格式不对，程序拒绝启动。
   - 加密用 libsodium 的 AEAD `crypto_aead_xchacha20poly1305_ietf`，经 PyNaCl 调用。后端因此新增 PyNaCl 依赖，锁文件照 `pyproject.toml` 的 `exclude-newer` 取版本。这仍是 docs/04 选定的 libsodium，不自己实现密码算法。
   - 关联数据由固定顺序的五个字段编码而成：工作区 id、条目 id、`location`、`provider_type`、`base_url`，后三项取填写密钥时条目的值。
     - 编码：前缀 `techvault:provider-key:v2`，然后每个字段依次写 4 字节大端的 UTF-8 字节长度，再写字段本身。
     - 字段里有冒号或其他分隔符也不会混淆：适配器名与地址的不同组合，得到的关联数据也不同。

     最后一跳用锁住的条目当前的值解密，所以：
     - 一条密文搬到别的条目或别的工作区，就解不开；
     - 条目的地址、位置或适配器不论经什么途径变了，旧密钥都解不开，不会发往新的目的地。

     为新地址显式填写密钥时，重新加密。
   - 最后一跳解密以后，再按第 1 条的办法算出所得密钥的带密钥摘要，与锁住的条目的 `key_mac` 比对。不同就不发送，按 `key_unreadable` 处理。所以密文被换回轮换之前的旧密文时，请求不会带着与 `version` 不符的旧密钥发出。
   - 存储格式：1 字节版本号 `0x01`，24 字节随机 nonce，然后是密文。
   - 另存一个密钥的带密钥摘要，放在 `provider_configs.capabilities` 的 `key_mac` 键里：用 libsodium 的 `crypto_kdf` 从主密钥派生子密钥（上下文 `pkeymac1`），再以它为密钥对模型密钥做 `crypto_generichash`。设置接口靠它判断请求里的密钥是否与已存的相同（第 2 条），条目的 `version` 也用它（第 6 条）。所以设置接口从不解密，重新加密也不改 `version`。
   - 没有配置 `secret_key` 时，带非空 `api_key` 的 `setAISettings` 返回 503（`encryption_unavailable`），不改动已存的设置。
   - 密钥只在出口最后一跳、写出请求之前解密，以 `Authorization: Bearer <密钥>` 发给这个条目自己的地址。别的地方都不解密。
   - **带密钥的条目只走 HTTPS。** 发送时验证证书与主机名，照旧只连校验过的地址、不跟随重定向（ADR-028 第 6 条）。
     - 保存时，带密钥（新填的或已存的）而地址是 `http://` 的 remote 条目返回 422，`body.providers.<序号>.base_url`。
     - 最后一跳在解密之前再核对一次，以覆盖已有数据：不合规就不发送，原因 `insecure_transport`。
     - 不带密钥的 `http://` 条目照旧可用，例如开发与测试用的本机记录端点。
     - 最后一跳只发往设置接口收得下的地址（`plain_http_url`，含合同的 2,000 个字符上限）。绕过接口写入、getAISettings 显示不出来的地址，例如路径里有空格的或超长的，一律不发送，原因 `bad_url`。所以接口显示的地址、运行与指纹记下的地址，就是请求去的地址。本 PR 起这样执行。
   - 密钥不进日志、错误、运行记录与任何响应：接口只给 `api_key_configured`。
   - 写入密文时，同时在 `capabilities` 的 `cipher_digest` 里记下密文的 SHA-256。
   - 解不开（主密钥换了，或密文损坏）时，出口不发送，原因 `key_unreadable`，并在 `capabilities` 里记下 `key_unreadable`。
   - 使用者重新填写同一个密钥（摘要与 `key_mac` 相同）时，在下面任一情况下重新加密、替换密文，并清掉标记：
     - 有这个标记；
     - 已存密文的 SHA-256 不等于 `cipher_digest`，即密文已经损坏，即使出口还没试过解密。

     否则保留原来的密文（第 2 条）。主密钥轮换不在 M1。
2. **`AIProviderWrite.api_key` 的写法。**
   - 不写或为 null：保留已存的密钥（新条目就是没有）。只有一个例外：条目的 `location`、`provider_type`、`base_url` 任何一项变了，而请求没有给新的非空密钥，已存的密钥作废，`api_key_configured` 变为 false。密钥只发给使用者填写它时的那个地址。
   - 非空字符串：换成这个密钥。至多 4096 个字符，只能由可见的 ASCII 字符组成（`!` 到 `~`，不含空格），这样能原样放进 `Authorization` 请求头。否则 422，`body.providers.<序号>.api_key`。OpenAPI 加 `maxLength: 4096`、`pattern: ^[!-~]*$`，再加一条 `not`：凡含 `!` 到 `~` 以外字符的字符串都不合规。常见的正则实现里 `$` 会放过末尾的换行，所以要这一条。保存校验与最后一跳用同一条规则。
   - 空字符串：删除已存的密钥。
   - **重发同一份保存。** `setAISettings` 回包丢失后原样重发，结果不变。没带 id 的条目按下面的顺序对应到已存条目，每条已存条目至多对应一次：
     1. 带 id 的条目先占住各自的已存条目；
     2. 带非空密钥的条目：各个写入字段（含价格）都相同，而密钥的带密钥摘要等于已存的 `key_mac`，对应到其中 `(created_at, id)` 最早的一条；
     3. 不带密钥的条目，按 ADR-030 第 2 条的规则对应到剩下的。

     请求里的密钥与已存的相同（摘要相同），就保留原来的密文，不重新加密。所以条目的 id、`api_key_configured`、`version` 与等待执行的探测授权都不变。
   - 只有 `location=remote` 的条目能有密钥。host 与 connector 条目带非空 `api_key` 返回 422。
   - ADR-030 第 2 条“原样带上撤下的条目”要求 `api_key` 为 null 或不写，这一点不变。
3. **价格与每次调用的费用上限。**
   - `AIProviderWrite` 与 `AIProvider` 增加 `input_price` 与 `output_price`，单位是“美元每一百万个词元”，每项为 null（不知道），或 0 到 10,000、至多四位小数的数。读取与判断照 ADR-030 第 1 条的双精度办法，只是小数位改为四位。两项存在 `provider_configs.capabilities` 的 `prices` 键里，不改表结构。
   - 只有 remote 条目能填价格。host 与 connector 条目不计费，价格必须为 null，否则 422。
   - 发往 remote 条目的每次调用，出口在发送前算出这次调用的**费用上限**。
     - 输入词元的上界：按 UTF-8 计算，请求里全部要送去的文字的字节数，加上每条消息或每个输入 16 个，再加每次调用 1,024 个，作为服务端套用的模板与附加提示的余量。一个词元至少对应一个字节。
     - 输出词元的上界：生成调用的 `max_tokens`，必填，由发起调用的任务给出，探测是 1。嵌入与重排没有输出词元。
     - 一次生成只要一个候选：发往 remote 条目的生成请求里，`n` 与 `best_of` 只能不写或为 1，否则出口不发送，原因 `bad_payload`。所以 `max_tokens` 就是整次请求的输出上界。
     - 上限 = 输入上界 × `input_price` / 1,000,000 + 输出上界 × `output_price` / 1,000,000，按十进制精确计算。
   - 任一项价格为 null 时，上限未知。上限未知的调用：
     - 工作区设了每日预算，或调用带费用上限（例如探测）时，不发送，原因 `price_unknown`；
     - 没有预算也没有上限时照常发送，预留记 0，结算按第 4 条。运行的 `result` 记下 `ceiling_unknown`，与上限确实为 0 的运行区分开。
     - 本 PR 的出口还不计算上限，所以从本 PR 起，发往 remote 条目的每条运行都记下 `ceiling_unknown`。T029 上线的当天启用预算时，这些运行照样触发下面的 `spend_unknown`。什么都没写出、结算为 0 的不算。
   - 上限的保证有前提：价格是服务商实际收的价格，服务端在送去的文字之外附加的词元不超过上面的余量。T029 不能在发送前验证这两点。

     超出前提的，实际费用会高于上限：服务商收费高于所报的价格，或某个模型的模板与附加提示更长。这时按回复结算的实际费用照样计入当日已花与探测的授权余额，此后的调用照常核对，余额不够就不再调用。

     设置页在填写价格的地方说明这一点（界面的 ADR）。
   - 带上限的调用（探测的 `max_cost`）也只在这两个前提下保证。前提不成立时，第一次调用的实际费用就可能超出使用者确认的上限。OpenAI 兼容接口没有让服务端强制费用上限的通用办法，T029 也无从在发送前验证服务端的模板。所以 T029 的验收里“单次授权不够时不调用”，按这里算出的上限判断授权够不够。**这一点由人在合并本 ADR 时确认。**
4. **结算与用量。**
   - 金额都是美元。`ai_runs.reserved_cost` 是发送前预留的上限，`actual_cost` 是结算后的费用，null 表示未知。
   - host 与 connector 条目的运行，预留与结算都是 0。
   - remote 条目的运行按下面的顺序结算：
     1. 什么都没写出就结束的（出口拒绝，或连接没建起来）：0；
     2. 回复带有限的非负 `usage.cost`：这个数；
     3. 价格已知，回复带 `usage.prompt_tokens`、`completion_tokens`：词元数乘价格；
     4. 其余（回复不带用量或费用，没收到可用的回复，状态是 `unknown`）：null，即未知，不记为零（docs/12 第 5 节）。
   - 回复带词元数时，记进 `ai_runs.input_tokens`、`output_tokens`，并按运行发生时条目的位置累加到 `usage_counters`：remote 记 `ai_remote_tokens`，host 与 connector 记 `ai_local_tokens`。
   - 每个角色必须有的输出，与可有可无的计费字段分开判断：
     - 必须有的输出（第 9 条）合规，就算成功，不论带不带用量与费用；
     - 必须有的输出缺失或类型不对，算回复不合规。
5. **每日预算。**
   - “每日”是 UTC 的自然日，按 `ai_runs.created_at` 归日。读取与核对时的“当天”取执行那条语句的时刻（`statement_timestamp()`），不是事务开始的时刻：等锁跨过午夜的请求，看到的是新的一天。
   - **当日已花**是这个工作区当天全部运行的 `COALESCE(actual_cost, reserved_cost)` 之和。按第 4 条，非 remote 的运行都是 0，所以不必看条目现在在哪里：条目后来改成 host、改了身份或被删除，它当天已经花掉的都不变。
   - **只管 remote 条目。** host 与 connector 条目的调用不核对预算，预算用尽时本机的嵌入、重排与检索照常。
   - **预留。** 出口记录一条发往 remote 条目的运行时，把这次调用的上限记成 `reserved_cost`。`daily_budget` 不为 null 时同时核对，下面任何一项成立就不发送，记一条失败的运行，预留与结算都记 0：
     - 当日已花已经不少于预算，包括预算为 0、上限也为 0 的调用：原因 `budget_exhausted`；
     - 当日已花加上这次的上限超过预算：原因 `budget_exhausted`；
     - 当天有 `ceiling_unknown` 而实际费用仍未知的 remote 运行（多半是设预算之前发出的）：原因 `spend_unknown`。它花了多少无从知道，在这一天剩下的时间里不再发送，界面提示原因。
   - 同一工作区的核对与预留串行：在锁住这个工作区的 `ai_settings` 行之后进行，不会有两次调用看到同一份余额。
   - **结算也排进同一把锁。** remote 运行的结算会改当日已花。结算之前先锁住这个工作区的 `ai_settings` 行（`FOR NO KEY UPDATE`）；带 `job_id` 的，再锁任务行（`FOR NO KEY UPDATE`）。
     - 最后一跳持有设置行与任务行的 `FOR SHARE` 到请求写完，两者冲突，所以结算与最后一跳的核对按锁排序：在核对之前提交的结算，核对看得到；在核对之后的，等请求写完。
     - 加锁的顺序总是先设置行、后任务行，与最后一跳相同。
   - **最后一跳再核对一次。** 发往 remote 条目的每次调用，都在 ADR-031 的最后一次判定里，锁住设置行与条目之后，按当前的价格与预算重新核对。这时当日已花里有这次的预留，只算一次。运行在记录时写下它预留所用的价格，以便比对。不发送的情况：
     - 条目的价格已经不是预留时的价格：原因 `price_changed`，可以重试，按新价格重新预留；
     - 价格已经变成未知，而工作区现在设了预算：原因 `price_unknown`；
     - 预算已经收紧、容不下这次调用：原因 `budget_exhausted`；
     - 工作区现在设了预算，而当天有 `ceiling_unknown`、实际费用仍未知的其他 remote 运行：原因 `spend_unknown`；
     - 这次运行记录的那一天（UTC）已经过去：原因 `day_changed`，可以重试，重新预留时算进新的一天。

     这几种情况下，这次的预留都结算为 0。
   - `daily_budget` 为 null 表示不设预算，不拦截。
   - `AISettings`（`getAISettings` 与 `setAISettings` 的响应）增加两个只读字段：
     - `daily_spent`：当日已花，美元，非负；
     - `daily_spent_unknown`：当日有没有 `actual_cost` 为 null 的运行（在途或结算为未知）。

     界面据此显示“已花 / 预算”，并在预算用尽时提示。
6. **探测（`testAIProvider`）。**
   - **请求。**
     - `max_cost` 是这一次探测连同重试可以花的总上限：美元，0 到 1，至多两位小数，按 ADR-030 第 1 条的办法读取。界面先让使用者看到并确认它，取消就不发请求；提交的值就是界面显示的值。
     - 请求带 `provider_version`，即确认框展示时条目的 `version`。`AIProvider` 增加只读的 `version`：模型身份（connector 条目不计地址）、价格与密钥的带密钥摘要（`key_mac`）的 SHA-256，不含密钥本身。
     - 请求必须带 `Idempotency-Key`（OpenAPI 给这个操作加上必填的请求头），界面每次确认生成一个新键。
     - 服务端先按工作区与这个键找已有的探测任务：
       - 找到，而规范化以后的请求（`provider_id`、换算成美分的 `max_cost`、`provider_version`）相同：返回原来的收据，不再检查条目现在的状态；
       - 找到，而请求不同：409 `idempotency_conflict`。

       所以回包丢失后重发，即使条目随后被改价、停用或删除，也只有原来那一份授权。
     - 没有找到才检查条目，合规就入队。`provider_version` 与条目当前的不同时，返回 409 `provider_changed`，界面要使用者重新确认。
   - **不入队、直接返回的错误。**
     - 404：条目不是本工作区的。
     - 422：条目停用；生成条目所在工作区的 `ai_settings.enabled` 为 false；connector 条目（那一跳在 T052）；实例撤下的 host 条目；remote 条目价格未知；`max_cost` 不够一次尝试的上限。
   - **入队。** 合规的请求入队一个 `ai_probe` 任务，`max_attempts` 为 3，任务的 `dedupe_key` 由工作区内的幂等键决定。载荷是：
     - 条目 id；
     - `provider_version`，即使用者确认时的指纹。指纹的模型身份包括 `location`、`role`、`provider_type`、`model_name`、`connector_id`，以及按 getAISettings 显示的地址与已存地址是否合规（connector 条目不计地址）。已存地址里不显示的部分可能藏着秘密，它从不被发送（最后一跳拒绝不合规的地址），所以不进指纹。
     - `max_cost`，以 0 到 100 的整数美分保存，由校验过的两位小数金额精确换算，worker 按美分还原；
     - 发起人。

     T019 的队列为指纹增加一种受限字段：只接受 64 位小写十六进制。

     返回 202，`status_url` 是 `/api/v1/jobs/<id>`。`getJob` 由 T029 实现：本工作区、`jobs:read`，按 OpenAPI 的 `Job` 返回全部字段（`id`、`state`、`stage`、`attempt`、`max_attempts`、`error_code`、`updated_at`），不返回载荷。
   - **每次尝试发什么。** 一个合成请求，不带任何资源内容，和其他调用一样经过出口的全部判定：
     - 生成条目：一条用户消息 `ping`，`max_tokens` 为 1；
     - 嵌入条目：输入 `ping`；
     - 重排条目：查询与文档都是 `ping`。
   - **每次尝试发送之前的判定。** 在一个事务里依次进行，全部通过才发送：
     1. 先锁工作区的 `ai_settings` 行（`FOR NO KEY UPDATE`，remote 条目才需要），再锁任务行（`FOR UPDATE`），然后核对这次的租约还是当前的租约。探测的预留、结算与最后一跳都按“先设置行、后任务行”的顺序取锁，取齐以后才读租约、结果与余额，不会互相等成死锁；
     2. 看这个任务已有的运行里有没有确定的结果。每条探测运行在 `result` 里记下 `probe_outcome`，预留、最后一跳与租约回收都只按它判断：
        - `ok`：收到 2xx 且第 4 条要求的输出合规；
        - `failed`：关于条目本身的明确失败，包括收到 4xx、回复不合规，以及出口因条目或工作区的设置拒绝（条目停用、策略不许、地址不合规、密钥解不开、实例没有这个本机模型等）；
        - `none`：其余的，即没有写出就断开、5xx、超时、状态未知，以及只关乎这一次尝试的拒绝（`lease_lost`、`day_changed`、`price_changed`、`max_cost_exhausted`、`budget_exhausted`、`spend_unknown`）。

        已有 `ok` 就直接把任务记为成功，不再调用；已有 `failed` 就记为失败；只有 `none` 时才往下走。
        - 写出之前就因 `lease_lost` 被拒的旧尝试记 `none`，未发送的预留结算为 0，所以它不会替持有租约的新尝试决定结果。
        - 租约有效时已经写出请求的旧尝试，之后收到的回复与费用照实记进它自己的运行（可能是 `ok`）。任务的终态由当前持有租约的 worker 或回收器按上面的规则决定。

        这样，运行已经提交、任务还没记下终态时 worker 退出，接手的 worker 不会重复付费。尝试次数已经用完时没有下一个 worker 来接手：T019 的租约回收把这类任务判为失败之前，对 `ai_probe` 任务先看它的运行，已有确定的结果就按那个结果收尾，所以最后一次尝试成功后 worker 退出，任务仍记为成功；
     3. 核对条目当前的指纹与载荷里的相同；
     4. 算出授权余额：`max_cost` 减去这个任务已有各次运行的 `COALESCE(actual_cost, reserved_cost)`；
     5. 核对这次尝试的上限不超过授权余额，也不超过当日预算的余额。

        余额不够，而占着余额的是同一任务仍在途的运行（`reserved` 或 `running`，还没有结果）时，不判失败，等那些运行有结果再决定。
        - **等待不消耗发送尝试。** worker 在同一次领取里释放数据库锁、续租、过一会儿重新判定，不把任务交回队列，所以 `attempt` 不增加。
        - **回收器同样等待。** 尝试次数已经用完的探测，只要还有在途的运行在宽限期内，就不判失败。
        - **宽限期**是在途运行的调用时限再加 60 秒。期满仍没有结果，就按状态未知计入。
        - **之后重新做两项检查**：授权余额不够，以 `max_cost_exhausted` 结束；授权够而当日预算不够，以 `budget_exhausted` 结束。

        所以接手的 worker，包括最后一次领取，都不会因为旧请求还没入账，就把随后成功的探测判为失败，也不会把预算不足报成授权不足；
     6. 记下带 `job_id` 的运行与预留。

     任何一项不通过就不发送，任务失败，错误码依次是 `lease_lost`（不改任务）、`provider_changed`、`max_cost_exhausted`、`budget_exhausted`。

     指纹不符不论发生在哪一步，任务对外的错误码（`getJob` 的 `error_code`）都是 `provider_changed`：入队后、第一次预留之前，预留以后、写出之前，或最后一跳。出口内部记下的拒绝原因可以不同。host 条目的尝试不核对授权余额与预算，预留为 0。

     租约交接时，旧 worker 已经提交的预留会算进新 worker 看到的余额。
   - **写出之前再核对一次。** 带 `job_id` 的调用，出口的最后一次判定还要锁住任务行（`FOR SHARE`），按数据库当前的时间核对：
     - 任务仍是 `running`，租约令牌仍是这次的，租约没有过期；
     - 同一任务的其他运行还没有确定的结果。已有的话，这次不发送，未发送的预留结算为 0，任务按那个结果收尾；
     - 条目的指纹仍是载荷里的；
     - 按同一任务其他运行当前的 `COALESCE(actual_cost, reserved_cost)` 重新算出授权余额，这次的上限仍放得下。

     这把锁持有到请求写完。取消任务、接管租约，以及结算同一任务的其他运行，都要改任务行或先锁它（`FOR NO KEY UPDATE`），因此与这次判定按同一把锁排序：
     - 在它之前提交的，这次判定看得到；
     - 在它之后的，等这次请求写完。

     失去任务的 worker 不会再写出。旧尝试迟到的超收在这次判定之前入账的，这次就不发送，原因 `max_cost_exhausted`。
   - **结果。**
     - 收到 2xx 且第 4 条要求的输出合规：任务成功，条目正常。
     - 其余明确的失败（4xx、被出口拒绝、回复不合规）：任务失败，不重试，条目不可用。
     - 没写出就断开、5xx、超时，或状态未知：授权余额还够一次尝试的上限就重试，不够就失败。状态未知的运行按预留计入余额，所以第一次结果未知、余额又不够时，不会再调用。
     - 被最后一跳以 `day_changed` 拦下的尝试不算失败：结算为 0，不改条目的健康状态，按重试处理，下一次尝试在新的一天重新预留（指纹没变）。
     - 条目的价格或身份变了（`price_changed`，或指纹不符）：探测以错误码 `provider_changed` 结束，结算为 0，不改条目的健康状态。使用者确认的是原来的价格，要按新价格探测得重新确认。普通的 remote 调用遇到 `price_changed` 才按新价格重试。
   - **写回。** 探测结果写在 `provider_configs.capabilities` 的 `probe` 键里：是否正常、检查时间、任务 id、运行 id、指纹。
     - 检查时间是那条运行取得确定结果时的数据库时间，记在运行里，不论之后由谁收尾都用它。
     - 写回时核对条目当前的指纹与任务的相同，并且只在比已存的检查更新时覆盖：检查时间更晚，或时间相同而运行 id 更大。
     - 所以回收器为旧任务收尾，不会盖掉另一项更晚的探测结果。`AIProvider.healthy` 与 `last_checked_at` 只在 `probe` 的指纹等于条目当前的指纹时才给出，否则为 null。这样入队后改址、发出后回复前改址，迟到的结果都不会落到新的配置上。
7. **运行记下模型身份，不再锁住条目。**
   - 每条运行在记录时，就在 `result` 的 `model` 键里写下当时的模型身份：位置、角色、适配器、按 `shown_url` 显示的地址、模型名、连接器。结束时只往 `result` 里添加，不覆盖它。运行记录自己说明它用的是哪个模型。出口从本 PR 起这样记录，所以放开删除以前产生的运行都有身份。
   - ADR-030 第 2 条的“被 AI 运行记录引用的条目不能改模型身份、不能删除”改为：**只有嵌入档案**锁住条目，被嵌入档案引用的条目不能改模型身份、不能删除，因为向量依赖模型。只被运行引用的条目可以改模型身份，也可以删除。
   - 改了身份，探测结果按第 6 条失效，密钥按第 2 条作废。
   - 表结构：`ai_runs.provider_config_id` 可以为 null，外键改为 `ON DELETE SET NULL (provider_config_id)`。删除条目以后，它的运行留着，靠 `result` 里的身份说明用的是什么模型；当日已花不受影响。出口记录新的运行时照旧要求有条目。
   - docs/12 第 4 节的相应说法同步修改。名额由此可以腾出：删掉或改掉不再用的条目。
8. **两列。**
   - `provider_configs.daily_budget` 留在表里，不读不写。
   - `remote_policy` 不参与任何判定，工作区的开关与预算只在 `ai_settings`。条目改成非 remote 时，照旧写回 `disabled`，以满足表上的约束。
   - 不删这两列。
9. **适配器。**
   - `provider_type=openai_compatible`：按 ADR-028 第 6 条绑定的路径与模型名发送。各角色必须有的输出：
     - 生成：`/chat/completions`，`choices[0].message.content` 是字符串；
     - 嵌入：`/embeddings`，`data[0].embedding` 是 1024 个有限数（`embedding_dimension`）；
     - 重排：`/rerank`，`results[]` 的 `index` 与 `relevance_score`。

     `usage` 与 `usage.cost` 是可有可无的计费字段，按第 4 条读取。
   - M1 的能力探测只判断是否正常（第 6 条），不探测功能清单。
10. **替身模型。**
    - `provider_type=fake`。替身只能由测试代码注册：测试构造应用与 worker 时，把替身的发送实现交给出口。生产的启动入口（`techvault` 命令、API 与 worker 的进程入口）不注册替身，也没有打开它的配置键。
    - 替身没有注册时：
      - `setAISettings` 对新加的或启用的替身条目、以及新改成指向替身的路由槽位返回 422；原来就指向它的槽位可以不变，用到它的调用被出口拒绝；
      - 已存的替身条目可以原样带上并停用，规则同 ADR-030 第 2 条对撤下的 host 条目，所以关掉外发的保存不会被它挡住；
      - 出口拒绝替身条目，原因 `fake_unavailable`。
    - 替身注册了以后，测试可以写 remote 的替身条目（`base_url` 为空，价格照常填写），也可以在实例的 `host_models` 里列出替身。
    - 出口在最后一跳用替身代替网络发送，此前的全部判定照常（开关、策略、价格、预算、运行记录、指纹）。替身不建立任何连接，按固定规则回复：
      - 生成：默认回复一段写明用途的固定 JSON，测试可以在进程内按用途登记回复；
      - 嵌入：由输入的 SHA-256 确定的 1024 维向量；
      - 重排：按文档原有顺序给分。
    - 替身按输入的字节数报词元数，按条目的价格报费用。模型名决定例外：
      - `fake-cost-<金额>`：报这个费用，可以高于上限，用来检查超收；
      - `fake-cost-unknown`：不报费用与用量；
      - `fake-down`：总是 503；
      - `fake-flaky`：第一次 503，之后成功；
      - `fake-lost`：按“已写出、回复丢失”结束，状态 `unknown`。
    - 替身在进程内记下每次被调用的条目与用途，测试用来数调用次数。
    - 依赖 T029 的任务在普通开发测试里都走替身。例外：T053 用正式适配器连本地记录端点复验出口（ADR-024）。真实模型评测（G5）仍要人签名的计费授权。
11. **机器合同与最小实现同一版本。** 本决定改动的机器合同在同一个 PR 里生效：
    - OpenAPI：`AISettings` 的两个只读字段；`AIProvider` 与 `AIProviderWrite` 的价格；`AIProvider.version` 与 `TestProviderRequest.provider_version`；`api_key` 的长度与说明；`max_cost` 的说明；`testAIProvider` 必填的 `Idempotency-Key`。
    - 表结构：`ai_runs.provider_config_id`。

    这个 PR 同时带上让门禁照旧通过的最小实现：
    - 读写模型与这些合同一致；
    - `daily_spent` 与 `daily_spent_unknown` 由 `ai_runs` 真实汇总；出口在记录与结束运行时，把确定不花钱的（host、connector 条目，什么都没写出的）结算为 0，所以本机调用不会让当天显示有未知费用；
    - 价格的保存与读回；不带 id 的条目按包括价格在内的全部写入字段对应到已存条目；
    - 条目的 `version`；
    - 出口在每条运行的 `result` 里记下模型身份（第 7 条），结束时只添加、不覆盖；
    - 发往 remote 条目的运行记下 `ceiling_unknown`（第 3 条）；
    - 当日已花按语句执行的时刻归日。
    - 最后一跳不发往设置接口收不下的地址。

    其余由 T029 实现：
    - 加密、探测、替身、结算、预算拦截；
    - 出口记下运行的模型身份；
    - 第 7 条放开只被运行引用的条目。

    在那之前，接口对这类条目照旧返回 409。表结构已经允许删除它们，所以删除之前要先锁住条目、再查有没有运行，与出口的 `FOR KEY SHARE` 互斥。
12. **G5 与界面另行定。**
    - G5（真实模型评测）的入口归 T029（ADR-017），属护栏改动，由 T029 另开 PR、人合并：没有人签名的计费授权（`.ai/approvals.json` 的 `extra_billable_test_api_calls`）时判为 NOT_RUN。G5 要核对实际选用的是正式适配器而不是替身。docs/12 第 8 节“未授权时记为 BLOCKED”改为 NOT_RUN，与门禁执行器一致。
    - 模型设置页的界面（原型里探测的确认对话框、价格的填写、撤下条目与替身条目的标示、模型页的文案键）由 T029 在实现界面之前另写 ADR 定下。

**代价。**
- 后端新增 PyNaCl 依赖。主密钥丢失或更换，已存的模型密钥都要重新填写；主密钥要与数据库备份分开保管。
- 带密钥的条目只能用 HTTPS。
- 云端条目要填价格，才能设预算或做探测。价格按使用者填写的算，服务商收得更高时会超出上限，超出部分照样记账。
- 上限按字节数估计输入词元，比实际宽；服务商不报费用时，按上限计入当日已花，预算消耗得比实际快。
- 预算按 UTC 归日，东八区的使用者在早上八点换日。
- 运行不再锁住条目，要知道一条运行用的是什么模型，看它自己记下的身份。条目删除以后，运行的 `provider_config_id` 为 null。
- connector 条目在 T052 之前不能探测。

**迁移方式。** 产品还没有发布，没有既有数据。表结构的改动直接写进 `database/001_initial.sql`：`ai_runs.provider_config_id` 去掉 NOT NULL，外键加 `ON DELETE SET NULL (provider_config_id)`。`app_config.json` 的新键是可选的，已有的配置文件不用改。

**测试。**
- 本 PR：
  - `validation/test_contracts.py` 用 `TestProviderRequest` 的校验器检查正反例：接受合法的 0.29；拒绝缺上限、字符串上限、越界值，以及缺少或为 false 的 `allow_billable`。
  - 同一文件还检查：`api_key` 的 `maxLength` 是 4096、`pattern` 是 `^[!-~]*$`；价格的范围；`AISettings` 的两个只读字段必填，且不在写入模型里；`testAIProvider` 的 `Idempotency-Key` 必填。
  - `validation/test_database_live.py`：删除只被运行引用的条目以后，运行留着，`provider_config_id` 为 null；被嵌入档案引用的条目照旧删不掉。
  - G2、G6 的现有一致性测试照旧通过。
  - 新增用例检查：
    - `daily_spent` 等于当天运行的汇总（含按预留计的未知费用）；
    - 经出口的本机调用与拒绝结算为 0，每条运行记下模型身份，结束以后仍在；发往 remote 条目的运行记下 `ceiling_unknown`；
    - 价格保存后读回不变；
    - 只差价格的两条条目按价格对应；
    - `version` 随模型身份（含角色）与价格变，不随名称与启停变。
    - 路径里有空格的、2,001 个字符的启用条目零次发送，2,000 个字符的照常发送。
- 由 T029 实现并验收：
  - 密文的格式与关联数据：换工作区、换条目都解不开；保留条目 id 与密文、只把地址改成另一个合法的 HTTPS 地址，新的目的地收不到凭据。
  - 关联数据：适配器名与地址同时改变、字段里含冒号时，两组关联数据不同，旧密文解不开。
  - 只损坏密文、保留 `key_mac`：出口失败之后重新填写，与出口还没试过就直接重新填写，两种顺序都修复，之后探测成功；没有损坏时原样重发，保留原密文与 `version`。
  - 密钥不出现在日志、错误、运行记录与响应里。
  - `api_key` 的四种写法；含非 ASCII 字符（例如 `demo-雪`）、空格或末尾换行的密钥 422；`http://` 加密钥 422，最后一跳也拒绝已有的这类数据。
  - 同一地址轮换密钥以后，只把密文换回旧的：端点收到零次请求，原因 `key_unreadable`。
  - 价格与上限：
    - 计数替身确认 0.01 的授权，价格使上限为 0.02 时，零次调用；
    - 重试时余额不够，零次调用；
    - `fake-cost` 超收，或模板开销超过余量时，照实结算，之后的尝试按余额拦下。
    - `n=2` 的生成请求零次发送。
  - 结算的四种情况：
    - 有效的 2xx 不带费用，结算为 null 且探测成功；
    - `fake-lost` 记 `unknown`，保留预留，探测总调用次数为 1；
    - 先在 remote 条目上花费，再把条目改成 host，当日已花不变。
  - 预算：
    - 超出预算时零次发送，记 `budget_exhausted`；
    - 预算为 0、价格也为 0 时，remote 调用零次；
    - 同一天先在没有预算、价格未知时发出调用，再填价格、设预算：之后的 remote 调用零次，原因 `spend_unknown`；
    - 一笔价格与费用都未知的调用之后，另一笔价格已知的调用完成预留，在它解析地址期间启用预算：后一笔零次写出，预留结算为 0，原因 `spend_unknown`；
    - 本 PR 的出口产生的 remote 运行，同日启用预算以后不能再发送；结算为 0 的不触发；
    - 当日已花超过下调后的预算时，host 嵌入照常成功；
    - 解析地址期间把预算降为 0，记录端点收到零次；
    - 跨 UTC 午夜、同时收紧预算，记录端点收到零次；新一天预算充足时，探测重新预留，只发送一次；
    - 解析地址期间启用预算（价格未知）或改价，普通的 remote 调用零次写出。
  - 探测：
    - 同一幂等键重发，只有一个任务、一次调用；回包丢失后条目改价、停用或删除，重发仍拿回原收据；
    - 两个会话：确认框展示以后、提交之前另一会话改了地址，返回 409 `provider_changed`，不入队；
    - 解析地址期间取消任务，或租约交接，旧 worker 写出零次；旧尝试的超收在新预留之后、新请求写出之前入账时，总发送次数为一；
    - 入队后、第一次预留之前改价，与解析地址期间改价：探测都以 `provider_changed` 结束、零次写出，条目健康状态不变；普通调用按新价格重试；
    - 运行成功提交以后、任务记下终态之前终止 worker：`status_url` 最终成功，替身总调用次数为 1；`status_url` 的响应按 OpenAPI 的 `Job` 校验；
    - 两个不同任务：结算先提交时，另一次调用零次写出；另一次调用先通过最后核对时，结算等它写完；
    - 同一任务的旧尝试在新预留之后、写出之前提交成功（余额够两次）：总调用次数为 1；旧尝试的结算与新尝试的预留并发，不出现死锁；
    - 前两次可以重试、第三次成功后 worker 退出：收据最终为 `succeeded`，没有第四次调用；
    - 交接时旧尝试先提交它的 `lease_lost` 拒绝，新尝试照样成功，端点总共只收到一次请求；
    - 只够一次的授权：旧请求写出以后发生交接，接手者先到、旧请求随后成功：收据最终为 `succeeded`，旧运行记 `ok`，端点只收到一次请求；
    - 第三次领取遇到在途的预留，旧请求在宽限期内成功：收据最终为 `succeeded`，端点只收到一次请求；
    - 回收器：授权只够一次，旧请求已写出，最后一次领取的 worker 在等待中退出、租约在宽限期内过期。
      1. 先回收一次：收据仍是非终态，既没有失败也没有成功；
      2. 旧运行随后提交 `ok`，第二次回收之前，收据仍是非终态；
      3. 再回收一次：收据变为 `succeeded`，端点总共只收到一次请求；
    - 在途预留超时以后授权仍够、当日预算不够：收据的错误码是 `budget_exhausted`；
    - 探测 A 失败后 worker 退出，另一项探测 B 随后成功，回收器再为 A 收尾：A、B 各自的任务终态正确，设置页仍显示 B 的结果；
    - 带密钥的新条目保存后回包丢失，原样重发，条目 id、`version` 与等待中的探测都不变；一次保存里有两条除密钥外完全相同的无 id 条目（一条带密钥、一条不带），两种数据库排序下重发，id、`api_key_configured` 与 `version` 都不变；

    - 入队后改址、发出后回复前改址，结果都不落到新配置上；
    - `status_url` 读到终态。
  - 名额：20 个条目都有普通运行时，删掉一个、加一个新模型并能调用成功；被嵌入档案引用的条目仍然 409。
  - 替身：
    - 没注册时，原样带上已停用的替身条目、保留原来指向它的槽位，同时关闭外发，保存成功；新指向替身的槽位 422；
    - 生产入口读到任何配置都用不上替身；
    - 注册以后零个网络连接。

**影响的文件。**
- 合同：`contracts/openapi.yaml`、`contracts/openapi.json`（生成）、`database/001_initial.sql`。
- 文档：`docs/12_AI_PROVIDERS_PROMPTS.md`（第 4、5、8 节）、`docs/21_DEPLOYMENT.md`（第 4 节）、`docs/29_REVIEW_CHANGELOG.md`。
- 验证与清单：`validation/test_contracts.py`、`validation/test_database_live.py`、`MANIFEST.json`。
- 最小实现与测试：`backend/app/api/schemas.py`、`backend/app/api/ai_settings.py`，以及相应的测试。
- 新增 `AISettings` 两个只读响应字段、`AIProvider` 与 `AIProviderWrite` 两个价格字段、`testAIProvider` 的 `Idempotency-Key` 请求头，以及 `ai_probe` 任务类型（`jobs.type` 是自由文本，不是枚举）。不新增接口、表、列、命令、枚举值。

## ADR-037｜T001：存入回执每一项的标题与类型，回执的文案键｜接受

**背景。** T001 的步骤要求回执条目显示每一项的状态、随任务推进更新，断网时保留输入、提示没有存入；验收要求回执里能看到按 `contracts/vectors/url_kind.json` 识别出的类型，服务器写入成功后才显示“已存入”，并在原型与产品上做同一次普通链接存入、比对回执区域的截图（`w03-receipts`）。docs/31 第 5 节：存入的回执每一项一行，显示类型标记、标题（先是链接，取到后换成标题）与状态。合同在这里有两处缺口：

1. `getIngestion` 回应里的 `IngestionItem` 只有 `id`、`status`、`resource_id`、`warnings`、`resource_type`。没有这一行的标题；没有子类型，`website` 分不出网址与视频，`note` 分不出备忘与片段，而类型标记按子类型区分（`type.website.bookmark`、`type.website.video`、`type.note.memo`、`type.note.snippet`）；`resource_type` 只在 worker 建好资源以后才有，之前、以及建好之前就失败的项画不出标记，原型里失败的链接也带着类型（`design/web/app.js` 的回执）。让界面自己从输入里找链接、自己分类，就要在 TypeScript 里再写一遍服务器的链接识别（`backend/app/links.py`），同一段文字两边可能分出不同的项数与类型。
2. 原型回执用到的几句话不在 `contracts/i18n` 里：区块标题旁的“清空”，存入那一行的“完成”与“已存入，正在后台整理”，文字存成片段的“已存为片段”，没有存入的“没有存入”，重复时的“已合并”。接上真实的服务器以后还有原型没有的情形：等服务器回应、后台处理失败、被取消、服务器拒绝、结果不明。另外 T001 让回车在存入模式下真正发出请求，而附件（D06：带附件的输入识别为存入）要等 T048（M4）的上传才能存，回车时要说明。界面文案只来自 `contracts/i18n`（D19）。

**决定。**

- `IngestionItem` 加两个必有的字段，`resource_type` 的含义放宽：
  - `resource_type` 与新加的 `resource_subtype`（取值同 `Resource.subtype`：memo、snippet、bookmark、video，或 null；子类型只配它所属的类型，memo、snippet 配 note，bookmark、video 配 website，与 `database/001_initial.sql` 的约束一致；`resource_id` 不为空时类型不为空，资源总有类型；OpenAPI 用 `allOf` 的条件写明）是这一项的资源的类型与子类型：资源建好以后是资源的；之前是 worker 按同样的规则会给它的（请求的 `type_hint` 与 `fetch_content` 在先，链接按 `classify_url`，文字是 note 的 snippet），所以回执从第一次读状态起就能画出类型标记，建成之前就失败或被取消的项也是。说不出类型的项为 null（附件与生成的内容归 T048、T015，它们接入时定）；类型没有子类型时子类型为 null。
  - `title`（字符串或 null；字符串至少 1 个、至多 500 个字符）：这一行的标题。资源建好以后是资源的标题；之前，链接项是它的链接（按写下的样子），文字项是输入文字的第一个非空行，没有非空行时是“…”；超过 500 个字符的截断，以省略号结尾。这与 worker 给资源起标题的规则相同。标题来自收藏的内容，只给浏览器会话；调用方是令牌（扩展、命令行、MCP，不论有什么权限）时为 null：令牌调用方读状态是为了进度，提交的内容它自己有，MCP 背后的助手又可能是第三方模型，不能借这条路读到 `local_only` 的内容。`getIngestion` 要的权限不变，仍是 `jobs:read`。

  三个字段只读出已经存下的东西（`resources` 的类型、子类型与标题，`ingestion_items.input_url`，`ingestions.raw_payload` 的提示、选项与输入文字），不加表与列。
- 两份目录各加 13 个键。回执的 12 个放在 `receipt.offline` 之后，前 6 个取原型的原句：
  - `receipt.clear`：清空 / Clear，回执区块标题旁的按钮；
  - `receipt.done`：完成 / Done，这一项成功（succeeded）；排队与处理中仍用已有的 `state.processing.queued`、`state.processing.processing`；
  - `receipt.not_saved`：没有存入 / Not saved，请求没有拿到 202，而且确定什么都没有写入（浏览器离线没有发出，或服务器拒绝了这份载荷）；
  - `receipt.merged`：已合并 / Merged，重复（duplicate，T011 接入）；
  - `receipt.saved_processing`：已存入，正在后台整理 / Saved; organizing in the background，拿到 202 以后的链接项；
  - `receipt.saved_snippet`：已存为片段 / Saved as a snippet，文字项存成了片段。

  后 6 个是接上真实服务器才有的情形，原型没有后端，是新写的：
  - `receipt.sending`：正在存入 / Saving，回车以后、拿到回应之前；
  - `receipt.failed`：后台处理失败，已保留原始输入。/ Processing failed in the background; the original input is kept.，这一项失败（failed）：202 之前原始输入已经写进存入记录，所以不说“没有存入”，也不断言资源没有建成；
  - `receipt.cancelled`：已取消 / Cancelled，这一项被取消（cancelled）；
  - `receipt.error`：没有存入：服务器没有收下。你的输入还在。/ Not saved: the server did not take it. Your input is still here.，服务器拒绝了这次请求，确定没有写入：第一次提交得到登录失效以外的 4xx（请求错误、超过大小、不合规则、CSRF 不对、被限流），或者结果不明之后的重试得到同样的载荷再发也会被拒的回应（请求错误、超过大小、不合规则）。第一次提交得到 401 也是确定没有写入（过期的会话在写入之前就被拒绝），这时会话结束、页面回到登录页，输入的保留见下面；
  - `receipt.unknown`：还不能确定是否已存入。你的输入还在。/ Not sure yet whether it was saved. Your input is still here.，结果不明（服务器出错、请求发出以后断开、超时），以及结果不明之后的重试没有得出结果（离线、登录失效、被限流）：重试用原来的幂等键与原载荷，在幂等记录的保留期内，已经写入的就重放原收据，不会存出第二份；
  - `receipt.restore`：放回命令栏 / Put back in the bar，没有存入的回执这一行的按钮，见下面。

  命令栏的 1 个放在 `command.hint.weak` 之后，也是新写的：`command.hint.files`：附件暂时不能存入。移除附件后可以存文字。/ Attachments cannot be saved yet. Remove them to save the text.，存入模式下带着附件。
- “你的输入还在”要成真，重试只给结果不明的回执：
  - 没有存入的（浏览器离线没有发出，或服务器拒绝了这次请求），命令栏空着就把输入放回去；命令栏已经有字就不动它：放在前面或后面都会改变下一次回车的动作（行首的 `/加密` 不再在行首，或者把这一条一起加密）。这时回执保留完整输入，命令栏空出来以后可以用这一行的“放回命令栏”（`receipt.restore`）取回。使用者改过或照样再按回车，是新的一次存入，用新的幂等键；服务器拒绝的载荷原样再发也会被拒（例如 413），所以不原样重试。
  - 结果不明的回执保留自己的完整输入，不放回命令栏（再按回车会用新的键再存一份），由这一行的“重试”原样重发，不占用、不覆盖命令栏里正在写的下一条。

  - 第一次提交得到 401：输入留在这个页面的内存里，不写进浏览器的存储；同一个账号回到同一个工作区（`User` 的 `id` 与 `workspace_id` 都相同）重新登录以后，这些回执回到命令栏下面，显示 `receipt.error` 与 `receipt.not_saved`，命令栏空着就放回去，否则用“放回命令栏”取回，由使用者决定要不要再存；换了账号或工作区就丢弃，不发出任何请求。刷新或关闭页面以后不再保留。

  原样重试有两条边界：
  - 只在提交它的账号与工作区里重试。幂等键的唯一约束是（工作区，键），同一个键在另一个工作区是一次新的存入，会把原文存进那里（T001 的验收：两个工作区同一个键各自得到 202）。登录的身份或工作区变了，这些回执不再发出请求，也不再说“可以重试”。
  - 只在幂等记录保证的保留期内重试（docs/07 第 2 节：至少 30 天，从首次提交算起）。页面里的回执取更短的 24 小时；过了期限，结果不明的回执留着输入，不再重试，由使用者核对之后自己决定要不要再存。

  “重试”是回执这一行的按钮，用已有的 `error.retry`，只在这两条边界之内出现；`receipt.unknown` 本身只说结果还不确定、输入还在，不承诺能重试。

  回执怎么排、何时轮询与何时停，归 T001 第 2 片，随那个 PR 审核。

- 版本：docs/07 第 7 节规定增加必有字段要发布新版本。规格 2.1 还没有发布（版本号 `2.1.0-spec`），没有已经发出去的客户端与服务端；发布之前，合同按 ADR 在这个版本上原地修订，接口与界面在同一个 PR 里一起升级（T001 第 2 片），ADR-036 给 `AISettings` 加必有字段也是这样。第 7 节加一句写明；第一次发布以后照第 7 节发新版本。

**代价。** 两份目录各多 13 个键。`getIngestion` 的回应多两个字段，按 `additionalProperties: false` 严格校验的旧客户端读新回应会失败，新客户端读旧回应也会失败，所以接口与界面要同时升级（现在只有本仓库的界面与测试）。`resource_type` 在资源建成以前就有值，读的一方不能再拿它判断资源建好没有，要看 `resource_id`；worker 的分类规则以后变了（T006、T060），建成前的类型跟着变，建成以后以资源为准。读状态时要连上资源的标题、类型与子类型，资源建好之前还要读存入记录的提示与选项，文字项读一次输入文字（至多 2 MiB）。令牌调用方拿不到标题。M1 里附件存不进去，要先移除。登录失效时没有存入的输入只留在这个页面的内存里，刷新或关闭页面就没有了。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的目录检查（两份键与顺序一致、键名合乎规则、值不为空、占位符一致、英文里没有中文）与 OpenAPI 的结构检查。三个字段的取值（资源建成前后、建成前就失败、`type_hint` 与 `fetch_content`、全是空白的输入、令牌拿到 null 的标题）由 T001 第 2 片的接口测试按 OpenAPI 校验回应（`tests/security/test_ingestions_api.py`）；用到这些键的界面用例在 T001 第 2 片，端到端测试在第 3 片，各自随那个 PR 审核，不在本合同的验证范围内；回执区域的截图比对按 ADR-038 并入 T099。

**影响的文件。** `contracts/openapi.yaml`、`contracts/openapi.json`（生成）、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/07_API.md`（第 7 节）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。新增 `IngestionItem` 的两个回应字段、放宽 `resource_type` 的含义；不新增接口、表、列、命令、类型、枚举值。

## ADR-038｜T001：回执区域的截图比对并入 T099｜接受

**背景。** R001 与 T001 的验收要求在原型与产品上做同一次普通链接存入，比对回执区域的截图，差异在 docs/39 第 9 节的阈值内（差异像素不超过 2%）。含备忘、提醒、加密、失败回执的整页比对（`w03-receipts`）已经在 T099。

T001 第 3 片的分支（`agent/t001-e2e`，从 `60c0710` 起，`tests/e2e/backend.py` 加上 worker）上，用 Playwright（Chromium，1440×900，浅色）在同一个浏览器里，对原型与产品各存入一次 `https://example.com/post/1`，等它完成，再截取回执区域（区块标题与列表）。差异按 Playwright 默认的逐像素阈值（YIQ 色差 0.2）计：

- 原型的回执区域是 760×96。原型首页有 760px 宽的内容栏，产品是 1392×100，首页还没有这一栏，首页外壳由 ADR-034 留给人定。
- 把产品的回执区域设成同样的 760px 宽，仍有 7.09% 的像素不同。这是测量脚本的读数，不是 T061 比较器的结论：两边高 96 与 100，按左上角对齐，多出的四行（3,040 个像素）全算作不同，分母是较大的 760×100；不做抗锯齿判别，只会多算。尺寸不同本身已经过不了比对。
- 原因是两个数值。原型的行标题是 15px，产品用 `--fs-lg` 16px（T061 的行列表）；原型说明行上方的间距是 2px，产品用 `--s-1` 4px。只把这两处换成原型的数值，差异降到 0.30%；再把状态胶囊的内边距 9px、圆角 11px 换成原型的（产品用 `--s-2` 8px、`--r-panel` 10px），降到 0.14%。
- 这几个数值都不在 `design/tokens.css` 里，界面只能用令牌（D24）。

测量用的脚本、截图与结果在 `reports/runtime/adr38-measure/`，记录见 `reports/evidence/ADR-038/review.md`。

**选项。**

1. 把这几个数值补进令牌表：要改设计合同，由人定。
2. 放宽阈值：docs/39 不许。
3. 回执区域的截图比对并入 T099。到那时首页外壳与这些数值都已定下，存入回执页本来就要比。

**决定。** 取第三种。

- R001 与 T001 的验收改为：在原型与产品上做同一次普通链接存入，取到网页标题之前，回执那一行的类型标记、标题（按 docs/31 第 5 节先是链接）与说明和原型相同；处理完成以后，状态和原型相同；回执区域的截图比对并入 T099。原型存入时把标题抄进回执，之后取到的标题不会出现在回执上；产品取到标题以后换成标题。M1 不抓取网页，处理完成时标题仍是链接，所以 M1 的端到端测试可以在完成以后一次核对四项。取到标题以后换成标题，由 T007（正文清洗，取网页标题）在它的端到端测试里用受控页面验证；T007 接入时，T001 的这条端到端测试改用受控文章页、延迟返回正文，先比前三项，放行抓取、两端完成以后再比状态。T007 的步骤加上这两条。这一比对由 T001 第 3 片的端到端测试做，在三种浏览器引擎里等这次存入完成，再逐项比较那一行的四项内容：比的是写着什么，不比像素。
- T099 的验收在存入回执页的整页比对之外，再对同一次普通链接存入的回执区域单独截图比对，差异按这一区域的像素计算，阈值相同。为了两边显示同样的内容：用受控的文章页，它的网页标题与所存的链接相同（原型的回执一直显示链接，产品取到标题以后换成标题）；在干净的工作区里存入，没有显式标签，也没有自动加标签的规则，这篇文章的有效 `ai_policy` 是 disabled，不生成标签与简介（原型的回执没有标签，R009 的标签展示由 R009 验收）；两端都显示完成以后，截取区块标题与这一条回执。整页 1440×1100 的 2% 是 31,680 个像素，一条回执行的差异放在整页里占不到 1%，只比整页就发现不了。
- T061 的步骤里“存入回执在 T001”改为：存入回执页与回执区域的截图比对在 T099，T001 核对回执行的四项内容。
- 另一件事要人决定，与 ADR-034 的首页外壳和 hero 命令栏的四个数值一起，在实现首页外观的任务开工前按 ADR 定下：这几个数值是补进令牌表，还是把原型改用现有令牌。它们是行标题字号 15px、说明行上方间距 2px、状态胶囊的内边距 9px 与圆角 11px。

**代价。** M1 出关时回执区域没有像素比对，行的样式出入（字号、间距、内边距）要到 T099 的回执区域比对才发现。行的内容出入由 T001 第 3 片的端到端测试发现；那些测试随第 3 片的 PR 交付，本合同合并时还没有。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的需求与任务表检查（R001 与 T001 的验收逐字相同）。四档验证与生成文档检查的记录在 `reports/evidence/ADR-038/review.md`。回执行内容的比对是 T001 第 3 片要交付的端到端测试，随那个 PR 审核，届时在它的记录里写明用例、提交号与三种引擎的结果。

**影响的文件。** `contracts/requirements.json`（R001 的验收）、`tasks/BACKLOG.json`（T001 与 T099 的验收，T061 与 T007 的步骤）、`tasks/TASKS.md`（生成）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`、`reports/evidence/ADR-038/review.md`。不新增接口、表、列、命令、类型、枚举值。

## ADR-039｜T015：生成的文章在 M1 怎么存，引用资源的归属；访问令牌与已登录设备的文案键｜接受

**背景。** T015 的验收：外部程序用带 `ingest:write` 的令牌提交 Markdown 得到 202，来源标为 `ai_generated`；只读令牌得到 403；引用的资源不属于本工作区时拒绝；设置的“访问令牌”分区能创建令牌（明文只显示一次）、列出与撤销令牌、列出与撤销已登录的设备。步骤：`generated_content` 走与手动存入相同的管线，版本作者标为 ai；校验 `source_resource_ids` 的归属。合同在这里有几处没有说清或做不到：

1. M1 没有把 Markdown 变成正文版本的解析阶段：`content_versions` 要规范 AST（`contracts/content.schema.json`），建立正文版本的是 T007（M2，正文清洗与保真）与 T033（M2，文档转成清洁正文）。手动存入在 M1 也只有资源与原始输入，没有正文版本。`content_versions.author_kind` 只能是 `parser` 或 `user`（`database/001_initial.sql`），没有 `ai`，步骤里的“版本作者标为 ai”现在写不进去。
2. 生成的内容做成什么资源、在资源建成之前回执的标题与类型是什么，没有写（ADR-037 把它们留给 T015）；Markdown 存在哪里也没有写。AGENTS.md 要求原件、清洁正文、用户写的、AI 生成的四样分开存。
3. `source_resource_ids` 不属于本工作区时用哪个错误码，没有写；docs/11 只说 AI 文章与原文“由 derived_from 关联”。
4. 生成的文章由引用的资源导出，引用的资源是私人的（`local_only`、`disabled`）时，文章按 `article` 的出厂默认是 `remote_allowed`，会让私人内容的派生物发往第三方模型（D14）。
5. 设置页“访问令牌”分区的文字不在 `contracts/i18n` 里（D19：界面文案只来自目录）。原型（`design/web/app2.js` 的 `tokens()`）有令牌与已登录设备两块。

**决定。**

- `createIngestion` 收下 `generated_content`（OpenAPI 已要求它配 `source_kind=ai_generated`）。T001 现在按字段拒收它，T015 接上：
  - 一次存入只有一项，没有链接；请求里的 `input_text`（可以没有）原样存为这次存入来源的原始输入（`resource_sources.raw_input`），不另拆出链接项。
  - Markdown 原样留在存入记录的原始载荷里（`ingestions.raw_payload` 的 `generated_content`），作为 AI 生成内容的原件，M1 不复制到别处。
  - 这一项的资源：`type` 为 `article`，`subtype` 为 null，标题是 `generated_content.title`，`source_kind` 为 `ai_generated`，`original_url` 为 null，`processing_state` 为 `partial`（正文版本还没有）。`user_note` 是请求的 `hints.note`（结构化提示是调用方的明确意图，docs/07 第 2 节），没有时为空。
  - `getIngestion` 里这一项的 `resource_type` 为 `article`、`resource_subtype` 为 null；标题按 ADR-037 的规则，资源建好之前也是 `generated_content.title`，只给浏览器会话。
  - 生成的内容没有链接身份，不按 T011 去重：每次提交都是一个新资源。
  - 请求的边界：生成的内容总是一篇文章，不拆链接项。带 `generated_content` 的请求，以下情形在写入之前得到 422 `invalid_request`，字段是冲突或出错的那一个；OpenAPI 的 `IngestionRequest` 条件与 `GeneratedContent` 的 `pattern` 写明这些，`contracts/examples.json` 加九个反例，每个只违反一条（含 U+0000 的三个字段各一个）：
    - `options.link_extract` 是 `any` 或 `github`（字段 `body.options.link_extract`）；没有或是默认的 `none` 都不拆项，同键重发时省略与显式写 `none` 是同一份载荷；
    - `options.fetch_content` 是 `false`，或 `options.archive_policy` 是 `link_only`（字段 `body.options.fetch_content`、`body.options.archive_policy`）：这两个都表示只收藏网址（R039），与保存整篇文章冲突；没有或是默认值都可以；
    - `hints.type_hint` 不是 `article`，或带 `hints.subtype`（字段 `body.hints.type_hint`、`body.hints.subtype`）；
    - `title`、`markdown`、`producer` 含 U+0000（字段 `body.generated_content.title` 等）：存入记录的原始载荷是 jsonb，存不下这个字符；
    - `asset_ids` 不为空（字段 `body.asset_ids`）：这次存入只有一项，没有位置交代附件的结果（R003 要求附件逐项给结果）；没有或是空数组都可以。
  - 明文密钥：生成的内容也按 docs/32 第 5 节检查，用 `input_text` 现在用的同一个检测（参考实现 `validation/reference_v2.py` 的 `detect_secret`，后端是同一套规则），口径不变。
    - `generated_content.title` 与 `generated_content.markdown` 各自检查：先除去 PEM 私钥块，再按剩下的文字算行数与字符数，短的（不超过 5 行且不超过 300 个字符）才查，PEM 块本身是强信号。所以正文只有 PEM 块的要拒，块外的文字已经超过范围的不拒，与 `input_text` 一样。
    - 命中强信号时整次请求 422 `secret_in_plaintext`：不保存、不入队、不在日志里留正文。弱信号不拒绝；`input_text` 照旧检查。
- 归属：`source_resource_ids` 去重以后，每一个都必须是调用方所在工作区的资源（回收站里的也算），而且不是密文（`type` 为 `secret`）：服务器只有密文的密文，生成的内容不可能出自它的明文，引用它与引用别处的资源一样拒绝。
  - 这个检查排在幂等判定之后（docs/07 第 2 节、J07）：同键同载荷在保留期内照样返回原收据，同键不同载荷照样 409；只有首次提交才检查归属，引用的资源后来被永久删除，原样重发仍得到原收据。
  - 并发时只由赢得（工作区，幂等键）的那个事务检查：它先写下存入记录、占住这个键，再检查归属，不合就整体回滚（不留存入记录与任务，这个键可以再用）。同键同载荷并发的另一个请求等胜者提交后读它的收据，不自己检查；胜者回滚了，它再按首次提交处理。
  - 首次提交有一个不是本工作区的，整次请求在写入之前得到 422 `invalid_request`，`details.fields` 为 `["body.generated_content.source_resource_ids"]`；不说是哪一个，也不说它在别处是否存在（与 `not_found` 一样不确认别的工作区的东西）。
- 关系：worker 建这篇文章时，在同一个事务里为每个引用的资源写一条 `relations`：`source_resource_id` 是生成的文章，`target_resource_id` 是引用的资源，`relation_type` 为 `derived_from`。
  - 这个事务先按 id 的顺序以 `FOR KEY SHARE` 锁住仍在的来源，再建文、写关系：锁住以前已经消失的来源不写关系；锁住以后的永久删除，等这个事务提交再进行。所以建文不会因为来源在中途被删而失败。
  - 202 之后、worker 建文之前有引用的资源被永久删除：文章照样建，只对还在的资源写关系；它引用过资源，`ai_policy` 仍是显式的 `disabled`。这一项不失败，原件留在存入记录里，与其他存入一样（R035）。
- AI 策略：引用了资源的生成文章，`ai_policy` 一律写成显式的 `disabled`。
  - 按 ADR-028 与 docs/12，`disabled` 的内容不交给任何生成模型（本机、第三方、连接器）；与其他非密文资源一样，它仍在本机做嵌入与重排（D15，内容不出实例）。
  - 不放开时，它的生成权限不比任何来源宽：来源现在是什么、以后收紧或放宽、偏好怎么变，都一样；出口（ADR-028、ADR-031）不需要沿着关系追溯来源。
  - 要让生成模型处理它，由使用者在这个资源上明确改它的策略（资源的编辑接口，`updateResource`、`batchUpdateResources`，要 `resource:write`）。这是使用者对这篇文章本身的授权，与来源各自的策略独立：放开以后来源再收紧，不回头约束这篇文章；要收回，同样在文章上改。
  - 没有引用资源的生成文章，`ai_policy` 取请求的 `options.ai_policy`（默认 `inherit`），与手动存入相同。
- 正文版本与作者：生成内容的正文版本（Markdown 转成规范 AST）由建立正文版本的阶段（T007、T033）从这份原件做出，作者记为 AI。到那时由那个任务的 ADR 给 `content_versions.author_kind` 加 `ai`。T015 的步骤“版本作者标为 ai”改为说明这一点。补建 M1 里已经存下的生成文章的首个正文版本归 T007，写进 R007 与 T007 的验收。
- 两份目录各加 31 个键。30 个放在 `settings.pref.weak_encrypt.prompt` 之后，前 24 个是访问令牌一块，取原型原句的有 21 个：
  - `settings.section.tokens`：访问令牌 / Access tokens；
  - `settings.tokens.note`：给浏览器扩展、命令行工具、MCP 用。令牌只在创建时显示一次。/ For the browser extension, the command-line tool and MCP. A token is shown once, when created.；
  - 列表的表头：`settings.tokens.name`：名称 / Name；`settings.tokens.scopes`：权限 / Scopes；`settings.tokens.expires`：到期 / Expires；
  - `settings.tokens.create`：创建令牌 / Create a token；`settings.tokens.revoke`：吊销 / Revoke；
  - 创建对话框：`settings.tokens.dialog_title`：创建访问令牌 / Create an access token；`settings.tokens.valid_for`：有效期 / Valid for；`settings.tokens.days_30`：30 天 / 30 days；`settings.tokens.days_90`：90 天 / 90 days；`settings.tokens.days_365`：一年 / One year；`settings.tokens.submit`：创建 / Create；`settings.tokens.need_name`：起个名字 / Give it a name；`settings.tokens.need_scope`：至少选一个权限 / Pick at least one scope；
  - 创建以后：`settings.tokens.created`：令牌已创建 / Token created；`settings.tokens.shown_once`：只显示这一次，请现在复制。/ Shown only once. Copy it now.；`settings.tokens.copy`：复制令牌 / Copy token；`settings.tokens.saved`：我已保存 / Saved it；
  - 吊销的确认：`settings.tokens.revoke_title`：吊销这个令牌 / Revoke this token；`settings.tokens.revoke_note`：用它的程序将立即无法访问。/ Anything using it loses access at once.

  接上真实接口才有的 3 个是新写的：`listTokens` 也列出已吊销与已过期的令牌，原型只有有效的。
  - `settings.tokens.revoked`：已吊销 / Revoked；
  - `settings.tokens.expired`：已过期 / Expired；
  - `settings.tokens.none`：还没有访问令牌 / No access tokens yet。

  后 6 个是已登录设备一块，全取原型原句：
  - `settings.devices.title`：已登录的设备 / Signed-in devices；
  - `settings.devices.device`：设备 / Device；`settings.devices.last_used`：最近使用 / Last used；
  - `settings.devices.current`：当前 / This one；
  - `settings.devices.sign_out`：让它下线 / Sign out；`settings.devices.signed_out`：已让它下线 / Signed out。

  还有 1 个共用的放在 `common.theme` 之后，取原型原句（`design/core.js` 的 `copy()`）：`common.clipboard_blocked`：这个环境不允许写剪贴板，请手动选中复制 / The clipboard is blocked here; select the text and copy it yourself，一次性令牌复制失败时提示，令牌留在对话框里可以手动复制。

  权限名（如 `ingest:write`）原样显示，不翻译；到期日与“最近使用”按界面语言格式化日期与相对时间，不另设键。

**代价。**
- M1 里生成的文章只有标题与原件，读不到正文版本，搜索只能按标题与原始输入找到它，要等 T007、T033。T007 要给 M1 里已经存下的生成文章补建首个正文版本（从存入记录的原件读），不只处理解析阶段上线以后的新提交，重跑不多建版本（R007、T007 的验收）。
- 引用了资源的生成文章默认不交给任何生成模型，即使所有来源都允许外发，也要使用者自己放开；这是为了不让派生物的权限比任何来源宽。放开以后，它与来源的策略各管各的，来源再收紧也不会自动收紧它。
- Markdown 原件在存入记录里，删除资源会级联删除它的来源记录，但不会删除存入记录。永久删除出自带 `generated_content` 的那次存入的文章（T031；那次存入只有这一项）时，在同一个事务里清掉那次存入记录原始载荷里的全部内容（`generated_content`、`input_text`、`hints` 的备注与标签），只留重放与读状态要用的非内容字段，同键同载荷仍得到原收据；没有 `generated_content` 的 `ai_generated` 存入可能有多项，照常处理，不清整批。R031 与 T031 的验收加上这一句。
- 两份目录各多 31 个键。

**迁移方式。** 不涉及数据。

**测试。** `validation/test_contracts.py` 的九个反例（`test_examples`，各自只违反一条）、一个把允许的可选字段都显式写出、并引用一个来源的正例（没有被多拒：显式写出的合法字段，任何一个被禁止，这个正例都会失败）与目录检查（两份键与顺序一致、键名合乎规则、值不为空、占位符一致、英文里没有中文）。生成内容的存入、归属检查（排在幂等判定之后）、worker 的复核、`derived_from` 关系、策略、备注与回执的标题与类型，由 T015 第 1 片的接口与集成测试按 OpenAPI 校验，其中有一例：两个来源，worker 建文时另一个事务永久删除其中一个，结果只有一篇显式 `disabled` 的文章、原件完整、仍在的来源恰有一条关系；并发一例写进 R015 与 T015 的验收：两个同键同载荷的请求都还没有找到已有的键，第一个提交并得到 202，随后引用的资源被永久删除，第二个仍得到同一收据（`ingestion_id` 与 `job_id` 相同），只有一个初始任务；明文密钥至少有两例：正文只有多行 PEM 私钥块的得到 422 且没有存入记录与任务，PEM 块外的文字已超过范围的照常存入；用到这些键的设置页在 T015 第 2 片，各自随那个 PR 审核，不在本合同的验证范围内。

**影响的文件。** `contracts/openapi.yaml`、`contracts/openapi.json`（生成）、`contracts/examples.json`（九个反例与一个把允许的字段都写出来的正例）、`contracts/requirements.json` 与 `tasks/BACKLOG.json`（R015、T015 的验收加上并发重放一句，R031、T031 的验收加上生成文章的永久删除一句，R007、T007 的验收加上补建正文版本一句）、`tasks/TASKS.md`（生成）、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/07_API.md`（第 2 节生成内容一句）、`docs/32_VAULT_ENCRYPTION.md`（第 5 节明文密钥一句）、`docs/29_REVIEW_CHANGELOG.md`、`tasks/BACKLOG.json`（T015 的步骤）、`MANIFEST.json`。`IngestionRequest` 的条件与 `GeneratedContent` 的三个 `pattern` 收紧请求；不新增接口、表、列、命令、类型、枚举值。

## ADR-040｜T035：撤销与重试一次存入，失败回执上的补救｜接受

**背景。** T035 的验收（R035，门禁 G4）：后续处理失败时（M1 用测试替身让处理任务失败）用户的原始输入仍在并可重试；撤销一次存入不会删除其他来源也指向的资源。任务表里 T035 的步骤：每一项独立记录失败原因与可执行的补救动作；撤销只回退本次存入新建的产物；界面提供“重试”“只留链接”，“改用扩展收藏”按原型是提示文字（ADR-023）。R035 的接口是 `cancelIngestion` 与 `getIngestion`；“可重试”要用的 `retryJob` 与它回执里 `status_url` 指向的 `getJob` 属于 R019，T019 已完成，这两个接口还没有提供（ADR-036 让 T029 提供 `getJob`，T029 还没有开工）。几处文字没有说清，或者互相不一致：

1. 撤销回退什么。docs/07 第 2 节：`cancel` “停止后续工作；不删除已存在或多来源复用资源”；T035 的步骤：“撤销只回退本次存入新建的产物”；J04 的验收：“取消仅阻止未提交的新产物，不能倒退其他来源共有资源”；OpenAPI：`cancelIngestion` “取消尚未完成的入库任务”。前两处说撤销会回退本次存入新建的产物，J04 读起来是只阻止还没有提交的。
2. 使用者的重试有多少次。docs/07：“retry 不绕开次数/预算”，OpenAPI：“有界重试作业”，都没有给出界限。管理员的重试（`admin_job_action`，ADR-011）把次数清零。
3. 界面。ADR-037 只给结果不明的回执一个“重试”（原样重发）；后台处理失败（`receipt.failed`）的回执没有操作，原型 `w03-receipts` 的失败回执也只有提示文字。T035 的步骤要“只留链接”：目录里已有这个键（`error.fetch.keep_link`），它在 docs/14 第 67 行是服务器抓不到正文时的按钮之一（“这个页面需要登录才能读取，服务器抓不到正文。你的输入已保留。”）；docs/09 的 `FETCH_BLOCKED` 是“链接已保存，暂时无法读取正文”。M1 没有抓取，存入失败只有两种：任务失败到底（暂时的错误用完了次数），或一项的数据本身建不成资源（`ITEM_FAILED`，例如不是有效的链接）。两种都不是“抓不到正文”，把原来的请求改成只留链接另存一次，类型、外发策略与已经建成的项都会跟着变（ADR 审核第 3、4 轮的六条意见）。
4. M1 没有抓取与解析，真实的处理任务几乎不会失败；端到端测试要在真实浏览器里看到失败与补救，需要让任务失败的替身，放在哪里没有规定。

**决定。**

- **撤销（`cancelIngestion`）只回退本次存入新建、没有其他来源指向、使用者也还没有动过的产物**，从不删除存入之前就有的资源，不删除另一次存入（或别的来源）也指向的资源，也不删除使用者在存入之后写过东西的资源（备注、标注、改过的字段，或别的使用者写的内容）；撤销的调用方自己没有删除资源的权限（`resource:delete`）时，不回退任何已经提交的产物。这与 docs/07、T035 的步骤一致；J04 的“仅阻止未提交的新产物”在 M1 里与它结果相同（见下）。
  - 可以撤销的存入：`getIngestion` 此时会说 `accepted` 或 `processing` 的，即存入记录的状态是 `accepted`、`processing`，或它的任务在失败以后又排上了（`queued`、`retry_wait`、`running`）。已经撤销的（`getIngestion` 说 `cancelled`）再撤销一次回 200（回应丢了的重发）。其余（`completed`、`partial`、`failed` 且任务没有再排上）回 409，错误码 `invalid_state`。别的工作区的与不存在的回 404。
  - 一个事务里，先锁存入记录、再锁它的全部任务（worker 写回的顺序，两边不会互等成环）。存入记录改为 `cancelled`；还没有结束的任务（`queued`、`retry_wait`、`running`、`blocked`）改为 `cancelled`、清空租约，正在运行的任务的写回因租约不符整体回滚。还有工作要做的项改为 `cancelled`、清空错误码：还没有资源、状态为 `queued` 或 `processing` 的项，以及因任务失败到底而标为 `failed`、等着重新排上的任务的项（错误码是任务的，不是 `ITEM_FAILED`）。已经提交的逐项结果保留状态与错误码：建成的、合并的、因数据本身建不成资源而失败的（`ITEM_FAILED`）。
  - M1 里一次存入的全部写入与它的任务结束在同一个事务里（T001），所以撤销要么在任务的写入提交之前提交（什么都没建，没有要回退的），要么在之后（存入已经结束，回 409）。M1 的撤销因此不删除任何东西。M2 分阶段提交以后，撤销一次还在进行的存入时，调用方有 `resource:delete`（浏览器会话都有）才回退它已经提交的新产物中没有其他来源指向、使用者也还没有动过的那些，回退是移到回收站（与使用者自己删除一样，可以恢复），动过的保留；只有 `ingest:write` 的调用方（例如只能存入的令牌）撤销时，已经提交的产物都保留，只停止其余的工作。两种情况存入都改为撤销；怎么做由把管线分阶段的任务（T006、T007）按这条不变式实现，随那时的 PR 审核。
  - `getIngestion` 按各项自己的结果显示：撤销以后只有被撤销的项显示 `cancelled`；因数据本身失败的项仍是 `failed`，警告里有 `ITEM_FAILED`，任务被撤销或又排上时也一样。
- **使用者的重试（`retryJob`）有界，不清零次数。**
  - 只接受本工作区、状态为 `failed` 的存入任务（类型 `ingest`）；其他状态回 409 `invalid_state`。其他类型的任务能否由使用者重试，由建立那个类型的任务决定，之前回 409。别的工作区的与不存在的回 404。
  - 重试把任务改回 `queued`、立即可领、清空租约与错误码；已做的次数（`attempt`）不清零，`max_attempts` 改为 `attempt + 3` 与 12 中较小的一个（再给至多一轮默认的三次）。worker 只领 `attempt` 小于 `max_attempts` 的任务，所以一个任务一共最多做 12 次，重试以后的自动重试也算在内；`attempt` 已到 12 的回 409 `invalid_state`。只有管理员的重试清零次数。
  - 重试不碰预算：任务里每一次模型调用照常按预算与上限检查（T029）。
  - 存入记录与它因任务失败的项在 worker 重新领到任务时才改回处理中（T001 已为管理员的重试这样做）；之前 `getIngestion` 已经按任务说 `processing`，这些项说 `queued`。
  - 一项因数据本身建不成资源而失败（`ITEM_FAILED`，任务照常成功，存入是 `partial` 或 `failed`）不能经 `retryJob` 重试：任务没有失败，再做一次结果相同。它的补救是把原来的输入放回命令栏，改了再存（见下）；逐项重试归 M2 的分阶段管线（J04）。
  - 回 202 与 `JobReceipt`，`status_url` 是 `/api/v1/jobs/{id}`。任务行按保留期清理以后（docs/16），失败的存入不能再经 `retryJob` 重试（404），只能重新存一次。
- **`getJob`** 回本工作区一个任务的状态：`stage` 取任务载荷的 `stage`，没有时取任务类型（与 `admin_jobs.stage` 相同）；错误码是任务自己的；不返回载荷。别的工作区的与不存在的回 404。T035 先于 T029 提供 `getJob` 与 `retryJob`，ADR-036 里 T029 用的 `getJob` 就是这一个；R019 的两个接口就都有了。
- **错误码。** 新加 `invalid_state`（409，“现在的状态不能这样操作。”），只用于上面两种 409。错误码不在合同的枚举里，写在这里备查。
- **失败回执上的补救**（T035 第 2 片）。原因：失败的项显示 `receipt.failed`（已保留原始输入）；各项的错误码在 `getIngestion` 的警告里，M2 按 docs/09 第 6 节给各种原因加文案，由加那种原因的任务定。M1 的补救按失败的种类，每次存入同一时间只有一个：
  - 任务失败到底：“重试”（已有的 `error.retry`）。存入是 `failed` 时，用 202 收据里的 `job_id` 以 `getJob` 读它的任务：任务是 `failed` 而且 `attempt` 小于 12，才有“重试”。回 202 以后，回执从这时起按 T001 的规则重新跟随（十分钟）。回 409，或重试的请求没有得到回答（断网、超时），就再读一次任务与存入：任务已经排上就照样跟随，仍是 `failed` 而且次数没用完就仍有“重试”。这与 ADR-037 结果不明时的“重试”（原样重发）同名，回执的状态不同，不会同时出现。“重试”只在提交它的账号与工作区里、首次提交起 24 小时之内出现（ADR-037 的两条边界）。
  - 一项因数据本身失败（`ITEM_FAILED`，存入是 `partial` 或 `failed`），或任务失败到底而“重试”不再出现（次数用完、过了 24 小时）：“放回命令栏”（已有的 `receipt.restore`），把这次存入的原文与输入模式放回命令栏，规则与 ADR-037 相同（命令栏空着才可以按，换了账号或工作区就丢弃）。使用者改过再按回车是新的一次存入，用新的幂等键，与任何一次再存一样：T011 认得出是同一个的链接合并到已有的资源，认不出的（T011 没有给它规范化身份的，每存一次就建一份）再建一份；所以部分成功的存入，使用者应先从原文里删去已经建成的那几个链接再存（回执的一行是一项，不是原文的一行：同一行原文可以有几个链接，成败各不相同）。放回以后回执不再显示这个按钮，直到原文在命令栏里再也取不回时再出现：离开了这一页，从命令栏存了别的（改过再存的也算），或另一条回执的原文放进了空出的命令栏；只是清空或改写、还没有存，不算。这与 ADR-037 的放回在界面上的做法相同（T001 第 2 片）。
  - “只留链接”（`error.fetch.keep_link`）不在 M1 的回执上：它是抓不到正文时的补救，由 M2 加入抓取的任务（T006）与那时的抓取失败一起实现，并按那时的合同定它做什么（`FETCH_BLOCKED` 已经保存了链接）。“改用扩展收藏”照 ADR-023 是提示文字，由 T028 验收。
  - 跟随到期（十分钟）以后仍在处理中的存入，回执区重新显示时（回到首页）再读一次；还在处理就再跟随十分钟。
  - 网页界面不提供撤销按钮：T035 的步骤与原型都没有；`cancelIngestion` 在 M1 给令牌的调用方（扩展、命令行、MCP）用。
- **测试替身只在测试里。** 接口与集成测试在测试进程里让存入任务失败（领到任务后按失败到底写回），或暂停在写回之中。端到端测试（T035 第 3 片）由 `tests/e2e/backend.py` 给一个专用的测试账号的工作区装一个先失败、放行后照常处理的处理函数，放行的方式与那里已有的暂停文件相同。产品代码（`backend/app/`）里不加让任务失败的开关或环境变量。

**代价。** 一个存入的任务最多做 12 次，用完以后使用者只能放回命令栏再存一次，或请管理员重试。M1 的撤销只对还没有被 worker 写完的存入有效，网页上没有撤销按钮；M2 里只能存入的令牌撤销时，已经提交的产物留下，要删由使用者自己删。T035 的步骤里的“只留链接”推迟到 M2 的抓取（T006），M1 的失败回执上没有它；数据本身失败的项要使用者改了原文再存；部分成功的清单整份再存时，已经建成的项照 T011 合并（来源多一条，归档或删除了的回到资料库），T011 认不出是同一个的链接会多一份资源，与任何一次再存相同，这是使用者看过原文以后自己按的回车。回执跟随的时限仍是十分钟；重试以后的任务若因暂时错误退避（第 4、5 次之后分别等 4、8 分钟），可能超过这个时限，回到首页时再读。任务行被清理以后不能再重试。`getIngestion` 只把重试以后又在排的任务（`queued`、`retry_wait`、`running`）显示为处理中；存入的哪个阶段会进入 `blocked`，由加入那个阶段的任务同时补上它在回执里的显示。

**迁移方式。** 不涉及数据。

**测试。** T035 第 1 片：`cancelIngestion`、`retryJob`、`getJob` 的接口测试按 OpenAPI 校验请求与回应（真实 PostgreSQL）：撤销前后另一次存入的资源、来源、别名与标签不变；撤销与 worker 写回的两种先后；已撤销的再撤销、已结束的撤销；已经提交的逐项结果不被撤销改动，`getIngestion` 照样显示 `ITEM_FAILED` 的项为失败；失败以后、重试以后存入记录的原始载荷逐字段不变，最终来源的原始输入是完整原文；失败任务的重试与次数上限（`attempt` 为 11 时只剩一次，12 时 409）；别的工作区的 404；令牌的权限。第 2 片：回执的“重试”与“放回命令栏”的界面测试（任务失败到底时有“重试”，次数用完或过了 24 小时改为“放回命令栏”；数据本身失败的项只有“放回命令栏”；按“放回命令栏”以后，这次存入的原文与输入模式确实回到命令栏，命令栏有字时按钮不可按，放回以后按钮不再出现，从命令栏存了别的以后再出现；重试的回答丢失以后恢复跟随；跟随到期以后回到首页再读；没有“只留链接”）。第 3 片：端到端测试用上面的替身，失败、重试、成功。各自随那个 PR 审核，不在本合同的验证范围内。

**影响的文件。** `docs/07_API.md`（第 2 节）、`docs/16_BACKEND_JOBS.md`（加“使用者的重试与撤销”）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值、文案键。

## ADR-041｜T029：按任务查运行的索引｜接受

**背景。** ADR-036 第 6 条：探测（`ai_probe`）每次尝试发送之前，在一个事务里先锁工作区的 `ai_settings` 行（remote 条目）、再锁任务行，然后看这个任务已有的运行：有没有确定的结果（`probe_outcome`），已经花了多少（授权余额），有没有仍在途的；等待在途运行时，worker 每隔一会儿重新判定一次。`ai_runs` 已有的索引（主键、`UNIQUE(workspace_id, id)` 与 `ai_runs_recent`（`workspace_id, created_at DESC`））都不能按工作区与任务定位运行，按任务汇总只能扫这个工作区的全部运行：工作区的历史越长，探测持着设置行的时间越长，同一工作区其他 remote 调用的预留与结算跟着排队（T029 第 4 片第 2 子片第 2 轮审核 R2-02）。按任务创建时间限定扫描范围不可靠：数据库时钟回拨时，这个任务的运行可能早于下界，漏掉它的结果与花费会重复付费（第 3 轮 R3-01），所以实现按工作区与任务完整读取。

**决定。** `ai_runs` 增加部分索引 `ai_runs_job ON ai_runs(workspace_id, job_id) WHERE job_id IS NOT NULL`。只有带任务的调用（M1 里只有探测）进这个索引，普通调用不增加写入开销。迁移随 `database/001_initial.sql`（0001 原样执行这个脚本，M1 还没有上线的数据）。

**代价。** 每条带任务的运行多维护一个索引项。

**迁移方式。** 已有的开发库重新建库，或手动执行这一条 `CREATE INDEX`。

**测试。** db 档验证新脚本；T029 第 4 片第 2 子片的用例在关闭顺序扫描时看探测汇总的执行计划使用这个索引，随那个 PR 审核，不在本合同的验证范围内。

**影响的文件。** `database/001_initial.sql`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值、文案键。

## ADR-042｜T029 第 5 片：模型设置页的界面、设置的版本、实例的本机模型清单与模型页的文案键｜接受

**背景。** ADR-036 第 12 条要 T029 在实现模型设置页之前另写 ADR，定下探测的确认对话框、价格的填写、撤下条目与替身条目的标示、模型页的文案键；ADR-030 第 2 条把“设置页怎么标出撤下的条目、提示先停用”交给 T029，由它补进设计原型。原型（`design/web/app2.js` 的 `models()`）有条目表、添加云端模型的对话框、路由与每日预算、内网连接器四块，对照合同还缺：

1. 价格：没有填写的地方。ADR-036 第 3 条要在填价格的地方说明费用上限的前提。
2. 探测：“测试”一点就发，没有让使用者看到并确认 `max_cost`，也没有 `provider_version` 与 `Idempotency-Key`；收不到回应时怎么办也没有定。
3. 撤下的条目：撤下指已存的 host 条目与实例 `host_models` 里任何一条都不完全一致。接口从不把 `host_models` 给工作区，界面认不出撤下的条目。新工作区也没有任何条目，无从“选用”本机模型（ADR-028 第 5 条：host 条目只能从实例配置里选用）。即使给了清单，getAISettings 显示的地址去掉了用户信息、查询与片段（docs/07 第 6 节），已存地址带这些的条目，按显示的地址比会被错认成没撤下。
4. 工作区的 `enabled`（AI 生成的总开关）出厂为 false，原型里没有打开它的地方。它关着时不发生成调用（docs/12 第 4 节），生成条目的探测也是 422（ADR-036 第 6 条）。
5. `setAISettings` 整体替换设置，又没有版本：一个页面在另一个页面保存之后，按自己早先读到的设置改一处再保存，就把另一个页面的保存整个盖掉（例如刚关掉的外发又打开了）。docs/07 的做法是读到的 `revision` 放进 `If-Match`，不匹配 412，设置没有这样的字段。
6. 当日有一次发往云端、没有费用上限（发出时价格不知道）而费用至今未知的调用时，出口对设了每日预算的工作区拒绝云端调用（ADR-036 第 5 条的 `spend_unknown`）。`daily_spent_unknown` 把这种调用与按已知预留计入的在途调用混在一起，页面说不清云端为什么停了。
7. 模型页的句子，除了位置的三个名称与连接器的几句，都不在 `contracts/i18n` 里（D19）。

**决定。**

1. **接口的补充。** 本 PR 带上它们的最小实现与验收。
   - **实例的本机模型清单**：`AISettings`（getAISettings 与 setAISettings 的响应）增加只读、必有的 `host_models`：实例 `app_config.json` 的 `host_models`，每条有 `base_url`、`provider_type`、`role`、`model_name`，按配置里的顺序，没有时为空数组。实例配置只收不带用户信息、查询与片段的 http(s) 地址，所以地址原样给出。界面据此列出还能添加的本机模型。
   - **撤下**：`AIProvider` 增加只读、必有的 `retired`：location 为 host，并且已存的地址、适配器、角色与模型名与 `host_models` 里任何一条都不完全一致时为 true，其余条目都为 false。服务端按已存的地址判定，不按显示出来的样子；界面只看这个字段，不自己比。
   - **设置的版本**：`AISettings` 增加只读、必有的 `revision`：十进制数字写成的字符串（正整数，至多 19 位）。每次保存都变，从没保存过的工作区为 `"1"`。实现上它是设置行 `updated_at` 的微秒数；保存把 `updated_at` 设为当前时钟与原值加一微秒中较大的那个，所以同一个工作区的版本只增不减，旧版本不会再出现。它可能大于 2^53（时钟拨到很远的将来），写成 JSON 数字时浏览器读不准，回传就对不上，所以给字符串，客户端原样回传。
   - **If-Match**：`setAISettings` 增加可选的请求头 `If-Match`，按 docs/07 的写法（实体标签 `"3"` 或裸数字），由 `backend/app/precondition.py` 解析；`*`、弱标签、列表都不匹配。带了就在设置行的锁下核对：不是当前的版本返回 412 `precondition_failed`，什么都不改。空值 422 `header.if-match`。不带就不核对，与以前一样后保存的整体覆盖先保存的。
   - **判定顺序**：
     1. 请求体不合 OpenAPI 的模式（不是 JSON；字段的类型、长度、取值；`api_key` 只能是可见的 ASCII 字符；条目的名称、适配器、地址、模型名不含 U+0000，本 ADR 把这一条写进 `AIProvider` 与 `AIProviderWrite` 的模式；条目的 `id`、`connector_id` 与路由槽位只收 OpenAPI `format: uuid` 的带连字符写法，与其他接口的 UUID 一样；多出的键）时 422，由框架在处理之前拒绝，与其他接口一样排在核对版本之前。这些错误只看请求本身，换哪个版本都一样，改好请求再保存就是。
     2. 实例没有主密钥、请求又带了非空密钥时，接着是密钥自己的其余 422 与 503 `encryption_unavailable`（ADR-036 第 1 条，它们也不看已存的设置）。
     3. 其余情形都先在设置行的锁下核对 `If-Match`，再按 ADR-030 的顺序先 422 后 409；实例有主密钥时，密钥自己的其余 422 也在这些 422 里。所以拿着旧版本的请求，不会因为按新设置判出的 422 或 409 让使用者白改一次。
   - **费用无上限**：`AISettings` 增加只读、必有的 `daily_spent_unbounded`：当日（UTC）有没有 `result.ceiling_unknown` 为 true 而 `actual_cost` 为 null 的运行。判定与出口的 `spend_unknown` 相同。为 true 时，设了每日预算的工作区当日不再发往云端，直到那次的费用知道或者到下一个 UTC 零点；没设预算的不受影响。
   - `AISettingsWrite` 不增加字段，多出的键照旧 422。
2. **模型分区的范围。** T029 做设置“模型”分区（`/settings/models`）里的两块：
   - “模型”：条目表；
   - “路由”：AI 生成开关、两个生成槽位、密文、每日预算。

   不在 T029 的：
   - “内网连接器”一块（建连接器、一次性令牌、在线状态、轮换、吊销）归 T052（M3）。在那之前，connector 条目只在条目表里列出，不能测试，也不能删除。
   - 隐私分区（按类型的默认、外发总开关 `remote_content_policy`）。
   - 嵌入与重排槽位不在本页设置，保存时原样带回。原型的页脚说明它们固定在本机。
3. **条目表。** 列是名称、位置、用途、模型、状态、操作，与原型相同。没有条目时，表里写“还没有”（`settings.models.empty`）。
   - **状态**只显示一个胶囊，依次看：
     - `retired` 为 true：“已撤下”；
     - 停用的：“已停用”；
     - 其余按 `healthy`：true 为“正常”，false 为“不可用”，null 为“未测试”。

     `last_checked_at` 不为 null 时，胶囊下面一行写“检查于 {相对时间}”。
   - **替身条目**（`provider_type` 为 `fake`）在名称后标“替身”，悬停说明“测试用的替身模型，不连接任何地方”。替身只由测试注册（ADR-036 第 10 条），生产里看到它，说明数据绕过了接口。
   - **价格**：remote 条目在模型名下面一行显示“输入 {input} · 输出 {output} / 百万词元”，按界面语言格式化为美元；任一项为 null 时显示“价格未填”。
   - **撤下的条目还启用着**：
     - 表上方逐条提示“实例已撤下本机模型 {name}。先停用它，才能保存别的设置。”，下面一个按钮“停用全部撤下的模型”。
     - 它启用着时，setAISettings 拒绝任何保存（ADR-030 第 2 条）。所以本页的其他保存，界面都先挡下，提示 `settings.models.retired_first`，不发请求。
     - 撤下的条目要在同一个请求里全部停用，逐条停用会互相挡住。所以点那个按钮、停用其中任何一条、或删除其中任何一条，都在同一次保存里停用全部撤下的条目，提示 `settings.models.retired_off`。指向它们的路由槽位保持原样（ADR-030 第 2 条）。
     - 撤下的条目不能启用，提示 `settings.models.retired_on`。
   - **操作**：
     - 启停开关：全部条目都有。
     - “测试”：connector 条目没有。
     - “编辑”：只有 remote 条目有。
     - “删除”：remote 与 host 条目有（host 条目不论撤没撤下，删掉的本机模型可以再从清单里加回来）。删除不确认，提示“已删除”，同一次保存清掉指向它的槽位（原型如此）。被嵌入档案引用的条目删除得到 409 `provider_in_use`，提示 `settings.models.in_use`。
   - **满 20 个条目**（`providers` 的上限）时，两个添加按钮停用，表上方提示 `settings.models.full`。
4. **添加与编辑。**
   - **添加云端模型**：
     - 字段：名称、接口地址（必须以 `https://` 开头，原型如此）、模型名、API key（可空）、输入价格、输出价格。
     - 写成 `location` remote、`role` generation、`provider_type` `openai_compatible`，启用。
     - 价格可以留空（null，不知道），否则是 0 到 10,000、至多四位小数的金额，单位美元每一百万个词元。界面只发送这样的十进制字面量，不用指数，与 ADR-030 第 1 条的预算同一个办法。
     - 价格下面的说明（`settings.models.price_note`）就是 ADR-036 第 3 条要求的前提：价格按使用者填的算；服务商收得更高，或附加了更多词元时，实际费用超出上限，照样记账；不填价格，设了预算时不调用，也不能测试。
   - **编辑**：只对 remote 条目，字段同上。
     - 地址没改就原样带回，不再核对写法：替身条目没有地址，不带密钥的 http 条目，都可以只改名称或价格。改过的地址必须以 `https://` 开头；带着密钥（新填的，或保留的）的条目，地址也必须是 https（ADR-036 第 1 条）。
     - 密钥框留空表示保留已存的密钥（`api_key` 不写）。
     - 改了地址而不填新密钥，已存的密钥按 ADR-036 第 2 条作废，框下有说明。
     - 有已存密钥时，另有一个“删除已存的密钥”勾选框，勾上发 `api_key` 空串；这时密钥框里填的不算。
   - **添加本机模型**：只在清单里还有没对应条目的模型时出现。选一个，选项写作“用途 · 模型名 · 适配器 · 地址”（`settings.models.host_option`），同名的两条也分得开。名称可以不填（用模型名），四项照抄清单，启用。
   - 被嵌入档案引用的条目，改模型身份得到 409 `provider_in_use`，界面提示 `settings.models.in_use`。
5. **测试（探测）。**
   - **按钮停用**：不能测试的条目，“测试”按钮停用，悬停说明原因。依次看：
     1. 撤下的；
     2. 停用的；
     3. 生成条目，而 `enabled` 为 false；
     4. remote 条目，价格不全。
   - **remote 条目的确认框**“测试 {name}”：
     - 列出模型名、接口地址、价格；
     - 金额框“这次最多花（美元）”默认 0.01，可以改成 0 到 1、至多两位小数（ADR-036 第 6 条的范围）；
     - 说明（`settings.models.probe.note`）：每次尝试之前按所填价格估出这一次的上限，剩下的金额不够就不再发；服务商实际收得更高时，实际费用会超出这个金额（ADR-036 第 3 条）；
     - 取消就什么也不发；
     - 确认时，`max_cost` 就是框里显示的金额，同样只发十进制字面量；`provider_version` 取打开确认框时条目的 `version`；每次确认生成一个新的 `Idempotency-Key`（随机 UUID）。
     - 确认了就锁定金额：键、金额与 `provider_version` 在点下“测试”时定下，等回应的时候不能改；等回应时再点不另发请求，等的是同一个请求的回应。只有 422 `body.max_cost` 解开它：这是明确的结果，这次确认就此结束，这个键不再用；使用者调高后再点“测试”是新的确认、新的键。
   - **host 条目**不计费：它的尝试预留为 0，不核对授权余额。所以不弹确认框，直接以 `max_cost` 0 请求。
   - **结果未知**：收不到回应（网络错误、超时）、503，或者状态码不在这个操作的合同里（例如网关的 502、504），都说明不了任务入队没有（503 也可能是提交时连不上数据库）。
     - remote 条目：确认框留着，金额锁定，提示 `settings.models.probe.unknown`；后台的结果不关掉它。再点“测试”，用同一个 `Idempotency-Key`、同一个请求体重发。服务端先按键找已有的任务，同键同体就返回原来的收据，不管条目现在怎样（ADR-036 第 6 条），所以不会多一个探测任务、多一次计费。
     - 重发得到 202，照常往下走：收据可能属于一个已经结束的任务，轮询第一次就读到它的结局，照常提示。
     - 重发得到 404、409 `provider_changed`、422，说明这时这个键没有任务，按下面的“错误”处理。404（条目没了，id 不会再用）、422 `body.max_cost` 与 409（原来那次带的是同一个版本，到了也按条目那时的版本判）说明原来那次即使还在路上，也不会入队。422 `body.provider_id`（条目现在不能测试）说明不了：条目恢复能测以后，迟到的原请求仍会入队。
     - 所以结果未知过的那次请求（键、金额、`provider_version`），页面记着，直到得到 202，或者上面那几种说明它不会入队的回应。记着的时候，这个条目再点“测试”，只要条目的 `version` 还是记着的那个，确认框就以锁定的金额打开，用同一个键原样重发；`version` 变了就不再记着，下次是新的确认、新的键。记着的请求也按第 7 条绑定发出时会话的使用者与工作区，换了就不再记着。
     - 得到 401、403、429、503 或者仍然收不到回应，结果照旧未知，留在确认框里。
     - 关掉确认框不发请求，记着的照样记着；已经入队的那次照常完成，结果在下次读设置时显示。
     - host 条目：提示 `settings.models.probe.lost`，不自动重发；记着的同上，下次测试原样重发。
     - 第一次请求得到合同列出的 4xx 是明确的结果，按下面的“错误”处理；之后再测是一次新的确认、新的键。
   - **202 之后**：
     - 提示“正在测试 {name}……”；
     - 按收据的 `status_url` 轮询 `getJob`：前十秒每秒一次，之后每五秒一次，到 `succeeded`、`failed` 或 `cancelled` 为止，然后重读设置；
     - 成功提示“{name}：可用”；失败按 `error_code` 提示：`max_cost_exhausted`、`budget_exhausted`（预算用完，或剩下的不够这一次的上限）、`spend_unknown`（今天有费用无上限的调用，见第 6 条的预算）、`provider_changed` 各有一句；出口因条目或工作区的设置拒绝的 `workspace_ai_disabled`、`entry_disabled`、`instance_remote_disabled`、`workspace_remote_disabled`、`host_model_not_configured`（入队以后关掉了 AI 生成、停用了条目，实例或工作区不许外发，或实例撤下了这个本机模型）是 `settings.models.probe.blocked`；其余是“{name}：不可用”。结束后重读设置，状态按 `healthy` 显示：按 ADR-036 第 6 条，模型答了 4xx、回复不合规，以及上面这几种按设置的拒绝，都是关于条目的确定失败，条目变成“不可用”并记下检查时间；`max_cost_exhausted`、`budget_exhausted`、`spend_unknown`、`provider_changed` 不改它；
     - 离开页面就停止轮询，结果在下次读设置时由 `healthy` 与 `last_checked_at` 显示。
   - **错误**（服务端对新的请求按 testAIProvider 的顺序判定：404，422 `body.provider_id`，422 `body.max_cost`，409）：
     - 404：条目已被删除。重读设置，提示 `settings.models.probe.refused`。
     - 409 `provider_changed`：重读设置，提示“这个模型刚被改过，请重新确认。”，用新的条目重新打开确认框。
     - 422 `body.max_cost`：留在确认框里，提示 `settings.models.probe.short`。
     - 422 `body.provider_id`：条目现在不能测试（停用了、撤下了，或 AI 生成关掉了）。重读设置，提示 `settings.models.probe.refused`。
     - 429：提示 `settings.models.probe.not_sent`。
6. **路由。**
   - **AI 生成开关**：第一行“使用 AI 生成”对应 `enabled`。说明见 `settings.models.ai_note`：关闭后不发生成调用，已入队的也不发，本机的嵌入与重排照常（docs/12）。
   - **两个生成槽位**：
     - “允许云端的内容”对应 `routing.generation_public`，选项是启用的、没撤下的生成条目；
     - “仅内网的内容”对应 `routing.generation_private`，只列其中 host 与 connector 的。

     选项写作“位置 · 名称”。当前指向的条目即使停用或撤下，也列出来保持原样。改了就保存，提示“路由已更新”。
   - **密文**一行只是说明：不使用任何模型。
   - **每日预算**：
     - 说明行是“{已花} / {预算}”，预算为 null 时显示“未设置”，金额按界面语言格式化为美元、两位小数；
     - `daily_spent_unknown` 为 true 时，加一行 `settings.models.spent_unknown`；
     - `daily_spent_unbounded` 为 true 时再加一行：预算不为 null 时是 `settings.models.unbounded`（算不出预算还剩多少，云端暂停到那次的费用知道或者 {time}），为 null 时是 `settings.models.unbounded_hint`（现在设预算会怎样）；
     - 预算不为 null 且已花不少于预算时，再加一行“今天的预算已用完，云端模型在 {time} 之后再调用。”；
     - 上面的 time 都是下一个 UTC 零点的本地时刻（ADR-036 第 5 条按 UTC 归日）；
     - “修改”打开原型的预算对话框，校验按 ADR-030 第 1 条。
7. **保存。**
   - 本页的每次改动都是一次完整的 setAISettings：从最近一次读到的设置构造请求，只改这一处，`If-Match` 带上读到的 `revision`。条目按读到的样子原样带回：`id`、写入字段与价格；`api_key` 不写，保留已存的密钥。响应就是新的设置，它的 `revision` 用于下一次保存。
   - 只读字段不发送：`revision`、`daily_spent`、`daily_spent_unknown`、`daily_spent_unbounded`、`host_models`，条目的 `api_key_configured`、`healthy`、`last_checked_at`、`version`、`retired`。
   - 成功后按响应重画整个分区，路由的选项随之更新：槽位离开撤下的条目以后，它就不再是选项（服务端不接受新指向撤下的条目）。
   - 412：别处刚保存过。界面重读设置并显示，提示 `settings.models.changed_elsewhere`，这次的改动不保存、也不自动重放：别处的保存可能让它不再合适（比如条目已被删除，或者外发刚被关掉），由使用者看过新的设置再改。
   - 503 `encryption_unavailable`（`retryable` 为 false）：实例没有主密钥，带密钥的保存在读写任何东西之前就被拒绝，这次没有保存，不算结果未知。界面不重发，恢复到最近一次读到的设置，提示 `settings.models.key_unavailable`：去掉这把密钥，就能保存别的。结果未知以后的重发遇到它，就重读设置，按下面读到的版本判，不再重发。
   - 结果未知（收不到回应、`encryption_unavailable` 以外的 503、合同之外的状态码）：不知道保存了没有。界面不再显示旧的设置，分区里只留提示 `settings.models.save_unknown`，并重读设置（读不到就隔几秒再试）。读到以后按它的 `revision` 定：
     - 不是这次 `If-Match` 带的：那之后有保存提交了，可能就是这一次，也可能是别处的。照读到的显示，提示 `settings.models.check_change`，请使用者看看改动在不在，不自动重放。
     - 还是这次带的：读到的说明不了什么，这次的请求可能还在路上，之后才提交。界面用同一个请求体、同一个 `If-Match` 重发：200 就是保存了，原来那次以后再到只会 412、什么都不改；412 说明那之后有保存提交了，照上一条重读、显示、提示；422 或 409 按下面的“其他失败”处理（原来那次按同样的设置判定，也不会保存）；401、403、429 只说明重发这一次没有被处理，原来那次可能已经过了认证、正等着设置行的锁，仍然未知：提示照旧，重新登录或过一会儿再读设置，按上面两条判；仍然未知就再来一遍。
     - 等着判定的保存只属于发出它的使用者与工作区：页面记下发出时会话的 `User.id` 与 `User.workspace_id`。重新登录以后先读会话，两者都与记下的相同，才按上面两条接着判；有一个不同（换了账号或工作区），就丢掉这次保存，不重读它的版本、不重发、也不提示它，照新会话读到的设置显示。每个从没保存过的工作区，设置的 `revision` 都是 `"1"`，单看版本分不出是不是同一个工作区；不核对身份，就可能把一个工作区的请求体（连同里面的密钥）发进另一个工作区。
   - 其他失败（422 指向某一条）时，提示上面对应的专门句子，没有专门句子的提示 `settings.not_saved`；界面恢复到最近一次读到的设置。
8. **原型。**
   - `design/web/app2.js` 按上面补齐。原型没有后端，用本机存储模拟：
     - `aiRev` 是设置的版本，另一个标签页保存后本页读到新数据，对话框开着时确认就走 412 的路；
     - 设置行的锁由同源的一把 Web Lock（`zc-ai-settings`）代替：保存时重读本机存储、按点下去时显示的版本核对、写入，三步在锁里依次执行，两个标签页同时保存，后拿到锁的走 412 的路；测试入队与探测完成时写回结果也在这把锁里，先重读再写；浏览器没有 Web Locks 时直接执行；
     - 测试的请求按 testAIProvider 的顺序判定：同键先取回原来的任务，新的请求再按条目现在的样子核对（不在了、不能测试、金额不够、版本不对），都过了才入队；确认了就锁定金额，等回应时再点共用同一个请求，金额不够时这次确认结束，调高以后换新的键；结果未知过的请求按第 5 条记着，重发只得到“不能测试”时照样记着；任务记下结局，页面拿到收据才在完成时提示，重发取回已经结束的任务时提示它的结局；
     - 探测完成时按出口的顺序判定：条目被改过，按设置拒绝（AI 生成关了、条目停用、外发总开关关了、实例撤下了这个本机模型，条目记为不可用、记下检查时间），预算用完或不够这一次的上限，今天有费用无上限的调用；
     - 金额按十进制比较：取数的最短十进制写法，换成 BigInt 整数，不先舍入；剩下的预算恰好等于这一次的上限时可以测试；
     - 条目与实例清单都记四项，撤下按四项比，代表服务端算出的 `retired`；
     - 条目的版本是模型身份、价格、有没有密钥与 `keyVer`（密钥的标记，服务端 `key_mac` 的替身：同一把密钥得到同一个标记，再填一遍版本不变，ADR-036 第 2 条；原型用 32 位散列演示，不存密钥本身）；
     - 断网（`navigator.onLine` 为 false）代表收不到回应，这时请求按最坏的情形算作已经到了服务端；保存收不到回应时分区只留提示，连上网（`online` 事件）代表重读成功，读到的是新版本，提示 `settings.models.check_change`；
     - 探测的上限按 2,000 个输入词元估，探测完成时按它与当日已花、费用无上限的标志判定 `budget_exhausted` 与 `spend_unknown`。
     - 原型只模拟上面列出的规则，只为演示界面、给 `validation/test_prototype.py` 验收；没列出的服务端规则（例如同键不同请求体的 409、出口其余的拒绝原因、设置行锁之外的并发、原型没有的登录与工作区，以及按它们丢掉等着判定的请求）不模拟，由接口测试与 T029 第 5 片的端到端测试验收。
   - `design/web/app.js` 打开旧版原型存下的数据时补齐清单、版本与新加的偏好，本机条目补上清单里同用途、同模型名那一条的地址与适配器，已有的条目、路由与别的数据原样保留。
   - `design/seed.js` 的演示数据加上实例清单（四项）、一条撤下的本机条目、云端条目的价格与检查时间、AI 生成开关、费用无上限的标志与设置的版本。
   - `design/app.css` 加一条样式 `.table td small`，给表格单元格里的第二行，用已有的令牌。
   - `design/screenshots/*/w18-settings.png` 按 1440×1100 重拍。
   - `contracts/i18n/prototype-strings.json` 重新生成。
   - 原型估的上限只为演示，真实的上限由服务端按 ADR-036 第 3 条算。
9. **文案键。** 两份目录各加 102 个键：`settings.section.models` 放在 `settings.section.prefs` 之后，101 个 `settings.models.*` 放在 `settings.models.offline_note` 之后。
   - `settings.section.models` 与 75 个 `settings.models.*` 与原型原句逐字相同。
   - 21 个是原型里拼出来的句子：把插值换成占位符（`{name}`、`{input}`、`{output}`、`{time}`、`{where}`、`{role}`、`{model}`、`{adapter}`、`{address}`、`{spent}`、`{budget}`），或是原型数组里的用途名，以及不经翻译函数的“API key”。
   - 5 个是接上真实接口才有的新句子：
     - `settings.models.in_use`：这个模型被嵌入档案引用，不能删除，也不能改成别的模型。可以停用它，或另加一个。
     - `settings.models.key_unavailable`：服务端没有配置加密密钥，暂时不能保存模型密钥。去掉这把密钥，可以先保存别的。
     - `settings.models.probe.down`：{name}：不可用
     - `settings.models.probe.max_cost_exhausted`：{name}：没测完，这次的金额用完了
     - `settings.models.probe.not_sent`：没有发出，请稍后再试。

   复用已有的键：位置名用 `settings.models.host`、`.remote`、`.connector`；保存失败用 `settings.not_saved`；取消与保存用 `common.cancel`、`common.save`。

**代价。**
- 实例部署的全部本机模型地址（内网地址），对每个工作区里有 `settings:admin` 的使用者可见，不只是已选用的；已选用的条目原来就显示地址。
- `revision` 是上次保存的时刻（微秒），有 `settings:admin` 的使用者由此知道设置上次什么时候改过。
- `If-Match` 可以不带：不带的客户端（脚本、旧的调用方）照旧后保存的整体覆盖先保存的。界面总是带上。
- 界面在发送前挡下“撤下的条目还启用着”的保存，与服务端规则重复。规则以服务端为准，界面只为少一次 422。撤下的条目只能一起停用，不能只停用一条而留着另一条启用——服务端本来就不接受那样的保存。
- 412 之后使用者要把改动再做一遍。
- 探测结果未知时会话失效（401）：重新登录换了账号或工作区，或者登录时页面刷新了，那次确认的键就丢了；再测是新的键，可能多测一次。
- 确认框的金额默认 0.01 美元。单价高的模型，一次测试的上限可能超过它，要使用者自己调高；服务端 422 时界面会提示。
- 收不到回应而关掉确认框时，那次探测可能已经入队并计费，界面只在下次读设置时看到结果。
- 保存结果未知、重读到的还是原来的版本时，界面会把同一个请求再发一次；`If-Match` 保证它与原来那次至多一个生效。
- 换了账号或工作区以后，前一个会话里结果未知的保存不再判定，也不提示：它可能已经提交，回到原来的工作区时照读到的显示。
- 结果未知过的探测请求只记在页面里：刷新或离开页面以后，原来那次若在条目恢复能测之后才到，仍可能多一个任务；条目改了又改回原来的样子（`version` 又相同）时也一样。
- 两份目录各多 102 个键。

**迁移方式。** 不涉及数据：`revision` 读已有的 `updated_at`，`retired` 与 `daily_spent_unbounded` 从已有的行算出。

**测试。**
- `tests/security/test_ai_settings_api.py`：
  - getAISettings 与 setAISettings 按配置的顺序给出 `host_models`，没有时为空数组；已有的整份比对加上新字段；
  - `retired` 按已存的身份判定：已存地址带用户信息、显示出来恰好是清单里的地址的，为 true；只差地址、适配器、角色或模型名任何一项的，为 true；四项相同的与 remote 条目，为 false；保存后的响应同样判定；
  - `daily_spent_unbounded`：在途的运行只让 `daily_spent_unknown` 为 true；`ceiling_unknown` 的运行已经结算、在昨天、标记不是 JSON 的 true、属于别的工作区的，都不算；当天未结算的才算，另一个使用者读到同样的值；
  - `If-Match`：没保存过的工作区读到 `"1"`；带 `"1"` 保存后版本变大，读回一致；拿旧版本保存是 412、什么都不改，同时带着按新设置会 422 的路由也是 412；裸数字可以；旧版本、弱标签、`*`、列表都是 412；空值 422 `header.if-match`；不带就不核对；
  - 两个页面都读到 1，先保存的建了设置行，后保存的 412；
  - 另一个保存还没提交时等在设置行锁上的请求，按那个保存提交后的版本判定，412；
  - 把 `updated_at` 拨到将来（版本大于 2^53），版本仍是精确的字符串，原样回传后保存的版本是原值加一，再保存再加一；
  - 实例有主密钥时，带着密钥问题的旧版本请求是 412，当前版本是 422 指向 `api_key`；实例没有主密钥时照旧先 422、503；
  - 请求体不合模式（密钥里有空格、名称里有 U+0000、条目的 `id` 或路由槽位不带连字符）时，旧版本与当前版本都是 422 指向出错的字段。
- `validation/test_prototype.py` 的模型用例：
  - 模型分区：坏价格提示错误；新云端条目记下价格、显示“价格未填”，价格不全时“测试”停用；确认框显示 0.01 与估算的说明，取消什么也不发；金额为 0、1.01、0.005 都提示错误；提交的就是显示的金额；本机条目不弹框，以 0 发出；从“未测试”开始测试，完成后是“正常”并有检查时间；撤下的条目标出来，不能测试、不能启用，不在“仅内网的内容”的选项里，还启用着时挡住预算与开关的保存，停用就放开；替身的标记是元素本身的文字与说明，样例名称不含“替身”；关掉 AI 生成后生成条目不能测试，嵌入条目照常；本机模型只能从清单里还没加的选，选项带适配器与地址，加上的条目记下四项，也能删掉；connector 条目没有删除；满 20 个条目时添加停用；表空时是“还没有”。
  - 每日预算：费用未知、费用无上限（有预算与没有预算两种说法）、预算用完各有一行。
  - 两条启用着的撤下条目：停用一条就两条都停用，槽位不变，随后可以改预算；“停用全部撤下的模型”与删除其中一条同样一并停用；槽位改成“不使用”以后，撤下的条目不再是选项。
  - 实例清单只改地址、只改适配器：原来的条目撤下，新的一条可以添加，同名的两条选项分得开。
  - 另一个页面先保存：这次不保存、不重放，显示重读后的设置；再改一次就成。
  - 两个页面同时保存：另一个页面拿着锁还没写下时，这一次等着；它写下以后，这一次按点下去时的版本判定为 412，显示先保存的那一个。
  - 确认框打开以后，另一个页面停用了条目、关掉了 AI 生成或删掉了条目：确认时不入队，提示不能测试，状态与检查时间不变。
  - 收不到回应时那一次已经因预算结束：那时不提示；恢复后重发取回原来的任务，提示它的结局而不是“正在测试”，任务仍只有一个。
  - 金额的比较是精确的：预算 0.30、已花 0.10、上限 0.20 可以测试，已花 0.1000001 是预算用完。
  - 另一个页面拿着锁、读了设置正在保存时确认测试：等它写完再入队，新的版本与预算、唯一的任务都在。
  - 入队以后关掉了外发、AI 生成、停用了条目，或实例撤下了这个本机模型：任务失败，提示现在的设置不允许，条目记为不可用并记下检查时间。
  - 确认了测试、等着锁的时候金额锁定，再点一次也只有那一个任务、那一个金额。
  - 确认时金额不够（另一个页面刚调高了价格）：金额解锁，调高以后用新的键入队；结果未知以后原额重发，用的还是原来的键。
  - 等着锁时再点一次“测试”，第一次得到金额不够、价格随后改回，再调高金额测试：只有调高后的那一个任务。
  - 同一把密钥再填一遍：版本不变，测试结果留着；换一把密钥，测试结果作废；存储里没有密钥本身。
  - 结果未知以后重发只得到“不能测试”：条目恢复以后再测，确认框以锁定的金额打开，原样重发，只有一个任务；拿到收据以后，下一次是新的确认。
  - 探测：断网时确认框留着、金额锁定，那一次在后台完成了也不关掉；重发之前条目改了价，恢复后重发仍取回原来那一个，只有一个任务；另一个页面换了密钥，确认时提示重新确认并用新的条目重开；测试中换了密钥，结果作废、状态不变；剩下的预算不够这一次的上限，或今天有费用无上限的调用，没测完、状态与检查时间不变。
  - 保存收不到回应：分区只留提示，不显示旧的开关；重读以后显示服务端保存着的样子，提示看看改动在不在。
  - 旧版原型存下的数据（没有清单、版本与新偏好，本机条目没有地址与适配器）打开模型页，补齐后能保存，原有数据都在。
  - 编辑云端条目：只改名称时密钥与测试结果都保留；留空保留密钥；改地址作废密钥；勾选删除密钥，填了新密钥同时勾选也是删；改了价格或地址，测试结果不再显示；替身条目与不带密钥的 http 条目可以只改价格；给 http 条目加密钥、或把地址改成别的 http 地址，提示要 https。
- 已有原型用例照常：路由渲染、没有死控件、逐个点控件、预算对话框。
- `validation/test_contracts.py`：OpenAPI 的 yaml 与 json 一致；目录检查（两份键与顺序一致、键名合乎规则、值不为空、占位符一致、英文里没有中文）。
- 界面由 T029 第 5 片的前端测试与端到端测试对照原型验收，随那个 PR 审核，不在本合同的验证范围内。R029 的验收在端到端测试里用替身完成：
  - 确认框显示的 `max_cost` 等于请求里的；
  - 取消时没有 `ai_probe` 任务入队；
  - 首次请求已入队而回应丢失，用同一个键重发遇到 503，恢复后取回原来的收据，仍只有一个任务；
  - 保存超时，重读先返回原来的版本、原来的保存随后才提交：界面重发得到 412，重读后显示提交了的设置并提示看看改动在不在；原来的保存没有提交时，重发得到 200；
  - 实例没有主密钥时添加带密钥的云端条目：只发一次 PUT，提示 `key_unavailable`，显示的是原来的设置；
  - 保存超时、原来的保存正等着设置行的锁，重发得到 401 或 429：仍提示不知道保存了没有，恢复以后重读，按读到的版本判；
  - 两个从没保存过的工作区（`revision` 都是 `"1"`）：在一个工作区保存超时，换一个账号登录另一个工作区，不发出原来的 PUT，显示的是新工作区的设置；同一个账号重新登录回到原来的工作区，照常按读到的版本判；
  - 首次探测请求在路上，重发因条目停用得到 422，条目随后启用、原请求才到：再测时原样重发，最终只有一个任务；
  - 替身完成探测，从 `status_url` 读到完成状态。

  端到端测试用测试代码起的服务注册替身，生产入口照旧不注册（ADR-036 第 10 条）。

**影响的文件。**
- 合同：`contracts/openapi.yaml`、`contracts/openapi.json`、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`contracts/i18n/prototype-strings.json`（生成）。
- 原型：`design/web/app.js`、`design/web/app2.js`、`design/seed.js`、`design/app.css`、`design/screenshots/light/w18-settings.png`、`design/screenshots/dark/w18-settings.png`。
- 最小实现：`backend/app/api/ai_settings.py`、`backend/app/api/schemas.py`、`backend/app/precondition.py`、`tests/security/test_ai_settings_api.py`。
- 其他：`validation/test_prototype.py`、`docs/07_API.md`、`docs/12_AI_PROVIDERS_PROMPTS.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

`AISettings` 增加三个只读字段（`host_models`、`daily_spent_unbounded`、`revision`），`AIProvider` 增加一个只读字段（`retired`），`setAISettings` 增加可选的请求头 `If-Match` 与 412 响应，`testAIProvider` 写明已有的 404 响应（条目不存在或不属于本工作区，界面据此判定这个键没有任务），条目的名称、适配器、地址、模型名在模式里写明不含 U+0000（实现本来就拒绝）；不新增接口、表、列、命令、类型、枚举值。

## ADR-043｜T053：生成任务的运行也带任务号｜接受

**背景。** ADR-041 的决定写“只有带任务的调用（M1 里只有探测）进这个索引”。T053 第 2 片的 `backend/app/ai/generate.py` 让任务里的每一次生成都带上这一次尝试的租约经出口发出（`egress.Call.lease`），出口对它与探测一样：第一次判定锁任务行、核对租约，写运行时带上 `job_id`，最后一次判定与结算锁任务行（ADR-036 第 6 条）。所以 M1 里普通生成任务的运行也写 `ai_runs.job_id`，ADR-041 括号里的说法不再准确（第 2 片审核第 4 轮的跟进意见与收口复核的跟进意见）。

**决定。** ADR-041 那句“只有带任务的调用（M1 里只有探测）”按本条理解为：带任务的调用是探测与经 `generate.step` 的生成任务，它们的运行都写 `job_id`，都进 `ai_runs_job`。索引的定义、表、列都不变；不带任务的调用（`job_id` 为空）仍不进这个索引。

**代价。** 生成任务的每条运行多维护一个索引项，与探测相同。

**迁移方式。** 不需要：没有改脚本。

**测试。** 第 2 片的 `tests/security/test_generate.py`：改价与换日重试的用例断言两条运行的 `job_id` 都是这个任务，变异“运行不带 job_id”被它抓到（`reports/evidence/T053/review-2.md`）。

**影响的文件。** `docs/26_ADR.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值、文案键。

## ADR-044｜T002：混合输入怎么拆，回执上的标签，模型补充的标签｜接受

**背景。** T002 的验收：“输入里的 #标签 全部按原样保存；链接之外的文字作为备注完整保留；模型补充的标签单独存放并标注来源；模型不可用时前两项仍然成立；输入“#ai 编程笔记 https://github.com/xxx/xxx”存入后，回执显示 #ai 标签，“编程笔记”存为备注。”现有的合同与实现在这里有五处对不上：

1. 备注是什么，三处说法不同。docs/11 A01 与 `prompts/intent.md`：“链接之外的文字原样作为 `user_note`”（#标签留在备注里）；`validation/reference.py` 的 `parse_intent` 与 `validation/test_reference.py`：备注就是整段原输入（`raw_input == user_note`，链接也在）；T002 的验收与 docs/31 第 3.1 节（链接、`#词`、其余文字三样分开）：例子里的备注是“编程笔记”，#标签不在备注里。实现（`backend/app/links.py` 的 `note_of`）去掉链接、留着 #标签，而且没有任何地方从输入里认出 #标签：标签只来自请求的 `hints.tags`。
2. #标签怎么认没有写清。参考实现的 `(?<![\w/])#([^\s#]+)` 把紧跟的标点算进标签（“#ai，编程”认成“ai，编程”，“(#ai)”认成“ai)”），纯数字（“修复 #123”）也算；标签至多几个、多长没有说。
3. docs/31 第 5 节要回执显示“识别出的标签”，ADR-023 把显式 # 标签的回执显示归 T002，而 `getIngestion` 的 `IngestionItem` 没有标签。原型的回执（`design/web/app.js`）不显示标签；T002 的验收在机器合同一层，排在设计之前。
4. 模型补充的标签：什么时候、凭什么内容、交给哪个模型、结果存在哪里，都没有写。`resource_tags.assignment_source` 已有 `ai`，`confidence` 已有；没有存依据位置的列。
5. `contracts/intent.schema.json` 要模型照抄 `command`（“由确定性解析填写，模型不得改动”），OpenAPI 的 `IngestionRequest.command` 却写明“只用于审计与统计”；网页端又把斜杠命令从文字里拿掉、单独发送，文字里解析不出命令。

**决定。**

1. **拆分规则**（确定性，不调用模型；服务端在存入任务里按这条规则处理 `input_text`，参考实现 `validation/reference.py` 的 `parse_intent` 与之相同；向量 `contracts/vectors/intent_split.json`，人工编写，两份实现逐条通过）：
   - 链接：与现在相同（`links.link_spans`），每条一项。标签只在链接之外找，链接里的 `#`（片段）不是标签。
   - #标签：`#` 在文字开头，或前一个字符不是字母、数字、下划线（Unicode 的 `\w`）、`/`、`&`、`#`；标签是 `#` 之后连续的、不是空白（命令栏的空白集合 `commands.SPACE`，即 Python 的空白加 U+FEFF）也不是 `#` 也不是下面这些标点的字符，遇到链接的开头也停下：`` , ; ! ? ( ) [ ] { } < > " ' ` ``，以及 `，。、；：！？（）【】《》〈〉「」『』“”‘’…`；末尾的 `.` 与 `:` 不算进标签。写下的名称超过 80 个字符的（先看长度，不为更长的一段做规范化），或名称规范化以后（NFKC、casefold）为空、只有数字的（`str.isdigit()`：“#123”“#①”“#❶”多是编号），不是标签，原样留在文字里；末尾不算进标签的 `.`、`:` 也留在文字里（“读完了 #ai.” 的备注是“读完了 .”）。
   - 同一个标签（按 `pipeline.tag_key`：NFKC、去掉首尾空白、casefold）写了几次只算一次，用第一次的写法；最多 20 个不同的标签（`intent.schema.json` 的 `explicit_tags` 上限），之后新出现的标签留在文字里，已算过的标签再出现照样算标签。
   - 备注：去掉链接与标签以后的文字，其余按写下的样子保留（缩进、换行、标点）。只有整段开头与结尾的才连同隔开它们的空白一起去掉：开头的若干个链接或标签（它们之间只有空白，按命令栏的空白集合，含 U+FEFF）连同其后的空格（不换行的空白，`links.GAP`）与一个换行（`str.splitlines` 认的任何一个，`links.BREAKS`：LF、单独的 CR、U+2028 等，CR LF 算一个），结尾的若干个连同其前的空格与一个换行；中间的链接与标签只去掉它本身（`links.without`，`links.note_of` 也改用它）。“#ai 编程笔记 https://github.com/xxx/xxx” 的备注是“编程笔记”。`hints.note` 照旧接在后面（`pipeline.notes_of`）。这条把现在只对一个开头链接、一个结尾链接成立的规则推广到若干个，“https://a https://b 笔记”的备注从“ 笔记”变成“笔记”。
   - 标签按写下的顺序存为这一项资源的用户标签（`assignment_source='user'`），`hints.tags` 接在后面，按同样的键去重；合并进已有资源时照旧合并（`pipeline._merge`、`_tag`）。
   - 备注只属于有链接的项。没有链接的项是文字本身（docs/02 第 2.2 节，存为片段）：整段输入文字，#标签在内，原样是它的内容（`resource_sources.raw_input`，搜索也读它），它的标签照样按上面存，它的备注照旧只是 `hints.note`，不把内容再抄一份进备注。
   - 生成的内容（ADR-039）随附的 `input_text` 也是输入：它的 #标签照样存为用户标签（在 `hints.tags` 之前）；它的链接照旧不拆成项，备注照旧只是 `hints.note`。
2. **回执上的标签。** `IngestionItem` 加一个必有的字段 `tags`（字符串数组，或 null），是这一项的资源的用户标签（`assignment_source='user'`，名称是工作区里这个标签的名称，按 `tags.normalized_name` 的码位排序；合并进已有资源时也有它原来的用户标签，资源建好以后使用者改了标签也照实显示）。这一项还没有资源（排队、处理中、失败、取消）时为 null：标签由存入任务与资源一起写下，界面也只在已存入的行上显示它，所以读状态不为标签去读存入的原始请求（它可能有 2 MiB）。与 `title` 一样只给浏览器会话，调用方是令牌时为 null（ADR-037：令牌背后可能是第三方模型）。OpenAPI 用 `if`/`then` 写明 `resource_id` 为 null 时 `tags` 也为 null（`contracts/examples.json` 有反例），服务端的回应模型同样校验。界面在已存入（succeeded、duplicate）的行上用标签组件显示，每个写作 `#名称`：两份目录各加一个键 `receipt.tag`（“#{name}”）。不加表与列。
3. **模型补充的标签。**
   - 存入任务建好或合并好资源后，在同一个事务里给这次存入排一个 `intent` 任务（docs/16 的任务类型表加上这一行），只在这次存入的每一项都建成或合并进了资源时才排：有一项失败或取消，整段输入里就有路由没有看过的内容（失败的那条链接本该合并进的资源可能是私有的），这次不做建议标签。生成的内容（ADR-039）与没有输入文字的存入也不排。
   - 只有命令栏能完整检查的输入才排：docs/32 的短输入（去掉 PEM 私钥块后不超过 5 行、300 个字符，`contracts/enums.json` 的 `secret_short_max_lines`、`secret_short_max_chars`），原文照写下的样子（空白、换行都算）也不超过 300 个字符（短输入的判定不算空行与两端的空白，模型却要照抄原文），`detect_secret` 在里面找不到任何敏感信号（强、弱都没有），而且其中没有带凭据的链接：带用户信息（`user:pass@`），或者查询、片段里有签名字段（`links.SIGNED`：`sig`、`signature` 等）或密钥类的字段（按密钥规则认的名称：`token`、`access_key`、`api_key` 等），或者是凭据写在路径里的机器人回调地址（docs/33 的提醒通道列的那几家：主机是 `hooks.slack.com`、`api.telegram.org`、`oapi.dingtalk.com`、`qyapi.weixin.qq.com` 的，主机是 `open.feishu.cn`、`open.larksuite.com` 而路径以 `/open-apis/bot/` 开头的，主机是 `discord.com`、`discordapp.com` 而路径以 `/api/webhooks/` 开头的；主机按 `links.openable` 打开以后的样子、去掉末尾表示 DNS 根的点（`hooks.slack.com.` 与 `hooks.slack.com` 是同一个主机）再比，不分大小写）。签名下载链接凭签名就能读，回调地址凭地址就能发消息，`detect_secret` 不把它们当信号（存入照常，docs/33 也要把回调地址加密保存），但不该交给第三方模型。长文只查 PEM 私钥块（docs/32 第 4.3 节），里面的密钥、口令、连接串没有检查过；弱信号（IP、用户名等）不拦存入，但不该交给第三方模型。这样整段原文发给模型之前一定经过了完整的检查，模型要照抄回来的原文与备注也不会长到超出它一次能写的上限。
   - `intent` 任务经 T053 的 `generate.step` 发出，一次调用点名这次存入建成或合并进的全部资源：同一段输入里有几条链接时，私有的那条让整次调用按私有路由（`policy.slot`），不会因为另一条是公开的就把整段输入发往云端。请求体只由 `step` 读出的内容做成：`generate.Request` 增加可选的 `ingestion_id`，`step` 在同一个快照里读这次存入的原请求（`ingestions.raw_payload` 的 `input_text`、`hints.type_hint`、`hints.subtype`），只在请求点名的资源恰好是这次存入建成或合并进的全部资源、而且这次存入没有一项缺资源时读，否则不发（`Skipped`，`save_changed`）：只点名其中公开的一条也读整段输入，就会把私有那条的链接与随附的文字按公开的路由发出去。读到的连同各资源的内容一起交给 prompt 函数；prompt 函数按第 1 条从输入文字算出确定性的字段（`intent.split`；`resource_urls` 是各条链接按存入打开它的样子，即 `links.openable`，git@host:path 读作 https 地址，再经 `links.canonical_url` 规范化、去重，不是 http(s) 地址的、或不是 RFC 3986 的绝对 URI 的（`links.absolute_uri`，比如紧跟竖线的链接，主机里带了 `|`）不列，即 `intent.urls`，向量里也有），类型提示取原请求里的，与原输入、语言一起交给模型（`prompts/intent.md`）。
   - `command` 不读也不发（背景第 5 条）：OpenAPI 对调用方说命令只用于审计与统计，这个承诺在前；发给模型的 `command` 总是 null（`intent.schema.json` 允许 null），模型照抄 null。
   - 语言按存入者：存入者偏好里的 `ai_output_locale`（`user_settings`，按工作区与使用者两个键），没有设时是工作区 AI 设置的 `output_locale`（`ai_settings`），都没有设时是存入者的界面语言（`users.locale`）；docs/37 第 5 节。
   - 模型的输出必须通过 `contracts/intent.schema.json`，`raw_input`、`explicit_tags`、`user_note`、`resource_urls`、`command`、`type_hint`、`subtype`、`output_locale` 必须与服务端给的完全相同，每个建议标签的依据位置在原输入之内（`0 <= evidence_start < evidence_end <= len(raw_input)`）；不符合就再请一次，仍不符合就整体丢弃（docs/12 第 6 节），不做宽松解析：任务以 `invalid_output` 结束为失败、不再重试，再记一条不带内容的 warning。每次调用的输出是否通过校验（docs/12 第 7 节）记在那次调用的 `ai_runs.result` 里（`output_valid`，true 或 false，任务读完回应就写，通过的那次与存标签在同一个事务里写）；`ai_runs` 不加列。模型没有给出可读的回应（连不上、超时、非 2xx、回应缺它这一类调用必有的部分）时，任务在重试次数内稍后重试；其余拒绝（预算、策略等）任务失败，原因照录。
   - 建议标签的名称有控制字符或代理码位（数据库存不下），或者规范化以后为空的，整份输出不合格（同上，再请一次）。同键的几个建议只取第一个（它的写法与 `confidence`），其余不存。
   - 通过的建议标签存为这次存入的每条资源的 AI 标签（`assignment_source='ai'`，`confidence` 原样），与这条资源的用户标签同键的不存；依据位置只用来核对，不存（没有这一列）。`scope` 与 `needs_confirmation` 在 M1 不改变什么：备注照旧附在每一项上（docs/31 第 3.1 节），批量存入时问使用者备注属于哪一条归批量存入（T003）。
   - 模型不可用（没有条目、AI 关闭、内容不许、条目连不上、输出被丢弃）只是没有建议标签：第 1 条的标签与备注由存入任务在这之前写好，不等 `intent` 任务。连接器条目让任务等待（`waiting_connector`），归 T052。
   - 已有标签的列表（`prompts/intent.md` 的“已有标签”）M1 不给模型：工作区的标签名可能来自私有资源，按这次存入的路由给出哪些标签要另定，记为已知边界。
4. **评测。** 显式标签保存率（必须 100%）在开发期用合成用例在真实的存入管线上计算并记录（T002 的证据）；误识别率、遗漏原备注率等要真实模型的指标归 G5（要人签名的计费授权，没有就记 NOT_RUN），发布评测集按 ADR-025 由人提供（T099）。

**代价。** 回执在资源建成之前不显示标签。中间的链接与标签去掉后可能留下两个相邻的空格（“看看 #rust 的文章”的备注是“看看  的文章”），这是“其余按写下的样子保留”的代价，与现在中间的链接相同。纯数字的 `#123` 不再能当标签用。多一种任务，每次带输入文字的存入在有可用模型时多一次模型调用（输出不合格时两次）。命令不交给模型；长文、带敏感信号的输入没有建议标签。别的把凭据写在路径里的链接（不在上面那几家里的回调地址、网盘的分享链接等）认不出来，与 `detect_secret` 认不出的密钥一样随原文交给模型，记为已知边界。

**迁移方式。** 不涉及数据：已经存下的备注与标签不重算。

**测试。** `validation/test_reference.py`：`parse_intent` 逐条通过 `intent_split.json`，输出通过 `intent.schema.json`；后端的单元测试逐条通过同一份向量；`getIngestion` 的 `tags` 用 OpenAPI 校验回应（浏览器会话有、令牌为 null）。存入任务按规则存标签与备注、回执显示标签、`intent` 任务的路由与丢弃，由 T002 的实现分片验收。

**影响的文件。** `contracts/openapi.yaml`、`contracts/openapi.json`、`contracts/examples.json`（`IngestionItem` 的正例与反例）、`contracts/requirements.json`（R002 加上 `getIngestion` 与向量）、`contracts/vectors/intent_split.json`（新，含 `resource_urls`）、`validation/test_drift.py`（向量文件数 9 → 10）、`README.md`、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`validation/reference.py`、`validation/requirements.txt`（参考实现直接用 `idna`，按已装的版本固定）、`validation/test_reference.py`、`prompts/intent.md`、`docs/11_ALGORITHMS.md`、`docs/16_BACKEND_JOBS.md`、`docs/31_COMMAND_BAR.md`、`docs/07_API.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`；最小实现（第 1、2 条）：`backend/app/intent.py`（新）、`backend/app/links.py`、`backend/app/pipeline.py`、`backend/app/api/ingestions.py`、`backend/app/api/schemas.py` 与它们的测试。回执的界面与第 3 条的 `intent` 任务由 T002 的实现分片做。新增一个接口字段（`IngestionItem.tags`）、一个文案键、一个任务类型（`intent`，`jobs.type` 是文本，不改库）；不新增表、列、命令、枚举值。

## ADR-047｜T006 第一片：公网抓取器的规则与测试端点｜接受

**背景。** T006 的第一步要求抓取经过地址校验与出口限制（docs/17 第 2 节）。模型出口（ADR-028 第 6 条，`backend/app/ai/outbound.py`）只发 POST、不跟随重定向、回复至多 8 MiB，不能直接拿来抓网页与图片：抓取要 GET、跟随至多 5 次重定向、网页解压后与单张图片都至多 10 MiB（docs/09 第 5 节）。docs/17 写了“默认端口 80/443”“拒绝 IP 混淆”，没有写什么算混淆、别的端口怎么办；docs/21 说配置键由实现它们的任务加入。编号说明：ADR-045 与 ADR-046 已被等人决定的 PR #112、#113 与 #110 占用，这里取 047，留下的空号不影响 `check_contract_adr`（只要求格式、不重号、只追加）。

**决定。**

1. **一个抓取器。** 网页与图片（以后的 favicon、PDF 外链也一样）只经 `backend/app/fetch.py` 的 `fetch` 抓取。它沿用模型出口的名称解析、公网判定（`outbound.is_public`）与连接方式：每一跳只解析一次，解析出的地址全部是公网才连接，连接只去这些地址（按解析结果原样，不再解析），TLS 按名称验证证书，不用环境变量里的代理。抓取的名称解析用自己的线程池，慢的网址不占模型调用的解析线程。
2. **地址规则。** 只收 `http`、`https`，端口只能是协议的默认端口（80、443）。拒绝：用户信息、ASCII 控制字符、反斜杠（浏览器把它读成斜杠，`urlsplit` 不会，两者会读出不同的主机）、IPv6 区域，以及解析或转换时出错的地址（例如任何位置、片段也算，有没有 UTF-8 编码的孤立代理项）。主机名按浏览器的规则转成 ASCII（`backend/app/links.py` 的 `reached_host`）。`localhost` 与 `*.localhost`（不分大小写、带不带结尾点）按名称拒绝，不去解析。“IP 混淆”指以数字结尾的主机没有写成四段十进制的 IPv4 地址：`0x7f.1`、`2130706433`、`127.1`、`0177.0.0.1`、带结尾点的 `127.0.0.1.`、全角数字，一律拒绝，不换算后再判定；以数字结尾却不是 IPv4 地址的（`example.123`）也拒绝。
3. **请求。** GET，固定的 `User-Agent`（`techvault-fetch/1`）与 `Accept-Encoding: gzip`，不带 Cookie 与任何凭据，`Connection: close`。301、302、303、307、308 至多跟随 5 次，每一跳都按第 1、2 条重新判定；第 6 次重定向不再跟随，整次失败。Location 必须恰好一个（可以为空：空引用就是当前地址），按 UTF-8 读，先按第 2 条查控制字符与反斜杠，再按 RFC 3986 第 5.2 节补全成绝对地址：保留空的路径段（`images//cover.png`），Location 没有路径时沿用当前地址的路径原样（点段也留着），只有合并出来的或 Location 自己给出的路径去掉点段；Location 没有片段时沿用当前地址的片段（RFC 9110 第 10.2.2 节）；补全后的地址按第 1、2 条判定。重定向回复的正文也按第 4 条在同一个时限与上限内读完再丢掉，头部、分帧、截断、尾部字段有一样不合格即失败、不跟随。显式的空查询（结尾的 `?`）原样发出。
4. **回复。** 只收 2xx（1xx 跳过；204 没有正文）。收到的每个状态行（临时回复的也算）由抓取器自己读，必须是 RFC 9112 第 4 节的写法：`HTTP/1.` 加一位数字的版本、100 起的三位数字状态码、可选的原因短语，连行尾至多 64 KiB，否则 `bad_framing`（标准库按 `int()` 读，会把 `0200`、`+200` 当成 200；它自己拒绝的 `099`、`20`、`abc`、没有版本或过长的行，在标准库里会成为连接失败）；状态行在连接结束处截断算截断，一个字节都没收到算连接失败。最终回复的 Content-Type 的参数标准库读不了时（RFC 2231 续段编号超过 4300 位、字符集名里有 NUL；multipart 类型在读头部时就出错）整次 `bad_framing`，头部同时在连接结束处截断的算截断；临时回复的头部只查字段行语法与分帧字段，不按 MIME 读，其中的 Content-Type 不影响结果。头部按原始字节逐行检查（1xx 临时回复的头部也查，每个头部块查完即丢，只留正在读的一块）：每一行都必须是字段名（token）、冒号、由制表符、空格、可见字符与非 ASCII 字节组成的值，以 CRLF 或 LF 结束；没有冒号的行、续行（obs-fold）、孤立的 CR 都使整次失败（标准库的解析器会把它后面的字段吞掉或读错）。分块之后的尾部字段按同样的规则检查，至多 100 行。正文不按内容类型另判，multipart 与 message/rfc822 的正文照常取。正文的边界按 RFC 9112 第 6 节读全部的分帧头：Transfer-Encoding 只能出现在状态行写明 HTTP/1.1 的回复里（别的版本带它，1xx 临时回复与 204 也算，都是分帧错误，RFC 9112 第 6.1 节；标准库把 HTTP/1.2 也当 1.1，这里按收到的版本原样判定），只能恰好是 chunked，且不能同时有 Content-Length（分帧字段在每个头部块里按原始字段行逐个查，第一个不合格或两种字段都已出现即止，不留整块的值；临时回复与没有正文的回复也一样，见下文的长度规则）；分块的大小行只能是十六进制数字（前导零不计入位数）、RFC 9112 第 7.1.1 节语法的扩展（`;名称`，或 `;名称=` 加 token 或带引号的字符串，空白只能在分号与等号两侧）与 CRLF，一次扫描匹配完（不回溯：总时限只能关连接，停不了进行中的匹配），每块数据后面必须是 CRLF；Content-Length 的各个值必须只由数字组成、数值一致（超过上限的位数不再换算，直接超限）；两者都没有时正文读到连接结束为止（HTTP/1.1 允许），被总时限截断的除外，经 TLS 时还要以 close_notify 结束，只关 TCP 连接算截断；别的（两个不同的长度、chunked 前面还有别的编码）都失败。内容编码只认 identity 与 gzip（含 RFC 9110 要求当作 gzip 的旧名 x-gzip，可以有多个成员，至少要有一个完整的成员），别的整次失败。收到的字节与解压后的字节各至多 10 MiB，每次只取已经到达的字节、随取随解压，收到或解压出超出的第一个字节就停、整次失败，不等对方关连接，也不把截断的正文当成完整的；Content-Length 声明的字节没到齐、分块在中途或尾部被截断、头部在连接结束处截断、gzip 没有结束，都失败。一个总时限覆盖每一跳的解析、连接与读取，重定向不重新计时。
5. **结果与失败。** 成功给出最终地址、状态码、媒体类型（小写，没有或不合法时为空）、字符集与解压后的正文。失败分两类，各带固定的原因码：`Refused`（地址不在允许范围，没有向它发出任何请求：`bad_url`、`bad_scheme`、`credentials`、`obfuscated_address`、`port_not_allowed`、`address_not_allowed`）与 `Failed`（发出了或连不上、没有可用的回复：`unresolvable`、`connection_failed`、`certificate_invalid`、`timed_out`、`http_status`（带状态码）、`bad_redirect`、`too_many_redirects`、`too_large`、`bad_framing`、`incomplete_reply`、`bad_encoding`、`unsupported_encoding`）。原因码到接口错误码与补救（重试、只留链接）的对应由抓取任务那一片定。
6. **测试端点。** `app_config.json` 增加可选的 `fetch_test_allow`，抓取器可以连接的非公网测试站点，每条写 `ip` 与 `port`，精确到那一个端点，端口规则对它同样放宽；只给开发与测试用，生产环境保持为空（默认）。它与 `egress_test_allow` 分开：模型出口的记录端点不放行抓取，抓取的测试站点也不放行模型调用。
7. **生产里的出口代理不在本片。** docs/21 第 2 节的部署形态是 worker 只在内部网络、抓取只经出口代理（模板里的 `TECHVAULT_EGRESS_PROXY`），代理在解析之后再校验一次地址。本片的抓取器直连，只在开发与测试里用；经代理出站（向代理发 CONNECT 到第 1 条核验过的地址与端口，隧道里照常按名称验证证书，代理再校验一次，两层都要过）由把抓取接进 worker 的那一片做，在那之前抓取不接进 worker。模型出口同样直连，是 T029 记下的发布前跟进，不在本片。

**代价。** 端口不是 80、443 的网页存不进来；以数字结尾的主机名一律拒绝；分帧有歧义的回复（两个不同的长度、Transfer-Encoding 与 Content-Length 并存）一律失败；只发 br、deflate 等编码的站点抓取失败（请求只声明了 gzip，守规矩的服务器不会发别的）。没有长度、靠关闭连接结束的正文，被对方提前正常关闭时分辨不出截断，与浏览器一样当作完整。

**验收。** `tests/security/test_fetch.py` 用本机受控站点（按原始字节回复）验收：正常抓取与请求头（按第 3 条写出的字面值核对 User-Agent 与 `Connection: close`）；路径与查询的转义；多成员 gzip；重定向 5 次成功、第 6 次失败且只发出 6 个请求；重定向到未列出的地址、带凭据、换算后的回环、别的端口都拒绝，被重定向的站点收到零次，列出后收到一次（阳性对照）；Location 里的制表符、反斜杠（含藏在会随点段去掉的路径段里的，`/\t/../ab`）、不配对的方括号与 localhost 在补全之前拒绝，不发下一跳、不解析，普通的重定向到同一站点能抓到；第 2 条的每种写法（含 localhost 与孤立代理项）都在解析与发出任何请求之前拒绝，同一站点用普通写法能抓到；私网与回环地址、多个解析结果里有一个不允许都拒绝；链路本地地址（169.254.169.254）列进测试名单也拒绝、不连接（对照：名单里别的地址照常连接）；同端口、不同地址的两个站点，抓取器只到 `fetch_test_allow` 里的、模型出口只到 `egress_test_allow` 里的，各有阳性对照；解析一次、连接绑定校验过的地址（换绑的第二个地址收到零次）；重定向到同一个名称时重新解析，第二次解析换到名单之外的地址即拒绝，两个地址都收不到第二跳（对照：不换绑时跟到第二个路径）；公网地址在默认配置下走到连接、别的端口不走到；各种上限与截断（含解压炸弹、超大分块、分块中途截断、没有一个 gzip 成员、超过 4300 位的长度），分帧有歧义或不合语法的回复（大小行写成 0x5、+5、5_0，扩展只有分号或引号不闭合，数据后面不是 CRLF，没有冒号的头部行、孤立的 CR 或续行藏住了长度，尾部字段不合语法、超过 100 行或没有结束）失败，一致的重复长度（含前导零）、带扩展（含带引号与空白的）的分块、前导零超过 8 位的大小行、尾部字段、空的 gzip 成员、204、multipart 与 message/rfc822 的正文能取到；重定向回复的长度冲突、Transfer-Encoding 与 Content-Length 并存、编码不只是 chunked、正文截断（按长度或在分块中途）、尾部字段不合语法都失败，下一跳收到零次，完整的重定向照常跟随（对照）；相对的 Location 按 RFC 3986 补全（保留空的路径段、沿用片段，Location 自己的片段优先；只改查询或片段时路径原样，含点段），补全函数逐条通过 RFC 3986 第 5.4 节的 42 个例子；显式的空查询原样发出，与没有查询的地址到不同的路由（直接抓取与重定向都是）；HTTP/1.0 与 HTTP/1.2 的回复、HTTP/1.0 的 204 与临时回复带 Transfer-Encoding，HTTP/1.1 的 204 与临时回复里 Transfer-Encoding 与 Content-Length 并存、两个不同的长度、编码不是 chunked、两个都写 chunked 的 Transfer-Encoding 字段、长度不是数字，临时回复在结束空行之前断开（截断，不是连接失败），状态码 `0200`、`+200`、`0103`、`20`、`abc`、`099`、临时回复的 `10`、没有 HTTP 版本或版本是 `HTTP/2.0` 的状态行、连行尾超过 64 KiB 的状态行（恰好 65537 字节的，或没有行尾的；恰好 65536 字节的能取到），重定向的 `0302`、`30`、`3o2`（下一跳收到零次；没有原因短语的 `302` 照常跟随），大小行在 CRLF 前有空白而没有扩展，都失败；空的 Location 重新请求当前地址（查询保留、片段沿用），一直为空时以重定向过多结束，没有或有两个 Location 仍是坏重定向；去点段与大小行一样按同一台机器上的耗时比验证线性；HTTP/1.0 带长度的回复能取到；连续 200 个各 50 行的临时回复之后的 200 能取到，读取中留着的行从不超过一个头部块，临时回复的头部不合语法即失败；大小行的匹配时间随行长线性增长（同一台机器上 4 倍长的行不到 8 倍时间，平方增长约 16 倍）；恰好 10 MiB 的正文能取到；超出上限一个字节（直接发送或解压出来）而对方不关连接时立刻以超限结束；经 TLS 没有长度的正文只关 TCP 时算截断、以 close_notify 结束时能取到；1xx 跳过；逐字节拖延的回复在总时限结束；每跳都短于时限、合计超过时限的重定向链在同一个时限结束；TLS 按名称验证；状态行在连接结束处截断（含截在状态码中间）是 `incomplete_reply`，一个字节都没有是 `connection_failed`；参数读不了（RFC 2231 续段编号超过 4300 位、字符集名里的 `%00`）时 text/html 与 multipart/related 都是 `bad_framing`，同时截断的是 `incomplete_reply`，临时回复里同样的 Content-Type 不影响结果、参数可读时照常取到字符集（对照）；404 的头部在连接结束处截断也是 `incomplete_reply`；两种分帧字段都出现以后，后面的字段不再读；一百行各 64 KiB 的长度字段查完，内存峰值不到 16 MiB（原来约 90 MiB）。变更测试：去掉第 2 至 4 条的每一项检查，都有测试失败。

**影响的文件。** `backend/app/fetch.py`（新）、`backend/app/config.py`（`fetch_test_allow`）、`backend/app/ai/outbound.py`（抓取用的解析线程池）、`tests/security/test_fetch.py`（新）、`docs/21_DEPLOYMENT.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值；T006 的对象存储、抓取任务与图片在后面的分片做，要改合同时另写 ADR。

## ADR-048｜T006 第二片：本机对象存储｜接受

**背景。** T006 的第二步要求原件按内容哈希存对象存储。docs/04 说对象存储是本机磁盘，部署模板给 api 与 worker 挂了同一个卷（`ops/compose.production.template.yaml` 的 `objects`，挂在 `/var/lib/techvault/objects`），docs/21 说 `app_config.json` 的“对象存储路径”由实现它的任务加入；`artifacts` 表有 `object_key`、`sha256`、`size_bytes`、`state` 与 `UNIQUE(workspace_id, object_key)`，但没有写键的格式、相同的内容是否共用一份、文件怎样写才不会半截、读取时怎样核对。

**决定。**

1. **位置。** `app_config.json` 增加可选的 `object_store_path`：绝对路径的目录，由部署创建，属主是程序的用户（10001），权限 0700，放在单独的卷上（模板里是 `/var/lib/techvault/objects`）。没有这个键时什么都存不了；目录不存在时也不代为创建，存入失败。
2. **键。** `<workspace_id>/<SHA-256 的前两位>/<SHA-256>`，同时是 `artifacts.object_key`。同一个工作区里相同的字节只存一份、是同一行；不同工作区各存一份，不共用文件：删除一个工作区的内容不碰别的工作区，也不能借此探知别的工作区存过什么。
3. **写入**（`backend/app/storage.py` 的 `put`，在调用方的事务里，包在自己的保存点里：失败时本次的改动都撤掉、保存点也释放（调用方同名的保存点不被它遮住），调用方接着提交也不会留下没有文件的行）。先插入这一行或锁住已有的行（连同本工作区里哈希相同、键写成别样的行；插入因冲突没做、而冲突的行在锁住之前被移走时重试，至多三次），再写文件：根目录以下的每一级目录都从上一级的描述符打开、不跟随链接（工作区或分片目录被换成链接时，这个工作区存不进也读不出，存储之外的东西一样不读、不写、不建、不改）；写到分片目录里的临时文件（0600），落盘，读回来核对哈希（docs/06 第 4 节，对不上即失败、不改名），改名到位，再让分片、工作区与根三级目录落盘，`put` 返回时文件与通向它的目录项都已落盘，崩溃只会留下没有文件或完整的文件。键的位置上的东西先经不打开它的 `O_PATH` 描述符看类型，只有普通文件才经同一个描述符打开（链接、FIFO、套接字、设备都不打开）。已有文件只有是普通文件、权限 0600、没有别的硬链接、字节数与哈希都对得上时才保留，保留时也让它落盘（恢复或复制进来的文件可能还只在页缓存里；落盘失败则存入失败），读不回来（EIO）的也替换，否则（字节变了、权限不是 0600（含属主自己都读不了的）、与别的工作区共用一个 inode、是链接、FIFO 或套接字）用新文件替换，不跟随、不等待；键的位置是目录时不替换，存入失败。目录 0700，不是的（含属主自己都进不去的）改回 0700：经不需要目录权限的 `O_PATH` 描述符改权限，再经同一个描述符打开，改的与打开的是同一个目录。相同的内容再次存入时，已删除或暂存的行恢复为 available（`deleted_at` 清空），媒体类型与文件名保留第一次的；本工作区里哈希相同的行只要有一行被隔离（quarantined，键写成别样的也算），就拒绝、不写文件；同一内容另有键写成别样的行（只会来自写错的恢复），或键的位置上的行的哈希或字节数与内容不符，都报损坏、不新建第二行：键由工作区与哈希唯一确定，存储不猜哪一行对，由运维按规范键改正。
4. **读取**（`read`）。只读本工作区里（行级安全，另加显式条件）状态为 available 的行；行里的键必须正是本工作区与哈希给出的那个（恢复进来的数据里写成别的工作区或别的路径的，即使那里的字节对得上也算损坏）；目录与文件都不跟随链接，不是普通文件（目录、FIFO）的算损坏、不读；文件的大小先与行比对，不一致即损坏、不读，再分块读取核对哈希，不把变了的字节当原件。
5. **回收不在本片。** 调用方的事务回滚后会留下没有行的文件；它们与已删除行的文件由以后的回收任务按 docs/06 的活引用规则清理。回收删除文件之前要先锁住那一行并重新确认它仍是删除状态：第 3 条在写文件之前就锁住了行，所以回收不会删掉正在被恢复的文件。

**代价。** 同一工作区里相同的字节只有一行，后来存入时给的媒体类型与文件名不生效（要按每次上传记文件名的，由 T003 另外记）；不跨工作区去重，同样的内容会占多份空间；回收做出来之前，回滚留下的文件占着空间。按哈希找同一内容的行没有专门的索引，走以 `workspace_id` 开头的唯一索引取出本工作区的行再过滤：实测一万行的工作区每次存入多约 1 毫秒（本机 PostgreSQL 17，`EXPLAIN ANALYZE` 1.16 毫秒），比每次存入的四次落盘小得多；将来需要时按改合同流程加 `(workspace_id, sha256)` 索引。

**验收。** `tests/integration/test_storage.py` 以运行角色（行级安全生效）验收：存入后文件在键的位置、权限 0600 与 0700、没有留下临时文件，读回的字节与行一致；同一内容再存是同一行；两个工作区各存一份（两个文件，inode 不同、各只有一个链接），互相读不到（显式给出对方的工作区也不行），自己的能读（阳性对照）；磁盘上的字节被改、变长、变空、文件丢失时读取报损坏，再存一次就修好；键的位置被换成链接时读取报损坏，存入用文件替换链接、不碰链接指向的文件；工作区或分片目录被换成链接时读取报损坏、存入失败，链接指向的目录里的内容与权限都不变，换回真目录后能存能读（阳性对照）；行里的键写成别的工作区的、绝对路径或带 `..` 时读取报损坏；存入失败后调用方接着提交，事务里不留行；与别的工作区共用 inode 或权限是 0644 的文件被替换成自己的 0600 文件，对方的文件不变，0755 的目录改回 0700；umask 为 0777 时首次存入的文件与目录仍是 0600 与 0700，属主自己都进不去的 0300 目录与读不了的 0200 文件再存时修好（对照：改权限后本进程确实读不了目录）；键的位置是 FIFO 时读取立即报损坏、存入立即替换，不等待；键的位置是目录时读取报损坏、存入失败，反复 20 次不泄漏描述符，目录里的东西不变；键的位置是 Unix 套接字时读取报损坏、存入替换成文件；行的字节数大于文件（含 bigint 的最大值）或小于文件时读取报损坏，且对那个文件一次读取都没有（对照：大小改回来后能读）；临时文件落盘后字节被改（同样长度）时存入失败，键的位置与分片目录里都不留文件，调用方接着提交也不留行；键上被别的内容的行占着、这一行在插入与锁之间被移到自己的键上时，存入照常成功，两行各在自己的键上、都能读；首次存入让文件、分片、工作区与根目录都落盘，再次存入先让已有文件、再按分片、工作区、根的顺序让目录落盘，已有文件落盘失败时存入失败、不留行（记录落盘调用，断电无法在测试里模拟）；调用方有同名的保存点时，存入失败以后回滚到它仍能撤掉调用方自己的写入；删除与暂存状态的行再存恢复为 available、`deleted_at` 清空、能读；大小与权限都对、读取时 EIO 的已有文件被再次存入替换成新的 inode；隔离的内容拒绝且不写文件，隔离的行的键被写成别样时仍拒绝、不新增行；可用、删除、暂存的行键被写成别样时存入报损坏、不新增行；键的位置上的行哈希或字节数被改过时存入报损坏；没有配置或根目录不存在时存入失败、事务里不留行、不代建目录；八个并发的相同存入只得一行；恢复一条已删除、文件已被回收的行时，存入在第一次碰磁盘之前就锁住了这一行，直到事务结束另一个事务都锁不住，结束之后能锁住（阳性对照）。

**影响的文件。** `backend/app/storage.py`（新）、`backend/app/config.py`（`object_store_path`）、`tests/integration/test_storage.py`（新）、`docs/21_DEPLOYMENT.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值；抓取任务怎样用它、图片与回收在后面的分片做。

## ADR-049｜T006 第三片：抓取经出口代理｜接受

**背景。** ADR-047 第 7 条：“本片的抓取器直连，只在开发与测试里用；经代理出站（向代理发 CONNECT 到第 1 条核验过的地址与端口，隧道里照常按名称验证证书，代理再校验一次，两层都要过）由把抓取接进 worker 的那一片做，在那之前抓取不接进 worker。”docs/21 第 2 节的部署形态里 worker 只在内部网络、抓取只经出口代理。部署模板给 worker 写了环境变量 `TECHVAULT_EGRESS_PROXY`（`http://egress:3128`），程序没有读它；程序的配置都来自 `app_config.json`（docs/21 第 4 节）。抓取任务接进 worker 之前先把这一层做好，作为单独的一片审核。

**决定。**

1. **配置。** `app_config.json` 增加可选的 `egress_proxy`：`host`（主机名或 IP 地址，不带方括号、区域（`%` 及其后）、协议与端口；主机名的标签按 RFC 1123，另允许 Compose 服务名里的下划线与表示绝对名称的结尾点）与 `port`。设了它，抓取的每一跳都经它出站；没设时直连，只在开发与测试里这样用（生产的 worker 没有别的出路）。代理自己的地址不按公网规则判定，它在部署的内部网络上，由部署给出。模板里的环境变量程序不读：部署时把同一地址写进 `app_config.json`，模板由 T036 整理。
2. **隧道。** 每一跳先照 ADR-047 第 1、2 条解析与核验目标的地址（核验不过的，代理一次都不连）。之后按核验过的地址依次：解析代理的名称（每个地址都重新解析，换了地址的代理容器照样找得到；同一个时限），连上代理，发 `CONNECT <地址>:<端口> HTTP/1.1` 与同样的 `Host`（IPv6 地址加方括号）；http 与 https 都这样走，所以代理要放行到 80 与 443 两个端口的 CONNECT。写的是核验过的地址，不是主机名：代理连到的就是抓取器核验过的那个地址，不自己解析；代理再按它自己的规则校验一次。代理的回复按字节读到空行为止，隧道里的字节不会被当成回复读掉，连空行至多 64 KiB（65536 字节）；状态行与字段行按 ADR-047 第 4 条的写法查。2xx 表示隧道已通（RFC 9110 第 9.3.6 节，其中的 Content-Length、Transfer-Encoding 不理会）。别的状态（包括代理按自己的规则拒绝时的 403、1xx 临时回复）、不合写法、超长、在空行之前断开，都算这个地址连不上，换下一个核验过的地址，重开一条到代理的连接；都连不上是 `connection_failed`，总时限到了是 `timed_out`。代理连不上、名称解析不出也是 `connection_failed`。
3. **隧道通了以后与直连相同。** https 在隧道里按名称做 TLS 握手、验证证书（`certificate_invalid`）；请求、回复、重定向、上限、截断与总时限都照 ADR-047。重定向的下一跳重新解析、核验，再单独开隧道。
4. **不在本片。** 代理本身（镜像、它的地址规则、只放行到 80 与 443 的 CONNECT）由 T036 部署；模型出口仍直连（T029 记下的发布前跟进）；抓取任务接进 worker 是下一片。

**代价。** 每个地址开一条到代理的新连接，不复用；代理的回复逐字节读，回复很小，代价可以不计；代理的 1xx 临时回复不支持（算连不上）；到代理的连接是明文 HTTP，代理只在部署的内部网络上。

**验收。** `tests/security/test_fetch_proxy.py` 用本机受控的 CONNECT 代理验收（代理记下每个 CONNECT 的原样，连同结束的空行，按测试写的字节回复、结束自己这一端并记下抓取器此后还发来的字节，或回复之后转发，只转发到回环地址）：经代理抓取时（配置按部署的方式从带 `egress_proxy` 的文件加载）CONNECT 写的是核验过的地址、不是名称，站点收到的 Host 仍是名称，站点的名称只解析一次（第二次解析会得到另一个地址）；没设代理时直连，代理收到零次，部署模板的 `TECHVAULT_EGRESS_PROXY` 与常见的代理环境变量都指向一个会回答的代理时也一样（按部署的方式从没有这个键的配置文件加载，http 与 https 各一次，每条连接都到站点）；隧道里的 TLS 按名称验证（同一站点换个名称是 `certificate_invalid`）；重定向的每一跳各开一条隧道，被拒绝的那一跳（未列出的回环站点）代理与站点都收不到；抓取器拒绝的地址与协议连到代理的连接一条都没有（在抓取器一侧连接时当场记下，不靠代理的线程；对照：允许后恰好一条、经代理取到）；403、502、301、1xx、`0200`、`HTTP/2.0`、没有冒号的行、续行、在空行之前断开、一个字节都没有、超过 64 KiB 的状态行或字段行（连空行恰好 65537 字节的也算），都是 `connection_failed`，抓取器在这些回复之后一个字节都没再发、站点收到零次（对照：同一代理开通隧道后取到）；204、带 Content-Length 与 Transfer-Encoding 的 200、只用 LF 且没有原因短语的 `HTTP/1.0 200`、连空行恰好 65536 字节的回复都开通隧道；IPv6 地址在 CONNECT 里加方括号；代理的回复与站点的回复在同一次写入里到达时，站点的回复不被读掉；第一个地址代理连不上（502）、或代理在回复的空行之前重置连接时，换第二个地址取到（站点只在回环地址上监听）；代理的名称每个地址重新解析（第一次解析到的代理回 502，第二次解析到另一个代理，经它取到）；代理的端口没有在听、代理的名称解析不出时 `connection_failed`，代理的名称解析超过总时限时 `timed_out`，在解析返回之前就结束，代理名称的解析与站点名称的解析用同一个截止时刻，都在抓取自己的解析线程池里（不占模型出口的），站点都收到零次；代理逐字节拖延回复时在总时限结束；`host` 接受主机名（含下划线与结尾点）、IPv4 与 IPv6 地址，拒绝空串、单独的点、连续的点、带协议或端口、带方括号、空格、首尾连字符、超过 63 个字符的标签、非 ASCII 字符与带区域的 IPv6 地址（区域里有空格、非 ASCII 字符的也算）。变更测试：去掉第 2 条的每一项检查，都有测试失败。

**影响的文件。** `backend/app/fetch.py`、`backend/app/config.py`（`egress_proxy`）、`tests/security/test_fetch_proxy.py`（新）、`docs/21_DEPLOYMENT.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-050｜T006 第四片：抓取任务把文章链接的网页存成原件｜接受

**背景。** ADR-047 第 7 条与 ADR-049 第 4 条把“抓取接进 worker”留给这一片。docs/09 第 1 节的慢路径是 INTENT → FETCH → EXTRACT …；第 2 节有任务、项与资源三个状态机（“仅 URL 而受限正文需要补抓为 needs_action”）；第 3 节：去重键是阶段、项、输入哈希与管线版本，HTTP 暂时错误最多 3 次、指数退避、尊重 Retry-After，403、401 不无限重试；第 6 节：`FETCH_BLOCKED` 是“链接已保存，暂时无法读取正文”。docs/05 第 1 节：Fetch 的输出是 raw artifact 与响应元信息；docs/10 第 1 节：Raw 层是原 URL、响应元信息、原文件或捕获的 HTML、捕获时间、内容哈希，不可变。合同里没有放响应元信息的列：`artifacts` 只有媒体类型，`resources` 只有 `source_artifact_id`，任务载荷只放引用（T019）。ADR-040 第 1 条：M2 分阶段提交以后撤销怎样回退，由 T006、T007 按它的不变式实现；它的代价一节：哪个阶段会进入 `blocked`，由加入那个阶段的任务同时补上它在回执里的显示。ADR-047 第 5 条：抓取的原因码到补救的对应由抓取任务那一片定。

**决定。**

1. **哪些项抓取，项与存入的状态。** 存入任务为一项新建文章（类型 article、有链接、不是生成内容）时，在这一项的保存点里排一个 `fetch` 任务；请求只要网址（`options.fetch_content` 是 `false`，或 `options.archive_policy` 是 `link_only`，R039）时不排，即使 `type_hint` 说是文章。载荷是 `resource_id` 与 `item_id`（只放引用），任务行也带 `ingestion_id` 与 `item_id`，去重键 `fetch:<item_id>:<这一项的链接原文的 SHA-256>:<抓取版本>`（docs/09 第 3 节：阶段、项、输入哈希、管线版本），至多 3 次。这一项留在 `processing`，由抓取任务结束它。合并进已有资源的项（T011）不抓取，照旧是 `duplicate`；别的类型不抓取（仓库归 T060，网址归 T039，视频按 D09 只存元数据）。存入的状态按各项计算：还有 `queued`、`processing` 的项时是 `processing`；否则全部 `succeeded` 或 `duplicate` 时 `completed`，全部 `failed` 时 `failed`，其余（含 `needs_action`）`partial`。资源在抓取期间与抓到以后都是 `partial`：正文版本由 T007 建。
2. **一次尝试。** 先读资源：已删除、已有原件、不再是文章，或存入已撤销时不抓取，这一项结束为 `succeeded`（资源是这次存入建的，链接在）。否则先在自己的短事务里把本月的 `usage_counters`（`fetch_requests`）加一，失败与重试的尝试也算，记在发出请求之前、不随结果回滚；计数可能要等别的事务，所以同一事务在计数之后锁存入记录（管理员重试的抓取在这里把项与资源改回，见第 4 条），再锁任务行，然后用另一条语句确认任务仍持有自己的租约：与 worker 的写回相同，锁与确认分开，等锁期间租约过期也能发现；任务行在改项与资源之后才锁，等它们的锁时不挡心跳续租。撤销已经在这期间提交、或租约已经过期时整个事务回滚，不计数、不发请求；worker 已经发现租约丢失时也不发。然后按 ADR-047、ADR-049 抓这一项的链接原文（`ingestion_items.input_url`），不是资源的 `original_url`：后者为浏览器改写过（全角数字成了 ASCII，反斜杠转义了，空查询的“?”去掉了），抓取器要按写下的样子判断地址（ADR-047 第 2 条）。请求带 `Accept: text/html,application/xhtml+xml;q=0.9,*/*;q=0.8`，总时限 30 秒（任务租约 90 秒，心跳照常续）。
3. **原件的格式。** 抓到的回复存成一条 WARC 1.1 的 `resource` 记录（ISO 28500:2017；IIPC 公开的同一文本说这种记录可以是“协议信息已经丢弃的网络取回结果”），经 ADR-048 的存储存为一个原件，媒体类型 `application/warc`，资源的 `source_artifact_id` 指向它。记录是 `WARC/1.1` 一行，再依次是 `WARC-Type: resource`、`WARC-Record-ID`（随机 UUID 的 URN，放在尖括号里）、`WARC-Date`（开始抓取的 UTC 时刻，到秒，`YYYY-MM-DDThh:mm:ssZ`）、`WARC-Target-URI`（跟随重定向以后最后一次请求的地址，按抓取器发出时的写法：主机是 ASCII 形式，IPv6 地址加方括号，默认端口省略，路径与查询按请求行的转义，不含片段）、`Content-Type`（最终回复的媒体类型，有字符集时加 `; charset=<字符集>`，没有合法类型时 `application/octet-stream`）、`Content-Length`（正文字节数），各以 CRLF 结束，然后一个空行、正文（传输编码与内容编码都已去掉的字节）、两个 CRLF。正文怎样解码、相对地址以什么为基准，由 T007 按 HTML 规范从这条记录读。请求的原始链接是这一项的 `input_url`（资源另有 `original_url`），抓取的状态码总是 2xx，不另存。
4. **结果与原因码。**
   - 取到：原件存入、`source_artifact_id` 写上、这一项 `succeeded`，与任务成功在同一个事务里。
   - 是视频：最终的 2xx 回复的媒体类型以 `video/` 开头时不读正文（D09：视频不下载），不存原件，这一项像不抓取时一样结束为 `succeeded`，任务成功。重定向到视频的同样处理。
   - 暂时的失败：`connection_failed`、`timed_out`、`incomplete_reply`、`unresolvable`（解析失败分不清域名不存在与解析服务暂时不可用），以及状态码 408、425、429、500、502、503、504。还有次数时等候重试：任务的退避（30 秒起倍增）乘以 1 到 1.5 之间的随机数（docs/09 第 3 节的“指数退避+抖动”）；429 与 503 带合法的 Retry-After 时至少等到它说的时刻，至多一小时。Retry-After 是秒数（前导零照常）或 HTTP 日期的三种写法之一，都按 GMT（RFC 9110 第 5.6.7 节，asctime 写法不写时区），严格按那一节的语法：名称的大小写、位数、只用 ASCII 数字、写明 `GMT`，别的写法（如邮件日期的时区偏移）不算，不存在的日子也不算；两位数的年份取不超过此刻 50 年以后的最近一个，秒可以是闰秒的 60。第 3 次仍是暂时失败时按下一条结束。
   - 其余：`Refused` 的全部原因，别的状态码（401、403、404、410 等），`certificate_invalid`、`too_large`、`bad_framing`、`bad_encoding`、`unsupported_encoding`、`bad_redirect`、`too_many_redirects`，以及次数用完。任务进入 `blocked`，错误码是抓取的原因码（`http_status` 写成 `http_<状态码>`），给技术使用者看（`getJob`、管理员的任务列表）；这一项 `needs_action`，错误码 `FETCH_BLOCKED`（`getIngestion` 的警告里）；资源 `needs_action`。链接、原始输入与资源都留着。
   - 抓到了却存不下（原件存储不可用）或处理本身出错：照任务的退避重试；3 次都这样时任务 `failed`（`handler_error`，T019 的失败处理），这一项与资源照上一条（`FETCH_BLOCKED`、`needs_action`），存入不会停在 `processing`。
   - 管理员的操作（`admin_job_action`，合同不变）：重试一个 `failed` 的抓取任务时，`getIngestion` 立刻把这一项显示为 `processing`（不再带 `FETCH_BLOCKED`），存入随之；worker 领到它时在计数的事务里把项、资源与存入改回抓取开始时的样子（存入已撤销的不改），结果照上面写回。取消一个还没有结束的抓取任务时，没有处理器再结束这一项，`getIngestion` 把它显示为 `cancelled`，存入按各项显示的状态计算（与 T001 对首个任务的做法相同：显示跟随任务，记录由以后的清理补写）；重试以后、worker 领到以前又取消的，这一项同样显示为 `cancelled`（重试清掉任务的错误码，取消不动它，所以受阻以后才被取消的任务带着自己的错误码，它的项照记录显示“需要处理”）。重试的抓取到时已经没有可抓的（资源已删除、已有原件、不再是文章）时，同样先把项与资源改回，再按第 2 条结束为 `succeeded`，警告去掉。
5. **撤销**（ADR-040 第 1 条的 M2 部分）。存入还有项在抓取时（`getIngestion` 是 `processing`，含上一条管理员重试的抓取）可以撤销：存入与它没有结束的任务（含 `blocked`）改为 `cancelled`，运行中的任务的租约清掉，它迟到的写回整个回滚；还在 `queued`、`processing` 的项，以及抓取任务又排上的项，改为 `cancelled`。调用方有 `resource:delete` 时，这次存入新建的资源（各项建的，不论那一项的状态；合并进已有资源的除外）先按资源号的顺序锁住，再用另一条语句判断：只有这次存入一个来源、`user_revision` 仍是 1、没有标注的，移到回收站（`library_state` 为 `deleted`、`deleted_at` 为撤销的时刻，与使用者删除一样可以恢复），别的保留；判断在锁住以后，撤销开始以后才提交的来源与标注也看得到。给已有资源加来源的写入（合并，`pipeline._merge`）先锁资源行；以后加标注的写入也要先锁资源行。调用方只有 `ingest:write` 时都保留。已经结束的项（`succeeded`、`duplicate`、`needs_action`、`failed`）保留各自的状态。抓取期间别的阶段写这次存入的资源时也先锁存入记录：抓取的写回、标签建议的写回（`app.ai.suggest`）都是存入、任务、项、资源的顺序，与撤销相同，不会互等成环。
6. **不在本片。** `needs_action` 的项在回执上照现有的“需要处理”显示；`FETCH_BLOCKED` 的文案与补救（“重试”“只留链接”“用扩展收藏”）由界面那一片按那时的决定做，那一片也定“重试”经哪个接口，并让回执页的跟进（`frontend/apps/web/src/ingest.ts` 读回执至多十分钟）覆盖抓取重试的等候（至多一小时）。`getAsset`、`getContent`（R006 的接口）、图片本地化与改写引用、J09 的端到端验收在后面的分片。
7. **测试不连公网。** 抓取器与抓取任务的测试只连本机受控站点（`fetch_test_allow`），名称只解析测试登记的，worker 只领本测试工作区的任务（别的测试留下的抓取任务不会被真的抓取器领到）。别的测试（存入、撤销、标签建议）与端到端测试的 worker 照样排抓取任务、照样处理，抓取由测试里的替身代替：`tests/conftest.py` 的 `page_double` 对抓取器在发请求之前就拒绝的地址照样拒绝（写法；直接写成 IP 的地址不是公网地址、也不在测试登记里），名称当作公网站点、不解析，别的链接都给同一个固定网页，不发请求；原件存在测试自己的目录里。替身只在测试代码里；产品代码只多一个参数（`fetching.handler` 的 `fake`），worker 进程（`cli.py`）不设它。

**代价。** 原件是 WARC 记录而不是网页本身：同一个网页再抓一次是另一条记录（时刻与记录号不同），不与上一次共用一份；读原件的一方要先跳过记录头（T007 与以后下载原件的接口）。抓取的计数在发出请求之前记，请求没发出去（连不上代理）也算一次。解析失败一律当暂时失败，打错的域名要等 3 次（约 1.5 分钟）才进入 `FETCH_BLOCKED`。视频只按回复的媒体类型认出：没有标成 `video/` 的视频仍当网页存下（受 10 MiB 的上限）。存入要等抓取结束才算完成，回执上的文章项在抓取期间是“处理中”。撤销把资源移到回收站要靠以后的回收站（T031）才能在界面里恢复。管理员取消抓取任务以后，存入与项的记录停在 `processing`，回执与撤销按任务的状态显示与判断，记录由以后清理任务行的任务补写（与首个任务被管理员取消时一样）；回执每读一次多按去重键查一次每一项的抓取任务。

**验收。** `tests/security/test_fetch_job.py` 用真实 PostgreSQL 与本机受控站点（ADR-047 的测试端点）验收：存入一篇文章链接，项在抓取以前是 `processing`、存入是 `processing`，抓取任务处理以后原件是一条 WARC 记录（逐个字段核对记录头，正文与站点发出的字节一致，最终地址是重定向以后的），资源的 `source_artifact_id` 指向它、资源仍是 `partial`，项 `succeeded`，存入 `completed`，`fetch_requests` 加一；仓库、网址、视频、笔记与合并进已有资源的项不排抓取任务；同一项不重复排，去重键按合同的写法独立算出；只要网址的两种请求不排抓取；每一种暂时失败（408、425、429、500、502、503、504，连不上、超时、解析不到、回复不完整；Retry-After 的秒数、前导零、过大的数、两个字段、日期的两种写法）重试的等候时刻，等候在退避的 1 到 1.5 倍之间，第 3 次暂时失败与每一种别的失败都使任务 `blocked`、错误码是原因码、项 `needs_action` 带 `FETCH_BLOCKED`、资源 `needs_action`、存入 `partial`，不存原件；两项中一项抓到、一项受阻时存入 `partial`；资源在抓取之前被删除、不再是文章、已有原件时不发请求；原件存不下时重试，3 次以后任务 `failed`、项 `FETCH_BLOCKED`；管理员重试失败的抓取任务以后回执立刻显示处理中，抓到以后项 `succeeded`、警告去掉、存入 `completed`，这时撤销会撤销这一项；管理员取消抓取任务以后回执显示这一项 `cancelled`、存入结束，撤销回 409；带方括号的重定向地址，记录里的地址与站点收到的请求一致；带空查询的链接按写下的样子请求，原件是那个地址的；全角数字的 IPv4 与带反斜杠的链接按写下的样子拒绝（`obfuscated_address`、`bad_url`），不发请求；视频（直接的、重定向到的、正文完整的短视频）不读正文、不存原件、项 `succeeded`；Retry-After 是两位数年份的 RFC 850 日期、是邮件日期时的等候，HTTP 日期另有单元测试（`tests/unit/test_http_date.py`）；管理员重试以后又取消、worker 领到以前，回执显示 `cancelled`、撤销回 409；重试以后没有可抓的，不计数、不发请求，项 `succeeded`、警告去掉；撤销等资源锁期间提交的来源使资源留下；等任务行期间租约过期，不计数、不发请求；改回项与资源时等别人的锁，不挡心跳续租；替身拒绝非公网的 IP（`tests/unit/test_test_support.py`）；计数等待期间撤销提交，不计数、不发请求；撤销与标签建议的写回两种先后顺序都不互等成环；抓取期间撤销：抓取的写回被回滚、项 `cancelled`、调用方有 `resource:delete` 时这次存入建的资源（含已经结束的项建的）都进回收站，只有 `ingest:write` 时留下，另有来源（`user_revision` 仍是 1）、使用者改过、有标注的资源留下；撤销以后迟到的结果不写原件。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/fetching.py`（新，抓取任务）、`backend/app/pipeline.py`（排任务、项与存入的状态）、`backend/app/api/ingestions.py`（撤销）、`backend/app/worker.py` 与 `backend/app/jobs.py`（重试的最早时刻）、`backend/app/fetch.py`（Retry-After）、`backend/app/cli.py`、`tests/conftest.py`（替身）、`tests/e2e/backend.py`、测试（含 `tests/unit/test_http_date.py`、`tests/unit/test_test_support.py`）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-051｜T006 第五片：下载原件（getAsset）｜接受

**背景。** R006 的接口是 `getAsset` 与 `getContent`；第四片（ADR-050）把抓到的网页存成原件（WARC 记录，`application/warc`），还没有接口能把它取回。合同（`contracts/openapi.yaml`）：`GET /api/v1/assets/{id}`，权限 `resource:read`，200 是 `application/octet-stream` 的二进制，另有 401、403、404、422、429、503 与 default。docs/07 第 3 节：先鉴权后流式读取，Content-Type 由服务端决定；原始 HTML 以 attachment 下载或在隔离站点显示；SVG 默认作为下载附件，不以内联可执行内容显示。docs/17：下载对象设置 nosniff，危险的类型作为附件；两个工作区之间在对象下载上零泄漏；404 防枚举。docs/07 的表：令牌或会话都可以调用。存储的规则见 ADR-048（`app.storage`：按内容哈希存放、读取时核对大小与哈希）。

**决定。**

1. **谁能读什么。** 有 `resource:read` 的会话或令牌（与 `getContent` 相同：能读正文的调用方也能读它的原件；ADR-037 只限制 `getIngestion` 的标题，那里要的权限是 `jobs:read`）。只读调用方工作区里状态为 `available` 的原件（行级安全之外，查询也写明工作区）；不存在、别的工作区的、`staged`、`quarantined`、`deleted` 的一律 404 `not_found`，回复相同，不说是哪一种。`id` 不是 UUID 时 422（与别的接口的路径参数相同）。指向它的资源在回收站里时照样能读（回收站里的资源可以恢复）。
2. **先核对，再发出。** 打开原件的文件（按 ADR-048 的规则，不跟随链接，只打开普通文件），一块一块（1 MiB）读完一遍，大小与 SHA-256 都与记录相符才开始回复，再从同一个打开的文件从头一块一块发出：内存里只有一块，损坏的原件不会发出任何一个字节。文件只经改名替换、不在原处改写（ADR-048），打开的那一份在两遍之间不变。文件在回复发完、或客户端断开时关闭；回复没有发出（请求在那之前出错）时，回复对象被回收时关闭。
3. **回复的头。**
   - `Content-Type`：原件记录的媒体类型，小写以后是合法的 `type/subtype`（RFC 9110 的 token，与抓取器认的写法相同）时用它，否则 `application/octet-stream`；不带参数。
   - `Content-Disposition`：阅读器要显示的位图（`image/png`、`image/jpeg`、`image/gif`、`image/webp`、`image/avif`）是 `inline`，别的一律 `attachment`（HTML、SVG、XML、WARC、PDF、文本与未知类型都在内）。原件有原始文件名时加 `filename*=UTF-8''…`（RFC 6266、RFC 8187：UTF-8 字节按百分号转义，只留 attr-char）。
   - `X-Content-Type-Options: nosniff`；`Content-Security-Policy: default-src 'none'; sandbox`（直接打开时什么也不执行、不加载）；`Cross-Origin-Resource-Policy: same-origin`（别的站点不能嵌入）；`Cache-Control: private, no-store`（私人内容，不留在共享缓存与浏览器缓存里）；`Content-Length` 是原件的字节数。
4. **错误。** 未登录 401；没有 `resource:read` 403 `insufficient_scope`；原件找不到见第 1 条。对象存储没有配置或读不了 503 `unavailable`；文件缺失、不是普通文件、大小或哈希不符 500 `internal_error`，日志只记原件号与原因类别；两种都不发原件的任何字节。
5. **不在本片。** 上传（`uploadAsset`，T003、T048）；图片本地化与改写引用、`getContent`（T007 有了正文版本以后）；在隔离站点显示原始 HTML；条件请求、范围请求与缓存；`HEAD`；回收暂存文件（ADR-048 第 5 条的收集器）。

**代价。** 每次下载把原件读两遍（核对一遍、发出一遍），大的原件（上传上限 25 MiB）多一倍磁盘读取；换来的是损坏的原件不会以半截内容发出。`no-store` 使阅读器每次显示图片都重新下载，缓存与条件请求留到阅读器那一片按需要加。原件的媒体类型只按记录取，不按内容嗅探：记错了类型的原件按记的类型发出，浏览器在 nosniff 下不会另作解释。

**验收。** `tests/security/test_assets_api.py` 用真实 PostgreSQL 与临时的对象存储目录验收：会话与带 `resource:read` 的令牌下载到逐字节相同的内容与上面的每一个头；没有登录 401、令牌没有 `resource:read` 403；另一个工作区的原件、不存在的 id、`staged`、`quarantined`、`deleted` 的原件都是相同的 404；非 UUID 422；位图 `inline`，HTML、SVG、WARC、未知类型 `attachment`，记录的媒体类型不合法时 `application/octet-stream`；非 ASCII、带引号与空格的原始文件名按 RFC 8187 转义；大于一块的原件完整发出；文件改了一个字节（最后一块里）、被删除、换成链接时 500 且不发原件的字节，对象存储没有配置时 503；错误的回复按合同的 Error 校验。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/assets.py`（新）、`backend/app/storage.py`（`opened`）、`backend/app/main.py`、`tests/security/test_assets_api.py`（新）、`tests/contract/test_auth_contract.py`（`getAsset` 先于 R006 的其余部分提供）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-052｜T006 第六片：抓取受阻以后重新抓取（refreshResource 的 content 目标）｜接受

**背景。** T006 的验收：“抓取失败时用户的原始输入仍在，可以重试。”第四片（ADR-050）让抓取受阻或失败到底的文章项 `needs_action`、警告 `FETCH_BLOCKED`，资源 `needs_action`，链接与原始输入都留着；它的第 6 条把“重试”经哪个接口、回执上的文案与补救留给以后的分片。现有的两种重试都不合用：docs/07 第 73 行与 docs/16 的 `retryJob` “只接受状态为 `failed` 的存入任务”（ADR-040），而回执与 `getIngestion` 都不给出抓取任务的编号；管理员的 `adminRetryJob`（ADR-011）不是使用者的。合同里给资源用的是 `refreshResource`：`POST /api/v1/resources/{id}/refresh`，权限 `resource:write`，令牌或会话，请求 `RefreshRequest` 只有 `target`（`metadata`、`content`、`ai`、`index`），回 202 `JobReceipt`，另有 401、403、404、409、422、429、503 与 default；概要是“按目标更新元数据或派生内容”，docs/07 第 73 行：“`POST /resources/{id}/refresh` 更新外部信息，与重做正文/AI区分。”docs/09 第 2 节：“仅 URL 而受限正文需要补抓为 needs_action。”它属于 R017（元数据刷新与真实趋势，T017，M3），R017 只有这一个接口。

**决定。**

1. **重新抓取经 `refreshResource`，目标 `content`。** 抓取受阻的资源要的是把网页再抓一次，是“更新外部信息”（网页本身），不是从已有的原件重做正文（T007 的正文版本）或重做 AI，所以用 `refreshResource` 而不放宽 `retryJob`。本片只提供 `content` 这一个目标的这一种情形；`metadata`、`ai`、`index` 与别的情形由各自的任务（T017 等）提供，在那之前回 409 `invalid_state`。`refreshResource` 先于 R017 的其余部分提供（`tests/contract/test_auth_contract.py` 的 `SERVED_AHEAD`；R017 只有这一个接口，所以那里另记它只提供了一部分）。
2. **什么可以重新抓取。** 有 `resource:write` 的会话或令牌，资源在调用方的工作区（行级安全之外，查询也写明工作区），否则 404 `not_found`（不存在与别的工作区的相同）；`id` 不是 UUID、请求体不合 `RefreshRequest` 时 422。资源要仍然值得抓（ADR-050 第 1 条的条件：是文章、没有原件、不在回收站），它最新的抓取任务（载荷的 `resource_id` 是它，按建立时刻取最后一个）是 `blocked` 或 `failed`，并且还没有做满 12 次（ADR-040 的总数）。不满足其中任何一条（不是文章，已有原件，在回收站，没有抓取任务，任务行已按保留期清理，任务在排队、等候、运行、成功或已取消，次数用完）都回 409 `invalid_state`，什么也不改。`invalid_state` 的用处因此多了这一种（ADR-040 只用于 `retryJob` 与 `cancelIngestion`）。
3. **怎样重新抓取。** 照 `retryJob` 的界（ADR-040）：任务改回 `queued`、立即可领，已做的次数不清零，`max_attempts` 改为已做的次数加 3 与 12 中较小的一个，错误码与租约清掉。只锁任务这一行（与 `retryJob` 相同：撤销先锁存入记录再锁任务，worker 的写回也是这个顺序，只锁一行的不会与它们互等成环），找最新的抓取任务与锁住它是同一条语句（等锁以后读到的是它那时的状态与次数），锁住以后先确认会话仍然有效（`still_signed_in`），再在锁下判断第 2 条的任务条件；资源的条件在锁之前读，之后它变了（被删除、有了原件）由 worker 照 ADR-050 第 5 条处理（项与资源先改回，再结束为 `succeeded`，警告去掉）。回 202，`JobReceipt` 的 `job_id` 是这个抓取任务，`status_url` 是 `/api/v1/jobs/{id}`（`getJob` 读得到它）。
4. **之后的显示与结果。** 与管理员重试失败的抓取任务相同（ADR-050 第 5 条）：`getIngestion` 立刻把这一项显示为 `processing`（不再带 `FETCH_BLOCKED`），存入随之；worker 领到它时在计数的事务里把项、资源与存入改回抓取开始时的样子，结果照 ADR-050 第 4 条写回：抓到了，原件存下、项 `succeeded`、存入按各项重新计算；又受阻，项与资源仍是 `needs_action`。每次尝试照样计入 `fetch_requests`（ADR-050 第 2 条）。重新抓取期间可以撤销那次存入（ADR-050 第 5 条）。
5. **不在本片。** 回执上的“重试”按钮、`FETCH_BLOCKED` 的文案（ADR-040：M2 按 docs/09 第 6 节给各种原因加文案）、“只留链接”与“用扩展收藏”、回执跟进抓取等候的时长，归下一片（界面）；`getContent`、图片本地化与改写引用、J09 的端到端验收在更后面的分片。

**代价。** 任务行按保留期清理（docs/16 的 retention）以后，受阻的资源不能再经这个接口重新抓取，只能等以后的资源页（或 T017）给出别的办法；再存一次同一个链接会合并进这个资源，不排新的抓取。抓取任务按载荷里的 `resource_id` 找，查询要读 `jobs` 的 `payload`（工作区内、类型为抓取的行）。`refreshResource` 的别的目标在各自的任务实现以前回 409，调用方看不出是“还没有提供”还是“现在的状态不能”。

**验收。** `tests/security/test_refresh_api.py` 用真实 PostgreSQL 与本片之前的替身（`conftest.stages`、`page_double`）验收：存入一篇文章，抓取受阻（被拒绝的地址、`http_404`）与失败到底（原件存不下）以后，`refreshResource` 回 202，`JobReceipt` 按合同校验、指向那个抓取任务，任务 `queued`、错误码清空、`max_attempts` 按上面的界，`getIngestion` 立刻显示这一项 `processing`、存入 `processing`；抓取任务处理以后，能抓到的项 `succeeded`、警告去掉、资源指向原件、存入 `completed`，仍然受阻的项又是 `needs_action`；做满 12 次以后 409；不是文章、已有原件、在回收站、抓取任务在排队或运行、成功、已取消、没有抓取任务、任务行已清理时 409，任务与资源不变；别的目标 409；别的工作区与不存在的 404，非 UUID 与请求体不合 422；令牌没有 `resource:write` 403，有就可以；没有登录 401；两个请求同时重新抓取同一个资源，一个 202、一个 409，任务只改回一次。错误的回复按合同的 Error 校验。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/resources.py`（新，只有 `refreshResource`）、`backend/app/main.py`、`tests/security/test_refresh_api.py`（新）、`tests/contract/test_auth_contract.py`（`refreshResource` 先于 R017 的其余部分提供，只提供了一部分）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-053｜T006 第七片：回执上抓取受阻的一项（文案、重试、只留链接、跟随一小时）｜接受

**背景。** 第四片（ADR-050）以后，文章的抓取受阻或失败到底时，这一项是 `needs_action`、警告 `FETCH_BLOCKED`，存入是 `partial`；它的第 6 条把这一项在回执上的文案与补救（“重试”“只留链接”“用扩展收藏”）、“重试”经哪个接口、回执跟随抓取重试的等候（至多一小时）留给界面那一片。第六片（ADR-052）给了接口：`refreshResource`，目标 `content`，回 202 时 `getIngestion` 立刻把这一项显示为 `processing`，回 409 `invalid_state` 时没有可以重新抓取的。现在的回执（T001、T035）：一行是一项，`needs_action` 的项显示“已存入，正在后台整理”（`receipt.saved_processing`）与“需要处理”；失败回执的补救（ADR-040）每次存入同一时间只有一个，在第一个失败的项上（任务失败到底时“重试”，否则“放回命令栏”）；`partial` 的存入在原文放回命令栏以前一直“等着使用者”（不会被更新的回执挤掉），原文放回的判断也把 `partial` 当成有项没有建成；跟随十分钟（`POLL_FOR_MS`，开头十秒每秒一次，之后每三秒一次）。ADR-040：失败的原因“M2 按 docs/09 第 6 节给各种原因加文案，由加那种原因的任务定”；“只留链接”由 T006 实现，“并按那时的合同定它做什么（`FETCH_BLOCKED` 已经保存了链接）”；“改用扩展收藏”照 ADR-023 是提示文字，由 T028 验收。docs/09 第 6 节：`FETCH_BLOCKED` 的提示是“链接已保存，暂时无法读取正文”，下一步“打开页面后用扩展收藏/上传”。docs/14 第 67 行的例子：“这个页面需要登录才能读取，服务器抓不到正文。你的输入已保留。”加上“用扩展收藏”“只留链接”“重试”。目录里有 `error.fetch.login_required`（就是这句例子）、`error.fetch.use_extension`、`error.fetch.keep_link`、`error.retry`，没有 docs/09 的那句。原型 `w03-receipts` 的失败回执只有一行提示（“这个页面需要登录才能读取。你的输入已保留，可以用浏览器扩展收藏”）与“没有存入”，没有按钮。合同里没有把文章改成网址书签的操作（`ResourcePatch` 没有类型，`BatchPatch` 的动作里也没有）。

**决定。**

1. **文案。** 抓取受阻的一项（`needs_action` 而且警告里有 `FETCH_BLOCKED`）的说明是新加的 `receipt.fetch_blocked`：“链接已保存，暂时无法读取正文。”（docs/09 第 6 节的原话；英文 “The link is saved, but its page can't be read for now.”），状态仍是“需要处理”。`error.fetch.login_required` 不用：`getIngestion` 只给 `FETCH_BLOCKED`，不给受阻的原因（任务的错误码），回执分不出是要登录还是别的原因。
2. **重试。** 这样的一项在它那一行有“重试”（`error.retry`），按下发 `refreshResource`（`{"target": "content"}`，资源是这一项的 `resource_id`）。与 ADR-040 的“重试”相同，只在提交这次存入的会话里出现（账号与工作区相同），先问服务器浏览器仍是这个会话的；不限 24 小时（服务器的界是次数，ADR-052）。按下以后到读完存入以前，这一行不再有“重试”。回 202，或回复不完整的 202：存入从这时起重新跟随。回 409：服务器说没有可以重新抓取的（次数用完、资源不再要抓），这一项在这张回执上不再有“重试”，存入再读一次。回 404：资源不在了，同 409。回 401、403：与 `retryJob` 相同（会话结束，或浏览器已是另一个会话：同一个使用者回来以后再读）。别的（服务器错误、没有回答）：存入再读一次，读完以后“重试”仍在。一张回执上几项都受阻时，各项各自重试；这与 ADR-040 的“每次存入同一时间只有一个补救”不冲突：那一条说的是没有建成的项（`failed`），受阻的项已经建成。
3. **只留链接。** 这样的一项在它那一行还有“只留链接”（`error.fetch.keep_link`）。合同里没有把文章改成网址书签的操作，链接与原始输入已经保存，所以按下不发请求：这一项在这张回执上从此显示为“已存入”（`receipt.saved`）与“完成”，不再有补救，以后再读存入也一样；资源在服务器上仍是 `needs_action`（资料库按它显示，以后的资源页或 T039 的“抓取正文”再处理）。按了“只留链接”就不能在这张回执上再“重试”。
4. **用扩展收藏** 不在本片：它是提示文字（ADR-023、ADR-040），扩展由 T028 做，那时在这一行加上。
5. **回执何时还等着使用者。** 只有抓取受阻的项没有建成的存入（`partial` 而且没有 `failed` 的项）不再“等着使用者”，可以被更新的回执挤掉，也不提供“放回命令栏”：链接都已保存，放回原文再存只会合并进同样的资源。存入里另有 `failed` 的项时，照 ADR-040（第一个失败的项上有“放回命令栏”）。
6. **跟随一小时。** 回执跟随存入从十分钟改为一小时（`POLL_FOR_MS`）：开头十秒每秒一次，十分钟以内每三秒一次，之后每三十秒一次，直到存入结束。抓取暂时失败的等候至多一小时（退避与 Retry-After，ADR-050）。回到首页时还在处理的存入、`retryJob` 与本片的“重试”以后，都从那时起再跟随一小时，间隔照上面从头算。
7. **不在本片。** 回执上的受阻原因（要登录、找不到页面……），以后由 `getIngestion` 或资源页给出原因时再加文案；资料库与资源页的“需要处理”；J09。

**代价。** “只留链接”只改这张回执，不改服务器：资源在资料库里仍显示需要处理，同一个使用者在别的标签页、别的设备看不到这个选择，回执清空或页面关掉以后也不记得。受阻的原因不在回执上，要登录的页面与找不到的页面看起来一样。跟随一小时，一张一直在处理中的回执十分钟以后每小时还要读约一百次。

**验收。** 界面测试（`frontend/apps/web/src/receipts.test.tsx`）：受阻的一项显示 `receipt.fetch_blocked`、“需要处理”、“重试”与“只留链接”；“重试”发 `refreshResource`（路径、方法、请求体），先确认会话；202 以后重新跟随，项变成处理中、再变成完成；409、404 以后不再有“重试”；服务器错误与没有回答以后仍有；401、403 照 `retryJob`；另一个会话里不出现；“只留链接”不发请求，这一行变成“已存入”“完成”，再读存入也不变；只有受阻项的 `partial` 存入不等着使用者、没有“放回命令栏”，另有失败项的照旧；跟随的间隔与一小时的期限。端到端测试（`tests/e2e/`）：存入一个先受阻、放行以后能抓到的链接（替身在 `tests/e2e/backend.py`），回执显示受阻的说明、“重试”“只留链接”，放行以后按“重试”，这一项变成完成；另一个受阻的链接按“只留链接”变成已存入。

**影响的文件。** `contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`（`receipt.fetch_blocked`）、`frontend/apps/web/src/ingest.ts`、`frontend/apps/web/src/Receipts.tsx`、`frontend/apps/web/src/receipts.test.tsx`、`tests/e2e/`（受阻与重试）、`tests/e2e/backend.py`（替身）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。合同只加一个文案键；不改接口、表、列、命令、枚举值。

## ADR-054｜T007 第一片：Canonical AST 的校验、哈希与保真核对｜接受

**背景。** T007（R007）把文章的清洁正文存成 Canonical AST（`contracts/content.schema.json`），之后的各片（解析、抽取任务与正文版本、`getContent`、图片、生成文章补建、模型的结构操作、`createContentVersion`）都要先有同一套校验与哈希。docs/10 第 2、8 节：块有 id、type、text、attrs、children、origin、content_hash；树深度≤32，总块数≤20,000，block_id 在单版本唯一，容器的 text 只存自身文字；超限降级并提示，不截断后冒充完整归档。docs/36 第 2 节第 ⑤ 步：每个冻结块的冻结哈希与生成 AST 时一致，否则整个版本作废。参考实现 `validation/reference.py` 有 `block_hash`（type、text、attrs 的规范 JSON 的 SHA-256；`fixtures/canonical_article.json` 的三个块的 `content_hash` 都是它）、`frozen_hash`、`flatten_blocks`（有界前序遍历，顶层深度为 0）、`validate_preservation`。`content_versions.content_hash`（`database/001_initial.sql`，64 位十六进制）是版本的哈希，文档没有定它算的是什么（docs/06 第 91 行只定了 `source_hash`）。合同里块 id 与哈希的模式以 `^…$` 写成，Python 的 `re.search` 让 `$` 放过末尾的一个换行。本环境的 `jsonschema` 没有 `uri` 与 `date-time` 两种格式的检查器，用它校验时这两种格式不起作用。

**决定。**

1. **位置。** `backend/app/content/canonical.py`（校验与哈希）与 `backend/app/content/fidelity.py`（保真核对），都是纯函数，之后的各片调用它们。
2. **按合同校验，从严。** `checked` 按 schema 校验整份文档：不许有别的字段，值不换类型（标题层级只收 JSON 的整数，`1.0` 不收）；`schema_version`、块类型、来源种类、图片状态只收合同列出的值；`code` 要有 `raw_code`，给了 `language` 就是文字；`heading` 的 `level` 是 1–6；`image` 要有 `image_state`、`artifact_id`（UUID 或 null）与 `alt`，`archived` 的图片要有 `artifact_id`；`attrs` 别的键随意。合同写出的格式都断言：`uri` 要有协议名，`date-time` 是带时区的 RFC 3339 时间而且日期真实存在，`uuid` 是带连字符的 36 位写法。块 id 与 `content_hash` 整串匹配（`re.fullmatch`），末尾带换行的不收。
3. **先有界遍历。** 校验先按 `validation/reference.py` 的 `flatten_blocks` 遍历整棵树，再做别的：顶层的块深度为 0，最深 32；所有层的块加起来最多 20,000 个；超过就是 `AST_LIMIT_EXCEEDED`，不截断。一个块是自己的祖先是 `AST_CYCLE`，不是块或没有 `children` 列表的是 `AST_INVALID`。同一版本里 id 重复（嵌套的也算）是 `AST_DUPLICATE_ID`。每个块的 `content_hash` 必须等于 `block_hash`（只算 type、text、attrs，不算 id、origin、children），否则 `AST_HASH_MISMATCH`。不合 schema 的都是 `AST_INVALID`。这些错误码固定，不含正文。
4. **哈希。** 所有哈希都对同一种规范 JSON 计算：键排序、没有空格、UTF-8 原样写出（不转义成 `\u`）。版本的哈希（`content_versions.content_hash`）是整份文档（标题、语言、来源、所有块及其 id 与 origin）规范 JSON 的 SHA-256。
5. **保真核对。** `code`、`math`、`table` 三种块不论在哪一层（列表、引用、表格里的也算）都冻结：冻结的内容是类型、文字与属性，代码块的 `language` 除外（只有 `set_code_language` 能改它，ADR-011）。新版本必须保留旧版本的冻结块：冻结哈希的序列相同（同样的块、同样的顺序、同样的个数）；所有块的文字按文档顺序连起来，去掉空白以后相同。与 `validate_preservation` 相同，遍历也受第 3 条的界。

**代价。** 第 2 条在两处比合同的 schema 严：`1.0` 这样的层级与不合格式的值，按 JSON Schema 算合格，这里不收；`createContentVersion`（以后的一片）收到这样的请求体会拒绝。版本的哈希包括块 id，同一份原件解析两次得到不同的 id 就是不同的版本哈希，所以以后的抽取要让 id 确定。第 5 条只是参考实现的核对：数字、否定词、代码标识符与链接序列的检查（docs/10 第 5 节）随模型的结构操作那一片加上。

**验收。** `tests/unit/test_content_canonical.py`：`fixtures/canonical_article.json` 合乎 schema，也通过 `checked`；schema 拒绝的每一种改动（缺字段、多字段、类型不对、模式不合、超长、枚举外的值、各类型块缺必需的属性），`checked` 都以 `AST_INVALID` 拒绝；`uri`、`date-time`、`uuid` 三种格式不合的拒绝；标题层级 1 与 6 收，0、7、`true`、`"1"`、`null`、`1.0` 与缺层级不收；id 与哈希末尾带换行的拒绝；深 32 层收、33 层不收；20,000 个块收、多一个不收；自己是自己的祖先、没有 `children` 列表的拒绝；嵌套的 id 重复拒绝；顶层与嵌套的块文字改了而哈希没改都拒绝；块的哈希只随 type、text、attrs 变；版本的哈希与键的顺序无关，标题、块 id、来源一变就变。保真：`validation/test_reference.py` 的各个用例（空白不算改动，任何块多一句话都算，代码缩进受保护，代码块只能改语言标注，别的块的 `language` 也受保护），加上嵌在列表、引用、表格里的代码块冻结，冻结块的顺序与个数不能变，容器的文字只算它自己的，遍历超界拒绝。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/__init__.py`、`backend/app/content/canonical.py`、`backend/app/content/fidelity.py`（都是新文件）、`tests/unit/test_content_canonical.py`（新）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-055｜T007 第二片：在有界的子进程里读取原件（WARC、编码、解析器）｜接受

**背景。** 第四片（ADR-050 第 3 条）把抓到的网页存成一条 WARC 1.1 resource 记录（`fetching.warc_record`：最终请求的 URI、开始时间、回复的媒体类型与 charset、去掉内容编码以后的正文），作为资源的原件。T007 要从原件抽取正文。docs/16 第 7 节：PDF、DOCX、HTML 解析在有资源限制的子进程里，禁止网络，超时终止自己的进程组，不能 `pkill python` 杀到其他服务；内存、CPU、解析时间都有上限。docs/17：解析进程不带云或 GitHub 令牌，不挂宿主 home，不访问网络。docs/10 第 3 节：确定性解析器优先，抽取与消毒是两个步骤。后端现在的依赖里没有 HTML 解析器；参考实现 `validation/reference_v2.py`（代码块归一化，T046 的向量 `contracts/vectors/code_block.json` 以它为准）用 BeautifulSoup 的 `html.parser`，`validation/requirements.txt` 固定 `beautifulsoup4==4.14.3`。没有文档或合同指定解析库。

**决定。**

1. **解析器。** 后端依赖加 `beautifulsoup4`，锁在 4.14.3（与 `validation/requirements.txt` 相同；它依赖的 `soupsieve` 锁在 `exclude-newer` 以内最新的 4.1.1），树构建器只用标准库的 `html.parser`，与参考实现相同，以后的代码块归一化（T046）可以照参考实现写。它是纯 Python 的，不在 C 里解析不可信的输入。不用 lxml、html5lib；消毒库（nh3、bleach）也不用：阅读器只接收 AST，不输出 HTML（docs/10 第 7 节）。
2. **读回原件。** `backend/app/content/page.py` 的 `read_record` 只收 `fetching.warc_record` 写出的那种记录：首行 `WARC/1.1`、`WARC-Type: resource`、有 `WARC-Target-URI`、`Content-Length` 是十进制数字而且正好是正文的长度、正文后面正好是 `\r\n\r\n`、头部是 ASCII、每个字段只出现一次；别的都是 `WARC_INVALID`。它给出 URI、媒体类型（小写）、回复写的 charset 与正文。只有 `text/html` 与 `application/xhtml+xml` 当作网页解析，别的是 `NOT_HTML`（怎么处理由抽取任务那一片定）。
3. **编码。** 按 WHATWG 编码嗅探的顺序简化：字节序标记，然后回复写的 charset，然后正文前 1024 字节里的 `<meta>`，都没有就 UTF-8。标签按 WHATWG Encoding 标准的对应关系读（gb2312、gbk 用 GB18030 解码，latin1、ascii 用 windows-1252，HTTP 里的 utf-16 是小端，`<meta>` 里的 UTF-16 标签当作 UTF-8），只用那个标准里有的编码；标准里没有的（UTF-7、Python 的 base64 这类字节到字节的编解码器）当作没写。解不出的字节换成 U+FFFD。
4. **子进程。** 解析由 `python -I -B -m app.content.child <入口>` 做（`backend/app/content/sandbox.py` 启动，`child.py` 是子进程）。环境变量只有 `PATH` 与 `LANG`，不带 worker 的任何环境（数据库地址、密钥）。子进程读输入以前先给自己设限：地址空间 1 GiB，CPU 60 秒，写任何文件（包括它的回答）最多 64 MiB（超出时内核结束它，`SIGXFSZ`），不写字节码；审计钩子拒绝任何套接字、启动或替换进程、向别的进程发信号、以写方式打开文件、`ctypes`。它在自己的会话里（自己的进程组），墙钟 60 秒。父进程等它结束但先不回收（`waitid` 加 `WNOWAIT`），结束了或超时了都向它的整个进程组发 `SIGKILL`，然后才回收它：进程组号在回收以前不会被别的进程用上，所以不会杀到组外的进程。输入与回答都经过父进程自己的临时文件。回答是一个 JSON 对象：`{"ok": …}`，或 `{"error": 代码}`（大写 ASCII 的固定代码，不含正文）。超时是 `PARSER_TIMEOUT`，超出写入上限是 `PARSER_OUTPUT`，别的非 0 结束是 `PARSER_CRASHED`，回答不是那样的对象是 `PARSER_OUTPUT`。
5. **本片的入口** 只有 `page`：读回原件，给出 URI、`<title>` 的文字（ASCII 空白折叠成一个空格并去掉首尾，U+3000 这样的空白不动）与解码用的编码。下一片把它换成抽取正文。

**代价。** 后端多了两个运行依赖（`beautifulsoup4`、`soupsieve`）。`html.parser` 不是 HTML5 的解析算法，嵌套出错的页面会得到与浏览器不同的树；参考实现也是这样，真实网页的保真由 T099 的评测验收。每次解析都要启动一个 Python 进程（本机约 0.1 秒）。地址空间的上限对 Python 进程是粗略的上限，不是精确的内存用量。

**验收。** `tests/unit/test_content_page.py`：`fetching.warc_record` 写出的记录（空正文、正文里有 `\r\n\r\n` 与 `WARC/1.1`、任意字节、有无 charset）原样读回；缺头部、别的版本、别的记录类型、没有或不对的长度、没有结尾、结尾后还有字节、没有目标 URI、字段重复、不是字段的行、头部不是 ASCII，都是 `WARC_INVALID`；编码的选择（`<meta>`、回复的 charset 优先于 `<meta>`、字节序标记优先于两者、1024 字节以后的 `<meta>` 不读、各种标签的对应、UTF-7 与 base64 不用）与解码（去掉字节序标记、坏字节换成 U+FFFD）。`tests/security/test_content_sandbox.py`：超时的子进程连同它启动的进程一起被杀；正常结束的子进程留下的进程也被杀；子进程组以外的进程不受影响；设限以后的子进程不能建套接字、连接、解析域名、启动进程（`subprocess`、`os.system`、`fork`、`exec`、`posix_spawn`）、发信号、以写方式打开文件、用 `ctypes`、分配 2 GiB；能读输入、写回答；超出写入上限是 `PARSER_OUTPUT`；子进程看不到 worker 的环境变量；非 0 结束与被信号结束是 `PARSER_CRASHED`；回答的各种不合格式样是 `PARSER_OUTPUT`，合格的错误代码原样给出；GBK 网页的原件在子进程里读出标题与编码；不是 WARC 的原件是 `WARC_INVALID`，不是 HTML 的是 `NOT_HTML`。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/pyproject.toml`、`uv.lock`（`beautifulsoup4`、`soupsieve`）、`backend/app/content/page.py`、`backend/app/content/sandbox.py`、`backend/app/content/child.py`（都是新文件）、`tests/unit/test_content_page.py`、`tests/security/test_content_sandbox.py`（新）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-056｜T007 第三、四片：把网页清洗成正文块（删什么、哪里是正文、块与属性）｜接受

**背景。** ADR-055 在有界的子进程里读回原件；它的入口 `page` 只给标题，说好下一片换成抽取正文。docs/10 第 2 节定了块的类型与必有的属性（代码的 `raw_code` 与语言、表格的单元格与 span、图片的 `artifact_id`、`alt`、`caption`、链接作为行内标记），第 3 节定了清洗：确定性解析器先删 script、style、表单、导航、推荐容器、追踪像素，按 DOM 位置、可见性、链接密度识别正文；高置信的广告与关注推广可以排除，低置信的默认折叠保留，清洗记录允许恢复，来源与作者署名不当广告删；公众号先处理 `data-src` 等懒加载属性。第 5 节与 docs/19 定了评测：正文保留率 ≥ 99%，明确广告噪声残留 ≤ 1%，误删正文的严重事件为 0。第 8 节：容器的 text 只存自己的文字；树深 ≤ 32、总块数 ≤ 20,000，超限降级并提示，不截断后冒充完整。`contracts/content.schema.json` 的 `attrs` 是开放对象，除了代码、标题、图片的几个属性，没有规定别的属性叫什么；结构操作 `fold`（`contracts/structure_ops.schema.json`）也没有规定折叠记在哪里。`html.parser`（ADR-055 第 1 条）不像浏览器那样隐式结束元素：`<p>a<p>b`、`<li>a<li>b` 会被解析成嵌套。

**决定。**

1. **入口。** 子进程的入口 `page` 换成 `extract`（`backend/app/content/child.py`）：读回原件，不是 HTML 的是 `NOT_HTML`，否则解码后交给 `backend/app/content/extract.py` 的 `extract`，回答 URI、编码、标题、语言、作者、发布时间、块与清洗记录。块的 id 与哈希由子进程算；父进程拼成文档以后照样用 `canonical.checked` 整份核对（抽取任务那一片），不信子进程的输出。超出界限是 `AST_LIMIT_EXCEEDED`，同 `WARC_INVALID` 一样是子进程自己的错误代码。
2. **先把树修成浏览器的样子。** 一个 `p` 直接在另一个 `p` 里、`li` 直接在 `li` 里、`dt` 或 `dd` 直接在 `dt` 或 `dd` 里，就把它连同后面的兄弟节点移到外层元素之后（浏览器在这些地方隐式结束外层元素）。表格里的 `td`、`th`、`tr` 由第四片处理。页面的元素嵌套超过 1024 层，整页是 `AST_LIMIT_EXCEEDED`。
3. **删什么。** 删 script、style、noscript、template、title、link、meta、iframe、frame、frameset、object、embed、applet、video、audio、canvas、svg、表单控件（input、button、select、textarea）、nav、dialog；`aria-hidden="true"` 的元素；宽或高写成 0 或 1 的图片（追踪像素）；页面自己标成广告的元素：有 `data-ad`（值不是 `false` 或 `0`），或 class、id 里有一个词正好是广告词（ad、ads、advert、adverts、advertisement、advertising、adsbygoogle、ad-slot、ad-banner、ad-container、ad-wrapper、sponsor、sponsored，不分大小写）。**不删**：用样式（`display:none`、`visibility:hidden`）或 `hidden` 属性藏起来的内容（服务端抓取不运行脚本，公众号正文、“展开全文”的后半段都是这样藏着的，删了就是误删正文）；`form`（ASP.NET 页面用它包住整页），只删其中的控件；正文里的 header、footer、aside（作者署名、来源、注释常在这里）。
4. **清洗记录**（存进 `content_versions.cleaning_report`）：`removed` 按文档顺序列出每个被删的元素：规则（`tag:<名字>`、`hidden`、`advertising`、`tracking_pixel`）、在原页面里的位置（下面第 6 条的定位）与它的文字有多少字符，不存文字本身；script、style、template、title、link、meta 不记（它们不是页面显示的内容）；最多记 1000 条，再多的只在 `removed_more` 里计数；`folded` 列出折叠的块 id。被删的内容都还在原件里，任何时候都能回到原件。
5. **哪里是正文。** 页面里文字最多的 `article`（链接文字不算），它的文字至少占全页一半时就是正文；否则 `main`（或 `role="main"`）照同样的条件；否则段落（`p`、`pre`、`li`）文字最多的父元素（祖父元素算一半）；落在列表、表格、段落这类块的内部时，往上取到它们外面的容器；什么都没有就是整页。
6. **块。** 正文按文档顺序变成块：`heading`（`attrs.level`）、`paragraph`、`list`（`attrs.ordered`，有序列表合法的 `start` 记在 `attrs.start`）与 `list_item`、`code`、`image`、`quote`、`divider`。容器的 `text` 只存自己的文字，它里面嵌套的块之后的文字是它的子段落；包着块的行内元素（`<a><img></a>`）当作容器读。列表里不在 `li` 中的内容（页面把子列表直接写在列表里）归前一项，在第一项之前的自成一项。块的 id 按文档顺序是 `b_1`、`b_2`……；`origin.locator` 是它在原页面（删除以前、修正嵌套以后）的路径，写成 CSS 选择器（`html > body > article > p:nth-of-type(2)`），超过 2048 字符时留后面的 2048 个。
7. **文字与行内标记。** 空白按浏览器显示的样子折叠（ASCII 空白，不含 U+00A0、U+3000），`<br>` 是换行，首尾的空格与换行去掉，注释不算文字。行内标记记在 `attrs.marks`：`{type, start, end}`，偏移按码位、左闭右开，外层在前；`type` 是 `link`（另有 `href`，只留 http、https、mailto 的地址，相对地址按页面的 `<base>` 或 URI 解析）、`code`（code、kbd、samp、tt）、`sup`、`sub`、`del`（del、s、strike）。上下标与删除线影响意思（`10<sup>9</sup>`、划掉的价格），不能只留文字。超过 4096 字符的地址不留。
8. **代码。** `pre` 的文字原样（各段字符串与 `<br>` 换行，不含注释），只去掉紧跟 `<pre>` 的那一个换行（HTML 的规定）；语言取 `pre` 或它里面第一个 `code` 的 class 里第一个 `language-x` 或 `lang-x`，转成小写，只收 `contracts/structure_ops.schema.json` 的 `language` 能写的字符。去行号、去装饰、还原换行等归一化是 T046 的事。
9. **图片。** 地址依次取 `data-src`、`data-original`、`data-lazy-src`、`data-actualsrc`、`src` 里第一个 http 或 https 的地址，都没有再取 `srcset`（或 `data-srcset`）的第一项，记在 `attrs.src`；`data:` 占位图不算。图片在这一步不抓取：`image_state` 是 `missing`、`artifact_id` 是 null，归档由后面的图片一片做；阅读器不直接加载 `src`（docs/10 第 3、7 节）。`figure` 里有图片时，它所有 `figcaption` 的文字是第一张图片的 `attrs.caption`；没有图片块接住时，说明自成一段。`alt` 折叠空白。
10. **关注推广折叠，不删。** 不超过 120 个字符、含“关注公众号/我们/账号”“扫码关注/添加”“长按识别/扫码”“二维码关注”“点击（上方/下方）（蓝字）关注”“欢迎关注”的段落保留，`attrs.folded` 为 true，id 记进清洗记录的 `folded`。只折叠段落；代码、表格、公式是冻结块，不折叠。以后结构操作的 `fold` 也记在 `attrs.folded`。
11. **元数据。** 标题取第一个不在 svg 里的 `<title>`（空白折叠），没有就取第一个标题块，再没有就用 URI，最多 500 字符；语言取 `<html lang>`，不是语言标签的样子或超过 32 字符就是空；作者取 `<meta name="author">`，最多 200 字符，空的是 null；发布时间取 `<meta property="article:published_time">`，必须是 RFC 3339 的日期时间（ADR-054 的格式检查），否则是 null。
12. **界限**（docs/10 第 8 节）：块的文字超过 200,000 字符、块的子块超过 10,000 个、全部块超过 20,000 个，整页是 `AST_LIMIT_EXCEEDED`，不截断。
13. **第四片：表格与公式。** 表格成为 `table` 块（单元格的文字、是否表头、`colspan`、`rowspan`、表格说明），补上 `td`、`th`、`tr` 的隐式结束；公式成为 `math` 块（有 TeX 注释时取 TeX，保留原 MathML），行内公式与 `script type="math/tex"`、KaTeX 的写法一并处理。在那以前，表格的各部分当作容器读，公式当作文字读；这两片都不接进任务，没有用户看得到的中间状态。具体属性由第四片的 ADR 增补写定。

**代价。** 这些是启发式规则：广告词、推广的说法只覆盖页面自己标明的与常见的中文说法；藏起来的内容一律保留，菜单的副本之类可能留在正文里（它们多半在正文之外）；正文以外的署名不会进正文；段落中间的图片把段落拆成几块；`html.parser` 与浏览器建树的其他差异（例如 `<p>` 里的 `<div>`）只在块的层面上纠正了，文字顺序不变。真实网页的效果由 T099 的评测验收（docs/19），这一片只用固定样例与合成样本。

**验收。** `tests/unit/test_content_extract.py`：`fixtures/dirty_article.html` 逐块比对（导航、广告、脚本不在；代码逐字符一致；链接的标记；图片的说明与地址；页脚的关注推广折叠）与它的清洗记录；一篇博客与一篇公众号文章（正文用样式藏起来、懒加载图片、二维码推广）的正文保留率为 100%、显示的噪声为 0；正文的选择（够大的 article、main、role=main、段落最多的父元素、不停在列表上）；每条删除规则与它的记录、不记的标签、记录的上限；藏起来的内容、`data-ad="false"`、不是广告词的 class、表单里的内容、正常尺寸的图片都保留；空白折叠、换行、各种行内标记及其偏移、外层在前、空标记去掉、`<base>`、地址的长度；隐式结束的段落、列表项与定义列表；段落里的块、包着图片的行内元素；列表的编号、项之间的内容；代码的原文、第一个换行、语言；图片的懒加载地址、`data:`、`srcset`、不收的协议；`figure` 的说明；推广折叠的长度边界；id 的顺序、定位按删除前的页面、同样的输入同样的输出；标题、语言、作者、发布时间的取法；嵌套层数、块数、文字长度、子块数在界限上通过、超出一个就拒绝。每个结果都通过 `canonical.checked`。`tests/security/test_content_sandbox.py`：子进程的 `extract` 入口清洗 GBK 网页；超出界限是 `AST_LIMIT_EXCEEDED`；没有的入口（`page`）是 `PARSER_CRASHED`。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/extract.py`（新）、`backend/app/content/child.py`、`tests/unit/test_content_extract.py`（新）、`tests/security/test_content_sandbox.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值；`attrs` 里的新属性名由本 ADR 定下。

## ADR-057｜T007 第四片：表格与公式成为块（单元格、排版用的表格、TeX 与 MathML）｜接受

**背景。** ADR-056 第 13 条把表格与公式留给第四片，属性由第四片写定。docs/10 第 2 节：表格保留单元格与 span，合并单元格不能悄悄摊平；数学保留原始 TeX 或 MathML，不猜截图里的公式。docs/36 第 4 节与 ADR-054：`table`、`math` 是冻结块，冻结的是类型、文字与全部属性。参考实现的测试（`validation/test_reference.py`）把表格的单元格写在 `attrs.cells`。老网页常用表格排版整页，单元格里是整篇文章；数据表的单元格也常包着 `<p>`。

**决定。**

1. **隐式结束。** 单元格（`td`、`th`）直接在单元格里、行（`tr`）直接在行或单元格里，照 ADR-056 第 2 条移出来，一层一层直到不在里面为止。
2. **排版用的表格。** 表格自己说是排版（`role` 为 `presentation` 或 `none`）、只有一个单元格、某个单元格里有表格或标题、或某个单元格的文字超过 1000 个字符，就是排版用的表格，照 ADR-056 按容器读（行与单元格都是容器）。其余的是数据表，成为一个 `table` 块。选正文时（ADR-056 第 5 条），数据表的单元格同列表一样不能是正文，往外取；排版表格的单元格可以是正文。
3. **数据表的块。** 行是表格里（直接或在 `thead`、`tbody`、`tfoot` 里）的 `tr`，按文档顺序；不在 `tr` 里的连续单元格自成一行（浏览器如此）；没有单元格的行不算。`attrs.cells` 是行的列表，每行是单元格的列表，每个单元格是 `{text, header}`（`header` 表示是 `th`），`colspan`、`rowspan` 大于 1 时记下（只认 ASCII 数字，分别最多 1000 与 65534，同 HTML），有行内标记时记 `marks`（ADR-056 第 7 条）。`attrs.caption` 是表格的 `caption` 文字（空白折叠）。块的 `text` 是各单元格的文字，单元格之间一个制表符，行之间一个换行。单元格的文字照段落的规则取，另外：其中的块元素另起一行，`pre` 原样保留（加 `code` 标记），图片取它的 `alt`（比较表里的对勾常是图片）；标题里的图片也一样。表格里不在任何单元格中的内容（浏览器把它显示在表格之前）成为表格之前的块；没有一行的表格只留这些内容。
4. **公式块。** `display="block"`（不分大小写）的 `<math>` 是 `math` 块：有 `application/x-tex` 注释（不分大小写）时 `text` 是这段 TeX（去掉首尾空白，中间原样），`attrs.notation` 为 `tex`；没有时 `text` 是公式显示出来的文字（不含各种注释，空白折叠），`notation` 为 `text`；两样都没有就不成块。`attrs.mathml` 是页面原有的 MathML 标记（序列化的 `<math>` 元素）。MathML 是数据，阅读器只按 MathML 白名单渲染（T008），不当作 HTML 插入。
5. **行内公式。** 不是行间的 `<math>` 在段落里，文字同上（TeX 的空白也折叠），加一个行内标记 `{type: "math", start, end, notation}`，页面有 MathML 时另带 `mathml`。
6. **页面的其他写法。** `<script type="math/tex">`（MathJax 2 预处理过的页面；`mode=display` 是行间公式）换成只带 TeX 的公式，没有 `mathml`；KaTeX 的行间公式（`.katex-display`）换成它里面的 `<math>` 并标上 `display="block"`（这一处 `mathml` 因此多了这个属性）；KaTeX 渲染出的 HTML 是 `aria-hidden` 的，照 ADR-056 第 3 条删掉。换上的公式的定位是被换掉的元素在页面里的位置。
7. **界限。** 公式的 MathML 超过 200,000 字符，整页是 `AST_LIMIT_EXCEEDED`（同块的文字），不截断。

**代价。** 排版表格的判断是启发式的：数据表里有超过 1000 字的单元格会按容器读（文字不丢，结构变成段落）；只有一个单元格的数据表同样。数据表单元格里的列表、段落只留下换行，代码只留文字与标记，图片只留 `alt`，不成为单独的块（它们在冻结的表格里）。KaTeX 以外的前端排版（MathJax 3 的 `mjx-container`）在服务端抓取的页面里通常还是原始的 TeX 文字，按文字保留，不猜。

**验收。** `tests/unit/test_content_tables_math.py`：数据表的单元格、表头、`colspan`、`rowspan`、链接标记、说明与 `text`；隐式结束的单元格与行、不在行里的单元格、各分组里的行、空行；不在单元格里的内容在表格之前；span 只认 ASCII 数字且有上限；单元格文字的换行、列表、代码、图片的 `alt`、上标；`role`、一个单元格、嵌套的表格、标题、超长单元格（边界上两侧）都按容器读；数据表的单元格不是正文、排版表格的可以是；KaTeX 的行间公式（TeX 原样、MathML、定位）、只有 MathML 的公式（显示的文字、不含注释）、空公式不成块；行内公式的标记（TeX 折叠、MathML）；`math/tex` 脚本的行内与行间公式（只有 TeX、定位）；超长的 MathML 整页拒绝。每个结果都通过 `canonical.checked`。第三片的测试照样通过。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/extract.py`、`tests/unit/test_content_tables_math.py`（新）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。补全 ADR-056 第 13 条；不改接口、表、列、命令、枚举值。

## ADR-058｜T007 第五片：抽取任务从原件建首个正文版本｜接受

**背景。** ADR-050 第 1 条：资源在抓取期间与抓到以后都是 `partial`，正文版本由 T007 建。ADR-055、056、057 做好了子进程里的 `extract` 入口；ADR-056 第 1 条把“父进程拼成文档以后照样用 `canonical.checked` 整份核对”留给抽取任务这一片。docs/09 第 1 节：慢路径 INTENT → FETCH → EXTRACT …；第 2 节：资源的 `ready` 是“该资源类型要求的基础产物可用”；第 3 节：去重键是阶段、项、输入哈希与管线版本；第 4 节：已存的原件不被重试覆盖，取消任务以后迟到的结果不能激活任何版本。docs/16 第 3 节：数据修改与下一阶段的任务在同一事务写入。docs/06：`content_versions` 的 `source_hash` 对抓取来的版本取原件的哈希，同一资源、`source_hash`、`parser_version`、`pipeline_version` 唯一，真正同内容复用旧版本；版本激活在同一事务里更新 `current_version_id`、`revision` 加一；`version_artifacts` 登记版本引用的原件与图片。docs/05：正文的幂等由资源、`source_hash` 与 `parser_version` 控制。`contracts/content.schema.json`：文档的 `source.captured_at` 必填。docs/31 第 5 节与 T007 的第 4 步：回执上这一项的标题先是链接，取到以后换成网页标题；回执跟进一次存入直到它结束（`frontend/apps/web/src/ingest.ts`）。

**决定。**

1. **何时排抽取任务。** 抓取任务把原件存下、资源指向它的那个写回里（`fetching._kept`），在同一事务里排一个 `extract` 任务：载荷 `resource_id`、`item_id`、`artifact_id`（只放引用），任务行带 `ingestion_id` 与 `item_id`，去重键 `extract:<item_id>:<原件的 SHA-256>:<抽取版本>`，至多 3 次。资源已不要原件（ADR-050 第 2 条）时不存原件，也不排，项照旧结束。`refreshResource` 重新抓到的（ADR-052）走同一个写回，同样排。
2. **项等抽取。** 存下原件时这一项留在 `processing`，由抽取任务结束它：抽取以后、不必抽取、失败到底，都是 `succeeded`（链接与原件都在），存入随各项计算。理由：回执跟进一次存入直到它结束；项若在抓取时就结束，回执在取到网页标题以前就停了，标题换不过来（第六片）。这一条改 ADR-050 第 1 条（项由抓取任务结束）与第 4 条（取到时项 `succeeded`）。
3. **管理员的操作与撤销**（照 ADR-050 第 4、5 条对抓取任务的做法）。
   - 管理员取消一个还没有结束的抽取任务以后，没有处理器再结束这一项：`getIngestion` 把它显示为 `cancelled`，存入按各项显示的状态计算；撤销照这样判断。
   - 一项有抽取任务时，显示跟随抽取任务，不再看抓取任务（那时它已成功）。抽取任务按去重键读：项、资源的原件的哈希、抽取版本。
   - 管理员重试失败的抽取任务时项已经结束（`succeeded`），不改回；成功时照第 6 条写版本。
   - 存入还有项在等抽取时可以撤销（`getIngestion` 是 `processing`）：它没有结束的任务（含抽取任务）一起取消，运行中的抽取的写回整个回滚，项 `cancelled`，资源照 ADR-050 第 5 条处理。
4. **一次尝试。**
   - 先读资源。下列情形不抽取，任务成功，这一项结束为 `succeeded`：资源不在了、不再是文章、指向的原件不是载荷里的那一个、已有正文版本（`current_version_id` 不空）。回收站里的资源照样抽取：它可以恢复，恢复以后就有正文。
   - 再读原件（`storage.read`，核对大小与哈希）。存储读不了时照任务的退避重试（`storage_unavailable`）；原件不可用、损坏时任务失败（`original_unavailable`、`original_corrupt`）。
   - 原件交给子进程的 `extract` 入口。`PARSER_TIMEOUT` 照退避重试。子进程的别的错误代码（`WARC_INVALID`、`NOT_HTML`、`AST_LIMIT_EXCEEDED`、`PARSER_CRASHED`、`PARSER_OUTPUT`）对同一个原件再试也一样，任务直接失败，错误码就是它。回答嵌套得深到父进程读不了的，也是 `PARSER_OUTPUT`。
   - 清洗时去掉网页里的 U+0000：浏览器在正文里忽略它，版本的 `jsonb` 也存不下它。这一条补全 ADR-056。
   - 父进程把回答拼成文档：`schema_version` 1.0；标题与语言是子进程给的；`source` 是 `{kind: 资源的 source_kind, url: 记录的 WARC-Target-URI, author, published_at, captured_at: 记录的 WARC-Date}`；块是子进程给的。整份用 `canonical.checked` 核对，不信子进程的输出；回答缺键、多键、清洗记录不是对象时是 `PARSER_OUTPUT`，核对不过时是它的代码（`AST_INVALID` 等），任务都失败。没有块的网页照样成为一个版本（正文过短的处理在第七片）。
   - 租约在子进程运行期间丢了，就什么也不写。
5. **记录的时刻。** 读原件时 `WARC-Date` 必须有，并且是 ADR-050 第 3 条写的样子（`YYYY-MM-DDThh:mm:ssZ`，真实的时刻），否则是 `WARC_INVALID`（WARC 1.1 要求每条记录都有它）。子进程把它作为 `captured_at` 回答。这一条补全 ADR-055 第 2 条。
6. **写回**（与任务成功同一事务）。先锁存入记录（`pipeline.lock_save`，与抓取、撤销同一顺序），再锁资源行，重新判断第 4 条的条件；等锁期间变了的，不写版本，只结束这一项。然后：
   - `content_versions` 加一行：
     - `canonical_ast` 是核对过的文档，`content_hash` 是 `canonical.document_hash`；
     - `source_hash` 是原件的 SHA-256，`raw_artifact_id` 是原件；
     - `parser_version` 是 `extract/<抽取版本> bs4/<beautifulsoup4 的版本>`，`pipeline_version` 是 `rules/1`（只有规则清洗，没有模型的结构操作）；
     - `cleaning_report` 是子进程的清洗记录加读入时用的编码；`fidelity_report` 是 `{}`：还没有结构操作，没有前后两版可核对；
     - `status` 为 `validated`，`author_kind` 为 `parser`。
     同一资源、原件与两个版本号已有一行时用那一行，不多建。
   - `version_artifacts` 登记原件（`source`）。
   - 资源：`current_version_id` 指向这个版本，`processing_state` 为 `ready`，`revision` 加一，`content_language` 是网页的语言（为空时不改）。
   - 这一项结束为 `succeeded`，存入随之。
   标题仍是链接，换成网页标题在第六片。任务被取消或租约丢了，写回整个回滚（worker 的围栏），迟到的结果不激活任何版本。
7. **失败到底**（任务的 `when_failed`：直接失败、重试用完、处理出错 3 次）。资源还没有正文版本、仍是 `partial` 时改为 `failed`（docs/09 第 2 节：这一类型要求的正文不可用）；链接与原件都留着（`getAsset` 可以下载原件）；这一项结束为 `succeeded`。管理员重试失败的抽取任务（`admin_job_action`）成功时照第 6 条写，资源成为 `ready`。
8. **测试。** 抽取任务的测试用真实 PostgreSQL 与真的子进程；抓取照 ADR-050 第 7 条用本机受控站点或替身，不连公网。`tests/conftest.py` 的 `stages` 与端到端测试的 worker（`tests/e2e/backend.py`）加上抽取任务，替身的网页因此在那些测试里也被抽取；抓取任务的测试（`test_fetch_job.py`、`test_refresh_api.py`）跑完抓取再跑抽取，资源最后是 `ready`。
9. **不在本片。**
   - 标题换成网页标题，回执的端到端测试改用受控文章页（第六片，T007 的第 4 步）。
   - 正文过短降为网址（docs/09 2.0，第七片）。
   - `getContent`、图片本地化，以及使用者自己重试抽取（阅读器那一片）。
   - 已有正文版本的资源再抓到新原件时建候选版本（docs/09 第 4 节）。
   - M1 里存下的生成文章补建版本。

**代价。**
- 文章项要等抽取（起一个子进程，通常不到一秒）才结束，回执上“处理中”多这么一会儿。
- 抽取失败不在回执上显示（项 `succeeded`），只在资源的状态（`failed`）与任务记录上；在阅读器那一片以前，只有管理员能重试。
- 回执每读一次，多按去重键查一次每一项的抽取任务（经资源与原件）。
- 管理员取消抽取任务以后，项与存入的记录停在 `processing`，显示由任务的状态决定，记录由以后清理任务行的任务补写（与 ADR-050 相同）。
- 每次抽取把原件整个读进内存（网页至多 10 MiB，加记录头）。
- `parser_version` 带着解析库的版本：升级 beautifulsoup4 以后，同一原件再抽取会建新的版本，不复用旧的。

**验收。** `tests/security/test_extract_job.py` 用真实 PostgreSQL 与本机受控站点验收：
- **排任务。** 存入一篇文章链接，抓取写回的同一事务里排了抽取任务（载荷、任务行的存入与项、去重键按上面的写法独立算出、至多 3 次），项与存入在抽取以前仍是 `processing`，资源 `partial`。
- **写版本。** 抽取以后有一个正文版本：`canonical_ast` 通过 `canonical.checked`，各列按第 6 条；来源是重定向以后的地址、记录的时刻、网页的作者与发布时间；原件登记在 `version_artifacts`；资源 `ready`、`current_version_id` 指向它、`revision` 加一、`content_language` 是网页的语言（网页没有语言时不改）、标题不变；项 `succeeded`、存入 `completed`。
- **不抽取。** 同一个任务再跑一次不多建版本；版本在而资源没有指向它时用它。资源已删除（永久）、不再是文章、指向别的原件、已有版本时不建版本，项照样 `succeeded`；在回收站里照样建。子进程运行期间资源变了，不写版本，项照样结束；租约丢了什么也不写。
- **失败。**
  - 不是 HTML 的网页：任务 `failed`、错误码 `NOT_HTML`，资源 `failed`，项 `succeeded`、存入 `completed`。
  - 超出界限是 `AST_LIMIT_EXCEEDED`。
  - 子进程超时重试，3 次以后失败。
  - 存储读不了时重试，3 次以后失败；原件损坏、不可用时失败。
  - 子进程的回答缺键、多键、清洗记录不是对象、编码不是字符串、块的哈希不对、id 重复、时刻不合格式，都失败、不写版本。
  - 失败到底只把还是 `partial`、没有版本的资源改为 `failed`。
- **取消与重试。** 撤销存入取消它的抽取任务、项 `cancelled`；运行中被取消的抽取不写版本。管理员取消排队的抽取任务以后回执显示这一项 `cancelled`、存入结束，撤销回 409。管理员重试失败的抽取任务成功以后资源 `ready`。
- **单元测试。**
  - `tests/unit/test_content_page.py`：缺少、格式不对、日期不存在的 `WARC-Date` 都是 `WARC_INVALID`。
  - `tests/security/test_content_sandbox.py`：子进程回答 `captured_at`；嵌套过深的回答是 `PARSER_OUTPUT`。
  - `tests/unit/test_content_extract.py`：U+0000 不出现在标题、正文与地址里。
- **变更测试。** 去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/extracting.py`（新，抽取任务）、`backend/app/fetching.py`（排任务，项留着）、`backend/app/pipeline.py`（`lock_save` 给出存入）、`backend/app/api/ingestions.py`（回执与撤销跟随抽取任务）、`backend/app/content/page.py` 与 `child.py`（`WARC-Date`）、`backend/app/content/extract.py`（U+0000）、`backend/app/content/sandbox.py`（嵌套过深的回答）、`backend/app/cli.py`、`tests/conftest.py`、`tests/e2e/backend.py`、测试（`tests/security/test_extract_job.py` 新，`test_fetch_job.py`、`test_refresh_api.py` 与别的跑全部阶段的测试按资源成为 `ready` 改）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-059｜T007 第六片：取到网页标题以后，资源的标题从链接换成网页标题｜接受

**背景。** docs/31 第 5 节：回执每一项显示标题，“先是链接，取到后换成标题”。存入建资源时标题是项写下的链接（`pipeline.title_of`，至多 500 字符）；`getIngestion` 的项标题是资源的（ADR-037）。ADR-058 第 2 条让文章项等抽取结束，回执因此跟到抽取写回；第 6 条写版本时标题不变，换标题留给本片。T007 第 4 步：用受控页面（网页标题与链接不同）在端到端测试里验证；T001 与原型比回执行的端到端测试改用受控文章页、延迟返回正文：先比类型标记、标题与说明，放行抓取、两端完成以后再比状态（ADR-038）。原型没有后端，标题一直是链接。

**决定。**

1. **何时换。** 抽取任务的写回写好版本、让资源指向它时（ADR-058 第 6 条；同一条语句，`revision` 只加一），资源的标题换成文档的标题，下面两条都满足才换：
   - 资源的标题仍是这次存入给它的：项写下的链接（`ingestion_items.input_url`，不是改写过的 `original_url`）按 `pipeline.title_of` 得出的那一个。使用者改过的标题（以后的 `updateResource`）不动。同一链接再次存入合并进来时不改标题，不影响判断。
   - 文档的标题是网页给的：不等于文档来源的地址。网页没有 `<title>`、也没有标题块时，清洗用记录的地址作标题（ADR-056），这时保留链接，不换成重定向以后的地址。
   文档标题至多 500 字符（`contracts/content.schema.json`），与资源标题的上限相同，不再截断。不必抽取（ADR-058 第 4 条）、等锁期间资源变了、抽取失败时都不换。
2. **回执。** 项在抽取写回的同一事务里结束（ADR-058 第 2 条），回执最后一次读到的就是网页标题；前端按每次读到的项标题画（`Receipts.tsx`），不用改。搜索结果读资源的标题，随之改变。
3. **在网址里找**（`scope=urls`，`/网址`；docs/13：在原始链接、标题、域名、备注里匹配）。以前文章的标题就是写下的链接，链接里别的文字的字（路径、查询里的中文）靠标题找到；资源存的链接是改写过的 URI（`links.openable`：这些字按 UTF-8 百分号转义），换了标题以后就找不到了。所以在链接里找每个词时，既按写下的样子找，也按链接存它的样子找：URI 照原样容纳的字符（字母、数字、`-._~!$&'()*+,;=:@/?#%`）不变，别的字符按 UTF-8 转义成小写的 `%xx`（链接按小写比较）。只在 `scope=urls` 的链接这一处；词本身仍只在查询里，作为参数传入。
4. **测试的替身网页。** `tests/conftest.py` 的 `PAGE_TITLE` 是替身网页的标题；跑全部阶段的测试里，文章的标题最后是它。只看存入本身给的标题的测试（ADR-037：worker 之前与之后一样；标题至多 500 个字符）只跑存入的任务（`pipeline.HANDLERS`），再跑全部阶段时文章的标题是 `PAGE_TITLE`。
5. **端到端测试**（T007 第 4 步）。
   - 与原型比回执行（ADR-038）：同一篇文章链接，worker 停住时比类型标记、字符、标题（两边都是链接）与说明；放行以后两边都完成，再比状态。那时产品的标题是受控页面的标题（端到端测试的替身网页 `tests/conftest.py` 的 `PAGE`，标题与链接不同），原型仍是链接：这是 docs/31 第 5 节要的差别。
   - 存入以后用搜索找回的测试：结果的标题是网页标题。
   - 别的端到端测试存的文章链接只看状态，不改。
6. 不改接口、表、列、命令、枚举值。这一条改 ADR-058 第 6 条的“标题仍是链接”与它验收里的“标题不变”，补全 ADR-023 交给 T037 的 `scope=urls`。

**代价。**
- 资源的标题在抽取写回时变一次：使用者那时看着的回执，标题从链接变成网页标题。
- 标题由网页决定；网页标题不好时要使用者自己改（编辑资源在以后的任务里）。
- “仍是这次存入给的”只比文字：使用者恰好把标题改成链接本身时，也会被换掉。
- 国际化域名的主机名存成 punycode，不是百分号转义：文章换了标题以后，按主机名里的中文在 `scope=urls` 里找不到它（`scope=all` 仍按存入的原始输入找得到）。
- `scope=urls` 每个词在每条链接里多找一次。

**验收。** `tests/security/test_extract_job.py` 用真实 PostgreSQL 与本机受控站点：
- 抽取以后资源的标题是网页的 `<title>`，`revision` 只加一；回执的项标题随之。
- 网页没有 `<title>` 时是第一个标题块的文字；两者都没有时标题仍是链接，重定向以后也不换成最终地址。
- 抽取以前标题已经不是链接（被改过）时保留。
- 写下的链接与资源的 `original_url` 不同（查询里的方括号被转义）时照样换。
- 不必抽取、等锁期间资源变了、抽取失败时不换。
- `tests/security/test_search_api.py`：`scope=urls` 按转义的样子找到链接里的中文、带查询的词、转义本身，大小写不论；主机名里的中文、别的字找不到；备注里写着的转义不当作它转义的字。`tests/security/test_ingestions_api.py`：另一种文字的链接跑完全部阶段以后，`scope=all` 与 `scope=urls` 都找得到。
- 端到端：`tests/e2e/ingest.spec.ts` 按第 3 条。
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/extracting.py`、`backend/app/api/search.py`、`tests/conftest.py`、`tests/security/test_extract_job.py`、`tests/security/test_search_api.py`、`tests/security/test_ingestions_api.py`、`tests/e2e/ingest.spec.ts`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-060｜T007 第七片：正文过短的网页按网址保存｜接受

**背景。** docs/09 的 2.0 增补与 docs/11：抓取并清洗后正文少于 500 个字符时，按网址（`website`，`bookmark`）保存，不当文章；阈值与 Mozilla Readability 的默认值 charThreshold=500 一致（S12）。docs/02 第 1 节：类型在存入时确定，之后只能改子类型。docs/31 第 2 节：`/网页` 是“按文章处理，抓正文并存整页快照”，命令带 `hints.type_hint` 为 `article`（`contracts/commands.json`）。ADR-058：文章项等抽取结束，存入到那时才结束；第 4 条：没有块的网页照样成为一个版本，正文过短留给本片。ADR-059：标题换成网页标题。

**决定。**

1. **怎么数。** 正文的字符数是核对过的文档里每一个块（含嵌套的，`canonical.walk` 走到的）的 `text` 的 Unicode 字符数之和。容器块（列表、引用）自己的 `text` 为空，不重复数；代码、表格（单元格之间的制表符与换行也算）、公式、引用里的字都算。Readability 数的是正文节点 `textContent` 的长度（UTF-16 码元），中文与常用字符两者一样，只在补充平面的字符上差一。
2. **何时按网址保存。** 抽取任务的写回里，锁下再判断（ADR-058 第 6 条）之后，正文少于 500 个字符、存入请求没有指明文章（`hints.type_hint` 不是 `article`）时：
   - 不写正文版本；
   - 资源改为 `website`、`bookmark`，`processing_state` 为 `ready`（网址要求的基础产物是链接），`revision` 加一；标题照 ADR-059 换成网页标题，`content_language` 照 ADR-058 第 6 条写；
   - 原件留着（`source_artifact_id` 不变，`getAsset` 可以下载）；
   - 这一项结束为 `succeeded`，存入随之。
   这一步仍在存入之内（项等抽取，ADR-058 第 2 条），类型是在存入时定下的，不违反 docs/02 第 1 节。
3. **指明是文章的不降。** 用 `/网页` 或接口带 `hints.type_hint: article` 存入的，正文再短也照 ADR-058 写版本、仍是文章：使用者说了按文章处理。
4. **回执。** `getIngestion` 的项类型是资源的（ADR-037），回执最后一次读到的就是网址的类型标记与网页标题；前端不用改。
5. **测试的替身网页。** 跑全部阶段的测试里，替身网页（`tests/conftest.py` 的 `PAGE`、`tests/security/test_fetch_job.py` 的 `PAGE`）与抽取任务测试的文章页，正文都至少 500 个字符，仍是文章；正文过短另有测试。
6. 不改接口、表、列、命令、枚举值。

**代价。**
- 只数字数：500 个字符的导航残留与 499 个字符的短文，前者成为文章、后者成为网址。
- 中文的 500 个字比英文的 500 个字母内容多得多，阈值不分语言。
- 回执上这一项的类型标记在抽取完成时从网页变成网址。

**验收。** `tests/security/test_extract_job.py` 用真实 PostgreSQL 与本机受控站点：
- 正文 499 个字符的网页：没有版本，资源 `website`、`bookmark`、`ready`，`revision` 加一，标题是网页标题，原件还在；回执的项类型是网址，项 `succeeded`、存入 `completed`。
- 正文恰好 500 个字符的仍是文章，写版本。
- 字符只在嵌套的列表项里的，照样数到。
- 用 `hints.type_hint: article` 存入的短网页仍是文章，写版本。
- 按网址保存以后，同一个任务再跑一次什么也不改。
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/extracting.py`、`tests/conftest.py`、`tests/security/test_extract_job.py`、`tests/security/test_fetch_job.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-061｜T007 第八片：模型的结构操作先核对、再应用，结果整份再核对｜接受

**背景。**
- docs/10 第 4 节：模型只能提出五种结构操作；代码、表格、公式先冻结；应用以后核对冻结块哈希不变、非排除正文文本守恒、块覆盖完整、链接映射保留、无重复或悬空引用；保真失败时回退规则版本。
- docs/36 第 4 节：冻结哈希不含代码块的 `language`。
- `prompts/structure.md`：冻结块只许 `set_code_language`；“服务端会校验文本守恒、块覆盖与冻结块的哈希，不合格的操作被拒绝”。
- `contracts/structure_ops.schema.json`：“不在白名单内的输出整体作废”。docs/12 第 6 节：模型输出格式不合法时最多请模型重出一次，仍不合法就整体丢弃，不做宽松解析。
- docs/05：保真失败产生 `CONTENT_REVIEW_REQUIRED`，不激活破损版本。ADR-056 第 10 条：结构操作的 `fold` 也记在 `attrs.folded`。ADR-054：`fidelity.preserved`。

本片只做核对与应用（`app.content.structure`，纯函数，不碰数据库与模型）；请模型、写版本的结构任务在下一片。

**决定。**

1. **回复的核对**（`parsed`）。按合同严格核对：不许别的字段，不转换类型（只有 `level`：没有小数部分的数，写成 `2.0` 或按 Decimal 读出的 `2`，照 JSON Schema 2020-12 算整数），模式整串匹配；`source_version_id` 必须是问的那个版本；合同里各操作的条件（`set_code_language` 要有 `language`、只点一个块；`set_heading` 要有 `level` 字段，可以是 null；`language` 给了就是字符串）。不合格时整个回复作废（`STRUCTURE_OUTPUT`），一个操作也不应用；下一片照 docs/12 第 6 节请模型重出一次。
2. **逐个操作的核对**（文档允不允许）。按回复的顺序；不允许的只拒绝那一个，记下代码，其余照样应用：
   - 点名的块都在文档里，给了“模型看过的块”时还要在其中（`unknown_block`；下一片只给模型看一部分块）；一个操作里不重复，也没有被前面应用了的操作点过名或合并掉（`named_twice`）。
   - 冻结块（`code`、`math`、`table`，不论嵌在哪里）与含冻结块的块，只有 `set_code_language` 能点名（`frozen`）；`set_code_language` 只能点名代码块（`not_code`）。
   - `set_heading`：段落或标题（`not_text`），`level` 不是 null（`no_level`）。
   - `merge_adjacent`：至少两个、都是段落（`not_text`），同一个父块下按给的顺序紧挨着（`not_adjacent`），都没有折叠或建议排除（`folded`）。
3. **应用。**
   - `set_heading`：块的类型改为 `heading`，`attrs.level` 为给的层级，别的属性（行内标记）留着。
   - `merge_adjacent`：合进第一个段落（id 与来源位置用它的）。文字依次接上：接口两边的字符都是宽字符（East Asian Width 为 W 或 F，中日韩文字）时直接接，否则加一个空格；后面各段的行内标记按接上以后的位置平移；其余段落从父块里去掉。
   - `fold`：`attrs.folded` 为 true；`exclude_suggestion`：`attrs.excluded` 为 true。块都留着（阅读器默认收起，可以展开），不删任何文字。
   - `set_code_language`：`attrs.language` 为给的标注。
   改过的块重新算 `content_hash`。
4. **结果整份再核对**，有一条不过就整个不要（`CONTENT_REVIEW_REQUIRED`）：
   - 冻结块的冻结哈希与顺序不变，全部文字（不计空白）不变（`fidelity.preserved`）；
   - 块覆盖：原版本的每个块要么还在、顺序不变，要么被合并进前面的块，没有新块；
   - 链接映射：全部链接标记的地址按文档顺序不变；
   - `canonical.checked`：id 在版本里唯一，哈希对得上，各类型的属性合格。
   第 2、3 条的规则本来保证这些成立；这一步防的是实现出错时把破损的正文写成版本。
5. **结果。** 应用以后的文档；应用了哪几个操作（在回复里的位置）；拒绝了哪几个，各自的代码。操作的理由与依据不进文档。
6. 不改接口、表、列、命令、枚举值。`attrs.excluded` 是 `attrs` 这个开放对象里的属性，与图片的 `image_state: excluded` 无关。

**代价。**
- 不合规的操作只拒绝它自己：一个回复里有一个操作点错了块，其余照样采用。每个操作单独核对、彼此独立，合规的仍有用；“整体作废”只用于不合合同格式的回复。
- `exclude_suggestion` 不删块：建议排除的块留在正文里（阅读器收起），它的文字照样能搜到。
- 合并时加不加空格只看接口两边的字符，中英混排处可能多一个或少一个空格（空白不计入文字守恒）。

**验收。** `tests/unit/test_content_structure.py`：
- 不合合同的回复（版本号、字段、类型、模式、数量、各操作的条件）整体作废；`level` 照 schema 读数（`2.0` 算整数，`2.5`、`true`、`"2"` 不算）；
- 每种操作照第 3 条应用；
- 每种拒绝照第 2 条，只拒绝那一个，其余照样应用；给了模型看过的块时，点名别的块被拒绝；
- 冻结块：除 `set_code_language` 以外不能点名代码、公式、表格，也不能点名含它们的块；`set_code_language` 以后冻结哈希不变；
- 给的文档不被改动；
- 应用出错（改了文字、丢了链接、多了块、块的顺序变了）时整个结果不要；
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/structure.py`（新）、`tests/unit/test_content_structure.py`（新）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-062｜T007 第九片：结构任务请模型提出结构操作，合格的结果另存为新版本｜接受

**背景。**
- docs/09 第 1 节：慢路径 INTENT → FETCH → EXTRACT → CLEAN → STRUCTURE → PERSIST；第 3 节：去重键是阶段、项或输入、输入哈希与管线版本；模型输出不合法时最多请模型重出一次，仍不合法就整体丢弃。docs/16 第 3 节：数据修改与下一阶段的任务在同一事务写入。
- docs/10 第 4 节：AI 的输入是“有限长度的块摘要加编号”，输出 `prompts/structure.md` 指定的操作；保真失败时回退规则版本，而不是多问模型几次。`prompts/structure.md`：输入包含块编号、类型、原文和“受保护”标记；`block_ids` 必须是输入里存在的编号。
- docs/05：AI 不可用时清洁正文不回滚；保真失败产生 `CONTENT_REVIEW_REQUIRED`，不激活破损版本。docs/06：版本激活在同一事务里更新 `current_version_id`、`revision` 加一；`source_hash` 是这次解析或编辑输入的指纹；同一资源、`source_hash`、`parser_version`、`pipeline_version` 唯一，真正同内容复用旧版本。
- docs/12 第 4 节与 ADR-031：模型调用只经 `generate.step` 与出口，按内容的路由槽决定发给哪个模型或不发；第 7 节：每次调用记 `ai_runs.result.output_valid`。ADR-044 第 3 条的意图任务（`app.ai.suggest`）是同样的做法。
- ADR-058：抽取任务写出资源的首个正文版本（`rules/1`，作者为解析器），资源 `ready`。ADR-061：结构操作的核对与应用（`app.content.structure`）。

**决定。**

1. **排队。** 抽取任务的写回把版本设为当前版本时，在同一事务里排一个结构任务（`structure`）：载荷是资源、版本与存入的人（存入记录的 `created_by`，模型调用记在这个人名下），去重键是 `structure:<版本 id>:<提示词版本>`；任务不挂在存入记录与项上（项已经随抽取结束）。存成链接（ADR-060）的不排。
2. **一次尝试。**
   1. 读版本，以及它是不是资源的当前版本；不是了（有了更新的版本）或资源不在了，什么也不做，任务成功。
   2. 请模型：`generate.step`，用途 `structure`，提示词版本 `structure-v2`。内容照别的生成任务路由：没有模型、生成关着、内容不许交给任何模型，都不问，任务成功，规则版本照旧；连接器的模型让任务等待（T052）。请求是 `prompts/structure.md` 加合同的 schema，再加版本号与给模型看的块：按文档顺序最多 `MAX_BLOCKS`（200）个，每个有编号、类型、父块编号、是否受保护（冻结块或含冻结块）、标题的层级、清洗是否已折叠，以及正文的前 `CLIP`（200）个字符。请求由 `generate.step` 读到的内容做成；读到的已经不是这个版本（哈希不同），回复不应用，任务成功。
   3. 回复要合合同、是这个版本的（ADR-061 第 1 条）；不合格就再问一次，还不合格任务失败（`invalid_output`），记一条不含内容的警告，规则版本照旧。
   4. 应用（ADR-061），只许点名给模型看过的块；一个也没应用、或者应用了却没有改变正文（文档哈希与规则版本相同，docs/06：同内容复用旧版本），就什么也不写，任务成功。结果保真核对不过（`CONTENT_REVIEW_REQUIRED`），任务失败、不再问模型，规则版本照旧是当前版本；这次调用的输出仍记为合格（它合合同，是应用出了错）。
   5. 写回：锁资源的行，版本仍是当前版本时，把结果写成新版本并设为当前版本，资源的 `revision` 加一；资源的状态、标题不变。新版本：`validated`，作者 `parser`，原件同一个；`source_hash` 是这次的输入，即规则版本的内容哈希；`parser_version` 与规则版本相同；`pipeline_version` 是规则版本的加上提示词版本，即 `rules/1 structure-v2`；清洗报告是规则版本的，加上 `structure`：调用记录的 id、提示词版本、应用了的操作（类型、块、层级或语言，不含理由与依据）、拒绝了的（位置与代码）。同一个键的版本已经有了就复用。调用的输出合格记在同一事务里。
3. 模型没有给出可读的回复（连不上、超时、非 2xx 等，`suggest.UNANSWERED`）时按任务的尝试次数稍后再试；别的拒绝（预算、策略）任务失败。调用的计数与标记同意图任务：每次问之前数这个任务没被采用的回复，到了两次就不再问；租约过期时，回收任务的进程看到两次回复都没被采用，也把任务记为 `invalid_output`（同一条警告），不记为租约过期。
4. `techvault worker` 处理结构任务。不改接口、表、列、命令、枚举值：任务类型与用途都是文本列的值；作者仍是 `parser`（模型只提出操作，写版本的是服务端，T007 验收里“作者为 ai”说的是 M1 生成文章的补建）。

**代价。**
- 每个抽取成功的网页都排一个结构任务；工作区没有可用的模型时它马上结束，不调用模型。
- 网页正文的摘要按路由交给模型：工作区允许远程模型、资源是公开内容时就会发给远程模型；正文里的敏感信息检测在 T045，到那以前只靠资源自己的策略与工作区的开关。
- 只给模型看前 200 个块、每块前 200 个字：更长的文章后面的块不会被整理；给模型看的是摘要，判断可能不准，所以只许做白名单里的结构操作。
- 结构版本保真不过时任务记为失败，资源仍是 `ready`、用规则版本；界面上的提示（`CONTENT_REVIEW_REQUIRED` 的文案）在阅读器那一片做。

**验收。** `tests/security/test_structure_job.py`（假模型作为远程模型）：
- 抽取以后排一个结构任务，载荷与去重键照第 1 条；存成链接的不排；
- 请求只有提示词、schema、版本号与给模型看的块，块的字段与截断照第 2 条，只给前 200 个；
- 合格的回复写成新版本并设为当前版本，`revision` 加一，报告记应用与拒绝；
- 点名没给模型看过的块被拒绝；
- 不合格的回复（包括版本号不对的）再问一次，两次都不合格任务失败、版本不变、有警告；租约过期以后回收进程照记录判失败；
- 保真核对不过任务失败、规则版本仍是当前版本；
- 没有模型、版本已不是当前版本（读的时候，或问模型期间变了）、读到的内容不是这个版本，都不写；再跑一次复用同一个键的版本；模型没有回复时稍后再试；
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/structuring.py`（新）、`backend/app/extracting.py`、`backend/app/cli.py`、`backend/app/prompts/structure.md` 与 `backend/app/contracts/structure_ops.schema.json`（指向仓库里的文件的链接）、`tests/security/test_structure_job.py`（新）、`tests/unit/test_cli.py`、`tests/e2e/backend.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-063｜T007 第十片：抽取失败的文章经 `refreshResource` 重新抽取｜接受

**背景。**
- T007 的验收：“解析失败时用户的原始输入仍在，可以重试。”ADR-058：抽取失败到底时资源为 `failed`，链接与原件都留着，项照样 `succeeded`；第 6 条只给了管理员的重试（`admin_job_action`）。`retryJob` 只重试失败的存入任务（ADR-040）。
- ADR-052：`refreshResource` 的 `content` 目标是“更新外部信息”：重新抓取受阻的文章；第 2 条把“已有原件”列为 409。docs/07 第 2 节：`refreshResource` 按目标更新元数据或派生内容。正文版本是原件的派生内容（docs/10 的四层不变）。

**决定。**

1. **`content` 目标也重新抽取。** 资源是文章、已有原件、还没有正文版本、不在回收站（`library_state` 不是 `deleted`，`deleted_at` 为空），它最新的抽取任务（载荷的 `resource_id` 是它，按建立时刻取最后一个）是 `failed`，并且还没有做满 12 次（ADR-040 的总数）：这个抽取任务改回 `queued`，界与 ADR-052 第 3 条相同（已做的次数不清零，`max_attempts` 改为已做的次数加 3 与 12 中较小的一个，错误码与租约清掉，只锁任务这一行，锁住以后先确认会话仍然有效），回 202，`JobReceipt` 指向这个抽取任务。
2. 没有原件的文章照 ADR-052 重新抓取，两条互不重叠（有没有原件）。有原件时，不满足第 1 条的任何一条（有了版本、在回收站、没有抽取任务、任务行已清理、任务在排队、等候、运行、成功或已取消、次数用完）都回 409 `invalid_state`，什么也不改。ADR-052 第 2 条的“已有原件回 409”因此只对没有失败的抽取任务的资源成立。
3. **之后。** 抽取任务照 ADR-058 运行：读出版本时资源 `ready`、标题照 ADR-059、排结构任务（ADR-062）；正文太少照 ADR-060 存成链接；又失败到底，资源仍是 `failed`。重新抽取期间资源仍是 `failed`（项早已结束，回执不受影响），直到任务结束。
4. 不改接口、表、列、命令、枚举值。

**代价。** 重新抽取期间资源的状态不变，等以后的资源页按任务的状态显示“处理中”。任务行按保留期清理以后，不能再经这个接口重新抽取（同 ADR-052）。

**验收。** `tests/security/test_refresh_api.py`：抽取失败到底（解析子进程三次超时）的文章，`refreshResource` 回 202、指向抽取任务，任务 `queued`、错误码清空、`max_attempts` 按界，资源在任务结束以前仍是 `failed`；任务处理以后资源 `ready`、有了版本；做满 12 次以后 409；不是文章、有了版本、在回收站、抽取任务在排队、等候、运行、成功或已取消、没有抽取任务、更晚的抽取任务成功了，都回 409，任务与资源不变；有原件时即使抓取任务失败了，重做的也是抽取。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/resources.py`、`tests/security/test_refresh_api.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-064｜T007 第十一片：Markdown 原件转成块（解析子进程的 `markdown` 入口）｜接受

**背景。**
- ADR-039：生成的文章（`generated_content`）的 Markdown 原样留在存入记录里，作为 AI 生成内容的原件；它的正文版本由建立正文版本的阶段（T007、T033）从这份原件做出。T007 的验收：M1 里存下、还没有正文版本的生成文章，从存入记录的原件补建首个正文版本（规范 AST，原件保真）。T033 依赖 T007，同一个转换以后也用于上传的 Markdown。
- docs/10 第 6 节：Markdown 用真正的 Markdown 解析器，不用正则全文替换标题；禁用内联 HTML 执行；代码围栏原样保留。
- ADR-055 到 ADR-057：解析在有界的子进程里做（`app.content.child`：内存、CPU、输出有界，不联网、不写文件），网页清洗成块（`extract.extract`），块的形状、行内标记、表格与代码的规则、AST 的界都在那里。

**决定。**

1. **解析器。** 后端新增依赖 `markdown-it-py`（CommonMark 的 Python 实现，MIT 许可，只依赖 `mdurl`），用它的 `js-default` 预设：原始 HTML 关闭（写在 Markdown 里的标签、注释照文字显示，不成为元素），表格与删除线打开，裸地址不自动成为链接，不做排版替换。
2. **入口。** 解析子进程加 `markdown` 入口（`backend/app/content/markdown.py`）：输入是 UTF-8 的 JSON `{"title": 字符串, "markdown": 字符串}`；Markdown 由解析器渲染成 HTML，放进只有标题与一个 `<article>` 的页面，再由 `extract.extract` 按 ADR-056、ADR-057 转成块，回答与 `extract` 入口相同的标题、语言、作者、发布时间、块与清洗记录（没有地址、抓取时刻与编码）。页面没有自己的地址：相对地址的链接与图片不当作地址（链接的文字、图片的替代文字照留），绝对的 http(s) 与 `mailto` 照旧。标题照 `extract` 的规则：给的标题（空白折叠），空的取第一个标题块，都没有时为空（规范 AST 的标题不能为空，由写版本的那一片补上资源的标题）。输入不是这个形状（不是 UTF-8、不是 JSON 对象、嵌套深得 Python 读不了、少了或多了字段、字段不是字符串、字符串里有落单的代理码点）时回 `MARKDOWN_INPUT`（固定代码，不含内容），同 `WARC_INVALID` 一样是子进程自己的错误代码。
3. **保真。** 渲染出的页面没有导航、广告标记、隐藏的元素，正文是整个 `<article>`：Markdown 里的每段文字都成为块；代码围栏的内容逐字是代码块的 `raw_code`，信息串的第一个词是语言；表格、引用、列表、分隔线、图片照 HTML 的规则；行内代码、删除线、链接是标记，粗体、斜体不成为标记（与网页的清洗相同）。U+0000 照 CommonMark 换成 U+FFFD。
4. **界。** 解析器的块嵌套有上限（`maxNesting`，`js-default` 的 100），到了上限它略去更深的内容（嵌套 100 层的引用，里面的字全部没有了，剩下空的引用）。所以解析出的记号有一个的层级到了上限减一就整篇拒绝，`AST_LIMIT_EXCEEDED`，不截断。这个上限比 AST 的深度界（32 层）深得多，正常的文档先碰到 AST 的界，同样整篇拒绝；这一条只防解析器略去内容以后剩下的空块被当成全文。行内的嵌套到上限时解析器把余下的字照文字读，不丢字。别的界（块的字数、子块、块数、DOM 深度）照 ADR-056。
5. 本片只做转换（子进程的入口与它的测试），不写版本：写版本的任务、`author_kind` 的 `ai` 在后面的片。不改接口、表、列、命令、枚举值。

**代价。**
- 多一个生产依赖（纯 Python）。
- 先渲染成 HTML 再清洗，比直接从语法树建块多一步，但块的形状、界与标记只有一套规则。网页清洗的“短的关注提示折叠”也作用于 Markdown 里同样的句子（折叠不删字）；链接与图片的 `title` 不保留（同网页）。
- 数学公式（`$…$`）、脚注、任务列表不是 CommonMark 的语法，照文字保留。

**验收。** `tests/unit/test_content_markdown.py`：各种 Markdown 结构转成的块（ATX 与 setext 标题、软换行与硬换行、行内代码与删除线的标记、粗体斜体只留字、绝对与相对的链接和图片、`mailto`、尖括号自动链接、实体、有序与无序的嵌套列表、嵌套引用、分隔线、表格）；代码围栏（信息串、波浪线、围栏里的围栏、没有闭合）与缩进代码逐字保留；写在 Markdown 里的 HTML（脚本、HTML 块、行内标签、注释、像素图）是文字，清洗记录为空；标题（照给的、折叠空白、取第一个标题块、都没有时为空）；一篇 AI 写的文章金标准逐块比对，保留率 100%；嵌套到解析器上限的引用与列表整篇拒绝（同时证明解析器自己会略去），AST 深度界内保留、界外拒绝；行内嵌套过深照文字保留；块数、字数过界拒绝；十四种不合形状的输入回 `MARKDOWN_INPUT`。`tests/security/test_content_sandbox.py`：经子进程转换一篇、不合形状的输入回 `MARKDOWN_INPUT`。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/markdown.py`（新）、`backend/app/content/child.py`、`backend/pyproject.toml`、`uv.lock`、`tests/unit/test_content_markdown.py`（新）、`tests/security/test_content_sandbox.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-065｜T007 第十二片：正文版本的作者加 `ai`｜接受

**背景。**
- ADR-039：生成的文章（`generated_content`）的正文版本由建立正文版本的阶段从存入记录里的 Markdown 做出，作者记为 AI；“到那时由那个任务的 ADR 给 `content_versions.author_kind` 加 `ai`”。T007 的验收：补建的首个正文版本“作者为 ai”。
- `database/001_initial.sql` 里 `content_versions.author_kind` 只能是 `parser` 或 `user`，写不进 `ai`。
- `database/README.md`：第一次部署之后，表结构的修改一律追加新的迁移文件；在此之前（还没有任何部署过的库）的勘误直接改 `001_initial.sql`，并在本文件记录。代理没有部署过任何实例（AGENTS.md：不部署）。

**决定。**

1. `content_versions.author_kind` 的 CHECK 改为 `IN ('parser','user','ai')`。
   - `ai`：版本的文字是生成模型写的，解析器只把它原样转成规范 AST（生成的文章，ADR-039、ADR-064）。
   - 模型对网页正文提出的结构操作（ADR-061、ADR-062）不写文字，那样的版本仍是 `parser`。
   - 使用者编辑出的版本是 `user`，不变。
2. **迁移方式。** 照 ADR-011、ADR-016 直接改 `database/001_initial.sql`；迁移 0001 原样执行它（`backend/app/migrations/sql/0001_initial.sql` 是指向它的链接），`schema_metadata` 仍是 `0001`。
   - 照 M1 的里程碑报告在本机试用时建好的库，结构里没有 `ai`，有两种办法：重建；或者由迁移角色执行一句：
     ```sql
     ALTER TABLE content_versions DROP CONSTRAINT content_versions_author_kind_check, ADD CONSTRAINT content_versions_author_kind_check CHECK (author_kind IN ('parser','user','ai'));
     ```
     约束名是 PostgreSQL 给列上的 CHECK 起的默认名。
3. 不改接口（OpenAPI 里没有这一列）、命令、`contracts/enums.json`（没有作者的枚举）。

**代价。** 已经按 M1 建好的试用库要手动执行上面那一句，或者重建；否则写 `ai` 版本的任务会因 CHECK 失败。

**验收。** `validation/test_database_live.py`（规格校验的 db 档，PostgreSQL 17 实机）：`parser`、`user`、`ai` 都能写；`model`、`AI`、空串仍被拒绝。

**影响的文件。** `database/001_initial.sql`、`validation/test_database_live.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-066｜T007 第十三片：生成文章的首个正文版本（`markdown` 任务）｜接受

**背景。**
- ADR-039：生成的文章存成 `article`（`source_kind` 为 `ai_generated`、`processing_state` 为 `partial`），Markdown 原样留在存入记录的原始载荷里（`ingestions.raw_payload` 的 `generated_content`），作为原件；它的正文版本由建立正文版本的阶段从这份原件做出，作者记为 AI。这一项在建好资源时就 `succeeded`。
- ADR-064：解析子进程的 `markdown` 入口把标题与 Markdown 转成块。ADR-065：`content_versions.author_kind` 有了 `ai`。
- ADR-058：网页的抽取任务怎样读原件、核对子进程的回答、在资源的锁下写版本并设为当前版本；ADR-062：网页的规则版本以后排结构任务。

**决定。**

1. **排队。** 存入任务建好生成的文章时，在同一个事务里排一个 `markdown` 任务：
   - 载荷是 `{resource_id, ingestion_id}`；
   - 去重键是 `markdown:<资源>:<Markdown 的 SHA-256>:1`（阶段、对象、输入的哈希、管线版本，docs/09 第 3 节）；
   - 不挂在存入或项上（`ingestion_id`、`item_id` 为空）：项照 ADR-039 已经结束，回执不变。
2. **一次尝试。**
   - **读。** 读文章：不在了、不再是文章、不再是 `ai_generated`、已经有正文版本的，什么也不做，任务成功。回收站里的照样做，它可能被恢复。再从载荷里的存入读 `generated_content` 的 `markdown`、`title`、`producer`：读不到 Markdown 的，任务失败，`original_unavailable`。
   - **转换。** 在事务之外交给解析子进程的 `markdown` 入口（ADR-064）。
   - **核对。** 子进程的回答拼成文档以后整份核对（`canonical.checked`），不信子进程。文档的各项：
     - 来源：`ai_generated`，没有地址；作者是 `producer`（没有时为空）；抓取时刻是存入的时刻（UTC，到秒）。
     - 标题：回答的标题（存入的标题折叠空白，空的取第一个标题块）；还是空的，取第一个有字的块的第一行，最多 500 字。
   - **写回。** 在文章的锁下，它仍然没有正文版本时，写版本并设为当前版本：
     - 版本 `validated`，`author_kind` 为 `ai`；
     - 没有原件行（`raw_artifact_id` 为空，不写 `version_artifacts`），`source_hash` 是 Markdown 的 SHA-256；
     - 解析器版本 `markdown/1 markdown-it-py/<版本>`，管线版本 `rules/1`；
     - 清洗记录是回答的记录；
     - 文章 `ready`、`revision` 加一，语言照回答（空的不改）。
     同一份 Markdown、解析器与管线再跑，用已有的那个版本，不多建。
3. **不排结构任务。** Markdown 的标题、列表、代码围栏是作者给的结构，不是清洗丢掉以后要找回的结构；ADR-062 的结构任务只跟在网页的规则版本后面。
4. **失败。**
   - 子进程超时（`PARSER_TIMEOUT`）照退避重试；别的错误代码对同一份 Markdown 再试也一样，任务直接失败，错误码就是它。
   - 失败到底（自己失败、次数用完、租约屡次丢失）时，文章还没有版本，就记为 `failed`（docs/09 第 2 节），Markdown 照旧留在存入记录里。
   - 管理员可以重试这个任务（`admin_job_action`）。`refreshResource` 不重新转换生成的文章：同一份 Markdown 再转一次结果相同。
5. M1 里已经存下、没有排过这个任务的生成文章，由下一片补排（worker 启动时）。不改接口、表、列、命令、枚举值。

**代价。** 转换失败到底的生成文章只能由管理员重试；使用者在界面上只看到它“失败”，等资源页（T008）按任务的状态显示。

**验收。** `tests/security/test_markdown_job.py`：
- 存入排任务（载荷、去重键、不挂在存入上），任务写出 `ai` 的版本（各列与文档逐项核对，没有原件行），文章 `ready`，没有结构任务；
- 没有 `producer` 时作者为空；标题的三种来源；
- 版本已有时再跑不多建，当前版本丢了再跑用回同一个版本；
- 有了版本、不再是生成的、不再是文章、不在了，都不转换；回收站里的照样转换；
- 转换期间有了别的版本，不写；
- 嵌套过深的 Markdown 立即失败（`AST_LIMIT_EXCEEDED`），文章 `failed`，Markdown 还在；
- 超时重试三次后失败；
- 存入里没有 Markdown 时失败（`original_unavailable`）；
- 子进程的回答不合格（哈希不对、没有清洗记录、记录不是对象、多了键、没有标题）都不被采信；
- 租约丢失时什么也不写。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/markdowning.py`（新）、`backend/app/pipeline.py`、`backend/app/cli.py`、`tests/e2e/backend.py`、`tests/security/test_markdown_job.py`（新）、`tests/security/test_generated_content_api.py`、`tests/unit/test_cli.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-067｜T007 第十四片：迁移 0002，给 M1 建好的库补上 `ai` 与生成文章的任务｜接受

**背景。**
- T007 的验收：M1 里按 ADR-039 存下、还没有正文版本的生成文章，从存入记录的原件补建首个正文版本，重跑不多建版本。
- ADR-066 只给新的存入排 `markdown` 任务；M1 存下的生成文章没有这个任务，一直是 `partial`。ADR-066 第 5 条说由下一片在 worker 启动时补排。
- ADR-065 直接改了 `database/001_initial.sql`。迁移 0001 原样执行这个脚本，但在 ADR-065 以前由 0001 建好的库不会再执行它，所以那样的库里 `author_kind` 仍没有 `ai`；ADR-065 第 2 条只给了手动的一句。
- docs/06 第 7 节：迁移按 expand → backfill → validate → contract；docs/21：升级时执行一次性的 `migrate` 任务（迁移角色）。

**决定。**

1. **迁移 0002**（`backend/app/migrations/versions/v0002_generated_versions.py`）。由迁移角色（表的所有者）执行（`techvault migrate`；同一次执行的迁移在一个事务里）。它做两件事，重跑什么也不多做：
   - **作者。** 删掉 `content_versions_author_kind_check`，再按 ADR-065 建回。在 ADR-065 以后由 0001 建的库上，这是同一个约束。ADR-065 第 2 条的手动一句因此不再需要：执行 `techvault migrate` 即可。
   - **补排任务。** 逐个工作区（行级安全对所有者也是强制的，`app.workspace_id` 逐个设置，最后清空）给每篇这样的生成文章排 `markdown` 任务：
     - 资源是 `article`、`ai_generated`，没有正文版本，`processing_state` 为 `partial`（回收站里的也算，任务照 ADR-066 处理它）；
     - 它的存入的原始载荷里有字符串的 `generated_content.markdown`。
     载荷与去重键照 ADR-066（`markdown:<资源>:<Markdown 的 SHA-256>:1`，不挂在存入或项上）；同一个键的任务已经在的不动（`ON CONFLICT DO NOTHING`）。之后 worker 照 ADR-066 运行这些任务。
2. **放在迁移里，不在 worker 启动时。** 改 ADR-066 第 5 条：
   - 补排是一次性的回填，docs/06 第 7 节的迁移步骤里有它（backfill）；放在 worker 启动时，每次启动都要逐个工作区再扫一遍，第一次以后扫到的都是空的。
   - 改约束要表的所有者（迁移角色）；运行中的 worker 拿不到迁移角色的凭据（docs/21）。两件事放进同一个迁移，升级时执行一次 `migrate` 就都做完。
3. **冻结的写法。** 迁移里的任务类型与去重键照 ADR-066 写出，不从 `app.markdowning` 读：迁移保持写成时的样子。测试核对两者一致。
4. `schema_metadata` 仍是 `0001`（表结构与合同的 `001_initial.sql` 相同）；Alembic 的版本到 `0002`。不改接口、表、列、命令、枚举值。

**代价。**
- 补排的任务在迁移的事务里写进 `jobs`，大库上这一步与生成文章的数量成正比（每篇一行，M1 的试用库很小）。
- 迁移不可回退（同 0001）：要回退就从迁移以前的备份恢复。

**验收。** `tests/security/test_migration_0002.py`：
- M1 那样的生成文章（建好、`partial`、没有任务）排上一个任务，载荷与去重键与 ADR-066 的相同；两个工作区里的都排上，报的个数与所有工作区里新增的任务数相同；
- 就绪的、失败的、不是 `ai_generated` 的、不是文章的、已有版本的、存入里没有 Markdown 的，都不排；
- 回收站里的照样排；已经有任务的不动；
- 重跑在任何工作区都不再排；
- 任务运行以后文章 `ready`，版本作者为 `ai`；
- 排完以后同一个事务里不再停在哪个工作区（`app.workspace_id` 为空）；
- 照 M1 改回约束的库写不进 `ai`，执行第一步以后写得进（整个在回滚的事务里）；
- 照 `techvault migrate` 的做法（Alembic、一个事务、迁移角色）把测试库退回 `0001` 与 M1 的约束再升级：约束与 ADR-065 的相同，文章排上任务，版本到 `0002`；之后不论成败，测试库复原。

`tests/integration/test_runtime_role.py`：迁移到 `0002`，再跑不变。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/migrations/versions/v0002_generated_versions.py`（新）、`tests/security/test_migration_0002.py`（新）、`tests/integration/test_runtime_role.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-068｜T046：抽取之前先还原代码块｜接受

**背景。**
- 决定 D11：正文提取之前先做代码块归一化，冻结的代码块不得被后续清洗或模型改动。docs/36：规则的可执行版本是 `validation/reference_v2.py` 的 `normalize_code_blocks`；验收是 `contracts/vectors/code_block.json` 的 10 条（“任何实现都必须逐条通过”）与 `fixtures/code_blocks/tutorial_page.html` 逐字符一致。
- T007 的清洗（ADR-056）把 `<pre>` 的文字原样当代码，语言只看 `<pre>` 与它的 `<code>` 的类名。照 10 条向量，产品有 7 条过不了：
  - 末尾的换行留着；
  - 行号栏的表格读成表格；
  - 逐行的 `span` 连成一行，`data-lang` 不读；
  - `&nbsp;` 留成 U+00A0；
  - 公众号的代码片段（每行一个 `<code>`、旁边一列行号）；
  - `<li>` 逐行的、`brush: x` 的语言；
  - 没有 `<pre>` 的 SyntaxHighlighter 表格。
- 参考实现只交出代码块的清单，不管正文里别的部分。

**决定。**

1. **第 0 步：代码先行**（`backend/app/content/code.py`，在 `extract.py` 的第 1 步以前）。代码容器是每个 `<pre>`，以及类名有 `code`、里面没有 `<pre>` 的单元格；已经在别的容器里、或者在去掉的行号列里的不算。每个容器依次：
   1. 读语言（第 4 条）；
   2. 去掉里面的装饰：按钮、类名含 `gutter`、`lineno`、`linenos`、`line-number`、`line-numbers-rows`、`hljs-ln-numbers`、`code-snippet__line-index` 或 `copy` 的元素；
   3. 去掉旁边的行号列（第 2 条）；
   4. 按 docs/36 第 3.3 节还原各行：
      - 有几个直接的 `<code>`（公众号）时，每个一行；
      - 否则每个最外层的“行”元素（类名 `line`、`code-line`、`hljs-ln-line`、`cl`）一行；
      - 否则每个 `<li>` 一行；
      - 否则取全部文字。
      `<br>` 是换行；不显示的内容不算代码（`SILENT`：script、style、template、title、link、meta，以及注释、CDATA）。
   5. 清理：不间断空格换成空格，`\r\n` 与 `\r` 换成 `\n`，去掉开头的空行与末尾的空白；行首缩进与中间的空行保留。

   之后容器让位给一个只有这段代码的 `<pre>`：容器是单元格的，单元格留在原处，`<pre>` 在它里面。没有代码的容器去掉。往后的清洗（丢弃规则、广告、隐藏）与正文读取都不再读进代码：读到的只有这段代码。
2. **行号列。** 一个元素是行号列：类名含上面的装饰词，并且文字只有数字与空白（公众号的空 `<li>` 也是）。
   - 在容器最近三层祖先里的行号列，连同它里面的 `<pre>`（高亮程序 gutter 里那一列数字）一起去掉。
   - 紧挨着容器、或紧挨着它最近三层祖先之一的前后元素是行号列的，也去掉（gutter 单元格、公众号的 `ul`）。

   与参考实现的差异：
   - 参考实现跳过任何一层祖先类名含装饰词的 `<pre>`。布局用的 `no-gutters`、`line-numbers` 会让里面的代码整块丢掉，产品不这样跳。
   - 参考实现不管容器旁边的东西。产品要的是整篇正文，不去掉的话会多出一个空列表或一列数字。
3. **单元格里的代码。** 类名为 `code` 的单元格让出内容、留在表格里。
   - 行号列去掉以后只剩一格的表格照布局表读（ADR-057），代码成为代码块（SyntaxHighlighter）。
   - 多格的数据表仍是表格，单元格的文字就是那段代码（比如状态码表里的 `404`）。参考实现会把它当成代码块。
4. **语言。** 依次看容器、它里面的前 4 个元素、它最近的 6 层祖先；每个先看 `data-lang`、`data-language`，再看类名 `language-x`、`lang-x`、`brush: x`。取第一个找到的，转成小写。它不合 `set_code_language` 的格式（`contracts/structure_ops.schema.json`：`[a-z0-9+#.-]{1,30}`）就是未知（参考实现原样给，比如 `a_b`）。不猜。
5. **代码块。**
   - `text` 与 `raw_code` 都是第 1 条的代码；`language` 有才写；`origin` 是容器在页面里的位置。
   - 冻结照 ADR-054、ADR-061：code、math、table 按类型冻结，冻结哈希不含 `language`；结构操作里只有 `set_code_language` 能指向代码块，结果整份核对。不另加属性。
   - Markdown 的围栏代码（ADR-064）也经过第 0 步：`raw_code` 不再带末尾的换行，开头的空行也去掉。
6. **版本号不变。** 抽取的解析器与管线版本（`extract/1`、`rules/1`）不变：T007 与本任务都还没有合并，没有部署过的库里有旧规则写出的版本。
7. 不改接口、表、列、命令、枚举值与合同文件。阅读器里的显示（可复制、横向滚动、保留缩进，docs/36 第 5 节）归阅读器（T008）。

**代价。**
- 产品与参考实现在第 2、3、4 条有差异。10 条向量与整页样本两边都过；差异只在向量没有覆盖的写法上。
- 类名含装饰词、只写着数字的元素，紧挨着代码或它最近三层祖先的，会被当成行号去掉。

**验收。** `tests/unit/test_content_code.py`：
- 10 条向量逐条通过，用的是产品的抽取；
- 整页样本与期望文件逐字符一致，正文里没有行号的列表或表格，也没有复制按钮的字；
- 结果照普通写法写回再抽取一次，不变；
- 清洗不读进代码：广告类名、`aria-hidden`、会被丢掉的标签、推广语都留在代码里，不进移除记录；
- 行的还原与首尾、没有代码的容器、语言的来源与界限、行号列的认定（布局类名不算）、数据表里的 `code` 单元格、代码块的位置；
- 模型的结构操作改不了代码块，只能改语言，冻结哈希不变。

已有的测试随第 5 条改：`tests/unit/test_content_extract.py`、`tests/unit/test_content_markdown.py`、`tests/security/test_content_sandbox.py`。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/code.py`（新）、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`（新）、`tests/unit/test_content_extract.py`、`tests/unit/test_content_markdown.py`、`tests/security/test_content_sandbox.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-069｜T006 第八片：`getContent` 读出正文版本｜接受

**背景。**
- R006 的接口是 `getAsset` 与 `getContent`。ADR-051 做了 `getAsset`，`getContent` 留到 T007 有了正文版本以后（ADR-051 第 5 条）。T006 的验收：原站失效后仍能阅读已归档的正文。
- 合同（`contracts/openapi.yaml`）：
  - 请求：`GET /api/v1/resources/{id}/content`，权限 `resource:read`，令牌或会话都可以；查询参数 `version_id`（UUID）与 `format`（`ast`、`markdown`，默认 `ast`）。
  - 回复：200 是 `ContentDocument`（JSON）或 `text/markdown`；另有 401、403、404、422、429、503 与 default。
- docs/07：返回指定版本，默认当前版本。
- 版本表 `content_versions`：一份资源可以有多个版本，状态为 `candidate`、`validated` 或 `rejected`；资源的 `current_version_id` 指向当前版本。

**决定。**

1. **谁能读什么。** 有 `resource:read` 的会话或令牌，只读自己工作区里的资源（行级安全之外，查询也写明工作区）：
   - 给了 `version_id`：读这份资源的那个版本，不论状态（留下的版本是资源的历史；创建与切换版本的接口在 T027）；
   - 没给：读当前版本。

   以下一律 404 `not_found`，回复相同，不说是哪一种：资源不存在或属于别的工作区；资源还没有版本；`version_id` 不是这份资源的版本。回收站里的资源照样能读（可以恢复，同 ADR-051）。`id` 或 `version_id` 不是 UUID、`format` 不是合同里的值，都是 422，字段写在 `details.fields`。
2. **回复。** 200，`application/json`：版本存着的文档原样返回。它写入时已整份核对（`canonical.checked`，ADR-054），所以就是合同的 `ContentDocument`。`Cache-Control: private, no-store`：私人的正文不留在途中的缓存里（同 ADR-051）。
3. 只读，不写任何东西，不记阅读状态（阅读进度归阅读器 T008）。
4. **不在本片。** `format=markdown`（把文档导出成 Markdown，docs/36 第 4 节的围栏规则等）归 T006 以后的一片（排在图片归档之后）；在那以前回 422，字段 `query.format`。

**代价。** 在 `format=markdown` 做好以前，合同里的这个值回 422。这几片都还没有合并，用户看不到这段时间的行为。

**验收。** `tests/security/test_content_api.py`：
- 当前版本原样返回，合乎合同的 `ContentDocument`，不缓存；
- 指定的版本（不是当前版本、状态为 `candidate`）照样返回；
- 回收站里的照样读；
- 令牌要有 `resource:read`，没有时 403，不登录时 401；
- 别的工作区的资源与版本、不存在的资源与版本、别的资源的版本、还没有版本的资源，都是相同的 404；
- 不合合同的路径与查询参数是 422（`format=markdown` 在本片也是）。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/content.py`（新）、`backend/app/main.py`、`tests/security/test_content_api.py`（新）、`tests/contract/test_auth_contract.py`（R006 的两个接口 `getAsset`、`getContent` 都有了：R006 记为已提供，`getAsset` 不再是先于需求提供的接口）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-070｜T006 第九片：正文里的图片归档（`images` 任务）｜接受

**背景。**
- T006 的验收：原站失效后，已归档的正文与图片仍能读；取不到的图片显示占位，可以重试。步骤：图片本地化并改写引用。
- 抽取（ADR-056 第 9 条）把图片的原址记在 `attrs.src`，`image_state` 是 `missing`、`artifact_id` 是 null，归档留给“后面的图片一片”。阅读器不直接加载 `src`（docs/10 第 3、7 节；docs/17：未归档的图默认不直接外连）。合同的图片块：`archived` 的要有 `artifact_id`。
- getAsset（ADR-051）把 PNG、JPEG、GIF、WebP、AVIF 内联发出，别的都是附件。
- docs/09 第 5 节：单图 ≤ 10 MiB，每资源图片总额 ≤ 50 MiB。docs/17：图片同样经抓取的地址校验与出口限制。docs/06：对象先落盘、再提交数据库引用；`version_artifacts` 登记正文里的图片，GC 只认它，不扫正文。docs/06 与 ADR-062：版本激活在同一事务里更新 `current_version_id`，`revision` 加一；同内容复用旧版本。
- 抽取写出首个版本时排结构任务（ADR-062）；结构任务写回时，它的版本已不是当前版本就放弃。

**决定。**

1. **排队。** 结构任务结束（成功或失败，`JobType.ended`）时，在结束它的同一事务里排一个图片任务（`images`）：载荷是资源与结构任务的版本，去重键 `images:<版本 id>:images/1`。
   - 排在结构任务之后，是为了不抢当前版本：图片任务先写了新版本，还没写回的结构任务就会放弃（ADR-062 第 2 条第 1 步）。
   - 生成文章（ADR-066）没有结构任务，不排：它的图片地址是模型给的，不替使用者去访问。
2. **读与抓。**
   1. 读资源的当前版本；没有版本、资源不在了，什么也不做，任务成功。
   2. 按文档顺序找 `image_state` 为 `missing`、`attrs.src` 是文字的图片块；地址相同的算一张，最多 `MAX_IMAGES`（100）张，其余这次不抓。一张也没有：不抓，什么也不写，任务成功。
   3. 逐张抓取，不在数据库事务里。每张发出以前，在自己的短事务里把本月的 `fetch_requests` 加一（ADR-050 第 2 条：失败的请求也算）。
   4. 抓取经 `fetch.fetch`（ADR-047、ADR-049 的地址校验、出口限制与重定向规则，不带 Cookie 与凭据），只交出 2xx 回复的正文，每张至多 10 MiB。每张至多 30 秒；全部合计至多 `FETCH_TIME`（5 分钟），时间到了，余下的这次不抓（worker 的每一步至多 10 分钟，写回也在里面）。
   5. 正文开头的字节认得出是那五种图片之一才收。不信回复的 `Content-Type`，媒体类型记认出的那种。
   6. 按文档顺序累计，收下的合计不超过 50 MiB；放不下的那张不收，后面放得下的照收。
   7. 租约丢了就停下，什么也不写。
3. **写回。** 锁资源的行，读那时的当前版本（可能已经不是第 2 条读的）。
   - 其中仍是 `missing`、地址这次收到了图片的块：
     - 先存图片（`storage.put`；同一内容在工作区里只存一份，ADR-048）；
     - 块改为 `archived`，`artifact_id` 是存下的图片，`content_hash` 重算；
     - 块的其余字段、别的块都不动。
   - 同一内容在工作区里已被隔离（`Quarantined`）的那张不收，它的块不改。
   - 有块改了才写新版本，并设为当前版本，文档整份核对（`canonical.checked`）。资源的 `revision` 加一，状态与标题不变。新版本：
     - `validated`，作者 `parser`，原件同一个；
     - `source_hash` 是那个版本的内容哈希，`parser_version` 相同，`pipeline_version` 是那个版本的加上 ` images/1`；
     - 清洗报告与那个版本的相同。
   - 同一个键的版本已经有了就复用。
   - `version_artifacts` 登记新版本的原件（`source`）和它的每一张已归档图片（`image`），包括以前就归档了的。
   - 没有块要改，什么也不写，任务成功。
4. **没归档的。**
   - 没有归档的图片仍是 `missing`，原址留着，阅读器显示占位（T008）。
   - 不论原因（地址不许访问、没有可用的回复、不是 2xx、不是那五种图片、超过张数或总额、被隔离），这一次都不再试。
   - 存储不可用或记录有误（`StorageUnavailable`、`Corrupt`）时，整个写回回滚，任务按尝试次数稍后再试。
5. `techvault worker` 处理图片任务。不改接口、表、列、命令、枚举值：任务类型是文本列的值。
6. **不在本片。**
   - 使用者重试取不到的图片（经 `refreshResource`），以及取不到的图片是否让资源 `partial`（`PARTIAL_MEDIA`，docs/09 第 2 节）：下一片。
   - 阅读器的显示与占位：T008。
   - 图片资源（`type` 为 `image` 的重编码、去元数据与文字识别，docs/09 第 6 节）：T003 等。
   - 端到端测试的 worker（`tests/e2e/backend.py`）不处理图片任务：它的网页是替身，图片地址会指向真实的网站。J09 的端到端验收那一片给它配图片的替身。

**代价。**
- 图片在 worker 里逐张抓取，至多 100 张、合计 5 分钟；图片多、来源慢的文章，一次归档不完，余下的要等使用者重试（下一片）。
- 结构任务等连接器（T052）时，图片也跟着等。管理员取消结构任务（数据库函数，不经 worker）时不排图片任务。
- 图片原样存下，不重编码、不去元数据：它是原站发出的原件（原件不可变）。
- 结构任务写的新版本只登记原件，不登记输入里已归档的图片。现在它的输入总是抽取的版本，里面没有已归档的图片；以后谁从已归档的版本再做结构（T027 的编辑等），谁负责登记。
- 每张图片的请求计入 `fetch_requests`。
- 两个图片任务以相反的顺序存同样的两张图片时，可能互相等对方锁住的原件记录。数据库会中止其中一个，那个任务按尝试次数再试。

**验收。** `tests/security/test_images_job.py`（本机受控站点，真实 PostgreSQL）：
- 结构任务成功或失败以后排一个图片任务，载荷与去重键照第 1 条；
- 五种图片按开头的字节认出，差一点的（少了字节、别的 RIFF 或 ftyp 格式、SVG）都不算；
- 收下的图片存成原件，内容与站点发出的一致；媒体类型按字节认出，不按回复头；块改为 `archived` 并指向它，`content_hash` 重算，别的都不变；
- 新版本是当前版本：`revision` 加一，版本的各列照第 3 条，`version_artifacts` 登记原件与每张图片；同一地址只请求一次；`fetch_requests` 加上张数；
- 下面这些不收，块仍是 `missing`，原址留着：404、500、不是图片的正文、不许访问的地址、超过 10 MiB；超过 100 张的部分；超过 50 MiB 的那张；5 分钟以后的；工作区里已隔离的内容。
- 一张也没收到、没有图片、图片没有原址，都不写新版本；没有原址的不请求；
- 没有当前版本（读的时候，或者抓取期间变成没有），什么也不写，任务成功；
- 同一个版本再做一次，复用上次写的版本，`revision` 加一；
- 抓取期间当前版本换了，写回照写回时的当前版本，不在它里面的图片不存；
- 已归档的图片也登记在新版本名下；
- 租约丢了不写，后面的图片也不再请求；
- 存储不可用时任务稍后再试，什么也不写。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/imaging.py`（新）、`backend/app/structuring.py`、`backend/app/cli.py`、`tests/security/test_images_job.py`（新）、`tests/unit/test_cli.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-071｜T006 第十片：使用者重试取不到的图片（`refreshResource`）｜接受

**背景。**
- T006 的验收：取不到的图片显示占位并可重试。docs/09 第 2 节的 `PARTIAL_MEDIA`：“正文已保存，部分图片不可用”，补救是“重试图片/保留占位”。
- ADR-070：图片任务把收到的图片归档，取不到的仍是 `missing`、原址留着，这一次不再试；使用者重试留给这一片。
- `refreshResource`（ADR-052、ADR-063）：目标 `content` 已经用于重新抓取抓不到的网页、重新读取读不出的网页；别的情形回 409 `invalid_state`。docs/09 第 2 节：资源“正文可用、AI 未配置或图片部分缺失可为 partial”。

**决定。**

1. **经 `refreshResource`，目标 `content`。** 重试图片是重新取外部的内容（原站的图片），与重新抓取网页是同一类，所以不另开接口。权限、404、422 与 ADR-052 第 2 条相同。资源既不是可重新抓取的（ADR-052），也不是可重新读取的（ADR-063），而满足下面三条时，排一个图片任务：
   - 有当前版本，资源不在回收站；
   - 当前版本里至少有一个 `missing`、有原址的图片块（ADR-070 第 2 条找的那种）；
   - 这份资源没有还在进行的图片任务（`queued`、`running`、`retry_wait`）。

   不满足其中任何一条回 409 `invalid_state`，什么也不改。
2. **怎样排。**
   - 载荷是资源与当前版本，同 ADR-070 第 1 条。
   - 去重键 `images:<当前版本 id>:images/1:after:<这份资源最新的图片任务 id，没有时为 none>`：同时来的两次请求接上同一个任务，只排一个，两次都回它。
   - 前两条在锁之前读（同 ADR-052 第 3 条）。找最新的图片任务与锁住它是同一条语句，锁住以后先确认会话仍然有效（`still_signed_in`），再判断第三条。
   - 回 202，`JobReceipt` 的 `job_id` 是这个任务，`status_url` 是 `/api/v1/jobs/{id}`。
3. 任务照 ADR-070 运行：读那时的当前版本，再抓仍是 `missing` 的图片；已经归档的不再抓。重试没有次数上限：每一次都是使用者自己要的，同一份资源一次只有一个。
4. **资源的状态不变。** 取不到图片的资源仍是 `ready`，不改成 `partial`：正文这项基础产物已经可用（docs/09 第 2 节：`ready` 不表示所有增强都成功）。这里用的是 docs/09 的“可为”，不是“必须”。占位由阅读器按 `image_state` 显示（T008）。
5. **不在本片。** 阅读器上的“重试图片”按钮与占位（T008）。

**代价。**
- `refreshResource` 的 `content` 多了第三种情形，接口的意思仍是“再取一次外部内容”。
- 资源列表上看不出哪些资源有取不到的图片，要打开阅读器才看得到。

**验收。** `tests/security/test_images_retry.py`（本机受控站点，真实 PostgreSQL）：
- 一张图片没取到的文章，重试排一个图片任务，载荷与去重键照第 2 条，回 202 与它的回执；运行以后，站点有了的那张归档，已经归档的那张不再请求；资源仍是 `ready`；
- 图片任务排着、正在运行、等着再试时，重试 409、不排任务；它结束以后再重试，排一个新的，去重键接在它后面；
- 两个会话同时重试（都在等最新图片任务的行锁）：都回 202，是同一个任务，只排了一个；
- 都已归档、没有图片、图片没有原址、在回收站、没有当前版本，都回 409，不排任务；
- 别的工作区的资源 404。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/resources.py`、`tests/security/test_images_retry.py`（新）、`tests/security/test_refresh_api.py`（“有了版本”的用例原先写入 `{}` 当作文档，改为合格的文档：任何版本写入时都整份核对过，重试图片要读它的块）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-072｜T006 第十一片：正文导出成 Markdown（`getContent` 的 `format=markdown`）｜接受

**背景。**
- 合同（`contracts/openapi.yaml`）：`getContent` 的查询参数 `format` 是 `ast` 或 `markdown`；200 的回复有 `application/json`（`ContentDocument`）与 `text/markdown`。ADR-069 第 4 条把 `markdown` 留给图片归档之后的一片，在那以前回 422。
- docs/36 第 4 节：导出 Markdown 时，代码块用围栏原样输出；围栏长度取 3 与“内容里最长的反引号串加一”中的较大者。
- docs/17 第 7 节：Markdown 内容含管道和换行要正确转义；导出文件私有。docs/17 第 3 节：未归档的图默认不直接外连。
- 应用自己读 Markdown 用 `app/content/markdown.py`（ADR-064）：CommonMark，加 GFM 的表格与删除线，不收 HTML。
- 版本的文档写入时已整份核对（`canonical.checked`，ADR-054）。块的 `attrs.excluded`、`attrs.folded` 由结构操作设置（ADR-061）。

**决定。**

1. **接口。** `format=markdown` 与 `format=ast` 的查找相同：权限、404、回收站、`version_id` 都照 ADR-069 第 1 条。
   - 回 200，`text/markdown; charset=utf-8`，`Cache-Control: private, no-store`（同 ADR-069 第 2 条）。
   - 回复由 `app/content/export.py` 从版本存着的文档算出。不存、不缓存，同一份文档总是得到同样的文字。
   - 不另开接口，不加导出任务。
2. **整体写法。** CommonMark，加 GFM 的表格与删除线。
   - 标题写成一级标题放在最前。第一个没有排除的块是文字相同的标题时不再写。
   - 块之间空一行。
   - `attrs.excluded` 为 true 的块（排除建议）连同里面的块都不写。`folded` 的照写：折叠只是阅读器的显示方式。
3. **文字。**
   - 转义两类字符：
     - 任何位置都可能开始行内语法的字符：`` \ ` * _ [ ] < > # | ~ $ & ``；
     - 行首可能开始一个块的写法：`-`、`+`、`=`，以及数字后跟 `.` 或 `)`。
   - 段内的换行写成硬换行（行末反斜杠）。
   - 块的文字首尾的空白不写，标记限在剩下的范围里。
4. **行内标记。**
   - 代码：代码片段，反引号比内容里最长的一串多一个；换行写成空格（代码片段里的换行本来就读作空格）。
   - 链接：只写 `http`、`https`、`mailto` 的；别的只写文字。链接里的链接只写文字。地址的写法：
     - 空白、控制字符、`\`、`<`、`>` 用百分号编码；
     - `(`、`)`、`|` 加反斜杠，读回时与原址相同。
   - 删除：`~~`。
   - 上标、下标：`<sup>`、`<sub>`。
   - TeX 公式：`$…$`。公式里有 `$`、反引号或 `|` 时只写文字。
   - 标记照范围嵌套；与别的标记交叉的不写，文字照留。
5. **块。**
   - 标题：`#` 到 `######`。
   - 代码块：
     - 用反引号围栏，长度照 docs/36 第 4 节，内容是 `raw_code` 原样；
     - 语言合 `set_code_language` 的写法（`contracts/structure_ops.schema.json`）才写进信息串。
   - 公式块：TeX 的照样用围栏，信息串 `math`；文字公式写成段落。
   - 列表：
     - 有序列表从 `start` 起编号；`start` 不在 0–999999999 里时从 1 起。
     - 项的文字后面只有能紧接一行文字的块（能打断段落的列表、代码块、标题、分隔线、引用）时，写成紧凑列表；否则写成松散列表。项的文字在段落里（`markdown.py` 读松散列表的结果）也写成松散列表。
     - 两个同类列表前后相接时，轮换 `-` 与 `+`（有序的轮换 `.` 与 `)`），读回仍是两个列表。
   - 分隔线：`***`。
   - 引用：`> `。
   - 表格：
     - 用 GFM 表格；跨行、跨列占的格子写成空格子；
     - 第一行全是表头格时作表头，否则表头是空的一行；
     - `|` 写成 `\|`，换行写成 `<br>`（docs/17 第 7 节）；
     - 说明是表格前的一段。
   - 图片：
     - 已归档的：`![alt](/api/v1/assets/<artifact_id>)`，即 getAsset 的路径。
     - 没归档、原址是 http(s) 的：写成链接 `[alt](原址)`，不写成图片。别的 Markdown 阅读器打开导出的文字时，不会自动去原站取图（docs/17 第 3 节）。没有 alt 时，链接的文字是原址。
     - 别的没归档的只写 alt。
     - `excluded` 的不写。
     - 图片的说明是图片后的一段。
6. **能读回。** 应用自己读得出的 Markdown，读成块、导出、再读一次，得到相同的块（类型、文字、属性、嵌套）。别的写法（图片、上下标、公式、排除、表格的跨格与说明）按文字核对。
7. **不在本片。**
   - 导出文件，即 docs/17 第 7 节“私有、短期访问”的导出文件与它的任务；
   - 阅读器上的导出按钮（T008 以后）。

**代价。**
- 已归档的图片用应用里的相对路径。在应用以外打开导出的文字时，这些图片要登录才看得到。没归档的图片成了链接。
- `<sup>`、`<sub>` 是 HTML。应用自己读回时不收 HTML，它们成了文字。
- `$…$` 在不认公式的 Markdown 阅读器里是文字，里面的 `_`、`*` 可能被读成强调。
- 按 CommonMark 的规则，首尾空白与续行行首的空白读回时去掉。项里有别的块时写成松散列表，读回时项的文字成了段落。

**验收。**
- `tests/unit/test_content_export.py`：
  - 应用自己读得出的 Markdown 读回相同的块，覆盖：
    - 各个需要转义的字符、硬换行；
    - 代码片段、链接（地址里有括号）、删除线；
    - 各级标题；
    - 紧凑、松散、嵌套的列表，前后相接的同类列表，空的项，项里的代码块、引用、标题、分隔线；
    - 引用；
    - 围栏里有反引号的代码块；
    - 三种分隔线；
    - 有管道的表格。
  - 按文字核对：
    - 标题何时写；排除与折叠；
    - 行首与行内的转义；
    - 围栏长度与语言；公式块；
    - 上下标、行内公式、交叉的标记；
    - 链接的协议与地址写法、链接里的链接；
    - 表格的跨格、表头、说明、管道与换行；
    - 图片的四种情形；
    - 列表的编号与轮换的标记；
    - 首尾空白。
- `tests/security/test_content_api.py`（真实 PostgreSQL）：
  - `format=markdown` 回 200、`text/markdown; charset=utf-8`、不缓存，正文等于 `export.markdown(版本的文档)`，合同的 200 列有 `text/markdown`；
  - 给了 `version_id` 时导出那个版本；
  - 404 的各种情形与 `format=ast` 相同。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/export.py`（新）、`backend/app/api/content.py`、`tests/unit/test_content_export.py`（新）、`tests/security/test_content_api.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-073｜T008 第一片：`getResource` 先于 T004 提供，给阅读器读资源｜接受

**背景。**
- T008（阅读器）的步骤：原文、清洁正文、简介三个视图可以切换。`getContent`（ADR-069、ADR-072）给出正文。资源的类型、原址、处理状态与简介不在正文里，在资源上。
- 合同（`contracts/openapi.yaml`）：`getResource`（`GET /api/v1/resources/{id}`，权限 `resource:read`，令牌或会话都可以），回复是 `Resource`：资源的列，加上 `user_tags`、`ai_tags`、`categories`、`stars`、`metadata_fetched_at`、`is_encrypted`。它是 R004（T004，M3）与 R016 的接口。
- 表（`database/001_initial.sql`）：
  - `resources.ai_summary` 是模型写的简介。保险箱条目（`type='secret'`）没有简介，也没有版本（表上的检查）。
  - 标签在 `resource_tags`，来源 `assignment_source` 是 `user`、`ai` 或 `rule`。分类在 `resource_categories`，来源相同。
  - GitHub 的数字在 `github_repositories`，每份资源至多一行。
- getIngestion 的回执列出用户标签时，按规范名（`normalized_name`）的码位排序（ADR-044 第 2 条）。

**决定。**

1. **先提供 `getResource`。** 权限、404 与 getContent 相同（ADR-069 第 1 条）：
   - 有 `resource:read` 的会话或令牌，只读自己工作区里的资源（行级安全之外，查询也写明工作区）。令牌与会话读到的相同，同 getContent。getIngestion 只要 `jobs:read`，它的标题与标签对令牌为 null（ADR-037、ADR-044），这里要的是读资源的权限。
   - 资源不存在或属于别的工作区，都是相同的 404 `not_found`；`id` 不是 UUID 是 422。
   - 回收站里的资源照样能读（可以恢复）。
   - 只读，不写任何东西；`Cache-Control: private, no-store`。

   R004 的 `listResources` 仍归 T004；`tests/contract/test_auth_contract.py` 把 `getResource` 记为先于 R004 提供的接口。
2. **各个字段。**
   - 资源的列照合同的名字给出：`summary` 是 `ai_summary`；`is_encrypted` 是 `type = 'secret'`。
   - `user_tags`：来源为 `user` 或 `rule` 的标签。规则是使用者自己定的，算使用者的标签。
   - `ai_tags`：来源为 `ai`、使用者没有给的标签。
   - `categories`：分类的名字，不论来源。
   - 以上三项每个名字只列一次，按规范名（`COLLATE "C"`）排序，同名再按 id。
   - `stars` 与 `metadata_fetched_at`：资源的 GitHub 仓库那一行的值，没有那一行时为 null。
3. **不在本片。**
   - 改资源（`updateResource`，T009）与资源列表（`listResources`，T004）；
   - 阅读器的页面（T008 以后的几片）。

**代价。** 规则给的标签算作使用者的。写规则功能的任务如果要分开显示，需要另写 ADR。

**验收。** `tests/security/test_resource_api.py`（真实 PostgreSQL）：
- 一篇生成的文章回来是合同的 `Resource`，各字段是它的值，不缓存；
- 标签、分类、简介与 GitHub 的数字：
  - 使用者的（含规则的）与模型的分开；
  - 使用者也给了的不算模型的；
  - 按规范名排序；
- 回收站里的照样读；保险箱条目 `is_encrypted` 为 true，没有简介与版本；
- 令牌要有 `resource:read`，没有时 403，不登录时 401；
- 别的工作区的资源、不存在的资源都是相同的 404；`id` 不是 UUID 是 422。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/resource.py`（新）、`backend/app/main.py`、`tests/security/test_resource_api.py`（新）、`tests/contract/test_auth_contract.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-074｜T008 第二片：阅读页（`/item/<id>`）、阅读正文字号令牌与阅读器的文案键｜接受

**背景。**
- T008（阅读器）的验收：
  - 正文行宽、字号、行距符合 docs/14；
  - 有目录；
  - 代码、表格、图片在手机宽度下不撑破页面；
  - 明暗主题下代码与选中文字对比清晰。
- T008 的步骤：按 `w08-reader`（`design/web/index.html#/item/r002`）实现版式；目录跟随滚动；表格与代码局部滚动；原文、清洁正文、简介三个视图可以切换。
- docs/14 第 5 节：正文栏最宽 720 像素，正文 17 像素、行高 1.85，标题用衬线字体。docs/39 第 3 节：“字号七级：12、13、14（界面基准）、16、20、28、40。阅读正文 17 像素、行高 1.85。”
- docs/10 第 7 节：阅读器只接收 AST，不接收任意 HTML，用固定的组件映射；原始 HTML 快照放在隔离域或作为附件，不与主站同源执行。
- 原型 `w08-reader`（`design/web/app.js` 的 `W.views.item`、`design/app.css` 的 `.prose`）：
  - 左边是目录（返回、正文的小标题），右边是文章：标题、类型与来源、三个视图（只有文章与文档有）、AI 简介（备忘没有）、正文，再右边是侧栏。
  - 正文写的是 `font-size: 17px`，不是令牌；小标题 22px、代码 13.5px 也不是令牌。
- 令牌里有 `--lh-read`（1.85）与 `--reader-max`（720px），没有 17px 的字号。界面只能用 `design/tokens.css` 的令牌（D24）。ADR-038 的先例：原型里令牌表没有的数值，T061 取了最近的令牌，补进令牌表是改设计合同。
- 第一片（ADR-073）先提供了 `getResource`。正文由 `getContent` 给出（ADR-069），一个标记跨过另一个标记的边界时，Markdown 导出把它去掉、留下文字（ADR-072）。
- 目录里已有的阅读器文案：三个视图、AI 简介、复制与已复制、图片没取到等。页面上还有返回、目录、找不到、读不到这些句子，目录里没有，界面文案只来自 `contracts/i18n`（D19）。

**决定。**

1. **地址。**
   - 一项的阅读页是 `/item/<id>`，和原型相同。`id` 是 UUID，大小写都认，按小写读。
   - `/item/` 下面不是 UUID 的地址和别的未知地址一样，是首页。
   - 没登录时和别的页一样是登录页。
   - 每一项、每次登录都是一个新页，不带上一页的视图与状态。
2. **读取。**
   - 先读 `getResource`。资源有当前版本，又不是保险箱条目时，再读 `getContent`。
   - 保险箱条目的正文归保险箱（T044），这里只显示标题与类型。
   - 404 时写“找不到这一项”，不给重试；别的失败写“没能读到这一项”，给“重试”；读取中 `aria-busy`。
   - 读到的页面上不再自己发请求。
3. **版式**（原型 `w08-reader`）。
   - 左栏：返回与目录。
   - 文章：
     - 标题（衬线体）；
     - 类型标记与类型名、来源的主机名。来源在新窗口打开，带 `noopener noreferrer`；
     - 文章与文档有三个视图的切换（`aria-pressed`），别的类型只有正文；
     - 有简介、不在简介视图、又不是备忘时，正文上方是 AI 简介框。
   - 侧栏（批注、相关的旧收藏、版本）不在本片。
   - 宽度：
     - 1100 像素以下目录移到正文之前，不再固定；
     - 760 像素以下页边距收窄；
     - 正文栏用 `minmax(0, var(--reader-max))`，可以窄到比内容还窄。
   - 触屏时目录项、视图按钮、折叠的内容高至少 `--s-7`（48px）。
4. **字号令牌。**
   - `design/tokens.css` 与 `contracts/design-tokens.json` 加 `--fs-read: 17px`，就是 docs/39 第 3 节单列的阅读正文字号。
   - 正文是 `font-size: var(--fs-read)`，`line-height: var(--lh-read)`。
   - 原型里别的非令牌数值，照 T061 的做法取最近的令牌：
     - 正文一级小标题 22px 取 `--fs-xl` 20px，更低的小标题取 `--fs-lg` 16px；
     - 代码块 13.5px 取 `--fs-sm` 13px；
     - 行内代码 .88em 取 `--fs-md` 14px。
   - 17px 不取最近的 16px：T008 的验收要求字号符合 docs/14。改设计合同由人定（ADR-038），所以这个 PR 由人合并。人不同意时，正文改用 `--fs-lg`，T008 的验收另写。
5. **三个视图。**
   - **清洁正文**（默认）：当前版本的块，规则见第 6 条。
     - 还没有版本、处理状态是排队或处理中时，写“正在整理，稍等。”；
     - 别的情况写“这一项没有正文。”。
   - **原文**：有原址时给一个“打开原网页”的链接，在新窗口打开（`noopener noreferrer`）；没有原址时写“这条内容没有原始链接。”。
     - 原型也是这样，并写明原件归档在后端。
     - 在阅读器里显示归档的原件不在本片：合同里没有读原件的接口；原件是网页时，要放在隔离域里、不能同源执行（docs/10 第 7 节）。
   - **简介**：模型写的简介，没有时写“还没有简介。”。
   - 目录只在清洁正文视图里列出。
6. **正文怎样画**（docs/10 第 7 节）。
   - 只画 AST，每种块对应一个固定的组件，不插入任何 HTML。正文里像标签的文字照原样显示为文字。
   - 被排除的块不画。折叠的块收在“已折叠的内容”里，点开可看。
   - 块：
     - 小标题：页面标题是 `h1`，所以 AST 的第 1 级画成 `h2`，依次类推，最多到 `h6`。`id` 是 `h-` 加块的 id，目录用它定位。
     - 列表：有序列表带起始号。
     - 引用、分隔线、脚注。
     - 代码：
       - 等宽字体，保留缩进，横向滚动不折行，可以复制（docs/36 第 5 节）。docs/36 第 5 节的语法高亮不在本片，见第 10 条；
       - 语言未知时写“未知语言”；
       - 复制的是 `raw_code`，复制成功时按钮写“已复制”；剪贴板被拒绝时按钮不变，代码仍可以手动选中；
       - 代码框可以用键盘聚焦（`tabIndex=0`），好横向滚动。
     - 公式：`tex` 记法的公式原样画在等宽框里，可以横向滚动。按记法渲染（MathML 白名单）不在本片。
     - 表格：
       - 单元格按 `header` 画成 `th` 或 `td`，带合并的行列数；
       - 过宽时在自己的框里横向滚动；
       - 框可以用键盘聚焦，名字是表格的标题，没有标题时是“表格”。
     - 图片：
       - 已归档的从 `/api/v1/assets/<artifact_id>` 读（懒加载），带 alt 与图注；
       - 没取到的画成占位，写“这张图片没取到”与 alt，不从原图地址加载；
       - 被排除的不画。
   - 行内标记：
     - 链接只接受 `http`、`https`、`mailto`（和导出相同），在新窗口打开，带 `noopener noreferrer`；别的协议（如 `javascript:`）只留文字；链接里的链接只留文字。
     - 行内代码、删除线、上标、下标、行内公式；换行保留。
     - 标记按范围嵌套；跨过另一个标记边界的标记去掉，文字保留（同 ADR-072）。
7. **目录。**
   - 列出没有被排除的第 1–3 级小标题，按正文顺序，折叠块里的也列；第 3 级缩进。原型只列它的二级标题，docs/14 没有规定级数。
   - 点目录项，平滑滚到那个小标题。系统设了减少动态效果时直接跳过去（docs/14 第 9 节），地址不变。
8. **对比度。**
   - 选中的文字用 `--info-soft` 作底、`--text` 作字。
   - 行内代码与代码框用 `--bg-sunken` 作底，表头、引用、代码框标题用已有的令牌。
   - 这些配色都在 T061 的对比度检查里，明暗两套主题都要达到 AA。
9. **文案键**（`contracts/i18n/zh-CN.json` 与 `en.json`，13 个）：

   | 键 | 中文 | 英文 |
   |---|---|---|
   | `reader.back` | 返回 | Back |
   | `reader.contents` | 目录 | Contents |
   | `reader.views` | 视图 | Views |
   | `reader.summary.none` | 还没有简介。 | No summary yet. |
   | `reader.original.open` | 打开原网页 | Open the original page |
   | `reader.original.none` | 这条内容没有原始链接。 | This item has no source link. |
   | `reader.processing` | 正在整理，稍等。 | Still being organized. |
   | `reader.no_text` | 这一项没有正文。 | This item has no text. |
   | `reader.missing` | 找不到这一项。 | This item cannot be found. |
   | `reader.failed` | 没能读到这一项。 | This item could not be loaded. |
   | `reader.code.unknown` | 未知语言 | unknown |
   | `reader.folded` | 已折叠的内容 | Folded content |
   | `reader.table` | 表格 | Table |

   原型里有这句话的，中英文都照原型。

10. **不在本片。**
    - 下一片：
      - 没取到的图片的“重试”（`refreshResource`，ADR-071）与点开看大图；
      - 目录跟随滚动、高亮当前小节；
      - 键盘上的 j、k、o；
      - 代码的语法高亮（docs/36 第 5 节：在客户端渲染，不改变文字，语言未知时不高亮）。没有哪个任务的验收要求它；用现成的高亮库是新的生产依赖，要另写 ADR。
    - 再下一片：
      - 公式按记法渲染；
      - 从搜索结果与回执打开阅读页；
      - J03、J12 的端到端测试，包括 360 像素宽的真实浏览器里页面不横向滚动。
    - 别的任务：
      - 侧栏、选中文字后的高亮与批注、版本（T027）；
      - 相关的旧收藏（T034）；
      - 待看（T040）；
      - 标签与备注的修改（T009）；
      - 阅读字号的偏好（T023）；
      - 保险箱条目的查看（T044）；
      - 被排除块的恢复入口；
      - 在阅读器里显示归档的原件。

**代价。**
- 设计令牌多了一个 `--fs-read`。
- 原型里非令牌的小标题与代码字号取了最近的令牌，和原型差 1–2 像素。
- 原文视图暂时只能打开原址。原址失效以后，在阅读器里看不到原件。

**验收。** `frontend/apps/web/src/reader.test.tsx`（jsdom 组件测试）：
- 一篇文章的标题、类型、来源与简介齐全，各种块与标记照第 6 条画出：
  - 正文里像 HTML 的文字只是文字；
  - `javascript:` 链接只留文字；
  - 没取到与被排除的图片不从原图地址加载；
  - 被排除的块与小标题不出现，折叠的块收起。
- 目录列第 1–3 级小标题；点目录项平滑滚动，减少动态效果时直接跳，地址不变。
- 代码按原样复制；剪贴板被拒绝时按钮不变。
- 三个视图：
  - 原文在新窗口打开原址，简介视图显示简介；没有原址与简介时各自说明；
  - 只在清洁正文视图列目录。
- 没有版本时按处理状态说明，不读正文。备忘没有简介框，也没有视图切换。保险箱条目不读正文。
- 404 说找不到、没有重试；读不到时可以重试，重试成功显示正文。
- 地址里的 UUID 大小写都认；不是 UUID 的 `/item/…` 是首页，不读资源。
- 样式：
  - 正文 `var(--fs-read)`（令牌 17px）、行高 `var(--lh-read)`（1.85）、正文栏最宽 `var(--reader-max)`（720px）；
  - 标题与各级小标题用衬线体；
  - 代码与公式框、表格框横向滚动，代码不折行；
  - 图片不超过栏宽，长词与长地址断行；
  - 1100 像素以下只有一栏。
- 对比度：选中文字、行内代码、代码框、代码框标题、表头、引用在明暗两套主题下都达到 AA。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`design/tokens.css`、`contracts/design-tokens.json`、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。
- 实现：`frontend/apps/web/src/Reader.tsx`（新）、`Prose.tsx`（新）、`reader.css`（新）、`reader.test.tsx`（新）、`Root.tsx`、`main.tsx`。

## ADR-075｜T008 第三片：阅读器里重试没取到的图片、点开看大图｜接受

**背景。**
- docs/14 第 5 节：“图片点开看大图；没取到的图片显示占位与‘重试’。”
- ADR-071：
  - 使用者重试取不到的图片，经 `refreshResource`（目标 `content`），回 202 与图片任务的回执。
  - 一份资源一次只有一个图片任务，排着或在运行时回 409 `invalid_state`；没有能重试的图片时也是 409。
  - 任务抓的是当前版本里仍是 `missing`、有原址（`src`）的图片。
  - 第 5 条把阅读器上的按钮留给 T008。
- ADR-074（第二片）：没取到的图片画成占位，写“这张图片没取到”与 alt，不从原图地址加载；已归档的图片从 `getAsset` 读。
- 设置页的模型测试（ADR-042）已经有跟随任务的办法 `followed`：先每秒读一次 `getJob`，十秒以后每五秒一次，读到结束为止；读不到（403、404、422）算作丢失；离开页面就停。

**决定。**

1. **重试。**
   - 没取到、有原址的图片，占位下面有“重试”按钮。没有原址的图片取不到，不给按钮（同图片任务的条件）。被排除的块不画，里面的图片也不给按钮。
   - 按下任何一个，就是为这一项重试全部没取到的图片：
     - 发 `refreshResource`，`{"target": "content"}`，要 202；
     - 照回执里的 `status_url` 跟随图片任务到结束，跟随的办法同 `followed`；
     - 然后重读 `getContent`，正文换成新读到的。
   - 重试进行中，每个按钮都不能按，写“正在重新取图片”。
   - 回 409（另一个标签页的任务正在进行，或已经没有能重试的图片）时，没有任务可跟，直接重读正文。
   - 结束以后仍有能重试的图片时，占位里写“还是没取到，可以稍后再试。”（`role="status"`），按钮可以再按。发送失败（如 503）或回的不是 202 时，不知道排上了没有，也这样写，不跟随、不重读正文。
   - 离开页面就停止跟随，不再发请求。
2. **看大图。**
   - 已归档的图片本身是一个按钮，名字是“看大图：”加 alt；没有 alt 时用图注，再没有用“图片”。
   - 按下打开对话框（`Dialog`，宽版）：
     - 标题同上；
     - 图片同一个地址，不超过对话框的宽度；
     - 有图注时写在下面。
   - Esc、关闭按钮、点对话框外面都可以关上，焦点回到那张图片。
3. **文案键**（`contracts/i18n/zh-CN.json` 与 `en.json`，4 个）。“重试”用已有的 `error.retry`。

   | 键 | 中文 | 英文 |
   |---|---|---|
   | `reader.image` | 图片 | Image |
   | `reader.image_open` | 看大图：{name} | View large: {name} |
   | `reader.image_retrying` | 正在重新取图片 | Fetching the images again |
   | `reader.image_still_missing` | 还是没取到，可以稍后再试。 | Still not fetched. Try again later. |

4. **不在本片。** 下一片：
   - 目录跟随滚动、高亮当前小节；
   - 键盘上的 j、k、o。

**代价。**
- 按一张图片的“重试”，会重试这一项所有没取到的图片：接口一次只为一份资源排一个图片任务（ADR-071）。
- 重试结束以前不知道结果，要等任务跑完。任务在排队时，页面会一直跟随它；离开页面就停。

**验收。** `frontend/apps/web/src/reader.test.tsx`（jsdom 组件测试，假的计时器）：
- 有原址、没取到的图片有“重试”。按下以后：
  - 发一次 `refreshResource`；
  - 每个按钮都不能按，写“正在重新取图片”；
  - 跟随任务：一秒以后读一次，还在运行；再一秒，结束；
  - 然后重读正文，取到的图片显示出来；
  - 剩下没有原址的图片仍是占位，没有按钮，不写“还是没取到”。
- 任务失败以后，重读正文，仍没取到：写“还是没取到”，按钮可以再按。
- 回 409：不跟随，直接重读正文。回 503 或 200：照样写“还是没取到”，不跟随，不重读。
- 重试进行中离开页面：不再读任务。
- 已归档的图片按钮名字是“看大图：”加 alt，没有 alt 时加图注，再没有加“图片”。按下打开对话框，标题、图片地址、alt、图注都对；Esc 关上，焦点回到图片。
- 样式：打开大图的按钮与大图都不超过所在的宽度。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。
- 实现：`frontend/apps/web/src/Prose.tsx`、`Reader.tsx`、`reader.css`、`reader.test.tsx`。

## ADR-076｜T008 第四片：目录跟随阅读、阅读器的 j、k、o 键｜接受

**背景。**
- T008 的步骤：“目录跟随滚动”。docs/14 第 5 节：“目录跟随滚动高亮当前小节。”
- 原型 `w08-reader`：目录项高亮时有 `is-on` 样式（`design/app.css`：左边框用强调色，文字用 `--text`，字重 600），但原型的脚本没有设置它。
- docs/14 第 4 节：“阅读器里 `j` `k` 滚动，`h` 高亮选中的文字，`o` 打开原文。”“中文输入法组词期间，任何快捷键与提交都不触发。”原型没有实现这几个键。
- `h`（高亮）属于 T027（版本、高亮与批注）。
- ADR-074 的原文视图只有“打开原网页”的链接；归档原件的显示不在 T008。

**决定。**

1. **目录跟随阅读。**
   - 当前小节是目录里最后一个顶端已经到达窗口上三分之一处（顶端不低于窗口高度的三分之一）的小标题。
   - 页面已经往下滚过、又滚到了底部时（最后一个小标题可能永远到不了那条线），当前小节是目录里最后一项。
   - 还没有小标题到达时，没有当前小节。
   - 滚动与窗口大小变化时重新判断，打开页面时判断一次。
   - 当前项带 `aria-current="location"` 与 `is-on`，样式照原型，都用令牌。
   - 目录只在清洁正文视图里有（ADR-074），换到别的视图就没有当前项。
2. **按键。**
   - `j` 往下、`k` 往上，各滚动窗口高度的十分之四（取整），一次几段，上一屏的末几行仍在眼前。滚动是平滑的，系统设了减少动态效果时直接跳（docs/14 第 9 节）。
   - `o` 在新窗口打开原址，带 `noopener`、`noreferrer`，和来源链接、原文视图的“打开原网页”一样。这里的“原文”取原网页：阅读器里看不到归档的原件（ADR-074 第 5 条），原文视图本身也只给这个链接。没有原址时，`o` 什么也不做。
   - 下面几种情况，按键都不起作用：
     - 输入法正在组词（`isComposing` 或 `keyCode` 229）；
     - 同时按着 Ctrl、Meta 或 Alt；大写的 `J`、`K`、`O` 也不算；
     - 焦点在输入框、文本框、下拉框或可编辑的区域里；
     - 对话框开着（比如看大图）；
     - 按键已经被别的处理拦下。
   - 离开页面就不再响应。
3. **不在本片。**
   - `h` 高亮（T027）；
   - 公式按记法渲染；
   - 从搜索结果与回执打开阅读页、J03 与 J12 的端到端测试。

**代价。**
- “上三分之一”与“十分之四”是本片定的数值，docs/14 没有规定。
- 目录的当前项靠滚动时读每个小标题的位置，小标题很多时每次滚动都要读一遍。目录只列第 1–3 级，数量有限。

**验收。** `frontend/apps/web/src/reader.test.tsx`（jsdom 组件测试）：
- 目录跟随：
  - 小标题都没到那条线时没有当前项；
  - 第一个刚到线时它是当前项；
  - 窗口大小变化后第二个过了线，它是当前项；
  - 滚到底部时最后一项是当前项，没到底部时不是；
  - 当前项的样式照原型，用令牌。
- 按键：
  - `j`、`k` 各滚动窗口高度的十分之四，平滑；减少动态效果时直接跳；
  - `o` 在新窗口打开原址，带 `noopener,noreferrer`；
  - 下面这些情况既不滚动也不打开：Ctrl、Meta、Alt，组词，`keyCode` 229，大写，输入框、文本框、可编辑区域里，已被别的处理拦下，对话框开着；
  - 没有原址时 `o` 不打开；离开页面以后按键没有作用。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `frontend/apps/web/src/Reader.tsx`、`reader.css`、`reader.test.tsx`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改合同。

## ADR-077｜T008 第五片：从搜索结果与存入回执打开阅读页｜接受

**背景。**
- 阅读页在 `/item/<id>`（ADR-074），首页上还没有通向它的路。
- 原型：资料库的行、搜索结果、带资源的回执都能点开，打开 `#/item/<id>`。保险箱的回执打开保险箱页，提醒的回执打开提醒页。
- 文档对“结果列表里的 Enter”说法不一，两处都是 docs/ 的说明（同一层级，AGENTS.md 的事实来源第 4 层）：
  - docs/14 第 4 节：“列表里 `↑` `↓` 移动，`Enter` 打开”；
  - docs/31 第 7 节的快捷键表：Enter 是“提交；命令列表打开时为选中”，↑ ↓ “在命令列表或结果列表中移动”，没有写结果列表里选中一项以后 Enter 做什么。
- T037 的实现：结果列表是命令栏的 `listbox`（`aria-activedescendant`），↑ ↓ 选中一项，Enter 仍按标签提交，同样的文字再搜一次（`home.test.tsx` 有一条用例这样按）。
- 命令栏里有文字时，Tab 用来切换模式（docs/31 第 7 节），所以只用键盘的使用者到不了结果行，只能用 ↑ ↓。J12 要求不用鼠标完成收藏、搜索、阅读。
- 保险箱条目的查看在 T044。

**决定。**

1. **结果列表里的 Enter。** 用 ↑ ↓ 选中了一条结果时，Enter 打开它的阅读页，不再提交。没有选中时，Enter 照旧提交。
   - 这样 docs/14 第 4 节与 docs/31 第 7 节说的是同一件事：命令列表打开时 Enter 选中命令，结果列表里选中了一条时 Enter 打开它。这也是组合框的通常做法。
   - 结果只在搜索模式里显示：按 Tab 改成存入或备忘，结果就关上了（T037），Enter 按标签存入。所以 Enter 打开结果只发生在标签是搜索的时候。
   - T037 那条“选中一行再按 Enter，同样的文字再搜一次”的用例，改成先按 Esc 关上结果再按 Enter。它要验证的不变：新的回答从没有选中开始，输入框不指向已经没有的行。
2. **结果行是链接。**
   - 每条结果的标题与摘要是一个链接，指向 `/item/<id>`。
   - 结果行是 `listbox` 的选项，由输入框用 ↑ ↓ 到达，所以链接不进 Tab 的顺序（`tabIndex=-1`）。
   - 不带修饰键的左键点击在页面里打开（不重新载入）；带 Ctrl、Meta、Shift、Alt 或用别的键，交给浏览器（新标签页、新窗口）。
3. **回执的行是链接。**
   - 已存入的项（`succeeded`、`duplicate`），有资源、不是保险箱条目的，标题与摘要链接到它的阅读页，可以用 Tab 到达。
   - 还在处理、失败、取消的项没有链接。
4. **保险箱条目不在这里打开。**
   - 保险箱条目的结果与回执没有链接。
   - 选中一条保险箱结果时，Enter 照旧提交。
   - 它们要在保险箱页（T044）解锁以后查看。
5. **不在本片。** 下一片做 J12 的端到端测试：
   - 360、768、1440、2560 像素宽与 200% 缩放下阅读，页面不横向滚动，代码与表格在自己的框里滚动；
   - 只用键盘从搜索到阅读；
   - 暗色主题下代码与选中文字的对比。

**代价。**
- 选中一条结果以后，要再搜同样的文字，得先按 Esc 关上结果。
- 结果行里的链接对读屏软件是选项的一部分。读屏的使用者用 ↑ ↓ 与 Enter 打开，用不到这个链接。

**验收。**
- `frontend/apps/web/src/home.test.tsx`：
  - 结果行链接到各自的阅读页，不在 Tab 的顺序里；
  - 结果显示着、没有选中时，Enter 照旧再搜一次，页面不变；
  - ↓ ↓ 选中第二条，Enter 打开它的阅读页，不再搜索；
  - 保险箱条目的结果没有链接；选中它，Enter 照旧搜索，页面不变；
  - 选中一条以后按 Tab 改成存入：结果关上，Enter 存入，页面不变；
  - 改过的用例：Esc 关上以后 Enter 再搜，新的回答从没有选中开始。
- `frontend/apps/web/src/receipts.test.tsx`：
  - 已存入与已有的项链接到阅读页，在 Tab 的顺序里；
  - 处理中、保险箱、失败的项没有链接；
  - 带 Ctrl、Meta、Shift、Alt 或用中键点击时页面不变，交给浏览器；别的处理已经拦下的点击也不管；
  - 左键点击在页面里打开阅读页，浏览器自己的载入被取消；
  - 链接的样式照行本来的样子，指针移上去时标题加下划线。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `frontend/apps/web/src/App.tsx`、`Receipts.tsx`、`router.ts`、`ui/RowList.tsx`、`ui/ui.css`、`home.test.tsx`、`receipts.test.tsx`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改合同。

## ADR-078｜T027：版本、高亮与批注的锚点与重定位｜接受

**背景。**
- T027 的验收：高亮与批注锚定到块与偏移；正文出新版本后能重新定位，定位不唯一时提示而不是悄悄挪动；旧版本可查看可恢复。
- docs/10 第 7 节：锚点记录 version_id、block_id、exact quote、prefix/suffix 和偏移；新版本用 exact quote 加上下文重定位；不唯一则标记“需定位”，保留旧版高亮，不能移到错误段落装作成功。
- 合同已有：
  - `annotations` 表：version_id、block_id、quote、prefix、suffix、note、color、`anchor_state`（exact、relocated、needs_action）、revision；
  - `listAnnotations`、`createAnnotation`、`updateAnnotation`（带整个锚点，If-Match）、`deleteAnnotation`；
  - `listContentVersions`、`activateContentVersion`（If-Match）、`getContent` 的 `version_id`。
- 合同与文档的出入：
  - `Annotation` 的响应里没有 `anchor_state`，页面无从知道哪条需要定位，验收的“提示”做不到。
  - 表与接口都没有偏移的列。docs/10 说记录偏移；按事实来源的顺序以合同为准，偏移不存，由 quote 与上下文在块里算出。
- 正文版本在这几处成为当前版本：抓取后的抽取（T007）、图片归档（ADR-071）、AI 结构操作（ADR-065）、Markdown 转换（ADR-066），以后还有用户恢复旧版本。

**决定。**

1. **合同：`Annotation` 加 `anchor_state`。**
   - 类型与表的列相同（`exact`、`relocated`、`needs_action`），必填。
   - 这是本 ADR 唯一的合同改动，由人合并。
2. **锚点。**
   - 一条高亮落在一个块里：块的文字是阅读页显示的那一串（代码是 `attrs.raw_code`，其余是 `text`；标记不算）。
   - 能高亮的块：小标题、段落、列表项、代码、脚注、公式。表格（各格的文字连成一串，夹着制表符与换行）、图片、被排除不显示的块及其中的块都不能。跨块的选择也不能高亮，工具条不出现。
   - 只能在资源的当前版本上新建：旧版本是历史，只读（`createAnnotation` 对旧版本 409 `invalid_state`；不是这个资源的版本 404）。块里找不到“前文、原文、后文”连在一起，或原文是空的，422。
   - `quote` 是选中的文字；`prefix`、`suffix` 是块里紧挨着它的前后文字，各取最多 32 个字符（块的开头或结尾就短一些）。
   - 偏移不存：在块的文字里找 `prefix + quote + suffix`，找到的位置就是偏移；找不到就退到只找 `quote`。
3. **重定位：版本成为当前时，在同一个事务里做。**
   - 对象：这个资源里锚在别的版本上的批注。
   - 在新版本的所有块里找 `quote` 出现的位置：
     - 只出现一次：移过去，`relocated`；
     - 出现几次：只留前后文字都对上的；剩一处就移过去，`relocated`；
     - 其余情况（没有，或前后文字也分不出）：不移，`needs_action`，仍锚在旧版本上。
   - 移过去时更新 version_id、block_id、prefix、suffix（取新位置的前后文字），revision 加一。
   - 锚在新的当前版本上、原来是 `needs_action` 的（用户恢复了那个旧版本），改回 `exact`。
   - 五处让版本成为当前的代码都调用同一个函数，测试逐处核对。
   - 锁的顺序：先锁资源这一行，再锁它的批注。让版本成为当前的代码先改资源这一行；新建与修改批注先对资源这一行取共享锁，再读当前版本、锁批注。这样正在换版本时新建的批注会等它换完，不会锚在刚刚不再是当前的版本上，两边也不会互相等。
4. **页面。**
   - 阅读页的清洁正文视图里，当前版本上的批注画成高亮，颜色照 `color`；有批注文字的高亮可以点开看、改、删。
   - 选中一个块里的文字，出现工具条：四种颜色与“批注”。键盘使用者用 Shift 加方向键选中后，Tab 到工具条。
   - 需要定位的批注列在目录下方，显示原文与批注；可以打开它锚着的旧版本看，或在当前版本里重新选中文字、把它锚过来（`updateAnnotation` 带新的锚点，成为 `exact`），或删除。
   - 版本：列出各个版本（时间、解析器、当前的那个）；可以只读地看旧版本，页面上方说明这是旧版本，有“恢复为当前”。
   - `listContentVersions` 只列已验证的版本：候选的、被拒的不是资源的正文，也不能恢复。新的在前。保险箱条目没有版本，列表是空的。
   - `activateContentVersion`：
     - If-Match 是资源的 revision。资源不在或属于别的工作区 404；revision 不对 412；版本不是这个资源的 404；没验证过的 409 `invalid_state`。
     - 在一个事务里：先锁资源这一行，改当前版本、revision 加一，再按第 3 条重定位批注。返回的资源与 `getResource` 的一样。
     - 已经是当前版本的，什么都不写，照样返回资源。
5. **不在 T027。** 跨块高亮、导出批注（T038）、批注的搜索。

**代价。**
- 不存偏移，块里同一段文字出现几次、前后文字也一样时，新建的高亮落在第一处。
- 跨块的选择不能高亮，要分几次；表格与图片不能高亮。
- 移过去时前后文字按新位置重取，以后再换回老版本，可能因为前后文字对不上而需要定位。

**验收。**
- 后端（`tests/security` 里接口与任务的测试，真实 PostgreSQL；锚点的规则另有 `tests/unit` 的单元测试）：
  - 批注的增删改查、If-Match、别的工作区看不到；
  - 重定位的三种结果，`needs_action` 不移动、旧版本恢复以后回到 `exact`；
  - 五处成为当前版本的地方都会重定位；
  - 锁：正在换版本时新建、修改批注的请求等它换完（测试核对请求等的正是换版本的那个连接）；等锁期间调用者被登出的，401，什么都不写（与其他等锁的写入一样）。
- 页面（jsdom）：画高亮、选中后的工具条、新建、改、删、需要定位的列表、版本列表、看旧版本、恢复。
- 端到端：高亮一段文字，正文出新版本以后高亮还在对的地方；出现两处无法分辨时提示需要定位。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `contracts/openapi.yaml`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`（本条）；实现在后续提交。

## ADR-079｜T027 的页面：高亮、批注与版本，侧栏与文案键｜接受

**背景。**
- ADR-078 第 4 条定了页面要做的事：画高亮、选中文字后的工具条、改与删、需要定位的列表、版本列表、看旧版本、恢复。接口由 T027 第 1、2 片提供。
- 原型 `w08-reader`（`design/web/app.js` 的 `W.views.item`，`design/app.css` 的 `.reader`、`.aside`、`.mini`、`.prose mark`）：
  - 阅读页三栏：目录、文章、280 像素的侧栏；1100 像素以下只有一栏，侧栏排到文章下面。
  - 侧栏的“批注”一节列出批注（原文与批注文字，“×”删除，`aria-label` 是“删除批注”）；没有批注时说“选中正文里的一句话，再点“加批注”。”；“加批注”按钮取当前选中的文字，弹出对话框写批注，批注不能是空的（“写点什么”）。
  - 正文里有批注的原文画成 `<mark>`：琥珀色（`--hue-amber`）34% 的底，字色不变。
- 原型的侧栏还有隐私、相关的旧收藏、归档与删除，分别属于别的任务（T034、T030 等），T027 只做“批注”与“版本”两节。
- 界面文案只来自 `contracts/i18n`（D19），颜色、间距只用令牌（D24）。

**决定。**

1. **侧栏。** 阅读页照原型改为三栏，`.reader` 加第三列 280 像素的侧栏（`aside`），1100 像素以下一栏、侧栏在文章之后。资源有正文（有当前版本、不是保险箱条目）时才有侧栏，侧栏里依次是“批注”“版本”两节。
2. **画高亮。**
   - 清洁正文视图里，锚在正在看的那个版本上的批注（当前版本：`exact` 与 `relocated`；旧版本见第 5 条）画成 `<mark>`。
   - 位置：在块的文字里找“前文 + 原文 + 后文”，找到就取其中的原文；找不到退到原文第一次出现的地方；都找不到就不画（侧栏里照样列出）。
   - 颜色照 `color`：黄 `--hue-amber`、绿 `--hue-green`、蓝 `--hue-blue`、粉 `--hue-rose`，都与原型一样取 34% 的底；`none` 不上底色，有批注文字时画一条虚线下划线。
   - 一段高亮跨过粗体、链接这些标记时，分成几段画，每段都是同一条批注的。点一段高亮打开这条批注的修改框。
3. **侧栏的“批注”。**
   - 先列锚在当前版本上的，按新建的先后：颜色块、原文（点它滚动到正文里的高亮）、批注文字、“修改”、“删除批注”（×）。
   - 再列需要定位的（`needs_action`），小标题“需要重新定位”，下面一句说明；每条有“重新定位”“看它原来的版本”“删除批注”。
   - 修改框：原文、批注文字、颜色（五个选项），“取消”“保存”。保存发 `updateAnnotation`，锚点照旧，带读到的 revision。
   - 删除直接删，与原型一样不再确认。
   - 412：别处刚改过，重新读一遍批注，提示“批注刚在别处改过，已重新读取。”，什么都不覆盖。别的失败提示“没能保存批注，请再试一次。”，修改框不关。
4. **选中文字后的工具条。**
   - 只在清洁正文视图的当前版本里：选中的文字在同一个能高亮的块里（ADR-078 第 2 条），且不全是空白，就在这个块的下方出现工具条（`role="toolbar"`，名字“高亮”；盖在后面的正文上，不挤动版面）：四种颜色的按钮（“用黄色高亮”等）与“加批注”。跨块、在表格或图片里、在旧版本里，都不出现。Esc 或选区消失就收起。
   - 工具条在文档顺序里紧跟选区所在的块，用 Shift 加方向键选中文字的键盘使用者按 Tab 就到。界面源码不写 `style`（D24、docs/39 第 4 节），工具条不按选区的坐标摆放，所以摆在块的下方，不在选区的正旁边。
   - 点一段高亮打开修改框（第 2 条），但在它上面拖选文字时不打开。
   - 点颜色：新建一条这个颜色、批注文字为空的高亮。点“加批注”：对话框“加批注”，写批注（不能空，“写点什么”），黄色。
   - 前后文字取选区在块里前后各 32 个字符（按字符算，不按 UTF-16 码元），与后端一致。
   - 新建成功，这条加进侧栏、画进正文，选区收起。失败：409（正在看的版本已经不是当前的）或 422（选中的文字与正文对不上）时重新读取这一项（资源、正文与批注）；任何失败都提示“没能保存批注，请再试一次。”，“加批注”的对话框不关，已写的批注留着。
5. **需要定位的批注。**
   - “重新定位”：这条进入“待放”状态，侧栏说“在正文里选中要放的文字，再点“放在这里”。”；工具条多一个“放在这里”，点了发 `updateAnnotation`，新的锚点、原来的批注文字与颜色，带读到的 revision，成为 `exact`。Esc 取消待放。
   - 放的失败照第 3 条与第 4 条：412、404 重新读批注并提示“批注刚在别处改过，已重新读取。”；409、422 重新读取这一项；别的失败提示“没能保存批注，请再试一次。”。
   - “看它原来的版本”：打开它锚着的旧版本（第 6 条），这条画在那里。
6. **版本。**
   - 侧栏的“版本”一节列出 `listContentVersions` 的结果：时间、解析器；当前的那个标“当前”，别的有“查看”。
   - 查看旧版本：正文换成那个版本（`getContent` 带 `version_id`），上方一条说明“这是 {time} 的版本，只能看。”，带“恢复为当前”与“回到当前版本”。旧版本里不出现工具条，锚在那个版本上的批注照第 2 条画出来。
   - “恢复为当前”：`activateContentVersion`，If-Match 是资源的 revision。成功以后重新读资源、正文、批注与版本，提示“已恢复为当前版本。”。412：重新读一遍，提示“这一项刚在别处改过，已重新读取，请再试一次。”。别的失败：“没能恢复这个版本，请再试一次。”。
   - 版本列表照接口的顺序（新的在前）；时间按界面语言写日期与时刻。读不到列表时这一节只有标题。当前版本变了（恢复、图片重试出了新版本）就重新读列表。
   - 读旧版本的正文失败：提示“没能读到这一项。”（已有的 `reader.failed`），仍看当前版本。说明里的时间取自版本列表：列表还没读到时与正文一起再读；列表里没有这个版本，也按读不到处理。看旧版本时没有图片重试的按钮（它重取的是当前版本）；侧栏的“批注”一节照旧列当前版本上的，它们在旧版本里没有高亮可跳。412 以后仍看那个旧版本，可以再点“恢复为当前”；重新读到的当前版本正是它（别处先恢复了它）时，按当前版本显示。
7. **样式。** 高亮的底色在明暗两套主题下与正文字色的对比度都要达到 AA，进 T061 的对比度检查；侧栏用原型的 `.aside`、`.mini` 的做法，取已有的令牌。
8. **文案键**（`contracts/i18n/zh-CN.json` 与 `en.json`，32 个）：

   | 键 | 中文 | 英文 |
   |---|---|---|
   | `reader.annotations.empty` | 选中正文里的一句话，再点“加批注”。 | Select a sentence in the text, then “Add note”. |
   | `reader.annotation.add` | 加批注 | Add note |
   | `reader.annotation.add_title` | 加批注 | Add a note |
   | `reader.annotation.note` | 批注 | Note |
   | `reader.annotation.required` | 写点什么 | Write something |
   | `reader.annotation.edit` | 修改 | Edit |
   | `reader.annotation.edit_title` | 修改批注 | Edit note |
   | `reader.annotation.delete` | 删除批注 | Delete note |
   | `reader.annotation.color` | 颜色 | Colour |
   | `reader.color.yellow` | 黄色 | Yellow |
   | `reader.color.green` | 绿色 | Green |
   | `reader.color.blue` | 蓝色 | Blue |
   | `reader.color.pink` | 粉色 | Pink |
   | `reader.color.none` | 不高亮 | No highlight |
   | `reader.highlight.toolbar` | 高亮 | Highlight |
   | `reader.highlight.with` | 用{color}高亮 | Highlight in {color} |
   | `reader.annotation.failed` | 没能保存批注，请再试一次。 | The note could not be saved. Try again. |
   | `reader.annotation.changed` | 批注刚在别处改过，已重新读取。 | The notes were just changed elsewhere and have been reloaded. |
   | `reader.annotation.needs_action` | 需要重新定位 | Needs placing again |
   | `reader.annotation.needs_action_help` | 正文换了版本，这些批注在新的正文里没有确定的位置。 | The text has a new version, and these notes have no certain place in it. |
   | `reader.annotation.place` | 重新定位 | Place again |
   | `reader.annotation.place_help` | 在正文里选中要放的文字，再点“放在这里”。 | Select the text in the article, then “Place here”. |
   | `reader.annotation.place_here` | 放在这里 | Place here |
   | `reader.annotation.view_version` | 看它原来的版本 | See the version it was on |
   | `reader.version.current` | 当前 | Current |
   | `reader.version.view` | 查看 | View |
   | `reader.version.old` | 这是 {time} 的版本，只能看。 | This is the version from {time}. It is read only. |
   | `reader.version.restore` | 恢复为当前 | Make it current |
   | `reader.version.back` | 回到当前版本 | Back to the current version |
   | `reader.version.restored` | 已恢复为当前版本。 | This version is now the current one. |
   | `reader.version.changed` | 这一项刚在别处改过，已重新读取，请再试一次。 | This item was just changed elsewhere and has been reloaded. Try again. |
   | `reader.version.failed` | 没能恢复这个版本，请再试一次。 | That version could not be made current. Try again. |

   原型里有这句话的（`reader.annotations.empty`、`reader.annotation.add`、`reader.annotation.add_title`、`reader.annotation.note`、`reader.annotation.required`、`reader.annotation.delete`），中英文都照原型。“取消”“保存”用已有的 `common.cancel`、`common.save`。

9. **分片。** 第 3 片分两半，各自不超过 400 行手写代码：3a 读批注、画高亮（第 2 条）；3b 侧栏、侧栏的列表、修改与删除（第 1、3 条）。第 4 片：工具条与新建、需要定位的批注（“看它原来的版本”要用第 5 片的旧版本视图，随第 5 片做）。第 5 片：版本。第 6 片：端到端测试。

**代价。**
- 侧栏占去 280 像素，1100 到 1300 像素宽的窗口里正文栏窄于 720 像素（原型也是这样）。
- 用键盘选中文字要靠浏览器的光标浏览（多数浏览器按 F7 打开）；侧栏的列表与修改框不依赖选中，键盘都能用。
- 删除不再确认，与原型一致；误删只能重写。

**验收。**
- 页面（jsdom，`frontend/apps/web/src/`）：第 1–6 条的每一条：侧栏有无与两节；高亮的位置、颜色、跨标记分段、找不到时不画；列表的顺序与内容；修改、删除、412 与失败；工具条出现与不出现的情况、新建两种、前后文字；待放与放在这里；版本列表、看旧版本、恢复、412 与失败。
- 样式与对比度：三栏与一栏；四种高亮底色在明暗主题下都达到 AA。
- 端到端（第 6 片）：高亮一段文字，正文出新版本以后高亮还在对的地方；出现两处无法分辨时提示需要定位；恢复旧版本。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值、令牌。
- 实现：`frontend/apps/web/src/` 下的阅读页（`Reader.tsx`、`Prose.tsx`、`reader.css` 与新的批注、版本组件）及其测试，`tests/e2e/`。

## ADR-080｜T023：外观偏好的设置、保存与生效｜接受

**背景。**
- T023（R023）：主题、字号、列表视图的选择被记住；只用系统字体，没有对外部字体服务的请求。步骤：偏好本地保存并同步到服务器；网络面板断言无第三方字体请求。
- 合同已有：`Preferences.appearance`（`theme`：`system`、`light`、`dark`；`reader_font_size`：14 到 24 的整数；`list_density`：`comfortable`、`compact`；都可不填），`setPreferences` 只写给出的字段，`appearance` 整个替换；没存过的键不返回，界面用自己的默认（`backend/app/api/preferences.py`）。
- docs/14 第 7 节：主题（跟随系统、浅色、深色）、阅读字号、列表密度，保存在本机并同步到服务器；只用系统字体，页面不向任何第三方请求字体、统计脚本或其他资源。docs/39 第 3 节：字号七级 12、13、14、16、20、28、40，阅读正文 17 像素、行高 1.85。
- 原型 `w18-settings` 的“偏好”分区：界面语言之后有“主题”（跟随系统、浅色、深色）与“阅读字号”（小、中、大，16、17、19 像素），没有列表密度。
- 界面源码不写 `style`（docs/39 第 4 节，ESLint 的 `noStyleInSource`），字号只取令牌。

**决定。**

1. **位置。** 设置的“偏好”分区，“界面语言”之后依次三行，都是分段按钮（原型的 `segs`，按下的那个 `aria-pressed`）：
   - 主题：跟随系统、浅色、深色。
   - 阅读字号：小、中、大。
   - 列表密度：宽松、紧凑。
2. **取值。**
   - 阅读字号的三档是 16、17、20 像素：docs/39 字号级里的 16（`--fs-lg`）、20（`--fs-xl`）与阅读正文的 17（`--fs-read`）。原型的 19 不在字号级里，也没有令牌，不用。
   - 没存过的：跟随系统、17、宽松。
   - 服务器存着别的字号（合同允许 14 到 24 的整数，别的客户端可能写）：按最近的一档显示与阅读，一样近取小的；不改写服务器的值，直到用户在这里选一档。
3. **生效。** 都在 `<html>` 上，样式写在 CSS 里：
   - 主题：`data-theme="light"` 或 `"dark"`；跟随系统时不设（`design/tokens.css` 按系统的明暗）。
   - 阅读字号：`data-reading="16"`、`"17"`、`"20"`；阅读页正文 `.prose` 的字号取对应的令牌，行高不变。
   - 列表密度：紧凑时 `data-density="compact"`；行列表（`.row`）上下的内边距从 12 像素（`--s-3`）减到 8 像素（`--s-2`），摘要只显示一行。宽松时不设。
4. **本机与同步。**
   - 本机：浏览器的 `localStorage`，键 `tv.appearance`，只存这三项（JSON）。页面一打开就照它生效，登录页也一样；读不出或不合合同的项按没存过处理。
   - 登录以后（会话读到时）读 `getPreferences`：服务器存过的项为准，写回本机；服务器没存过的项照本机。读失败：照本机。
   - 选一项：立刻生效，写本机，再发 `setPreferences`，`appearance` 是三项合在一起的整个对象（合同整个替换，未选过的项也带上当前值）。失败：提示“没能保存到服务器，这台设备上照样生效。”，本机的照旧。
   - 同一浏览器的别的标签页：`storage` 事件到了就照新值生效。
   - 退出登录不清本机的外观：它是这台设备的选择。
5. **登录页的“切换主题”。** 照旧在浅色、深色之间切换这一页；现在也写进本机（登录以后按第 4 条与服务器对齐）。
6. **不向第三方请求。** 字体栈只有系统字体（`design/tokens.css` 已是），页面不加载任何字体文件。端到端测试打开登录页、首页、阅读页与设置页，记下页面发出的每个请求：都发往应用自己的源，没有字体类的请求。
7. **文案键**（`contracts/i18n/zh-CN.json` 与 `en.json`，12 个）：

   | 键 | 中文 | 英文 |
   |---|---|---|
   | `settings.appearance.theme` | 主题 | Theme |
   | `settings.appearance.theme.system` | 跟随系统 | System |
   | `settings.appearance.theme.light` | 浅色 | Light |
   | `settings.appearance.theme.dark` | 深色 | Dark |
   | `settings.appearance.reading` | 阅读字号 | Reading size |
   | `settings.appearance.reading.small` | 小 | S |
   | `settings.appearance.reading.medium` | 中 | M |
   | `settings.appearance.reading.large` | 大 | L |
   | `settings.appearance.density` | 列表密度 | List density |
   | `settings.appearance.density.comfortable` | 宽松 | Comfortable |
   | `settings.appearance.density.compact` | 紧凑 | Compact |
   | `settings.appearance.failed` | 没能保存到服务器，这台设备上照样生效。 | Not saved to the server. It still applies on this device. |

   原型里有的（主题三项、阅读字号三项），中英文照原型。
8. **分片。** 第 1 片：本条与文案键（合同）。第 2 片：外观的读、存、生效与设置页的三行。第 3 片：端到端测试（选了以后刷新、换一个浏览器上下文登录仍是那样；没有第三方请求）。

**代价。**
- 阅读字号只有三档，合同允许的别的值只能按最近的一档读。
- 两台设备同时改外观，后保存的整个覆盖先保存的（合同没有 revision）。
- 本机存的外观在退出登录以后还在，下一个在这台设备上登录的人会先看到它，直到读到自己的。

**验收。**
- 页面（jsdom）：三行的按钮与按下状态；选了立刻改 `<html>` 的属性、写本机、发 `setPreferences`（整个 `appearance`）；失败的提示；登录以后服务器的为准、没存过的照本机；别的字号按最近的一档；`storage` 事件；登录页的切换写本机；本机读不出时的默认。
- 样式：三档字号各取对应的令牌；紧凑时行的内边距与摘要行数。
- 端到端：选了深色、大、紧凑，刷新以后还是；另开一个浏览器上下文登录同一账号，也是；登录页、首页、阅读页、设置页没有发往别处的请求，没有字体请求。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、类型、枚举值、令牌。
- 实现：`frontend/apps/web/src/` 下的外观（新）、`Settings.tsx`、`theme.ts`、`SignIn.tsx`、`App.tsx`、`reader.css`、`ui/ui.css` 及其测试，`tests/e2e/`。

## ADR-081｜T039：网址的标题与简介、资源列表、网址页｜接受

**背景。**
- T039（R039）：只收藏网址（`fetch_content=false`）时得到标题、简介、标签，类型 website、子类型 bookmark；`/网址` 加关键词能在所有存过的原始链接、标题、域名、备注里找到它；可按域名筛选。步骤：抓取元数据（标题、描述、站点图标）而不归档正文；搜索 `scope=urls` 的实现与排序；网址列表页按域名分组。设计 `w14-links`，旅程 J18。
- 已经有的：
  - 存入：`fetch_content=false` 的链接存为 website、bookmark；按链接判断是网站首页或工具站的（`links.classify_url` 的 `website`）也是，视频站的是 website、video（`pipeline.kind_of`）。这些资源不抓取（ADR-050 第 1 条），标题是链接本身，`processing_state` 一直是 `partial`。
  - 搜索：`scope=urls` 只在标题、原始链接（域名是链接的一部分）与备注里按关键词找，标题的命中算两次（ADR-059）；`filters.domains` 按域名与它下面的子域名过滤。网页端在首页打 `/网址` 加词时发 `scope=urls`（T037）。
  - 短页面（ADR-060）：抓取、清洗以后正文不足 500 个字符的改为 website、bookmark，取页面的标题，没有简介。
- 缺的：
  - 简介没有地方存。`resources` 只有 `ai_summary`（模型生成的，接口里是 `Resource.summary`）；页面自己写的简介（`<meta name="description">`）不是模型生成的，AGENTS.md 要求原件、清洁正文、使用者写的、AI 生成的分开存。
  - 站点图标也没有地方存（没有列，`version_artifacts.role` 里也没有）；原型 `w14-links` 的行里不显示图标。
  - `listResources` 还没有实现（ADR-073：归 T004，M3）。R039 的接口里有它，网址页要按类型列出全部网址。
  - 网址页（`/links`）还没有。

**决定。**

1. **元数据任务（`metadata`）。**
   - 存入做出一个有原始链接的 website 资源（bookmark 或 video）时，在同一事务里排一个 `metadata` 任务（payload 是 `resource_id`；去重键 `metadata:<资源 id>:<原始链接的 SHA-256>`）。别的类型、生成的内容都不排；合并进已有资源的存入不排。
   - 抓哪个链接：做出这个资源的最早一个存入项里写的链接（`ingestion_items.input_url`，取页函数按写的样子判定地址，ADR-047 第 2 条）；存入项已经不在的，用资源的原始链接。
   - 任务用 ADR-047 的取页函数抓它：同样只经出口代理（ADR-049），同样的上限、超时与重定向规则，每次尝试照抓取任务记一次 `fetch_requests`（ADR-050 第 2 条）。只读，不存：不写原件，不建正文版本，抓到的字节读完就丢。回应的媒体类型不是 `text/html` 或 `application/xhtml+xml` 的不读；视频不下载（D09，同抓取任务）。
   - HTML 由受限子进程（ADR-055）照清洗读：同一个 `extract` 入口，输入是在内存里照 ADR-050 第 3 条做出的记录（不保存）。清洗的结果多一项简介：
     - 标题：清洗取的页面标题（ADR-056；ADR-059 第 1 条：页面没有标题时不算有）。
     - 简介：`<meta name="description">` 的 `content`，没有或是空的就取 `<meta property="og:description">` 的；连续的空白合成一个空格，去掉两端；空的算没有；超过 1000 个字符的取前 999 个再加“…”。
     - 语言：清洗取的语言。
   - 写回（一个事务，资源还在而且仍是 website 时）：
     - 标题仍是存入时的链接时换成页面的标题（与 ADR-059 第 1 条的条件相同），页面没有标题就不换；
     - `page_description` 写页面的简介，没有就是 null；
     - 页面给了语言就写 `content_language`；
     - `processing_state` 改为 `ready`，`revision` 加 1。
   - 抓不到（被拒、失败、不是 2xx、超时）：照 ADR-050 第 4 条，能重试的原因按它的次数与间隔重试；最后仍抓不到，任务失败（错误码是抓取的原因）。不是 HTML、是视频：任务成功，什么也不读。子进程读不出：照清洗任务（ADR-058）重试或失败。这些情况下标题仍是链接，没有简介，`processing_state` 照样改为 `ready`，`revision` 加 1（任务失败时在它失败的那个事务里改）。网址本身已经存好，抓不到元数据不算“需要处理”；存入的回执不变（这一项在存入时已经完成）。
   - 短页面（ADR-060）：清洗以后存为网址的页面，同时按上面的规则写简介（清洗的结果多一项简介）。
   - 已经建好的库：迁移 0003 加列（第 2 条），并给每个有原始链接、仍是 `partial` 的 website 资源排一个 `metadata` 任务（按工作区，同迁移 0002 的做法；去重键相同，再跑一次不会重复）。
2. **简介存在哪里。**
   - `resources` 加一列 `page_description text`，可以为空，`CHECK (page_description IS NULL OR (length(page_description) > 0 AND length(page_description) <= 1000))`。它是页面自己写的简介，属于原件，不是模型生成的，也不是使用者写的。
   - `Resource` 加必有的字段 `description`（字符串或 null，只读），就是这一列；`summary` 仍是模型生成的那段，不变。`getResource` 照返回它。
   - 改法照 ADR-065 第 2 条：直接改 `database/001_initial.sql`；已经建好的库由迁移 0003 补上（`ADD COLUMN IF NOT EXISTS` 与同样的 CHECK）。
   - 搜索不变：`scope=urls` 仍只找原始链接、标题、域名、备注（docs/13），简介不参与。
3. **站点图标不做。** 没有地方存它（加列或文件角色都要另改合同），原型的网址页与它的行里都不显示图标（D24：界面以原型为准），R039 的验收也只要标题、简介、标签；抓图标还要再向网站发一个请求。T039 步骤里的“站点图标”因此不做，记进 `tasks/IDEAS.md`。
4. **`listResources`。** R004 的接口，先由 T039 提供（R039 的接口里也有它），T004 照用。
   - 权限 `resource:read`，令牌或会话；只列自己工作区的。
   - 过滤，都照合同的参数：
     - `type`、`subtype`：等于；
     - `library_state`：等于，默认 `saved`；
     - `tag`：有这个标签（不论来源）；`category`：在这个分类里；
     - `read_later`：`pending` 是 `read_later_at` 有值而 `read_later_done_at` 没有；`done` 是两个都有；
     - `domain`：原始链接的主机是它，或在它下面（与 `filters.domains` 相同：主机转小写、去掉末尾的点；给的域名也一样）；密文不算有链接。
   - 排序：
     - `created_desc`（默认）：`created_at` 新的在前；
     - `updated_desc`：`updated_at` 新的在前；
     - `read_later_desc`：`read_later_at` 新的在前，没有的排在最后；
     - `stars_desc`：GitHub 仓库那一行的星标数多的在前，没有的排在最后；
     - 值一样的按 `id` 排，翻页不重不漏。
   - 翻页：`limit` 默认 30，至多 100。`next_cursor` 是不透明的字符串，带着排序方式、上一页最后一项的排序值与 id；没有下一页时是 null。游标读不出，或者和这次的排序不符：422 `invalid_request`，`details.fields` 是 `["cursor"]`（与 `searchKnowledge` 的坏游标相同；错误码表里没有 `validation_error`）。
   - 每一项是 `Resource`，字段与 `getResource` 返回的相同。只读，`Cache-Control: private, no-store`。
   - `tests/contract/test_auth_contract.py`：R039 的三个接口（`createIngestion`、`searchKnowledge`、`listResources`）都有了，R039 记为已提供。R004 的两个接口（`getResource`、`listResources`）也都有了，但它的 GitHub 元数据（星标数的采样等）归 T004，所以 R004 不记为已提供；`getResource` 从“先于需求提供”改记为“提供了一部分”（`SERVED_IN_PART`，归 R004），因为那张表要求“先于需求提供”的接口所属的需求还有没提供的接口，而 R004 已经没有了。
5. **网址页（`/links`，原型 `w14-links`）。**
   - 地址 `/links`，可以带 `q`（要找的词）、`domain`（只看这个域名）、`all=1`（包含其他收藏的链接）。
   - 标题是“网址”（`links.title`）。标题下面的说明：没有 `q` 时是 `links.intro`；有 `q` 时是 `links.found`（词与条数）。
   - 开关“包含其他收藏的链接”（`links.include_all`，`role="switch"`）：关着只列 website；开着列所有有原始链接的资源。
   - 读：
     - 没有 `q`：`listResources`，开关关着带 `type=website`，开着不带 `type`、只留有原始链接的；每页 100 条，读到没有下一页为止，至多 20 页（2000 条），更多的不列。
     - 有 `q`：`searchKnowledge`（`scope=urls`，`mode=keyword`）；开关关着只留 `resource_type` 是 website 的结果。
   - 按域名分组：域名是原始链接的主机名去掉开头的 `www.`。组按条数从多到少排，一样多的按域名；组头是域名（等宽字）与条数；组里照读到的顺序。
   - 域名筛选：一排按钮，“全部域名”（`links.all_domains`）与条数最多的 8 个域名，各带条数；按下的那个 `aria-pressed`。按一个域名只显示那一组，地址带上 `domain`。
   - 每一行：
     - 列出时：类型的标记，标题，副行（简介；没有就是模型的简介；再没有就是备注），脚注（使用者的标签与模型的标签、域名），右边是类型名。
     - 查找时：类型的标记，标题，副行是结果的摘录，脚注是域名，右边是类型名。
     - 点一行打开它的阅读页。
   - 什么都没有：`links.empty` 与 `links.empty_hint`。读失败：`links.failed` 与“重试”（`error.retry`）。
   - `/网址`：命令栏里打 `/网址` 加词按回车，打开 `/links?q=<词>`；只有 `/网址` 按回车，打开 `/links`（原型 `submit` 的做法）。首页不再在原处按 `scope=urls` 搜：打字时有命令就不做实时搜索（照旧，原型 `core.js` 的 `!found.command`），回车去网址页，在那里找。
6. **文案键**（`contracts/i18n/zh-CN.json` 与 `en.json`，7 个，中英文照原型）：

   | 键 | 中文 | 英文 |
   |---|---|---|
   | `links.intro` | 只存了链接、标题、简介的书签。想在所有收藏的原始链接里找，打开右边的开关，或输入 /网址 加关键词。 | Bookmarks: link, title and description only. To search the source links of everything you saved, flip the switch or type /link and a word. |
   | `links.include_all` | 包含其他收藏的链接 | Include links of other items |
   | `links.all_domains` | 全部域名 | All sites |
   | `links.found` | 在存过的链接里找“{query}”：{count} 条。 | {count} links matching “{query}”. |
   | `links.empty` | 没有网址 | No links |
   | `links.empty_hint` | 粘贴一个网站首页的链接，或在扩展里点“收藏网址”。 | Paste a site address, or use “Save link” in the extension. |
   | `links.failed` | 没能读到网址，请再试一次。 | The links could not be loaded. Try again. |

   `links.failed` 原型里没有（原型没有后端），照 `reader.failed` 的说法。
7. **不在 T039 的。**
   - “抓取正文”（原型里书签行右边的按钮，把网址改成文章并抓正文）。合同里 `refreshResource` 的 `content` 目标现在只重试抓取或读取失败的文章（ADR-052、ADR-063）；把网址改成文章要先定类型怎么改、抓取任务怎么接到存入早已结束的资源上（ADR-050 的抓取任务跟着存入项走）。留给以后的任务，记进 `tasks/IDEAS.md`；网址页的书签行右边因此只有类型名。
   - 重新抓元数据（`refreshResource` 的 `metadata` 目标）：仍是 409，归 T017。
   - 视频（T060）：第 1 条的元数据任务对视频同样适用；T060 补它自己的验收（`contracts/vectors/url_kind.json`）。
8. **分片。** 第 1 片：本条，列与 `Resource.description`（`getResource` 返回它），文案键（合同）。第 2 片：元数据任务、短页面的简介、迁移 0003。第 3 片：`listResources`。第 4 片：网址页与 `/网址` 的回车。第 5 片：端到端测试（J18）。

**代价。**
- 网址页一次最多列 2000 条，更多的只能用 `/网址` 加词去找。
- 存入以后到元数据任务做完以前，网址的标题是链接本身。
- 抓不到的网站只有链接作标题、没有简介，也没有重新抓的办法，直到 T017。
- 简介不参与搜索。

**验收。**
- 合同：规格校验的 db 档（PostgreSQL 17 实机）：`page_description` 能写 null 与 1 到 1000 个字符，空串与 1001 个字符被拒。`getResource` 的回应按 OpenAPI 校验，带 `description`。
- 元数据（集成测试，真实 PostgreSQL，页面替身，不上网）：只收藏网址的链接得到页面的标题与简介，`ready`；`og:description` 的退路；空白与截断；不是 HTML、抓不到、读不出时标题仍是链接、`ready`；不写原件、不建版本；别的类型不排任务；短页面也有简介；迁移 0003 补列、给旧的网址排任务、再跑不重复。
- `listResources`（按 OpenAPI 校验）：各个过滤、四种排序、翻页每页不重不漏、坏游标 422、别的工作区的看不到、令牌要 `resource:read`。
- 网址页（jsdom，与原型对照）：分组与条数、域名筛选、开关、查找与条数、空、读失败与重试、`/网址` 的回车。
- 端到端（J18）：存一个只收藏网址的工具站链接，带一个 `#标签`，得到页面的标题与简介；`/网址` 加词按回车到网址页找到它；按域名筛选也能找到。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`database/001_initial.sql`、`validation/test_database_live.py`、`contracts/openapi.yaml`、`contracts/openapi.json`、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`；`tasks/IDEAS.md`。不新增接口、命令、枚举值、令牌。
- 实现：`backend/app/` 下的存入、新的元数据任务、清洗（结果多一项简介）、资源接口与迁移 0003 及其测试；`frontend/apps/web/src/` 下的网址页（新）、`Root.tsx`、`App.tsx` 及其测试；`tests/e2e/`。

## ADR-082｜T003：批量链接的预览、逐项结果与只重试失败项｜接受

**背景。**
- T003（R003）的验收：一次输入多条链接或拖入多个文件时逐项给出结果；超过 20 项先预览再确认；单批上限 200 项；重试只处理失败项。步骤：按 `contracts/enums.json` 的 limits 执行限额并给出明确提示；预览页区分新增、已存在、不支持；E2E 用 100 条链接，含重复与无效项。设计 `w03-receipts`，旅程 J04（“逐项结果可查看；已有资源不会重建，失败仅重试失败项，不重做已成功 AI 请求”）。
- 已经有的：
  - 存入（T001、ADR-044）：文字里的每个链接是一项，按写的顺序；超过 200 个链接整次 422（`invalid_request`，字段 `body.input_text`），什么都不写。链接按它的身份（`pipeline.identity`，docs/11 A02、A03）合并：身份已有资源的合并进去（`duplicate`），同一次存入里身份相同的后一项合并进前一项建的资源；没有身份的链接每次建一份，不会因此失败。
  - `getIngestion` 逐项给出状态；回执一项一行，最多显示 12 行（原型的条数），等使用者处理的行排在前面。
  - 补救（ADR-040、ADR-053）：首个任务失败到底时“重试”（`retryJob`，M1 的存入在一个事务里建全部项，任务失败时没有建成的项，重试就是只做失败的项）；没取到正文的项（`FETCH_BLOCKED`）各有“重试”（`refreshResource`）与“只留链接”；因数据本身失败的项（`ITEM_FAILED`）再做一次结果相同，补救是“放回命令栏”，放回的是整次存入的原文，ADR-040 写明“部分成功的存入，使用者应先从原文里删去已经建成的那几个链接再存”，“逐项重试归 M2 的分阶段管线（J04）”。
- 缺的：
  - 合同里没有预览：“已存在”只有服务器按身份规则才知道，`createIngestion` 一调用就存了。
  - 一次存 100 个链接，回执只看得到 12 行。
  - 部分失败时只能放回整次的原文；没取到正文的项只能一个一个重试。
  - 拖入文件：`uploadAsset` 没有实现，`asset_ids` 不为空时 422；文件转成正文是 T033 的（MD、HTML、TXT、DOCX、PDF），图片是 T048 的（M4）。按行拆链接清单、每行的备注（`link_extract`）是 T049 的（M4）。

**决定。**

1. **预览接口 `previewIngestion`（新）。**
   - `POST /api/v1/ingestions/preview`，权限 `ingest:write`，令牌或会话，请求体是 `IngestionRequest`。检查与拒绝与 `createIngestion` 完全相同、次序相同（请求体上限、字段校验、明文密钥 422 `secret_in_plaintext`、生成内容的 422、`asset_ids` 不为空的 422、超过 200 个链接的 422），引用资源的检查（ADR-039）也照做。
   - 只读：不写任何行，不排任务，不取页，不调用模型，不要 `Idempotency-Key`，不在日志里留输入。
   - 200 回 `IngestionPreview`：`items` 与 `createIngestion` 这时会建的项一一对应、次序相同（每个链接一项；没有链接的文字一项；生成的内容一项）。每项：
     - `status`：同一次请求里前面已有身份相同的项，是 `repeated`；否则身份在工作区已有资源（`resource_aliases`，不论它在资料库、归档、回收站还是只是发现的：存入会合并进它并放回资料库），是 `existing`；否则 `new`。没有身份的链接、没有链接的项总是 `new`。
     - `resource_id`：存入会合并进的已有资源（`existing`，以及身份已有资源的 `repeated`），否则 null。
     - `resource_type`、`resource_subtype`：有 `resource_id` 的是那个资源现在的；否则与 `IngestionItem` 在资源建好以前的规则相同（ADR-037）。
     - `title`：有 `resource_id` 的是那个资源的标题；否则与 `IngestionItem` 在资源建好以前的规则相同。与 `IngestionItem.title` 一样只给浏览器会话，令牌为 null。
   - 预览只说读的那一刻：之后到存入之间别处存了同一个链接，存入照它自己的规则合并（预览说 `new` 的项可以存成 `duplicate`）。这是已知边界，存入的结果以 `getIngestion` 为准。
   - 超过 200 个链接的 422（预览与存入都是）在 `details` 里另写 `limit: "batch_max_items"`（`contracts/enums.json` 的名字），让客户端说清是哪个上限；字段照旧是 `body.input_text`。

2. **命令栏：超过 20 项先预览。**
   - 存入模式下回车：输入里可能开始一个链接的地方（与存入拆链接的起点相同：不分大小写的 `http://`、`https://`，以及 `git@主机:`）多于 20 处时，先用要存的同一个请求体调 `previewIngestion`。存入的每个链接都从这样一处开始，所以多于 20 项的存入一定先预览。
   - 预览的项多于 20（`batch_preview_threshold`）时显示预览：新增、已存在、重复三个数，下面是每一项（类型标记、标题、状态），按钮“取消”与“存入 N 项”。不多于 20 项时不显示，直接存入。
   - 确认：用同一个请求体存入（新的幂等键，与任何一次存入一样）。取消：什么都不存，输入留在命令栏。
   - 预览被拒绝时照存入被拒绝时一样：输入留在命令栏，说明原因；超过 200 个链接的说“一次最多存 200 项”。预览没有回答（断网、5xx）时输入也留在命令栏，说明没能预览，可以再按回车。
   - 要发的请求体（JSON）的 UTF-8 字节数超过 `request_text_max_bytes`（2 MiB，服务器按收到的字节数对请求体执行的上限，超过时回 413，docs/09 第 5 节）时不发请求，提示输入太长；输入留在命令栏。
   - 预览里的“不支持”只出现在文件上（第 4 条）：链接没有存不了的（没有身份的链接也建一份），只有链接的预览没有这一类。

3. **回执：多于 20 项的一次存入。**
   - 一次存入的项多于 20 时，回执先是一行汇总：这次存了多少项，按状态的条数（已存入 `succeeded`，以及没取到正文、使用者选了“只留链接”的项：它的行显示已存入、完成，ADR-053；已存在 `duplicate`、待处理 `needs_action`、失败 `failed`、处理中 `queued` 与 `processing`、已取消 `cancelled`；为 0 的不显示；各数相加等于项数，docs/09 第 2 节），“展开全部 N 项”在这一行下面列出每一项的行（与现在一项一行相同，带各自的补救），再按“收起”。这次存入的补救（ADR-040 的“重试”或“放回命令栏”）在汇总行上，不在第一个失败项的行上。汇总这一行在 12 行里算一行，展开的各行属于它，不再受 12 行的限制；这次存入有失败的项、还没放回时，它整个像失败的行一样等使用者处理，排在别的行前面。
   - 不多于 20 项的存入照旧一项一行。
   - 只重试失败的项：
     - 首个任务失败到底：照旧“重试”（`retryJob`），M1 的存入任务失败时没有建成的项，重试做的就是失败的项。
     - 没取到正文的项（`FETCH_BLOCKED`，可以重试的，ADR-053）多于一项时，汇总行上有“重试没取到正文的 N 项”：逐个对它们调 `refreshResource`（一个回答了再发下一个），别的项不动；这次存入有项正在重新取时不显示这个按钮，一次只走一串。每项自己的“重试”“只留链接”在展开的行里照旧。
     - 因数据本身失败的项（`ITEM_FAILED`）：“放回命令栏”放回的原文在这次存入有项建成或合并了时（没取到正文的项也算：它的资源已经建好），只是这些失败项的链接，每行一个，按原来的顺序（原文里别的文字与 #标签已经随建成的项存好；要给这几项也加上，改的时候自己写）；没有一项建成或合并时照旧放回整次的原文。放回的规则在别的方面与 ADR-040 相同。
   - 为此 `IngestionItem` 加 `link`：这一项的链接，按输入里写的样子（`ingestion_items.input_url`）；没有链接的项为 null。与 `title` 一样只给浏览器会话，令牌为 null。
   - 这些都不重发已经建成或合并的项，不重做它们的模型请求（J04）。

4. **拖入文件不在这一片。** 上传（`uploadAsset`）、文件项（`asset_ids`）、预览里的“不支持”（类型不认、超过 25 MiB）、一批 20 个文件与合计 100 MiB 的上限，等 T033 的上传与转换以后，由那时写的 ADR 定，T003 的文件部分随它验收。在那之前命令栏照旧说附件暂时不能存（`command.hint.files`），T003 保持进行中。

5. **文案。** 新加的键（中文、英文）：

   | 键 | 中文 | English |
   | --- | --- | --- |
   | `batch.preview.title` | 存入前看一眼 | Check before saving |
   | `batch.preview.lead` | 这次要存 {count} 项。 | This save has {count} items. |
   | `batch.preview.new` | 新增 | New |
   | `batch.preview.existing` | 已存在 | Already saved |
   | `batch.preview.repeated` | 重复 | Repeated |
   | `batch.preview.confirm` | 存入 {count} 项 | Save {count} items |
   | `batch.preview.failed` | 没能预览，你的输入还在，可以再按回车。 | The preview failed. Your input is still here; press Enter to try again. |
   | `batch.too_many` | 一次最多存 {max} 项。你的输入还在，分几次存吧。 | At most {max} items can be saved at once. Your input is still here; save it in parts. |
   | `batch.too_long` | 输入超过 {limit}，存不了。你的输入还在。 | The input is over {limit} and cannot be saved. Your input is still here. |
   | `batch.summary` | 一次存入 {count} 项 | Saved {count} items at once |
   | `batch.count.saved` | 已存入 {count} | Saved: {count} |
   | `batch.count.existing` | 已存在 {count} | Already saved: {count} |
   | `batch.count.needs_action` | 待处理 {count} | Needs attention: {count} |
   | `batch.count.failed` | 失败 {count} | Failed: {count} |
   | `batch.count.processing` | 处理中 {count} | In progress: {count} |
   | `batch.count.cancelled` | 已取消 {count} | Cancelled: {count} |
   | `batch.expand` | 展开全部 {count} 项 | Show all {count} |
   | `batch.collapse` | 收起 | Show less |
   | `batch.retry_blocked` | 重试没取到正文的 {count} 项 | Retry the {count} without their pages |

**代价。**
- 一个新接口与两处字段（`IngestionPreview`；`IngestionItem.link`）；`details.limit` 是 `Error.details` 里新写明的一个键。
- 多于 20 处链接起点的输入，回车多一次请求；预览与存入之间的变化由存入决定（第 1 条的已知边界）。
- 因数据本身失败的项放回的只是链接，原文里的备注与 #标签要使用者自己再写。
- R003 的文件部分推迟到 T033 以后，T003 在那之前不能算完成。

**验收。**
- `previewIngestion`（按 OpenAPI 校验）：新增、已存在（含回收站里的）、重复的判定与资源号、次序与 `createIngestion` 建的项相同；同样的拒绝与同样的次序；什么都不写（行数与任务不变）；令牌拿不到标题；别的工作区的资源不算已存在；超过 200 个链接的 `details.limit`。
- `getIngestion` 的 `link`：链接项是写的样子，文字项为 null，令牌为 null。
- 网页（jsdom）：多于 20 处起点才请求预览，多于 20 项才显示；确认与取消；被拒绝与没回答；输入过长不发请求；汇总行的条数（只留链接的算已存入）、展开与收起、在 12 行里算一行；批量重试只对没取到正文的项发请求、一个回答了再发下一个；放回只放失败项的链接。
- 端到端（J04）：100 个链接，其中有重复、已存在、取不到页面的，预览的三个数对；确认后汇总与逐项结果对；“重试没取到正文的”只重新取那几个。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`contracts/openapi.yaml`、`contracts/openapi.json`、`contracts/examples.json`（`IngestionItem` 的示例加 `link`，预览的两个示例）、`contracts/requirements.json`（R003 的接口加 `previewIngestion`）、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`validation/test_contracts.py` 与 `validation/test_drift.py`（操作数 112 → 113）、`README.md` 与 `docs/07_API.md`（操作数，生成的接口表）、`docs/24_REQUIREMENTS_TRACEABILITY.md`（生成）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增表、列、命令、枚举值、令牌权限。
- 实现：`backend/app/api/ingestions.py` 与它的测试；`frontend/apps/web/src/` 下的命令栏、回执与新的预览对话框及其测试；`tests/e2e/`。

## ADR-083｜T033：上传文档，转成清洁正文，存为笔记｜接受

**背景。**
- T033（M2）的验收：MD、HTML、TXT、DOCX、文本型 PDF 上传后统一转成清洁正文，归入“笔记”（内部 `document`，D04 的界面对应）；扫描件、加密 PDF、旧版 DOC 明确提示不支持或降级；原文件始终可下载。步骤：服务端探测真实类型，不信扩展名；限额与压缩炸弹防护；各格式转换器输出同一 AST；错误提示用用户能看懂的话。
- 规格里已有的：
  - `uploadAsset`（`POST /api/v1/assets`，`multipart/form-data`，字段 `file`、`purpose`，权限 `ingest:write`，回 `Asset`），没有实现。docs/07 第 3 节：先检查限制和文件签名，再建私有 artifact；单文件 25 MiB，一批至多 20 个，合计 100 MiB（`contracts/enums.json` 的 `file_max_bytes`、`files_per_batch`、`batch_files_max_bytes`）；没有被存入引用的暂存文件 24 小时后回收。
  - `createIngestion` 的 `asset_ids`（至多 20 个），现在不为空就 422。`artifacts` 表（状态 `staged`、`available`、`quarantined`、`deleted`，`original_filename`），`ingestion_items.asset_id`，`resources.source_artifact_id`。
  - 对象存储（ADR-048：同一工作区相同的字节只有一行），下载原件 `getAsset`（ADR-051），受限的子进程解析（ADR-055），清洗（ADR-056）、Markdown（ADR-064）都已经有。
  - docs/10 第 6 节：DOCX 用 Mammoth 转 HTML，再统一消毒与转 AST，外部文件访问关闭；文本型 PDF 输出块与页码，版式复杂时优先原文件；Markdown 用真正的解析器；HTML 去掉脚本、按白名单留节点与属性；旧 `.doc` 不当 DOCX。docs/17 第 4 节：扩展名不是 MIME；DOCX 压缩炸弹、外部关系与实体、PDF 嵌入脚本、加密文件、路径穿越都要有测试；解析进程不带令牌、不访问网络。
- 缺的：
  - 读者拿不到资源的原件：`Resource` 没有原件的 artifact。
  - 转换在哪一步做、转不出来时项与资源是什么状态、回执说什么，都没有写。
  - 多部分请求体的解析：后端没有能流式解析 `multipart/form-data` 的依赖。

**决定。**

1. **上传 `uploadAsset`。**
   - 先认证（会话要同源与 CSRF 令牌，令牌要 `ingest:write`），在自己的短事务里做完，事务结束以后才读请求体：客户端慢慢传 25 MiB 时不占数据库连接。存以前在另一个事务里再确认凭据仍有效（读请求体期间被撤销、到期，或用户、工作区被停用的，401，什么都不存）。
   - 只认 `purpose=upload`。`capture`（扩展捕获的页面）归 T005、T028，`generated` 没有用到它的地方：都回 422（`invalid_request`，字段 `body.purpose`）。OpenAPI 里 `purpose` 的说明写明这一点，请求的 `purpose` 与回答的 `Asset.purpose`（只有 `uploadAsset` 回它）都只能是 `upload`（`const`，与 `IngestionReceipt.status` 只能是 `accepted` 的写法相同；R5-05：按 OpenAPI 生成的客户端不会给出必定被拒的值；别的用途做出来时由它的任务改合同加回去）。
   - 请求体必须是 `multipart/form-data`，恰好一个 `file` 部分（带文件名）、一个 `purpose` 部分（UTF-8，至多 64 字节）；不是 `multipart/form-data` 的、别的部分、重复的部分、没有名字的部分、没有边界、写坏的或没有写完（没有最后的边界）的多部分格式都是 422。422 的字段：缺 `file`、它没有文件名、文件是空的是 `body.file`；缺 `purpose`、它不是 UTF-8 或超过 64 字节是 `body.purpose`；其余是 `body`；客户端在请求体结束以前断开，当作没有写完（422 `body`，没人收得到）。声明的 `Content-Length` 超过 `file_max_bytes` 加 64 KiB（边界与各部分的头）的，立刻 413，一个字节也不读；请求体按收到的字节数计，超过这个数立刻 413，不再读（最后的边界以后的字节也算在内，但不解析）；文件部分超过 `file_max_bytes` 也是在超过的那一刻 413；两种 413 都带 `details.limit: "file_max_bytes"`。解析用 `python-multipart` 的流式解析器（FastAPI 与 Starlette 用的同一个；每部分的头至多 8 个、每个头连同语法至多 4224 字节，都是它的默认；边界至多 256 字节），整个文件留在内存里（至多 25 MiB），不写临时文件。
   - 类型只按内容认，文件名与请求里声明的类型都不作数：
     - PDF：以 `%PDF-` 开头；或者不是下面说的文本、开头 1024 字节内有 `%PDF-`（PDF 阅读器认的写法）：`application/pdf`。文本里提到 `%PDF-` 的仍是文本。
     - DOCX：ZIP（`PK\x03\x04` 开头），中央目录里有 `[Content_Types].xml` 与 `word/document.xml`，而且 `[Content_Types].xml` 写明 `/word/document.xml` 是 Word 的主文档（一个 `Override` 的 `PartName` 是它，`ContentType` 是 `application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml`）：`application/vnd.openxmlformats-officedocument.wordprocessingml.document`。中央目录按结尾记录（有 ZIP64 记录时按它的）写的位置与长度逐条读，每条只读它的头与名字，不交给 `zipfile` 读整个目录：结尾记录写的条数多于 10,000 的不读目录；读到的条数或目录占的字节与结尾记录写的不一致、读到第 10,001 条、目录超出文件、找不到结尾记录的，都在那一刻停下。只解压 `[Content_Types].xml` 这一个条目，目录写的大小与实际解出的都至多 1 MiB。不合的都是 415。
     - 旧版 DOC：OLE2 复合文档（`D0 CF 11 E0 A1 B1 1A E1` 开头），目录里有名为 `WordDocument` 的流：`application/msword`，收下，转换时按第 3 条“不支持”处理（原件可下载）。目录按复合文档的格式读（文件头、DIFAT、FAT 与目录扇区链），读过的扇区至多是文件里有的那么多，链有环、越界的停下。别的 OLE2 文档（旧版 Excel、PowerPoint……）与读不出目录的是 415。
     - 文本：是合法的 UTF-8（可以有 BOM），没有 NUL：先看是不是 HTML 文档：去掉 BOM 以后，跳过开头的空白、注释与处理指令（XHTML 页面开头的 XML 声明），以 `<!doctype html` 或 `<html`（不分大小写）开头的是 `text/html`，不论文件名（跳过的部分多长都往后读，不限于开头 1024 字节，从头到尾只读一遍；有一个注释或处理指令没有结束的不是；R5-04：以注释开头的整页 HTML 叫 `.txt` 也是 HTML，第一次上传定下的类型以后改不了）；否则是一张 SVG 图片的（去掉 BOM 以后，跳过 XML 的序言：空白、XML 声明、注释、处理指令与 `<!doctype …>`（连同它的内部子集），第一个元素是 `svg`，可以带命名空间前缀，不分大小写；序言多长都往后读，不限于开头 1024 字节，从头到尾只读一遍，不解析实体），不是文本，415（图片归 T048），不论文件名；否则文件名以 `.html`、`.htm` 结尾的是 `text/html`，以 `.md`、`.markdown` 结尾的是 `text/markdown`；其余 `text/plain`。文件名只在“已经认定是文本”以后，用来分 Markdown、HTML 与纯文本。
     - 别的（图片归 T048，压缩包、可执行文件、别的编码的文本……）：415（`unsupported_media_type`）。
   - 存进对象存储（ADR-048 的规则，`storage.stage`：与 `put` 同样按内容哈希存放，只是新行的状态不同）。新的行是 `staged`，文件名是请求里的文件名（去掉路径部分（最后一个 `/` 或 `\` 以前的）与控制字符，去掉两头的空白，至多 255 个字符；什么都不剩时没有文件名）；同样的字节已有 `staged` 或 `available` 的行照旧（第一次的文件名与类型）：一次上传拿到的 id，它的文件名与类型不会被之后同样字节的上传改掉；已有 `deleted` 的行回到 `staged`，文件名与类型按这次的改写；`quarantined` 的 409（`invalid_state`）；对象存储没有配置或写不进 503（`unavailable`）。之后别的存入（如抓取）用 `put` 存同样的字节，`staged` 的行变成 `available`，文件名与类型仍是上传的。回 201 与 `Asset`（`purpose` 是 `upload`）。不要 `Idempotency-Key`：同样的字节就是同一行，重发不会多存。同样的字节已有的行的类型不是上面认的几种的（抓取存下的网页 WARC：用户下载了再上传，它是 UTF-8 的文本），415，行照旧：这样的 id 存入时也会被拒绝，不交给调用方。
   - 暂存的文件由以后的回收任务按 docs/07 第 3 节清理（ADR-048 第 5 条）；在那之前，上传了没存入的文件占着空间。
   - 配额（`storage_bytes`）由用量的任务做，本条不计。

2. **存入文件：`createIngestion` 的 `asset_ids`。**
   - 检查（都在写任何行以前）：每个都是本工作区的、`staged` 或 `available` 的、类型是第 1 条收下的六种之一（五种转换，旧版 DOC 只保留原件；抓取存下的原件不行）；合计（同一个文件写了几次就算几次：`batch_files_max_bytes` 是“一次拖入的文件总字节上限”（docs/31），同样的字节拖进来几份就传了几份，R6-02）不超过 `batch_files_max_bytes`（`details.limit: "batch_files_max_bytes"`）。不合要求的 422（`invalid_request`，字段 `body.asset_ids`；哪一个不合不说，与引用的资源相同）。同一个文件写了几次（同样的字节拖进来几份，上传回的是同一个 id，R4-02）的，每次是一项，次序照 `asset_ids`；后面的项与文字里重复的链接一样：预览里是 `repeated`（`resource_id` 是前一项合并进的文档，还没有的为空），存入时合并进前一项的文档（照下面合并的规则：那份文档还没有正文时，这一项也排自己的转换任务），一次存入只建一份文档。合并进的文档只有这次存入一个来源时（同一次存入先建了它），这次合并不算使用者的修改：`user_revision` 不加，撤销这次存入照 ADR-040 仍把文档移到回收站（R7-02；文字里重复的链接合并进同一次存入建的资源也是这样）；另一次存入或使用者也碰过的照旧不动。文字里的链接数加文件数（项数）至多 200（`batch_max_items`，ADR-082）：多了 422（`details.limit: "batch_max_items"`，字段是写了的 `body.asset_ids` 与 `body.input_text`），这一条与链接数的检查在同一处、在别的检查以前。附件是链接清单的请求带文件的 422（字段 `body.asset_ids`）：`options.link_extract` 不是 `none`，或者 `command` 是 `open_source`、`web`（`contracts/commands.json` 里这两个命令的附件是链接清单；命令栏照它发 `command` 与命令的 `hints`、`options`，不发 `link_extract`）。按行把文本附件拆成链接是 T049 的（ADR-082），它做出来以前，不把这样的文件当笔记存下。`command` 因此不只用于审计与统计：只差 `command` 的两个请求，带这两个命令之一与文件的 422，不带的照常存入；OpenAPI 里 `command` 的说明与 docs/07 第 9.3 节照此改写。OpenAPI 的 `IngestionRequest` 也写成条件（R4-05）：`asset_ids` 不为空时，`options.link_extract` 只能是 `none`，`command` 不能是 `open_source`、`web`；`link_extract` 的说明写明文本附件要等 T049；`contracts/examples.json` 的 `command_open_source_with_link_file` 改为不合格的例子，另加只有文字的链接清单（`command_open_source_link_list_in_text`）作合格的例子；每个条件另有只违反它的不合格例子（都带文件：只带 `command` 为 `open_source`、只带 `web`、只有 `link_extract` 为 `github`、只有为 `any`），另有带文件、`link_extract` 照默认的合格例子（R5-06：去掉哪一个条件、或拒绝一切带文件的请求，都有例子的判定变）。这些检查与生成内容引用的资源一样，由持有幂等键、真正建存入的请求做（重放照旧回第一次的回执）；存入时它们变成 `available`。`previewIngestion`（ADR-082）照做同样的检查，什么都不改。
   - 项：文字里的链接照旧各一项，然后每个文件一项，按 `asset_ids` 的次序。有文件时，链接与标签以外的文字是每一项的备注（与链接项相同，ADR-044），#标签是每一项的用户标签；文字不再单独成一项。
   - 文件的身份是它的 artifact：本工作区已有 `source_artifact_id` 是它的 `document`（不论在资料库、归档还是回收站；有几份时取最早建的），这一项是 `duplicate`，合并进它并放回资料库（标签、备注、来源与 AI 策略照链接的合并规则：策略只会更严，`pipeline.merged_policy`）；预览里是 `existing`。那份文档还没有内容版本时，这一项也排一个转换任务（载荷与去重键照上面的写法，用的是这一项，载荷加 `merged`），项先是 `processing`，由这个任务结束，与新建文档的项相同，只是转出来或“不支持”时结束为 `duplicate`（带第 3 条的警告），原件不可用时同样 `failed`（`ITEM_FAILED`）：先建它的那次存入被撤销、转换任务随之取消，文档照样转得出来，转换的结果也照样在这次存入的回执上；已经转出来的，这个任务按第 3 条不转换，项结束为没有警告的 `duplicate`。已有内容版本的不再排，项直接是 `duplicate`。否则建一份 `document`：标题是文件名去掉最后一个扩展名（只有扩展名的名字如 `.bashrc` 整个留下；没有文件名、或去掉以后只剩空白时是类型名：`PDF`、`DOCX`、`DOC`、`HTML`、`Markdown`、`TXT`），`source_artifact_id` 是这个文件，`ai_policy` 照存入的选项（与链接项相同，默认 `inherit`，`document` 类型的默认是 `local_only`：不发给远端模型）；项 `processing`，排转换任务（载荷是 `resource_id` 与 `item_id`，任务行带 `ingestion_id` 与 `item_id`）。第一个任务找文档、建文档期间锁住文件的行，同一个文件的两次存入同时处理时，后一次等前一次提交、合并进它建的文档；各项按链接的哈希与文件的 id 排成的次序处理（回执仍按写下的次序），两次存入不互等成环。存入以后、第一个任务处理以前文件被隔离或删除的，这一项 `failed`（`ITEM_FAILED`），别的项照做。
   - 预览里文件项的类型是 `document`，标题按上面的规则（`existing` 的是那份文档的标题）。回执（`getIngestion`）在第一个任务处理以前同样显示文件项：类型 `document`，标题按上面的规则（只给浏览器会话，ADR-037）。

3. **转换任务 `convert`。**
   - 去重键 `convert:<项>:<文件的 SHA-256>:<转换的版本>`（docs/09 第 3 节：“job dedupe_key = stage + item_id + input_hash + pipeline_version”；转换的版本现在是 1，就是生产者写的 `convert/1` 里的数，转换的规则改了就加一：同一项、同一文件以同一个版本再排是原来的任务，以新的版本再排是新的任务，R6-03）；回执按同样的写法读任务，版本从 1 到现在的各个都查，取最后排的那个（R7-04：只升级服务、不重排任务时，以前的版本的任务仍读得到，管理员取消了的仍显示 `cancelled`）；撤销（`cancelIngestion`）按同一条规则选每一项的转换任务（R8-04：同一段查询，两者不会不一致），不另按存入的全部任务看。键是按文件的行现在的哈希拼的：文件的行的哈希在排队以后变了（产品里没有改它的地方，只有直接改库才会），这个任务两者都读不到，项照库里的状态（`processing`）显示，撤销照常收下。服务回滚到更低的转换版本时，两者只查到那个版本为止，这一项以更新的版本排的任务读不到：这一项有那个版本以下的任务时，读的是其中最后排的（比如回滚以前管理员取消了的旧版本的任务：项显示 `cancelled`，只有这一项的存入显示 `partial`，撤销回 409，新版本排的任务照样排着）；没有时项照库里的 `processing` 显示，撤销照常收下（存入的全部任务一起取消，新版本排的也在内）。回滚以后，旧版本的工作进程会领取新版本排的转换任务、按旧的规则转换（与抓取、抽取任务的键带版本、领取时不看版本相同，ADR-050、ADR-058）：转出来的与升级以前转的文档一样（已有内容版本的不再转换，下面）；失败到底的照下面的失败处理，由管理员重试；按旧的规则成了“不支持”的（比如旧的规则认作扫描件的 PDF：任务 `succeeded`，文档没有正文），原来的任务、项与回执照旧是那个结果：管理员重试不了（`admin_job_action` 只重试失败的任务），升级回来以后这一项以同一个版本再排又是那个已完成的任务；文件本身可以再转：升级以后再存一次同一个文件，新的项合并进这份还没有正文的文档，以新项的键排一个转换任务，按新的规则转换（第 2 条，R1-01；再复核 RC-03）。领取时按版本挑任务、回滚期间排的任务怎样处理，是整个任务系统的回滚规则，归部署与回滚（T036，docs/21 第 8 节；回滚演练要包括上面两种情形，并分清重试原来的任务与再存一次同一个文件），不在本条（R8-03，收口复核 C-03、C-04）。在受限的子进程里转换（ADR-055：不带令牌与密钥、不访问网络、内存与时间有上限；每种文件一个入口，`file_markdown`、`file_html`、`file_text`……，输入是文件的字节），读文件时核对哈希（ADR-048），只读 `available` 的文件。
   - 先读文档：已删除、不再是 `document`、没有文件、已有内容版本的，不转换，这一项结束为 `succeeded`（合并的 `duplicate`），没有警告；在回收站里的照样转换（可能被恢复）。已有内容版本（同一个文件的另一个任务转出来的）时，这一项已经因原件失败（`ITEM_FAILED`）或读不出（`FILE_UNREADABLE`）结束的（管理员重试了它的任务），照“转出来了”结束：回到 `succeeded`（合并的 `duplicate`），没有警告，存入的状态随之（任务不会成功而项失败，R5-02）；写回时发现别的任务刚写了正文的也是这样（第 8 轮的后续事项）。这一项所在的存入已撤销的，不转换，什么都不写（与抓取任务对撤销了的存入相同，ADR-050）：开始时查一次，写回时锁住存入的行以后再查一次；管理员在撤销以后重试这次存入失败了的转换任务也是这样，不建版本、不排结构任务（R7-03）。合并进同一份文档的另一次存入的任务照常。
   - 各类型：
     - `text/markdown`：ADR-064 的 Markdown 转块。
     - `text/html`：ADR-056 的清洗，没有页面地址：相对的链接与图片地址不留，文件里的 `<base>` 也不给它地址（第 8 轮的后续事项）；不排图片任务，图片块只留它写的地址，不去取（取别处的图会让对方知道这份私人文档被打开）。Markdown 里的图片同样不去取：文档（`document`）的结构任务结束时不排图片任务（ADR-070 第 1 条对文档不适用），`refreshResource` 的 `content` 对文档的图片 409（`invalid_state`），阅读器也不给文档的图片重试的按钮（缺的图片只说缺了）。
     - `text/plain`：每个不空的行是一段，按原来的次序：行在 CR LF、LF 或 CR 处断开，段落的文字是这一行去掉两头空白（中间的空白照旧），块的来源是行号（`line:<n>`，从 1 起）。
     - 文本类的文件都按 UTF-8 读（可以有 BOM，上传只认这样的文本），U+0000 去掉。
     - DOCX：先查 ZIP：条目至多 10,000 个，解压后合计至多 50 MiB、每个条目的压缩比至多 100，条目名不能是绝对路径、不能含 `..`；不合的是“不支持”。条目数、大小与压缩比都按中央目录写的读，一个也不解压；条目名里的 `\` 当作 `/`，以 `/` 或盘符（如 `C:`）开头的是绝对路径，`..` 指整段路径名，不是名字里的两个点。不合的、ZIP 读不出的，任务按 `FILE_UNREADABLE` 失败（项 `FILE_UNREADABLE`）。再用 Mammoth（`external_file_access=False`，不用文档里嵌的样式表，用下面这份）转 HTML，按 `text/html` 一样清洗。代码段与表格要留下（J05）：样式名是 `Code`、`Code Block`、`Source Code`、`HTML Preformatted` 的段落，以及每个文字片段都用等宽字体（Consolas、Courier、Courier New、Menlo、Monaco、Lucida Console、DejaVu Sans Mono、Liberation Mono、Source Code Pro、Fira Code、JetBrains Mono、Cascadia Code、Cascadia Mono、SF Mono、Noto Sans Mono，不分大小写）的段落是代码，相邻的几段合成一个 `pre`，段与段之间是换行，清洗成代码块，`raw_code` 照 T046 对网页代码块的同一规则：行首与行中的空格、制表符和代码中间的空行照旧，不间断空格（U+00A0）当作空格，开头的空行与结尾的空白去掉；表格照 Mammoth 转出的 `table`（合并的单元格是 `colspan`、`rowspan`）按 ADR-057 成表格块，单元格的次序与合并照原文；ADR-057 第 2 条按单元格的内容认排版表格的两条（超过 1000 个字符、单元格里有标题）对 Word 的表格不用（Word 的表格不是用来排整页的：长的说明栏是数据，表头用了标题样式也还是表头，标题的文字就是单元格的文字，R4-01），只有一个单元格的照 ADR-057 按容器读；单元格里套着表格的（不止一个单元格）仍是一个表格块，外层的行、列与合并照原文（R8-02：报价单的金额仍在它的品名那一行），套着的表格成为那个单元格的文字（它的每个单元格一行：表格块的单元格只有文字），项的警告加 `CONTENT_REVIEW_REQUIRED`（“已保留原文件，排版需检查”）。表格单元格里的代码（上面的代码段落）是那个单元格的文字，照原文，首行的缩进也在，`code` 标记盖住整段代码（D11，收口复核 C-02；网页表格单元格里的 `pre` 同样）；包着这段代码的标记（链接、删除线）去掉两端的空白时不去代码里的，仍包住整段代码，标记只嵌套、不交叉；范围相同的几个标记里代码在最里层（阅读器与 Markdown 导出的代码里不再放别的标记，这样才留得住包着它的链接；网页与 Markdown 的段落里同样，再复核 RC-01）。Mammoth 读不出的同样是 `FILE_UNREADABLE`；文档里的外部实体不解析（Mammoth 用的 `xml.dom.minidom` 不取外部实体）。文档里的图片这一版不留：图片块不建，文件里的与它链接到外面的图片都不打开，项的警告加 `PARTIAL_MEDIA`（docs/09 第 6 节，“正文已保存，部分图片不可用”）。
     - PDF：用 `pypdf`（它自己的解压与对象数上限照默认）。加密的是“不支持”（`PDF_ENCRYPTED`）。每页 `extract_text()`；全部页面都没有非空白字符的（没有页面的也算），是扫描件（`PDF_NO_TEXT`），“不支持”；只要取得出字，就转成正文，字再少也是（项照样带下面的 `CONTENT_REVIEW_REQUIRED`）。加密与扫描件的转换任务成功、项带这个警告，不是失败；pypdf 读不出的任务按 `FILE_UNREADABLE` 失败。否则每页按空行（只有空白的行也算）分段，段内的换行：两边都是中日韩文字时直接相连，否则换成一个空格（中日韩指部首、符号与标点、假名、注音、谚文、统一表意文字及扩展、兼容表意文字与形式、全角形式）；每段记下页码（块的 `origin`：`page:<n>`，`page` 是 n）。PDF 里的脚本不执行（pypdf 只取文字）。PDF 的版式靠推断，项的警告加 `CONTENT_REVIEW_REQUIRED`（“已保留原文件，排版需检查”）。
     - `application/msword`：“不支持”（`DOC_LEGACY`）。
   - 转出来的块按 ADR-054 的规范 AST 校验（深度、块数、每块的长度，docs/10 第 8 节）；不合的、子进程拒绝的、超时以外的失败，都是“不支持”（`FILE_UNREADABLE`）。超时重试（与抽取任务相同），用完次数也是 `FILE_UNREADABLE`。
   - 转出来了：建一个内容版本（作者 `parser`，生产者写明转换器与版本，如 `convert/1 markdown-it-py/<版本> bs4/<版本>`；流水线 `rules/1`；文件是它的来源 artifact，文件的哈希是来源哈希；同样的文件、转换器与流水线再转一次用已有的版本），作为当前版本；资源 `ready`，修订号加一，语言照文件写的（HTML 的 `lang`；没写的不改）；项 `succeeded`（带上面的警告）。版本的标题是文档的标题（第 2 条：文件名），不用文件里写的标题；来源的类别照资源的，没有地址，作者与发布时间照 HTML 的 `meta`（别的类型没有），抓取时间是文件收到的时间（artifact 建立的时间）。子进程的回答不受信任：按入口的格式与整份文档的校验（`canonical.checked`）都查。写回先锁存入的行，再锁文件的行（`FOR SHARE`），最后锁文档的行：与第一个任务一样先文件、后文档（第 2 条），同一个文件的转换写回与另一次存入不会互等成环；文件仍是 `available` 而且哈希仍是读到的、文档仍要它的正文，才写版本；文件在转换期间被隔离、删除或换了内容的，写回写下的都撤回（不写版本、不排结构任务），任务照读文件时发现的同一情形失败到底（不再 `available` 的 `original_unavailable`，哈希不是读到的 `original_corrupt`），同一个事务里项 `failed`（`ITEM_FAILED`），存入的状态随之：与读文件时就发现的一样，原件恢复以后，管理员重试这个任务（`admin_job_action` 的 `retry` 只收失败了的任务），转出来的照下面回到 `succeeded`（R5-02：任务不会成功而项失败，那样就没法重试）。旧版 DOC 与“不支持”的写回同样先核对文件、同样失败：项说“已保留原文件”时原件确实在。与抽取任务转出来以后一样，按 ADR-062 的条件排结构任务（调用算存入的人的）。
   - 四层（D10，docs/10 第 1 节）照网页的抽取（ADR-056、ADR-062）分开存：原件是文件（不变，读时按哈希核对，可以下载，第 4 条）；抽取结果是转换建的这个版本（`content_versions` 的一行：作者 `parser`，流水线 `rules/1`，来源 artifact 是文件，块按原文件的次序，各带它在原文件里的位置（纯文本的行号、PDF 的页码、HTML 的路径），代码原样，表格与公式成块），连同它的清洗记录（`cleaning_report`，ADR-056 第 4 条：删了的元素按规则、在原文件里的位置与字符数逐个记下，不存文字，被删的内容按位置回到原件就能看到）；清洁正文是文档的当前版本：结构任务（ADR-062）的结果合格时另存为新的版本、成为当前版本，转换建的版本照旧留着，不改；AI 派生的各存各的（摘要、分类等不写回正文）。同样的文件、转换器与流水线再转一次用已有的版本（上面），重试不会多出一份抽取结果。清洗以前的块不另存一份（R5-01，代价里写明）：docs/10 第 3 节写的是“确定性解析器优先移除 script/style/表单/导航/推荐容器/追踪像素”，删除是解析器的一步，第 1 节的抽取结果（“解析器抽取的有序原始块”）就是删除以后的块；ADR-056 第 4 条对网页同样只记被删的元素的规则、位置与字符数：“被删的内容都还在原件里，任何时候都能回到原件。”（R6-01）
   - “不支持”：资源只有原件，没有版本，`partial`；项 `succeeded`，警告是原因（`DOC_LEGACY`、`PDF_ENCRYPTED`、`PDF_NO_TEXT`、`FILE_UNREADABLE`）。没有要使用者做的事，所以不是 `needs_action`；原件照样可以下载。旧版 DOC 不交给子进程，任务成功、项带 `DOC_LEGACY`。对象存储读不了的重试（`storage_unavailable`，与抽取任务相同）；重试用完仍读不了、文件不再 `available`（隔离、删除）或字节与哈希不符的，任务按 `storage_unavailable`、`original_unavailable`、`original_corrupt` 失败到底，这一项 `failed`（`ITEM_FAILED`）：原件此刻下载不了，不能说“已保留原文件”（存储恢复以后，管理员重试转出来的照下面回到 `succeeded`）。别的失败到底（超时重试用完、子进程的失败、处理器出错）时，项 `succeeded`、警告 `FILE_UNREADABLE`。任务行都留着具体的错误码。管理员重试失败了的转换任务（`admin_job_action`）转出来以后，项的 `FILE_UNREADABLE` 换成这次的警告；因原件失败的项回到 `succeeded`（合并的项回到 `duplicate`），带这次的警告，存入的状态随之。管理员取消转换任务（`admin_job_action('cancel')`，排队时或运行中）时，项还在等它的（`processing`），回执与抓取、抽取任务被取消时一样显示 `cancelled`，存入的状态按显示的各项算（ADR-058）；撤销（`cancelIngestion`）判断存入是否还在进行时，同样按转换任务的状态看各项（与 `getIngestion` 显示的相同，读的是同一个任务，见上面的去重键）：唯一的项的转换任务被管理员取消以后，存入显示 `partial`，撤销回 409；运行中被取消的任务之后的写回因租约已清什么都不写。
   - 撤销存入（ADR-040）对文件项与链接项相同。合并进同一份文档的另一次存入有自己的转换任务（第 2 条），撤销先建它的那次不会让文档没有正文。

4. **原件可以下载。** `Resource` 加 `original_asset_id`（`[string, null]`，`uuid`）：资源的原件（`source_artifact_id`，`available` 时），没有就是 null。上传的文档是那个文件，抓取的文章是它的 WARC。阅读器的“原文”视图对有 `original_asset_id` 的资源给出“下载原文件”（`getAsset`，ADR-051 的头部：非图片都是附件下载）。

5. **网页：命令栏存文件。**
   - 带附件回车（存入模式）：先在本地查数量与大小（多于 20 个、合计超过 100 MiB 的，按这个次序说明第一条，不发请求，输入与附件都留着；合计是不超过 25 MiB 的各个附件的大小相加，同样字节的几个附件各算一次（每个都要传一遍），与服务器算 `asset_ids` 的合计相同（第 2 条；R6-02：四个 25 MiB 的附件可以，五个的超过，不论字节同不同）；命令栏收下拖入、粘贴的每个文件，不在收的时候截到 20 个）；单个超过 25 MiB 的文件不上传，记为这个文件“超过 25 MB”的拒绝（与服务器回 413 相同），同批别的文件照常；再逐个 `uploadAsset`（`multipart/form-data`，`file` 与 `purpose=upload`；一个回答了再发下一个）。上传期间命令栏照旧拿着输入与附件（与 ADR-082 等预览的回答相同），提示行显示“正在上传 第 n / N 个”；输入或附件变了，剩下的不再上传（已经在传的放弃），什么都不存；对同样的输入与附件再按回车，不重新开始。上传完以前不建回执：回执从存入开始（ADR-037 的草稿与它的去留不变），上传遇到 401 的除外（下一条）。
   - 每个文件的回答：201 是存下了（回的 `id`）；413 是“超过 25 MB”；415（类型不认）、409（被隔离）、422（空文件等）是“这种文件存不了”（同样的文件再传也是这样）；401（会话结束了，页面回到登录页）：剩下的不再上传，输入、输入模式与附件照存入因会话被拒（ADR-037）那样留在本页的回执里，回执说没存成；同一用户在同一工作区重新登录以后放回空着的命令栏（不空时由回执的“放回命令栏”放回），换了账号或工作区就丢弃，什么都不发（R7-01）。会话在上传期间因别的原因结束的（别的请求先回 401，比如回执的轮询；在本页或别的标签页退出），首页卸下、还在传的放弃，草稿同样留在回执里（R8-01：上传开始时记下当时的会话，首页卸下时会话已经变了就这样留下）；会话不经登录页直接换成了别的账号或工作区的（别的标签页登录了别人：本页的读取找不到原来的存入（404）、写请求因令牌被拒（403 `csrf_failed`），重查谁在登录时换过来），草稿丢弃，什么都不发，与换了账号登录相同（本页的回执那时已是新账号的，留下的草稿只放进原来那个账号与工作区的回执，收口复核 C-01）；上传自己因令牌被拒的（403 `csrf_failed`：别的标签页退出又以同一个账号登录，浏览器的会话已换）：剩下的不再上传，提示没能上传，页面重查谁在登录；是同一个账号与工作区的新会话，首页卸下时草稿照样留在回执里、放回空着的命令栏；重查没有回答（页面的会话没变）、命令栏还是这些的（输入、附件与 Tab 选的模式都没变），以后会话结束时同样留下，命令栏改了就不再留，只按 Tab 换了模式的也算改了，上传还没回答时按的也算，换过去又换回原来的模式的也算（再复核 RC-02、RC2-01、RC3-01）。会话没有变、只是离开首页的，照旧什么都不留。别的（断网、5xx、别的 403、429、超过 5 分钟没有回答）是没能上传，以后会话结束也不留。同样的字节两次是同一个 id，只存一次。
   - 都传上了、项（文字里可能开始的链接数加文件数）不多于 20：直接存入（`asset_ids` 是上传回的 id，按附件的次序，同样的字节的几个附件得到同一个 id，各写一次，各是一项；只有文件、没有文字时不发 `input_text`）。有文件被拒绝或项多于 20：显示 ADR-082 的预览（`previewIngestion` 带能存的文件），被拒绝的文件排在各项之后逐个列出，标“不支持”与原因（“这种文件存不了”“超过 25 MB”），有被拒绝的文件时三个数之外多一个“不支持”的数；确认只存能存的。没有文字、文件又都被拒绝时没有可存的：不发预览请求，照样列出被拒绝的文件，确认按钮不可用。上传没有回答：提示行说明没能上传，输入与附件都留着，可以再按回车（从第一个重新上传，已存下的同样的字节还是那个 id）。
   - 存入的草稿连同附件：没存成（离线、被拒绝）或之后放回命令栏时，输入与附件一起回来；存入的项已有建成或合并的、又有失败的项时，放回的只是失败的：失败的链接每行一个（ADR-082），加上失败的文件项的附件（草稿记下存入的各文件项来自哪个附件：项按链接在前、文件按 `asset_ids` 的次序，`asset_ids` 按附件的次序，每个附件一项，同样的字节的也是）；建成、合并的项与被拒绝的文件都不回来，再按回车不会重发它们。草稿以命令开头（`/待看 …`）时，放回的文字以输入的那个命令词加一个空格开头，失败的链接接在后面，只有文件失败时就只是命令词与空格：再按回车照样带这个命令的 `command`、`hints` 与 `options`（R6-04：`/待看` 的 `read_later` 不丢；只放回失败的链接的（ADR-082 第 3 条）也是这样）。没有失败的项时照旧放回整份草稿。回执在服务器给出标题以前的标题是输入的第一行，没有文字时是第一个文件的名字。
   - 回执：文件项是“笔记”的类型标记（`type.document`），标题是文件名；项的说明是它的警告里第一个有文案的那一句（第 6 条的 `receipt.file.*`，按 `PARTIAL_MEDIA`、`CONTENT_REVIEW_REQUIRED`、`DOC_LEGACY`、`PDF_ENCRYPTED`、`PDF_NO_TEXT`、`FILE_UNREADABLE` 各一句），没有这样的警告时照旧。阅读器的“原文”视图：有地址的给“打开原网页”，有 `original_asset_id` 的给“下载原文件”（`/api/v1/assets/{id}`，带 `download`），两样都有就都给，都没有才说没有原文。文档的正文里缺的图片没有重试的按钮（第 3 条）。

6. **文案。** 新加的键（中文、英文）见下表。

   | 键 | 中文 | English |
   | --- | --- | --- |
   | `command.upload.progress` | 正在上传 第 {n} / {total} 个 | Uploading {n} of {total} |
   | `command.upload.failed` | 没能上传，你的输入与附件还在，可以再按回车。 | The upload failed. Your input and files are still here; press Enter to try again. |
   | `command.upload.too_many` | 一次最多存 {max} 个文件。 | At most {max} files can be saved at once. |
   | `command.upload.too_much` | 文件合计不能超过 {limit}。 | Files together must be at most {limit}. |
   | `batch.preview.unsupported` | 不支持 | Not supported |
   | `batch.unsupported.type` | 这种文件存不了 | This kind of file cannot be saved |
   | `batch.unsupported.size` | 超过 {limit} | Over {limit} |
   | `receipt.file.partial_media` | 正文已保存，部分图片不可用 | Saved; some images are not available |
   | `receipt.file.review` | 已保留原文件，排版需检查 | Original kept; check the layout |
   | `receipt.file.doc_legacy` | 已保留原文件；旧版 Word（.doc）读不出正文，可另存为 .docx 再存 | Original kept; old Word files (.doc) cannot be read; save it as .docx and try again |
   | `receipt.file.pdf_encrypted` | 已保留原文件；加密的 PDF 读不出正文 | Original kept; an encrypted PDF cannot be read |
   | `receipt.file.pdf_no_text` | 已保留原文件；这个 PDF 没有文字（可能是扫描件） | Original kept; this PDF has no text (perhaps a scan) |
   | `receipt.file.unreadable` | 已保留原文件；读不出正文 | Original kept; its text could not be read |
   | `reader.download_original` | 下载原文件 | Download the original |

   单个文件超过 25 MiB 在预览里是那个文件的“不支持”（`batch.unsupported.size`），不另用整批的提示。`command.hint.files`（“附件暂时不能存入”）在网页存文件的那一片不再用，同一片从两个文案目录里删去（只删这个键；那一片因此照改合同的流程由人合并）。

**代价。**
- 三个新的生产依赖：`python-multipart`（多部分请求体）、`mammoth`（DOCX，1.13.0，带进 `cobble`）、`pypdf`（PDF，7.1.0），都是纯 Python；DOCX 与 PDF 只在子进程里导入。Mammoth 没有类型信息，mypy 对它不查导入。
- 只认 UTF-8 的文本；GBK 等编码的文本文件要先转成 UTF-8。
- DOCX 的图片这一版不留（警告说明）；代码只认上面的样式名与等宽字体，用别的方式标出的代码（比如只改了底色）成为普通段落，用段落缩进（不是空格、制表符）排的缩进不留，只按字体认出的代码里的空行把它分成两段，代码里的不间断空格成为普通空格、开头的空行与结尾的空白不留（T046 对网页代码块的同一规则）；只有一个单元格的表格（常用来框住一段文字）按容器读，成为段落；Word 表格单元格里的标题成为单元格的文字，不再是标题；PDF 只取文字，表格、多栏、公式按文字的次序成段，排版要对照原文件。扫描件不做 OCR（docs/10 第 6 节：OCR 是显式可选的另一件事）。
- 同样的字节在工作区里是同一个文件（ADR-048），已经上传过的文件的名字与类型以第一次为准（暂存的也是），以别的名字再传仍是第一次的；同一批里同样字节的两个附件是两项，标题都是第一次上传的文件名；文档的标题是文件名，不用文档里写的标题。
- 合并进还没有正文的文档的存入各排一个转换任务：先转出来的写版本，别的只读一下文档就结束；转不出来的文件（旧版 DOC、加密的 PDF）每次合并都在子进程里再试一次（旧版 DOC 不进子进程）。同一份文档的几个转换任务里，转出来的那个的项带警告，后结束的项按第 3 条没有警告（新建的 `succeeded`，合并的 `duplicate`）。合并进还没有正文的文档的项要等它的转换结束，存入才算完成。
- 取得出几个字的 PDF 都转成正文，带一层识别错了的文字的扫描件也是；只在一个字都取不出来时才算扫描件。
- 清洗以前的块不另存（与网页的抽取相同，ADR-056 第 4 条；docs/10 第 3 节让解析器先删）：被删的内容只在清洗记录里留下规则、位置与字符数，要看它得按位置回到原件；DOCX 的位置是 Mammoth 转出的 HTML 里的路径，不是 Word 文件里的。解析器升级以后，当时抽取出的块就是转换建的版本，不必重转。
- 同样字节的几个附件在合计里各算一次（每个都要传一遍）：五个同样的 25 MiB 附件超过上限，要分两次存；存下的仍是一个文件。
- 转换的版本加一以后，已经转出来的文档不会自己再转（第 3 条：已有内容版本的不转换）；去重键只保证新的版本排得上新的任务，不被旧任务挡住。
- 回滚到更低的转换版本以后，旧的工作进程照样领取、按旧的规则转换新版本排的任务（与抓取、抽取任务相同）；回执与撤销只查到那个版本为止，读不到这一项以更新的版本排的任务：它有旧版本的任务时按其中最后排的显示（回滚以前管理员取消了的：显示取消，只有这一项时撤销回 409，新版本的任务照样排着），没有时照库里的 `processing` 显示，撤销照常收下；旧的规则按“不支持”结束的文件（任务成功、文档没有正文），原来的任务与回执照旧是那个结果，管理员也重试不了；升级以后再存一次同一个文件才按新的规则转（新的项、新的转换任务，再复核 RC-03）。这几样都归 T036 的回滚规则（R8-03，收口复核 C-03、C-04）。
- Word 表格的单元格里套着的表格成为那个单元格的几行文字，里面的行列不留（项带 `CONTENT_REVIEW_REQUIRED`，原件可以下载对照）。
- 上传时为认出 DOCX 与旧版 DOC 要读 ZIP 的中央目录与 `[Content_Types].xml`、复合文档的目录，都有上限；`.docm` 等别的 Word 包类型不认。
- 上传了没存入的文件在回收任务做出来以前占着空间；配额不在本条。

**验收。**
- `uploadAsset`（按 OpenAPI 校验）：六种类型（PDF、DOCX、旧版 DOC、HTML、Markdown、纯文本）各认对，扩展名与声明的类型骗不过（改名的可执行文件、PNG、ZIP、SVG（不论叫 `.svg` 还是 `.txt`，根元素前有超过 1024 字节的注释的也是）是 415；`.txt` 的 PDF 是 PDF；以注释（超过 1024 字节的也是）、处理指令开头的整页 HTML 叫 `.txt` 是 HTML，转出来是 HTML 的正文块，不是一行行的标记；注释没有结束的照文件名）；25 MiB 可以、多一个字节 413，声明的长度太大时一个字节不读就 413，请求体太大时不读完就 413；空文件、缺部分、多部分、写坏的格式 422，客户端中途断开什么都不存；`purpose` 不是 `upload` 422（OpenAPI 的请求也不收 `capture`、`generated`）；同样的字节两次是同一个 id；抓取存下的 WARC 下载以后再上传 415、行照旧；隔离的 409，没有对象存储 503；令牌没有 `ingest:write` 403，会话缺 CSRF 令牌 403，没有凭据 401；读请求体期间不占数据库连接，其间令牌被撤销的 401、什么都不存；解析请求体时不写临时文件（对象存储按 ADR-048 写入时的临时文件写完就改名，不算）。DOCX：中央目录的条数比结尾记录写的多或少、目录超出文件、多于 10,000 条的 415，读到第 10,001 条就停；`[Content_Types].xml` 没写 Word 主文档的包（同样带 `word/document.xml`）、它解出来超过 1 MiB 的 415。旧版 DOC：真正的 DOC 收下，旧版 Excel、PowerPoint（复合文档里没有 `WordDocument` 流）、FAT 或目录链有环、越界的 415。同样的字节以别的名字、别的类型再上传，暂存的行的文件名与类型不变。
- `createIngestion` 与 `previewIngestion` 的 `asset_ids`（`tests/security/test_save_files.py`）：别的工作区的、不存在的、隔离的、删除的、抓取的原件 422，什么都不写、文件仍是暂存；同一个文件写两次是两项（预览里后一项 `repeated`，存入以后只有一份文档、后一项 `duplicate`）；旧版 DOC 照常预览与存入（项带 `DOC_LEGACY`，原件可下载）；4 个 25 MiB 的文件（恰好 100 MiB）可以，再多一个字节 422 并写明上限；同一个 25 MiB 的文件写 4 次可以，写 5 次 422，预览与存入都是（R6-02）；同一个文件写两次的存入，第一个任务以后、转换以前撤销，文档进回收站，`user_revision` 仍是 1；另一次存入也合并进它的不进（R7-02）；链接数加文件数恰好 200 可以，201 的 422 写明上限、什么都不写；`link_extract` 为 `any`、`github` 时带文件的 422，命令栏 `/开源`、`/网页` 带附件的请求（`command` 与命令的 `hints`、`options`，照命令栏构造）422、不建文档，同样的请求去掉 `command` 照常预览与存入；合并进已有文档时 AI 策略不放宽；合并进还没有正文的文档时这一项排自己的转换任务、先是 `processing`，先建它的那次存入撤销以后文档照样转出来、只有一个版本，这一项结束为 `duplicate`、带转换的警告；先建它的那次撤销以后，加密的 PDF 让这一项是带 `PDF_ENCRYPTED` 的 `duplicate`，原件不可用让它 `failed`（`ITEM_FAILED`）；项的次序（链接在前、文件按 `asset_ids`）、备注与标签、只有文件时文字不单独成项、已存过的文件合并（含回收站里的，预览是 `existing`）、新文档的标题（含没有文件名的）与策略、转换任务的去重键（带转换的版本，R6-03）与载荷、存入以后文件是 `available`；第一个任务以前被隔离的文件只让它那一项失败；同一个文件的两次存入同时处理只建一份文档；回执与预览在第一个任务以前的文件项，令牌看不到标题。
- 转换任务（真实子进程，`tests/security/test_convert_job.py`）：MD、HTML、TXT、DOCX、PDF 各转出预期的块与页码（DOCX 的标题与段落，代码样式与等宽字体的多行缩进代码按 T046 的规则是 `raw_code`（缩进、制表符、中间的空行照旧，不间断空格成为空格），带合并单元格的表格的单元格次序与 `colspan`、`rowspan`，有超过 1000 个字符的单元格的表格、表头用标题样式又有合并单元格的表格仍是一个表格块（标题的文字是单元格的文字），PDF 跨页、空行分段与段内换行；版本的标题是文件名，来源、生产者、来源 artifact 与哈希，文档 `ready`，项 `succeeded`，结构任务排上）；HTML 的相对地址不留、脚本不留；文档的图片不去取（结构任务结束不排图片任务，`refreshResource` 409）；子进程拒绝的（嵌套过深、块太多、块太长）与不合格式的回答第一次就失败到底，超时重试三次，项 `FILE_UNREADABLE`、文档 `partial`；存储一直读不了、文件被隔离、字节不符的项 `failed`（`ITEM_FAILED`）、文档 `partial`，管理员重试转出来以后项 `succeeded`；转换写回与同一个文件的另一次存入同时进行，两边都提交、只有一个版本；读完文件、写回以前文件被隔离、换了哈希的，没有版本、没有结构任务，任务 `failed`（`original_unavailable`、`original_corrupt`），项 `failed`（`ITEM_FAILED`），旧版 DOC 的写回以前被隔离的也是；文件放回 `available` 以后管理员重试这个任务，转出一个版本，文档 `ready`，项 `succeeded`，存入 `completed`（R5-02）；带导航的 HTML 文件：转换建的版本（作者 `parser`）的清洗记录有 `tag:nav`、它在原文件里的位置与字符数，块里没有导航的文字，下载的原件与上传的字节相同、导航的文字在里面（R5-01）；管理员在排队时、运行中取消转换任务，回执里这一项显示 `cancelled`，存入照 ADR-058 按各项汇总（只有这一项时 `partial`；同批还有项在处理时 `processing`，都结束以后 `partial`；R4-03），运行中取消的写回什么都不写；不再要正文的文档不转换，回收站里的照样转换，再转一次用已有的版本；同一项、同一文件以同一个版本再排是原来的任务（转不出来的扫描件不再转），以新的版本再排是新的任务、照样执行（R6-03）；管理员取消排队中的转换任务以后，现在的版本加一（不重排），回执仍显示 `cancelled`（R7-04）；再以新的版本排一次，回执与撤销都读最后排的那个（项与存入回到 `processing`，撤销回 200）；转换任务被管理员取消、文件的行的哈希随后被改过的，回执显示 `processing`，撤销同样收下（R8-04）；一个文件的项因原件被隔离失败，放回以后另一次存入合并进来并转出正文，管理员重试前一个任务：任务 `succeeded`，项 `succeeded`、没有警告，存入 `completed`；带绝对地址的 `<base>` 的 HTML 文件，相对的链接与图片仍没有地址（第 8 轮的后续事项）；DOCX 里一张三列的报价表的一个单元格套着一张两行两列的表：仍是一个表格块，三行的单元格与合并照原文，套着的表格是那个单元格的四行文字，项带 `CONTENT_REVIEW_REQUIRED`；只有一个单元格、里面套着表格的照容器读，里面的表格自成表格块，没有警告（R8-02）；Word 表格单元格里首行缩进四个空格的两行代码，在套着表格的表格与普通表格里，单元格的文字都照原文（缩进在），`code` 标记从 0 到末尾（收口复核 C-02）；网页表格单元格里被链接、删除线包着的缩进代码，外面的标记仍包住整段代码，范围相同的链接与代码里代码在里层，阅读器里链接包着代码（`tests/unit/test_content_tables_math.py`、`tests/unit/test_content_extract.py`、`frontend/apps/web/src/reader.test.tsx`，再复核 RC-01）；一个文件的项因原件失败，管理员重试它的任务、转换期间另一次存入的任务先写了正文（每次转换都带 `CONTENT_REVIEW_REQUIRED`，像有文字的 PDF）：重试的任务不写版本，它的项 `succeeded`、没有警告，写了正文的那一项带警告（第 8 轮的后续事项，收口复核 C-05）；唯一的项的转换任务被管理员取消以后撤销存入回 409（存入显示 `partial`）；一批两个文件，一个因原件失败、另一个排队时撤销存入，原件放回以后管理员重试失败的那个任务，没有版本、没有结构任务，项与存入照撤销时的样子；写回时存入已是撤销的（开始时还不是）也什么都不写（R7-03）；撤销存入取消转换任务，转换期间撤销的什么都不写，租约丢了什么都不写；管理员重试失败了的转换，文档 `ready`、警告去掉；DOCX 的压缩炸弹（压缩比、合计、条目数；条目数超过 10,000 的上传时已经 415，转换时的这一条与各上限的边界由 `tests/unit/test_content_convert.py` 调小上限验）、外部关系与实体（链接的图片与外部文件不读，外部实体不解析）、路径穿越的条目名；PDF 的加密、扫描件（一个字也取不出来）、只有几个字的单页 PDF 与文字页加空白页的 PDF（照样转出）、带 JavaScript 的 PDF（脚本不执行，只取文字）；旧版 DOC；“不支持”的资源、项与警告；超时重试。
- `getResource` 的 `original_asset_id`，与经它下载到的字节相同。
- 网页（jsdom）：带附件回车的本地检查（一大一小两个文件：大的不上传、进预览标“超过 25 MB”，只上传、存入小的）、逐个上传与进度、被拒绝的文件进预览、确认只存能存的、没回答时都留着；部分建成以后放回：只有文件失败时只回来那个附件、没有文字，链接与文件都失败时回来失败的链接与那个附件，第二次请求只有它们；`/开源`、`/网页` 带附件的请求带着 `command`；同样字节的两个附件各是一项（`asset_ids` 里同一个 id 两次）；五个各 25 MiB 的附件，字节相同的与不同的都说明合计超过上限、不发请求（R6-02）；第二个附件上传时 401：页面回到登录页，同一用户登录以后命令栏里是原来的输入与两个附件，回执说没存成，什么都没有存；换了用户登录的没有（R7-01）；第二个附件上传时回执的轮询先回 401：同样，同一用户登录以后输入与两个附件回到命令栏、回执说没存成，换了用户登录的没有；会话没变、只是离开首页的，回来以后没有回执（R8-01）；第二个附件上传时别的标签页登录了别的账号：回执的轮询找不到原来的存入（404），本页重查谁在登录、换到那个账号的首页（原来的首页卸下，下一次存入带着那个账号的会话的令牌，再复核 RC2-02），命令栏是空的、没有附件、没有回执；别的标签页以同一个账号重新登录：第二个附件的上传因令牌被拒（403 `csrf_failed`），本页重查、换到新会话的首页，输入与两个附件回到命令栏、回执说没存成，什么都没有发（收口复核 C-01，再复核 RC-02）；令牌被拒、重查没有回答的，以后会话结束、同一用户登录回来，命令栏没改的放回、改过的不放回，只按 Tab 换到搜索的（被拒以后按的、上传还没回答时按的）也不放回，上传还没回答时换到搜索又换回存入的也不放回（再复核 RC2-01、RC3-01）；别的 403 照没能上传，以后会话结束也不留；`/待看` 带两个附件、一个存成一个失败：放回的是 `/待看 ` 与失败的那个附件，第二次请求只有它，带 `command: later` 与 `options.read_later: true`，链接同样（R6-04）；回执的文件项与警告文案；阅读器的下载链接，文档里缺的图片没有重试的按钮。
- 端到端：拖入 MD、DOCX、PDF 与一个 PNG，PNG 在预览里不支持，其余三个存成笔记，打开能读、能下载原文件。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。**
- 合同：`contracts/openapi.yaml` 与 `contracts/openapi.json`（`Resource.original_asset_id`，`purpose` 只能是 `upload`）、`contracts/examples.json`、`contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`、`docs/07_API.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不新增接口、表、列、命令、枚举值。
- 依赖：`pyproject.toml`、`uv.lock`。
- 实现：`backend/app/uploads.py`（新：请求体与类型、文档的标题）、`backend/app/api/uploads.py`（新：`uploadAsset`）、`backend/app/api/resource.py`、`backend/app/api/ingestions.py`（`asset_ids` 的检查、项、回执与预览）、`backend/app/pipeline.py`（文件项建文档、排转换任务、文件项的结束）、`backend/app/storage.py`、`backend/app/converting.py`（新：转换任务）、`backend/app/jobs.py` 与 `backend/app/worker.py`（写回发现任务成不了：撤回写下的，任务失败到底）、`backend/app/content/convert.py`（新：子进程里的转换）、`backend/app/content/extract.py`（Word 的表格不按单元格的内容认排版，单元格里套着的表格成为它的文字，单元格里的代码照原文、包着它的标记仍包住它，范围相同的标记里代码在里层；没有页面地址时不用 `<base>`）、`backend/app/content/child.py`（入口）、`backend/app/imaging.py` 与 `backend/app/api/resources.py`（文档的图片不去取）、`backend/app/cli.py`；`frontend/apps/web/src/` 的命令栏、预览、回执、阅读器；测试与 `tests/e2e/`。

## ADR-084｜T005：客户端提交捕获的页面，走同一清洗管线｜接受

**背景。** T005 的验收（R005）：服务器抓不到的页面，可以由客户端经 `POST /ingestions` 提交捕获的页面内容，走同一清洗管线；来源标注为客户端提交；知藏自己的会话认证照常（不上传来源网站数据由 T028 在真实浏览器里验收）。步骤：服务器抓取失败时回执给出“用扩展收藏”的补救；客户端提交的 HTML 走同一清洗管线（扩展一侧在 T028）；集成测试用本地受控页面模拟需要登录的文章，直接调用接口提交。T028 的验收里与服务器有关的一段：扩展用新的幂等键提交捕获的内容，按规范化链接核对同一工作区最终只有一个归档资源，它的正文里有只在登录后可见的标记，原来的失败回执保留自己的身份。

现有的合同已经有提交捕获页面要用的字段：`uploadAsset` 的 `purpose` 有 `capture`（ADR-083 第 1 条把它留给 T005、T028，现在回 422）；`IngestionRequest` 有 `source_url`（F09：请求写了它，来源记录的地址就是它，否则是这一项的链接）、`asset_ids`、`source_kind: extension`；`ContentDocument.source.kind` 有 `extension`；`artifacts` 没有“用途”列，用途只在上传的回答里。docs/09 第 1 节：“对于扩展 DOM，优先使用显式捕获 artifact”。docs/15 第 2.1 节：收藏文章是把当前页面的 HTML 与已加载的图片地址交给服务器，走完整的清洗管线；第 2.4 节：扩展提交前去掉脚本、表单的值与隐藏字段。docs/02 第 1 节：类型在存入时确定，之后只能改子类型。docs/12 第 4 节：网页的出厂默认是 `remote_allowed`（“本来就是公开内容”），自动规则只能让有效策略不变或更严。抓取（ADR-050）：资源已有原件的不再抓取；抽取（ADR-058）：读原件（网页的 WARC 记录），交给子进程的 `extract` 入口，已有内容版本的不再抽取；正文过短的按网址保存（ADR-060）；标题换成网页标题（ADR-059）。

**发现的矛盾。** T005 的第一个步骤要回执给出“用扩展收藏”；ADR-023、ADR-040、ADR-053 第 4 条定了它是提示文字，扩展由 T028 做，“那时在这一行加上”。按 ADR 的决定：回执上的提示由 T028 加，本条只做服务器一侧。

**决定。**

1. **上传捕获的页面：`uploadAsset` 的 `purpose=capture`。** 只收 HTML：按 ADR-083 第 1 条从内容认出的类型是 `text/html` 的才收（UTF-8，开头是 `<!doctype html` 或 `<html`，或文件名以 `.html`、`.htm` 结尾），别的 415（`unsupported_media_type`），什么都不存。别的规则（认证、请求体、上限、暂存、同样的字节同一个文件、隔离的 409、存储 503）与 `upload` 相同；回答的 `purpose` 是 `capture`。用途不存：同样的字节无论以哪种用途上传都是同一个文件，第一次的文件名与类型照旧（ADR-083 第 1 条）；这个文件已有的类型不是 `text/html` 的（同样的字节先以 `.txt` 之类的名字上传过），也 415，文件照旧：存储锁住这个文件的行以后、写入或修补对象以前就核对它已有的类型（`upload` 也这样核对它是不是上传收的类型，比如抓取留下的 WARC 记录不是），被拒的请求不写对象存储。ADR-083 第 1 条“`capture` 回 422”由本条取代；`generated` 仍是 422。OpenAPI 里请求的 `purpose` 与回答的 `Asset.purpose` 都是 `upload`、`capture` 两个值（ADR-083 第 1 条按 R5-05 写成只有 `upload` 的 `const`，本条加回 `capture`；`generated` 必定被拒，不列）。

2. **捕获的存入。** `createIngestion` 与 `previewIngestion` 的请求同时满足以下两条时，是一次捕获（生成的内容本来就不带文件，ADR-039）：
   - 写了 `source_url`；
   - `asset_ids` 恰好一个，这个文件的类型是 `text/html`；
   - `hints.type_hint` 不是 `document`：写明要文档的，要的是这个文件本身（ADR-083 的文件都存成文档），不是那一页。

   捕获只有一项：`source_url` 指的那个页面，这一项的链接就是 `source_url`，文件是捕获的内容。

   - **检查**（写任何行以前，与别的 422 同一处）：
     - `source_url` 要是一个链接：http 或 https 的绝对地址，有主机，没有空白与控制字符；它是单独的字段，不按读文字里的链接的规则拆（路径、查询与片段里的标点照留，结尾的 `!`、`.` 也是地址的一部分，与 Markdown 链接的目标一样）；并且按合并用的同一规则（ADR-044 的规范化链接）得出身份：规范化时出错、得不出身份的（比如端口超出 65535、方括号里的地址没有闭合）也不合，否则每次存入都会新建一个资源。不合的回 422（`invalid_request`，字段 `body.source_url`）；预览与存入在同一处检查。
     - 文件的检查照 ADR-083 第 2 条（文件在不在、是不是这个工作区的、隔离的、`link_extract` 不是 `none` 的 422）；项数只算这一项，文字里的链接不算。
   - **文字**：与生成的内容相同（ADR-039），随附的文字只给 #标签，里面的链接不成项；备注只取 `hints.note`。
   - **不是捕获的请求**：照旧。`source_url` 仍只是来源记录的地址（F09）；有几个文件时、文件不是 HTML 时，或者写明 `type_hint: document` 时，文件各成一篇笔记（ADR-083：预览是文档、标题是文件名，转换任务从文件得出正文，原件是这个文件）。形如捕获的请求（写了 `source_url`、只有一个文件）先读这个文件的类型：不是 HTML 的是一篇笔记，照 ADR-083 第 2 条的先后检查，先数项（文字里的链接加这个文件，在别的检查以前），再查命令（按行拆链接的命令不能带文件），再查文件；是 HTML 的照上面捕获的检查，文字里的链接不数（存入片审核 R2-02：原来先查命令与文件、再数项，链接太多的请求先报了别的错）。这样的请求带了按行拆链接的命令或选项的，不合请求的 schema（`IngestionRequest` 的 `allOf`），不论它的幂等键以前用在哪个请求上，都照这里的先后 422，在幂等键的冲突（409）以前（存入片审核 R6-02：原来这时的检查在认领幂等键以后，沿用一个受理过的键、加上 `web` 命令的请求回 409）。这个文件的行只读一次，是不是网页、之后各项检查与预览里笔记的标题（文件名）都按这一次读到的（存入片审核 R3-01、R4-01：原来定类型与查文件各读一次，两次之间文件被删、又按别的类型重新上传的，同一个请求先按网页、又按笔记查）。

3. **捕获项怎么建、怎么合并。** 身份与链接项相同，按 `source_url` 规范化以后的链接（ADR-044 的别名）判断：

   - **按哪个身份找**：先按 `source_url` 的身份找；没有资源的，再按它的 IRI 写法的身份找（RFC 3987 第 3.2 节：路径、查询与片段里百分号编码、合成 UTF-8 非 ASCII 字符的字节还原成字符；ASCII 字符的转义、IRI 里不许有的字符照留，空白字符（Unicode 的空白，如不间断空格、全角空格）的转义也照留：规范化去掉地址末尾的空白，还原了就成了不带它的那一页的身份，存入片审核 R1-01），有的合并进那个资源，预览也是 `existing`；都没有的才新建，别名是 `source_url` 的身份。两个身份用一条语句一起查，都有资源时取 `source_url` 的身份的（存入片审核 R1-03：分两次查，中间提交的存入会让两次读到不同时刻的别名）。按 IRI 写法的身份找到的，先锁住那个资源，再用一条新的语句把两个身份再查一次：其间有了 `source_url` 的身份的资源，就合并进它（存入片审核 R5-01：原来锁以前，先找到的文章可能已因正文短改成网址、`source_url` 的身份也有了文章，捕获却按先找到的网址结束为 `duplicate`，页面没用上）；再查找到的是 `source_url` 的身份的资源时，先回滚到锁它以前的保存点、放开先找到的那个，再合并进新找到的，一次存入只拿着一个资源的锁（存入片审核 R6-01：原来先找到的一直锁着、再去锁新找到的，同时存入两种写法的批量按资源 id 的次序先锁了新找到的、再等先找到的，两边互等，数据库中止其中一个）；预览把两个身份与有它们的资源在同一条语句里读出。浏览器给的地址是这样编码过的 URI，文字里写下的链接却按写下的样子得出身份（ADR-044）：同一页先在命令栏写下中文路径存过的，这样也找得到它。
   - **锁的先后**：一次存入的第一个任务先按 id 的次序锁住它各项的文件，再按链接的哈希的次序认领别名（这改了 ADR-083 第 2 条的先后：捕获的项要先锁文件、再认领它的别名，文件的行先于别名，各次存入才是同一个先后）：存下同一个链接与文件的一次存入与这一页的捕获同时处理时，后一个等前一个提交，不互等成环（存入片审核 R1-04）。文件的行用 `FOR NO KEY UPDATE` 锁：两次存入仍一次一个；写一行指向这个文件的记录（由它做出的版本，换回版本时换上的原件）只为外键取 `KEY SHARE`，不等它。同一页面再捕获时，首个任务先锁文件、再等文章的行，结构任务、图片任务的写回与 `activateContentVersion` 先锁文章的行、再写指向这个文件的行，原来用 `FOR UPDATE` 时两边互等成环，数据库中止其中一个（存入片审核 R2-01；抽取片审核 R2-03 的换回版本是同一种）。
   - **来源记录的捕获方式**（`resource_sources.capture_method`）：照请求的 `client`；没写 `client` 的（它可以不写）按 `source_kind`：`extension` 是 `extension`，`api` 是 `api`，别的是 `command_bar`（存入片审核 R1-05：扩展的捕获不因为没写 `client` 记成命令栏；不是捕获的请求也一样）。

   - **新的页面**：类型照链接项的规则定（GitHub 仓库是开源项目，视频页是视频，`hints.type_hint` 照用）。请求只留链接（`options.fetch_content` 为 false 或 `archive_policy` 为 `link_only`）的，也照链接项处理。这两种情况下捕获的内容都不用，文件仍是暂存（项结束以后不再留着它，见下面“文件的回收”）。是文章、又要正文的，建一篇 `article`。它的属性：
     - 标题与地址照链接项；
     - `source_artifact_id` 是捕获的文件，文件变成 `available`；
     - `source_kind` 照请求；
     - `ai_policy` 照存入的选项（`options.ai_policy`）；没写或写了 `inherit` 时，取 `local_only` 与文章此刻继承的有效策略（成员偏好里最严的，docs/12 第 4 节）中更严的一个，写在资源上：成员偏好是 `disabled` 的写 `disabled`（见下文）。

     不排抓取任务，直接排抽取任务。载荷是 `resource_id`、`item_id` 与 `artifact_id`（捕获的文件），任务行带 `ingestion_id` 与 `item_id`。项是 `processing`，由抽取任务结束（ADR-058 第 2 条）。
   - **已有的资源**：这一项照链接的合并规则合并进它（标签、备注、来源，放回资料库）。它是 `article`（不论有没有原件、有没有版本、是不是抓取受阻）、请求又不是只留链接时，还要做三件事：
     - 文件变成 `available`；资源的原件（`source_artifact_id`）先不换，抽取写下这次的版本时才换成它（第 4 条）：抽取没写的（撤销了、失败到底、之后的捕获已经写了），原件与版本都照旧；
     - `ai_policy` 不比 `local_only` 宽：合并（ADR-044）以后是 `remote_allowed` 的改成 `local_only`；是 `inherit` 的，写成 `local_only` 与它此刻继承的有效策略中更严的一个（成员偏好是 `disabled` 的仍是 `disabled`）；本来是 `local_only`、`disabled` 的不变；
     - 排抽取任务（载荷同上，加 `merged: "yes"`，与 ADR-083 第 2 条合并进文档的转换任务带的相同）。这一项是 `processing`，由抽取任务结束（第 4 条“项”：一般是 `duplicate`，与 ADR-083 第 2 条合并进文档、等着转换的项一样；抽取失败到底的是 `failed`），所以抽取结束以前这次存入仍在进行，可以撤销（第 5 条）。

     别的情况这一项是 `duplicate`，捕获的内容不用，文件仍是暂存（已经 `available` 的照旧；项结束以后不再留着它，见下面“文件的回收”）：它不是文章时（网址、开源、视频、笔记、图片……），类型不改（docs/02 第 1 节）；请求只留链接（`options.fetch_content` 为 false 或 `archive_policy` 为 `link_only`）时，与链接项的合并一样，原件、版本与批注都不动；策略也只照链接的合并（ADR-044）：请求写明的 `ai_policy` 照样让它更严，捕获本身不收紧它。
   - **捕获默认不外发**：登录后才看得到的页面不是公开内容。按 docs/12 第 4 节“自动规则只能更严”，捕获建的文章默认 `local_only`；合并进已有文章时，那篇文章也只会变得更严。有效策略本来就比 `local_only` 严的（成员偏好 `disabled`），照它写在资源上，不因为捕获变宽，以后成员放宽偏好也不跟着变宽。
   - **原来那次存入的项保持原样**：比如抓取受阻、`needs_action` 的那一项，仍保留它自己的回执与状态（T028 的“保留自己的身份”）。资源的抓取任务在捕获的抽取写下版本以后再跑的，资源已经有原件，按 ADR-050 第 1 条不再抓取，结束它自己的项；抓取任务写回原件只在资源还没有原件时写（ADR-050），不会盖掉捕获的文件。在那以前抓到原件的（捕获以前就抓到了、还没抽取，或者抓取受阻以后又抓了一次），那次的抽取照 ADR-058 写（资源还没有版本时），捕获的抽取随后照样写下它的版本、换上它的原件。那次的抽取写的时候（锁下）已有捕获合并进这篇文章（那次的抽取任务没有撤销）的，正文再短也不按 ADR-060 改成网址，写版本、仍是文章，与第 4 条新建的那次相同：服务器抓到的往往是很短的登录页，改成网址以后捕获就用不上了。
   - **文件的回收**：捕获项的 `asset_id` 只在这一项还在进行（`queued`、`processing`）时算 GC 的活引用（docs/06 第 8 节列的 `ingestion_items.asset_id`，对捕获项只到这时）。项结束以后，文件只靠资源的原件与版本的原件（`source_artifact_id`、`raw_artifact_id`）留着：没有用上的页面（只留链接、别的类型、撤销了、合并以后没写下版本），暂存的照 docs/07 第 3 节 24 小时以后回收，`available` 的由 ADR-048 第 5 条的收集器回收，登录后的页面不因为一张结束了的回执一直留着。回执里这一项的抽取任务仍按 `asset_id` 找（第 4 条）。同样的字节再上传，拿到的是这个文件（ADR-083 第 1 条），它可能已是 `available`、没有活引用：回收要从最近一次上传起给存入留出 docs/07 第 3 节的 24 小时，不能按第一次收到的时刻（`created_at`，版本的捕获时间用它）算。记下最近一次上传的时刻，由做回收的 T031 按改合同流程加上；在那以前没有收集器，什么都不回收。

   预览里，捕获项是 `new` 或 `existing`，类型与标题照链接项。

4. **抽取捕获的页面。** 抽取任务的原件是 `text/html` 的文件时，交给子进程的新入口 `capture`。它的输入是页面地址一行（ASCII，以 LF 结尾；绝对 URI 里没有换行）后接 HTML 的字节，用 `extract` 入口同样的清洗（ADR-056、ADR-057 与 T046 的代码块）得到块，相对的链接与图片按页面地址补全；HTML 按 UTF-8 读（可以有 BOM），与上传的认法一致。原件是网页的 WARC 记录时，照旧交给 `extract` 入口。别的照 ADR-058：

   - **版本的来源**：
     - 地址是这一项写下的 `source_url`；
     - 捕获时间是文件收到的时间（artifact 建立的时间），精确到微秒，与 ADR-083 的文档相同：不同的文件收到的时刻不同，字节不同、清洗出的正文相同的两页也是两份内容，由一份派生的版本不算另一份的（抽取片审核 R1-03：只精确到秒时，同一秒收到的两页内容哈希相同，再捕获前一页会停在后一页的图片版本上，下载的原件仍是后一页的字节）。代价：两个上传事务在同一微秒开始（`artifacts.created_at` 是事务的开始时间）、同一地址、清洗出的正文相同的两份字节，仍是同一份内容，派生的版本可能出自另一份，下载的原件可能是另一份的字节（正文相同）；要分开得改内容的身份（AST 的合同）或版本的唯一键，不值得（抽取片审核 R2-04）；
     - 来源的类别是捕获那次存入的 `source_kind`（扩展是 `extension`）。
     - 来源哈希（`source_hash`）是子进程读的输入的 SHA-256：页面地址那一行加 HTML 的字节（docs/06：这次解析输入的指纹；网页的输入是 WARC 记录，照 ADR-058 是原件的哈希）。相对的链接与图片按地址补全，同样的字节在两个地址下得出的正文可以不同（比如 ADR-044 认作同一个仓库的两处页面），所以地址也算在里面。
     - 版本属于这次解析的输入：同一个资源、同样的地址与字节、同样的解析器与管线只有一个版本（ADR-058 的复用，唯一键里没有来源的类别），它的来源是第一次写下它的那次捕获的；捕获时间是这个工作区第一次收到这些字节的时间（同样的字节是同一个文件，ADR-083 第 1 条），可能早于这一次捕获（比如这些字节先上传过）。后来同样的地址与字节的捕获（比如从另一个入口）不改这个版本，它自己的类别留在它自己的存入（`source_kind`）与来源记录（`resource_sources`）里；地址不同的是另一个版本。
     - **同样的内容再抽取**（这个版本已经有了）：不写版本；它的结构任务在它第一次成为当前版本时排过（ADR-062），一般不再排（例外见本段末尾）。这个版本与由它一步步派生的版本（结构任务的，ADR-062；图片任务的，ADR-070：每一步的来源哈希是上一个版本的内容哈希，解析器相同，管线是上一个版本的加上一段，比如 `rules/1 structure-v2 images/1`）里有一个已是当前版本的，什么都不改：当前版本、原件、批注、修订号都照旧（原件随当前版本换，见下面“换回版本”，所以已是这次的文件）；都不是的（之后别的内容成了当前版本），其中没有再由它派生出版本的那些里最新的那个（做得最完整的）成为当前版本：按派生关系挑，不只按写下的时间（`created_at` 是事务开始的时间；图片任务的写回可能在结构任务的写回之前开始，等文章的锁期间那边提交了，读到并用的是结构任务的版本，做出的版本反而早于它，抽取片审核 R3-02），批注随之迁移，修订号加一。成为当前版本的是这个版本本身（还没有由它派生的版本）时，看它所有的结构任务（键是原来的，之后每一个是原来的加上 `:after:` 与前一个任务的 id；按键的开头一起找，不一个个找下去：前面的任务的行过了保留期被清掉，不挡住排在它之后的；最后那个是没有任务排在它之后的那个，几个都是时取最新的，不按建立时间排：排它的写回可能先开事务、等文章的锁，`created_at` 反而早，抽取片审核 R6-03）：都已经结束、都没有问过模型的（`ai_runs` 里这个任务的调用都是 `failed`：被拒、连不上，或者回了错误状态，没有得到回答；没有调用的也是：它读的时候这个版本不是当前版本，照 ADR-062 第 2 条什么都没做；或者那时没有模型可用），在最后那个之后再排一个结构任务（键是原来的加上 `:after:` 与最后那个的 id，载荷加 `after`）。有还没结束的（排着、正在运行；最后那个，或者管理员原地重试、任务 id 不变的早先那个），不再排：还没读版本的，读到的就是这个版本；已经读到它不是当前版本的，结束时在资源的锁下再看一次，它又是当前版本的（还没有由它派生的），照这一条再看一遍（它自己算已结束），该排的在最后那个之后排。有问过模型的（有不是 `failed` 的调用：`succeeded`，或者 `unknown`、`reserved`、`running`，请求可能已经到了模型；同一个任务以前的尝试问过的也算），不再排：它的结果照旧，不再问。排下以后才有问过的（管理员原地重试的早先那个先运行、问过了），排下的那个运行时先看这个版本的结构任务有没有别的问过，有就不问、直接结束（抽取片审核 R2-05）；两个同时运行、都还没问的仍可能各问一次：要协调就得放进出站的登记，代价大于一次多余的调用，不做。图片任务（给 ADR-070 加的两个条件）：结构任务结束时照 `refreshResource` 的排法排图片任务（ADR-071 第 2 条）：找这份资源最新的图片任务（不论排给哪个版本），与锁住它是同一条语句；它还排着、等着再试或者受阻的（`queued`、`retry_wait`、`blocked`），不再排（它运行时读当时的当前版本）；已经在运行或者结束了的（它可能做了别的版本，或者让出了写回），或者没有图片任务的，排一个，去重键与 `refreshResource` 的相同：`images:<版本 id>:images/1:after:<那个图片任务的 id，没有时为 none>`。所以 ADR-070 第 1 条的去重键 `images:<版本 id>:images/1` 改为这个：`refreshResource` 在结构任务结束以前排下的图片任务还排着的，结构任务结束时不再排。两边按资源的锁先后排：结构任务结束时先取资源的锁（排他，`FOR UPDATE`），`refreshResource` 找最新的图片任务以前先取资源的共享锁（`FOR SHARE`；这是给 ADR-071 第 2 条加的一步：两次刷新互不等待，照旧等最新图片任务的行锁、算出同一个键、接上同一个任务）；刷新先锁资源与最新的图片任务，最后才取会话的行（`still_signed_in`），与别的请求一样。刷新取到资源的共享锁以后另用一条语句再读资源，图片任务排给这时的当前版本，这时没有缺图的回 409：锁以前读到的版本可能已经换了，两次刷新之间换了当前版本的，原来各按读到的版本算出不同的键、各排一个（抽取片审核 R1-05）。这份资源有任何图片任务还没结束的回 409，不只看最新的那个：两个 worker 时排在后面的可能先结束，早先的那个还在取图（抽取片审核 R2-06）；这次刷新的键对应的那个任务不算：两次刷新同时等同一个最新的任务，后一个接上前一个排下的，照旧都是 202（ADR-071 第 2 条）。等过锁以后不论读到什么（资源没了、没有缺的图），都先核对会话（`still_signed_in`）再回答（抽取片审核 R2-07：原来这两种情形直接回 404、409，已退出的调用方也看得到锁后资源的样子）。`cancelIngestion` 原来在取会话的行以后才锁可能放进回收站的资源（ADR-040 第 1 条、ADR-050 第 5 条的 `MADE`；合并进文章的捕获在抽取以前还不是 `duplicate`，文章也在其中），同一个会话里与刷新一同来时两边互相等待，数据库中止其中一个；改为在取会话的行以前锁它们（先存入、再它的任务、再这些资源、最后会话），是否放进回收站照旧在撤销以后另用一条语句判断；`uploadAsset` 也先锁同样字节已有的文件行、最后取会话的行，核对过会话才写或修补对象（抽取片审核 R3-01：原来先取会话的行，同一个会话再上传正在抽取的页面、同时刷新这篇文章时，上传等抽取写回持有的文件，刷新持有文章、等上传持有的会话，写回等刷新持有的文章，三方成环）；文件的行用 `FOR NO KEY UPDATE` 锁：两次上传仍一次一个，上传写的状态、类型与文件名都不是键，同一个会话里换回以这个文件为原件的版本（外键检查对文件的行取 `KEY SHARE`）不等它（抽取片审核 R4-03：原来用 `FOR UPDATE`，上传持有文件、等换回持有的会话，换回等上传持有的文件，互等成环）；同样字节的几次上传在锁任何行以前先按工作区与内容哈希排队（事务级的咨询锁），一次一个：没有提交的文件行锁不到（抽取片审核 R5-02：同一个会话里第一次上传新的字节还没提交，第二次锁不到行、等会话的行；第一次提交以后，第三次锁住了文件的行、等第二次持有的会话，第二次写文件时等第三次持有的行，互等成环）；找最新的图片任务都在取到资源的锁以后另用一条语句，看得到先排的那边已经提交的：它还排着，结构任务的结束不再排，刷新回 409。两边排给的版本不同（结构任务的版本已经不是当前版本，刷新排给当前版本）也只排一个。排在一个图片任务之后的（两个入口都是），`created_at` 晚于那个（至少一微秒）：`created_at` 默认是事务开始的时间，结构任务结束的事务可能在刷新排下图片任务以前就开始了；“最新”按 `created_at`、`id` 找，总是排在最后的那个。管理员原地重试的结构任务再结束时也照这样排。图片任务写回时（资源的锁下），当前版本的结构任务（按上面的键的开头一起找）有还没结束的（排着或者正在运行，包括管理员原地重试的早先那个），什么都不写，留给那个结构任务结束时排的图片任务：先排下的图片任务（比如这个版本上次没被整理时排的那个，或者 `refreshResource` 排的，ADR-071）可能抢在结构任务之前运行，先换上图片版本，结构任务就照 ADR-062 第 2 条跳过了它。成为当前版本的是派生的版本时不补排：图片任务没做到它的，缺的图片可以用 `refreshResource` 补（ADR-071）。项照常结束。
   - **生产者**：写 `capture/<版本>` 与清洗器的版本。
   - **换回版本**（`activateContentVersion`，ADR-078 第 4 条）：资源的原件随之换成那个版本的原件（`raw_artifact_id`；版本没有原件的，比如使用者写的，原件照旧），与换当前版本在同一个事务里，修订号只加一。先后捕获 A、B，换回 A 的版本，下载的原件就是 A，正文与原件是同一页，不用再捕获一次。ADR-078 第 4 条只换当前版本，本条补上原件。
   - **捕获的抽取在两点上与网页不同**：
     - **合并进来的（`merged`）已有内容版本也照样抽取**：新的版本成为当前版本，资源的原件这时换成捕获的文件（第 3 条）。批注随之迁移（ADR-078），结构任务照 ADR-062 排上，资源 `ready`，修订号加一。抽取以前在锁下再核对（取了锁以后另用一条语句读：一条语句里既取锁又读，读的是它开始时的样子，看不到它等锁期间提交的那次捕获）：资源仍是文章、没有删除（`deleted_at` 为空、`library_state` 不是 `deleted`；读页面以前与锁下再读都看，抽取片审核 R3-03：原来这两项没有读，合并以后、写回以前进了回收站的文章照样被写入；抓到的网页的原件在回收站里也照常抽取，ADR-058）；这篇文章之后受理的另一次捕获（合并进来的，或者新建这篇文章的那次；按存入受理的先后：`createIngestion` 回 202 时定下的 `ingestions.created_at` 与 `id`；不按任务排入的先后，也不按谁新建了文章：先受理的那次的首个任务可能重试，晚于后一次才排上抽取任务，甚至在后一次新建了文章以后才合并进去）的抽取已经成功结束的（写下了它的版本，或者同样的内容已是当前版本），旧的这次不写；之后的那次撤销了、失败到底的不算，成功结束却什么都没写的（比如读页面期间文章被编辑过）也不算（看资源有没有用它的文件、按它的地址做出的版本，不论是哪一次写下的：同样的文件、同样的地址是同一份内容，先受理的那次写下的也算，当前的正文就是后受理的那一页；抽取片审核 R1-02、R2-01）；合并进来、因文章在回收站里没读页面的，任务以 `resource_deleted` 失败到底、项照旧是 `duplicate`，也不算（早先写下的同样文件、同样地址的版本证明不了它读过：抽取片审核 R6-01；管理员重试它的任务、这次因别的原因失败到底的，项从 `duplicate` 改为 `failed`（`ITEM_FAILED`），存入的状态随之，与合并的捕获失败到底的一样，抽取片审核 R7-02），服务器抓到的网页也不算（它不是捕获，只写第一个版本，见下）。这两样判断（之后受理的读过没有，以及下面的 `earlier`），还有服务器抓到的页面看有没有合并进来、没撤销的捕获（`MERGED_IN`，见下），都按任务、存入与项的行：按保留期清理任务行的定时任务（docs/16 的 retention，还没有任务实现它）不清理捕获的抽取任务（载荷有 `artifact_id`）与它们的存入、项，留到资源被永久删除。清掉了，迟到的那次捕获、管理员重试的那次（重试只把任务改回排队，项仍是 `failed`）看不到之后受理、已经写下的那次，会把当前版本与原件换回自己的；还没抽取的服务器页面看不到合并进来、失败到底的捕获，会把文章改成网站（抽取片审核 R7-01、R8-01、R8-02：原来只在工作区还有没结束的捕获项时不清理，这两种情形都没有）。一次捕获一行抽取任务，留着的代价小。新建的那次（没有 `merged`）在两种情况下写：资源的原件仍是它的文件、资源还没有版本（与抓到的网页一样）；或者原件是为先受理的存入读的文件（先受理的那次合并进来、先写了：后受理的这次照样写，换上它的文件；同样的字节的那次撤销了、还没写的不算，抽取片审核 R1-02）；之后受理的捕获已经抽取成功的，照上面不写。之后受理的捕获先写了的，它不写（不按网址保存、不改类型），项照常结束；合并进来的捕获撤销了、抽取失败到底的，原件与版本都没动，它照常写；它先写的，写的时候（锁下）已有捕获合并进这篇文章（那次的抽取任务没有撤销）的，也不按网址保存：正文再短也写版本、仍是文章，合并的那次随后照常写（同样的地址与字节照上面“同样的内容”结束）。
     - **写回以前核对原件**（与 ADR-083 第 3 条的转换相同，抓到的网页的 WARC 记录也一样）：按存入、原件、资源的顺序取锁，原件的行仍是 `available`、哈希仍是读到的，才写；子进程读完以后原件被隔离或删除的，按 `original_unavailable`，哈希不同的按 `original_corrupt`，任务失败到底（照下面“抽取失败到底”），什么都不写，不排结构任务。
     - **合并进已有文章的（`merged`）不按网址保存**：正文再短也写版本、仍是文章（类型由当初的存入定下）。新建的照 ADR-060。标题照 ADR-059：仍是链接时换成网页标题（这篇文章各项写下的链接之一：建文章的那一项不一定是先受理的那一项，抽取片审核 R1-07）。
   - **项**：
     - 新建的项由抽取任务结束为 `succeeded`；
     - 合并的项由抽取任务结束为 `duplicate`，写了版本、没写（之后的捕获已经写了，资源不再是文章，文章已删除）都是。抽取失败到底的为 `failed`（`ITEM_FAILED`，与 ADR-083 第 3 条原件取不到的文件一样）：ADR-058 把抽取失败到底的项算成功，靠的是链接与原件都在，合并进来的捕获这时不是原件，它的内容没有存下，回执不能说存好了；文章的原件与版本照旧，存入照各项汇总（只有这一项的存入是 `failed`），使用者再捕获一次。这个任务之后又排上（管理员重试）、写下了版本或者同样的内容已是当前版本的，项改为 `duplicate`，存入重新汇总（与 ADR-083 的转换相同）。撤销在先的，照撤销留下的。
     - 一项的抽取任务按这一项自己的文件找（任务键里是它捕获的文件的哈希），不按资源现在的原件（之后的捕获可能已经换了它）：回执显示的、撤销取消的、管理员取消以后回执显示为 `cancelled` 的，都是这一项自己的任务。服务器抓到的网页那一项没有自己的文件，按资源现在的原件找（ADR-058）；之后合并进来的捕获写下版本、换了原件，按原件找不到它的任务时，还在 `processing` 的那一项按它自己（它的存入与项）最新的抽取任务显示，与 `cancelIngestion` 找任务的办法相同：管理员取消了它的抽取任务的，回执仍显示 `cancelled`，撤销那次存入回 409。按存入找任务不走索引，只在这种少见的情况下才找。
   - **抽取失败到底**（ADR-058 第 5 条）：
     - 新建的资源 `failed`；
     - 合并的资源保持原来的版本、状态与原件（原件在写下版本时才换），项 `failed`（见上）。

5. **撤销。** 撤销捕获的存入（ADR-040）取消它的抽取任务，项是 `cancelled`；新建的资源照 ADR-040 处理。合并进已有文章的，抽取结束以前存入仍在进行，可以撤销：任务取消（运行中的写回整个回滚），文章保持原来的版本、状态与原件，策略已收紧，与抽取失败到底一样；合并带来的来源与用户修订号让它不进回收站（ADR-040，与 ADR-083 第 2 条合并进文档的一样）。抽取已经写下的版本留着，与重新抓取得到的版本一样（见代价）。

6. **服务器不信任客户端的 HTML。** 在受限的子进程里清洗（ADR-055）。脚本、样式、表单的控件（包括隐藏字段与写在 `value` 里的值）、事件属性、`iframe` 都不成块（ADR-056 的清洗不留它们；表单里的正文照 ADR-056 留着）。ADR-056 的清洗原来有三处漏洞，本条一并补上，抓到的网页（`extract` 入口）也一样：代码块在清洗以前先定下来（ADR-068），读代码的文字时跳过表单的控件（`textarea`、`select` 与它的选项、`datalist`、`button`、`input`，以及显示按输入算出的值的 `output`，抽取片审核 R5-01），控件里的值不进代码；按行读代码时（逐行的类名、`li`），是控件、在控件里或在页面不显示的元素里的行也不算（抽取片审核 R1-01）；代码也读不到页面不当文字显示的其他东西：框架、对象与媒体（`iframe`、`object`、`embed`、`video`、`audio`、`canvas` 等）的后备文字（专门写后备文字的 `noembed`、`noframes` 也是，抽取片审核 R3-05）、`noscript`、`svg`、对话框（清洗同样丢掉它们；抽取片审核 R2-02：代码先定下来、再整段换掉原来的元素，原来漏掉的这些文字清洗再也看不到）；导航（`nav`）是页面显示的文字，清洗把它当导航丢掉，代码里的照留（ADR-068：清洗不伸进代码）；类名是 KaTeX 的显示公式（`katex-display`）、本身要丢掉的元素（比如按钮）不当公式，照样丢掉（抽取片审核第 3 轮的跟进：原来先换成公式、再清洗，按钮里的公式进了正文）；KaTeX 的显示公式取它里面第一个清洗留着的公式，在要丢掉的子树（比如它里面的按钮）里的不算（抽取片审核 R4-02）；正文里的 `datalist` 与它的选项（以及 `select` 以外的 `option`、`optgroup`）同 `select` 一样不留，它们的候选值不进正文，前后的文字照留；公式保留网页自己的 MathML（ADR-057）时，只留 MathML 显示公式用的属性（白名单：MathML Core 与 MathML 3 的全部呈现属性，包括选哪一个式子显示的 `maction` 的 `actiontype`、`selection`，表格的 `columnwidth`，初等数学、换行与已弃用的字体、颜色属性，MathML 4 的 `intent`、`arg`，注释属性（抽取片审核 R3-04；`annotation` 的 `cd`、`name` 与 `mglyph` 的替代文字 `alt` 也在其中，抽取片审核 R5-04），如 `display`、`mathvariant`、`encoding`），别的不论名字都去掉：事件属性、`style`、带地址的属性（含 `macros`）、指向别的元素的属性（`id`、`xref`、`indenttarget`），以及公式里嵌的 HTML 的全部属性：白名单只对 MathML 的元素用，别的元素一个属性都不留（HTML 里与 MathML 同名的属性可能是地址，如表格的 `background`，抽取片审核 R4-01；`mtext`、`annotation-xml` 里图片的 `srcset` 等；抽取片审核 R2-08：原来按名字去掉事件属性、`style` 与 `href`、`xlink:href`、`src`、`altimg`、`definitionURL`，别的名字漏掉）；浏览器按 HTML 解析的地方（记号元素 `mi`、`mn`、`mo`、`ms`、`mtext` 里除 `mglyph`、`malignmark` 以外的，编码是 HTML 的 `annotation-xml` 里的，以及不是 MathML 的元素里的），名字与 MathML 的元素相同的也是 HTML，一个属性都不留（抽取片审核 R5-03）；那里的 `<math>` 又是公式，照 MathML 的元素留属性（抽取片审核 R6-02）。图片照文章的规则：只留地址，结构任务以后由图片任务取（ADR-070）。

7. 不新增接口、表、列、命令、枚举值、文案键。

**代价。**
- 捕获的识别靠请求的形状（`source_url` 加恰好一个 HTML 文件）：调用方带着来源地址存一个 HTML 文件，会被当成那一页的捕获，存成文章，而不是一篇笔记；要存成笔记的，写明 `hints.type_hint: document`（第 2 条）。
- 已经按网址保存的页面（比如登录墙回了一个很短的登录页，ADR-060 把它存成了网址）再捕获，不变成文章：docs/02 不许改类型。改这一条要先改 docs/02，记进 `tasks/IDEAS.md`。
- 合并进已有文章的捕获，撤销时不撤回已写下的版本；抽取以前撤销的，策略已收紧（原件与版本不动）。
- 合并进来的捕获在抽取写下版本以前，资源的原件还是原来的（或者还没有）。这期间刷新（`refreshResource` 的 `content`，ADR-063）重排的是资源现在的原件自己的抽取任务：载荷的 `artifact_id` 是资源的 `source_artifact_id`、不带 `merged` 的最新那个（抓到的网页的，或者新建那次捕获的）；合并进来的捕获的任务都不算，同样的字节再捕获（文件相同）的也不算：它排着的时候刷新原来的原件也照样排上，它也失败到底的，重排的仍是原来的。合并进来的抽取失败到底的，要再捕获一次。
- 同样的地址与字节再捕获，版本不变：它的来源（类别、捕获时间）是第一次写下它的那次的，这一次的只在它的存入与来源记录里（第 4 条）。
- 先由捕获新建、再在命令栏写下中文路径存同一页的，按写下的样子得出另一个身份，是另一个资源：ADR-044 的身份不把 IRI 与 URI 认作一个，捕获只在找已有的资源时两种写法都试（第 3 条）。
- 命令栏写下的链接，路径一部分是百分号编码、一部分是字符的（比如 `/articles/%E6%97%A5/中文`），身份照写下的样子；浏览器给的全是编码，它的 IRI 写法全是字符，两种都不是它，捕获另建一个资源。ADR-044 的别名只记一种写法，要认出这样的混写，得按可打开的地址另记别名，等以后改合同时再做。
- 捕获默认不外发：这类文章的摘要与标签只用内网或本机的模型。使用者可以逐条放宽。
- 用途不存：同样的字节以 `upload` 上传过以后再以 `capture` 上传，是同一个文件，第一次的文件名与类型照旧（ADR-083 第 1 条）。

**验收。**
- `uploadAsset`：`purpose=capture` 的 HTML 是 201，回答的 `purpose` 是 `capture`、类型是 `text/html`；PDF、纯文本、PNG 是 415，不写行；同样的字节先以纯文本上传过的也 415，对象存储里这个文件不见了的也不写回（`upload` 遇到抓取留下的 WARC 记录同样）；以纯文本上传过、已经删除的，照这次重新暂存为页面；`generated` 与别的值仍是 422，OpenAPI 的请求只收 `upload` 与 `capture`；同样的字节以 `upload` 与 `capture` 上传是同一个 id。
- `tests/security/test_capture.py` 与 `tests/security/test_capture_extract.py` 用真实 PostgreSQL、本机受控站点与真实子进程，覆盖下面几组。
- **新页面**：
  - 捕获一个服务器抓不到的页面（受控站点不带登录的请求回 403），用令牌（`ingest:write`）调接口：得到一篇文章，正文里有只在“登录后”可见的标记；
  - 来源的类别是 `extension`，捕获时间是文件收到的时间，生产者写明 `capture/`；
  - 资源 `local_only`，没有抓取任务，项与存入都结束；成员把文章的默认策略设为 `disabled` 的，资源是 `disabled`（写在资源上，以后放宽偏好也不变宽）；
  - 下载原件（`original_asset_id`）得到提交的字节。
- **合并进已有文章**：
  - 先用会话存这个链接，抓取受阻（`needs_action`、`FETCH_BLOCKED`）；再用新的幂等键捕获，工作区里这个规范化链接只有一个资源，它的当前版本有登录后的标记，`ai_policy` 是 `local_only`；
  - 第一次存入的项仍是 `needs_action`，有自己的回执；新的存入的项抽取以前是 `processing`，抽取以后是 `duplicate`；抽取以前资源的原件不变，抽取写下版本时换成捕获的文件；
  - 先在命令栏写下中文路径存了这一页（抓取受阻），扩展以百分号编码的 `source_url` 捕获：预览是 `existing`，合并进它，只有一个资源；
  - 成员把文章的默认策略设为 `disabled` 的，合并以后资源是 `disabled`，不是 `local_only`；
  - 只留链接（两个选项各一次）的捕获合并进已有原件的文章：原件与策略不变，没有它的抽取任务（所以版本与批注也不变），文件仍是暂存，项是 `duplicate`；已有文章是 `remote_allowed`、只留链接的捕获写明 `ai_policy: disabled` 的，原件与版本不变，策略照链接的合并收紧为 `disabled`；
  - 已有版本的文章（服务器抓到的是登录页）再捕获：新版本成为当前版本，批注随之迁移；
  - 合并进的不按网址保存：正文短也写版本。
- **形状与检查**：
  - `source_url` 不是一个 http(s) 链接的 422，什么都不写；没有主机、有空白的，端口超出范围、方括号没有闭合的也 422，预览同样；以 Markdown 链接存过的 `https://…/Yahoo!` 原样写进 `source_url` 捕获，合并进它（预览是 `existing`）；规范化以后相同的两个地址（跟踪参数不同）是同一个资源；文字里有 200 多个链接的捕获照收，它们不成项；
  - 两个文件、文件不是 HTML 的，或者写明 `type_hint: document` 的一个 HTML 文件，照 ADR-083 存成笔记（后者预览是文档、标题是文件名，没有抽取任务，转换出正文，下载的原件是提交的字节，来源记录的地址是 `source_url`）；
  - 预览里捕获项是 `new` 或 `existing`；
  - 地址末尾带编码的不间断空格、全角空格的捕获，不合并进不带它的那一页（预览 `new`，另建文章）；捕获的首个任务找身份期间，同一页的两种写法被另一次存入建成两个资源并提交的，捕获合并进 `source_url` 的身份的那个，只存入了中文路径的写法的，捕获另建文章，不合并进它（存入片审核 R7-01）；存下同一个链接与文件的存入与这一页的捕获同时处理，都在第一次尝试成功；没写 `client`、`source_kind` 是 `extension` 的捕获（新建、合并各一次），来源记录的捕获方式是 `extension`（存入片审核 R1-01、R1-03 至 R1-05）；有 `source_url`、带一个文本文件、文字里 200 个链接的请求，再带按行拆链接的命令或文件已被隔离，预览与存入都是项数的 422；同一页面再捕获时另一个事务锁着文章、写一个出自这个文件的版本，两边都不等对方，首个任务在第一次尝试成功（存入片审核 R2-01、R2-02）；检查期间名为 `page.html` 的已删除文件按文本重新上传，预览与存入都按先读到的查：网页的文件已删除，`body.asset_ids` 的 422，什么都不写（存入片审核 R4-02：原来写成项数的 422；先读到的已是重新上传的文本时，才按笔记先数项）（存入片审核 R3-01）；预览期间笔记的文本文件被删、又按网页重新上传，仍预览为一篇新文档，标题是文本的文件名（存入片审核 R4-01）；按中文路径存过的文章被捕获按 IRI 写法找到、等它的行期间，浏览器的地址另存成文章、前一篇改成网址：捕获合并进浏览器的地址的文章，排抽取任务，文件用上（存入片审核 R5-01、R6-03：锁以前就再查的，找不到后来的文章）；中文路径的文章 id 排在最后，捕获锁住它以后再查找到浏览器的地址的文章，同时存入两种写法的批量先锁住后者、再等前者：三次存入的首个任务都在第一次尝试成功（存入片审核 R6-01）；沿用一个受理过的捕获或笔记的幂等键，加上 `web` 命令再提交，422 `body.asset_ids`，不是 409（存入片审核 R6-02）；形如捕获、带按行拆链接的命令或选项的请求，网页与笔记都是文件的 422，什么都不写；
  - 文字里的链接不成项、#标签成为用户标签。
- **不可信的 HTML**：脚本、样式、表单控件的值与隐藏字段、事件属性里的标记都不在版本里，包括代码块里 `textarea`、`option` 的文字、正文段落里 `datalist` 的候选值（前后的文字照留）与公式 MathML 上的事件属性；抓到的网页与捕获用的是同一份清洗。
- **合并到别的类型**：网址、开源资源不改类型，不写版本。
- **两次捕获**：前一次的抽取任务晚到，不写；先受理的捕获的首个任务延后，后受理的那次先写下版本，先受理的随后合并、抽取，也不写，当前版本与原件仍是后一次的；从没有资源的地址先后捕获 A、B，A 的首个任务延后，B 新建文章、A 随后合并进来：A 的抽取先写的，B 的随后照样写，B 的先写的，A 不写，当前版本、原件与下载的原件都是 B 的，回执 A `duplicate`、B `succeeded`；再有 C 在 B 之后受理、与 A 同样的字节，在 A 之后抽取的，B 不写，当前版本是 A 的那一页；同样先捕获、链接在它之后保存、抓取新建了文章的，抓到的网页不算后受理的捕获：它先写的，捕获照样写，捕获先写的，它不写，当前版本与原件都是捕获的；同样的字节先新建了文章、再合并进来，合并的抽取先写了短正文，新建那次的抽取晚到也不写：仍是文章，当前版本与修订号不变，两张回执各自结束（`succeeded`、`duplicate`）；反过来新建那次先写的，也仍是文章、有可读的版本；合并的那次在新建那次读页面时写完的，新建那次在锁下再核对、不写；前一次合并的抽取任务晚到（后一次已写下版本、换了原件），不写，项仍是 `duplicate`；又捕获了一次以后，管理员取消前一次的抽取任务，前一次的回执显示 `cancelled`，撤销那次存入回 409；服务器抓到的网页，管理员取消它的抽取任务以后，捕获合并进来、写下版本换了原件：第一次的回执仍显示 `cancelled`，撤销它回 409；结构任务成功以后，同一个成员、另一个成员各再捕获一次同样的字节：当前版本仍是整理过的，没有新的结构任务，项是 `duplicate`；结构任务与图片任务都做了以后再捕获，当前版本仍是图片任务做的那个；别的内容成了当前版本以后再捕获，换回其中最新的派生版本；捕获 A 写下版本，B 抢先成为当前版本，A 的结构任务读到它不是当前版本、什么都没做就结束，再捕获 A：A 的版本成为当前版本，原来的结构任务之后排上一个，原来那个结束时排的图片任务还排着，它结束时不再排图片任务；原来的结构任务问过模型的，或者还排着的，不再排；它的调用都是 `failed` 的，照样排；原来的结构任务正在运行、还没读版本时再捕获 A，不再排，它读到 A、问一次；它已经读到 A 不是当前版本、还没结束时再捕获 A，它结束时在它之后排一个，问一次；A 有图片，原来的结构任务结束时排的图片任务（B 的结构任务结束时它还排着，不再排，只有这一个）在再捕获 A 以后、补排的结构任务以前运行，什么都不写，补排的结构任务读到 A、问模型，它结束时排的图片任务归档 A 的图片；结构任务失败、管理员原地重试，它结束时排的图片任务先运行、让出了写回（或者还在运行），结构任务再结束时在那个图片任务之后排一个，图片归档；结构任务结束以前 `refreshResource` 排下的图片任务还排着的，结构任务结束时不再排，只有它一个；第一个图片任务的去重键是 `images:<版本 id>:images/1:after:none`；先后捕获 A、B（都有图片），A 的结构任务读到 A 不是当前版本、结束时正要排图片任务，使用者这时为 B 刷新：刷新等资源的锁，看到 A 的图片任务还排着，回 409，只有这一个；先后捕获 A、B、换回 A，A 的结构任务读到 A、还没问（没有可问的模型，结束时不写回）时换回 B，刷新正要为 B 排图片任务：结构任务的结束等资源的锁，看到刷新排的，不再排，只有这一个；结构任务结束的事务开始以后、它排图片任务以前，刷新排下一个、被领取：它排在那个之后，按 `created_at` 是最新的，两个都结束、图片仍缺时再刷新，排一个新的，在它之后；刷新的事务开始以后、它找图片任务以前，结构任务结束时排下一个、结束：刷新排的在那个之后，同样是最新的（这两种都核对后一个的 `created_at` 严格晚于前一个，不靠 id 的先后）；同一个会话里刷新缺图的文章（已经锁了资源、还没取会话的行）、同时撤销合并进它、还在等抽取的另一次捕获：撤销等刷新，两个请求都正常结束（202、200），文章还在，合并的项撤销；A 的第一个结构任务调用都失败、再捕获补排的第二个结束以后，管理员原地重试第一个：B、A 再各捕获一次，不再排，图片任务让出写回，第一个读到 A、问一次，它问过以后再这样捕获也不再排，图片随后归档；结构任务以前的尝试问过（调用 `unknown`）、这次读到 A 不是当前版本、结束以前 A 又成为当前版本的，不再排，不再问；两次捕获，前一次的写回在等资源的锁时后一次的任务成功结束，前一次取到锁以后不写；同样的地址与字节从两个入口（`api`、`extension`）捕获，只有一个版本，来源是第一次的，第二次的类别在它自己的存入与来源记录里；同样的字节从两个地址（规范化以后相同）捕获，是两个版本，各自按自己的地址补全相对链接；新建以后、抽取以前合并进另一个文件的捕获，那次撤销了或者抽取失败到底：新建那次照常写，文章有正文，原件是它的文件；后一次捕获合并进另一篇文章、先写了，不算取代这一篇的；之后才抓到的网页先写、捕获的随后写，当前版本是捕获的，原件是它的文件；服务器抓到很短的登录页、还没抽取时捕获合并进来，那次的抽取先写：仍是文章，短正文是版本，捕获的随后写，两张回执`succeeded`、`duplicate`；先后捕获 A、B，用 `activateContentVersion` 换回 A 的版本：原件随之是 A 的文件，下载的原件是 A；再捕获 A：什么都不改，修订号照旧；换回没有原件的版本，原件照旧；服务器抓到的网页读不出来（资源失败），合并进来的捕获还排着或者也失败到底，刷新重排的是抓到的网页的抽取任务；第一次捕获读不出来、同样的字节又捕获一次（排着或者也失败到底），刷新重排的是第一次的抽取任务。
- **抽取片的代码审核第 1 轮**：同一秒收到的两个文件、清洗出的正文相同，由后一页派生的图片版本是当前版本时再捕获前一页：前一页的版本成为当前版本，下载的原件是前一页的字节；之后受理、新建文章的捕获读页面期间文章被编辑，它什么都不写，先受理、合并进来的那次随后照样写；同样的字节先受理、合并进来又撤销，后受理的那次读页面期间文章被编辑，它不写；合并进来的捕获因原件失败，之后受理的捕获以同样的字节与地址写下了版本，管理员重试前一次：项 `duplicate`、存入 `completed`，版本与修订号不变；缺图的两个版本，两次刷新之间换了当前版本：只排一个图片任务；结构任务读到版本不是当前版本、结束以前用户手动换回它，而它已有派生版本：不再排；先受理的捕获带跟踪参数、后受理的不带并建了文章：页面标题换掉建文章的那个链接，用户改过的标题照留；按行读的代码里，控件与页面不显示的行不算（抽取片审核 R1-01 至 R1-07）。
- **抽取片的代码审核第 2 轮**：代码块里 `iframe`、`noscript`、`object`、媒体、`svg`、对话框里的文字，不论整段读还是按行读，都不进代码（`nav` 里的照留）；公式里图片的 `srcset` 等地址不在 MathML 里；换回 A 的版本与再捕获 A 同时处理，都成功、首个任务在第一次尝试成功；管理员原地重试的结构任务与在它之后排下的同时排着，模型只被问一次；较早的图片任务还在运行、后排的已结束、仍缺图时刷新 409，不排；刷新等锁期间会话被撤销、资源被删，401；结构任务真的问过模型（把一段改成标题）、图片任务真的取了图以后，别的内容成为当前版本，再捕获同样的字节：图片任务的版本重新成为当前版本，内容哈希是它的正文的，下载的原件是这一页的字节，不写版本、不排任务。
- **抽取片的代码审核第 3 轮**：同一个会话里再上传正在抽取写回的页面、同时刷新这篇文章，三者都成功，抽取任务第一次尝试就成功；图片任务的写回在结构任务的写回之前开始、读到结构任务的版本，别的内容成为当前版本以后再捕获同样的字节，图片任务的版本重新成为当前版本；合并进来的捕获在抽取以前或读页面期间文章进了回收站（只设了 `deleted_at` 或只设了 `library_state` 的都算；抽取以前就删了的，页面不读，抽取片审核 R4-04），原件、版本、修订号与任务都不变，项是 `duplicate`；`maction` 的 `actiontype`、`selection` 与 `mtable` 的 `columnwidth` 照留；`noembed`、`noframes` 里的文字不进代码与正文；类名是 `katex-display` 的按钮连同里面的公式丢掉。
- **抽取片的代码审核第 4 轮**：公式里 `annotation-xml` 的 HTML 表格的 `background` 不留，MathML 的 `mstyle` 的 `background` 照留；KaTeX 的显示公式里先是按钮里的公式、后是显示的公式，正文只有后一个；同一个会话里换回第一页的版本、同时再上传第一页，两个都成功，原件是第一页的文件。
- **抽取片的代码审核第 5 轮**：正文与代码里 `output` 显示的值都不留，前后的文字照留；同一个会话里三次上传同样的新字节，都是 201、同一个文件；公式里 `mtext` 中、编码是 HTML 的 `annotation-xml` 中与其中 HTML 表格里名为 `mstyle` 的元素一个属性都不留，公式主体里的 `mstyle` 照留 `background`；`mglyph` 的 `alt` 与 `annotation` 的 `cd`、`name` 照留，它们的 `src` 不留。
- **抽取片的代码审核第 6 轮**：文章先后有 A、B 两页（B 当前），C 先受理、首个任务延后，A 的字节再捕获、合并进来，抽取以前文章进了回收站：它的任务 `resource_deleted` 失败到底、项 `duplicate`；C 随后合并、抽取，C 的版本成为当前版本、原件是 C 的文件；`mtext` 与编码是 HTML 的 `annotation-xml` 里的 HTML 中再写的 `<math>` 照留 `mathvariant`，外面的 HTML 不留属性；结构任务的第一个过了保留期被清掉、排在它之后的还没运行时，图片任务不写，再换回这个版本也不再排结构任务。
- **抽取片的代码审核第 7 轮**：合并进回收站里的文章、任务以 `resource_deleted` 失败的捕获，文章放回书库、原件被隔离以后管理员重试它的任务：任务以 `original_unavailable` 失败到底，项 `failed`（`ITEM_FAILED`），存入 `failed`；段落里的公式（没有 `display="block"`）里的 HTML 有图片或表格的，公式仍在段落里，是段落的一个 `math` 标记，段落不被拆开（ADR-057）。
- **抽取片的代码审核第 8 轮**：实现清理任务行的定时任务时，捕获的抽取任务与它们的存入、项照第 4 条不清理：先受理的捕获失败、后受理的写下当前版本，过了保留期再重试前者，当前版本、原件与修订号仍是后者的；服务器抓到的短页面还没抽取、合并进来的捕获失败到底，过了保留期再抽取，资源仍是文章、有正文版本。用例随那个任务写。
- **原件在读完以后被隔离**：新建的资源 `failed`、合并进的文章保持原来的当前版本，都没有新版本、没有结构任务；新建的项 `succeeded`，合并的项 `failed`（`ITEM_FAILED`）；原件恢复以后管理员重试那个任务，写下版本，项 `duplicate`，存入 `completed`。先用会话存这个链接（抓取受阻），再捕获一个读不出来的页面：那一项 `failed`，这次存入 `failed`，第一次的回执仍是 `needs_action`，文章没有正文；合并进已有原件或版本的文章、读不出来的，也是 `failed`。
- **撤销**：撤销捕获的存入，取消它的抽取任务；合并进已有文章的捕获，抽取排队时与运行时撤销都是 200，项 `cancelled`，迟到的写回不写，文章的版本与状态、原来那次的回执都不变。
- **变更测试**：去掉上面每一条规则，都有测试失败。

**影响的文件。** `docs/26_ADR.md`、`contracts/openapi.yaml` 与生成的 `contracts/openapi.json`（`uploadAsset` 的 `purpose` 与 `Asset.purpose` 是 `upload`、`capture`，`IngestionRequest.source_url` 的说明）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`；`backend/app/api/uploads.py`、`backend/app/storage.py`、`backend/app/api/schemas.py`（`Asset.purpose`）、`backend/app/uploads.py`、`backend/app/api/ingestions.py`（撤销在取会话的行以前锁可能放进回收站的资源）、`backend/app/pipeline.py`、`backend/app/extracting.py`、`backend/app/content/child.py`、`backend/app/content/code.py`、`backend/app/content/extract.py`；`tests/security/test_capture.py`（新）、`tests/security/test_capture_extract.py`（新）、`tests/security/test_uploads_api.py` 与 `tests/security/test_save_files.py` 的有关用例；`tasks/IDEAS.md`；`docs/06_DATABASE.md` 第 8 节（GC 活引用里捕获项的 `asset_id`）；`backend/app/links.py`（IRI 写法）；`backend/app/api/resources.py`（刷新按资源现在的原件找抽取任务；刷新图片先取资源的共享锁，去重键与先后同结构任务的结束）、`backend/app/jobs.py`（`enqueue` 的 `later_than`：排在一个任务之后的，`created_at` 晚于它）；`backend/app/api/versions.py`（换回版本时换原件）；`backend/app/structuring.py`、`backend/app/imaging.py`（同样的内容重新成为当前版本时补排的结构任务与它的图片任务；结构任务没结束时图片任务不写，结构任务结束时照 `refreshResource` 的排法与去重键排图片任务）、`tests/security/test_images_job.py`（第一个图片任务的去重键）。
