# 收藏处理流水线、状态机与异常恢复

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 快路径与慢路径

快速路径：认证 → 配额 → 接收/哈希 → 原输入+ingestion/items/jobs 事务 → 202。慢路径：INTENT → FETCH → EXTRACT → CLEAN → STRUCTURE → PERSIST → DISCOVER → ENRICH → INDEX。阶段不是都串行：规则索引可早于 AI，GitHub 元数据/embedding 可独立补齐。

对于上传文件，FETCH 指向已保存 artifact；对于扩展 DOM，优先使用显式捕获 artifact；对于单 GitHub URL，直接走仓库 metadata adapter，不先爬仓库页面。所有入口最终写同一领域模型。

## 2. 三个状态机

**任务 Job**：queued → running → succeeded；暂时错误 → retry_wait → running；重试耗尽 → failed；需要用户授权/补充 → blocked；用户取消 → cancelled。租约到期的 running 可回到 retry_wait，但 attempt 不归零。

**入库 Item**：queued/processing/succeeded/duplicate/needs_action/failed/cancelled。duplicate 必须返回已有 resource_id 与新增来源关系结果，而不把它作为失败。

**资源**：queued/processing/ready/partial/needs_action/failed。正文可用、AI 未配置或图片部分缺失可为 partial；仅 URL 而受限正文需要补抓为 needs_action。ready 的含义是该资源类型要求的基础产物可用，不表示所有 AI 增强必然成功。

Ingestion 汇总：accepted/processing/completed/partial/failed/cancelled，由 items 实际状态计算。完成数、重复数、失败数、待操作数相加必须等于总项数，不能用模型估计。

## 3. 持久化任务规则

job dedupe_key = stage + item_id + input_hash + pipeline_version。默认租约 90s，心跳 20s；领取时生成随机 lease_token，写回必须同 token 且未过期。任务最长允许时间因类型设定，超过后杀掉自己的子进程并记录。

网络超时分 connect/read/total；HTTP 暂时错误最多 3 次，指数退避+抖动，尊重 Retry-After。403/401/验证码不无限重试。模型输出格式不合法时最多请模型重出一次，仍不合法就整体丢弃，不做宽松解析；可能已经计费的超时记录为 cost_unknown，在配额中保守预留。

## 4. 产物与幂等

每阶段先检查同版本产物指纹，有有效产物则复用。抓取原文、清洗正文和 AI 派生分别有 cache key，修改标签不触发重新下载原图。已保存 artifact 不被重试覆盖；重抓新内容创建新 artifact/version。

原文内容变化：保留旧 current_version，构建新版本，经保真验证+索引准备后原子激活；用户锁定正文时自动版本仅进入候选。取消任务后迟到结果不能激活任何版本，fencing+取消状态双重校验。

## 5. 入口配额

单批顶级链接 ≤ 200，单请求文本 ≤ 2 MiB，单文件 ≤ 25 MiB，20 文件/批，批文件合计 ≤ 100 MiB。抓取单 HTML 解压后 ≤ 10 MiB，单图 ≤ 10 MiB，每资源图片总额 ≤ 50 MiB，重定向 ≤ 5，嵌套文档解压比限制和总展开字节限制并用。

自动发现不递归；每源最多 200 个候选，默认只丰富前 20 个新增仓库。明确批准超限批次时分批排队，不暗中提高全局上限。

## 6. 失败 UX

| 内部错误 | 用户提示 | 下一步 |
|---|---|---|
| FETCH_BLOCKED | 链接已保存，暂时无法读取正文 | 打开页面后用扩展收藏/上传 |
| PARTIAL_MEDIA | 正文已保存，部分图片不可用 | 重试图片/保留占位 |
| CONTENT_REVIEW_REQUIRED | 已保留原文件，排版需检查 | 对比原文/使用基础排版 |
| AI_UNAVAILABLE | 已收藏，智能整理稍后可重试 | 手动重试/设置模型 |
| QUOTA_EXCEEDED | 已保存原输入，处理达到限额 | 查看配额/批准下一批 |
| EMBEDDING_UNAVAILABLE | 关键词搜索可用，语义搜索暂不可用 | 重建索引/更换 profile |

所有任务的错误详情可展开给技术用户，默认只显示可操作中文。内部 stack trace、认证令牌和抓取响应敏感信息不返回 UI。

<!-- 2.0 增补 -->

## 2.0 增补

### 链接分类

存入的链接先过 `classify_url`（向量：`contracts/vectors/url_kind.json`）：代码仓库 → project；视频站的视频页 → website（video）；其余按 `options.fetch_content` 决定是抓取成 article 还是只存为 website（bookmark）。

**正文过短降为网址。** 抓取并清洗后正文少于 500 个字符时，按网址（website，bookmark）保存，不当文章。这个阈值与 Mozilla Readability 的默认值 charThreshold=500 一致（[S12](30_SOURCES.md#s12)）。

**非 GitHub 的代码托管。** gitee、gitlab 的仓库链接按开源项目（project）保存，元数据取页面标题与简介，没有星标、趋势，不参加排行。V1 只有 GitHub 有接口元数据。

**视频只存元数据**（决定 D09）：链接、标题、简介。管线里没有下载视频文件、抽取音轨、转写的步骤，也不得添加。

### 发现与收藏分离

（决定 D22）文章里提到的项目默认进入发现库。`options.discovery_policy`：`suggest`（默认，进发现库）、`save`（全部收藏，`/开源` 命令使用）、`none`（不提取）。

### 新增阶段

| 阶段 | 位置 | 说明 |
|---|---|---|
| 代码块归一化 | 抓取之后、正文抽取之前 | 见 [代码块保真](36_CODE_BLOCK_FIDELITY.md) |
| 链接清单展开 | 存入请求进入管线时 | `options.link_extract` 不为 none 时，把文本与文本附件按 `parse_link_file` 拆成多项 |
| 图片处理 | 类型为 image 时 | 重编码、去元数据、限尺寸 → 本机文字识别 → 识别文字进入检索分块 |
| 规则 | 分类之后 | 按优先级应用使用者的自动规则；动作限于合同枚举 |

### 订阅源

worker 定时抓取使用者添加的 RSS 与 Atom 源（条件请求、退避），新条目按该源的 `target_state` 进入发现库或直接收藏，`source_kind=feed`。抓取走同一个出口与地址校验。

### 用量

每次抓取、每页文字识别、每个嵌入块在同一事务里累加到 `usage_counters`；超出配额时该项标为需要处理并说明原因。
