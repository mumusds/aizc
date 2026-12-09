# T008 第 5 片审核记录：从搜索结果与存入回执打开阅读页（ADR-077）

本片叠在第 4 片 `agent/T008-keys` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-077 第 1–5 条；
- 它引用的：
  - docs/14 第 4 节（列表里 `↑` `↓` 移动，`Enter` 打开）；
  - docs/31 第 7 节（Enter 提交；命令列表打开时为选中；Tab 切换模式）；
  - 原型（资料库的行、搜索结果、带资源的回执都打开 `#/item/<id>`）；
  - ADR-074（阅读页在 `/item/<id>`）；T037 的结果列表（`listbox`、`aria-activedescendant`）；T044（保险箱）。

本片的改动（不改合同）：
- ADR（提交 `1fb8815`、`0ebeb92`、`f4d483c`）：ADR-077；docs/29 第五十九批；`MANIFEST.json`。
- 实现（提交 `3bedb8a`；`85dbd26` 补齐修饰键、中键、已被拦下的点击与链接样式的测试；`c4c2eac` 补“结果显示着、没有选中时 Enter 再搜”的测试）：
  - `frontend/apps/web/src/App.tsx`：Enter 打开选中的结果；结果行的链接。
  - `frontend/apps/web/src/Receipts.tsx`：已存入的回执项的链接。
  - `frontend/apps/web/src/router.ts`：`follow`（在页面里打开，或交给浏览器）与 `itemPath`。
  - `frontend/apps/web/src/ui/RowList.tsx`：行的标题与摘要可以是链接；列表框的选项里，链接不进 Tab 的顺序。
  - `frontend/apps/web/src/ui/ui.css`：`.row__link`。
  - `frontend/apps/web/src/home.test.tsx`：2 个新用例，T037 的一个用例改为先按 Esc。
  - `frontend/apps/web/src/receipts.test.tsx`：2 个新用例。
- 手写约 70 行代码（含 9 行样式）与 125 行测试。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 798 个；
- `npm run check`；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写代码时的发现（都在提交以前改了）：
- 文档的冲突：docs/14 第 4 节说结果列表里 Enter 打开，docs/31 第 7 节的快捷键表只说 Enter 提交。两处同是 docs/ 的说明（事实来源第 4 层），ADR-077 按 docs/14 定下来，并写明两处由此一致。
- 第一版在 Enter 打开结果前多判断了一次“标签是搜索”。核对以后发现结果只在搜索模式里显示：按 Tab 换成别的模式时，结果先就关上了。这个判断测不出差别，去掉了；改为用测试锁住“选中以后按 Tab 改成存入，结果关上，Enter 存入”。
- 回执的用例第一版输入的是普通文字，命令栏把它当成搜索，没有回执。改为输入链接，与别的回执用例一样。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 4 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t008-mutants/mutants-t008s5.py`（SHA-256 `407752259bee7bc8ced5500210b051e250c26acbe1b6c0071b76d9191b766948`）有 26 个变异体，每个去掉或削弱一条规则：
- Enter：从不打开；打开保险箱条目；打开第一条而不是选中的；没有选中也打开第一条；打开以后还搜索。
- 链接：
  - 结果没有链接；保险箱结果有链接；回执没有链接；没存上的项有链接；保险箱回执有链接；
  - 选项里的链接进 Tab 的顺序；回执的链接不进 Tab 的顺序；点击重新载入页面。
- 在页面里打开还是交给浏览器：已被拦下的点击仍打开；别的键仍打开；Meta、Ctrl、Shift、Alt 各自仍打开；浏览器也载入；不打开；地址错。
- 样式：链接是行内元素；链接有颜色；链接有下划线；指针移上去没有下划线。

在分离的检出里，每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/home.test.tsx src/receipts.test.tsx`（在 `frontend/apps/web` 下）。

- 第一次，`85dbd26`：日志 `t008s5-mutants-85dbd26.log`（SHA-256 `c2ad28b27e615b38e602560d3eb124280884a2b7b904fc76fd47ae0511538c40`）。存活 1 个：“没有选中也打开第一条”，没有用例在结果显示着、没有选中时按 Enter。`c4c2eac` 加上这一条检查，单独验证这个变异体失败。
- 第二次，`c4c2eac`：日志 `t008s5-mutants-c4c2eac.log`（SHA-256 `569b1183a79a8c39e3e5f4cdae05476f0261e3ed6ed36f7129ac28b100948467`）。未变异 191 个通过；26 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`47f8d39`（第 6 片的顶端，含第 5 片）上跑了 `scripts/run_gates.py --established`：第 5、6 片叠在一起，门禁在上面一片跑一次，涵盖本片的全部提交（本片的头 `c4c2eac` 是它的祖先）；分离的检出，工作区干净，2026-12-09 12:34–13:09 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（798 + 3） |
| G2 | PASS（1328） |
| G3 | PASS（386） |
| G4 | PASS（202） |
| G6 | PASS（2203） |

结果在 `reports/runtime/20261209T203434-gates/gates.json`（SHA-256 `5e88ad47bebb7ddf027f9dcd097a1fd0c252f82715fd818398b365b065cea709`），副本在 `reports/runtime/t008s5-6-gates-47f8d39/`（不入库）。
