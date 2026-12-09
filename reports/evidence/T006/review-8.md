# T006 第 8 片审核记录：读出正文版本（getContent，ADR-069）

本片叠在 T046 `agent/T046-code-blocks` 上（审核范围是相对它的三点差异）：getContent 读的是 T007 写下的正文版本。

审核合同：
- ADR-069 第 1–4 条；
- 它引用的合同 `contracts/openapi.yaml` 的 `getContent`（`ContentDocument`、查询参数 `version_id` 与 `format`）、docs/07，ADR-051（getAsset：权限、404、回收站、不缓存）、ADR-054（版本写入时整份核对）。

本片的改动：
- 合同（提交 `f3b0067`）：ADR-069；docs/29 第五十一批；`MANIFEST.json`。
- 实现（提交 `f73f1a9`）：
  - `backend/app/api/content.py`（新）：`getContent`。
  - `backend/app/main.py`：接上路由。
  - `tests/security/test_content_api.py`（新）：9 个用例。
  - `tests/contract/test_auth_contract.py`：R006 的两个接口 `getAsset`、`getContent` 都有了，R006 记为已提供，`getAsset` 不再是先于需求提供的接口。
- 手写约 30 行代码与 150 行测试。

审核之前的检查，都通过：
- `tests/security/test_content_api.py` 9 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1299 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写测试时的发现：
- 第一次在分离的检出里跑 `tests/contract` 有 2 个失败：`test_auth_contract.py` 要求先于需求提供的接口正好是列出的那些。`getContent` 是 R006 的最后一个接口，R006 要移进已提供的需求。这个改动与 ADR-069 的“影响的文件”一起补进了两个提交（都还没有推送）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-t006s8.py`（SHA-256 `b8a53b92ca22391ccee47517b7a273210e10fdcb5029f3e740d1d4deb5097ee9`）有 15 个变异体，每个去掉或削弱一条规则：
- 路由：没接上；
- 权限：不要权限；要 `resource:write`；
- 读什么：别的资源的版本也算；不看 `version_id`；只读当前版本；回收站里的不读；只读 `validated` 的；
- 回复：缓存；文档不是存着的那份；找不到时回别的错误；
- 参数：`format=markdown` 当成 `ast`；字段名不对；`format` 收任何值；`version_id` 收任何文字。

一个变异体是等价的，不在脚本里：查询里去掉 `r.workspace_id = :ws`。行级安全已经只给调用方工作区的行，这一句是另加的一道（ADR-069 第 1 条），测试看不出差别。第一次跑时它也在脚本里，活了下来，原因就是这个；去掉它以后脚本重跑了一遍。

在分离的检出里，每个变异体各跑一次 `tests/security/test_content_api.py`（`-x -W error`）。

- `f73f1a9`：日志 `t006s8-mutants-f73f1a9.log`（SHA-256 `db4608f4150352c3ab7a5d85cce6a35da4353f94f6d5aa3dc7e7f3d660fa64b4`）。未变异 9 个通过；15 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`f73f1a9` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 05:54–06:29 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1299） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2157） |

结果在 `reports/runtime/20261209T135434-gates/gates.json`（SHA-256 `8a09941f3501a7c706e40e968f0f71cad4daac75b9bf23ac92dfd1d4c412cf4f`），副本在 `reports/runtime/t006s8-gates-f73f1a9/`（不入库）。
