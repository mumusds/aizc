# ADR-041 审核记录（按任务查运行的索引）

合同改动，由人合并。Codex（GPT-6.2-Astra，只读，effort xhigh）审核 `37a819d...HEAD`（`37a819d` 是当时的 main）。审核合同在 `reports/runtime/adr041/contract-1.txt`：索引的用途（T029 第 4 片第 2 子片按任务汇总探测的运行）、查询的形式与行级安全、改动的文件。

改动：`database/001_initial.sql` 加部分索引 `ai_runs_job ON ai_runs(workspace_id, job_id) WHERE job_id IS NOT NULL`；`docs/26_ADR.md` 追加 ADR-041；`docs/29_REVIEW_CHANGELOG.md` 第二十四批；`MANIFEST.json` 重新生成。

## 第 1 轮

审核 `37a819d..c989b07`，合同 `contract-1.txt`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261205T013154Z-r1.LBJF29/review.json` | `f6ad63dab1d8fe4b8a8a41e66d156edc527b9c75a12b2dc3f3c5f2db51c1a4cb` | 通过，1 低，1 条后续意见 |
| B | `reports/runtime/codex-review-20261205T013158Z-r1.IBSklI/review.json` | `75b9ce04566275e95195d06c982c395e6f0ab1ea184a56a1f6d05e27a20c1d88` | 通过，1 低，1 条后续意见 |

两次报的是同一个低级问题，捕获—再捕获估计总数 1 × 1 ÷ 1 = 1。第 1 轮没有高、中级问题，审核通过。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 低 | ADR 说 `ai_runs` 只有 `ai_runs_recent` 一个二级索引，漏了 `UNIQUE(workspace_id, id)` 建的唯一索引 | 成立 | 改为“已有的索引（主键、`UNIQUE(workspace_id, id)` 与 `ai_runs_recent`）都不能按工作区与任务定位运行” |

后续意见（A、B 相同）：T029 第 4 片第 2 子片的执行计划用例要在启用行级安全的运行角色下核对 `ai_runs_job` 的 Index Cond 同时含 `workspace_id` 与 `job_id`。这个索引合并以后，在那个分支补上。

验证（在修改低级问题的提交上，本机虚拟机，PostgreSQL 17 容器 `tv-pg17`）：`.venv-docs/bin/python scripts/verify.py --profile <档>` 的 manifest、docs、reference、design、db 五档 PASS；`scripts/gen_docs.py --check` 退出码 0；`scripts/check_contract_adr.py --base origin/main` 通过。
