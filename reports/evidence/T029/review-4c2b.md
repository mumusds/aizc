# T029 第 4 片（第 3 子片第 2 部分后一半，4c-2b）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本部分改任务结束时的写回）审核 `8c951bd...HEAD`（4c-2a 的最后一个提交，PR #75）。审核合同在 `reports/runtime/t029-4c2b-mutants/contract-<轮>.txt`，含拆分、取锁顺序、本部分的取舍、T029 的验收与 ADR-036 第 6 条“结果”“写回”的原文。

本部分的改动（ADR-036 第 6 条“写回”：探测结果写在 `provider_configs.capabilities` 的 `probe` 键里：是否正常、检查时间、任务 id、运行 id、指纹）：
- `backend/app/jobs.py`：有 `ends` 的任务类型可以声明 `ended`（没有 `ends` 时 `register` 拒绝）。任务最终结束时，在结束它的同一个事务里、持有任务行锁、任务行已写成终态之后调用：`complete` 在 `SUCCEED` 之后；`fail` 的 `ends` 分支在结果不是 `retry_wait` 时；回收器在 `SUCCEED_EXPIRED` 或 `FAIL_EXPIRED` 确实改了任务行之后。`ended` 抛出的异常让这次结束整体回滚。
- `backend/app/ai/probe.py`：`ai_probe` 的 `ended`（`_record`）：
  - 以 `provider_changed` 结束的任务不写（`ENDED_AS`、`KEEPS_HEALTH`）。
  - `DECIDED` 取与任务终态一致、`checked_at` 是固定时刻的第一条运行（按 `created_at`、`id`）；没有就不写。
  - 取 `provider_configs` 的表锁（`ROW EXCLUSIVE`）与条目行锁（`FOR NO KEY UPDATE`），在等待上限 `RECORD_LOCK_WAIT`（调用时限加 5 秒；事务里已经设了更短的，例如回收器的 200ms，就用它）内用 `NOWAIT` 轮询（第 5 轮之后的写法，见下文），按 `app.ai.fingerprint` 重新算出指纹，不等于载荷里的版本就不写。
  - `RECORD` 只在已存的 `(checked_at, run_id)` 更小时覆盖；不是这里写下的形状（五个字段缺一个或类型不对、时间不是固定时刻）算更旧；`capabilities` 不是对象时换成只含结果的对象。

审核之前：变异 `spec1.json`（26 个，在 `0e6a362` 上跑）20 个被抓到（`batch1/mutants.log`，SHA-256 `def53e64308eca1f7c8bfa11dc478bd1fbb9101517186ec3e04cff90c870ec7e`）。没抓到的 6 个：决定运行取最晚的、不看结果、不看任务、不查时间；回收器的 200ms 被写回的等待覆盖；`capabilities` 不是对象。`f053d53` 补了三条用例（决定任务的运行、回收器等条目行不超过它自己的等待、`capabilities` 不是对象），6 个随即都被抓到（`spec2.json`，`batch2/mutants.log`，SHA-256 `8f7049d599bcab4d04705c6d30f585ee7ac13f0afa93b301c2d425958955a997`）。

回归命令（`tests/unit tests/contract`、`tests/integration/test_jobs.py`、`test_worker.py` 与 `tests/security` 下的出口、设置、探测各文件，`-W error`）在 `f053d53` 上退出码 0，1744 个通过（`regress-r0.log`，SHA-256 `5dba40237b8cbc26fc01a02f5239ed3ee2d9a88899ee362924a799c2b3008871`）。

## 第 1 轮

