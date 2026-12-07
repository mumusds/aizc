# T029 第 4 片（第 3 子片第 1 部分，4c-1）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本部分改探测尝试的最后一跳与结算的取锁）审核 `9c92be3...HEAD`（4b-2 合并后的 main）。审核合同在 `reports/runtime/t029-4c1-mutants/contract-<轮>.txt`，含拆分、取锁顺序、本部分的取舍、T029 的验收与 ADR-036 第 6 条从“每次尝试发什么”到“写回”的原文。

本部分的改动（ADR-036 第 6 条“写出之前再核对一次”）：
- `backend/app/ai/egress.py` 的最后一跳（`_decided_again`）：探测尝试在设置行之后取任务行 `FOR SHARE`，持有到请求写完；按数据库当前时间核对租约，读任务的运行：其他运行已有确定结果就不发送，本次运行记 `probe_settled`（`none`，结算 0），向处理器抛出 `ProbeSettled`；条目指纹不同是 `provider_changed`，先于其他一切拒绝原因；remote 条目按任务各次运行的 `COALESCE(actual_cost, reserved_cost)` 重算授权余额，放不下是 `max_cost_exhausted`。
- 同文件的结算（`_finish`）：探测的运行在设置行之后、写 `ai_runs` 之前取任务行 `FOR NO KEY UPDATE`，所以等正在写出的最后一跳。
- 新用例在 `tests/security/test_egress_probe.py` 与 `tests/security/test_probe_worker.py` 末尾。

审核之前（`20710eb`）：变异 `spec1.json`（9 个）全部被抓到（`batch1/mutants.log`，SHA-256 `39fd7d18aa3f8c81aac564f32be0045bd32bb25486ecbc66aa7f3916b590feb6`）；回归命令（`tests/unit tests/contract`、`tests/integration/test_jobs.py`、`test_worker.py` 与 `tests/security` 下的出口、设置、探测各文件，`-W error`）退出码 0，1563 个通过（`regress-r0.log`，SHA-256 `cfa6e089274e5124360aa1b4fec31ee3272c97d94222a33cf7d2297b1b2ca502`）。

## 第 1 轮

