---
name: merge-pr
description: 按 ADR-015 把工作分支经 PR 合并进 main。Use when a task branch is ready to merge, or when asked to open, verify or merge a PR.
---

# merge-pr

合并条件以 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节「合并到主分支」为准，先读那一节。这里只给满足它的命令顺序。

## 步骤

1. **看授权、检查点与改动范围。**
   - `.venv-docs/bin/python scripts/approvals.py`：退出码 0，且输出里 `approvals.merge_to_main` 为 true，代理才可以自己合并；有违规就停下交给人（ADR-018）。不要只看 `.ai/approvals.json` 的原始值。
   - `.venv-docs/bin/python scripts/checkpoint.py`：退出码 2 表示停在未批准的硬检查点或授权违规，只开 PR，不合并。
   - `git diff --name-only origin/main...HEAD` 里有护栏或合同文件（`.ai/`、`.claude/`、`.github/`、`contracts/`、`database/001_initial.sql`、`design/tokens.css`、`docs/26_ADR.md`、`quality/`、`scripts/`、`validation/`、`AGENTS.md`、`CLAUDE.md`、`goal.md`）时，只开 PR，由人合并（审核报告 A2）。
   完成标志：确定这一轮停在“PR 已开”还是走到“已合并”。

2. **跟上主分支。** `git fetch origin && git merge origin/main`（用 merge，保留任务提交的提交号），解决冲突并提交。
   完成标志：`git merge-base --is-ancestor origin/main HEAD` 退出码为 0。

3. **Codex 审核通过。** 按 `codex-review` 技能做完审核：`reports/evidence/<任务号>/review.md` 写着第几轮通过，低级问题已统一修改。审核之后又改了代码（第 2 步的合并除外），要再审一轮，仍计入四轮上限。
   完成标志：审核记录里最后一轮的提交号是当前 `HEAD`，或者两者之间只有合并主分支与低级问题修改的提交。

4. **在最新提交上验证。** 记下 `SHA=$(git rev-parse HEAD)`，`git status --porcelain` 为空。在仓库根目录、带 `TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:dev@127.0.0.1:55432/postgres`（容器 `tv-pg17`）运行：
   - `.venv-docs/bin/python scripts/verify.py --profile <档>`：manifest、docs、reference、design、db、prototype
   - `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main`
   - G1：`npm run check`，再 `npm test`
   - `quality/gates.json` 里测试目录已存在的门禁：`uv run --frozen python -m pytest <目录> -q -W error`
   完成标志：每条命令都有对应 `SHA` 的退出码与用例数；有非零就在分支上修好，回到第 2 步。

5. **推送并开 PR。** `git push -u origin HEAD`；`gh pr create --base main`，描述分四段：What；Review（Codex 第几轮通过，审核记录的路径）；Verification（表格：命令、结果、用例数，表头写 `SHA` 与环境）；Open items。

6. **等 CI，然后合并。** `gh pr checks <编号> --watch` 全部通过后，`gh pr merge <编号> --merge --match-head-commit "$SHA"`。CI 没跑起来或失败，不合并。主分支在第 2 步之后前进了，回到第 2 步。
   完成标志：`gh pr view <编号> --json state` 为 `MERGED`，本地 `git switch main && git pull --ff-only` 成功。
