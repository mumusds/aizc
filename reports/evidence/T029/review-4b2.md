# T029 第 4 片（第 2 子片后一半，4b-2）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本子片让 worker 执行带费用授权的探测）审核 `0a45ab6...HEAD`（第 1、2 轮），4b-1 合并（#71）后是 `53ecd95...HEAD`（第 3、4 轮）。本分支叠在 4b-1（`agent/t029-probe-worker`）上，`0a45ab6` 是 4b-1 审核通过的提交，`53ecd95` 是合并了它的 main，所以审核的差异只有 4b-2 的改动。审核合同在 `reports/runtime/t029-4b2-mutants/contract-<轮>.txt`，含拆分、本子片的取舍、T029 的验收与 ADR-036 第 6 条从“每次尝试发什么”到“写回”的原文。

本子片的改动：
- `backend/app/ai/probe.py`：`handler(config)` 给 worker 用的处理器；`run()` 一次尝试：读条目的角色构造合成请求，经出口发送；结果按 ADR-036 第 6 条“结果”分类（`ok` 成功；`failed`、`provider_changed`、`max_cost_exhausted`、`budget_exhausted` 失败不重试；最后一跳的 `price_changed`、`entry_changed`、`entry_not_found` 以 `provider_changed` 失败；其余重试）；`probe_waits` 在同一次领取里等待、重新判定，不消耗尝试次数。
- `backend/app/ai/egress.py`：`Blocked` 带上这次运行的 `probe_outcome`；`Probe` 带上请求所用的角色，与条目当前的不同就 `role_changed`（第 1 轮 R1-03）。
- `backend/app/worker.py`：`Drop` 结果（什么也不写回，第 1 轮 R1-02）；`Handler.keeps_outcome`（任务自己的记录保存着结论：写回抛出异常就再写一次同一结果，仍不行就留给租约，第 3 轮 R3-01）。
- `backend/app/ai/fake.py`：替身的生成输出不超过请求的 `max_tokens`。
- `backend/app/cli.py`：worker 进程加载配置，注册 `ai_probe` 处理器。
- 新用例 `tests/security/test_probe_worker.py`。

审核之前（`94ca030`，自查时发现并修复了最后一跳的价格或身份变化被当作重试的问题）：`tests/security/test_probe_worker.py` 与 `tests/unit/test_cli.py` 50 个通过；变异 `reports/runtime/t029-4b2-mutants/spec1.json`～`spec4.json` 全部被抓到（`batch4/mutants.log`，SHA-256 `32689a2f5e742a413971b7768db67362075b6a7b5e646a379b1bb4797b111516`）。

## 第 1 轮

