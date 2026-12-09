# T008 第 1 片审核记录：先提供 getResource（ADR-073）

本片叠在 T006 第 11 片 `agent/T006-markdown-export` 上（审核范围是相对它的三点差异）：阅读器要读资源的类型、原址、处理状态与简介，正文由 getContent 给出。

审核合同：
- ADR-073 第 1–3 条；
- 它引用的合同 `contracts/openapi.yaml` 的 `getResource`（`Resource`）、`database/001_initial.sql` 的 `resources`、`resource_tags`、`resource_categories`、`github_repositories`；ADR-069（getContent 的权限、404、回收站、不缓存）、ADR-037 与 ADR-044（getIngestion 的标题与标签对令牌为 null，标签按规范名的码位排序）。

本片的改动：
- 合同（提交 `56bb422`）：ADR-073；docs/29 第五十五批；`MANIFEST.json`。
- 实现（提交 `e30f2b3`）：
  - `backend/app/api/resource.py`（新）：`getResource`。
  - `backend/app/main.py`：接上路由。
  - `tests/security/test_resource_api.py`（新）：5 个用例。
  - `tests/contract/test_auth_contract.py`：`getResource` 记为先于 R004 提供的接口（R004 的 `listResources` 归 T004）。
- 手写约 75 行代码与 190 行测试。

审核之前的检查，都通过：
- `tests/security/test_resource_api.py` 5 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1328 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–11 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t008-mutants/mutants-t008s1.py`（SHA-256 `b8aca0bdd4715a1d2fea96ff4c90e972ffe5d6a6a6fccbc671aae2cc7f5f0974`）有 15 个变异体，每个去掉或削弱一条规则：
- 接口：没接上；不要权限；要 `resource:write`；找不到时回别的错误；回收站里的不读；可以缓存。
- 字段：没有简介；规则给的标签不算使用者的；使用者也给了的标签算模型的；标签按名字而不是规范名排序；分类只算模型给的；分类按名字排序；没有星标数；没有采样时间；保险箱条目不算加密的。

一个变异体是等价的，不在脚本里：查询里去掉 `r.workspace_id = :ws`。行级安全已经只给调用方工作区的行，这一句是另加的一道（同 ADR-069 第 1 条），测试看不出差别。

在分离的检出里，每个变异体各跑一次 `tests/security/test_resource_api.py`（`-x -W error`）。

- `e30f2b3`：日志 `t008s1-mutants-e30f2b3.log`（SHA-256 `071600aabc580eb5d316c48e3007ce5368d3aaad16301f5324cb4fd6a2307a75`）。未变异 5 个通过；15 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`e30f2b3` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 08:46–09:22 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1328） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2203） |

结果在 `reports/runtime/20261209T164625-gates/gates.json`（SHA-256 `7a06edb6f1ac5d73d38704917940ee6402dab4468136fd4adf081b3c906cd0f7`），副本在 `reports/runtime/t008s1-gates-e30f2b3/`（不入库）。
