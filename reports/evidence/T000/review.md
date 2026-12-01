# T000 worker 停机信号的修复：审核记录

分支 `agent/t000-worker-signal`，以 main（`7cb68c8`）为基础。规则见 `.claude/skills/codex-review/SKILL.md`；改的是产品代码（worker 进程），审核强度 xhigh。

起因：`run_gates.py` 在机器负载高时 G2 失败（`reports/runtime/20261201T212713-gates/G2-1.log`）。`test_worker_stops_cleanly_on_signal[15]` 发出 SIGTERM 后 15 秒 worker 仍未退出，stderr 里是 `--- Logging error ---`。原因是 worker 的信号处理函数里写日志：Python 的信号处理函数在主线程任意两条字节码之间运行，落在一次日志写入里面时，处理函数自己的写入报重入错误，`stop.set()` 没有执行，worker 再也停不下来。

修复（`fd7ac44`）：不再装信号处理函数，先屏蔽 SIGTERM、SIGINT，再用 `sigwait` 取信号，取到后写日志。新用例先把 worker 的 stderr 管道填满，让第一行日志卡在写入里，此时发 SIGTERM，再读空管道：旧代码超时卡住，新代码以 0 退出并记下收到的信号与已停止。

## 第 1 轮

- 审核的提交：`7cb68c8...fd7ac44`，强度 xhigh
- 结论：changes_requested；高 2、中 1、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T214143Z-r1.UIgBF1/review.json`，SHA-256 `8586520121ce20f707fb26957262be159537e8059497f3cec2f012b028caf189`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 进入 `run()` 之前（解释器启动、参数解析期间）收到的停止信号按默认动作直接结束进程，退出码 -15 | 行为属实，但不是本次修复引入的：旧代码同样要到 `run()` 里才装处理函数。送审合同写成“任何时刻到达的停止信号都不能丢”，比 worker 的实际约定（启动之后收到 SIGTERM 或 SIGINT 干净退出）宽，是合同写错了；还没开始做任何事的 worker 被默认动作结束，没有要收尾的东西 | 不改代码，下一轮合同按实际约定写；记入后续待办：T019 接任务处理时，先屏蔽信号再领任务 |
| R1-02 | 高 | stderr 一直写不进去时，worker 卡在日志写入上，到不了 `sigwait` 或退出 | 行为属实，同样不是本次引入的，也不限于 worker：任何同步写日志的进程在日志管道停读时都会卡住。容器里 stderr 由日志驱动持续读取，驱动阻塞时由运行时在宽限期后强制结束 | 不改代码；记入后续待办：部署验收（T036、T021）核对日志驱动不会长时间阻塞 |
| R1-03 | 中 | 用例写死 4096 字节，页面更大的系统上填不满管道 | 成立 | 按 `F_SETPIPE_SZ` 实际返回的容量填满，并断言写入字节数相等（`0d8e448`） |

后续待办：
- T019：worker 接任务处理时，先屏蔽停止信号，再领取任务。
- T036、T021：部署时核对容器日志驱动在日志端变慢时不会让进程长时间阻塞。

## 第 2 轮

- 审核的提交：`7cb68c8...5b864f1`，重点是 `fd7ac44..5b864f1`；送审合同改为 worker 的实际约定（启动之后收到 SIGTERM 或 SIGINT 干净退出，信号落在写日志途中也一样）
- 结论：changes_requested；高 0、中 1、低 0；没有后续待办；审核意见确认 worker 本身在本轮检查中能干净退出
- 原始结果：`reports/runtime/codex-review-20261201T215417Z-r2.aN1kxv/review.json`，SHA-256 `ce0ba4226a42c21519495fb41535ec0a70c104af05fddd1e2e0b2371c9d1c42e`

| 编号 | 级别 | 问题 | 核实 | 处理（`650bd60`） |
|---|---|---|---|---|
| R2-01 | 中 | 子进程继承 `PYTHONUNBUFFERED=1` 时 stderr 不经缓冲层，旧实现也能通过新用例 | 成立 | 这个用例的子进程环境去掉 `PYTHONUNBUFFERED`；在设了 `PYTHONUNBUFFERED=1` 的父进程里复验：旧实现超时失败，新实现通过 |

## 第 3 轮

- 审核的提交：`7cb68c8...2dcbb2d`，重点是 `5b864f1..2dcbb2d`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 1 条；审核意见实测确认 worker 启动后收到 SIGTERM 或 SIGINT 都以 0 退出，并记下信号与已停止
- 原始结果：`reports/runtime/codex-review-20261201T221040Z-r3.6cEirQ/review.json`，SHA-256 `73db128b6f936cf1095d249b3abfca9e351bc0c274b219e9374b80f46a221012`

| 编号 | 级别 | 问题 | 核实 | 处理（`488df0e`） |
|---|---|---|---|---|
| R3-01 | 中 | 子进程继承 `PYTHONPROFILEIMPORTTIME` 时，解释器先向塞满的 stderr 写导入耗时，在进入 `run()` 之前阻塞，正确的实现也会被判失败 | 成立 | 这个用例的子进程去掉全部 `PYTHON*` 变量（同时覆盖不缓冲、导入计时、警告、详细输出）；在父进程分别设 `PYTHONPROFILEIMPORTTIME=1`、`PYTHONUNBUFFERED=1`、`PYTHONWARNINGS=always PYTHONDEVMODE=1` 复验，新实现都通过；设 `PYTHONPROFILEIMPORTTIME=1` 时旧实现仍失败 |

后续待办：原有用例 `test_worker_stops_cleanly_on_signal` 要求 stderr 第一行就是 worker started，开了导入计时时第一行是解释器的诊断；可改为在时限内等到启动日志（与本次修复无关，归下次碰这个文件时）。

## 第 4 轮

- 审核的提交：`7cb68c8...211fb1b`，重点是 `2dcbb2d..211fb1b`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 1 条（与第 3 轮同一条，已记）
- 原始结果：`reports/runtime/codex-review-20261201T221617Z-r4.6NrniU/review.json`，SHA-256 `ec34d08cf2524b0bf974d27da552aad45c79282a188ae132f7af5be92c7131cc`

| 编号 | 级别 | 问题 | 核实 | 处理（`a250e36`） |
|---|---|---|---|---|
| R4-01 | 中 | 去掉全部 `PYTHON*` 也去掉了 `PYTHONPATH`，依赖它找到代码的环境里，子进程可能启动不了当前工作树的 worker | 成立 | 保留决定运行哪份代码的几项（`PYTHONPATH`、`PYTHONHOME`、`PYTHONSAFEPATH`、`PYTHONNOUSERSITE`、`PYTHONUSERBASE`、`PYTHONPLATLIBDIR`），其余 `PYTHON*` 仍去掉；在父进程分别设 `PYTHONPROFILEIMPORTTIME=1`、`PYTHONUNBUFFERED=1`、`PYTHONPATH=backend` 复验，新用例都通过；设 `PYTHONPROFILEIMPORTTIME=1` 时旧实现仍失败（原有的 `test_worker_stops_cleanly_on_signal` 在这个变量下本来就失败，与本次改动无关，即第 3 轮记下的后续待办） |

高、中级条数：3、1、1、1。第 2–4 轮连续没有减少，按规则不再加轮，对第 4 轮之后的修复做收口复核。

## 收口复核：通过

- 审核的差异：`211fb1b..945d080`（R4-01 的修复与第 4 轮记录）
- 结论：pass；高 0、中 0、低 0；后续待办 1 条（原有用例要求 stderr 第一行就是 worker started，已记）；审核意见抽查：worker 启动后收到 SIGTERM、SIGINT 都记下信号与已停止并以 0 退出
- 原始结果：`reports/runtime/codex-review-20261201T222032Z-rclosing.vpWmGs/review.json`，SHA-256 `cfdab36278f21eed5a3e87a7af966bd34d01807cc4b36e4895fbcfe97c095fad`

**结论：收口复核通过（受审提交 `945d080`）。**