审核 `8c951bd..f053d53`，合同 `contract-1.txt`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261205T105522Z-r1.zq5sy2/review.json` | `ebdbda9b5420b578f5dc135ae2ea88be3783f1a8a19adba0ca7a0973c9454cef` | 0 高 3 中 |
| B | `reports/runtime/codex-review-20261205T105526Z-r1.ktCb9S/review.json` | `ac9622bf6a90fab6aae83ccd5130e663c64c85f197748daf8f693fb7f19d3a8d` | 1 高 2 中 |

A 与 B 各 3 条，其中 2 条两边都报了（残缺记录、`now` 这类相对时间），A 另有 1 条（回收器等锁的测试），B 另有 1 条（`provider_changed`）。捕获—再捕获估计总数 3×3/2 = 4.5，合起来见到 4 条，没看到的大约 0 到 1 条。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高（B）/中（A） | `RECORD` 只核对已存记录的 `checked_at` 与 `run_id`：缺 `healthy`、`job_id`、`version` 的残缺记录，排序键不小于这次的就挡住完整结果，与合同“缺字段算更旧”不符（A、B） | 成立 | 五个字段都合规才算这里写下的结果（`WRITTEN_RESULT`：`healthy` 布尔、`checked_at` 固定时刻、两个 id 为 uuid、`version` 为 64 位小写十六进制）；“只覆盖更旧的结果”用例加 7 种残缺形状 |
| R1-02 | 中 | `pg_input_is_valid` 接受 `now`、`infinity`：`DECIDED` 会把 `now` 当成收尾事务的开始时间，旧结果盖掉更晚的；已存的 `infinity` 挡住以后一切结果（A、B） | 成立 | `_time_in`：时间必须是数据库写进 JSON 的形式（日期、时间与时区偏移），`DECIDED` 与 `RECORD` 共用；用例加 `now`、`infinity`、不带偏移的时间，两边各有 |
| R1-03 | 中 | 回收器等锁的用例只断言整轮少于 2.5 秒，把 200ms 放宽到 1 秒也通过（A） | 成立 | 用例在锁条目行之前读同一连接的 `lock_timeout`，断言两轮都是 `200ms` |
| R1-04 | 中 | 处理器以 `provider_changed` 结束、旧尝试的运行在写回前结算为 `failed`，条目又改回原样时，`_record` 照写 `healthy=false`，违反“`provider_changed` 不改条目的健康状态”（B 的 R1-03） | 成立 | `_record` 在任务行锁下读任务的错误码，`provider_changed` 不写；`settling_first` 照结算给 ok、failed 记下 `checked_at`，并可在同一事务里把条目改回；4c-2a 的那条用例断言 ok 写入、failed 保留原有结果 |

跟进意见（不算本部分缺陷）：
- A：基点的 `PROBE_RUNS` 按第一条 `failed` 运行取错误码，不看 `checked_at`；第一条失败运行的时间被改坏、第二条有效且错误码不同时，任务的错误码与写下的 `run_id` 出自不同运行。只发生在绕过出口写坏的数据上，记在 README。
- B：基点的 setAISettings 仍拒绝改模型身份或删除只被 `ai_runs` 引用的条目；ADR-036 第 7 条要求运行记下模型身份后放开。出口已经记下身份（`result.model`），放开留给 T029 的后续一片，记在 README。

修复在 `6c827b7`。
撤销每项修复的变异（`spec3.json`，4 个，在 `6c827b7` 上跑）全部被抓到（`batch3/mutants.log`，SHA-256 `62930ac1d339e5cf906233a995d6d9e73d7466b89a8fc3ab3b61604c2ca0c5cb`）：记录只核对两个字段、时间只用 `pg_input_is_valid`、`provider_changed` 照写、回收器的等待改成 1 秒。

## 第 2 轮

审核 `8c951bd..6c827b7`，合同 `contract-2.txt`（补上第 1 轮的修复与两条取舍：`max_cost_exhausted`、`budget_exhausted` 遇到失败运行照写；`settling_first` 现在记下 `checked_at`）。审核结果 `reports/runtime/codex-review-20261205T110531Z-r2.beWbf9/review.json`（SHA-256 `2f0ba94de8efea6ad61da449b0c8200bf5c3f4113fa9097f4db44cb5538dfc10`）：0 高 3 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | `9999-12-31T23:59:59-01:00` 合乎格式，也是 PostgreSQL 能表示的固定时刻，换到 UTC 是公元 10000 年；`DECIDED` 把它作为 `timestamptz` 交给 psycopg，构造 Python `datetime` 失败，worker 与回收器每次都选中它，任务停在 `running` | 成立 | `DECIDED` 返回运行记下的原文，`RECORD` 原样写进 `probe.checked_at`，只在 PostgreSQL 里转成 `timestamptz` 比先后；用例：UTC 年份超出上下界的两个时间，任务结束，记录里是原文 |
| R2-02 | 中 | worker 写回的等锁用例把上限设为 500ms，却不核对实际的 `lock_timeout`：实现把 worker 也固定为 200ms 时照样通过 | 成立 | 共用的 `lock_waits` 记下每次写回设置前与锁条目行时同一事务的 `lock_timeout`：worker 两次都是 `0` → `500ms`，回收器两轮都是 `200ms` → `200ms` |
| R2-03 | 中 | 回收器的等锁用例在持锁的线程里同步调用 `reap`：等待若退化为不限时，测试自己永远等不到释放 | 成立 | 回收在后台线程里跑，持锁一方最多等 2.5 秒，`finally` 里先释放再有界 `join`，结果带回主线程断言 |

跟进意见：`worker.py` 模块说明仍把“宽限期内有在途运行”写成过期任务留在 `running` 的唯一例外；回收器等不到条目行时也会留到下一轮。随本轮修复改写说明。

修复在 `14b0cac`。撤销这些修复的变异（`spec4.json`，4 个，在 `14b0cac` 上跑）全部被抓到（`batch4/mutants.log`，SHA-256 `abf889e0ec2238ce604c98c7d71227258cb6574b7f79594869300efb6a9568aa`）：`DECIDED` 又交出 `timestamptz`、只用一个参数、worker 的等待固定 200ms、等待不限时。

## 第 3 轮

审核 `8c951bd..14b0cac`，合同 `contract-3.txt`。审核结果 `reports/runtime/codex-review-20261205T112047Z-r3.ksMdGl/review.json`（SHA-256 `b9d95981aac0fc6a87eb5f549089f27d35157dece5d60b282388a3542292c34e`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | `lock_timeout` 对每次等锁分别计时：条目行被几个事务以 `FOR SHARE` 同时持有（几个最后一跳）、先后释放时，回收器每次等待都不到 200ms，加起来却超过 | 成立（还会有新的 `FOR SHARE` 不断加入，等待可以更长） | 锁条目行的语句在保存点里、以同样的上限作为 `statement_timeout` 运行；超时就回到保存点，再试一次 `NOWAIT`，仍被持有就抛 `LockNotAvailable`，与一次等待超时一样。回收器照旧只把 `55P03` 留到下一轮、其他错误照旧抛出（先在 `jobs` 里把 `57014` 也当作被持有，T001 收口复核的用例 `test_reaping_leaves_a_held_row_to_the_next_round_but_raises_any_other_database_error` 随即失败，改用这个办法）。拿到行以后设回原来的 `statement_timeout`。用例：两个 `FOR SHARE` 的持有者，回收器在等的那个 1.4 秒时释放，另一个之后，回收在 2.8 秒内结束、任务留到下一轮；`lock_waits` 加上写结果时 `statement_timeout` 已设回 |
| R3-02 | 中 | 只认四位年份：PostgreSQL 把 UTC 下的公元 10000 年写成 `10000-01-01T00:59:59+00:00`，公元前写成 `… BC`，这两种都被当成不合法，漏写结果或让旧结果盖掉更新的 | 成立 | 年份至少四位、可带 ` BC`；用例：运行记成这两种时原样写进条目；条目上存着公元 10000 年的结果时挡住较早的，公元前的被覆盖 |

修复在 `87e79f7`。撤销这些修复的变异（`spec5.json`，6 个，在 `87e79f7` 上跑）全部被抓到（`batch5/mutants.log`，SHA-256 `f6570eeee286640f630fe27e4b494f9bc02131f1315792a106d89255d3e057cd`）：去掉语句时限、超时照样抛出、不回到保存点、不设回 `statement_timeout`、年份只认四位、不认 ` BC`。回归命令在 `87e79f7` 上退出码 0，1763 个通过（`regress-r3.log`，SHA-256 `58b81f04833bae3f6674a92813d8a2db032a98a37bbab410ca5459ff2b6e53c6`）。

## 第 4 轮

审核 `8c951bd..87e79f7`，合同 `contract-4.txt`。审核结果 `reports/runtime/codex-review-20261205T114017Z-r4.WHOPth/review.json`（SHA-256 `7ee0701695b3879657f716ed1fc4d80fc8663f1556d98679ae74f8fefd0f068b`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | 最后一次 `NOWAIT` 只对行锁不等，查询仍要取 `provider_configs` 的表锁：维护事务持有 `ACCESS EXCLUSIVE` 时，第一次在语句时限处取消，重试又等一轮 `lock_timeout`，表锁在这期间释放的话回收器超过上限后照样提交 | 成立 | 先单独 `LOCK TABLE provider_configs IN ROW SHARE MODE`（一次等待，受 `lock_timeout` 约束），再在剩下的时间内取行锁；`NOWAIT` 那次表锁已经在手。用例：维护事务持表锁超过回收器的等待（2 秒）0.6 秒，回收在释放前结束、任务留到下一轮 |
| R4-02 | 中 | `57014` 也是 `pg_cancel_backend` 主动取消的码：管理员在回收器等条目时取消查询，也会回到保存点重试，原始的取消被吞掉 | 成立 | 只有语句跑满它的时限（按单调时钟从发出算起）才算超时；提前取消的原样抛出。用例：回收器在等条目行时被取消，`reap` 抛出 `57014`，任务仍 `running`、条目不变，下一轮正常收尾 |

修复在 `5b82593`。撤销这些修复的变异（`spec6.json`，2 个，在 `5b82593` 上跑）全部被抓到（`batch6/mutants.log`，SHA-256 `b844e8892626abe7bbc67a30b24674f93fc44dd0602e4d1cf96d69cc394b0697`）：去掉单独的表锁、提前取消也当作超时。回归命令在 `5b82593` 上退出码 0，1765 个通过（`regress-r4.log`，SHA-256 `eba49fc1e6f36f78e8986b9a2b8c7032e06c36eb64367872aa303c0bc0e8a93e`）。

## 第 5 轮

审核 `8c951bd..5b82593`，合同 `contract-5.txt`。审核结果 `reports/runtime/codex-review-20261205T115618Z-r5.UCJuYN/review.json`（SHA-256 `07888b2a910f8b608cfda2bae87e28c61287a0341e2174f63063708a8722b495`）：0 高 3 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01 | 中 | 先取的表锁是 `ROW SHARE`，与建索引的 `SHARE` 兼容；最后那条 `UPDATE` 要的 `ROW EXCLUSIVE` 与 `SHARE` 冲突，会再等一次：行锁等 150ms、`UPDATE` 又等 150ms，每次都不到 200ms，加起来超过回收器的上限 | 成立 | 一开始就取 `UPDATE` 要的 `ROW EXCLUSIVE`。用例：建索引的事务持 `SHARE`、最后一跳持条目行 `FOR SHARE`，行在等待上限内释放、表锁在上限之后释放，回收在上限内结束、任务留到下一轮 |
| R5-02 | 中 | 表锁那一步在保存点之外：连接的 `statement_timeout` 比回收器的 `lock_timeout` 短时，维护事务持表锁先触发 `57014`，`jobs.reap` 只跳过 `55P03`，整轮回收中断，同一工作区别的过期任务也收不了尾 | 成立 | 见下面的轮询做法：取锁全都 `NOWAIT`，不在数据库里等待，`statement_timeout` 不会因锁被占而触发。用例：回收器连接的 `statement_timeout` 为 1 秒、等待上限 2 秒、维护事务持 `ACCESS EXCLUSIVE`，这个探测留到下一轮，同一轮里另一个过期任务照常以 `lease_expired` 收尾 |
| R5-03 | 中 | 按客户端收到异常时的耗时区分取消与超时不可靠：取消在上限前送达、错误回包晚到上限之后，就被当成超时改去重试，原本的 `57014` 变成 `55P03`，甚至让已取消的写回继续提交 | 成立 | 去掉按耗时推断的分支：只有 `NOWAIT` 明确返回的 `55P03` 才在截止时间内重试，`57014` 一律原样抛出。用例：把锁条目行的查询放慢，在数据库端取消它，`reap` 立即抛出 `57014`，任务仍 `running`、条目不变 |

收口修复（针对第 5 轮）：取锁改为在等待上限内轮询。每次在保存点里先 `LOCK TABLE provider_configs IN ROW EXCLUSIVE MODE NOWAIT`，再 `SELECT … FOR NO KEY UPDATE NOWAIT`；只有 `55P03` 且未到截止时间才回到保存点（同时放掉这次取到的表锁）、退避（20ms 起翻倍，最多 200ms，不超过剩余时间）再试；截止时最后一次的 `55P03` 原样抛出，其他错误一律原样抛出。第 3、4 轮的保存点加 `statement_timeout` 与按耗时判断的做法整体去掉。原来靠 `pg_blocking_pids` 判断“在数据库里等着”的三条用例改写：条目保存那条改为看到写回的一次尝试被 `55P03` 拒绝再提交；R3-01 的两个持有者按自己的时钟先后释放；R4-02 换成上面 R5-03 的用例。`lock_waits` 换成记下 `_wait_for_record` 给出的秒数（worker 两次 0.5，回收器 0.2）。

修复在 `e19ea37`。撤销这些修复的变异（`spec7.json`，8 个，在 `e19ea37` 上跑）全部被抓到（`batch7/mutants.log`，SHA-256 `346367c8a236d770cdf81bf0b9ad5a8d985d40633579184b2c4ee35f0a95ed31`）：表锁退回 `ROW SHARE`、去掉表锁、表锁或行锁改回在数据库里等待、任何错误都重试、不设截止时间、忽略事务里更短的等待、被拒后不回到保存点。回归命令在 `e19ea37` 上退出码 0，1767 个通过（`regress-r5.log`，SHA-256 `f52efa2c25073e19c14869d159e284bbf9e1ee9e3a01a219dee5e8d1e39db845`）。

收敛：4、3、2、2、3。第 5 轮不少于第 4 轮、第 4 轮不少于第 3 轮，按收敛检查停审，做收口复核。

## 收口复核

只审 `5b82593..e19ea37`（第 5 轮之后的修复），合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261205T120901Z-rclosing.WWx1zg/review.json`（SHA-256 `76d2405a8c97501c998a58432c891b07f43c81e85d8357ff49d7e8583d8af728`）：0 高 3 中 1 低，不通过。复核确认 R5-02、R5-03 的异常处理已修好。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 中 | 截止时间只在收到 `55P03` 时检查：还有余量时回滚、退避，线程晚醒（例如 200ms 上限、持有者 250ms 释放、线程 350ms 才醒）就在截止之后再试一次并拿到锁，整个等待期间都被占着的条目照样在本轮写回 | 成立 | 退避醒来后、下一次尝试之前再看一次时钟，已过截止时间就原样抛出刚才的 `55P03`。用例：替换 `probe` 的 `time.sleep`，让第一次退避睡 0.3 秒并在其间放开条目行，回收器不再尝试、任务留到下一轮，行查询只试了一次 |
| C-02 | 中 | 第 5 轮的组合用例一直占着 `SHARE` 表锁，所有尝试都停在表锁那一步，走不到行锁；即使表锁与行锁各有一个完整的上限也能通过 | 成立 | 保留原用例，补上相反的顺序：表锁在回收器被拒之后、1.2 秒时释放（上限 2 秒内），行锁占到上限之后；回收在 2.8 秒前结束、任务留到下一轮 |
| C-03 | 中 | 取消用例在 5 秒上限刚开始时就取消，`5b82593` 按耗时判断的旧逻辑同样原样抛出；它出错的是截止之后才收到 `57014` 的情况 | 成立 | 补一条：上限 200ms，回收器连接的 `statement_timeout` 为 0.5 秒，没有人占着条目行，行查询被放慢（`pg_sleep`），截止之后被语句时限取消；`reap` 原样抛出 `57014`，行查询只试了一次 |
| C-04 | 低 | `ROLLBACK TO` 保留目标保存点，下一次又建同名保存点，持续争用时嵌套的子事务越积越多 | 成立 | 保存点在进入循环前建一次，每次被拒后回滚到它，成功时释放一次 |

