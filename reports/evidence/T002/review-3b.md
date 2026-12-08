# T002 第 3b 片（intent 任务）的审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：模型外发与存入）审核分支 `agent/t002-intent-job` 相对 `agent/t002-generate-save`（第 3a 片，本分支接在它之后）的改动：存入任务按 ADR-044 第 3 条排 `intent` 任务，任务经 `generate.step` 请模型补充标签，严格校验输出，存为 AI 标签，记 `ai_runs.result.output_valid`。原始结果复制在 `reports/runtime/t002-job/raw/`（开发虚拟机上，不入库）。

本片的手写代码约 340 行、测试约 345 行，合计超过 400 行的建议上限：入队条件、提示词、输出校验与存标签是一条路径，拆开以后哪一半都验不了验收，所以作为一个 PR。

## 第 1 轮

受审 `4d7e308`。`raw/codex-review-20261208T015520Z-r1.Q0ox2a/review.json`，SHA-256 `8aed46cf23d94d103605e048036a703e9006ad1f5013b260cee1f6a3a48a8cff`。高 2、中 4、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R1-01 | 高 | 凭据检查漏掉 Markdown 链接显示文字里的 URL | 成立：`[https://hooks.slack.com/services/T/B/X](https://example.com)` 只有目标进入 `link_spans`，`_askable` 返回 True | `_askable` 另外按写下的样子读出每个 http(s) URL（到第一个链接不会含有的字符为止），与 `link_spans` 的一起查；参数化用例加显示文字是机器人回调、签名地址的两条与一条对照 |
| T002-R1-02 | 高 | 置信度按 float 解析会放过越界值、丢精度；严格的 int 拒绝写成 4.0 的位置 | 成立：`1.0000000000000001` 读成 1.0 通过；JSON Schema 2020-12 的 integer 包括 4.0 | 回应的数字按写下的样子读（小数为精确的 `Decimal`），置信度是 `Decimal`、原样存进 `numeric`，`numeric` 存不下的（小数点后超过 16383 位）不收；位置是 JSON 整数，没有小数部分的数（4.0、6e0）读成 int，太大的不转换、直接不收；NaN 与 Infinity 读成 float，不是 `Decimal`，不收。用例逐条核对 13 种写法，另有一条核对数据库里原样存下 30 位小数 |
| T002-R1-03 | 中 | 租约回收会重新计不合格输出的补问次数 | 成立：`range(TRIES)` 每次进入 `run` 从零开始 | 任务开始时数这个任务已记下 `output_valid=false` 的运行（同一用途），只再问剩下的次数；没有剩下的就以 `invalid_output` 失败。`intent` 任务不能由使用者重试（`retryJob` 只收存入任务），所以不用区分重试。用例预先记下 1 条、2 条不合格的运行（外加一条合格的、一条别的用途的不算），模型只被问 1 次、0 次 |
| T002-R1-04 | 中 | 并发合并时同一资源可以同时有同键的用户标签与 AI 标签 | 成立：两边的 `NOT EXISTS` 互相看不到未提交的行，主键含 `assignment_source` | `_store` 存之前按编号锁住这次存入的资源（`FOR UPDATE`，与 `_merge` 锁同一行）；`_tag` 同样锁住资源，写使用者的标签时删掉同键的 AI 标签。用例：任务正要存时另一个事务锁住资源、写使用者的同键标签，任务的写入等它提交后不存那个键；AI 标签先存、再存入同一链接带同键 #标签，AI 标签换成使用者的 |
| T002-R1-05 | 中 | 回应过大、主机解析不到时任务直接失败 | 成立：两者都没有可读的输出，却不在 `UNANSWERED` 里 | 加进 `UNANSWERED`，按任务的尝试次数稍后重试；用例对 `UNANSWERED` 的每个原因核对重试，预算用完核对失败 |
| T002-R1-06 | 中 | 测试的 worker 会领取别的用例遗留的 intent 任务 | 成立：`worker.cycle` 遍历所有工作区 | 用例里的 worker 只看这个存入者的工作区（`alone`） |