审核 `9c92be3..20710eb`，合同 `contract-1.txt`。按规定跑两次：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261205T050641Z-r1.djJ9p5/review.json` | `d18af774d15967205f2242802fb698d3f7611def79d5e9a1e9b517fa556c35a0` | 2 高 2 中 |
| B | `reports/runtime/codex-review-20261205T050644Z-r1.2UaGG0/review.json` | `c3ab567cf72564036db9b875c4de1d4df94737522cb6325bcc244760e7148337` | 2 高 1 中，1 条后续意见 |

A 的 4 个里 3 个 B 也报了；A 的第 2 个（连接之前的拒绝绕过指纹核对）B 写成了后续意见。按问题算 A 4 个、B 4 个、重合 4 个，捕获—再捕获估计总数 4，没看到的大约没有。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 最后一跳取任务行后立刻核对租约，之后还要等 instance_settings、workspaces、资源行等锁；等待期间租约过期，旧 worker 仍会写出计费请求 | 成立 | 取齐所有锁之后，再用一条单独的语句按数据库当前时间核对一次租约（`_lease_held`）。新用例：最后一跳持任务行、等 workspaces 行期间把数据库时钟移过租约，放行后 `lease_lost`、不发送、结算 0 |
| R1-02 | 高 | 正式适配器在进入最后一次判定之前就可能拒绝（`address_not_allowed`）或连不上；这时不做指纹核对，条目已换成另一个版本也记成关于条目的明确失败或重试，与“指纹不符不论发生在哪一步都是 `provider_changed`”不符 | 成立 | 探测尝试在进入最后一次判定之前结束、什么都没写出时，`send` 仍在 5 秒内把最后一次判定的检查做一遍（`_decided_after_all`），查到的拒绝优先于原来的原因；检查通过或到时，原来的原因不变。新用例经 worker：host 条目在禁止的地址或没有监听的端口，预留之后换模型，任务 `provider_changed` 失败、运行 `none`、不重试；不换模型时分别是 `address_not_allowed` 失败与 `connection_failed` 重试 |
| R1-03 | 中 | 其他运行的确定结果、租约失去、指纹不符都在取齐所有锁之后才判定；后面无关的锁被占到期限时记成 `timed_out`，盖掉已经能确定的结论 | 成立 | 任务行取得后立刻核对租约与其他运行的结果（`_job_held`），条目行取得后立刻核对条目存在与指纹，都先于等待后面的锁。新用例：workspaces 行一直被占、调用期限 3 秒，三种情形分别得到 `ProbeSettled(probe_ok)`、`provider_changed`、`lease_lost`，不是 `timed_out` |
| R1-04 | 中 | 结算用例只读运行的状态：结算若先改 `ai_runs` 再等任务行，未提交的更新对旁观者不可见，用例照样通过 | 成立 | 结算等任务行期间，用 `FOR NO KEY UPDATE NOWAIT` 锁本次的运行行：能锁到才说明结算没有先改它 |

修复在 `e7c0edd`。变异（`spec2.json`，7 个，在 `e7c0edd` 上跑）：最后不再核对租约、指纹放到最后才核对、任务行与租约和其他运行的结果放到最后才核对、出口拒绝后不补做检查、没连上后不补做检查、结算先写运行再等任务行，6 个被抓到；“补做的检查到时也算拒绝”没被抓到（`batch2/mutants.log`，SHA-256 `e768f0c18d87688c56d7675d7ed17677f4cb5d2ea5f32bd831f14183d951905a`）。`903d14a` 补了一条用例：设置行被占 2 秒、补做检查的时限改为 0.5 秒，任务仍以 `address_not_allowed` 失败；这个变异随即被抓到（`spec3.json`，`batch3/mutants.log`，SHA-256 `b215a355020242293390c977b3c5866192dcd205cb332b61e44f3a0287500baa`）。`tests/security/test_egress_probe.py`、`test_probe_worker.py`、`test_egress.py`、`test_egress_settlement.py` 与 `test_egress_budget.py` 在 `e7c0edd` 上 437 个通过；ruff 与 mypy 退出码 0。
审核之前那条回归命令在 `903d14a` 上退出码 0，1570 个通过（`regress-r1.log`，SHA-256 `98407c645c324f07efbe1f7281d993a23017e180f0ef10cad14aaa17a4ee7df9`）。

## 第 2 轮

审核 `9c92be3..903d14a`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261205T052443Z-r2.xC5td9/review.json`（SHA-256 `dbd01134c371525c97b3191da5a1534fca28cff032ba8eba1ca76312aa68c471`）：2 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | 补做检查走完整的最后一次判定，会调用 `_credentials` 解开条目的密钥，违反 ADR-036 第 1 条“只在写出之前解密”；还会用 `_url` 的结果改写原来的拒绝（畸形地址的 `bad_url` 变成 `insecure_transport`） | 成立 | 补做检查只做探测自己的检查（新的 `_probe_checks`：任务行、租约、其他运行的确定结果、条目行、再核对租约、条目存在、指纹），在单独的事务里、5 秒之内；不读密钥，不核对地址、策略与预算。最后一次判定的前半段也用它。R1-02 的用例记下 `_credentials` 的调用，断言补做检查时为零 |
| R2-02 | 高 | 补做检查抛出超时以外的数据库异常时直接离开 `send`，运行停在预留状态，不结算；授权只够一次时下一次领取要等这笔预留过了宽限期 | 成立 | 补做检查抛出异常时，先按原来的结束方式记下运行（拒绝：failed、结算 0；没连上：与原来相同），再把异常交给处理器。用例经 worker：`_probe_checks` 抛 `OperationalError`，禁止的地址 → 运行 failed、任务 `address_not_allowed` 失败；没有监听 → 运行 none、按处理器异常重试 |
| R2-03 | 中 | 取得任务行、核对租约之后，等条目行的期间租约可能过期；条目随后被改或删，运行记成 `provider_changed` 或 `entry_not_found`，而应是 `lease_lost` | 成立 | `_probe_checks` 取得条目行之后、给出条目的拒绝之前，再核对一次租约。用例：最后一跳等条目行（另一个事务在改模型或删条目）期间把数据库时钟移过租约，提交后 `lease_lost` |
| R2-04 | 中 | 补做检查到时的用例里条目一直没变：忽略 0.5 秒时限、等满 2 秒再检查，结果也一样 | 成立 | 改为另一个事务给条目换模型并持行 2 秒：按时退出是 `address_not_allowed`，等过时限会看到 `provider_changed`，把到时当成拒绝会是 `timed_out` 重试 |

