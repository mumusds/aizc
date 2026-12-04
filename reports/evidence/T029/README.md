# T029 模型可插拔与预算：证据

T029 按 ADR-036 实现模型条目的价格、费用上限、预算、密钥与探测，以及替身模型。ADR-036（PR #48，合同与最小实现）已进 main；T029 按下面的分片逐片开 PR、逐片合并。M1 剩下的 T053、T002 都排在 T029 后面。

## 分片

1. 替身模型、每个角色必须有的输出、运行的结算与用量（ADR-036 第 4、9、10 条）。
2. 费用上限、预留与每日预算：记录与最后一跳两次核对，`price_changed`、`day_changed`、`spend_unknown`，`n`、`best_of` 的检查（第 3、5 条）。
3. 模型密钥的加密存储与 HTTPS（第 1、2 条；后端新增 PyNaCl）。
4. 探测：`testAIProvider` 入队、`ai_probe` 任务、授权余额、写回（第 6 条）；setAISettings 对替身条目的 422（第 10 条）。
5. 模型设置页的界面：先写界面的 ADR（第 12 条），再做界面。
6. G5 的入口（护栏，人合并，第 12 条）。

- **审核记录**：第 1 片 `reports/evidence/T029/review-1.md`；第 2 片 `reports/evidence/T029/review-2.md`。

## 第 1 片做了什么

- `backend/app/ai/adapter.py`：每个角色的路径与必须有的输出（第 9 条）；读回复里的 `usage`（`cost`、`prompt_tokens`、`completion_tokens`），每个数都按回复写的十进制原样读成 Decimal，4.0 与 4 是同一个整数；Decimal 装不下的数只让它所在的字段算没有。NaN 与 Infinity 不是 JSON。词元数要 bigint 存得下；费用要 PostgreSQL 的 numeric 能精确存下，否则当作没有报；嵌入的每个分量要 pgvector 的 `vector(1024)` 存得下（绝对值小于 2^128 − 2^103）。价格乘词元不舍入。生成消息的内容块，按每块的 `text` 计词元。
- `backend/app/ai/fake.py`：替身（第 10 条），只由测试代码创建、交给出口；按固定规则回复，按 UTF-8 字节数报词元，价格已知时按价格报费用，模型名的例外按第 10 条；记下每次调用。
- `backend/app/ai/egress.py`：
  - remote 运行在记录时写下价格，结算按它算；
  - 替身条目没有注册替身时以 `fake_unavailable` 拒绝，注册了就照常经过全部判定（含最后一跳）再由替身作答；
  - 2xx 回复缺少本角色必须有的输出，运行 `failed`、`bad_reply`；
  - 结算：没写出的、host 与 connector 的记 0；remote 按回复的 `cost`，否则按价格乘词元，否则 null；词元记进运行，并按条目位置累加到运行所在月份（`created_at`，UTC）的 `usage_counters`；收到回复以后出了异常，按 `unknown` 结算，不停在 `running`；
  - 每条 remote 运行（什么都没写出的也算）结算前先锁设置行（`FOR NO KEY UPDATE`，第 5 条）。等这把锁不受调用的时限约束（ADR-031 第 3 条、docs/12 第 4 节：时限不含写回结果），所以最后一跳因设置行被占着而按时放弃的调用，要等设置行放开、结算写完才返回；
  - 替身在最后一跳的锁内收下请求（`receive`），锁放开以后作答（`answer`），与真实请求的写出、读回一致；它的回复按网络回复的规矩收（截止以后的、超过 8 MiB 的不收）；没有注册替身时，替身条目一律 `fake_unavailable`；
  - 第一次判定就拒绝的运行在记录时直接记 0，不是结算；记录运行的事务锁设置行随第 2 片的预留一起做（先锁设置行、后锁条目）；
- `backend/app/api/ai_settings.py`：运行记精确的费用；`daily_spent` 显示当天之和最近的双精度，花了钱的不显示成 0，超过最大双精度的显示最大双精度。

