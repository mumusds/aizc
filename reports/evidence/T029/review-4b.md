# T029 第 4 片（第 2 子片前一半，4b-1）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本子片改出口对带费用授权的探测的判定）审核 `37a819d...HEAD`。`37a819d` 是合并了第 4 片第 1 子片（#69）的 main。审核合同在 `reports/runtime/t029-4b-mutants/contract-<轮>.txt`，含拆分、本子片的取舍、T029 的验收与 ADR-036 第 6 条“每次尝试发送之前的判定”“写出之前再核对一次”的原文。

第 4 片（探测，ADR-036 第 6 条）的拆分：
1. 已合并（#69）：`testAIProvider` 接口与 `ai_probe` 入队，见 review-4a.md；
2. 本子片 4b-1：出口对探测尝试的判定与记录；
3. 4b-2：worker 的 `ai_probe` 处理器（结果、重试、在同一次领取里等待在途运行），替身的输出词元不超过 `max_tokens`；
4. 4c：最后一跳锁任务行（`FOR SHARE`）的核对，结算探测运行先锁任务行，租约回收的收尾，`capabilities.probe` 写回与 `AIProvider.healthy`、`last_checked_at`。

本子片的改动：
- 新文件 `backend/app/ai/fingerprint.py`：条目指纹（`AIProvider.version`）从 `ai_settings` 移出，getAISettings、testAIProvider 与出口共用。
- `backend/app/ai/egress.py`：
  - `Call.probe`（任务、租约令牌、确认的 version、`max_cost` 美元、调用时限）；
  - 决定的事务里先锁设置行（remote），再锁任务行（`FOR UPDATE`），另一条语句按 `clock_timestamp()` 核对租约，不通过 `lease_lost`、什么也不记；
  - 读这个任务已有运行的 `probe_outcome`：已有 `ok` 或 `failed` 抛 `ProbeSettled`，什么也不发、不记；这一步在查条目之前（条目删掉以后运行还在）；
  - 条目被删或指纹不符记 `provider_changed`，盖过其他拒绝原因；
  - remote 尝试先核对授权余额（`max_cost` 减各次运行的 `COALESCE(actual_cost, reserved_cost)`），再核对当日预算；余额不够而同一任务有在途运行时 `probe_waits`，什么也不记；
  - 运行记下 `job_id` 与 `probe_outcome`（拒绝时按原因，结束时按状态与结果分类）。
- `backend/app/api/ai_settings.py`、`backend/app/api/ai_probe.py`：改用 `fingerprint`。
- 新用例 `tests/security/test_egress_probe.py`。

审核之前：`tests/security/test_egress_probe.py` 73 个通过；`uv run --frozen python -m pytest tests/unit tests/contract tests/integration/test_jobs.py tests/security/test_ai_policy.py tests/security/test_ai_probe_api.py tests/security/test_ai_settings_api.py tests/security/test_ai_settings_keys.py tests/security/test_egress.py tests/security/test_egress_budget.py tests/security/test_egress_keys.py tests/security/test_egress_probe.py tests/security/test_egress_settlement.py -q` 在 `5127dea` 上退出码 0，1412 个通过（本机虚拟机，Python 3.12.14，PostgreSQL 17 容器 `tv-pg17`；日志 `reports/runtime/t029-4b-mutants/regress-r0.log`，SHA-256 `4ec8780e7d8519835539e1e93fabd5f62f2c0ce5661e0d35d4c5361685f334fc`）；ruff 与 mypy 退出码 0。

变异（`spec1.json`，35 个，在 `43f5833` 上跑）抓到 32 个，没抓到的三个：
- 租约核对不看任务状态：用例里结束的任务同时清了令牌；补“取消而令牌留着”；
- 任何拒绝都等在途运行：补“当日有费用未知的运行（`spend_unknown`）不等”；
- 去掉探测预留里的 `bounded` 检查：remote 的嵌入条目先被策略以 `location_not_allowed` 拒绝，所以改用“生成请求缺 `max_tokens`”。

同时给 `send` 加上核对：探测尝试的调用时限必须等于 `Probe.timeout`。补用例后（`5127dea`）再跑 `spec2.json`（这三个加时限核对，4 个）全部抓到。日志 `reports/runtime/t029-4b-mutants/batch1/mutants.log`（SHA-256 `96e6f9bb93f075d61e43b5c834ba521c792805c7be3a890968d4a4b06de8dd77`）、`batch2/mutants.log`（SHA-256 `2778b75bbe9d3ca4d7a496f238ec69924e47ed3b2a9848a3a94238b77287ac33`）。

