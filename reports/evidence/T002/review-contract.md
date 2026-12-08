# T002 合同 PR（ADR-044）的审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：改合同与存入管线）审核分支 `agent/t002-split-contract` 相对 `origin/agent/t053-adr-job-id`（ADR-043 的分支，本分支接在它之后）的改动。原始结果复制在 `reports/runtime/t002-contract/raw/`（开发虚拟机上，不入库）。

## 第 1 轮

受审 `6f9f7f9`。`raw/codex-review-20261208T003030Z-r1.DlLeDE/review.json`，SHA-256 `4ce8ad8b8745e4444d1453d71f3cc0c8e6c582150964c1873476ede39f7facaa`。高 2、中 5、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-01 | 高 | 无链接项没有保存拆出的备注 | 误报：没有链接的项是文字本身（docs/02 第 2.2 节，`pipeline` 的模块说明），整段文字就是它的内容（`resource_sources.raw_input`），备注照旧只有 `hints.note` | 写进 ADR-044 第 1 条、`pipeline` 的模块说明与 docs/31，补用例 `test_a_text_without_a_link_keeps_its_tags_in_it_and_gets_them_too`（`d0ef122`） |
| T002-02 | 高 | 部分项失败时，整段输入按成功项的路由发出 | 成立（合同层面） | ADR-044 第 3 条：每一项都建成或合并才排 `intent` 任务（`d0ef122`） |
| T002-03 | 中 | 参考实现把中文标点后的标签算进链接 | 成立 | 参考实现的链接查找按服务端的写法（大小写不论的 scheme、中文标点、链接前的括号、git@），加 4 条向量（`d0ef122`） |
| T002-04 | 中 | 排队的链接项每次轮询都扫描整段输入 | 成立；实测 2.4M 字符时多约 0.8 ms | 回执的标签改为资源的用户标签，资源建成前为 null，读状态不为标签读原始请求（`d0ef122`） |
| T002-05 | 中 | U+FEFF 隔开的标签留下空格，参考实现在只有标签时抛异常 | 成立，复现 | 两份实现都按命令栏的空白集合判断空片段、先定首尾再裁剪，加 3 条向量（`d0ef122`） |
| T002-06 | 中 | OpenAPI 的说明在 ` #标签` 处被 YAML 当成注释截断 | 成立，解析结果复现 | 说明加引号，重新生成 `openapi.json`（`d0ef122`） |
| T002-07 | 中 | 原输入里没有命令与类型提示 | 成立：网页端把斜杠命令从文字里拿掉、单独发送 | ADR-044 第 3 条：`step` 按 `Request.ingestion_id` 在同一快照读原请求的 `input_text`、`command`、`hints.type_hint`、`hints.subtype`（`d0ef122`） |

修复后：`pytest -W error tests/security/test_intent_tags_api.py tests/security/test_generated_content_api.py tests/security/test_ingestions_api.py tests/integration/test_identity.py tests/unit/test_intent.py tests/unit/test_links.py` 436 passed；`validation/test_reference.py` 121 passed；manifest、docs、reference 三档 PASS；ruff、mypy 通过。

## 第 2 轮

