# T006 第 4 片审核记录：抓取任务（ADR-050）

Codex（GPT-6.2-Astra，只读，effort xhigh：外发、撤销与数据）审核相对第 3 片分支 `agent/T006-egress-proxy` 的差异。本片叠在第 3 片之上：第 3 片合并以前，本片的 PR 以它为基；前几片的修复经合并提交带进来，不在本片的审核范围里。审核合同是 ADR-050 第 1–7 条，以及它引用的 ADR-040 第 1 条、ADR-047 至 ADR-049、docs/09 第 2、3、6 节。

本片的改动：
- 新文件 `backend/app/fetching.py`：抓取任务的一次尝试、WARC 记录、写回。
- `backend/app/pipeline.py`：为新建的文章排抓取任务，项留在 `processing`；存入的状态按各项计算（`settle`）；`end_fetch` 与失败处理。
- `backend/app/api/ingestions.py`：撤销抓取中的存入，有 `resource:delete` 时把只属于这次存入、没人改过的资源移到回收站。
- `backend/app/fetch.py`：429、503 的 Retry-After；`backend/app/worker.py`、`backend/app/jobs.py`：重试的最早时刻。
- `backend/app/cli.py`：worker 进程接上抓取任务。
- 测试：新文件 `tests/security/test_fetch_job.py`（本机受控站点）；`tests/conftest.py` 的 `stages` 与 `page_double`（别的存入测试与端到端测试的抓取替身）；改了依赖“文章存入以后立刻完成”的几处用例。
- ADR-050、docs/29、`MANIFEST.json`。

审核之前：`tests/security/test_fetch_job.py` 31 个通过；存入、撤销、标签建议、链接身份等相关用例全部通过（`-W error`）。

## 第 1 轮

审核 `agent/T006-egress-proxy...3dd26bc`（合并基 `5a31952`），结果 `reports/runtime/codex-review-20261208T234335Z-r1.VIcXcN/review.json`（SHA-256 `8bf66e982fc8200841f580af403e2eea6311025ca857c583161769dc6ba91f80`）：5 高 5 中 0 低，没有后续待办。十条都核实成立，修复在 `a0a96b5`。

| 编号 | 级别 | 问题 | 处理 |
|---|---|---|---|
| J1-1 | 高 | 只要网址的请求（`archive_policy=link_only`，或 `fetch_content=false` 加 `type_hint=article`）仍排抓取 | 已修复：这两种请求不排抓取，项直接 `succeeded`；用例经 `createIngestion` 提交两种请求，断言没有抓取任务、请求与原件 |
| J1-2 | 高 | 管理员取消或重试抓取任务（`admin_job_action`）以后，任务与回执分离：取消后项永远 `processing`；重试成功后项仍报 `FETCH_BLOCKED` | 已修复：`getIngestion` 与 `cancelIngestion` 按去重键读每一项的抓取任务（`fetching_now`）：取消的显示 `cancelled`，又排上的显示 `processing`，存入按各项显示的状态计算；worker 领到重试的任务时在计数事务里把项、资源与存入改回抓取开始时（`pipeline.reopen_fetch`）；去重键改为按这一项的链接原文算（合同原样：输入哈希），回执可在 SQL 里算出它。用例用真实的 `admin_job_action` 验收两条路径，以及重试后再撤销 |
| J1-3 | 高 | 真实抓取的用例的 worker 会领其他用例留下的公网抓取任务，未登记的名称交给系统解析器 | 已修复：本文件的 worker 只领本用例的工作区（`alone`）；`dns` 对未登记的名称直接报找不到；用例预置另一工作区的公网抓取任务，断言它没有被领取 |
| J1-4 | 高 | 撤销（存入、任务、资源）与标签建议的写回（资源、任务）锁的顺序相反，会互等成环 | 已修复：`suggest._store` 先锁存入记录；用例用两个真实事务交错，两种先后顺序：写回在先时撤销等它、之后把资源移到回收站；撤销在先时写回等存入记录、之后租约不符整体回滚 |
| J1-5 | 高 | 计数可能等别的事务，撤销在这期间提交，旧尝试仍会计数并发出请求 | 已修复：计数之后在同一事务里锁存入记录、确认租约（`HELD`），不符就整体回滚、不发请求；用例先占住计数行，撤销返回以后再放开，断言站点收到零次请求、计数为 0 |
| J1-6 | 中 | Retry-After 的 `000000000000600` 被截成 0；asctime 写法的日期没有时区被丢弃 | 已修复：先去掉前导零再按位数封顶；没有时区的 HTTP 日期按 GMT；用例经 503 回复核对 `next_run_at` |
| J1-7 | 中 | 抓取重试没有 docs/09 第 3 节要求的抖动 | 已修复：等候是退避乘以 1 到 1.5（`fetching.spread` 可在测试里控制），不短于 Retry-After；用例核对上下界与 Retry-After 的下限 |
| J1-8 | 中 | WARC-Target-URI 与站点收到的请求地址不同（方括号没有转义） | 已修复：`fetch.request_uri` 按抓取器发出请求时的写法给出地址（ASCII 主机、IPv6 方括号、省略默认端口、请求行的转义、没有片段）；用例用带方括号的重定向核对站点收到的路径与记录头，另有三个地址的写法用例 |
| J1-9 | 中 | 撤销只回收被撤销的项建的资源，ADR-040 第 1 条要回收本次存入新建、无他人参与的全部产物 | 已修复：`TRASH` 取这次存入各项建的资源（合并的除外），不论项的状态；各项保留自己的状态；用例：仓库已建成、文章还在抓取时撤销，两份资源都进回收站 |
| J1-10 | 中 | 验收不足：425、502、504 没有用例；没有“已有原件”的用例；Accept 与去重键的期望取自产品代码；“另一次存入”的用例同时改了 `user_revision` | 已修复：按合同字面值写 Accept 与去重键；七个状态码与四种原因逐一用例；已有原件不发请求；另有来源而 `user_revision` 仍是 1 的资源保留 |

修复带进来的改动：抓取替身 `page_double` 现在对抓取器在发请求之前就拒绝的地址照样拒绝（`fetch.request_uri`），否则替身会给端口 8443 这类地址一个网页，记录地址时才报错；两处原先断言“全部 `succeeded`”的用例（`test_intent_job` 的短输入、`test_identity` 的无身份链接）改为断言各项都建成、被拒绝的地址是 `needs_action`。`tests/unit/test_cli.py` 的 worker 启动日志加上 `fetch`。

