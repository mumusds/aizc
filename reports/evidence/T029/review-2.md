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

第 2 轮之后的变异（`reports/runtime/t029-2-mutants/spec3.json`，57 个，在 `642b861` 上跑）：56 个被抓到，1 个漏网：`any-tool-type`（不查工具的 `type`）。原因是拒绝用例里类型不对的工具同时缺了函数名，被 `_named_function` 先拒了。第 3 轮补了一个只有类型不对的工具，第 2 批抓到。日志 `reports/runtime/t029-2-mutants/batch1/mutants.log`，SHA-256 `3213032898cca517b00d7e2fd9db44121ff2e2a250852cfa74d61e12e111259f`。

## 第 3 轮

- 审核的提交：`334a23e...642b861`（effort xhigh）
- 结论：changes_requested；高 1、中 5、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T161304Z-r3.qPNdEZ/review.json`，SHA-256 `b83d11f7a71ee35d130564920d2f393c9a7658f1282efc91ea112707b2fa35ed`

| 编号 | 级别 | 问题 | 核实 | 处理（`e0844c1`） |
|---|---|---|---|---|
| R3-01 | 高 | 消息角色与按名字指定的函数名能带上限没算进去的文字 | 成立：`_message` 不查 `role`，`sent_bytes` 不计 `tool_choice` 里的函数名 | 角色只许 `ROLES`（system、developer、user、assistant），没写或不是字符串都拒绝；`tool_choice` 指定的函数名按 UTF-8 计入上限 |
| R3-02 | 中 | 回复格式的 `type` 是数组或对象时抛 `TypeError`，没有 `bad_payload` 也没有运行记录 | 成立：在 `frozenset` 里查不可哈希的值 | 先确认是字符串再查格式名 |
| R3-03 | 中 | 没设每日预算的远程调用，最后一跳也在设置行的共享锁里加总全天 | 成立：只看 `remote` 就执行 `TODAY` | 锁住的设置里有预算才加总全天；没有就用 `RUN_TODAY` 只查本次运行是不是当天（UTC）的，改价与跨日的核对都还在 |
| R3-04 | 中 | 改写后的快照用例分不出首次判定被拆成多条查询 | 成立：翻转事务被设置行锁挡到判定之后才提交 | 快照用例改用 host 条目（记录不锁设置行），翻转在读条目那条语句之后、同一个钩子里同步提交 |
| R3-05 | 中 | 超时用例没有让 PostgreSQL 真的中断语句，去掉保存点也能过 | 成立：Python 的 `_OutOfTime` 在发出 `TODAY` 之前就抛出 | 原用例保留；新增用例让另一个会话以 `ACCESS EXCLUSIVE` 占着 `ai_runs`，读当日已花的语句被锁等待超时中断，结果仍是一条 `timed_out` 的 `failed` 运行，两个金额都是 0，替身零次 |
| R3-06 | 中 | 预算用例分不出 UTC 自然日与滚动 24 小时 | 成立：昨天的费用记在整整一天以前 | 费用分别记在当天 UTC 零点前 1 微秒（不占预算）与零点整（占预算）；预算用例在 `PGTZ=Pacific/Kiritimati` 的会话里跑，先断言 `SHOW TimeZone` |

跟进意见：第 2 轮记录说替身的普通回答不受 `max_tokens` 限制已经写进 README，实际没有。成立，`e0844c1` 补进 `reports/evidence/T029/README.md` 的“已知边界与后续”，同时写明远程生成请求的白名单。

用例（`tests/security/test_egress_budget.py`，`tests/security/test_egress.py`）：

- 预留：按名字指定函数时，函数名再算一次（1 + 25 + 1 字节）。
- 被拒的写法：没写角色、未知角色、`tool` 角色、不是字符串的角色；只有类型不对的工具；`type` 是数组或对象的回复格式（拒绝，不是报错）。
- 日界：零点前 1 微秒的费用 5 不占预算；零点整的费用 0.991 占预算，`budget_exhausted`。最后一跳按昨天记的运行：`day_changed`。
- 没有预算：最后一跳不执行加总全天的语句，只执行一次查当天；设了预算之后加总两次（记录与最后一跳）。
- 真实的语句超时：见 R3-05。

回归（`e0844c1`，tv-pg17）：五个测试文件 420 个通过，`reports/runtime/t029-2-mutants/five-4.out` SHA-256 `b5eebd9bd3aff98755393deb0a68ef94c768e401f2657e5d3469d07134e0267c`。

变异（`spec4.json`，12 个，在 `e0844c1` 上跑）：12 个全部被抓到，包括去掉保存点（被真实语句超时的用例抓到）、判定拆成两条查询（被设置行缺席时按默认值判定的用例抓到）、会话时区的日界、滚动 24 小时。日志 `reports/runtime/t029-2-mutants/batch2/mutants.log`，SHA-256 `481085ff8c4a9edfb97174cb92907f9c2d88ee10938fe0307c45db8f832e8f8a`。

高、中级条数：7、5、6。第 3 轮没有减少；第 4 轮仍不少于 6 条就按收敛检查停审，修完做收口复核。

## 第 4 轮

- 审核的提交：`334a23e...e0844c1`（effort xhigh）
- 结论：changes_requested；高 0、中 5、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T163145Z-r4.Aqi7uf/review.json`，SHA-256 `2f18912fa623a7c3559f7d8aff009862569c878d0adbc7c3e8cf2273c92ba53c`

