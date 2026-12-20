# T007 第 13 片审核记录：生成文章的首个正文版本（ADR-066）

本片叠在 T007 第 12 片 `agent/T007-author-ai` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-066 第 1–5 条；
- 它引用的 ADR-039、ADR-058、ADR-062、ADR-064、ADR-065，docs/09 第 2、3 节。

本片的改动：
- 合同（提交 `733c42b`）：ADR-066；docs/29 第四十八批；`MANIFEST.json`。
- 实现（提交 `f05f3dc`，补测试以后 `df2278b`，门禁 G1 以后 `57609bf`）：
  - `backend/app/markdowning.py`（新）：`markdown` 任务。
    - 读文章与存入里的 Markdown；
    - 在事务之外交给解析子进程的 `markdown` 入口；
    - 把回答拼成文档后整份核对；
    - 在文章的锁下写 `ai` 的版本，设为当前版本，文章 `ready`；
    - 失败到底时，没有版本的文章记为 `failed`。
  - `backend/app/pipeline.py`：存入任务建好生成的文章时，在同一个事务里排这个任务。
  - `backend/app/cli.py`、`tests/e2e/backend.py`：worker 处理 `markdown` 任务。
  - `tests/security/test_markdown_job.py`（新）：23 个用例。`tests/unit/test_cli.py`、`tests/security/test_generated_content_api.py` 各改一行。
- 手写约 210 行代码与 360 行测试。

审核之前的检查：
- ruff、mypy：`df2278b` 上 ruff 报一行超长（见门禁），`57609bf` 修正以后 ruff 与 mypy 通过；
- `tests/security/test_markdown_job.py` 23 个通过（变异测试的未变异一轮，`-W error`）；
- 其余的测试与规格校验在门禁里（下文）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–12 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s13.py`（SHA-256 `852daf371cc5d1a422a22e08c943aa10b092386f4233539dfeae8258dbddc6ca`）有 30 个变异体，每个去掉或削弱一条规则：
- 排队：存入不排任务；去重键不含 Markdown 的哈希；任务挂在存入上；
- 读：不是文章、不是生成的、已有版本也转换；在锁下不再核对一次；存入里的 Markdown 不是字符串也读；读不到 Markdown 时重试而不是失败；
- 版本：作者记为解析器；文档的哈希当作来源的哈希；换解析器或管线版本；已有的版本不用回；
- 文章：不设为 `ready`；`revision` 不加；空的语言也写；
- 文档：没有作者；抓取时刻不是存入的时刻；存入的标题不传；标题只取回答的；取第一个块的全部文字；
- 回答：多了键也收；清洗记录不是对象也收；不整份核对；
- 失败：超时不重试；什么错误都重试；租约丢了照写；失败到底文章仍是 `partial`；已经有了版本的文章也记为 `failed`。

在分离的检出里，每个变异体各跑一次 `tests/security/test_markdown_job.py`（`-x -W error`）。

跑变异体以前，在 `df2278b` 补了两个用例：存入里的 Markdown 缺失或不是字符串时任务失败；转换失败时，期间已经有了版本的文章保持 `partial`。

- `df2278b`：日志 `t007s13-mutants-df2278b.log`（SHA-256 `fcc3e415c52c9bbfb891254ac2e8b45f2e3a7062926c3f382e204bb1712b1ab0`）。未变异 23 个通过；30 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`df2278b` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 03:42–04:16 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | FAIL：`npm run check:py` 的 ruff 报 `tests/unit/test_cli.py:96` 一行 123 字符（上限 120）；776 + 3 个用例通过 |
| G2 | PASS（1230） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2142） |

结果在 `reports/runtime/20261209T114238-gates/gates.json`（SHA-256 `28e1fbec20bb46be6558ea26e98cf37219734e9d7ec2e39750ab3eb947eea1aa`），副本在 `reports/runtime/t007s13-gates-df2278b/`（不入库）。

原因：`f05f3dc` 在 worker 启动行的测试里加了 `markdown`，那一行超过了上限，提交以前没有发现。`57609bf` 把那一行拆成两行（只改测试），之后重跑了改动波及的两个门禁，都在分离的检出、工作区干净：

| 门禁 | 结果 | 结果文件（不入库） |
| --- | --- | --- |
| G1 | PASS（776 + 3；ruff、mypy 通过），2026-12-09 04:18 PST | `reports/runtime/20261209T121807-gates/gates.json`（SHA-256 `1ddbfbd3854c283b2b92eccb90b436430bd94c32049711c24df560664927bb05`），副本 `reports/runtime/t007s13-gates-57609bf-G1/` |
| G2 | PASS（1230），2026-12-09 04:19 PST | `reports/runtime/20261209T121853-gates/gates.json`（SHA-256 `c3851a53b6a3de443d43a7ad4f73b8c2b9937867c2dee1b3dd013a659ba8dd47`），副本 `reports/runtime/t007s13-gates-57609bf-G2/` |

G0、G3、G4、G6 不读这个文件，沿用 `df2278b` 的结果。
