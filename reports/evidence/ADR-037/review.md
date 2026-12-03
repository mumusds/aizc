# ADR-037 存入回执每一项的标题与子类型，回执的文案键（审核记录）

审核者 Codex（只读）。改合同（`contracts/openapi.yaml`、`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t001-receipt-adr`，从 `origin/main`（`5537c79`）拉出，审核范围是它之后的改动：`IngestionItem` 的 `title` 与 `resource_subtype`（以及 `resource_type` 放宽的含义与 `allOf` 的条件），两份目录各 12 个回执的键（第 6 轮修复以后）与 1 个命令栏提示的键，ADR 正文、变更记录与 docs/07 第 7 节的一句。编号跳过了还在 PR 里的 ADR-032 到 ADR-036（PR #35、#40、#43、#45、#48）。

## 验证

每轮修复以后都重跑一遍，下面的表是最近一遍。之前的几遍每条命令的退出码都是 0：`431aeaa`（第 1 轮之前），运行目录 `reports/runtime/adr37-verify-20261203T112229Z/`，`run.txt` 的 SHA-256 `4e103d471e47193129c1919d72f241df45c9c7d6f4f5e6a019c1f27a4ea60b72`；`8535676`（第 1 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T113346Z/`，`run.txt` 的 SHA-256 `d13a5869ca99089303951d9e9e2c090fa8314f1bb541cd216ab8315907f3f758`；`0052112`（第 2 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T114544Z/`，`run.txt` 的 SHA-256 `bdc08c5c817cfffde1e7129b9c49c21f7ea0d1b9c014e4b1b759f4dca9dbc5b9`；`cf406bb`（第 3 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T120603Z/`，`run.txt` 的 SHA-256 `83a7f63990ab99b2601093fdc7b9889a7dd5e0de8b0e354025d7c67342134c70`；`8a0321a`（第 4 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T122304Z/`，`run.txt` 的 SHA-256 `225f6b1de1711b6f3abddebc2048d62f6ef215da536b0dad3b53b4af12217aa8`；`4f0e707`（第 5 轮修复），运行目录 `reports/runtime/adr37-verify-20261203T124120Z/`，`run.txt` 的 SHA-256 `aee4912dad7cb3694a0f0a8dac0ce40d3a561dca86e09da0e25dee92fb406911`。

- 受测提交：`6fa8d42`（工作区干净）；Python 3.12.14；PostgreSQL 17.12（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr37-verify-20261203T125453Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `c2687a507774139ee7c8c28f2866eb36705ffb81e431c111309fbc76979ad559`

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
| manifest | `20261203T125453-manifest` | `result.json` `f5738dc40b9bfc9dec5eef24d25de2c4dc182c1989fc70db9d815639aa22a4ac` |
| docs | `20261203T125453-docs` | `result.json` `96465c197cc4f6156a711cbc8638539e4cf077395abc353874413eb774d21ad3`；`pytest-docs.log` `63237384d3bdecce8ef4fd06600b27c46306f2b32a810f2e229089fb0493f63c` |
| reference | `20261203T125524-reference` | `result.json` `3b3e6522a534965c5bf0224cd2bd2dadf1e09c6af19504c722704a44683bf0fb`；`pytest-reference.log` `4a62c1b927eca6a9b2dfca4999b6aa5de1b66fe337a38091b375aeae10e7ebca` |
| design | `20261203T125532-design` | `result.json` `45112012061aa782a93a1a383b90335165e99aa5ec0f79244d3a7180cd5eb66a`；`pytest-design.log` `2247db1478c41d68a41a284f3c03df1ff5cc2f7d33b156623a9823163c61e2bc` |
| db | `20261203T125533-db` | `result.json` `63d8868b405508a704182e29e2a87f37cd9d8bad5706b7c42e3d27ded3dfa5a1`；`pytest-db.log` `e96f3d895f68534449548ccc58129260a39a62a585b34ef9087ce628b39f9c46` |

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

## 第 4 轮

