# T029 第 1 片审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本片改出口、结算与用量）审核 `4640824...HEAD`（`4640824` 是把 ADR-036 的分支合进来的提交，ADR-036 自己的合同与最小实现在 PR #48 审过）。审核合同 `reports/runtime/t029-1-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 4、9、10 条与第 5 条结算加锁一项的原文。

本片的改动：新文件 `backend/app/ai/adapter.py`、`backend/app/ai/fake.py`、`tests/security/test_egress_settlement.py`；`backend/app/ai/egress.py`（价格快照、替身、角色输出、结算与用量）、`backend/app/ai/outbound.py`（`host_listed`）；`tests/security/test_egress.py` 与 `test_outbound.py` 跟着改。

## 审核之前的变异

第 1 批 26 个（`8ad915e`，`tests/security/test_egress_settlement.py` 与 `test_the_last_decision_keeps_to_the_call_deadline`），25 个抓到；漏掉的“嵌入不报 completion_tokens 时记 0”补了用例。两个靠 900 秒超时才抓到的（结算总锁设置行、替身跳过最后一跳）给占着设置行的测试加了到时放开的计时器。第 2 批重跑这 3 个（`63fbe55`），都在 30 秒内抓到。`reports/runtime/t029-1-mutants/batch1/mutants.log`，SHA-256 `3695c6f17de5191f3b230dd8eed7f3f8cc1cc14c877c52b43e358465ca5bffdd`；`batch2/mutants.log`，SHA-256 `ec4a176cfac9c55cfeb653a1b425f36885b8f7b43f0d8d826c6846492ab9a4b9`。

## 第 1 轮

