# 核心算法、伪代码与边界

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## A01 — 自然语言收藏意图

先用确定性的规则处理，与决定 D06 的模式识别一样不调用模型：提取 Markdown/HTML/纯文本里实际出现的 href 作为 `resource_urls`，解析显式 #标签作为 `explicit_tags`，`raw_input`、`command`、`type_hint`、`subtype` 也由规则给出（发给模型时 `command` 是 null：OpenAPI 的 `IngestionRequest.command` 只用于审计与统计，ADR-044 第 3 条）；链接与 #标签之外的文字按写下的样子作为 `user_note`。#标签怎么认、备注两端的空白怎么去，按 ADR-044 第 1 条（向量 `contracts/vectors/intent_split.json`，服务端 `backend/app/intent.py` 与参考实现逐条通过）。模型（`prompts/intent.md`）不得改动这些字段，只补两样：`suggested_tags`（带置信度与原输入里的依据位置 evidence_start、evidence_end），以及 `scope`（备注针对全部、单条还是分不清；分不清时 `needs_confirmation=true`）。输出必须符合 `contracts/intent.schema.json`。模型不能增加链接，不能凭名字编 GitHub 地址。

优先级：结构化 hints → 显式字段/标签 → 原备注 → AI 建议。歧义时不弹必填表：保留备注、添加可撤销建议；影响批量收藏/付费/删除时转 needs_action。算法评测同时计精确标签保存率、误识别率、遗漏原备注率。

## A02 — URL 规范化

通用 URL：只接受 http/https；解析并限制长度；域名小写/IDNA；拒绝用户名密码、控制字符和危险端口；去明确允许移除的追踪键（utm_*、fbclid、gclid）；保留未知查询参数及原顺序，避免误合并业务页。路径大小写不变；不任意折叠尾斜杠或强转 HTTP→HTTPS。fragment 默认保留为来源定位，只有已验证同一文章的规则允许作为 alias 合并。

公众号关键参数 `__biz/mid/idx/sn` 必须保留。未知参数不能“一概去参数”。GitHub：严格 host=github.com，取 owner/repo 两段，去 .git，仓库身份暂按大小写不敏感 URL 建候选；issue/blob/tree/readme 锚点保留为 evidence_href。github.com/user、topics、orgs、collections 等保留路径不是仓库。

**身份规范化和网络安全校验不同**：即使是合法 URL，抓取前还要 DNS/IP/重定向/连接层验证。

## A03 — 去重与合并

```
规范 URL 命中 alias → 复用资源 + 新增收藏来源
未命中 → 创建候选 + 请求外部元数据
GitHub repository_id 命中 → 合并候选身份 + URL aliases
文件 sha256 相同 → 同工作区复用对象/文档候选
内容相似但 hash 不同 → 提示可能重复，不自动删正文
```

同 repository_id 重命名/转移更新 full_name 与 aliases；同名称新建仓库但 ID 不同是不同身份。文章与 AI 改写即使相似也分别保留，由 derived_from 关联。跨工作区禁止通过哈希命中暴露“别人也上传过”。

## A04 — GitHub 链接提取

Markdown 解析树链接、HTML anchor、纯文本 URL 合并；过滤代码示例里明确标为占位的 example/foo 等候选并保留理由。URL 指向具体 issue/blob 时归一到 repo 并保留定位。链接列表 badge 图片/赞助链接不当项目。没有实际 href 的项目名称只是 mention，不自动编仓库。

