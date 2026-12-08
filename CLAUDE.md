@AGENTS.md

## Claude Code 补充

只写 AGENTS.md 没有、只对 Claude Code 生效的内容。

- **授权**：本仓库以 AGENTS.md「权限」与 `.ai/approvals.json` 为准，取代全局 `~/.claude/CLAUDE.md` §5 的先问清单。保留一项先问：改 `~/.claude/`、`.claude/`、`.mcp.json`、hooks。
- **分支**：全局 §7 的“当前分支”在本仓库指 `agent/<任务号>-<主题>` 工作分支；在 main 上先建工作分支。
- **GitHub 身份**：git 与 gh 用会话环境里的 `GH_TOKEN`（只授权本仓库，放在 `.claude/settings.local.json`）。会话里没有 `GH_TOKEN` 时，推送与合并记为 BLOCKED。
- **解释器**：`scripts/verify.py` 用 `.venv-docs/bin/python` 运行；测试与门禁用 `uv run --frozen python -m pytest …`。系统没有 `python` 命令，系统 python3 与 `.venv` 都缺规格校验的依赖。
- **ADR**：只追加到 `docs/26_ADR.md`。
- **审核**：Claude 写代码，Codex（GPT-6.2-Astra，只读；高风险改动 xhigh，只动界面与文案可用 high）审核，Claude 核实后修复，用 `codex-review` 技能，每个任务开 PR 之前做。每个 PR 手写代码尽量不超过 400 行；某一轮没有高、中级问题即通过，低级问题由 Claude 统一修改后一次提交；上限 8 轮，到上限或连续两轮高、中级意见不减少就停审，对修复差异做一次收口复核（不算一轮），通过就合并；不通过就只对修复差异再复核；连续两次不减少或满 5 次，把有分歧的行为写成一条新 ADR（可以是给现有 ADR 补已知边界的一条，ADR 只追加）、再按它复核（合同是原任务的验收加上这条 ADR），ADR 单独开 PR 的先合并、写在本 PR 里的随本 PR 由人合并，仍不通过就记 BLOCKED、转做其他任务。细则见 `.claude/skills/codex-review/SKILL.md`。
- **合并分级**：产品代码 PR 由代理按 `merge-pr` 自己合并；改护栏或合同的 PR 由用户合并；用户只在硬检查点、护栏与合同 PR、授权事项时出面。
- **SSH**：代理不读 `~/.ssh`、不发起 SSH 连接（ADR-019，钩子 `.claude/hooks/protect_ssh.py`）。