| 编号 | 级别 | 问题 | 核实 | 处理（`d8179cb`） |
|---|---|---|---|---|
| R4-01 | 中 | 采样字段只查名字，值里的任意 JSON 原样发出 | 成立：`temperature` 写成带字符串的对象，`bounded` 仍为真，上限不变 | 写了就要合形状（`_sampling`）：`temperature`、`top_p`、`presence_penalty`、`frequency_penalty` 是数，`seed` 是整数，`stop` 是字符串或字符串列表，null 不算不写。`stop` 是请求送去的文字，按第 3 条原文“按 UTF-8 计算，请求里全部要送去的文字的字节数”计入上限 |
| R4-02 | 中 | 嵌套很深的 schema 让字节计数递归溢出，异常退出记录事务，没有运行记录 | 成立：600 层的 `parameters` 能过入口的 JSON 复制（实测 5,000 层仍能），递归的 `_structure` 在 600 层抛 `RecursionError` | `_structure` 改用显式的栈 |
| R4-03 | 中 | 等锁的用例没有预算、只有一个条目，证明不了两个条目按同一份预算串行 | 成立 | 新用例：预算 0.01，同一工作区两个 remote 条目，各一次上限 0.01 的调用；第二笔在第一笔读完当日已花之后、预留提交之前开始，等在设置行上；第一笔在最后一跳之前等第二笔结束（不结算）。第二笔 `budget_exhausted`，替身一次，运行只有第一笔预留 0.01 |
| R4-04 | 中 | 最后一跳的 `spend_unknown` 用例把未知费用插在预留之后 | 成立：ADR-036 验收原文“一笔价格与费用都未知的调用之后，另一笔价格已知的调用完成预留，在它解析地址期间启用预算：后一笔零次写出，预留结算为 0，原因 `spend_unknown`” | 那一例删掉，改成按这个顺序的新用例：先真的调用一次 `fake-cost-unknown`（没有价格、没有预算：预留 0、`ceiling_unknown`、实际费用 null），再对价格已知的条目调用，预留之后、最后一跳之前只设预算：`spend_unknown`，替身零次，预留 0.01、结算 0 |
| R4-05 | 中 | 快照用例的两条 UPDATE 实际分两次提交 | 成立：`LiveDatabase.admin()` 是 autocommit 连接（`tests/conftest.py` 第 98 行） | 两条 UPDATE 放进 `su.transaction()`，一次提交 |