## 第 1 轮

审核 `37a819d..5127dea`，合同 `contract-1.txt`。按规定跑两次，求捕获—再捕获估计：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261205T005457Z-r1.a87hgl/review.json` | `d39ff53b090c8b8aafa6fc9b43d9f28aecef1f00592cff12792c4a075dd201ce` | 1 高 3 中 |
| B | `reports/runtime/codex-review-20261205T005500Z-r1.dvPEQu/review.json` | `865c053ca7fc3394f504871793013dbf68055df7e23b4f5fbc74a750eebefb9f` | 1 高 4 中，1 条后续意见 |

两次合起来是 6 个不同的问题。A 报 4 个、B 报 5 个，共同的 3 个（按本次的时限判断旧运行、费用求和溢出、`key_mac` 整段读入），估计总数 4 × 5 ÷ 3 ≈ 6.7，没看到的约 0～1 个。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 接手者用自己的调用时限给同一任务的全部旧运行算宽限期：旧尝试的时限更长时，旧运行还可能成功，接手者已不把它算作在途，授权只够一次时判 `max_cost_exhausted` | 成立 | 每条探测运行在 `result` 里记下自己的调用时限 `call_timeout`，在途按各自的时限加 60 秒判断（没有这个键的按本次的） |
| R1-02（A） | 中 | 确定结果没有记下取得时的数据库时间：ADR-036 第 6 条“写回”要求检查时间是那条运行取得确定结果时的数据库时间、记在运行里，4c 收尾时已无法补算 | 成立 | 运行以 `ok` 或 `failed` 结束（结算，或预留时就被拒）时，同一条 SQL 把 `statement_timestamp()` 写进 `result.checked_at`；`none` 不写 |
| R1-03 | 中 | `PROBE_RUNS` 直接对费用求和：两条各结算 `9e131071` 的运行求和溢出，整条查询报错，已有的 `ok` 也读不到 | 成立 | 与 `TODAY` 一样，求和前每笔截到 2 美元（大于任何探测可授权的 1 美元），不改运行里的金额 |
| R1-04 | 中 | `READ_DECISION` 对每次调用读指纹字段，其中 `capabilities->>'key_mac'` 不限长度：绕过接口写入的超长值在首次判定就整段读进 worker | 成立（价格的 JSON 文本同理） | `fingerprint.stored` 的三个字段都有上限：256 个字符以内照原样，更长的由数据库算 SHA-256，以 `sha256:` 开头。合法条目的指纹不变，getAISettings、testAIProvider 与出口同一规则 |
| R1-05（B） | 中 | 探测请求自身的 `bad_payload` 被记为 `failed`：条目与工作区都没变，同一任务之后合规的尝试也被 `ProbeSettled` 判失败 | 成立 | `bad_payload` 归 `none`（是请求的问题，不是条目的）；用例接着发合规的尝试，照常发出 |
| R1-06（B） | 中 | 正常预留的运行只在结束时才写 `probe_outcome`，worker 在结算前退出时这条运行一直没有这个键；ADR 要求每条探测运行都记下 | 成立 | 预留时就写 `probe_outcome: none`，结算时覆盖 |

后续意见（B）：`probe.py` 的说明把指纹函数写作 `ai_settings.version`，已改为 `app.ai.fingerprint.version`。

修复在 `bfe9991` 与 `b6a1278`。`tests/security/test_egress_probe.py` 80 个通过；审核之前那条回归命令在 `5127dea` 加上随后提交为 `bfe9991` 的改动上退出码 0，1419 个通过（日志 `reports/runtime/t029-4b-mutants/regress-r1.log`，SHA-256 `dc33824735d8fde5b343d5ef7692071c255559a9f8f8f20095503780660ad495`）；ruff 与 mypy 退出码 0。

变异（`spec3.json`，12 个，在 `bfe9991` 上跑）抓到 11 个，没抓到的是“结算为 `none` 也记 `checked_at`”：没写出的用例只查了结果。补上断言（`b6a1278`）后再跑（`spec4.json`）被抓到。日志 `batch3/mutants.log`（SHA-256 `5312d34c6c74cec3f5f3e48e7b0c0d1e804284c5e38574cd6eb05e91ebf5b557`）、`batch4/mutants.log`（SHA-256 `795cefc04f1b386f17f34d7f35c60b68d46c78db9eb7627d24086f30e034bbfa`）。

## 第 2 轮

审核 `37a819d..b6a1278`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261205T010826Z-r2.sV8are/review.json`（SHA-256 `2970b2eaa66c02a5b291902e5331163fc89acb2302deded09225b014b7c981c5`）：0 高 3 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 长价格先取摘要、后规范化：库里把 1.5 写成带 300 个零的数字，只改名的保存把它重写成 1.5，指纹就变了，原来的确认报 `provider_changed`（R3-01 的问题又回来了） | 成立 | 价格是 JSON 数字时先在数据库里 `trim_scale(numeric)`，再决定照原样还是取摘要；短的仍经 `_price` 规范化，合法条目的指纹不变。“写法不同、金额相同”的接口用例加上 300 个零的一组 |
| R2-02 | 中 | `PROBE_RUNS` 按工作区与任务汇总，没有含 `job_id` 的索引：持着设置行与任务行时要扫这个工作区的全部运行，`probe_waits` 每次重判还要再扫 | 成立 | 只看任务创建时间（留一小时余量）以后的运行，由 `ai_runs_recent`（工作区、时间）定位。下界在子查询里算好：比较里有不是 leakproof 的函数（时间减间隔）时，行级安全下它不能作索引条件（第一次改动的执行计划里它是 Filter）。用例在 `enable_seqscan` 关闭时看执行计划的 Index Cond 含 `created_at`。按任务的部分索引要改合同，记入后续事项 |
| R2-03 | 中 | 最后一跳持锁的用例只证明探测在等任务行，取锁顺序颠倒（先任务行后设置行）也能通过 | 成立 | 探测等任务行时，另一连接对设置行 `FOR NO KEY UPDATE NOWAIT`，断言 55P03 |