修复在 `d06b882`、`c709495`、`be8e8e4`、`3d6a8fc`。修复后：`tests/security/test_intent_job.py` 87 passed；连同 `test_intent_tags_api.py`、`test_generate_save.py`、`test_generated_content_api.py`、`test_ingestions_api.py`、`tests/unit/test_intent.py` 共 299 passed；ruff、mypy 通过。变异测试 `reports/runtime/t002-job/mutants/run3.sh`（在 `c709495` 上）15 个，14 个被杀。存活的是“`_store` 不锁资源”，原因有两层：
- 用例里的标签是新的，任务插入 `tags` 时先等对方未提交的唯一键；
- 模型给了两个键，前一个键的插入在外键检查时等资源行锁，等到后面那个键时对方已提交。

用例改成工作区已有这个标签、模型只给冲突的那一个键（`be8e8e4`、`3d6a8fc`），之后被杀（`run3b.sh`，在 `3d6a8fc` 上）。

## 第 2 轮

受审 `180e4c8`（第 1 轮的记录）。`raw/codex-review-20261208T024114Z-r2.GqdNN9/review.json`，SHA-256 `a523d0c00340b5916f90f3d6912470f6a0b1fe5c796dbf7858a2031964aaada0`。高 2、中 4、低 0（6 → 6）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R2-01 | 高 | 嵌套网址（跳转链接的参数）里的机器人回调地址漏检；显示文字是根网址的 Markdown 链接被误拦 | 成立：`WRITTEN` 从外层协议头一直取到终止符，内层协议头不单独成为候选；`[https://example.com](https://example.net)` 的候选把 `](` 拼进主机 | 每个 http(s) 协议头各取一个候选（`_written`），原文与解码一次后的原文都取；紧跟 `[` 的候选到 `](` 为止。入队用例加三条：参数里原样的回调地址、编码过的回调地址（都不排任务）、显示文字是根网址的 Markdown 链接（排任务） |
| T002-R2-02 | 高 | 换 worker 接手后，旧 worker 迟到的校验写回会让新 worker 多问一次 | 成立：`DROPPED` 只在开始时读一次，只数已记下 `output_valid=false` 的 | 每次调用前重新数这个任务“已用掉的回应”（`SPENT`）：读到了但没采用的（不合格、读到了还没核对就丢了租约）与还在途中的（运行在持有租约时记下、发送之前）都算，计次不再依赖旧 worker 的写回落在什么时候。用例按六种先前的运行核对模型被问几次，另有一条两个 worker 交错：旧回应在新 worker 的调用途中才记为不合格，没有第三次调用 |
| T002-R2-03 | 中 | 最后一次租约到期，已定的 `invalid_output` 被回收器记成 `lease_expired` | 成立：第二条不合格记录与任务失败分两个事务提交，`intent` 没有 `JobType.ends` | `intent` 任务类型注册 `ends`（`pipeline._intent_ends`）：不合格记录达到次数时，回收器按记录以 `invalid_output` 结束它。用例：两条不合格记录时最后一次租约到期是 `invalid_output`，一条时是 `lease_expired` |
| T002-R2-04 | 中 | 正文解析异常（超范围的指数、过深的嵌套）绕过不合格计数；外层的超长整数丢弃合格正文 | 成立：`decimal.InvalidOperation` 与 `RecursionError` 没有被捕获；默认的 `json.loads` 不读 4300 位以上的整数 | 回应封装与正文都按出口的读法（`adapter.parse`：数字一律是精确的 `Decimal`，读不了的数是 `UNREADABLE`，读不了的 JSON 是 None）；数字用例加两条（超范围的指数、过深的嵌套），另有一条：用量里有 5000 位整数时正文照样采用 |
| T002-R2-05 | 中 | 请求没有告诉模型建议标签的字段名 | 成立：提示词只写了仓库里的文件路径 | 提示词升到 v4（`intent-v4`），系统消息末尾附上 `contracts/intent.schema.json` 的全文（`backend/app/contracts/` 下的链接），提示词写明照它的字段名、类型、范围输出；请求体用例核对系统消息是提示词加 schema |
| T002-R2-06 | 中 | 写成 `0e19` 的零被拒 | 成立：`adjusted()` 为 19，`_whole` 提前返回 | 有限的零先读成 0；数字用例加 `0e19` |