`pg_stat_activity` 只保留语句的前 1024 字节，最后一跳读条目的语句较长，用例里“等哪一行”的匹配因此改为“有会话在等持锁者”：每个用例的持锁者只锁一行。

修复在 `b01a823`。变异（`spec4.json`，7 个，在 `b01a823` 上跑）全部被抓到：等条目锁之后不再核对租约、补做检查解开密钥、补做检查出错时不先记下运行、补做检查不设时限、补做检查把锁等待到时当拒绝、模型明确回绝（http_status）记成 unknown（`send` 的这段重写过）、最后不再核对租约。日志 `batch4/mutants.log`（SHA-256 `de7ae85de4a55d1ffdc7ac3c1adb54c9e69968414e9b08f646dac5998b8d96e7`）。`tests/security/test_egress_probe.py` 与 `test_probe_worker.py` 176 个通过；ruff 与 mypy 退出码 0。
审核之前那条回归命令在 `b01a823` 上退出码 0，1574 个通过（`regress-r2.log`，SHA-256 `a553ad797bae614b6f8aff3500f91fdf05bfb626808bb462eb5a2876e45b54af`）。

收敛：第 1 轮 4 个，第 2 轮 4 个（没有减少，第一次）。

## 第 3 轮

审核 `9c92be3..b01a823`，合同 `contract-3.txt`。结果 `reports/runtime/codex-review-20261205T054137Z-r3.oDUJWo/review.json`（SHA-256 `0d453b56a6cb1a21f0764697f3bf1aa21ad7b727dfc5074e2b1b2246de7b7c7b`）：1 高 2 中，1 条后续意见。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | 补做检查发现数据库角色不安全（`RuntimeRoleError`）时先记下运行；这次写入若又因断连失败，交给 worker 的是第二个异常，致命错误只留在异常链里，worker 不会停下 | 成立 | 角色不安全时不再写，原样抛出，worker 停下；任务与运行留给租约。用例经 worker：`_probe_checks` 抛 `RuntimeRoleError`，`_Fatal.found` 置位，任务仍 `running`，运行仍是预留时的 `running` |
| R3-02 | 中 | 补做检查的最后一步（指纹）在语句之后用 Python 算，可能在 5 秒期限之后才得出 `provider_changed`，仍被采用，把可重试的 `connection_failed` 改成终态失败 | 成立 | 期限之后得出的拒绝不算，原来的原因不变。用例：指纹计算拖到 0.6 秒、期限 0.5 秒，任务仍按 `connection_failed` 重试 |
| R3-03 | 中 | 迟到超收与确定结果的用例在预留之后插入新运行；真实的重试里旧运行早已存在，迟到的是同一行的更新。只统计预留之后新建运行的实现也能通过 | 成立 | 两组用例改为 `send` 之前记下一条在途的旧运行（按上限预留），在预留之后按 id 更新同一行 |

后续意见：正常最后一跳的通用异常处理（`except BaseException` 先 `_finish` 再抛）在 `_finish` 又失败时同样可能盖住 `RuntimeRoleError`。这是基线已有的路径，已记在 `review-4b2.md` 的后续事项里，随 4c-2 的任务终态收尾一起处理。

修复在 `48dc41e`。变异（`spec5.json`，3 个，在 `48dc41e` 上跑）全部被抓到：角色不安全时先记下运行、期限之后的拒绝照样采用、授权余额只算预留不算迟到的实际费用。日志 `batch5/mutants.log`（SHA-256 `83e146c53852a443d6a57a85e2ce228f4b6df1a35ec9c67db5441623d6e15b43`）。`tests/security/test_egress_probe.py` 与 `test_probe_worker.py` 178 个通过；ruff 与 mypy 退出码 0。

