# T019 持久任务与崩溃恢复：证据

- 验收（tasks/BACKLOG.json）：“任务表用 SKIP LOCKED 领取并带租约；杀掉 worker 后租约过期由其他 worker 接管；迟到的旧结果因租约令牌不符被拒；没有永远停在 running 的任务。”
- 步骤：五种状态迁移全部带 lease_token 条件；集成测试覆盖两个 worker 并发领取不重复、kill -9 后恢复、迟到写回被拒；任务载荷只存引用。
- 依据：docs/16 第 2、3、4 节，J08（docs/03），ADR-011（管理员对任务的操作）。没有新增合同；用到的表、列、枚举都在 `database/001_initial.sql` 与 `contracts/enums.json` 里。
- 审核记录：`reports/evidence/T019/review.md`（两片逐轮的意见、核实、处理、变异检验与原始结果的 SHA-256）。

## 分片与合并

| 片 | 内容 | PR | 合并提交 |
|---|---|---|---|
| 1 | `backend/app/jobs.py`：入队（去重键）、领取（`FOR NO KEY UPDATE SKIP LOCKED`）、续租、完成、失败退避、阻塞、回收过期租约；写回在同一事务里、不持任务行锁，最后在行锁下核对租约；载荷只存声明过的引用 | #29 | `d4b375c` |
| 2 | `backend/app/worker.py`：worker 循环、心跳、单步时限、进程外看门狗、停止信号、真实进程的 kill -9 与暂停用例（J08）；第 1 片的 `complete`、`fail`、`block` 加可选的 `before_commit`；生产模板给 worker 加 `init: true`；本证据与任务状态 | 本 PR | 见 PR |

## 验收对照

| 要求 | 用例 |
|---|---|
| SKIP LOCKED 领取、带租约；两个 worker 并发领取不重复 | `tests/integration/test_jobs.py::test_concurrent_workers_take_every_job_exactly_once`、`test_a_claim_skips_a_job_another_transaction_holds`、`test_a_claim_starts_a_lease_and_counts_the_attempt` |
| 杀掉 worker 后租约过期由其他 worker 接管（kill -9，J08“从持久化阶段恢复”） | `tests/integration/test_worker.py::test_a_killed_worker_is_taken_over_from_the_last_stage_it_committed`（真实进程，两阶段：第一阶段只做一次，第二阶段由另一个 worker 第 2 次尝试完成并引用原产物，结果只有一份）；`test_jobs.py::test_an_expired_lease_goes_to_another_worker_and_the_old_result_is_refused` |
| 迟到的旧结果因租约令牌不符被拒 | `test_worker.py::test_a_paused_workers_late_result_is_refused_by_its_token`（真实进程暂停，新尝试持有有效租约时恢复旧进程，只能靠令牌拒绝）、`test_a_worker_paused_inside_its_write_back_does_not_hold_the_job`；`test_jobs.py::test_a_lease_that_ran_out_cannot_be_used_even_before_anyone_reaps_it`、`test_a_job_that_left_running_refuses_its_old_worker_even_with_its_token_left_behind` |
| 没有永远停在 running 的任务 | 每个 worker 先回收再领取：`test_worker.py::test_a_cycle_reaps_before_it_claims`、`test_jobs.py::test_reaping_ends_a_job_with_no_attempts_left`；写回、续租、处理函数都有上限：`test_a_busy_write_back_ends_with_its_transaction_after_one_lease`、`test_a_handler_past_its_step_time_ends_the_worker_and_the_job_goes_back`、`test_a_handler_stuck_in_native_code_holding_the_gil_is_killed_by_the_watchdog`、`test_a_database_that_stops_answering_an_open_connection_ends_the_worker` |
| 五种迁移全部带 lease_token 条件 | `test_jobs.py` 里续租、完成、失败、阻塞各自对旧令牌、已过期、已离开 running 的用例 |
| 载荷只存引用 | `test_jobs.py::test_a_payload_is_stored_as_its_declared_references`、`test_a_payload_with_anything_but_declared_references_is_refused` |
| 每工作区公平配额（docs/16 第 4 节） | `test_worker.py::test_a_cycle_takes_one_job_from_each_workspace`、`test_a_workspace_whose_jobs_keep_getting_stuck_does_not_starve_the_next` |