ADR-050 第 1、2、3、4、5、7 条、代价与验收按上面改写。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4r1.py`（SHA-256 `e1e052568bd62c4c2c15c670541bbb3cc2353a804f54f05c43ba9c00cf7f6a6a`）在 `a0a96b5` 的干净检出上逐条放回旧行为：不变异时 62 个用例通过；16 个变异里 15 个被新用例抓到，日志 `s4-r1-mutants.log`（SHA-256 `90ed5128905874c2df87463cff36bda2f4b67ff9a371251a0177907f3e1372c5`）。存活的是 J1-3 的“worker 领所有工作区的任务”：那个用例自己把 worker 设回本工作区，测的是它自己而不是 `alone`。改为恢复 `alone` 留下的设置（`77594b3`）以后，用例通过，在这个变异上失败（另一工作区的任务被领走、变成 `retry_wait`；名称没有登记，没有向外解析），日志 `s4-r1-f3.log`（SHA-256 `6ac1e3aebf332ac8565a36bc6f8d4d70fa14f73fda4626ea043c553fa184ce17`）。

J1-10 的五个测试缺口（Accept、去重键的写法、425、已有原件、另有来源）：第 0 轮的用例文件（只加了让重试等候不带抖动的夹具，`test_fetch_job_r0_even.py`，SHA-256 `ef8b3ae1fdb8b585f4a8e25b0a12fb301da22b52a36d0fd42003dd41d016b320`）在不变异与五个变异上都是 31 个全部通过，即都没有抓到；新用例都抓到。脚本 `gaps-s4r1.py`（SHA-256 `2a9e606337ba66793785136864031982c2ded03ff241da1ed636500d7ef2f791`），日志 `s4-r1-gaps.log`（SHA-256 `0daf3c754761d77542e78c9a9d471f5afbaac9f6d89d01d4bcef95adfcf21d2c`）。

第 1 轮：高、中级 10 条，误报 0，修复带进来的新问题待第 2 轮。

## 第 2 轮

审核 `agent/T006-egress-proxy`（`7347cf0`）到 `a0a96b5` 的差异，重点是第 1 轮的修复 `3dd26bc..a0a96b5`（`77594b3` 只改测试，审核开始以后提交），结果 `reports/runtime/codex-review-20261209T002959Z-r2.RE4DLE/review.json`（SHA-256 `8f63579b3fe451c6cc0b85dddae9e8610f9cf88674df7dfda8e7529fe18ab4e0`）：3 高 5 中 0 低，后续待办 1 条。八条都核实成立，修复在 `8cb3db8`。

| 编号 | 级别 | 问题 | 处理 |
|---|---|---|---|
| J2-1 | 高 | 首跳校验用的是改写过的地址：抓取任务把资源的 `original_url` 交给抓取器，全角数字、反斜杠在那里已经改写，ADR-047 第 2 条要拒绝的写法看不到；空查询的“?”也被去掉，抓到另一个网页 | 已修复：抓这一项的链接原文（`ingestion_items.input_url`，去重键本来就按它算）；用例：`/page?#top` 的请求是 `/page?`、原件是那个地址的正文；全角数字的 `127.0.0.1`（测试允许抓它）与带反斜杠的链接分别得到 `obfuscated_address`、`bad_url`，站点零次请求 |
| J2-2 | 高 | 撤销的 `TRASH` 在一条 UPDATE 里判断来源与标注：等资源锁期间别人提交的来源，语句开始时的快照看不到，资源连同新来源一起进回收站 | 已修复：先按资源号的顺序锁住这次存入建的资源（`MADE`），再用另一条语句判断（新的快照）；给资源加来源的写入（`pipeline._merge`）本来就先锁资源行；用例：另一个事务锁住资源、加上来源，撤销等它，它提交以后撤销返回，资源留下 |
| J2-3 | 高 | 普通主机上的视频直链归为文章，抓取会读取整段视频并存成 WARC，违反 D09 | 已修复：抓取器可以给出不要的媒体类型（`fetch.fetch` 的 `unwanted`），最终的 2xx 回复是 `video/` 时不读正文、报 `unwanted_media`，抓取任务按“不抓取”结束：项 `succeeded`、不存原件、任务成功；用例：直链（正文永不结束，读它就会超时）、重定向到视频、正文完整的短视频（读了就会存下） |
| J2-4 | 中 | 计数事务里的 `HELD` 把行锁与租约检查放在一条查询：等锁时持锁方没改这一行就结束，条件不会重算，过期的租约照样通过；之后的 `reopen_fetch` 等资源锁时，任务行上的 `FOR SHARE` 挡住心跳续租 | 已修复：先改回项与资源（`reopen_fetch`，它先锁存入记录），再锁任务行（`LOCK_JOB`），然后单独检查租约（`jobs.STILL_HELD`），与 worker 的写回相同；worker 已发现租约丢失（`lost`）时也不发；用例：另一个事务锁住任务行，租约在等待期间过期，放开以后不计数、不发请求；改回项与资源时等资源锁，心跳照样续租；`lost` 已置位时不发 |
| J2-5 | 中 | 管理员重试以后资源已不必抓取（已删除、已有原件、不再是文章）时，提前返回跳过了 `reopen_fetch`，项仍是 `needs_action`、`FETCH_BLOCKED`，回执 `partial` | 已修复：这条路径的写回也先改回项与资源，再结束为 `succeeded`；用例：删除与改类型两种，各断言零请求、计数不变、项的记录与显示都是 `succeeded`、警告去掉、存入 `completed` |
| J2-6 | 中 | 管理员重试以后、worker 领取以前又取消：项的记录仍是 `needs_action`，回执先显示处理中，又回到需要处理 | 已修复：`fetching_now` 也看抓取任务的错误码：`needs_action`、`FETCH_BLOCKED` 的项，任务已取消且没有错误码（重试清掉错误码，取消不动它）时显示 `cancelled`；受阻以后被取消的任务带着原因码，项照记录显示；回执与撤销用同一个判断；用例：重试再取消显示 `cancelled`、撤销回 409，受阻再取消仍是需要处理 |
| J2-7 | 中 | `email.utils.parsedate_to_datetime` 按邮件的规则：RFC 850 的 `01-Jan-75` 算成 1975 年、等候为 0；带 `+0530` 的邮件日期被接受，等候拉长到一小时 | 已修复：`fetch.http_date` 按 RFC 9110 第 5.6.7 节的三种写法严格解析（名称的大小写、位数、只用 ASCII 数字、写明 `GMT`），两位数的年份取不超过此刻 50 年以后的最近一个（精确到秒），秒可以是闰秒的 60；单元测试 `tests/unit/test_http_date.py`；经 503 回复核对两位数年份与邮件日期的等候 |
| J2-8 | 中 | 抓取替身只校验地址的写法：默认端口上的私网 IP 在产品里是 `address_not_allowed`，替身却给网页、成功 | 已修复：替身对直接写成 IP 的地址按抓取器的规则（`fetch._allowed`）检查，名称当作公网站点、不解析；单元测试 `tests/unit/test_test_support.py` 核对九种拒绝与三种放行 |

后续待办（回执页的跟进至多十分钟，抓取重试可以等一小时）：照办，写进 ADR-050 第 6 条，交给回执界面那一片。

修复中自己发现的：HTTP 日期的模式起初用 `\d`，在 Python 里也匹配别的文字的数字（全角、阿拉伯-印度数字）；改为 `[0-9]`，单元测试各有一例。

ADR-050 第 2、3、4、5、6、7 条、代价、验收与影响的文件按上面改写。

回归：修复以后 `test_fetch_job.py`、存入、撤销、意图、标签建议、生成内容、链接身份与 `tests/unit` 共 1263 个用例，一个失败：`test_ingestions_api.py` 的方括号用例原先断言 IPv6 文档地址（`2001:db8::1`）的项抓到网页，替身按 J2-8 拒绝它以后是 `needs_action`（与产品相同），改了断言，单独重跑通过。输出 `reports/runtime/t006-mutants/s4-r2-related.out`（SHA-256 `f84ee2b73cbfa9c0e4b05cf8172c2a8ad4f4987eee48b7d316a9f320b424ae55`）。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4r2.py`（SHA-256 `429338efc09fc79ed6b1523e78b0791a337415d6d069534f78c771d4b443bd3d`）在 `8cb3db8` 的干净检出上逐条放回旧行为：不变异时新用例 128 个通过；15 个变异全部被新用例抓到（J2-1 至 J2-8 各至少一个，J2-4、J2-6、J2-7 各有几个方面）。第 1 轮的用例文件（`77594b3` 的 `test_fetch_job.py`，存为 `test_fetch_job_r1.py`，SHA-256 `d6eb58021ee1c9d5db1ecfea1c39d2216da0d1b45c6a041ae319057fc2c068b3`）在不变异与 15 个变异上都是 62 个全部通过：八条都是第 1 轮的用例看不出的缺陷。日志 `s4-r2-mutants.log`（SHA-256 `917f63e15a6f86a819bc87d0a2b7d2a861fa305b70752b0deba7fe96a2ba4c48`）。

第 2 轮：高、中级 8 条（第 1 轮 10 条），误报 0。修复带进来或修得不完整的 4 条：J2-4（J1-5 的修复把锁与检查放在一条查询里），J2-5、J2-6（J1-2 的修复漏了这两种次序），J2-8（第 1 轮改的替身只查写法）；其余 4 条（J2-1、J2-2、J2-3、J2-7）在 `3dd26bc` 里就有。

## 第 3 轮（未完成）

2026-12-08 17:06（PST）开始审核 `agent/T006-egress-proxy`（`5320d66`）到 `8cb3db8`，重点 `77594b3..8cb3db8`。Codex 报用量已到上限（`reports/runtime/codex-review-20261209T010634Z-r3.68LuQ1/codex.log`：“You've hit your usage limit … try again at Dec 9th, 2026 11:41 PM”），没有给出结果，不算一轮。第 3 轮记为 BLOCKED，等用量恢复以后重新开始。

之后在本分支合并了第三片的最终版本（`5277a7e`：端口用例与审核记录，`MANIFEST.json` 按合并后的文件重新生成）；下一轮的审核范围相对 `agent/T006-egress-proxy` 的新位置（`d52e151`）计算，合并带进来的不在本片的审核范围里。

## 门禁（第 2 轮修复与第三片合并之后）

- `0edd58b`：`run_gates.py --established`，G0–G4 PASS，G6 FAIL（1 个失败、1915 个通过）：`tests/security/test_intent_retention.py` 的保留率评测里，一篇文章的项停在 `processing`。原因在测试：它借用的 `test_intent_tags_api.run_jobs` 只跑 `pipeline.HANDLERS`，不跑抓取阶段，文章的抓取任务没有人做。结果 `reports/runtime/t006-slice4-gates-0edd58b/20261209T012411-gates/gates.json`（SHA-256 `d01bbfc8b3523f94baec0f38fd23cc80cb2073222674f8579fe13ff717f57ad6`）。
- 修复 `9e237bb`：`run_jobs` 改跑 `conftest.stages`（与第 1 轮改过的 `test_ingestions_api`、`test_cancel_retry_api` 相同）。抓取阶段跑起来以后，向量里有两篇文章的链接被抓取器按写下的样子拒绝（主机里有 `%2F`；端口不抓），评测改为要求这两项 `needs_action`、警告 `FETCH_BLOCKED`（ADR-050 第 4 条），标签与备注照样保留；其余各项仍要求 `succeeded` 或 `duplicate`。两条输入都必须是向量自己的。`|https://example.org| 表格` 的链接建成网址书签（`website`/`bookmark`），不排抓取，仍是 `succeeded`。
- `9e237bb`：`run_gates.py --established` 全部 PASS（G1 761 + 3，G2 834，G3 385，G4 187，G6 1916），工作区干净。结果 `reports/runtime/t006-slice4-gates-9e237bb/20261209T015643-gates/gates.json`（SHA-256 `626d8569682c14eae274f7321d2c715620542756c03660cbc9304a90c52e68aa`）。


