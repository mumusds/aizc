# T035 第 1 片审核记录（分支 agent/t035-api）

`cancelIngestion`、`retryJob`、`getJob` 三个接口与它们的测试（R035、R019，ADR-040）。叠在 `agent/t011-identity`（PR #54）上；审核的差异是 `agent/t035-prereq...HEAD`，`agent/t035-prereq` 是 `agent/t011-identity` 合并 ADR-040 分支（PR #58）。规则见 `.claude/skills/codex-review/SKILL.md`；接口、认证与数据，用 xhigh。合同原文（T035 的验收与步骤、OpenAPI、docs/07、docs/16、ADR-040 的接口部分与代价、已有实现的事实）在每轮的 `prompt.md` 里。

## 第 1 轮

- 审核的提交：`0f8ed62...fbc8e3a`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261204T045300Z-r1.1iiayO/review.json`，SHA-256 `3943bf8132cf242c07398849c315b80a891f1f48b1e4afa94c64da3fb1329646`

| 编号 | 级别 | 问题 | 核实 | 处理（`00047e6`） |
|---|---|---|---|---|
| R1-01 | 高 | 等锁期间被吊销或过期的访问令牌仍能撤销、重试：`still_signed_in` 只核对浏览器会话 | 成立 | `still_signed_in` 也核对令牌（`TOKEN_STILL_VALID`）；测试加令牌的情形 |
| R1-02 | 中 | 同一存入的另一个任务在排，就让已结束的存入可以撤销；`getIngestion` 只看第一个任务 | 成立 | 只有第一个任务在失败以后又排上，才算还在进行；测试：已完成、已失败的存入另有任务在排仍回 409 |
| R1-03 | 中 | 撤销与重试的 `updated_at` 用事务开始时的 `now()`，等锁期间 worker 写下的时间可能更晚，任务的时间倒退 | 成立 | 三处改用锁之后的 `clock_timestamp()`；测试两种先后 |
| R1-04 | 中 | 测试没有覆盖路径参数的格式：换成接受无连字符的 `UUID` 也能通过 | 成立 | 三个接口各四种非法写法回 422，大写的合法写法回 404 |

变异（`fbc8e3a` 之后的提交上，8 个，全部抓到）：`reports/runtime/t035-mutants/batch3/mutants.log`，SHA-256 `56aef17facef5fc0ceaded58b7b20cfcb9143a9fa4d7583804b45ab22cfaa389`。

后续待办：ADR 文字与合同引文的版本（第 3 轮前把 ADR 的最终版合进 prereq，已对齐）；`pipeline._make`、`_failed` 的失败项条件没有排除 `ITEM_FAILED`（见文末）。

高、中级条数：4。

## 第 2 轮

- 审核的提交：`0f8ed62...00047e6`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261204T050223Z-r2.5oVo30/review.json`，SHA-256 `c828108d53f67f2a5d02a7c1e55ace1375a0389a814d13fe7ddade1f75becb24`

| 编号 | 级别 | 问题 | 核实 | 处理（`689c13e`、`faa63ab`） |
|---|---|---|---|---|
| R2-01 | 高 | 等锁期间停用了用户或工作区，请求照样写入；新的请求已经会 401 | 成立 | 锁后的核对与认证问的一样：用户与工作区没有停用；测试会话与令牌各三种（吊销、停用用户、停用工作区） |
| R2-02 | 中 | 管理员取消了第一个任务以后，使用者的撤销只回 200，不把存入、其余任务与项改为撤销 | 成立 | 这种情形照常写入撤销；测试核对存入、项与另一个任务的状态 |
| R2-03 | 中 | 状态判断在锁后的认证核对之前，已失效的调用方能分辨“已撤销”与“已结束” | 成立 | 锁一拿到就核对，之后才回答找到的任何东西（包括 404）；测试持锁方改了状态又吊销会话，回 401 |
| R2-04 | 中 | 测试留下载荷为空、可以被领的 `ingest` 任务，后面的 `run_jobs` 会处理它 | 成立 | 附属任务改用没有处理函数的类型（`usage_rollup`） |

变异 5 个（`689c13e`）：`token-ignores-disabled` 没有抓到，补令牌加停用用户、工作区的用例（`faa63ab`）后重跑抓到。`reports/runtime/t035-mutants/batch4/mutants.log`，SHA-256 `170136c01653cf853c3d04aba28b6fe0873f6e1793571dc7af0fbaa4c1558aca`；`batch5/mutants.log`，SHA-256 `126adfb108ba38f3bbea73162b878582871d031b28451633b339db263e4480d1`。

高、中级条数：4、4。

## 第 3 轮

