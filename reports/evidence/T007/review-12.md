# T007 第 12 片审核记录：正文版本的作者加 `ai`（ADR-065）

本片叠在 T007 第 11 片 `agent/T007-markdown` 上（审核范围是相对它的三点差异）。它改合同（`database/001_initial.sql`），照 CLAUDE.md「合并分级」由人合并。

审核合同：
- ADR-065 第 1–3 条；
- 它引用的 ADR-011、ADR-016、ADR-039，`database/README.md`。

本片的改动（提交 `42b13ea`，合同与验收测试在一个提交里）：
- ADR-065；docs/29 第四十七批；`MANIFEST.json`。
- `database/001_initial.sql`：`content_versions.author_kind` 的 CHECK 加 `ai`。
- `validation/test_database_live.py`：`parser`、`user`、`ai` 都写得进，`model`、`AI`、空串被拒绝（规格校验的 db 档）。
- 手写 1 行结构与 14 行测试。

审核之前的检查，都通过：规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

后续：ADR-065 第 2 条给照 M1 建好的试用库留了一句手动的 `ALTER TABLE`。第 14 片（ADR-067，迁移 0002）把这一句放进 `techvault migrate`，人不必再手动执行。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–11 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s12.py`（SHA-256 `228641227c53ce7f5ed72445055695bc26fa68901e6f834c6ef6b5fe8e72f747`）有 3 个变异体，都改 `database/001_initial.sql` 里的这一条 CHECK：
- 没有 `ai`（ADR-065 以前的样子）；
- 不查作者；
- 多收一个 `model`。

在分离的检出里，每个变异体各跑一次规格校验的 db 档（`scripts/verify.py --profile db`，PostgreSQL 17 实机）。

- `42b13ea`：日志 `t007s12-mutants-42b13ea.log`（SHA-256 `d43ededf19b3615c3c2850a4acf09fdafc160ab5c5de26c4bc13c8f5a38e50de`）。未变异 32 个通过；3 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`42b13ea` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 03:08–03:42 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1230） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2119） |

结果在 `reports/runtime/20261209T110843-gates/gates.json`（SHA-256 `1b0f6fe6282fd61399359a34b681067c69f502ee718e2c2dab99042ca80f0907`），副本在 `reports/runtime/t007s12-gates-42b13ea/`（不入库）。
