# 中文检索、知识问答与推荐

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 查询解释

保留 query_original、query_rewrite、explicit_filters、inferred_filters。明确输入“最近三个月收藏”按收藏时间过滤，用 `SearchFilters` 的 created_after、created_before，不解释成文章发布日期；“最近更新的项目”使用明确区分的 GitHub 推送/发布/本系统采样字段。时间基于用户时区计算，再转换 UTC 查询。

短名称/URL 不调用 LLM 重写；复杂自然语言最多一次解释。UI 用 chip 展示推断条件，用户可一键撤销；“找不到”时先说明筛选范围，不自动扩大到未授权库或互联网。

## 2. 中文与代码混合

词法 token 保留 `pgvector`、`C++`、`C#`、`node.js`、`AGENTS.md`、仓库 owner/repo、版本号；中文分词加领域词典如“向量检索/上下文管理/内存占用”。查询和正文使用同一分词 pipeline_version（记在 `search_chunks.chunker_version` 这个复合版本里）；trigram 负责错字/子串兜底，不伪称单靠它解决所有中文语义。

title、用户标签、用户备注、heading 权重高于正文；AI 标签较低，防止 AI 错标签支配搜索。冷启动不需要用户训练兴趣模型。

## 3. 搜索流程

权限过滤 → 精确查询 → FTS/向量并行 → 去重/资源聚合 → RRF → 可选 rerank → 证据选择 → 可选回答。回答的状态是 answered、no_evidence 或 vault_only，后两种不带引用，不硬凑出处。候选、缓存、reranker 与 answer 的输入均必须经过相同权限过滤。ai_policy=disabled 的内容（含全部密文）在任何情况下都不进入回答的上下文，只出现在结果列表里。`SearchRequest.answer_sources` 取 `all`（默认）或 `remote_allowed_only`（只用公开内容（remote_allowed）回答）。连接器离线、而回答需要 local_only 内容时，先返回检索结果，answer 为 null，degraded_reasons 带 `connector_offline`；界面提示并给出“只用公开内容回答”（界面文案；公开内容指 ai_policy=remote_allowed 的内容），用 `answer_sources=remote_allowed_only` 重问。查询超时只降级慢分支，不让一个 provider 挂掉整个列表。

库状态默认 saved；discovered/archived 由用户显式开启。deleted 永不召回。排序“星标数”只对 project 有效，其他类型禁用或明确放末尾。相关性排序和排行视图是两个不同用户任务。

## 4. 可验证回答

AnswerContext 仅含实际命中、经权限过滤的 resource/version/block；把原始内容放不可信数据区。每段事实性回答绑定 citation，服务端校验 quote 与版本实际文本一致；模型给出不存在 block_id 或伪造引用则丢弃该回答，回退原始结果。

引用包含原 URL、收藏时间、内容版本、AI 来源标记。对冲突资料并列展示日期和说法；不给模型增加“最新”权威性。零命中回复“当前范围没有找到足够证据”，不编项目名、Stars 或当时收藏时间。

## 5. 推荐和适配

项目详情显示：“可能适合 Ubuntu 的终端自动化用途；依据 README 某段；未在你的机器验证；依赖/许可证未知项”。已验证适配必须来自用户记录或明确测试环境报告。相似项目推荐基于主题、语言、用途和独立来源，不仅 Stars。

用户可关推荐、忽略项目、撤销兴趣推断；模型不根据敏感内容建立隐含画像。推荐列表不占首页主要空间，不弹无关通知。

## 6. 检索评测

测试集含命名项目、中文长问句、记不清项目名、代码符号、标签/备注意图、时间过滤、文章→项目反查、低相关负例、跨工作区诱导、同源 AI 衍生内容。标注者先确定真实正确资源，避免用被测 LLM 自己出标准答案。

至少 100 条去标识真实/人工查询做发布评测，20% 固定保留集；报告 Recall@10、nDCG@10、MRR、无答案准确率、引用正确率、p50/p95、模型成本。各项门槛见 [评测数据](19_EVALUATION_DATA.md) 第 4.1 节。样本量不足或只跑合成样本必须如实标注。

## 7. 反复索引与缓存

索引游标记录版本；重复任务 upsert 不重复 chunk。资源删除/权限变化主动失效缓存；缓存键包含 workspace、scope hash、过滤条件、索引版本、模型 profile。cached answer 不能跨令牌权限复用。向量构建期间关键词搜索持续可用。

<!-- 2.0 增补 -->

## 2.0 增补

**嵌入**（决定 D15）在云主机本机完成，1024 维，一个工作区同一时刻一个生效配置。连接器是否在线不影响检索。更换嵌入模型：建新配置（building）→ 后台重算全部块 → 切换为 active → 旧配置退役；切换前检索一直用旧配置。

**范围**：`SearchRequest.scope=urls` 时只在原始链接、标题、域名、备注里匹配，不做语义召回（`/网址` 命令）。

**双语**：分词与跨语言检索见 [中英文双语](37_I18N.md)。

**密文**：类型为 secret 的资源不分块、不嵌入；只按标题（即标签）与使用者加的标签做关键词匹配；结果的 snippet 为空；问答不引用。

**关联回忆**：`listRelatedResources` 综合语义相近、同标签、同来源、同域名、被提及五种信号，每条结果写明原因。出现在阅读器侧栏与存入回执里。

**每周回顾**：`getWeeklyReview` 返回本周统计、未看的待看、重新浮现的旧收藏；一段话的小结由模型生成，没有模型时为空，其余照常。

**隐私**：问答检索到 local_only 的片段时，整个回答改由私有生成模型完成，见 [模型与提示词](12_AI_PROVIDERS_PROMPTS.md)。