修复在 `637cf97`。撤销这些修复的变异（`spec8.json`，3 个，在 `637cf97` 上跑）全部被抓到，各自由对应的用例抓到（`batch8/mutants.log`，SHA-256 `2ab29d2be589dad59b4d2435cd7ab4772895a2315abc6de4b7ff5eac70f982d0`）：退避醒来不看时钟、行锁从取到表锁起另算完整上限、截止之后收到的 `57014` 再试一次。回归命令在 `637cf97` 上退出码 0，1770 个通过（`regress-c1.log`，SHA-256 `3330c4ad49c5bbad0c28d847c47af7b70e9b2ef620c9b82a75bcc43ee7fbd9aa`）。

## 收口复核之后的第 1 次复核

只审 `e19ea37..637cf97`，合同 `contract-closing2.txt`。结果 `reports/runtime/codex-review-20261205T123144Z-rclosing.ELuDdG/review.json`（SHA-256 `549908f56e7ab609dec645b23b71048457c0ba656cb84f8ce7c1647c93ecdb8e`）：0 高 1 中，不通过。复核确认退避晚醒与保存点复用的修复符合约定。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C02-01 | 中 | C-02 的用例只记下表锁曾被拒，回收器在第一次表锁冲突时就放弃本轮也能通过 | 成立 | 用例同时记下锁条目行的每次尝试，在下一轮之前断言行被试过且每次都是 `55P03` |