- 审核的提交：`4640824...178432c`（effort xhigh）
- 结论：changes_requested；高 3、中 5、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T105604Z-r1.muk3H2/review.json`，SHA-256 `05a3dd6f779a6bc9589656244bfb8cb047ec66dabe4f1b702c5583d989d0d748`

| 编号 | 级别 | 问题 | 核实 | 处理（`6c2c34b`、`26696c2`） |
|---|---|---|---|---|
| R1-01 | 高 | `_cost` 自定了 40 位有效数字与 10^-40 到 10^15 的界限：0.25 后面多写 40 个零就被当成没报，改按价格估算 | 成立：`Decimal('0.25'+'0'*40)` 的指数是 −42，numeric 存得下 | 只要 PostgreSQL 的 numeric 能精确存下（小数点前至多 131072 位、后至多 16383 位，结尾的零先去掉）就用；界限在 tv-pg17 上逐个试过 |
| R1-02 | 高 | 超出 Decimal 范围的指数抛 `InvalidOperation` 没人接，`send` 又在异常处理之外解析，运行停在 `running`；超长整数字面量让整份回复变成 `bad_reply` | 成立：`Decimal('1e9999999999999999999')` 抛 `InvalidOperation`，5000 位的整数让 `json.loads` 抛 `ValueError` | 每个数都读成 Decimal（`parse_int` 与 `parse_float`），装不下的读成“不是数”，只影响它所在的字段；读回复与判断合规包进 try，出错按 `unknown`（`interrupted`）结算再抛出 |
| R1-03 | 高 | 什么都没写出的 remote 运行结算时不锁设置行，不合 ADR-036 第 5 条 | 成立：第 5 条原文“remote 运行的结算会改当日已花。结算之前先锁住这个工作区的 `ai_settings` 行” | 每条 remote 结算都先锁。等锁不设时限：ADR-031 第 3 条时限管的是“两次判定里的每次等锁与每条语句……以及名称解析、建连、写出与读回复”，docs/12 第 4 节“调用的 `timeout` 不含等连接池与写回结果”。时限测试改为在线程里核对最后一跳按时放弃、什么都没写出，结算等到设置行放开；另加最后一跳拒绝与连接失败两例 |
| R1-04 | 中 | 替身在最后一跳的锁放开以后才收请求 | 成立 | 替身在 `with sending(end)` 之内作答；测试用作答时以 `NOWAIT` 锁设置行的替身，确认那时锁不到 |
| R1-05 | 中 | 写成 4.0、1e0 的整数不算词元数与索引 | 成立 | 整数值的 Decimal 都接受，4.5 不算 |
| R1-06 | 中 | 用量的月份在结算拿到锁以后才定，等锁跨月会记到下个月 | 成立 | 月份取运行的 `created_at`（与第 5 条的当日已花按 `created_at` 归日一致）；测试在结算等锁时把运行挪到上个月最后一小时 |
| R1-07 | 中 | `fake-cost-` 只认至多 9 位整数、12 位小数 | 成立 | 位数不限 |
| R1-08 | 中 | 测试查不出价格快照没存下 | 成立：`runs()` 滤掉了 `prices`，结算用内存里的价格 | 参数化用例逐个核对 `result.prices` 存下的原样文字 |

跟进意见：ADR-031 第 4 条旧的验收文字把完整的空 200 与 204 写成 `succeeded`；ADR-036 第 9 条加了角色输出的要求以后，它们是 `bad_reply`。那段是合同文档，由人改，本片不动，记进 README 的“已知边界与后续”。

另外两处顺手的加固（没有被点到）：价格乘词元在不舍入的十进制上下文里算（默认 28 位会舍入合同以外的长价格）；替身对 `fake-cost-` 写出的数原样作答。

第 1 轮的变异：第 3 批 16 个（`26696c2`，同一命令），全部抓到，每个在 60 秒内：结算只锁写出过的、月份按语句时刻、替身在锁外作答、读回复不设保护、不存价格快照、整数按 int 读、Decimal 不接异常、不查整数值、bigint 边界、不去结尾的零、零不特殊处理、小数位与整数位的边界、价格乘词元舍入、费用不查 numeric、替身金额的位数。`reports/runtime/t029-1-mutants/batch3/mutants.log`，SHA-256 `870afdd2b4363f6bd7a8587bdda7ace957074918ce48556fa947d54b11498bcb`。

高、中级条数：8。

## 第 2 轮

- 审核的提交：`4640824...f85b6fe`（effort xhigh）
- 结论：changes_requested；高 1、中 3、低 0；跟进意见 1（同第 1 轮）
- 原始结果：`reports/runtime/codex-review-20261204T112309Z-r2.3IDcLc/review.json`，SHA-256 `5c48fa89f2a26cf4367b1a8fdd359638375c8c5c6f6f1f1f29ac8369a1b52c7f`

| 编号 | 级别 | 问题 | 核实 | 处理（`ee8492b`、`dcad3de`） |
|---|---|---|---|---|
| R2-01 | 高 | 能精确入库的费用读不回来：`read_settings` 把当日之和转成 `float`，1e-16383 变成 0，1e131071 变成 inf | 成立 | 费用还要是接口能显示的金额：接口的金额是 JSON 数，按 ADR-030 第 1 条读成双精度，所以最近的双精度要有限、不是 0 时不能变成 0；`daily_spent` 的和超过最大双精度时显示最大双精度。新测试覆盖 5e-324、2e-324、最大双精度、1.8e308、小数点后 16383 位与 16403 位，接口一侧三例 |
| R2-02 | 中 | 替身的回复不查截止时间与 8 MiB 上限 | 成立 | 按 `outbound.post_json` 的规矩收：截止以后到的、超过 `MAX_REPLY` 的都记 `unknown`；测试含正对照 |
| R2-03 | 中 | 生成消息用内容块时，替身把输入词元记成 0 | 成立 | 内容块的 `text` 都算进去（不论块的类型，多算不会让第 2 片的上限偏低） |
| R2-04 | 中 | 未注册替身、条目又停用时，原因是 `entry_disabled` 而不是 `fake_unavailable` | 成立：第 10 条“出口拒绝替身条目，原因 `fake_unavailable`” | 未注册时 `fake_unavailable` 优先；运行照旧不引用别的工作区的资源 |

第 2 轮的变异：第 4 批 7 个（`dcad3de`，命令加上 `test_ai_settings_api.py::test_today_s_spend_is_always_a_finite_amount`），全部抓到：允许显示成 0、允许显示成无穷、不截到最大双精度、收截止以后的替身回复、收超大的替身回复、忽略内容块、`fake_unavailable` 排在其他原因之后。`reports/runtime/t029-1-mutants/batch4/mutants.log`，SHA-256 `24ba3358ed292c6466ba829d41bd3872b15a4b7ed3a8f8f76c75d31616747e88`。另有一个等价的变异没有列入：把“运行不引用的资源”改回按改写后的原因判断，别的工作区的资源会因复合外键失败、走不带资源重写的那条路，结果相同。

高、中级条数：4。

## 第 3 轮

- 审核的提交：`4640824...8cb367d`（effort xhigh）
- 结论：changes_requested；高 1、中 5、低 0；跟进意见 1（同前）
- 原始结果：`reports/runtime/codex-review-20261204T113833Z-r3.rTy2aJ/review.json`，SHA-256 `2c6853c4fe69e92351d53056f9daf3a6c2bc701072129a1692717efd29516147`

| 编号 | 级别 | 问题 | 核实 | 处理（`e287bb8`） |
|---|---|---|---|---|
| R3-01 | 高 | 第 2 轮按双精度拒收费用，把显示的限制带进了账目：2e-324 的报价被丢掉，两笔合计也恢复不了 | 成立：ADR-030 第 1 条的双精度办法讲的是请求里的数 | 撤回第 2 轮的做法：费用照 numeric 精确记账；`daily_spent` 显示之和最近的双精度，花了钱的不显示成 0（最小显示 5e-324），超过最大双精度的显示最大双精度 |
| R3-02 | 中 | 读 usage、按价格算费用在保护之外，出错时运行停在 `running` | 成立 | 挪进 try；没有可用回复的结算不再算价格。写回本身出错或进程退出仍可能停在 `running`，ADR-031 第 4 条原文允许 |
| R3-03 | 中 | 第一次判定就拒绝的 remote 替身运行不走结算锁 | 不改：这种运行在记录它的事务里直接记 0（预留与费用都是 0），从没进过当日已花，不是结算。记录运行的事务锁设置行随第 2 片的预留做（第 5 条“同一工作区的核对与预留串行”），那时要先锁设置行、后锁条目，本片的记录先锁条目，在这里加会与 setAISettings 反序 | 写进合同与 README |
| R3-04 | 中 | 替身在锁内同步作答，慢替身让关 AI 的事务一直等 | 成立 | 替身分成 `receive`（锁内）与 `answer`（锁外）；测试在两步各用 `NOWAIT` 锁一次设置行 |
| R3-05 | 中 | 嵌入分量只查有限，1e40 存不进 `vector(1024)` | 成立：tv-pg17 上 pgvector 0.8.7 拒收 2^128 − 2^103 及以上 | 每个分量的绝对值要小于 2^128 − 2^103，按十进制原样比较（`abs()` 会按 28 位舍入，测试的边界正例抓到了这一点） |
| R3-06 | 中 | 测试不核对重排请求的路径 | 成立 | 成功用例按角色核对路径 |

第 3 轮的变异：第 5 批 10 个（`e287bb8`，同第 4 批的命令），全部抓到：整数位与小数位的边界、显示成 0、不截到最大双精度、结算在保护之外、保护里再算价格、替身在锁内作答、分量不设界、边界含等号、用 `abs()` 比较。`reports/runtime/t029-1-mutants/batch5/mutants.log`，SHA-256 `2e00289c21d08eb32da9d8801fa79c79d20c02e301a52112b2b733bc28d48080`。

高、中级条数：6（R3-03 不改，理由见上）。

## 第 4 轮

- 审核的提交：`4640824...6a7c7af`（effort xhigh）
- 结论：changes_requested；高 1、中 2、低 0；跟进意见 1（同前）
- 原始结果：`reports/runtime/codex-review-20261204T120044Z-r4.4KoFux/review.json`，SHA-256 `f5e12fc5acf95c2ff1da8e20966e7b69576789ff847675387f2495b8201b43d7`

| 编号 | 级别 | 问题 | 核实 | 处理（`8bf2325`） |
|---|---|---|---|---|
| R4-01 | 高 | 两笔各自存得下的 `9e131071`，当日之和超过 numeric，`read_settings` 在显示之前就出错，GET 与 PUT 都失败 | 成立 | 当日之和里每条运行至多按最大双精度计（再大显示出来也是最大双精度），和不会超出 numeric；显示不变 |
| R4-02 | 中 | 已存的价格不是数（`true`）时 `Decimal()` 抛错，运行记不下；负价格算出负费用，违反 `actual_cost >= 0` | 成立（setAISettings 写不出这样的价格，只有别处写的行） | 只认不小于 0 的 JSON 数，其余当作价格未知；嵌套 `CASE`，转 numeric 的那一步只会遇到数 |
| R4-03 | 中 | 替身一直不作答时调用一直等 | 成立 | 替身的回答在另一个线程里，只等到截止时间，过了就以 `timed_out` 结束（请求已收下，`unknown`）；作答之后的截止检查因此用不到，删掉 |

第 4 轮的变异：第 6 批 4 个（`8bf2325`，同前的命令），全部抓到：和不设上限、价格不查类型、价格不查负数、一直等替身。`reports/runtime/t029-1-mutants/batch6/mutants.log`，SHA-256 `acca3fe1043c4648cabad5289a3811693fdde2db53cdbeeef4d1721a88803e0a`。

高、中级条数：3。

## 第 5 轮

- 审核的提交：`4640824...5ae3fac`（effort xhigh）
- 结论：changes_requested；高 0、中 3、低 0；跟进意见 1（同前）
- 原始结果：`reports/runtime/codex-review-20261204T125343Z-r5.gUaTaE/review.json`，SHA-256 `ade932ca62154cc8efd0fb0c9e7fd1b841af276c9a1d7acf9c476d2574beaad2`

| 编号 | 级别 | 问题 | 核实 | 处理（`0b3081e`、`3d35f9e`、`4fc34f0`） |
|---|---|---|---|---|
| R5-01 | 中 | 替身收下请求时截止时间已过，立即作答的替身仍被收下：`done.get(timeout=0)` 取得到已放进队列的回答 | 成立 | `_answered` 先算剩余时间，已到截止就以 `timed_out` 结束（请求已写出，`unknown`），不再起作答的线程；之后的有界等待只收截止之前放进队列的回答。新测试让替身收请求用 1.2 秒、期限 1 秒 |
| R5-02 | 中 | 重排结果的序号可以超出这次请求的文档数 | 成立 | `conforms` 带上实际发出的请求体，每个序号要小于其中的文档数；新反例：一个文档、序号 1（序号 0 的正例原有） |
| R5-03 | 中 | 回复含不是 UTF-8 的字节（编码的代理码点）也过得了生成的校验 | 成立：`json.loads` 读字节时用 surrogatepass | 先按严格 UTF-8 解码再读 JSON；生成的内容还要是 UTF-8 表示得了的文本（JSON 转义的单独代理码点 `\ud800` 也不算）。两条反例分开核对这两处：内容合法、别的字段里有编码的代理码点；内容是转义的代理码点。正例加上 2、3、4 字节的 UTF-8 |

第 5 轮的变异：第 7 批 4 个（`3d35f9e`，命令 `uv run --frozen python -m pytest -q -rf -p no:cacheprovider tests/security/test_egress_settlement.py`），全部抓到，各由针对它的用例抓到：序号边界含等号、按字节直接读 JSON、内容只查是字符串、截止已过仍等替身作答。`reports/runtime/t029-1-mutants/batch7/mutants.log`，SHA-256 `131924b34f1ddd74e79a42f0a05f8283895bc14caf396718ab5d3e9576e7ade2`。

受影响的三个测试文件（`0b3081e`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider tests/security/test_egress_settlement.py tests/security/test_egress.py tests/security/test_ai_settings_api.py` 退出码 0，231 个通过。

