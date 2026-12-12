# T035 失败降级与撤销：证据

T035 在 M1 完成，当时没有写这份汇总；2026-12-08 按 M1 报告“已知问题”补写。下面依据已经入库的材料（任务表、审核记录、ADR-040、测试源码、M1 报告）补写，出处写在各处，没有重新运行测试。

## 分片

| 分片 | PR | 合并提交 | 审核记录 |
|---|---|---|---|
| 合同：ADR-040（撤销与重试一次存入，失败回执上的补救） | #58 | `83aeb91` | `reports/evidence/ADR-040/review.md` |
| 第 1 片：`cancelIngestion`、`retryJob`、`getJob` 三个接口 | #59 | `9b7532c` | `review-api.md` |
| 第 2 片：失败回执上的“重试”“放回命令栏” | #60 | `394099e` | `review-ui.md` |
| 第 3 片：重试的端到端测试 | #61 | `2d2bd18` | `review-e2e.md` |

## 验收对照

T035 的验收：“后续处理失败时（M1 用测试替身让处理任务失败，M2 接入抓取与解析后同样适用）用户的原始输入仍在并可重试；撤销一次存入不会删除其他来源也指向的资源。”

| 验收 | 证明 |
|---|---|
| 失败以后原始输入仍在，可以重试 | 接口：`tests/security/test_cancel_retry_api.py::test_a_failed_save_job_is_retried_and_makes_its_items_once`、`test_only_a_failed_job_is_retried`、`test_a_job_runs_at_most_twelve_times_however_many_retries_are_asked`；界面：`frontend/apps/web/src/receipts.test.tsx`；三个浏览器引擎：`tests/e2e/retry.spec.ts` 的“a save whose job failed for good is retried from its receipt and followed until it is made” |
| 撤销不删除别的来源也指向的资源 | `tests/security/test_cancel_retry_api.py::test_cancelling_a_save_deletes_nothing_another_save_points_to`、`test_a_cancel_keeps_each_item_s_result_already_committed`、`test_a_cancel_ends_each_job_of_the_save_not_yet_ended_and_leaves_the_others` |
| 只有同一工作区、带对应权限的调用者能撤销或重试（ADR-040 定的是工作区边界；同一工作区里不再按存入者区分，用例没有验证这一点） | 工作区：`test_another_workspace_s_save_and_job_are_not_found`（别的工作区的撤销、重试都回 404）；权限：`test_tokens_need_ingest_write_to_cancel_or_retry_and_jobs_read_to_read`；别的类型的任务不归使用者重试：`test_a_failed_job_of_another_type_is_not_the_user_s_to_retry` |

## 审核

| 分片 | 各轮高、中级条数 | 结果 |
|---|---|---|
| 第 1 片 | 4、4、2、2、1、2、2；收口复核 1 条高级，修复后第 2 次通过 | 第 5 到 7 轮没有减少，按收敛检查停审 |
| 第 2 片 | 8、7、4、4、3、2、3、3；收口复核没有通过，修复后第 2 次通过 | 第 8 轮到上限停审 |
| 第 3 片 | 2、2、2；收口复核没有通过，修复后第 2 次通过 | 连续两轮没有减少，按收敛检查停审 |

## 已知边界

- 撤销只对 worker 还没写完的存入有效，网页上没有撤销按钮。使用者的重试不清零已做的次数，一个任务一共最多做 12 次；只有管理员的重试（`admin_job_action`）把次数清零（ADR-040）。
- 失败回执上的“重试”只在提交它的账号与工作区里、第一次提交后 24 小时内、任务是 `failed` 而且次数（`attempt`）小于 12 时出现（ADR-040）。界面又更严一层：只在提交它的那次登录里出现。同一账号在同一工作区重新登录以后，即使还在 24 小时内、任务还有次数，旧回执也只有“放回命令栏”（T001 审核 R3-04 定的“同一用户的新会话不重试旧会话的回执”；`review-ui.md` R1-01；`receipts.test.tsx` 的“signed in again as the same user, a failed save of the earlier session has no retry: it can be put back”）。次数用完、过了 24 小时，或一项因数据本身失败，只有“放回命令栏”。重试的请求还没有回答时，两个按钮都不显示（`frontend/apps/web/src/receipts.test.tsx` 的“a retry whose answer is lost reads the job again: queued after all, the save is followed to its end”）；回 409 以后正在重新读任务与存入时也不显示（同一文件的“after a 409, no remedy is offered while the save read after the job has not answered”）。
- “只留链接”推迟到 T006；分阶段提交时保留 `ITEM_FAILED`，归 T006、T007（`review-api.md` 文末的后续待办）。
- `getJob` 回答的 JSON 能解析、却缺 `state` 或 `attempt` 时，重试后的回执停在核对阶段，直到回到首页。合同里这两项是必填，只有服务器出错时才会这样（`review-ui.md` 文末）。
- 删除被取消的首个任务以前，要先把取消的结局写到存入记录上，否则 `getIngestion` 会退回显示 accepted、processing 或 failed；任务行的保留期清理还没有任务号（M1 报告“留给后续任务的事”）。