跟进意见：替身的普通回答不受 `max_tokens` 限制，同第 2 轮的跟进意见，已记在 README 的“已知边界与后续”，探测一片处理。

用例（`tests/security/test_egress_budget.py`，`tests/security/test_egress.py`）：

- 被拒的写法：`temperature` 为对象或字符串，`top_p` 为 true，`presence_penalty` 为列表，`frequency_penalty` 为 null，`seed` 为 1.5、"7" 或 false，`stop` 为 7、`["\n", 7]`、对象或 null。正对照带 `seed` -7、`frequency_penalty` -0.5、`stop` `["\n"]`。
- 预留：`stop` `["ab", "é"]`（1 + 2 + 2 字节）；`stop` "ab"（1 + 2）；工具的 `parameters` 嵌套 3,000 层（1 + 25 + 10 + 3,000）。
- R4-03、R4-04 的两个新用例，见上表。

变异（`spec5.json` 10 个、`spec6.json` 1 个，在 `d8179cb` 上跑）：11 个全部被抓到，每个都由针对它的用例抓到。递归计数被嵌套 3,000 层的预留用例抓到；不查采样字段、不计 `stop`、只计列表形式的 `stop`、`seed` 收小数、把 true 当数、`stop` 列表收非字符串、`stop` 的 null 当作不写，各被对应的拒绝或预留用例抓到；当日已花只按本条目加总，被两个条目的用例抓到；最后一跳只看本次运行之后记下的未知运行，被新的 `spend_unknown` 用例抓到；判定拆成两条查询，只跑快照用例也被抓到。日志 `reports/runtime/t029-2-mutants/batch3/mutants.log`，SHA-256 `64416e021fd2a8b0ea9de2448e23264625279619ef97218982c116eb664e2dcc`；`batch4/mutants.log`，SHA-256 `cf1e6d22f3e142d0e706f6db902bc059424856a8130c2fa8bec80e431fd938f0`。

回归（`d8179cb`，tv-pg17）：五个测试文件 436 个通过，`reports/runtime/t029-2-mutants/five-5.out` SHA-256 `8eea8e6bd90a1ed6ea3d0e6849bb1a09d6267db3cbe03c245b2906457ade25f9`。

高、中级条数：7、5、6、5。第 4 轮比第 3 轮少，继续审。

## 第 5 轮

