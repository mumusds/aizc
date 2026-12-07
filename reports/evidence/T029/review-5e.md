# T029 第 5 片 5e：模型设置页测试请求的端到端测试，审核记录

Codex（GPT-6.2-Astra，只读，effort high：本小片只改测试，按 CLAUDE.md 可用 high）审核本小片。本分支叠在 5d-2b（`agent/t029-models-probe-memory`）上；为了用到 main 上的探测写回（#77）、条目的 healthy（#79）与替身条目的规则（#80），先合入 ADR-042 分支（它已合入 main 到 #80），合并提交 `8d83f83` 是每轮的基点，5d-2b 及以下、合并进来的 main 不在范围。审核合同在 `reports/runtime/t029-5e/contract-<轮>.txt`：范围、改动与取舍，ADR-042 第 5 条与端到端验收、ADR-036 第 10 条的原文；从第 2 轮起另附上一轮的处理。

本小片只改测试与测试用的后端（`tests/e2e/`），不改产品代码：
- `backend.py`：账号 `models`（AI 开、外发 public_only、实例 allow_remote_providers、一条启用的 remote 替身条目“替身云”，价格每百万词元 1 美元）；实例列出替身本机模型 fake-h；一个 `Fake` 同时注册给 API 与 worker，worker 加上 `ai_probe` 处理器（ADR-036 第 10 条：不连任何地方、不计费）。
- `models.spec.ts`，五个用例，三个引擎各跑一遍：
  1. 确认框显示模型与默认 0.01；取消后整个过程没有发出测试请求。
  2. 改成 0.05、读回显示值，暂停 worker 后确认：请求体的 max_cost 等于显示值，Idempotency-Key 是 UUID v4，202；页面从收据的 status_url 先读到 queued、此时没有“可用”提示；放开 worker 后读到 succeeded，提示可用，条目“正常”，测试请求始终只有一个。
  3. 添加本机模型 fake-h（前提断言：还没加过）：不弹确认框，max_cost 0，可用，“正常”。
  4. （ADR-042 端到端验收第 3 项）首次请求入队后对页面丢掉回应；同键重发得到 503；再重发取回原来的收据：三次键与请求体相同，服务端两次给的 job_id 相同，跟进到 succeeded。每次未知的回应之后，页面时钟推进 60 秒仍没有自己重发；金额 0.02 自始至终锁定（时点读取加 MutationObserver）。
  5. （第 8 项）首次请求被截下；另一标签页停用条目，重发得到 422；启用以后原请求才到（202，任务 X）；页面经子导航回到本分区，再测时确认框打开记着的请求（0.03，锁定），原样重发，得到任务 X。
- `accounts.ts`：Name 加 `models`。

ADR-042 端到端验收的第 4 到 7 项（保存）在 5e-2（`agent/t029-models-e2e-saves`，叠在本分支上）。

## 审核之前的变异

`spec1.json` 5 个（`f2eab67`，只在 Chromium 跑 models.spec.ts）全部被抓到：确认时不按框里的金额、取消按钮提交、入队后不跟进、host 测试带 0.01、状态不显示 healthy。日志 SHA-256 `90ba89d1eb982dbcf95c79839338c1abe440cdb3025bd5a1e0f76c7d950290dd`。整个 G4 151 个通过（`e2e-all-f2eab67.log`，SHA-256 `53f30e81659415bf4f209ea1f92c2a6e31268f0ccce941b919c3cde6ba1f5d0b`）。

## 第 1 轮（两遍）

审核 `8d83f83..f2eab67`：
- 第一遍 4 中：`reports/runtime/codex-review-20261206T031008Z-r1.Hic4fO/review.json`（SHA-256 `9348c623313def730cffcbfa33ff0f1d9f67a2d1b0028c25635769185c647bdc`）
- 第二遍 3 中：`reports/runtime/codex-review-20261206T031023Z-r1.q7NXSq/review.json`（SHA-256 `de044ab827feceec2927553aab3f459bb11f2c605d474c2711b25d64a81455c9`）

| 编号 | 级别 | 问题 | 核实 | 处理（`39024c4`） |
|---|---|---|---|---|
| R1-01（两遍） | 中 | 跟进用例可能只读一次任务就通过（替身在页面第一次读取前就做完） | 成立 | 用例 2 暂停 worker，先读到 queued 且没有“可用”，放开后从同一个 status_url 读到 succeeded |
| R1-02（两遍） | 中 | 金额只与脚本输入比较，没与显示值比较 | 成立 | 填写后断言显示 0.05，读出 inputValue()，与请求体的 max_cost 比较 |
| R1-03（第一遍） | 中 | 请求次数在轮询前就断言 | 成立 | 条目显示“正常”以后再断言一次 |
| R1-03（第二遍） | 中 | 缺“入队后回应丢失、同键重发 503、取回原收据”的真实重发用例 | 成立 | 加用例 4；同时补第 8 项（用例 5） |
| R1-04（第一遍） | 中 | 本机模型用例同一轮重复执行会卡在“添加本机模型” | 部分成立 | G4 每轮新建数据库、retries 0、workers 1，门禁不会在同一数据库重复同一用例；建议的“先删掉 fake-h”要等 4c-3c（#81）进 main（这条用例之后 fake-h 有运行引用）。改为显式前提断言，附说明 |