修复在 `5c188e3`。变异（`spec5.json`，5 个，在 `5c188e3` 上跑）全部被抓到：价格不在数据库里规范化、规范化不去末尾的零、不按时间限定、下界在子查询外、先锁任务行再锁设置行。日志 `batch5/mutants.log`（SHA-256 `e57e8465a35cb14c1dfc9edb9f56ff1f999f3b5f7e7d9d3a976b4fba782dbc5b`）。
`tests/security/test_egress_probe.py` 与 `tests/security/test_ai_probe_api.py` 111 个通过；审核之前那条回归命令在 `5c188e3` 上退出码 0，1421 个通过（日志 `regress-r2.log`，SHA-256 `8723f806a84022d25b827ca9bba6d5a81e05cfc8d946532dfef5a40a0869395c`）；ruff 与 mypy 退出码 0。

## 第 3 轮

审核 `37a819d..5c188e3`，合同 `contract-3.txt`。结果 `reports/runtime/codex-review-20261205T012144Z-r3.BMCcpF/review.json`（SHA-256 `d529f163923639456e75691eb9ff773c1123e958737f4eb8f0cd5275c2e979ec`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 第 2 轮加的时间下界：数据库时钟在任务入队后回拨超过一小时，这个任务后来的运行时间早于下界，接手者漏掉它的结果与费用，已成功的会再发一次，结果未知的不再占授权 | 成立（外键只保证任务关联，不保证两个时间的先后） | 撤回时间下界，按工作区与任务完整读取。按任务定位运行的索引走改合同流程：ADR-041（`ai_runs_job ON ai_runs(workspace_id, job_id) WHERE job_id IS NOT NULL`）另开合同 PR，由人合并；在那之前探测的判定按工作区扫描运行，只影响探测本身与它持设置行的时间。新用例：这个任务的运行早于任务两小时，已有 `ok` 时零次发送，结果未知占满授权时 `max_cost_exhausted` |
| R3-02 | 中 | 租约用例在探测等锁以后才改租约：READ COMMITTED 下，等锁方拿到改过的行会重新判断锁定语句的条件，所以把租约条件并进 `SELECT … FOR UPDATE` 的错误实现也能得到 `lease_lost` | 成立 | 先提交一个 1 秒的短租约；持锁连接只 `FOR UPDATE`、不改行；确认探测在等锁时租约仍有效，等数据库时间越过到期点再放锁，断言 `lease_lost`、零条运行 |

修复在 `2085d72`。变异（`spec6.json`，2 个，在 `2085d72` 上跑）全部被抓到：租约条件并进加锁语句、重新按时间限定。日志 `batch6/mutants.log`（SHA-256 `051cdd811c7598be26f600291a6eb0879e381810c792b315fffa7f71ee10560a`）。审核之前那条回归命令在 `2085d72` 上退出码 0，1422 个通过（日志 `regress-r3.log`，SHA-256 `e427c9f8e351c5f96c329e5142c1b1d8d6886cb71501fe2cf3ceddf20282a430`）。