## 第 2 片做了什么

- `backend/app/ai/adapter.py`：
  - 发往 remote 条目的生成请求按白名单放行（`bounded`）：文字消息、函数工具、回复格式与取样参数（`temperature`、`top_p`、两项 penalty、`seed`、`stop`），各自的类型都要对；`max_tokens` 必填，`n`、`best_of` 只能不写或为 1；否则 `bad_payload`。
  - 费用上限（`ceiling`，第 3 条）：输入上界是要送去的文字的 UTF-8 字节数（工具与回复格式按紧凑 JSON 的字节数计，逐层迭代地数，嵌套很深的 schema 也不会递归过深），加每条消息或每个输入 16 个、每次调用 1,024 个；输出上界是 `max_tokens`；按价格以十进制精确相乘。
- `backend/app/ai/outbound.py`：请求体按紧凑 JSON 写出（分隔符 `,` 与 `:`），与上限计的字节一致。
- `backend/app/ai/egress.py`（第 3、5 条）：
  - 记录 remote 调用时先锁设置行（`FOR NO KEY UPDATE`，再锁条目），同一工作区的预算核对与预留一笔一笔来；条目在等锁时变成 remote 的，从头再来；host 与 connector 调用不等这把锁。
  - 有每日预算时：上限未知（`price_unknown`）、当日已花不够这次的上限或已经花光（`budget_exhausted`）、当天有一笔没有上限的运行费用仍未知（`spend_unknown`），都在记录时拒绝。当日已花按 UTC 的一天，每条运行取实际费用，没有就取预留；条目后来改成 host 或被删除，它当天花掉的照算。
  - “当天”取执行那条语句的时刻（`statement_timestamp()`）：等锁跨过午夜的调用按新的一天核对，运行也记在新的一天。
  - 最后一跳按锁住时读到的值再核对一次：价格没变（`price_changed`）、有预算时上限已知、按现在的预算仍有余额（自己的预留只算一次）、记录的那天还没过去（`day_changed`）。被这些拦下的调用费用为 0。
  - 没有预算、价格又未知的调用照旧发出，预留 0，记 `ceiling_unknown`。

## 已知边界与后续

- 第 1、2 片的调用还不带 `job_id`，结算不锁任务行；带任务的调用（探测）在第 4 片。
- 第 2 片起，remote 调用按费用上限预留，按每日预算拦截（审核记录 `review-2.md`）；价格未知、又没有预算的照旧记 `ceiling_unknown`，预留为 0。
- 替身的普通回答按固定回复的字节数报输出词元，不受请求的 `max_tokens` 限制（第 2 片第 2 轮审核的跟进意见）。探测一片用替身验收授权余额时，要分开正常限额与刻意模拟的超收（`fake-cost-`），届时让普通回答的输出词元不超过 `max_tokens`。
- 发往 remote 条目的生成请求按白名单放行（`adapter.bounded`）：只有文字消息（角色 system、developer、user、assistant）、函数工具、回复格式与取样参数。以后的调用方要用别的字段（例如回答工具调用的 `tool` 消息），先扩白名单，并说明它的费用不超出上限按文字字节数算的部分。
- setAISettings 还不知道替身有没有注册，对替身条目的 422 在第 4 片。
- ADR-031 第 4 条旧的验收文字把完整的空 200 与 204 写成 `succeeded`；ADR-036 第 9 条以后它们是 `bad_reply`（本片的测试按后者）。那段是合同文档，留给人在下一次改合同时一并改（第 1 轮审核的跟进意见）。
- `tests/security/test_egress_budget.py` 里先前就有的等锁用例仍用 `waiting_on_a_lock` 匹配整个实例，同一实例上无关的锁等待可能让它提前返回；可以像跨午夜用例那样按持锁连接的 PID 筛选（第 2 片收口后第 2 次复核的跟进意见）。
