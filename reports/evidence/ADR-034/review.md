# ADR-034 首页与命令菜单的整页截图比对并入 T099（审核记录）

审核者 Codex（只读）。改合同（`contracts/requirements.json`）与任务表，审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t037-screenshot-adr`，叠在 ADR-033（PR #40，`agent/t038-key-names`）之上，审核范围是 `9c4674c` 之后的改动：ADR 正文、R037 与任务表里 T037、T099 的验收与 T061 的步骤、生成的任务表、变更记录、清单。

## 测量

ADR 背景里的尺寸来自 T037 第 3 片的分支 `agent/t037-bar`（`7505187`）上一个未入库的 Playwright 用例：在同一个 Chromium 里分别打开原型首页（`design/web/index.html?theme=…&lang=zh&fresh=1#/home`，以及 `#/home?demo=menu`）与登录后的界面首页，各自截取 `.cmd--hero`（命令菜单打开时连同菜单），用 `toHaveScreenshot` 所用的比较器按 2% 比较。四项（明、暗两种主题 × 两页）都因尺寸不同而失败：命令栏 760×70 对 1392×62，连同菜单 760×698 对 1392×686。

- 用例与输出：`reports/runtime/adr34-measure-20261203T022531Z/`（主工作区也存了一份）
  - `home.look.spec.ts`，SHA-256 `62b3fd13cb63f99e66b794878e7aeb5c7d97a98d8530538b87c1b801193371c9`
  - `home.look.log`（`npm run test:e2e -- tests/e2e/home.look.spec.ts --project chromium`，退出码 1），SHA-256 `bc781894daa8adda209162d96dbadd6ecab9f43a83af70c7b4edcb1caa9d1a17`
  - `e2e-run/`：这次运行的截图与 trace

## 第 1 轮

- 审核的提交：`9c4674c...0d18f10`
- 结论：changes_requested；高 0、中 4、低 1；没有后续待办。审核意见：R037、T037、T099 的验收文字已迁移，2% 阈值保留，生成文档与清单吻合
- 原始结果：`reports/runtime/codex-review-20261203T024433Z-r1.fOLXxS/review.json`（主工作区也存了一份），SHA-256 `276d688fe5d8794071a039fc6e3c6c3f17e7192848c9674d613a87bd44fd5d87`

| 编号 | 级别 | 问题 | 核实 | 处理（`4dca861`） |
|---|---|---|---|---|
| ADR034-01 | 中 | T061 的步骤仍写着首页与命令菜单的比对在 T037 | 成立 | T061 的步骤改为：存入回执区域在 T001，三页整页比对在 T099（ADR-034） |
| ADR034-02 | 中 | “通知没有任务实现”与 T042 的通知中心冲突，状态栏组件已归 T061 | 成立 | 背景与待决事项写明 T042、T061 的现有归属；要人分配的是左侧导航、示例、“最近存入”与首页接入通知和状态栏 |
| ADR034-03 | 中 | 缺本次合同改动的四档验证证据 | 成立 | 在修复后的提交上重跑并登记（见“验证”） |
| ADR034-04 | 中 | 代价段里的行为测试在另一条分支 | 成立 | 写成 T037 合并以后的覆盖，注明 `agent/t037-bar` 与提交；尺寸测量的来源见“测量” |
| ADR034-05 | 低 | hero 的令牌差异还有模式标签的 7px 上下内边距 | 成立 | 列为四个数值 |

高、中级条数：4。

## 验证

- 受测提交：`4dca861`（工作区干净）；Python 3.12.14；PostgreSQL 17（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr34-verify-20261203T025002Z/`（主工作区也存了一份），`run.txt` 记着提交、工作区状态、环境与每条命令的退出码，SHA-256 `bef5965c0fad32803e27443c909682c106914704a8fef75a7e7a7f52381d9731`

| 命令 | 结果 | 日志与 SHA-256 |
|---|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | 退出码 0，PASS，286 个文件 | `verify-manifest.log`，`7b6a6e0a09e1f345c3a67ab301cae11daff8a5b84ccb0a38aeed547ad3957414` |
| `.venv-docs/bin/python scripts/verify.py --profile docs` | 退出码 0，537 通过、0 失败、0 跳过 | `verify-docs.log`，`53d9a4d7234c3390c2565613290823f9be311d4eb653865c4798b9d7e4722444` |
| `.venv-docs/bin/python scripts/verify.py --profile reference` | 退出码 0，364 通过 | `verify-reference.log`，`5a5d0cba6db6d9a1e30e565cd3dbf386f1b494c14317bdd1024ac86125efb14f` |
| `.venv-docs/bin/python scripts/verify.py --profile design` | 退出码 0，50 通过 | `verify-design.log`，`ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `.venv-docs/bin/python scripts/verify.py --profile db` | 退出码 0，30 通过 | `verify-db.log`，`6508a38d27c5e1de3e19c495f7630a2767bdfd35c092c6bf691bd9d7b3e436e0` |
| `.venv-docs/bin/python scripts/gen_docs.py --check` | 退出码 0 | `gen_docs.log`，`0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877` |
| `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main` | 退出码 0，合同改动都有 ADR | `check_contract_adr.log`，`6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b` |