项目确认主要依赖 GitHub API，不让 LLM判断“链接一定有效”。401/403/404 可能涉及权限或改名，保留候选状态与原因，不立即删除历史项目。[S07](30_SOURCES.md#s07)

非 GitHub 的代码托管（gitee、gitlab）链接也按开源项目保存，但元数据只取页面标题与简介，没有星标、趋势，不参加排行；V1 只有 GitHub 有接口元数据。普通网页抓取并清洗后正文少于 500 个字符时（与 Mozilla Readability 的默认阈值 charThreshold=500 一致），按网址（website，bookmark）保存，不当文章。见 [存入管线](09_INGESTION_PIPELINE.md) 的 2.0 增补。

## A05 — 分块

按 heading/list/code/table 的语义边界分块，目标 500–800 tokens、最大 1,200、重叠约 80（可配置）。代码/表格优先完整；超过上限按行/行组切分并保留 parent_block_id、行范围/表头，不能截半个代码 token。中文通过模型 tokenizer 计数，不用“一个中文字=一个词”的粗略比例当硬限制。

每块含 resource_id、version_id、block_ids、heading_path、parent_block_id（被切开的代码或表格所属的原块）、spans（每个块内的字符区间，代码块另带行范围）、chunker_version（分块器、tokenizer、词法分词 pipeline 的复合版本），对应 `search_chunks` 的同名列。清洗/分块版本变化需要重建索引；引用仍指向不可变正文版本。

## A06 — 混合召回与重排

先权限过滤+显式筛选。精确名字/URL 命中优先；词法 Top100 + 向量 Top100 用 Reciprocal Rank Fusion 融合：`RRF(d)=Σ 1/(60+rank_i(d))`。常数 60 是本项目初始超参数，要用评测集调整，不是天然最优值。按 resource 聚合避免一个长文霸占前十；每资源最多 3 个证据块。

用户备注、显式标签、主动收藏可小幅加权；不让 Stars 或共现数压过明显文本相关性。可选 reranker 超时后回退 RRF。分数是排序量，不能显示为“97% 相关概率”。中文技术词典和评测详见检索文档。

## A07 — 推荐与适配

以用户显式偏好、历史收藏、独立来源、项目近期事实产生候选，输出“理由、证据、限制、更新时间”。不得从“README 写支持 Linux”推论“已在你的 Kubuntu 运行成功”。许可证不能凭 LLM 判定商用无风险；缺许可证显示未知。健康度独立维度：archived、push/release recency、文档完整度、未知项，不汇成一个装作客观的五星分。

资源文章里的项目共现按独立源去重；derived_from 的 AI 文章不能重复增加热度。初期推荐规则优先，个性化 embedding 后置。不上全网主动抓取，不以付费调用无限找新项目。

## A08 — Stars 排名与趋势

按 `stars DESC NULLS LAST, resource_id ASC` 稳定排序，保留 12,345 的真实数；UI 12.3k 仅格式。排名计算限定当前筛选集合，不把数据库 ID 当排名。

30 天变化只有时间窗覆盖时算：取距离目标起点可接受误差内（如 24h）的真实快照，标明实际时间跨度。缺历史显示“数据积累中”，不从当前 stargazer 列表猜过去净 Stars，也不把 fork/watch 当 stars。

## A09 — 保真与安全

AI 结构操作以块白名单应用，冻结节点哈希一致；未知块引用、重复移除、正文替换全部拒绝。SSRF 测试包括私网、IPv6、DNS rebinding、重定向、恶意图片 URL；本包参考代码只覆盖无网络地址策略，不代表实现了真实连接层防护。[S15](30_SOURCES.md#s15)


## A10 — 审核补充的保守默认

去重用URL和真正抓取的URL分开：抓取基于用户原URL经安全校验，不用清洗后的identity URL重写签名请求。含sig/signature/X-Amz-Signature/X-Goog-Signature/公众号sn等签名线索时，默认保持整条query字节与顺序。规范化默认保留fragment，避免SPA的`#/a`和`#/b`错误合并；普通文章锚点合并仅在已确认同正文的域名规则中执行。

URL长度上限和允许端口是fetcher合同，本包canonical_url纯函数不代替它们。HTTP 2MiB是请求字节限制，Schema的maxLength是字符上限，两者分别校验，不能按中文字符数推算网络字节。

<!-- 2.0 增补 -->

## 2.0 增补：确定性规则一览

以下规则都有可执行的参考实现（`validation/reference_v2.py`）与人工编写的向量。前端与后端的正式实现以向量为验收标准。

| 规则 | 说明文档 | 向量 |
|---|---|---|
| 命令匹配与解析 | [命令栏](31_COMMAND_BAR.md) | `command_match.json` |
| 模式自动识别 | [命令栏](31_COMMAND_BAR.md) | `mode_detect.json` |
| 敏感内容检测、标签生成、边输边搜防护 | [保险箱与加密](32_VAULT_ENCRYPTION.md) | `secret_detect.json` |
| 提醒时间解析 | [待看与提醒](33_REMINDERS_READ_LATER.md) | `reminder_parse.json` |
| 链接清单解析 | [导入与命令行](35_IMPORT_CLI.md) | `link_file.json` |
| 链接分类 | [存入管线](09_INGESTION_PIPELINE.md) | `url_kind.json` |
| 代码块归一化 | [代码块保真](36_CODE_BLOCK_FIDELITY.md) | `code_block.json` |
| Obsidian 笔记解析 | [导入与命令行](35_IMPORT_CLI.md) | `obsidian.json` |
| 保险箱信封 | [保险箱与加密](32_VAULT_ENCRYPTION.md) | `vault_envelope.json` |

向量是人工写的规格，不是由参考实现倒推出来的（密码学向量除外，它由参考实现生成并注明）。发现向量与期望的产品行为不符时，走 `goal.md` 的改合同流程，不要在实现里悄悄绕开。
