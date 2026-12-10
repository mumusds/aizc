# T027 第 5 片审核记录：版本列表、看旧版本、恢复为当前（ADR-079）

本片叠在第 4 片 `agent/T027-toolbar` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-079 第 6 条（版本：列表、看旧版本、恢复、412 与失败），第 5 条的“看它原来的版本”（第 4 片留给本片）；
- 它引用的：ADR-078 第 4 条；docs/07 的 `listContentVersions`、`getContent`（`version_id`）、`activateContentVersion`（If-Match 是资源的 revision）；`contracts/openapi.yaml` 的 `Versions`、`VersionInfo`、`Resource.revision`；原型 `design/app.css` 的 `.banner`、`.aside`、`.mini`。

本片的改动：
- ADR-079 第 6 条的修订（提交 `24fdbef`，随合同 PR 由人合并）：列表照接口的顺序、时间写日期与时刻、读不到列表时只有标题、当前版本变了就重读列表；读旧版本失败的提示；说明里的时间取自版本列表（列表没读到时与正文一起再读，列表里没有这个版本按读不到处理）；看旧版本时没有图片重试；侧栏的批注照旧列当前版本上的；412 以后仍看那个旧版本，重新读到的当前版本正是它时按当前版本显示。`MANIFEST.json` 照改。
- 实现（提交 `121a674`）：
  - `frontend/apps/web/src/Versions.tsx`（新）：侧栏的“版本”一节，时间（`<time>`，界面语言的日期与时刻）、解析器、“当前”或“查看”（按下状态表示正在看它）。
  - `frontend/apps/web/src/Reader.tsx`：读版本列表（当前版本变了就重读）；看旧版本（正文、目录、高亮都换成那个版本的，没有工具条与图片重试）；上方的说明与“恢复为当前”“回到当前版本”；恢复带 If-Match，成功、412、别的失败；重新读到的当前版本正是在看的那个时不再当旧版本。
  - `frontend/apps/web/src/Notes.tsx`：待放的批注多一个“看它原来的版本”。
  - `frontend/apps/web/src/reader.css`：`.version-bar`（原型 `.banner` 的做法，警示色的浅底）。
  - 测试：`versions.test.tsx`（新，10 个）；`annotated.testing.ts`（版本列表、旧版本的正文、恢复的请求）、`reader.test.tsx` 与 `highlights.test.tsx`（读这一项时多读一次版本列表）、`notes.test.tsx`、`toolbar.test.tsx`（侧栏的行不算版本一节的）照改。
- 手写约 170 行代码与样式、350 行测试。

写代码时的发现（都在提交以前改了）：
- 说明里的时间原先从已读的版本列表里找。列表没读到（失败）时从待放的批注打开旧版本，`new Date('')` 让日期格式化抛错，页面会坏。改为看旧版本时若列表里没有它，就与正文一起再读列表；仍没有就按读不到处理。
- 恢复遇到 412 时，可能正是别处先恢复了同一个版本。原先仍按旧版本显示（说明、“恢复为当前”都在），实际它已是当前版本。改为重新读到的当前版本正是在看的那个时按当前版本显示。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 833 个；
- `npm run check`（ESLint、Prettier、类型检查、构建、ruff、mypy）退出码 0；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

提交以前跑测试时发现：`highlights.test.tsx` 的“读批注”用例断言了读这一项时发的全部请求，本片多读一次版本列表，它照改（期望里加上 `GET /resources/{id}/versions`）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 4 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t027-mutants/mutants-t027s5.py`（SHA-256 `349526040c36d533a5e4470c3aef3d3ecf5cce32631445ef6178273fcbfedb92`）有 37 个变异体，每个去掉或削弱一条规则：
- 列表：从不读；只读一次（当前版本变了不重读）；读不到时留着旧的；换了顺序；当前的不标；没有解析器；只有日期；`<time>` 没有 `datetime`；正在看的不显示按下；没有“版本”一节。
- 看旧版本：读的是当前版本的正文；列表里没有它时不与正文一起读列表；列表里有它也再读；列表里没有的也显示；与正文一起读到的列表不留下；读不到不提示；显示当前版本的正文；画当前版本的批注；目录是当前版本的；旧版本里有工具条；旧版本里有图片重试；说明里的时间不按界面语言写；“回到当前版本”不回去；待放的批注打开的是当前版本。
- 恢复：不带 If-Match；带别的 revision；成功不提示；成功不重新读取；412 不重新读取；412 不提示；412 当成别的失败；412 以后不再看旧版本；别的失败不提示；重新读到的当前版本正是在看的那个时仍当旧版本。
- 样式：说明用信息色；说明不是一行；按钮不靠右。

在分离的检出里，`121a674`（工作区干净），每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/versions.test.tsx src/reader.test.tsx`（在 `frontend/apps/web`），这一轮期间机器上没有跑别的测试。日志 `t027s5-mutants-121a674.log`（SHA-256 `094aad69c36005c0e845cad15657f7c42d3ba972c7ed6e710769ce9122a51b2d`）：未变异 28 个通过；37 个变异体全部被杀。

## 门禁

`3d14a20`（第 6 片的头，含本片）上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 16:38–17:12 PST，机器上没有跑别的测试与检查。G1 比第 4 片时多 11 个用例（823 → 834）：本片的 10 个与第 6 片的 1 个；G4 多 3 个（202 → 205），是第 6 片的端到端测试在三个引擎上各一个。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（834 + 3） |
| G2 | PASS（1351） |
| G3 | PASS（386） |
| G4 | PASS（205） |
| G6 | PASS（2224） |

- 结果在 `reports/runtime/20261210T003804-gates/gates.json`（SHA-256 `b3b85cf5cfb81dc5bb79ad0ec1b430bec85efde14c1a2e2988b07c45a792d4eb`）；副本在 `reports/runtime/t027s6-gates-3d14a20/`（不入库）。
