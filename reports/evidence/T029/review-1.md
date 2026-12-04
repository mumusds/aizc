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