审核 `0a45ab6..38c5fc7`，合同 `contract-1.txt`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261205T021425Z-r1.bIhBDB/review.json` | `bb5e7514d9526258ce1819a1519cdecd9293fa264b80e3cc5b6c2f0d63c4df59` | 1 高 3 中，1 条后续意见 |
| B | `reports/runtime/codex-review-20261205T021432Z-r1.0zCMKo/review.json` | `9a1859926d900249ec5fc72658f513e6b204c0f74626d152cbc569f53b1d2689` | 1 高 3 中，2 条后续意见 |

两次报的是同样的 4 个问题，捕获—再捕获估计总数 4 × 4 ÷ 4 = 4，没看到的大约没有。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 等待到上限时，处理器用休眠之前的判定直接返回 `Retry("probe_waits")`：旧运行在最后一段等待里取得 `ok` 也看不到；最后一次领取时 `jobs.fail` 写成永久失败，回收器只接手 `running` 的任务，4c 无法补救 | 成立 | 上限在每次判定之后检查，不再用休眠之前的判定：休眠期间结束的运行由下一次判定看到。到上限仍要等时，前几次领取按一次失败的尝试重试；最后一次领取什么也不写回（新的 `worker.Drop`），任务留给回收器，由它按 ADR 等在途的运行（4c） |
| R1-02 | 中 | 心跳在本地确认期限到达时设置 `lost`，数据库里的续租可能已经提交、只是回执迟到；处理器返回的 `Retry("lease_lost")` 照样通过 `jobs.fail` 的租约检查，把任务改成 `retry_wait`，最后一次领取改成 `failed` | 成立 | worker 增加 `Drop` 结果：什么也不写回。等待中看到 `lost`、出口报 `lease_lost`，都返回 `Drop("lease_lost")`。新用例经 `worker.run_job`：续租已提交、回执晚于租约，任务仍是 `running`，令牌、尝试次数不变，没有错误码 |
| R1-03 | 中 | 处理器在单独的事务里读条目的角色、构造请求，出口之后才核对指纹：条目临时改了角色又改回，worker 读到临时的角色，指纹核对照样通过，发出与条目角色不符的请求，健康的条目可能回 4xx 而被判明确失败 | 成立 | `Probe` 带上构造请求所用的角色；出口在指纹相符、没有别的拒绝原因时核对条目的角色，不同就不发送，记 `role_changed`（`none`），处理器在同一次领取里重新读角色、重新判定。新用例：出口层面三种情形（只有角色不符、条目停用、另一个版本）；worker 层面读到临时角色后改回，第二次按嵌入发送，任务成功 |
| R1-04 | 中 | 替身在 `max_tokens` 为 0 时不截断，返回整段回复并计费，超出上限 | 成立 | `max_tokens` 为 0 时返回空内容，报告 0 个输出词元；截断用例加上 0，断言内容、词元与费用（只算输入） |

后续意见：
- （A）4c 最后一跳的指纹核对：已设每日预算、价格从已知改为未知时，`_still_affordable` 先给出 `price_unknown`，探测要在这之前认出指纹变化，以 `provider_changed` 收尾。记入 4c。
- （B）T029 整体验收要串起 `testAIProvider`、worker 与收据里的 `status_url`：用户从同一张收据读到最终状态。记入 4c。
- （B）部署模板里 worker 只连 internal 网络并配置了 `TECHVAULT_EGRESS_PROXY`，而模型传输直接连目标地址；发布前核对生产拓扑中 remote 探测的出站路径。记入 README 的后续事项。

修复在 `f6b3685`。变异（`spec5.json`，10 个，在 `f6b3685` 上跑）全部被抓到：上限在休眠之后检查、最后一次领取也重试、等待中丢租约改为重试、出口的 `lease_lost` 改为重试、`Drop` 照样写回、不核对角色、角色不符盖过条目的拒绝、角色只读一次、`role_changed` 不重新判定、替身对 0 不截断。日志 `batch5/mutants.log`（SHA-256 `a96cf616599155f525f7d87196f88f741cf69d546d1be4a57ba09a59898019f3`）。R1-02 的新用例单独也能抓到“等待中丢租约改为重试”与“`Drop` 照样写回”：`batch5b/mutants.log`（SHA-256 `8fb8d81d94e711b1e411cfc98d12e5433559f6099bcc0a090191907f41d20518`）。`tests/security/test_probe_worker.py`、`test_egress_probe.py`、`test_egress_settlement.py`、`tests/unit/test_cli.py` 与 `tests/integration/test_worker.py` 280 个通过；ruff 与 mypy 退出码 0。
审核之前那条回归命令（4b-1 的那组再加 `tests/integration/test_worker.py` 与 `tests/security/test_probe_worker.py`）在 `f6b3685` 上退出码 0，1534 个通过（日志 `reports/runtime/t029-4b2-mutants/regress-r1.log`，SHA-256 `2fbfbe3ef0bebc7b6eb239044acf1aa451c15d3ecc1c986c7b7892b169e74c79`）。

## 第 2 轮

审核 `0a45ab6..f6b3685`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261205T024536Z-r2.DAdozE/review.json`（SHA-256 `f58bdea8501c986f556816d698fe0ec41cfa286eae1968513eb45d67fdeab620`）：1 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | 授权够两次调用时，新尝试可以在旧运行在途时发出；旧运行随后取得 `ok`、新请求回 503（`none`），处理器只按自己的 `Retry` 收尾，最后一次领取写成失败，同一任务已有确定的成功 | 成立 | 尝试要以成功以外的方式结束任务之前，新开事务重读这个任务的运行：已有 `ok` 以成功收尾，已有 `failed` 而本次是重试就以那条运行的错误码失败。重读之后、写回之前才结算的运行看不到：在写回的事务里持任务行锁重读，并让结算先锁任务行来排序，属于 4c（ADR-036 第 6 条），作为已知边界写明 |
| R2-02 | 中 | 结算已提交、提交的回执丢失时出口抛数据库异常，处理器不接，worker 记 `handler_error`，最后一次领取写成失败 | 成立 | 出口抛出其他异常时重读这个任务的运行：有确定结果就按它收尾；没有且不是最后一次领取照旧抛出；最后一次领取返回 `Drop`，留给回收器 |
| R2-03 | 中 | 等待之后重读角色期间心跳报告丢租约，处理器照样调用出口；续租已提交、只是回执迟到时出口的租约核对能通过，可能发出一次计费请求 | 成立（数据库里的租约核对仍是围栏，但 worker 的约定是看到 `lost` 就尽早停下） | 每次读完角色检查 `lost`，已置位就 `Drop("lease_lost")` |

