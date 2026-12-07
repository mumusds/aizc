# T029 第 5 片 5a：设置“模型”分区的条目表（只读），审核记录

Codex（GPT-6.2-Astra，只读，effort high：本小片只动界面与文案，按 CLAUDE.md 可用 high）审核 `1f5c405..HEAD`。基点 `1f5c405` 是 ADR-042 分支（PR #78，合同，由人合并）的最后一个提交，本分支叠在它上面。每轮的审核合同在 `reports/runtime/t029-5a-mutants/contract-<轮>.txt`，收口复核的是 `contract-closing.txt`：本小片的范围（只读，没有写操作、按钮与开关）、改动清单与 ADR-042 第 3 条的原文。

本小片的改动：
- `frontend/apps/web/src/Models.tsx`：读 getAISettings，显示条目表：名称（替身条目标“替身”）、位置、用途、模型（remote 条目下一行是价格）、状态（一个胶囊，依次看撤下、停用、`healthy`；有检查时间时下一行“检查于 …”）；表上方逐条提示还启用着的撤下条目，满 20 个提示已满；表下是 `host_note`。读取 30 秒没有完整回应就放弃并提示；分区关掉时放弃、不提示；离开页面（pagehide）时立刻清空、之前的读取作废，从往返缓存回来再读一遍，只显示这次读到的；被后发的读取取代的读取，成功不显示，失败不提示。表格的横向滚动区可以用键盘进入。
- `session.tsx`：`useApi` 的选项加 `stale`：调用方不再要的请求（已被后发的取代，或者发出它的分区已经关掉），它的 401 不结束会话。
- `Settings.tsx`：分区导航加“模型”（偏好与访问令牌之间）；`timing.ts`：`ago`、`useNow`、`waited` 从 `AccessTokens.tsx` 原样移出共用；`pages.css`：`.note`、`.note--warn`、表格单元格里的小字一行。
- 测试 `models.test.tsx` 十四个用例；`accessTokens.test.tsx` 的导航用例加上“模型”。

审核之前：变异 `spec1.json`（12 个，在 `c369b37` 上跑，每个只改一处：撤下排在停用之后、不可用当成未测试、替身标签去掉、提示不看启用、满 21 个才提示、价格只看一项、回来不重读、每次 pageshow 都重读、旧回应照样显示、关掉以后照样提示、会话结束也提示、检查时间一行去掉）都被抓到，`reports/runtime/t029-5a-mutants/batch1/mutants.log`（SHA-256 `d13673537587938ca0703eed42659d187bf336cab9d978c578e1d7b4573ab362`）。

## 第 1 轮（两遍）

审核 `1f5c405..c369b37`。两遍：`reports/runtime/codex-review-20261205T195041Z-r1.rqFsxR/review.json`（SHA-256 `8231c1902cc901560a7a71f20460eed09a01ff8ed069cbc6da0e10430d4ddb79`） 1 高 2 中；`reports/runtime/codex-review-20261205T195051Z-r1.NPrE5n/review.json`（SHA-256 `6662a9bd31edb8a978ea85d8ffa9a13cc8ae3b7aa088a02051582991687e739b`） 1 高 1 中。两遍的高级与第一个中级是同一个问题，合计 3 个不同的问题（1 高 2 中）。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 从往返缓存回来时只重读，不清掉已经显示的表：离开期间别处退出或换了账号，重读失败时旧工作区的条目一直显示 | 成立 | pagehide 时立刻（`flushSync`）清空条目表，之前发出的读取都作废；回来时再读一遍，只显示这次读到的，读不到就什么也不显示 |
| R1-02 | 中 | 被后发的读取取代的读取，失败时照样提示“连不上” | 成立 | 失败分支与成功分支一样先看是不是已被取代，被取代的不提示 |
| R1-03 | 中 | 关掉分区的用例手动让请求失败，模拟的 fetch 不看 `signal`：读取不再传 `signal` 时用例照样通过 | 成立 | 用例的 fetch 在 `signal` 中止时才结束，断言请求确实被放弃 |

