# ADR-037 存入回执每一项的标题与子类型，回执的文案键（审核记录）

审核者 Codex（只读）。改合同（`contracts/openapi.yaml`、`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t001-receipt-adr`，从 `origin/main`（`5537c79`）拉出，审核范围是它之后的改动：`IngestionItem` 的 `title` 与 `resource_subtype`，两份目录各 10 个回执的键，ADR 正文与变更记录。编号跳过了还在 PR 里的 ADR-032 到 ADR-036（PR #35、#40、#43、#45、#48）。

## 验证

第 1 轮修复以后重跑了一遍（下面的表是这一遍）；第 1 轮之前的一遍在 `431aeaa` 上，运行目录 `reports/runtime/adr37-verify-20261203T112229Z/`，`run.txt` 的 SHA-256 `4e103d471e47193129c1919d72f241df45c9c7d6f4f5e6a019c1f27a4ea60b72`，每条命令退出码都是 0。

- 受测提交：`8535676`（工作区干净）；Python 3.12.14；PostgreSQL 17.12（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr37-verify-20261203T113346Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `d13a5869ca99089303951d9e9e2c090fa8314f1bb541cd216ab8315907f3f758`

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
| manifest | `20261203T113346-manifest` | `result.json` `6217f0eccfa26856c3b9c769cf3e8af107f1c350a89b66ada3a377e8f5138a5c` |
| docs | `20261203T113346-docs` | `result.json` `ab7a2cd5fedcaf35273f775a57dd762b998f8f9e380854fac68e28a9760ea68d`；`pytest-docs.log` `ad3993a506c7e5938ce0a5e07960f599a585449ee4b8021f4b7b9288ba4d7c7d` |
| reference | `20261203T113417-reference` | `result.json` `d864c81ec5c675d99ddc2067848dfaec613172ca3ed6498db2ad474ce4cde889`；`pytest-reference.log` `4a62c1b927eca6a9b2dfca4999b6aa5de1b66fe337a38091b375aeae10e7ebca` |
| design | `20261203T113425-design` | `result.json` `f6d16cc7aa27870991c7ba2d191a897bf45dc066e3d1fd1c7b84dd6e32739aae`；`pytest-design.log` `46e40c4aa685aabf039937bae986ba0f4f4e33b06dcc97ea9ab1610192572116` |
| db | `20261203T113426-db` | `result.json` `dbc236baeeaf570163e65defed8986687ce482a8c817b6d2558f5970d8700753`；`pytest-db.log` `5ccf6be80dc7777b1592a2e59ef8197ee3d60aa0de47d8a8c6ebf7ff2f6265be` |

## 第 1 轮

- 审核的提交：`5537c79...3143364`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 1 条。
- 原始结果：`reports/runtime/codex-review-20261203T112347Z-r1.TrkmfX/review.json`，SHA-256 `d6cf356f7049b82ab52bcd679ef7dda2ffb4ec630f9e29aafaf49b811cb5ca6a`

| 编号 | 级别 | 问题 | 核实 | 处理（`8535676`） |
|---|---|---|---|---|
| R1-01 | 高 | 只有 `jobs:read` 的令牌能从 `title` 读到原文 | 属实：`getIngestion` 与 MCP 的 `get_ingestion` 只要 `jobs:read`，标题是内容 | `title` 对没有 `resource:read` 的令牌为 null；`getIngestion` 的权限不变，进度、状态与类型照旧可读。没有改成要求两个权限：那样只看进度的令牌整个读不了进度 |
| R1-02 | 中 | 处理失败与结果不明都说成“没有存入” | 属实：202 之前原文与任务已经提交；5xx 或断开时客户端不知道结果 | `receipt.failed` 改为说明原文已保留；新加 `receipt.unknown`，结果不明时保留输入、用原幂等键与原载荷重试；`receipt.not_saved` 只用于离线没有发出与服务器明确拒绝 |
| R1-03 | 中 | 资源建好之前回执没有类型标记的规则 | 属实 | ADR 写明：资源建好之前不画标记、留出空位，建好时换上；建成前就失败或取消的一直没有标记。没有加“预判类型”的字段：`resource_type` 只表示建成的资源 |
| R1-04 | 中 | 全是空白的输入没有“第一个非空行” | 属实：worker 那时的标题是“…” | `title` 至少 1 个字符，没有非空行时是“…”，与 worker 相同 |

同一次修复还写明了回执在各状态下用哪个键，并加了 `command.hint.files`：附件要等 T048（M4）才能存，M1 带附件时回车不发送、提示移除。

后续待办（不在本合同的范围）：T011 接入重复回执时，`receipt.exists`（“已存在，已合并备注”）与原型的“已存在，已合并备注与标签”要对齐。

高、中级条数：4。