修复在 `2826700`、`3fed973`、`133740b`。修复后：`test_intent_job.py` 等六个文件 315 passed；ruff、mypy 通过。变异测试 `reports/runtime/t002-job/mutants/run4.sh`（在 `3fed973` 上）14 个，13 个被杀。存活的是“只在开始时数一次”：旧 worker 的在途调用后来以“没有回应”结束时，重新计数会把这次机会还回来，只数一次则不会。加了这个用例（`133740b`）后被杀（`run4b.sh`）。

## 第 3 轮

受审 `9afb9c4`（第 2 轮的记录）。`raw/codex-review-20261208T031300Z-r3.heU9Wl/review.json`，SHA-256 `89f9ca50eace59a7c980565ac1d1d572cb2fbdcaf27ba2434884439e9df36708`。高 1、中 3、低 0（6 → 6 → 4）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R3-01 | 高 | 机器人回调检查会漏掉浏览器实际打开的主机或路径 | 成立：`https:///hooks.slack.com/...` 的主机读成空、不报错；`https://discord.com/x/../api/webhooks/1/abc` 与 `%2e%2e` 写法的路径不以前缀开头，都判为不带凭据 | 候选先按浏览器读 http(s) 的规则整理（`_browsed`：协议后任意个斜杠、反斜杠，没有也算，一律当作 `//`；查询与片段之前的反斜杠当作 `/`），再 `links.openable`；浏览器到不了主机的（`links.reached_host` 为空）当作带凭据。机器人主机含子域名；有路径限制的按小写比对原路径与消解 `.`、`..`（含 `%2e`）后的路径（`_resolved`），Discord 含带版本的 `/api/v10/webhooks/`。`_written` 的协议头也按这个规则找（`https:\\`、`https:/` 也是候选），协议头后面什么都没有的不算网址。凭据用例加 14 条（各种写法与文档路径的对照），入队用例加 3 条（反斜杠、单斜杠、`..` 的回调地址都不排任务） |
| T002-R3-02 | 中 | 相邻的普通 Markdown 链接会让整次存入失去建议标签 | 成立：`[主页](https://example.org)[文档](https://example.net)` 的第一个候选一直取到空白，把 `)[文档](https:` 拼进主机，读不了当作带凭据 | 紧跟 `](` 的候选到链接解析器读出的 Markdown 目标结尾为止（`links.target_end`，与 `link_spans` 用同一个 `_target`），读不出结尾的照旧到终止符；嵌套与显示文字的检查不变。入队用例加两条：相邻的两条普通链接恰好排一个任务，第二条是回调地址的不排 |
| T002-R3-03 | 中 | 回收器结束两次输出不合格的任务时会漏记 warning | 成立：warning 只在 `suggest.run` 的循环之后记 | warning 移到任务的结束记录（`JobType.ended`：`pipeline._intent_ended`）：任务以 `invalid_output` 失败时，不论 worker 写回还是回收器，都记一条只带任务编号的 warning；`run` 里的那条去掉。用例核对两条路径各恰好一条、内容只有编号，回收器以 `lease_expired` 结束的没有 |
| T002-R3-04 | 中 | 成功路径的测试只核对一条资源，无法发现批量标签漏写 | 成立 | 新用例经接口存入两条链接，模型只被问一次，两条资源都有 AI 标签与模型给的置信度；其中一条在任务运行前已有使用者的同键标签，只有它不存那个键 |