## 第 3 轮

2026-12-09 23:43（PST）用量恢复后重新审核 `agent/T006-egress-proxy` 到 `770b595`，重点是第 2 轮以后的修复。`reports/runtime/codex-review-20261210T074303Z-r3.y6Z3ua/review.json`（SHA-256 `b1a12d1e627da96b29a5cf0fe877f0cf82258e1c359a81b1bbb5420ca1353f42`）：要修改，3 高 4 中。逐条核实都成立，没有误报。

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| J3-1 | 高 | 撤销先核对凭据，后锁待回收的资源（`MADE ... FOR UPDATE`）：等资源锁期间令牌到期、用户或工作区停用，放锁以后照样回收、回 200 | 已修复：锁住资源以后在同一事务里再调用一次 `still_signed_in`。用例：等资源锁期间令牌按时钟到期（凭据行被撤销持有，谁也改不了它，只能按时间到期）、用户停用、工作区停用三种，都回 401，存入、任务、项、资源都不变 |
| J3-2 | 高 | 抓取只在开始前查一次租约，`fetch.fetch` 内部可以连跳多次：第一站在撤销以后才回 302，第二站照样收到请求 | 已修复：抓取器给调用方一个“发请求之前”的钩子（`fetch.fetch` 的 `sending`，在连接建好以后、写出请求之前进入，写出以后离开）；抓取任务在钩子里取任务行（`FOR SHARE`）、另一条语句确认租约，持有到请求写出（`fetching._leased`），租约没了就放下任务。撤销要取任务行的 `FOR UPDATE`，所以撤销要么在它之前提交（这一跳不发），要么等这一个请求写出。用例：第一站把重定向压到撤销回了 200 以后，第二站收到零个请求；计数之后、第一个请求写出之前提交的撤销，站点收到零个请求、计数照记 |
| J3-3 | 高 | 撤销保留了已经失败的标签建议任务（调用方只有 `ingest:write`），管理员重试它以后，`suggest.run` 照样把输入发给模型、写回标签 | 已修复：`suggest.run` 读到存入已撤销就结束（不调用模型）；`_store` 在存入的行锁下也核对，已撤销的不写。用例：文章还在等抓取、标签建议任务失败、只能存入的令牌撤销、管理员重试：模型收到零个请求、任务 `succeeded`、没有标签；直接调用写回也不写 |
| J3-4 | 中 | 撤销以后，管理员重试或取消一项的抓取任务会改变已撤销回执上那一项的显示（`fetching_now` 仍对它生效） | 已修复：撤销时把显示与记录不同的项（任务又排上、或又排上再取消的）都记为 `cancelled`，存入已撤销的回执按记录显示各项。用例（两篇文章，一篇抓取失败、一篇还在抓取）：撤销以后管理员重试再取消、重试再由 worker 领到，回执都不变；撤销以前管理员重试再取消的，撤销把它记为 `cancelled` |
| J3-5 | 中 | 抓取的计数按会话时区取月份，模型用量按 UTC | 已修复：`COUNT` 按 UTC 取月份（`fetching.MONTH`，与 `egress.COUNT_TOKENS` 同一个写法）。用例：非 UTC 会话（基里巴斯、洛杉矶）在 UTC 月界两边的时刻，按 UTC 的月份 |
| J3-6 | 中 | `Fri, 31 Dec 9999 23:59:60 GMT` 加闰秒溢出，抛 `OverflowError`，503 被当成处理器故障 | 已修复：溢出时取 `datetime` 能表示的最后一刻。用例：IMF 与 asctime 两种写法的单元测试；503 带这个 Retry-After 时任务 `retry_wait`、原因码 `http_503`、等一小时 |
| J3-7 | 中 | 短输入用例放宽成“每项 `succeeded` 或 `needs_action`”，普通链接全部抓取失败也能通过 | 已修复：抓取器在发请求以前就拒绝的六个输入逐项写明 `needs_action`、`FETCH_BLOCKED`（端口越界、以数字结尾的主机、非默认端口、带区域的 IPv6、IPvFuture、文档用的 IPv6 地址），其余输入的每一项都要求 `succeeded`、没有警告 |

后续待办（`test_intent_job.py` 的 `work` 夹具只跑存入与标签建议）：照办，改用 `conftest.stages`，抓取阶段由替身做。

写测试时自己发现的：J3-1 的到期用例起初用 `UPDATE api_tokens` 让令牌到期，测试卡住了：撤销在第一次核对时已经持有令牌行，那条 `UPDATE` 要等撤销结束，撤销又在等测试放开资源锁。这正是 `still_signed_in` 的设计（撤销一旦开始，撤销凭据的写入要等它），所以等锁期间能发生的只有按时钟到期、用户与工作区停用；用例改为令牌 5 秒后到期，等它过了再放锁。

ADR-050 第 2、4、5 条、代价、验收与影响的文件按上面改写。

