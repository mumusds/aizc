# T035 第 2 片审核记录（分支 agent/t035-ui）

失败回执上的补救（ADR-040）：任务失败到底时的“重试”（`retryJob`），次数用完、过了 24 小时或一项因数据本身失败时的“放回命令栏”。审核的差异是 `agent/t035-api...HEAD`（第 1 片之上）；界面改动，Codex 用 high。

## 审核之前的变异

- 第 1 批 18 个，抓到 15 个：`reports/runtime/t035-ui-mutants/batch1/mutants.log`，SHA-256 `04fc69077db5dde0262550b2f10e23165335597b146712e84d2d1db2b1a5c250`。
- 没抓到的三个：
  - `undone-while-retrying`（重试的请求没有回答时，回执不该给“放回命令栏”）：在“重试的回答丢失”用例里加断言（`f80e321`）。
  - `job-queued-elsewhere-not-followed`（读到任务已在别处排上，要跟随到底）：加用例（`f80e321`）。
  - `undone-while-retryable`：在界面上等价。回执的补救是 `jobRetryable ? 重试 : 放回命令栏`，能重试时“放回命令栏”的按钮不会出现，`restore` 也只能从这个按钮调用。
- 第 2 批重跑这三个：前两个抓到，`undone-while-retryable` 仍是等价的。`reports/runtime/t035-ui-mutants/batch2/mutants.log`，SHA-256 `4429a1a093b722c9c106c5ca84de6a5c3809d753a4d0326c04af0dad5979de4c`。

## 写测试时发现的 ADR 文字问题

ADR-040 原来写“原文离开命令栏（没有存就清空或被替换）时再出现”。按 ADR-037 的放回在界面上的实际做法（T001 第 2 片），只是清空或改写，按钮不会再出现。要等离开这一页、从命令栏存了别的，或另一条回执的原文放进了空出的命令栏，按钮才再出现。ADR-037 本身没有写这条，所以 ADR-040 改为照实际做法写（ADR 分支 `f0845e5`，复核通过）。本片的用例按这条写（`f680d0c`、`e87adab`）。
