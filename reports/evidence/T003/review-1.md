# T003 第 1 片审核记录：ADR-082（批量链接的预览、逐项结果与只重试失败项）

本片是合同，由人合并。它叠在 T060 的 `agent/T060-video` 上（T039、T060 也还没有合并），审核范围是相对它的差异。审核合同：T003 的验收与步骤（`tasks/BACKLOG.json`）、设计 `w03-receipts`、旅程 J04、ADR-037、ADR-039、ADR-040、ADR-044、ADR-053，docs/09 第 2、5 节。

本片的改动（提交 `c7c1192`，修订 `f68f7b4`）：
- ADR-082（`docs/26_ADR.md`）：预览接口、命令栏的预览、多于 20 项的回执、只重试失败项、拖入文件推迟到 T033、19 个文案键。
- `contracts/openapi.yaml` 与生成的 `contracts/openapi.json`：`POST /api/v1/ingestions/preview`（`previewIngestion`，权限 `ingest:write`，请求体 `IngestionRequest`）；`IngestionPreview`、`IngestionPreviewItem`（`status` 为 `new`、`existing`、`repeated`，新项没有资源号、已存在的有）；`IngestionItem.link`。
- `contracts/examples.json`（`IngestionItem` 的示例加 `link`，预览的两个示例）、`contracts/requirements.json`（R003 加 `previewIngestion`）、`contracts/i18n/zh-CN.json` 与 `en.json`（19 个 `batch.*` 键）。
- 操作数 112 → 113：`validation/test_contracts.py`、`validation/test_drift.py`、`README.md`、`docs/07_API.md`（生成的接口表）；`docs/24_REQUIREMENTS_TRACEABILITY.md`（生成）；`docs/29_REVIEW_CHANGELOG.md`；`MANIFEST.json`。
- 不新增表、列、命令、枚举值、令牌权限。

修订 `f68f7b4`（写第 3、4 片时发现原文与实现应当一致的地方）：命令栏量的是要发的请求体的字节数（服务器的上限按请求体执行）；只留链接的项在汇总里算已存入（它的行显示已存入、完成，ADR-053）；这次存入的补救与“等使用者处理”放在汇总行上；有项正在重新取时不显示批量重试；放回失败项的链接时，没取到正文的项也算建成。

审核之前的检查（`f68f7b4`）：`scripts/verify.py --write-manifest`；`scripts/gen_docs.py --check`（文档与合同一致）；`verify.py` 的 docs（553 通过）、reference（413）、design（50）、manifest（288 个文件）、db（33）五档 PASS。

审核：Codex 的用量 2026-12-09 23:41（PST）恢复，T003 排在已经做完、等审核的 T006、T007、T046、T008、T027、T023、T039、T060 之后。

## 门禁（审核之前）

在分离的检出里对整摞的顶端 `a602762`（第 5 片，含第 1–4 片）跑 `scripts/run_gates.py --established`，工作区干净，真实 PostgreSQL 17：G0、G1（883 + 3 个用例）、G2（1368）、G3（387）、G4（端到端 214）、G6（2324）全部 PASS。结果复制在 `reports/runtime/t003-gates/gates-a602762.json`（SHA-256 `f3db6b42c7bf9f9a966ae1c9a2eaa9f903fefe6514fd1684ed7c19ecfef77539`），终端输出 `reports/runtime/t003-gates/gates-a602762.out`（SHA-256 `89416872918aadc0bf18a540b8ef6160bdfb35900d3b844ac09f3981f88c9cff`）。