回归：修复的文件（提交为 `c6f6b6c` 以前的同一份）上跑 `test_fetch_job.py`、`test_cancel_retry_api.py`、`test_intent_job.py`、`test_intent_retention.py`、`test_fetch.py`、`test_ingestions_api.py` 与 `tests/unit`（`uv run --frozen python -m pytest -q -W error -p no:cacheprovider …`，真实 PostgreSQL 17）：1326 个通过，退出码 0。输出 `reports/runtime/t006-mutants/s4-r3-related.out`（SHA-256 `b509cf3b908e0009445e22e8c0f8c725929dc647b15591083bb1990feebdcf60`）。`ruff check`、`ruff format --check`、`mypy`（118 个文件）通过；`verify.py` 的 docs（551）、reference（413）、design（50）、manifest（288 个文件）与 `gen_docs.py --check` 通过。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4-r3.py`（SHA-256 `af15f5e7743128d9e58ccc2fae39e83f82b50675cbcd694f56e7d8c3b889908e`）在 `3376a07` 的干净检出上逐条放回旧行为，每个变异只跑与它对应的用例：不变异时 131 个通过；12 个变异全部被抓到（J3-1 至 J3-7 各至少一个，J3-2、J3-3、J3-4、J3-5 各有两三个方面）。日志 `s4-r3-mutants-3376a07.log`（SHA-256 `afcfbaf05565adefa1ed6553ea2194bbb7e06d4fe82f9217f79e7d0bd26d8e9d`）。

第 3 轮：高、中级 7 条（第 1 轮 10 条，第 2 轮 8 条），误报 0，在减少。修复在 `504bd30`（ADR-050）、`c6f6b6c`（代码与用例）、`3376a07`（清单）。

## 第 4 轮

审核 `agent/T006-egress-proxy` 到 `256e5be`，重点是第 3 轮的修复 `770b595..256e5be`。`reports/runtime/codex-review-20261210T082531Z-r4.5yWG6C/review.json`（SHA-256 `d23d1b164f5f0c48e6e69fec06324c610fdf5c4eac2479190cc68b5c18e18b52`）：要修改，2 高 4 中（第 3 轮 3 高 4 中）。逐条核实都成立，没有误报。

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| J4-1 | 高 | `/网页` 按命令合同带 `type_hint: article`，`kind_of` 用提示盖过 `classify_url` 的“视频”，存入任务照类型排抓取：YouTube 的播放页回 `text/html`，`video/` 的过滤不起作用，整页存成 WARC，违反 D09 | 已修复：链接按 `url_kind.json` 是视频网站的播放页时不排抓取，不论请求把它说成什么类型（`pipeline` 的 `fetched` 多一个条件）。用例：`https://www.youtube.com/watch?v=abc` 带 `type_hint: article`，没有抓取任务、没有原件，项 `succeeded`、类型仍是 `article` |
| J4-2 | 高 | 同一次存入里写了两遍的新链接：第二项经 `_join` 调 `_merge`，把 `user_revision` 加到 2，撤销的 `TRASH` 因此不回收它；两个来源都是这次存入的，使用者也没改过 | 已修复：`TRASH` 的条件改为 `user_revision` 等于 1 加上这次存入合并进它的项数（状态 `duplicate`、指向它的项）。用例：同一链接写两遍，撤销以后资源进回收站；另外由使用者改过一次的留下 |
| J4-3 | 中 | `_leased` 等任务行（`FOR SHARE`）没有上限：撤销拿着任务行、在等资源锁时，抓取线程一直等，`_Deadline` 只能关套接字、打不断数据库的等待，一次抓取可以远超 30 秒 | 已修复：抓取器把截止时刻交给 `sending`（`fetch.Sending` 多一个参数），`_leased` 把剩下的时间设为这个事务的 `lock_timeout`，等不到（`55P03`）就按 `timed_out` 结束这次抓取（暂时失败，照样重试）。用例：总时限调成 5 秒，第二跳等任务行时测试拿着它不放，抓取在锁还被拿着时返回 `Retry("timed_out")`，第二跳的地址没有收到请求 |
| J4-4 | 中 | 每一跳的 `sending` 只核对数据库里的租约，不看 worker 已经置位的 `lost`：worker 按自己的时钟认定租约丢失、数据库里还有效的窗口里，第二跳照样发出 | 已修复：`_leased` 取到任务行、核对租约以后也看 `lost`，置位就 `LeaseLost`。用例：第一站压着重定向时置位 `lost`，第二跳没有收到请求，结果 `Drop` |
| J4-5 | 中 | 管理员重试失败的抓取，worker 领到以后、计数（改回项）以前退出，回收把任务记为 `retry_wait`/`lease_expired`；管理员再取消，`fetching_now` 只认错误码为空的取消，这一项又显示“需要处理” | 已修复：`job_code` 为空或 `lease_expired` 都显示 `cancelled`；受阻以后被取消的任务带着抓取的原因码（不会是 `lease_expired`），项照记录显示。用例：重试、领到、租约过期、回收（任务 `retry_wait`、`lease_expired`，回执显示处理中）、管理员取消：worker 一个周期前后，回执都是 `partial`、这一项 `cancelled`，不再发请求 |
| J4-6 | 中 | WARC 只写 token 形式的字符集名称：`charset="ISO_8859-2:1987"` 这样含冒号的合法名称被丢掉，阅读器失去解码的依据 | 已修复：不是 token 的名称写成带引号的字符串（引号与反斜杠转义，RFC 9110 第 5.6.6 节），含 ASCII 可见字符与空格以外的字符时仍不写。用例：站点回这个字符集时记录里是 `text/html; charset="iso_8859-2:1987"`；`warc_record` 的五种名称（token、冒号、引号与反斜杠、非 ASCII、控制字符） |

后续待办（T057 接入工作区配额时，让 `fetch_requests` 的上限约束抓取的放行）：照办，属于 T057。

写代码时自己发现的：J4-4 起初在取任务行以前、以后各看一次 `lost`；以后那一次已经覆盖前一次（取行期间置位的也看得到），前一次去掉。

ADR-050 第 1、2、3、4、5 条，代价与验收按上面改写。

回归：修复的文件（去掉 J4-4 多余的那次检查以前）上跑 `test_fetch_job.py`、`test_cancel_retry_api.py`、`test_intent_job.py`、`test_intent_retention.py`、`test_fetch.py`、`test_ingestions_api.py` 与 `tests/unit`：1338 个通过，退出码 0；去掉以后在 `c165276` 上再跑 `test_fetch_job.py` 与 `test_intent_job.py`：280 个通过。都是 `-W error`、真实 PostgreSQL 17，输出 `reports/runtime/t006-mutants/s4-r4-related.out`（SHA-256 `fd6720e9b82059c32e313356217e7074cf42ad3bbbe522beb529c95780fe16ad`）。`ruff check`、`ruff format --check`、`mypy`（118 个文件）通过；`verify.py` 的 docs（551）、reference（413）、design（50）、manifest（288 个文件）与 `gen_docs.py --check` 通过。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4-r4.py`（SHA-256 `b792e3e9354b1da993422f7d6398588952cacd140358bd0ba3ba49b08a35549d`）在 `c165276` 的干净检出上逐条放回旧行为，每个变异只跑与它对应的用例：不变异时 12 个通过；8 个变异全部被抓到（J4-1 至 J4-6 各至少一个，J4-3、J4-6 各两个方面）。日志 `s4-r4-mutants-c165276.log`（SHA-256 `ae560eee498e3dbbd1e61d06926176c61c64b1d326d8f95109ec58f4edaeda9e`）。

第 4 轮：高、中级 6 条（第 1 至 3 轮 10、8、7 条），误报 0，在减少。修复在 `92e00ea`（ADR-050）、`e652c03`（代码与用例）、`c165276`（清单）。

## 第 5 轮

审核 `agent/T006-egress-proxy` 到 `21f144a`，重点是第 4 轮的修复 `256e5be..21f144a`。`reports/runtime/codex-review-20261210T085123Z-r5.NOAvV0/review.json`（SHA-256 `f78e38723eeb45158f0cce552147ec94a179e5705cb0e9abf2e6e8005019e377`）：要修改，1 高 3 中（第 4 轮 2 高 4 中）。逐条核实都成立，没有误报。

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| J5-1 | 高 | 只按最初的链接判断视频网站：普通短链接重定向到 `youtube.com/watch`，播放页回 `text/html`，`video/` 的过滤不起作用，整页存成 WARC；同一播放页直接收藏只留元数据，经短链接收藏却留整页，违反 D09 | 已修复：每一跳在发出以前（`_leased`）按 `url_kind.json` 判断要去的地址，是视频网站的播放页就不发，按 `unwanted_media` 结束（与回复是视频相同：只留链接）。用例：第一站把请求重定向到 `www.youtube.com:{端口}/watch?v=…`（测试解析到本机的第二站），第二站没有收到请求，任务结束、没有原件 |
| J5-2 | 中 | 请求发出以后 worker 认定租约丢失，站点随后回 403（或 503、视频），`except` 分支直接返回 `Block`（或 `Retry`、`Done`），跳过失租的检查；数据库里租约仍有效的窗口里，`_write_back` 照写 | 已修复：抓取的结果不论是页面、拒绝还是失败，都先看 `lost`，置位就 `Drop`，什么都不写；失败的去向挪到 `_unfetched`。用例：回复到来时置位 `lost`，403、503、`video/mp4` 三种回复都得到 `Drop`，任务、项与资源不变 |
| J5-3 | 中 | 管理员重试失败的抓取，worker 在读记录或计数的事务里出错，任务记为 `retry_wait`/`handler_error`；管理员再取消，`fetching_now` 只认错误码为空与 `lease_expired`，这一项又显示“需要处理” | 已修复：`handler_error` 与 `lease_expired` 一样算作还没有把项改回的抓取，被取消以后显示 `cancelled`。用例：J4-5 的用例按两种情况参数化（worker 不在了，租约过期后回收；处理器出错，`_counted` 抛错后 `worker.cycle` 记为 `handler_error`），回执都是 `partial`、这一项 `cancelled` |
| J5-4 | 中 | 等锁的用例分不出“剩下的时间”与“每一跳重新计时”：第一跳没有受控地用掉一段时间，第二跳即使拿到完整的 5 秒也得到同样的结果 | 已修复：用例的第一站在压着重定向以后先等 1 秒，记录交给 `_leased` 的截止时刻与每次设的 `lock_timeout`：两跳的截止时刻相同，每次设的值不超过当时剩下的时间，第二跳的值小于 4 秒 |

写代码时自己发现的：测试站点收到没有请求行就关闭的连接时（抓取器在发请求以前放弃的连接）读到空行，在服务线程里抛错、日志里留下回溯；站点读到空的请求行就不再处理（`tests/security/test_fetch.py` 的 `Site`）。

ADR-050 第 1 至 5 条、代价与验收按上面改写。

回归：修复的文件（提交为 `ed2c7bc` 的同一份）上跑 `test_fetch_job.py`、`test_cancel_retry_api.py`、`test_intent_job.py`、`test_intent_retention.py`、`test_fetch.py`、`test_ingestions_api.py` 与 `tests/unit`（`-W error`、真实 PostgreSQL 17）：1343 个通过，退出码 0，输出 `reports/runtime/t006-mutants/s4-r5-related.out`（SHA-256 `47623783d302f99c743ff734ca34042b87bc6d71768d6ec01c5648f4c241793b`）。`ruff check`、`ruff format --check`、`mypy`（118 个文件）通过；`verify.py` 的 docs、reference、design、manifest 与 `gen_docs.py --check` 通过。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4-r5.py`（SHA-256 `4cd02771ed0faad1d46d5f5eeb1dea3c4c0e504e4a072ff58348d3299cc72709`）在 `f477449` 的干净检出上逐条放回旧行为，每个变异只跑与它对应的用例：不变异时 7 个通过；5 个变异全部被抓到（J5-1 至 J5-4 各至少一个，J5-4 两个方面：每一跳的等锁用满总时限、每一跳重新计时）。日志 `s4-r5-mutants-f477449.log`（SHA-256 `2fd2ebfde47965c12de6e1737096d0134674e3bc21fb29ad2dba96f212fcb7e9`）。