受审 `6fe8d42`。`raw/codex-review-20261208T004400Z-r2.GYbdcn/review.json`，SHA-256 `a4577200fc4a31195e515943f2e452fb4d89ce48632c19045fb2069f26e8f003`。高 2、中 5、低 0（与第 1 轮相同，没有减少）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R2-01 | 高 | 读整段原输入前要核对这次存入的全部资源 | 成立（ADR 的写法）：“请求点名的每一条资源都属于这次存入”放过只点名公开那一条的请求 | ADR-044 第 3 条改为：点名的资源恰好是这次存入建成或合并进的全部资源、且没有一项缺资源时才读，否则 `save_changed` 不发（`3cf7db5`） |
| T002-R2-02 | 高 | 把 `command` 发给模型违反 OpenAPI 的用途限制 | 成立：`IngestionRequest.command` 写明“只用于审计与统计”，与 `intent.schema.json` 要模型照抄 `command` 矛盾 | ADR-044 背景第 5 条与第 3 条：不读不发，发给模型的 `command` 总是 null；docs/11 同步（`3cf7db5`） |
| T002-R2-03 | 中 | 参考实现把第二条链接的片段认成标签 | 成立，复现：`finditer` 不从截短后的结尾接着找 | 参考实现从上一条链接实际的结尾接着找，加向量（`3cf7db5`） |
| T002-R2-04 | 中 | 参考实现把 Git 地址移出备注却不列入资源 | 成立 | 两份实现的 `resource_urls` 都按存入打开链接的样子（git@ 读作 https）规范化、去重（服务端 `intent.urls`）；向量的每一条都写出 `resource_urls`，加 git@ 两条的向量（`3cf7db5`） |
| T002-R2-05 | 中 | 圈号数字会被当成标签 | 成立：只有数字按写下的名称判断，`#①` 的键是 `1` | 两份实现改按键判断，ADR 写明；加 `#①`、`#²`、`#１２３` 的向量（`3cf7db5`） |
| T002-R2-06 | 中 | 超长候选在长度检查前就做 Unicode 规范化 | 成立（开销上限的问题；实测 200 万个 U+FDFA 约 1.4 秒） | 先看写下的长度再做键，ADR 写明；补用例 `test_no_key_is_made_of_a_run_longer_than_a_tag`（`3cf7db5`） |
| T002-R2-07 | 中 | 建议标签的语言要按存入者读 | 成立：`ai_output_locale` 在 `user_settings`（工作区与使用者两个键） | ADR-044 第 3 条：存入者的 `ai_output_locale`，没有时工作区的 `output_locale`，再没有时存入者的界面语言（`3cf7db5`） |

跟进意见（回执界面分片同步 `frontend/apps/web/src/ingest.ts` 的 `IngestionItem` 类型）：回执界面分片已经加上。

同轮另行补进 ADR-044 第 3 条：输入超过 4000 个字符不排 `intent` 任务；两次输出都不合格时任务以 `invalid_output` 失败；模型没有回应时重试。

修复后：`tests/unit/test_intent.py tests/security/test_intent_tags_api.py tests/unit/test_links.py` 216 passed；`validation/test_reference.py -k intent` 41 passed；manifest、docs、reference 三档 PASS；`gen_docs.py --check` 通过；ruff、mypy 通过。去掉“先看长度”或改回按名称判断数字，各有用例失败（手工变异，3 个用例失败）。

## 第 3 轮

受审 `2b68327`。`raw/codex-review-20261208T010147Z-r3.MYLaGm/review.json`，SHA-256 `e477f46bdef110a1b932baacdfe0caba94516162b17a2c1ee2d1fb5b27fca973`。高 2、中 3、低 0（7 → 5）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R3-01 | 高 | 入队条件放过长文里的 PEM 私钥 | 成立：长文只拦“短且强”，带 PEM 块的长文照常存入；长文里别的密钥根本不查 | ADR-044 第 3 条：只有 docs/32 的短输入、`detect_secret` 找不到任何信号（强、弱）才排，取代 4000 个字符的上限（`176ebdc`） |
| T002-R3-02 | 高 | 生成的内容随附的 `input_text` 里的标签没有存 | 成立：验收说输入里的 #标签全部保存，生成的内容的 `hints.tags` 已经存为用户标签 | 存入任务对它也拆标签（链接不拆项，备注仍是 `hints.note`），ADR 第 1 条写明；用例改为期望 `#随附`、`#清单` 存为用户标签（`176ebdc`） |
| T002-R3-03 | 中 | 服务端会给出模型无法合法照抄的 `resource_urls` | 成立，复现：`\|https://example.org\|` 得到 `https://example.org\|/` | `intent.urls` 只列 `links.absolute_uri` 认可的；参考实现同样检查；加向量（`176ebdc`） |
| T002-R3-04 | 中 | 参考实现把国际化网址规范化成另一个域名 | 成立，复现：`faß` 得到 `fass` | 参考实现按服务端打开链接（UTS #46 非过渡、UTF-8 百分号编码），`idna` 固定在 `validation/requirements.txt`；加向量（`176ebdc`） |
| T002-R3-05 | 中 | 任务的结果表示不了每次调用的校验结果 | 成立：先坏后好时两次运行都是成功 | ADR-044 第 3 条：每次调用的校验结果记在那次的 `ai_runs.result.output_valid`（`176ebdc`；实现归 `intent` 任务分片） |

