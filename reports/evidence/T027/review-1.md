# T027 第 1 片审核记录：批注的增删改查与重定位（ADR-078）

本片叠在 T027 的合同分支 `agent/T027-contract`（`6eca53a`，`Annotation` 加 `anchor_state`，由人合并）上，审核范围是相对它的三点差异。

审核合同：
- R027 的验收：高亮与批注锚定到块与偏移；正文出新版本后能重新定位，定位不唯一时提示而不是悄悄挪动；旧版本可查看可恢复；
- docs/10 第 7 节（锚点与重定位）；docs/07（`listAnnotations`、`createAnnotation`、`updateAnnotation`、`deleteAnnotation`，If-Match）；
- ADR-078 第 1–3 条；数据库的 `annotations` 表。

本片的改动：
- ADR（提交 `5cc3da7`、`23949c0`）：ADR-078 补上哪些块能高亮、只能在当前版本上新建、锁的顺序；验收里的测试位置改为 `tests/security`（真实 PostgreSQL），加上锁的检查。
- 实现（提交 `40902f2`；`4691d3d` 补上等锁以后重新确认登录状态，并补测试）：
  - `backend/app/annotating.py`（新）：块的文字、前后文字、新锚点的检查、在新版本里找位置、`relocate`；
  - `backend/app/api/annotations.py`（新）：四个接口；
  - `backend/app/api/schemas.py`、`backend/app/main.py`；
  - `tests/unit/test_annotating.py`（新）、`tests/security/test_annotations_api.py`（新）、`tests/contract/test_auth_contract.py`（四个接口先于 R027 的其余部分提供）。
- 手写约 340 行代码（含文档字符串）与 520 行测试。

合同与文档的出入（ADR-078 已写明）：docs/10 第 7 节说锚点记录偏移，表与接口都没有偏移的列；按事实来源的顺序以合同为准，偏移不存，由原文与前后文字在块里算出。

审核之前的检查，都通过：
- `tests/unit/test_annotating.py`、`tests/security/test_annotations_api.py`、`tests/contract/test_auth_contract.py`：105 个；
- `tests/unit` 与 `tests/contract`：1348 个；`ruff check`、`ruff format --check`、`mypy`；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0；
- `40902f2` 上的 `tests/security`（G6）：2209 个通过（分离的检出，22 分 15 秒）。

写代码时的发现（都在提交以前改了）：
- 修改批注先锁资源这一行、再锁批注，与换版本的顺序一致；第一版先锁批注，正在换版本时会互相等。
- 等过锁的写入都要在锁之后重新确认登录状态（`still_signed_in`，别的写入都这样做）。`40902f2` 漏了，`4691d3d` 补上，并加测试：等锁期间被登出的，401，什么都不写。
- `relocate` 原先对批注加 `FOR UPDATE ... ORDER BY id`。调用它的事务已经改了资源这一行、持有它，新建与修改批注都先拿这一行，这两处测不出差别，`4691d3d` 去掉。
- 锁的测试按以前的教训，核对请求等的正是持锁的那个连接（`pg_blocking_pids`），不是外键或唯一键附带的等待。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T008 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t027-mutants/mutants-t027s1.py`（SHA-256 `975cf39985352cd997502e79558f8aae097947bddeb197cec0438a09b9587981`）有 57 个变异体，每个去掉或削弱一条规则：
- 哪些块、块的文字：表格能高亮；公式不能；代码取块的 `text`；被排除的块、被排除的块里的块照样能高亮；不往下找嵌套的块；折起来的块不能高亮。
- 前后文字：各取 16 个字符；前文或后文不限长；不核对前文；不核对后文；空的原文也算；只看第一次出现的地方；不找互相重叠的位置。
- 在新版本里找位置：几处时取第一处；前后文字从不用来区分；只出现一次也要前后文字对上。
- 重定位：恢复的旧版本上需要定位的不改回 `exact`；恢复时每条都改成 `exact`；锚在新当前版本上的又挪一次；需要定位的再写一次；找不到的不标需要定位；移过去不重取前后文字；移过去标 `exact`；移过去 revision 不加一；只改版本不改块；只改块不改版本。
- 新锚点的检查：新建、修改时批注里的 NUL；别的资源的版本；旧版本也能新建；任何块；任何原文。
- 锁与登录：新建不取资源这一行；修改不取资源这一行；先锁批注再锁资源；新建等锁以后不确认登录；修改、删除等锁以后不确认登录。
- 修改：总算新锚点；从不算新锚点；不比版本；不比前文；不比后文；新锚点不改回 `exact`；revision 不加一；不看 If-Match；删除不删。
- 列表、响应头与权限范围：新的在前；不在的资源列表为空；列表、新建、修改的响应可以被缓存；列表要写权限；新建、修改、删除只要读权限。

在分离的检出里，`4691d3d`（工作区干净），每个变异体各跑一次 `uv run --frozen python -m pytest -q -x -W error -p no:cacheprovider tests/unit/test_annotating.py tests/security/test_annotations_api.py tests/contract/test_auth_contract.py`（真实 PostgreSQL）。
日志 `t027s1-mutants-4691d3d.log`（SHA-256 `95d201d521852b97493aac6c458f489a3abb94f2073a89ae4e5be9f79cb85b7e`）：未变异 105 个通过；57 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`098c19d`（第 2 片的头，含本片）上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 13:53–14:28 PST。G6 比 T008 第 6 片时多 21 个用例（2203 → 2224），本片的 11 个与第 2 片的 10 个。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（798 + 3） |
| G2 | PASS（1351） |
| G3 | PASS（386） |
| G4 | PASS（202） |
| G6 | PASS（2224） |

结果在 `reports/runtime/20261209T215340-gates/gates.json`（SHA-256 `1cc06551d0bde4c6a4e6eefc3d97297b0d49bcadabce392ecae2436eb28fd0e8`），副本在 `reports/runtime/t027s1-2-gates-098c19d/`（不入库）。
