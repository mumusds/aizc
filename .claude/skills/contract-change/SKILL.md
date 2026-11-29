---
name: contract-change
description: 按 ADR 流程修改合同。Use when a change touches contracts/, database/001_initial.sql or design/tokens.css, or when writing an ADR.
---

# contract-change

规则以 `goal.md`「防走偏」与 `docs/40_AUTONOMOUS_DEV_VM.md` 第 6 节为准，先读那两处。这里只给顺序与命令。合同提交在前，实现提交在后。

## 步骤

1. **分清谁能改。** `contracts/decisions.json` 只由人改，并被 `.claude/settings.json` 的 deny 规则锁住：有人明确批准时，把要改的内容写成 diff 交给人改；没有批准时，把理由写进当轮报告，按现有决定继续实现。
   完成标志：要改的文件清单里只剩代理能改的合同文件。

2. **写 ADR。** 在 `docs/26_ADR.md` 末尾追加 `## ADR-<编号>｜<标题>｜接受`，写背景、决定、代价、影响到的文件。编号取现有最大编号加一：`grep -o '^## ADR-[0-9]*' docs/26_ADR.md | tail -1`。在 `docs/29_REVIEW_CHANGELOG.md` 记同一条（以往每个 ADR 提交都改了它）。

3. **改合同**，必要时同步 `validation/` 下的参考实现与向量。

4. **重新生成。** `.venv-docs/bin/python scripts/gen_docs.py`，最后一步 `.venv-docs/bin/python scripts/verify.py --write-manifest`。
   完成标志：`.venv-docs/bin/python scripts/gen_docs.py --check` 退出码为 0。

5. **四档验证。** `.venv-docs/bin/python scripts/verify.py --profile <档>`：docs、reference、design、db（db 要 `TECHVAULT_TEST_DATABASE_URL`，见 `merge-pr`）；改了 `design/` 或 `contracts/commands.json` 再加 prototype，最后跑 manifest。
   完成标志：每一档都是 PASS；PARTIAL、NOT_RUN 都不算，回到第 3 步。

6. **提交**，提交信息以 `ADR-<编号>: ` 开头。之后才改实现。
