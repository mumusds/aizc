# G6 提速：安全测试里 worker 只走有事可做的工作区（审核记录）

分支 `agent/T006-g6-busy-workspaces`，从 main `a9e6c666`（#114 合并以后）开出。只改测试设施：`tests/conftest.py` 的 autouse fixture `busy_workspaces`，新测试 `tests/security/test_walked_workspaces.py`。不改产品代码、门禁、CI 与超时。

## 起因与根因

#114 的 CI（run 49616649604）里 G6 超过 `run_gates.py` 每条命令 2400 秒的上限（退出码 124）。本机剖析（`reports/runtime/t006-landing-0aacc0ae/g6-profile/`）：

- `test_intent_job` 单独跑 31 秒，在 G6 里 184 秒；慢在一个参数化用例上，每个约 3 秒，单独跑不到 0.5 秒（`intent_job.out` SHA-256 `5c6aba56f5ffcc83510d7ecff9b5a5da63548bb3ce38cd910166f38e22eae926`；G6 的 junit 在 `final-0aacc0ae/junit-G6-1.xml`）。
- `worker.cycle` 每次对每个工作区依次 `jobs.reap` 与 `jobs.claim`；测试会话的数据库每建一个账号多一个工作区。探针插件 `many_workspaces.py`（`789945af23f08cc80bf40c154b5dbf18ffb37c7f3bf9f0749fc26a2b817d5585`）在会话开始时另加 K 个空工作区，统计 `worker.cycle` 的耗时：那 61 个用例 K=0 时 15.0 秒（cycle 176 次共 7.5 秒），K=1500 时 250.1 秒（176 次共 242.1 秒）（`workspaces-probe.out` `228c0401d021670962ab172185a68190edc3bcf8e5bcf7f2c5c9e095243439f0`）。
- 所以每个驱动 worker 的套件要为它之前所有测试建的账号付钱，G6 的时长随测试数大致平方增长。仓库里已有两处局部绕法（`test_intent_retention` 与 `test_fetch_job` 的 `alone`，前者的注释记着 CI 曾因此超过 40 分钟）。

## 修法

`busy_workspaces` 只对 `tests/security` 下用到 `live_db` 的测试生效，把 `worker._workspaces` 换成以超级用户（行级安全对应用角色隐藏别的工作区的任务）查出的工作区，打乱顺序（与产品相同）：

- 本测试开始以后新建的工作区、本测试开始以后有新任务的工作区，不论任务状态；
- 有 `queued`、`retry_wait` 或 `running` 任务的工作区：`reap` 只动 `running` 且租约已过的任务，`claim` 只取 `queued` 与 `retry_wait`，所以以前测试留下的、没有这类任务的工作区两步都不做事，略过它不改变 cycle 做的事。

测试自己设置了 `worker._workspaces` 的（`alone`）照旧用自己的。`tests/integration`（G3，含 worker 自己的测试）照旧遍历全部工作区。产品的 `_workspaces` 不改：任务表有强制行级安全，跨工作区只列有任务的工作区要改合同，且产品里工作区数少，不值得。

## 审核

- 第 1 轮（`main..a66d59f3`，xhigh，gpt-6.3-astra：审核目录 `codex-review-20261216T051932Z-r1.pg9yf9` 的 `codex.log` `model:` 行；启动脚本 `reports/runtime/g6-busy/review-r1.sh` `b57629f887e447f74ec542aae4f44fc0260f41e1c7a465952e6b681e8a73f5a7`；`reports/runtime/t006-review/g6-r1.json` `010e3fd7398ad5ecedb08a9ca2904c1388f61089c33af0f356536bb18162a4de`）：0 高 1 中 0 低。
  - **F01（中）** 只按状态筛，测试自己的工作区在任务被取消以后也被略过：`test_generate` 的丢失任务用例、`test_cancel_retry_api` 的取消用例不再经过真实的 claim，CLAIM 回归成也取 `cancelled` 时发现不了。核实成立。修复 `27a953aa`：fixture 在测试开始时记下数据库时钟，此后新建的工作区、此后有新任务的工作区一律遍历；新测试 `test_walked_workspaces.py` 三个用例：以前的工作区只有带可 reap、claim 的任务才遍历；本测试的（空的、只有已取消任务的、以前的但本测试给它建了任务的）都遍历；本测试已取消的任务经过真实 claim 不被领取。本机变异：CLAIM 改成也取 `cancelled`，1 个失败；查询只留状态分支，2 个失败；去掉“此后有新任务”分支，1 个失败。
- 第 2 轮（`main..27a953aa`；启动脚本 `review-r2.sh` `1fb8b32925d2e3b128619ac15fd124aa6c859a130965d3f08dd838881ef15abd`；`g6-r2.json` `d99fe2b7732fed92efe5da1d76808747d4904011e48fd8d2660915c97b30148d`）：**通过**，0 高 0 中 0 低，没有跟进。

## 本机验证（审核期间，分支上）

- 修复前后同一台机器的 G6：1968 个全部通过；`a66d59f3` 上 708 秒（`reports/runtime/g6-busy/g6.out` `73436f42a6b5e5b868c5f1e2db2fb765060c973c059a1c4782f7988bbb0d1348`，junit `9a3db3f08db43b41afcf87b47e63179cc2ae449c1c6b28aeebeaefc670fd5fd5`），#114 终验时 1006 秒；那六个驱动 worker 的套件合计 477 秒降到 183 秒。
- 那 61 个用例另加 1500 个工作区：12.3 秒（`after-fix-probe.out` `173c5559c2da9c24da6cb30f7aa62bdecdd6fd85afe86d1d2ebd26b6eac5fe62`）。
- `27a953aa`：`test_walked_workspaces.py`、`test_cancel_retry_api.py` 78 个通过，`test_generate.py -k lost_its_job` 3 个通过；ruff、ruff format、mypy（119 个文件）通过。

合并前在最终候选提交上的验证（verify 六档、`check_contract_adr.py`、`run_gates.py --established`、`approvals.py`、`checkpoint.py`）与 CI 结果写在 PR 描述里。
