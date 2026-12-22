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

**验收。** `tests/security/test_fetch.py` 用本机受控站点（按原始字节回复）验收：正常抓取与请求头（按第 3 条写出的字面值核对 User-Agent 与 `Connection: close`）；路径与查询的转义；多成员 gzip；重定向 5 次成功、第 6 次失败且只发出 6 个请求；重定向到未列出的地址、带凭据、换算后的回环、别的端口都拒绝，被重定向的站点收到零次，列出后收到一次（阳性对照）；Location 里的制表符、反斜杠（含藏在会随点段去掉的路径段里的，`/\t/../ab`）、不配对的方括号与 localhost 在补全之前拒绝，不发下一跳、不解析，普通的重定向到同一站点能抓到；第 2 条的每种写法（含 localhost 与孤立代理项）都在解析与发出任何请求之前拒绝，同一站点用普通写法能抓到；私网与回环地址、多个解析结果里有一个不允许都拒绝；链路本地地址（169.254.169.254）列进测试名单也拒绝、不连接（对照：名单里别的地址照常连接）；同端口、不同地址的两个站点，抓取器只到 `fetch_test_allow` 里的、模型出口只到 `egress_test_allow` 里的，各有阳性对照；解析一次、连接绑定校验过的地址（换绑的第二个地址收到零次）；重定向到同一个名称时重新解析，第二次解析换到名单之外的地址即拒绝，两个地址都收不到第二跳（对照：不换绑时跟到第二个路径）；公网地址在默认配置下走到连接、别的端口不走到；各种上限与截断（含解压炸弹、超大分块、分块中途截断、没有一个 gzip 成员、超过 4300 位的长度），分帧有歧义或不合语法的回复（大小行写成 0x5、+5、5_0，扩展只有分号或引号不闭合，数据后面不是 CRLF，没有冒号的头部行、孤立的 CR 或续行藏住了长度，尾部字段不合语法、超过 100 行或没有结束）失败，一致的重复长度（含前导零）、带扩展（含带引号与空白的）的分块、前导零超过 8 位的大小行、尾部字段、空的 gzip 成员、204、multipart 与 message/rfc822 的正文能取到；重定向回复的长度冲突、Transfer-Encoding 与 Content-Length 并存、编码不只是 chunked、正文截断（按长度或在分块中途）、尾部字段不合语法都失败，下一跳收到零次，完整的重定向照常跟随（对照）；相对的 Location 按 RFC 3986 补全（保留空的路径段、沿用片段，Location 自己的片段优先；只改查询或片段时路径原样，含点段），补全函数逐条通过 RFC 3986 第 5.4 节的 42 个例子；显式的空查询原样发出，与没有查询的地址到不同的路由（直接抓取与重定向都是）；HTTP/1.0 与 HTTP/1.2 的回复、HTTP/1.0 的 204 与临时回复带 Transfer-Encoding，HTTP/1.1 的 204 与临时回复里 Transfer-Encoding 与 Content-Length 并存、两个不同的长度、编码不是 chunked、长度不是数字，200 回复里两个都写 chunked 的 Transfer-Encoding 字段（三种回复共用同一个分帧检查），临时回复在结束空行之前断开（截断，不是连接失败），状态码 `0200`、`+200`、`0103`、`20`、`abc`、`099`、临时回复的 `10`、没有 HTTP 版本或版本是 `HTTP/2.0` 的状态行、连行尾超过 64 KiB 的状态行（恰好 65537 字节的，或没有行尾的；恰好 65536 字节的能取到），重定向的 `0302`、`30`、`3o2`（下一跳收到零次；没有原因短语的 `302` 照常跟随），大小行在 CRLF 前有空白而没有扩展，都失败；空的 Location 重新请求当前地址（查询保留、片段沿用），一直为空时以重定向过多结束，没有或有两个 Location 仍是坏重定向；去点段与大小行一样按同一台机器上的耗时比验证线性；HTTP/1.0 带长度的回复能取到；连续 200 个各 50 行的临时回复之后的 200 能取到，读取中留着的行从不超过一个头部块，临时回复的头部不合语法即失败；大小行的匹配时间随行长线性增长（同一台机器上 4 倍长的行不到 8 倍时间，平方增长约 16 倍）；恰好 10 MiB 的正文能取到；超出上限一个字节（直接发送或解压出来）而对方不关连接时立刻以超限结束；经 TLS 没有长度的正文只关 TCP 时算截断、以 close_notify 结束时能取到；1xx 跳过；逐字节拖延的回复在总时限结束；每跳都短于时限、合计超过时限的重定向链在同一个时限结束；TLS 按名称验证；状态行在连接结束处截断（含截在状态码中间）是 `incomplete_reply`，一个字节都没有是 `connection_failed`；参数读不了（RFC 2231 续段编号超过 4300 位、字符集名里的 `%00`）时 text/html 与 multipart/related 都是 `bad_framing`，同时截断的是 `incomplete_reply`，临时回复里同样的 Content-Type 不影响结果、参数可读时照常取到字符集（对照）；404 的头部在连接结束处截断也是 `incomplete_reply`；两种分帧字段都出现以后，后面的字段不再读；一百行各 64 KiB 的长度字段查完，内存峰值不到 16 MiB（原来约 90 MiB）。变更测试：去掉第 2 至 4 条的每一项检查，都有测试失败。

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

1. **哪些项抓取，项与存入的状态。** 存入任务为一项新建文章（类型 article、有链接、不是生成内容）时，在这一项的保存点里排一个 `fetch` 任务；请求只要网址（`options.fetch_content` 是 `false`，或 `options.archive_policy` 是 `link_only`，R039）时不排，即使 `type_hint` 说是文章；链接按 `url_kind.json` 是视频网站的播放页时也不排，即使请求把它说成文章（命令栏的 `/网页` 带 `type_hint: article`）：D09 的视频只存链接、标题、简介。是不是播放页只看主机与路径（`url_kind.json` 的视频规则）：分类先把链接里任何地方的 `git@主机:路径`（查询、片段里的也算）认作仓库，但请求的仍是那个播放页，所以这里不照分类的结果。载荷是 `resource_id` 与 `item_id`（只放引用），任务行也带 `ingestion_id` 与 `item_id`，去重键 `fetch:<item_id>:<这一项的链接原文的 SHA-256>:<抓取版本>`（docs/09 第 3 节：阶段、项、输入哈希、管线版本），至多 3 次。这一项留在 `processing`，由抓取任务结束它。合并进已有资源的项（T011）不抓取，照旧是 `duplicate`；别的类型不抓取（仓库归 T060，网址归 T039，视频按 D09 只存元数据）。存入的状态按各项计算：还有 `queued`、`processing` 的项时是 `processing`；否则全部 `succeeded` 或 `duplicate` 时 `completed`，全部 `failed` 时 `failed`，其余（含 `needs_action`）`partial`。资源在抓取期间与抓到以后都是 `partial`：正文版本由 T007 建。
2. **一次尝试。** 先读资源：已删除、已有原件、不再是文章，或存入已撤销时不抓取，这一项结束为 `succeeded`（资源是这次存入建的，链接在）。否则先在自己的短事务里把本月（UTC 的月份，与模型用量的 `COUNT_TOKENS` 相同，不随会话时区）的 `usage_counters`（`fetch_requests`）加一，失败与重试的尝试也算，记在发出请求之前、不随结果回滚；计数可能要等别的事务，所以同一事务在计数之后锁存入记录（管理员重试的抓取在这里把项与资源改回，见第 4 条），再锁任务行，然后用另一条语句确认任务仍持有自己的租约：与 worker 的写回相同，锁与确认分开，等锁期间租约过期也能发现；任务行在改项与资源之后才锁，等它们的锁时不挡心跳续租。撤销已经在这期间提交、或租约已经过期时整个事务回滚，不计数、不发请求；worker 已经发现租约丢失时也不发。每一个请求（第一个，与每一次重定向的）写出以前，在连接建好以后再取任务行（`FOR SHARE`）、用另一条语句确认租约，持有到请求写出为止：撤销在这以前提交的，这一跳不发、任务放下；撤销在这期间来的，等这一个请求写出（它已经拦不住），以后的跳都不发。worker 按自己的时钟已经认定租约丢失的（心跳没能续上，数据库里的租约可能还在），以后的跳也不发、任务放下；抓取结束时（不论抓到、失败还是视频）worker 已经认定租约丢失的，什么都不写回，任务与项留给持有租约的一方或回收；写回开始以前、提交以前（在任务行锁下，与租约的确认一起）worker 再各看一次，写回期间（比如等行锁时）认定的，整个写回回滚。后两次在 worker 里，对所有任务都一样：心跳已经放弃的租约不写回任何结果；处理器自己的新连接发现数据库角色能绕过行级安全时，worker 照样停下，不论租约与步骤时限这时怎样。等任务行的时间算在总时限里：锁等待的上限是总时限剩下的部分（`lock_timeout`），等不到就按 `timed_out` 结束这次抓取（撤销拿着任务行、在等资源锁时，worker 不会被拖过总时限）；取连接以前总时限已经用完的，也按 `timed_out` 结束，不再取连接。取连接本身不在总时限里：新建的连接建连至多等 worker 的连接超时（5 秒），建好以后查一次角色（`db._refuse_privileged_role`）；池里的连接取出时先确认它还活着（`pool_pre_ping`）。数据库停止应答时，这次查角色与这次确认都没有自己的上限，与 worker 别的数据库调用一样，由看门狗在步骤时限加两次连接超时以后结束 worker 进程（`worker.py` 的模块说明）。租约到期以后，还有次数的任务回到队列（`jobs.REAP`）；第 3 次尝试这样中断的任务回收时 `failed`（`lease_expired`），项 `needs_action`。连不上数据库是 worker 的故障、不是站点的，按处理器出错（`handler_error`）重试。然后按 ADR-047、ADR-049 抓这一项的链接原文（`ingestion_items.input_url`），不是资源的 `original_url`：后者为浏览器改写过（全角数字成了 ASCII，反斜杠转义了，空查询的“?”去掉了），抓取器要按写下的样子判断地址（ADR-047 第 2 条）。请求带 `Accept: text/html,application/xhtml+xml;q=0.9,*/*;q=0.8`，总时限 30 秒（任务租约 90 秒，心跳照常续）。
3. **原件的格式。** 抓到的回复存成一条 WARC 1.1 的 `resource` 记录（ISO 28500:2017；IIPC 公开的同一文本说这种记录可以是“协议信息已经丢弃的网络取回结果”），经 ADR-048 的存储存为一个原件，媒体类型 `application/warc`，资源的 `source_artifact_id` 指向它。记录是 `WARC/1.1` 一行，再依次是 `WARC-Type: resource`、`WARC-Record-ID`（随机 UUID 的 URN，放在尖括号里）、`WARC-Date`（开始抓取的 UTC 时刻，到秒，`YYYY-MM-DDThh:mm:ssZ`）、`WARC-Target-URI`（跟随重定向以后最后一次请求的地址，按抓取器发出时的写法：主机是 ASCII 形式，IPv6 地址加方括号，默认端口省略，路径与查询按请求行的转义，不含片段）、`Content-Type`（最终回复的媒体类型，有字符集时加 `; charset=<字符集>`：名称是 token 的照写，否则写成带引号的字符串，引号与反斜杠前加反斜杠（RFC 9110 第 5.6.6 节），含 ASCII 可见字符与空格以外的字符时不写；没有合法类型时 `application/octet-stream`）、`Content-Length`（正文字节数），各以 CRLF 结束，然后一个空行、正文（传输编码与内容编码都已去掉的字节）、两个 CRLF。正文怎样解码、相对地址以什么为基准，由 T007 按 HTML 规范从这条记录读。请求的原始链接是这一项的 `input_url`（资源另有 `original_url`），抓取的状态码总是 2xx，不另存。
4. **结果与原因码。**
   - 取到：原件存入、`source_artifact_id` 写上、这一项 `succeeded`，与任务成功在同一个事务里。
   - 是视频：最终的 2xx 回复的媒体类型以 `video/` 开头时不读正文（D09：视频不下载），不存原件，这一项像不抓取时一样结束为 `succeeded`，任务成功。重定向到视频的同样处理；重定向到视频网站的播放页（`url_kind.json` 的视频规则，只看主机与路径，同第 1 条；如短链接指向的）时不跟随：地址补全、通过语法检查以后，在解析它的主机名以前就按视频结束（不查名字、不连接、不请求；名字解析不到也不会变成重试或受阻），同样处理。
   - 暂时的失败：`connection_failed`、`timed_out`、`incomplete_reply`、`unresolvable`（解析失败分不清域名不存在与解析服务暂时不可用），以及状态码 408、425、429、500、502、503、504。还有次数时等候重试：任务的退避（30 秒起倍增）乘以 1 到 1.5 之间的随机数（docs/09 第 3 节的“指数退避+抖动”）；429 与 503 带合法的 Retry-After 时至少等到它说的时刻，至多一小时。Retry-After 是秒数（前导零照常）或 HTTP 日期的三种写法之一，都按 GMT（RFC 9110 第 5.6.7 节，asctime 写法不写时区），严格按那一节的语法：名称的大小写、位数、只用 ASCII 数字、写明 `GMT`，别的写法（如邮件日期的时区偏移）不算，不存在的日子也不算；两位数的年份取不超过此刻 50 年以后的最近一个，秒可以是闰秒的 60（9999 年 12 月 31 日最后一分钟的闰秒取能表示的最后一刻，等候照样至多一小时）。第 3 次仍是暂时失败时按下一条结束。
   - 其余：`Refused` 的全部原因，别的状态码（401、403、404、410 等），`certificate_invalid`、`too_large`、`bad_framing`、`bad_encoding`、`unsupported_encoding`、`bad_redirect`、`too_many_redirects`，以及次数用完。任务进入 `blocked`，错误码是抓取的原因码（`http_status` 写成 `http_<状态码>`），给技术使用者看（`getJob`、管理员的任务列表）；这一项 `needs_action`，错误码 `FETCH_BLOCKED`（`getIngestion` 的警告里）；资源 `needs_action`。链接、原始输入与资源都留着。
   - 抓到了却存不下（原件存储不可用）或处理本身出错：照任务的退避重试；3 次都这样时任务 `failed`（`handler_error`，T019 的失败处理），这一项与资源照上一条（`FETCH_BLOCKED`、`needs_action`），存入不会停在 `processing`。
   - 管理员的操作（`admin_job_action`，合同不变）：重试一个 `failed` 的抓取任务时，`getIngestion` 立刻把这一项显示为 `processing`（不再带 `FETCH_BLOCKED`），存入随之；worker 领到它时在计数的事务里把项、资源与存入改回抓取开始时的样子（存入已撤销的不改），结果照上面写回。取消一个还没有结束的抓取任务时，没有处理器再结束这一项，`getIngestion` 把它显示为 `cancelled`，存入按各项显示的状态计算（与 T001 对首个任务的做法相同：显示跟随任务，记录由以后的清理补写）；重试以后、worker 改回这一项以前又取消的，这一项同样显示为 `cancelled`：重试清掉任务的错误码；worker 领到以后、改回这一项以前就失败了的，错误码不是处理器给的（处理器出错是 worker 记的 `handler_error`，丢了租约是回收记的 `lease_expired`）；取消不动错误码。受阻以后才被取消的任务带着受阻的原因码（抓取的原因码，不是这两种），它的项照记录显示“需要处理”。重试的抓取到时已经没有可抓的（资源已删除、已有原件、不再是文章）时，同样先把项与资源改回，再按第 2 条结束为 `succeeded`，警告去掉。
5. **撤销**（ADR-040 第 1 条的 M2 部分）。存入还有项在抓取时（`getIngestion` 是 `processing`，含上一条管理员重试的抓取）可以撤销：存入与它没有结束的任务（含 `blocked`）改为 `cancelled`，运行中的任务的租约清掉，它迟到的写回整个回滚；还在 `queued`、`processing` 的项，以及抓取任务又排上的项，改为 `cancelled`。调用方有 `resource:delete` 时，这次存入新建的资源（各项建的，不论那一项的状态；合并进已有资源的除外）先按资源号的顺序锁住，再用另一条语句判断：只有这次存入一个来源、使用者没有改过（`user_revision` 是 1 加上这次存入自己合并进它的项数：同一次存入里写了两遍的链接，后一项合并进前一项建的资源，`user_revision` 加一）、没有标注、也没有这次存入以外的资源指向它（关系的目标是它，如另一次存入的生成文章按 ADR-039 引用它的 `derived_from`）、没有别的还没建文的存入在生成内容里引用它（`generated_content.source_resource_ids`：那次存入已回 202、它的文章还没建、关系还没有；建成以后才有关系，由上一项判断；撤销与建文谁先谁后结果相同。还没建文指存入是 `accepted`、`processing`，或 `failed`（重试还可能建成）；已撤销的不算，是否撤销按 `getIngestion` 显示的算，管理员撤销了它的首个任务、存入自己还没跟上的也算撤销。引用的资源号每次撤销只取一次，不按资源逐个重取）的，移到回收站（`library_state` 为 `deleted`、`deleted_at` 为撤销的时刻，与使用者删除一样可以恢复），别的保留；判断在锁住以后，撤销开始以后才提交的来源与标注也看得到。给已有资源加来源的写入（合并，`pipeline._merge`）先锁资源行；以后加标注的写入也要先锁资源行。锁住这些资源以后再核对一次调用方的凭据（等资源锁期间令牌到期、被撤销，或用户、工作区被停用的，回 401，什么都不改，与等存入、任务的锁时相同）。调用方只有 `ingest:write` 时都保留。已经结束的项（`succeeded`、`duplicate`、`needs_action`、`failed`）保留各自的状态。各项按撤销时回执显示的样子结束：显示与记录不同的（管理员又排上、或又取消了它的抓取任务，第 4 条），改为 `cancelled`；撤销了的存入，`getIngestion` 按记录显示各项，以后管理员对它的任务做什么（重试、取消、worker 领到）都不改变回执。撤销以前已经失败、撤销保留了的标签建议任务（`intent`），管理员重试以后读到存入已撤销就结束，不调用模型、不写标签；标签的写回在存入的行锁下也核对，已撤销的不写。抓取期间别的阶段写这次存入的资源时也先锁存入记录：抓取的写回、标签建议的写回（`app.ai.suggest`）都是存入、任务、项、资源的顺序，与撤销相同，不会互等成环。
6. **不在本片。** `needs_action` 的项在回执上照现有的“需要处理”显示；`FETCH_BLOCKED` 的文案与补救（“重试”“只留链接”“用扩展收藏”）由界面那一片按那时的决定做，那一片也定“重试”经哪个接口，并让回执页的跟进（`frontend/apps/web/src/ingest.ts` 读回执至多十分钟）覆盖抓取重试的等候（至多一小时）。`getAsset`、`getContent`（R006 的接口）、图片本地化与改写引用、J09 的端到端验收在后面的分片。
7. **测试不连公网。** 抓取器与抓取任务的测试只连本机受控站点（`fetch_test_allow`），名称只解析测试登记的，worker 只领本测试工作区的任务（别的测试留下的抓取任务不会被真的抓取器领到）。别的测试（存入、撤销、标签建议）与端到端测试的 worker 照样排抓取任务、照样处理，抓取由测试里的替身代替：`tests/conftest.py` 的 `page_double` 对抓取器在发请求之前就拒绝的地址照样拒绝（写法；直接写成 IP 的地址不是公网地址、也不在测试登记里），名称当作公网站点、不解析，别的链接都给同一个固定网页，不发请求；原件存在测试自己的目录里。替身只在测试代码里；产品代码只多一个参数（`fetching.handler` 的 `fake`），worker 进程（`cli.py`）不设它。

**代价。** 原件是 WARC 记录而不是网页本身：同一个网页再抓一次是另一条记录（时刻与记录号不同），不与上一次共用一份；读原件的一方要先跳过记录头（T007 与以后下载原件的接口）。抓取的计数在发出请求之前记，请求没发出去（连不上代理）也算一次。解析失败一律当暂时失败，打错的域名要等 3 次（约 1.5 分钟）才进入 `FETCH_BLOCKED`。视频只按回复的媒体类型认出：没有标成 `video/` 的视频仍当网页存下（受 10 MiB 的上限）。存入要等抓取结束才算完成，回执上的文章项在抓取期间是“处理中”。撤销把资源移到回收站要靠以后的回收站（T031）才能在界面里恢复。管理员取消抓取任务以后，存入与项的记录停在 `processing`，回执与撤销按任务的状态显示与判断，记录由以后清理任务行的任务补写（与首个任务被管理员取消时一样）；回执每读一次多按去重键查一次每一项的抓取任务。每个请求（含每次重定向）写出以前多一个短事务取任务行，撤销最多等一个请求写出；等任务行超过总时限剩下的时间按超时重试；数据库要重连或停止应答时，那一跳取连接的等待可能让这次抓取超出总时限：重连至多 5 秒；停止应答时一直等到看门狗结束 worker 进程。视频网站的播放页即使说成网页、链接里带着 `git@` 地址也不存原件（这样的链接没有类型提示时仍按分类存成仓库，归分类的规则）。撤销了的存入，回执停在撤销时的样子：管理员此后重试它的任务、worker 写下的结果都不再显示在回执上（任务本身照常在管理员的任务列表里）。

**验收。** `tests/security/test_fetch_job.py` 用真实 PostgreSQL 与本机受控站点（ADR-047 的测试端点）验收：存入一篇文章链接，项在抓取以前是 `processing`、存入是 `processing`，抓取任务处理以后原件是一条 WARC 记录（逐个字段核对记录头，正文与站点发出的字节一致，最终地址是重定向以后的），资源的 `source_artifact_id` 指向它、资源仍是 `partial`，项 `succeeded`，存入 `completed`，`fetch_requests` 加一；仓库、网址、视频、笔记与合并进已有资源的项不排抓取任务；同一项不重复排，去重键按合同的写法独立算出；只要网址的两种请求不排抓取；每一种暂时失败（408、425、429、500、502、503、504，连不上、超时、解析不到、回复不完整；Retry-After 的秒数、前导零、过大的数、两个字段、日期的两种写法）重试的等候时刻，等候在退避的 1 到 1.5 倍之间，暂时失败到第 3 次时使任务 `blocked`，每一种别的失败（401、403、404、410，分帧错误、不支持与写坏的压缩、太大、没有 `Location` 的重定向、重定向太多次、不许的地址、不受信任的证书）都使任务第一次就 `blocked`、错误码是原因码、项 `needs_action` 带 `FETCH_BLOCKED`、资源 `needs_action`、存入 `partial`，不存原件；两项中一项抓到、一项受阻时存入 `partial`；资源在抓取之前被删除、不再是文章、已有原件时不发请求；原件存不下时重试，3 次以后任务 `failed`、项 `FETCH_BLOCKED`；管理员重试失败的抓取任务以后回执立刻显示处理中，抓到以后项 `succeeded`、警告去掉、存入 `completed`，这时撤销会撤销这一项；管理员取消抓取任务以后回执显示这一项 `cancelled`、存入结束，撤销回 409；带方括号的重定向地址，记录里的地址与站点收到的请求一致；带空查询的链接按写下的样子请求，原件是那个地址的；全角数字的 IPv4 与带反斜杠的链接按写下的样子拒绝（`obfuscated_address`、`bad_url`），不发请求；视频（直接的、重定向到的、正文完整的短视频）不读正文、不存原件、项 `succeeded`；Retry-After 是两位数年份的 RFC 850 日期、是邮件日期时的等候，HTTP 日期另有单元测试（`tests/unit/test_http_date.py`）；管理员重试以后又取消、worker 领到以前，回执显示 `cancelled`、撤销回 409；重试以后没有可抓的，不计数、不发请求，项 `succeeded`、警告去掉；撤销等资源锁期间提交的来源使资源留下；等任务行期间租约过期，不计数、不发请求；改回项与资源时等别人的锁，不挡心跳续租；替身拒绝非公网的 IP（`tests/unit/test_test_support.py`）；计数等待期间撤销提交，不计数、不发请求；撤销与标签建议的写回两种先后顺序都不互等成环；撤销等资源锁期间令牌到期或工作区停用，回 401、什么都不改；计数之后、请求写出之前提交的撤销，不发请求；第一站把重定向压到撤销回了 200 以后，第二站收不到请求；撤销保留了失败的标签建议任务，管理员重试以后不调用模型、不写标签（`tests/security/test_intent_job.py`）；两篇文章一篇抓取失败、一篇还在抓取时撤销，管理员此后重试、取消它的任务或 worker 领到它，回执都不变，撤销以前管理员又排上又取消的，撤销把它记为 `cancelled`；计数的月份在非 UTC 的会话里按 UTC 的月界；9999 年最后一分钟的闰秒作 Retry-After，等一小时、原因码 `http_503`；抓取期间撤销：抓取的写回被回滚、项 `cancelled`、调用方有 `resource:delete` 时这次存入建的资源（含已经结束的项建的）都进回收站，只有 `ingest:write` 时留下，另有来源（`user_revision` 仍是 1）、使用者改过、有标注、被另一次存入的生成文章引用、只有别的资源指向它（没有存入引用它）的资源留下；撤销以后迟到的结果不写原件；视频网站的播放页带 `type_hint: article` 不排抓取；字符集的名称不是 token 时记录里带引号；管理员重试以后 worker 领到、改回项以前丢了租约、回收以后管理员取消，回执显示 `cancelled`；同一次存入写了两遍的链接，撤销把它的资源移到回收站，使用者另外改过的留下；生成文章的存入已回 202、文章还没建时撤销被它引用的资源的存入，资源留下，文章建成以后引用它；同一次存入建的三个资源，另一次存入的一篇文章引用其中两个时，只留下这两个；引用它的存入首个任务失败、重试以后还没建文时，或撤销以后才重试时，资源同样留下，重试建成的文章引用它；引用它的存入先被撤销（使用者撤销，含它的任务记录以后被清掉的；或管理员撤销了它的首个任务，含重试以后的）时，资源照常移到回收站；撤销拿着任务行时，重定向的请求等到总时限就按超时结束、不发；worker 认定租约丢失以后，重定向的请求不发；请求写出以后 worker 认定租约丢失，回复是 403、503 或视频都不写回；重定向到视频网站的播放页不跟随、不解析它的主机名（名字查得到、查不到两种；片段里带 `git@` 地址的也一样），任务第一次就成功、项 `succeeded`、没有原件；片段里带 `git@` 地址的视频播放页带 `type_hint: article` 也不排抓取（`links.video_page` 另有单元测试）；抓到网页以后、写回开始以前或写回期间 worker 认定租约丢失，什么都不提交：任务仍 `running`、项 `processing`、资源没有原件，写回开始以前认定的，写回不开始；重试以后处理器在改回项以前出错（`handler_error`）再被取消，回执显示 `cancelled`；每一跳等任务行的上限不超过整个抓取剩下的时间（两跳用同一个截止时刻，第一跳用掉的时间从第二跳的上限里扣掉）；总时限用完的一跳按 `timed_out` 结束、不取连接；处理器发现角色不安全时心跳已经放弃租约，worker 仍然停下（`tests/integration/test_worker.py`）。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/fetching.py`（新，抓取任务）、`backend/app/ai/suggest.py`（撤销了的存入不再建议标签）、`backend/app/pipeline.py`（排任务、项与存入的状态）、`backend/app/api/ingestions.py`（撤销）、`backend/app/worker.py`（心跳放弃的租约不写回；处理器发现角色不安全时停下）、`backend/app/links.py`（播放页只看主机与路径，`video_page`）与 `backend/app/jobs.py`（重试的最早时刻）、`backend/app/fetch.py`（Retry-After；每个请求写出以前听调用方的，`sending`；不请求的地址，`unwanted_url`）、`backend/app/cli.py`、`tests/conftest.py`（替身）、`tests/e2e/backend.py`、测试（含 `tests/unit/test_http_date.py`、`tests/unit/test_test_support.py`、`tests/unit/test_links.py`、`tests/integration/test_worker.py`）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-051｜T006 第五片：下载原件（getAsset）｜接受

**背景。** R006 的接口是 `getAsset` 与 `getContent`；第四片（ADR-050）把抓到的网页存成原件（WARC 记录，`application/warc`），还没有接口能把它取回。合同（`contracts/openapi.yaml`）：`GET /api/v1/assets/{id}`，权限 `resource:read`，200 是 `application/octet-stream` 的二进制，另有 401、403、404、422、429、503 与 default。docs/07 第 3 节：先鉴权后流式读取，Content-Type 由服务端决定；原始 HTML 以 attachment 下载或在隔离站点显示；SVG 默认作为下载附件，不以内联可执行内容显示。docs/17：下载对象设置 nosniff，危险的类型作为附件；两个工作区之间在对象下载上零泄漏；404 防枚举。docs/07 的表：令牌或会话都可以调用。存储的规则见 ADR-048（`app.storage`：按内容哈希存放、读取时核对大小与哈希）。

**决定。**

1. **谁能读什么。** 有 `resource:read` 的会话或令牌（与 `getContent` 相同：能读正文的调用方也能读它的原件；ADR-037 只限制 `getIngestion` 的标题，那里要的权限是 `jobs:read`）。只读调用方工作区里状态为 `available` 的原件（行级安全之外，查询也写明工作区）；不存在、别的工作区的、`staged`、`quarantined`、`deleted` 的一律 404 `not_found`，回复相同，不说是哪一种。`id` 不是 UUID 时 422（与别的接口的路径参数相同）。指向它的资源在回收站里时照样能读（回收站里的资源可以恢复）。
2. **先核对，再发出。** 接口找到记录、打开原件的文件（按 ADR-048 的规则，不跟随链接，只打开普通文件），请求的数据库事务就此结束；回复先看文件的大小与记录相符（一个字节也不读；这是单独的一步，看大小的时候客户端断开的，文件一个字节也不读），再一块一块（1 MiB）读完一遍，SHA-256 与记录相符，再读出第一块（读一次可能拿到不足一块：那不是文件的结尾，余下的在后面几块里发出；一个字节都没读到才算损坏），才开始回复，然后从同一个打开的文件一块一块发出：内存里只有一块，损坏的原件不会发出任何一个字节。文件只经改名替换、不在原处改写（ADR-048），打开的那一份在两遍之间不变。从核对开始就听着客户端：服务器经 `receive` 告知断开（`http.disconnect`）以后，不再读（核对的那一遍也停下）、不再发，关闭文件（uvicorn 的 HTTP/1.1 是 ASGI 2.3，断开以后的 `send` 不报错、只是丢掉，只有 `receive` 说得出客户端走了）。文件在回复发完、或客户端断开时关闭；回复没有发出（请求在那之前出错）时，回复对象被回收时关闭。核对与发出时都在读下一块以前放掉上一块。读一块在线程里做，取消打不断它：读完以后、发出以前先看一次取消，读的时候客户端断开的，这一块不再发出；读的时候客户端断开、这一读又失败的，失败也不回给它（发错误回复以前先看一次取消：线程里的读失败时，取消以它的错误结束，而不是以取消结束）。应用的中间件直接把服务器的 `receive` 与 `send` 交给接口（追踪号用 ASGI 中间件放进 `scope`，不用 Starlette 的 `BaseHTTPMiddleware`：它经自己的内存流转交回复、换掉 `receive`，慢客户端还在收第一块时就读了第二块）。部署的反向代理不压缩这个接口的回复（`ops/Caddyfile` 的 `encode` 只对别的路径）：动态压缩会去掉 `Content-Length`。
3. **回复的头。**
   - `Content-Type`：原件记录的媒体类型，小写以后是合法的 `type/subtype`（RFC 9110 的 token，与抓取器认的写法相同）时用它，否则 `application/octet-stream`；不带参数。
   - `Content-Disposition`：阅读器要显示的位图（`image/png`、`image/jpeg`、`image/gif`、`image/webp`、`image/avif`）是 `inline`，别的一律 `attachment`（HTML、SVG、XML、WARC、PDF、文本与未知类型都在内）。原件有原始文件名时加 `filename*=UTF-8''…`（RFC 6266、RFC 8187：UTF-8 字节按百分号转义，只留 attr-char）。
   - `X-Content-Type-Options: nosniff`；`Content-Security-Policy: default-src 'none'; sandbox`（直接打开时什么也不执行、不加载）；`Cross-Origin-Resource-Policy: same-origin`（别的站点不能嵌入）；`Cache-Control: private, no-store`（私人内容，不留在共享缓存与浏览器缓存里；本接口自己回的 404、500、503 也带它：缓存下来的 404 会在原件重新可用以后还挡着它）；`Content-Length` 是原件的字节数。
4. **错误。** 未登录 401；没有 `resource:read` 403 `insufficient_scope`；原件找不到见第 1 条。对象存储没有配置或读不了 503 `unavailable`；文件缺失、不是普通文件、大小或哈希不符 500 `internal_error`，日志只记原件号与原因类别；两种都不发原件的任何字节（核对与第一块都在回复开始以前，读不出第一块也是 503）。回复开始以后某一块读不出时，状态已经发出，回复就此中断（不发最后一条消息，服务器断开连接），客户端收到的字节少于 `Content-Length`，知道没有下完。
5. **合同。** 合同里 `getAsset` 的 200 原来只写了 `application/octet-stream`，与 docs/07 第 3 节（“Content-Type 服务端决定”）和第 3 条不一致，按合同校验回复的客户端会拒绝 `application/warc` 与图片。改为任意媒体类型（`*/*`）的二进制，说明里写明按记录的媒体类型发出（`contracts/openapi.yaml`、`contracts/openapi.json`）。这一处是合同变更，本片由人合并。
6. **不在本片。** 上传（`uploadAsset`，T003、T048）；图片本地化与改写引用、`getContent`（T007 有了正文版本以后）；在隔离站点显示原始 HTML；条件请求、范围请求与缓存；`HEAD`；回收暂存文件（ADR-048 第 5 条的收集器）。

**代价。** 每次下载把原件读两遍（核对一遍、发出一遍），大的原件（上传上限 25 MiB）多一倍磁盘读取；换来的是损坏的原件不会以半截内容发出。`no-store` 使阅读器每次显示图片都重新下载，缓存与条件请求留到阅读器那一片按需要加。原件的媒体类型只按记录取，不按内容嗅探：记错了类型的原件按记的类型发出，浏览器在 nosniff 下不会另作解释。

**验收。** `tests/security/test_assets_api.py` 用真实 PostgreSQL 与临时的对象存储目录验收：会话与带 `resource:read` 的令牌下载到逐字节相同的内容与上面的每一个头；没有登录 401、令牌没有 `resource:read` 403；另一个工作区的原件、不存在的 id、`staged`、`quarantined`、`deleted` 的原件都是相同的 404；非 UUID 422；位图 `inline`，HTML、SVG、WARC、未知类型 `attachment`，记录的媒体类型不合法时 `application/octet-stream`；非 ASCII、带引号与空格的原始文件名按 RFC 8187 转义；大于一块的原件完整发出；文件改了一个字节（最后一块里）、被删除、换成链接时 500 且不发原件的字节，对象存储没有配置时 503；错误的回复按合同的 Error 校验，200 的媒体类型在合同声明的范围内；本接口的 404、500、503 带 `no-store`；第一块读到不足一块（64 字节）时余下的照样发出，下载完整；文件比记录多一个字节时 500，一个字节也不读，看大小的时候应用的连接池里没有被占着的连接（打开文件时还在请求的事务里）；客户端在第一块以后断开，不再发、文件关闭；核对或读第一块的时候客户端断开、这一读又失败（EIO）时，什么都不发（不发 503）、文件关闭；看大小的时候客户端断开，大小对，文件一个字节也不读、什么都不发、文件关闭；读第一块（回复开始以前）或第二块的时候断开，读完的这一块也不发；核对读到第二块时断开，核对停下、什么都不发、文件关闭，这时应用的连接池里没有被占着的连接；读不出第一块 503 且不发 200，读不出第二块时只发了状态与第一块、没有最后一条消息；核对与发出一个多块的原件时，内存里至多一块（`tracemalloc` 的峰值），经整个应用（`create_app` 的 ASGI 入口、它的中间件）对慢客户端也是；代理的模板对 `/api/v1/assets/*` 不压缩（另在本机用真实的 Caddy 镜像核对修改前后）；`storage.opened` 在不受行级安全限制的连接上也只找给定工作区的原件（`tests/integration/test_storage.py`）。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `contracts/openapi.yaml`、`contracts/openapi.json`（第 5 条）、`backend/app/api/assets.py`（新）、`backend/app/storage.py`（`opened`、`checked`）、`backend/app/main.py`、`backend/app/errors.py`（`TraceId`）、`ops/Caddyfile`、`tests/security/test_assets_api.py`（新）、`tests/integration/test_storage.py`、`tests/conftest.py`（`Contract.media`）、`tests/contract/test_auth_contract.py`（`getAsset` 先于 R006 的其余部分提供）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不加接口、表、列、命令、枚举值；只改 `getAsset` 成功回复声明的媒体类型（第 5 条）。

## ADR-052｜T006 第六片：抓取受阻以后重新抓取（refreshResource 的 content 目标）｜接受

**背景。** T006 的验收：“抓取失败时用户的原始输入仍在，可以重试。”第四片（ADR-050）让抓取受阻或失败到底的文章项 `needs_action`、警告 `FETCH_BLOCKED`，资源 `needs_action`，链接与原始输入都留着；它的第 6 条把“重试”经哪个接口、回执上的文案与补救留给以后的分片。现有的两种重试都不合用：docs/07 第 73 行与 docs/16 的 `retryJob` “只接受状态为 `failed` 的存入任务”（ADR-040），而回执与 `getIngestion` 都不给出抓取任务的编号；管理员的 `adminRetryJob`（ADR-011）不是使用者的。合同里给资源用的是 `refreshResource`：`POST /api/v1/resources/{id}/refresh`，权限 `resource:write`，令牌或会话，请求 `RefreshRequest` 只有 `target`（`metadata`、`content`、`ai`、`index`），回 202 `JobReceipt`，另有 401、403、404、409、422、429、503 与 default；概要是“按目标更新元数据或派生内容”，docs/07 第 73 行：“`POST /resources/{id}/refresh` 更新外部信息，与重做正文/AI区分。”docs/09 第 2 节：“仅 URL 而受限正文需要补抓为 needs_action。”它属于 R017（元数据刷新与真实趋势，T017，M3），R017 只有这一个接口。

**决定。**

1. **重新抓取经 `refreshResource`，目标 `content`。** 抓取受阻的资源要的是把网页再抓一次，是“更新外部信息”（网页本身），不是从已有的原件重做正文（T007 的正文版本）或重做 AI，所以用 `refreshResource` 而不放宽 `retryJob`。本片只提供 `content` 这一个目标的这一种情形；`metadata`、`ai`、`index` 与别的情形由各自的任务（T017 等）提供，在那之前回 409 `invalid_state`。`refreshResource` 先于 R017 的其余部分提供（`tests/contract/test_auth_contract.py` 的 `SERVED_AHEAD`；R017 只有这一个接口，所以那里另记它只提供了一部分）。
2. **什么可以重新抓取。** 有 `resource:write` 的会话或令牌，资源在调用方的工作区（行级安全之外，查询也写明工作区），否则 404 `not_found`（不存在与别的工作区的相同）；`id` 不是 UUID、请求体不合 `RefreshRequest` 时 422；请求体超过 2 MiB（docs/07 的 JSON 请求上限 `request_text_max_bytes`，按字节在读成 JSON 以前数，与 `createIngestion` 经同一个中间件 `BodyLimit`）时 413 `payload_too_large`，多出的部分不读。资源要仍然值得抓（ADR-050 第 1 条的条件：是文章、没有原件、不在回收站），它最新的抓取任务（载荷的 `resource_id` 是它，按建立时刻取最后一个）是 `blocked` 或 `failed`，并且还没有做满 12 次（ADR-040 的总数），它所属的存入没有撤销（撤销以后它的任务照撤销留下的样子，ADR-040；只有 `ingest:write` 的撤销留下资源与失败的任务，worker 见到撤销了的存入不抓、直接结束。存入的状态在取得任务行锁以后另用一条语句读，不加锁：撤销先锁存入、再锁任务，反过来会互等；在这以后来的撤销会取消改回排队的任务）。不满足其中任何一条（不是文章，已有原件，在回收站，没有抓取任务，任务行已按保留期清理，任务在排队、等候、运行、成功或已取消，次数用完，存入已撤销）都回 409 `invalid_state`，什么也不改。`invalid_state` 的用处因此多了这一种（ADR-040 只用于 `retryJob` 与 `cancelIngestion`）。
3. **怎样重新抓取。** 照 `retryJob` 的界（ADR-040）：任务改回 `queued`、立即可领，已做的次数不清零，`max_attempts` 改为已做的次数加 3 与 12 中较小的一个，错误码与租约清掉。只锁任务这一行（与 `retryJob` 相同：撤销先锁存入记录再锁任务，worker 的写回也是这个顺序，只锁一行的不会与它们互等成环），找最新的抓取任务与锁住它是同一条语句（等锁以后读到的是它那时的状态与次数），锁住以后先确认会话仍然有效（`still_signed_in`），再在锁下判断第 2 条的任务条件；资源的条件在锁之前读，之后它变了（被删除、有了原件）由 worker 照 ADR-050 第 5 条处理（项与资源先改回，再结束为 `succeeded`，警告去掉）。回 202，`JobReceipt` 的 `job_id` 是这个抓取任务，`status_url` 是 `/api/v1/jobs/{id}`（`getJob` 读得到它）。
4. **之后的显示与结果。** 与管理员重试失败的抓取任务相同（ADR-050 第 5 条）：`getIngestion` 立刻把这一项显示为 `processing`（不再带 `FETCH_BLOCKED`），存入随之；worker 领到它时在计数的事务里把项、资源与存入改回抓取开始时的样子，结果照 ADR-050 第 4 条写回：抓到了，原件存下、项 `succeeded`、存入按各项重新计算；又受阻，项与资源仍是 `needs_action`。每次尝试照样计入 `fetch_requests`（ADR-050 第 2 条）。重新抓取期间可以撤销那次存入（ADR-050 第 5 条）。
5. **不在本片。** 回执上的“重试”按钮、`FETCH_BLOCKED` 的文案（ADR-040：M2 按 docs/09 第 6 节给各种原因加文案）、“只留链接”与“用扩展收藏”、回执跟进抓取等候的时长，归下一片（界面）；`getContent`、图片本地化与改写引用、J09 的端到端验收在更后面的分片。

**代价。** 任务行按保留期清理（docs/16 的 retention）以后，受阻的资源不能再经这个接口重新抓取，只能等以后的资源页（或 T017）给出别的办法；再存一次同一个链接会合并进这个资源，不排新的抓取。抓取任务按载荷里的 `resource_id` 找，查询要读 `jobs` 的 `payload`（工作区内、类型为抓取的行）。`refreshResource` 的别的目标在各自的任务实现以前回 409，调用方看不出是“还没有提供”还是“现在的状态不能”。

**验收。** `tests/security/test_refresh_api.py` 用真实 PostgreSQL、真实的抓取器与本机受控站点（`test_fetch_job` 的 `site` 与 `run`：`fetching.handler` 只向测试登记的本机站点发请求）验收：存入一篇文章，抓取受阻（被拒绝的地址、`http_404`）与失败到底（原件存不下）以后，`refreshResource` 回 202，`JobReceipt` 按合同校验、指向那个抓取任务，任务 `queued`、错误码清空、`max_attempts` 按上面的界，`getIngestion` 立刻显示这一项 `processing`、存入 `processing`；抓取任务处理以后，能抓到的项 `succeeded`、警告去掉、资源指向原件、存入 `completed`，仍然受阻的项又是 `needs_action`；做满 12 次以后 409；不是文章、已有原件、在回收站、抓取任务在排队或运行、成功、已取消、没有抓取任务、任务行已清理时 409，任务与资源不变；别的目标 409；别的工作区与不存在的 404，非 UUID 与请求体不合 422，请求体比 2 MiB 多 1 字节 413、任务不变，补空白到恰好 2 MiB 的照样受理（上限按 docs/07 的 2 MiB 写在用例里，不取实现里的常量；分块发送、没有 `Content-Length` 的请求体读到上限就停、不再读，中间件的用例对 `createIngestion` 与 `refreshResource` 两个路径各验一次，只差一段的路径（不是合同里的接口）不受它限制，匹配是整条路径）；令牌没有 `resource:write` 403，有就可以；没有登录 401；两个请求同时重新抓取同一个资源，一个 202、一个 409，任务只改回一次；同一工作区先后两篇受阻的文章，重新抓取先存的那篇，回执指向它自己的任务，后一篇的任务不变；两篇文章的存入，第一篇失败到底、第二篇还在抓时被只有 `ingest:write` 的令牌撤销，重新抓取第一篇 409，任务照撤销留下的样子，之后不发请求（各篇的任务按它的资源认，不按建立的先后）；撤销拿着这次存入的任务行时来的重新抓取，等撤销提交以后读到存入已撤销，同样 409、任务仍是失败（撤销用只有 `ingest:write` 的令牌与有 `resource:delete` 的会话各一次：后者在任务以后还锁这次存入建的资源，重新抓取读资源不加锁，不与它互等）；被拒绝的地址另起一个监听 127.0.0.2 的站点，重新抓取以后它与登记的站点都没有收到请求，直接向它发的请求它记得到（这一条断言不是空的）；等任务行期间会话或令牌失效的 401，任务这时也变得不能重新抓取的照样 401（锁住以后先查凭据，再看任务）；撤销拿着存入行（还没取任务行）时来的重新抓取，读存入的状态不等它，202，撤销之后照样取消这个任务（读存入时加锁会与撤销互等）。错误的回复按合同的 Error 校验。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/resources.py`（新，只有 `refreshResource`）、`backend/app/api/ingestions.py`（`BodyLimit` 也管 `refreshResource`）、`backend/app/main.py`、`tests/security/test_refresh_api.py`（新）、`tests/security/test_fetch_job.py`（被拒绝的地址另起监听 127.0.0.2 的站点）、`tests/security/test_ingestions_api.py`（中间件的用例按两个路径）、`tests/contract/test_auth_contract.py`（`refreshResource` 先于 R017 的其余部分提供，只提供了一部分）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-053｜T006 第七片：回执上抓取受阻的一项（文案、重试、只留链接、跟随一小时）｜接受

**背景。** 第四片（ADR-050）以后，文章的抓取受阻或失败到底时，这一项是 `needs_action`、警告 `FETCH_BLOCKED`，存入是 `partial`；它的第 6 条把这一项在回执上的文案与补救（“重试”“只留链接”“用扩展收藏”）、“重试”经哪个接口、回执跟随抓取重试的等候（至多一小时）留给界面那一片。第六片（ADR-052）给了接口：`refreshResource`，目标 `content`，回 202 时 `getIngestion` 立刻把这一项显示为 `processing`，回 409 `invalid_state` 时没有可以重新抓取的。现在的回执（T001、T035）：一行是一项，`needs_action` 的项显示“已存入，正在后台整理”（`receipt.saved_processing`）与“需要处理”；失败回执的补救（ADR-040）每次存入同一时间只有一个，在第一个失败的项上（任务失败到底时“重试”，否则“放回命令栏”）；`partial` 的存入在原文放回命令栏以前一直“等着使用者”（不会被更新的回执挤掉），原文放回的判断也把 `partial` 当成有项没有建成；跟随十分钟（`POLL_FOR_MS`，开头十秒每秒一次，之后每三秒一次）。ADR-040：失败的原因“M2 按 docs/09 第 6 节给各种原因加文案，由加那种原因的任务定”；“只留链接”由 T006 实现，“并按那时的合同定它做什么（`FETCH_BLOCKED` 已经保存了链接）”；“改用扩展收藏”照 ADR-023 是提示文字，由 T028 验收。docs/09 第 6 节：`FETCH_BLOCKED` 的提示是“链接已保存，暂时无法读取正文”，下一步“打开页面后用扩展收藏/上传”。docs/14 第 67 行的例子：“这个页面需要登录才能读取，服务器抓不到正文。你的输入已保留。”加上“用扩展收藏”“只留链接”“重试”。目录里有 `error.fetch.login_required`（就是这句例子）、`error.fetch.use_extension`、`error.fetch.keep_link`、`error.retry`，没有 docs/09 的那句。原型 `w03-receipts` 的失败回执只有一行提示（“这个页面需要登录才能读取。你的输入已保留，可以用浏览器扩展收藏”）与“没有存入”，没有按钮。合同里没有把文章改成网址书签的操作（`ResourcePatch` 没有类型，`BatchPatch` 的动作里也没有）。

**决定。**

1. **文案。** 抓取受阻的一项（`needs_action` 而且警告里有 `FETCH_BLOCKED`）的说明是新加的 `receipt.fetch_blocked`：“链接已保存，暂时无法读取正文。”（docs/09 第 6 节的原话；英文 “The link is saved, but its page can't be read for now.”），状态仍是“需要处理”。`error.fetch.login_required` 不用：`getIngestion` 只给 `FETCH_BLOCKED`，不给受阻的原因（任务的错误码），回执分不出是要登录还是别的原因。
2. **重试。** 这样的一项在它那一行有“重试”（`error.retry`），按下发 `refreshResource`（`{"target": "content"}`，资源是这一项的 `resource_id`）。与 ADR-040 的“重试”相同，只在提交这次存入的会话里出现（账号与工作区相同），先问服务器浏览器仍是这个会话的；不限 24 小时（服务器的界是次数，ADR-052）。按下以后到读完存入以前，这一行不再有“重试”。核对会话期间存入读到这一项已不再受阻（别处重试了，正在抓取）的，这次按下作废：读到的时候这一项就不再等，核对以后也不发请求，存入照旧跟随；以后又受阻的（核对还没结束也一样），“重试”回来（没有当作服务器拒绝），由使用者再决定。回 202，或回复不完整的 202：存入从这时起重新跟随；回答以后存入还没有读到就停了的（会话结束，或一小时到了），这一项照旧没有补救，同一个使用者回来、回到首页时照第 6 条接着跟随，虽然上次读到的存入已经结束（`partial`）。回 409：服务器说没有可以重新抓取的（次数用完、资源不再要抓），这一项在这张回执上不再有“重试”，存入再读一次。回 404：资源不在了，同 409。回 401、403：会话的处理与 `retryJob` 相同（401 是会话结束；403 是浏览器可能已是另一个会话，问一次服务器现在是谁，令牌被拒（`csrf_failed`）的那一次由页面统一问，这里不再问第二次）；存入的再读是这一项自己的（`retryJob` 的 403 不再读存入，这里要读：这一项在读到以前没有补救）：同一个使用者回来以后再读存入，从回答起再跟随一小时；回答来时同一个使用者已经回来、页面已经核对过的，立刻读；403 以后核对会话结束以前，这一项照样等着（其间存入的别的读取不把补救还给它：那时还不知道浏览器是谁的会话），核对结束才照上面 401 的样子记下回答，核对没有回答、页面仍是这个会话的，这时就读。别的（服务器错误、没有回答）：存入再读一次，读完以后“重试”仍在。一张回执上几项都受阻时，各项各自重试；这与 ADR-040 的“每次存入同一时间只有一个补救”不冲突：那一条说的是没有建成的项（`failed`），受阻的项已经建成。
3. **只留链接。** 这样的一项在它那一行还有“只留链接”（`error.fetch.keep_link`）。合同里没有把文章改成网址书签的操作，链接与原始输入已经保存，所以按下不发请求：这一项在这张回执上从此显示为“已存入”（`receipt.saved`）与“完成”，不再有补救，以后再读存入也一样；资源在服务器上仍是 `needs_action`（资料库按它显示，以后的资源页或 T039 的“抓取正文”再处理）。按了“只留链接”就不能在这张回执上再“重试”。
4. **用扩展收藏** 不在本片：它是提示文字（ADR-023、ADR-040），扩展由 T028 做，那时在这一行加上。
5. **回执何时还等着使用者。** 只有抓取受阻的项没有建成的存入（`partial` 而且没有 `failed` 的项）不再“等着使用者”，可以被更新的回执挤掉（新存一次的时候；或者读到它这样结束、它已在最近十二张以外的时候，这时只有读到的这一张走，原文这时在命令栏里的不走（另有失败的项、原文放回了命令栏的：离开首页以后由它再提供原文），别的回执照旧，原文放回过命令栏的离开首页以后仍由它的回执再提供），也不提供“放回命令栏”；其中有一项“重试”以后还没读到存入的，结果还要等，仍留着；“重试”没有发出去的（按下以后核对会话没有回答，或浏览器已是另一个会话），这一项不再等，回执在最近十二张以外的这时就走（原文在命令栏里的除外，同上）。链接都已保存，放回原文再存只会合并进同样的资源。存入里另有 `failed` 的项时，照 ADR-040（第一个失败的项上有“放回命令栏”）。一次存入的项多于回执显示的十二行时，受阻的项（没有只留链接的）先于它建成的项占这次存入能显示的行，各行仍按原来的次序显示；更新的存入的行照旧排在它们前面。
6. **跟随一小时。** 回执跟随存入从十分钟改为一小时（`POLL_FOR_MS`）：开头十秒每秒一次，十分钟以内每三秒一次，之后每三十秒一次，直到存入结束。抓取暂时失败的等候至多一小时（退避与 Retry-After，ADR-050）。回到首页时还在处理的存入、`retryJob` 与本片的“重试”以后，都从那时起再跟随一小时，间隔照上面从头算。浏览器从往返缓存（后退、前进）恢复首页时同样算回到首页：先核对会话，再照上面接着跟随（页面在缓存里时计时器停着，一小时可能已经过了）。首页进缓存的那一刻（`pagehide`，留在缓存里的）回执与命令栏先藏起来、回执的读取停下：回来时浏览器可能已是别的账号的（缓存期间在别处登录了），所以核对会话以前一张回执都不显示、什么都不读，核对没有回答的一直不显示；命令栏照离开首页那样清空（放回命令栏的原文由它的回执再提供，还没存的输入不留，同 ADR-037 命令栏不跨页面保留）；核对是同一个会话的，回执照旧显示、接着跟随，是别的账号或工作区的，照第 2 条丢掉。每次恢复都核对，没有回执时也一样；进缓存时还在路上的核对与它的重试作废（回答是进缓存以前的），只有最近一次恢复发出的核对回答以后才显示（R8-01）。核对回答以前到的回答（“重试”“`retryJob`”的回答等）只记下、什么都不读，核对以后照上面接着跟随（R8-02）；核对回答以前按的回车等着核对，命令栏照旧：是同一个会话的、文字没改的照常存入或搜索，是别的账号或工作区的换到那个账号的首页，什么都不发、命令栏不保留（同 ADR-037），同一个用户的另一个会话同样换到新会话的首页、什么都不发；核对回答以前离开首页的，回到首页时同样先核对（R8-03）。核对回答以前也不做实时搜索，核对以后才搜（收口复核 C-01）；进缓存时放弃的核对，即使已经收到 401 的响应头，也不让会话结束，它发现换了会话以后再问的谁在登录也一起放弃（C-02、再复核 RC1-01）；那一问在文档进缓存时放弃，不论那时显示的是应用的哪一页（它自己听着进缓存，到问完为止，再复核 RC3-01）；这个监听只在真的再问时加上、问完就去掉，核对是同一个会话的不加，回到首页多少次都不留下（再复核 RC4-01）；离开首页、到应用的别的页面（比如设置）时不放弃：会话是整个应用的，回答以后别的页面也是那个会话的（再复核 RC2-01）；核对发现换了账号、工作区或会话，再问谁在登录又没有回答的，回车照旧等着，隔一会儿再核对，直到换过去（C-03）；等着的回车随命令栏一起在进缓存时清掉（C-04）。存入的任务读不到、再问的（ADR-040 的读任务）也照这个间隔：每三秒一次，十分钟以后每三十秒一次，过了一小时不再问。
7. **不在本片。** 回执上的受阻原因（要登录、找不到页面……），以后由 `getIngestion` 或资源页给出原因时再加文案；资料库与资源页的“需要处理”；J09。

**代价。** “只留链接”只改这张回执，不改服务器：资源在资料库里仍显示需要处理，同一个使用者在别的标签页、别的设备看不到这个选择，回执清空或页面关掉以后也不记得。受阻的原因不在回执上，要登录的页面与找不到的页面看起来一样。跟随一小时，一张一直在处理中的回执十分钟以后每小时还要读约一百次。已知边界（收口再复核 RC4 以后写明）：随进缓存放弃的只有首页自己的核对与它发现换了会话以后的再问；首页上别的请求不随进缓存放弃，命令栏的实时搜索（`search.ts`）进缓存以前发出、以后才回来的 401 仍照 401 处理，可能结束会话，归做搜索的 T012；`retryJob` 收到令牌被拒（`csrf_failed`）的 403、页面那一次核对没有回答时，它还要再问一次 `/auth/me`（多一个请求，读到的结果不变），归改 `retryJob` 的那一片（ADR-040）。

**验收。** 界面测试（`frontend/apps/web/src/receipts.test.tsx`）：受阻的一项显示 `receipt.fetch_blocked`、“需要处理”、“重试”与“只留链接”；“重试”发 `refreshResource`（路径、方法、请求体），先确认会话；202 以后重新跟随，项变成处理中、再变成完成；409、404 以后不再有“重试”；服务器错误与没有回答以后仍有；401、403 照 `retryJob` 核对会话，同一个使用者回来以后再读存入，回答在那以后才到的立刻读，过了一小时再重试、核对会话没有回答的也立刻读，令牌被拒的 403、页面那一次核对没有回答的立刻读、不再核对第二次，403 的核对结束以前存入的别的读取不把补救还回来、核对以后再读一次；别的回执读到时，或它自己（另有失败的项、受阻的项重试以后）读到时，原文放回过命令栏的回执不走、离开首页以后仍提供原文；另一个会话里不出现；“只留链接”一个请求也不发（连核对会话也不问），这一行变成“已存入”“完成”，再读存入也不变，服务器以后显示这一项处理中、完成（别处重试了）也不变；“重试”回答以后存入没有读到的（会话结束、一小时过了），同一个使用者回来、回到首页时接着跟随；只有受阻项的 `partial` 存入不等着使用者、没有“放回命令栏”，被更新的回执挤掉以后也不留在页面里，存新的时候还在处理、后来读到只有受阻项的也一样，“重试”问着的时候不被挤掉，核对会话没有回答、“重试”没有发出去的随即被挤掉，一次存入多于十二项时受阻的项在显示的行里，另有失败项的照旧；跟随的间隔与一小时的期限（时间照本条写明，不取实现的常量：十分钟以前每三秒、过了十分钟每三十秒，第 59 分钟仍读，过了一小时不读），失败的存入的任务一直读不到时同样（每三秒、过了十分钟每三十秒、过了一小时不再问），一小时以内回到首页时还在处理的存入从那时起再跟随一小时、从每秒一次开始，过了一小时从往返缓存恢复首页的，核对会话、立刻读、再跟随一小时；核对会话期间读到这一项已在抓取的，不发请求，以后又受阻时“重试”回来，核对结束以前又受阻的也一样（那次按下已作废）；进往返缓存时回执与命令栏藏起来，回来时核对会话以前不显示、不读，是别的工作区的什么都不显示，是同一个会话的照旧显示、放回过的原文由回执再提供；两次进缓存、第一次恢复的核对在第二次进缓存以后才回答的，第二次恢复的核对回答以前回执与原文都不显示；恢复以后核对回答以前，“重试”的 202、`retryJob` 的 409 才到的，存入与任务都不读，核对以后才读；清空回执以后进缓存、别处换了账号再回来的，问一次谁在登录，核对以前按回车什么都不发、文字留在命令栏，回答以后换到那个账号的首页，什么都没发；没有回执、同一个会话的，回车等核对回答以后存入；核对以前离开首页、再回到首页的，再问一次，回车同样等着；核对以前输入的文字不搜索，同一个会话的核对以后只搜索一次；进缓存时放弃的核对先回了 401 的响应头的，不回登录页，再恢复时照常核对；换了账号或同一个人换了会话以后再问谁在登录、先回了 401 的响应头时进缓存的，同样不回登录页，再恢复时由新的核对换到那个会话的首页；再问还没有回答时进入设置页的，回答以后设置页是那个会话的（显示它的用户名，写请求带它的令牌）；进入设置页以后那一问先回了 401 的响应头、设置页接着进缓存的，也不回登录页，回到首页时由新的核对换到那个会话的首页；换了账号或同一个用户换了会话、再问谁在登录没有回答的，隔一会儿再核对、换到那个会话的首页（命令栏在、是空的），什么都没发，以后的存入带那个会话的令牌；同一个会话、换了会话以后，从缓存、从别的页面多次回到首页，每次核对结束以后不留下它自己的 `pagehide` 监听；核对以前只输入、不按回车的文字，核对以后实时搜索一次；核对以前按了回车又进缓存、回来以后再输入同样的文字的，核对以后什么都不发。端到端测试（`tests/e2e/`）：存入一个先受阻、放行以后能抓到的链接（替身在 `tests/e2e/backend.py`），回执显示受阻的说明、“重试”“只留链接”，放行以后按“重试”，这一项变成完成；另一个受阻的链接按“只留链接”变成已存入。

**影响的文件。** `contracts/i18n/zh-CN.json`、`contracts/i18n/en.json`（`receipt.fetch_blocked`）、`frontend/apps/web/src/ingest.ts`、`frontend/apps/web/src/Receipts.tsx`、`frontend/apps/web/src/receipts.test.tsx`、`tests/e2e/`（受阻与重试）、`tests/e2e/backend.py`（替身）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。合同只加一个文案键；不改接口、表、列、命令、枚举值。

## ADR-054｜T007 第一片：Canonical AST 的校验、哈希与保真核对｜接受

**背景。** T007（R007）把文章的清洁正文存成 Canonical AST（`contracts/content.schema.json`），之后的各片（解析、抽取任务与正文版本、`getContent`、图片、生成文章补建、模型的结构操作、`createContentVersion`）都要先有同一套校验与哈希。docs/10 第 2、8 节：块有 id、type、text、attrs、children、origin、content_hash；树深度≤32，总块数≤20,000，block_id 在单版本唯一，容器的 text 只存自身文字；超限降级并提示，不截断后冒充完整归档。docs/36 第 2 节第 ⑤ 步：每个冻结块的冻结哈希与生成 AST 时一致，否则整个版本作废。参考实现 `validation/reference.py` 有 `block_hash`（type、text、attrs 的规范 JSON 的 SHA-256；`fixtures/canonical_article.json` 的三个块的 `content_hash` 都是它）、`frozen_hash`、`flatten_blocks`（有界前序遍历，顶层深度为 0）、`validate_preservation`。`content_versions.content_hash`（`database/001_initial.sql`，64 位十六进制）是版本的哈希，文档没有定它算的是什么（docs/06 第 91 行只定了 `source_hash`）。合同里块 id 与哈希的模式以 `^…$` 写成，Python 的 `re.search` 让 `$` 放过末尾的一个换行。本环境的 `jsonschema` 没有 `uri` 与 `date-time` 两种格式的检查器，用它校验时这两种格式不起作用。

**决定。**

1. **位置。** `backend/app/content/canonical.py`（校验与哈希）与 `backend/app/content/fidelity.py`（保真核对），都是纯函数，之后的各片调用它们。`checked` 校验通过时原样交回它收到的那一份文档（不补任何默认值），调用方算哈希与写库用的是同一份。
2. **按合同校验，从严。** `checked` 按 schema 校验整份文档：不许有别的字段，值不换类型（标题层级与页码只收 JSON 的整数，`1.0` 不收）；`schema_version`、块类型、来源种类、图片状态只收合同列出的值；`code` 要有 `raw_code`，给了 `language` 就是文字；`heading` 的 `level` 是 1–6；`image` 要有 `image_state`、`artifact_id`（UUID 或 null）与 `alt`，`archived` 的图片要有 `artifact_id`；`attrs` 别的键随意。合同写出的格式都按各自的 RFC 断言，与仓库里已有的读法是同一套：`uri` 是 RFC 3986 的绝对 URI（`app.links` 的 `absolute_uri`：要有协议名，空格、后面不是两位十六进制数的 `%` 都不收），`date-time` 是带时区的 RFC 3339 时间而且真实存在（`app.api.schemas` 的 `moment_bound`：时区偏移的分钟不过 59，真有过的闰秒收），`uuid` 是带连字符的 36 位写法。块 id 与 `content_hash` 整串匹配（`re.fullmatch`），末尾带换行的不收。
3. **先有界遍历。** 校验先按 `validation/reference.py` 的 `flatten_blocks` 遍历整棵树，再做别的；一个一个地读块，超限就停，不先把其余的兄弟块摆出来：顶层的块深度为 0，最深 32；所有层的块加起来最多 20,000 个；超过就是 `AST_LIMIT_EXCEEDED`，不截断。一个块是自己的祖先是 `AST_CYCLE`，文档或块不是 JSON 对象（`dict`）的、文档的 `blocks` 或块的 `children` 不是 JSON 数组（`list`，它的子类不算）的是 `AST_INVALID`，在读它以前就拒绝。同一版本里 id 重复（嵌套的也算）是 `AST_DUPLICATE_ID`。每个块的 `content_hash` 必须等于 `block_hash`（只算 type、text、attrs，不算 id、origin、children），否则 `AST_HASH_MISMATCH`。不合 schema 的都是 `AST_INVALID`。这些错误码固定，不含正文。
4. **哈希。** 所有哈希都对同一种规范 JSON 计算：键排序、没有空格、UTF-8 原样写出（不转义成 `\u`），只写 JSON 的数（不写 `NaN` 与无穷大）。数按它的值写，与 PostgreSQL 的 jsonb 存进去再读回来的一致：jsonb 存的是数的十进制值，读回来的写法可能变（`1e+20` 读回来是整数 `100000000000000000000`，`100.0` 仍是 `100.0`，`-0.0` 是 `0.0`；驱动给出的可能是整数，也可能是浮点数），所以十进制值没有小数部分的数一律写成那个整数（`1e20`、`100.0`、`-0.0` 写成 `100000000000000000000`、`100`、`0`，按浮点数写出来的十进制算，不按它的二进制值），别的数照 Python 的最短写法；从表里读回来的版本，哈希与写进去时相同。这一点与 `validation/reference.py` 的 `block_hash`、`frozen_hash` 不同：参考实现照 `json.dumps` 写，`1.0` 与 `1` 的哈希不同，经 jsonb 存取以后就对不上；两者只在没有小数部分的浮点数上有别，`fixtures/canonical_article.json` 里没有这样的数，三个块的哈希不变。整份文档写不成这种 JSON 的（属性里有 `NaN` 或无穷大、有落单的代理码位、有 JSON 没有的值如字节串、集合与不是文字的键、有不是 JSON 自己的种类的值（元组，`dict` 以外的映射，数或文字的子类如枚举）、嵌套深到写不出），`checked` 以 `AST_INVALID` 拒绝，不抛别的错。版本的哈希（`content_versions.content_hash`）是整份文档（标题、语言、来源、所有块及其 id 与 origin）规范 JSON 的 SHA-256。
5. **保真核对。** `code`、`math`、`table` 三种块不论在哪一层（列表、引用、表格里的也算）都冻结：冻结的内容是类型、文字与属性，代码块的 `language` 除外（只有 `set_code_language` 能改它，ADR-011）。新版本必须保留旧版本的冻结块：冻结哈希的序列相同（同样的块、同样的顺序、同样的个数）；所有块的文字按文档顺序连起来，去掉空白以后相同。与 `validate_preservation` 相同，遍历也受第 3 条的界。

**代价。** 第 2 条在两处比合同的 schema 严：`1.0` 这样的层级与页码、不合格式的值，按 JSON Schema 算合格，这里不收；`createContentVersion`（以后的一片）收到这样的请求体会拒绝。块、冻结与版本的哈希在没有小数部分的浮点数上与参考实现不同（第 4 条）。版本的哈希包括块 id，同一份原件解析两次得到不同的 id 就是不同的版本哈希，所以以后的抽取要让 id 确定。第 5 条只是参考实现的核对：数字、否定词、代码标识符与链接序列的检查（docs/10 第 5 节）随模型的结构操作那一片加上。

**验收。** `tests/unit/test_content_canonical.py`：`fixtures/canonical_article.json` 合乎 schema，也通过 `checked`；`checked` 交回的就是收到的那一份，一处不改（可选字段省略与写 null 两种）；五个错误码按本 ADR 写出的字符串核对；文档或块是 `dict` 以外的映射（`UserDict`、读字段就出错的 `WeakKeyDictionary`）的以 `AST_INVALID` 拒绝；合同列出的每一种来源、每一种块类型与每一种图片状态都收；代码、标题、图片的属性除了必需的还带别的键也收；schema 拒绝的每一种改动（缺字段、多字段、类型不对、模式不合、超长、枚举外的值、各类型块缺必需的属性），`checked` 都以 `AST_INVALID` 拒绝；`uri`、`date-time`、`uuid` 三种格式不合的拒绝（带空格的、`%` 后面不是两位十六进制数的地址，时区偏移 60 分钟的、不是闰秒的第 60 秒的时间），转义了的空格、`mailto:`、`urn:`、真有过的闰秒（别的时区写的也算）与小写的 `t`、`z` 收；页码 `3.0` 不收；属性里（嵌套的也算）有 `NaN`、无穷大、落单的代理码位、字节串、集合、键不是文字的对象、元组、`dict` 以外的映射、浮点数或文字的枚举或深到写不出的嵌套，标题或文字里有落单的代理码位，都以 `AST_INVALID` 拒绝；同一个数的两种写法（`1e20` 与 `100000000000000000000`、`100.0` 与 `100`、`-0.0` 与 `0` 等）规范 JSON、块哈希与冻结哈希都相同，有小数的数与真假值照写；2 的 53 次方与它的下一个整数照写，表格里只改了这一位算改动；标题层级 1 与 6 收，0、7、`true`、`"1"`、`null`、`1.0` 与缺层级不收；id 与哈希末尾带换行的拒绝；深 32 层收、33 层不收；20,000 个块收、多一个不收（全在顶层的与嵌套的都算）；一个块的 10,000 个子块收、10,001 个不收；一层有一百万个块的，读到第 20,001 个就停，不先摆出其余的；遍历不读超限以后的块（读到第 20,001 个就停；两份只在超限以后多了块的文档，遍历做的事一样，在顶层与在一个块下都是）；`blocks` 或 `children` 是列表的子类的拒绝；自己是自己的祖先、没有 `children` 列表的拒绝；嵌套的 id 重复拒绝；顶层与嵌套的块文字改了而哈希没改都拒绝；块的哈希只随 type、text、attrs 变；版本的哈希与键的顺序无关，按另一个程序（`jq -cS`）写出的规范 JSON 固定，标题、语言、来源、块的 id、文字、属性、哈希、origin、子块与块的顺序一变就变。保真：`validation/test_reference.py` 的各个用例（空白不算改动，任何块多一句话都算，代码缩进受保护，代码块只能改语言标注，别的块的 `language` 也受保护），加上嵌在列表、引用、表格里的代码块冻结，`frozen` 按文档顺序返回参考实现算出的冻结哈希，冻结块里只改空白或只改属性也算改动，嵌在引用或列表里的段落只改自己的文字也算改动，没有文字、内容都在属性里的冻结表格删去或加上都算改动，相邻的段落按原来的顺序合成一段不算改动、换了顺序算，冻结块排在它里面的冻结块前面（表格里的代码移到表格前面算改动），冻结块的顺序与个数不能变，容器的文字只算它自己的，遍历超界拒绝。`tests/integration/test_content_canonical_pg.py`：按正文版本的写法（`json.dumps` 以后 `CAST(:ast AS jsonb)`）存进 PostgreSQL 17 再读回来（存的是 `checked` 交回的那一份；可选字段省略与写 null 两种），数换了写法，`checked` 照样通过，版本、块与冻结的哈希都不变。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/__init__.py`、`backend/app/content/canonical.py`、`backend/app/content/fidelity.py`（都是新文件）、`tests/unit/test_content_canonical.py`、`tests/integration/test_content_canonical_pg.py`（都是新的）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-055｜T007 第二片：在有界的子进程里读取原件（WARC、编码、解析器）｜接受

**背景。** 第四片（ADR-050 第 3 条）把抓到的网页存成一条 WARC 1.1 resource 记录（`fetching.warc_record`：最终请求的 URI、开始时间、回复的媒体类型与 charset、去掉内容编码以后的正文），作为资源的原件。T007 要从原件抽取正文。docs/16 第 7 节：PDF、DOCX、HTML 解析在有资源限制的子进程里，禁止网络，超时终止自己的进程组，不能 `pkill python` 杀到其他服务；内存、CPU、解析时间都有上限。docs/17：解析进程不带云或 GitHub 令牌，不挂宿主 home，不访问网络。docs/10 第 3 节：确定性解析器优先，抽取与消毒是两个步骤。后端现在的依赖里没有 HTML 解析器；参考实现 `validation/reference_v2.py`（代码块归一化，T046 的向量 `contracts/vectors/code_block.json` 以它为准）用 BeautifulSoup 的 `html.parser`，`validation/requirements.txt` 固定 `beautifulsoup4==4.14.3`。没有文档或合同指定解析库。

**决定。**

1. **解析器。** 后端依赖加 `beautifulsoup4`，锁在 4.14.3（与 `validation/requirements.txt` 相同；它依赖的 `soupsieve` 锁在 `exclude-newer` 以内最新的 4.1.1），树构建器只用标准库的 `html.parser`，与参考实现相同，以后的代码块归一化（T046）可以照参考实现写。它是纯 Python 的，不在 C 里解析不可信的输入。不用 lxml、html5lib；消毒库（nh3、bleach）也不用：阅读器只接收 AST，不输出 HTML（docs/10 第 7 节）。
2. **读回原件。** `backend/app/content/page.py` 的 `read_record` 只收 `fetching.warc_record` 写出的那种记录：头部是 ASCII，七行依次是 `WARC/1.1`、`WARC-Type: resource`、`WARC-Record-ID: <urn:uuid:…>`（小写的第 4 版 UUID）、`WARC-Date`（`YYYY-MM-DDThh:mm:ssZ`，而且是真有的时刻）、`WARC-Target-URI`（`fetch.request_uri` 写出的那种：http 或 https，有主机（名字、地址或方括号里的 IPv6 地址），可以带端口，没有用户信息，有路径，可以有查询，没有片段；按 `links.absolute_uri` 是绝对 URI，只是路径与查询里不构成转义的 `%` 当作 `%25` 看：抓取按地址原样发出它（`fetch.PATH_SAFE`），服务器接受了，`warc_record` 也就原样写下；主机照原样判断；读回时 URI 照写下的给出）、`Content-Type`（小写的 type/subtype，可以带 `; charset=` 加一个 token；不是 token 的名字照 `warc_record` 的写法是带引号的字符串，只有可见 ASCII 与空格，`"` 与 `\` 前加反斜杠，读回时去掉转义；引号里是 token、空的、别的转义，都不是它写得出的）、`Content-Length`（没有前导 0 的十进制数，按文字与正文的实际长度比较，不转成整数，多长的数字都不会出错）；字段名的写法、顺序、冒号后的一个空格都与写出的一样，没有别的字段；正文后面正好是 `\r\n\r\n`。别的都是 `WARC_INVALID`。它给出 URI、媒体类型（小写）、回复写的 charset 与正文。只有 `text/html` 与 `application/xhtml+xml` 当作网页解析，别的是 `NOT_HTML`（怎么处理由抽取任务那一片定）。
3. **编码。** 取 WHATWG 编码嗅探算法里服务器能做的几步：字节序标记，然后回复写的 charset，然后 HTML 标准对前 1024 字节的预扫描（13.2.3.2，整个照算法做：UTF-16 的 XML 声明开头；注释与别的标记照算法跳过，属性照“get an attribute”读，取第一个声明了标准里有的编码的 `<meta>`（`charset` 属性，或 `http-equiv` 为 `content-type` 时 `content` 里的 charset；声明了标准里没有的编码的 `<meta>` 跳过，接着找下一个），UTF-16 当作 UTF-8、x-user-defined 当作 windows-1252；字节用完时，包括标签被第 1024 字节截断，读 XML 声明的 encoding），都没有就 UTF-8。标签只认 WHATWG Encoding 标准的标签表（`encodings.json`，40 个编码、228 个标签，去掉首尾的 ASCII 空白、只按 ASCII 忽略大小写），Python 自己的别名（`utf_8`、`latin_1`、`cp936`、`u8`）不认，当作没写。每个编码用最接近的 Python 编解码器解码（GBK 与 gb18030 用 GB18030，与标准相同；Big5 用 Big5-HKSCS，Shift_JIS 用 cp932，EUC-KR 用 cp949，ISO-8859-8-I 用 ISO-8859-8，windows-1254 等照名字）；replacement（ISO-2022-KR、HZ-GB-2312 等的标签）整个正文换成一个 U+FFFD（空正文为空），x-user-defined 的 0x80–0xFF 换成 U+F780–U+F7FF。解不出的字节换成 U+FFFD。`encoding` 给出编码在标准里的名字（如 `GBK`、`UTF-8`、`windows-1252`）。
4. **子进程。** 解析由 `python -I -B -m app.content.child <入口> <父进程号> <描述符>` 做（`backend/app/content/sandbox.py` 启动，`child.py` 是子进程）。环境变量只有 `PATH` 与 `LANG`，不带 worker 的任何环境（数据库地址、密钥）。子进程依次：给自己设资源上限并与父进程绑在一起（`child.bound`）；等父进程叫它继续（最后一个参数给出的描述符上读到一个字节 `child.GO`；读到文件结尾或别的，就什么都不读、以 2 结束）；读完输入（只是字节，这时什么都不解析）、加载入口要运行的全部代码（入口的加载函数导入它用到的模块，并把每个编码的编解码器查一遍：编解码器的模块第一次查找时才导入）；封住自己（`child.seal`）；最后才解析。限制是：
   - 资源（读输入以前）：地址空间 1 GiB，CPU 60 秒，写任何文件（包括它的回答）最多 64 MiB（超出时内核结束它，`SIGXFSZ`），核心转储 0，不写字节码。
   - 内核的限制（`backend/app/content/confine.py`；审计钩子只看得到经过 Python 的操作，PEP 578 写明它不是沙箱），分两步。读输入以前（`confine.tie`）：把 `PR_SET_PDEATHSIG` 设为 `SIGKILL`，并核对父进程仍是传来的那一个（已经结束就不解析），worker 被杀或 `os._exit` 时它随之结束；`PR_SET_DUMPABLE` 设为 0：内存里有原件，不留核心转储，同用户的进程也不能 ptrace 它。加载完以后（`confine.seal`）：`no_new_privs` 与 seccomp 白名单（x86_64 的系统调用号）：只放行按描述符读写、定位、关闭、`fstat` 已经打开的文件（输入、回答、`/dev/null`），内存，自己的信号处理，时间与等待，查询自己，结束这几类调用（设限以后实际用到的只有 `write`、`munmap`、`rt_sigaction`、`exit_group`，见第 2 轮审核记录）；`kill`、`tkill`、`tgkill`、`rt_sigqueueinfo`、`rt_tgsigqueueinfo` 的对象只能是自己，`prlimit64` 只能是自己或 0，`clock_gettime`、`clock_getres`、`clock_nanosleep` 只能是固定的时钟（`CLOCK_REALTIME` 到 `CLOCK_BOOTTIME`，自己的 CPU 时钟在内；别的进程的 CPU 时钟以进程号命名，能看出它在不在、用了多少 CPU，不放行）。按名字打开、查找、列出任何文件的调用（`open`、`openat`、`openat2`、`creat`、`stat`、`lstat`、`newfstatat`、`statx`、`access`、`faccessat`、`readlink`、`statfs`、`getdents64`、`getcwd`、`chdir`、`truncate` 等：读不到内容，也看不出文件在不在、多大、什么时候改过，运行时的、worker 的配置、别的工作区的对象、别的进程的 `/proc` 都一样），`fcntl`、`ioctl`（`F_SETOWN` 能让别的进程收到信号），套接字、`fork`、`clone`（线程也不行）、`exec`、`ptrace`、`process_vm_*`、`pidfd_*`、`perf_event_open`、`io_uring_*`、`prctl` 等别的调用都返回 `EPERM`，别的 ABI（32 位 x86）的调用直接杀死它。设限以后它不再加载任何代码。内核设不了其中任何一项（不是 x86_64、`prctl` 失败）就不解析、非 0 结束。
   - 审计钩子（第二层，与 seccomp 一起装上）：拒绝任何套接字、启动或替换进程、向别的进程发信号、以写方式打开文件、`ctypes`。

   它在自己的会话里（自己的进程组，组里只有它：它启动不了别的进程，杀掉它就是终止整个进程组），墙钟 60 秒。父进程启动它以后立刻用 `pidfd_open` 取它的 pidfd，并核对 pidfd 指向的仍是自己的子进程（`waitid(P_PIDFD, …, WNOHANG | WNOWAIT)`），这以后才叫它继续：它已被别的 wait（等任何子进程的那种）回收、号空着（`ESRCH`）或已给了别的进程（不是自己的子进程，`ECHILD`）时，关掉 pidfd、不发任何信号，记为 `PARSER_CRASHED`；为别的缘故取不到 pidfd（内核不支持、描述符用完、关掉父进程那份放行读端时出错、取或核对时被中断）时，不叫它继续：它读到文件结尾，输入一个字节也不读就自己结束，父进程等它结束（不发信号），记为 `PARSER_CRASHED`（中断照样抛出），取到的描述符都关掉。叫它继续（写那个字节）时父进程已经担起杀掉并回收它的责任：写失败（它已结束的除外，它怎么结束的照样看）是 `PARSER_CRASHED`，写失败、写之前或写之后被打断，它都经 pidfd 被杀掉并回收。之后等它（pidfd 可读就是结束了）、结束了或超时了向它发 `SIGKILL`（`pidfd_send_signal`）、回收它（`waitid(P_PIDFD)`），都经过这个 pidfd：pidfd 只指向打开时的那个进程，号以后给了谁都不受影响，所以不向任何进程号或进程组号发信号（不用 `kill`、`killpg`）。等待被外面打断（任务丢了、中断）时也先杀掉并回收它。杀与回收只会因为它已被别的 wait 回收而失败（照下面处理）：pidfd 是自己这个用户、不改身份的子进程的，`pidfd_send_signal` 的 `EPERM`、`EINVAL`、`EBADF` 不会出现，`waitid` 只有 `ECHILD` 与 `EINTR`（Python 自动重试）；不许进程经 pidfd 向自己的子进程发信号或等它的部署环境（seccomp、LSM 的策略）不受支持。上面这些保证针对 `spawn` 调用的函数抛出的异常（错误，或在那里抛出的中断）。异步的异常（信号处理函数抛出的；Python 只在主线程运行信号处理函数）在 worker 里到不了 `spawn`：任务在自己的线程里跑，worker 在所有线程里屏蔽了它的停止信号（`worker.run`）。在信号处理函数会抛出的主线程里（交互运行、测试），它可能落在任意两步之间，可能留下一个一个字节也没读、等着被叫继续的子进程（随父进程结束：死亡信号），一个已被叫继续、过了墙钟还在运行的子进程（CPU 时间与内存的上限照旧，随父进程结束），一个被杀了还没回收的子进程（已结束的，`Popen` 在这个进程下一次启动子进程时回收，前提是没有谁还引用着它的 `Popen` 对象：中断的回溯可能引用着），或没关的描述符；这是已知的边界。`SIGCHLD` 被忽略（内核代为回收）时不启动子进程（`RuntimeError`）；它在被杀以前已被别的 wait 回收时，经 pidfd 的信号到不了任何进程，怎么结束的不知道，记为 `PARSER_CRASHED`。输入与回答都经过父进程自己的临时文件。回答是 ASCII 的 JSON 对象：`{"ok": …}`，或 `{"error": 代码}`，代码必须是这个入口列出的（`child.ERRORS`；`page` 只有 `WARC_INVALID` 与 `NOT_HTML`），别的代码、不是文字的代码都当作回答不对；解码以前逐段扫描，只记位置与计数：字符串都要闭合，字符串以外的部分（括号、冒号、逗号、数字、字面量，连字符串的引号）累计不超过 64 KiB（`sandbox.SKELETON_MAX`），超过就停下、不解码，解出的值与键的个数就不会超过它；嵌套太深、整数的位数超过 Python 的上限、`NaN` 与正负 `Infinity`（不是 JSON）也算回答不对。超时是 `PARSER_TIMEOUT`，超出写入上限是 `PARSER_OUTPUT`，别的非 0 结束是 `PARSER_CRASHED`，回答不是那样的对象是 `PARSER_OUTPUT`。
5. **本片的入口** 只有 `page`：读回原件，给出 URI、`<title>` 的文字（ASCII 空白折叠成一个空格并去掉首尾，U+3000 这样的空白不动）与解码用的编码。下一片把它换成抽取正文。

**代价。** 后端多了两个运行依赖（`beautifulsoup4`、`soupsieve`）。`html.parser` 不是 HTML5 的解析算法，嵌套出错的页面会得到与浏览器不同的树；参考实现也是这样，真实网页的保真由 T099 的评测验收。每次解析都要启动一个 Python 进程（本机约 0.1 秒）。地址空间的上限对 Python 进程是粗略的上限，不是精确的内存用量。内核的限制要求 x86_64、Linux 4.14 以上（`SECCOMP_RET_KILL_PROCESS`），父进程的 pidfd 要求 Linux 5.4 以上（`waitid` 的 `P_PIDFD`），别的环境里解析一律失败（`PARSER_CRASHED`；没有 pidfd 时子进程什么都不读），换架构要另加那个架构的系统调用表。白名单按本机的 CPython 3.12（glibc 2.43）设限以后实际用到的调用、加上同类的按描述符的调用定下；生产镜像的解释器若用到表外的调用，解析失败而不是放过。设限以后加载不了代码：入口的加载函数漏导入的模块，解析时报错，记为 `PARSER_CRASHED`（不会放过）；以后的入口要在加载函数里导入它用到的一切，用到新的调用时加进表里并有用例。有的 C 库用按名字查找的 `newfstatat` 实现 `fstat`，那里封住以后的 `fstat` 失败，所以输入在封住以前读完。`sandbox.spawn` 运行的每个命令都要等父进程叫它继续（`child.main` 等）；不等的命令在取不到 pidfd 时会一直跑到自己结束，父进程一直等它。取不到 pidfd 时父进程按号等子进程结束：若 worker 里另有等任何子进程的代码先回收了它、号又给了 worker 同时启动的另一个子进程，等到的是那一个（只等，不发信号）。pidfd 打开以前的一瞬，若 worker 里另有等任何子进程的代码回收了它、号又给了 worker 同时启动的另一个子进程，pidfd 会指向那个进程：worker 没有这样的代码，这一点不防。编码用 Python 的编解码器，个别字节与标准的索引表不同（比如 windows-1252 的 0x81 在标准里是 U+0081，Python 解成 U+FFFD）；预扫描以外的嗅探（父文档的编码、按语言的默认编码、自动检测）不做。

**验收。** `tests/unit/test_content_page.py`：`fetching.warc_record` 写出的记录（空正文、正文里有 `\r\n\r\n` 与 `WARC/1.1`、任意字节、有无 charset，charset 是 token 或带引号的字符串）原样读回；缺头部、别的版本、别的记录类型、没有或不对的长度、没有结尾、结尾后还有字节、没有目标 URI、字段重复、不是字段的行、头部不是 ASCII，都是 `WARC_INVALID`；缺记录号、日期、类型，记录号不是 UUID、日期不存在或带时区、类型不是小写或带别的参数、charset 的引号写法不是 `warc_record` 写得出的、长度有前导 0 或有几千位、字段换了顺序或写法、多出别的字段、目标不是 http(s) 的绝对 URI（主机不合语法、`%` 以外还有空格）、不是 `fetch.request_uri` 写得出的（主机里有孤立的 `%`、有用户信息、有片段、没有主机、没有路径、端口不是数字；方括号里不是 IPv6 地址（IPvFuture、带区域号）；端口是 0、超过 65535、有前导 0、位数多到转不成整数），都是 `WARC_INVALID`；方括号里的 IPv6 地址与 1–65535 的端口照样读回；抓取原样发出的孤立 `%`（路径与查询里）经 `fetch.request_uri` 与 `warc_record` 往返以后照样读回；编码的选择（`<meta>`、回复的 charset 优先于 `<meta>`、字节序标记优先于两者、1024 字节以后与被它截断的 `<meta>` 不读、注释里与别的属性里的不读、`content` 要有 `http-equiv`、同名属性取第一个、声明了标准里没有的编码的 `<meta>` 跳过、XML 声明、标准的标签表而不是 Python 的别名、UTF-7 与 base64 不用）与解码（去掉字节序标记、坏字节换成 U+FFFD、windows-1254、replacement、x-user-defined），标签表 228 个标签都对到自己的编码，标签到编码的对应与按标准的 `encodings.json` 算出的摘要一致（不从实现生成）。`tests/unit/test_content_confine.py`：按内核的方式运行 seccomp 过滤器：白名单里的调用放行，别的调用（按名字打开、查找、列出文件的各种调用、`fcntl`、`ioctl`、套接字、`fork`、`clone`、`exec`、`ptrace`、`pidfd`、`io_uring`、`prctl` 等）、x32 的调用是 `EPERM`，别的 ABI 杀死，信号与资源上限只对自己，时钟只能是固定的八个（别的进程的、按进程号写的自己的 CPU 时钟、`CLOCK_TAI` 等都不行）。`tests/security/test_content_sandbox.py`：超时的子进程被杀，信号只经 pidfd 发出，回收也经 pidfd（经 pidfd 的等待只算取到了结束状态的，停止状态不算；按进程号或等任何子进程的等待一次也不许，没取到状态的也算：`waitpid`、按号的 `waitid`、`wait`、`wait3`、`wait4`，以及 `Popen` 自己的 `poll`；`spawn` 结束时它启动的 `Popen` 都已知道子进程怎么结束，不留给析构去按进程号等），`spawn` 返回时不留僵尸进程；正常结束的子进程被回收；别的进程不受影响；子进程在自己的会话里；父进程持有的子进程被叫继续，取 pidfd 或核对时失败（描述符用完、内核不支持、中断）、关掉父进程那份放行读端时出错或被打断的子进程什么都不被告知、什么都不发给它、被回收，描述符不留；已经持有以后，叫它继续的那个字节写失败或被打断（写之前或写之后），或写完、开始等它以前被打断，子进程经 pidfd 被杀掉并回收（发的是 `SIGKILL`，回收经 pidfd、不按进程号等），描述符不留，失败是 `PARSER_CRASHED`、打断照样传出；`child.main` 的放行描述符读到文件结尾时以 2 结束、输入一个字节也不读；`child.main` 带一个测试自己的入口运行：第一次读输入时与加载时都已设好资源上限（地址空间、CPU、写入、核心转储，软硬上限都是）、死亡信号、不可转储，还没封住，第一次读时输入还一个字节也没被读过（输入只能经 `child.main` 读的那一处读到，标准输入换成只写打开的 `/dev/null`，经它读、按位置读都出错），加载以前已经读过输入、加载时输入已读完，解析时已封住；设限以后的子进程不能建套接字、连接、解析域名、启动进程（`subprocess`、`os.system`、`fork`、`exec`、`posix_spawn`）、发信号、以写方式打开文件、用 `ctypes`、分配 2 GiB；先读完输入、设限以后能写回答；超出写入上限是 `PARSER_OUTPUT`；子进程看不到 worker 的环境变量；非 0 结束与被信号结束是 `PARSER_CRASHED`；回答的各种不合格式样、入口没列出的代码是 `PARSER_OUTPUT`，列出的代码原样给出；字符串以外超过 64 KiB（包括许多短字符串）、嵌套太深、整数位数太多、字符串没闭合、不是 ASCII、带 `NaN` 或正负 `Infinity` 的回答也是 `PARSER_OUTPUT`，超限的回答在扫描时除解出的文字以外几乎不分配内存，正好 64 KiB 的、很长的字符串、名叫 `NaN` 的字符串照读；只有内核限制、没有审计钩子的子进程（每条都与不设限的同一操作对照，那边能成功）：建不了任何套接字、连不上本机监听的地址，`fork`、`posix_spawn`、`exec` 都不行，向邻近进程发信号、取它的 pidfd、读它的资源上限、把输入的 I/O 信号指向它（`F_SETOWN`）、读它的 CPU 时钟都不行（对自己发信号、设资源上限、写回答、读自己的与固定的时钟、睡眠可以），没有 `fcntl`、`ioctl`，撤不掉 `PR_SET_PDEATHSIG`，按名字打不开、查不到、列不出、改不了任何文件（运行时的、父进程的 `/proc` 也一样：读、写、建、删、改名、链接、截断、`stat`、`lstat`、`statvfs`、`readlink`、`getcwd`、`chdir`、`access`），导入不了没加载过的模块；不是 x86_64、`prctl` 设不了、父进程已经结束时设不了限；启动它的进程（像 worker 那样把自己的号传给它）在子进程设好限、经事先打开的 FIFO 告知以后被 `SIGKILL`，子进程随之结束；子进程在取 pidfd 以前被别的 wait 回收、pidfd 指向的不是自己的子进程、子进程结束以后被杀以前被别的 wait 回收时，都不向任何进程号发信号（最后一种经 pidfd 的信号到不了任何进程）；等待被外面打断时先杀掉并回收它（替代的等待自己有期限）；`SIGCHLD` 被忽略时不启动子进程；入口不对、父进程号不是 ASCII 数字时子进程什么都不做；测试收尾只杀仍是原来那个的进程（pidfd 加启动时间）；审计钩子单独拒绝套接字、进程、信号、`ctypes` 的审计事件；GBK 网页的原件在子进程里读出标题与编码，设限以后的子进程能读出 40 个编码中任何一个的网页；不是 WARC 的原件是 `WARC_INVALID`，不是 HTML 的是 `NOT_HTML`。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/pyproject.toml`、`uv.lock`（`beautifulsoup4`、`soupsieve`）、`backend/app/content/page.py`、`backend/app/content/sandbox.py`、`backend/app/content/child.py`、`backend/app/content/confine.py`（都是新文件）、`tests/unit/test_content_page.py`、`tests/unit/test_content_confine.py`、`tests/security/test_content_sandbox.py`（新）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-056｜T007 第三、四片：把网页清洗成正文块（删什么、哪里是正文、块与属性）｜接受

**背景。** ADR-055 在有界的子进程里读回原件；它的入口 `page` 只给标题，说好下一片换成抽取正文。docs/10 第 2 节定了块的类型与必有的属性（代码的 `raw_code` 与语言、表格的单元格与 span、图片的 `artifact_id`、`alt`、`caption`、链接作为行内标记），第 3 节定了清洗：确定性解析器先删 script、style、表单、导航、推荐容器、追踪像素，按 DOM 位置、可见性、链接密度识别正文；高置信的广告与关注推广可以排除，低置信的默认折叠保留，清洗记录允许恢复，来源与作者署名不当广告删；公众号先处理 `data-src` 等懒加载属性。第 5 节与 docs/19 定了评测：正文保留率 ≥ 99%，明确广告噪声残留 ≤ 1%，误删正文的严重事件为 0。第 8 节：容器的 text 只存自己的文字；树深 ≤ 32、总块数 ≤ 20,000，超限降级并提示，不截断后冒充完整。`contracts/content.schema.json` 的 `attrs` 是开放对象，除了代码、标题、图片的几个属性，没有规定别的属性叫什么；结构操作 `fold`（`contracts/structure_ops.schema.json`）也没有规定折叠记在哪里。`html.parser`（ADR-055 第 1 条）不像浏览器那样隐式结束元素：`<p>a<p>b`、`<li>a<li>b` 会被解析成嵌套。

**决定。**

1. **入口。** 子进程的入口 `page` 换成 `extract`（`backend/app/content/child.py`）：读回原件，不是 HTML 的是 `NOT_HTML`，否则解码后交给 `backend/app/content/extract.py` 的 `extract`，回答 URI、编码、标题、语言、作者、发布时间、块与清洗记录。块的 id 与哈希由子进程算；父进程拼成文档以后照样用 `canonical.checked` 整份核对（抽取任务那一片），不信子进程的输出。超出界限是 `AST_LIMIT_EXCEEDED`，同 `WARC_INVALID` 一样是子进程自己的错误代码；这个入口能回答的错误代码就是 `WARC_INVALID`、`NOT_HTML`、`AST_LIMIT_EXCEEDED` 三个（`child.ERRORS`），别的都是 `PARSER_OUTPUT`。入口照 ADR-055 第 4 条先加载、后封住：加载时导入 `extract` 与它用到的模块，查找 `page.ENCODINGS` 里每种编码的编解码器；入口的错误类型（`canonical.Invalid`、`page.NotAPage`）也在设限、放行、读完输入以后才导入；封住以后只解析，不再打开任何文件。
2. **先把树修成浏览器的样子。** 一个 `p` 直接在另一个 `p` 里、`li` 直接在 `li` 里、`dt` 或 `dd` 直接在 `dt` 或 `dd` 里，就把它连同后面的兄弟节点移到外层元素之后（浏览器在这些地方隐式结束外层元素）。表格里的 `td`、`th`、`tr` 由第四片处理。修正以后的树（浏览器建成的样子）元素嵌套超过 1024 层，整页是 `AST_LIMIT_EXCEEDED`；修正以前 `html.parser` 把省略结束标签的段落、列表项嵌套起来的层数不算（1025 个 `<p>x` 是 1025 个段落）。
3. **删什么。** 删 script、style、noscript、template、title、link、meta、iframe、frame、frameset、object、embed、applet、video、audio、canvas、svg、表单控件（input、button、select、textarea）、nav、dialog；`aria-hidden="true"` 的元素；宽或高写成 0 或 1 的图片（追踪像素）；页面自己标成广告的元素：有 `data-ad`（值不是 `false` 或 `0`），或 class、id 里有一个词正好是广告词（ad、ads、advert、adverts、advertisement、advertising、adsbygoogle、ad-slot、ad-banner、ad-container、ad-wrapper、sponsor、sponsored，不分大小写）。**不删**：用样式（`display:none`、`visibility:hidden`）或 `hidden` 属性藏起来的内容（服务端抓取不运行脚本，公众号正文、“展开全文”的后半段都是这样藏着的，删了就是误删正文）；`form`（ASP.NET 页面用它包住整页），只删其中的控件；正文里的 header、footer、aside（作者署名、来源、注释常在这里）；`pre` 里面的东西（代码原样，D11），只删其中不含页面内容的 script、style、template、title、link、meta，`pre` 自己照上面的规则判断。
4. **清洗记录**（存进 `content_versions.cleaning_report`）：`removed` 按文档顺序列出每个被删的元素：规则（`tag:<名字>`、`hidden`、`advertising`、`tracking_pixel`）、在原页面里的位置（下面第 6 条的定位）与它的文字有多少字符，不存文字本身；script、style、template、title、link、meta 不记（它们不是页面显示的内容）；最多记 1000 条，再多的只在 `removed_more` 里计数；`folded` 列出折叠的块 id。被删的内容都还在原件里，任何时候都能回到原件。
5. **哪里是正文。** 页面里文字最多的 `article`（只数链接以外的文字，任何空白都不数（含 U+00A0、U+3000：显示出多少空白看页面的样式，只有空白的元素也不成段落，第 6 条）；链接里的文字不算；链接是有 `href` 的 `<a>`，没有 `href` 的锚点不算链接；在链接里面的元素，文字全是链接文字，同整页计分时一样），它的文字至少占全页一半时就是正文（全页是整个页面，`</body>` 后面的也算：浏览器把它们放进 body，候选也在整个页面里找）；否则每一个 `main` 与 `role="main"` 的元素（按文档顺序都比）照同样的条件；否则段落（`p`、`pre`、`li`）文字最多的父元素（祖父元素算一半；页面没有 `<body>` 时，页面本身也是父元素，顶层的段落算它的）；什么都没有、或全页没有链接以外的文字时，就是整页。选中的元素落在列表、表格、段落、引用、代码、标题这类块的里面或自己就是这类块时（隔着别的容器也算，`article` 与 `main` 也一样），往上取到最外层那个块外面的容器，整块读。选中的或往上取到的是行内元素时（段落外面包着 `span`、`del`：第 6 条，行内元素不分开文字），再往上取到最近的块、容器或自定义元素，连同它前后的文字整块读；页面用 `role="main"` 标明的行内元素除外，正文就是它（在段落、标题这类块里面也是，外面的行内标记照样加在它的文字上，在标题里的是那一级的标题，隔着引用、列表、`figure` 这类不是容器的块时不是，同第 6 条；包着列表项或直接在列表里的（与列表之间只隔着行内元素），照那个列表读：有序与起始编号、项外的内容归前一项（不包着项的自成一项）、它的标记加在每块上、项外内容的定位是包着它的带标记的元素（主区自己有标记时就是它），列表里它以外的项不算；隔着块、容器、自定义元素或在列表项里的不算，只读它自己；在代码里的不算，代码照原样整块读）。
6. **块。** 正文按文档顺序变成块：`heading`（`attrs.level`）、`paragraph`、`list`（`attrs.ordered`，有序列表合法的 `start` 记在 `attrs.start`：ASCII 数字，可以有负号与前导 0，值在 −2147483648 到 2147483647 之间）与 `list_item`、`code`、`image`、`quote`、`divider`。容器的 `text` 只存自己的文字，它里面嵌套的块之后的文字是它的子段落；标题里不是容器的块（图片、代码、列表、引用、分隔线、`figure`）照样是块，读在标题外面，它前后的文字各是同级的标题，标题里容器（`div`、`p` 等）的文字是标题的文字；包着块、有标记（第 7 条）的行内元素（`<a><img></a>`、`<del>`）当作容器读，它的标记加在它里面每个块的整段文字上（代码块是原文的全部，只有空白的代码没有；正文本身在链接里时也是）；没有标记的（`span`、`b`、没有 `href` 的锚点、不认识的元素，在标题里还有容器与自定义元素）不分开文字，它里面的块前后的文字与它外面的连着读（`<h1>如何<span>使用<img>新的</span>接口</h1>` 是标题“如何使用”、图片、标题“新的接口”）；名称带连字符的自定义元素（网页组件，页面多半把它排成块）在标题以外当作容器读（只有文字、不含块的也是，包在没有标记的行内元素里的也是），标记照容器的办法。列表里不在 `li` 中的内容（页面把子列表直接写在列表里）归前一项，在第一项之前的自成一项；包着列表项的行内元素（`<span><li>`、`<a href><li>`）里的项是这个列表自己的项，元素有标记时标记加在每一项上，它里面项以外的内容照容器读（标记在每块上，`origin.locator` 是包着它的那个元素，几个、套着的各是各的）、同样归前一项；自定义元素包着的项照容器归前一项。块的 id 按文档顺序是 `b_1`、`b_2`……；`origin.locator` 是它在原页面（删除以前、修正嵌套以后）的路径，写成 CSS 选择器（`html > body > article > p:nth-of-type(2)`；标签名按 CSSOM 的 serialize an identifier 转义：`html.parser` 读出的标签名可以含 CSS 另有意思的字符，`my-card.v1` 写成 `my-card\.v1`），超过 2048 字符时留后面的 2048 个；页面没有 `<body>`、文字直接在页面顶层时，是页面的根 `:root`。
7. **文字与行内标记。** 空白按浏览器显示的样子折叠（ASCII 空白，不含 U+00A0、U+3000），`<br>` 是换行（它前后的空格不显示，去掉），首尾的空格与换行去掉，注释不算文字，CDATA 段只在 XHTML（`application/xhtml+xml`）里是文字（XML 的规定；在 HTML 里它是注释），XHTML 的 `pre` 开头的换行也保留（去掉它是 HTML 解析器的规定）。行内标记记在 `attrs.marks`：`{type, start, end}`，偏移按码位、左闭右开，外层在前（区间相同时也是）；`type` 是 `link`（另有 `href`，只留 http、https、mailto 的地址，地址先按浏览器的办法读：去掉其中的制表符与换行，去掉两端的 C0 控制字符与空格（WHATWG URL），什么都不剩的不是地址（不当成页面自己：图片懒加载属性的空占位跳到下一个）；再按 RFC 3986 第 5.2 节对页面的 `<base>`（第一个有 `href`、属于页面的：不在 template、noscript、svg、math 里；它的地址照本条读，要是 http 或 https 的，不合就用 URI）或 URI 解析（`app.links.resolve`，同 `fetch.py` 解析重定向共用）：有协议的原样取、不按页面的地址补全（`https:///x`、`https:x` 不是相对地址），`//` 开头的用它自己的主机（`///x` 没有主机），主机只能是地址自己写的或页面的（没写主机、去掉点段以后路径才以 `//` 开头的 `https:/.//x` 没有主机），空的路径段保留（`images//cover.png`；`urljoin` 会丢掉），`.` 与 `..` 段去掉；http、https 的要有主机：方括号里不带区域（`%`）的 IPv6 地址（IPvFuture 不算，同 `app.links.reached_host`），或者不含任何空白（含 U+3000、U+00A0）、控制字符、`%` 与 WHATWG 不许主机含的字符（`|`、`^`、`\`、`<`、`>` 等，`app.links.FORBIDDEN_HOST`）的名字；端口要是 0–65535 的数字）、`code`（code、kbd、samp、tt）、`sup`、`sub`、`del`（del、s、strike）。上下标与删除线影响意思（`10<sup>9</sup>`、划掉的价格），不能只留文字。超过 4096 字符的地址不留。区间里没有文字、或只有空白（含 U+00A0、U+3000）的标记去掉。
8. **代码。** `pre` 的文字原样（各段字符串与 `<br>` 换行，不含注释），只去掉紧跟 `<pre>` 开始标签的那一个换行（LF、CRLF 或 CR，HTML 的规定，XHTML 不去；在删东西以前判断，删掉的元素后面的换行不算）；语言取 `pre` 或它里面第一个 `code` 的 class 里第一个 `language-x` 或 `lang-x`，转成小写，只收 `contracts/structure_ops.schema.json` 的 `language` 能写的字符。去行号、去装饰、还原换行等归一化是 T046 的事。
9. **图片。** 地址依次取 `data-src`、`data-original`、`data-lazy-src`、`data-actualsrc`、`src` 里第一个 http 或 https 的地址（要有主机与合法的端口，不合的跳到下一个），都没有再取 `srcset`（或 `data-srcset`）的第一项（按 HTML 解析 srcset 的办法：跳过开头的空白与逗号，取到下一个空白为止，去掉结尾的逗号，地址里的逗号保留），记在 `attrs.src`；`data:` 占位图不算。图片在这一步不抓取：`image_state` 是 `missing`、`artifact_id` 是 null，归档由后面的图片一片做；阅读器不直接加载 `src`（docs/10 第 3、7 节）。`figure` 有自己的图片时（不在里面嵌套的 `figure` 里，也不在代码里：代码原样，里面的图片不成图片块），它自己的 `figcaption`（最近的 `figure` 是它，不在别的 `figcaption` 里，也不在代码或标题里：标题里的是标题的文字，第 6 条）只含文字时（不含块，也没有第 7 条的行内标记：上下标、链接这类标记改变意思，说明只是文字；标记按页面写的算，有 `href` 的 `a` 都是，不为判断而解析地址；`figure` 与图注之间、`figure` 外面包着的标记也算；图注在原处读时文字上没有的不算：同第 7 条，区间里没有文字或只有空白的不是标记），它的文字（`<br>` 是换行）是它第一张自己的图片的 `attrs.caption`，每个说明只用一次；没有这样的图片时，说明在原处读成段落；含块（代码、列表、段落、图片、别的 `figcaption`、自定义元素……）或行内标记的 `figcaption` 不当说明，在原处读成块（标记保留，代码照第 8 条原样），每个只读一次。`alt` 折叠空白。
10. **关注推广折叠，不删。** 不超过 120 个字符、含“关注公众号/我们/账号”“扫码关注/添加”“长按识别/扫码”“二维码关注”“点击（上方/下方）（蓝字）关注”“欢迎关注”的段落保留，`attrs.folded` 为 true，id 记进清洗记录的 `folded`。只折叠段落；代码、表格、公式是冻结块，不折叠。以后结构操作的 `fold` 也记在 `attrs.folded`。
11. **元数据。** 标题取第一个不在 svg 里的 `<title>`（空白折叠），没有就取第一个标题块，再没有就用 URI，最多 500 字符；语言取 `<html lang>`，不是语言标签的样子或超过 32 字符就是空；作者取 `<meta name="author">`，最多 200 字符，空的是 null；发布时间取 `<meta property="article:published_time">`，必须是 RFC 3339 的日期时间（ADR-054 的格式检查），否则是 null。
12. **界限**（docs/10 第 8 节）：块的文字超过 200,000 字符、块的子块超过 10,000 个、全部块超过 20,000 个，整页是 `AST_LIMIT_EXCEEDED`，不截断。子进程的回答（块、标记与清洗记录）在字符串以外的部分（引号算在内）至多 4 MiB：ADR-055 第 4 条定的 64 KiB 装不下一页的块（1,023 个普通段落就超过），这里改成 4 MiB（两万个普通段落约 1.3 MB），父进程按它读（`sandbox.answer`）。子进程一边建块一边从下往上累计回答的大小：每个块与每个标记在字符串以外至少占的字节（它们的键，按 `json.dumps` 写出的样子），块的字符串（文字、定位、属性、标记地址）、图片的说明与清洗记录按子进程写出的长度（ASCII 转义，非 BMP 字符 12 字节）；链接的地址到建块时才解析（读文字时、包着块的链接、判断图注时都只记页面写的地址），逐个解析、逐个累计，超过时不再解析下一个，同一个写法的地址只解析一次（包着许多块的链接），没有文字（或只有空白）的链接不成标记、地址不解析；超过 4 MiB（字符串以外）或子进程能写出的 64 MiB（ADR-055 的 `OUTPUT_MAX`），立刻是整页 `AST_LIMIT_EXCEEDED`，不等所有的块建完（包着许多块的链接或删除线，每个块上都有一份标记）；入口写出以前再按整份回答核对这两条（`child.within` 与长度），超过也是 `AST_LIMIT_EXCEEDED`，什么也不写出。
13. **第四片：表格与公式。** 表格成为 `table` 块（单元格的文字、是否表头、`colspan`、`rowspan`、表格说明），补上 `td`、`th`、`tr` 的隐式结束；公式成为 `math` 块（有 TeX 注释时取 TeX，保留原 MathML），行内公式与 `script type="math/tex"`、KaTeX 的写法一并处理。在那以前，表格的各部分当作容器读，公式当作文字读；这两片都不接进任务，没有用户看得到的中间状态。具体属性由第四片的 ADR 增补写定。

**代价。** 这些是启发式规则：广告词、推广的说法只覆盖页面自己标明的与常见的中文说法；藏起来的内容一律保留，菜单的副本之类可能留在正文里（它们多半在正文之外）；正文以外的署名不会进正文；段落中间的图片把段落拆成几块，标题里的图片也把标题拆开；自定义元素一律当容器（不看页面的样式），页面把它排成行内时，它前后的文字也分成几段；`html.parser` 与浏览器建树的其他差异（例如 `<p>` 里的 `<div>`）只在块的层面上纠正了，文字顺序不变。真实网页的效果由 T099 的评测验收（docs/19），这一片只用固定样例与合成样本。`pre` 里的按钮（“复制”）的文字留在代码里。XHTML 页面也用 `html.parser` 读，只照 XML 改两处（CDATA 段是文字，`pre` 开头的换行保留），不换 XML 解析器（要另加依赖与界限）：带命名空间前缀的元素（`<x:pre>`）不认作 HTML 元素，按不认识的元素读（文字留下，代码的换行与缩进按段落折叠）；`title` 这类 `html.parser` 当纯文字读的元素里的 CDATA，定界符留在文字里；这两种写法在真实网页里极少见。父进程读一份在子进程两个上限上的回答（写出 64 MiB、字符串以外 4 MiB），解码的峰值测得约 570 MiB（Python 3.12，tracemalloc，含读进来的字节：字符串以外 4 MiB 全是紧凑的单键嵌套空对象，其余是一个末尾带非 BMP 字符的长字符串；字符串里有一个非 BMP 字符时每个字符占 4 字节；审核在 Python 3.14 上测得约 630 MiB），按各部分估计的上界约 750 MiB（读进的 64 MiB、解码前的文字 64 MiB、字符串至多 4 × 64 MiB、解码一个长字符串时的临时空间至多再一份、对象约 130 MiB），工作进程要按 750 MiB 留内存；块、标记都在 AST 的界限以内、只是标记极多的页面（约十二万个以上），或者链接、删除线包着许多块、标记与地址累计超出上限的页面，因回答超限而整页被拒绝。

**验收。** `tests/unit/test_content_extract.py`：`fixtures/dirty_article.html` 逐块比对（导航、广告、脚本不在；代码逐字符一致；链接的标记；图片的说明与地址；页脚的关注推广折叠）与它的清洗记录；一篇博客与一篇公众号文章（正文用样式藏起来、懒加载图片、二维码推广）的正文保留率为 100%、显示的噪声为 0（显示的文字先按顺序对上黄金正文，对不上的字符都算噪声，不论是哪一种；拆在几块里、只显示一部分、显示两次的噪声照它显示的字符算，样本的每一条噪声单独成块放在任何两块之间、最前、最后都照它的字符数算），逐块显示的正是黄金正文（每块的类型与它自己的文字，没有文字的块也算）、顺序一致、没有别的文字，图片是正文的、在它原来的位置上（从样本的块改出来的错块经同一个比对都不通过：图片挪到末尾、两段并成一段、多一条分隔线、图片自己带上推广文字；噪声拆在一块之内或两块之间、显示两次也找得到，黄金正文拆在两块里、中间还夹着噪声时，正文不算噪声）；正文的选择（够大的 article、main、role=main、后面的 main 与 role=main 也比、没有 href 的锚点的文字算正文、链接里的链接只扣一次、链接里与链接之间的空白不算（两个链接之间的空格夹在文字中间时也是，article、main、段落的父元素各一）、`</body>` 后面的 article 不压过 body 里的正文、全页没有链接以外的文字时是整页（空的 article、只有链接或图片的 main 与 article）、只有 U+00A0 的 article 不算文字、两个链接之间只有 U+3000 或 U+00A0 也不算、只有 U+00A0 或 U+3000 的段落不给它所在的候选加分、文字里的空格不算分、链接里的 article、main 与段落不算正文、没有 `<body>` 时顶层的段落、段落最多的父元素、不停在列表上、隔着容器落在引用、列表、定义列表里时取到外面，article 与 main 在引用、列表里或自己是 `pre` 时也是，标题里隔着容器的引用、列表把整个标题读进来；段落外面包着行内元素（有标记、没有标记）时取到外面的块，连同前后的文字，自定义元素与 `role="main"` 的行内元素不往外取，`role="main"` 的行内元素在段落里（外面再包着有标记、没有标记的行内元素）也不往外取、外面的标记留在它的文字上，在标题里是那一级的标题，隔着引用、列表、`figure` 在标题里的不是标题，包着列表项或散在项之间的照那个列表读（编号、项外内容、标记、定位，列表里别的项不算），隔着容器、自定义元素或在列表项里的只读它自己，在代码里的整块读代码）；第 3 条列出的每个标签与每个广告词（class 与 id）各自删掉并记下、不记的标签、记录的上限；藏起来的内容、`data-ad="false"`、不是广告词的 class、表单里的内容、正常尺寸的图片都保留；空白折叠、换行、各种行内标记及其偏移、外层在前（区间相同时按嵌套，非 BMP 字符按码位）、链接与删除线包着图片、标题、段落与代码时标记加在各块上（代码的原文不变；找到的正文在删除线里时也是）、空标记与只有空白的标记去掉（只有空白的代码外面的也是）、`<br>` 前的空格去掉（推广折叠的长度边界上也是）、`<base>`、http 的页面、链接、图片与 `<base>` 同 https 的一样留下、地址的长度、没有主机或端口不合的地址不当链接（同协议不写主机的 `https:///x`、`https:x`、`///x`，主机里有空白（含 U+3000、U+00A0、U+2028）、控制字符或 `%` 的）；地址里的制表符与换行去掉、两端的控制字符去掉；按 RFC 3986 解析（空路径段保留、`.` 与 `..` 段去掉、`<base>` 原样、没有路径的 `<base>`、片段）；去掉点段以后才像有主机的地址（`https:/.//x`、`https:/a/..//x`）与主机含 `|`、`^`、`\`、`<`、`>`、方括号的地址不当链接、图片跳到下一个、不当 `<base>`，方括号里的 IPv6 地址是主机，IPvFuture 与带区域的不是；没有 `<body>` 时顶层文字的定位是 `:root`；template、noscript、svg、math 里的 `<base>` 不算；CDATA 段在 XHTML 里是文字（代码原样），在 HTML 里不是，XHTML 的 `pre` 开头的换行保留；隐式结束的段落、列表项与定义列表（各 1025 个也不超过嵌套的界限）；标题里的图片（前后的文字是同级的标题，容器的文字是标题的，标记留在标题上）；段落里的块、包着图片的行内元素（有标记的当容器读，没有标记的不分开文字，自定义元素在正文里当容器（只有文字的、包在没有标记的行内元素里的也是，里面的推广折叠、前后的正文照样显示）、在标题里是标题的文字，标题里也是，没有 `<title>` 时整个标题是页面的标题）；列表的编号（十位数、前导 0、32 位整数的两端与超出）、项之间的内容、包在行内元素里的项（在开头、中间、包着项以外的文字；有标记的标记在每一项与项以外的每块上，项以外的块的定位是包着它的元素，几个、套着的各是各的）、自定义元素包着的项归前一项、直接套着的列表到嵌套的界限也是读完或按界限拒绝，不是栈溢出；代码的原文（`pre` 里的广告 class、`aria-hidden`、控件都不删，script 与 style 删）、第一个换行（LF、CRLF、CR，只此一个，控件、注释与删掉的 script、style、template 后面的不算）、语言；图片的五个懒加载属性逐个按顺序、没有主机或端口不合的地址跳到下一个、`data:`、`srcset`（地址里的逗号）、不收的协议；`figure` 的说明（含代码的 `figcaption` 在原处读成代码；嵌套的 `figure` 各用各的说明，每个只用一次；`<br>` 是换行；没有图片接住时在原处成段、标记保留；带上下标、链接的 `figcaption` 在原处成段、标记保留，有图片时也是，`figure` 里包着图注的链接、删除线（隔着容器也算）同样；段落包着的、`figcaption` 里的与代码里的 `figcaption` 在原处读、只读一次，含自定义元素的 `figcaption` 在原处读成块，标题里的（隔着行内元素也是）是标题的文字；空链接与只有 U+00A0 的链接不让图注改在原处读）；推广折叠的长度边界；id 的顺序、定位按删除前的页面、定位里的标签名按 CSS 转义（`.`、`:`、引号；非 ASCII 原样）、同样的输入同样的输出；标题、语言、作者、发布时间的取法；嵌套层数、块数、文字长度、子块数在界限上通过、超出一个就拒绝（界限按本 ADR 写的数字，不取实现里的常量）；标记包着许多块、超出回答上限的页面在建块的过程中就拒绝，长 `<base>` 路径展开到两万张图片的地址上（转义以后超过 64 MiB）也是；一段里一千个链接、一千个带链接的图注在逐个解析地址的过程中就拒绝，没有文字或只有空白的链接、包着空块的链接与包着空 `body` 的链接的地址不解析，包着一百个段落的链接的地址只解析一次。每个结果都通过 `canonical.checked`。`tests/security/test_content_sandbox.py`：子进程的 `extract` 入口清洗 GBK 网页；封住以后每种编码的网页都能读；入口的错误代码就是那三个；超出界限是 `AST_LIMIT_EXCEEDED`（1024 层直接套着、末层有文字的列表也是，不是子进程崩溃）；两万个块的页面经父进程完整读回；回答超过 4 MiB 的页面（十五万个标记）是 `AST_LIMIT_EXCEEDED`，差一点到 4 MiB 的（十二万个标记）完整读回；512 层删除线包着两万个段落、4096 字符的链接包着两万个段落、4000 个非 BMP 字符的 `<base>` 路径展开到两万张图片上、展开到一段里的七万个链接上，都是 `AST_LIMIT_EXCEEDED`，不是子进程崩溃，七万个没有文字的链接照样读出；XHTML 的 CDATA 经入口读成代码，HTML 的不是；没放行的子进程不加载入口与它的错误类型；父进程与子进程的上限都是 4 MiB；没有的入口（`page`）是 `PARSER_CRASHED`。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/extract.py`（新）、`backend/app/content/child.py`、`backend/app/content/sandbox.py`（回答的上限）、`backend/app/links.py`（RFC 3986 的解析，从 `backend/app/fetch.py` 挪来，两处共用）、`backend/app/fetch.py`、`tests/security/test_fetch.py`、`tests/unit/test_content_extract.py`（新）、`tests/security/test_content_sandbox.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值；`attrs` 里的新属性名由本 ADR 定下。

## ADR-057｜T007 第四片：表格与公式成为块（单元格、排版用的表格、TeX 与 MathML）｜接受

**背景。** ADR-056 第 13 条把表格与公式留给第四片，属性由第四片写定。docs/10 第 2 节：表格保留单元格与 span，合并单元格不能悄悄摊平；数学保留原始 TeX 或 MathML，不猜截图里的公式。docs/36 第 4 节与 ADR-054：`table`、`math` 是冻结块，冻结的是类型、文字与全部属性。参考实现的测试（`validation/test_reference.py`）把表格的单元格写在 `attrs.cells`。老网页常用表格排版整页，单元格里是整篇文章；数据表的单元格也常包着 `<p>`。

**决定。**

1. **隐式结束。** 单元格（`td`、`th`）直接在单元格里、行（`tr`）直接在行或单元格里、分组（`thead`、`tbody`、`tfoot`）与表格的说明和列（`caption`、`colgroup`、`col`）直接在分组、行或单元格里，照 ADR-056 第 2 条移出来，一层一层直到不在里面为止（浏览器在它们开始时结束还开着的分组、行与单元格）；列组（`colgroup`）里只有列（`col`），从第一个别的内容起，连同后面的，移到列组之后（浏览器在那里结束列组；空白与注释移出来，同留在里面一样什么也不显示）。
2. **排版用的表格。** 表格自己说是排版（`role` 为 `presentation` 或 `none`）、只有一个单元格（删掉的部分照第 3 条留下的空单元格也算：表格照页面写的）、某个单元格里有表格或标题（公式里的与代码里的不算：公式整体读，见第 4 条；代码是原样的文字，ADR-056 第 8 条）、或某个单元格的文字（照第 3 条取：公式的注释不算，图片的 `alt`、块之间的换行、代码的空白都算）超过 1000 个字符，就是排版用的表格，照 ADR-056 按容器读（行与单元格都是容器；在标题里同其他容器一样，它的文字是标题的，ADR-056 第 6 条，其中不是容器的块照样单独成块）。其余的是数据表，成为一个 `table` 块。公式里的表格（公式的 MathML，第 4 条）与代码里的表格（原样的文字，ADR-056 第 8 条）两样都不是，不判断，也不量它的单元格。选正文时（ADR-056 第 5 条），数据表与它的单元格、行、分组、说明同列表一样不能是正文，往外取；排版表格的这些部分都是容器，可以是正文，也不让正文往外取。
3. **数据表的块。** 行是表格里（直接或在 `thead`、`tbody`、`tfoot` 里）的 `tr`，按文档顺序；不在 `tr` 里的连续单元格自成一行（浏览器如此），分组（`thead`、`tbody`、`tfoot`）的开始与结束、表格的说明与列（`caption`、`colgroup`、`col`）都结束这一行，表格里别的不在单元格里的内容与注释不结束（浏览器把那些内容移到表格之前，这一行接着）；没有单元格的行不记（跨在它上面的单元格少跨这一行，见下）。表格的行、单元格、分组、说明与列照 ADR-056 第 3 条删掉时（隐藏、广告：内容删掉并记录）留在原位，是空的：行与分组照样在原处结束这一行、这一组，跨度照样跨过它（删空的行没有单元格，不算），删掉的单元格是一个空单元格（`colspan`、`rowspan` 照留），后面的单元格不挪进它的列；不在表格里的行与单元格删掉时不留，公式里的表格（它是公式的 MathML，照原样，第 4 条）也不留。`attrs.cells` 是行的列表，每行是单元格的列表，每个单元格是 `{text, header}`（`header` 表示是 `th`），`colspan` 大于 1 时记下（只认 ASCII 数字，前导的 0 不算，最多 1000，同 HTML；数字再长也按上限，不出错）；`rowspan` 记它在浏览器里实际跨的、记下的行数，大于 1 时记（docs/10 第 2 节：合并单元格照原样）：读法同 `colspan`，最多 65534，0 跨到所在分组的末尾，跨不过所在分组的末尾，没有单元格的行不算；分组是 `thead`、`tbody`、`tfoot` 各自，直接在表格里的连续的行（`tr` 与隐式的行）是一组（浏览器的隐式 `tbody`），到下一个分组、说明或列为止；有行内标记时记 `marks`（ADR-056 第 7 条）。`attrs.caption` 是表格的各个 `caption`（照第 1 条移出来的也是）按文档顺序各读一次，各自照图注的规则取文字（各自去掉首尾的空白与换行），有文字的之间一个空格（ADR-056 第 9 条：空白折叠，`<br>` 换行，公式取第 4 条的文字，行间与行内的 TeX 都是中间原样（说明不留标记，没有别处留它的原文），它的 MathML 受第 7 条的界限；不留标记；其中的代码取它原样的文字，里面的公式是代码的文字，不读成公式，同其他文字一样折叠），空的不记。块的 `text` 是各单元格的文字，单元格之间一个制表符，行之间一个换行。单元格的文字照段落的规则取，另外：其中的块元素（行间公式也是，它的 TeX 照第 4 条中间原样）另起一行，`pre` 原样保留（首尾的空白也保留，加 `code` 标记，标记不去掉首尾的空白；没有文字的不加标记，同空段落一样是块：夹在文字中间时另起一行，在开头或末尾不留换行，只有开头换行的 `pre` 同样），图片取它的 `alt`，在文字中，不另起一行（比较表里的对勾常是图片）；标题里的图片照 ADR-056 第 6 条是单独的块。表格外面有标记的行内元素（链接、删除线包着表格）的标记加在每个单元格的整段文字上（ADR-056 第 6 条：标记在它里面每个块的文字上）。表格、分组与行里不在任何单元格中的内容（浏览器把它显示在表格之前，连在一起）成为表格之前的块，照浏览器显示的连着读（不同行里的可以连成一段，块照样分段），每一段的定位是包含这一段显示文字的内容的最近的元素（内容是表格里不在单元格中的节点：为了其中的块读穿的行内元素算它自己，不算它里面的；ADR-056 第 6 条：在一行里的是这一行，在几行里的是它们的分组或表格；只显示空白或什么也不显示的不算：注释、空的元素与公式、只有空白的文字），只有 ASCII 空白的文字留在表格里，不显示（U+00A0 不是 ASCII 空白，同其他文字）；没有一行的表格只留这些内容。数据表读成文字的（单元格、说明）里的图片不成块（列照第 1 条只有列），图注里的也不当图片的说明：图注只给读成块的图片，没有就在原处读出（ADR-056 第 9 条）。
4. **公式块。** `display="block"`（不分大小写）的 `<math>` 是 `math` 块：有公式自己的 `application/x-tex` 注释（不分大小写；只有空白的不算，取下一个；嵌在里面的公式的、注释载荷里的都不算；注释的文字也只算它自己的，里面的公式与注释的不算）时 `text` 是这段 TeX（去掉首尾空白，中间原样），`attrs.notation` 为 `tex`；没有时 `text` 是公式显示出来的文字（不含各种注释，空白折叠），`notation` 为 `text`；两样都没有就不成块。它是块，不是容器，同图片一样：在标题里单独成块，读在标题外面（ADR-056 第 6 条），图注里有它的就不当图片的说明（ADR-056 第 9 条），包着它、没有标记的行内元素不分开文字（读穿多层这样的元素时，每个元素里有没有块只找一次，公式与代码里不找），有标记的（链接、删除线）把标记加在公式的整段文字上（ADR-056 第 6 条）。公式整体读：注释里的 HTML 元素不是块，公式与它里面的元素都不能是正文（ADR-056 第 5 条往外取），选正文计分时公式只算它读出的文字（TeX 或显示的文字），一次（每个公式只读一次，不论候选多深）；`pre` 里的公式是代码，按它照原样的文字算。`attrs.mathml` 是页面原有的 MathML 标记（序列化的 `<math>` 元素，清洗以后的：照 ADR-056 第 3 条删掉的不在里面，也不换上别的）。MathML 是数据，阅读器只按 MathML 白名单渲染（T008），不当作 HTML 插入。
5. **行内公式。** 不是行间的 `<math>` 在段落里，文字同上（TeX 的空白也折叠），加一个行内标记 `{type: "math", start, end, notation}`，页面有 MathML 时另带 `mathml`；没有 MathML（第 6 条的脚本）时另带 `tex`，是 TeX 原样（只去掉首尾空白），段落文字里的已折叠，从它取回原文；`tex` 同 `mathml` 计入回答的大小。
6. **页面的其他写法。** `<script type="math/tex">`（MathJax 2 预处理过的页面；类型是 `;` 之前的部分，去掉首尾空白、不分大小写，正好是 `math/tex` 才算；参数里有 `mode=display`，名字与值都去掉首尾空白、不分大小写，是行间公式）在清洗时换成只带 TeX 的公式，没有 `mathml`；隐藏或广告的照 ADR-056 第 3 条删掉并记录，`pre` 里的照 ADR-056 第 8 条当脚本删掉，别的公式里的同样当脚本删掉（它在外层公式的 MathML 里，不换成公式）。KaTeX 的行间公式（`.katex-display`）在清洗之后，它里面的第一个 `<math>` 就地标上 `display="block"`（这一处 `mathml` 因此多了这个属性；在别的公式里的不标：它是外层公式的 MathML，照原样，长度也照原样），定位是这个 `<math>` 自己的；包装里别的内容照常读，不丢；KaTeX 渲染出的 HTML 是 `aria-hidden` 的，照 ADR-056 第 3 条删掉并记录；包装本身隐藏或是广告的，整个删掉并记录；`<math>` 在 `pre` 里的（包装是 `pre`、在 `pre` 里或包着 `pre`）是代码，照 ADR-056 第 8 条原样读，这个标记不起作用。换上的脚本公式的定位是被换掉的脚本在页面里的位置。
7. **界限。** 正文里（代码里的除外：它是原样的文字）任何一个页面原有的公式，MathML（第 4 条：清洗以后的）超过 200,000 字符，整页是 `AST_LIMIT_EXCEEDED`（同块的文字），不截断：选定正文以后统一查一遍，不论公式显示什么、成不成块或标记、在哪里读（表格与图片说明里的、没有一行的表格里的也算）；公式里嵌的公式在外层的 MathML 里。单元格的文字与标记、公式的 MathML 照 ADR-056 第 12 条边建边计入回答的大小（单元格的文字算两份：单元格的与表格 `text` 的，连同之间的制表符或换行；链接的地址建单元格时才解析），超出就拒绝，后面的单元格不再建；表格的文字（单元格的文字连同之间的制表符或换行）也边建边量，超过块的文字上限（200,000 字符）就拒绝：单元格的文字（连同它前面的制表符或换行）放不下时，在解析它的地址以前拒绝，后面的单元格不再建。段落（标题、引用、列表项）的文字超过这个上限时，在找标记的首尾以前就拒绝；只有空白的（各种空白）不算文字，不拒绝：不成段落，引用与列表项的文字为空，子块照留（单元格的照第 3 条，同单元格的文字）。说明不是块的文字，不受这个上限（回答的大小限制它）：图注是否有标记，数一次它的空白就知道，不找标记的首尾；图形里没有图片时不判断，图注在原处读。

**代价。** 排版表格的判断是启发式的：数据表里有超过 1000 字的单元格会按容器读（文字不丢，结构变成段落）；只有一个单元格的数据表同样。数据表单元格里的列表、段落只留下换行，代码只留文字与标记，图片只留 `alt`，不成为单独的块（它们在冻结的表格里）；数据表说明里的同样只留文字（图片什么也不留）。KaTeX 以外的前端排版（MathJax 3 的 `mjx-container`）在服务端抓取的页面里通常还是原始的 TeX 文字，按文字保留，不猜。

**验收。** `tests/unit/test_content_tables_math.py`：数据表的单元格、表头、`colspan`、`rowspan`、链接标记、说明与 `text`；隐式结束的单元格与行、不在行里的单元格、各分组里的行、空行；不在单元格里的内容在表格之前；span 只认 ASCII 数字且有上限；单元格文字的换行、列表、代码、图片的 `alt`、上标；隐式的行在分组的开始与结束处断开；前导 0 与超长数字的 span；单元格里的代码首尾空白与另起一行、行间公式另起一行；`role`、一个单元格、嵌套的表格、标题（公式里的不算）、超长单元格（1000 字的边界上两侧，按单元格的文字：注释、`alt`、换行、代码空白）都按容器读；数据表单元格、说明、列与公式里的图片不收图注，单元格与公式里的图注不当说明；数据表的单元格不是正文、排版表格的可以是（它的行与分组也不让正文往外取）；表格外面的链接与删除线的标记在每个单元格上（只有空白的单元格没有）；标题里的行间公式单独成块、图注里有行间公式的不当说明；单元格与行内公式的 MathML 边建边计入回答的大小（回答只有 10,000 字节时两侧各一；超出时后面的单元格与地址都没有建，只有空白的链接不解析，表格外的链接只解析一次）；KaTeX 的行间公式（TeX 原样、MathML、定位）、只有 MathML 的公式（显示的文字、不含注释）、空公式不成块；行内公式的标记（TeX 折叠、MathML）；`math/tex` 脚本的行内与行间公式（只有 TeX、定位；相近的类型与参数不算）；`pre` 里的两种写法原样；隐藏、广告的公式与 KaTeX 的渲染副本删掉并记录；只有空白的 TeX 不算；公式注释里的块、正文候选与计分；行间公式上的外层标记；超长的 MathML 整页拒绝（显示为空的、表格说明里的、图片说明里的、显示为空的图注里的、没有一行的表格说明里的；恰好 200,000 字符保留，多一个拒绝；正文以外的不拒绝）；表格说明的文字。第 2 轮补：省略结束标签的分组（嵌套的、带 span 的）逐行核对；说明、列结束隐式的行，注释、段落与 U+00A0 的文字不结束；KaTeX 包装与 `pre` 的两个方向（代码逐字符）、包装里别的内容照常读、渲染副本里的公式在前时标的是删掉副本以后的第一个；公式自己的 TeX（内层的公式在前也不算，注释里的不算；公式里的注释不是显示的文字）；行内脚本公式标记上的 `tex`（百分号注释的换行、连续空格）；代码里的公式按代码计分（代码里的候选也是）、正文只含公式时按读出的非空白文字计分一次（5 对 4 选公式，3 对 4、带两个空格的 3 对 4 选 main），每个公式只读一次；代码里超长的 MathML 不拒绝；单元格里包着 `pre` 的链接与删除线不裁进代码，外层在前；图注只在公式注释里有块时仍当说明。第 3 轮补：省略 `</colgroup>` 的列组（后面是分组、行或单元格）、分组里与行里的说明和列、列组里别的内容在表格之前（图片收图注）；跨没有单元格的行、0 跨到分组末尾、跨不过分组、直接在表格里的行是一组、说明与分组结束这一组的 `rowspan`，`rowspan` 读到 65534 为止；说明里的代码原样（公式不读成公式，超长的 MathML 不拒绝）；TeX 注释里的公式（它的 TeX 与显示的文字）、注释与 HTML 注释都不算它的文字；行里只有 ASCII 空白的文字不显示；没有文字的 `pre`（含只有开头换行的）不留换行；512 层标记包着两万个换行的单元格，标记的首尾一趟找完（数 `_Inline.done` 执行的指令数，不计时）；单元格里的地址、行内脚本标记的 `tex` 计入回答的大小（只差这一项的两页，一收一拒）。第 4 轮补：删掉的部分留在原位（广告行、隐藏行、跨度中间的行、广告分组、隐藏说明、删掉的单元格，都有清洗记录）；夹在文字中间的空 `pre` 同空段落一样另起一行；表格的几个说明依次连起来（两个、第一个为空、从单元格里移出来的）；公式里的 KaTeX 不标（在代码里与不在代码里，外层的 MathML 原样，恰好 200,000 字符保留）；不在单元格里的内容的定位（行里、分组里、表格里、两行连成一段、几行中的一行）；标题里的数据表单独成块（直接、隔着没有标记的元素、链接、删除线；标记在单元格上，页面标题是前一段标题）；512 层标记包着两万个 U+3000 或 U+00A0，标记里有没有文字一趟算完（数正则查找过的字符）；表格的文字边建边计（回答只有 10,000 字节时，六个 1000 字的单元格之后，第七个的地址不解析；一行里多一个单元格，回答多算它的键、两份文字与前面的制表符）；不在表格里的单元格与行删掉不留位置。第 5 轮补：公式里的 `math/tex` 脚本不换成公式（外层的 MathML 是去掉脚本的原文，恰好 200,000 字符保留，多一个拒绝）；超过上限的段落在找标记的首尾以前拒绝（恰好上限的保留）；表格的文字超过 200,000 字符时后面的单元格不建（恰好 200,000 的保留）；标题里的排版表格（自己说是排版、只有一个单元格）是标题的文字，其中的图片单独成块；不在单元格里的内容被块分开时各段各自的定位，别的行里的注释不算；几个说明各自读（首尾的换行、只有换行的说明、说明里的换行）；删掉的单元格自己的 `rowspan` 与 `colspan`，每一条清洗记录（规则、定位、字数）；回答 10,000 字节时 80 个单元格的表格保留（表格的文字不重算）；每个用例的结果都通过 `canonical.checked`。第 6 轮补：公式里的表格删掉的行与单元格不留位置（外层的 MathML 是去掉它们的原文，恰好 200,000 字符保留，多一个拒绝，清洗记录照留）；只有 U+3000 或 U+00A0 的超长段落（有标记与没有）不成段落，不拒绝整页；带标记的超长图注在找标记的首尾以前拒绝（没有图片时不判断，有图片时只数一次空白）；超过上限的图注与表格说明照样保留；表格的文字恰好到上限以后，同一行与下一行的单元格都在解析地址以前拒绝；定位不看只有注释、空链接、空公式或只有空白的别的行；排版表格的行在 `thead`、`tbody`、`tfoot` 里时，单元格照样是正文，不往外取到表格。第 7 轮补：表格说明里的行间与行内公式（MathML 与 `math/tex` 脚本）的 TeX 逐字符原样（百分号注释后的换行、连续空格）；只有 U+3000 的超长与恰好上限的引用、列表项（有子段落与没有）不拒绝，文字为空；公式注释与代码里的表格不量单元格、不读其中的公式，排版表格里的数据表照样判断；表格的文字恰好到上限以后，带链接的超长单元格在解析地址以前拒绝；单元格的键按回答字符串以外的字节边建边计（只降低这一条界限：多一个单元格多的字节同 JSON 样本，超出时后面的地址不解析，不超出的对照）；只有空白、包在有标记的元素里的图注照样是图片的说明（换行、U+3000）；图注有没有标记按去掉开头空白以后的文字判断（开头有空白、结尾一个字的链接是标记，粗体的空格不是）；标题的文字在包着图片的元素里时定位是标题；自己说是排版、没有单元格的表格是容器。第 8 轮补：单元格的代码里有表格或标题时表格照样是数据表（两个单元格与代码标记都在）；读穿的行内元素里有空的行间公式或图片时，前后的文字定位在行上；512 层没有标记的元素包着一个块与两万个换行，块在前与在后，判断块的次数都不超过每个元素几次（数 `_is_block` 的调用，不计时），在哪里读就按哪里判断（标题外面包着卡片链接时，标题里删除线中的容器仍是标题的文字）；有外层删除线的、只有空白的图注照样是说明，开头的 `<br>` 去掉以后再判断图注的标记（逐个用变异核对）；标题里与带说明的、自己说是排版而没有单元格的表格（同没有行的数据表区分开）；单元格只有 U+00A0、U+3000、空格的代码时文字照原样，只有 ASCII 空格的为空；代码与 `math/tex` 脚本公式的文字恰好 200,000 字符保留，多一个拒绝（建块时的上限）。第三片的测试照样通过。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/extract.py`、`tests/unit/test_content_tables_math.py`（新）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。补全 ADR-056 第 13 条；不改接口、表、列、命令、枚举值。

## ADR-058｜T007 第五片：抽取任务从原件建首个正文版本｜接受

**背景。** ADR-050 第 1 条：资源在抓取期间与抓到以后都是 `partial`，正文版本由 T007 建。ADR-055、056、057 做好了子进程里的 `extract` 入口；ADR-056 第 1 条把“父进程拼成文档以后照样用 `canonical.checked` 整份核对”留给抽取任务这一片。docs/09 第 1 节：慢路径 INTENT → FETCH → EXTRACT …；第 2 节：资源的 `ready` 是“该资源类型要求的基础产物可用”；第 3 节：去重键是阶段、项、输入哈希与管线版本；第 4 节：已存的原件不被重试覆盖，取消任务以后迟到的结果不能激活任何版本。docs/16 第 3 节：数据修改与下一阶段的任务在同一事务写入。docs/06：`content_versions` 的 `source_hash` 对抓取来的版本取原件的哈希，同一资源、`source_hash`、`parser_version`、`pipeline_version` 唯一，真正同内容复用旧版本；版本激活在同一事务里更新 `current_version_id`、`revision` 加一；`version_artifacts` 登记版本引用的原件与图片。docs/05：正文的幂等由资源、`source_hash` 与 `parser_version` 控制。`contracts/content.schema.json`：文档的 `source.captured_at` 必填。docs/31 第 5 节与 T007 的第 4 步：回执上这一项的标题先是链接，取到以后换成网页标题；回执跟进一次存入直到它结束（`frontend/apps/web/src/ingest.ts`）。

**决定。**

1. **何时排抽取任务。** 抓取任务把原件存下、资源指向它的那个写回里（`fetching._kept`），在同一事务里排一个 `extract` 任务：载荷 `resource_id`、`item_id`、`artifact_id`（只放引用），任务行带 `ingestion_id` 与 `item_id`，去重键 `extract:<item_id>:<原件的 SHA-256>:<抽取版本>`，至多 3 次。资源已不要原件（ADR-050 第 2 条）时不存原件，也不排，项照旧结束。`refreshResource` 重新抓到的（ADR-052）走同一个写回，同样排。
2. **项等抽取。** 存下原件时这一项留在 `processing`，由抽取任务结束它：抽取以后、不必抽取、失败到底，都是 `succeeded`（链接与原件都在），存入随各项计算。理由：回执跟进一次存入直到它结束；项若在抓取时就结束，回执在取到网页标题以前就停了，标题换不过来（第六片）。这一条改 ADR-050 第 1 条（项由抓取任务结束）与第 4 条（取到时项 `succeeded`），以及 ADR-052 第 4 条（重新抓到时项 `succeeded`）。
3. **管理员的操作与撤销**（照 ADR-050 第 4、5 条对抓取任务的做法）。
   - 管理员取消一个还没有结束的抽取任务以后，没有处理器再结束这一项：`getIngestion` 把它显示为 `cancelled`，存入按各项显示的状态计算；撤销照这样判断。
   - 一项有抽取任务时，显示跟随抽取任务，不再看抓取任务（那时它已成功）。抽取任务按去重键读：项、资源现在指向的原件的哈希、抽取版本。回执与撤销用这同一个规则找它（撤销也不按项找）：资源不在了、不再指向原件或指向了别的原件时，两者都找不到它，这一项照抓取任务显示与判断（`processing`），可以撤销。
   - 管理员重试失败的抽取任务时项已经结束（`succeeded`），不改回；成功时照第 6 条写版本。
   - 存入还有项在等抽取时可以撤销（`getIngestion` 是 `processing`）：它没有结束的任务（含抽取任务）一起取消，运行中的抽取的写回整个回滚，项 `cancelled`，资源照 ADR-050 第 5 条处理。
4. **一次尝试。**
   - 先读资源。下列情形不抽取，任务成功，这一项结束为 `succeeded`：资源不在了、不再是文章、指向的原件不是载荷里的那一个、已有正文版本（`current_version_id` 不空）。回收站里的资源照样抽取：它可以恢复，恢复以后就有正文。
   - 再找同一原件（按它的哈希）、解析版本与管线版本的版本（docs/09 第 4 节：先找有效的产物）。已核对的（`validated`）不读原件、不起子进程，照第 6 条用它；不是已核对的（`candidate`、`rejected`）占着新版本要用的键，不激活，任务失败（`version_not_validated`），失败到底照第 7 条。
   - 再读原件（`storage.read`，核对大小与哈希）。存储读不了时照任务的退避重试（`storage_unavailable`）；原件不可用、损坏时任务失败（`original_unavailable`、`original_corrupt`）。
   - 原件交给子进程的 `extract` 入口。`PARSER_TIMEOUT` 照退避重试。子进程的别的错误代码（`WARC_INVALID`、`NOT_HTML`、`AST_LIMIT_EXCEEDED`、`PARSER_CRASHED`、`PARSER_OUTPUT`）对同一个原件再试也一样，任务直接失败，错误码就是它。回答嵌套得深到父进程读不了的，也是 `PARSER_OUTPUT`。
   - 解析以前把网页里的 U+0000 换成 U+FFFD：HTML 的分词在标签名、属性、注释与原样文字（脚本、样式等）里就这样换；换而不删，网页照它写的样子分词，不会拼出新的标签或字符引用（`<scr`、U+0000、`ipt>` 不成为 script，`&am`、U+0000、`p;` 不成为 `&`，`<pre>` 后面先是 U+0000 再是换行时换行照留）；版本的 `jsonb` 也存不下 U+0000。这一条补全 ADR-056。
   - 父进程把回答拼成文档：`schema_version` 1.0；标题与语言是子进程给的；`source` 是 `{kind: 资源的 source_kind, url: 记录的 WARC-Target-URI, author, published_at, captured_at: 记录的 WARC-Date}`；块是子进程给的。地址与时刻由父进程自己从核对过大小与哈希的原件读出（`page.read_record`：只读记录头与正文的长度，不解析网页），子进程回答的必须与它们相同；地址的路径与查询里不构成转义的 `%`（抓取照地址原样发送它，记录照样写下，ADR-050 第 3 条）写成 `%25`，已有的转义与空查询照旧（`canonical.checked` 要求每个 `%` 都是转义）。整份用 `canonical.checked` 核对，不信子进程的输出。记录的媒体类型由父进程读出，必须是网页的（子进程对别的原件回答 `NOT_HTML`，对它回答了文档就是说谎）。图片都要是 `extract` 建的样子：`missing`、不指向归档（这一阶段不归档图片；指向归档的图片引用的东西不在 `version_artifacts` 里，docs/06）。回答缺键、多键、地址或时刻不是记录的、编码不是文字或不是 Encoding 标准的名字、记录不是网页、图片不是那个样子、清洗记录不是 ADR-056 第 4 条的样子（每条删除只有规则、定位与字符数，规则是清洗会记的文字，定位是非空、至多 2048 个字符的文字（第 6 条的定位，`extract` 留它的末尾 2048 个字符），字符数是非负整数；至多 1000 条，`removed_more` 是非负整数，记满时才大于 0；`folded` 正是文档里折叠的块的 id，按文档顺序：只有段落折叠，`attrs.folded` 只能是 `true`，ADR-056 第 10 条），或文档、清洗记录的字符串里有 U+0000 或孤立的代理码位（`jsonb` 存不下；这一项在 `canonical.checked` 以前查）时是 `PARSER_OUTPUT`；核对不过时是它的代码（`AST_INVALID` 等），任务都失败。没有块的网页照样成为一个版本（正文过短的处理在第七片）。
   - 租约丢了（心跳报告），就什么也不写，不论这次尝试走到哪里、得到什么：子进程失败或超时、不必抽取、用已有的版本、存储读不了也一样。尝试结束时看一次，尝试抛出异常时也看（丢了就不写 `handler_error`，最后一次尝试也不失败到底；数据库角色能绕过行级安全的错误照旧交给 worker）；写回最后锁任务行（`jobs` 接着锁的那一行，此后不再等别的行），在它下面再看一次，丢了就整个回滚（`LeaseLost`，worker 什么也不写）。心跳报告丢了的时候，数据库也许还认这份租约，围栏挡不住这样的写回。
5. **记录的时刻。** 读原件时 `WARC-Date` 必须有，并且是 ADR-050 第 3 条写的样子（`YYYY-MM-DDThh:mm:ssZ`，真实的时刻），否则是 `WARC_INVALID`（WARC 1.1 要求每条记录都有它）。子进程把它作为 `captured_at` 回答。这一条补全 ADR-055 第 2 条。
6. **写回**（与任务成功同一事务）。先锁存入记录（`pipeline.lock_save`，与抓取、撤销同一顺序），再锁资源行，重新判断第 4 条的条件；等锁期间变了的，不写版本，只结束这一项。然后：
   - `content_versions` 加一行：
     - `canonical_ast` 是核对过的文档，`content_hash` 是 `canonical.document_hash`；
     - `source_hash` 是原件的 SHA-256，`raw_artifact_id` 是原件；
     - `parser_version` 是 `extract/<抽取版本> bs4/<beautifulsoup4 的版本>`，`pipeline_version` 是 `rules/1`（只有规则清洗，没有模型的结构操作）；
     - `cleaning_report` 是子进程的清洗记录加读入时用的编码（编码由父进程最后写入，清洗记录里没有这个键）；`fidelity_report` 是 `{}`：还没有结构操作，没有前后两版可核对；
     - `status` 为 `validated`，`author_kind` 为 `parser`。
     同一资源、原件与两个版本号已有一行时用那一行，不多建；只用已核对的（另一次运行抢先写下的），别的状态的照第 4 条，这次尝试出错，下一次失败。第 4 条找到的已核对的版本也在这里用。用已有的版本时在它的行锁下读（`FOR SHARE`，持到提交）：另一个事务正在改它的状态时，写回等它提交，按提交后的状态判断。
   - `version_artifacts` 登记原件（`source`）。
   - 资源：`current_version_id` 指向这个版本，`processing_state` 为 `ready`，`revision` 加一，`content_language` 是这个版本（网页）的语言（为空时不改），`updated_at` 是锁住资源以后的时刻（`statement_timestamp()`：不早于等锁期间别的事务写下的时刻，例如合并进来的存入）。
   - 这一项结束为 `succeeded`，存入随之。
   标题仍是链接，换成网页标题在第六片。任务被取消或租约丢了，写回整个回滚（worker 的围栏），迟到的结果不激活任何版本。
7. **失败到底**（任务的 `when_failed`：直接失败、重试用完、处理出错 3 次）。先锁存入记录，再锁资源；资源还没有正文版本、仍是 `partial` 时改为 `failed`（`updated_at` 同第 6 条取锁住以后的时刻）（docs/09 第 2 节：这一类型要求的正文不可用）；链接与原件都留着（`getAsset` 可以下载原件）；这一项结束为 `succeeded`。管理员重试失败的抽取任务（`admin_job_action`）成功时照第 6 条写，资源成为 `ready`。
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
- 失败的写回（`jobs.fail`，失败到底时连同 `when_failed`）与别的写回一样看心跳：worker 写回以前看一次，在任务行锁下提交以前再看一次（`worker._before_commit`，ADR-050 第 2 条），外加数据库的租约围栏；心跳放弃了租约，整个写回回滚。尝试本身在租约丢了以后抛错时，处理器自己放弃这次尝试（`worker.Drop`），不靠 worker 的检查。
- 正文里的 U+0000 显示为 U+FFFD：浏览器在正文里忽略它；不删是为了分词与网页写的一样。
- 父进程只核对子进程回答的形状（键、类型、界限、`canonical.checked`、与原件的记录头一致、清洗记录的格式），不重新清洗网页：子进程少给、改写正文或折叠别的段落，父进程看不出；这由子进程的封闭（ADR-055）保证。

**验收。** `tests/security/test_extract_job.py` 用真实 PostgreSQL 与本机受控站点验收：
- **排任务。** 存入一篇文章链接，抓取写回的同一事务里排了抽取任务（载荷、任务行的存入与项、去重键按上面的写法独立算出、至多 3 次），项与存入在抽取以前仍是 `processing`，资源 `partial`。
- **写版本。** 抽取以后有一个正文版本：`canonical_ast` 通过 `canonical.checked`，各列按第 6 条；来源是重定向以后的地址、记录的时刻、网页的作者与发布时间；地址里有孤立的 `%` 的网页（四种写法）照样建版本，来源的地址里它写成 `%25`；原件登记在 `version_artifacts`；资源 `ready`、`current_version_id` 指向它、`revision` 加一、`content_language` 是网页的语言（网页没有语言时不改：资源原来的语言留着）、标题不变；项 `succeeded`、存入 `completed`。
- **不抽取。** 同一个任务再跑一次不多建版本；版本在而资源没有指向它时用它，不起子进程、不读原件（子进程起不来、存储读不了也用），资源的语言是那个版本的；另一个事务锁着那个版本、把它改为 `rejected`，写回等它提交，不激活，下一次失败；子进程运行期间另一次运行写下了同一键的已核对的版本（语言不同），写回用它，第一次尝试就成功、语言是它的、原件只登记一次；同一键的版本不是已核对的，不激活，任务失败（`version_not_validated`）、资源 `failed`。资源已删除（永久）、不再是文章、不再指向原件、指向工作区里别的原件（任务开始以前、子进程运行期间、写回等资源的锁期间改指）、已有版本时不建版本，项照样 `succeeded`（任务开始以前就这样的，存储读不了、子进程起不来，第一次尝试照样结束）；在回收站里照样建。子进程运行期间资源变了，不写版本，项照样结束；写回在资源的行锁下判断：另一个事务锁着资源、让它不再指向原件，写回等它提交，读到提交后的资源，不写版本。租约丢了什么也不写，子进程失败（`NOT_HTML`）或超时时也是；读资源（不必抽取）、用已有的版本、读存储（读不了）、核对回答时丢了，尝试抛出异常（子进程起不来，最后一次尝试）以前丢了，以及写回等资源、存入或任务的行锁期间丢了，都一样；数据库角色不安全的错误照样抛出。写回等资源的锁期间别的事务改了资源的 `updated_at`，建版本与失败到底以后它都不早于那个事务放开资源以前再取的一个更晚的时刻（写回不写时刻就留着那个事务写的，早于它）。
- **失败。**
  - 不是 HTML 的网页：任务 `failed`、错误码 `NOT_HTML`，资源 `failed`，项 `succeeded`、存入 `completed`。
  - 超出界限是 `AST_LIMIT_EXCEEDED`。
  - 子进程超时重试，3 次以后失败。
  - 存储读不了时重试，3 次以后失败；原件损坏、不可用时失败。
  - 子进程的回答缺键、多键、清洗记录不是对象、编码不是字符串、块的哈希不对、id 重复、发布时间不合格式，都失败、不写版本；清洗记录里有 `encoding` 或多余的键、缺 `folded`、`removed` 不是列表、规则不是清洗会记的、定位里有 U+0000、字符数不是整数或小于 0、删除多一个键、没记满时 `removed_more` 大于 0 或它是布尔值、`folded` 不是折叠的块，标题里有 U+0000，地址是别的、为空，时刻是别的或换了写法，编码或规则是数组、对象，定位为空、超过 2048 个字符或有孤立的代理码位，原件不是网页而回答了文档，图片是归档的（顶层或引用里的）、不是 `missing` 或指向归档，标题、作者或属性里有孤立的代理码位，`attrs.folded` 是 1、字符串或 `false`（那一段没记在 `folded` 里的，与记在里面、只有值不对的；同样记着、值是 `true` 的照样收下），代码块折叠了，都是 `PARSER_OUTPUT`；2048 个字符的定位照样存下；网页的图片是 `missing`、不指向归档；关注推广的段落折叠（存下的 `attrs.folded` 是 `true`），记在 `folded` 里。
  - 失败到底只把还是 `partial`、没有版本的资源改为 `failed`。
- **取消与重试。** 撤销存入取消它的抽取任务、项 `cancelled`；运行中被取消的抽取不写版本。管理员取消排队的抽取任务以后回执显示这一项 `cancelled`、存入结束，撤销回 409；资源先指向别的原件、不再指向原件或不在了，再取消，回执与撤销都找不到它：这一项显示 `processing`，撤销成功。管理员重试失败的抽取任务成功以后资源 `ready`。
- **单元测试。**
  - `tests/unit/test_content_page.py`：缺少、格式不对、日期不存在的 `WARC-Date` 都是 `WARC_INVALID`。
  - `tests/security/test_content_sandbox.py`：子进程回答 `captured_at`；嵌套过深的回答是 `PARSER_OUTPUT`。
  - `tests/unit/test_content_extract.py`：U+0000 在标题、正文、代码与地址里是 U+FFFD；不拼出新的标签、脚本或字符引用，`<pre>` 后面不是紧跟的换行照留。
- **变更测试。** 去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/extracting.py`（新，抽取任务）、`backend/app/fetching.py`（排任务，项留着）、`backend/app/pipeline.py`（`lock_save` 给出存入）、`backend/app/api/ingestions.py`（回执与撤销跟随抽取任务）、`backend/app/content/page.py` 与 `child.py`（`WARC-Date`）、`backend/app/content/extract.py`（U+0000）、`backend/app/content/sandbox.py`（嵌套过深的回答）、`backend/app/cli.py`、`tests/conftest.py`、`tests/e2e/backend.py`、测试（`tests/security/test_extract_job.py` 新，`test_fetch_job.py`、`test_refresh_api.py` 与别的跑全部阶段的测试按资源成为 `ready` 改）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。不改接口、表、列、命令、枚举值。

## ADR-069｜T006 第八片：`getContent` 读出正文版本｜接受

**背景。**
- R006 的接口是 `getAsset` 与 `getContent`。ADR-051 做了 `getAsset`，`getContent` 留到 T007 有了正文版本以后（ADR-051 第 6 条）。T006 的验收：原站失效后仍能阅读已归档的正文。
- 合同（`contracts/openapi.yaml`）：
  - 请求：`GET /api/v1/resources/{id}/content`，权限 `resource:read`，令牌或会话都可以；查询参数 `version_id`（UUID）与 `format`（`ast`、`markdown`，默认 `ast`）。
  - 回复：200 是 `ContentDocument`（JSON）或 `text/markdown`；另有 401、403、404、422、429、503 与 default。
- docs/07：返回指定版本，默认当前版本。
- 本片原先叠在 T046 上（`agent/T006-content`）。它读的正文版本由 T007 第五片的抽取任务写下（ADR-058，已在 main），不用以后几片的代码，所以移到 main 上先交付（2026-12-19）；测试用抽取任务写下的版本。
- 版本表 `content_versions`：一份资源可以有多个版本，状态为 `candidate`、`validated` 或 `rejected`；资源的 `current_version_id` 指向当前版本。

**决定。**

1. **谁能读什么。** 有 `resource:read` 的会话或令牌，只读自己工作区里的资源（行级安全之外，查询也写明工作区）：
   - 给了 `version_id`：读这份资源的那个版本，不论状态（留下的版本是资源的历史；建版本的 `createContentVersion` 归 T007（R007），列出与切换版本的 `listContentVersions`、`activateContentVersion` 归 T027（R027））；
   - 没给：读当前版本。

   以下一律 404 `not_found`，回复相同，不说是哪一种：资源不存在或属于别的工作区；资源还没有版本；`version_id` 不是这份资源的版本。回收站里的资源照样能读（可以恢复，同 ADR-051）。`id` 或 `version_id` 不是 UUID、`format` 不是合同里的值，都是 422，字段写在 `details.fields`；合同以外的查询参数（例如拼错的 `versionId`）也是 422，字段是 `query.<参数名>`，不当作没给而读当前版本（docs/07 第 7 节：未知输入字段默认拒绝）。
2. **回复。** 200，`application/json`：版本存着的文档原样返回。它写入时已整份核对（`canonical.checked`，ADR-054），所以就是合同的 `ContentDocument`。`Cache-Control: private, no-store`：私人的正文不留在途中的缓存里；本接口自己回的 404 与第 4 条的 422 也带它（同 ADR-051 第 3 条：缓存下来的 404 会在抽取写下版本以后还挡着正文）。
3. 只读：不改资源（阅读状态、当前版本、修订号、更新时间都不变）、不改正文版本、不记审计事件，不记阅读进度（归阅读器 T008）。会话的最近使用时间照 ADR-016 照常更新，那是所有带会话的请求共有的。
4. **不在本片。** `format=markdown`（把文档导出成 Markdown，docs/36 第 4 节的围栏规则等）归 T006 以后的一片（排在图片归档之后）；在那以前回 422，字段 `query.format`。

**代价。** 在 `format=markdown` 做好以前，合同里的这个值回 422：本片先合并，这段时间里请求 Markdown 的会话与令牌都得到 422。

**验收。** `tests/security/test_content_api.py`：
- 当前版本原样返回，合乎合同的 `ContentDocument`，不缓存；
- 原站失效以后（本地受控站点的文章改回 404）照样读到归档的正文，读时不去原站；
- 当前版本换成另一个已核对的版本以后，不给 `version_id` 读到的是换上的那个；
- 指定的版本（不是当前版本，状态为 `candidate`、`validated`、`rejected` 各一次，标题与块都与当前版本不同）整份原样返回；
- 回收站里的照样读；
- 令牌要有 `resource:read`：有时与会话读到同样的文档与头，没有时 403，不登录时 401；
- 抽取失败、资源 `failed`、没有当前版本、版本是 `candidate` 或 `rejected` 的（ADR-058 第 4 条），指定版本照样整份读到，不指定是相同的 404；
- 别的工作区的资源与版本、不存在的资源与版本、别的资源的版本、还没有版本的资源，都是 404，去掉追踪号以后整个错误对象相同，带 `no-store`；
- 查询在行级安全不起作用的连接上，也只找到给定工作区的版本（第 1 条的另一道）：不指定版本、指定当前版本、指定别的版本都一样；
- 读以后资源的整行、它的正文版本与工作区的审计事件都没有变；
- 不合合同的路径与查询参数是 422，合同以外的查询参数也是（`format=markdown` 在本片也是，带 `no-store`）。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/content.py`（新）、`backend/app/main.py`、`tests/security/test_content_api.py`（新）、`tests/contract/test_auth_contract.py`（R006 的两个接口 `getAsset`、`getContent` 都有了：R006 记为已提供，`getAsset` 不再是先于需求提供的接口）、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-059｜T007 第六片：取到网页标题以后，资源的标题从链接换成网页标题｜接受

**背景。** docs/31 第 5 节：回执每一项显示标题，“先是链接，取到后换成标题”。存入建资源时标题是项写下的链接（`pipeline.title_of`，至多 500 字符）；`getIngestion` 的项标题是资源的（ADR-037）。ADR-058 第 2 条让文章项等抽取结束，回执因此跟到抽取写回；第 6 条写版本时标题不变，换标题留给本片。T007 第 4 步：用受控页面（网页标题与链接不同）在端到端测试里验证；T001 与原型比回执行的端到端测试改用受控文章页、延迟返回正文：先比类型标记、标题与说明，放行抓取、两端完成以后再比状态（ADR-038）。原型没有后端，标题一直是链接。

**决定。**

1. **何时换。** 抽取任务的写回让资源指向版本时（ADR-058 第 6 条；同一条语句，`revision` 只加一），资源的标题换成那个版本的文档标题，下面两条都满足才换。用的是新写的版本还是已有的同一原件、解析版本与管线版本的已核对版本（ADR-058 第 3、6 条），都一样，与资源的语言取那个版本的相同：
   - 资源的标题仍是这次存入给它的：项写下的链接（`ingestion_items.input_url`，不是改写过的 `original_url`）按 `pipeline.title_of` 得出的那一个。使用者改过的标题（以后的 `updateResource`）不动。同一链接再次存入合并进来时不改标题，不影响判断。
   - 文档的标题是网页给的：不是清洗给的地址。网页没有 `<title>`、也没有标题块时，清洗用记录的地址作标题（ADR-056），截到 500 字符；这时保留链接，不换成重定向以后的地址。文档来源的地址把路径与查询里不构成转义的 `%` 写成 `%25`（ADR-058 第 4 条，`page.source_uri`），所以标题也这样写了再与它比较：不足 500 字符的，相同就是清洗给的地址；正好 500 字符的，是来源地址的开头就是（截断的地址）；末尾是 `%` 或 `%` 加一位十六进制数字（截断截开的转义）时，去掉它以后是来源地址的开头、来源地址在那里也接着它（来源地址里的 `%` 都开始一个转义：孤立的写成了 `%25`），也是。来源地址在那里结束、接着别的字符或别的转义时，标题是网页的。网页的标题恰好就是这样的地址时，也保留链接。已有的版本照原样用（只核对状态），所以它的标题与来源地址按 JSON 的类型读：标题不是 1 到 500 字符的字符串、来源地址不是非空的字符串时不换（这个阶段写的版本不会这样）。
   文档标题至多 500 字符（`contracts/content.schema.json`），与资源标题的上限相同，不再截断。不必抽取（ADR-058 第 4 条）、等锁期间资源变了、抽取失败时都不换。
2. **回执。** 项在抽取写回的同一事务里结束（ADR-058 第 2 条），回执最后一次读到的就是网页标题。同一资源也可能在别的回执上：链接再次存入时合并进来（`duplicate`），那张回执先结束、不再读，标题还是链接。所以前端像资源的标签那样（ADR-044 第 2 条）按资源记下最后开始的那次读给的标题，页面上每张回执里这个资源的行都显示它；比它早开始、晚回来的读不把它改回去（`ingest.ts` 的 `share`）。只有一次读在另一次结束以后才开始，它读到的才不比另一次旧；两次读有重叠（一次在另一次结束以前开始）时，服务器上读到的先后不一定与开始的先后相同（早开始的读可能在抽取写回以后才读到数据库）。所以两次重叠的读给同一资源的标题不同时，先显示后开始的那次给的，这个资源的标题待定，以两次都结束以后开始的一次读为准：显示它的回执里有一张正在读、或下一次读在它的一小时以内，就等那一次；没有，就把显示它的回执里最新的、仍在一小时以内、没有在等自己下一次读的那一张立即再读一次（下一次读排在一小时以外的，多是读失败以后在退避，不提前读它）。读完一次（答上了或失败了）、跟进恢复（401 停下以后同一使用者回来）、有回执被挤出（它的读随之停下）、回执过了一小时、回执的存入对这个会话已不存在（404，查过会话仍是这一个；这张以后不再为标题读，排着的读一并取消；查会话期间这张回执算作正在读，不再读它）时都这样看一次。一张回执的读得到 404 以后、查清会话以前，不为什么再读它：查会话期间要读它的（比如重新抓取答复了）记下，查不到答复时立即读，查过仍是这一个会话就作罢，这一页以后不再读它（跟进恢复、重新抓取的答复、重试以后回到首页的重查都不读；排着或没答复的重新抓取一并作罢，这张回执不再提供重新抓取，各项仍可只留链接，ADR-053）；首页不显示时没法查，查的时候会话结束（这次查遇到 401，或别的请求遇到 401 以后这次查没有答复）或换了会话也一样，它等首页再显示、查过会话以后把得到 404 的那次读重做一次（旧会话里的读在首页查会话期间才得到 404 的也是；重做的读发出以前仍算没查清，发出时已过一小时的，从那时起再跟一小时），其间不拿它去定标题；首页再显示时这张回执的查会话还没答复，首页不替它做什么（重试以后的读也等那次查会话）。眼下没有可以立即再读的、但还有回执在它的一小时以内，就先不放弃，等那张的一小时结束或跟进恢复时再看；显示它的回执都过了一小时，才不再等。再读只在重叠又不同时发生；换账号、清空回执时连同待定一起丢掉。搜索结果读资源的标题，随之改变。
3. **在网址里找**（`scope=urls`，`/网址`；docs/13：在原始链接、标题、域名、备注里匹配）。以前文章的标题就是写下的链接，链接里别的文字的字（路径、查询里的中文）靠标题找到；资源存的链接是改写过的 URI（`links.openable`：这些字按 UTF-8 百分号转义），换了标题以后就找不到了。所以在链接里找每个词时，既按写下的样子找，也按链接存它的样子找（链接按小写比较）：ASCII 的字母、数字与 URI 照原样容纳的字符（`-._~!$&'()*+,;=:@/`）不变；方括号是它本身（IPv6 主机的方括号照原样）或它的转义（别处的方括号被转义）；`#` 是 `#` 或 `%23`（链接里第一个 `#` 开始片段，片段里再有的 `#` 写成 `%23`），词里前面已有 `#` 的只是 `%23`；`?` 是它本身，只在它可能是被省去的空查询时（词里第一个 `?`、前面没有 `#`；链接里紧接着的 `#` 开始片段，在它前面没有 `?`：`/a?#top` 存成 `/a#top`）可以没有；不构成转义的 `%` 是 `%25`（`links.openable` 这样写），也可以是一个转义的开头（词可能截在转义中间：按 `中%4` 找得到 `%E4%B8%AD%41`；链接里的 `%` 都开始一个转义，所以只在词截在那里时用得上），构成转义的照旧；别的字符是它本身、它的小写或它的大写的 UTF-8 转义（小写的 `%xx`），三者都算，其中是 ASCII 字母、数字的也照原样（链接保留写下时的大小写：`/École` 存成 `/%C3%89cole`，按 `école` 也找得到；有的字符转成小写就回不去，比如开尔文符号 `K` 的小写是 `k`，所以也按它本身找，`k` 与 `%6B` 也算）。同一个词的几种写法（`Go` 与 `go`）计分时是一个词，在链接里每种写法都找。数据库把这样的写法拼成一个正则式：照原样的字符放进方括号，除了从可以省去 `?` 的 `#` 往回看一次（链接里照原样的 `#` 至多一个）没有重复，花的时间与链接长度成正比。命中的摘要从按两种写法找到的最早的位置截。只在 `scope=urls` 的链接这一处；词本身仍只在查询里，作为参数传入。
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
- `scope=urls` 每个词在每条链接里多找一次（一个正则式）。
- 非 ASCII 字母的大小写按数据库的区域设置，与搜索别处的“大小写不论”相同；转成小写就回不去的字符，只按它本身与它的大小写找：按 `kelvin` 找不到存着开尔文符号的链接。
- 链接末尾空的查询（`?`）、空的片段（`#`）被省去：词末尾的 `?`、`#` 不按省去找（否则以 `c` 结尾的链接都算 `C#`），这样的词在链接里找不到。
- `links.openable` 改写主机与写法：主机名里的转义被解开、转成小写（`e%78ample.com` 存成 `example.com`），`git@host:path` 存成 `https://host/path`。按写下的主机名转义、按 `git@` 的写法在 `scope=urls` 的链接里找不到（`scope=all` 仍按存入的原始输入找得到）。
- 两次读重叠、给的标题不同时，回执多读一次；在那以前显示的是后开始的那次给的。

**验收。** `tests/security/test_extract_job.py` 用真实 PostgreSQL 与本机受控站点：
- 抽取以后资源的标题是网页的 `<title>`，`revision` 只加一；回执的项标题随之。
- 网页没有 `<title>` 时是第一个标题块的文字；两者都没有时标题仍是链接，重定向以后也不换成最终地址，最终地址里有不构成转义的 `%`、或长到截断（截在转义的 `%` 之后、十六进制数字之后，截在孤立的 `%` 之后；断言标题的末尾与长度）时也一样；比较的规则另有纯函数的用例，包括 500 字符、末尾像截开的转义、来源地址却在那里结束、接着别的字符或别的转义、或开头不同的标题是网页的。
- 用已有的已核对版本时，标题同样换成它的（资源的标题仍是链接时），写回期间另一次运行写下的版本也是；它的标题或来源地址不是可用的字符串（`false`、对象、空、缺少、超过 500 字符，地址是数字、空、缺少）时不换，那个版本照样成为当前版本，`revision` 加一。网页标题正好 500 字符时整个换上。存入时超过 500 字符、带省略号的链接标题，跑完全部阶段以后换成网页标题（`tests/security/test_ingestions_api.py`）。
- 抽取以前标题已经不是链接（被改过）时保留；写回等资源的锁期间被改的也保留，版本照样成为当前版本，`revision` 比改后的只加一。
- 写下的链接与资源的 `original_url` 不同（查询里的方括号被转义）时照样换。
- 不必抽取、等锁期间资源变了、抽取失败时不换。
- `tests/security/test_search_api.py`：`scope=urls` 按转义的样子找到链接里的中文、带查询的词、转义本身，大小写不论（链接里是大写的字母，按小写的找到，反过来也一样）；不构成转义的 `%` 按链接里的 `%25` 找到，链接里写作文字的 `%41`（`%2541`）不当作转义；URI 的字符不当作正则式的字符；开尔文符号、`İ`、`ǅ` 按原样找到，开尔文符号也按 `%6B` 与照原样的 `k` 找到，同一个词的两种写法都找；IPv6 主机的方括号照原样、查询里的方括号按转义找到；片段里的 `#`（`%23`）、被省去的空查询找得到，词末尾的 `#`、不在 `#` 前面的 `?`、片段或查询里的 `?`（词从链接的查询中间开始时也是）、`%23` 前面的 `?` 不按省去找，词里第二个 `#` 只按 `%23` 找；词末尾截在转义中间（`%`、`%4`）时按转义的开头找到，完整的 `%41` 不当作 `%2541`；转义命中的长链接，摘要截在命中处，原样与转义都命中时截在较早的那一处（两种先后）；主机名里的中文、别的字找不到；备注里写着的转义不当作它转义的字。`tests/security/test_ingestions_api.py`：另一种文字的链接跑完全部阶段以后（抽取成功、标题是 `PAGE_TITLE`），`scope=all` 与 `scope=urls` 都找得到，`scope=urls` 的命中理由是 `original_url`。
- 前端：`frontend/apps/web/src/receipts.test.tsx`：合并进来、先结束的回执，在另一张回执读到网页标题以后也显示它；早开始、晚回来的读不把它改回链接；两次重叠的读给的标题不同时再读一次，以它为准（两种回来的先后），只读一次，读的是显示它的最新一张回执；不重叠、或重叠而标题相同时不再读；显示它的回执仍在跟进时等它的下一次读；再读遇到 401 时，同一使用者回来以后再读；再读的回执被挤出时，读仍显示它的另一张（各次读按排好的回答，之后不再读）；显示它的回执下一次读在一小时以外时读另一张；读失败、下一次排在一小时以外时，读仍在一小时以内的另一张；再读遇到 404、会话仍是这一个时读另一张，查会话期间别的存入不让它再读，查过以后它不再被读；读得到 404 时有重新抓取的答复要读它（答复在读的期间或查会话期间到来）：查会话期间不读，仍是这一个会话就不再读，查不到答复时立即读；首页不显示时再读得到 404，读另一张，别的回执读失败不让它再读，回到首页、查过会话以后重读一次；进行中的存入离开首页时读到 404，回到首页再读；为重新抓取读、离开首页时读到 404（其间又有重新抓取答复了，或没有），过了一小时才回到首页，立即读并再跟一小时；查过仍是这一个会话以后，重新抓取的答复与回到首页都不让它再读，两项都能只留链接、不再提供重新抓取，之后到来的答复不改变这一点；重试以后回到首页，首页查会话先发、存入的 404 后到，首页不读任务与存入，由 404 的查会话决定，以后再回到首页也不读；查 404 的会话时遇到 401、其间重新抓取答复了，同一使用者回来以后读；别的请求遇到 401 以后这次查会话没有答复，也是同一使用者回来以后读；旧会话的读在首页查会话期间才得到 404，查过以后重读；回到首页查过会话时离一小时只差一毫秒、重做的读到一小时以后才发出，照样读并再跟一小时；重做的读发出以前会话结束，同一使用者回来以后读；两张都在退避、下一次排在一小时以外时不放弃，同一使用者在一小时以内重新登录以后再读；挤出的用例里每次读都答上为它排好的回答（看显示的标题与仍留着的第一张回执里这个资源的标题），之后分几步推进都不再读。
- 端到端：`tests/e2e/ingest.spec.ts` 按第 5 条；搜索找回的那一行，摘要是这次存入的文字。
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/extracting.py`、`backend/app/api/search.py`、`frontend/apps/web/src/ingest.ts`、`frontend/apps/web/src/receipts.test.tsx`、`tests/conftest.py`、`tests/security/test_extract_job.py`、`tests/security/test_search_api.py`、`tests/security/test_ingestions_api.py`、`tests/e2e/ingest.spec.ts`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-085｜T007 第六片：任务读到 404 与存入读到 404 用同一种查会话｜接受

**背景。** 回执读到 404 有两种：读存入（`getIngestion`）与读它的任务（`getJob`）。两种都可能是“这次会话已经没有这条记录”，也可能是浏览器已经换成别的账号，所以都要先查会话（ADR-040、ADR-059 第 2 条）。

- 存入的 404：ADR-059 第 2 条规定，查清以前这张回执什么都不读。
- 任务的 404：以前查的期间这张回执照样读存入、读任务。查的结局到来时，看那次 404 以后有没有得到任务的新消息（`Receipt.jobWord`），有就作废这次查。

第六片的修复单元审了 5 轮，又做了 3 次收口复核，每次都在任务 404 这一处找出新的先后问题。最后一次收口复核的四条：

- C01：查的期间读到“进行中”的存入，两次查都作废，重查停在任务阶段。
- C02：没有答复的旧查排下的退避，在已经知道任务失败以后仍去读任务。
- C03、C04：用例与测试替身没有盯住这些。

根因是查的期间还有读：每多一种读、一种答复，就多一组先后。所有者 2026-12-16 批准方案 A：两种 404 用同一种查会话，查的期间暂停这张回执的全部读取。

**决定。**

1. **暂停。**
   - 什么时候查：这张回执的一次读（存入的或任务的）得到 404，而且页面仍在发出这次读的会话里。
   - 查的期间：这张回执的存入与任务都不读。期间要读的（跟进的下一次、待定标题的再读、重新抓取的答复要的读、重试的回答要的读）都记下，每种只留最早的一次，查完按第 2 条处理。别的回执照常读。
   - 只为待定标题要的那次存入读，轮到时（排在任务读之后、暂停以后），标题若已由别的存入的读定下，就不发出：标题只再读一次（ADR-059 第 2 条）。同一次读别的事也要的（跟进、重新抓取、重试），照常发出。
   - 一张回执同一时间至多有一次读在路上（ADR-059 第 2 条）。读得到 404 时，路上的就是这一次，所以查的期间这张回执没有读在路上，也不会再得到别的 404：一张回执同一时间至多一次查会话。
   - 查的期间它算作正在读，待定的标题等它（ADR-059 第 2 条）。
   - 会话已经结束（401 以后、换了会话）才到的任务 404 不查，什么也不由它决定；首页在同一使用者的会话里再显示时重新读任务（第 4 条）。会话结束以后才到的存入 404 照 ADR-059 第 2 条，不变。
   - 首页不显示时没法查：这张回执一样暂停，等首页再显示（第 4 条）。
2. **查的结局。** 查会话是在登录登出的轮次里发的 `GET /auth/me`，轮次与请求都有时限，5 秒（`CHECK_AGAIN_MS`）没有答复就放弃。下面四种结局都结束这一次查：
   - **仍是这一个会话：**
     - 存入 404：这张回执的存入对这个会话已不存在，照 ADR-059 第 2 条不再读，记下的一并丢下。
     - 任务 404：任务行已经清理。任务记为不在了，只能放回命令栏再存（ADR-040）；记下的任务读丢下，记下的存入读立即发出。重试以后的重查接着读存入，那次读结束重查。
   - **别的账号：** 这个账号的回执全部丢下（不变）。
   - **同一使用者的另一个会话；查的时候会话结束（401）；或页面已经换了会话：** 这次查不作数，这张回执仍暂停，等首页在同一使用者的会话里再显示（第 4 条）。它不再算作正在读：待定的标题立即经别的存入再读（ADR-059 第 2 条，与首页不显示时一样）。
   - **没有答复（5 秒以内没有，或断网、服务器出错）：** 暂停解除，记下的读立即发出。
     - 存入 404：没有记下的读，就在它的一小时以内再读（ADR-059 第 2 条）。
     - 任务 404：任务在 3 秒以后再读一次（退避），只在它的一小时以内。记下的存入读先发出、读到失败而还不知道任务的，照 ADR-040 立即读任务，这次读顶替退避（每种读只留最早的一次）。
     - 一小时已过的不再读，首页再显示时读（ADR-040）。
3. **重试与取消。**
   - **重试的回答作废查任务 404 的查。** 查的期间（查在路上），“重试”（ADR-040 的 `retryJob`）的回答比那次 404 新：
     - 回答到来、写下它说的任务时，这次查作废，它以后的结局什么也不做。写下的有三种：202 是排上了；409 与没有回答要重读任务；404 是任务不在了。
     - 暂停解除，按重试的回答接着读；它算作正在读时等着的待定标题，立即再看一次（ADR-059 第 2 条）。
     - 这只在会话仍有效时：仍是发出重试的会话，或服务器已说这些回执属于现在的会话。回答到来时会话已经结束（401 以后）或换了、还没查过的，照样写下它说的任务（404 照样记任务不在了），但在那个会话里什么也不读，待定标题也不再看；等首页在同一使用者的会话里再显示（第 4 条）。
     - 401、403 的回答不说任务的事，查照常进行。
     - 作废的只是这次查对这张回执的决定。查的回答说的浏览器会话（换了账号、同一使用者的另一个会话、401）照常生效，与首页自己的查、重试与重新抓取前的查一样（ADR-059 第 2 条、所有者决定 B）：那是浏览器此刻的事实，不因哪张回执发起而不同。
   - **等首页的暂停不因重试的回答解除。** 首页不显示时读到的 404，或查不作数以后，暂停等首页（第 1、2 条）。这时到来的重试回答照样写下，404 照样记任务不在了；它要的读记下，不发出，等首页恢复（第 4 条）。
   - **重试的回答不作废查存入 404 的查：** 存入在不在与任务无关，重试要的读照样等查完。
   - **丢下：** 回执被清空、被挤出、随换账号丢下时，它的查与记下的读一并丢下，查的结局什么也不做。
   - **离开首页：** 不放弃已经发出的查，它的结局照样生效。
   - **删去 `jobWord` 的规则**，即“任务的 404 只在没有得到任务的新消息时才算数”：查的期间这张回执不读，除重试的回答以外，不会有任务的新消息到来。
4. **恢复。** 首页在同一使用者的会话里再显示时（ADR-059 第 2 条的跟进恢复）：
   - 查还在路上的回执：首页不替它做什么，等那次查的结局。
   - 暂停着、没有在查的回执（首页不显示时读到 404；或那次查不作数）：
     - 存入 404 照 ADR-059 第 2 条，重做得到 404 的那次读。
     - 任务 404 的暂停解除：同一个会话里记下的读照常发出，再照 ADR-040 读。重试以后的重查从任务读起；失败的存入还不知道任务的，先读任务，不论记下的读读到什么（读不到、一直 503 也一样），所以重试或放回总会出现。
     - 重查从任务读起时，同一个会话里暂停期间记下的存入读（例如重新抓取的答复要的）不丢：排在任务读之后；任务读没有答复、进入退避时，它先发出。会话变了的，照第 4 条由首页重新判断要读什么。
     - 重新抓取的答复要的读还没读到的，首页每次再显示、重查每次从任务读起，都照上一项保留，不只是暂停解除的那一次。
5. **不会一直停住。**
   - 每次查都有结局：答复，5 秒放弃，或会话结束。
   - 暂停只在两种情况下留到首页再显示：首页不显示，与查不作数（会话变了）。两种都由首页在同一使用者的会话里再显示时恢复；换了账号，回执一并丢下。
   - 跟进照旧只到一小时（ADR-053），过了一小时的由首页再显示时再读（ADR-040）。
6. **范围。** 只改前端 `ingest.ts` 的跟进，不改接口、表、列、命令、枚举值、文案。ADR-059 第 2 条里存入 404 的“查的期间不读、算作正在读”，从此对任务 404 同样适用。

**代价。**
- 查会话的那一次请求期间这张回执不更新：通常很快，至多 5 秒加上等轮次的时间。任务 404 的查期间，存入的进度也晚一点显示。
- 首页不显示时任务读到 404，这张回执就停到回到首页，与存入 404 相同；以前它在别的页面上仍读存入。
- 查任务 404 没有答复以后，记下的存入读与退避的任务读可能接连发出，但一次只发一个。

**验收。** `frontend/apps/web/src/receipts.test.tsx`：

- **任务读到 404、查会话在路上时：** 这张回执的存入读不发出，包括跟进的下一次、待定标题的再读、重新抓取的答复要的读；别的回执照常读；首页再显示也不读它的任务。
- **查过以后：**
  - 仍是这个会话：任务不在了，记下的存入读立即发出，重查的回执读完存入结束重查。
  - 没有答复：记下的读立即发出，任务 3 秒以后在一小时以内再读一次。
  - 查不作数：首页再显示时重新读任务。
- **C01：** 重查读任务读到 404、记下了重新抓取要的存入读，不论查的结局是答复还是没有答复，重查都走到结束，不停在任务阶段。
- **C02、C03：** 查没有答复以后，退避的任务读说任务失败；再过一个退避的时间，任务不再读，然后才按“重试”。重试回 404 以后，任务不再读。
- **重试作废查：** 查任务 404 期间重试排上了（202），查作废。查之后的答复不把任务记为不在了，存入照常跟进。
- **首页不显示时：** 任务读到 404，存入也不读；回到首页重新读任务。
- **测试替身（C04）：** 开始以前已经放弃的查，记为放弃，不记为答复。
- **待定标题：** 查在路上时标题等它；查因重试的 404 作废、或查到同一使用者的另一个会话，标题立即再读一次。
- **等首页的暂停：** 首页外读到任务 404、或查到另一个会话以后，重试排上（202）也不读；回首页以后先读任务、再读存入。
- **重查与记下的读：** 首页外任务 404 时记下了重新抓取要的存入读，回首页重查读任务失败（503），那次存入读照样发出。
- **C01 原样的答复：** 存入读到进行中、再读到只有条目自身失败的部分完成，查答复或没有答复，重查都走到结束，能放回。
- **C02 的退避：** 查没有答复排下任务退避以后，重试回 404，退避的任务读不发出。
- **会话结束以后的重试回答：** 查任务 404 时另一次存入遇到 401、会话结束，这时重试回 202、409 或 404，什么也不读；同一使用者回来、首页查过会话以后才接着读，待定标题再读一次。
- **首页再显示两次：** 重查的任务读还没答复时再回首页，重新抓取的答复要的读照样在任务读失败以后发出。
- **暂停解除以后存入读不到：** 失败的存入还不知道任务，暂停解除时任务照样读（先读），存入读一直 503 也一样，重试照样出现。
- **只为标题的读：** 标题待定时排在任务读之后的那次存入读，任务读在首页外得到 404、标题已由别的存入定下以后，回首页不发出。
- **改写的原有用例：** 按这一条改写的，修复记录里逐条说明改了什么、为什么不比原来宽。
- **变更测试：** 去掉暂停、去掉任何一种结局的处理、去掉重试作废查，都有测试失败。

**影响的文件。** `frontend/apps/web/src/ingest.ts`、`frontend/apps/web/src/receipts.test.tsx`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-086｜T007 第六片：回执跟进按欠的读决定下一次读｜接受

**背景。** ADR-085 的修复单元审了三轮（6、4、5 条中级），收口复核仍有两条中级（`reports/evidence/T007/review-6.md` 最后一节）：

- C01：只为待定标题排的退避读，让首页再显示时不再读失败存入的未知任务；标题被别的存入定下以后，那次读不发出，回执停住，重试与放回都不出现。
- C02：重查读到任务以后要的普通存入读，继承了暂停期间记下的那次读的标记，首页再显示时多读一次存入。

根因：每种读只有一个“要读”，几种原因合在里面，标记只能留下一组：可以作罢的原因顶替了必须做的原因，一次性的原因被后来的读继承。所有者 2026-12-17 选定结构性方案：按原因分开记，下一次读由一个函数从中算出。

**决定。**

1. **欠的读按原因分开记。** 一张回执欠的读有三种，各记各的，同一种只留最早的一次：
   - **跟进的存入读：** 跟进的下一次（ADR-053）、存入答复以后的第一次、重新抓取的答复要的、重试的回答要的、重查读到任务以后要的、任务读到排上或已完成以后要的、存入 404 的重做、首页再显示时要的。在它的一小时以内发出；重做的读与重试以后重做的读照 ADR-059 第 2 条、ADR-085，不受此限。
   - **只为标题的存入读：** ADR-059 第 2 条为待定标题再读一次。这张回执显示的标题仍待定时才欠着；标题已由别的读定下就不再欠，不发出。它不顶替别的读：判断“已经有读要来”时不算它（第 4 条）。
   - **任务读：** 失败的存入还不知道任务（ADR-040）、重查、没有答复以后的退避（只在一小时以内），不变。

   一次存入读同时还清跟进的读与只为标题的读。读失败时，只为标题而发的那一次再欠一次只为标题的读，否则再欠一次跟进的读。标题定下或作罢（没有显示它的回执还在一小时以内）以后，已不再欠的只为标题的读撤掉：每次看完待定标题就撤（定下标题、作罢标题、改变回执各行的，都是一次读的答复或看待定标题本身，之后都要看一次），撤掉以前算下一次读时也不算它。标题以后再待定，撤掉的那次不再算（第 1 轮 R1-F02；第 2 轮 R2-F01：作罢时同样撤掉）。
2. **暂停期间记下的读。** “记下的”是欠的读的标记，不是某一次读的标记：
   - 任务 404 的暂停解除时，不论怎样解除（首页再显示，ADR-085 第 4 条；查会话没有答复；重试的回答让查作废；查会话得知任务已不在），这张回执当时欠的跟进的读与只为标题的读标为记下的（第 1 轮 R1-F01）。
   - 重查每次从任务读起时，只保留记下的读（只为标题的，标题仍待定才保留）与重新抓取的答复要的读。
   - 暂停解除以后才欠的读（例如重查读到任务以后要的存入读）不是记下的，下一次重查从任务读起时不保留（C02）。
   - 同一种读再欠一次、更早到期的，保留记下的标记：记下的那一次还没读。
3. **下一次读。** 由一个函数从欠的读算出：有读在路上，或 404 的查会话还没清（存入 404 的重做除外）时不读；任务读与存入读都到期时先读任务；否则读最早到期的那一个。存入 404 的重做排在任务读之前。不再欠的只为标题的读不算。
4. **“已经有读要来”。** 首页再显示（跟进恢复）时，失败而还不知道任务的回执，没有读在路上、也没有欠跟进的存入读或任务读，就读任务（ADR-040）；仍在进行的回执同样读存入。存入 404 的查没有答复时，没有欠跟进的存入读，就在一小时以内再读（ADR-059 第 2 条）。两处都不算只为标题的读：欠着的不算（C01），只为标题而发、还在路上的也不算，那次读失败只再欠只为标题的读（第 1 轮）。
5. **范围。** 只改前端 `ingest.ts` 的跟进。ADR-059、ADR-085 的语义不变：这一条把其中隐含的规则写出来，并改正 C01、C02。不改接口、表、列、命令、枚举值、文案。

**代价。**
- 交错用例只断言不论之前发生什么都成立的事（方案一，所有者 2026-12-18 选定）：它不再判断一次读来得早不早、该不该在某一刻发生，提前读只由确定性用例护住，每条时序规则一个用例、一个变异体。
- 只为标题的读与跟进的读分开排，到期时仍只发一次读。
- 首页再显示时，排着只为标题的读、仍在进行或任务未知的回执，立即读一次，不等那次只为标题的读；只为标题的读在路上时，等它结束再读。

**验收。** 逐条可核对的验收清单（所有者 2026-12-18 同意把验收整理成清单）。各条的规则沿用本 ADR 原有验收的文字，一句不删、语义不改，只按规则归组，并补上方案一收口复核的 C01–C05。每条写明：规则；护住它的用例（`frontend/apps/web/src/receipts.test.tsx` 里用例名的开头），交错用例则写检查（失败时报错里的文字）；已知的审核反例；配套的变异体（审核记录 `reports/evidence/T007/review-6.md` 变异表的编号，名称见那张表）；预期。各条在最终提交上的实际结果按同一编号记在审核记录最近一次证据运行的追踪表（各表写明所在的提交；被取代的表原地注明取代它的一节，修复单元第 1 轮 R1-F05）：每个变异体由哪些用例、以哪条断言失败杀死，附日志与 SHA-256。追踪表由脚本从本节原文读出各条，对照判定日志生成，对不上的逐条列出。

反例的前缀：“ADR-085 单元”指本 ADR 背景里的 C01、C02；“第 n 轮”“结构第 n 轮”“结构收口”指结构性方案单元；“方案一第 n 轮”“方案一收口”指方案一单元；“最终差异复核”指最终修复单元的那次复核（所有者 2026-12-18 授权其 F01–F04 的修复单元）；“修复单元第 n 轮”指那个修复单元的第 n 轮审核。

完成条件与判定（G）：

- **G1｜用例与断言。** 规则：现有的回执用例照旧通过，断言的判断不改，不删断言、不跳过用例、不降低覆盖。例外，只改失败时报错的构造（所有者 2026-12-18 同意）：拿 `page.button(…)`、`page.bar()`、`page.section()` 读到的元素与 null 比较的 `assert.equal(X, null, …)`，写成 `assert.equal(X === null, true, …)`，共 71 处：一天用例 `a retry is offered a day from the first try …` 里的一处（方案一第 2 轮），与其余全部 70 处（最终修复单元；button 32、bar 24、section 14）。文件引入的是 `node:assert/strict`，原写法在 `Object.is(X, null)` 时通过，对任何 X 都与 `X === null` 相同；X 照旧在原处只算一次，说明原样，断言的个数、先后、情形与时间都不变。原写法失败时，node:assert 把整个 jsdom 元素格式化进报错，进程耗尽内存，变异体得到的是崩溃而不是断言失败（方案一第 2 轮一天的用例、方案一收口 C01 的确定性跑法都碰到过）。拿回执数据（`recheck`、`jobState`）与 null 比较的断言、`assert.ok(page.button(…))` 失败时不格式化元素，不改。用例：整个文件。预期：全部通过；最终修复单元的 70 处由 TypeScript 解析树逐处核对：这 70 处以外没有改动，assert 调用、用例与注释的个数前后相同，70 处还原以后与原文件是同一个程序（对照表与核对脚本见审核记录）。
- **G2｜变异体的判定。** 规则：变异体只在选中的用例全部跑完、至少一个以 node:assert 的断言失败时算杀死；崩溃、内存耗尽、被杀（退出码 137 等）、超时、编译错误、用例没跑完、只有非断言的错误，都记为无效（ERROR 或 INCONCLUSIVE），不算杀死也不算存活。变异体一个一个串行跑，每次在有内存上限与超时的作用域里，保留原始输出与每个失败用例的错误类型。两种跑法：跳过交错用例（下称确定性跑法）、只跑交错用例（交错跑法）；整套的结果是两者之并。修复分支的写法在落地分支上没有的（13 个，由“L”版代替）记为不适用，不跑。页面每次读失败就立即再读、没有尽头时，替身在同一毫秒收到一千个以上的请求（从页面的第一个请求算起，开页时查会话的也算，修复单元第 2 轮 R2-F02；用例自己换上的 fetch 排在这一关后面，它直接答复或挂起的请求同样计数，修复单元第 3 轮 R3-F01）以后不再答复，从此这一页的请求都不答复，用例在下一次推进时钟时（`wait` 与 `later` 都算）以断言失败（现有回执用例与 1–3000 号种子在同一毫秒最多三十几个请求），而不是一直等下去、耗尽内存（最终差异复核 F03，#51；修复单元第 1 轮 R1-F03）；之后不再推进时钟的用例在结束时失败（钩子的失败，不算杀死），所以页面这样不停地读，任何用例都不会通过。没有答复的请求在页面放弃它时（它的 AbortSignal，查会话那一轮的时限也算；以 Request 发出的，init 里没有信号时取 Request 自己的，修复单元第 3 轮 R3-F02、收口复核 C02）以放弃失败，用例结束时全部放弃；结束时的检查在每个用例的清理以后、不挡住用例自己的清理钩子，所以超限的用例不会让下一个用例等着它的会话那一轮（修复单元第 1 轮 R1-F02）。替身自己的检查是名字以 `ADR-086 G2 harness` 开头的用例（修复单元第 2 轮 R2-F04 统一了前缀）：头两个先后相连，前一个让查会话落在超限以后，`later` 与 `wait` 都以断言失败，后一个照常开页，它的查会话照常得到答复；另一个从页面的第一个请求算起，同一毫秒第一千个以后的请求不再答复（R2-F02）；再一个核对每个请求都在替身做任何事以前按原样记下，以 URL 或 Request 发出的取完整地址与方法，超限以后的也记下（R2-F03），超限以后的未知请求被截住、放弃时以放弃失败，不吞掉它的结果（修复单元第 3 轮 R3-F04）。第 3 轮另加三个：一个只按本条的一千计数、不用替身的常量，第一千个得到答复、第一千零一个被截住（R3-F03）；一个在替身前面换上直接答复的 fetch，请求照样各计一次、超限照样截住，换回以后由替身答复（R3-F01）；一个以 Request 发出、被截住的请求，在它自己的信号放弃时以放弃失败（R3-F02）。修复单元收口复核以后另加两个：一个在替身前面换上把每个请求都挂起、不答复的 fetch，每个请求在发出时、得到答复以前就已计数，超限以后被截住的请求不进入那个 fetch，按它被调用的次数核对（收口复核 C01）；计数的起点在换上那个 fetch 以前、按页面开页时记下的请求数定，不取替身自己的计数；那个 fetch 记下每个请求进入时的计数，逐一核对每个请求都在进入以前计数；推进一毫秒以后再发的请求仍被截住、不进入那个 fetch（C01、C02 修复单元第 1 轮 F01–F03）；一个以 Request 发出、另带一个没有信号的 init（如 `{ credentials: 'same-origin' }`），被截住时为未答复，在 Request 自己的信号放弃时以放弃失败（收口复核 C02）。替身的这些检查各配只改替身的变异体，编号从 201 起，判定照本条，结果在审核记录里。
- **G3｜清单怎样用。** 规则：本单元的验收完成，是下面 P、I、T 各条列出的用例在最终提交上通过、列出的变异体按这一条的预期被杀死（标为等价的除外，各附理由），I 组另要交错用例的固定种子与种子范围通过。清单不是产品正确性的全部定义，也不豁免缺陷：真实用例证明的产品缺陷，不论清单是否写到，照常报告、照常阻塞；一条检查做不到它写明要查的事（有违反这条规则的写法，这一条的用例全部通过），是这一条的测试缺陷，照常阻塞。清单写明的检查以外、没有验收依据的更强检查（新的不变量、更细的替身或时序模型）记为后续待办，不阻塞；要把它变成要求，先改这份清单（改合同，由所有者合并）。

决定各条与审核给出的固定序列（P）。预期：只选这一条列出的用例来跑（照 G2 判定），列出的每个变异体都判为杀死，且以断言失败的用例里至少一个失败在初始化以后（不是页面初始化的断言 the command bar is on the home page）：别的用例失败连带后面用例初始化失败的，不算这一条的证据（最终差异复核 F03）。

- **P1｜第 1 条：只为标题的读分开记。** 规则：只为标题的读与跟进的读分开记，不顶替；一次存入读同时还清两种；只为标题而发的读失败，只再欠只为标题的读；已不再欠的只为标题的读撤掉，看完待定标题就撤，作罢时同样撤，撤掉以前算下一次读时也不算它。固定序列：旧的退避到期以前标题再待定，立即读最新的回执，不读旧的（第 1 轮 R1-F02）。两张回执的标题在一小时结束前七秒待定，为它补的读都失败，退避落在一小时以外，第二张的任务读跨过一小时；过了一小时标题作罢。先前开始的第三张的读迟到答复让标题再待定、第二张的任务读失败，两种先后下回首页续一小时以后，都不为标题读第二张（第 2 轮 R2-F01）。合并 main（ADR-053 第 6 条）以后第二张的任务读退避三十秒，落在一小时以外：一小时结束前七秒开始，三秒以后回首页一次（退避已作罢，立即读任务，结构收口 C05），让这次任务读跨过一小时，两种先后照旧；合并时改写成的“迟到答复与回首页”两种先后也保留（方案一第 1 轮 R1-F06）。用例：`ADR-086 point 1:`；`round 1 R1-F02:`；`R3-F04: a read asked only for a title that fails (503)`；`round 2 R2-F01: a title given up`；`round 2 R2-F01, rebuilt (plan one round 1 R1-F06)`；`a title pending, both saves that show it read once more failed`。反例：第 1 轮 R1-F02，第 2 轮 R2-F01，方案一第 1 轮 R1-F06。变异体：#7、#8、#9、#14、#15、#25、#26、#27、#72。
- **P2｜第 2 条：暂停期间记下的读。** 规则：任务 404 的暂停不论怎样解除，当时欠的跟进的读与只为标题的读标为记下的；重查每次从任务读起时，只保留记下的读（只为标题的，标题仍待定才保留）与重新抓取的答复要的读；暂停解除以后才欠的读不是记下的；同一种读再欠一次、更早到期的，保留记下的标记。固定序列：标题在首页再显示以前已定下，重查读到任务以后要读存入，那次读发出以前首页又显示一次：重查从任务读起，任务读失败（503）时不读存入，任务再读到以后才读存入（ADR-085 单元 C02）。任务 404 的暂停四种解除以后才开始重查，记下的标题读在重查的任务读失败以后照样发出（第 1 轮 R1-F01）。任务 404 的查会话说任务已不在、此时还没有重查，之后重试回 409，回首页重查的任务读失败以后照样发出记下的标题读（第 2 轮 R2-F05）。用例：`ADR-086 point 2:`；`closing C02: the title settled before the home page shows again`；`round 1 R1-F01:`；`round 2 R2-F05:`；`a retried save whose next read is due as the home page shows again`。反例：ADR-085 单元 C02，第 1 轮 R1-F01，第 2 轮 R2-F05。变异体：#3、#4、#5、#6、#23、#24、#45、#46、#47、#48、#49。
- **P3｜第 3 条：下一次读。** 规则：有读在路上，或 404 的查会话还没清（存入 404 的重做除外）时不读；任务读与存入读都到期时先读任务；否则读最早到期的那一个；存入 404 的重做排在任务读之前；不再欠的只为标题的读不算。用例：`R1-F02: a save’s job read 404 held till the home page shows`；`a save’s job read 404 twice, neither check answered`；`a failed save’s job asked again while its save read 404 off the home page`。反例：无。变异体：#10、#11、#12。
- **P4｜第 4 条：“已经有读要来”。** 规则：首页再显示时，失败而还不知道任务的回执，没有读在路上、也没有欠跟进的存入读或任务读，就读任务（ADR-040）；仍在进行的回执同样读存入；存入 404 的查没有答复时，没有欠跟进的存入读，就在一小时以内再读；两处都不算只为标题的读：欠着的不算，只为标题而发、还在路上的也不算，那次读失败只再欠只为标题的读。固定序列：失败存入的任务在它一小时结束前两秒读到 404，查会话没有答复；只为标题的读遇到 503 而退避，别的存入定下标题。过了一小时回首页：读它的任务，重试再出现，不再为标题读它（ADR-085 单元 C01）。首页再显示时只为标题的读在路上，它失败、标题由别的存入定下以后，照样读任务；标题在首页再显示以后才定下，任务照样立即读（第 1 轮）。用例：`closing C01: a failed save’s job 404 met two seconds before its hour ends`；`round 1: a failed save’s read owed only for a title`；`round 1 follow-up: a failed save’s read made only for a title`；`ADR-086 point 4 (a save under way)`；`round 2 R2-F01, rebuilt (plan one round 1 R1-F06)`。反例：ADR-085 单元 C01，第 1 轮。变异体：#13（等价：查在路上时这张回执什么都不读，查没有答复以后才排下一次读，那时只为标题的读不在路上）、#16、#18、#42、#43（等价：同一会话里欠着重新抓取要的读时，一定也欠着跟进的读，或有一次在那以后发出的存入读在路上，原代码再排一次立即读与不排结果相同）、#44。

交错用例（I）。用例：`ADR-086: the following’s events interleaved at random`（种子 1–30，40 步）；`ADR-086, the reviews’ seeds`（固定种子，见 I9）。预期：交错跑法下，列出的每个变异体让交错用例以断言失败，报错里至少有这一条列出的一项检查的文字。

- **I0｜事件。** 规则（交错用例要覆盖的事件，不是检查）：用固定种子随机组合事件：存入；各种答复（进行中、完成、失败、503、404）；查会话答复与否；重试回 202、409、404；时钟推进（定时器跑或不跑、推到一小时结束前）；离开与回到首页。读被放弃时立即失败，与浏览器一样。交错用例只断言不论之前发生什么都成立的事（方案一）：一次读来得早不早、该不该在某一刻发生，不由它判断，由 T 组的确定性用例护住。
- **I1｜一次一读。** 规则：每一步之后，没有一张回执同时有两次读在路上。检查：`a read begun while another is out`。反例：无。变异体：#61。
- **I2｜读与请求的路径。** 规则：每次读是 GET，完整的路径只能是这张回执自己的存入（`/ingestions/{存入}`）或任务（`/jobs/{任务}`），后面不带别的（方案一第 2 轮 R2-F03，第 3 轮 R3-F02）；页面发出的每个存入与任务的请求，替身认不认得都算，方法与完整路径是 `POST /ingestions`、`GET /ingestions/{存入}`、`GET /jobs/{任务}`、`POST /jobs/{任务}/retry` 四种之一，存入与任务属于用例做过的存入（方案一收口 C01）。核对的是页面发出的原始地址：每个请求以 /api/v1/ 开头，前缀只有一次；存入与任务的请求是 /api/v1 加上这四种之一，前缀重复、缺失的都算违反，编号不属于用例做过的存入的也算违反，不当作哪一张的（最终差异复核 F01）。从页面的第一个请求（开页时查会话）核对起，交错用例让页面发的请求逐一列出：`GET /api/v1/auth/me`、`GET /api/v1/settings/preferences`、`POST /api/v1/ingestions` 与做过的存入的那三种，此外的都算违反，路径与编号之间少了斜杠的也是（修复单元第 1 轮 R1-F01）。每个请求在替身做任何事以前按原样记下：超限扣住以前，去掉前缀与分路以前；以 URL 或 Request 发出的，取它的完整地址与方法（修复单元第 2 轮 R2-F03）。检查：`asked as`；`a request`。反例：方案一第 2 轮 R2-F03，第 3 轮 R3-F02，方案一收口 C01，最终差异复核 F01，修复单元第 1 轮 R1-F01，第 2 轮 R2-F03。变异体：#76、#83、#90、#95、#96、#97、#100、#101。
- **I3｜答复的归属与记下。** 规则：每次答复记在读它的那张回执上：任务的答复各带这张回执自己的次数，每张回执记下的任务状态与存入状态都是它自己的（方案一第 3 轮 R3-F01）；一次仍在路上的读得到答复以后，这张回执记下的正是这次答复：任务的状态与次数、存入的状态（这张回执已不在的不算；方案一收口 C02）。检查：`keeps the status of`；`keeps a job state of attempt`；`not kept`。反例：方案一第 3 轮 R3-F01，方案一收口 C02。变异体：#82、#91。
- **I4｜回首页续一小时。** 规则：最后在同一会话里回首页一次（会话核对有答复），已过一小时而该读的续一小时，正好从回首页那一刻起一小时（方案一第 1 轮 R1-F03，第 2 轮 R2-F04）。检查：`not followed exactly an hour more`。反例：第 2 轮 R2-F02，方案一第 1 轮 R1-F03，第 2 轮 R2-F04。变异体：#28、#29、#68、#78、#80。
- **I5｜重试的提供与请求。** 规则：提供重试的回执（ADR-040：失败的存入，任务失败、还有次数，失败的原因在任务，首次存入不满一天；方案一第 1 轮 R1-F05）与显示的重试按钮按显示的先后一一对应，每次随机点其中一个：恰好发出一个请求，路径是被点的那张回执自己的任务，推进零毫秒以后也只有这一个（方案一第 1 轮 R1-F01，第 2 轮 R2-F01）；每张恰好点一次，收尾结束时重试请求的总数与逐次路径仍是这些。检查：`retries shown for`；`a retry offered again`；`retry clicked, asked`；`retries of saves`；`retries asked`。反例：结构收口 C04，方案一第 1 轮 R1-F01、R1-F05，第 2 轮 R2-F01、R2-F06。变异体：#59、#60、#64、#65、#66、#74、#81。
- **I6｜重试的答复生效。** 规则：答复都生效，不必再回首页：202 读存入，409 读任务，另一张正在重查也一样，这张回执已有读在路上的，等那次读结束（方案一第 1 轮 R1-F02）；答复要的读发出以后仍在路上，没有被放弃（方案一第 3 轮 R3-F03）；404 任务记为已不在；没有一张停在重试中（结构第 3 轮 R3-F02），也没有再提供重试的。检查：`its retry answered`；`its retry left unanswered`；`a retry offered again`。反例：结构第 3 轮 R3-F02，方案一第 1 轮 R1-F02，第 3 轮 R3-F03。变异体：#38、#67、#84。
- **I7｜回首页以后读到。** 规则：离开再回首页，读都立即答复（存入照回执现在的状态；任务答复重新排上，重查中的任务答复失败，重查接着读存入），时钟每次推进半秒、共半分钟：已过一小时而该读的续一小时，正好一小时；重试过的先读任务、后读存入，只算这次回首页以后开始的读（方案一第 2 轮 R2-F03），重查结束；一小时还剩一分钟以上的不停住：失败而任务未知的读到任务，仍在进行、失败而任务重新排上或已完成（读到的存入已过时）的读到存入。检查：`not read afresh before its save`；`its recheck not ended`；`its job not known, not read`；`under way, its save not read`；`not followed exactly an hour more`。反例：第 2 轮 R2-F03，方案一第 2 轮 R2-F03。变异体：#30、#32、#62、#63、#77。
- **I8｜过了每张的一小时。** 规则：再离开到每张回执都过了一小时，回首页：该读的每张都续一小时，半分钟以内读到任务与存入，重查都结束（ADR-040）。检查：`past every hour`。反例：无。变异体：#28、#62、#63。
- **I9｜固定种子。** 规则：默认跑 1–30 号种子（40 步）；另跑审核给出反例的固定种子 311（80 步）、2577、119、197（结构第 3 轮；R3-F02 的 12 与 R3-F03 的 10 在默认范围里），以及 1067 与 779（收尾时两张回执提供重试，结构收口 C04 的情形），244 与 316（各 1000 步，收尾时首次存入已过一天、不再提供重试，方案一第 1 轮 R1-F05）。最终提交上另跑 1–1000 号（40 步与 80 步）与 1001–3000 号（40 步）。用例：`ADR-086: the following’s events interleaved at random`；`ADR-086, the reviews’ seeds`。预期：都通过。

时序规则（T）。一次读什么时候来、什么时候不来，每条规则一个固定序列的用例，各配至少一个变异体，跳过交错用例也被杀死。原来交错用例的断言、审核反例、现在护住它的确定性用例与变异体的逐条对应（方案一，所有者边界 2）见审核记录方案一一节。预期同 P 组。

- **T0｜最后一毫秒与常量。** 规则：“不读”“不早于”都在到期或一小时结束前最后一毫秒看一次，提前一毫秒的读也看得到（方案一第 1 轮 R1-F04）；时间按 ADR-053 写成秒、分、小时，不取实现里的常量，常量差一毫秒也看得到（方案一第 2 轮 R2-F05）。用例：`ADR-086 timing (closing C02)`；`ADR-086 timing (round 3 R3-F05, closing C05)`；`ADR-086 timing (round 3 R3-F04)`；`ADR-086 timing (round 3 R3-F01)`；`ADR-086 timing (round 3 R3-F03)`；`ADR-086 timing (closing C01)`；`closing C01: a failed save’s job 404 met two seconds before its hour ends`；`round 2 R2-F01, rebuilt (plan one round 1 R1-F06)`。反例：方案一第 1 轮 R1-F04，第 2 轮 R2-F05。变异体：#69、#70、#71、#79、#80。
- **T1｜任务未知的立即读任务。** 规则：失败而任务未知的，回首页时立即读任务（ADR-040）。用例：`a failed save whose job read fails as its hour ends`；`closing C01: a failed save’s job 404 met two seconds before its hour ends`；`round 1: a failed save’s read owed only for a title`。反例：第 2 轮 R2-F04。变异体：#50、#62。
- **T2｜任务读的退避。** 规则：任务读没有答复以后的退避（ADR-085 第 2 条任务 404 的查会话没有答复以后再读任务，写的“3 秒”也是这一种）照 ADR-053 第 6 条：一小时的头十分钟三秒，之后三十秒；退避到期时读，回首页时退避未到的不提前读（结构第 3 轮 R3-F01）。任务 404 的查会话没有答复、恰在一小时的第十分钟放弃的，三十秒以后再读；早一毫秒放弃的，三秒以后；退避中回首页都不提前读（方案一第 3 轮 R3-F05）。查会话在第五秒放弃，不早于第五秒：放弃前一毫秒仍在路上（ADR-085 第 2 条，方案一收口 C04）。用例：`a failed save whose job cannot be read: asked every three seconds`；`ADR-086 timing (round 3 R3-F01)`；`ADR-086 timing (plan one round 3 R3-F05)`；`ADR-085, closing check C02 and C03`。反例：结构第 3 轮 R3-F01，方案一第 3 轮 R3-F05，方案一收口 C04。变异体：#51、#52、#53、#54、#86、#87、#88、#93。
- **T3｜退避落在一小时以外。** 规则：退避落在一小时以外的照 ADR-053 作罢，不读任务；回首页时在路上、因页面睡着超时而被放弃的那次读也一样（结构第 3 轮 R3-F05）。回首页以前退避已经作罢的，作罢的只是那一次退避：一小时还没过的，回首页立即读任务；已过的，续一小时后立即读（结构收口 C05）。用例：`ADR-086 timing (round 3 R3-F05, closing C05)`；`a failed save whose job read fails as its hour ends`；`round 2 R2-F01, rebuilt (plan one round 1 R1-F06)`。反例：结构第 3 轮 R3-F05，结构收口 C05。变异体：#55。
- **T4｜任务重新排上以后的存入读。** 规则：回首页时任务读在路上的，那次读就是回首页要的读，不另排存入读；任务答复重新排上的，为它新排的跟进存入读在三秒以后，不早于三秒（结构第 3 轮 R3-F03、结构收口 C01）；三秒落在一小时以外的不读，不提前（结构收口 C02），回首页续一小时后读。三秒只管这次新排的读：答复以前已经欠着、更早到期的存入读（例如只为标题的读）照原来的到期时间读，不推迟（第 1、3 条，同一种读只留最早的一次；方案一第 1 轮 R1-F07）；重查中的任务答复不论任务怎样，都立即读存入，那次读结束重查（ADR-040）。用例：`ADR-086 timing (round 3 R3-F03)`；`ADR-086 timing (closing C01)`；`ADR-086 timing (closing C02)`；`ADR-086 timing (plan one round 1 R1-F07)`；`a failed save whose job is queued again (a retry from another page)`；`a failed save whose job was queued again as its hour ended`；`after a 409, back on the home page the job is read before the save`；`a retried save whose next read is due as the home page shows again`。反例：结构第 3 轮 R3-F03，结构收口 C01、C02，方案一第 1 轮 R1-F07。变异体：#30、#31、#32、#39、#56、#57、#73、#85。
- **T5｜一小时边界上的存入读。** 规则：离一小时结束不到半秒的存入读照常发出（结构第 3 轮 R3-F04）。用例：`ADR-086 timing (round 3 R3-F04)`。反例：结构第 3 轮 R3-F04。变异体：#40。
- **T6｜只为标题的读失败以后。** 规则：只为标题的读答复失败而任务未知的，读任务（结构收口 C03）；回首页时只为标题的读在路上，失败而任务重新排上的回执照样欠一次存入读：那次读失败、标题已由别的存入定下以后，立即读存入（第 4 条）。用例：`R3-F04: a read asked only for a title that fails (503)`；`ADR-086 (plan one round 3 R3-F04)`；`ADR-086 point 4 (a save under way)`。反例：结构收口 C03。变异体：#44、#58。
- **T7｜两张提供重试的回执。** 规则：两张提供重试的回执，一张重试以后在重查中，另一张仍提供重试，请求发往它自己的任务（结构收口 C04）；两张的重试都回 202，或第二张回 409，不离开首页就各读存入、读任务（方案一第 1 轮 R1-F02），这些读答复以后两张的重查都在这次首页上结束（方案一第 3 轮 R3-F03）。用例：`ADR-086 (closing C04, plan one round 1 R1-F02)`。反例：结构收口 C04，方案一第 1 轮 R1-F02，第 3 轮 R3-F03。变异体：#59、#60、#64、#65、#67、#74、#84。
- **T8｜重试时只为标题的读在路上。** 规则：点重试时这张回执已有只为标题的读在路上的，那次读结束（503）以后立即读存入（202）或任务（409）（方案一第 2 轮 R2-F02）；那次读答复失败的（在重试以前发出，已过时），任务这时未知，照第 3 条先读任务，读到任务以后立即读存入，重查照样在这次首页上结束（方案一第 3 轮 R3-F04）；那次过时的答复以后、任务的答复以后，重查都还在进行，只有它自己的存入读结束重查（方案一收口 C03）。用例：`ADR-086 (plan one round 2 R2-F02)`；`ADR-086 (plan one round 3 R3-F04)`。反例：方案一第 2 轮 R2-F02，第 3 轮 R3-F04，方案一收口 C03。变异体：#75、#92、#99。
- **T9｜重试的一天。** 规则：失败存入的重试在首次存入一天以内提供，过了一天不再提供（ADR-040，方案一第 2 轮 R2-F06）：一天的最后一毫秒回首页（会话核对有答复）仍提供，在那一毫秒点它恰好发出一次重试请求（方案一第 3 轮 R3-F06）；点它以后推进零毫秒（时钟不动），重试请求仍只有一次（方案一收口 C05）。用例：`ADR-040 (plan one round 2 R2-F06)`；`ADR-040 (plan one round 3 R3-F06)`；`a retry is offered a day from the first try`。反例：方案一第 2 轮 R2-F06，第 3 轮 R3-F06，方案一收口 C05。变异体：#81、#89、#94。
- **T10｜重试回 202 以后。** 规则：重试回 202 以后不停在重试中（结构第 3 轮 R3-F02），答复以后这张回执即不再标为重试中（最终差异复核 F02）；答复是服务器那样的完整 `JobReceipt`（所点任务的 `job_id` 与 `status_url`）时也一样，正文没有完整到来的 202 照旧（修复单元第 1 轮 R1-F04），正文解析失败的 202 也一样（修复单元第 2 轮 R2-F01）。用例：`ADR-086 (closing C04, plan one round 1 R1-F02)`；`a retry answered 200 is not the answer retryJob has`；`a retry queued (202) whose answer’s body did not come whole`。反例：结构第 3 轮 R3-F02，最终差异复核 F02，修复单元第 1 轮 R1-F04，第 2 轮 R2-F01。变异体：#38、#98、#102、#103。

**变更测试。** 去掉第 1 条的分开（只为标题的读顶替别的读）、第 2 条的标记规则、第 4 条的判断，都有测试失败。第 2 轮另加：作罢时不撤读、撤读放在看待定标题以前、回首页不续一小时、重查读到任务以后不读存入、任务重新排上不读存入、回首页要的任务读推迟三秒、任务读的退避改成立即或半分钟、任务已不在时只在重查中才标记，都有测试失败。第 3 轮（结构性方案，方案一以前）另加：回首页时退避未到就读任务、重试回 202 以后停在重试中、任务重新排上半秒就读存入、离一小时结束不到半秒的存入读作罢、退避落在一小时以外仍立即读任务，当时都有交错用例失败；方案一以后，其中四种时序规则（回首页时退避未到就读任务、任务重新排上半秒就读存入、离一小时结束不到半秒的存入读作罢、退避落在一小时以外仍立即读任务）改由确定性用例杀死，只跑交错用例时存活。方案一另加：每条确定性用例的变异体跳过交错用例也被杀死；交错用例的不变量（并发读、重试的请求与答复、不停住、续一小时、重查结束）各有变异体只跑交错用例也被杀死。方案一第 1 轮另加：两张回执的重试请求对调、重试请求用存入编号、另一张正在重查时重试不排读、尚无状态的回执回首页只续十分钟、提前的读截到一小时结束前一毫秒（任务重新排上以后的存入读、任务读的退避、跟进的下一次三处）、任务重新排上把更早欠着的标题读推迟到三秒以后、重试不看一天、有任务读在路上时不撤标题读，都有测试失败。方案一第 2 轮另加：另一张在重查时由定时器再发一次重试、点重试时已有读在路上则答复不排读、重查的任务读用存入编号、回首页的重查沿用在路上的旧任务读、尚无状态的回执续两小时、三秒与一小时的常量各短一毫秒、重试不看一天，都有测试以断言失败。方案一第 3 轮另加：读任务时用最新一张已完成回执的任务、重查的任务读带上重试的路径、另一张在重查时把重试答复要的读立即放弃、重查中的任务答复三秒以后才读存入、任务 404 的查没有答复以后一律三秒再读、十分钟的常量长或短一毫秒、重试的一天短一毫秒，都有测试以断言失败。方案一收口另加：既不是退避也不是重查的任务读在路径末尾多一个斜杠、任务的答复不记下、只为标题的读的答复也结束重查、查会话的时限短一毫秒、一天将尽时由零延时的定时器再发一次重试，都有测试以断言失败（前两个在交错跑法，后三个在确定性跑法）。最终差异复核以后另加：任务读的地址带两遍 /api/v1、任务的 GET 不带 /api/v1、任务读用一个不属于任何存入的编号，交错用例以断言失败；重试回 202 以后仍标为重试中，T10 自己的用例以断言失败；重查中、重试以前发出的读答复失败以后不读任务，T8 自己的用例以断言失败。修复单元第 1 轮以后另加：任务读的路径与编号之间少一个斜杠、开页时页面自己的查会话不带 /api/v1，交错用例以断言失败；重试的 202 带着任务编号时仍标为重试中，T10 自己的用例以断言失败。修复单元第 2 轮以后另加：重试的 202 正文解析失败时仍标为重试中，T10 自己的用例以断言失败。以上每个变异体按编号归入 P、I、T 的一条，判定照 G2。

**影响的文件。** `frontend/apps/web/src/ingest.ts`、`frontend/apps/web/src/receipts.test.tsx`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-060｜T007 第七片：正文过短的网页按网址保存｜接受

**背景。** docs/09 的 2.0 增补与 docs/11：抓取并清洗后正文少于 500 个字符时，按网址（`website`，`bookmark`）保存，不当文章；阈值与 Mozilla Readability 的默认值 charThreshold=500 一致（S12）。docs/02 第 1 节：类型在存入时确定，之后只能改子类型。docs/31 第 2 节：`/网页` 是“按文章处理，抓正文并存整页快照”，命令带 `hints.type_hint` 为 `article`（`contracts/commands.json`）。ADR-058：文章项等抽取结束，存入到那时才结束；第 4 条：没有块的网页照样成为一个版本，正文过短留给本片。ADR-059：标题换成网页标题。

**决定。**

1. **怎么数。** 正文的字符数是核对过的文档里每一个块（含嵌套的，`canonical.walk` 走到的）的 `text` 的 Unicode 字符数之和。容器块只存自己的文字（引用开头直接写的字在引用自己的 `text` 里，列表项的在列表项里），不重复存子块的（docs/10 第 8 节、ADR-056），所以两者都数、不会数两遍；代码、表格（单元格之间的制表符与换行也算）、公式、引用里的字都算。Readability 数的是正文节点 `textContent` 的长度（UTF-16 码元），中文与常用字符两者一样，只在补充平面的字符上差一。
2. **何时按网址保存。** 抽取任务的写回里，锁下再判断（ADR-058 第 6 条）之后，正文少于 500 个字符，并且在存入与资源的锁下再查，下面三条都成立时：
   - 这一项仍在 `processing`，即存入还没结束。存入结束以后（抽取失败到底，项已结束），管理员重试抽取任务只重新排任务、不重新打开项（ADR-058 第 3 条），读到的短页照文章写版本，类型是存入结束时的；
   - 这个资源没有哪一次存入指明文章（第 3 条）；
   - 同一原件、解析器、流水线还没有版本。抽取期间别的事务写下的，照 ADR-058 第 6 条处理：已验证的设为当前、仍是文章，没有验证的重试、再失败。

   这时：
   - 不写正文版本；
   - 资源改为 `website`、`bookmark`，`processing_state` 为 `ready`（网址要求的基础产物是链接），`revision` 加一，`updated_at` 是写回的时间；标题照 ADR-059 第 1 条换成网页标题（只在标题仍是存入时写下的链接时换；网页既没有标题也没有标题块、清洗拿地址代替时不换），`content_language` 照 ADR-058 第 6 条写（网页没写语言时保留资源原有的）；
   - 原件留着（`source_artifact_id` 不变，`getAsset` 可以下载）；
   - 这一项结束为 `succeeded`，存入随之。
   这一步仍在存入之内（项等抽取，ADR-058 第 2 条；第一条保证存入没有结束），类型是在存入时定下的，不违反 docs/02 第 1 节。

   同一原件、解析器、流水线的已验证版本已经在时（ADR-058：不再清洗，直接设为当前版本），照样用它、仍是文章，不数它的正文：本阶段只为正文够长或指明文章的网页写版本，已在的版本写下时已按本条判断过（合入第 5、6 片审核后的终版时定）。
3. **指明是文章的不降。** 用 `/网页` 或接口带 `hints.type_hint: article` 存入的，正文再短也照 ADR-058 写版本、仍是文章：使用者说了按文章处理。抽取期间合并进来的存入也算（同一链接先普通存入，再用 `/网页` 存入）：看这个资源所有项所属的存入，不只看抽取任务那一项的。
4. **回执。** `getIngestion` 的项类型是资源的（ADR-037），回执最后一次读到的就是网址的类型标记与网页标题。同一链接在抽取期间又存入时，后一次存入的回执先以文章结束、不再读；前端照 ADR-059 第 2 条共享标题的规则，在各张回执之间共享资源的类型与子类型：以开始得较晚的那次读到的为准，重叠的两次读到不同时再读一次。先结束的回执也随之换成网址的标记。
5. **测试的替身网页。** 跑全部阶段的测试里，替身网页（`tests/conftest.py` 的 `PAGE`、`tests/security/test_fetch_job.py` 的 `PAGE`）与抽取任务测试的文章页，正文都至少 500 个字符，仍是文章；正文过短另有测试。T006 第 8 片（ADR-069，`tests/security/test_content_api.py`）读没有块的版本的用例，第 7–14 片落地时改以 `hints.type_hint: article` 存入那个空页面（第 3 条）；它造另一版时改文章的第一段（文章页加长以后不止一段）。
6. 不改接口、表、列、命令、枚举值。
7. **AI 策略。** docs/12 第 3 节：策略在内容第一次被任何模型读取之前就生效，自动规则只能让有效策略不变或更严。抽取结束以前，资源可能仍是文章，也可能变成网址；存入时排入的意图任务（`app/ai/suggest.py`）可能先跑：
   - 文章还可能按网址保存时，`inherit` 取文章与网址两种偏好中较严的（`policy.SETTLING`），路由与外发每次读策略都带上它；外发的最后一次判断先锁资源行，再用另一条语句读策略，项与存入读的是锁到以后已提交的（ADR-031 第 2 条）。结束项的写入在改项以前先锁资源行（FOR NO KEY UPDATE，与那把 FOR SHARE 互斥）：抓取与抽取结束项（`pipeline.end_fetch`）、只能保存的调用方取消存入（能删除的照旧锁住存入造的资源，再提交）；请求写出期间结束的项，等请求写完才提交；取消等到资源行以后先再核对调用方（`auth.still_signed_in`），再写。“还可能”指：有项在 `processing`，或在 `needs_action`（抓取受阻，管理员重试抓取时回到 `processing`），并且没有存入指明文章；
   - 按网址保存时，先锁工作区行（FOR SHARE，与出口的最后一次判断同一顺序：先工作区、后资源；成员偏好的写入者先以 FOR NO KEY UPDATE 锁它，ADR-031 第 2 条），再锁资源，然后读偏好：读到的偏好到提交为止没人能改，之前改的读到已提交的。`inherit` 按文章算（即两种中较严的）比按网址算严，就把较严的值写成资源自己的 `ai_policy`，与 `merged_policy` 合并不同类型的存入时一样。变成网址以后，不比之前更容易外发；
   - 抽取期间合并进来的存入，`merged_policy` 按资源此刻的策略（两种中较严的）计算；这次存入自己的内容是没有指明类型的文章、网页还在读（有项在 `processing` 或 `needs_action`）时，也按两种中较严的算，与它单独存入时一样，不论资源别的存入是否指明文章（指明文章的、别的类型的、网页读完以后合并的，按它自己的类型）。合并同样先锁工作区行、再锁资源。合并进来的存入指明文章时，资源从此只按文章继承（第 3 条）；合并以后资源继承到的比合并以前资源的有效策略、或这次存入单独存入时的有效策略松，就把两者中较严的写成资源自己的 `ai_policy`（资源自带 `remote_allowed`、这次存入继承时，`merged_policy` 让资源继承：前者的显式放行不替后者的内容放行）：合并不让任何一方的内容比以前更容易外发。

**代价。**
- 只数字数：500 个字符的导航残留与 499 个字符的短文，前者成为文章、后者成为网址。
- 中文的 500 个字比英文的 500 个字母内容多得多，阈值不分语言。
- 回执上这一项的类型标记在抽取完成时从网页变成网址。
- 网址的偏好较严时，抽取结束以前文章按较严的发给模型，比它最后成为文章时允许的更严；抓取受阻、没人重试的文章一直如此。
- 按网址保存、合并进指明文章的存入时写成资源自己的策略，以后偏好放宽它也不跟着放宽（与合并不同类型的存入一样）；抽取期间同一链接存入两次、其中一次用 `/网页` 的文章（不论先后），因此可能比只用 `/网页` 存入一次的同一网页严。
- 抽取任务的写回与合并存入多锁一次工作区行（FOR SHARE），与成员改偏好互相等待（都很短）。
- 抓取、抽取结束项与只能保存的调用方取消存入，多锁一次资源行：带着这个资源的生成请求正在写出时，要等它写完（最长到那次调用的截止时间，ADR-031 第 3 条）。
- 读策略时对文章按资源查它的项与存入；`ingestion_items` 没有 `resource_id` 的索引，项很多的工作区要等合同加索引。

**验收。** `tests/security/test_extract_job.py` 用真实 PostgreSQL 与本机受控站点：
- 正文 499 个字符的网页：没有版本，资源 `website`、`bookmark`、`ready`，`revision` 加一，标题是网页标题，原件还在；回执的项类型是网址，项 `succeeded`、存入 `completed`。
- 正文恰好 500 个字符的仍是文章，写版本。
- 字符只在嵌套的列表项里的，照样数到。
- 用 `hints.type_hint: article` 存入的短网页仍是文章，写版本；抽取期间用它合并进来的也是。
- 存入结束以后，管理员重试抽取读到的短网页仍是文章，写版本。
- 抽取期间别的事务写下同一原件的版本：已验证的设为当前，没有验证的照样重试、失败；正文长短都一样。
- 边界样本直接写 499 与 500 个字符（不随实现的常量变）；补充平面的字符算一个；代码、表格（含分隔符）、公式、引用自己的文字各有恰好 499 与 500 个字符的样本。
- 500 个字符的网页标题，写成文章版本与按网址保存都完整保留。
- 按网址保存以后，同一个任务再跑一次：任务第二次成功，资源、项与存入的整行什么也不改，回执仍指向这个资源、显示网址。
- AI 策略（第 7 条）：网址的偏好较严时，抽取结束以前文章的有效策略是较严的，结束以后是它类型的，指明文章的不受影响；文章的偏好较严时，按网址保存把较严的写成资源的策略，一样严或网址的较严时仍是 `inherit`；抽取期间合并进来的另一类型的存入，按较严的写成显式策略；合并进来指明文章的存入（继承或自带 `remote_allowed`），网址的偏好较严时把合并以前的较严策略写成显式策略，读完网页（仍是文章）以后也是，一样严时仍是 `inherit`，没有指明类型的合并不写（这些合并都核对已提交：存入 `completed`、项 `duplicate`、资源的两个修订号各加一）；自带 `disabled` 的短页，文章的偏好比网址的严，按网址保存前后都是 `disabled`；按网址保存的样本，保存以前的存储值与有效策略逐个核对。路由（`tests/security/test_routing.py`）与外发的第一次、最后一次判断，对项在处理、抓取受阻的文章都按较严的路由，项结束、指明文章、别的资源的项与存入、别的类型都不算。
- 成员偏好与按网址保存的两种先后（真实 PostgreSQL 的锁）：偏好先写、未提交时，写回等它、按提交后的偏好写上较严的策略；写回先锁住时，偏好的写入者等写回提交。合并存入同样两种先后：偏好先写时，合并等它、读提交后的；合并锁住工作区行、等资源行时，偏好的写入者等合并提交（合并已提交：存入 `completed`、项 `duplicate`、资源的两个修订号各加一）。
- 两次普通存入同一链接，一次自带 `local_only`、一次继承，两种先后都按两种中较严的；第二次指明文章的按文章、另一类型的按它的类型；一次用 `/网页`、一次没有指明类型，两种先后都是较严的；网页读完以后合并进来的按它的类型（合并已提交，同上）。一次用 `/网页` 并自带 `remote_allowed`、一次没有指明类型，网址的偏好为 `local_only` 或 `disabled`，网页在读或抓取受阻（找不到网页；网页有了以后 `refreshResource` 重新抓取），两种先后都把较严的写成资源的策略，读完网页以后也是（文章 `ready`、当前版本是写下的那个，项 `succeeded`，抽取任务成功）。
- 抽取开始以后（子进程读网页期间）、写回等资源锁期间合并进来的 `/网页` 存入，短页仍是文章。
- 出口的两次判断：项在处理与抓取受阻的文章，本机与远程条目，偏好在调用前与查名字期间收紧，都按较严的拒绝；最后一次判断等资源行的锁期间，别的事务结束项（读成文章）并提交，按提交后的项判断，按文章的策略路由；项已结束、存入指明文章的文章（同一工作区另有在读的文章），网址的偏好在调用前与查名字期间收紧，仍放行；请求写出期间（最后一次判断持有资源行），抓取（回复是视频）与只能保存的调用方取消存入要结束项，都等它写完，等的时候还没锁住项（`tests/security/test_fetch_job.py`）；抓取受阻、`refreshResource` 重新排队、worker 还没接手的项，只能保存的调用方取消时也等（`tests/security/test_refresh_api.py`）；取消等资源行期间，调用方的用户或工作区被停用、凭据到期，放开以后返回 401，存入、任务、项与资源都不改（只能保存的与能删除的调用方）。
- 前端（`receipts.test.tsx`）：同一链接抽取期间又存入，两张回执都换成网址的标记；重叠的两次读到不同的类型时再读一次。
- 按网址保存时，资源的语言取网页的（网页没写时保留原有的）；标题只在仍是链接、网页有自己的标题时换（被改过的、网页只能拿地址代替的不换）；`updated_at` 往后走。
- 同一原件、解析器、流水线的已验证版本，正文再短也设为当前版本，仍是文章。
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/extracting.py`、`backend/app/ai/policy.py`、`backend/app/ai/routing.py`、`backend/app/ai/egress.py`、`backend/app/pipeline.py`、`backend/app/api/ingestions.py`、`frontend/apps/web/src/ingest.ts`、`frontend/apps/web/src/receipts.test.tsx`、`tests/conftest.py`、`tests/security/test_extract_job.py`、`tests/security/test_fetch_job.py`、`tests/security/test_refresh_api.py`、`tests/security/test_routing.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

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
   - `merge_adjacent`：至少两个、都是段落（`not_text`），同一个父块下按给的顺序紧挨着，除最后一段以外都没有子块（合同允许段落有子块；有的话它们隔在这一段与下一段的文字之间，接上文字会让文字越过它们，`not_adjacent`），都没有折叠或建议排除（`folded`）。
3. **应用。**
   - `set_heading`：块的类型改为 `heading`，`attrs.level` 为给的层级，别的属性（行内标记）留着。
   - `merge_adjacent`：合进第一个段落（id 与来源位置用它的）。文字依次接上：接口两边的字符都是宽字符（East Asian Width 为 W 或 F，按 NFKC 归一以后仍是：中日韩文字；全角数字与拉丁字母归一以后是窄字符，不算）时直接接，否则加一个空格；有一边是空文字时什么也不加；后面各段的行内标记按接上以后的位置平移；最后一段的子块整个移到第一段下（仍在全部文字之后）；其余段落从父块里去掉。
   - `fold`：`attrs.folded` 为 true；`exclude_suggestion`：`attrs.excluded` 为 true。块都留着（阅读器默认收起，可以展开），不删任何文字。
   - `set_code_language`：`attrs.language` 为给的标注。
   改过的块重新算 `content_hash`。操作应用在文档的副本上，副本不留共享的对象：内存里几个块共用一个 `attrs`（`canonical.checked` 也收），一个操作也只改它点名的块。
4. **结果整份再核对**，有一条不过就整个不要（`CONTENT_REVIEW_REQUIRED`）：
   - `canonical.checked`：id 在版本里唯一，哈希对得上，各类型的属性合格（先于下面几条）；
   - 块覆盖：原版本的每个块要么还在、顺序不变，要么被合并进前面的块，没有新块；可以不在的块只看文档允许的 `merge_adjacent` 操作点名的（第一个以后的），在核对通过、应用以前记下，不看应用以后的文档或操作；
   - 每个块的文字与行内标记（类型、位置与所带的内容：链接的地址、公式的 MathML）与原来相同；别的段落合进来的段落，从原来各段重新推出：文字依次接上，接口两边都是宽字符（照第 3 条：原字符与按 NFKC 归一以后都是）或一边是空的才什么也不加，否则加一个空格，各段的标记平移到它的文字现在开始的位置。链接映射因此不变：每个链接还在原来的文字上；
   - 冻结块的冻结哈希与顺序不变，全部文字（不计空白）不变（`fidelity.preserved`）；
   - 别的段落合进来的段落，它的词与原来各段的词依次相同（词：按 NFKC 归一以后连续的字母、数字与下划线，夹在两个中间的小数点或逗号也算在内，如 `1.5`、`1,000`、`obj.method`；宽字符不算）：数字、代码标识符、否定词不被接到一起或拆开（docs/10 第 5 节；ADR-054 代价里留给本片的检查）。接口的规则自己出错（把数字当成宽字符）时，这一条仍能发现。别的块文字整个相同，词也就相同；不为整份文档列出全部的词（大文档的内存）。
   第 2、3 条的规则本来保证这些成立；这一步防的是实现出错时把破损的正文写成版本。核对只比较字符串，不从正文编译正则（长驻的 worker 不留下逐块的缓存）。行内标记（`attrs.marks`；合同里 `attrs` 是开放对象）只按清洗写出的样子读：列表，每个是对象，有类型，`start` 与 `end` 是不超出文字的非负整数，链接的地址是字符串；读不了的，以及应用操作、核对后面的操作、遍历、算哈希、核对结果时的任何错误（缺字段、类型不对、写不成 JSON 的值、没法遍历的树、递归超限；后面的合并点名的第一段已不在记下的位置，或后面的操作点名的块属性不是对象），都是 `CONTENT_REVIEW_REQUIRED`，不抛别的错。
5. **结果。** 应用以后的文档；应用了哪几个操作（在回复里的位置）；拒绝了哪几个，各自的代码。操作的理由与依据不进文档。
6. 不改接口、表、列、命令、枚举值。`attrs.excluded` 是 `attrs` 这个开放对象里的属性，与图片的 `image_state: excluded` 无关。

**代价。**
- 不合规的操作只拒绝它自己：一个回复里有一个操作点错了块，其余照样采用。每个操作单独核对、彼此独立，合规的仍有用；“整体作废”只用于不合合同格式的回复。
- `exclude_suggestion` 不删块：建议排除的块留在正文里（阅读器收起），它的文字照样能搜到。
- 合并时加不加空格只看接口两边的字符，中英混排处可能多一个或少一个空格（空白不计入文字守恒）。
- 段落有子块时，只有最后一段的子块能跟着合并；前面的段落有子块的，这个合并不做。
- 文档里有读不了的行内标记（不论在哪个块）时，整个结果不要，规则版本仍是当前版本。
- 块覆盖按文档顺序核对，不核对每个块的父块：应用出错把一段挪到前一段的子块下、文档顺序不变时，核对发现不了（正常的操作不会这样移动块：合并只把最后一段的子块整个交给第一段）。

**验收。** `tests/unit/test_content_structure.py`：
- 不合合同的回复（版本号、字段、类型、模式、数量、各操作的条件）整体作废；`level` 照 schema 读数（`2.0`、`6`、`6.0` 算 1–6 的整数，`2.5`、`true`、`"2"`、`7` 不算）；合同的每个上限与类型（操作数 100、`reason` 500、`evidence` 1000 与字符串、`language` 30、块编号 80 个字符、每个操作 10 个块）恰好在上限的收、超出一个的整体作废，合同自己的校验器读法相同；
- 每种操作照第 3 条应用；
- 每种拒绝照第 2 条，只拒绝那一个，其余照样应用；给了模型看过的块时，点名别的块被拒绝；
- 冻结块：除 `set_code_language` 以外不能点名代码、公式、表格，也不能点名含它们的块；`set_code_language` 以后冻结哈希不变；
- 给的文档不被改动；
- 应用出错（改了文字、丢了链接、多了块、块的顺序变了、只改空白却把两个数字接成一个或把否定词接进别的词、拆开标识符、把一个字挪到下一个块、丢了一个块却报成合并掉的、丢了一个块又把它加进合并操作的编号、结果没法遍历、把链接移到别的文字上、丢了或改了公式、改了标记的类型、`1` 与 `.5` 接成 `1.5`、接口的规则把数字当成宽字符）时整个结果不要；
- 应用或核对时的其他错误（缺字段、写不成 JSON 的值：无穷大、集合、落单的代理码位；前一个操作弄坏了后一个操作点名的块）：`CONTENT_REVIEW_REQUIRED`，不抛别的错；
- 核对不从正文编译正则（核对时把模块的 `re` 拿走照样通过）；词只在合并的段落里读（只折叠时一个词也不读）；
- 接口的规则出错时，`1` 与 `e5`、`0` 与 `xFF`、`1` 与 `NOT`、`1` 与 `_000`、`obj.` 与 `method` 接成一个词：整个结果不要；
- 只改了链接的地址（没合并的块，以及合并移过来的链接）：整个结果不要；
- 前一个操作把后面合并点名的段落从原来的位置拿走，或把它的属性弄成不是对象：`CONTENT_REVIEW_REQUIRED`，不抛别的错；
- 内存里共用一个 `attrs` 的几个块：一个操作只改它点名的那个，别的块与给的文档不变；
- 首段或后段折叠了、建议排除了的合并被拒绝（`folded`），别的照样应用；
- 段落有子块（图片，有字与没有字）：最后一段的子块跟着合并、仍在全部文字之后，别的操作照样应用；前面的段落有子块时这个合并被拒绝（`not_adjacent`），别的照样应用；
- 全角数字合并时中间加空格，中文直接接上；半角片假名中间加空格（全角的直接接上），后段的链接随之平移；空文字的段落合并时接口什么也不加（在最前面或后面）；
- 读不了的行内标记（不是列表、不是对象、没有类型、类型不是字符串、没有结束位置、位置不是整数或是 `true`、超出文字、链接没有地址）：`CONTENT_REVIEW_REQUIRED`，不抛别的错；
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

1. **排队。** 抽取任务的写回把版本设为当前版本时，在同一事务里排一个结构任务（`structure`）：载荷是资源、版本与存入的人（存入记录的 `created_by`，模型调用记在这个人名下），去重键是 `structure:<版本 id>:<提示词版本>`；任务挂在读这个网页的存入记录上（`ingestion_id`；不挂在项上，项已经随抽取结束）：撤销还在进行的存入（ADR-040）时，它与存入的其他任务一起撤销、清空租约，出口不再为它发请求，写回因租约不符回滚；存入已撤销时不排（撤销以后管理员重试抽取任务）。同一个版本已经有别的存入（或别的使用者）排的结构任务时不另排，用那一个，而且不锁、不等那个任务（`jobs.enqueue_unless_taken`：先不加锁地读一次去重键，有任务就不插入，没有才插入，插入时遇到读过以后才排上的照样不另排。抽取这时锁着资源，撤销那次存入先锁它的任务、把它们改成已撤销、再锁它建的资源：锁着读那个任务，或者插入时撞上那个任务的键（插入要等改了那一行、还没提交的事务结束），都可能互相等待；读过以后才排上、还没提交的任务插入时照样要等，同一版本的排队都先锁着资源，不会出现）。存成链接（ADR-060）的不排。
2. **一次尝试。**
   1. 每次问模型以前（第一次也一样），照这个顺序看任务的调用记录与版本：有结果不保真的记录（第 4 步），任务失败（`CONTENT_REVIEW_REQUIRED`）；版本已不是资源的当前版本（有了更新的版本）、资源不在了、或任务所属的存入已撤销（撤销不动已失败的任务，管理员以后重试它时），什么也不做，任务成功；结果的键（第 5 步）已经有版本，不问模型（同 ADR-058 第 3 条）：已核对的照第 5 步设为当前版本，不是已核对的（`candidate`、`rejected`）占着结果要用的键，不激活，任务失败（`version_not_validated`），规则版本照旧；没被采用的回复到了两次（第 3 条），任务失败（`invalid_output`）。都不是才问。
   2. 请模型：`generate.step`，用途 `structure`，提示词版本 `structure-v2`。内容照别的生成任务路由：没有模型、生成关着、内容不许交给任何模型，都不问，任务成功，规则版本照旧；连接器的模型让任务等待（T052）。请求是 `prompts/structure.md` 加合同的 schema，再加版本号与给模型看的块：按文档顺序最多 `MAX_BLOCKS`（200）个，每个有编号、类型、父块编号、是否受保护（冻结块或含冻结块）、标题的层级、清洗是否已折叠，以及正文的前 `CLIP`（200）个字符。请求由 `generate.step` 读到的内容做成；读到的已经不是这个版本（哈希不同），回复不论合不合格都不应用、不再问，任务成功；回复合不合格照实记。
   3. 回复要合合同、是这个版本的（ADR-061 第 1 条）；不合格就再问一次，还不合格任务失败（`invalid_output`），记一条不含内容的警告，规则版本照旧。
   4. 应用（ADR-061），只许点名给模型看过的块；一个也没应用、或者应用了却没有改变正文（文档哈希与规则版本相同，docs/06：同内容复用旧版本），就什么也不写，任务成功。结果保真核对不过（`CONTENT_REVIEW_REQUIRED`），任务失败、不再问模型，规则版本照旧是当前版本；这次调用的输出仍记为合格（它合合同，是应用出了错），并记下结果不保真（`ai_runs.result.faithful` 为 false），在写回失败以前提交：失败没写回就丢了租约时，下一次尝试与回收任务的进程照第 1 步先看这条记录，以 `CONTENT_REVIEW_REQUIRED` 结束任务，不再问模型；失败的写回也带着这条标记（`worker.Fail` 的写回：与失败同一事务，照第 5 步的顺序先锁存入记录与任务的行，在按记录判定之前写），管理员重试也照记录结束。
   5. 写回：先锁任务所属的存入记录（`FOR SHARE`），再锁任务的行，再写调用记录，再锁资源的行；任务的每个写回（结果、失败的标记、什么也不写只记调用的）都先锁前两样再写调用记录。撤销的顺序是存入记录、它的任务、它建的资源，出口的顺序是任务的行（最后一次核对租约）、请求涉及的资源，意图任务的写回是存入记录、它的调用记录、它的资源；先提交的撤销会被等到，写回随即因租约不符回滚；接手的尝试的出口锁着任务的行时，写回等它而不锁着资源；别的事务锁着存入记录或任务的行时，写回等它而不锁着调用记录（删除模型条目会改写指向它的调用记录），不会互相等待。锁到以后，版本仍是当前版本时，把结果写成新版本并设为当前版本，资源的 `revision` 加一，`updated_at` 是等到资源的锁以后那条语句的时间；资源的状态、标题不变。新版本：`validated`，作者 `parser`，原件同一个；`source_hash` 是这次的输入，即规则版本的内容哈希；`parser_version` 与规则版本相同；`pipeline_version` 是规则版本的加上提示词版本，即 `rules/1 structure-v2`；清洗报告是规则版本的，加上 `structure`：调用记录的 id、提示词版本、应用了的操作（类型、块、层级或语言，不含理由与依据）、拒绝了的（位置与代码）。同一个键的版本已经有了（尝试开始以后别的事务写的），在它那一行的锁下（`FOR SHARE`，到提交）读状态：已核对的复用；不是已核对的不激活，写回不成，租约过期以后下一次尝试或回收任务的进程照第 1 步让任务失败（`version_not_validated`，排在回复的计数之前：写回不成的那次回复没有标记）。调用的输出合格记在同一事务里。
3. 模型没有给出可读的回复（连不上、超时、非 2xx 等，`suggest.UNANSWERED`）时按任务的尝试次数稍后再试；别的拒绝（预算、策略）任务失败。没被采用的回复是被丢弃的，与读到了却没核对的（尝试丢了租约）；没读到回复的调用（还在途中的，没有回复就结束的）不算，丢一次租约最多多问一次。回复的标记（不合格、结果不保真）只在尝试还持有租约时写：锁任务的行（同任务的结束与回收），写下标记以后、提交以前在数据库的时间上核对租约（标记可能等调用记录那一行的锁，其间租约可能过期）；租约已经没了就整个回滚、什么也不写，任务留给接手的尝试或回收进程。工作进程的心跳已经放弃的租约（数据库里的租约可能还在，ADR-050 第 2 条：对所有任务都一样）同样不写标记：开始写以前看一次，写下标记以后、提交以前在任务行的锁下再看一次，认定了就整个回滚；也不问模型：每次问以前（读完版本以后）看一次，认定了就放下尝试，任务留给持有租约的一方或回收进程（交付分支审核第 1 轮 F01、第 2 轮 F01）。此后到出口写出请求之间才认定的，出口只按数据库里的租约拦（在任务行的锁下核对，ADR-036 第 6 条），与 main 的探测任务一样：发出了的请求，回复算读到了却没核对的，仍是“丢一次租约最多多问一次”。结果不保真的标记连着两次写不成（数据库一时拒绝），尝试照样让任务以 `CONTENT_REVIEW_REQUIRED` 失败：失败的写回核对租约，带着这条标记（第 2 条第 4 步），所以照第 2 条第 1 步的顺序判定时读得到它，其间换了当前版本也一样；失败的写回也写不成时，这次回复留作读到了却没核对的（见代价）。任务框架随之可以让失败带一个写回（`worker.Fail.write`、`jobs.fail(write=)`），同完成的写回：先核对租约，写完再锁任务的行，类型的 `ends` 读得到它，`when_failed` 的记录在它之后；失败的写回与 `when_failed` 的记录都要返回 None，返回别的（协程、生成器等）整个失败不记、回滚。租约过期时，回收任务的进程照第 2 条第 1 步的顺序判定：结果不保真、键上的版本不是已核对的、回复两次没被采用（同一条警告）记为失败，版本已不是当前版本的记为成功，其余（包括键上的版本已核对的，留给下一次尝试，已经没有了）记为租约过期；工作进程的失败写回（重试）时也照这个顺序判定。意图任务（ADR-044）的计数与回收另有做法，本片不改。
4. `techvault worker` 处理结构任务。不改接口、表、列、命令、枚举值：任务类型与用途都是文本列的值；作者仍是 `parser`（模型只提出操作，写版本的是服务端，T007 验收里“作者为 ai”说的是 M1 生成文章的补建）。

**代价。**
- 每个抽取成功的网页都排一个结构任务；工作区没有可用的模型时它马上结束，不调用模型。
- 网页正文的摘要按路由交给模型：工作区允许远程模型、资源是公开内容时就会发给远程模型；正文里的敏感信息检测在 T045，到那以前只靠资源自己的策略与工作区的开关。
- 只给模型看前 200 个块、每块前 200 个字：更长的文章后面的块不会被整理；给模型看的是摘要，判断可能不准，所以只许做白名单里的结构操作。
- 结构版本保真不过时任务记为失败，资源仍是 `ready`、用规则版本；界面上的提示（`CONTENT_REVIEW_REQUIRED` 的文案）在阅读器那一片做。
- 结果的键已经有版本时不问模型：同一内容（哈希相同）的规则版本只问一次。
- 没读到回复的调用不算次数：工作进程每丢一次租约，最多多问一次；结果不保真的标记与任务的失败都写不成时，这次回复按读到了却没核对的算，可能再问一次。
- 撤销一次还在进行的存入，它排的结构任务随之撤销：它建的资源不再整理（会话撤销时进了回收站，从回收站恢复也用规则版本；只能存入的调用方撤销时资源保留，同样用规则版本）；任务按保留期清理以前，别的存入读到同一个版本也不另排（键上已经有任务）。
- 结构任务属于先排它的存入：后来的存入也指向这个资源时，撤销先排的那次存入，任务照样撤销；撤销后来的那次不影响它。
- 任务的结束照它的调用记录：以后管理员重试失败的结构任务（`adminRetryJob`）时，任务按已有的记录马上结束，与意图任务一样。

**验收。** `tests/security/test_structure_job.py`（假模型作为远程模型）：
- 抽取以后排一个结构任务，载荷与去重键照第 1 条，挂在存入记录上；同一个版本的任务已经是别的存入的，抽取照样成功、任务不变，别的事务像撤销那样锁着那个任务、或者已把它改成已撤销还没提交时，抽取都不等它，资源随后能锁到，任务是撤销留下的样子；存成链接的不排；存入撤销以后管理员重试抽取任务，不排；
- 请求只有提示词、schema、版本号与给模型看的块，块的字段与截断照第 2 条，只给前 200 个、每块前 200 个字（不改常量，第 201 个块被拒绝）；
- 合格的回复写成新版本并设为当前版本，`revision` 加一，`updated_at` 不早于写回等资源的锁期间别的事务写的时间，报告记应用与拒绝；
- 点名没给模型看过的块被拒绝；
- 不合格的回复（包括版本号不对的）再问一次，两次都不合格任务失败、版本不变、有警告；租约过期以后回收进程照记录判失败（读到了却没核对的回复也算，在途中的不算）；接手的尝试同样不数没读到回复的调用；丢了租约的尝试不再写标记；回收进程照第 2 条第 1 步的顺序判定；
- 保真核对不过任务失败、规则版本仍是当前版本；失败没写回就丢了租约，下一次尝试或回收进程照样以 `CONTENT_REVIEW_REQUIRED` 结束、不再问模型（其间版本换了、键上有了版本也一样）；
- 没有模型、资源自己的策略禁用、生成关闭、只许本地而私有槽空着、版本已不是当前版本（读的时候，或问模型期间变了）、读到的内容不是这个版本（回复合不合格都一样），都不写；私有槽是连接器的，任务等待；回复不合格以后策略收紧，下一问照新的策略；再跑一次复用同一个键的版本、不问模型，那个版本不是已核对的任务失败（`version_not_validated`），写回在它那一行的锁下读状态；问模型期间别的事务写下键上不是已核对的版本，最后一次尝试也以 `version_not_validated` 结束；回复不合格以后先看版本再问：第二个回复期间键上有了已核对的版本就复用、有了不是已核对的就以 `version_not_validated` 结束（都不记为 `invalid_output`），第一个回复期间换了当前版本就不再问；模型没有回复时稍后再试，每次尝试再问一次；
- 撤销存入（ADR-040）：两项存入里一项读成版本、另一项等着再试时，会话与只能存入的令牌撤销它，结构任务随之撤销：问模型以前撤销的不问，读完版本、请求发出以前撤销的也不发，问模型期间撤销的结果不设为当前版本；撤销后来合并进来的存入，先排任务的存入照常整理；撤销锁着存入记录时写回等它，不锁着任务的行与资源的行；写回等撤销期间另一次存入合并进来、随后也撤销的，任务照样撤销，什么也不设为当前版本；撤销以前已失败的结构任务，撤销以后由管理员重试，不问模型、任务成功；回收进程把存入已撤销的任务记为成功；写回先锁任务的行、再锁资源，像出口那样锁着任务行的事务等它时，资源的行没被它锁着；结果、失败的标记、只记调用的三种写回在别的事务锁着存入记录或任务的行时都等它，其间调用记录能不等待地锁到；结果的写回在别的事务锁着调用记录时等它，其间资源能不等待地锁到；
- 标记等调用记录那一行的锁期间租约过期，什么都不写；等锁期间心跳放弃了租约（数据库里的租约还在）也什么都不写，任务仍在运行；心跳在模型答复时放弃租约，不合格的回复不写标记、不再问模型，结果不保真的回复也两种标记都不写（落地审核第 3 轮 F01），尝试放下，接手的尝试把它算作读到了却没核对的、再问一次；尝试开始以前、或读版本的时候已经放弃的什么都不问；这几种都经工作进程的处理器传入事件（落地审核第 4 轮 F01）；已经放弃以后的标记不取连接（不锁任务的行、不等调用记录）；结果不保真的标记连着两次写不成，任务照样以 `CONTENT_REVIEW_REQUIRED` 失败、不再问模型，其间换了当前版本也一样，调用记录带着标记，管理员重试以后照样这样结束；失败的写回在锁任务行以前、按记录判定以前写，`ends` 据它判为成功，`when_failed` 的记录读得到它，可重试的失败也带着它，租约在写之前或写的期间没了什么都不写，失败的写回或 `when_failed` 的记录返回的不是 None 时整个回滚；只在键空着时排任务，不锁、不等已有的任务，锁着的、改了还没提交的都一样；读过键以后、插入以前别的事务排上同一键并提交的，什么也不插入、返回 None，调用方的事务既不被提交也不被回滚，照常由调用方提交（它在调用以前、在调用所在的保存点里排的任务，调用返回时还没提交，提交以后都在）；调用所在的保存点照旧开着，由调用方释放或回滚（回滚它只撤下保存点里排的），那个任务不变（`tests/integration/test_jobs.py`）；工作进程给失败的写回同样的步骤时限（`tests/integration/test_worker.py`）；
- 变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/structuring.py`（新）、`backend/app/extracting.py`、`backend/app/jobs.py`、`backend/app/worker.py`、`backend/app/cli.py`、`backend/app/prompts/structure.md` 与 `backend/app/contracts/structure_ops.schema.json`（指向仓库里的文件的链接）、`tests/security/test_structure_job.py`（新）、`tests/integration/test_jobs.py`、`tests/integration/test_worker.py`、`tests/unit/test_cli.py`、`tests/e2e/backend.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-063｜T007 第十片：抽取失败的文章经 `refreshResource` 重新抽取｜接受

**背景。**
- T007 的验收：“解析失败时用户的原始输入仍在，可以重试。”ADR-058：抽取失败到底时资源为 `failed`，链接与原件都留着，项照样 `succeeded`；第 3、7 条只给了管理员的重试（`admin_job_action`，成功时照第 6 条写回）。`retryJob` 只重试失败的存入任务（ADR-040）。
- ADR-052：`refreshResource` 的 `content` 目标是“更新外部信息”：重新抓取受阻的文章；第 2 条把“已有原件”列为 409。`contracts/openapi.yaml` 里 `refreshResource` 的概要与 docs/07 第 9.4 节的操作清单：按目标更新元数据或派生内容。正文版本是原件的派生内容（docs/10 的四层不变）。docs/07 第 6 节写的是“更新外部信息，与重做正文/AI区分”，与概要不一致：按事实来源的顺序以机器合同为准（排在说明文档之前），重新抽取是重做原件的派生内容，不是重做 AI；docs/07 第 6 节随本 ADR 改写。

**决定。**

1. **`content` 目标也重新抽取。** 资源是文章、已有原件、还没有正文版本、不在回收站（`library_state` 不是 `deleted`，`deleted_at` 为空），它最新的抽取任务（载荷的 `resource_id` 是它，按建立时刻取最后一个）是 `failed`，并且还没有做满 12 次（ADR-040 的总数）：这个抽取任务改回 `queued`，界与 ADR-052 第 3 条相同（已做的次数不清零，`max_attempts` 改为已做的次数加 3 与 12 中较小的一个，错误码与租约清掉，只锁任务这一行，锁住以后先确认会话仍然有效），回 202，`JobReceipt` 指向这个抽取任务。锁住任务那一行、确认会话以后，再单独读一次资源（两次读资源都不加锁：撤销先锁任务、再锁资源，锁着资源等任务就会互相等待），仍满足上面关于资源的条件才重新排队，否则 409 `invalid_state`、什么也不改：撤销存入的调用方能删除时，撤销在锁着这次存入的全部任务期间把它建的资源放进回收站（ADR-040 的回退：只放没有别的来源、使用者没改过、没有标注的），而工作进程照 ADR-058 会抽取回收站里的文章；只在锁以前读，等锁期间提交的撤销就看不到。抽取任务所属的存入已撤销、文章留着（只能存入的调用方撤销，或文章不合回退的条件；撤销只结束还没结束的任务，失败到底的抽取任务不变）时，仍满足上面的条件就同样重新抽取。
2. 没有原件的文章照 ADR-052 重新抓取，两条互不重叠（有没有原件）。有原件时，不满足第 1 条的任何一条（有了版本、在回收站、没有抽取任务、任务行已清理、任务在排队、等候、运行、成功或已取消、次数用完）都回 409 `invalid_state`，什么也不改。ADR-052 第 2 条的“已有原件回 409”因此改为：已有原件的资源满足第 1 条的全部条件时重新抽取，其余仍回 409。
3. **之后。** 抽取任务照 ADR-058 运行：读出版本时资源 `ready`、标题照 ADR-059，照 ADR-062 排结构任务（抽取任务所属的存入已撤销时不排）；项早已结束，正文太少也照文章写版本、仍是文章，不存成链接（ADR-060 第 2 条只在项还在处理时存成链接，同管理员在项结束以后的重试）；又失败到底，资源仍是 `failed`。重新抽取期间资源仍是 `failed`（项早已结束，回执不受影响），任务排队、运行、等候重试时都是，直到任务结束。
4. 不改接口、表、列、命令、枚举值。

**代价。** 重新抽取期间资源的状态不变，等以后的资源页按任务的状态显示“处理中”。任务行按保留期清理以后，不能再经这个接口重新抽取（同 ADR-052）。再读资源以后才提交的删除（使用者删除资源不锁抽取任务）挡不住：工作进程照 ADR-058 抽取回收站里的文章，版本写在它上面，从回收站恢复时就有。正文太少的网页经重新抽取成为有版本的文章，不再改成网址书签。

**验收。** `tests/security/test_refresh_api.py`：抽取失败到底（解析子进程三次超时）的文章，`refreshResource` 回 202、指向抽取任务，任务 `queued`、错误码清空、`max_attempts` 按界，资源在任务结束以前仍是 `failed`（任务运行期间、第 4 次又超时以后等候重试期间都是，回执不变）；任务处理以后资源 `ready`、有了版本；做满 12 次以后 409；别的目标（`metadata`、`ai`、`index`）对能重新抽取的文章也回 409，任务与资源不变；不是文章、有了版本、在回收站、抽取任务在排队、等候、运行、成功或已取消、没有抽取任务、更晚的抽取任务成功了，都回 409，任务与资源不变；有原件时即使更晚的抓取任务失败了，重做的也是抽取，抓取任务不变；撤销锁着抽取任务时把文章放进回收站，等这个任务的刷新读到的文章还不在回收站：409，任务仍是失败、处理以后没有版本，刷新等着的时候撤销能不等待地锁到资源的行；另一事务锁着资源的行时刷新照样完成、重新排队；只能存入的调用方撤销存入以后重新抽取，资源 `ready`、有版本、不排结构任务；正文太少的网页在项结束以后重新抽取，仍是文章、有版本、排结构任务，回执在排队期间整份不变，写回以后只有项的标题照 ADR-059 从链接换成网页的标题；同一工作区另一篇文章更晚的抽取任务不受影响，只做过一次就失败的抽取任务加一轮（`max_attempts` 为 4）；用户的原始输入（存入请求的 `raw_payload` 与资源来源的 `raw_input`，含多行、首尾空白、备注与标签）在失败到底、重新排队与读出以后都不变，原件仍是同一份，它的行不变（`available`），从存储读出的记录也不变。变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/api/resources.py`、`tests/security/test_refresh_api.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-064｜T007 第十一片：Markdown 原件转成块（解析子进程的 `markdown` 入口）｜接受

**背景。**
- ADR-039：生成的文章（`generated_content`）的 Markdown 原样留在存入记录里，作为 AI 生成内容的原件；它的正文版本由建立正文版本的阶段（T007、T033）从这份原件做出。T007 的验收：M1 里存下、还没有正文版本的生成文章，从存入记录的原件补建首个正文版本（规范 AST，原件保真）。T033 依赖 T007，同一个转换以后也用于上传的 Markdown。
- docs/10 第 6 节：Markdown 用真正的 Markdown 解析器，不用正则全文替换标题；禁用内联 HTML 执行；代码围栏原样保留。
- ADR-055 到 ADR-057：解析在有界的子进程里做（`app.content.child`：内存、CPU、输出有界，不联网、不写文件），网页清洗成块（`extract.extract`），块的形状、行内标记、表格与代码的规则、AST 的界都在那里。

**决定。**

1. **解析器。** 后端新增依赖 `markdown-it-py`（CommonMark 的 Python 实现，MIT 许可，只依赖 `mdurl`），用它的 `js-default` 预设：表格与删除线打开，裸地址不自动成为链接，不做排版替换。预设之外改两处：（1）解析器认出原始 HTML（HTML 块、行内的标签与注释，各是一整段），渲染时照文字转义：写在 Markdown 里的标签、注释整段是文字，不成为元素，里面的 Markdown 不再解析（注释里的图片语法不成为图片），标签里的实体照写；HTML 块照 CommonMark 划界（注释、`<script>` 等到结束标记，可跨空行；`<div>` 等到空行），每块是一段文字；行内的标签、注释只在一段之内认出：块的结构先于行内（CommonMark 第 3.2 节），在本段里没有结束的 `<!--` 是文字，下一行起的引用、列表照常解析。（2）脚注的定义（`[^标号]: 文字`，不是 CommonMark 的语法）照文字成为段落，不当作链接引用的定义（照 CommonMark 读，它的文字会成为引用它的链接的相对地址而被丢掉）；只在它本会被读成链接引用的定义时这样做，别的链接引用照旧解析。（3）数学公式（第 2 轮 R2-F01，第 3 轮 R3-F01 到 R3-F03，第 4 轮 R4-F01）：两个 `$` 之间与两个 `$$` 之间的 TeX 是公式，TeX 照写：不当 Markdown 读（星号、下划线、反斜杠都留着），空白不折叠。`$…$`：开头的 `$` 后面不是空白、不是数字（`$5` 是价格，不开公式）；它后面第一个没有转义的 `$`（前面的反斜杠是奇数个才算转义）决定：前面不是空白、后面不是 ASCII 字母或数字，公式到它为止；不是，这里就没有公式，不越过它往后找（照 pandoc：`$5 与 $10，见[链接]，再看 $x$` 里只有 `$x$` 是公式，链接照旧；扫描到下一个 `$` 为止，所以整段是线性的）。`$$…$$` 到下一个 `$$`。TeX 是空白的、含 `</script` 或 `<!--`（不分大小写；TeX 里没有它们，它们会结束或改变写出的脚本）的不是公式，连同两头的 `$` 或 `$$` 整段照原样是文字，它结尾的 `$` 不再开公式。一段原始 HTML（行内的标签、注释）从两个 `$`（或 `$$`）之间开始、越过结尾的 `$` 才结束时，这里也没有公式，不论 TeX 是什么：文字到那段 HTML 开始的地方为止，那段 HTML 照（1）整段是文字，结尾的 `$` 在它里面（第 6 轮 R6-F01：`路径 $HOME。<!-- 标价为 US$，![图](u) -->` 里，原先文字到 `US$` 为止，注释从中间断开，后半截里的图片语法成了图片；第 7 轮 R7-F01：`路径 $HOME。<span title="US$，![图](u)">` 里，原先公式到属性里的 `$` 为止，标签从中间断开，同样成了图片）；在 TeX 里面结束的标签是 TeX。公式写成清洗认作数学的 TeX 脚本（ADR-057：`<script type="math/tex">`，`$$` 的加 `mode=display`），各在自己的 `<span>` 里（清洗把脚本换成 `<math>` 时找它的位置要数它前面的兄弟，同一个父元素里的公式一多就是平方的代价）：`$…$` 成为段落（标题、列表项、单元格、链接文字）里的数学标记，标记带 TeX 照写；`$$…$$` 成为数学块，在段落中间时把段落分成前后两段。图片的替代文字是纯文字，里面的公式照 Markdown 原样（连 `$`）。以 `$$` 开头的一行，到之后第一行有 `$$` 的为止、中间没有空行，是一段，它的公式照上面读：它像代码围栏一样结束前面的段落，里面以 `-`、`>` 开头的行不成为列表、引用（同一行有两个 `$$` 的留在它的段落里）。（4）表格的一行比表头多出的格子照留，各是这一行后面的一格（GFM 丢掉它们，第 2 轮 R2-F04）；表格照旧可以结束它前面的段落。表头照 GFM 是段落的一行：以别的块开头的行（代码围栏、HTML 块、以 `$$` 开头的公式段、标题、引用、列表）归那个块，下一行是分隔行也不成为表格（第 5 轮 R5-F01：预设里表格规则排在所有块之前，围栏、注释、公式段的第一行带 `|`、下一行是分隔行时被读成表头，围栏里的字被当 Markdown 读，结束的围栏反而把后文变成代码）。
2. **入口。** 解析子进程加 `markdown` 入口（`backend/app/content/markdown.py`）。它照 ADR-055 第 4 条先加载、再封住自己：加载函数导入解析器与清洗，并查好 `punycode` 编解码器（解析器把链接里不是 ASCII 的主机名写成 punycode、把自动链接里 punycode 的主机名写回 Unicode，都经 `codecs`，出错时吞掉：没查好，封住的子进程会丢掉链接、把文字留成 punycode）；它可回答的错误码是 `MARKDOWN_INPUT` 与 `AST_LIMIT_EXCEEDED`（`child.ERRORS`），回答过界照 ADR-056 第 12 条整篇拒绝。输入是 UTF-8 的 JSON `{"title": 字符串, "markdown": 字符串}`；Markdown 由解析器渲染成 HTML，放进只有标题与一个 `<article>` 的页面，再由 `extract.extract` 按 ADR-056、ADR-057 转成块，回答与 `extract` 入口相同的标题、语言、作者、发布时间、块与清洗记录（没有地址、抓取时刻与编码）。页面没有自己的地址：相对地址的链接与图片不当作地址（链接的文字、图片的替代文字照留），绝对的 http(s) 与 `mailto` 照旧。标题照 `extract` 的规则：给的标题（空白折叠），空的取第一个标题块，都没有时为空（规范 AST 的标题不能为空，由写版本的那一片补上资源的标题；ADR-066 第 2 条定为取正文第一个有字的块的第一行、不取资源的标题，以那一条为准）。输入不是这个形状（不是 UTF-8、不是 JSON 对象、嵌套深得 Python 读不了、少了或多了字段、同一字段写了两次、字段不是字符串（`NaN`、`Infinity` 只能是字段的值，因此同样拒绝）、字符串里有落单的代理码点）时回 `MARKDOWN_INPUT`（固定代码，不含内容），同 `WARC_INVALID` 一样是子进程自己的错误代码。
3. **保真。** 渲染出的页面没有导航、广告标记、隐藏的元素，正文是整个 `<article>`：Markdown 里的每段文字都成为块；代码围栏的内容逐字是代码块的 `raw_code`，信息串的第一个词是语言；表格、引用、列表、分隔线、图片照 HTML 的规则；行内代码、删除线、链接是标记，粗体、斜体不成为标记（与网页的清洗相同）。U+0000 照 CommonMark 换成 U+FFFD。
4. **界。** 渲染出的 HTML 不超过抓取的网页解码以后的上限（`fetch.MAX_BODY`，10 MiB，按字数计，不按 UTF-8 字节；全篇合计，不按段），边渲染边计，超过就整篇拒绝，`AST_LIMIT_EXCEEDED`（第 4 轮 R4-F04：引用式链接每用一次都把地址再写一遍，很短的文档也能渲染出超过子进程内存的 HTML，那样只能得到崩溃，不是约定的拒绝）。全篇表格的格子（表格规则给短的行补上的空格子、一行比表头多出的格子都算）不超过一份回答装得下的数目：数据表格的每一格在回答里字符串以外至少占 `extract.CELL_SKELETON`（19）字节，回答字符串以外至多 `SKELETON_MAX`（4 MiB，ADR-056 第 12 条），所以至多 220752 格；每张表解析完就计，超过就整篇拒绝，`AST_LIMIT_EXCEEDED`（第 5 轮 R5-F02：表格规则把每一行补齐到表头的格数，每张表最多补 65536 格，几十张一行只有一个 `|` 的宽表，五万字就是几百万个记号，解析时就超过子进程的内存，等不到渲染时的计数）。解析器做出的记号（块的、行内的、图片说明里的）全篇合计不超过 1,000,000 个，边做边计：解析器每做一个记号以前计一次（表格规则一口气做完整张表，每一行的记号也这样计；一行比表头多出的格子，补上以前先计它们和它们的格数），已做的记号只计一次（图片说明另外解析，它外面那段已做的记号算进去；试读图片的说明时不再把它们重复算一遍），每计一次都与界比较，所以做完的记号不会超过界，不另核对；超过就整篇拒绝，`AST_LIMIT_EXCEEDED`（第 6 轮 R6-F02：一列、六十九万行的表只有 138 万字，原先做完整张表才计，子进程先崩溃；R6-F03：长段文字后面一张图片，原先试读它的说明时前面的记号算了两遍，界内的文档被拒绝）：记号是解析器在内存里的对象，每个约 300 字节；每行 98 个 `>` 的空引用，150 万字（接口的上限）就是 294 万个记号，只解析就用 966 MB，子进程崩溃；几十万个空列表项加上接近格数界的表格同样崩溃（第 5 轮修复以后的自测）。本仓库的 Markdown 文档每 2（格子短的表格多）到 22 个字一个记号，150 万字至多七十几万个。解析器的块嵌套有上限（`maxNesting`，`js-default` 的 100），到了上限它略去更深的内容（嵌套 100 层的引用，里面的字全部没有了，剩下空的引用）。所以解析出的记号有一个的层级到了上限减一就整篇拒绝，`AST_LIMIT_EXCEEDED`，不截断。这个上限比 AST 的深度界（32 层）深得多，正常的文档先碰到 AST 的界，同样整篇拒绝；这一条只防解析器略去内容以后剩下的空块被当成全文。行内的嵌套到上限时解析器把余下的字照文字读，不丢字。别的界（块的字数、子块、块数、DOM 深度）照 ADR-056。
5. 本片只做转换（子进程的入口与它的测试），不写版本：写版本的任务、`author_kind` 的 `ai` 在后面的片。不改接口、表、列、命令、枚举值。

**代价。**
- 多一个生产依赖（纯 Python）。
- 先渲染成 HTML 再清洗，比直接从语法树建块多一步，但块的形状、界与标记只有一套规则。网页清洗的“短的关注提示折叠”也作用于 Markdown 里同样的句子（折叠不删字）；链接与图片的 `title` 不保留（同网页）。
- `$` 后面紧跟数字的不开公式，以数字开头的行内公式（`$2x$`）照文字（价格优先，第 1 条；要写成公式可写 `${2}x$`）。这时它结尾的 `$` 照常可以开下一个公式：其后隔着正文、紧挨着另一个以非字母数字开头的公式时（`$2x$，见[说明](u)。$\beta$`），中间的正文成为那个公式的 TeX（照写，不丢字，链接成为公式里的文字）；与价格（`$5，见[说明](u)。$\alpha$`）分不开，取价格的读法。结尾的 `$` 后面紧挨着 ASCII 字母或数字的不是公式（`$n$th`）。表格先切格子再读格子里的内容（GFM），格子里的 `\|` 是竖线，代码与公式里也是（第 4 轮 R4-F02），格子里的公式要写范数用 `\Vert`。图片的替代文字照网页的规则折叠空白（ADR-056），里面的公式也一样（图片没有公式的标记，第 4 轮 R4-F03）。行内公式在块的文字里空白照网页的规则折叠，原样的 TeX 在它的标记里；`$$…$$` 写在段落中间也是单独的数学块；TeX 含 `</script` 或 `<!--` 的照文字。段落里的换行与别的段落一样成为空格；脚注、任务列表不是 CommonMark 的语法，照文字保留。脚注的定义与紧接着它、没有空行隔开的行同属一段（链接引用的定义不能打断段落，紧接在脚注定义后面的链接引用定义也成为文字）。
- HTML 块照 CommonMark 划界：`<div>` 这类块到空行为止，空行以后的 Markdown 照常解析，结束标签另成一段文字。
- 表格的格数界对排版用的表格（有一格超过 1000 字，ADR-056）也算：它的格子不作为格子进回答，本来不受回答的界，超过 220752 格同样拒绝。
- 记号的界按解析器的内存定，不按回答：极密的文档（几十万个空列表项、单字的强调、空的引用）在接口的字数上限以内也可能被拒绝，即使清洗以后它们大多不进回答（空的引用不成为块）。表头不能是以别的块开头的行：`# A|B` 后面跟分隔行是标题，不是表格（GFM 相同）。

**验收。** `tests/unit/test_content_markdown.py`：各种 Markdown 结构转成的块（ATX 与 setext 标题、软换行与硬换行、行内代码与删除线的标记、粗体斜体只留字、绝对与相对的链接和图片、`mailto`、尖括号自动链接、实体、有序与无序的嵌套列表、嵌套引用、分隔线、表格）；代码围栏（信息串、波浪线、围栏里的围栏、没有闭合）与缩进代码逐字保留；写在 Markdown 里的 HTML（脚本、HTML 块、行内标签、注释、像素图）是文字，清洗记录为空，注释与属性里的 Markdown（图片）也是文字，标签里的实体照写，跨空行的注释是一段文字，`<div>` 块到空行为止；脚注的定义（中文不带空格、带空格、在列表项里）是文字，链接引用照旧成为链接，以 `[^` 开头、不是定义的行照旧（setext 标题）；嵌套的引用与列表照原样嵌套（不并列），每块的来源位置在页面唯一的 `<article>` 里；标题（照给的、折叠空白、取第一个标题块、都没有时为空）；一篇 AI 写的文章金标准逐块比对，保留率 100%；嵌套到解析器上限的引用与列表整篇拒绝（同时证明解析器自己会略去），AST 深度界内保留、界外拒绝；行内嵌套过深逐字保留（整段逐字比较）；数学公式成为公式，TeX 照写（行内的成为标记，`$$` 之间的与 `$$` 的段落成为数学块；引用里的、链接文字里的、标题与列表项里的、中文字之间的、公式里转义的 `$`、偶数个反斜杠后的结束符、TeX 里连续的空白；美元符号后面是数字、结尾的 `$` 后面是数字、里面紧挨着空白、转义的开头、跨空行、TeX 是空白、含 `</script`（大写也算）或 `<!--` 的照旧不是公式，它结尾的 `$` 不开公式；从被拒的公式里开始、越过它结尾的 `$` 才结束的注释仍是一整段文字，里面的图片语法不成为图片，注释在本段里没有结束的照旧到结尾的 `$` 为止，在它里面结束的注释后面的 TeX 照写（星号不成为强调）（第 6 轮 R6-F01）；从公式里开始、越过它结尾的 `$` 或 `$$` 才结束的标签使它不成为公式，标签整段是文字，属性里的图片语法不成为图片，在 TeX 里面结束的标签是 TeX（第 7 轮 R7-F01），前面已有在 TeX 里结束的完整标签的也一样（第 8 轮 R8-F01）；结尾的 `$` 后面是字母的不是公式；数字开头没有读成公式、后面的公式以字母开头的（`$2x$，见[说明](…)和$a*b*c$`），中间的链接照旧；不合法的结束符不往后找）；表格格子里转义的竖线照 GFM 是竖线，表格外的 TeX 照写；渲染出的 HTML 逐字比对（每个公式是自己 `<span>` 里的 TeX 脚本）；表格一行多出的格子照留，表格照旧结束它前面的段落；以别的块开头的行（围栏、HTML 注释、公式段、标题、引用、列表）不成为表头，围栏里的字、注释、TeX 照原样（第 5 轮 R5-F01）；全篇表格的格子到界为止转换，多一格在解析时就拒绝（两张表合计，补上的与多出的格子都算，过界的一格是一行多出的、是只有表头没有行的表的两种都试，第 5 轮 R5-F02；过界的一格是一行多出的时，拒绝时那一行多出的格子还没有加上，第 8 轮 R8-F02）；解析器做出的记号到界为止转换、多一个拒绝（块的、行内的、图片说明里的都算；长段文字后面一张图片也算到界为止，不多算，第 6 轮 R6-F03；表体一行比表头多一格的也到界为止，第 7 轮 R7-F02），一张很长的表、一行很多多出的格子，在做出过界的记号以前拒绝（第 6 轮 R6-F02）；图片的替代文字里的行内代码、注释、标签照文字，公式照 Markdown 原样，空白照替代文字的规则折叠；渲染出的 HTML 到页面的界为止转换、多一个字拒绝（与 `fetch.MAX_BODY` 相同；按字数计，基本平面以外的字也是一个；全篇合计，两段各在界内、合起来过界的拒绝，第 5 轮 R5-F03）；块数、字数过界拒绝；十八种不合形状的输入回 `MARKDOWN_INPUT`（含 JSON 字符串里不是 UTF-8 的字节、同一字段写两次藏住 `NaN`、落单的代理码点或同样的值）；输入照 UTF-8 写（不转义成 ASCII），基本平面以外的字与其后标记的位置照读。`tests/security/test_content_sandbox.py`：经子进程转换一篇（输入照 UTF-8 写，标题、正文有基本平面以外的字，核对标记的位置）、九种不合形状的输入经子进程都回 `MARKDOWN_INPUT`（不是子进程崩溃）；`sandbox.run` 只认每个入口自己的错误码，别的入口的回 `PARSER_OUTPUT`（第 2 轮 R2-F06）；一段 65536 个价格（`$1 `）、65536 个没有结束的 `$`（`$a `）、50000 个公式（`$a$ `），都在块的字数界内，经子进程在它的界内转成块（第 3 轮 R3-F03）；七万次引用一个 4090 字的地址（带基本平面以外的字）经子进程回 `AST_LIMIT_EXCEEDED`，不是崩溃（第 4 轮 R4-F04）；一百张 50 列、500 行只有一个 `|` 的表格经子进程回 `AST_LIMIT_EXCEEDED`，不是崩溃（第 5 轮 R5-F02）；150 万字以内的每行 98 个 `>` 的空引用、接近格数界的表格加上空列表项、单字的强调或说明很长的图片，一列六十九万行的表、一行七十万格的表，经子进程都回 `AST_LIMIT_EXCEEDED`，不是崩溃（记号的界，第 6 轮 R6-F02、R6-F04）；链接的主机名不是 ASCII 时，经子进程的地址写成 punycode、自动链接的文字写回 Unicode，与不封住时相同。变更测试：去掉上面每一条规则，都有测试失败。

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
   - **读。** 读文章：不在了、不再是文章、不再是 `ai_generated`、已经有正文版本的，什么也不做，任务成功，不起子进程。回收站里的照样做，它可能被恢复。再从载荷里的存入读 `generated_content` 的 `markdown`、`title`、`producer`：读不到 Markdown、或它不是字符串的，任务失败，`original_unavailable`，不起子进程。
   - **先找已有的版本。** 再找同一份 Markdown（按它的 SHA-256）、解析器版本与管线版本的版本（docs/09 第 4 节，同 ADR-058 第 4 条）：已核对的（`validated`）不起子进程，照下面的写回用它；不是已核对的（`candidate`、`rejected`）占着新版本要用的键，不激活，任务失败（`version_not_validated`）。
   - **转换。** 在事务之外交给解析子进程的 `markdown` 入口（ADR-064）。
   - **核对。** 子进程的回答拼成文档以后整份核对（`canonical.checked`），不信子进程。文档的各项：
     - 来源：`ai_generated`，没有地址；作者是 `producer`（没有时为空）；抓取时刻是存入的时刻（存入记录的 `created_at`，UTC，到秒）。
     - 标题：回答的标题（存入的标题折叠空白，空的取第一个标题块），它必须是字符串；还是空的，取第一个有字的块的第一行，最多 500 字（ADR-064 第 2 条说的“由写版本的那一片补上”就是这一条：取正文的第一行，不取资源的标题）；块或块的字读不成这样的，`AST_INVALID`。
     - 同 ADR-058 第 4 条对抽取的核对（`markdown` 入口回答的就是抽取给的）：清洗记录照 ADR-056 第 4 条（规则是清洗记的、位置、字数；列满时才有“另外删了几处”；折叠的块按文档顺序、都是标了 `folded` 的段落）；图片都是 `missing`、不指向原件（这个阶段不归档图片）；文档与记录里没有 jsonb 存不下的 U+0000 与孤立代理项。不合的，`PARSER_OUTPUT`。
   - **写回。** 在文章的锁下，它仍然是没有正文版本的生成文章时，写版本并设为当前版本：
     - 版本 `validated`，`author_kind` 为 `ai`；
     - 没有原件行（`raw_artifact_id` 为空，不写 `version_artifacts`），`source_hash` 是 Markdown 的 SHA-256；
     - 解析器版本 `markdown/1 markdown-it-py/<版本>`，管线版本 `rules/1`；
     - 清洗记录是回答的记录；
     - 文章 `ready`、`revision` 加一，语言照设为当前的那个版本（空的不改），`updated_at` 是锁到文章以后那条语句的时间。
     同一份 Markdown、解析器与管线的版本已经有了（尝试开始以后别的运行写的，或上面找到的），在它那一行的锁下（`FOR SHARE`，到提交）读状态：已核对的用它，不多建；不是已核对的不激活，写回不成，下一次尝试照上面失败（`version_not_validated`）。
   - **租约。** 同 ADR-058 第 4 条：心跳报告租约丢了（数据库可能还认它），这次尝试什么也不写，不论它得到什么（成功、失败、重试、抛出的异常；数据库角色不安全的错误照样抛出）；写回最后锁任务的行，锁到以后看到租约丢了，整个写回回滚。此后任务自己的语句（再读事务号、记为 `succeeded`）执行期间心跳报告租约丢了的，worker 在任务记为 `succeeded` 以后、提交以前再看一次这次尝试的心跳，丢了也整个回滚（`LeaseLost`；对所有任务的成功写回，第 6 轮 R6-F01；第 7–14 片落地时：main 的 `worker._before_commit` 对每个写回在任务行锁下也看心跳（ADR-050 第 2 条），但在读步长时钟以前；第 6 轮的这次检查保留在它之后，提交以前最后看的仍是心跳，落地审核 F01）。写回在那以前抛出的（例如等锁期间它要用的版本被改为 `rejected`），心跳已经报告租约丢了的，也照租约丢失处理：不记 `handler_error`，最后一次尝试也不让文章失败（第 2 轮 R2-F01）；不必转换、只锁任务行的写回也一样（第 3 轮 R3-F01）。worker 把写回或处理函数抛出的异常记为 `handler_error` 以前，也看这次尝试的心跳：已经报告租约丢了的，什么也不写，留给回收（对所有任务，同 ADR-058 第 4 条；写回自己没有这样处理的、在进入写回以前设语句时限时抛出的，都由这一处挡住，R3-F01）。这一次看在记下异常的日志、做完最后的检查以后，紧接着开始 `jobs.fail`，中间没有会等待的操作（第 4 轮 R4-F01）。处理函数返回的失败与重试，尝试结束时看过（`markdowning.run` 的最后一步），此后到开始 `jobs.fail` 以前 worker 也不做会等待的事（不记日志、不连数据库）。任务开始失败（`jobs.fail`）以后，与别的写回一样，在任务行锁下、提交以前再看一次心跳（`worker._before_commit`，ADR-050 第 2 条、ADR-058 的代价），外加数据库的租约围栏；丢了整个回滚（第 7–14 片落地时与 main 对齐）。
3. **不排结构任务。** Markdown 的标题、列表、代码围栏是作者给的结构，不是清洗丢掉以后要找回的结构；ADR-062 的结构任务只跟在网页的规则版本后面。
4. **失败。**
   - 子进程超时（`PARSER_TIMEOUT`）照退避重试；别的错误代码对同一份 Markdown 再试也一样，任务直接失败，错误码就是它。
   - 失败到底（自己失败、次数用完、租约屡次丢失）时，先锁文章；它仍然是没有版本、`partial` 的生成文章（还是文章、还是 `ai_generated`），才记为 `failed`（docs/09 第 2 节），`updated_at` 是锁到以后那条语句的时间；Markdown 照旧留在存入记录里。
   - 管理员可以重试这个任务（`admin_job_action`）。`refreshResource` 不重新转换生成的文章：同一份 Markdown 再转一次结果相同。
5. M1 里已经存下、没有排过这个任务的生成文章，由下一片补排（worker 启动时；ADR-067 第 2 条改为迁移 0002 时补排，以那一条为准）。不改接口、表、列、命令、枚举值。

**代价。** 转换失败到底的生成文章只能由管理员重试；使用者在界面上只看到它“失败”，等资源页（T008）按任务的状态显示。管理员取消了这个任务的，文章停在取消时的状态：`partial`，或失败到底以后经管理员重试、又在转换成功以前取消时的 `failed`（第 2 轮 R2-F08）；`admin_job_action` 不重试已取消的任务，这里也不另给出路，留给以后的任务。

**验收。** `tests/security/test_markdown_job.py`：
- 存入排任务（载荷、去重键、不挂在存入上），任务写出 `ai` 的版本（各列与文档逐项核对，没有原件行；解析器版本照字面核对；抓取时刻照字面核对，存入的 `created_at` 先改成一个带小数秒的过去时刻，与 `updated_at`、转换的时刻都不同，第 4 轮 R4-F05），文章 `ready`，没有结构任务；Markdown 前有缩进、行尾有空格、用 CRLF 换行、末尾有换行时，去重键与 `source_hash` 是原样的 SHA-256，交给子进程的与存入里留着的都是原样，缩进的代码逐字保留（第 4 轮 R4-F04）：代码自己的缩进、行尾的空格与中间的空行都在，块的文字与 `raw_code` 都照原样，只有一个版本，读回的文档通过整份核对，哈希与 `content_hash` 相同（第 5 轮 R5-F02）；引用与列表连同其中的段落、列表与代码，整棵块树（每一层、每一块的各项、顺序）照子进程的回答写进版本，读回的文档通过整份核对，哈希与 `content_hash` 相同（第 6 轮 R6-F03）；两段之间的表格连同表头与空的单元格（文字与 `attrs.cells`）也是（第 7 轮 R7-F05）；顶层与引用里的图片（地址、替代文字、状态、没有原件），段落里链接（连同地址）与行内代码的标记（起止位置）也是（第 8 轮 R8-F02）；读回的块先整体与子进程的回答比较、文档先整份核对，再逐项读字段，缺了字段是断言失败（第 7 轮 R7-F04；缩进代码的用例也是，第 8 轮 R8-F03）；转换以后文章整行只有当前版本、处理状态、修订号与 `updated_at` 变了：引用了资源（显式禁用模型）、只许本地模型、在回收站里的，策略、库里的状态与删除时刻照旧（第 4 轮 R4-F03）；数据库拒绝排任务时文章也不建（同一个事务，第 2 轮 R2-F04）；反过来，排任务成功以后、存入的写回提交以前回滚，文章与任务都不在，提交以前另一个连接看不到任务（第 3 轮 R3-F03）；交给子进程时执行这次尝试的线程在 worker 的引擎上没有进行中的事务（按引擎的事务事件逐线程计数，第 3 轮 R3-F04）；版本的语言为空时文章原来的语言照留；
- 没有 `producer`（省略或为空）时作者为空；标题的三种来源，正文的第一个块没有字时取后面第一个有字的块，按文档顺序，引用或列表里的块在顶层的块以前（第 5 轮 R5-F04）；存入以后、转换以前文章改了标题，版本仍取存入的标题，文章留着改过的（第 5 轮 R5-F04）；从正文取的标题最多 500 字（照字面核对）；
- 版本已有时再跑不多建；当前版本丢了再跑用回同一个版本，不起子进程（子进程起不来也用）；有了当前版本再跑什么也不做；
- 同一键的版本不是已核对的（`candidate`、`rejected`），不激活，任务失败（`version_not_validated`），文章 `failed`；子进程运行期间别的运行写下了不是已核对的（`candidate`、`rejected` 都是，第 6 轮 R6-F02），写回不激活，下一次不起子进程就失败，那个版本的状态照旧；写下了已核对的，第一次尝试就用它，语言是它的（文章原有别的语言，也换成版本的，第 7 轮 R7-F03）；另一个事务锁着那个版本、把它改为 `rejected` 或 `candidate`（第 6 轮 R6-F02），写回等它提交，不激活；同一篇文章的版本，Markdown、解析器版本或管线版本有一样不同的（已核对的、被拒绝的），不用也不挡，照常转换、写新版本（第 2 轮 R2-F03）；同一个工作区两次存入同一份 Markdown（标题、`producer` 不同），两个任务都成功，两篇文章各有自己的当前版本，标题与作者是各自存入的（第 3 轮 R3-F02）；
- 有了版本、不再是生成的、不再是文章、不在了，都不转换，不起子进程，文章（整行）与版本照旧；回收站里的照样转换；
- 转换期间有了别的版本、不再是生成的、不再是文章，不写，任务成功，文章整行照改了的样子；另一个事务锁着文章、给了它版本（或让它不再是生成的、不再是文章），写回等它提交，一样（第 3 轮 R3-F06）；
- 嵌套过深的 Markdown 立即失败（`AST_LIMIT_EXCEEDED`），文章 `failed`，Markdown 还在；子进程别的错误代码（`PARSER_CRASHED`、`PARSER_OUTPUT`、`MARKDOWN_INPUT`、`AST_LIMIT_EXCEEDED`）经 worker 第一次尝试就失败到底，错误码照旧，文章 `failed`，Markdown 还在（第 4 轮 R4-F06）；转换期间文章有了版本、不再是生成的、不再是文章、不再是 `partial`，失败以后整行照改了的样子（`to_jsonb` 逐列核对，第 3 轮 R3-F05）；
- 超时按任务的退避重试（第一次以后 30 秒、第二次以后 60 秒），其间文章仍是 `partial`、没有版本，第三次失败（第 5 轮 R5-F05）；失败以后 `refreshResource` 不重新转换（409），管理员重试以后文章 `ready`，Markdown 照旧，回执从存入完成时（`completed`，项 `succeeded`）起，失败到底、管理员重试、重试成功以后都照旧（第 5 轮 R5-F03）；最后一次租约过期，回收任务的进程让任务失败（`lease_expired`），仍是 `partial`、没有版本的生成文章 `failed`，变了的（有了版本、不再是生成的、不再是文章、不再是 `partial`）整行照旧（第 2 轮 R2-F06；逐列核对，第 3 轮 R3-F05），失败的那篇别的列照旧；
- 存入里没有 Markdown、或它是数字、对象、`null` 时失败（`original_unavailable`），不起子进程；
- 子进程的回答不合格（哈希不对、没有清洗记录、记录不是对象、多了键、没有标题、标题不是字符串、无标题时块没有字或字是 `null`、块是 `null`、块里有 U+0000；记录里的规则不是清洗记的、有 U+0000、“另外删了几处”为负、折叠的块没有标折叠、多了键；图片是 `archived`、`excluded`、或 `missing` 却指向原件，顶层的与引文里的）都不被采信；真的折叠记录照样存下；
- 租约丢失时什么也不写：子进程失败或超时时、读文章（不必转换）、读存入（没有 Markdown）、用已有的版本、核对回答时丢了（读文章、读存入、找已有版本的语句执行完以后才丢，第 5 轮 R5-F01），尝试抛出异常（最后一次尝试）以前丢了，写回等文章或任务的行锁期间丢了，都一样；写回等版本的行锁期间丢了、随后因版本被拒绝而抛出，最后一次尝试也不记 `handler_error`、文章不失败（第 2 轮 R2-F01）；写回等文章或任务的行锁期间丢了、随后等锁被取消而抛出，写回照样是租约丢失，不必转换的那个也是（取消确实发给了那个等锁的连接，写回在持锁的事务结束以前就结束了，等锁以取消的错误 57014 结束，第 4 轮 R4-F02）；最后一次尝试里，不必转换的写回等任务的行锁时丢了、随后抛出，或者一个自己什么也不查的写回在丢了以后抛出，worker 都不写，任务仍是 `running`、没有错误码（第 3 轮 R3-F01）；worker 记下处理函数抛出的异常的日志期间心跳报告租约丢了，最后一次尝试也什么都不写，任务仍是 `running`、文章整行照旧（第 4 轮 R4-F01）；写回自己最后的检查做完以后，再读事务号时或任务记为 `succeeded` 以后心跳报告租约丢了，也什么都不写，任务仍是 `running`、没有错误码，版本与文章整行照旧，不必转换的也一样（第 6 轮 R6-F01）；没有自己写回的成功（`worker.Done()`，如探测），类型记下任务怎样结束的（`ended`），任务记为 `succeeded` 以后心跳报告租约丢了，连同那份记录一起回滚，任务仍是 `running`、没有错误码（第 7 轮 R7-F01）；结束记录写下（插入已返回）以后才报告丢了的也一样，最后一次看心跳在它以后（第 8 轮 R8-F01）；数据库角色不安全的错误照样抛出；
- 写回等文章的锁期间别的事务改了它的 `updated_at`，写版本与失败到底以后都晚于那个时刻（第 2 轮 R2-F05）。

`tests/unit/test_imports.py`：后端的每个模块都能在新的解释器里先于别的模块导入，每个模块一个有时限的子进程（第 4 轮 R4-F07；第 2 轮 R2-F02：`pipeline` 在顶层导入 `markdowning` 时，单独导入 `app.pipeline` 或接口的路由会因循环导入失败；改为在排任务的函数里导入）。

`tests/unit/test_cli.py`：worker 进程（`techvault worker`）把 `markdown` 任务交给 markdowning 的处理函数：调用的是 `markdowning.run`，带 worker 自己的引擎（`worker.worker_engine` 按配置的数据库与任务的租约建的那一个，按对象核对，第 7 轮 R7-F02）、任务与这次尝试租约的事件，不是别的阶段的（第 6 轮 R6-F04）。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/markdowning.py`（新）、`backend/app/worker.py`（第 3 轮 R3-F01、第 6 轮 R6-F01）、`backend/app/pipeline.py`、`backend/app/cli.py`、`tests/e2e/backend.py`、`tests/security/test_markdown_job.py`（新）、`tests/unit/test_imports.py`（新）、`tests/security/test_generated_content_api.py`、`tests/unit/test_cli.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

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
   - **适用的库。** 0002 与第 5 条的升级顺序针对由 `techvault migrate` 建好、服务停下以后仍在的库（docs/21 的部署）。M1 里程碑报告的试用方式（`tests/e2e/backend.py`）每次启动新建一个库，停下时删掉：不论按什么顺序升级，停下它就丢掉其中的内容；新代码的试用再启动时新建的库直接到 `0002`，没有要迁移的。ADR-065 第 2 条说的“照 M1 的里程碑报告在本机试用时建好的库”也是这样，只在那次试用开着时存在；要手动一句或 0002 的，只是服务停下仍在的库（第 3 轮 R3-F01）。
5. **升级顺序：先停下 api 与 worker，再备份、迁移、启动。** docs/21 第 8 节原先的顺序是先备份、再 `migrate`、再重启，旧代码跑到重启完成为止。升级到 0002 时这有三个问题：
   - 补排只扫一次。生成文章是旧 worker 的存入任务建的，它不排 `markdown` 任务；迁移提交以后、它停下以前建的文章永远没有任务（第 1 轮 R1-F01）。
   - 迁移不可回退，回滚只能恢复迁移以前的备份。备份以后旧 api 还在收下存入（原件、存入记录、任务，回 202）；新版本起不来、从备份恢复时，这些已经确认的存入就没有了，包括 ADR-039 的唯一 Markdown 原件（第 2 轮 R2-F01）。
   - 旧 api 与新 worker 同时运行时，旧 api 撤销存入只改还没有资源的项，不把资源移进回收站；新 worker 先建好的资源就留在主库（ADR-050 第 5 条，第 2 轮 R2-F02）。
   所以升级到 0002（以及以后任何不可回退或回填的迁移）时：
   - 先停掉 api 与所有 worker，等 worker 退出，这以后没有写入。停止信号让正在跑的任务在它的步长时间内做完，worker 不再取新的；没做完就被强行停下的，租约过期以后，还有尝试次数的由新的 worker 重做，已是最后一次的失败（`lease_expired`；存入任务这样失败的，存入与没做完的项也记为失败，第 3 轮 R3-F06）。这样失败的存入任务照 ADR-040 补救：使用者可以重试它（`retryJob`，一个任务一共至多做 12 次），管理员也可以重试；任务行按保留期清理以后才只能重新存一次（照原来的幂等键再存只回原来的回执）。不是要重新存入（收口复核 C-F02）；
   - 再照 docs/22 第 3 节备份（服务已经停着，备份的最后一步不恢复服务）；
   - 再执行 `migrate`；
   - 再启动新的 worker 与 api。
   docs/21 第 8 节照此改写。

**代价。**
- 补排的任务在迁移的事务里写进 `jobs`，大库上这一步与生成文章的数量成正比（每篇一行，M1 的试用库很小）。
- 迁移不可回退（同 0001）：要回退就从迁移以前的备份恢复。
- 升级期间 api 与 worker 都停着，存入与阅读都不可用，时长是备份加迁移（单机自托管，由使用者选维护的时候）。停下以前收下、还没有 worker 运行的存入排着队，新的 worker 起来以后再做；强行停下时正在做最后一次尝试的任务会失败（第 5 条）。
- M1 报告那种试用库停下即删，其中的内容升级时保不住（第 4 条）。
- 不照第 5 条的顺序升级：旧 worker 在迁移以后建的生成文章没有任务，要再执行一次补排（第 1 条第二步）才有；备份以后收下的存入，从备份恢复时会丢。新版本运行一段时间以后再回滚，从备份恢复同样丢掉其间的写入（不可回退的迁移都是这样）。

**验收。** `tests/security/test_migration_0002.py`：
- M1 那样的生成文章（建好、`partial`、没有任务）排上一个任务，载荷与去重键与 ADR-066 的相同；一个工作区里的两篇、另一个工作区里的一篇都排上，报的个数与所有工作区里新增的任务数相同；
- 就绪的、失败的、不是 `ai_generated` 的、不是文章的、已有版本的、存入里没有 Markdown 的、Markdown 是数字或对象的，都不排；
- 排上的任务除了编号与时间，各列与 ADR-066 存入时排的相同（排着、立即可运行、尝试 0 次、上限 3 次、优先级 0、没有租约与错误、不挂在存入或项上；第 3 轮 R3-F04）；
- 回收站里的照样排，任务同样各列核对；已经有任务的不动（排着的、等重试的、正在跑的，整行的各列照旧）；同一个工作区里另一篇还没有任务的照样排上，是这个工作区唯一新增的任务，报的个数与全库新增的任务数相同（第 3 轮 R3-F03；会话共用的测试库可能有别的用例留下的文章，不把个数写死为 1，收口复核 C-F01）；
- 迁移时还排着队的存入（停下以前收下、还没有 worker 运行的），迁移不为它排任务、也不因它失败（报的个数与新增的任务数相同），由新的 worker 建文章、排任务，文章 `ready`；
- 重跑在任何工作区都不再排；
- 任务运行以后文章 `ready`，版本作者为 `ai`；
- 排完以后同一个事务里不再停在哪个工作区（`app.workspace_id` 为空）；
- 照 M1 改回约束的库写不进 `ai`，执行第一步以后写得进（整个在回滚的事务里）；
- 照 `techvault migrate` 的做法（Alembic、一个事务、迁移角色）把测试库退回 `0001` 与 M1 的约束再升级：约束与 ADR-065 的相同，文章排上任务，版本到 `0002`；之后不论成败，测试库复原（用测试自己的语句写回约束，不用被测的第一步；每一步单独提交）；
- 同样退回以后，第二步在后一个工作区被数据库拒绝，或者补排做完以后 Alembic 记版本时被拒绝（第 3 轮 R3-F02）：整个迁移回滚，另开连接看到约束仍是 M1 的、版本仍是 `0001`、两个工作区都没有新任务；去掉故障再升级就成，约束与 ADR-065 的相同，两个工作区的文章都排上。

`tests/integration/test_runtime_role.py`：迁移到 `0002`，再跑不变。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/migrations/versions/v0002_generated_versions.py`（新）、`tests/security/test_migration_0002.py`（新）、`tests/integration/test_runtime_role.py`、`docs/21_DEPLOYMENT.md`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-070｜T006 第九片：正文里的图片归档（`images` 任务）｜接受

**背景。**
- T006 的验收：原站失效后，已归档的正文与图片仍能读；取不到的图片显示占位，可以重试。步骤：图片本地化并改写引用。
- 抽取（ADR-056 第 9 条）把图片的原址记在 `attrs.src`，`image_state` 是 `missing`、`artifact_id` 是 null，归档留给“后面的图片一片”。阅读器不直接加载 `src`（docs/10 第 3、7 节；docs/17：未归档的图默认不直接外连）。合同的图片块：`archived` 的要有 `artifact_id`。
- getAsset（ADR-051）把 PNG、JPEG、GIF、WebP、AVIF 内联发出，别的都是附件。
- docs/09 第 5 节：单图 ≤ 10 MiB，每资源图片总额 ≤ 50 MiB。docs/17：图片同样经抓取的地址校验与出口限制。docs/06：对象先落盘、再提交数据库引用；`version_artifacts` 登记正文里的图片，GC 只认它，不扫正文。docs/06 与 ADR-062：版本激活在同一事务里更新 `current_version_id`，`revision` 加一；同内容复用旧版本。
- 抽取写出首个版本时排结构任务（ADR-062）；结构任务写回时，它的版本已不是当前版本就放弃。

**决定。**

1. **排队。** 结构任务结束（成功或失败，`JobType.ended`；worker 结束的与回收进程结束的都算）时，在结束它的同一事务里排一个图片任务（`images`）：载荷是资源与结构任务的版本（它的输入）。
   - 任务挂在结构任务所属的存入上（`ingestion_id`）：撤销存入（ADR-040）时，它与存入的其他任务一起撤销；存入已经撤销时不排（撤销以后管理员重试结构任务）。T006 审核第 1 轮 F01：原先不挂，撤销以后图片任务照样抓取、写新版本。
   - 去重键 `images:<版本 id>:images/1:after:<这份资源最新的图片任务 id，没有时为 none>`：管理员重试的结构任务又一次结束时，再排一个；这个键已经有任务时不另排（`jobs.enqueue_unless_taken`）。
   - 排在结构任务之后，是为了不抢当前版本：图片任务先写了新版本，还没写回的结构任务就会放弃（ADR-062 第 2 条第 1 步）。管理员可以重试失败的结构任务（`admin_job_action`），所以图片任务读的时候与写回的时候都看这份资源有没有还在进行的结构任务（排队、运行、等待再试、等连接器）：有就什么也不抓、不写，任务成功；那个结构任务结束时再排一个图片任务（审核第 1 轮 F08）。
   - 生成文章（ADR-066）没有结构任务，不排：它的图片地址是模型给的，不替使用者去访问。
2. **读与抓。**
   1. 读资源的当前版本；没有版本、资源不在了，或者有还在进行的结构任务（第 1 条），什么也不做，任务成功。这个版本的结果的键（第 3 条）已经有版本时不抓：`validated` 的设为当前版本（写回照第 3 条），别的状态（`candidate`、`rejected`）任务失败（`version_not_validated`），版本照旧，同抽取与结构任务（ADR-058 第 3 条、ADR-062；审核第 1 轮 F04）。
   2. 按文档顺序找 `image_state` 为 `missing`、`attrs.src` 是文字的图片块；地址相同的算一张，最多 `MAX_IMAGES`（100）张，其余这次不抓。一张也没有：不抓，什么也不写，任务成功。
   3. 逐张抓取，不在数据库事务里。每张发出以前，在自己的短事务里把本月（UTC 的月份，与抓取网页同一条语句）的 `fetch_requests` 加一（ADR-050 第 2 条：失败的请求也算），同一事务里锁住任务的行、计数以后核对租约仍在，与抓取网页一样；租约不在了就停下，不计数，什么也不写（审核第 1 轮 F02、F10）。等计数与任务行的时间算在 `FETCH_TIME` 里：超出就停下，不计数（F09）。
   4. 抓取经 `fetch.fetch`（ADR-047、ADR-049 的地址校验、出口限制与重定向规则，不带 Cookie 与凭据），只交出 2xx 回复的正文，每张至多 10 MiB。每个请求（重定向的也是）写出以前锁任务的行、核对租约（`fetching._leased`，ADR-050 第 2 条；F02）。视频不下载（D09，同抓取网页）：最后的回复是视频的不读正文，视频网站的页面不请求（F03）。每张至多 30 秒，也至多计数以后剩下的时间；全部合计至多 `FETCH_TIME`（5 分钟），时间到了，余下的这次不抓（worker 的每一步至多 10 分钟，写回也在里面）。
   5. 正文开头的字节认得出是那五种图片之一才收。不信回复的 `Content-Type`，媒体类型记认出的那种。
   6. 按文档顺序累计：版本已经归档的图片（每张一次）加上收下的，合计不超过 50 MiB（docs/09 第 5 节说的是每资源；审核第 1 轮 F06：原先只算这一次收下的）；放不下的那张不收，后面放得下的照收。
   7. 租约丢了就停下，什么也不写。
3. **写回。** 单独锁资源的行，再读那时的当前版本（可能已经不是第 2 条读的）。连着版本一起锁的一条语句，在 READ COMMITTED 下等锁期间别的事务换了当前版本时会读不到行，写回就什么也不做了（审核第 1 轮 F07）。
   - 这份资源有还在进行的结构任务时，什么也不写（第 1 条）。
   - 那个版本的结果的键已经有版本：`validated` 的照原样设为当前版本，不登记这一次的图片，它的图片是它写出时登记的（审核第 1 轮 F05：原先把这一次的图片登记到它名下，它的正文里并没有）；别的状态时写回作废，下一次尝试让任务失败（第 2 条第 1 步）。
   - 其中仍是 `missing`、地址这次收到了图片的块：
     - 放得下的（第 2 条第 6 步，按那个版本已归档的计）先存图片（`storage.put`；同一内容在工作区里只存一份，ADR-048）；
     - 块改为 `archived`，`artifact_id` 是存下的图片，`content_hash` 重算；
     - 块的其余字段、别的块都不动。
   - 同一内容在工作区里已被隔离（`Quarantined`）的那张不收，它的块不改。
   - 有块改了才写新版本，并设为当前版本，文档整份核对（`canonical.checked`）。资源的 `revision` 加一，时间是写回锁到资源以后的（`statement_timestamp()`，同结构任务；审核第 1 轮 F11），状态与标题不变。新版本：
     - `validated`，作者 `parser`，原件同一个；
     - `source_hash` 是那个版本的内容哈希，`parser_version` 相同，`pipeline_version` 是那个版本的加上 ` images/1`；
     - 清洗报告与那个版本的相同。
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
- 管理员重试失败的结构任务以前，图片任务已经写了新版本的，结构任务照 ADR-062 按“版本已不是当前版本”结束，不再提结构，同任何更新的版本一样（审核第 1 轮 F08）。结构任务被管理员取消（数据库函数，不经 worker）时不再排图片任务，取不到的图片等使用者重试。
- 结构任务等连接器（T052）时，图片也跟着等。管理员取消结构任务（数据库函数，不经 worker）时不排图片任务。
- 图片原样存下，不重编码、不去元数据：它是原站发出的原件（原件不可变）。
- 结构任务写的新版本只登记原件，不登记输入里已归档的图片。现在它的输入总是抽取的版本，里面没有已归档的图片；以后谁从已归档的版本再做结构（T027 的编辑等），谁负责登记。
- 每张图片的请求计入 `fetch_requests`。
- 两个图片任务以相反的顺序存同样的两张图片时，可能互相等对方锁住的原件记录。数据库会中止其中一个，那个任务按尝试次数再试。

**验收。** `tests/security/test_images_job.py`（本机受控站点，真实 PostgreSQL）：
- 结构任务成功、失败、由回收进程结束以后，都排一个图片任务：载荷是结构任务的版本（结构任务写了新版本时也是），去重键照第 1 条，挂在那次存入上；撤销存入时它一起撤销，什么也不抓、不写（一次存入两篇，第一篇的结构任务已结束、第二篇还在等抓取时撤销；能删除的与只能存入的调用方都一样）；撤销以后管理员重试的结构任务不排；
- 管理员重试的结构任务排着或运行着时，图片任务什么也不写（排着时也不抓）；它结束以后再排的图片任务接在前一个后面，归档到结构任务写的版本里；
- 五种图片按开头的字节认出，差一点的（少了字节、别的 RIFF 或 ftyp 格式、SVG）都不算；
- 收下的图片存成原件，内容与站点发出的一致；媒体类型按字节认出，不按回复头；块改为 `archived` 并指向它，`content_hash` 重算，别的都不变；
- 新版本是当前版本：`revision` 加一，版本的各列照第 3 条，`version_artifacts` 登记原件与每张图片；同一地址只请求一次；`fetch_requests` 加上张数；
- 下面这些不收，块仍是 `missing`，原址留着：404、500、不是图片的正文、不许访问的地址、超过 10 MiB；视频（回复是视频的、重定向到视频的，正文都不读；视频网站的页面不请求）；超过 100 张的部分；与已归档的合计超过 50 MiB 的那张；5 分钟以后的，包括等计数超过剩余时间的（不计数、不请求）；工作区里已隔离的内容。
- 一张也没收到、没有图片、图片没有原址，都不写新版本；没有原址的不请求；
- 没有当前版本（读的时候，或者抓取期间变成没有），什么也不写，任务成功；
- 同一个版本再做一次，不抓，照原样复用上次写的版本，`revision` 加一，它登记的图片不变；那个版本不是 `validated` 时任务失败，什么也不改；
- 抓取期间当前版本换了，写回照写回时的当前版本，不在它里面的图片不存；写回等资源的锁期间换了也一样，资源的时间晚于换的那一次；
- 已归档的图片也登记在新版本名下；
- 租约丢了不写，后面的图片也不再请求；数据库里的租约被接走或任务被撤销，下一个请求（重定向的也是）不发、不计数；
- 存储不可用时任务稍后再试，什么也不写。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/imaging.py`（新）、`backend/app/structuring.py`、`backend/app/cli.py`、`tests/security/test_images_job.py`（新）、`tests/unit/test_cli.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。

## ADR-071｜T006 第十片：使用者重试取不到的图片（`refreshResource`）｜接受

**背景。**
- T006 的验收：取不到的图片显示占位并可重试。docs/09 第 2 节的 `PARTIAL_MEDIA`：“正文已保存，部分图片不可用”，补救是“重试图片/保留占位”。
- ADR-070：图片任务把收到的图片归档，取不到的仍是 `missing`、原址留着，这一次不再试；使用者重试留给这一片。
- `refreshResource`（ADR-052、ADR-063）：目标 `content` 已经用于重新抓取抓不到的网页、重新读取读不出的网页；别的情形回 409 `invalid_state`。docs/09 第 2 节：资源“正文可用、AI 未配置或图片部分缺失可为 partial”。

**决定。**

1. **经 `refreshResource`，目标 `content`。** 重试图片是重新取外部的内容（原站的图片），与重新抓取网页是同一类，所以不另开接口。权限、404、422 与 ADR-052 第 2 条相同。资源既不是可重新抓取的（ADR-052），也不是可重新读取的（ADR-063），而满足下面每一条时，排一个图片任务：
   - 有当前版本，资源不在回收站；
   - 当前版本里至少有一个 `missing`、有原址的图片块（ADR-070 第 2 条找的那种）；
   - 这份资源没有还在进行的图片任务（`queued`、`running`、`retry_wait`）；
   - 它不是生成文章（`source_kind` 不是 `ai_generated`）：ADR-070 第 1 条不替使用者访问模型给的图片地址，重试也不（移植到第九片第 1 轮修复以后补上，下同）；
   - 这份资源没有还在进行的结构任务（排队、运行、等待再试、等连接器，同 ADR-070 第 1 条）：图片任务那时什么也不做，结构任务结束时自会排一个。

   不满足其中任何一条回 409 `invalid_state`，什么也不改。
2. **怎样排。**
   - 载荷是资源与当前版本，同 ADR-070 第 1 条。
   - 任务挂在这份资源最新的图片任务所属的存入上（`ingestion_id`），那个存入已经撤销、或最新的图片任务不属于存入时不挂（同 ADR-070 第 1 条）：存入还在进行时撤销它（ADR-040），重试排的任务与存入的其他任务一起撤销，不替撤销了的存入抓取。
   - 去重键 `images:<当前版本 id>:images/1:after:<这份资源最新的图片任务 id，没有时为 none>`：同时来的两次请求接上同一个任务，只排一个，两次都回它。这个键已经有任务时不另排，回那个任务（`jobs.enqueue_unless_taken`，再按键读出）。
   - 第 1 条的条件先在锁之前读（同 ADR-052 第 3 条）。然后不加锁读出最新的图片任务，它属于存入的，先锁那个存入的行（`FOR KEY SHARE`），再用一条语句找到并锁住最新的图片任务：与撤销同一个顺序（先存入，再它的任务），两者不会互相等待；撤销等重试提交以后，看得到重试排的任务。锁住以后先确认会话仍然有效（`still_signed_in`），再判断：锁住的最新图片任务还在进行，回 409；资源再读一次，不再满足第 1 条的（撤销在重试等锁期间提交，把它放进了回收站），回 409；排的版本是再读时的当前版本。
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
- 两个会话同时重试（都在等最新图片任务的行锁）：都回 202，是同一个任务（后到的发现键已有任务，回它），只排了一个；
- 都已归档、没有图片、图片没有原址、在回收站、没有当前版本、生成文章、有排着、正在运行、等着再试、等连接器的结构任务，都回 409，不排任务；
- 两页的存入还在进行时重试第一页的图片，任务挂在这次存入上；随后撤销存入，它与存入的其他任务一起撤销；撤销锁着存入期间来的重试等它提交，然后 409（资源已在回收站），不排任务；存入撤销以后（只许存入的调用者撤销的，资源留着）重试，任务不挂在存入上；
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
   - ADR-069 第 4 条留到本片的 422 不再回。本接口自己只回 404，照旧不缓存。合同以外的参数与取值（包括大小写不对的 `Markdown`）照旧 422（ADR-069 第 1 条），由请求校验回，与别的接口相同；422 不是缓存默认会存的回复（审核第 1 轮 R1-15，下同）。
   - 导出也是读：什么都不写（ADR-069 第 3 条）。
   - 回复由 `app/content/export.py` 从版本存着的文档算出。不存、不缓存，同一份文档总是得到同样的文字。
   - 不另开接口，不加导出任务。
2. **整体写法。** CommonMark，加 GFM 的表格与删除线。
   - 标题写成一级标题放在最前。第一个没有排除的块是文字相同的标题时不再写；比较时两边的每个换行都当作一个空格，回车换行也只算一个（R1-13、R2-12）。
   - 块之间空一行。块里的块写在它后面，无论它是什么块（表格、标题、代码、公式、图片、分隔线里的也是，R1-08）。
   - `attrs.excluded` 为 true 的块（排除建议）连同里面的块都不写。`folded` 的照写：折叠只是阅读器的显示方式。
3. **文字。**
   - 转义两类字符：
     - 任何位置都可能开始行内语法的字符：`` \ ` * _ [ ] < > # | ~ $ & ! ``（`!` 紧挨链接时读成图片，R1-01）；
     - 行首可能开始一个块的写法：`-`、`+`、`=`，以及数字后跟 `.` 或 `)`。按写好的整行判断：标记只写文字时，它前面一段的数字与它的 `.` 连起来也算（R2-05）。审核第 3 轮补：行首的 `:` 也转义：以 `:` 开头的行可能是表格的分隔行，上一行有管道时两行成了表格（紧凑列表里项的文字与表头是 `:---:` 的表格、段落里硬换行后的 `:-:`，R3-01；`|` 总是转义，`-` 已在上面）。
   - 段内的换行写成硬换行（行末反斜杠）。回车与回车换行也是换行（CommonMark 都读作换行，R1-05）。审核第 3 轮补：标记的起点或终点落在回车与换行之间时，移到回车前，这个换行整个写一次（R3-07：原来切成两段，写成两个换行；段落、GFM 与 HTML 表格的格里都是）。
   - 块的文字首尾的空白不写，标记限在剩下的范围里。
4. **行内标记。**
   - 代码：代码片段，反引号比内容里最长的一串多一个；换行写成空格（代码片段里的换行本来就读作空格）。相接的两个代码片段写成一个：Markdown 没有写法把它们分开（R1-06）。链接在代码里开始或结束时，代码在那里断开，链接写在它那一段的外面（R1-09）。审核第 3 轮补：别的标记（删除、上标、下标、公式）在代码里开始或结束时也一样，代码在那里断开，各段写在它所在范围的标记里面：代码片段里写不了别的标记，原来这些标记整个不写（R3-03，如 `<code>cmd <del>--old</del></code>` 只剩代码）。断开的两段之间没写出东西时（如只写文字的链接），照上面合成一个。公式范围里的代码不写：`$` 里写不了代码片段；公式只写文字时照写其中的代码。HTML 表格里一样断开；审核第 4 轮补：没写出东西的两段在 HTML 表格里也合成一个元素，合起来有换行的是一个 `pre`（R4-01：原来写成几个 `code`，有换行的拆成 `code`、`pre`、`code`，行的排法变了）。
   - 链接：只写 `http`、`https`、`mailto` 的；别的只写文字。链接里的链接只写文字。地址的写法：
     - 空白、控制字符、`\`、`<`、`>` 用百分号编码；
     - `(`、`)`、`|`、`&` 加反斜杠，读回时与原址相同（不加的话，`&copy;` 之类读回时成了字符，R1-10）。
   - 删除：`~~`。按 CommonMark 的左右侧规则读不成删除线时只写文字：里面紧挨着的是空白，或是标点而外面原文紧挨着的是字母、数字等（R1-06）。删除里的删除（按起点排，长的在前；起点相同的也算），以及正好从前一个删除的终点开始的删除，也只写文字：Markdown 分不清 `~~` 里的 `~~`（`~~a~~b~~c~~` 读成并排的两个删除），两个 `~~` 相接时 GFM 不把三个以上的 `~` 读成删除线，行首的三个 `~` 还开始一个围栏（R2-02）。
   - 上标、下标：`<sup>`、`<sub>`。
   - TeX 公式：`$…$`，写标记存着的 TeX（ADR-057 第 5 条），首尾空白不写（R1-07）。TeX 里有 `$`、反引号、`|`、换行时只写文字；有 `](`，或 `<` 后面是字母、`/`、`!`、`?` 时也只写文字：不认 `$` 的阅读器会读成链接、图片或 HTML。照应用读公式的规则（`content.markdown`），TeX 以数字开头（`$5` 不开始公式），或末尾奇数个反斜杠转义了结尾的 `$` 时，也只写文字；结尾的 `$` 后面紧接 ASCII 字母或数字时，那个字符写成字符引用（如 `&#116;`），否则这个公式读不出来（R2-06）。审核第 4 轮补：写在 `$` 之间的公式里只有 TeX，范围与它相同的别的标记（链接、删除、上下标）写在它外面，不论原来的先后（R4-05：原来排在公式后面的不写，`$x$` 丢了链接）；范围在它里面、不是整个公式的标记不写。HTML 表格里也是。审核第 5 轮补：写出的链接里（不论隔着几层别的标记），TeX 有 `[` 或 `]` 时也只写文字：与链接自己的 `](` 合起来，不认 `$` 的阅读器会读成链接或图片（R5-01：范围相同的公式与链接写成 `[$n![a,b)$](…)`，读成打开文档就加载的图片）。GFM 格里，范围里的文字就是照原样的 TeX、TeX 里有行内公式的文字会折叠的空白（两个以上的空白、制表符等：格里的行间公式照原样存着，ADR-057）的公式写成 `$$…$$`，读回照原样（R5-03：原来写成 `$a  b$`，读回折成 `a b`，标记的终点也变了）；别的公式照旧写成 `$…$`，格外也是。审核第 6 轮补：GFM 格里文字就是照原样的 TeX、只因 `$` 的规则（数字开头、末尾奇数个反斜杠）写不成 `$…$` 的公式，也写成 `$$…$$`：应用读 `$$` 到下一个 `$$`，不看 TeX 的开头与结尾，读回照原样（R6-02：`$$2  x$$` 原来只写文字，读回折成 `2 x`，包着它的链接终点也变了）；`$` 与 `$$` 共有的限制（`$`、反引号、`|`、换行、不认 `$` 的阅读器会读成链接、图片或 HTML 的、链接里的方括号）照旧。文字折叠过的、格外的，照上面只写文字。
   - 标记照范围嵌套，至多 32 层（最外层是第 1 层），更深的只写文字（R1-11、R2-11）；与别的标记交叉的不写，文字照留（代码在别的标记的边界断开，不与它们交叉，R3-03）。范围相同的标记照原来的先后里外嵌套，只有代码放在最里面：代码片段里写不了别的标记（R2-08）；审核第 4 轮补：公式在别的标记里面、代码外面（R4-05）。
5. **块。**
   - 标题：`#` 到 `######`。一、二级标题里有换行时写成 setext 标题，各行之间硬换行；别的标题里的换行写成空格，回车换行算一个，标记随文字移位（R1-13、R2-12）。审核第 3 轮补：setext 标题文字里的 `|` 写成 `&#124;`：二级标题的最后一行在 `---` 上面，`---` 是只有一格的分隔行，表格规则把有管道、只分成一格的行读成表头，标题就没了（R3-02，`\|` 也算管道）。代码或地址里的管道仍让最后一行只分成一格时，这个标题照别的标题写成一行（换行写成空格）；分成两格以上的不会读成表格，照写 setext。审核第 4 轮补：写成一行的标题里，标记的起点或终点落在回车与换行之间时，先照第 3 条移到回车前，再把换行写成空格（R4-02：删除的终点原来落在空格后面，读不成删除线，只剩文字）。
   - 代码块：
     - 用反引号围栏，长度照 docs/36 第 4 节，内容是 `raw_code` 原样；以换行结尾的（应用读 Markdown 围栏的结果就是这样，`content.markdown` 逐字保留；单独的回车也是换行，审核第 3 轮补，R3-04），那个换行就结束最后一行，结尾的围栏紧接着写，不再多加一个换行。移植补充：第十一片原来的链上，读回的代码没有结尾的换行；移到现在的链上，多加的换行读回时成了多出的一个空行，列表项、引用里与单独的代码块都是。没有结尾换行的代码（应用读 Markdown 时，只有文末没关上的围栏读得出这样的代码）照样补一个换行，再写结尾的围栏（R1-04）。
     - 语言合 `set_code_language` 的写法（`contracts/structure_ops.schema.json`）才写进信息串。
     - 列表项、引用里的代码，每一行都加上前缀，回车分出的行也是：CommonMark 把单独的回车读作换行（R2-01）。
   - 公式块：TeX 的照样用围栏，信息串 `math`；文字公式写成段落，带着它的标记（R2-09）。
   - 代码块与 TeX 公式块上的标记（包住整块的链接、删除等）不写：Markdown 没有包住围栏的写法（R2-09，见代价）。
   - 列表：
     - 有序列表从 `start` 起编号；`start` 不在 0–999999999 里时从 1 起。
     - 项的文字后面只有能紧接一行文字的块（能打断段落的列表、代码块、不是 setext 的标题、分隔线、引用，没有说明的表格），这些块里没有别的块，前后相接的两块也不会连成一块时，写成紧凑列表；否则写成松散列表。项没有文字时，第一个块可以是任何列表（R1-12）。项的文字在段落里（`markdown.py` 读松散列表的结果）也写成松散列表。只算写出东西的块。
     - 审核第 3 轮补：只有紧接在文字后面的块要能打断段落。项的文字后的第一个块，以及引用、列表、表格后面的块算紧接文字（它们的最后一行可能是段落，不能打断段落的一行成了它的延续行）；项没有文字时的第一个块、标题、围栏、分隔线后面的块不算，setext 标题、不从 1 起的有序列表、第一项为空的列表也可以紧接（R3-06）。审核第 4 轮补：一、二级标题照实际的写法判断：照上面写成一行的二级标题能打断段落，紧接文字也写成紧凑列表（R4-04：原来只看有没有换行，整个列表写成松散的，读回时别的项的文字也成了段落）。图片只写识别出的文字时也是写出东西的块（R3-05：原来不算，项照紧凑写，表格后的文字成了表格的一行）。
     - 审核第 2 轮补：setext 标题紧接文字时，文字成了标题的一行（R2-04）。会连成一块的（R2-03）：两个引用；列表后面的表格（表格的行成了列表里段落的延续行）；表格后面的表格（成了前一张的行）；HTML 表格后面的任何块（HTML 块到空行才结束）。引用后面是表格时，引用以一行空的 `>` 结束，仍写成紧凑列表。
     - 两个同类列表前后相接时，轮换 `-` 与 `+`（有序的轮换 `.` 与 `)`），读回仍是两个列表。没有文字的 `-` 项里第一个块是无序列表时，它用 `+`：同一行三个 `-` 是分隔线（R1-12）。
   - 分隔线：`***`。
   - 引用：`> `。
   - 表格：
     - 每一格都只占一格（没有跨行、跨列），格里的代码也放得进 GFM 的格子（代码里没有换行，不压在格子首尾的空白上；照写出来的范围看，起点或终点落在回车与换行之间的先照第 3 条移到回车前，审核第 4 轮补，R4-03：`a\r\nb` 里到回车换行中间的代码 `a` 原来让整张表写成 HTML；审核第 5 轮补，R5-02：只看写出来的代码，与前面的代码重叠的、在写成 `$…$` 的公式里的、超过 32 层的代码都不写，不算，`ab\nc` 上 `[0,2)`、`[1,4)` 两段代码，后一段不写，原来让整张表写成 HTML；审核第 6 轮补，R6-01：压不压在首尾的空白上，也照起止移出回车换行以后的范围、照写出来的那一段代码看：`x\r\n` 上 `[0,2)` 的代码只写 `x`，不压在格子末尾的回车换行上；代码压着的空白被公式盖住时，公式前面写出来的那段代码不算压着，原来都让整张表写成 HTML；审核第 7 轮补，R7-02：被别的标记（公式、链接）切开的代码，由首尾那一段压着它压着的空白，同没有切开时一样写成 HTML；审核第 8 轮补，R8-01：这些都照留着首尾空白、整格写出来的代码看，写出来的代码有一段落在首尾的空白（含回车换行）上，整张表写成 HTML：`ab ` 整格是代码、公式只在 `b` 上时，公式后面写出来的那段代码是末尾的空格，原来照去掉首尾空白以后的格子看，这段代码不在里面，GFM 写成 `` `a`$b$ ``，丢了代码里的空格；开头的空白与末尾的回车换行同样；公式盖到空白上的，空白在公式里，代码不算压着，见代价；收口复核补，C-01：同时照去掉首尾空白、GFM 实际写出来的格子看，两种写法有一种写出来的代码放不进 GFM 的格子，就写成 HTML。两种写法取舍重叠的代码可能不同：与前面的代码重叠的代码不写，去掉开头的空白可能改变哪段在前。` ab`、换行、`c` 上 `[0,2)`、`[1,5)` 两段代码，加 `[0,2)` 的公式：整格写时前一段在公式里、后一段与它重叠，一段代码也不写；去掉开头的空格以后两段都从 1 起，较长的后一段先写，`b`、换行、`c` 写成代码，换行折成空格，原来照整格判断写成了 GFM）时，用 GFM 表格。每一行照它自己的格数写（R1-03）。第一行全是表头格时作表头，否则表头是空的一行，宽度取最宽的一行。`|` 写成 `\|`，换行写成 `<br>`（docs/17 第 7 节）；应用自己读回时 `<br>` 是文字（ADR-064 的读取器不收 HTML），见第 6 条（审核第 4 轮补，R4-07）。
     - 别的表格写成安全的 HTML 表格（docs/10 第 2 节：合并单元格无法无损导出 GFM 时保留安全 HTML 表格，不悄悄摊平，R1-03）：
       - 只用 `table`、`tr`、`th`、`td`、`br`、`code`、`pre`、`a`、`del`、`sup`、`sub`；
       - 跨格写成 `colspan`、`rowspan` 属性，不按跨的格数展开（R1-02）；
       - 文字按 HTML 转义；有换行的代码写成 `pre`，换行写成字符引用，整张表是一个 HTML 块（R1-05）；
       - 标记照第 4 条嵌套与断开：链接只写 http、https、mailto 的；链接在代码里开始或结束时，代码在那里断开（R1-09，与表格外相同）。
       - TeX 公式写成 `$…$`，TeX 照第 4 条取标记存着的、首尾空白不写，按 HTML 转义；TeX 里有 `$` 或换行时只写文字。HTML 块里不读 Markdown，第 4 条为 Markdown 定的其余限制这里不用（R2-07）。
     - 说明是表格前的一段。
   - 图片：
     - 已归档的：`![alt](/api/v1/assets/<artifact_id>)`，即 getAsset 的路径。
     - 没归档、原址是 http(s) 的：写成链接 `[alt](原址)`，不写成图片。别的 Markdown 阅读器打开导出的文字时，不会自动去原站取图（docs/17 第 3 节）。没有 alt 时，链接的文字是原址。
     - 别的没归档的只写 alt（mailto 等也是，R1-14）。
     - `excluded` 的不写。
     - 图片的说明是图片后的一段；图片块的文字（识别出的文字，docs/10）再写一段（R1-14）。
6. **能读回。** 应用自己读得出的 Markdown，读成块、导出、再读一次，得到相同的块（类型、文字、属性、嵌套）。比较时不算导出在最前补上的文档标题：原文的第一个块不是文字相同的标题时，读回多出这一个一级标题（R1-13）。例外，照第 4、5 条写（R1-04、R1-06、R1-07）：文末没关上的围栏读回时代码多一个结尾的换行；相接的代码片段读回是一个；读不成删除线的只剩文字；第 4 条只写文字的 TeX 读回是文字；GFM 格里文字照原样、`$` 与 `$$` 都写不成的公式只写文字，读回时文字里要折叠的空白折成一个空格，包着它的链接终点随之前移（审核第 7 轮补，R7-03：写出的链接里 TeX 有方括号时，`[$$2  [x]$$](https://e.org)` 读回 `2 [x]`，链接终点从 6 到 5）。审核第 2 轮补：删除里的删除、紧接着前一个删除的删除读回只剩文字（R2-02）；范围相同的代码读回在别的标记里面（R2-08）。审核第 3 轮补：有别的标记在里面开始或结束的代码读回是几段代码；公式范围里的代码读回不在（R3-03）；最后一行有代码或地址里的管道、只分成一格的二级标题，读回时换行成了空格（R3-02）。读回受应用读取器与抽取器的界限（ADR-056 第 12 条：整篇 20,000 个块，一块的文字 200,000 个字符，等等；ADR-064 的读取器至多 1,000,000 个记号，`content.markdown.TOKENS_MAX`）：补上的标题、文末没关上的围栏补上的换行，会让正好在界限上的文档读回时超限，整篇以 `AST_LIMIT_EXCEEDED` 拒绝；界限以内少一个的照样读回（R2-13）。审核第 3 轮补：转义让记号变多（每个转义一个记号），远在块数与文字界限以下的文档，导出的文字也可能超过记号的界限，读不回（十段各 49,999 个 `a!`：原文 44 个记号，导出的超过 1,000,000 个，R3-09）；格里超过 1,000 个字的表格是排版用的（ADR-056，`extract.LAYOUT_TEXT`），原文与导出的都不读成表格。往返只对导出以后仍在这些界限以内的文档成立。审核第 4 轮补：GFM 格里的换行读回是文字 `<br>`，格的文字每个换行长 3 个字，原来不超过 1,000 字的格可能因此超过，整张表读回是排版表格（R4-07）；只有一项、项里只有一个块的松散列表没有空行可写，读回是紧凑列表，那个段落成了项的文字（R4-06：Markdown 只有在项里多写一个不显示的块，比如空行后的一个链接引用定义，才写得出这样的松散列表；导出不写这种多余的内容）。审核第 5 轮补：GFM 格里写成 `$$…$$` 的公式前后还有文字时，读回它在格里另起一行，与前后的文字之间除了文字 `<br>` 还各有一个换行（`x\na  b` 读回 `x<br>\na  b`）。别的写法（图片、上下标、公式、排除、HTML 表格、表格的说明、块里的块）按文字核对。
7. **不在本片。**
   - 导出文件，即 docs/17 第 7 节“私有、短期访问”的导出文件与它的任务；
   - 阅读器上的导出按钮（T008 以后）。

**代价。**
- 已归档的图片用应用里的相对路径。在应用以外打开导出的文字时，这些图片要登录才看得到。没归档的图片成了链接。
- `<sup>`、`<sub>` 是 HTML。应用自己读回时不收 HTML，它们成了文字。
- `$…$` 在不认公式的 Markdown 阅读器里是文字，里面的 `_`、`*` 可能被读成强调。
- 按 CommonMark 的规则，首尾空白与续行行首的空白读回时去掉。项里有别的块时写成松散列表，读回时项的文字成了段落。
- 相接的代码片段合成一个；读不成删除线的删除线、不能安全写在 `$` 之间的公式只剩文字。
- 有跨格、或格里的代码放不进 GFM 的表格写成 HTML：在不收 HTML 的阅读器里（包括应用自己）是文字。
- GFM 表格每行照自己的格数写：比表头长的行，应用读得回（ADR-064：读取器留下表头以后的格），照 GFM 规范读的阅读器丢掉表头以后的格，与它读这样的 Markdown 原文时一样；比表头短的行，阅读器（应用的也是）补上空的格。
- 导出的工作量随文档的大小增长：标记至多嵌套 32 层，跨格不展开（R1-02、R1-11）；判断表格能否写成 GFM 时，每段代码的范围在格里换行的位置中查找，不逐段重读文字（R2-10）。审核第 4 轮补：标记只取导出要读的（类型、地址、记法、TeX 与范围），断开、移动时不再复制标记的其余键（R4-08：带 n 个别的键的代码标记被 n 个标记断开时，复制了约 n² 个键）。审核第 5 轮补：判断表格照行内的写法走一遍格里的标记，看哪些代码写出来（R5-02），不读代码的文字，代码的文字到写的时候才读。
- 审核第 2 轮补：代码块与 TeX 公式块上的标记不写（R2-09）。删除里的删除、紧接着前一个删除的删除只写文字，范围相同的代码与别的标记读回时代码在里面（R2-02、R2-08）。公式后面紧接的 ASCII 字母或数字写成字符引用（R2-06）。只有一列、只有表头一行的表格写成 GFM，照 GFM 读的阅读器读成表格，应用自己读回时是一段文字（ADR-064 的读取器不把这样的两行读成表格；两列以上的、有表体的、格里不超过 1,000 个字的照样读成表格，审核第 3 轮更正：超过的是排版表格，R3-09；审核第 4 轮更正：格里的换行读回是文字 `<br>`，读回的格比原来长，R4-07）。正好在读取器界限上的文档，导出的文字应用读不回（R2-13）。
- 审核第 3 轮补：代码里有别的标记时断成几段，读回是几段代码；公式范围里的代码不写（R3-03）。setext 标题的 `|` 写成 `&#124;`；最后一行有代码或地址里的管道、只分成一格的二级标题写成一行（R3-02）。转义多的文字导出后记号变多，可能超过读取器的界限（R3-09）。紧凑列表里，引用、列表、表格后面的块照紧接文字算，可能写成本可紧凑的松散列表（R3-06：它们的最后一行是否段落不逐层去看）。
- 审核第 4 轮补：GFM 格里的换行在应用自己读回时是文字 `<br>`，格因此变长，可能超过排版表格的界限（R4-07）。只有一项、项里只有一个块的松散列表读回是紧凑列表（R4-06）。公式范围里、不是整个公式的标记不写（R4-05）。
- 审核第 5 轮补：写出的链接里带方括号的 TeX 只写文字，读回是文字（R5-01）。GFM 格里与别的文字在一起的行间公式读回另起一行（R5-03）。
- 审核第 8 轮补：判断表格照整格写出来的代码看（R8-01），公式的范围盖到格子首尾的空白时，公式照整格写：GFM 格里 `$` 写不成、只能写成 `$$…$$` 的公式（数字开头、末尾奇数个反斜杠，第 4 条）这时范围里的文字与 TeX 不同，`$$` 也不写，只写文字，它里面的代码也算写出来，压着首尾空白的，整张表写成 HTML（`2a ` 整格是代码、整格是公式：去掉首尾空白时是 GFM 的 `$$2a$$`）。HTML 表格也不是照原样留着格子：它照第 5 条 HTML 的规则写公式，`2a ` 写成 `$2a$`，代码与末尾的空格都不在（收口复核更正，C-02：原来说 HTML 表格照原样留着格子、不丢东西）；在不收 HTML 的阅读器里是文字。
- 收口复核补（C-01）：判断表格时整格与去掉首尾空白各写一遍格里的标记（标记只取一次、只移出回车换行一次），每段代码的范围仍在格里换行的位置中二分查找、不逐段重读文字（R2-10），读文字的字数随格的大小线性增长；标记的排序随格里标记的数目 n 是 n log n，换行位置的二分查找随写出的代码段数 k 与格里换行的个数 b 是 k log b，两遍各一次（修复单元第 1 轮更正，R1-02：原来说工作量线性增长；第 2 轮更正，R2-02：原来把二分查找也算在标记的数目上）；整格写出来的代码有换行、GFM 并不写那段代码时，表格照样写成 HTML。

**验收。**
- `tests/unit/test_content_export.py`：
  - 应用自己读得出的 Markdown 读回相同的块，覆盖：
    - 各个需要转义的字符、硬换行；
    - 代码片段、链接（地址里有括号）、删除线；
    - 各级标题；
    - 紧凑、松散、嵌套的列表，前后相接的同类列表，空的项，项里的代码块、引用、标题、分隔线；
    - 引用；
    - 围栏里有反引号的代码块；以换行结尾的代码块（单独的、列表项与引用里的）；
    - 三种分隔线；
    - 有管道的表格；
    - 审核第 1 轮补：紧挨链接的 `!`（段落、标题、单元格里）；格数不同的行；空白有意义的行内公式（段落与单元格里）；地址里的 `&`；以别的数起头的有序列表开头的项、三层没有文字的无序列表、紧凑列表里的表格；setext 标题。
  - 第 6 条的例外照写：没关上的围栏、相接的代码片段、读不成的删除线、会被读成链接的 TeX；没有标题开头的文档读回多一个一级标题，其余相同。
  - 按文字核对：
    - 标题何时写；排除与折叠；
    - 行首与行内的转义；
    - 围栏长度与语言；公式块；
    - 上下标、行内公式、交叉的标记；
    - 链接的协议与地址写法、链接里的链接；
    - 表格的跨格、表头、说明、管道与换行；
    - 图片的四种情形；
    - 列表的编号与轮换的标记；
    - 首尾空白；
    - 审核第 2 轮补：列表项与引用里有单独回车的代码；行首与行内起止相同、嵌套、首尾相接的删除；紧凑列表里引用后的表格、列表或表格后的表格、HTML 表格后的块、文字后的 setext 标题；退化的标记前后拼成的 `1.`、`23)`（段落、硬换行后、列表项里）；公式后的字母与数字、以数字开头与末尾反斜杠的 TeX；HTML 表格里的公式（跨格、TeX 里连续的空格、链接里）；范围相同的删除与链接（各自含代码）；代码块、公式块上的标记；判断表格时扫过的字符数随格的大小线性增长；31、32、33、1000 层的标记（Markdown 与 HTML 表格）；回车换行的标题与文档标题；读取器的块数与文字界限上、少一个的文档；接口用例的合同断言。
    - 审核第 3 轮补：行首的 `:`（紧凑列表里表头是 `:---:` 的表格、硬换行后的 `:-:` 与 `:-- | :--`）；setext 标题的管道（顶层、列表项、引用里，一级与二级，代码与地址里的管道写成一行，分成两格的照写）；代码在删除、上标、只写文字的链接、公式处断开，HTML 表格里也是，读回留着删除；以单独回车、回车换行、两个回车结尾的代码（单独的、列表项与引用里）；只写文字的图片在项的文字、GFM 表格、HTML 表格后面；没有文字的项开头的 setext 标题，标题、围栏、分隔线后不从 1 起的有序列表，引用后的有序列表；标记的起点、终点落在回车换行中间（段落、GFM 与 HTML 表格的格里，代码保留回车换行）；判断表格时从格的文字里读出的字符数；转义多的文字与 1,000、1,001 字的格读回。
    - 审核第 4 轮补：HTML 表格里没写出东西的两段代码合成一个元素（有换行的是一个 `pre`），写出的链接、删除照样分开；写成一行的标题里落在回车换行中间的标记（三级标题、写成一行的二级标题）；起止落在回车换行中间的代码仍是 GFM 表格，整个回车换行在代码里的不是；紧凑列表里写成一行的二级标题；与公式范围相同的链接、删除、上标（不同先后，HTML 表格里也是）与公式里面的链接；一项一个段落的松散列表、GFM 格里换行的读回（第 6 条的例外，1,000 字的格读回不是表格）；带许多别的键、被许多标记断开的代码标记；判断表格时数读取的计数器也数复制以后的读取与各种查找，并且至少数到检查本身读的一遍（审核第 5 轮更正，R5-04、R5-06：计数器数不到切片以后的读取与另用正则的查找，下限也证明不了数到检查本身读的一遍；HTML 表格只核对了公式与链接两种先后，见下一条）。
    - 审核第 5 轮补：写出的链接里带方括号的 TeX（两种先后，隔着删除；不认 `$` 的 CommonMark 读不出图片），链接外、只写文字的链接里照样写成 `$…$`；不写出的代码（与前面的代码重叠、在写成 `$…$` 的公式里、超过 32 层）不让表格写成 HTML，同样的代码写出来（单独的、在只写文字的公式里、少一层）照样让；GFM 格里照原样的行间公式（两个空白、制表符）读回不变，折叠过的、没有这种空白的写成 `$…$`，段落里的写成 `$…$`；判断表格的计数器：切片、拼接与复制的方法得到的副本照样计数，导出模块里的正则与经 `re` 编译、使用的正则都数给它的字符，整格文字只走一遍（审核第 6 轮更正，R6-03、R6-04：`NEWLINE` 在第一步换成的计数器只数位置参数，第二步没有再换，按关键字给它的文字与用它走一遍都数不到；复制方法回的列表、元组里的字符串不计数，见下一条）；1,000 字的格：导出的整行与读回的每个段落（文字、公式、顺序）；与公式范围相同的各组标记全部放进 HTML 表格逐个核对，公式里面的链接在 HTML 表格里也核对。
    - 审核第 6 轮补：起止落在格子末尾回车换行中间的代码、被公式盖住压着的空白的代码（格子首尾两边）仍是 GFM 表格，压着整个回车换行或空白的不是；GFM 格里 `$` 写不成、文字照原样的公式（数字开头、末尾一个或三个反斜杠、在链接里）写成 `$$…$$`，读回不变，文字折叠过的、格外的只写文字；判断表格的计数器：`NEWLINE` 与别的正则一样，按位置与按关键字给的文字都数，整格走一遍也算；复制方法回的列表、元组里的字符串照样计数（`encode` 回的字节不计）；计数器自己的对照：按关键字逐段查找、在 `splitlines`、`partition` 分出的副本里逐段查找都超过上限，用 `NEWLINE.finditer` 走一遍整格只算一遍。（审核第 7 轮更正，R7-01：正则回的列表、元组里的字符串与匹配给的文字当时没有计数，见下一条。）
    - 审核第 7 轮补：被公式、链接切开的代码由首尾那一段压着格子首尾的空白，表格写成 HTML；GFM 格里文字照原样、数字开头的公式，TeX 里有 `|`、反引号、`$`、HTML 或读成链接、图片的写法、换行的，`$$` 也写不成，只写文字（`|` 在 `$$` 里会断开格子）；末尾三个反斜杠的写成 `$$…$$`，读回不变；链接里只写文字的公式读回时空白折叠、链接终点前移（第 6 条的例外）；判断表格的计数器：正则回的列表、元组里的字符串与匹配给的文字（分组、`string`）照样计数；计数器自己的对照：在 `NEWLINE.split` 分出的行、匹配的分组里逐段查找都超过上限。
    - 审核第 8 轮补：公式只在一段代码中间、整段代码压着格子末尾的空格、开头的空格、末尾的回车换行时，表格写成 HTML，代码写全；公式盖到空白上的仍是 GFM；被链接切掉开头空白、被删除、上标切开的代码，HTML 格子照整格核对；GFM 格里 `$$` 写不成、包着普通链接写法的公式只写文字；判断表格的计数器：`groupdict` 回的字典里的字符串、`removeprefix` 与 `removesuffix` 等复制方法回的字符串照样计数，计数器自己的对照：按名字的分组、去掉后缀的复制逐段查找都超过上限。
    - 收口复核补：两段代码重叠、格子开头有空白，去掉空白以后写出来的代码有换行（换行、回车换行）时，表格写成 HTML，换行不丢；整格是代码、整格是公式的 `2a ` 写成 HTML 的 `$2a$`，`a  b ` 仍是 GFM 的 `$$a  b$$`；判断表格的计数器照旧只数到整格走一遍。修复单元第 1 轮补（R1-01）：整格写时与删除交叉的链接，去掉格子末尾的空白（回车换行、空格）以后包住带方括号的公式时，表格同样写成 HTML；TeX 没有方括号的对照仍是 GFM。修复单元第 2 轮补（R2-01）：只有整格写法写出跨行的代码时（整格写时与删除交叉的公式不写，去掉末尾的空白以后它在删除里、包住代码），表格同样写成 HTML，代码与换行（回车换行）写全；代码里不跨行的对照仍是 GFM。修复单元第 3 轮补（R3-01）：两种写法都写出代码、只有一种写出的代码跨行时，表格同样写成 HTML，两个方向各有换行、回车换行两例：整格写时两段代码重叠，只写出前一段被公式切剩的 `b`；去掉开头的空白以后两段都从同一处开始，写出长的那段，切剩的部分跨行；整格写时与删除交叉的公式不写、它的代码跨行，去掉末尾的空白以后公式在删除里，只写出它前面不跨行的一段。换行换成空格的对照仍是 GFM。
    - 审核第 1 轮补：回车；`!`；公式的 TeX 与只写文字的情形；代码在链接处断开、相接的代码片段；删除线的左右侧；32 层以上的标记；HTML 表格（跨格、`pre`、转义、链接的协议、代码在链接处断开、跨 1000 列 65534 行的一格只写一格）；每行照自己格数的 GFM 表格；图片的文字与 mailto；块里的块；setext 标题与标题的比较；没有文字的项开头的列表。
- `tests/security/test_content_api.py`（真实 PostgreSQL）：
  - `format=markdown` 回 200、`text/markdown; charset=utf-8`、不缓存，正文等于 `export.markdown(版本的文档)`，合同的 200 列有 `text/markdown`；会话与有 `resource:read` 的令牌一样，没有它的令牌 403；
  - 给了 `version_id` 时导出那个版本；
  - 404 的各种情形与 `format=ast` 相同；`format=Markdown` 是请求校验的 422；
  - 导出前后资源、版本、审计事件都不变。

变更测试：去掉上面每一条规则，都有测试失败。

**影响的文件。** `backend/app/content/export.py`（新）、`backend/app/api/content.py`、`tests/unit/test_content_export.py`（新）、`tests/security/test_content_api.py`、`docs/29_REVIEW_CHANGELOG.md`、`MANIFEST.json`。