第 5 轮：高、中级 4 条（第 1 至 4 轮 10、8、7、6 条），误报 0，在减少。修复在 `f6985cf`（ADR-050）、`ed2c7bc`（代码与用例）、`f477449`（清单）。

## 第 6 轮

审核 `agent/T006-egress-proxy` 到 `90437c8`，重点是第 5 轮的修复 `21f144a..90437c8`。`reports/runtime/codex-review-20261210T090950Z-r6.vQRC2H/review.json`（SHA-256 `3f1e6d85b4025d5b05231a657d84572e31c9719cc0433cd07675cacefb458e9a`）：要修改，2 高 1 中（第 5 轮 1 高 3 中）。逐条核实都成立，没有误报。

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| J6-1 | 高 | J5-3 的用例在注入故障以后调 `monkeypatch.undo()`，撤掉了这个用例共用的全部补丁：`alone`（worker 只取本用例的工作区）与名字解析的替身；随后两次 `run()` 用真实的抓取器扫会话数据库里所有工作区，别的用例留下的待抓链接可能被领走、访问公网，违反 ADR-050 第 7 条 | 已修复：故障只在 `monkeypatch.context()` 里注入、只覆盖那一次 `worker.cycle`；随后断言 `worker._workspaces` 仍只给本用例的工作区（再跑 worker 以前，补丁被撤掉的话用例在这里失败，不会去取别的工作区的任务） |
| J6-2 | 高 | 视频网站播放页的判断在 `_leased` 里，`_exchange` 那时已经解析目标、连上站点或出口代理、做完 TLS 握手：短链接重定向到播放页、目标的名字解析不到时按 `unresolvable` 重试，用完次数显示 `FETCH_BLOCKED`；证书错误立即受阻。第 4 条要的是只留链接、成功结束 | 已修复：抓取器多一个参数 `unwanted_url`，每一跳在地址补全、通过语法检查以后、解析主机名以前问它；是播放页就按 `unwanted_media` 结束（`fetching._a_video_page`，按 `url_kind.json`）。`_leased` 只管租约。用例按“名字查得到”“名字查不到”参数化：记下抓取器解析过的名字，只有第一站的 `pages.test`；任务第一次就成功，没有原件 |
| J6-3 | 中 | 第 253 行看过 `lost` 以后，成功的结果还要建 WARC，`_kept` 可能等存入记录或资源的行锁；等的时候心跳认定租约丢失、数据库里续租其实成功（回复迟到），`STILL_HELD` 照样通过，`_write_back` 与提交前的检查都不看 `lost`，原件、项与任务一起提交 | 已修复（worker，对所有任务）：`_write_back` 开始以前看 `lost`，置位就不开事务；提交前的最后检查（`_before_commit`，在任务行锁下）也看 `lost`，置位就按失租回滚。用例：抓到网页以后，写回开始以前、写回期间（写完、提交以前）各置位一次：任务仍 `running`、项 `processing`、资源没有原件；写回开始以前置位的，写回的函数一次也没被调用 |

ADR-050 第 2 条（写回前与提交前看 `lost`，worker 对所有任务）、播放页的那一段、验收与影响的文件按上面改写；`worker.py` 的模块说明加一句。

回归：修复的文件（提交为 `c5cdd1c` 的同一份）上跑 `tests/unit`、`tests/contract`、`tests/integration`、`tests/security`（门禁 G2、G3、G4 的范围，worker 对所有任务都改了）：按门禁 G2、G3、G4 分开跑：`tests/unit` 与 `tests/contract` 836 个、`tests/integration` 385 个、`tests/security` 1949 个通过，各自退出码 0（`-W error`、真实 PostgreSQL 17）。先把四组放在一个进程里跑过一次：前 1221 个（unit、contract、integration）没有失败，`tests/security` 后段出现大片失败，是已知的 integration 与 security 同一进程互相干扰，中途停下，单独跑全部通过；那次的输出另存 `reports/runtime/t006-mutants/s4-r6-mixed.out`（SHA-256 `fe83686047b6db5a531aac45d6a4aaabc5cf8437433f8398640d9476398476a6`）。输出 `reports/runtime/t006-mutants/s4-r6-related.out`（SHA-256 `1da529d9a8ce0c6c092303e136bfb15ddfb54da0e8971b12db52e4e4cbaf6974`）。`ruff check`、`ruff format --check`、`mypy`（118 个文件）通过；`verify.py` 的 docs、reference、design、manifest 与 `gen_docs.py --check` 通过。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4-r6.py`（SHA-256 `dccb377e402ae4fab1ea97510166664dffb203ebb772d65e0198609d09f11f84`）在 `ee20d2c` 的干净检出上逐条放回旧行为，每个变异只跑与它对应的用例：不变异时 6 个通过；5 个变异全部被抓到（J6-1 一个，J6-2、J6-3 各两个方面）。日志 `s4-r6-mutants-ee20d2c.log`（SHA-256 `727b524cd2c18a937639858baecb6fbee86d7e144ac9a96d6ca75764675c6faf`）。J6-1 的变异把 `monkeypatch.undo()` 放回去：用例在断言 `worker._workspaces` 时失败，在任何 worker 周期以前，不会去取别的工作区的任务、不出本机。

第 6 轮：高、中级 3 条（第 1 至 5 轮 10、8、7、6、4 条），误报 0，在减少。修复在 `f77cf1a`（ADR-050）、`c5cdd1c`（代码与用例）、`ee20d2c`（清单）。

## 第 7 轮

审核 `agent/T006-egress-proxy` 到 `bfc79e3`，重点是第 6 轮的修复 `90437c8..bfc79e3`。`reports/runtime/codex-review-20261210T100103Z-r7.Wo3Ahf/review.json`（SHA-256 `c3b6fc9b9aadc8404c8cde7f017979864267c2c161e8a865e59ad06489378b40`）：要修改，2 高 1 中（第 6 轮 2 高 1 中）。逐条核实：三条都成立；J7-3 的后半句（连不上数据库时“丢了本次抓取的 `timed_out` 原因”）不成立，见下。

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| J7-1 | 高 | 第 6 轮在 `_write_back` 开头加的“心跳已经放弃租约就不写回”早于把处理器抛出的 `RuntimeRoleError` 交给 `_Fatal` 的分支：处理器自己的新连接发现角色能绕过行级安全、心跳这时已经置位 `lost`，worker 不停，接着领别的任务 | 已修复（worker，对所有任务）：处理器抛出 `RuntimeRoleError` 时在它自己的线程里立即记下 `_Fatal.found` 并返回，不经过写回，不论租约与步骤时限这时怎样。用例：处理器先置位 `lost`（心跳放弃租约时那样）再抛出，`worker.cycle` 抛出 `RuntimeRoleError`，任务仍 `running` |
| J7-2 | 高 | `_a_video_page` 用 `classify_url` 判断播放页，分类先在整个链接里找 `git@主机:路径`：播放页的片段（或查询）里带这样的地址就成了仓库，重定向照样请求那个播放页、存成 WARC；带 `type_hint: article` 的直接存入在 `pipeline.py` 里同一个判断，也排抓取，违反 D09 | 已修复：`links.video_page` 只按主机与路径（`url_kind.json` 的视频规则，主机按 `classify_url` 读的那样）判断，抓取器的 `unwanted_url` 与存入是否排抓取都用它。`classify_url` 不改（它把这样的链接分成仓库归分类的规则，T002 的合同向量没有这种情形；没有类型提示时这样的链接仍存成仓库）。用例：重定向的地址片段里带 `git@` 的（名字查得到、查不到）不跟随、不解析；带 `type_hint: article` 的这种链接不排抓取；`video_page` 与 `classify_url` 对 8 种链接的结果（单元测试） |
| J7-3 | 中 | `_leased` 在 `engine.begin()` 取得连接、设好工作区以后才算剩下的时间：第一跳用掉 29 秒、第二跳的连接恰好要重连时，按 5 秒的连接超时等，超出 30 秒的总时限 | 已修复一部分，其余写进 ADR：取连接以前总时限已经用完的，按 `timed_out` 结束，不取连接；取连接本身（池里的，或重连新建的）至多等 worker 的连接超时 5 秒，不在总时限里（抓取的定时器只能关 HTTP 套接字，按每一跳改连接超时要另建引擎，不值得），写进 ADR-050 第 2 条与代价。“连不上数据库时按 `handler_error` 重试、丢了 `timed_out`”不成立：那是数据库的故障，不是站点超时，记成 `timed_out` 反而误导，ADR-050 第 2 条写明按处理器出错。用例：截止时刻已过的一跳抛出 `timed_out`，引擎一次连接也没取出，站点没收到请求 |

另有一条跟进（不计入）：心跳按租约的三分之一（默认 30 秒）续租，docs/09 第 3 节写 20 秒，早于本片（T019 的 worker），不在本片改。

ADR-050 第 1 条（播放页只看主机与路径）、第 2 条（取连接以前看总时限、连接的等待不在总时限里、连不上按 `handler_error`；处理器发现角色不安全时 worker 停下）、第 4 条的播放页、代价、验收与影响的文件按上面改写；`worker.py` 的模块说明加一句。

回归：修复提交 `15b1836` 上按门禁的范围分开跑（worker 对所有任务都改了，存入也改了）：`tests/unit` 与 `tests/contract` 844 passed，`tests/integration` 386 passed，`tests/security` 1953 passed，三次退出码都是 0。输出 `reports/runtime/t006-mutants/s4-r7-related.out`（SHA-256 `f93651632af44832da406ee0a1516ae272fb48d20b1e0cf5cc596d2ad32bbda2`）。`ruff check`、`ruff format --check`、`mypy`（118 个文件）通过；`verify.py` 的 docs、reference、design、manifest 与 `gen_docs.py --check` 通过。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4-r7.py`（SHA-256 `ec5dd70c5e78678f1e142ce060b94fa87a98b87806d76b981f340bd735844afe`）在 `8db131c` 的干净检出上逐条放回旧行为，每个变异只跑与它对应的用例：未变异 16 passed；5 个变异都被杀死，没有存活。日志 `s4-r7-mutants-8db131c8.log`（SHA-256 `19541aea4c047d34fa9b58a70276abd5945a4ff503697cf79c3beaf4994a11da`）。