跟进意见（不阻塞）：开始计时之后、第一次尝试之前还有两次往返（读 `lock_timeout`、建保存点），第一次尝试本身不看截止时间。这一次尝试是 `NOWAIT`，不在数据库里等待，所以至多比上限多一次往返；记为已知边界。

修复在 `76d60dd`（只改测试）。变异 `spec9.json`（遇到表锁冲突就放弃本轮，在 `76d60dd` 上跑）被这条用例抓到（`batch9/mutants.log`，SHA-256 `1b19f1fe76211724fa238770acdcf0c794921ecf4b6313c56b9fa88f2fa348ce`）。

## 收口复核之后的第 2 次复核

只审 `637cf97..76d60dd`，合同 `contract-closing3.txt`。结果 `reports/runtime/codex-review-20261205T124437Z-rclosing.ih7MRx/review.json`（SHA-256 `257ae43c0b715f9843a798cb94f812570e48171468dc651de356e09b6841f583`）：通过，没有问题。

## 后续待办

- 写回取锁是轮询：条目行一直有新的 `FOR SHARE` 持有者接力时可能每次都拿不到，直到等待上限，然后按锁被占用处理。第一次尝试总会发出（收口复核之后第 1 次复核的跟进意见）。两条都写进 `README.md` 的已知边界。
- `PROBE_RUNS`（4c-2a）取第一条失败运行，不看 `checked_at`；`DECIDED` 只取 `checked_at` 是固定时刻的运行。只有运行的 `result` 被绕过出口改坏时两者才会不一致，结果是不写、条目保持原样。
- ADR-036 第 7 条放开“只被运行引用的条目改模型身份、删除”，setAISettings 仍按旧规则挡住，在 4c-3 核对后放开。
- `_finish` 里 `RuntimeRoleError` 的跟进（4b-2 收口复核起的跟进意见）原定随本部分处理。本部分已超过每个 PR 约 400 行的建议（产品代码新增 181 行，测试新增 895 行，测试多是审核各轮补的并发用例），所以移到之后单独的一小片。

## 结论

5 轮（高、中级 4、3、2、2、3）后按收敛检查停审，收口复核 3 个中级、1 个低级，修复后第 1 次复核 1 个中级，第 2 次复核通过。最后受审的提交是 `76d60dd`。可以在 4c-2a（PR #75）合并后把 main 合进来，按 `merge-pr` 开 PR 合并。