- 审核的提交：`334a23e...576a987`（effort xhigh）
- 结论：changes_requested；高 1、中 2、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T165108Z-r5.va7taE/review.json`，SHA-256 `cce78cc0c693a4671a8b05c0ac16eab777582d48b77ff25e19243d392a16385a`

| 编号 | 级别 | 问题 | 核实 | 处理（`f554762`） |
|---|---|---|---|---|
| R5-01 | 高 | 工具的 schema 可以只加容器（比如 `examples` 里的空对象），预留不变 | 成立：只计键与标量，`{}` 与逗号计 0；兼容服务常以 JSON 文本把 schema 交给模型 | `tools` 与 `response_format` 按紧凑 JSON（`ensure_ascii=False`，分隔符 `,` 与 `:`）的 UTF-8 字节数计，括号、引号、逗号、冒号与转义都算；仍用显式的栈，不递归。消息正文、`name`、按名字指定的函数名与 `stop` 仍按文字计（第 1 轮 R1-05） |
| R5-02 | 中 | 最后一跳的 `budget_exhausted` 用例把预算降成 0，最后一跳不计别的运行也能过 | 成立 | 新用例：预算 0.02，第一笔（上限 0.01）预留以后、发出之前，另一笔（上限 0.01，正好够）发出并按替身报的费用结算：0.015 时第一笔 `budget_exhausted`、替身只有另一笔、第一笔预留 0.01 结算 0；0.01 时（正对照）第一笔发出 |
| R5-03 | 中 | 预算与改价的验收只走替身，没走正式适配器的解析地址与写出 | 成立：ADR-036 验收原文“解析地址期间把预算降为 0，记录端点收到零次”“解析地址期间启用预算（价格未知）或改价，普通的 remote 调用零次写出” | 新用例走正式适配器与本地记录端点：记录（与预留）之后，在解析条目的主机名时把预算降为 0、设预算（价格未知）、改价，或在一笔费用未知的调用之后设预算：端点零次请求，原因分别是 `budget_exhausted`、`price_unknown`、`price_changed`、`spend_unknown`，预留留在记录上、结算 0；正对照设一个够用的预算，端点收到一次 |

跟进意见：替身的普通回答不受 `max_tokens` 限制，同第 2、4 轮，探测一片处理。

用例（`tests/security/test_egress_budget.py`）：

- `_json_bytes` 与 `json.dumps(..., ensure_ascii=False, separators=(",", ":"))` 的字节数逐一相等：空对象、空列表、空对象的列表、字符串、整数、负小数、null、嵌套 40 层、带转义与非 ASCII 键的对象。
- 预留的参数化用例改按紧凑 JSON 手写：`[FUNCTION]` 是 `len('[{"type":"function","function":{"name":"f"}}]')`；回复格式、按名字指定函数、嵌套 3,000 层的工具同样写出 JSON 原文再取长度。
- 成对的边界用例：输入每百万 1 美元、预算 0.01，`examples` 里 1,000 个空对象时请求正好 8,960 字节，发出、预留 0.01；1,001 个时 `budget_exhausted`。
- R5-02、R5-03 的新用例，见上表。

变异（`spec7.json`，6 个，在 `f554762` 上跑）：6 个全部被抓到。只计键与标量（不计容器）、字符串不计引号，被预留用例抓到；不计逗号，被 `_json_bytes` 与 JSON 相等的用例抓到；最后一跳把别的运行的已花当 0，或只按预留计，被 R5-02 的新用例（0.015）抓到；在解析主机名之前就做最后一次判定，被 R5-03 的新用例抓到。日志 `reports/runtime/t029-2-mutants/batch5/mutants.log`，SHA-256 `8124cf4d5ae34375ea82dbfcd11cdd269b93ef54e856e6770f969705c5e5190f`。

回归（`f554762`，tv-pg17）：五个测试文件 454 个通过，`reports/runtime/t029-2-mutants/five-6.out` SHA-256 `75c570a0acc9c0d33fe584160879772954c8770ad02364563b48c88f65ce0480`。

高、中级条数：7、5、6、5、3。继续审。

## 第 6 轮

- 审核的提交：`334a23e...3a87a02`（effort xhigh）
- 结论：changes_requested；高 0、中 2、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T171158Z-r6.ULnb6J/review.json`，SHA-256 `27c4f46f9aee389ef508c88302ed911c946464c1d02162937490e50b5c0408a1`

| 编号 | 级别 | 问题 | 核实 | 处理（`d1d2281`） |
|---|---|---|---|---|
| R6-01 | 中 | 工具与回复格式的白名单只查键名与 `name`，`description` 为 `{}`、`strict` 为字符串也放行 | 成立：服务端因类型不对回一个不带用量的 400 时，结算为未知，这笔预留一直占着当日预算 | `_named_function` 加上：写了 `description` 就是字符串，`strict` 是 true 或 false，`parameters` 与 `schema` 是对象 |
| R6-02 | 中 | 没有用例验证回复丢失的运行保留预留 | 成立：`fake-lost` 的用例只看状态、实际费用与词元数，结算若把预留清零也过 | 新用例：预算 0.01，价格已知的 `fake-lost` 条目一次上限 0.01 的调用：`connection_failed`，运行 `unknown`、预留 0.01、实际费用 null；随后同一工作区另一个条目的调用 `budget_exhausted`，预留与结算 0，替身只有第一笔 |