修复在 `3ee3197`。变异（`spec6.json`，6 个，在 `3ee3197` 上跑）全部被抓到：结束之前不重读、重读不认 `ok`、重读不把重试改成失败、异常时不重读、最后一次领取的异常照样抛出、读完角色不看 `lost`。日志 `batch6/mutants.log`（SHA-256 `8bfc301a71166811e47bb20d8aec4c6c4fb69357962525f1d7ddfb997abbadf1`）。`tests/security/test_probe_worker.py` 48 个通过；ruff 与 mypy 退出码 0。

4b-1 合并（#71）后，本分支合并了 main（`c06e467`），从第 3 轮起审核基线是 `53ecd95`，差异不变。

收敛：第 1 轮 4 个（两次相同），第 2 轮 3 个，在减少。

## 第 3 轮

审核 `53ecd95..c06e467`，合同 `contract-3.txt`。结果 `reports/runtime/codex-review-20261205T025804Z-r3.MpfAqC/review.json`（SHA-256 `32e900638cff3869b486adbdb5dfdbebf0009d815d9c67caa6b2c2a6932e96c0`）：1 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | 运行已以 `ok` 提交、处理器返回成功，最后一次领取的 `jobs.complete()` 遇到瞬时错误时，worker 的通用回退 `jobs.fail(handler_error)` 把任务写成失败 | 成立 | `worker.Handler` 增加 `keeps_outcome`（默认关，其他任务类型不变）：任务自己的记录保存着处理器的结论时，写回抛出异常就再写回一次同一结果，仍抛出就不写，任务留给租约与回收器，从不记成 `handler_error`。探测处理器打开它。两次都失败的最后一次领取，4c 之前由现有回收器记 `lease_expired`，作为已知边界写明 |
| R3-02 | 中 | 读条目角色在异常恢复范围之外：数据库异常直接成为 `handler_error`，绕过已有的探测结果 | 成立 | 读角色移进尝试的异常恢复范围，出错时同样先重读运行；读完角色仍先查 `lost` |
| R3-03 | 中 | `probe_failed` 的失败与等待到上限的重试不重读运行：出口判定之后、处理器收尾之前提交的 `ok` 看不到 | 成立 | 两者都经过 `_unless_settled`；最后一次领取等待到上限仍直接 `Drop`。最后一次领取抛出的任何异常（包括重读本身失败）统一转为 `Drop("handler_error")` |

收敛：第 2 轮 3 个，第 3 轮 3 个，第一次没有减少。

修复在 `e755906`。变异（`spec7.json`，7 个，在 `e755906` 上跑 `tests/security/test_probe_worker.py`）全部被抓到，每个都由针对它的新用例抓到：探测处理器不打开 `keeps_outcome`、不再写回一次、第二次失败记 `handler_error`、读角色在恢复范围之外、`probe_failed` 不重读、等待到上限不重读、最后一次领取的异常照样抛出。日志 `batch7/mutants.log`（SHA-256 `c12d35c49ea5c7ec7b73c26025584ec720879f95964a6531dc9e3b48a577bcc9`）。`tests/security/test_probe_worker.py` 53 个通过；ruff 与 mypy（`backend`）退出码 0。
审核之前那条回归命令（与第 1 轮相同）在 `e755906` 上退出码 0，1546 个通过（日志 `reports/runtime/t029-4b2-mutants/regress-r3.log`，SHA-256 `f27fd9da06efc65dca171037db3ee13c76f99eea68184d837840e510f21742c1`）。

## 第 4 轮

审核 `53ecd95..e755906`，合同 `contract-4.txt`。结果 `reports/runtime/codex-review-20261205T031540Z-r4.eamRkQ/review.json`（SHA-256 `2fbb363662acb201fef721ce00354f89ef5fe04ee5a8602eb01d6ca786336cdf`）：2 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 高 | 最后一次领取收到 503 时，同一任务仍在宽限期内的旧运行可能随后取得 `ok`，处理器却已按重试把任务写成失败；原有用例把这个提前失败写成了预期 | 成立 | 最后一次领取要以重试收尾时，用出口自己的 `PROBE_RUNS` 重读运行；仍有在途的就在同一次领取里等它（不发送），按它的结果收尾，到上限仍在途就留给回收器。删去那条用例参数，新用例先断言任务仍是 `running` |
| R4-02 | 高 | 探测的连接发现数据库角色不安全时，通用异常分支接着重读运行，最后一次领取转成 `Drop`，worker 不设致命标志 | 成立 | `RuntimeRoleError` 在通用异常处理之前直接抛出，由 worker 的致命路径接手 |
| R4-03 | 中 | 出口判定期间心跳置位 `lost`，处理器仍把这次尝试的 `none` 交给写回 | 不成立 | `lost` 是本地的“尽早停下”提示，围栏是写回在任务行锁下按数据库时间核对的租约；这次尝试确实已发送，数据库租约有效时写回它的真实结果就是 ADR 说的“持有租约的 worker 决定终态”，租约已失去时写回什么也不改。R1-02 的 `Drop` 针对的是关于租约或等待本身的结论。最后一次领取有在途运行时，R4-01 的等待在 `lost` 置位时立即 `Drop` |

