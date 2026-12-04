# T029 模型可插拔与预算：证据

T029 按 ADR-036 实现模型条目的价格、费用上限、预算、密钥与探测，以及替身模型。ADR-036（PR #48，合同与最小实现）还没有进 main；T029 叠在它上面先做，M1 剩下的 T053、T002 都排在 T029 后面。T029 的 PR 等 #48 进 main 以后才合并。

## 分片

1. 替身模型、每个角色必须有的输出、运行的结算与用量（ADR-036 第 4、9、10 条）。
2. 费用上限、预留与每日预算：记录与最后一跳两次核对，`price_changed`、`day_changed`、`spend_unknown`，`n`、`best_of` 的检查（第 3、5 条）。
3. 模型密钥的加密存储与 HTTPS（第 1、2 条；后端新增 PyNaCl）。
4. 探测：`testAIProvider` 入队、`ai_probe` 任务、授权余额、写回（第 6 条）；setAISettings 对替身条目的 422（第 10 条）。
5. 模型设置页的界面：先写界面的 ADR（第 12 条），再做界面。
6. G5 的入口（护栏，人合并，第 12 条）。

- **审核记录**：第 1 片 `reports/evidence/T029/review-1.md`。

## 第 1 片做了什么

- `backend/app/ai/adapter.py`：每个角色的路径与必须有的输出（第 9 条）；读回复里的 `usage`（`cost`、`prompt_tokens`、`completion_tokens`），数字按回复写的十进制原样读。NaN 与 Infinity 不是 JSON。数据库存不下的数（超过 bigint 的词元数，超过 40 位有效数字或不在 10^-40 到 10^15 美元之间的费用）当作没有报。
- `backend/app/ai/fake.py`：替身（第 10 条），只由测试代码创建、交给出口；按固定规则回复，按 UTF-8 字节数报词元，价格已知时按价格报费用，模型名的例外按第 10 条；记下每次调用。
- `backend/app/ai/egress.py`：
  - remote 运行在记录时写下价格，结算按它算；
  - 替身条目没有注册替身时以 `fake_unavailable` 拒绝，注册了就照常经过全部判定（含最后一跳）再由替身作答；
  - 2xx 回复缺少本角色必须有的输出，运行 `failed`、`bad_reply`；
  - 结算：没写出的、host 与 connector 的记 0；remote 按回复的 `cost`，否则按价格乘词元，否则 null；词元记进运行，并按条目位置累加到本月的 `usage_counters`；
  - 写出过请求的 remote 运行，结算前先锁设置行（`FOR NO KEY UPDATE`）。什么都没写出的不锁：它的结算只会从预留降到 0，锁它会让一个在时限到时被拒绝的调用等到设置行放开才返回（ADR-031）。

## 已知边界与后续

- 本片的调用还不带 `job_id`，结算不锁任务行；带任务的调用（探测）在第 4 片。
- 预算还没有拦截：第 2 片之前，remote 运行照旧记 `ceiling_unknown`，预留为 0。
- setAISettings 还不知道替身有没有注册，对替身条目的 422 在第 4 片。
