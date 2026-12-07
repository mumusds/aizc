# T029 第 4 片（第 3 子片第 2 部分前一半，4c-2a）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本部分改任务的写回与租约回收）审核 `bf7a70d...HEAD`（4c-1 合并后的 main）。审核合同在 `reports/runtime/t029-4c2a-mutants/contract-<轮>.txt`，含拆分、取锁顺序、本部分的取舍、T029 的验收与 ADR-036 第 6 条相关部分的原文。

本部分的改动（ADR-036 第 6 条：任务的终态由当前持有租约的 worker 或回收器按运行决定；回收器对宽限期内的在途运行等待）：
- `backend/app/jobs.py`：任务类型可以声明 `ends`，返回 `Verdict`（`succeeded`；`failed` 带错误码，可带 `under_way`；`waiting`）。
  - worker 的失败写回（`fail`）对有 `ends` 的类型先锁任务行，在同一个事务里问它：`succeeded` 让任务成功；`failed` 让可重试的失败不再重试、以运行的错误码失败（最后一次尝试也一样）；不可重试的失败保留处理器自己的错误码；没有结论或 `waiting` 照原来的失败处理。
  - 回收器只对最后一次租约过期的任务问 `ends`：先 `FOR NO KEY UPDATE SKIP LOCKED` 锁住仍是同一租约、已过期的任务行（别处持有就留到下一轮，完全不等）；`waiting` 或带 `under_way` 的 `failed` 留到下一轮；`succeeded` 用 `SUCCEED_EXPIRED`；`failed` 带码以那个码失败；没有结论是 `lease_expired`。还有尝试次数的过期任务照旧回到 `retry_wait`，不问 `ends`。
  - 一个类型不能同时有 `when_failed` 与 `ends`。
- `backend/app/ai/probe.py`：`ai_probe` 的 `ends`（`_ends`）在任务行锁下用出口的 `PROBE_RUNS` 读运行：有 `ok` → 成功；有 `failed` → 失败，带第一条失败运行的错误码，另有宽限期内在途运行时带 `under_way`；只有在途运行 → `waiting`；否则没有结论。
- `backend/app/worker.py`：模块说明补上回收器等待的例外。
- 结算一条探测运行先锁任务行（4c-1），所以处理器最后一次读运行之后才结算的运行，写回在任务行锁下看得到。

审核之前：变异 `spec1.json`（21 个，在 `c72479c` 上跑）19 个被抓到（`batch1/mutants.log`，SHA-256 `dd2d252133a2efacf8712c0718b8558d0511db090b24aab814ce39d47df62030`）。没抓到的两个：
- `reap-lock-waits`（回收器锁任务行时去掉 `SKIP LOCKED`）：等满 `REAP_LOCK_TIMEOUT`（200ms）后结果相同。`4978d0c` 补了一条用例：别处持有任务行时，旁观连接核对没有会话在等这把锁。这个变异随即被抓到（`spec2.json`，`batch2/mutants.log`，SHA-256 `647f96e686a53998e1ec939e183f5317699aa125a93666a4f9696f2656cb0a60`）。
- `reap-succeed-unexpired`（`SUCCEED_EXPIRED` 去掉“租约已过期”的条件）：等价变异。同一事务已用 `LOCK_EXPIRED` 在行锁下核对过期，别人无法续租，这个条件不改变结果；保留它与 `FAIL_EXPIRED` 对称（合同的取舍里写明）。

回归命令（`tests/unit tests/contract`、`tests/integration/test_jobs.py`、`test_worker.py` 与 `tests/security` 下的出口、设置、探测各文件，`-W error`）在 `4978d0c` 上退出码 0，1700 个通过（`regress-r0.log`，SHA-256 `0743f9c6a7d4c61086341d0418d9c55f5230fa00ecdecc74fbf7c63001d12c2d`）。

## 第 1 轮

