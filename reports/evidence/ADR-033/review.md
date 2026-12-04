# ADR-033 命令菜单页脚的按键名（审核记录）

审核者 Codex（只读）。改合同（`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t038-key-names`，叠在 ADR-032（PR #35，`agent/t061-i18n-keys`）之上，审核范围是 `fac3519` 之后的改动：两份目录在 `key.enter` 之后加 `key.up`（↑）、`key.down`（↓）、`key.tab`（Tab）、`key.escape`（Esc），ADR 正文与变更记录。

开审前在 `6aa4e4b` 上跑过各档验证，但当时没有留下日志与哈希（第 1 轮 ADR033-02 指出）；可核对的验证见文末“验证”。

## 第 1 轮

- 审核的提交：`fac3519...6aa4e4b`
- 结论：changes_requested；高 0、中 2、低 0；没有后续待办。审核意见：两份目录按指定顺序加了四个键，值与原型一致
- 原始结果：`reports/runtime/codex-review-20261202T232944Z-r1.HDmQq5/review.json`（主工作区也存了一份），SHA-256 `49ccef8059a44ceb7259b155b6a1ad812b64a61c3e50804451c230a506c1480b`

| 编号 | 级别 | 问题 | 核实 | 处理（`63bab32`） |
|---|---|---|---|---|
| ADR033-01 | 中 | ADR 把逐条格式化目录的前端测试写成本分支已有的覆盖，而本分支的 `i18n.test.ts` 只核对 `app.full_name` | 成立 | 按 ADR-032 的写法区分：本分支有 Python 的目录检查；逐条格式化来自 T054 第 2 片（PR #34，已合并进 main），本分支早于它，合并进 main 以后这四个键才经过那项检查 |
| ADR033-02 | 中 | 记录里的 PASS 没有受测提交、环境、日志与哈希 | 成立 | 在修复后的提交上重跑并登记（见“验证”） |

高、中级条数：2。

## 验证

- 受测提交：`63bab32`（工作区干净）；Python 3.12.14；PostgreSQL 17（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr33-verify-20261202T233514Z/`（主工作区也存了一份），`run.txt` 记着提交、工作区状态、环境与每条命令的退出码，SHA-256 `32597c9756dd2c447bbf9cfe5e067049c473ac77e3b48a88bfce2f4aadafbcb2`

| 命令 | 结果 | 日志与 SHA-256 |
|---|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | 退出码 0，PASS，286 个文件 | `verify-manifest.log`，`7b6a6e0a09e1f345c3a67ab301cae11daff8a5b84ccb0a38aeed547ad3957414` |
| `.venv-docs/bin/python scripts/verify.py --profile docs` | 退出码 0，537 通过、0 失败、0 跳过 | `verify-docs.log`，`53d9a4d7234c3390c2565613290823f9be311d4eb653865c4798b9d7e4722444` |
| `.venv-docs/bin/python scripts/verify.py --profile reference` | 退出码 0，364 通过 | `verify-reference.log`，`5a5d0cba6db6d9a1e30e565cd3dbf386f1b494c14317bdd1024ac86125efb14f` |
| `.venv-docs/bin/python scripts/verify.py --profile design` | 退出码 0，50 通过 | `verify-design.log`，`ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `.venv-docs/bin/python scripts/verify.py --profile db` | 退出码 0，30 通过 | `verify-db.log`，`6508a38d27c5e1de3e19c495f7630a2767bdfd35c092c6bf691bd9d7b3e436e0` |
| `.venv-docs/bin/python scripts/gen_docs.py --check` | 退出码 0 | `gen_docs.log`，`0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877` |
| `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main` | 退出码 0，合同改动都有 ADR | `check_contract_adr.log`，`6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b` |

## 第 2 轮：通过

- 审核的提交：`fac3519...3150eb5`
- 结论：pass；高 0、中 0、低 1；没有后续待办。审核意见：两份目录都在 `key.enter` 后按顺序加了四个键，值与原型一致，原有键值与顺序保留；清单与改动吻合；ADR 对本分支与 PR #34 测试范围的说明准确，建议由人合并
- 原始结果：`reports/runtime/codex-review-20261202T233618Z-r2.Nv9gf2/review.json`（主工作区也存了一份），SHA-256 `2e2af2cfbfd3a0aa315649f6f33a16f9ac01d260bfd5e1075eeb7c9680b1fa1a`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| ADR033-R2-01 | 低 | 验证表里的命令没写解释器，脚本没有执行权限，照抄会失败 | 成立 | 表里的命令写明 `.venv-docs/bin/python`（实际的运行方式） |

高、中级条数：2、0。第 2 轮通过，审核结束。
