# ADR-033 命令菜单页脚的按键名（审核记录）

审核者 Codex（只读）。改合同（`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t038-key-names`，叠在 ADR-032（PR #35，`agent/t061-i18n-keys`）之上，审核范围是 `fac3519` 之后的改动：两份目录在 `key.enter` 之后加 `key.up`（↑）、`key.down`（↓）、`key.tab`（Tab）、`key.escape`（Esc），ADR 正文与变更记录。

开审前的验证（受测提交见下）：`scripts/verify.py --profile` docs、reference、design、db、manifest 各 PASS（537、364、50、30 通过，286 个文件）；`scripts/gen_docs.py --check` 退出码 0；`scripts/check_contract_adr.py --base origin/main` 通过。