高、中级条数：3。各轮 8、4、6、3、3：第 5 轮没有比第 4 轮少，第 6 轮若仍不少于 3 就停审，做收口复核。

## 第 6 轮

- 审核的提交：`4640824...4d09c6a`（effort xhigh）
- 结论：changes_requested；高 0、中 3、低 1；跟进意见 1（同前）
- 原始结果：`reports/runtime/codex-review-20261204T131119Z-r6.0Ezn4e/review.json`，SHA-256 `c011f7550e46e556bd3a05dba276e1f702a126520a0bba05128aa23c680d5a12`

| 编号 | 级别 | 问题 | 核实 | 处理（`89a61f6`、`76988e4`） |
|---|---|---|---|---|
| R6-01 | 中 | 等替身回答的时长在启动线程之前算好，启动耗掉的时间不扣，越过截止时间的回答仍被收下 | 成立 | 新的 `_by_deadline`：启动线程之后按绝对截止时间算等待时长；取到结果后再查一次截止时间，过了就以 `timed_out` 结束（请求已写出，`unknown`），与 `outbound.post_json` 读完以后的检查一致。用例把作答线程的启动拖过截止时间：回答立即就绪也不收 |
| R6-02 | 中 | 替身收请求时阻塞，最后一跳的锁会超过调用时限 | 成立 | 替身收请求也经 `_by_deadline` 在另一个线程里做，出口只等到截止时间，到时离开最后一跳、锁随事务放开；`Fake.receive` 多了参数 `end`，在自己的锁里先查截止时间，过了就不记下这次调用。用例（替换第 5 轮的 LateTaker）：替身收请求时一直等测试放行，调用 3 秒内以 `timed_out` 结束，这时另一个连接 `FOR UPDATE NOWAIT` 拿得到设置行；放行以后替身没有记下调用 |
| R6-03 | 中 | 嵌入与重排的回复缺有效的输出词元数时记成 NULL | 成立：第 3 条“嵌入与重排没有输出词元” | 解析成对象的嵌入与重排回复，没给出有效的 `completion_tokens`（没有、null、不是计数、只报费用、没有 usage）就记 0，不看输入词元读不读得出；给出有效计数的照记。用例六种 |
| R6-04 | 低 | UTF-8 正例缺双字节字符 | 成立 | 加上 `é` |