收敛：4、4、3，在减少。
审核之前那条回归命令在 `48dc41e` 上退出码 0，1576 个通过（`regress-r3.log`，SHA-256 `0a669e65a22e0d9bdb24160225ad92b614c4f6167a81743d8a0cbcf1cd87a54d`）。

## 第 4 轮

审核 `9c92be3..48dc41e`，合同 `contract-4.txt`。结果 `reports/runtime/codex-review-20261205T055252Z-r4.OXO7hk/review.json`（SHA-256 `c3b9d7e91e7010484d54ee6c1f9fca5bad049a3003e04551719600cc33e0ebc1`）：1 高 2 中，1 条后续意见。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 高 | 最后一次租约核对只得到语句执行时的布尔值；之后的预算判定、`_credentials` 都在写出之前，租约可能在这期间到期，旧 worker 仍开始一次可能计费的请求 | 部分成立：任务行在写完之前一直 `FOR SHARE` 持有，其他 worker 接管不了，不会重复发送；但“租约没有过期”应当一直保持到开始写出 | 那次核对改为给出租约还剩的秒数（`PROBE_LEASE_LEFT`），以发出语句之前的本进程单调时钟加上它，得到本进程时钟上的租约终点；取得请求头之后、交给写出之前已到终点就 `lease_lost`。用例：数据库时钟移到租约只剩 1 秒，取得请求头拖 1.5 秒 → `lease_lost`、不发送、结算 0；不拖 → 发送 |
| R4-02 | 中 | 补做检查在退出事务、归还连接之后才读时钟；归还拖过期限时，期限内已查到的 `lease_lost` 被丢掉，旧尝试记成条目的确定失败 | 成立 | 在事务里查到拒绝的那一刻判定是否在期限内。用例：查到 `lease_lost` 后让事务结束拖 0.6 秒（期限 0.5 秒），运行仍记 `lease_lost`（`none`） |
| R4-03 | 中 | R3-02 之后，补做检查到时的用例即使等锁到释放，迟到的结果也被丢掉，断言照样通过，验证不了 0.5 秒的等锁上限 | 成立 | 持条目行直到尝试结束（最多 10 秒），断言尝试在几秒内结束、行仍被持有 |

后续意见：正常最后一跳取连接时抛出 `RuntimeRoleError`，`send` 的通用异常分支仍先 `_finish`，与第 3 轮的后续意见是同一条基线路径，随 4c-2 处理。

修复在 `35ee9ff`。变异（`spec6.json`，3 个，在 `35ee9ff` 上跑）全部被抓到：租约过了终点仍写出、归还连接之后才判定是否在期限内、补做检查不设时限。日志 `batch6/mutants.log`（SHA-256 `cefbd3e429c338c42513ac89141247ebf8054bbf026b62d2a7a7d2f07c2f693a`）。`tests/security/test_egress_probe.py` 与 `test_probe_worker.py` 181 个通过；ruff 与 mypy 退出码 0。

收敛：4、4、3、3。第 4 轮没有比第 3 轮少，但第 3 轮比第 2 轮少，还不满足“连续两轮不减少”。
审核之前那条回归命令在 `35ee9ff` 上退出码 0，1579 个通过（`regress-r4.log`，SHA-256 `979951f6753dccb5858bcfe384c39d9c8a13e2052324ff0da928b04d24f888db`）。

## 第 5 轮

