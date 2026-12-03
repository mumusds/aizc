# ADR-037 存入回执每一项的标题与子类型，回执的文案键（审核记录）

审核者 Codex（只读）。改合同（`contracts/openapi.yaml`、`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t001-receipt-adr`，从 `origin/main`（`5537c79`）拉出，审核范围是它之后的改动：`IngestionItem` 的 `title` 与 `resource_subtype`，两份目录各 10 个回执的键，ADR 正文与变更记录。编号跳过了还在 PR 里的 ADR-032 到 ADR-036（PR #35、#40、#43、#45、#48）。

## 验证

- 受测提交：`431aeaa`（工作区干净）；Python 3.12.14；PostgreSQL 17（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr37-verify-20261203T112229Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `4e103d471e47193129c1919d72f241df45c9c7d6f4f5e6a019c1f27a4ea60b72`

| 命令 | 结果 |
|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | 退出码 0，PASS，286 个文件 |
| `.venv-docs/bin/python scripts/verify.py --profile docs` | 退出码 0，537 通过、0 失败、0 跳过 |
| `.venv-docs/bin/python scripts/verify.py --profile reference` | 退出码 0，364 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile design` | 退出码 0，50 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile db` | 退出码 0，30 通过 |
| `.venv-docs/bin/python scripts/gen_docs.py --check` | 退出码 0 |
| `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main` | 退出码 0，合同改动都有 ADR |

每档的运行目录（`reports/runtime/` 下）都在 `run.txt` 的起止时间之内：

| 档 | `run_id` | 文件与 SHA-256 |
|---|---|---|
| manifest | `20261203T112229-manifest` | `result.json` `f2c6d53432bfd73472346b840e03c08410b3f300c7457b464575a3967051ac35` |
| docs | `20261203T112229-docs` | `result.json` `a52f978d5cf943ccb90029e8f4b9b12fbb2597eea46c22052787ba2f5e4481b6`；`pytest-docs.log` `786b06bf9daa7bd3dd54ef75b502c026dc39e25f757e363e527dbd8d857789c9` |
| reference | `20261203T112300-reference` | `result.json` `9e54a823c8862062076f795cc9a66422fdd223d4686782d4b726996d86cf5576`；`pytest-reference.log` `fd21c304b54007735f553713febfcd004852be5c2f7d084a3ed0bc75e5623982` |
| design | `20261203T112308-design` | `result.json` `6e19a7951913b782e68890eee2126521659a1776980d142ccffce71f8aec7298`；`pytest-design.log` `2247db1478c41d68a41a284f3c03df1ff5cc2f7d33b156623a9823163c61e2bc` |
| db | `20261203T112309-db` | `result.json` `49558a8cd5618d125bfde2f560b8e97d61740b7087e3f1460b374cc2d648b56d`；`pytest-db.log` `fdcc341fcdfdc250d0faa3a469c718f5d9a773a3dc466e401960b6a3153228c1` |
