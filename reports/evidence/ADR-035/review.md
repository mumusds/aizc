# ADR-035 命令栏附件的“移除”与搜索过长的提示（审核记录）

审核者 Codex（只读）。改合同（`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t037-copy-keys`，叠在 ADR-034（PR #43，`agent/t037-screenshot-adr`）之上，审核范围是 `5b254af` 之后的改动：两份目录各加 `command.attachment.remove` 与 `search.too_long`，ADR 正文与变更记录。

## 验证

- 受测提交：`39cb198`（工作区干净）；Python 3.12.14；PostgreSQL 17（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr35-verify-20261203T040402Z/`（主工作区也存了一份），`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `8c34f9877c875975239b59dd73216207d7d14544eb06f6219bc65a9afe41e1e0`

| 命令 | 结果 |
|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | 退出码 0，PASS，286 个文件 |
| `.venv-docs/bin/python scripts/verify.py --profile docs` | 退出码 0，537 通过、0 失败、0 跳过 |
| `.venv-docs/bin/python scripts/verify.py --profile reference` | 退出码 0，364 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile design` | 退出码 0，50 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile db` | 退出码 0，30 通过 |
| `.venv-docs/bin/python scripts/gen_docs.py --check` | 退出码 0 |
| `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main` | 退出码 0，合同改动都有 ADR |

每档的运行目录（`reports/runtime/` 下，主工作区也存了一份）都在 `run.txt` 的起止时间之内：

| 档 | `run_id` | 文件与 SHA-256 |
|---|---|---|
| manifest | `20261203T040402-manifest` | `result.json` `15c6576f1b82dca8ee61baf25795c12ced5c00e5d66e376c25f25c92a41c3f74`； |
| docs | `20261203T040402-docs` | `result.json` `a40e8d7729d89753824dafba8e0e624d806d2754620939deeb922921b9c5a1b9`； `pytest-docs.log` `72ca51dde351fa1649608639e5e572ebb4f142abde25a31f938659010cc7957c`； |
| reference | `20261203T040433-reference` | `result.json` `ef1ad667d6456f546e33332cbe3dc4bd45976f659d88639b9bcdc8780c8d9f73`； `pytest-reference.log` `82a63a663aaadae643f9dff0b8de34eccdeeb8e8e4f998179c12ca2dd5b46b9c`； |
| design | `20261203T040441-design` | `result.json` `5e0ef219d536cbd6a69d9c108c33f0b3f5263018b668ace2181dea5ba806effc`； `pytest-design.log` `64620d6323e9ad05d54c9d9dfdbd8b63b13f26422bba5803058c5bdca0d76b8c`； |
| db | `20261203T040442-db` | `result.json` `81544bc54f0c809ef4239935b2382f6099d5c1a160afccf67305701707e937a1`； `pytest-db.log` `0848ed1c530052a82efb38da5b58f7a6d5c251481df5d563d54c1cc451cfdd81`； |