审核 `9c92be3..35ee9ff`，合同 `contract-5.txt`。结果 `reports/runtime/codex-review-20261205T060338Z-r5.jsGSb3/review.json`（SHA-256 `5e965968e6ced94aba97d7f7b137301d483cf55b4234914aa90ac388921ff12c`）：1 高 2 中，1 条后续意见。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01 | 高 | 租约终点只核对到交出请求头；正式适配器之后还要复制、校验、合并请求头才开始写，期间越过租约终点仍会写出 | 成立（窗口只有几条进程内语句，任务行仍被持有） | `_decided_again` 同时给出 `ready()`；写出方在锁里、紧挨开始写出之前调用：`outbound.post_json` 新增可选参数 `ready`，在核对完请求头与期限之后、`writing = True` 之前调用；替身的 `_fake_hop` 在交给替身之前调用。用例：正式适配器连本机记录端点，租约只剩 1 秒，复制请求头拖 1.5 秒 → `lease_lost`、端点收到零次；不拖 → 写出 |
| R5-02 | 中 | 读取密钥期间租约到期，随后 `_credentials` 抛 `key_unreadable`，旧尝试记下 `failed` 并标记条目，接手的 worker 据此判任务失败 | 成立 | 最后那次租约核对之后得到的拒绝，若本进程时钟已到租约终点，改为 `lease_lost`。用例：租约只剩 1 秒，取得密钥拖 1.5 秒后解不开 → `lease_lost`（`none`） |
| R5-03 | 中 | worker 层面的用例在预留之后插入新运行，只断言任务成功与零发送：最后一跳抛普通异常、处理器经异常路径读到 `ok` 也能通过 | 成立 | 改为更新在途的旧运行，并断言本次运行 `failed`、`probe_settled`、`none`、结算 0 |

后续意见：与第 3、4 轮相同的基线路径（`RuntimeRoleError` 之后 `_finish` 再失败），随 4c-2 处理。

修复在 `9b2f200`。变异（`spec7.json`，5 个，在 `9b2f200` 上跑）全部被抓到：正式适配器不调用 `ready()`、`ready()` 放在复制请求头之前、替身不调用 `ready()`、租约到期后的拒绝不改为 `lease_lost`、最后一跳把确定结果当普通异常抛出。日志 `batch7/mutants.log`（SHA-256 `c2f79a594c65de8ab1f24d2e9adcb5438bbf4762f0d593b2e659bcc83350af32`）；最后一个变异单跑 R5-03 的用例也被抓到（`spec7b.json`，`batch7b/mutants.log`，SHA-256 `014f820f5fb2ddfb8ed33e12d9d347a7c20d1e138912c6dc526a11c6a35bb68a`）。`tests/security/test_egress_probe.py` 与 `test_probe_worker.py` 184 个通过；ruff 与 mypy 退出码 0。

收敛：4、4、3、3、3，连续两轮没有减少（第 5 轮 ≥ 第 4 轮 ≥ 第 3 轮），按规定停审，对第 5 轮的修复差异做收口复核。

## 收口复核

审核 `35ee9ff..9b2f200`（只审第 5 轮的修复），合同 `contract-closing.txt`（含明写的已知边界：`ready()` 与开始写出之间只剩 `writing = True`；写出开始之后租约到期由“任务行持有到请求写完”排序）。

结果 `reports/runtime/codex-review-20261205T061536Z-rclosing.RSPzvE/review.json`（SHA-256 `f735f7e766e7c3eaaface564413000f37cd7cd08dc3a7ec372ef551d2c773bb5`）：0 高 2 中，R5-02、R5-03 的修复没有新问题。不通过。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 中 | 取得请求头期间租约与调用期限都过了：判定直接交出请求头，写出方先核对自己的期限，记成 `timed_out` 而不是 `lease_lost`，处理器进入重试判定 | 成立 | 记下租约终点后、交出请求头之前先调用一次 `ready()`，写出方仍在写出之前再调用。用例：租约只剩 1 秒、调用期限 2 秒，取得请求头拖 2.5 秒 → `lease_lost` |
| C-02 | 中 | 替身路径在调用线程里 `ready()`，之后 `_by_deadline` 才起线程让替身接收；线程晚调度时租约可能已过，仍会接收 | 成立 | `ready()` 移到交给 `_by_deadline` 的接收函数里，紧挨 `fake.receive`。用例：接收线程晚 1.5 秒才开始 → `lease_lost`、替身零调用 |

修复在 `19ec038`。变异（`spec8.json`，2 个，在 `19ec038` 上跑）全部被抓到：交出请求头之前不看租约、替身在调用线程里看租约。日志 `batch8/mutants.log`（SHA-256 `3a87ece01a3eb3531bb0a9245a57c1ced9909ea6146c1865b2255fa7198e141c`）。`tests/security/test_egress_probe.py` 与 `test_probe_worker.py` 186 个通过；ruff 与 mypy 退出码 0。回归命令（加上 `tests/security/test_outbound.py`）在 `9b2f200` 上退出码 0，1670 个通过（`regress-r5.log`，SHA-256 `536a36c21086364b8c7cba3acaa2a9e6ea375f98f16bbd35e40136a5eace9b53`）。

