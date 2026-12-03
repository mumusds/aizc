# ADR-038 回执区域的截图比对并入 T099（审核记录）

审核者 Codex（只读）。改合同（`contracts/requirements.json` 的 R001 与任务表 T001 的验收），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t001-screenshot-adr`，从 `origin/main`（`5537c79`）拉出，审核范围是它之后的改动：R001 与 T001 验收里的一句，ADR 正文与变更记录，生成的 `tasks/TASKS.md`。编号跳过了还在 PR 里的 ADR-032 到 ADR-037（PR #35、#40、#43、#45、#48、#49）。

## 测量

- **环境**：T001 第 3 片的分支 `agent/t001-e2e`，从 `60c0710` 起，`tests/e2e/backend.py` 加上 worker（当时没有提交）。Playwright 的 Chromium，1440×900，浅色，中文。
- **做法**：
  - 原型 `design/web/index.html?theme=light&lang=zh&fresh=1#/home`，与产品的首页（真实的接口与 worker），各在命令栏里存入一次 `https://example.com/post/1`，等它完成，再截取回执区域（区块标题与列表）。
  - 差异按 Playwright 默认的逐像素阈值计：YIQ 色差，阈值 0.2，不做抗锯齿判别，所以只会多算、不会少算。
  - 两张图尺寸不同时，按左上角对齐，只在一张图里有的像素全算作不同，分母是两张图宽与高各取较大的那个面积。这是测量脚本的读数，不是 T061 比较器（`toHaveScreenshot`）的结论；比较器遇到尺寸不同的两张图直接判为不同。
- **脚本、截图与结果**：`reports/runtime/adr38-measure/`（主工作区也存了一份）。脚本是 `probe.spec.ts`，三次运行的截图与尺寸各在一个目录里。各文件的 SHA-256 在同目录的 `SHA256SUMS` 里，这个文件自身的 SHA-256 是 `66f466a4fd11a46214882694fed824fe7721b19bcf218e619206269201e5174a`。

| 运行 | 产品这一侧的改动（只在测量里注入样式） | 两边的尺寸 | 不同的像素 |
|---|---|---|---|
| `e2e-20261203T133706619Z` | 回执区域设成原型的 760px 宽 | 760×96 与 760×100 | 5,392 / 76,000 = 7.09% |
| `e2e-20261203T133723516Z` | 另把行标题设成 15px、说明行上方间距设成 2px | 760×96 与 760×96 | 218 / 72,960 = 0.30% |
| `e2e-20261203T133730930Z` | 再把状态胶囊设成内边距 9px、圆角 11px | 760×96 与 760×96 | 100 / 72,960 = 0.14% |

不设宽度时，产品的回执区域是 1392×100，原型是 760×96。

## 验证

每轮修复以后都重跑一遍，下面的表是最近一遍。之前的几遍每条命令的退出码都是 0：`c4f67c6`（第 1 轮之前），运行目录 `reports/runtime/adr38-verify-20261203T133857Z/`，`run.txt` 的 SHA-256 `e1765ff066a17bc943aa686a4f10e129d57985d09e999e4832bf3077e50470a3`；`445017e`（第 1 轮修复），运行目录 `reports/runtime/adr38-verify-20261203T135014Z/`，`run.txt` 的 SHA-256 `45b73fd150e2d0b87dee5340bbcd4e3b54b2379c350b58ccb537d8d9f54a2535`；`c480d54`（第 2 轮修复），运行目录 `reports/runtime/adr38-verify-20261203T135744Z/`，`run.txt` 的 SHA-256 `4374f1caa5e14e6cb32bf0596e6c2ade70644ec882f1f3def30914d1cef5c099`；`9ccb2cf`（第 3 轮修复），运行目录 `reports/runtime/adr38-verify-20261203T140641Z/`，`run.txt` 的 SHA-256 `6e9a4f4e80b0197ba4a1e442b06ddd0d613184ee1af39f021c5347e00a8770f8`；`43ca9ca`（第 4 轮修复），运行目录 `reports/runtime/adr38-verify-20261203T141202Z/`，`run.txt` 的 SHA-256 `ae2bf8ee269ef874897200eed70d9308818b02db6f5b1177f77a239913441f4b`。

- 受测提交：`86c041d`（工作区干净）；Python 3.12.14；PostgreSQL 17.12（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr38-verify-20261203T141622Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `749f529aafe779e52d26c6c2e6ef6bf84f8973e0bf61a2ce085e282425357c5a`

