# T029 第 2 片审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本片改出口的费用上限、预留与每日预算）审核 `334a23e...HEAD`（`334a23e` 是第 1 片的最后一个提交，第 1 片单独审过，见 `review-1.md`）。审核合同 `reports/runtime/t029-2-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 3 条与第 5 条的原文。

本片的改动：`backend/app/ai/adapter.py`（`bounded`、`sent_bytes`、`ceiling`）、`backend/app/ai/egress.py`（记录时的设置行锁、预留与每日预算、运行的记录时刻、最后一跳的价格与预算核对）；新文件 `tests/security/test_egress_budget.py`；`tests/security/test_egress.py` 与 `test_egress_settlement.py` 跟着改（remote 生成调用带 `max_tokens`，占着设置行的用例改在设置行被记录事务占用以后动手）。

审核之前：五个测试文件（`test_egress_budget`、`test_egress_settlement`、`test_egress`、`test_ai_settings_api`、`test_outbound`）在 `6fea602` 的工作区 368 个通过，`reports/runtime/t029-2-mutants/five-1.out` SHA-256 `106675618bd8b72a17c659581709f7313db21fc43c09ae8073d66557360933d6`。审核之前写的变异清单（`spec1.json`，18 个）没来得及跑，第 1 轮改了它针对的大半代码，并进第 1 轮之后的一批。

## 第 1 轮

- 审核的提交：`334a23e...03cc4b9`（effort xhigh）
- 结论：changes_requested；高 2、中 5、低 0；没有跟进意见
- 原始结果：`reports/runtime/codex-review-20261204T152355Z-r1.pFmpkD/review.json`，SHA-256 `24ca198466e0e72da4e0eeacd63c63c422de8ea384047e32ac30cb2a1568d614`

| 编号 | 级别 | 问题 | 核实 | 处理（`aba3f7a`） |
|---|---|---|---|---|
| R1-01 | 高 | 远程生成请求仍可带上限算不进去的计费选项（`web_search_options`、消息里的 `audio`） | 成立：`bounded` 只查候选数、输出长度与内容部分的类型，别的字段原样发出 | 生成请求的字段与消息形状改为白名单：字段只许 `GENERATION_FIELDS` 里的 16 个；消息只有 `role`、`content`、`name`，内容是字符串或只由文字部分组成的列表；工具的 `type` 是 `function`；`response_format` 是对象；其他角色没有上限，一律不放行（remote 条目只做生成） |
| R1-02 | 高 | 工作区还没有设置行时，记录事务锁不到行；第一次保存在它等条目期间提交，两次调用可能按同一份余额各自预留 | 成立：`SETTINGS_FOR_SPENDING` 查空照样往下走，`READ_DECISION` 在 READ COMMITTED 下读到新提交的设置 | 要锁而没有这一行时，本次按 ADR-028 第 2 条的默认值判定（`READ_DECISION` 的连接条件加 `:settings`），排在第一次保存之前：被拒（`workspace_ai_disabled`） |
| R1-03 | 中 | 价格已知而上限超出 numeric 时，记录时没有预算就按 0 预留；之后设了预算，最后一跳按 0 放行 | 成立：`_still_affordable` 只看 `prices.known` 与 `run.reserved` | `_Prepared.ceiling` 保留可空的上限；价格没变、现在设了预算而上限未知时返回 `price_unknown` |
| R1-04 | 中 | 运行的 `created_at` 取事务开始的时刻：等锁跨过午夜的调用按新的一天核对，却记在前一天 | 成立：`RECORD_RUN` 没写 `created_at`，表的默认值是 `now()` | 核对过预算的运行记成 TODAY 那条语句的时刻（同一个值决定核对哪一天），其余记成写入语句的时刻 |
| R1-05 | 中 | 上限按整个请求体的 JSON 字节计，换行的转义、键名与括号都算了进去，刚好够的预算会被拒 | 成立：ADR-036 第 3 条原文“按 UTF-8 计算，请求里全部要送去的文字的字节数” | 改按交给模型的文字计：各消息的内容与 `name`，工具与回复格式里的每个键、每个字符串（UTF-8）与其他值的 JSON 写法；不计 JSON 的引号、括号、转义与传输字段。`outbound.py` 回到第 1 片的样子 |
| R1-06 | 中 | 本机调用的记录也锁设置行，会被另一笔远程调用的最后一跳挡到超时 | 成立：每次记录都先 `FOR NO KEY UPDATE` | 记录事务先不加锁读条目的位置，remote 才锁设置行；锁住条目后发现它已改成 remote 而没锁设置行，回滚、不留记录，带着锁重新判定一次 |
| R1-07 | 中 | `n`、`best_of` 写成 null 被当成没写 | 成立：第 3 条原文“`n` 与 `best_of` 只能不写或为 1” | 分开判断键在不在；在就必须是整数 1 |

用例（`tests/security/test_egress_budget.py`）：