跟进意见（第一遍）：基点里 getAISettings 的 `healthy`、`last_checked_at` 固定为 null，4c-3a（PR #79）合并后随 main 进来；端到端测试（5e）用真实探测结果核对状态与检查时间。

修复在 `143e188`。变异 `spec2.json`（4 个，在 `143e188` 上跑：pagehide 不清空、pagehide 不作废之前的读取、被取代的失败照样提示、读取不传 `signal`）都被抓到，`reports/runtime/t029-5a-mutants/batch2/mutants.log`（SHA-256 `b52827f70d13911e33809aba9af29d582010cf711d1ce11029bfd54ed018002f`）。

## 第 2 轮

审核 `1f5c405..143e188`，焦点是上一轮之后的修复提交。结果 `reports/runtime/codex-review-20261205T195534Z-r2.82MsG5/review.json`（SHA-256 `cf1c0b17eec92bfc7e60ac7c5a7749b322775dd4cfe05d677a2ca8911b6f9710`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 往返缓存回来以后标签页的会话序号不变，离页之前发出的读取迟到的 401 会在 `useApi` 里先结束会话，模型页之后才看它是不是已被取代 | 成立 | `useApi` 的选项加 `stale`：调用方不再要的请求，它的 401 不结束会话；模型页的读取传入自己的判断 |
| R2-02 | 中 | 离页用例在 `act` 结束后才断言：去掉 `flushSync`，`act` 也会在断言前提交，用例分不出同步清空与延迟清空 | 成立 | 在派发 pagehide 的同一个 `act` 里、事件刚派发完就断言条目表已经不在 |

修复在 `f8bd3ec`。变异 `spec3.json`（3 个，在 `f8bd3ec` 上跑：已被取代的 401 照样结束会话、读取不传 `stale`、清空不用 `flushSync`）都被抓到，`reports/runtime/t029-5a-mutants/batch3/mutants.log`（SHA-256 `2387e3335ea0ebc0f1c17c1a97d1ce077e3a24ffbfcc03a1dd58ca1d95c8df95`）。

## 第 3 轮

审核 `1f5c405..f8bd3ec`。结果 `reports/runtime/codex-review-20261205T195824Z-r3.0cihDK/review.json`（SHA-256 `7bcf8bb163838d831d2dfe0e9561d8723c0882b36424018258880deb10e512cc`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 分区关掉时只中止请求，`stale` 只比较读取的序号：401 的响应头已到、正文还在读时关掉分区，`useApi` 仍会结束会话，把刚打开的另一个分区换成登录页 | 成立（审核者用仓库的 `api()` 复核得到 `closed=true status=401`） | `stale` 同时看分区是否已经关掉；加一条 401 正文未完时关掉分区的用例 |

修复在 `ddddc25`。变异 `spec4.json`（1 个，在 `ddddc25` 上跑：`stale` 不看分区是否关掉）被抓到，`reports/runtime/t029-5a-mutants/batch4/mutants.log`（SHA-256 `377d8f6c1d0fea4b35ddea324edc27d43a5ccf14b926cce320acc0ebb4a2ed64`）。

## 第 4 轮

审核 `1f5c405..ddddc25`。结果 `reports/runtime/codex-review-20261205T200112Z-r4.WP8TJo/review.json`（SHA-256 `2e6e3241c78aadc7ba918fbc21b827b6771b72e86871fa161b5fb1e58008f772`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | 模型名可以是 100 个连续字母；撤下提示在表格滚动区之外，`.note` 没有长词换行，360px 下会把整个设置页撑宽 | 成立：Chromium 360px、用应用自己的 CSS 渲染这段提示，修复前页面宽 773px | `.note` 加 `overflow-wrap: anywhere`。修复后页面宽 360px，没有横向溢出。脚本 `reports/runtime/t029-5a-mutants/narrow-check.mjs`（SHA-256 `959b876b07ac48b78b7bb771850921557fe7fc9bf7c080332f1c74384c378ff4`），输出 `reports/runtime/t029-5a-mutants/narrow-check.out`（SHA-256 `19be21caedda46677839f3115b68aab4ef9d6a497a3a66f892a2846c5da69b2f`）（修复前后各一行）。这是布局，jsdom 不排版，所以没有组件用例与变异 |

