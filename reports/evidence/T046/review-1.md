# T046 审核记录：抽取之前先还原代码块（ADR-068）

本任务叠在 T007 第 14 片 `agent/T007-markdown-backfill` 上（审核范围是相对它的三点差异），因为它改的是 T007 的抽取（BACKLOG：T046 依赖 T007）。

审核合同：
- ADR-068 第 1–7 条；
- 它引用的决定 D11，docs/36 第 2–5 节，`contracts/vectors/code_block.json`，`fixtures/code_blocks/`，ADR-054、ADR-056、ADR-057、ADR-061、ADR-064；
- 参考实现 `validation/reference_v2.py` 的 `normalize_code_blocks`（ADR-068 第 2–4 条写明了与它的差异）。

本任务的改动：
- 合同（提交 `e38ebe4`）：ADR-068；docs/29 第五十批；`MANIFEST.json`。
- 实现（提交 `836bb70`，补测试以后 `014d359`、`2692b97`、`2a24a90`）：
  - `backend/app/content/code.py`（新）：代码容器、装饰、行号列、语言、行的还原与首尾清理。
  - `backend/app/content/extract.py`：第 0 步 `code_first`，在清洗的其余各步之前；代码块读第 0 步的结果。
  - `tests/unit/test_content_code.py`（新）：68 个用例。
  - 已有的测试随 ADR-068 第 5 条改（末尾的换行、开头的空行不再算代码）：`tests/unit/test_content_extract.py`、`tests/unit/test_content_markdown.py`、`tests/security/test_content_sandbox.py`。
- 手写约 150 行代码与 230 行测试。

审核之前的检查，都通过：
- `tests/unit/test_content_code.py` 68 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1298 个；
- 与内容有关的安全测试（`test_content_sandbox`、`test_extract_job`、`test_markdown_job`、`test_structure_job`、`test_generated_content_api`、`test_migration_0002`）171 个（`836bb70` 上，`-W error`）；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

还没做的：阅读器里的显示（可复制、横向滚动、保留缩进，docs/36 第 5 节）归阅读器 T008，ADR-068 第 7 条。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本任务的审核排在 T006 第 4–7 片与 T007 第 1–14 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t046-mutants/mutants-t046.py`（SHA-256 `f12c9be3024c4c3b668123d8ac75b75ef8a4d9ff76f0783c8a1091d95a46ab34`）有 40 个变异体，每个去掉或削弱一条规则：
- 装饰：少了某个装饰词（`gutter`；`lineno` 与 `linenos`；`line-number` 与 `line-numbers-rows`；公众号的行号；highlight.js 的行号）；按钮、`copy` 类名不算装饰；
- 文字：不显示的内容、注释也算代码；`<br>` 不换行；
- 行号列：写着什么都算；不论文字、只要是装饰就算；只往上找一层、往上找九层；只看后面的元素；
- 容器：任何单元格都算；有 `<pre>` 的 `code` 单元格也算；
- 语言：不看属性；空属性也算；不看 `brush:`；不合格式也收；不转小写；不看容器里的元素、看 5 个；看 5 层、7 层祖先；
- 行：一个 `<code>` 也逐个成行；嵌套的行也算；不看 `<li>`；
- 清理：不间断空格、回车留着；开头的空行、末尾的空白留着；第一行的缩进去掉；
- 抽取：清洗之后才还原；里面的装饰、旁边的行号列留着；单元格原有的内容留着；不给语言；单元格的代码块位置记成新做的 `<pre>`。

两个变异体是等价的，没有放进脚本：
- 只去掉 `linenos`：`lineno` 包含它。
- 只去掉 `line-numbers-rows`：`line-number` 包含它。

在分离的检出里，每个变异体各跑一次 `tests/unit/test_content_code.py`、`tests/unit/test_content_extract.py` 与 `tests/unit/test_content_markdown.py`（`-x -W error`）。

- `2692b97`：日志 `t046-mutants-2692b97.log`（SHA-256 `7af08169171c49c7ad0e32f4e19e9798c135d4477a3dbfab3ed8ec9dcd13823e`）。未变异 217 个通过；40 个里 39 个被杀，“只往上找一层”活了下来。原因：Pygments 那个用例的正文根是代码自己的 `div`，旁边留下的行号单元格不在正文里，看不出来。
- `2a24a90` 把这个用例放进 `<article>`。日志 `t046-mutants-2a24a90.log`（SHA-256 `df14827b252e6d92aabeecf5a06cfbfef067a2c2fcccec0d268a5347655119d8`）：未变异 217 个通过；40 个变异体全部被杀。这两轮期间机器上没有跑别的测试。

## 门禁

`2a24a90` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 05:12–05:46 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1298） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2148） |

结果在 `reports/runtime/20261209T131209-gates/gates.json`（SHA-256 `2541e88de6f0035a22cbd0491513fa231b2aaeef848d38478959a556614964aa`），副本在 `reports/runtime/t046-gates-2a24a90/`（不入库）。
