# T027 第 2 片审核记录：版本列表、恢复为当前，各个出版本的阶段带走批注（ADR-078）

本片叠在第 1 片（`agent/T027-annotations`，`4691d3d`）上，审核范围是相对它的差异。

审核合同：
- R027 的验收：旧版本可查看可恢复；正文出新版本后批注能重新定位；
- docs/07（`listContentVersions`、`activateContentVersion`，If-Match）；docs/10 第 7 节；
- ADR-078 第 1–4 条（第 4 条由本片的 ADR 提交补上两个接口的规则）。

本片的改动：
- ADR（提交 `62b4875`）：ADR-078 第 4 条补上 `listContentVersions` 与 `activateContentVersion` 的规则：
  - 只列已验证的版本，新的在前；保险箱条目的列表是空的；
  - 恢复：先 404，再 412，再 404，再 409；在一个事务里；已经是当前的，什么都不写。
- 实现（提交 `098c19d`）：
  - `backend/app/api/versions.py`（新）：两个接口；`backend/app/api/schemas.py` 加 `VersionInfo`、`Versions`；`backend/app/main.py` 挂上；
  - `backend/app/annotating.py`：`relocate` 接受连接或任务的写入（`Statements` 协议）；
  - 出版本的四个阶段（`extracting.py`、`structuring.py`、`imaging.py`、`markdowning.py`）在设为当前之后调用 `annotating.relocate`；
  - 测试：`tests/security/test_versions_api.py`（新）、`tests/security/annotated.py`（新，四个阶段测试共用）、四个阶段各一个测试、`tests/contract/test_auth_contract.py`（R027 全部提供）、`tests/security/test_annotations_api.py`（测试数据的 `source_hash` 也取随机值）。
- 手写约 130 行代码与 270 行测试。

审核之前的检查，都通过：
- 本片的测试（见下节的命令）：90 个；
- `tests/unit` 与 `tests/contract`：1351 个；`ruff check`、`ruff format --check`、`mypy`；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写代码时的发现（都在提交以前改了）：
- 两条测试数据插进同一个资源时撞上 `content_versions` 的唯一键（资源、`source_hash`、解析器、流水线版本），测试数据的 `source_hash` 改为随机值。
- 恢复与新建、修改批注一样，等过资源这一行的锁以后重新确认登录状态，并有测试：等锁期间被登出的，401，什么都不写。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 1 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t027-mutants/mutants-t027s2.py`（SHA-256 `aef1aa21e286d4a664f163c076a3d3fe10fc968bbac351c689edacd12240bc2e`）有 20 个变异体，每个去掉或削弱一条规则：
- 列表：没验证的版本也列出；旧的在前；没有一个标当前；不在的资源也列出空列表（应为 404）；列表的响应可以被缓存；列表要写权限。
- 恢复：不取资源这一行；等锁以后不确认登录；不看 If-Match；别的资源的版本；任何状态的版本；revision 不加一；批注留在原来的版本上；已经是当前的也写一次；响应可以被缓存；只要读权限。
- 出版本的阶段：抽取、结构化、图片、Markdown 各自不带走批注。

在分离的检出里，`098c19d`（工作区干净），每个变异体各跑一次 `uv run --frozen python -m pytest -q -x -W error -p no:cacheprovider tests/security/test_versions_api.py tests/contract/test_auth_contract.py` 加四个阶段各自的批注测试（真实 PostgreSQL）。日志 `t027s2-mutants-098c19d.log`（SHA-256 `0739cbdbddda4f7afcc3bffa79bfc4154468e89adb9ee0c7fdf8c4ef2c05a91b`）：未变异 90 个通过；20 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`098c19d`（本片的头）上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 13:53–14:28 PST。G6 比 T008 第 6 片时多 21 个用例（2203 → 2224）：第 1 片的 11 个，本片 `test_versions_api.py` 的 6 个与四个阶段各 1 个。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（798 + 3） |
| G2 | PASS（1351） |
| G3 | PASS（386） |
| G4 | PASS（202） |
| G6 | PASS（2224） |

结果在 `reports/runtime/20261209T215340-gates/gates.json`（SHA-256 `1cc06551d0bde4c6a4e6eefc3d97297b0d49bcadabce392ecae2436eb28fd0e8`），副本在 `reports/runtime/t027s1-2-gates-098c19d/`（不入库）。