- 审核的提交：`0f8ed62...faa63ab`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261204T051023Z-r3.vosUmv/review.json`，SHA-256 `85949b8d7c8a90bcd2cd763c016e826304cb56aa7082efc90f2045c778f46e61`

| 编号 | 级别 | 问题 | 核实 | 处理（`4dd3e32`） |
|---|---|---|---|---|
| R3-01 | 中 | 共享资源的测试只核对资源与来源还在，移到回收站也能通过 | 成立 | 撤销前后资源的 `library_state`、`deleted_at`、`revision`、`updated_at` 都不变 |
| R3-02 | 中 | “撤销先提交”的测试在 worker 第一次核对租约时就失败，没有经过写回结束时的最后核对 | 成立 | 新用例：worker 过了第一次核对、开始写回以后撤销提交，写回由最后核对整体回滚，任务仍是撤销 |

之前把 ADR-040 的最终版（PR #58 的 `9d332f1`）合进 `agent/t035-prereq`（`f66f3d4`）与本分支（`81fcd89`）。变异 2 个（`succeed-unchecked`、`cancel-trashes`），全部抓到：`batch6/mutants.log`，SHA-256 `88bdfda579fbab336dac86a0b317251c4b8f23d3204a9163835fa2046c3cb138`。

高、中级条数：4、4、2。

## 第 4 轮

- 审核的提交：`f66f3d4...4dd3e32`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261204T052248Z-r4.dUZp6l/review.json`，SHA-256 `bbb7c98d88eba600f83ca7a2593f48f03eb3e35b0ccb659858c982af84baef49`

| 编号 | 级别 | 问题 | 核实 | 处理（`29db777`） |
|---|---|---|---|---|
| R4-01 | 中 | 撤销只测了附属任务在排的情形；删掉 `retry_wait` 或 `blocked`，或整个状态条件，测试照样通过 | 成立 | 七种状态逐一核对：没有结束的四种改为撤销并清空租约，已结束的三种不变 |
| R4-02 | 中 | 测试只按 OpenAPI 校验回应，没有校验请求 | 成立 | 请求按合同的操作构造（方法、路径），核对它只要求路径上的 `id`、没有请求体，`id` 按合同的格式校验；非法写法的用例先确认合同的格式也拒绝它 |

变异 3 个，全部抓到：`batch7/mutants.log`，SHA-256 `1b0c877da4be8eff238f50c6c1181a2fc3b34c9eff82d63f89b6b46f1844bd18`。

高、中级条数：4、4、2、2。

## 第 5 轮

- 审核的提交：`f66f3d4...29db777`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261204T053126Z-r5.qNRxUl/review.json`，SHA-256 `1b2d630392a019e847ebc0ff600687c9cb7a04af0e8126367693baec10700eb4`

| 编号 | 级别 | 问题 | 核实 | 处理（`c85a5ee`） |
|---|---|---|---|---|
| T035-R5-01 | 中 | 撤销的用例没有同一工作区里另一笔进行中的存入作对照：漏掉 `ingestion_id` 条件、撤销整个工作区也能通过 | 成立 | 每种状态的用例都加一笔不相干的存入（带同样状态的附属任务），撤销以后它的存入、项与任务都不变 |

变异 3 个（三条撤销语句各去掉存入的条件），全部抓到：`batch8/mutants.log`，SHA-256 `362d7f50e191a5a8d24cb1639fe8e7d2970c715a639245b9ad43f085c7dc79fb`。

后续待办指出合同引文里写错了一条已有实现的事实（说 `_make` 重新排上失败项时排除 `ITEM_FAILED`，实际不区分）。第 6 轮起引文改正：两处都不按错误码区分，M1 里逐项失败只随成功的任务提交；M2 分阶段提交时由 T006、T007 按 ADR-040 的不变式保留 `ITEM_FAILED`，不在本片。

高、中级条数：4、4、2、2、1。

## 第 6 轮

- 审核的提交：`f66f3d4...4029b61`
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T053733Z-r6.xLurPs/review.json`，SHA-256 `9e5628e1b1d8da8029f04614ad1b95379b4e566da841e9c51fe88cfc0b263b9e`

| 编号 | 级别 | 问题 | 核实 | 处理（`caaeec7`） |
|---|---|---|---|---|
| R6-01 | 中 | 撤销的认证用例只让请求等存入行的锁；认证核对挪到两把锁之间也能通过，而 worker 的心跳可以单独持有任务行 | 成立 | 加“等任务行的锁”的情形，会话与令牌各三种 |
| R6-02 | 中 | 重试的用例只有一个失败的任务；`REQUEUE` 漏掉任务的条件、把工作区里所有失败的存入任务都排上也能通过 | 成立 | 加一笔不相干的失败存入，重试并让 worker 跑完以后，它的任务与存入不变 |

