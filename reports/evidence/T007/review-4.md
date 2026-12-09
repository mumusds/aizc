# T007 第 4 片审核记录：表格与公式成为块（ADR-057）

本片叠在 T007 第 3 片 `agent/T007-extract` 上（审核范围是相对它的三点差异），审核合同是 ADR-057 第 1–7 条，以及它引用的 docs/10 第 2 节与 ADR-056（清洗规则、第 13 条）。

本片的改动：
- 合同（提交 `56bc3c4`）：ADR-057；docs/29 第三十九批；`MANIFEST.json`。
- 实现（提交 `9060137`、`c79b65d`，变异测试以后 `98fc5a7`；其间合入第 3 片 `b2dc71c`、`e8f6f11`、`d0ea822`、`f245b1b`、`e04f0af`）：`backend/app/content/extract.py`（数据表、排版表格、单元格与行的隐式结束、公式、TeX 脚本与 KaTeX）；新测试 `tests/unit/test_content_tables_math.py`。手写约 470 行，其中测试约 185 行。

审核之前：`test_content_tables_math.py` 与 `test_content_extract.py` 148 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–3 片之后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s4.py`：59 个变异体，每个去掉或削弱一条规则（单元格与行的隐式结束；数据表与排版表格的判断：`role`、一个单元格、单元格里的表格与标题、超长单元格及其边界；不在单元格里的内容在前；`colspan`、`rowspan` 只认 ASCII 数字与上限；单元格的文字、换行、代码、图片的 `alt`、标记；说明；表格的 `text`；数据表的单元格不做正文；行间公式、行内公式的标记、TeX 与 MathML、只有 MathML 的公式显示的文字、空公式；`math/tex` 脚本与 KaTeX 的写法；MathML 的界限），在分离的检出里各跑一次两个测试文件（`-x -W error`）。

- `f245b1b`：日志 `t007s4-mutants-f245b1b.log`（SHA-256 `17158469740b9ddbb9357834f6ba2b7c88838bfb1e419d8d05433fff1eaf9246`）。未变异 148 个通过；59 个里 57 个被杀，2 个存活：单元格里图片的 `alt` 不折叠空白（测试的 `alt` 只有两端的空白，单元格的文字本来就去掉两端），任何带 `type` 的脚本都当公式（测试只有不带 `type` 的脚本）。都是测试缺口。
- 修复 `98fc5a7`：单元格里的 `alt` 中间有换行与连续空格；`text/javascript` 与 `application/ld+json` 的脚本不是公式。
- `98fc5a7`：日志 `t007s4-mutants-98fc5a7.log`（SHA-256 `24a7e0ed9cbda42468a7a11dc013f3108cc17baa1d8aec64ad68771aed5cdbf8`），脚本 SHA-256 `d67fdb672fd8f094bcf0f4e8be97571eff9952432e1e5c1dc5d966caf374a2be`。未变异 148 个通过；59 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

`e04f0af`（第 4 片的头，含第 3 片与第 2 片的修复）上在分离的检出里跑 `scripts/run_gates.py --established`（`TECHVAULT_TEST_DATABASE_URL` 指向本机的 PostgreSQL 17），2026-12-09 05:23–05:51（UTC）：G0、G1、G2、G3、G4、G6 全部 PASS（G2 1104 个，G3 385 个，G4 190 个，G6 2034 个用例通过），工作区干净，期间机器上没有跑别的测试。结果 `reports/runtime/t007s4-gates-e04f0af/gates.json`（SHA-256 `b6acf677d2a758c676647510e035b3833d3260fba0f02b6f61a4e9f3f067b8ca`），各档日志在同一目录。第 3 片的审核记录（`review-3.md`）以这一次为它的门禁。

门禁以前另修了第 2 片的一个测试：负载下（忙进程是核数的两倍）`test_a_child_given_up_on_is_killed_with_its_whole_group` 失败过一次，原因是读 `/proc/<pid>/stat` 时进程正被回收，内核回 ESRCH（`ProcessLookupError`），测试的辅助函数只把“文件不在”当作进程已结束。修在 `agent/T007-sandbox`（`602194f`），合入第 3、4 片。
