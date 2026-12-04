# T035 第 3 片（端到端）审核记录

Codex（GPT-6.2-Astra，只读，effort high：本片只改测试）审核 `agent/t035-ui...HEAD`。审核合同在 `reports/runtime/contract-e2e.txt`（含 ADR-040 的背景、决定与测试原文）。

本片的改动：`tests/e2e/backend.py` 给 `retry` 账号的工作区装失败替身（放行之前存入任务一律 `worker.Fail("handler_error")`，放行用活进程的 `<pid>-<username>.release`，放行以后交给流水线自己的处理函数）；`tests/e2e/worker.ts`（暂停与放行）；`tests/e2e/retry.spec.ts`（失败、重试、成功，三个引擎）；`tests/e2e/accounts.ts` 加账号名。产品代码不动（ADR-040：替身只在测试里）。

## 审核之前的变异

第 1 批（chromium，`retry.spec.ts`）4 个，全部抓到：替身从不放行、替身从不失败、界面不给任务的重试、重试得到 202 后不跟随。`reports/runtime/t035-e2e-mutants/batch1/mutants.log`，SHA-256 `95066e3683c0bdc8704e27780fdfc10294589fb6c82bc61c1aad2f35c96d15f1`。

## 第 1 轮

- 审核的提交：`ac4113e...ca88513`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T074820Z-r1.GS4FH8/review.json`，SHA-256 `be6d124d787d6874870bde2b069df33bbaf05ab61240865b3255eb2d836dcc50`

| 编号 | 级别 | 问题 | 核实 | 处理（`53ad4aa`） |
|---|---|---|---|---|
| R1-01 | 中 | 按“重试”之前就放行了 worker：worker 在页面第一次读存入之前就做完时，页面即使只读一次就停止跟随，用例也通过 | 成立 | 重试时暂停 worker（与 T001 的存入用例相同的暂停文件）：页面重试后至少读两次存入，每次都是 `processing`、项为 `queued`，行显示“排队”；松开以后页面自己最后一次读到 `completed`、项为 `succeeded`，行显示“完成” |
| R1-02 | 中 | 失败与完成只用 `toHaveText` 检查，隐藏的元素也能匹配：样式把状态藏起来，用例照样通过 | 成立 | 失败标记、失败说明、排队与完成标记都先断言 `toBeVisible` |

`holdWorker` 从 `ingest.spec.ts` 移到 `tests/e2e/worker.ts`，与 `release` 放在一起，两个用例文件共用。

第 1 轮的变异（chromium）：第 2 批 2 个，全部抓到：存入在处理中时不再跟随（这个连第一次存入的跟随也打断，区分不了新断言）、状态标记被隐藏。`batch2/mutants.log`，SHA-256 `ecbb0e6051e3e7730429a83d4785d7b18de9e0dd29528792d61e1c8ac564f802`。第 3 批 1 个，只在重试之后的第一次读存入以后停止跟随，抓到：`batch3/mutants.log`，SHA-256 `6456862a08773823fc943d1529e89f4402315dd394bef51f7907f9f5ef31b60d`。

端到端（`53ad4aa`，三个引擎，`retry.spec.ts` 与改过引用的 `ingest.spec.ts`）：`TECHVAULT_TEST_DATABASE_URL=…tv-pg17 node_modules/.bin/playwright test -c tests/e2e/playwright.config.ts retry.spec.ts ingest.spec.ts`，退出码 0，33 通过；日志 `reports/runtime/t035-e2e-mutants/e2e-r1.out`，SHA-256 `7e0632c5347b8bedff3092f3d7a82926f9e92f30f94814c00b0f7dc779fa6eed`。

高、中级条数：2。

## 第 2 轮

- 审核的提交：`363fa2f...72c0ed4`（effort high；第 2 片推送后基线是它的最新提交）
- 结论：changes_requested；高 0、中 2、低 1
- 原始结果：`reports/runtime/codex-review-20261204T081132Z-r2.aiOsyX/review.json`，SHA-256 `768327d6bbf67de66a82af984027f5934b795675f4a7101849cae636ce4c98af`

| 编号 | 级别 | 问题 | 核实 | 处理（`0a5e968`，低级问题在本记录） |
|---|---|---|---|---|
| R2-01 | 中 | 可见性先于文字断言：“排队”的标记可见就通过，随后的文字断言又能匹配隐藏元素；只隐藏失败态的标记时，用例照样通过 | 成立 | 先等标记的文字变成那一态，再断言它可见（失败、失败说明、排队、完成都这样） |
| R2-02 | 中 | 监听器把读不出的回答转成 `null` 丢掉：重试后某次读存入是截断的 JSON 时，后两次正常也能通过“每次都排队”的断言；这也吞掉了异常 | 成立 | 每次读取先占一个位置（按回答到达的顺序），回答读完再填上：不是 200 的记为 `HTTP <状态>`，正文读不出的记为 `unreadable: <原因>`，断言能看到它们；失败前与重试后的读取都要求只有预期的状态 |
| R2-03 | 低 | 33 通过的记录缺少命令、退出码与日志的 SHA-256 | 成立 | 上面第 1 轮一节补上；本节同样写明 |

第 2 轮的变异（chromium）：第 4 批 1 个，只隐藏失败态的标记，抓到：`batch4/mutants.log`，SHA-256 `e8af78390f040910740e911433df40ca3e3a5aae55981493d9f20f5c5b42d8c1`。截断的回答要改服务器才能造出来，没有做变异；记录方式本身在上表说明。

端到端（`0a5e968`，三个引擎，`retry.spec.ts`）：同一命令只跑 `retry.spec.ts`，退出码 0，3 通过；日志 `reports/runtime/t035-e2e-mutants/e2e-r2.out`，SHA-256 `8c0d4cb6fd6cbdb47971c65692060b5a2210fde3f4323ab88beb2a9ef95fd537`。

高、中级条数：2、2。

## 第 3 轮

- 审核的提交：`363fa2f...6c40d82`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T081457Z-r3.S1Q9yW/review.json`，SHA-256 `15e6891c48592ec7f7a91e6c03cac5bc8f76e8b8db41ca521d6443443694a964`

