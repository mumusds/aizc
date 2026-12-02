# T038 斜杠命令注册表与别名：第 1 片（审核记录）

审核者 Codex（只读）。本片动了后端接口与共享规则，审核强度 xhigh；规则见 `.claude/skills/codex-review/SKILL.md`，停审以后的做法同 `reports/evidence/T061/review.md`。

分支 `agent/t038-commands`，叠在 T061 第 3 片（`agent/t061-settings`，PR #39）之上，审核范围是 `f25e41e` 之后的改动。交付：
- `backend/app/commands.py`：注册表就是 `contracts/commands.json`（wheel 里随模块打包同一个文件）；按 docs/31 第 2.1 节匹配与解析（NFKC 与小写、前缀匹配、完全相等优先、其余按注册表顺序，解析用注册表自己的模式）。
- `listCommands`（R038）：注册表按合同的 `CommandList` 返回，任何已登录的调用方（合同的默认安全要求，不要求作用域）。只返回合同 `Command` 的字段：注册表里的 `empty_action`、`hints`、`options` 不在那个模式里（`additionalProperties: false`）。
- `frontend/packages/command-core`（docs/31 第 8 节，网页与以后的扩展共用）：同一套规则的 TypeScript 实现，注册表作为构建输入导入；用例逐条跑向量，并核对每个命令的 id、方向、模式都在接口合同的枚举里。

与任务表步骤的出入：步骤写“后端提供 listCommands 原样返回注册表”，而 OpenAPI 的 `Command` 不允许多余字段，`CommandList` 也只有 `version`、`trigger`、`commands`。两者同为机器合同，这里按 OpenAPI 返回，并在报告里提出：要让接口调用方拿到 `empty_action`，需要改合同（加进 `Command`）。

开审前的变异检验（受测提交 `f692be8`；命令：Python 的向量、接口与合同用例，再 command-core 的用例）：14 处（两边各：不做 NFKC、不转小写、完全相等不排前、只输 `/` 时不列全部、无匹配不标 unknown、余下文字不去空白，以及接口返回全部字段、要求浏览器会话），抓到 12 处；没抓到的两处是“余下文字不去空白”：向量里没有末尾带空白的输入。`6ba817c` 两边各补一个用例，重跑这两处，都抓到。日志 `reports/runtime/mutants-20261202T231227Z-t038a/mutants.log`，SHA-256 `0ae50ba2214fc6ae3f35e23b8461f05cc1aea2d9432ba4e640d38cd561fd0b8e`；`reports/runtime/mutants-20261202T231227Z-t038a2/mutants.log`，SHA-256 `ce99c49946274deb41b2010c0768c15dc9450f81cca42b8d71a355e8f016f34d`。