跟进意见：替身的普通回答不受 `max_tokens` 限制，同前几轮，探测一片处理。

用例（`tests/security/test_egress_budget.py`）：拒绝的写法加上函数的 `description` 为 `{}`、`strict` 为 "false"、`parameters` 为字符串，`json_schema` 的 `strict` 为 "false"、`description` 为 7、`schema` 为 `[]`；R6-02 的新用例见上表。

变异（`spec8.json`，5 个，在 `d1d2281` 上跑）：5 个全部被抓到。不查 `description`、`strict`、`parameters` 与 `schema`，以及只查 `parameters`，各被对应的拒绝用例抓到；结算把状态未知的运行的预留清零，被 R6-02 的新用例抓到。日志 `reports/runtime/t029-2-mutants/batch6/mutants.log`，SHA-256 `73dc268f50b577c090c88dd08230a5be9314f09dc7819bf345a4c59141e134f5`。

回归（`d1d2281`，tv-pg17）：五个测试文件 461 个通过，`reports/runtime/t029-2-mutants/five-7.out` SHA-256 `b040f41f912274c3cdeb24b4685bc4076d867f014bb127f07aca97f47cfc5867`。

高、中级条数：7、5、6、5、3、2。继续审。

## 第 7 轮

- 审核的提交：`334a23e...50511aa`（effort xhigh）
- 结论：changes_requested；高 1、中 2、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T173341Z-r7.A8aY4b/review.json`，SHA-256 `e47b8e426fdae3d11900c2e66556590bc128aa4f17855a230a053840e744e5ab`

| 编号 | 级别 | 问题 | 核实 | 处理（`0f404fd`） |
|---|---|---|---|---|
| R7-01 | 高 | 上限按紧凑 JSON 计工具与回复格式，出口发送却用 `json.dumps` 的默认分隔符（逗号、冒号后带空格） | 成立：`outbound.py` 写出的字节多于计入的字节；容器多的 schema 能超出预留 | 出口改按紧凑 JSON 写出（分隔符 `,` 与 `:`），与计数一致 |
| R7-02 | 中 | 没有用例验证实际费用低于预留时，下一笔能用上省下的余额 | 成立：把当日已花里的 `COALESCE(actual_cost, reserved_cost)` 改成取较大值，现有断言都过 | 新用例：预算 0.02，第一笔预留 0.02、按 `fake-cost-0.005` 结算；第二笔上限 0.015，正好够，发出 |
| R7-03 | 中 | 本机预算豁免的用例没有走嵌入，也没有已花 | 成立：ADR-036 验收原文“当日已花超过下调后的预算时，host 嵌入照常成功” | 新用例：先有一笔按 `fake-cost-0.05` 结算 0.05 的 remote 调用，预算下调到 0.01：下一笔 remote 调用 `budget_exhausted`；同一工作区的 host 嵌入发出，拿回 1,024 维的向量，预留与结算都是 0 |

跟进意见：同前几轮（替身的普通回答不受 `max_tokens` 限制），已记在 README，探测一片处理。

用例（`tests/security/test_egress_budget.py`）：

- 成对的边界用例走正式适配器与本地记录端点：输入每百万 1 美元、预算 0.01，工具 `examples` 里 2,000 个空对象、正文补到 8,960 字节时发出，端点收到的请求体正是紧凑 JSON（含 `"examples":[{},{},`，没有逗号或冒号后的空格），预留 0.01；2,001 个时 `budget_exhausted`，端点零次。
- R7-02、R7-03 的新用例，见上表。

变异（`spec9.json`，3 个，在 `0f404fd` 上跑）：3 个全部被抓到，各由针对它的新用例抓到：出口按默认分隔符写出、当日已花取实际与预留中较大的、host 嵌入在有预算时也走预留。日志 `reports/runtime/t029-2-mutants/batch7/mutants.log`，SHA-256 `71e16620529e2a0e949b18a441cfdbcb5e76af83c5638e511f7995d8c64e3480`。

回归（`0f404fd`，tv-pg17）：五个测试文件 465 个通过，`reports/runtime/t029-2-mutants/five-8.out` SHA-256 `389e617a773df09120c807c638961fe852411be35a6663bf2e2c32030a62cf1a`。

高、中级条数：7、5、6、5、3、2、3。第 7 轮没有比第 6 轮少；第 8 轮是最后一轮，没有通过就停审，做收口复核。

## 第 8 轮

- 审核的提交：`334a23e...4872086`（effort xhigh）
- 结论：changes_requested；高 0、中 3、低 0；没有跟进意见
- 原始结果：`reports/runtime/codex-review-20261204T175627Z-r8.UZC2bC/review.json`，SHA-256 `9d5f0e0b7fd494f46174c1c64c312ae5bdfbe9dd36bcdf1f85e1f718678099e1`

| 编号 | 级别 | 问题 | 核实 | 处理（`757e29a`） |
|---|---|---|---|---|
| R8-01 | 中 | 等锁用例分不出预算按哪一天核对：把 `TODAY` 的日期条件改成 `now()`，同一天里照样通过 | 成立：第 5 条原文“读取与核对时的‘当天’取执行那条语句的时刻（`statement_timestamp()`），不是事务开始的时刻：等锁跨过午夜的请求，看到的是新的一天”；现有的午夜用例挪的是历史运行，不是请求自己的时刻 | 新用例用可控的时钟：测试库的 `clock` schema 里有 `now()` 与 `statement_timestamp()`，返回真实时间加 `clock.shift` 的偏移；只有测试专用引擎的连接把 `clock` 排在 `pg_catalog` 前面（启动参数 `search_path`，`RESET ALL` 之后仍在）。偏移让午夜落在 2 秒以后；前一天一分钟前的运行花光了 1.00 的预算，新的一天什么都没花。调用的事务在午夜之前开始（断言），等设置行到午夜以后 0.5 秒才放开：调用发出，记在新的一天 |
| R8-02 | 中 | 没有用例验证条目改成 host 或被删除以后，它当天花掉的仍算在当日已花里 | 成立：第 5 条原文“条目后来改成 host、改了身份或被删除，它当天已经花掉的都不变” | 新用例（参数化）：预算 0.01，一个条目按 `fake-cost-0.01` 花光；把它改成 host，或删除（运行留下，条目为 null）；另一个 remote 条目的调用 `budget_exhausted`，预留与结算 0，替身没有新增调用 |
| R8-03 | 中 | 结算用例的默认 `max_tokens` 是 16，却要替身报 18 个输出词元；替身以后遵守上限时这些用例会失败 | 成立 | `made()` 的默认 `max_tokens` 改为 64（替身的固定回复至多 38 字节）；8 MiB 回复边界的两个用例显式申请 `max_tokens` 为 8 MiB |

用例：`tests/security/test_egress_budget.py`（R8-01、R8-02），`tests/security/test_egress_settlement.py`（R8-03）。

变异（`spec10.json`，3 个，在 `757e29a` 上跑）：3 个全部被抓到。当日已花按事务开始的日子筛选（`now()`），以及运行记成事务开始的时刻，被跨午夜的用例抓到；当日已花只算现在仍是 remote 的条目的运行，被 R8-02 的新用例抓到。日志 `reports/runtime/t029-2-mutants/batch8/mutants.log`，SHA-256 `aac38587a0d523359680503114d9bb7269dcbad8dc14b97e83bb367c31062ace`。

回归（`757e29a`，tv-pg17）：五个测试文件 468 个通过，`reports/runtime/t029-2-mutants/five-9.out` SHA-256 `cc1bf188aa97a4a8e699868b2e28cd9ad494a45eb6035942f037c5bb58309e44`。

高、中级条数：7、5、6、5、3、2、3、3。八轮用完，按规则停审，对第 8 轮之后的修复（`4872086...757e29a`）做收口复核。

## 收口复核：没有通过

- 审核的提交：第 8 轮之后的修复差异（`4872086...757e29a`，effort xhigh）
- 结论：changes_requested；高 0、中 2、低 0；没有跟进意见
- 原始结果：`reports/runtime/codex-review-20261204T182112Z-rclosing.lrZBBn/review.json`，SHA-256 `d7b9a55b53bdf1d4eb21d6324bb6524af2418af1eeb51809adcc2bba95e4459b`

| 编号 | 级别 | 问题 | 核实 | 处理（`9965488`） |
|---|---|---|---|---|
| R8-01-C | 中 | 跨午夜用例在 Python 里给数据库返回的本地时间加偏移：会话时区跨过夏令时切换时，循环要多持锁一小时，调用先超时；建连或等锁超过预设的 2 秒，事务开始在午夜之前的断言也会让正确实现失败 | 成立：带时区的 `datetime` 在同一时区里相减不计夏令时；2 秒是假设，不是测出来的 | 不再预设偏移，也不再循环：调用等设置行时，按持锁连接的 PID（`pg_blocking_pids`）在 `pg_stat_activity` 里找到被它挡住的那个会话（断言恰好一个），取它的 `xact_start` 与库里的当前时刻，换成 UTC 再算；两者的中点映射成午夜，偏移与前一天一分钟前花光预算的运行提交后立即放锁。断言事务开始在偏移后的午夜之前、当前时刻在午夜之后；其余断言不变（调用发出、替身收到一次、预留 0.01、记在午夜以后） |
| R8-02-C | 中 | 改成 host 的用例只改了 `location`，条目的价格还是 remote 的 | 成立：ADR-036 第 3 条要求 host 条目的两项价格都是 null；汇总若错误地跳过“条目仍在、现价为空”的运行，原用例两组都会通过 | 同一条 UPDATE 把 `capabilities.prices` 的 `input`、`output` 都设为 JSON null；被拒与替身只收到一次调用的断言不变 |

用例：`tests/security/test_egress_budget.py`。

变异（`spec11.json`，4 个，在 `9965488` 上跑）：4 个全部被抓到。当日已花按事务开始的日子筛选（`now()`），以及运行记成事务开始的时刻，被改写后的跨午夜用例抓到；当日已花只算现在仍是 remote 的条目的运行，被改成 host 的一组抓到；当日已花跳过现价为空的条目的运行（新增），整份文件跑时先被解析地址期间启用预算（价格未知）的用例抓到，单独跑 R8-02 的用例时被改成 host 的一组抓到、删除的一组照常通过（`spec11b.json`，日志 `reports/runtime/t029-2-mutants/batch9b/mutants.log`，SHA-256 `d19d2c7d2c92cfb5b569b044f07cdc42685eca27e939a4a496696d0dc07a8f89`）。日志 `reports/runtime/t029-2-mutants/batch9/mutants.log`，SHA-256 `87cbb5333662d00078649e648ea3ec8d42e30c9643983e4b5de33279fc9e1d93`。

回归（`9965488`，tv-pg17）：五个测试文件 468 个通过，`reports/runtime/t029-2-mutants/five-10.out` SHA-256 `163a0a00960aa8726924c0f64d2f201ad2cc02132dcd5486e49f2c1eebc44a84`。

按停审以后的做法，修复后只复核修复差异（`757e29a` 之后），最多 5 次。

## 收口复核之后的复核，第 1 次：没有通过

- 审核的提交：收口之后的修复差异（`757e29a...31a4a11`，effort xhigh）
- 结论：changes_requested；高 0、中 1、低 0；没有跟进意见
- 原始结果：`reports/runtime/codex-review-20261204T184534Z-rclosing.aY8vVp/review.json`，SHA-256 `8c6a6502f9aaa7bc4e37463b716c13a6512fd6e8a020fb263ab643cee0881c6a`
- 复核认可的：改成 host 时清空两项价格的修复（R8-02-C）；跨午夜用例不再受夏令时与固定 2 秒的影响。

| 编号 | 级别 | 问题 | 核实 | 处理（`c285bde`） |
|---|---|---|---|---|
| R8-01-C-1 | 中 | 跨午夜用例先用 `waiting_on_a_lock` 在整个 `pg_stat_activity` 里找等锁且语句含 `FOR NO KEY UPDATE` 的会话，再按持锁连接的 PID 只查一次：同一实例上别的会话正等这种锁时，前者提前返回，后者查到零行，正确的实现也会失败 | 成立：`waiting_on_a_lock`（`tests/security/test_egress.py`）不分会话 | 两次检查合成一次带时限的轮询（至多 10 秒）：同一条查询只取等锁（`wait_event_type = 'Lock'`）、语句含 `FOR NO KEY UPDATE`、被持锁连接的 PID 挡住（`pg_blocking_pids`）的会话，查到为止；断言恰好一个，偏移用同一行的 `xact_start` 与 `clock_timestamp()` 算 |

变异（`spec12.json`，2 个，在 `c285bde` 上跑）：2 个全部被抓到：当日已花按事务开始的日子筛选（`now()`），以及运行记成事务开始的时刻，都被改写后的跨午夜用例抓到（只跑这一条）。日志 `reports/runtime/t029-2-mutants/batch10/mutants.log`，SHA-256 `d8106430c643c14c697ffa6fa77f3d5ec0076ed0c4f337d908a3cfd3cd38acf4`。

回归（`c285bde`，tv-pg17）：五个测试文件 468 个通过，`reports/runtime/t029-2-mutants/five-11.out` SHA-256 `199a292b2757f303d2ed2007c5756b8fba6bfb5b3d8b7ee1b6b3ef67f8841a2a`。

干扰核对（`c285bde`）：另一个会话先持有咨询锁，第二个会话等它，语句里带着 `FOR NO KEY UPDATE`（原来的 `waiting_on_a_lock` 会把它当成调用已经就位）；这时跑跨午夜用例，通过。脚本 `reports/runtime/t029-2-mutants/decoy.py`，输出 `decoy.out` SHA-256 `ab9d78d9ac9cf6cd62d9d9f30b25ae086e1966e54e14e970ddcb8dc629f61a08`；结束后库里没有留下那两个会话与咨询锁。

修复后只复核这次的修复差异（`31a4a11` 之后），这是第 2 次（至多 5 次）。

## 收口复核之后的复核，第 2 次：通过

- 审核的提交：第 1 次复核之后的修复差异（`31a4a11...b3e6f5d`：`c285bde` 的修复与本记录），effort xhigh
- 结论：pass；高 0、中 0、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T190821Z-rclosing.H7EdJn/review.json`，SHA-256 `86232130eb033b5f86f8507fd3ebe78f7cd676ad44a4fe78435786cb9857fdf5`
- 审核没有核对的：只读环境没有复跑 PostgreSQL 回归、变异与干扰核对（结果见上一节）。
- 跟进意见（范围外，不在本片改）：`tests/security/test_egress_budget.py` 里先前就有的等锁用例（如“记录调用要等设置行”那一组）仍用 `waiting_on_a_lock` 匹配整个实例；同一实例上无关的锁等待可能让它提前返回。可以同样按持锁连接的 PID 筛选。记在 README 的后续待办里。

高、中级条数：各轮 7、5、6、5、3、2、3、3；收口复核 2，复核第 1 次 1，第 2 次 0。

第 2 片审核结束：八轮用完后停审，收口复核不通过，修复后第 2 次复核通过。受审的最后提交是 `c285bde`；之后只有这份记录、证据说明 `README.md`、合并主分支、`.ai/state.json`、`tasks/BACKLOG.json` 的任务状态与 `MANIFEST.json`，没有代码与测试。