- 白名单：逐个拒绝 `web_search_options`、`service_tier`、`modalities`、消息里的 `audio`、文字部分多出的 `cache_control`、类型不是 `function` 的工具、不是列表的 `tools`、不是对象的 `response_format`、为 null 的 `content`、不是字符串的 `name`、不是列表或没写的 `messages`，以及为 null 的 `n`、`best_of`、`max_completion_tokens`。正对照用全部允许的字段发出一次。
- 首次保存：先没有设置行，调用在等条目锁时提交第一次保存。调用以 `workspace_ai_disabled` 结束，替身零次；之后的调用按保存的设置发出。
- 上限超出 numeric：价格 1e-16383，没有预算时记录，最后一跳之前设预算：`price_unknown`，替身零次，预留与结算都是 0。
- 记录时刻：设置行被占 1 秒以后放开，运行的 `created_at` 不早于放开之前在库里取的 `clock_timestamp()`。
- 按文字计：8,960 个换行正好用完 0.01 的预算，发出；8,961 个时 `budget_exhausted`。预留的参数化用例按手算的字节数核对，含换行、引号、`name`、工具与回复格式里的数字与 false。
- 只有 remote 锁设置行：设置行被 `FOR SHARE` 占着时，host 调用在 2 秒时限内成功。条目在调用等锁时从 host 改成 remote：调用重新判定，等在设置行上，这时替身零次；放开以后发出一次，预留等于手算的上限。

回归（`aba3f7a` 的工作区，tv-pg17）：五个测试文件 392 个通过，`reports/runtime/t029-2-mutants/five-2.out` SHA-256 `2aa8678faf5c4430a4f171ea80c782a014f8a71272d7f471602da8646024cb6f`。

高、中级条数：7。

## 第 2 轮

- 审核的提交：`334a23e...aba3f7a`（effort xhigh）
- 结论：changes_requested；高 2、中 3、低 0；跟进意见 2
- 原始结果：`reports/runtime/codex-review-20261204T155319Z-r2.SQ04kz/review.json`，SHA-256 `2f2abc341e8d149490fb2c03e077e90f424ad930b6ee3b34b349e9a7e77ade2d`

| 编号 | 级别 | 问题 | 核实 | 处理（`367903c`） |
|---|---|---|---|---|
| R2-01 | 高 | 函数工具只查 `type`，工具与 `function` 上的其他键（`cache_control` 之类）原样发出 | 成立 | 工具只许 `type` 与 `function`；`function` 只许 `name`（必填，字符串）、`description`、`parameters`、`strict`。同样收紧 `response_format`（`text`、`json_object`，或带 `json_schema`：`name`、`description`、`schema`、`strict`）与 `tool_choice`（`none`、`auto`、`required`，或只按名字指定一个函数） |
| R2-02 | 高 | 更大的 `max_completion_tokens` 放宽了调用方给的输出上界：按较大的预留，两个都发出 | 成立：第 3 条原文“所以 `max_tokens` 就是整次请求的输出上界” | 上限按 `max_tokens`；`max_completion_tokens` 只能不写或是不大于它的整数，否则 `bad_payload` |
| R2-03 | 中 | 条目已锁住并读到以后，读当日已花时到了截止时间，整个事务回滚，没有运行记录 | 成立：ADR-031 第 4 条只在“条目与它的工作区没有在时限内锁到并读到”时不留记录 | 读当日已花放进保存点；这时到了截止时间或语句超时，记一条 `failed`（`timed_out`）的运行，预留与结算都是 0 |
| R2-04 | 中 | 条目从 host 改成 remote 时，重新判定再从连接池取一次连接，一次调用取四次 | 成立：ADR-031 第 3 条“一次调用最多取三次连接” | 两次判定用同一条连接上的两个事务 |
| R2-05 | 中 | 记录时刻的用例分不出“核对时刻”与“写入时刻” | 成立 | 用例截下预算核对读到的时刻，再让写入晚 0.3 秒，核对 `created_at` 与它完全相同 |

跟进意见：

- 替身的普通回答按固定回复的字节数报输出词元，不受 `max_tokens` 限制。探测那一片验收授权余额时，要分开“正常限额”与刻意模拟的超收（`fake-cost-`）。记进 README 的“已知边界与后续”，探测一片处理。
- docs/12 第 4 节：“发给模型的只有完成任务所需的文字，不带使用者身份”。`user` 从白名单里拿掉，写了就 `bad_payload`。

用例（`tests/security/test_egress_budget.py`）：

- 被拒的写法：工具上与 `function` 上的 `cache_control`、没有名字的函数、只有 `type` 的工具；回复格式上的 `cache_control`、未知的类型、没带 `json_schema` 的 `json_schema`、`json_schema` 里的多余键、`text` 带 `json_schema`；未知的 `tool_choice`、指定函数时多出的键；`user`；大于 `max_tokens` 的 `max_completion_tokens`。
- 正对照：带上工具与回复格式的每个允许的键，按名字指定函数，`max_completion_tokens` 等于 `max_tokens`。
- 预留的参数化用例改为 `max_completion_tokens` 50、`max_tokens` 100，按 100 预留。
- 读当日已花之前到了截止时间（把上限的计算拖过时限）：`timed_out`，有一条 `failed` 的运行，替身零次，两个金额都是 0。
- host 改成 remote 的用例数连接池的取用：一共 3 次。

回归（`367903c`，tv-pg17）：五个测试文件 407 个通过，`reports/runtime/t029-2-mutants/five-3.out` SHA-256 `3b99de4c628b2fe85e365b88e1a412742cbe05f6190ff939e5b48fc548d62026`。

高、中级条数：7、5。
