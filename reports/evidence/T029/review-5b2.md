# T029 第 5 片 5b-2：条目的“删除”与“停用全部撤下的模型”，审核记录

Codex（GPT-6.2-Astra，只读，effort high：本小片只动界面与它的测试，按 CLAUDE.md 可用 high）审核本小片相对 5b-1 的改动。本分支叠在 5b-1（`agent/t029-models-saves`，启停开关与保存机制）上，每轮的基点是当时 5b-1 在审核中的最后一个提交；5b-1 与 5a 不在本次范围。每轮的审核合同在 `reports/runtime/t029-5b2-mutants/contract-<轮>.txt`：本小片的范围、拆分、ADR-042 第 3 条原文；从第 2 轮起另附第 1 轮 R1-01 的处理与依据。

本小片的改动（`frontend/apps/web/src/Models.tsx`）：
- remote 与 host 条目有“删除”（ghost 小按钮），connector 条目没有。删除不确认：一次保存里去掉这个条目，路由里指向它的槽位置为 null，提示“已删除”；被嵌入档案引用时 409 `provider_in_use`，提示 `settings.models.in_use`，条目不变。
- 删除撤下的条目，同一次保存里停用全部撤下的条目；还有别的启用着的撤下条目时另提示 `retired_off`；指向被停用（不是被删除）的撤下条目的槽位不变。还有启用着的撤下条目时，删除别的条目被 5b-1 的 `save` 挡下（`retired_first`）。
- 撤下提示下面一个“停用全部撤下的模型”，一次保存停用全部撤下的条目，提示 `retired_off`；没有启用着的撤下条目时不显示。保存在途时删除按钮与这个按钮都停用。
- 测试 `models.test.tsx` 七个用例。

审核之前：变异 `spec1.json`（11 个，在 `bbde593` 上跑：槽位不清、connector 也能删、删撤下的不停用别的、不提示 `retired_off`、总是提示 `retired_off`、条目不去掉、不提示“已删除”、按钮不显示、按钮什么也不停用、按钮在途不停用、删除在途不停用）都被预期的用例抓到，`reports/runtime/t029-5b2-mutants/batch1/mutants.log`（SHA-256 `859dbe5e58a9e169cecfc3cdf8a400cbca803bf49102f3c455dae3e77239d9e2`）。

## 第 1 轮（两遍）

审核 `e7b9e1f..f411ba1`。两遍：`reports/runtime/codex-review-20261205T210131Z-r1.v6fm75/review.json`（SHA-256 `8607faec75333e9f7446257a874fdaf02d17a06ed217f316a1676267918d98c1`）1 高 1 中；`reports/runtime/codex-review-20261205T210244Z-r1.ktdrFE/review.json`（SHA-256 `437ad5711c8de983b389614f4c261d1fe748d0c8d4c01783d7154e8e0a8340b2`）1 高 1 中。两遍的问题相同，合计 2 条。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 删除唯一启用着的撤下条目时只提示“已删除”，ADR-042 第 3 条要提示 `retired_off` | 与 ADR 原文不符，与原型相符 | 不改，按原型，见下 |
| R1-02 | 中 | 删除与批量停用的成功用例里，host 与 connector 条目带着服务端会拒绝的价格与地址，200 响应的槽位仍指向被删的条目 | 成立 | 测试的 `entry()` 按位置构造：只有 remote 有价格，connector 地址为空、指向一个连接器；删除的 200 响应清掉槽位（`aab8af2`） |

R1-01：ADR-042 第 3 条原文是“所以点那个按钮、停用其中任何一条、或删除其中任何一条，都在同一次保存里停用全部撤下的条目，提示 `settings.models.retired_off`。”原型 `design/web/app2.js` 的 `prov.del` 是 `others = retired(p) && S().providers.some((x) => x.id !== p.id && x.enabled && retired(x))`，保存成功后 `toast(T('已删除', 'Deleted')); if (others) retiredOff();`：只有这次保存停用了别的撤下条目才提示。两者不一致。AGENTS.md「事实来源」：“出现冲突时，排在前面的为准：……3. 设计：`design/tokens.css` 与 `design/` 下的三个可用原型（界面清单在 `design/pages.json`）4. `docs/` 下的说明文档”；「怎么干活」第 3 条：“界面类任务与 `design/` 的原型对照：同样的操作要得到同样的结果”。所以界面按原型，这处不一致记进 `.ai/state.json` 的“待人决定”。第 2、3 轮的合同附上了这段依据，两轮都没有再报它。

跟进意见（第一遍）：基点的 `_remove_entries` 对只被 `ai_runs` 引用的条目也 409 `provider_in_use`，界面会说成被嵌入档案引用。这是 4c-3c（ADR-036 第 7 条，`agent/t029-run-unlock`）放开的，它合并后随 main 进来。

## 第 2 轮

审核 `b2178ad..a363d14`（之前把 5b-1 的 `b2178ad` 合进来，基点随之前移），焦点是上一轮之后的修复提交 `aab8af2`。结果 `reports/runtime/codex-review-20261205T211430Z-r2.lasY0t/review.json`（SHA-256 `30fb5c2488de635d15ac85319c5297302f07ad6f11a322893b1a298052c321a2`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 删除成功用例里启用的 host 条目不在 `host_models` 里，服务端读到的它是撤下的，页面会挡下这次删除 | 成立 | 测试的 `settings()` 默认把没撤下的 host 条目列进 `host_models`（`f34fc85`） |

跟进意见：一是上面的 `_remove_entries`；二是“待人决定”里还没写 R1-01 的分歧（合并时随 `.ai/state.json` 补上，4c-3c 的合并提交 `7123844` 已写进）。

## 第 3 轮

审核 `b2178ad..f34fc85`，焦点是 `f34fc85`。结果 `reports/runtime/codex-review-20261205T211659Z-r3.hkBuhS/review.json`（SHA-256 `9e94de31f1c65c8bf53499b81bb0e15eca68294b5a8769932e4fcfb95256c77a`）：通过，0 高 0 中 1 低。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 低 | 在途用例保存之后只用 `every` 看删除按钮，按钮全没了也会通过；响应里撤下的条目仍是启用的 | 成立 | 响应把撤下的条目停用；断言删除按钮还有两个且都可用，批量停用的按钮不见了（`a2d4984`） |

跟进意见同第 2 轮。

## 结论

第 3 轮通过（高、中级 2、1、0）。最后受审的提交是 `f34fc85`，之后只有统一修改低级问题的 `a2d4984`（测试）与本记录。5b-2 叠在 5b-1 上，5b-1 之后的修复提交合进来时不改本小片的代码；按 5a、5b-1、5b-2 的顺序合并。