修复在 `d4659db`；之后合入第 3a 片的新提交（`bc017d4`，带进合同分支 `b109892` 对计时用例的改动）。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_generate_save.py`、`test_generated_content_api.py`、`test_ingestions_api.py`、`tests/unit/test_intent.py`、`tests/unit/test_links.py` 共 496 passed；ruff、mypy 通过。变异测试 `reports/runtime/t002-job/mutants/run5.sh`（在 `bc017d4` 上）16 个，全部被杀：不按浏览器整理、到不了主机的放过、只查原路径、只查消解后的路径、不认 `%2e`、`..` 不退一级、末尾的 `..` 不留目录、主机只认完全相同、路径区分大小写、Discord 不认版本、Markdown 目标不按解析器的结尾、单独的协议头也算网址、不注册结束记录、任何错误码都记 warning、只存第一条资源、别的资源的用户标签也算。

## 第 4 轮

受审 `38bd6cb`（第 3 轮的记录）。`raw/codex-review-20261208T034504Z-r4.jROZCb/review.json`，SHA-256 `9a5009958f0bcdc8b5f81198c013f175b0934f481bb5b8566b9bc4eb7a312f31`。高 1、中 2、低 0（6 → 6 → 4 → 3）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R4-01 | 高 | 浏览器拒绝的地址仍能通过模型入队检查 | 成立：`https://example.org:70000/doc` 的端口越界、`https://example.123/doc` 以数字结尾却不是 IPv4 地址，浏览器都打不开，`reached_host` 却给出主机 | `links.reached_host` 按 URL 标准的主机解析判断：端口越界或不是数字、不是地址的 IPv6 字面量、`xn--` 标签不是 punycode 或解码后 IDNA 2008 拒绝（比浏览器严，表情符号域名也算到不了：有疑问的不交给模型）、以数字结尾的主机按 URL 标准的 IPv4 解析器读不出地址，都返回 None；读得出的 IPv4（`0x7f.1`）返回四段数字。凭据用例加 6 条与 3 条对照（合法端口、十六进制写的 IPv4、德文变音的域名），入队用例加 2 条与 1 条对照，资源照常存入 |
| T002-R4-02 | 中 | `invalid_output` 告警早于任务终态提交 | 成立：`_intent_ended` 在事务里写日志，`jobs.fail` 之后的 `before_commit` 失败会回滚，回收器再结束一次又记一条 | `JobType.ended` 可以返回 `AfterCommit`：`complete`、`fail`、`reap` 在结束任务的事务提交之后才执行它，回滚时不执行；`_intent_ended` 返回记 warning 的函数。新用例：写回的最后检查失败、事务回滚，没有 warning，任务仍在运行；租约到期后回收器以 `invalid_output` 结束，总共一条 |
| T002-R4-03 | 中 | 删除应当重试的错误码会同时删掉对应测试用例 | 成立：参数由 `suggest.UNANSWERED` 生成 | 用例自己列出这 8 个错误码（`RETRIED`），逐个断言 `_ask` 返回 `worker.Retry`，预算拒绝仍是 `worker.Fail`，再断言 `UNANSWERED` 与这份列表相同 |

修复在 `720ab78`；`185ceb8` 让 `reached_host` 直接用 `ascii_host`（T029 给模型出口写的同一条 IDNA 2008 检查），不再重复那段循环。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_generate_save.py`、`test_generated_content_api.py`、`test_ingestions_api.py`、`test_probe_worker.py`、`test_cancel_retry_api.py`、`tests/integration/test_jobs.py`、`tests/integration/test_worker.py`、`tests/unit/test_intent.py`、`tests/unit/test_links.py` 共 902 passed（在 `720ab78` 上）；`185ceb8` 上 `test_intent_job.py` 与 `test_links.py` 297 passed；ruff、mypy 通过。变异测试 `run6.sh`（在 `720ab78` 上）与 `run6b.sh`（在 `185ceb8` 上）共 7 个，全部被杀：不查端口、不按 IPv4 解析以数字结尾的主机、不查 `xn--` 标签、八进制当十进制读、在事务里直接记 warning、回收器不执行提交后的动作、少一个重试的错误码。

## 第 5 轮

受审 `a9ee79c`（第 4 轮的记录）。`raw/codex-review-20261208T041953Z-r5.pONjkT/review.json`，SHA-256 `bca7fa00ca176fb9e61c2628a38ab1ead3fd72bbf49706f4b576b91244e8666b`。高 1、中 2、低 0（6 → 6 → 4 → 3 → 3）。第 5 轮不少于第 4 轮，但第 4 轮少于第 3 轮，停审规则还不满足，接着审第 6 轮。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R5-01 | 高 | 浏览器拒绝的方括号主机仍能通过 intent 入队检查 | 成立：`[fe80::1%25eth0]`（带区域标识）原样当作 IPv6 返回；`[v1.example]`（IPvFuture）经 `openable` 去掉方括号，成了普通域名 | 方括号里只认不带区域标识的 IPv6 地址（`ipaddress.IPv6Address`），别的都到不了；主机从 `openable` 改写之前的候选读（git@ 地址没有方括号，仍从打开后的地址读）。凭据用例加 2 条与 1 条对照（带端口的 IPv6），入队用例加 2 条与 1 条对照 |
| T002-R5-02 | 中 | 标签写回首次失败会丢掉已通过校验的回应 | 成立：默认的 `keeps_outcome=False` 让写回出错的结果作废、以 `handler_error` 重排，而这次运行已算作用掉的回应，下次领取直接 `invalid_output` | intent 的 handler 设 `keeps_outcome=True`（与探测任务一样）：写回出错时同一份结果再写一次，再出错就交给租约。新用例：第一份回应不合格、第二份合格，存标签的事务第一次抛出数据库错误，第二次成功；模型只被问两次，任务成功，标签与 `output_valid=true` 一起提交，没有 warning |
| T002-R5-03 | 中 | 请求体验收没有独立核对固定的 4096 token 余量 | 成立：期望值用了 `suggest.OUTPUT_ROOM` | 期望值写成 `len(given.encode("utf-8")) + 4096`。4096 是本片的实现取值（`OUTPUT_ROOM`），ADR-044 没有写这个数 |

修复在 `63d38a8`。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_generate_save.py`、`test_probe_worker.py`、`tests/integration/test_worker.py`、`tests/integration/test_jobs.py`、`tests/unit/test_links.py` 共 639 passed；ruff、mypy 通过。变异测试 `run7.sh`（在 `63d38a8` 上）5 个，全部被杀：收带区域标识的地址、收 IPvFuture、从打开后的地址读主机、不保留结果、余量改成 8192。

