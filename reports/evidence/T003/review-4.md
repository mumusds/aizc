# T003 第 4 片审核记录：多于 20 项的回执（ADR-082 第 3 条）

本片叠在第 3 片（`agent/T003-preview-ui`）上，审核范围是相对它的差异；ADR-082 的修订（`f68f7b4`）经合并提交 `7501dbc` 带进来。审核合同：ADR-082 第 3 条（含修订），以及它引用的 ADR-040（失败的存入的补救）、ADR-053（没取到正文的项）、docs/09 第 2 节；设计 `w03-receipts`。

本片的改动（`bee9f47`）：
- `frontend/apps/web/src/Receipts.tsx`：项多于 20 的存入是一行汇总：标题“一次存入 N 项”，按状态的条数（为 0 的不说；只留链接的算已存入），这次存入的补救，多于一项可以重新取时的“重试没取到正文的 N 项”（有项正在重新取时不显示），“展开全部 N 项”与“收起”（`aria-expanded`）。汇总在 12 行里算一行，展开的各行属于它；有失败项、还没放回的整个排在前面。
- `frontend/apps/web/src/ingest.ts`：`IngestionItem.link`；`backText`（有项建成或合并了时只放回失败项的链接，每行一个，按原来的次序；否则整次的原文）；`refresh` 回答了（或不发了）以后兑现；`refreshAll` 逐个重新取。
- `frontend/apps/web/src/App.tsx`：放回用 `backText`。`frontend/apps/web/src/pages.css`：条数的排列。
- 测试：`frontend/apps/web/src/receipts.test.tsx` 加 8 个用例。
- 手写约 390 行（其中测试约 215 行）。

审核之前的检查：`npm run check` 通过；网页的全部测试 883 个通过。

## 审核之前的变异测试

脚本 `reports/runtime/t003-mutants/mutants-t003s4.py`（SHA-256 `5cf108eb3a53edb0909a9f3bbc4d099eae37e037548562d3148904b9140952b5`），在分离的检出里、`bee9f47`、工作区干净，跑 `receipts.test.tsx`。21 个变异全部被杀，日志 `t003s4-mutants-bee9f47.log`（SHA-256 `1ce88936a6a235f81f3441bf9bd59a6a0493a60fca2b3e021ad9bdb513dbb060`）。

## 门禁（审核之前）

在分离的检出里对整摞的顶端 `a602762`（第 5 片，含第 1–4 片）跑 `scripts/run_gates.py --established`，工作区干净，真实 PostgreSQL 17：G0、G1（883 + 3 个用例）、G2（1368）、G3（387）、G4（端到端 214）、G6（2324）全部 PASS。结果复制在 `reports/runtime/t003-gates/gates-a602762.json`（SHA-256 `f3db6b42c7bf9f9a966ae1c9a2eaa9f903fefe6514fd1684ed7c19ecfef77539`），终端输出 `reports/runtime/t003-gates/gates-a602762.out`（SHA-256 `89416872918aadc0bf18a540b8ef6160bdfb35900d3b844ac09f3981f88c9cff`）。
