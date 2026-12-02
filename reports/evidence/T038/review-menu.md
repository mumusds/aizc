# T038 斜杠命令注册表与别名：第 2 片，命令菜单（审核记录）

审核者 Codex（只读）。本片只动界面与 E2E，审核强度 high；规则见 `.claude/skills/codex-review/SKILL.md`，停审以后的做法同 `reports/evidence/T061/review.md`。

分支 `agent/t038-menu`，叠在第 1 片（`agent/t038-commands`，记录见 `review.md`）与 ADR-033（PR #40）之上。审核基点 `agent/t038-prereq`（`95af483`）是这两者合在一起的提交，已并入本分支的历史（`8ae2219`），基点到 HEAD 的差异正好是本片：命令菜单组件、命令栏的键与菜单、首页的命令栏、样式、组件用例与 E2E。

开审前的变异检验（受测提交 `1b41123`；命令：网页端单元测试，再 `npm run test:e2e -- tests/e2e/commands.spec.ts`，三种引擎）：12 处（组词时也响应、向上不循环、恰好的键回车不执行、任何回车都执行、Tab 与空格不选中、Esc 不关闭、第二次 Esc 不清空、离开输入框不关闭、没有 aria-activedescendant、英文界面用中文名、不标出已输入的部分、没有“无匹配”一行），全部抓到。日志 `reports/runtime/mutants-20261202T235918Z-t038b/mutants.log`，SHA-256 `5a972eb7ba621f0163acecfbcceb3f633915c178a8c7ee553d227261ef63e265`。
