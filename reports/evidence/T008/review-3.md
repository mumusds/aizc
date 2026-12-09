# T008 第 3 片审核记录：重试没取到的图片、点开看大图（ADR-075）

本片叠在第 2 片 `agent/T008-reader` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-075 第 1–4 条；
- 它引用的：
  - docs/14 第 5 节（图片点开看大图；没取到的图片显示占位与“重试”）；
  - ADR-071（`refreshResource` 的图片任务、409）；
  - ADR-074（占位、`getAsset`）；
  - ADR-042（跟随任务的节奏：前十秒每秒，之后每五秒）。

本片的改动：
- 合同（提交 `3547b47`、`241c521`，由人合并）：ADR-075；`contracts/i18n` 两种语言各加 4 个 `reader.image*` 键；docs/29 第五十七批；`MANIFEST.json`。
- 实现（提交 `8a71afa`；`6defd5c` 去掉两处测不出差别的判断并补测试；变异测试的修正 `dcf1e87`）：
  - `frontend/apps/web/src/Prose.tsx`：重试的上下文；占位里的“重试”；已归档的图片是打开大图的按钮与对话框。
  - `frontend/apps/web/src/Reader.tsx`：发 `refreshResource`、跟随任务、重读正文。
  - `frontend/apps/web/src/reader.css`：打开大图的按钮、大图、对话框里的图注、重试按钮。
  - `frontend/apps/web/src/reader.test.tsx`：5 个用例。
- 手写约 125 行代码与 140 行测试。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 791 个；
- `npm run check`；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写代码时的发现（都在提交以前改了）：
- 看大图的用例第一次跑时，进程很快用掉几个 GB 被杀，没有任何报错。原因是 `assert.equal(document.activeElement, 按钮)` 失败时打印了整个 jsdom 文档。
- 实际的失败是：jsdom 的 `click()` 不移动焦点，对话框关上以后焦点没有可回去的地方。用例改为先聚焦图片再按（键盘使用者就是这样到达的），比较改用 `assert.ok(a === b)`。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 2 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t008-mutants/mutants-t008s3.py`（SHA-256 `fd8ecf7edeffbcdd2c020109b256ffe8ad1c760464a873206c43482c0edfc491`）有 25 个变异体，每个去掉或削弱一条规则：
- 重试：
  - 没有按钮；没有原址也给按钮；进行中按钮可按；进行中不说；结束后不说还是没取到；没重试就说还是没取到；
  - 请求不带目标；不要求 202；409 当作失败；不跟随任务；离开页面不停止跟随；不重读正文；失败以后一直不能按；重试以后不说。
- 看大图：
  - 点了不打开；按钮没有名字；名字不用图注；名字没有后备；对话框没有标题；大图从原址读；大图没有 alt；对话框里没有图注；关不上；大图超出对话框；打开大图的按钮超出栏宽。

在分离的检出里，每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/reader.test.tsx`（在 `frontend/apps/web` 下）。

- 第一次，`6defd5c`：日志 `t008s3-mutants-6defd5c.log`（SHA-256 `ed8f9ab5722f6f329f115c86e31b90896faad02037070944fb62bd2ad30a566d`）。存活 1 个：“没重试就说还是没取到”，没有用例检查重试以前什么也不说。`dcf1e87` 加上这一条检查，单独验证这个变异体失败。
- 第二次，`dcf1e87`：日志 `t008s3-mutants-dcf1e87.log`（SHA-256 `d475848e6182a430a160cba45adb3ea3f84e563cb74c19f56f3906daf57a4542`）。未变异 15 个通过；25 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`344d30f`（第 4 片的顶端，含第 2、3 片）上跑了 `scripts/run_gates.py --established`：本片的头 `dcf1e87` 是它的祖先；分离的检出，工作区干净，2026-12-09 11:11–11:46 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（794 + 3） |
| G2 | PASS（1328） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2203） |

结果在 `reports/runtime/20261209T191150-gates/gates.json`（SHA-256 `b69a2fd77b69110d47186711501620cc3b7550c168ba021630daa1e4a22737ea`），副本在 `reports/runtime/t008s2-4-gates-344d30f/`（不入库）。