## 第 4 轮

审核 `37a819d..2085d72`，合同 `contract-4.txt`。结果 `reports/runtime/codex-review-20261205T013003Z-r4.JlL4oy/review.json`（SHA-256 `c8419e74d1d3e8d55d83a326f59df7544d8dc3a9b28404b3721214d46602bb31`）：0 高 2 中。高、中级意见与第 3 轮一样多（2 → 2），是第一次没有减少。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | 跨重试的授权用例分不出“累计”与“最大单笔”：溢出用例的两笔各自就超过整个授权，其余用例每个任务至多一笔非零费用，`sum` 改成 `max` 也能通过 | 成立 | 新用例：fake-lost 条目、同一任务、授权 0.29 美元，前两次尝试丢失回复（`unknown`，各预留 0.1045），第三次 `max_cost_exhausted`、预留为零，替身只收到两次请求 |
| R4-02 | 中 | 租约用例先提交 1 秒租约再建连接、启线程，慢一点租约就在探测等锁之前到期，用例误报；等到期的循环没有单调时钟上限 | 成立 | 改用测试时钟：fixture `later` 在独立 schema 里给 `clock_timestamp()` 与 `statement_timestamp()` 加上 `later.shift` 的偏移（`now()` 不动），探测走 `search_path=later,pg_catalog,public` 的引擎。租约用认领时的 90 秒；确认探测阻塞在任务行的 `FOR UPDATE` 上、租约仍有效后，才把探测的时钟推过到期点一分钟，再放开未改动的任务行。断言 `lease_lost`、零条运行，按数据库自己的时钟租约仍有效；所有等待都有单调时钟上限。对照用例把时钟推到到期前一分钟，同一尝试照常发出 |

修复在 `3b4251a`（只改测试）。变异（`spec7.json`，5 个，在 `3b4251a` 上跑）全部被抓到：租约条件并进加锁语句、租约按事务开始时间 `now()` 核对（这两个由改写后的租约用例抓到）、不核对租约时间、已花费取最贵的一笔、已花费取最后一笔（这两个由新的累计用例抓到）。日志 `batch7/mutants.log`（SHA-256 `ee7b2cc4a27299e516eeefcd7090e2d60d25ca596ee1bcd04f4e7b0b4f3d0da2`）。`tests/security/test_egress_probe.py`、`test_ai_probe_api.py` 与 `test_egress_budget.py` 253 个通过；ruff 退出码 0。
审核之前那条回归命令在 `3b4251a` 上退出码 0，1424 个通过（日志 `regress-r4.log`，SHA-256 `ad7d054f642446491e3e4879c33f72058309cec4f66a1d8e5a33337221ed071b`）。

## 第 5 轮

审核 `37a819d..3b4251a`，合同 `contract-5.txt`。结果 `reports/runtime/codex-review-20261205T015643Z-r5.I9qpmJ/review.json`（SHA-256 `a05518f4a3ad11b0e8240e172d251ca538e95d52d6d82decbc085fd53ba6e2bc`）：0 高 3 中。审核确认 R4-01 能识别只计最大单笔的回归，R4-02 在确认探测等在任务行锁上之后才推进时钟。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01 | 中 | 长 `key_mac` 编码成 `sha256:` 加摘要的文本，恰好等于这段文本的短 `key_mac` 原样返回，两者指纹相同 | 成立（只有绕过设置接口写入的数据会这样，但 `_bounded` 正是为它） | `_bounded` 返回 jsonb：256 个字符以内是这段文本的 JSON 字符串（读出来仍是同一个 str，合法条目的指纹不变），更长的是 `{"sha256": 摘要}`（读出来是 dict）。新用例：长 `key_mac` 与拼出它摘要的短 `key_mac` 是两个 version。价格读出来是数字或带引号的 JSON 文本，拼不出这段文本，用例只用 `key_mac` |
| R5-02 | 中 | 授权余额的用例里，有实际费用的运行预留都是 0，分不出“实际费用加预留”与“实际费用，没有就预留” | 成立 | 新参数：预留 0.19、实际 0.005、结果 `none`，授权 0.29：剩 0.285，照常发出；两者相加只剩 0.095，会被拒 |
| R5-03 | 中 | `age=64` 的“宽限期内”离 65 秒的边界只有 1 秒，慢一点就误报 | 成立 | 删去这个参数，另写用例：这次尝试的时限 30 秒，先前的运行不带自己的时限，在途到 90 秒；75 秒等待（只算宽限会判为不在途），105 秒不等待，离两个边界都至少 15 秒。66 秒的“已过宽限”保留：时间只会让它更过期 |