第二遍的跟进意见（保存超时、切换工作区、缺主密钥等第 4 到 7 项）放在 5e-2。

修复的变异 `spec2` 6 个全部被抓到（batch2-tests.txt 写了各自让哪条用例失败）：结果未知后重发换新键、不再返回记着的请求、422 refused 当作不会入队、重发遇到 503 当作没发出、读到未结束就停止跟进、金额框显示的值与要发的不同。日志 SHA-256 `ca5afdcf5446179435cfa9251b37515d1596eb477733f6801267cbbe457605cc`。整个 G4 157 个通过（`e2e-all-39024c4.log`，SHA-256 `ffe72a60d5e16a5927684630388816f4e0611c67a25a82a1fb1345971517a313`）。

## 第 2 轮

审核 `8d83f83..39024c4`，焦点 `f2eab67..39024c4`。结果 `reports/runtime/codex-review-20261206T033049Z-r2.kWZXGL/review.json`（SHA-256 `07e8fc202f9a624836b131915e3c150f20d5f0b0a2f9b8fd2205e7905ddcefdb`）：2 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`312b2af`） |
|---|---|---|---|---|
| R2-01 | 中 | 用例 5 用默认金额重开，验证不了页面记住了确认的金额 | 成立 | 首次确认前填 0.03；重开后仍是 0.03 且不可改；三次请求的 max_cost 都是 0.03 |
| R2-02 | 中 | toPass 在第三次请求迟到时会一直点已关闭的确认框 | 成立 | 先看已发出的次数，仍是两次才点（第 3 轮改为静默窗口，toPass 去掉） |

`spec3` 2 个被用例 5 抓到（重开时显示默认值；记着的金额被重置）：SHA-256 `9330088b6bd5cfd5aceb701665becd73e439aa1bd9bd37189df95e07163e9d16`。

## 第 3 轮

审核 `8d83f83..312b2af`，焦点 `39024c4..312b2af`。结果 `reports/runtime/codex-review-20261206T033645Z-r3.lmOV8W/review.json`（SHA-256 `477ff097c8339ed2679205ace473bc40f8e7bbfb78608f9c641d400948eadf1f`）：2 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`0b08506`） |
|---|---|---|---|---|
| R3-01 | 中 | 用例 5 没查首次结果未知后、再次确认前仍开着的确认框里的金额 | 成立 | 遇到 422 的那次点击之前断言 0.03 且不可改 |
| R3-02 | 中 | 用例 4 允许页面在 503 后自己发出第三次 | 成立 | 每次未知的回应之后等 1 秒（QUIET_MS），发出次数不变，再由测试点一次 |

`spec4` 2 个被抓到（结果未知时自己用同一个键再发；结果未知时显示默认值）：SHA-256 `4628d9fddd2e0ef57dd8aee92d33acc35f79f0c8a43e30754da8a487fb0f6e52`。

## 第 4 轮（按收敛检查停审）

审核 `8d83f83..0b08506`，焦点 `312b2af..0b08506`。结果 `reports/runtime/codex-review-20261206T034256Z-r4.Xa28Te/review.json`（SHA-256 `efa8de1e5e51568a995fe3643346dbee9d0899d1bafcbd28754a698ea481fc31`）：2 中。第 2、3、4 轮都是 2 条，连续两轮没有减少，按 `codex-review` 第 5 条不再加轮，修复后做收口复核。

| 编号 | 级别 | 问题 | 核实 | 处理（`47b36b2`） |
|---|---|---|---|---|
| R4-01 | 中 | 一秒后手动重发会掩盖稍晚触发的自动重试（比如 3 秒后、手动时清掉定时器） | 成立 | 用例 4 装上页面时钟（page.clock.install，时间照常流动）；每次未知的回应之后真实等 1 秒，再把时钟推进 60 秒（长于同页保存最长 30 秒的退避），发出次数不变 |
| R4-02 | 中 | 第二次收到 503 后没验证金额仍锁定 | 成立 | 用例 4 确认前填 0.02；每次未知的回应之后断言显示 0.02 且不可改；请求体的 max_cost 是 0.02 |

`spec5` 2 个被用例 4 抓到（3 秒后自动重发、手动时清掉定时器；第二次未知时解锁）：SHA-256 `5cb76cc4b79521a7ec5f28f6e83a1cbfd3a702a9b85ae5dd6d26c6982bf1c762`。

## 收口复核