第 7 轮：高、中级 3 条（第 1 至 6 轮 10、8、7、6、4、3 条），误报 0（J7-3 半条不成立，不另计），第一次没有减少。下一轮（第 8 轮，上限）仍不减少就停审、做收口复核。修复在 `e46488c`（ADR-050）、`15b1836`（代码与用例）、`8db131c`（清单）。

## 第 8 轮（上限）

审核 `agent/T006-egress-proxy` 到 `cd1e31b`，重点是第 7 轮的修复 `bfc79e3..cd1e31b`。`reports/runtime/codex-review-20261210T103517Z-r8.Uq3vjl/review.json`（SHA-256 `924fc4b85f61006aa6a15acb2bb371509f48f27556de28ae9c0920218c0fba9f`）：要修改，1 高 2 中。逐条核实都成立，没有误报。

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| J8-1 | 高 | 抓取期间撤销的 `TRASH` 只看来源、`user_revision` 与标注：文章 A 还在抓取时，另一次存入的生成文章按 ADR-039 引用 A（`derived_from` 关系，A 的来源与 `user_revision` 都不变）；这时有 `resource:delete` 的撤销把 A 移进回收站，违反 ADR-040 第 1 条“不删除另一次存入也指向的资源”。`TRASH` 是本片新加的（main 上的撤销只在第一个任务以前），本片让存入在抓取期间可撤销，才有这个窗口 | 已修复：`TRASH` 另要求没有这次存入以外的资源指向它（关系的目标是它）。生成文章的存入按 ADR-039 先 `FOR KEY SHARE` 锁住被引用的资源，撤销按资源号 `FOR UPDATE` 锁住以后才判断，两者先后分明。用例：`test_a_cancel_leaves_a_resource_someone_else_has_a_hand_in[an article citing it]`，经接口存一篇引用它的生成文章（核对关系有一条、`user_revision` 仍是 1），撤销以后它仍在资料库 |
| J8-2 | 中 | 第 7 轮写进 ADR-050 的“取连接至多等 5 秒”不对：`connect_timeout` 只管新建连接，池里的连接取出时先 `pool_pre_ping`，数据库停止应答（连接没断）时这次确认没有上限 | 已改正说法（代码不变）：取连接不在总时限里；新建的至多 5 秒；池里连接的确认在数据库停止应答时没有自己的上限，与 worker 别的数据库调用一样，由看门狗在步骤时限加两次连接超时以后结束 worker 进程（`worker.py` 模块说明已有这一条），租约到期后任务回到队列。ADR-050 第 2 条、代价与 `fetching._leased` 的说明照此改写 |
| J8-3 | 中 | ADR-050 要求每一种永久失败第一次就 `blocked`，任务级的用例缺 `certificate_invalid`、`too_large`、`bad_encoding`、`bad_redirect`、`too_many_redirects`：把其中一个误加进 `TRANSIENT`，现有用例都还通过 | 已补用例：`test_any_other_failure_blocks_the_job_at_once_and_the_link_stays` 加太大（声明的长度超过 10 MiB）、写坏的 gzip、没有 `Location` 的 302、指向自己的 302（重定向太多次）；新用例 `test_a_certificate_the_system_does_not_trust_blocks_the_job_at_once`：TLS 站点用测试自己的自签名证书、抓取器只信系统的根证书，第一次就 `blocked`、`certificate_invalid`，项 `needs_action` 带 `FETCH_BLOCKED`，站点没有收到请求。ADR-050 的验收列出这些原因 |

另有一条跟进（不计入，与第 7 轮相同）：心跳 30 秒与 docs/09 第 3 节的 20 秒不一致，早于本片，留给 T019。

回归（`f5104c1`）：`tests/unit` 与 `tests/contract` 844 passed；`tests/security/test_fetch_job.py`、`test_cancel_retry_api.py`、`test_ingestions_api.py`、`test_generated_content_api.py` 330 passed；两次退出码都是 0。输出 `reports/runtime/t006-mutants/s4-r8-related.out`（SHA-256 `6ea385477c76f528f82f5bd140e06ec15bd8e37aa60413a0441af235eace4488`）。`ruff check`、`ruff format --check`、`mypy`（118 个文件）通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。

复现（变异）：脚本 `reports/runtime/t006-mutants/mutants-s4-r8.py`（SHA-256 `719f3230a64550ea31d331f944622692ccfec6253e88618babb8fe4bb9f1c4ab`）在 `1a51467` 的干净检出上：未变异 16 passed；6 个变异（去掉关系的条件；五种原因各加进 `TRANSIENT`）都被杀死。日志 `s4-r8-mutants-1a51467f.log`（SHA-256 `e27761fab25b900186bf3ca2cd3283a81de8c047f7f634e1346093f366c15bf9`）。

第 8 轮：高、中级 3 条（第 1 至 7 轮 10、8、7、6、4、3、3 条），误报 0。第 6 至 8 轮连续两轮没有减少，又到了 8 轮的上限：按 codex-review 第 4、5 条不再加轮，对第 8 轮之后的修复做收口复核（只审 `cd1e31b` 到复核时的 HEAD）。修复在 `798daf8`（ADR-050）、`f5104c1`（代码与用例）、`1a51467`（清单）。

## 收口复核

审核第 8 轮之后的修复 `cd1e31b..9f2b631`。`reports/runtime/codex-review-20261210T104936Z-rclosing.pSZCeZ/review.json`（SHA-256 `8705e0d240bccd315fbb3ddd8257efa070d18f5d3e9d17f29e8db1cc932195f8`）：要修改，1 高 2 中 1 低。逐条核实，都成立：

