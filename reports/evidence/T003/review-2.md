# T003 第 2 片审核记录：预览接口 previewIngestion（ADR-082 第 1 条）

本片叠在第 1 片（合同，`agent/T003-contract`）上，审核范围是相对它的差异；第 1 片的修订经合并提交带进来，不在本片的范围里。审核合同：ADR-082 第 1 条与第 3 条的 `IngestionItem.link`，以及它们引用的 ADR-037（项在资源建好以前的类型与标题）、ADR-039（引用资源的检查）、ADR-044（链接的身份与合并），docs/09 第 5 节（请求体上限）。

本片的改动（`a29623d`、`a563ca1`）：
- `backend/app/api/ingestions.py`：`previewIngestion`，检查与拒绝与 `createIngestion` 相同、次序相同（请求体上限也管预览的路径），只读：按链接的身份查 `resource_aliases`，每项 `new`、`existing`、`repeated`，有资源的给资源号与它现在的类型、标题，没有的按存入的规则；标题只给浏览器会话。超过 200 个链接的 422 写 `details.limit: "batch_max_items"`（预览与存入都是）。`getIngestion` 的项加 `link`（`ingestion_items.input_url`，只给浏览器会话）。
- `backend/app/api/schemas.py`：`IngestionItem.link`、`IngestionPreview`（最多 200 项）、`IngestionPreviewItem`（新项不能有资源号，已存在的必须有）。
- `tests/contract/test_auth_contract.py`：新操作的权限登记。
- 测试：新文件 `tests/security/test_ingestion_preview.py`（16 个用例，按 OpenAPI 校验）：新增、已存在（含回收站里的）、重复，与随后的存入一一对应；已存在的项是它的资源现在的类型（存成书签的链接）；文字与只有链接的存入；七种拒绝与 `createIngestion` 相同；200 个链接可以、201 个是 `batch_max_items`；超过 2 MiB 的请求体 413（标明长度的与分块的）；生成的内容是一项新文章；别的工作区的资源不算已存在；令牌拿不到标题、没有 `ingest:write` 是 403、要带 Content-Type；什么都不写（五张表的行数不变）；`getIngestion` 的 `link` 是写的样子，文字项与令牌为 null。`tests/security/test_ingestions_api.py` 的两处 422 加上 `details.limit`。
- 手写约 365 行（其中测试约 270 行）。

审核之前的检查：`tests/contract`、`tests/unit` 与存入、预览相关的 `tests/security` 用例（`-W error`）通过；`ruff check`、`ruff format --check`、`mypy` 通过。

## 审核之前的变异测试

脚本 `reports/runtime/t003-mutants/mutants-t003s2.py`（SHA-256 `48c3085529f7ea639bcc3240e244ae4636d9775d41abbf855d75f0b3d3712d76`），在分离的检出里、工作区干净，每个变异体只跑它的测试。第一次在 `a29623d` 上：14 个里“已存在的项按存入的规则定类型”存活（日志 `t003s2-mutants-a29623d.log`，SHA-256 `382b4d32a1bdc880461e3385927c7cdce1446af0cf77211dd8e879cc52970a23`）；补了用例（`a563ca1`：用 `fetch_content=false` 存成书签的链接，预览仍是书签）以后在 `a563ca1` 上 14 个全部被杀，日志 `t003s2-mutants-a563ca1.log`（SHA-256 `39614aaaca433070698b80590043aca5563a7624ca6e5ba3d91882d61c843b5e`）。

## 门禁（审核之前）

在分离的检出里对整摞的顶端 `a602762`（第 5 片，含第 1–4 片）跑 `scripts/run_gates.py --established`，工作区干净，真实 PostgreSQL 17：G0、G1（883 + 3 个用例）、G2（1368）、G3（387）、G4（端到端 214）、G6（2324）全部 PASS。结果复制在 `reports/runtime/t003-gates/gates-a602762.json`（SHA-256 `f3db6b42c7bf9f9a966ae1c9a2eaa9f903fefe6514fd1684ed7c19ecfef77539`），终端输出 `reports/runtime/t003-gates/gates-a602762.out`（SHA-256 `89416872918aadc0bf18a540b8ef6160bdfb35900d3b844ac09f3981f88c9cff`）。