修复后：`tests/unit/test_intent.py tests/security/test_intent_tags_api.py tests/security/test_generated_content_api.py tests/unit/test_links.py` 256 passed；`validation/test_reference.py` 127 passed；manifest、docs、reference 三档 PASS；`gen_docs.py --check` 通过；ruff、mypy 通过。

## 第 4 轮

受审 `6a1e3d6`。`raw/codex-review-20261208T011307Z-r4.286tZX/review.json`，SHA-256 `8e0adfc4c07125d1d8a70385e6e55df1972b5ef3a6efe8d253bd9b5ca15130a8`。高 1、中 4、低 0（7 → 5 → 5）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R4-01 | 高 | 签名下载链接会通过模型外发的检查 | 成立：`detect_secret` 不把 `sig=` 当信号，`intent.urls` 保留签名查询 | ADR-044 第 3 条：带用户信息、或查询与片段里有签名字段或密钥类字段的链接，整次存入不排 `intent` 任务（`0c3df1c`；实现归 `intent` 任务分片） |
| T002-R4-02 | 中 | 短输入的判定不限制原文长度 | 成立：短输入不算空行与两端空白，一万个换行仍是短输入 | ADR-044 第 3 条：原文照写下的样子也不超过 300 个字符（`0c3df1c`） |
| T002-R4-03 | 中 | 参考实现把括号里链接的片段认成标签 | 成立，复现：`a(b)` 在第一个右括号截断 | 参考实现按服务端，链接前的括号由第一个不是链接自己打开的右括号闭合；加向量（`0c3df1c`） |
| T002-R4-04 | 中 | 通过校验的建议标签可能存不下 | 成立：同键两个置信度只能存一条；含 U+0000 的名称数据库存不下 | ADR-044 第 3 条：名称有控制字符、代理码位或键为空的，整份输出不合格；同键只取第一个（`0c3df1c`） |
| T002-R4-05 | 中 | 单独的回车会留在备注开头 | 成立，复现：`_after_link` 只认 LF 与 CR LF | 两份实现的“一个换行”改为 `str.splitlines` 认的任何一个（`links.BREAKS`），CR LF 算一个；加两条向量（`0c3df1c`） |

跟进意见（`IngestionItem.tags` 的客户端类型）：回执界面分片里已有，`a1239e5` 改写了它的说明。

修复后：`tests/unit/test_intent.py tests/unit/test_links.py tests/security/test_intent_tags_api.py tests/security/test_ingestions_api.py tests/integration/test_identity.py` 408 passed；`validation/test_reference.py` 130 passed；manifest、docs、reference 三档 PASS；`gen_docs.py --check` 通过；ruff、mypy 通过。

## 第 5 轮

受审 `be30292`。`raw/codex-review-20261208T012341Z-r5.O5raMx/review.json`，SHA-256 `f465587b03100e68ea4480348037dcb7bae9a7a1d1b66c6d8415006b84428902`。高 1、中 4、低 0（5 → 5 → 5）。高、中级意见连续三轮没有减少，按停审规则这是最后一轮：修复以后只对修复的差异做一次收口复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R5-01 | 高 | 凭据写在路径里的机器人回调地址仍会交给云端模型 | 成立：`hooks.slack.com/services/…` 没有用户信息、查询与片段，`detect_secret` 没有信号 | ADR-044 第 3 条：docs/33 的提醒通道列的那几家机器人回调地址（按主机与路径前缀）也算带凭据的链接，整次存入不排 `intent` 任务；别的路径带凭据的链接认不出，记为已知边界（`053c281`；实现归 `intent` 任务分片） |
| T002-R5-02 | 中 | `#❶` 会从备注移成用户标签 | 成立，复现：❶ 经 NFKC 不变，`isdecimal()` 为假 | 两份实现改为 `str.isdigit()`；加向量（`053c281`） |
| T002-R5-03 | 中 | 参考实现把主机里的“。”当成链接的结尾 | 成立，复现：`https://例子。测试/x` 只认出 `https://例子` | 参考实现按服务端的 `links.HOST_GOES_ON`：主机里的“。”后面还有标签、再接路径、查询、片段或端口时算进链接；加向量（`053c281`） |
| T002-R5-04 | 中 | 参考实现把主机里转义的斜杠解成路径 | 成立，复现：`https://docs.example%2Farchive/item` 打开成 `https://docs.example/archive/item` | 参考实现按服务端 `links._host`：解码、映射后有分隔符的主机原样不动；加向量（`053c281`） |
| T002-R5-05 | 中 | OpenAPI 认可没有资源却带标签的回执项 | 成立，复现：`status=queued`、`resource_id=null`、`tags=["已存"]` 通过校验 | `IngestionItem` 加 `if`/`then`（`resource_id` 为 null 时 `tags` 为 null），`contracts/examples.json` 加正例与反例，服务端的回应模型同样校验（`053c281`） |