| 编号 | 级别 | 问题 | 核实 |
| --- | --- | --- | --- |
| JC-1 | 高 | 引用文章 A 的生成文章 B 的存入已经回 202、worker 还没建 B（`derived_from` 关系要等 `pipeline._article` 才建）时撤销 A 的存入，`TRASH` 查不到关系，A 进回收站；B 之后照样建成并引用回收站里的 A。两次都已提交的操作因 worker 先后不同得到不同结果，违反 ADR-040 第 1 条 | 成立：B 的 `source_resource_ids` 只在存入的 `raw_payload` 里，第 8 轮的用例先跑了 B 的 worker 再撤销，只覆盖关系已建的次序 |
| JC-2 | 中 | 新建的连接也可能超过 ADR-050 第 2 条说的 5 秒：`connect_timeout` 只管建连，建好以后 `db._refuse_privileged_role` 还要查一次角色、回滚，数据库这时停止应答就没有上限 | 成立（`backend/app/db.py` 的 `connect` 回调） |
| JC-3 | 中 | ADR-050 第 2 条写“租约到期后任务回到队列”，`jobs.REAP` 只把 `attempt < max_attempts` 的放回；第三次抓取随 worker 退出的，回收时 `failed`（`lease_expired`），项 `needs_action` | 成立 |
| JC-4 | 低 | 验收的“都使任务第一次就 `blocked`”把第 3 次暂时失败也说成第一次 | 成立 |

结论：收口复核没有通过。按 codex-review 第 6 条，第 4 片记为 BLOCKED，不由代理合并，转做别的任务；原因写进 `.ai/state.json` 的 `blockers`。以上 4 条没有在本分支修改（收口复核以后的改动没有审核）。

给人的选择（M1 批准时一起定）：

1. （推荐）人审过本片以后自己合并本 PR；上面 4 条由代理另开一个小 PR（叠在本片上，从第 1 轮审起）修：JC-1 撤销时也查还没建文的存入里引用它的 `source_resource_ids`，或生成文章建文时跳过回收站里的来源；JC-2、JC-3、JC-4 改 ADR-050 的说法。第 5 片以后的各片都叠在本片上，本片不合并它们都合并不了。
2. 本片不合并：第 5 片以后的 T006、T007、T008、T027、T023、T046、T060、T003、T033 都要改叠到别处重做，代价大，不推荐。

## 修复分支 `agent/T006-fetch-job-fix`（JC-1 至 JC-4，2026-12-14）

所有者不接受把带着已确认高级问题的代码先合并、再补丁（2026-12-14 的集成收敛指示）。所以 JC-1 到 JC-4 在叠在本片（`8e9ea8ae`）上的修复分支里改，修复作为一个独立的小单元从第 1 轮审起，只审 `8e9ea8ae..HEAD`，不算本片 8 轮的延长；通过以后，本片连同修复作为一个 PR 交人合并（排在 #116 之后）。这个落地方式等所有者批准。审核模型 gpt-6.3-astra、xhigh（各轮审核目录里 `codex.log` 的 `model:` 行）。脚本与原始输出在开发虚拟机的 `reports/runtime/t006s4-fix/`，不入库。

**修复 `97a1fc58`。**
- JC-1：撤销的回收判断（`TRASH`）也看别的存入在生成内容里引用的资源号（`generated_content.source_resource_ids`），文章还没建、关系还没有时也算。
- JC-2、JC-3、JC-4：只改 ADR-050 的说法，与代码一致：连上以后的角色检查没有自己的时限，由看门狗兜底；租约到期只把还有次数的任务放回，第 3 次尝试随 worker 退出的回收时 `failed`（`lease_expired`）；暂时失败到第 3 次才使任务 `blocked`。
- 修复前：新用例在本片的代码上失败，资源进了回收站（`before-fix.out`，SHA-256 `4a24ae4c6103ba7e69ce8c5aa50eeccb813efacabf03770cc3d2e105ddebd64e`）。修复后 2 个变异都被抓到（`mutants-fix.log`，SHA-256 `835f1e300036e08ba1f9f5512f1d055009c961cc3e42e04fc011e50fd69ae622`）。

**第 1 轮**（审 `8e9ea8ae..97a1fc58`；`review-r1.json`，SHA-256 `dca01496b6a440b8c127b7915739bd07356aa4ca36a5020a80426cf0be5d2171`）：高 0、中 2、低 0，误报 0。
- **R1（中）**：管理员撤销了引用方存入的首个任务以后，`getIngestion` 已显示它撤销，存入自己那一行还是 `accepted` 或 `failed`，这时它仍被当作有效引用，资源留下。成立：管理员撤销的两种用例在 `97a1fc58` 的代码上失败（`r1/before-fix.out`，SHA-256 `712420646f34c755b95a372e2a00eb756cd66525c77496d77c71c0e2ca6691c2`）。已修复（`6f1f1707`）：是否撤销按 `getIngestion` 显示的算。
- **R2（中）**：用例分不出“只留被引用的资源”与“有引用就全留”，关系检查也没有自己的用例。成立：这两个变异在 `97a1fc58` 上都存活（`r1/gap-before.log`，SHA-256 `ea8ea77b4d1f2c12b15715541a4b66eb290dbeebe4171b2406e9829a84e96e53`）。已修复（`6f1f1707`）：加上一次存入建两个资源、只引用其中一个的用例，以及只有关系、没有存入引用的用例。修复后 7 个变异全部被抓到（`r1/mutants-r1.log`，SHA-256 `f93c8b6c74cb2183b2961ff78a928bb90e67fe7a16d7c7913396649eebc2edbc`）。
- 后续待办（不在修复差异里，早于本次修复）：ADR-050 第 5 条锁的先后顺序的说法；第 2 条看门狗的说法可以区分正常超时退出与兜底终止。

**第 2 轮**（审 `8e9ea8ae..6f1f1707`，重点 `97a1fc58..6f1f1707`；`review-r2.json`，SHA-256 `2e501878fb034d2e6592ad6fdb645eaea0ebcbf0de12ad1faec7819abd92866a`）：高 0、中 2、低 0，误报 0。
- **R2-01（中）**：引用检查是对工作区全部存入的关联子查询，撤销新建的每个资源都把每个存入的内容重读一遍，而撤销这时拿着锁。成立，实测（`r2/probe_r2_01.py`，SHA-256 `4853a56d1b533b4556f5c30d5c11943a94551e89c2717de8829e8724a7b92bb8`；输出 `r2/probe.out`，SHA-256 `b12ce9a9fc3e83b3815bbb6e217082c1669f46a357b5e9e5e343be34e8b229f5`）：PostgreSQL 17 上 800 个各带 64 KiB 正文的生成存入、200 个候选资源，旧写法 1.41 秒、176 万次缓冲读取；改为每次撤销在物化的 CTE 里只取一次引用的资源号、只读还没建文的存入以后，6.5 毫秒、8.8 千次。已修复（`a4759fc2`）。
- **R2-02（中）**：用例分不出“包含”与“相等”；首个任务失败以后重试、还没建文的存入也没有用例护住。成立：这两个变异在 `6f1f1707` 上都存活（`r2/gap-before.log`，SHA-256 `bfa20b11cb557003807d2f50d00ba22742d98abb13c33b5d9c2051b120928c93`）。已修复（`a4759fc2`）：一篇文章引用三个资源里的两个；JC-1 的用例加上重试以后的情形。
- 修复以后先跑的 8 个变异里，“已撤销的存入也算引用”存活（`r2/mutants-r2.log`，SHA-256 `263d03bde04ba931275d86bb6fc351100c892dbb2fd1c820c866a1f4f91a1acf`）：使用者撤销时它的首个任务也一并撤销，只看任务就把它排除了。只有存入的任务记录按保留期被清掉以后，才只剩存入自己的状态能说明它已撤销，于是对照用例加上这种情形（只改用例）。重跑后 8 个全部被抓到（`r2/mutants-r2b.log`，SHA-256 `1b99f4d1f29b06bf8a3c06d27bca62c61ffc8398919abb1e9c2714af19f50154`）。
- 后续待办：ADR-050 原有的验收把管理员重试以后抓到与撤销成功写成一件事，用例其实是两个独立的情形。

