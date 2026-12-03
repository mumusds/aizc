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

- 受测提交：`c4f67c6`（工作区干净）；Python 3.12.14；PostgreSQL 17.12（容器 `tv-pg17`，`TECHVAULT_TEST_DATABASE_URL`）
- 运行目录：`reports/runtime/adr38-verify-20261203T133857Z/`，`run.txt` 记着提交、工作区状态、环境、起止时间与每条命令的退出码，SHA-256 `e1765ff066a17bc943aa686a4f10e129d57985d09e999e4832bf3077e50470a3`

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
| manifest | `20261203T133857-manifest` | `result.json` `44fe0259173f96aebf2641e1357847e0026e3d29b50061cae57c19c2f57117c1` |
| docs | `20261203T133857-docs` | `result.json` `62bb0ab54f7ae49c759593c6d08bddf4096c764021956d0cf36cdbc413e5ba07`；`pytest-docs.log` `e56dadc793c19735ff5f478ed043bc11fbc0febf90895f784b532c58c3afbfac` |
| reference | `20261203T133929-reference` | `result.json` `0dc1b7569a0105f6d6f6e714bb71e2d88cafb5e87afee5d49d613955a98ab83f`；`pytest-reference.log` `9009be2fdabc9ef1722fa8d964a077fb4c84a749470bbb736ca5853de098066c` |
| design | `20261203T133937-design` | `result.json` `4929302ee4fc2115eacb575ea91a1310612e703c7cb4613f469976d26abb7525`；`pytest-design.log` `363f82555ff2445bc2ca00d28b6bea1160e34a0b94e80f9819905f28049ef292` |
| db | `20261203T133938-db` | `result.json` `91b11f305f4ec3796ebcc369b184ff648ca1d380bab1551b82d83e9dcfc43d12`；`pytest-db.log` `faa3c137a54133e9f1996ed4f954c847f15a8bbffcd32adaa280d8ea8511d1c6` |
