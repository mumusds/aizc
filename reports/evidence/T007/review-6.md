# T007 第 6 片审核记录：取到网页标题以后换下链接标题（ADR-059）

本片叠在 T007 第 5 片 `agent/T007-extract-job` 上（审核范围是相对它的三点差异），审核合同是 ADR-059 第 1–6 条，以及它引用的 docs/31 第 5 节、docs/13（`scope=urls`）、ADR-037、ADR-038、ADR-056、ADR-058 第 2、6 条与 T007 的第 4 步。

本片的改动：
- 合同（提交 `9adb460`，改订 `4ee0f64`）：ADR-059；docs/29 第四十一批；`MANIFEST.json`。改订补一条验收：备注里写着的转义不当作它转义的字。
- 实现（提交 `795c1da`、`78b0af6`；其间合入第 5 片 `2995f9e`、`78dee3b`）：
  - `backend/app/extracting.py`：写版本的同一条语句里，资源的标题仍是项写下的链接给的那一个、网页给了标题时，换成网页标题。
  - `backend/app/api/search.py`：`scope=urls` 在链接里找每个词时，也按链接存它的样子（UTF-8 百分号转义）找。没有这一条，文章换了标题以后，按链接里的中文就找不到了：本片跑受影响的测试时 `test_ingestions_api.py` 的“另一种文字的链接”用例因此失败，才补上。
  - `tests/conftest.py`：替身网页的标题 `PAGE_TITLE`。
  - 测试：`test_extract_job.py` 加 5 个；`test_search_api.py` 加 7 个；`test_ingestions_api.py` 里只看存入本身给的标题的两个用例，改为只跑存入的任务（`run_saves`），另一个再跑全部阶段、看文章换成网页标题。
  - `tests/e2e/ingest.spec.ts`：与原型比回执行，worker 停住时比类型、标题、说明，放行以后两边都完成再比状态，标题是网页的；存入以后搜索找回，标题是网页的。
  - 手写约 220 行，其中测试约 155 行。

审核之前：`test_extract_job.py` 34 个；`test_search_api.py`、`test_ingestions_api.py`、`test_extract_job.py` 一起 235 个；跑全部阶段的各测试文件（`test_cancel_retry_api.py`、`test_fetch_job.py`、`test_intent_*.py`、`test_refresh_api.py`、`test_generated_content_api.py`、`tests/integration/test_identity.py`、`test_worker.py`）通过（`-W error`）；ruff、mypy、prettier、eslint、tsc 通过；规格校验 docs、reference、design、manifest、db 五档 PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–5 片之后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s6.py`：10 个变异体，每个去掉或削弱一条规则：
- 不换标题；标题不是链接给的也换；拿改写过的 `original_url` 当存入给的标题；把地址当网页标题；不给存入的标题；网页没有标题时不保留链接。
- 链接里不按转义找；每个字符都转义；转义用大写；备注里也按转义找。

在分离的检出里各跑一次 `test_extract_job.py` 与 `test_search_api.py`（`-x -W error`）。

- `78b0af6`：日志 `t007s6-mutants-78b0af6.log`（SHA-256 `76faface11b919b3d7d0d23f1344c7a5c48477b0d364c436faff7211f5bff114`），脚本 SHA-256 `690501e75bc11d03339d0f14fc79de01e632a4998164ba50ac689bb291ea7160`。未变异 139 个通过；10 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

与第 5 片共用（`review-5.md` 的“门禁”一节）：`2995f9e` 上 G0、G1、G3、G4、G6 PASS，G2 因第 5 片漏改的 `tests/unit/test_cli.py` FAIL；修复合入以后 `78dee3b` 上 G2 PASS。端到端（G4）里与原型比回执行的新写法、搜索找回的网页标题都通过。