修复在 `98fa6a3`。

## 第 5 轮

审核 `1f5c405..98fa6a3`。结果 `reports/runtime/codex-review-20261205T200558Z-r5.kLKgc5/review.json`（SHA-256 `d998e290c645a2bf841e4924ec17259b252920e2fad53021bc1349062cbd569e`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01 | 中 | 模型名可以有 200 个字符，360px 下表格在 `.table-wrap` 里横向滚动；只读表里没有能聚焦的元素，不会自动把滚动区放进 Tab 顺序的浏览器里，键盘用户看不到右边的状态列 | 成立：WebKit 360px 下，没有 `tabindex` 时 Tab 之后焦点停在 body，右方向键滚不动；Chromium 会自动让滚动区可聚焦 | 滚动区加 `tabIndex` 0、`role` region，`aria-labelledby` 指向分区标题。修复后 WebKit 里 Tab 进入滚动区，右方向键滚动 500px。脚本 `reports/runtime/t029-5a-mutants/keyboard-check.mjs`（SHA-256 `f80bbfc7efc03b1d710123886f4fec859ab29a92e82fc3228d88bd10f4a175c6`），输出 `reports/runtime/t029-5a-mutants/keyboard-check.out`（SHA-256 `a8e36778647033b57688dd6b136fc020f923680a59c202fa43e9c7d7b83149c3`）。加一条用例断言滚动区可聚焦、以分区标题命名 |

跟进意见：已有的 `AccessTokens.tsx` 的读取也经过 `useApi`，没有传 `stale`；可另行检查离开访问令牌分区后迟到的 401 会不会结束会话（T015 的代码，范围外，见下面“跟进”）。

修复在 `8983b82`。变异 `spec5.json`（2 个，在 `8983b82` 上跑：滚动区去掉 `tabIndex`、去掉 `aria-labelledby`）都被抓到，`reports/runtime/t029-5a-mutants/batch5/mutants.log`（SHA-256 `40ab479d93d6fb4eb082daea016ec9c1de03f338bdf7b3fdcf2db6480ebfbbf2`）。

高、中级意见 3、2、1、1、1：第 5 轮不少于第 4 轮，第 4 轮不少于第 3 轮，按收敛检查停审，对第 5 轮之后的修复做收口复核。

## 收口复核

审核 `98fa6a3..8983b82`（第 5 轮之后的修复）。结果 `reports/runtime/codex-review-20261205T201005Z-rclosing.yj2keZ/review.json`（SHA-256 `2a332d9d99865f3b218ad8f6953f166308ef4a060a37425741fd3d5571f409f4`）：通过，没有问题。

## 结论

5 轮后按收敛检查停审（高、中级 3、2、1、1、1），收口复核通过。最后受审的提交是 `8983b82`，之后只有本记录的提交。

最终验证（`verify_all`、CI）在 ADR-042（PR #78）进 main、本分支合进 main 以后，在开 PR 的那个提交上做，结果写进 PR 的说明：本分支的差异在那之前含有 ADR-042 的合同文件，只能等人合并 #78。

## 跟进

- `AccessTokens.tsx` 的读取不传 `stale`（第 5 轮的跟进意见）：访问令牌分区关掉以后，401 的正文还在读时被中止，会不会结束会话，与本小片 R3-01 同类。下次改这个分区时核对，需要时同样传入 `stale`。
- 端到端测试（5e）用真实探测的结果核对状态胶囊与检查时间（第 1 轮的跟进意见）。
