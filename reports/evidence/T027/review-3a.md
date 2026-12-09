# T027 第 3a 片审核记录：阅读页读批注、画高亮（ADR-079）

本片叠在第 2 片 `agent/T027-versions` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-079 第 2、7 条（画高亮：锚在正在看的版本上的批注，位置、颜色、跨标记分段、找不到不画；高亮底色达到 AA）；
- 它引用的：ADR-078 第 2 条（哪些块能高亮、块的文字）；原型 `w08-reader` 的 `.prose mark`（`design/app.css`）；docs/10 第 7 节；ADR-074（阅读页只画 AST，固定组件）；
- `contracts/openapi.yaml` 的 `listAnnotations`、`Annotation`。

本片的改动：
- 合同（提交 `c4698af`，由人合并）：
  - ADR-079（T027 的页面：侧栏、高亮、批注、工具条、版本，文案键与分片）；
  - `contracts/i18n` 两种语言各加 32 个键；
  - docs/29 第六十一批；`MANIFEST.json`。
- 实现（提交 `ec9467b`）：
  - `frontend/apps/web/src/annotations.ts`（新）：能高亮的块与它们的文字（与 `backend/app/annotating.py` 一致）、在块里找原文的位置、要画的段、按高亮的边切开文字；
  - `frontend/apps/web/src/Prose.tsx`：`Highlights` 上下文；文字按高亮切开画成 `<mark>`，跨过粗体、链接、行内代码这些标记时分段画；列表项、代码块、公式也画；
  - `frontend/apps/web/src/Reader.tsx`：资源、正文、批注一起读（图片重试以后也一起重读：新版本的 id 不同，批注跟着它走）；把锚在当前版本上的画出来；
  - `frontend/apps/web/src/reader.css`：四种颜色的底（色相的 34%）、`none` 的虚线下划线；
  - 测试：`annotations.test.ts`（新，4 个）、`highlights.test.tsx`（新，3 个）、`annotated.testing.ts`（新，第 3、4 片共用的阅读页与批注）、`reader.test.tsx`（读批注、图片重试以后重读）。
- 手写约 235 行代码与样式、330 行测试。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 805 个；
- `npm run check`（ESLint、Prettier、类型检查、构建、ruff、mypy）；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写代码时的发现（都在提交以前改了）：
- 第 3 片原先是一个提交，手写代码约 590 行，超过每个 PR 400 行的建议。画高亮与侧栏可以分开验收，于是拆成 3a（本片）与 3b，ADR-079 第 9 条照改。
- 图片重试以后原先只重读正文。重试会出新版本，批注随之移到新版本（ADR-078），只重读正文时页面拿着旧的版本号，新版本上的批注一条也画不出来。改为资源、正文、批注一起重读，T008 的三个重试用例照改。
- 界面文案的检查不许源码里写“”与 ×：原文用 `<q>`（引号由浏览器按页面语言加），删除用图标（与命令栏的附件一致）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 2 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t027-mutants/mutants-t027s3a.py`（SHA-256 `634116e77bfeb0a23ba6dc6729811385a684dce85f509d00a2fdcfe155ec509b`）有 31 个变异体，每个去掉或削弱一条规则：
- 原文在哪里：代码不能高亮；被排除的块能高亮；代码取块的 `text`；不往下找嵌套的块；空的原文也画；不看前后文字；找不到前后文字时不退到第一次出现的地方；把前文也画进去；别的版本上的也画；从不标有批注；重叠时先建的那条显示；不在高亮的终点切开；不在起点切开；只看起点就算盖住。
- 画在正文里：从不画；有批注不标；行内代码里不画；标记里面不画；列表项、代码块、公式不画。
- 页面：按空版本号画；图片重试以后只重读正文；不读批注。
- 样式：琥珀色、蓝色、粉色换了色相；绿色加深到 60%；`none` 有底色；有批注的 `none` 没有下划线；高亮里的字改用浅色。

在分离的检出里，`ec9467b`（工作区干净），每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/annotations.test.ts src/highlights.test.tsx src/reader.test.tsx`（在 `frontend/apps/web`）。日志 `t027s3a-mutants-ec9467b.log`（SHA-256 `8cc7093122dc45f1ea6ee614e64651a67cb6976c7291a798966334af277d1f33`）：未变异 25 个通过；31 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`474f9ff`（第 3b 片的头，含第 3a 片）上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 14:44–15:20 PST。G1 比第 2 片时多 13 个用例（798 → 811），就是第 3a、3b 片的测试。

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