变异 2 个，全部抓到：`batch9/mutants.log`，SHA-256 `fa391e70331f6ba9aea3e1cf9fa04c7118942a18902778bcb02434eac133997b`。

## 第 7 轮

- 审核的提交：`f66f3d4...caaeec7`
- 结论：changes_requested；高 1、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T054708Z-r7.XdVmzV/review.json`，SHA-256 `6d1e46e1aecd0755cb8a4e8fd93a214cbc92107a1e3ee7cd424ed48cc63e9654`

| 编号 | 级别 | 问题 | 核实 | 处理（`00ed813`、`36910c7`） |
|---|---|---|---|---|
| R7-01 | 高 | 会话的使用隔了五分钟才记（`touch_session`），记的时候等的是一个正在吊销它的事务；凭据核对读到的是吊销前的值，吊销提交后请求照样写下撤销或重新排队 | 成立 | 凭据核对改为锁住凭据那一行（`FOR NO KEY UPDATE OF s / t`）直到请求提交：正在进行的吊销先等它提交再核对，之后的吊销等这个请求；`touch_session` 不再等吊销。用户行不锁：改密码、改语言先锁用户行再碰会话行，顺序一致，不会互等。先试过让 `touch_session` 用 `RETURNING` 核对，会让退出登录与吊销自己的会话失败（它们先吊销再记使用），已放弃 |
| R7-02 | 中 | 撤销已结束存入的用例漏掉 `partial` | 成立 | 加用例：一个项成功、一个项 `ITEM_FAILED` 的存入（`partial`）撤销得 409，存入、任务、项不变（任务的断言在 `36910c7`） |

加用例“请求核对凭据时吊销正在进行”：会话（使用一小时没记）与令牌各一，撤销与重试各一，吊销提交后请求得 401，什么也没写下。

变异 3 个，全部抓到：`batch10/mutants.log`，SHA-256 `850dfc88d0c0357ec6683e93e448daa0c924941739de60fc4958a62ac2538c6f`（去掉会话核对的行锁、去掉令牌核对的行锁、让 `partial` 可撤销）。

高、中级条数：4、4、2、2、1、2、2。第 5 到 7 轮是 1、2、2，没有减少，按收敛检查停审，对第 7 轮的修复差异（`caaeec7...36910c7`）做收口复核。

## 收口复核

- 审核的提交：`caaeec7...36910c7`（第 7 轮的修复）
- 结论：changes_requested；高 1、中 0、低 0
- 原始结果：`reports/runtime/codex-review-20261204T060203Z-rclosing.RShYMA/review.json`，SHA-256 `f54eeecbb027986ec2f03cc62d55f18540503f974bc6dc44475d21c8bac107d9`

| 编号 | 级别 | 问题 | 核实 | 处理（`b8c6281`） |
|---|---|---|---|---|
| T035-C01 | 高 | 凭据核对把行锁与有效期放在同一条语句：凭据在等锁时到期、持锁的事务回滚，PostgreSQL 不再核对已经通过的条件，过期的凭据照样写下撤销或重新排队 | 成立（`app/jobs.py` 的 `LOCK` 已为租约写明同一行为） | 先用一条语句只锁凭据那一行，再用另一条语句在时钟上核对它；加用例“请求等凭据行时凭据到期，持锁的事务回滚”：会话与令牌各一，撤销与重试各一，得 401，什么也没写下 |

变异 3 个，全部抓到：`batch11/mutants.log`，SHA-256 `1d2d8106323a2c628e3d538992d2e4311728ef91c18ae7d30ac3a9dd3913789d`（锁与核对并成一条语句、先核对再锁、不锁）。

## 收口复核第 2 次：通过

- 审核的提交：`36910c7...85a5fe5`（收口复核的修复与这份记录）
- 结论：pass；高 0、中 0、低 0
- 原始结果：`reports/runtime/codex-review-20261204T060659Z-rclosing.HW71Ki/review.json`，SHA-256 `70c9474f290563a7f8314bbd082b66dee953918b9e0f186ac53ce19d7eb5f008`
- 复核未运行写库的测试（只读），也没有看到变异日志（`reports/runtime/` 不进版本库）；两者的结果与 SHA-256 记在上面各节。

受审的最后提交是 `85a5fe5`；之后只有这份记录与 `.ai/state.json`。

后续待办（不在本片）：`pipeline._make`、`_failed` 重新排上失败项时不按错误码区分；M1 里逐项失败只随成功的任务提交，所以不受影响。M2 分阶段提交时，T006、T007 按 ADR-040 的不变式保留 `ITEM_FAILED`。
