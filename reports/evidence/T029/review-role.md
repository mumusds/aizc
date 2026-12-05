# T029 跟进小片：最后一次判定发现角色不安全时原样抛出，审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本片改数据库角色不安全时出口的处理，属于权限与隔离）审核 `bf7a70d...HEAD`（main，#74 合并之后）。审核合同 `reports/runtime/t029-role-mutants/contract-1.txt`，含 README 里这条跟进意见的原文、app.db 的约定、4c-1 R3-01 的先例与 T029 的验收原文。

本片的改动：
- `backend/app/ai/egress.py` 的 `send`：最后一跳抛出 `RuntimeRoleError`（最后一次判定取新连接时，connect 钩子发现角色不安全）时原样抛出，不再把运行记成 `unknown`/`interrupted`。这时还没有写出任何东西；运行保持预留时的样子，与 worker 中途退出留下的一样。原来先记录再抛出，记录本身若抛数据库错误，抛出去的就是后一个，worker 可能漏设致命标志（4b-2 收口复核的跟进意见）。取舍与 4c-1 第 3 轮 R3-01 一致：发现角色不安全以后，不再用这个角色写任何东西。
- 测试：`tests/security/test_egress_settlement.py` 的 `unsafe_last_decision` 与一条用例（另有对照），`tests/security/test_probe_worker.py` 一条经 worker 的用例。

审核之前：变异 `spec1.json`（去掉新加的 `except RuntimeRoleError`，在 `4440ff3` 上跑）被两条新用例都抓到（`batch1/mutants.log`，SHA-256 `39538261700e6d2dcb73c2ce33a257b819e801f6dc291ddd9aa043dc3c6e9f62`）。

## 第 1 轮（两遍）

审核 `bf7a70d..4440ff3`。两遍的结果：`reports/runtime/codex-review-20261205T125144Z-r1.8Bpe2A/review.json`（SHA-256 `d189146daddbc9977b7b0360e1affd0edb175d4471b89aa1a3f8d6806bf85b09`）0 高 1 中；`reports/runtime/codex-review-20261205T125215Z-r1.WjjcUN/review.json`（SHA-256 `820786c2baa4269173ed524d55f00e5dad79e8cecc7944ae44de293fd46e3b61`）0 高 1 中。两遍是同一个问题，合计 1 个不同的中级问题。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | `unsafe_last_decision` 把 `_decided_again` 返回的真实判定整个换掉，一调用就抛错，用例不经过判定取连接（`engine.begin()`）及其异常处理：判定若把取连接时的 `RuntimeRoleError` 转成 `timed_out`，用例照样通过 | 成立 | 保留真实的判定：预留提交之后清空连接池，由 connect 钩子拒绝判定线程的下一个新连接，与 app.db 的钩子拒绝不安全角色的位置相同。直接调用的用例断言抛出的是同一个异常对象、替身没被调用；另加对照：同一位置换成别的错误，运行照旧记为 `unknown`/`interrupted`。经 worker 的用例复用同一注入 |

跟进意见（两遍相同，不阻塞）：main 上最后一次租约到期时 `jobs.reap` 直接记 `failed`/`lease_expired`，不读运行，也不等宽限期。这正是 4c-2a（PR #75）做的：回收器对探测任务按它的运行收尾，宽限期内的在途运行留到下一轮。

回归命令在 `4440ff3` 上退出码 0，1674 个通过（`regress-r0.log`，SHA-256 `612972c735479446dc31c0f93fa4225fca008749f43f6e6ad2aae89b26755b88`）。这次回归运行期间我在同一个 worktree 里改了测试文件（违反了“回归运行时不改 worktree”的规则），所以它只作参考，不算证据；修复之后在新提交上重跑。

修复在 `dc22a58`。变异 `spec2.json`（2 个，在 `dc22a58` 上跑）都被两条用例抓到（`batch2/mutants.log`，SHA-256 `89c7e444d288327073bf6f1a9cbe85fcdbad112964473b7eb8cf781b1b188cc3`）：去掉新加的 `except RuntimeRoleError`；判定把取连接时的 `RuntimeRoleError` 当作 `timed_out` 拒绝。

## 第 2 轮

审核 `bf7a70d..dc22a58`。结果 `reports/runtime/codex-review-20261205T125835Z-r2.GADxJU/review.json`（SHA-256 `05e93a2e6163f69f56b22a7a2a209dda8e8d176c16d340117e1f52872fecc232`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 经 worker 的用例里，worker 的心跳与探测处理器共用一个引擎：`pool.dispose()` 只关掉当时空闲的连接，心跳若在清池前借出、清池后归还，判定就会复用它，不经过 connect 钩子，实现正确时用例也可能偶发失败 | 成立（推导，没有实际复现；生产里探测处理器本来就有自己的引擎） | 这条用例给处理器一个自己的引擎（与生产一致），钩子与清池只在它上面；`run_once` 增加可选的 `calls` 参数 |

跟进意见（与第 1 轮相同）：最后一次租约到期的回收按运行收尾，由 4c-2a（PR #75）完成。

`dc22a58` 上的回归（`regress-r1.log`）开始之后，我又在同一个 worktree 里改了测试文件（第二次违反同一条规则，已记进代理的工作笔记：改 worktree 之前先查有没有在跑的任务）。pytest 在改动之前已经收集完测试，但这次回归同样只作参考，证据以修复之后提交上的回归为准。

修复在 `64b70a8`。变异 `spec3.json`（与 `spec2.json` 相同的 2 个，在 `64b70a8` 上跑）都被两条用例抓到（`batch3/mutants.log`，SHA-256 `10c98b4c5811ba6254d211e3eb7062e9092d2932c27375f780d35b47dff59d0a`）。回归命令在 `64b70a8` 上退出码 0，1675 个通过（`regress-r2.log`，SHA-256 `19973894817f123bc7764bc8ba1b61d9ad66ad15fb92fdde46670c5c3b37c99f`），运行期间没有改动 worktree。

## 第 3 轮

审核 `bf7a70d..64b70a8`。结果 `reports/runtime/codex-review-20261205T130519Z-r3.SumEem/review.json`（SHA-256 `3aec998b7c53db9cb51368ff4bfc9e843b553bf1872acc55ba04e1ead3879f20`）：通过，没有问题。

跟进意见：README 把这条修复列为待办，随本片改为已处理（本次提交）；最后一次租约到期的回收按运行收尾，由 4c-2a（PR #75）完成。

## 结论

第 3 轮通过（高、中级 1、1、0）。最后受审的提交是 `64b70a8`，之后只有本记录、README 与 `.ai/state.json` 的提交。
