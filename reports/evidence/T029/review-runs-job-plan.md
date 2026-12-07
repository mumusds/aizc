# T029 ADR-041 的执行计划用例（跟进小片）审核记录

ADR-041（PR #70，人合并）给 `ai_runs` 加了部分索引 `ai_runs_job`，它的“测试”一段要求：关闭顺序扫描时，探测读这个任务的运行的执行计划使用这个索引；PR #70 的说明补充：在启用行级安全的运行角色下，`ai_runs_job` 的 Index Cond 同时含 `workspace_id` 与 `job_id`。本片补这条用例。分支 `agent/t029-runs-job-plan` 从 main 开出，合上 #70 的分支（`33c45db`），只能在 #70 进 main 之后开 PR。

Codex（GPT-6.2-Astra，只读）审核 `33c45db...HEAD`。第 1 轮只改测试，effort high；第 2 轮起改了产品查询，用 xhigh。审核合同 `reports/runtime/t029-plan-review/contract-<轮>.txt`（第 2 轮起是同一份，SHA-256 `8fb5b5c14632248e3c4ee758fe697225dcf99d2477679e6f761a2f4681c36ec4`）。

本片的改动：
- `tests/security/test_egress_probe.py`：`test_a_job_s_runs_are_found_by_the_workspace_and_the_job`。用例自建一个数据库（`build_database`），统计信息只来自它自己放进去的数据；按 worker 的运行角色、设好工作区（行级安全）规划产品代码里读一个任务的运行的两条语句：`egress.PROBE_RUNS`（每次尝试前汇总这个任务的运行）与 `probe.DECIDED`（写回时找决定任务结局的那条运行）。先只有这个任务的四条运行、`ANALYZE`、关闭顺序扫描；再加上很长的历史（1,000 条不属于任务的运行，100 个别的探测任务各 10 条）、`ANALYZE`、按规划器的默认设置。两种状态下，计划读 `ai_runs` 的索引只有 `ai_runs_job`，没有顺序扫描，Index Cond 同时含 `workspace_id` 与 `job_id`。两种状态下 `DECIDED` 都取这个任务最早创建的 ok 运行，同一时刻的按 id 小者，两条同一时刻的运行的检查时间先按一种顺序、再对调，各读一次。
- `backend/app/ai/probe.py`：`DECIDED` 先在 `MATERIALIZED` 的 CTE 里按工作区与任务取出这个任务的运行，再按 `(created_at, id)` 取第一条。原来写成一条 `ORDER BY created_at, id LIMIT 1`，规划器可以改为顺着 `ai_runs_recent`（工作区、创建时间）往前翻整个工作区的运行，直到遇到这个任务的一条：刚 `ANALYZE` 过、运行很少的表上就是这样，整个 `test_egress_probe.py` 连起来跑时也是。取出的行不变。

## 第 1 轮

审核 `33c45db..5fe3a09`（只有用例，规划在会话共用的数据库上做），合同 `contract-1.txt`，effort high。结果 `reports/runtime/codex-review-20261207T022917Z-r1.qrEfND/review.json`（SHA-256 `3e9e95b897f0fbce531030f03ab2c1fe4382c326b03ef3afc1d238c37579b16f`）：通过，没有问题。

Claude 随后把整个 `test_egress_probe.py` 连起来跑，`DECIDED` 那一项失败：计划走 `ai_runs_recent`，按时间排好后用 `job_id` 过滤。试过几种数据形状与统计状态：`PROBE_RUNS`（汇总，没有排序取第一条）每次都走 `ai_runs_job`；`DECIDED` 在刚分析过的小表上走 `ai_runs_recent`，改成先取出任务的运行（`MATERIALIZED` 的 CTE）以后每次都走 `ai_runs_job`。这是自查发现的，修复在 `46d1069`（改 `DECIDED`；用例改为两种状态）。改了产品代码，所以再审。

## 第 2 轮

审核 `33c45db..46d1069`，重点 `5fe3a09..46d1069`，合同 `contract-2.txt`，effort xhigh。结果 `reports/runtime/codex-review-20261207T023622Z-r2.SjJx4L/review.json`（SHA-256 `6c3aea32594734c3f291387ef1ab859e2d3d211a14136f4947e7ae78f5bdd806`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 几种情况共用会话的数据库：按参数顺序，`PROBE_RUNS` 的长历史那一项留下 2,000 条运行，`DECIDED` 的“小表”那一项再 `ANALYZE` 时统计信息包含它们，“小表”状态取决于之前跑过什么，测不出已知的回归 | 成立 | `d9f1043`：用例自建数据库，先少量运行、分析、关闭顺序扫描，再加历史、分析、默认设置，四份计划收齐后一次断言；两种状态下都核对 `DECIDED` 取出的行 |

## 第 3 轮

审核 `33c45db..d9f1043`，重点 `46d1069..d9f1043`。结果 `reports/runtime/codex-review-20261207T024303Z-r3.fpkZWn/review.json`（SHA-256 `c582c39c128640e7c00c8e5ee1062a174f0e2f1a5fe016b4d27aa3278248ecdc`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 两条 ok 运行创建时间相差一分钟，`DECIDED` 的最后一个排序键改成 `id DESC` 照样通过；同一时刻的两条合格运行会写回 id 较大那条 | 成立（已有的选行用例 `test_the_result_written_is_that_of_the_run_that_decided_the_job` 也没有同一时刻的情况） | `b3c735a`：运行的 id 与创建时间都写定，两条同一时刻的 ok 运行 id 大的先插入 |

