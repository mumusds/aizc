---
name: merge-pr
description: 按 ADR-015 把工作分支经 PR 合并进 main。Use when a task branch is ready to merge, or when asked to open, verify or merge a PR.
---

# merge-pr

合并条件以 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节「合并到主分支」为准，先读那一节。这里只给满足它的命令顺序。
授权与检查点一律在**最终候选提交**上核对，合并前再核对一次：主分支上的人可能刚签名关掉了开关（PR #7 审核 R08）。

## 谁来合并（用户 2026-11-29 定下，为全自动长任务）

| PR 类型 | 谁合并 | 卡不卡住流程 |
|---|---|---|
| 产品代码 PR | 代理按下面的步骤自己合并：审核通过（8 轮内某一轮通过，或收口复核、之后的再复核通过）、CI 通过、签名核验通过、不停在硬检查点 | 不卡 |
| 收口复核与之后按 `codex-review` 第 6 条的再复核都没有通过的 PR | 不合并；任务记为 BLOCKED，原因写进 `.ai/state.json` 的 blockers | 不卡：代理转做不依赖它的任务，人在查看状态或下一个硬检查点时处理 |
| 改护栏或合同的 PR（第 4 步列的文件） | 人合并（审核报告 A2：代理不改约束自己的规则） | 偶尔卡：开好 PR 就转做不依赖它的任务；准备阶段之后这类 PR 很少，尽量攒到硬检查点前一起交给人 |

人只在三种时候出面：硬检查点（M1、M4、M7）、改护栏或合同的 PR、需要授权的事（计费、真实模型、部署）。

## 步骤

1. **跟上主分支。** `git fetch origin && git merge origin/main`（用 merge，保留任务提交的提交号），解决冲突并提交。
   完成标志：`git merge-base --is-ancestor origin/main HEAD` 退出码为 0。

2. **Codex 审核通过。** 按 `codex-review` 技能做完审核：这个 PR 的审核记录（`codex-review` 第 3 步说的路径）写着第几轮通过、收口复核通过或第几次再复核通过，低级问题已统一修改。审核之后又改了代码（第 1 步的合并除外），要再审：上限 8 轮内算下一轮，到上限或按收敛检查停审后做收口复核。收口复核没有通过，按 `codex-review` 第 6 条对修复差异再复核；按那里的办法最后仍不通过，就不合并，按上表记 BLOCKED。
   完成标志：审核记录里最后一次审核（某一轮、收口复核或再复核）受审的提交号是当前 `HEAD`，或者两者之间只有三种提交：合并主分支、统一修改低级问题、只改审核记录本身（`git diff --no-renames --name-only <受审提交> HEAD` 除合并带来的文件外只有这份审核记录与低级问题涉及的文件）（PR #7 审核 R2-10）。
   合并主分支要核对合进来的是什么、合并时改了什么。对受审提交之后的每个合并提交 `M`：
   - `git rev-list --first-parent origin/main | grep -qxF "$(git rev-parse M^2)"` 退出码为 0：合进来的是主分支某一次的状态。只是 `origin/main` 的祖先还不够：别的任务分支的提交在那个分支合进主分支以后也是祖先（`04730bf^2` 就是），合它进来带的是那个分支的代码。
   - `git merge-tree --write-tree --name-only --no-messages M^1 M^2`：第一行是自动合并的树 `T`，其后各行是有冲突的文件（没有冲突时退出码 0，没有这些行）。
   - `git diff --no-renames --name-only T M`：合并时手改的文件，解冲突与额外的改动都在内。
   - 有冲突的文件与手改的文件合起来为空，算合并主分支。只有 `MANIFEST.json` 与整篇生成的 `tasks/TASKS.md`、`docs/23_ROADMAP_TASKS.md`、`docs/24_REQUIREMENTS_TRACEABILITY.md` 时也算，条件是它们在 `HEAD` 上与重新生成的一致，这由第 3 步的两项只读检查核对：manifest 档（除 `created_at` 以外，清单的每一项都与按当前文件算出的一致）与 `scripts/gen_docs.py --check`。
   - 其余情况（别的文件有冲突或手改，包括只有生成块的文档，块外是手写的；删除与修改的冲突；合进的不是主分支），合并时的取舍（`git show --remerge-diff M`）或带进来的代码没有审过，要再审：8 轮内算下一轮（`review.sh origin/main <n> "<合同>" "<重点>"`，本来就审整个 PR）。已经停审的分两种：合进的不是主分支，别的分支带进来的代码在这个 PR 里没有审过，再复核从合并之前审起（`review.sh M^1 closing "<合同>" "<重点：合并提交 M 带进来的全部改动>"`）；合进的是主分支、只是有冲突或手改，再复核审的只是这次合并的取舍：`review.sh origin/main closing "<合同>" "<重点>"`，重点写“只审合并提交 M 的取舍：有冲突或手改的文件 …，以及 `git show --remerge-diff M`；PR 其余改动已经审过，不在这次范围”。基点用 `origin/main` 而不是受审提交，是因为合并时保留下来、主分支已经删掉的文件，在受审提交之后的差异里看不到。合同照这个 PR 一直用的写，不能省：省了 `review.sh` 会取 `.ai/state.json` 当前任务的验收，那可能是另一个任务的。
   审核是按 `codex-review` 第 6 条写下的 ADR 通过的：ADR 单独开 PR 的，要已在 `origin/main` 上；ADR 就在这个 PR 里的，这个 PR 改了 `docs/26_ADR.md`，按第 4 步由人合并。

