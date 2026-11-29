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
| D06 | 自动识别规则 | 不带命令时按固定规则识别模式：命中自动加密规则为加密；带文件、图片或链接为存入；单行且以问号结尾为提问；多行或超过 120 个字符为存入；其余短文本为搜索。规则是确定性的，不调用模型。 | `docs/31_COMMAND_BAR.md` |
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
| D25 | 自主开发边界 | 开发由 AI 编程代理在专用虚拟机内以全自动模式执行。虚拟机内不放生产凭据与真实私人数据；代理只能推送到工作分支；合并与部署由人完成；里程碑检查点由 .ai/checkpoints.json 控制。 | `docs/40_AUTONOMOUS_DEV_VM.md`、`goal.md`、`AGENTS.md` |
| D26 | 管理后台范围 | V1 管理后台包含：总览、用户与邀请、工作区与用量配额、任务队列、模型与连接器、审计日志、系统设置。管理员只能看到运行元数据，看不到任何工作区的正文、备注与保险箱内容。 | `docs/38_ADMIN_CONSOLE.md` |
| D27 | 提醒通知通道 | 提醒通过应用内通知、邮件、用户配置的 webhook（机器人回调地址）发送。浏览器推送为可选增强，不作为 V1 验收条件。 | `docs/33_REMINDERS_READ_LATER.md` |
| D28 | 范围冻结 | V1 范围以 contracts/requirements.json 中 release=V1 的条目为准。开发中发现的新想法记入 tasks/IDEAS.md，不得直接实现。 | `goal.md` |
<!-- END:decisions -->

以后新增决定：在本文件追加一条 ADR（背景、选项、决定、代价、迁移方式、测试、影响的文件），再改合同。28 条锁定决定的修改需要人批准。