- 审核的提交：`4ef84b9...ad2a69a`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条（T011 对齐 `receipt.exists`，同前几轮）。
- 原始结果：`reports/runtime/codex-review-20261203T120709Z-r4.eVvr7T/review.json`，SHA-256 `91f05cf2c9f57dfad400bb770c63681197e6383857a4125a15789b30064d6f0b`

| 编号 | 级别 | 问题 | 核实 | 处理（`8a0321a`） |
|---|---|---|---|---|
| R4-01 | 中 | 加了必有字段，新旧回应却共用 `2.1.0-spec` 一个版本 | 属实：docs/07 第 7 节要求发新版本；规格还没有发布，ADR-036 加必有字段也没有升版本 | ADR 写明发布之前合同在原版本上修订、接口与界面同一个 PR 升级；docs/07 第 7 节加一句；第一次发布以后照第 7 节 |
| R4-02 | 中 | 过了重试期限，`receipt.unknown` 仍说可以重试 | 属实 | 两份 `receipt.unknown` 去掉“可以重试”；重试是这一行用 `error.retry` 的按钮，只在账号、工作区与 24 小时的边界之内出现 |

高、中级条数：2。

## 第 5 轮

- 审核的提交：`ad2a69a...5fac29e`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条（T011 对齐 `receipt.exists`，同前几轮）。
- 原始结果：`reports/runtime/codex-review-20261203T122415Z-r5.WyG9vB/review.json`，SHA-256 `6a1d3011e5529ac3401b3669bf152eafda346e3daba5addc4a2c00c43077a24f`

| 编号 | 级别 | 问题 | 核实 | 处理（`4f0e707`） |
|---|---|---|---|---|
| R5-01 | 中 | 有 `resource_id` 的项类型仍可为 null | 属实：`resources.type` 不能为空 | `allOf` 加条件：`resource_id` 不为空时 `resource_type` 是字符串；反例与合法组合用 Draft 2020-12 校验过 |
| R5-02 | 中 | 服务器明确拒绝的载荷仍被说成可以原样重试 | 属实：413 再发也是 413 | 原样重试只给结果不明的回执；离线没发出与服务器拒绝的，输入放回命令栏，改过或再按回车是新的一次存入，用新的键 |

高、中级条数：2（第 4 轮也是 2，没有减少）。

## 第 6 轮

- 审核的提交：`5fac29e...b36330f`
- 结论：changes_requested；高 1、中 1、低 1；后续待办 1 条（T011 对齐 `receipt.exists`，同前几轮）。
- 原始结果：`reports/runtime/codex-review-20261203T124229Z-r6.h6DWsa/review.json`，SHA-256 `7b4bc30658ab5d1e6d5237b92dd33ba11a3c77ac4a62f659cd340fbf7afde77c`

| 编号 | 级别 | 问题 | 核实 | 处理（`6fa8d42`） |
|---|---|---|---|---|
| R6-01 | 高 | 没有存入的输入放到命令栏已有的字前面，会改变下一次回车的动作（行首的 `/加密` 不再在行首） | 属实 | 只放回空着的命令栏；命令栏有字时回执保留完整输入，空出来以后用这一行的“放回命令栏”取回（新加 `receipt.restore`，每份目录共 13 个键） |
| R6-02 | 中 | 第一次提交得到 401 或 429 时用哪个键没有写明 | 属实 | 第一次提交得到登录失效以外的 4xx（含 CSRF、限流）是 `receipt.error`：确定没有写入；结果不明之后的重试得到这些回应仍是 `receipt.unknown`。401 当时写的是“回执随会话结束”，收口复核 C-01 指出这样会丢输入，已改（见收口复核） |
| R6-03 | 低 | 记录开头仍写每份目录 10 个回执键 | 属实 | 开头的范围改为 12 个回执键与 1 个命令栏提示键（之后又因 R6-01 加了 1 个），各轮记录不动 |

高、中级条数：2。第 4、5、6 轮都是 2，连续两轮没有减少，按规则停审，做收口复核。