3. **在最新提交上验证。** 记下 `SHA=$(git rev-parse HEAD)`，`git status --porcelain` 为空。在仓库根目录、带 `TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:dev@127.0.0.1:55432/postgres`（容器 `tv-pg17`）运行：
   - `.venv-docs/bin/python scripts/verify.py --profile <档>`：manifest、docs、reference、design、db、prototype
   - `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main`
   - 已建立的门禁：`.venv-docs/bin/python scripts/run_gates.py --established`。它按 `quality/gates.json` 的实际入口执行（G1 的 `npm test`、建立后的 G4 `npm run test:e2e` 等），判定用例数、跳过与失败；不要自己挑目录跑 pytest（PR #7 审核 R3-09）。
   完成标志：上面每条命令都有对应 `SHA` 的退出码，`run_gates.py` 的 `gates.json` 里所列门禁全部 PASS；有非零就在分支上修好，回到第 1 步。

4. **定下这次停在哪里**（在 `SHA` 上）：
   - `.venv-docs/bin/python scripts/approvals.py`：退出码 0，且输出里 `approvals.merge_to_main` 为 true，代理才可以自己合并；有违规就停下交给人（ADR-018）。不要只看 `.ai/approvals.json` 的原始值。
   - `.venv-docs/bin/python scripts/checkpoint.py`：退出码 2 表示停在未批准的硬检查点或授权违规，只开 PR，不合并。
   - `git diff --no-renames --name-only -z origin/main...HEAD` 里有护栏或合同文件时（重命名的新旧路径都算，R7-05），只开 PR，由人合并（审核报告 A2）：`.ai/approvals.json`、`.ai/approvers`、`.ai/budget.json`、`.ai/checkpoints.json`、`.claude/`、`.github/`、`.mcp.json`、`contracts/`、`database/001_initial.sql`、`database/roles.example.sql`、`design/tokens.css`、`docs/26_ADR.md`、`quality/`、`scripts/`、`validation/`、`AGENTS.md`、`CLAUDE.md`、`goal.md`。代理每轮更新的 `.ai/state.json` 不算（PR #7 审核 R09）。
   完成标志：确定这一轮停在“PR 已开”还是走到“已合并”。

5. **推送并开 PR。** `git push -u origin HEAD`；`gh pr create --base main`，描述分四段：What；Review（Codex 第几轮通过，审核记录的路径）；Verification（表格：命令、结果、用例数，表头写 `SHA` 与环境）；Open items。

6. **等 CI，再核对一次，然后合并。** `gh pr checks <编号> --watch` 全部通过。然后 `git fetch origin`，记下 `MAIN=$(git rev-parse origin/main)`：`MAIN` 不是第 1 步合进来的那个，或者 PR 的最新提交不是 `SHA`，回到第 1 步。没变就在 `SHA` 上重跑第 4 步的 `approvals.py` 与 `checkpoint.py`，结论仍是“可以合并”才执行 `gh pr merge <编号> --merge --match-head-commit "$SHA"`。CI 没跑起来或失败，不合并。
   完成标志：`gh pr view <编号> --json state` 为 `MERGED`，本地 `git switch main && git pull --ff-only` 成功。

7. **合并后核对主分支没有在最后一刻前进**（PR #7 审核 R2-09）。`--match-head-commit` 只绑定 PR 的最新提交，绑定不了 main；GitHub 免费套餐的私有仓库也没有“合并前必须与 main 同步”的服务端规则。所以合并后检查：合并提交的第一个父提交必须等于 `MAIN`（`git rev-parse <合并提交>^1`）。不等，说明在核对与合并之间 main 前进过（比如人刚签名关掉了 merge_to_main）：不要自己回退，停下，把两个提交号与 `approvals.py` 在新 main 上的结果交给人决定。升级 Pro 并在规则集里打开“合并前必须与 main 同步”的必需检查后，这个窗口由服务端关闭。