**第 3 轮**（审 `8e9ea8ae..a4759fc2`，重点 `6f1f1707..a4759fc2`；`review-r3.json`，SHA-256 `044693098b09144760eb97ed00569140ca9aa5b29ffb59b87d83451f9125e619`）：高 0、中 2、低 1，误报 1。三轮的高、中级条数依次是 2、2、2，按 codex-review 第 5 条（第 k 轮 ≥ 第 k−1 轮 ≥ 第 k−2 轮）不再加轮：改完本轮的意见以后，对修复差异做一次收口复核。
- **R3-01（中）**：撤销执行完 `TRASH`、还没提交时，另一个会话受理一条引用该资源的生成存入并回 202；撤销随后提交，资源进了回收站，那篇文章建成以后引用的是回收站里的资源。判为误报，不改。证据：这个交错的结果与“先撤销、后受理”的先后完全相同。受理时的检查（`_cited`）只看资源是否属于本工作区、是否不是密文，不看它在不在回收站，所以撤销先提交时，这条存入照样被受理。建文时（`pipeline._article`）按资源是否还在取被引用的资源，回收站里的也算在。两个请求在时间上重叠，排成哪个在先都可以，结果与其中一种先后一致。ADR-050 说的“谁先谁后结果相同”，指存入在撤销以前已受理时，撤销与建文的先后；在撤销以后才受理的存入，资源本来就已经在回收站里。
- **R3-02（中）**：撤销时引用方存入的首个任务已失败、还没重试（之后才重试）的情形没有用例。成立：把任务失败也当作撤销的变异在 `a4759fc2` 上存活（`r3/gap-before.log`，SHA-256 `a0c3d3f0f1c557a7a32d55d770c5c96793e9ed428b01650526433be7c8267a34`）。已修复（`a19d8c4f`）：JC-1 的用例加上这种情形，撤销以后资源留下，重试建成的文章引用它。
- **R3-03（低）**：`CASE` 的条件与分支各取一次引用数组，注释与 ADR 说“每个存入的内容只读一遍”说过了头。成立，随本轮的修复一起改（`a19d8c4f`）：去掉 `CASE`，直接展开。请求的模式保证这个字段是列表，没传时没有这个键，展开得到空集。说法也收窄为“每次撤销只取一次，不按资源逐个重取”。
- 修复以后 9 个变异全部被抓到（`r3/mutants-r3.log`，SHA-256 `6e1ca6782e66e4615bfefa87ce85e09f0308a138851569f93aa90303b5c6be02`）。

**收口复核**（只审 `a4759fc2..a19d8c4f`；`review-closing.json`，SHA-256 `bf970bca4a3e97d5ef586a2e175cfe8767c644a8f0bfd2dd1574ece452f6f855`）：通过，高 0、中 0、低 0。后续待办 1 条：数据库只约束 `raw_payload` 是对象，以后如果有绕过请求模型的写入，`source_resource_ids` 是 null、标量或对象时直接展开会报错，写法不规范的 UUID 也可能对不上；现在仓库里没有这样的写入路径。

结论：修复分支审核通过，受审的提交是 `a19d8c4f`。本片收口复核时的 BLOCKED（JC-1 至 JC-4）由这个修复解决；按所有者的要求，本片连同修复作为一个 PR、排在 #116 之后交人合并，这个落地方式等所有者批准。

**影响范围内的检查**（`a19d8c4f` 的内容；开发虚拟机，`tv-pg17`）：
- `tests/unit` 加 `tests/contract` 844 个通过；`test_fetch_job`、`test_cancel_retry_api`、`test_ingestions_api`、`test_generated_content_api` 339 个通过。
- ruff、`ruff format --check`、mypy 通过；`verify.py` manifest 与 docs（551 个）通过；`gen_docs.py --check` 与 `check_contract_adr.py` 通过。
- 原始输出 `r3/run-r3.out`，SHA-256 `8bfb278c54d52240228d91ba6c6ee2aee0179d1eba310244f2f8f627df2e8a98`；前两轮的同样检查见 `r2/run-r2.out`（SHA-256 `f809693684e8e0e2eccc25b414d92a0cc38ca24a95509642a64e2ee865900072`）与 `r2/rerun-r2.out`（SHA-256 `8eb40f1f6f7c36f1c478b3e453d59492178aeda8c849caecf70324029e01e157`）。
- 完整门禁等本片连同修复合入 main 以后，在最终候选提交上跑。

**门禁（本片连同修复，合入 #116 的 `823a9794` 以后）**（`e1ac8d0f`，工作树干净，包含 main 与第 1 至 3 片；开发虚拟机，PostgreSQL 17 容器 `tv-pg17`；脚本 `reports/runtime/t006s4-landing/final-gates.sh`，SHA-256 `1918180a2d2aae3e1a922c819c78a11e7c6a2af2ecc21d29b36af17d3c4c5b59`，输出 `final-gates.out`，SHA-256 `09ae19ffa2442f00ccf2b1e75c94e836760fb1ac975249cd5a96e9caf55bc688`）：
- `verify.py` 六档：manifest、docs（551 通过）、reference（413）、design（50）、db（31）、prototype（56）都通过；`check_contract_adr.py --base origin/main` 通过。
- `run_gates.py --established`：退出码 0，G0、G1、G2、G3、G4、G6 PASS（G1 761 + 3，G2 844，G3 386，G4 187，G6 1968；final-gates.sh 全程 2030 秒）；`gates.json` 的副本 `reports/runtime/t006s4-landing/gates-e1ac8d0f.json`，SHA-256 `10424ba7fa1715912832e8ce780e967da58ec41b0f807927f3eb886e8d1649a9`。
- `approvals.py` 退出码 0（没有违规）；`checkpoint.py` 退出码 0（continue）。

`.ai/state.json` 去掉本片的 BLOCKED（已由修复解决），下一步改写为当前的收敛顺序。第 1 至 3 片合并以后本分支再合并 main；最终候选提交上的 G0、规格校验与 GitHub CI 的结果写在 PR 的说明里。

**GitHub CI 在 `4d87e7c2` 上没有通过（运行 49429176801），修复 `cd8b6416`**（2026-12-14）：
- G0、授权核验、G1/G2、G4 通过。`G3 PostgreSQL 17 与 G6 安全` 作业有两个问题：G3 的集成测试 1 个失败（`test_identity.py::test_a_save_takes_the_resources_there_already_in_the_order_a_model_call_does`，5 个任务线程里抛出 KeyError）；G6 跑到作业的 40 分钟时限被取消。
- G3 的原因：`tests/integration/test_database_isolation.py` 在同一个测试库里重跑 `validation/test_database_live.py` 的用例，这些用例插入了 5 个 payload 是自己写的 `fetch` 任务。从本片起，集成测试的 worker 带上了抓取阶段，并且在每个工作区领取到期任务；这些任务每次运行都抛出 KeyError，最后一次尝试的失败钩子 `_fetch_failed` 在任务线程里再抛 KeyError，测试因此失败。本机跑得快，重试的退避还没到期 `test_identity.py` 就结束了，所以没有暴露。这是测试之间的隔离问题，不是产品缺陷：入队时 `check_payload` 要求两个字段都有。
- 修复只改测试：`test_database_isolation.py` 的 `db` 夹具在模块结束时，删除本模块运行期间新建的工作区里的任务。
- 证明：探针 `reports/runtime/t006s4-ci/probe_left_jobs.py`（SHA-256 `b8ca2530c1232d4a1222faa2daae1d463b8a854d5695750576b9c13fa42bc58f`）由 `repro.sh`（SHA-256 `820dda2f9f396aaf77d9fc408dfdbc4bc7f41feba9da4d2262cd7340253ac6b6`）复制进 `tests/integration` 跑一次，跑完删除，不提交。它接在这个模块后面运行，做两项检查：看还剩几个读不了的 `fetch` 任务；让带抓取阶段的 worker 把每个任务的每次尝试都马上跑完。
  - 修复前（`4d87e7c2`）：2 个失败，剩 5 个，5 个 KeyError，与 CI 相同（`repro-before.out`，SHA-256 `a1ad53a3808c0a7f35410c4f76383914bc472c69db50941307c8262d650998fd`）。
  - 修复后：33 个通过（`repro-after.out`，SHA-256 `b050efc6bd05c9c2acf50c784fc431afc13f3d05fa1491076c75f5d6e8966f2d`）。
- 影响范围内的检查：`tests/integration` 386 个通过；ruff、格式、mypy 通过（`checks.out`，SHA-256 `2396dba23f16b39f64c2fc651bc57c74b799b6f19a789505dd7c852e3cd44e65`）。改动只在一个测试夹具里，不另做审核，记在这里。
- G6 的时限：G3 与 G6 在 GitHub 上合计用时 24–30 分钟（#114 至 #116）。这次的运行器偏慢：G3 集成测试本机 179 秒，CI 上 272 秒；#116 是本机 171 秒、CI 上 193 秒。本片又给 G6 加了测试（本机从 792 秒到 1006 秒）。时限是护栏文件 `.github/workflows/ci.yml` 里的设置，另开 #118（40 改成 60 分钟），由人合并；本 PR 不改它。