第 6 轮的变异：第 8 批 4 个（`89a61f6`，同第 7 批的命令），抓到 3 个；“取到结果后不查截止”没有抓到：替身收请求也改在线程里以后，用例拖慢的是收请求的线程，超时由作答前的检查给出，测的不是这条路。`76988e4` 改为只拖慢第二个线程（作答的），并核对正好启动了两个线程；单独重跑这个变异，抓到。`reports/runtime/t029-1-mutants/batch8/mutants.log` SHA-256 `8323a4ac6672c51e6daf457b933096f89d071d5618d49dbacb2680900258b7c9`；`batch8b/mutants.log` SHA-256 `7452513f66269cd166acb3ec9303024b63cb7e9f092581d849e3abf175d10646`。

回归（`89a61f6`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider tests/security/test_egress_settlement.py tests/security/test_egress.py tests/security/test_ai_settings_api.py tests/security/test_outbound.py` 退出码 0，327 个通过；`reports/runtime/t029-1-mutants/trio-89a61f6.out` SHA-256 `062b4a6b3cda1d54b900938fb7c3103d673b635a3435c6c3d225a9503bc1fefb`。

高、中级条数：各轮 8、4、6、3、3、3。第 4、5、6 轮都是 3，连续两轮没有减少，按收敛检查停审，对第 6 轮之后的修复（`4d09c6a` 之后）做收口复核。

## 收口复核：没有通过

- 审核的提交：`ce06830...` 之前的修复差异（`4d09c6a...ce06830`，effort xhigh）
- 结论：changes_requested；高 0、中 3、低 0；跟进意见 1（同前）
- 原始结果：`reports/runtime/codex-review-20261204T140550Z-rclosing.GqdEe1/review.json`，SHA-256 `8cd87b96dfdae2d06823a9a0d27665997d29dcfbaf3e865a5d4e42183cade1d8`

| 编号 | 级别 | 问题 | 核实 | 处理（`e9a10c3`） |
|---|---|---|---|---|
| C-01 | 中 | 替身在截止检查之后、登记之前被挂起时，出口超时放锁以后替身仍会登记调用 | 成立 | 替身分成 `receive` 与 `take`：`receive` 只做写出请求里测试可以拖慢或卡住的部分，不登记，出口在另一个线程里等它，只等到截止时间；`take` 由出口在调用线程里、最后一跳的锁还持有时执行，登记调用。请求要么在锁内被收下，要么根本没被收下。用例：Probing 在 `take` 时探设置行（锁着），并核对 `take` 在调用线程里执行；卡住的替身放行以后没有登记调用 |
| C-02 | 中 | 收请求的线程启动之前就到期时，运行按写出过记成 `unknown`、费用 null | 成立 | `_by_deadline` 带参数 `written`：收请求阶段的所有超时都是没写出（没被 `take` 的请求就是没写出），运行 `failed`（`timed_out`），费用 0；作答阶段仍是写出过 |
| C-03 | 中 | 作答阶段在截止之后才取到的 503 被记成 `unknown/timed_out` | 成立：`outbound.post_json` 读完后的截止检查带上 `response.status` | 作答阶段越过截止时，已取到的回复的状态码随 `Unavailable` 带出，按非 2xx 记 `failed/http_status`；正文仍不收。用例参数化：`fake-down` 的 503 记 `failed`（http_status，503），200 的仍是 `unknown/timed_out` |

收口修复的变异：第 9 批 3 个（`e9a10c3`，同第 7 批的命令），全部抓到：`take` 挪进替身的线程、收请求阶段按写出计、迟到回复丢掉状态码。`reports/runtime/t029-1-mutants/batch9/mutants.log` SHA-256 `43a4b7470633804b0373d188168eac39f65e32cebe867582fff9112b810f1425`。

回归（`e9a10c3`，tv-pg17）：四个测试文件 328 个通过；`reports/runtime/t029-1-mutants/trio-c1.out` SHA-256 `d9ce0de531e0127c2e755c8e0bad61bcd6092b33fd4ca604949d23dc3ec96f0a`。

按停审以后的做法，修复后只复核修复差异（`ce06830` 之后），最多 5 次。

## 收口复核之后的复核，第 1 次：没有通过

- 审核的提交：`350829d` 之前的修复差异（`ce06830...350829d`，effort xhigh）
- 结论：changes_requested；高 0、中 1、低 0；跟进意见 1（同前）
- 原始结果：`reports/runtime/codex-review-20261204T142317Z-rclosing.cODFIx/review.json`，SHA-256 `a6f9b581a33872f0003d6f3691baacf4b02ba0fdf56f66d4c07cda1003340f74`

| 编号 | 级别 | 问题 | 核实 | 处理（`006f103`） |
|---|---|---|---|---|
| C1-01 | 中 | 出口在持有最后一跳锁的调用线程里调用 `Fake.take`，`take` 等替身自己的互斥锁没有时限，取得以后也不复查截止时间：替身的锁被占着时设置行一直锁着，放开以后还会登记调用 | 成立 | `take` 多了参数 `end`（调用的截止时间），按剩余时间等替身的锁，等不到就以 `Unavailable("timed_out", sent=False)` 结束；取得以后、改调用记录之前再查一次截止时间，过了同样按没写出结束。没被收下的请求就是没写出，运行 `failed`（`timed_out`），费用 0。用例 `test_a_fake_whose_own_lock_is_held_past_the_deadline_takes_nothing`：另一个线程占住替身的锁，调用 3 秒内以 `timed_out` 结束；锁还占着时另一个连接 `FOR UPDATE NOWAIT` 拿得到设置行；放开以后调用数仍为 0，运行 `failed`、费用 0；正对照是锁空闲时同一调用被收下 |

这次修复的变异：第 10 批 2 个（`006f103`，`tests/security/test_egress_settlement.py`），全部抓到：等替身的锁不设时限、等不到按写出计。`reports/runtime/t029-1-mutants/batch10/mutants.log` SHA-256 `d78f8991e6d440b5b0bfaa1f11b2dce6a3f1a248e2cd4b4991d142124ea6ca0b`。

回归（`006f103`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider tests/security/test_egress_settlement.py tests/security/test_egress.py tests/security/test_ai_settings_api.py tests/security/test_outbound.py` 退出码 0，329 个通过；`reports/runtime/t029-1-mutants/trio-c2.out` SHA-256 `801fcf7fd0d6bef7ee712946c00e5c384e55f540c2022d72dfde48abdba04e92`。

修复后只复核这次的修复差异（`350829d` 之后），这是第 2 次（至多 5 次）。

## 收口复核之后的复核，第 2 次：通过

- 审核的提交：`350829d...35b4b5c` 的修复差异（`006f103` 的修复与本记录），effort xhigh
- 结论：pass；高 0、中 0、低 0；没有跟进意见
- 原始结果：`reports/runtime/codex-review-20261204T150740Z-rclosing.8yaG73/review.json`，SHA-256 `4ae0cb6f983a4886feab002e550712bdae71f6c26b7044128bebd8ca1dc5212d`
- 审核没有核对的：取得替身的锁时已过截止时间的分支只做了静态核查（用例覆盖的是等锁超时）；只读环境没有复跑 PostgreSQL 回归与变异（结果见上一节）。

第 1 片审核结束：8、4、6、3、3、3 六轮后按收敛检查停审，收口复核不通过，修复后第 2 次复核通过。
