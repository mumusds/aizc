@AGENTS.md

## Claude Code 补充

只写 AGENTS.md 没有、只对 Claude Code 生效的内容。

- **授权**：本仓库以 AGENTS.md「权限」与 `.ai/approvals.json` 为准，取代全局 `~/.claude/CLAUDE.md` §5 的先问清单。保留一项先问：改 `~/.claude/`、`.claude/`、`.mcp.json`、hooks。
- **分支**：全局 §7 的“当前分支”在本仓库指 `agent/<任务号>-<主题>` 工作分支；在 main 上先建工作分支。
- **GitHub 身份**：git 与 gh 用会话环境里的 `GH_TOKEN`（只授权本仓库，放在 `.claude/settings.local.json`）。会话里没有 `GH_TOKEN` 时，推送与合并记为 BLOCKED。
- **解释器**：`scripts/verify.py` 用 `.venv-docs/bin/python` 运行；测试与门禁用 `uv run --frozen python -m pytest …`。系统没有 `python` 命令，系统 python3 与 `.venv` 都缺规格校验的依赖。
- **ADR**：只追加到 `docs/26_ADR.md`。
- **审核**：Claude 写代码，Codex（GPT-6.2-Astra，xhigh，只读）审核，Claude 核实后修复，用 `codex-review` 技能，每个任务开 PR 之前做。最多四轮；没有高、中级问题即通过，低级问题由 Claude 统一修改后一次提交；四轮后仍有高、中级问题，Claude 判断是否换写法重做（只重做一次），再不通过就停下交给用户。细则见 `.claude/skills/codex-review/SKILL.md`。
- **SSH**：代理不读 `~/.ssh`、不发起 SSH 连接（ADR-019，钩子 `.claude/hooks/protect_ssh.py`）。