| 命令 | 结果 |
|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | 退出码 0，PASS，286 个文件 |
| `.venv-docs/bin/python scripts/verify.py --profile docs` | 退出码 0，537 通过、0 失败、0 跳过 |
| `.venv-docs/bin/python scripts/verify.py --profile reference` | 退出码 0，364 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile design` | 退出码 0，50 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile db` | 退出码 0，30 通过 |
| `.venv-docs/bin/python scripts/gen_docs.py --check` | 退出码 0 |
| `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main` | 退出码 0，合同改动都有 ADR |

| 档 | `run_id` | 文件与 SHA-256 |
|---|---|---|
| manifest | `20261203T141622-manifest` | `result.json` `c7d7848c8ee85cedfafc24e27eb78f39ca25375c0dfc5a93524ee814cae3c20b` |
| docs | `20261203T141622-docs` | `result.json` `61a75977d25c08fe1c350f006077a8c1bf03629b336504a35787a2cad23a9d35`；`pytest-docs.log` `339f1b23a412ae453e3b5c3493615087aa02b51da133ab6ee24fdb08785db414` |
| reference | `20261203T141653-reference` | `result.json` `8900c7592974e2e56e9e73a7913ed6c86446afe3de71a016d27af5d08846fca5`；`pytest-reference.log` `fd21c304b54007735f553713febfcd004852be5c2f7d084a3ed0bc75e5623982` |
| design | `20261203T141701-design` | `result.json` `8d3730f8f1b29711fda079482cbb899aa5d781918a3804a6e3d79f94bc200d1a`；`pytest-design.log` `2247db1478c41d68a41a284f3c03df1ff5cc2f7d33b156623a9823163c61e2bc` |
| db | `20261203T141702-db` | `result.json` `36b3d84bc12888c291c82fd0d2e6fbdecbc3d9172bed1c557962fd6b2c8e19c2`；`pytest-db.log` `f3ebf4ba8872b024416fabde91b6cb3223ba826d471d55c79c7a58192a7bd634` |

## 第 1 轮

- 审核的提交：`5537c79...f8ea353`
- 结论：changes_requested；高 0、中 4。
- 原始结果：`reports/runtime/codex-review-20261203T134016Z-r1.B3eYwM/review.json`，SHA-256 `1d1c58dd90007d5bcdab020ca687a0d7af7b36b7025f575103c29aed53480e3f`

| 编号 | 级别 | 问题 | 核实 | 处理（`445017e`） |
|---|---|---|---|---|
| ADR038-01 | 中 | T061 的步骤仍写“存入回执在 T001” | 属实 | T061 的这一步改为：存入回执页与回执区域的截图比对在 T099，T001 核对回执行的四项内容。待合并的 ADR-034 也改过这一行，两个 PR 先后合并时要合起来（首页与命令菜单按 ADR-034 归 T099） |
| ADR038-02 | 中 | T099 只比整页，一条回执行的差异在 1440×1100 里占不到 1%，会被放过 | 属实 | T099 的验收加上：同一次普通链接存入的回执区域单独截图比对，差异按这一区域计算，阈值相同 |
| ADR038-03 | 中 | 7.09% 没有说明尺寸不同时怎么计，不能当作正式比较器的结论 | 属实 | ADR 与记录写明这是测量脚本的读数：按左上角对齐，多出的行全算不同，分母取较大的面积；正式比较器遇到尺寸不同直接判为不同 |
| ADR038-04 | 中 | 三种引擎的回执行比对被写成已有的覆盖 | 属实：那些端到端测试还没有提交 | 决定、代价与测试三段改为 T001 第 3 片要交付的要求，届时在它的记录里写明用例、提交号与结果 |

高、中级条数：4。

## 第 2 轮

- 审核的提交：`f8ea353...f89ef66`
- 结论：changes_requested；高 0、中 1；后续待办 1 条。
- 原始结果：`reports/runtime/codex-review-20261203T135123Z-r2.VYIhc7/review.json`，SHA-256 `496d302905346b9137770db6516ffc1c2ca61b348c18e076a8e791702cb14ab5`

| 编号 | 级别 | 问题 | 核实 | 处理（`c480d54`） |
|---|---|---|---|---|
| ADR038-05 | 中 | 完成以后逐字比标题，会把取到网页标题的产品判错：原型的回执一直显示链接 | 属实：原型把标题抄进回执，之后取到的标题只进资源 | 验收写明比的是还没有取到网页标题时的那一行（M1 不抓取网页，标题一直是链接）；取到标题以后换成标题，归 T006、T007 验证 |