修复在 `ae35982`。变异（`spec8.json`，3 个，在 `ae35982` 上跑）全部被抓到：长值的摘要改回字符串、已花费改成实际费用加预留、在途不按这次尝试的时限。日志 `batch8/mutants.log`（SHA-256 `9f675128821c6013f5469e28ff1641e545b08be0d348d21422cf571f2a7d9533`）；第一个由 R5-01 的新用例单独也能抓到，日志 `batch8b/mutants.log`（SHA-256 `aaf92a44fe20eaadf6a641afe8593baf75bbb71580761f5d1e1f6fe6f4bdec5a`）。`tests/security/test_egress_probe.py`、`test_ai_probe_api.py`、`test_ai_settings_api.py` 与 `test_ai_settings_keys.py` 255 个通过；ruff 与 mypy 退出码 0。

收敛：第 1 轮 6 个（两次合并），第 2 轮 3 个，第 3 轮 2 个，第 4 轮 2 个，第 5 轮 3 个。第 4、5 轮连续两轮没有减少（3 ≥ 2 ≥ 2），按收敛检查停审，对第 5 轮之后的修复做收口复核。
审核之前那条回归命令在 `ae35982` 上退出码 0，1427 个通过（日志 `regress-r5.log`，SHA-256 `d5b9c0208f24d025c17b828569ca8bcb247a0f53db5b9f268d2c296c26de7d71`）。

## 收口复核

审核 `3b4251a..ae35982`，合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261205T020539Z-rclosing.gArEVL/review.json`（SHA-256 `25c57d9bbdd9d77d2f4dd7cfa78374e27cf1b11c3c39a6e4ec4efd1870066b31`）：1 高 0 中，没有通过。R5-02、R5-03 的新用例确认能区分目标错误。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-01-NULL | 高 | 没有密钥或价格时存的值是 SQL NULL，`length(NULL) <= 256` 不成立，落进 ELSE 变成 `{"sha256": null}`：合法的无密钥 remote 条目、无价格 host 条目的 version 变了，升级前的确认提交时 409，已入队的探测在出口被拒 | 成立（R5-01 的修复引入的回归；原有用例两边都用新代码算 version，看不出跨版本的变化） | 只有 `length(value) > 256` 才构造摘要对象，其余是 `to_jsonb(value)`，NULL 仍是 NULL。新用例把四个条目（remote 无密钥、host 无价格、remote 带 `key_mac` 且价格写作 `1.50`、remote 的 input 价格是 JSON null）的 version 固定为 main（`37a819d`）的 getAISettings 算出的值 |

后续意见：getAISettings 的展示字段另行整段读取原始价格。这是基线已有的行为，已记在 README 的“已知边界与后续”（设置接口的 `READ_SETTINGS` 与 `_stored_entries` 仍整段读取）。

修复在 `0a45ab6`。变异（`spec9.json`，2 个，在 `0a45ab6` 上跑，只跑新用例）都被抓到：NULL 也取摘要、价格不规范化。日志 `batch9/mutants.log`（SHA-256 `f9873d20d11fec927d7cb96e86723d1fd9a1215406f335ac1bf632039d26f18b`）。四个相关测试文件 258 个通过；ruff 与 mypy 退出码 0。

按本仓库收口复核不通过后的规则（`reports/evidence/T018/review.md`）：只对修复差异复核，直到通过；连续两次复核不减少或用满 5 次，就把有争议的行为写成 ADR 或已知边界。

## 收口复核之后的第 1 次复核：通过

审核 `3b4251a..0a45ab6`（第 5 轮之后的全部修复），合同 `contract-closing-2.txt`。结果 `reports/runtime/codex-review-20261205T021023Z-rclosing.ECtrTB/review.json`（SHA-256 `034c28020753e7c44b34b5cc3bb4324fde1cbc476b0740e842c9069045513121`）：**通过**，没有高、中、低级问题。审核者按 `37a819d` 的算法独立复算了四个固定的 version，全部一致；新用例能区分实际费用与重复扣除的预留，也能区分缺少自己时限的运行该等待与该过期的两种结果。

后续意见：下次改设置接口时，在 README 的“已知边界与后续”里写明 `READ_SETTINGS` 仍整段读取供展示的原始价格（已补进 README）。

审核在收口复核之后的第 1 次复核通过。高、中级意见：6、3、2、2、3，收口复核 1，复核 0。