跟进意见：
- R002 的需求追踪只关联 `createIngestion`、没有向量：已补上 `getIngestion` 与 `intent_split.json`（`053c281`），`docs/24` 重新生成。
- T049 接入 `link_extract` 时要保留 `link_file.json` 的逐行备注，两种输入模式在文档里分开写：转给 T049，本 PR 不改。

修复后：`tests/unit/test_intent.py tests/unit/test_links.py tests/contract tests/security/test_generated_content_api.py tests/security/test_intent_tags_api.py tests/security/test_ingestions_api.py` 491 passed；`validation/test_reference.py validation/test_contracts.py` 319 passed；manifest、docs、reference 三档 PASS；`gen_docs.py --check` 通过；ruff、mypy 通过。

## 收口复核

只审第 5 轮之后的修复（`be30292..a6d8cb0`）。`raw/codex-review-20261208T013617Z-rclosing.fyeRAc/review.json`，SHA-256 `da44536b42bafe5633f5cbaa2fc07952e6a04ab33a580190bdda248c4631dbf0`。高 1、中 1、低 0，没有通过。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-C1-01 | 高 | 带 DNS 根点的回调主机会漏过凭据检查 | 成立：`links.openable` 保留 `hooks.slack.com.` 的末尾点 | ADR-044 第 3 条：回调地址的主机去掉末尾的点再比；有点、没点成对的用例归 `intent` 任务分片（`e98ae0b`） |
| T002-C1-02 | 中 | 参考实现丢掉带中文路径的 IPv6 链接 | 成立，复现：`https://[2001:db8::1]/文档` 的 `resource_urls` 为空，是第 5 轮的分隔符检查把 `[2001` 当成主机 | 参考实现按服务端单独处理方括号里的 IPv6 字面量（转小写、端口照留、路径照样编码）；加向量（`e98ae0b`） |

修复后：`validation/test_reference.py validation/test_contracts.py` 320 passed；`tests/unit/test_intent.py tests/unit/test_links.py` 219 passed；manifest、docs、reference 三档 PASS；`gen_docs.py --check` 通过。

## 收口复核的复核

只审上面的修复（`a6d8cb0..e98ae0b`）。`raw/codex-review-20261208T014254Z-rclosing.bH4Pqg/review.json`，SHA-256 `7c4ee7018df68a45d16b6ba2866ef92c200e8fd8450522304ef072a2cd497952`。高 0、中 0、低 0：**收口复核通过**，受审 `e98ae0b`。之后只有这份记录与合并 main 的提交。

## 审核之后：CI 发现的计时用例

#105（叠在本分支上）的 CI 里，`tests/unit/test_intent.py::test_a_long_text_splits_in_linear_time` 的 10 万条链接一例用了 3.63 秒，超过写死的 3 秒（本机 1.39 秒；#104 自己的 CI 那次没超）。用例名说的是“线性时间”，按秒数断言取决于机器快慢。改成同一台机器上的比例：四倍长的文字用时少于八倍（线性约四倍，平方时间是十六倍），长的那段与原来一样长，各测几次取最快的一次。本机四例的比例是 3.99 到 4.13；把 `intent.split` 换成每读 250 个字符就复制一遍已读部分（平方时间）时，比例 8.54，用例失败，原来的 3 秒断言那次反而通过（0.75 秒）。只改测试，不改实现。
