# T023 第 2 片审核记录：外观的读、存、生效与设置页的三行（ADR-080）

本片叠在第 1 片（合同）`agent/T023-contract` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-080 第 1 到 5 条（位置、取值、生效、本机与同步、登录页的“切换主题”），第 7 条的文案键；“验收”一节的页面与样式两项；
- 它引用的：`contracts/openapi.yaml` 的 `Preferences.appearance`、`getPreferences`、`setPreferences`（只写给出的字段，`appearance` 整个替换）；docs/14 第 7 节；docs/39 第 3 节（字号级）、第 4 节（界面源码不写 `style`）；原型 `w18-settings` 的“偏好”分区与 `design/app.css` 的 `.seg`。

本片的改动（提交 `7016bb3`；变异测试以后补的测试 `edbbac1`）：
- `frontend/apps/web/src/appearance.ts`（新）：外观的模块存储。本机存的逐项按合同校验（不合的项按没存过）；页面一开始就照它在 `<html>` 上生效（`data-theme`、`data-reading`、`data-density`）；别的标签页改了（`storage` 事件）照新值生效；字号按 16、17、20 里最近的一档显示，一样近取小的；选一项立刻生效、写本机；服务器的外观对齐时，服务器存过的项为准、写回本机，服务器什么都没存过时不写本机；读服务器的过程中这里选过的，读到的不再采用。
- `frontend/apps/web/src/AppearanceRows.tsx`（新）：设置的“偏好”分区，界面语言之后三行分段按钮（主题、阅读字号、列表密度），按下的那个 `aria-pressed`；点按下的那个什么也不做。保存：`setPreferences` 发整个 `appearance`，一次一个，排队时被后来的选择盖过的不发；最后一次没保存成功时提示 `settings.appearance.failed`（警示色），本机的照旧；401 交给登录页，不提示。`useAppearanceSync`：每个会话开始时读一次 `getPreferences` 并对齐，读失败照本机。
- `frontend/apps/web/src/Root.tsx`：调用 `useAppearanceSync`（会话打开的每一页都读，不只首页）。
- `frontend/apps/web/src/main.tsx`：渲染以前 `startAppearance()`。
- `frontend/apps/web/src/theme.ts`：登录页的“切换主题”改为一次选择，写进本机（第 5 条）。
- `frontend/apps/web/src/Settings.tsx`：语言那一行之后放外观的三行。
- 样式：`shell.css` 的 `.seg` 与语言切换共用原型的分段按钮样式（触屏上至少 44 像素高）；`reader.css` 的 `[data-reading='16'] .prose` 取 `--fs-lg`、`[data-reading='20'] .prose` 取 `--fs-xl`（17 照旧取 `--fs-read`，行高不变）；`ui/ui.css` 紧凑时 `.row` 上下内边距 `--s-2`、`.row__sub` 只显示一行。
- 测试：`appearance.test.tsx`（新，17 个）；`touch.test.ts`（分段按钮的触屏高度也管外观的按钮）；`Settings.test.tsx`、`accessTokens.test.tsx`、`models.test.tsx` 的假服务器应答会话开始时的外观读取、不记进请求列表（`dom.testing.ts` 的 `appearanceRead`），`models.test.tsx` 一个用例改为断言首页已显示（原先靠首页读偏好的那次请求）。
- 手写约 300 行代码与样式、480 行测试。

与 ADR-080“影响的文件”的出入：服务器外观的读取放在 `Root.tsx`，不在 `App.tsx`：第 4 条说“登录以后（会话读到时）”，直接打开设置页或阅读页的会话也要对齐，所以放在每一页都经过的根组件。`SignIn.tsx` 没有改：它调用的 `switchTheme`（`theme.ts`）改了。

写代码时的发现（都在提交以前改了）：
- 根组件多出的这次读取让几个按顺序应答或数请求的页面测试失败；首页测试的失败是本片的缺陷：服务器回 `null` 时读 `body.appearance` 抛错（未处理的拒绝，连带同一文件后面的用例失败）。改为不是对象就什么都不采用，测试覆盖了 `null` 与没有 `appearance` 的回应。
- 服务器什么都没存过时原先也写本机（把默认值写进去），改为不写。

审核之前的检查，都通过：
- `frontend/apps/web` 的全部测试 851 个；
- `npm run check`（ESLint、Prettier、类型检查、构建、ruff、mypy）退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T027 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t023-mutants/mutants-t023s2.py`（SHA-256 `d839ddd95265e9ccf876cbbcdc935b35a2a74b9438d1fa4d77f450ff4bb961c0`）有 46 个变异体，每个去掉或削弱一条规则：
- 取值与本机：一样近取大的；不取最近的一档；任何主题、任何密度都收；不是整数的字号、小于 14、大于 24 的字号也收；读不出时不是默认；存的各项不补默认。
- 生效：跟随系统也设 `data-theme`；字号照原值不取最近的一档；宽松也设 `data-density`；紧凑以后不撤；选了不写本机；选了不生效；选了按钮不更新；页面一开始不生效；别的键也跟；别的标签页不跟；停下以后还跟。
- 服务器：选一次不记数；服务器的不为准；服务器的把本机其余各项换成默认；服务器什么都没存过也写本机；读的过程中这里选过的被读到的盖掉；回应不是对象也当对象读；根组件不读；排队时被盖过的也发；被盖过的失败也提示；401 也提示；失败不提示；失败的提示不是警示色；不是一次一个；只发改的那一项；点按下的那个也发。
- 三行：主题、密度的按下状态不对；字号的按下状态不取最近的一档；三行放在语言之前；字号三档的名字顺序反了。
- 登录页的“切换主题”不写本机。
- 样式：小号取 17；大号取 16；紧凑时行高不变；紧凑时摘要两行；外观的按钮在触屏上不加高。

在分离的检出里，每个变异体各跑一次 `node --max-old-space-size=600 --import tsx --test src/appearance.test.tsx src/touch.test.ts`（在 `frontend/apps/web`），这一轮期间机器上没有跑别的测试。

第一轮，`7016bb3`（工作区干净），日志 `t023s2-mutants-7016bb3.log`（SHA-256 `e696227d66a062434b5d526966226d6c20a0e70c28caf899d0ce3d33bf78f0d5`）：未变异 25 个通过；46 个里 44 个被杀，2 个存活：“不是整数的字号也收”“小于 14 的字号也收”。测试用的值（17.5、只测了 25）就算被收下，按最近的一档读出来也是默认的 17，分不出来。补的测试（提交 `edbbac1`）：改用 15.5 与 13（收下就读成 16），并加上 14 与 24 两个边界（收下）。

第二轮，`edbbac1`（工作区干净），日志 `t023s2-mutants-edbbac1.log`（SHA-256 `4a00d0eb6a3212fcbd24656712caa6c0aca21b268c3bdfaf0f8e40c8de18c230`）：未变异 25 个通过；46 个全部被杀。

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