审核 `bf7a70d..4978d0c`，合同 `contract-1.txt`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261205T080155Z-r1.NXHt9O/review.json` | `4b77fd6cbf091ee125114cab6f11f8de264970043c88b7f31c57cc78d99f633f` | 0 高 3 中 |
| B | `reports/runtime/codex-review-20261205T080157Z-r1.lwdj7v/review.json` | `8e30c8f004796dbbd72d7a0fc444c8ae2df5a6e072ba71dbfb932155f7d19c10` | 0 高 3 中 |

A 与 B 各 3 条，其中 2 条两边都报了（结算测试的等待可能是心跳的、不等待测试本身可能挂住），A 另有 1 条（宽限期内超过调用时限），B 另有 1 条（可重试与还有尝试次数没分开）。捕获—再捕获估计总数 3×3/2 = 4.5，合起来见到 4 条，没看到的大约 0 到 1 条。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | 回收用例的在途运行只有 0 秒与 100 秒：`_ends` 把宽限期错设为 0 也能通过（A） | 成立 | 加运行已 75 秒（超过 30 秒调用时限、在 60 秒宽限期内）的用例：任务仍 `running`、不在回收结果里 |
| R1-02 | 中 | 结算测试的 `waited_for` 认任何被持锁者挡住的会话，心跳续租也锁同一任务行；断言在子线程里，失败了测试照样通过（A、B） | 成立 | 用 `before_cursor_execute` 记下写回线程自己取任务行锁的连接的 PID，只在这个 PID 被持锁者挡住时才算等到；是否等到带回测试主线程断言，10 秒到时也提交 |
| R1-03 | 中 | “回收不等待”用例的轮询没有截止时间，回收若在设置锁超时前阻塞，测试与回收互相等待、挂住整组测试（A、B） | 成立 | 轮询以单调时钟 10 秒为界，`finally` 里先释放行锁、再有界 join，按释放前记下的状态判定 |
| R1-04 | 中 | `fail` 的用例都是 `max_attempts=3`，`retryable` 为真时 `again` 也为真：把条件写成 `again`，最后一次可重试失败会丢掉运行的错误码而用例照样通过（B） | 成立 | 加 `max_attempts=1` 的三种结论：没有结论 → `failed boom`，成功 → 成功，失败带码 → `failed its_own` |

修复在 `76efaab`。`tests/integration/test_jobs.py` 与 `tests/security/test_probe_worker.py` 193 个通过；ruff 与 mypy 退出码 0。回归命令在 `76efaab` 上退出码 0，1704 个通过（`regress-r1.log`，SHA-256 `0fbbc8134f2ed55c702737f5e6eea657313a52866ff3d47fc3bad01be5b0e8ee`）。

## 第 2 轮

审核 `bf7a70d..76efaab`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261205T081055Z-r2.4WUt2O/review.json`（SHA-256 `492dd82f9bcc29e760e77b3c37dec15ed8e5177bef44a11d4736e8d39b9f4f4b`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 探测层“结算持有任务行时回收器留到下一轮”的用例在持锁线程里同步调用 `reap`：去掉 `SKIP LOCKED` 只多等 200ms，用例照样通过；阻塞若在设锁超时前，`finally` 也执行不到 | 成立 | 回收在后台线程跑，持锁一方以 10 秒为界观察有没有会话被自己挡住，`finally` 先提交结算再有界 join；保留提交后下一轮成功的断言 |
| R2-02 | 中 | 回收用例每次最多一条运行；交换 `_ends` 里 `ok` 与 `failed` 的判断顺序，现有用例全部通过，已有成功运行的探测会被判失败 | 成立 | 加用例：同一任务一条 `ok`、一条 `failed`，两种先后，回收后都成功 |

修复在 `2f0d987`。变异（`spec3.json`，在 `2f0d987` 上只跑 `test_probe_worker.py`）5 个全部被抓到：写回不问 `ends`、写回先读后锁、回收锁任务行时等待、探测忽略 `ok`、探测先判 `failed` 后判 `ok`（`batch3/mutants.log`，SHA-256 `d11bc24adeabb97f0bd7e19c848b2426fd5d91c22dbd0aba0182f2009b68b8c2`）。回归命令在 `2f0d987` 上退出码 0，1706 个通过（`regress-r2.log`，SHA-256 `c8382c8d1288afbaf9b01e22b35529adad1141f3a82d3606906f5852bfb77c47`）。

收敛：第 1 轮 3 个（每份），第 2 轮 2 个。

## 第 3 轮

审核 `bf7a70d..2f0d987`，合同 `contract-3.txt`。结果 `reports/runtime/codex-review-20261205T081806Z-r3.AVvTZu/review.json`（SHA-256 `9f2391a291172d5b249e41cac538211bc56791ee7b1f358fc3da77666ee1c34b`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 一条运行已 `failed`、另一条仍在宽限期内在途时，`_ends` 先返回 `failed`，回收器把任务判为失败；在途那条随后结算为 `ok`，任务也改不回来。ADR-036 第 6 条：“尝试次数已经用完的探测，只要还有在途的运行在宽限期内，就不判失败” | 成立 | `Verdict` 加 `under_way`；探测的 `failed` 在另有宽限期内在途运行时带上它；回收器把带 `under_way` 的 `failed` 与 `waiting` 一样留到下一轮，`succeeded` 照样立即成功；worker 写回照旧以失败收尾（持有租约的 worker 按“已有 `failed` 就记为失败”判定，与预留、最后一跳一致，写进合同的取舍）。用例：连续两轮回收，第一轮任务仍 `running`；之后在途那条结算为 `ok` → 成功，或宽限期过去 → 以失败运行的错误码失败；jobs 层加 `under_way` 的结论 |