各档日志的内容只有结论行，与 ADR-033 那次的日志逐字相同，所以哈希相同；受测提交以 `run.txt` 为准。

`verify.py` 每档还写了自己的运行目录（`run_id`），里面是 `result.json`（档、开始时间、Python、通过数、失败数、跳过数、实际命令）与 pytest 的原始输出。`result.json` 不记提交；这五个运行都在 `run.txt` 那次运行之内（02:50:02 到 02:50:41，`run.txt` 记着受测提交 `4dca861` 与工作区干净），按 `run_id` 对应：

| 档 | `run_id`（`reports/runtime/` 下，主工作区也存了一份） | 文件与 SHA-256 |
|---|---|---|
| manifest | `20261203T025002-manifest` | `result.json` `3c5879a6346f40cae4b2416d5eb8f18ee327d979189d6dead280abfdda973499` |
| docs | `20261203T025002-docs` | `result.json` `d66f9c0ce7c5170920f5d9013bcb2b005a2bad56ff21401a399d44a7cc6c8d8a`；`pytest-docs.log` `974049d98f23dded0fda687d096c324fede199aa1d3ddbccd2d273f2d14080cd`；`junit-docs.xml` `c528e00bdac943f33167e9b83c89e5839df4175fc518a21ddaab33a818ca4752` |
| reference | `20261203T025032-reference` | `result.json` `12f06dc63f44b5ec4b04c2e75d3434eb45d086aab923945583251656c760daf4`；`pytest-reference.log` `fd21c304b54007735f553713febfcd004852be5c2f7d084a3ed0bc75e5623982`；`junit-reference.xml` `3d318360d5e4127108ffb053ef432809c2de49b20244f17903cee0d79548636a` |
| design | `20261203T025041-design` | `result.json` `36f7e9c90dad31baf319c5347d44abd2f0a8122863ad93d8721c6db884eb33c5`；`pytest-design.log` `2247db1478c41d68a41a284f3c03df1ff5cc2f7d33b156623a9823163c61e2bc`；`junit-design.xml` `e224e5549168e057b86cc4140a0031f9d50eec52f61b6e76568e93311ce45571` |
| db | `20261203T025041-db` | `result.json` `afbb7cb42913d5c3ddf2e2e2372e5a2a0f6663527a307a0898d0789c42de0b3d`；`pytest-db.log` `ea8060d9e50cf6f93a20881ab972646a5c7ff287ac239adfc7ef51cac320e460`；`junit-db.xml` `8a2fca87c7dd46fe3f05e2ec2d939c45ea4f4aa0de20255dc4e8378ee50d2027` |

## 第 2 轮

- 审核的提交：`9c4674c...2198f52`
- 结论：changes_requested；高 0、中 1、低 0；没有后续待办。审核意见：两页整页比对已移至 T099，2% 阈值保留，生成文档与清单一致
- 原始结果：`reports/runtime/codex-review-20261203T025123Z-r2.lrbJzO/review.json`（主工作区也存了一份），SHA-256 `68adf40e1a0d96c9906f04b147cf731f3c8004d6ac1f9625a9597de4ca6d4dae`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| ADR034-R2-01 | 中 | 四档的哈希只覆盖终端结论行，与 ADR-033 那次逐字相同，定位不到这次运行的原始结果 | 成立 | 补登每档的 `run_id`、`result.json`、pytest 日志与 junit 文件的哈希，并写明它们与 `run.txt` 的对应 |

高、中级条数：4、1。

## 第 3 轮：通过

- 审核的提交：`9c4674c...f1f2127`
- 结论：pass；高 0、中 0、低 1；没有后续待办。审核意见：T099 已接下三页整页截图比对，每页差异仍不得超过 2%；合同、任务表、生成文档与清单一致，逐档证据索引已补齐，可由负责人合并
- 原始结果：`reports/runtime/codex-review-20261203T025901Z-r3.NhTc0v/review.json`（主工作区也存了一份），SHA-256 `a42c7362fbf6743af271f8168d44b4c6447d35f83d0093790d1009a1ab6a9d0d`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| ADR034-R3-01 | 低 | 通知中心的依据写成 docs/33 第 6 节，实际在第 3 节“通知通道”的“应用内”一行 | 成立 | 改为第 3 节，清单重新生成 |

高、中级条数：4、1、0。第 3 轮通过，审核结束。
