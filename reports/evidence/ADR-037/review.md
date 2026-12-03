# ADR-037 存入回执每一项的标题与子类型，回执的文案键（审核记录）

审核者 Codex（只读）。改合同（`contracts/openapi.yaml`、`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t001-receipt-adr`，从 `origin/main`（`5537c79`）拉出，审核范围是它之后的改动：`IngestionItem` 的 `title` 与 `resource_subtype`，两份目录各 10 个回执的键，ADR 正文与变更记录。编号跳过了还在 PR 里的 ADR-032 到 ADR-036（PR #35、#40、#43、#45、#48）。

## 验证

每轮修复以后都重跑一遍，下面的表是最近一遍。之前的几遍每条命令的退出码都是 0：`431aeaa`（第 1 轮之前），运行目录 `reports/runtime/adr37-verify-20261203T112229Z/`，`run.txt` 的 SHA-256 `4e103d471e47193129c1919d72f241df45c9c7d6f4f5e6a019c1f27a4ea60b72`；`8535676`（第 1 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T113346Z/`，`run.txt` 的 SHA-256 `d13a5869ca99089303951d9e9e2c090fa8314f1bb541cd216ab8315907f3f758`；`0052112`（第 2 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T114544Z/`，`run.txt` 的 SHA-256 `bdc08c5c817cfffde1e7129b9c49c21f7ea0d1b9c014e4b1b759f4dca9dbc5b9`。

- 受测提交：`cf406bb`（工作区干净）；Python 3.12.14；PostgreSQL 17.12（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr37-verify-20261203T120603Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `83a7f63990ab99b2601093fdc7b9889a7dd5e0de8b0e354025d7c67342134c70`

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
| manifest | `20261203T120603-manifest` | `result.json` `258b954a5790f30e4b31cbfbfb1a449116fe854c277c535fe7bcdd6f572dcf36` |
| docs | `20261203T120603-docs` | `result.json` `77ef9034135ce60240f8e5864e04933d913488769a5e7f72c1723215acbecfb8`；`pytest-docs.log` `74c6daad54da0a088b568261d6fd92bb31f0a03435c99f91e5bcc75d3be4f3b9` |
| reference | `20261203T120634-reference` | `result.json` `bba2db9185bfd11a602d1e98be5c14a40d534b1417813a98b6dd860d88847a6b`；`pytest-reference.log` `02b413b8a1ffb226b3166658dc251a3af04664e82168bf4f08487ca77aeaacc0` |
| design | `20261203T120642-design` | `result.json` `944b8dd277caa23be8beed95bda49512a8bcfa4fded474f3c8b15cdffd09a781`；`pytest-design.log` `46e40c4aa685aabf039937bae986ba0f4f4e33b06dcc97ea9ab1610192572116` |
| db | `20261203T120643-db` | `result.json` `ad02f36323530972786317783816ed2676aab2f02c7c0cec81aa1df41345642f`；`pytest-db.log` `2a429ccf52634828d07492b4527cc798c9487606aa5868f3a90e3f2afa63c756` |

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

## 第 2 轮

- 审核的提交：`3143364...045f136`
- 结论：changes_requested；高 4、中 3、低 0；后续待办 2 条。
- 原始结果：`reports/runtime/codex-review-20261203T113457Z-r2.zXz384/review.json`，SHA-256 `6d22d10fd5510b4b84daa27101d34abb3756c0ab91bc95f2c06136f317d2f4ab`

| 编号 | 级别 | 问题 | 核实 | 处理（`0052112`） |
|---|---|---|---|---|
| R2-01 | 高 | 有 `resource:read` 的 MCP 助手在资源建成前就能读到 `local_only` 文字的首行 | 属实：`get_ingestion` 转调 `getIngestion`，助手可能是第三方模型 | 标题只给浏览器会话，令牌调用方（扩展、命令行、MCP）不论权限都拿到 null |
| R2-02 | 高 | 命令栏已经在写下一条时，被拒绝的上一条没有取回的路 | 属实 | ADR 写明没有存入或结果不明的回执保留自己的完整输入、可以从回执重试，不占用、不覆盖命令栏；具体交互归 T001 第 2 片 |
| R2-03 | 高 | 资源建成前就失败的链接永远没有类型标记 | 属实，原型的失败回执也带类型 | `resource_type` 与 `resource_subtype` 在资源建成前是 worker 按同样规则会给的类型，建成以后是资源的；不另加预判字段 |
| R2-04 | 高 | 排队、处理中与成功都显示“完成” | 属实 | `receipt.done` 只用于 succeeded，排队与处理中用已有的 `state.processing.queued`、`state.processing.processing` |
| R2-05 | 中 | 结果不明之后的重试拿到 401 会被说成“没有存入” | 属实 | `receipt.error` 只用于同样的载荷再发也会被拒的情形；结果不明之后的重试没得出结果（离线、登录失效、被限流）仍是 `receipt.unknown` |
| R2-06 | 中 | `receipt.failed` 仍断言这一项没有存成 | 属实：以后的阶段可能在资源建成后失败 | 改为“后台处理失败，已保留原始输入。” |
| R2-07 | 中 | 键从约定的 10 个变成 12 个，还规定了附件的交互 | 部分属实：10 个是审核合同里我写的数，第 1 轮修复加了 2 个 | 审核合同改为 12 个。附件的提示留下：T001 让存入模式下的回车真正发出，附件要到 T048（M4）才能存，这时回车要说明原因；ADR 去掉了回执的排法与交互细节，只留每个键用在哪种情形 |

后续待办（不在本合同的范围）：T011 对齐 `receipt.exists` 与原型的措辞（同第 1 轮）；T015、T048 接入生成内容与附件时，定这些项在资源建成前的标题与类型（现在接口拒收它们）。

高、中级条数：7。

## 第 3 轮

- 审核的提交：`045f136...4ef84b9`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 1 条（T011 对齐 `receipt.exists`，同前两轮）。
- 原始结果：`reports/runtime/codex-review-20261203T114703Z-r3.rTRHqq/review.json`，SHA-256 `3ac648e654ea4751f7409fcdd1550181ccd92d4451df5ea27ff1a8892ef78ba3`

| 编号 | 级别 | 问题 | 核实 | 处理（`cf406bb`） |
|---|---|---|---|---|
| R3-01 | 高 | 结果不明的回执换了工作区以后重试，会把原文存进另一个工作区 | 属实：唯一约束是（工作区，键），T001 的验收也要求两个工作区同一个键各自得到 202 | 重试只在提交它的账号与工作区里；身份或工作区变了，回执不再发出请求，也不再说可以重试 |
| R3-02 | 中 | 幂等记录过期以后，原键不能保证重放原收据 | 属实：docs/07 第 2 节只保证保留期内（至少 30 天） | 重试的保证限在保留期内、从首次提交算起；页面里的回执取 24 小时，过了不再重试，由使用者核对后决定 |
| R3-03 | 中 | OpenAPI 接受 `website/memo`、`note/video`、`null/bookmark` | 属实 | `IngestionItem` 加 `allOf` 的两个条件：memo、snippet 配 note，bookmark、video 配 website，与建表脚本一致；这三个反例与五个合法组合用 Draft 2020-12 校验过 |

高、中级条数：3。
