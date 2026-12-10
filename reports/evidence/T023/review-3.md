# T023 第 3 片审核记录：端到端测试，外观在刷新以后、在另一台设备上都在，页面不向别处请求（ADR-080）

本片叠在第 2 片 `agent/T023-appearance` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-080 第 6 条（不向第三方请求：字体栈只有系统字体，页面不加载字体文件；端到端测试打开登录页、首页、阅读页与设置页，记下每个请求）与“验收”一节的端到端一项（选了深色、大、紧凑，刷新以后还是；另开一个浏览器上下文登录同一账号也是；四个页面没有发往别处的请求，没有字体请求）；
- 它引用的：第 2 条（16、17、20 像素）、第 3 条（`<html>` 的属性、阅读页 `.prose` 的字号、紧凑时行的内边距）、第 4 条（本机与服务器）；docs/14 第 7 节；`design/tokens.css` 的字体栈。

本片的改动（提交 `9617cd1`；门禁以后的修复 `5522b18`）：
- `tests/e2e/appearance.spec.ts`（新，1 个用例，三个引擎各跑一次）：
  1. 记下这个浏览器上下文里页面发出的每个请求。登录页：`<html>` 没有主题，字号 17，没有密度（这个上下文里什么都没存过）。登录，按程序的方式存一篇文章（生成的 Markdown），等它可读。
  2. 设置页：“跟随系统”按下；选“深色”“大”“紧凑”，每次等保存的回应（200）；`<html>` 立刻是 `dark`、`20`、`compact`。
  3. 重新载入：仍是这样，三个按钮都按下。
  4. 阅读页：正文第一段 20 像素，行高仍是它的 1.85 倍。首页：输入那篇文章里的词，实时搜索的结果行上内边距 8 像素。
  5. 这四个页面的每个请求都发往应用自己的源，没有字体类的请求（资源类型是 font，或网址以 woff、woff2、ttf、otf、eot 结尾）。
  6. 另开一个浏览器上下文（另一台设备，本机什么都没存）：登录页是默认的；登录以后 `<html>` 变成服务器存的 `dark`、`20`、`compact`；设置页“大”按下；这个上下文的请求也同样只发往应用自己的源、没有字体。
- `tests/e2e/backend.py`、`tests/e2e/accounts.ts`：新账号 `appearance`。
- 手写约 170 行端到端测试。

“刷新以后还是”：刷新以后服务器的读取也会把三项对齐回来，所以这一步本身分不出是本机存的还是服务器读回的；本机存、页面一开始就生效由第 2 片的页面测试逐条验过（存的各项、读不出时的默认、页面一开始生效）。

审核之前的检查，都通过：
- 端到端：`npx --no-install playwright test -c tests/e2e/playwright.config.ts appearance.spec.ts`，三个引擎各 1 个通过（`reports/runtime/t023s3-e2e/s3-e2e-1.out`，SHA-256 `e5643e3f325cabe2ccb2c5e71b33a7560bdc53baa0f74bb640e6a79270fbc718`），第一次跑就通过。
- `npx --no-install eslint` 这两个文件、`ruff check`、`ruff format --check` `tests/e2e/backend.py` 通过。

## 审核之前的变异测试

脚本 `reports/runtime/t023-mutants/mutants-t023s3.py`（SHA-256 `1f71cb1842128dc1abb9b5a0aead83f3218bd951f189e6db5dd00327615a95f5`）有 5 个变异体：根组件不读服务器的外观；大号取 17；紧凑时行高不变；页面加一张别处的样式表（`https://fonts.e2e.invalid/inter.css`）；页面用一个自己源上的字体文件（`@font-face` 加在 `body` 上）。在分离的检出里，`9617cd1`（工作区干净），每个变异体各跑一次 `npx --no-install playwright test -c tests/e2e/playwright.config.ts appearance.spec.ts --project=chromium`（Playwright 的 web server 每次带着变异体重新构建应用），这一轮期间机器上没有跑别的测试。日志 `t023s3-mutants-9617cd1.log`（SHA-256 `39dacb1ebde225f8d70d94055e3cc4ff204cce8050f63f9c2306eb2624a7604b`）：未变异 1 个通过；5 个全部被杀。

外观规则本身（本机存、校验、对齐、保存）的变异在第 2 片的页面测试里逐条做过（46 个）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在第 2 片之后。

## 门禁

在第 3 片的头上跑（分离的检出，工作区干净，机器上没有跑别的测试与检查）：

第一次，`9617cd1`，`scripts/run_gates.py --established`，2026-12-09 18:00–18:35 PST：

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | FAIL（`npm run check` 退出码 2；页面测试 851 + 3 个通过） |
| G2 | PASS（1351） |
| G3 | PASS（386） |
| G4 | PASS（208） |
| G6 | PASS（2224） |

- 结果 `reports/runtime/20261210T020025-gates/gates.json`（SHA-256 `cc170a81ff0bf1079daeb99c22f723ae033f22cbc8bfe9dae9bdead772dc3167`），G1 的日志 `G1-1.log`（SHA-256 `1f025dc4d85cc65b6f360348893a6c79c8006a39310b296383456016f86d271e`）；副本在 `reports/runtime/t023s3-gates-9617cd1/`（不入库）。
- G1 的失败在第 3 片：`tests/e2e/appearance.spec.ts` 把可能是 `undefined` 的 `baseURL` 交给 `browser.newContext`，开着 `exactOptionalPropertyTypes` 的类型检查不收（TS2379）。第 3 片提交以前只对改的文件跑了 ESLint 与 Prettier，没有跑整个 `npm run check`。修复：提交 `5522b18`（先确认 `baseURL` 有值）。

第二次，`5522b18`，`scripts/run_gates.py --gates G1,G4`，2026-12-09 18:36–18:44 PST：G1 PASS（`npm run check` 退出码 0；851 + 3），G4 PASS（208）。结果 `reports/runtime/20261210T023601-gates/gates.json`（SHA-256 `486d577b4ab51973954052abe5afef7d786c0e75a840748ca6a80e2c71957c5b`）；副本在 `reports/runtime/t023s3-gates-5522b18/`。两次之间只改了端到端测试里的这一处，所以 G0、G2、G3、G6 沿用第一次的结果。

G1 比 T027 第 6 片时多 17 个页面测试（834 → 851）：`appearance.test.tsx`；G4 多 3 个（205 → 208）：`appearance.spec.ts` 在三个引擎上各一个。
