# T007 第 7 片审核记录：正文太少的网页存成链接（ADR-060）

本片叠在 T007 第 6 片 `agent/T007-title` 上（审核范围是相对它的三点差异），审核合同是 ADR-060 第 1–5 条，以及它引用的 docs/09 第 2 节、ADR-056、ADR-058 第 2、6 条、ADR-059。

本片的改动：
- 合同（提交 `4438494`）：ADR-060；docs/29 第四十二批；`MANIFEST.json`。
- 实现（提交 `fa99ca1`）：
  - `backend/app/extracting.py`：正文字数（全部块的文字，嵌套的也算）少于 `SHORT_CHARS`（500）、存入时没有点名“文章”（`hints.type_hint` 不是 `article`）的网页不写版本：资源改为 `website`／`bookmark`，`ready`，`revision` 加一，标题照 ADR-059 换成网页的；原件留着，项照样成功。
  - `tests/conftest.py`、`tests/security/test_fetch_job.py`：替身网页的正文加长到 500 字以上，原来的用例仍是文章。
  - `tests/security/test_extract_job.py`：文章的样本加长到 500 字以上；加 4 个测试、5 个用例（少一个字与正好够、嵌套的块也算、点名文章的不降级、存成链接以后再跑不变）。
  - 手写新增约 155 行（另删 50 行），其中测试约 95 行。

审核之前：`test_extract_job.py` 39 个通过（`-W error`）；ruff、mypy 通过；规格校验 docs、reference、design、manifest、db 五档 PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–6 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s7.py`（SHA-256 `f647c3229d65edc709f8492774eba5a6c0540e6439368f4c992911015504d76c`）：10 个变异体，每个去掉或削弱一条规则：
- 门槛多一或少一；只数顶层块；点名文章的也降级；读错存入的类型字段；
- 从不降级；降级了也写版本；降级成别的子类型；降级了类型不变；读完不是 `ready`。

在分离的检出里各跑一次 `test_extract_job.py`（`-x -W error`）。

- `fa99ca1`：日志 `t007s7-mutants-fa99ca1.log`（SHA-256 `0612ecfacdab5007346022812fc592a563b8f6719b7f04f8f25ea0bf7100db23`）。未变异 39 个通过；10 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

`fa99ca1` 上 `scripts/run_gates.py --established`（分离的检出，工作区干净，2026-12-08 23:42–2026-12-09 00:11 PST）：G0、G1（776 + 3）、G2（1113）、G3（385）、G4（190）、G6（2081）全部 PASS。结果 `reports/runtime/20261209T074238-gates/gates.json`（SHA-256 `f926564b6e9a2f9809599edd043b38badc1221c471a44b843db19af1a5f36a5a`），副本在 `reports/runtime/t007s7-gates-fa99ca1/`（不入库）。