## 第 6 轮

受审 `7c968f4`（第 5 轮的记录）。`raw/codex-review-20261208T043231Z-r6.BVugL1/review.json`，SHA-256 `e498d15988fbfeeb2f0ef35ab1e7d68ea952100fbe1d61926e74d34466d9e42e`。高 1、中 2、低 0（6 → 6 → 4 → 3 → 3 → 3）。第 6 轮不少于第 5 轮、第 5 轮不少于第 4 轮：**按停审规则停审**，修复之后对修复差异做一次收口复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R6-01 | 高 | HTML 链接中的签名字段会漏过入队检查 | 成立：`href="...?a=1&amp;signature=abc"` 的候选按 `&` 拆出 `amp;signature`，不认作签名字段；浏览器读 HTML 属性时先把 `&amp;` 读成 `&` | `_written` 另取原文按 HTML 字符引用读过的一份（`html.unescape`），与原文、解码一次的原文一起查。入队用例加一对：第二个字段是签名的不排任务，是普通字段的排一个 |
| T002-R6-02 | 中 | 无效回应的校验记录写入失败后无法恢复 | 成立：`output_valid=false` 在 `run` 里单独提交，写库出错时 handler 抛出，`keeps_outcome` 管不到；最后一次尝试时任务以 `handler_error` 结束，回收器与 `fail` 只数到一条 `false` | 记不合格的那条更新（`_dropped`）在数据库暂时拒绝（`OperationalError`、`InterfaceError`）时用同一条语句再写一次（幂等），再出错才抛出。新用例：任务只剩最后一次尝试，第二份不合格回应的记录第一次写入被拒，再写成功；两条 `false`、任务 `invalid_output`、提交之后一条 warning、模型被问两次 |
| T002-R6-03 | 中 | 重复存入同一资源时会静默丢弃新的 AI 置信度 | 成立：`ON CONFLICT DO NOTHING` 留下前一次的置信度 | 同键的 AI 关联已存在且没有锁定时，换成这次回应的置信度（`ON CONFLICT ... DO UPDATE ... WHERE NOT locked`），使用者同键优先的规则不变。新用例：同一链接存两次，第二次的回应给 GitHub 0.6、编程 0.3，编程那条事先锁定；结果 GitHub 0.6，编程仍是 0.8 |