按收口复核不通过后的规则（`reports/evidence/T018/review.md`），修复之后只复核修复差异，最多 5 次。

## 收口复核之后的第 1 次复核

审核 `9b2f200..19ec038`，合同 `contract-recheck-1.txt`。

结果 `reports/runtime/codex-review-20261205T062444Z-rclosing.swsdm4/review.json`（SHA-256 `30f643c0dd1b4054c729f3c561918a317e41ccae5b6988506b857e397e1cbbd3`）：0 高 2 中，1 条后续意见。C-01 已修复，取锁顺序没变。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1C-01 | 中 | 替身接收线程里 `ready()` 已判出 `lease_lost` 并交回，调用线程恢复时已过调用期限，`_by_deadline` 先报 `timed_out`，盖住它 | 成立，后果只是运行里的错误码 | 写为已知边界（见下），不改代码 |
| R1C-02 | 中 | C-02 的用例只看 `fake.calls`（只在 `take` 里追加）：把 `ready()` 挪到 `receive` 之后、`take` 之前，过期的请求已经进了 `receive`，用例照样通过 | 成立 | 改用记录 `receive` 是否进入的替身（`Receiving`），断言没有进入 |

后续意见（与 R1C-01 同类）：正式适配器复制请求头期间租约与期限都到时，先核对期限，记 `timed_out`。

已知边界（写进复核合同 `contract-recheck-2.txt` 与 README）：租约与调用期限在写出之前都已到时，这次尝试可能记成 `timed_out` 而不是 `lease_lost`（各层的期限核对，有的排在 `ready()` 之前或会盖住它）。后果只有运行里的错误码不同：两者都是 `probe_outcome` `none`、什么都没写出、结算 0；`PROBE_RUNS` 只看 `probe_outcome` 与费用，不影响之后任何尝试的判定。处理器对 `timed_out` 返回 `Retry` 而不是 `Drop`，但 `jobs` 的写回按数据库时间核对租约（`lease_expires_at > clock_timestamp()`），租约在数据库上已过期就写不进去，任务不变，与 `Drop` 一样（ADR-036 第 6 条“`lease_lost`（不改任务）”的可观察结果成立）；本进程的租约终点比数据库上的早一个往返，在这段差里数据库上的租约仍有效，写回成功，那正是一次超时的尝试该有的结果。

修复在 `8420662`。变异（`spec9.json`，1 个，在 `8420662` 上跑）被抓到：`ready()` 挪到替身 `receive` 之后、`take` 之前。日志 `batch9/mutants.log`（SHA-256 `9ba3c36bd2bebea7d528bed68b69471bff02d437244fcb9b77e922fbf7014855`）。回归命令在 `19ec038` 上退出码 0，1672 个通过（`regress-c1.log`，SHA-256 `de078d84d580c0effe5e342e9a0e3f10a9c843b2dcf1cbfaf715786537ad1581`）。

## 收口复核之后的第 2 次复核

审核 `19ec038..8420662`，合同 `contract-recheck-2.txt`。结果 `reports/runtime/codex-review-20261205T063137Z-rclosing.zB5Qmm/review.json`（SHA-256 `077556783f10d710ffb4ced3374eabe94d30f49e59e5036aec7b24cda1cd9aed`）：**通过**，没有高、中、低级问题。

后续意见：C-02 的用例没有断言延迟的接收线程确实启动过；若最后一跳在线程启动之前就用完那 1 秒租约，用例也会通过。按低级问题处理：用例记下线程启动的标记并断言（只改用例，在审核通过之后的统一修改提交里）。

## 结论

第 1～5 轮高、中级 4、4、3、3、3，按收敛检查停审；收口复核 2 个中级，修复后第 1 次复核 2 个中级（1 个修复、1 个写为已知边界），第 2 次复核通过。可以合并。