| 编号 | 级别 | 问题 | 核实 | 处理（`964436c`） |
|---|---|---|---|---|
| R3-01 | 中 | 回答到达之前就断开的读取只有 `requestfailed`，监听器只听 `response`，记录里没有它；页面再读一次，后面正常就通过 | 成立 | 也听 `requestfailed`：读存入或读任务没有得到任何回答的都记下，最后断言一个也没有 |
| R3-02 | 中 | 重试之后的读任务没有断言：202 若被当作没有回答，页面先读任务（可能先 500、再成功），用例照样通过 | 成立 | 202 以后页面只跟随存入、不读任务：最后断言读任务仍只有重试之前那一次（failed、attempt 1） |

第 3 轮的变异（chromium）：第 5 批 1 个，把 202 当作没有回答（先读任务），抓到：`batch5/mutants.log`，SHA-256 `92e15f27ac690f35f62294f767b0b811d3bc56631d62117a72b221b51c67248b`。

端到端（`964436c`，三个引擎，`retry.spec.ts`）：同一命令，退出码 0，3 通过；日志 `reports/runtime/t035-e2e-mutants/e2e-r3.out`，SHA-256 `3a916849c5fe347ac0b2754ca7b9590445f11b8af26045d61b385ee1e91bd38c`。

高、中级条数：2、2、2。连续两轮没有减少，按收敛检查停审，对第 3 轮的修复差异（`6c40d82...`）做收口复核。

## 收口复核

- 审核的提交：`6c40d82...0838f96`（第 3 轮的修复与记录）
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T081844Z-rclosing.pA9VaO/review.json`，SHA-256 `17c8c7f36dc10610bd5748159fc5f92767cf7a40e46ec98a15d29facf1264aac`

| 编号 | 级别 | 问题 | 核实 | 处理（`dcb07bb`） |
|---|---|---|---|---|
| R3-02（复核） | 中 | 读任务按回答计数：最后断言时已经发出、还没有回答的 `getJob` 两个数组都看不到 | 成立 | 读任务在发出时就计数（`request` 事件），最后断言只发出过重试之前那一次 |

变异（chromium）：第 6 批 1 个，存入完成以后再读一次任务，抓到：`batch6/mutants.log`，SHA-256 `14496c517d96a2c5903c6623e8ada9f129ec8e4dd6d972736ed28dc611f0ca07`。

端到端（`dcb07bb`，三个引擎，`retry.spec.ts`）：同一命令，退出码 0，3 通过；日志 `reports/runtime/t035-e2e-mutants/e2e-c1.out`，SHA-256 `281785fb1aeb0c01f46ee41c90c3961bd39c6cb4b020753b06fc93b86dd85c36`。

收口复核没有通过，只对修复差异（`0838f96...`）再复核。

## 收口复核第 2 次：通过

- 审核的提交：`0838f96...9befe6f`（收口复核的修复与记录）
- 结论：pass；高 0、中 0、低 0
- 原始结果：`reports/runtime/codex-review-20261204T082053Z-rclosing.UdoHCC/review.json`，SHA-256 `76bac86b9308d4fae7b397e55d078dc907c9dc880e994f7a618d717f710cf5db`
- 复核是只读的，没有运行端到端，也看不到日志（`reports/runtime/` 不进版本库）；结果与 SHA-256 记在上面各节。

受审的最后提交是 `9befe6f`；之后只有这份记录与 `.ai/state.json`。

高、中级条数：2、2、2；收口复核 1，复核第 2 次 0。