修复在 `d09f858`。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_generate_save.py`、`test_generated_content_api.py`、`test_ingestions_api.py`、`tests/unit/test_links.py`、`tests/unit/test_intent.py` 共 520 passed；ruff、mypy 通过。变异测试 `run8.sh`（在 `d09f858` 上）4 个，全部被杀：不读 HTML 字符引用、不重写记录、冲突时不更新、锁定的也更新。

## 收口复核

只审第 6 轮的修复（`7c968f4..978700c`）。`raw/codex-review-20261208T044413Z-rclosing.MNJqDD/review.json`，SHA-256 `e65b68661570ff74d9bedbab3e28f48c218f3f6e0d06a1dfab0336c087945e33`。高 1、中 1、低 0：不通过，修复之后复核修复差异。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-CLOSE-01 | 高 | HTML 属性值中的转义引号会截掉后续签名字段 | 成立：整段按 HTML 字符引用读过以后，属性值里的 `&quot;` 成了引号，候选在那里截断，后面的 `signature` 漏掉 | 属性值另按 HTML 语法读（`html.parser`，`_attributed`）：整个值、字符引用读过，从每个协议头到值的结尾，去掉制表符与换行、修掉两端，与浏览器读 URL 一样；原文的候选另按字符引用读一份（未闭合的标签）。入队用例加：值里有 `&quot;` 的一对、协议头写成字符引用的一条、未闭合标签的一对，值里有空格的一对与有换行的一条（只有按属性值读才查得到：没有这三条时去掉 `_attributed` 的变异存活过一次） |
| T002-CLOSE-02 | 中 | 重试测试无法发现复用已中止事务的回归 | 成立：用例在执行 SQL 之前抛出 Python 构造的异常，事务并没有中止 | 两个写回用例都让 PostgreSQL 自己拒绝（`RAISE ... USING ERRCODE = '40001'`），事务随之中止；在同一个事务里重试的实现会失败 |

修复在 `0445ce7`、`5c877d3`（加只有按属性值读才查得到的用例，候选去重）。修复后：`test_intent_job.py` 157 passed（在 `5c877d3` 上），`test_intent_tags_api.py`、`test_ingestions_api.py`、`tests/unit/test_links.py` 连同它共 414 passed（在 `0445ce7` 上）；ruff、mypy 通过。变异测试 `run9.sh`（在 `0445ce7` 上）4 个，去掉 `_attributed` 的存活，其余被杀；加了用例以后 `run9b.sh`（在 `5c877d3` 上）3 个全部被杀：不按属性值读、不按字符引用读候选、在同一个事务里重试。

## 收口复核的复核 1

只审收口复核的修复（`978700c..2d01ffe`）。`raw/codex-review-20261208T045249Z-rclosing.a8maUD/review.json`，SHA-256 `4a4f66c9e86bf9fd7f7691359d095de9ec1f1f93cc13e74605e14155ca5451e5`。高 2、中 1、低 0（收口复核是 2）：不通过。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| F1 | 高 | HTML 属性扫描会漏掉浏览器实际读到的链接 | 成立：浏览器把正文里的 `<![CDATA[` 当作错误的注释读到第一个 `>`，之后的标签照常读；`html.parser` 一个属性都不给 | 见下 |
| F2 | 高 | 属性解码会把浏览器拒绝的主机变成可达主机 | 成立：`html.parser` 把 `&#127;` 读没了，主机成了另一个 | 见下 |
| F3 | 中 | 重复解码会凭空产生签名字段，跳过正常的标签任务 | 成立：整段解码过的候选又被逐个解码一次，`&amp;amp;sig` 成了 `sig` | 见下 |

三条都出在按浏览器读 HTML 这件事上：每补一处，下一轮就找到浏览器的另一种读法（属性里的 `&amp;`、`&quot;`、空格与换行，错误的注释，被丢掉的控制字符，解码的次数）。ADR-044 第 3 条说“只有命令栏能完整检查的输入才排”：带 HTML 标记（标签、注释、声明、处理指令）或字符引用的输入，浏览器或 Markdown 渲染读出的链接与原文不同，命令栏检查不完整，所以不排 intent 任务（`MARKUP`），按 HTML 读的那几条路径（`_attributed`、按字符引用读的候选）全部去掉。Markdown 的自动链接 `<https://...>` 不算标签。代价是这类输入没有建议标签，记进 `README.md` 的已知边界；使用者写的标签与备注不受影响。

入队用例把 HTML 的几条改成都不排任务（签名与否都一样），加：只有标签没有引用的、只有引用没有标签的（Markdown 链接里的 `&amp;`）、数字引用、注释、CDATA、`x<y`（按标签读：宁可不问）；对照是自动链接、不起引用的 `&`、`a < b`，都排任务。

修复在 `c559384`。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_ingestions_api.py`、`test_generated_content_api.py`、`tests/unit/test_links.py`、`tests/unit/test_intent.py` 共 519 passed；ruff、mypy 通过。变异测试 `run10.sh`（在 `c559384` 上）6 个，全部被杀：不查标记，`MARKUP` 少了标签、注释与声明、数字引用、命名引用各一种，自动链接也当作标签。

## 收口复核的复核 2

只审复核 1 的修复（`2d01ffe..5f205f5`）。`raw/codex-review-20261208T050439Z-rclosing.1jvw0P/review.json`，SHA-256 `6b214aecf1f7086bc65a11550ae9e8c24772530d9cb5bcdf2210df23d7458c67`。高 2、中 0、低 0（复核 1 是 3，减少了）：不通过，接着复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| CLOSE-01 | 高 | 带点的合法自定义标签仍能进入模型请求 | 成立：`MARKUP` 的标签名只认字母、数字与连字符，`<x-card.v2>` 不算 | 先去掉 Markdown 自动链接（CommonMark：2 到 32 个字符的协议名、冒号，之后不含空白与尖括号，到 `>`），剩下的 `<` 加字母一律算标签，与 HTML 一样不管名称里有什么；`<!`、`<?` 照旧 |
| CLOSE-02 | 高 | 命名字符引用的判定既漏掉真实引用，也会误拦普通文本 | 成立：`&copy` 没有分号不算，`&buffer;` 却算 | 按 HTML5 的命名引用表（`html.entities.html5`）认：带分号的要在表里，不带分号的认表里不要分号的旧名称（`&copy`、`&amp`，`&region` 里的 `&reg`），表里没有的是文字 |

跟进意见说记录里提到的 `README.md` 在根目录没有：指的是第 4 片的 `reports/evidence/T002/README.md`（本分支还没有这个文件），第 4 片把这条写进“已知边界”。

入队用例加：带点的自定义标签、`&copy 2026`、`?lang=zh&region=cn`（按 HTML 读有 `&reg`，宁可不问），都不排任务；对照 `&buffer;`、`AT&T` 排任务。

修复在 `d0fce5c`。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_ingestions_api.py`、`test_generated_content_api.py`、`tests/unit/test_links.py`、`tests/unit/test_intent.py` 共 524 passed；ruff、mypy 通过。变异测试 `run11.sh`（在 `d0fce5c` 上）5 个，全部被杀：不去掉自动链接、标签名只认旧的字符、不认旧名称、任何带分号的名称都算、不查标记。

## 收口复核的复核 3

只审复核 2 的修复（`5f205f5..ea8c246`）。`raw/codex-review-20261208T051325Z-rclosing.qD2twi/review.json`，SHA-256 `14b8a959edc4016d408d38ad53519dec4ef8d1792e7fa71c70f97b92da37974e`。高 0、中 1、低 0（复核 2 是 2，减少了）：不通过，接着复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| CLOSE-01 | 中 | 合法自动链接中的不换行空格会让整次存入失去建议标签 | 成立：`AUTOLINK` 用 Python 的 `\s`，它包含 U+00A0，CommonMark 的自动链接却只排除 ASCII 控制字符与空格；`<https://e.org/a b>`（中间是 U+00A0）被当成标签 | 按 CommonMark 排除 ASCII 控制字符（U+0000 到 U+001F、U+007F）、空格与尖括号；自动链接的目标整段也当一条链接查凭据（命令栏写在句子里的链接在 U+00A0 处就结束，后面的 `?sig=` 会漏掉） |

跟进意见：`<zz:a<U+0007>b>` 不是 CommonMark 的自动链接，改前改后都当成自动链接放过；修正字符范围以后它算标签，不排任务，加作反向用例。

入队用例加：含 U+0007 的 `<zz:…>` 与 `<https://e.org/a<U+00A0>?sig=abc>` 不排任务；对照 `<https://e.org/a<U+00A0>b>` 排任务。

修复在 `4c577c5`。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_ingestions_api.py`、`test_generated_content_api.py`、`tests/unit/test_links.py`、`tests/unit/test_intent.py` 共 527 passed；ruff、mypy 通过。变异测试 `run12.sh`（在 `4c577c5` 上）3 个，全部被杀：自动链接按 `\s` 排除、只排除空格、不查自动链接的目标。

## 收口复核的复核 4

只审复核 3 的修复（`ea8c246..ae580b7`）。`raw/codex-review-20261208T052119Z-rclosing.1QWvSX/review.json`，SHA-256 `eb01e00e245eac38a733cfc54fe4e0543b67ac24a13af99ff1e45e11404d89ec`。高 1、中 0、低 0（复核 3 是 1，没有减少；连续一次）：不通过，接着复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| CLOSE-01 | 高 | 自动链接内的嵌套网址仍会在 U+00A0 处截断，漏检签名 | 成立：只有自动链接的整段目标是一个候选，查询里嵌套的链接仍由 `links.HARD_STOP` 截在 U+00A0，`<https://e.org/r?next=https://e.org/read<U+00A0>?sig=abc>` 排了任务（先写了这条失败用例） | 自动链接的目标里，每个 http(s) 协议头都取一个候选到目标末尾；协议头在目标末尾的不算（与句子里的链接一样） |

跟进意见：`_marked_up` 把 `&region;` 当成字符引用，与复核合同的文字“带分号的要在表里”不一致。代码按 HTML 的读法：命名引用取表里最长的前缀，`&region;` 读成 `&reg` 加 `ion;`（`®ion;`），所以算引用。改的是合同文字，代码不变。

入队用例加：嵌套链接 U+00A0 之后带 `sig` 不排任务；对照带 `page` 排任务，`<https://e.org/r?u=https://>` 排任务。

修复在 `1b3f62c`。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_ingestions_api.py`、`test_generated_content_api.py`、`tests/unit/test_links.py`、`tests/unit/test_intent.py` 共 530 passed（`test_intent_job.py` 170 passed）；ruff、mypy 通过。变异测试 `run13.sh`（在 `1b3f62c` 上）3 个，全部被杀：只取最外层、协议头在末尾也取、不读自动链接。

## 收口复核的复核 5：通过

只审复核 4 的修复（`ae580b7..f22ca17`）。`raw/codex-review-20261208T052910Z-rclosing.vfd2s8/review.json`，SHA-256 `3268481006260734fc719d374a0e7eef0d9ddbcd92b08bc75a0ff3040fde1d87`。高 0、中 0、低 0：通过，受审的提交是 `f22ca17`。

跟进意见：原来就有的一处漏检。自动链接外层路径里有 `%20` 时，整段解码一次以后空格让 `AUTOLINK` 认不出它；嵌套的网址也经过编码时，普通扫描在解码出的 U+00A0 处截断，漏掉后面的签名（`f22ca17` 与之前都放行）。本片的复核次数已用满，修复放在第 4 片（`agent/t002-done`）：自动链接的目标在自己的边界内再解码一次，取嵌套的候选；那里按 xhigh 审核。

### 最终验证

`f22ca17`，开发虚拟机，PostgreSQL 17（`tv-pg17`），`reports/runtime/merge-2026-12-07/verify_all.sh`：

- `verify.py` 的 manifest、docs、reference、design、db、prototype 六档 PASS；`gen_docs.py --check` 退出码 0；`check_contract_adr.py --base origin/main` 通过。
- `run_gates.py --established` 退出码 0：G0、G1（757 + 3）、G2（786）、G3（352）、G4（184）、G6（1588）PASS。`gates.json` 原件复制在主仓库 `reports/runtime/merge-2026-12-07/t002job-f22ca17-runtime/gates.json`，SHA-256 `3040124a4a039b8d56803dafa808948c281b96e8752143a58c4956103c5fabf7`；日志 `reports/runtime/merge-2026-12-07/t002job-verify.out`。
