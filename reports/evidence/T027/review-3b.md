# T027 第 3b 片审核记录：阅读页的侧栏，批注的列表、修改与删除（ADR-079）

本片叠在第 3a 片 `agent/T027-page` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-079 第 1、3 条（三栏与侧栏；侧栏的“批注”一节：列表、跳到高亮、修改框、删除、412 与失败）；
- 它引用的：原型 `w08-reader`（`design/web/app.js` 的 `W.views.item`，`design/app.css` 的 `.reader`、`.aside`、`.mini`）；docs/07 的 `updateAnnotation`、`deleteAnnotation`（If-Match）；ADR-078 第 3 条。

本片的改动（提交 `474f9ff`）：
- `frontend/apps/web/src/Notes.tsx`（新）：侧栏的批注列表；修改框（批注文字、五种颜色，取消与保存，失败时说明且不关）。
- `frontend/apps/web/src/Reader.tsx`：有正文时三栏、侧栏；修改带 If-Match 发 `updateAnnotation`，锚点照旧；删除带 If-Match；412、404 重新读批注并提示；别的失败提示；点高亮或“修改”打开修改框；点原文滚动到正文里的高亮（摘要视图里没有高亮，不能点）。
- `frontend/apps/web/src/Prose.tsx`：点一段高亮打开它的批注。
- `frontend/apps/web/src/reader.css`：三栏，侧栏 280 像素、跟着滚动；1100 像素以下一栏、侧栏在文章之后；`.aside`、`.mini`、颜色块与颜色选项。
- `frontend/apps/web/src/api.ts`、`session.tsx`：请求方法加 `PATCH`。
- 测试：`notes.test.tsx`（新，6 个）。
- 手写约 390 行代码与样式、200 行测试。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 811 个；
- `npm run check`（ESLint、Prettier、类型检查、构建、ruff、mypy）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 3a 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t027-mutants/mutants-t027s3b.py`（SHA-256 `7c120145ce9a07b81addae647a4ce98764e43c89b647103c52a0dca275051b2c`）有 39 个变异体，每个去掉或削弱一条规则：
- 打开批注：点高亮不打开（两处）。
- 页面：没有正文也有侧栏；总是三栏；摘要视图里也能跳；哪条都不能跳；跳到别处。
- 修改：不带 If-Match；带别的 revision；不带锚点；改了不显示；保存以后不关；412 当成一般的失败；412 或 404 不算别处改过；失败不说明；别处改过不提示；不重新读批注；“取消”不关；再打开仍显示上次的失败。
- 删除：不带 If-Match；删了不显示；失败不提示。
- 侧栏：别的版本上的也列出；有批注时仍显示提示；找不到的也能跳；不显示批注文字；空的批注文字也显示；没有颜色块的颜色；“修改”不打开；删除不删；删除按钮没有名字；颜色选不了；批注写不进；失败不显示。
- 版面：侧栏 240 像素；窄屏仍是三栏；窄屏侧栏仍跟着滚动；宽屏侧栏不跟着滚动。

在分离的检出里，`474f9ff`（工作区干净），每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/notes.test.tsx src/highlights.test.tsx`（在 `frontend/apps/web`）。日志 `t027s3b-mutants-474f9ff.log`（SHA-256 `a48e174d6a521e43bdf4abd4c5c8177cafdd0ffc2a96cf17d3967636bc9c883f`）：未变异 9 个通过；39 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`474f9ff`（本片的头，含第 3a 片）上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 14:44–15:20 PST。G1 比第 2 片时多 13 个用例（798 → 811），就是第 3a、3b 片的测试。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（811 + 3） |
| G2 | PASS（1351） |
| G3 | 第一次 FAIL，单独重跑 PASS（386），见下 |
| G4 | PASS（202） |
| G6 | PASS（2224） |

- 结果在 `reports/runtime/20261209T224458-gates/gates.json`（SHA-256 `e486a7ff176ac293d61f82f953666fcc26dc3835c3e4169f6368692bd741d60c`）。
- G3 第一次失败的是后端 worker 的集成测试 `tests/integration/test_worker.py::test_a_database_that_stops_answering_an_open_connection_ends_the_worker`：数据库不再应答以后，worker 要在约 20 秒内退出（被 SIGKILL），测试等了 20 秒没等到，超时。紧接着的 `test_a_cycle_reaps_before_it_claims` 在拆除时报了它留下的套接字没关。
  - 原因：G3 运行的 14:46–14:50 PST，代理在另一个工作区跑了 `prettier` 与 `tsc --noEmit`，占了 CPU。这是代理的过失：门禁期间不该跑别的重活。本片只改前端，没有碰 worker。
  - 单独重跑 G3（`run_gates.py --gates G3`，同一提交，机器上没有跑别的，15:21–15:24 PST）：PASS，386 个。结果在 `reports/runtime/20261209T232134-gates/gates.json`（SHA-256 `dc17ec7c7fcd3a0bed2e7db6185269a8076c7ca9b93e069384701d62a1f61b54`）。
- 两次的副本都在 `reports/runtime/t027s3-gates-474f9ff/`（不入库）。
