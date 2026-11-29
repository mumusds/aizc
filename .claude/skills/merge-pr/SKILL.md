---
name: merge-pr
description: 按 ADR-015 把工作分支经 PR 合并进 main。Use when a task branch is ready to merge, or when asked to open, verify or merge a PR.
---

# merge-pr

合并条件以 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节「合并到主分支」为准，先读那一节。这里只给满足它的命令顺序。

## 步骤

1. **看开关与检查点。** `jq .merge_to_main .ai/approvals.json`；在 `.ai/checkpoints.json` 里找已写报告、缺 `approved_at` 的硬检查点。`git diff --name-only origin/main...HEAD` 里出现 `.ai/approvals.json` 或检查点批准字段时，PR 描述要写明是谁、何时改的。
   完成标志：确定这一轮停在“PR 已开”（开关为 false，或卡在未批准的硬检查点）还是走到“已合并”。

2. **跟上主分支。** `git fetch origin && git merge origin/main`（用 merge，保留任务提交的提交号），解决冲突并提交。
   完成标志：`git merge-base --is-ancestor origin/main HEAD` 退出码为 0。

3. **在最新提交上验证。** 记下 `SHA=$(git rev-parse HEAD)`，`git status --porcelain` 为空。在仓库根目录、带 `TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:dev@127.0.0.1:55432/postgres`（容器 `tv-pg17`）运行：
   - `.venv-docs/bin/python scripts/verify.py --profile <档>`：manifest、docs、reference、design、db、prototype
   - G1：`npm run check`，再 `npm test`
   - `quality/gates.json` 里测试目录已存在的门禁：`uv run --frozen python -m pytest <目录> -q -W error`
   完成标志：每条命令都有对应 `SHA` 的退出码与用例数；有非零就在分支上修好，回到第 2 步。

4. **推送并开 PR。** `git push -u origin HEAD`；`gh pr create --base main`，描述分三段：What；Verification（表格：命令、结果、用例数，表头写 `SHA` 与环境）；Open items。

5. **合并。** `gh pr merge <编号> --merge --match-head-commit "$SHA"`。主分支在第 2 步之后前进了，回到第 2 步。
   完成标志：`gh pr view <编号> --json state` 为 `MERGED`，本地 `git switch main && git pull --ff-only` 成功。