收敛：第 2、3、4 轮报出的高、中级意见都是 3 个（按审核报出的数目计，含核实后不成立的 R4-03），连续两轮没有减少，按规则停审，对第 4 轮之后的修复做收口复核。

修复在 `6767e81`。变异（`spec8.json`，5 个，在 `6767e81` 上跑 `tests/security/test_probe_worker.py`）全部被抓到：最后一次领取不等在途的运行、到上限照样结束任务、在途的运行结束后仍等到上限、角色不安全时接着重读、最后一次领取把角色不安全转成 `Drop`。日志 `batch8/mutants.log`（SHA-256 `f80775df415dab4399a5acfb4b1f414d04c8f44be3514bb2c28be0ef0cbaf463`）。`tests/security/test_probe_worker.py` 57 个通过；ruff 与 mypy（`backend`）退出码 0。
回归命令在 `6767e81` 上退出码 0，1550 个通过（日志 `reports/runtime/t029-4b2-mutants/regress-r4.log`，SHA-256 `06d6e0bf2ad8f46313fbf4929041f76b78c4844f2bd9ba08e2d1a3feefc6c4df`）。

## 收口复核

审核 `e755906..6767e81`（第 4 轮之后的修复），合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261205T032804Z-rclosing.E8e1gc/review.json`（SHA-256 `fd1acd4e5144f51da2795bfe18a515e49cbe0d24a6da9bf6bb62e8495147218d`）：0 高 1 中，1 条后续意见。R4-01 的等待与 R4-02 的异常传递判为符合要求。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-C01 | 中 | 等待上限的用例分不出提前 `Drop` 与到期 `Drop`：只在第 1 秒看一次状态，`Drop` 也保留 `running`；计时线程在 503 返回之前启动，固定休眠保证不了观察发生在进入等待之后 | 成立 | 两条用例改写：包住处理器对运行的重读，旧运行只在处理器第一次看到它在途之后才结束（那时任务仍是 `running`）；到上限的用例用测试控制的时钟，断言恰好重读 5 次、最后一次在 `WAIT_BOUND`，然后 `Drop`、不再发送 |

后续意见：出口最后一跳抛出 `RuntimeRoleError` 之后 `_finish` 又抛普通数据库异常时，处理器收到的是后一个，worker 可能漏设致命标志（本子片范围之外的既有路径）。记入后续事项。

修复在 `00fca46`（只改用例）。

按本仓库收口复核不通过后的规则（`reports/evidence/T018/review.md`）：只对修复差异复核，直到通过；连续两次复核不减少或用满 5 次，就把有争议的行为写成 ADR 或已知边界。

修复只改用例。变异（`spec9.json`，5 个，在 `00fca46` 上只跑改写后的两条用例）全部被抓到，包括原来的用例抓不到的“等待提前结束”（上限提前 60 秒）与“读一次就 `Drop`”：日志 `batch9/mutants.log`（SHA-256 `b3cf245da9b12779434dc38f637f21aa9de184b90715225cf8b949df889fc183`）。`tests/security/test_probe_worker.py` 在 `00fca46` 上 57 个通过（日志 `reports/runtime/t029-4b2-mutants/probe-c01.log`，SHA-256 `1a54f98e9584b5ecf1a902c0fecccd566bdbce55718d7a106448951ae3085ff3`）。

## 收口复核之后的第 1 次复核：通过

审核 `6767e81..00fca46`，合同 `contract-recheck1.txt`。结果 `reports/runtime/codex-review-20261205T033658Z-rclosing.wuvH9E/review.json`（SHA-256 `882faadde146cc8d1a0f8f2a350750b10886474fc2dc529aa478af0c03069126`）：**通过**，没有高、中、低级问题，没有后续意见。审核者确认改写后的用例能区分旧运行结算后的第二次读取、提前 `Drop`、超过 `WAIT_BOUND` 后继续读取与重复发送。

审核在收口复核之后的第 1 次复核通过。高、中级意见：4（两次相同）、3、3、3，收口复核 1，复核 0。

复核通过之后只有一处低级修改（`00fd0de`，只改用例的类型标注）：门禁的 mypy 按项目配置也检查用例，`tests/security/test_probe_worker.py` 里两个列表补上类型，`set_context` 改从 `app.db` 取（`app.ai.probe` 不导出它）。`uv run --frozen mypy` 检查 94 个文件没有问题，ruff 通过，这个文件 57 个通过。