只审 `0b08506..47b36b2`，合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261206T034852Z-rclosing.Qh5zb8/review.json`（SHA-256 `a52276fd92fed9f734b93b01f505486dee7e283b7bc10a8c0ff38772a0227794`）：1 中。

- R4-C01（中）：修复把原来即时的锁定断言挪到推进时钟 60 秒之后；页面若在显示未知时解锁、数秒后锁回，用例会通过。成立。`8018f68` 在推进时钟之前先查一次。核对这项修复的变异 `spec6`（解锁 3 秒后锁回）没被抓到：`toHaveValue`、`not.toBeEditable` 会等到条件成立，等到字段锁回就通过了（`batch6/mutants.log`，SHA-256 `062e1d8c64e061e230089f0cd2d31c10a71aa322771a9277385d508f17a99fc5`）。`4486d66` 改用只读一次的 `lockedAt`（inputValue()、isEditable()），用例 4、5 都用它；`spec6` 被抓到（`batch7/mutants.log`，SHA-256 `c76a44c00c1c1ff87f79b2f5e6d79c260bede47e64cf72225f5310735c997645`）。

## 收口复核之后的第 1 次复核

只审 `47b36b2..4486d66`，合同 `contract-closing2.txt`。结果 `reports/runtime/codex-review-20261206T035649Z-rclosing.fsM01a/review.json`（SHA-256 `131deb533f885a81b50207f2d24046704e9c7d403750e8466c4ceaaa4704ef8a`）：1 中。

- R4-C01（仍未完全修复）：503 之后的 1 秒静默窗口仍会漏掉不到一秒的解锁。成立。`73c146e` 加 `watchUnlock`：确认前给金额框装 MutationObserver，记下 readonly 属性每次改动之前的值，锁上以后任何一次被拿掉都记下；用例 4 在最后一次点击之前、用例 5 在遇到 422 的那次点击之前断言从没解开过。`spec8` 两个都被抓到（只在第二次未知时解锁 750 毫秒；解锁 3 秒）：SHA-256 `aa53cb50fed0ee1d0c6514a7ae44f4de68ab57a6d8512c4a35b27d53def3d1aa`。

## 收口复核之后的第 2 次复核

只审 `4486d66..73c146e`，合同 `contract-closing3.txt`。结果 `reports/runtime/codex-review-20261206T040109Z-rclosing.CHaMjx/review.json`（SHA-256 `47a7ec2b0aaddcb5f3c2c46dc08e2f0b1a8b6f74da149e690b0ca74d3671e331`）：1 中。

- R4-C02（中）：观察者只看改动之前属性在不在，把 readonly 的重写也判为解锁，会让用例拒绝正确的页面。成立（现在的 ProbeDialog 不会重写，但判据分不出重写与拿掉）。`e2f931b` 按建议改：每条记录之前是它的 oldValue，之后是下一条的 oldValue（最后一条看字段现在的属性），从有变无才记下。`spec9`：等价变异（锁着时把 readonly 重写为 "readonly"）全部通过；只在第二次未知时解锁 750 毫秒、解锁 3 秒两个仍被抓到。日志 SHA-256 `94799c301edb44c51ef7635eb19cff4c4d3cda3ca8d7c98412c2471add388d4a`。

## 收口复核之后的第 3 次复核

只审 `73c146e..e2f931b`，合同 `contract-closing4.txt`。结果 `reports/runtime/codex-review-20261206T040520Z-rclosing.iyzw78/review.json`（SHA-256 `36f0d6171cd5524a14e7c70774c73441b860e191e53642a0c3deaeb70cad60f2`）：**通过**，0 高 0 中 0 低。

## 结论

第 3 次复核通过，受审的最后一个提交是 `e2f931b`。没有低级问题要统一修改。

收口复核没过时，按用户的授权（“再多加几轮还是一直审核到没有高中问题，你自己给决定”）与 4c-2a、4c-2b 的做法，只对修复差异复核到通过，没有记 BLOCKED。

最终验证（`e2f931b`，本机，Playwright 的 Chromium、Firefox、WebKit，PostgreSQL 17 容器 tv-pg17）：
- 整个 G4（`npx playwright test -c tests/e2e/playwright.config.ts`，即 `npm run test:e2e` 的入口）退出码 0，157 个用例全部通过。日志 `reports/runtime/t029-5e/e2e-all-e2f931b.log`，SHA-256 `5d054d94b4bb6abdd21890af0fba5ef3152bc75605fc55c74cb7c453fdb35e9f`。
- `models.spec.ts` 单独在三个引擎：15 个通过（`reports/runtime/t029-5e/e2e-models-9.log`，SHA-256 `b8e798883050c7a52ee59e0fe4201909e85d7f56f398c2c57f9a29396998b9fa`）。
- `tsc -p tests/e2e`、`eslint`、`prettier --check` 通过。
- 合并前按 `merge-pr` 在最新提交上再跑全套检查。

遗留：
- ADR-042 端到端验收第 4 到 7 项（保存）在 5e-2。
- 本机模型用例在同一数据库里不能重复执行（R1-04）：#81 合并后，可在用例开头经设置接口删掉已有的 fake-h。