## 第 4 轮

审核 `33c45db..b3c735a`，重点 `d9f1043..b3c735a`。结果 `reports/runtime/codex-review-20261207T024717Z-r4.9UhXo8/review.json`（SHA-256 `455fda6bb95217fc6b3a72055a69896f54897cba023386076dd19e09a43f1f7f`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | 预期的那条恰好 id 最小、检查时间最早，`ORDER BY id` 与 `ORDER BY created_at, checked_at` 都选出同一条 | 成立 | `c1aaa2f`：最后创建的 ok 运行 id 最小、检查最早；同一时刻的两条里 id 小的检查较晚 |

收敛检查：第 2、3、4 轮的高、中级都是 1 条，不再加轮，对第 4 轮之后的修复做收口复核。

## 收口复核

审核 `b3c735a..c1aaa2f`，合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261207T024948Z-rclosing.kQPnSY/review.json`（SHA-256 `3b6e4c26e6be53d983063730f64eee34a093d32f31fd6ea5d9c633fa97fbf2e4`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 中 | 新数据下，`ORDER BY created_at, checked_at DESC` 又选出预期那条 | 成立 | `0d4998d`：两条同一时刻的运行的检查时间先按一种顺序、再对调，各读一次 `DECIDED`，两次都要 id 小的那条和它当时的时间 |

## 收口复核之后的第 1 次复核

审核 `c1aaa2f..0d4998d`。结果 `reports/runtime/codex-review-20261207T025202Z-rclosing.slxOwF/review.json`（SHA-256 `082152811172a09a73228d8b3b56ed7d14b2ee04219f1d415616a40fc13ceba9`）：通过，没有问题。

## 变异

脚本 `reports/runtime/t029-plan-review/mutants.sh`：每个变异改产品查询或建表脚本，只跑这条用例，然后复原。`5fe3a09` 上去掉索引、索引只含一列的三个变异只在终端看过，没有留日志；之后每批都有日志。

| 批 | 提交 | 变异 | 结果 | 日志 SHA-256 |
|---|---|---|---|---|
| 1 | `46d1069` | m1–m5 | 全部抓到 | `mutants.log`，`0610dc846f9628d2a34cbaa065c89a749a501e010d6c5cce04e24cfc6301da0a` |
| 2 | `d9f1043` | m1–m5 | 全部抓到 | `mutants-3.log`，`96db82dfe00874f158390feddada952735f2e14bf9f1dcf2f2a67f639575d8c2` |
| 3 | `b3c735a` | m1–m7 | 全部抓到 | `mutants-4.log`，`c447db3d060e908351d33345669f672da6a762485b24bc10d29c73f9400158ca` |
| 4 | `c1aaa2f` | m1–m9 | 全部抓到 | `mutants-5.log`，`ff9395ecdd66df66896a7a33798847396505229cc97037ea1bee79836b9eae5b` |
| 5 | `0d4998d` | m1–m10 | 全部抓到 | `mutants-6.log`，`47b38befc371ac2339b386162db5bcc5fd62d6f391c7198ce2715f748121db45` |

变异：m1 `DECIDED` 恢复成一条 `ORDER BY created_at, id LIMIT 1`；m2 CTE 去掉 `MATERIALIZED`；m3 去掉 `ai_runs_job`；m4 索引只含 `job_id`；m5 索引只含 `workspace_id`；m6 同一时刻取 id 大的；m7 取最后创建的；m8 只按 id；m9 同一时刻按检查时间先后；m10 同一时刻按检查时间倒序。每批第一行是不改代码的基线，都通过。

## 验证

- `scripts/run_gates.py`（`--established`）在 `c1aaa2f` 的独立检出上退出码 0：G0、G1（372 + 3）、G2（723）、G3（352）、G4（142）、G6（1292）全部 PASS，工作区干净。`gates.json` 在 `reports/runtime/t029-plan-review/gates-c1aaa2f/20261207T025006-gates/gates.json`，SHA-256 `be08155db04e881997aadc3a156dd5e144ebb4294c9cb86d3654c8a301cb5e48`。
- `0d4998d` 只改了这条用例：`test_egress_probe.py`、`test_probe_worker.py`、`test_ai_probe_api.py` 合跑（`-W error`）302 个通过，退出码 0（`probe-files-0d4998d.log`，SHA-256 `c5e17166e72eb76e8589b359918982ccda5ea1b28883e8792316fd80bd1ef5e8`）。
- 环境：本机 PostgreSQL 17 容器 `tv-pg17`。原始结果在主检出的 `reports/runtime/t029-plan-review/`，不进版本库。

## 结论

收口复核之后的第 1 次复核通过（高、中级：第 1 轮 0，第 2、3、4 轮各 1，收口复核 1，复核 0）。最后受审的提交是 `0d4998d`，之后只有本记录与 README 的提交。#70 进 main 以后，合并 main、按 merge-pr 验证、开 PR（产品 PR，代理合并，需要 CI）。