## 验证

每片合并前，都在最新提交上跑 `merge-pr` 第 3、4 步：`verify.py` 六档、`gen_docs.py --check`、`check_contract_adr.py`、`run_gates.py --established`、`approvals.py`、`checkpoint.py`。环境：Ubuntu 26.04 虚拟机，Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17。原始结果在 `reports/runtime/`，不进版本库。

| 片 | 受测提交 | 门禁 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1 | `064acb7` | G0、G1（4+2）、G2（62）、G3（129）、G6（323）PASS；`20261202T112758-gates` | `132378965bd58b1d238d66c5dd94b7be8a7333badea675cbaa3a9831fb56e577` |

第 2 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里。

变异检验：每轮修复都跑了变异检验，日志路径与 SHA-256 在 `review.md` 对应的轮次里。最后几次：第 1 片 48 处全部抓到（受测提交 `5bf354b`，`reports/runtime/mutants-20261202T091623Z-t019a-r8/mutants.log`）；第 2 片 55 处抓到 53 处（受测提交 `ce3e6fc`，`reports/runtime/mutants-20261202T131149Z-t019b-c3/mutants.log`），其余两处之后补了用例并重跑抓到，只剩一处近似等价的变异（写回开始时不查剩余时间：剩余时间为负时 PostgreSQL 拒绝负的语句超时，结果相同）。

## 审核

Codex（只读，xhigh），记录在 `review.md`。数字是每次的高、中级条数之和。

| 片 | 各轮 | 收口复核及之后 | 结果 |
|---|---|---|---|
| 1 | 7、5、3、2、3、2、2、2 | 收口复核 0 | 通过 |
| 2 | 9、8、6、6、6（连续两轮不减少，停审） | 收口复核 4；再复核 3、3、1、1、0 | 通过 |

## 已知边界（写在模块文档里）

- `jobs.py`：写回回调用 `COMMIT` 语句提前提交的部分无法撤回；任务若还有次数会重新入队，次数用完则失败。写回是项目自己的代码，不得控制事务。
- `worker.py`：写回的 COMMIT 本身仍可能等待（例如延迟约束检查等一行被锁住的数据），等待期间持有任务行锁，通过后落地；任务的栅栏是租约，由最后那条语句在行锁下核对。

## 后续待办（各有归属）

- T052：唤醒阻塞在最后一次尝试上的任务时要补回一次尝试，否则领取条件 `attempt < max_attempts` 会排除它。
- 各任务交付自己的处理函数（生产环境目前没有注册任何处理函数）：处理函数在有外部副作用之前查看 `lost`；外部请求按 docs/16 第 2 节在事务提交之后执行。
- worker 以 PID 1 误启动且 stderr 已阻塞时，拒绝启动的日志可能卡住；只在配置错误时发生，进程管理器看得到它没起来。
- T018 的后续“领取任务之前屏蔽停止信号”已在第 2 片完成：停止信号在任何线程启动之前屏蔽，每次领取之前查看。

## 偏航自检

1. 对应任务：T019。
2. 合同外新增：没有。没有新表、列、接口、命令、枚举值；`init: true` 是部署模板里的进程设置。
3. 绕开规则向量：本任务没有向量。
4. 界面令牌与文案：本任务没有界面。
5. 为了通过改测试：没有。测试的改动都是为了让用例真正覆盖要证明的行为（变异检验找出的漏洞），没有删断言或降阈值。
6. 顺手做任务外的事：没有；处理函数、调度器、管理接口、getJob 与 retryJob 留给各自的任务。