修复在 `d6e92bd`。变异（`spec4.json`）5 个全部被抓到：回收忽略 `under_way`、`under_way` 盖过成功、探测从不或总是带 `under_way`、写回遇到 `under_way` 不按失败收尾（`batch4/mutants.log`，SHA-256 `1c0b77e5758c31cfffd7a10dc306deb934c67e171064d3d9eccb0cb37325a1a2`）。回归命令在 `d6e92bd` 上退出码 0，1711 个通过（`regress-r3.log`，SHA-256 `168477c0b0243a354d416929e9552a321e945d4bb7e38ef4ca42e1567eaabfac`）。

收敛：3、2、1。

## 第 4 轮

审核 `bf7a70d..d6e92bd`，合同 `contract-4.txt`（写进了 `under_way` 与上面的取舍）。结果 `reports/runtime/codex-review-20261205T083004Z-r4.o9uTvA/review.json`（SHA-256 `fdedcb7df0dec2412e0ce669b782e1aeba8c397b72f2752bbab6a72fa65dd0ce`）：0 高 1 中，1 条后续意见。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | R2-02 的两组用例只交换运行的创建时间，没交换结算顺序，也没有真实结算记下的 `checked_at` | 成立（用例的缺口；回收器读的是 `bool_or(ok)`，与顺序无关） | 两条运行按固定顺序建立为在途，按两种顺序结算，`checked_at` 取数据库的 `clock_timestamp()`，先断言后结算的确实是另一条 |
| 后续意见 | — | `backend/app/worker.py` 的模块说明仍说只要有 worker 在跑，任务不会在租约过期后保持 `running` | 成立 | 补上例外：探测的运行在宽限期内在途时，回收器留着它 |

修复在 `8e31e25`。`test_probe_worker.py` 与 `tests/integration/test_worker.py` 141 个通过。回归命令在 `8e31e25` 上退出码 0，1711 个通过（`regress-r4.log`，SHA-256 `67855aa57c0ec1b11dee5af68b097f6350ee792f0ab5820fdab745a8591c7079`）。

收敛：3、2、1、1。

## 第 5 轮

审核 `bf7a70d..8e31e25`，合同 `contract-5.txt`。结果 `reports/runtime/codex-review-20261205T084343Z-r5.HxJCjl/review.json`（SHA-256 `c3fe7e4d6a74d2c47b5e86c7b1031a25fdd616e591b0727a9e4e916e67cd23ae`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01 | 中 | R4-01 的用例先让租约过期、再结算两条运行；说明里说的是到期前已结算（ADR-036 第 6 条：运行已成功、worker 写回前退出） | 成立（用例的缺口） | 先领取最后一次尝试，两条运行在租约有效时结算，再按数据库的 `clock_timestamp()` 让租约此刻到期，断言两个 `checked_at` 都早于到期时间，然后回收、任务成功 |

修复在 `4facd15`。`test_probe_worker.py` 83 个通过；ruff 与 mypy 退出码 0。

收敛：3、2、1、1、1。第 5 轮不少于第 4 轮、第 4 轮不少于第 3 轮，按收敛检查停审，做收口复核。

## 收口复核

只审 `8e31e25..4facd15`（第 5 轮之后的修复），合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261205T085120Z-rclosing.UmXUj9/review.json`（SHA-256 `2a6c3526797f218cf5624faa3e625a108481de42ef04d551317759fb0853f067`）：0 高 1 中，不通过。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01（收口） | 中 | 两次结算之后无条件把 `lease_expires_at` 改成数据库当前时间，再与新值比较：结算发生在租约过期之后（改回 `expired_last_claim`，或 6 秒租约在结算前用完），用例照样通过 | 成立 | 模拟过期的 `UPDATE` 只命中仍是 `running`、按数据库时间租约仍有效的任务行，`RETURNING id` 断言命中 |

回归命令在 `4facd15` 上退出码 0，1711 个通过（`regress-c1.log`，SHA-256 `638421b6f8ee1197b6a0a135dc124e656afbbbddce7a48a72a5b64651c2f9eaf`）。

修复在 `09a9bec`。把这条用例改回先过期再结算（`spec5.json`，`batch5/mutants.log`，SHA-256 `84658064c9dc1c1c1fe59ced7a5d1a292dcee70a23a6e88577630868377d351e`），用例失败，即被抓到。

## 收口复核之后的第 1 次复核

只审 `4facd15..09a9bec`。结果 `reports/runtime/codex-review-20261205T085830Z-rclosing.pTmtyk/review.json`（SHA-256 `9ab935cd63127bbfb5804303bb5dff0a7e896202a9a67b542ebb8e6f428c13e7`）：通过，没有问题。

## 结论

5 轮（高、中级 3、2、1、1、1）后按收敛检查停审，收口复核 1 个中级，修复后第 1 次复核通过。可以合并。
