# T007 第 11 片审核记录：Markdown 原件转成块（ADR-064）

本片叠在 T007 第 10 片 `agent/T007-extract-retry` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-064 第 1–5 条；
- 它引用的 ADR-039、ADR-055 到 ADR-057、docs/10 第 6 节。

本片的改动：
- 合同（提交 `bb61631`）：ADR-064；docs/29 第四十六批；`MANIFEST.json`。
- 实现（提交 `2c41e1d`，补测试以后 `7667b8d`）：
  - `backend/pyproject.toml`、`uv.lock`：后端新增生产依赖 `markdown-it-py` 4.3.0（MIT），它只依赖 `mdurl` 0.1.2。锁文件照仓库的 `exclude-newer` 解析。
  - `backend/app/content/markdown.py`（新）：
    - 读输入并核对形状；
    - 用 `js-default` 预设把 Markdown 渲染成只有一个 `<article>` 的页面；
    - 嵌套到解析器的上限以前整篇拒绝；
    - 交给 `extract.extract`，地址为空。
  - `backend/app/content/child.py`：子进程的 `markdown` 入口。
  - `tests/unit/test_content_markdown.py`（新）：36 个用例。`tests/security/test_content_sandbox.py`：经子进程的 2 个。
- 手写约 70 行代码与 290 行测试。

审核之前的检查，都通过：
- 上面两个测试文件 81 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1230 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS。

写测试时核实了 `markdown-it-py` 4.3.0 的源码（`parser_block.py`）：块的层级到了 `maxNesting` 时，余下的行被略去，不报错。实测 100 层引用里的字全部没有了，只剩空的引用，转出的块为空列表。所以本片在记号的层级到上限减一时整篇拒绝。行内到了上限时（`parser_inline.py`），余下的字照文字读，不丢字。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–10 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s11.py`（SHA-256 `baa34775e1e5d3f76ca1f3302ad7c41531a37e66cd84bfac6dc4ceead17aa221`）有 15 个变异体，每个去掉或削弱一条规则：
- 解析器：换成 `commonmark` 预设、打开原始 HTML、打开排版替换；
- 界：不查嵌套、到上限本身才拒绝；
- 页面：标题不转义、页面有地址；
- 输入：收多余的字段、不是对象也读、标题或 Markdown 不是字符串也收、收落单的代理码点、收别的编码、嵌套深的 JSON 让子进程崩溃；
- 子进程没有 `markdown` 入口。

有两个变异体是等价的，没有放进脚本：
- “渲染与解析不共用 `env`”：引用式链接在解析时已经解出，渲染不读 `env`。
- “正文不放进 `<article>`”：页面只有这一段正文，清洗取到的是同一段。

在分离的检出里，每个变异体各跑一次上面两个测试文件（`-x -W error`）。

“排版替换”这条，`2c41e1d` 时没有用例会失败。跑变异体以前，在 `7667b8d` 补了文字照写的用例（引号、`--`、`(c)`、`...` 与裸地址）。

- `7667b8d`：日志 `t007s11-mutants-7667b8d.log`（SHA-256 `701c58208f10343faadbe547dcde90fa43f314207a0a47c71f87b23598714d98`）。未变异 81 个通过；15 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`7667b8d` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 02:24–02:58 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1230） |
| G3 | PASS（385） |
| G4 | PASS（190） |
| G6 | PASS（2119） |

结果在 `reports/runtime/20261209T102442-gates/gates.json`（SHA-256 `8c2b4312309bd3bc81349e0cce6bbefda691d12e1a1960cb3443b0db6a1a4d4e`），副本在 `reports/runtime/t007s11-gates-7667b8d/`（不入库）。
