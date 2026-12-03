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

每轮修复以后都重跑一遍，下面的表是最近一遍。之前的一遍在 `c4f67c6` 上（第 1 轮之前），运行目录 `reports/runtime/adr38-verify-20261203T133857Z/`，`run.txt` 的 SHA-256 `e1765ff066a17bc943aa686a4f10e129d57985d09e999e4832bf3077e50470a3`，每条命令的退出码都是 0。

- 受测提交：`445017e`（工作区干净）；Python 3.12.14；PostgreSQL 17.12（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr38-verify-20261203T135014Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `45b73fd150e2d0b87dee5340bbcd4e3b54b2379c350b58ccb537d8d9f54a2535`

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
| manifest | `20261203T135014-manifest` | `result.json` `125076b65207f6a8e035981642293392d97d16440bf563b288fa09bb6c78c110` |
| docs | `20261203T135014-docs` | `result.json` `584d944a10cae17c58d807d393cdcb7edddc902518fac9a79cb11c21a9583da5`；`pytest-docs.log` `cc39a8f3f2f71137fe1f30643920ab12fb9d933fd84a5f4fe310c02c76657cf6` |
| reference | `20261203T135044-reference` | `result.json` `4059e26b589778d62f650b5eb799471a37defef04e98d4d2d9477b012d5bc104`；`pytest-reference.log` `fd21c304b54007735f553713febfcd004852be5c2f7d084a3ed0bc75e5623982` |
| design | `20261203T135053-design` | `result.json` `546e2f882c2ebcf89babca7aa4430bc27b881947161874c25b1a64bee8b625a5`；`pytest-design.log` `46e40c4aa685aabf039937bae986ba0f4f4e33b06dcc97ea9ab1610192572116` |
| db | `20261203T135053-db` | `result.json` `e1a15b6b15434f1621864f21078471001f1376f4352aaee408a9dfaa28714344`；`pytest-db.log` `9d5c2c5f39488db776faa3818ff878ef19027bf0afd551a92e5e1bad8f51c247` |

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