后续待办：ADR-034 分支也修改了 T061 的同一步骤和 T099 的验收。合并两个分支时需同时保留首页、命令菜单、回执整页及普通链接回执区域的比对要求。

高、中级条数：1。

## 第 3 轮

- 审核的提交：`f89ef66...31a89d0`
- 结论：changes_requested；高 0、中 2；后续待办 1 条（与 ADR-034 合并时保留四项比对，同第 2 轮）。
- 原始结果：`reports/runtime/codex-review-20261203T135852Z-r3.OU2DLU/review.json`，SHA-256 `4a29e1400ee6d1c9613b6a575b17532d5e9259293002b98e64b33d4a3dab3653`

| 编号 | 级别 | 问题 | 核实 | 处理（`9ccb2cf`） |
|---|---|---|---|---|
| ADR038-06 | 中 | T099 的回执区域截图在产品换上网页标题以后会比不过；截图的时机也没定 | 属实：原型回执一直显示链接 | T099 的验收写明：用受控的文章页，网页标题与所存的链接相同；两端都显示完成以后截取区块标题与这一条回执 |
| ADR038-07 | 中 | “取到标题以后换成标题”交给了 T006、T007，任务表里没有这一条 | 属实 | 归 T007（取网页标题），它的步骤加上：用受控页面（网页标题与链接不同）在端到端测试里验证同一条回执从链接换成网页标题 |

高、中级条数：2。

## 第 4 轮

- 审核的提交：`31a89d0...a60629a`
- 结论：changes_requested；高 0、中 2；后续待办 1 条（与 ADR-034 合并时保留四项比对，同前两轮）。
- 原始结果：`reports/runtime/codex-review-20261203T140749Z-r4.cMEvqH/review.json`，SHA-256 `58d891bf68d7412305741316277fcf62a9844434ea327d31fdd25eb53ac4d044`

| 编号 | 级别 | 问题 | 核实 | 处理（`43ca9ca`） |
|---|---|---|---|---|
| ADR038-08 | 中 | 等完成以后再比“标题仍是链接”：T007 接入以后，产品在完成前就换成网页标题，这条端到端测试会把正确的行为判错 | 属实 | 验收分成两个时点：取到网页标题之前比类型标记、标题与说明，处理完成以后比状态；T007 的步骤加上：接入时这条测试改用受控文章页、延迟返回正文，先比前三项，放行以后比状态 |
| ADR038-09 | 中 | T099 的回执区域截图只固定了标题，模型生成的标签（R009）会让产品多出原型没有的内容 | 属实 | 截图条件加上：干净的工作区，没有显式标签与自动加标签的规则，文章的有效 `ai_policy` 是 disabled，不生成标签与简介；标签的展示仍由 R009 验收 |

高、中级条数：2。第 3、4 轮都是 2（第 2 轮 1），连续两轮没有减少，按规则停审，做收口复核。

## 收口复核

只审第 4 轮之后的修复（`a60629a...6995d86`）。

- 结论：pass；高 0、中 0、低 1；后续待办 2 条。
- 原始结果：`reports/runtime/codex-review-20261203T141309Z-rclosing.WPYsHW/review.json`，SHA-256 `5db9c53247406c848b64820192680bcde3745a225895f9a1713a4e845143b636`
- 审核意见：可合并。R001 与 T001 的验收逐字一致，T007 已明确回执断言的两个时点。T099 固定了标签条件，整页和回执区域仍各自执行 2% 阈值。生成文档与清单均一致，未发现新增高、中级缺陷。

| 编号 | 级别 | 问题 | 处理（`86c041d`） |
|---|---|---|---|
| ADR038-C01 | 低 | “M1 不抓取网页，两个时点的回执相同”把状态也算进去了 | 改为：M1 不抓取网页，处理完成时标题仍是链接，所以 M1 的端到端测试可以在完成以后一次核对四项 |

后续待办：
- 合并 ADR-034 时，T061 的步骤与 T099 的验收要同时保留首页、命令菜单、存入回执整页与普通链接回执区域四项比对。
- T006 先于 T007 接入真实抓取：那时要先把 T001 与原型比回执行的端到端测试改用本地受控地址（现在用 `https://example.com/post/1`，M1 不抓取，没有请求出去）。

审核结束。高、中级条数依次是 4、1、2、2，收口复核 0。
