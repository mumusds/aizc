# T029 模型可插拔与预算：证据

T029 按 ADR-036 实现模型条目的价格、费用上限、预算、密钥与探测，以及替身模型。ADR-036（PR #48，合同与最小实现）已进 main；T029 按下面的分片逐片开 PR、逐片合并。M1 剩下的 T053、T002 都排在 T029 后面。

## 分片

1. 替身模型、每个角色必须有的输出、运行的结算与用量（ADR-036 第 4、9、10 条）。
2. 费用上限、预留与每日预算：记录与最后一跳两次核对，`price_changed`、`day_changed`、`spend_unknown`，`n`、`best_of` 的检查（第 3、5 条）。
3. 模型密钥的加密存储与 HTTPS（第 1、2 条；后端新增 PyNaCl）。
4. 探测：`testAIProvider` 入队、`ai_probe` 任务、授权余额、写回（第 6 条）；setAISettings 对替身条目的 422（第 10 条）。
5. 模型设置页的界面：先写界面的 ADR（第 12 条），再做界面。
6. G5 的入口（护栏，人合并，第 12 条）。

- **审核记录**：第 1 片 `reports/evidence/T029/review-1.md`；第 2 片 `reports/evidence/T029/review-2.md`；第 3 片第 1 小片 `reports/evidence/T029/review-3.md`；第 2 小片 `reports/evidence/T029/review-3b.md`；第 3 小片 `review-3c.md`；第 4 片 `review-4a.md`、`review-4b.md`、`review-4b2.md`、`review-4c1.md`、`review-4c2a.md`、`review-4c2b.md`、`review-4c3a.md`、`review-4c3b.md`、`review-4c3c.md`；跟进小片 `review-role.md`；ADR-041 `review-adr041.md` 与它的执行计划用例 `review-runs-job-plan.md`；第 5 片的合同 ADR-042 `review-adr042.md`，界面 `review-5a.md`、`review-5b1.md`、`review-5b2.md`、`review-5b3.md`、`review-5b4.md`、`review-5c.md`、`review-5d1.md`、`review-5d2a.md`、`review-5d2b.md`，端到端 `review-5e.md`、`review-5e2.md`；第 6 片 `review-g5.md`。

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

## 第 3 片第 1 小片做了什么

第 3 片（模型密钥）分三小片：主密钥与加密（本小片）；`setAISettings` 接受 `api_key`；出口最后一跳解密并发出。

- `backend/app/config.py`：`app_config.json` 可选的 `secret_key`，32 个字节的标准 Base64，带填充、44 个字符，而且必须是这 32 个字节唯一的 Base64 写法（末位多出的比特为 0）；不写这个键就是没有主密钥，写了（包括写成 null）而不合规就拒绝启动，错误只写键名与错误类型，不写值。读出的字节在 `AppConfig.master_key`，`repr` 不显示。
- `backend/app/ai/keys.py`：
  - 关联数据：前缀 `techvault:provider-key:v2`，然后工作区 id、条目 id（都按 UUID 的标准小写写法）、`location`、`provider_type`、`base_url`，每项先写 4 字节大端的 UTF-8 字节长度，再写字节本身。
  - 加密：libsodium 的 `crypto_aead_xchacha20poly1305_ietf`（PyNaCl 的绑定）；存储格式是版本字节 `0x01`、24 字节随机 nonce、密文。解不开（主密钥不同、关联数据不同、密文损坏、格式字节不对、长度不在 41 到 4137 字节之间）一律是 `Unreadable`，不带任何内容；超长的在切片与解密之前就拒绝。
  - `key_mac`：用 `crypto_kdf` 从主密钥派生 32 字节子密钥（上下文 `pkeymac1`，子密钥编号 1），以它为密钥对模型密钥做 32 字节的 `crypto_generichash`，存成小写十六进制。`cipher_digest` 是密文的 SHA-256，小写十六进制。
  - 密钥的字符规则：至多 4096 个 `!` 到 `~` 的字符，整串匹配（末尾的换行也不放过）；保存与最后一跳以后都用这一条。不合规的密钥不加密、不算摘要。
- ADR-036 留给实现的细节，本小片这样定：子密钥编号 1；子密钥与摘要都是 32 字节；`key_mac`、`cipher_digest` 存十六进制；关联数据里的 id 按 UUID 的标准写法。
- PyNaCl 1.6.2 没有绑定 `crypto_kdf`。libsodium 的 `crypto_kdf_derive_from_key` 就是一次带盐与个性化参数的 BLAKE2b（以主密钥为密钥，子密钥编号的 8 字节小端写法作盐，上下文作个性化参数，消息为空），PyNaCl 绑定了这个 BLAKE2b，所以子密钥用它算，仍是 libsodium 的函数，不自己实现密码算法。单元测试用系统 libsodium 1.0.18 自己的 `crypto_kdf_derive_from_key`、`crypto_generichash` 与 `crypto_aead_xchacha20poly1305_ietf_encrypt` 算出的已知答案核对（脚本 `reports/runtime/t029-3-mutants/sodium_vectors.py`，经 ctypes 调用系统库，不经 PyNaCl）。
- 后端新增依赖 PyNaCl 1.6.2（ADR-036 第 1 条），按 `exclude-newer` 解析。

## 第 3 片第 2 小片做了什么

`setAISettings` 接受 `api_key`（ADR-036 第 1、2 条），审核记录 `reports/evidence/T029/review-3b.md`。

- 四种写法：不写或为 null 保留已存的密钥；`location`、`provider_type`、`base_url` 任何一项变了而没给新的非空密钥，已存的密钥（连同 `key_mac`、`cipher_digest`、`key_unreadable`，密文已丢失而只剩 `key_mac` 的也一样）作废；非空字符串加密后替换；空字符串删除。只有 remote 条目能带密钥，host 与 connector 的行原样保存时，在接口之外写进的密钥一并清掉。
- 加密：关联数据取保存后条目的工作区、id、`location`、`provider_type`、`base_url`；同时写 `key_mac` 与 `cipher_digest`，清掉 `key_unreadable`。请求里的密钥与已存的相同（摘要相同）、去向没变、密文完好时，保留原来的密文，`version` 不变；有标记、密文与 `cipher_digest` 不符或密文已丢失时，重新加密修复。
- 只走 HTTPS：带密钥（新填的或已存的）而地址是 `http://` 的 remote 条目 422（`base_url`）。例外是按 ADR-030 第 2 条原样带上、地址已不被接受的条目：它只能原样带回，最后一跳以 `bad_url` 拒绝它的地址，所以不挡保存（第 2 轮 R2-02，文档矛盾见审核记录）。
- 没有 `secret_key` 而请求带非空密钥：先报密钥自身的 422（只有 remote 能带、字符规则、只走 https），再 503 `encryption_unavailable`，什么都不保存；依赖条目对应的 422 不在它之前（第 2 轮 R2-03、第 3 轮 R3-02）。
- 重发同一份保存：带 id 的先占住各自的条目；带非空密钥的按写入字段（含价格）与 `key_mac` 对应到 `(created_at, id)` 最早的一条；不带密钥的再对应到剩下的。新条目的 `created_at` 取插入那一刻与本工作区最晚的 `created_at` 加 1 微秒中较大的一个，所以重发的对应与第一次相同，事务等锁、时钟回拨也一样。
- 密钥不进响应、日志与错误：接口只给 `api_key_configured`。
- 规模：本小片手写 Python 超过“尽量不超过 400 行”（产品代码约 150 行，测试约 475 行），写入规则、重发映射与修复路径相互依赖，没有拆（第 2 轮 R2-05）。

## 第 3 片第 3 小片做了什么

出口最后一跳解密模型密钥，以 `Authorization: Bearer <密钥>` 发出（ADR-036 第 1 条）。审核记录 `reports/evidence/T029/review-3c.md`：五轮（高、中级 6、4、3、3、3）以后停审，收口复核与之后的再次复核见那里。

- `backend/app/ai/egress.py`：
  - 最后一次判定在锁住条目时读密文与 `key_mac`，都有长度上限：超过任何密钥能封出的 4137 字节的密文、超过 64 个字符的 `key_mac` 都不读出，前者只读它的 SHA-256。
  - 关联数据取锁住的条目当前的工作区、id、`location`、`provider_type`、`base_url`。
  - 有密文，或 `capabilities` 里有 `key_mac` 键（值为 JSON null 也算），条目就算持有密钥。下面几种情况一律 `key_unreadable`：解不开、密文已丢、没有主密钥、解出的密钥为空或不合规、摘要与 `key_mac` 不符（密文被换回轮换之前的）。这时零次发出，运行记为 failed，并在结算的事务里给条目记下 `key_unreadable` 标记（一次调用至多取三次池连接）。
  - 标记只在条目仍持有被试的那份时写，期间重新填写或删除的密钥不受影响。`capabilities` 不是 JSON 对象的，换成只有标记的对象。
  - 持有密钥而地址是设置接口收得下的 `http://` 地址：记录调用时就以 `insecure_transport` 拒绝，什么都不连。最后一跳解密之前再判一次，覆盖记录之后才放进去的密钥。地址设置接口收不下的，在最后一跳报 `bad_url`。
- `backend/app/ai/outbound.py`：
  - 主机名取地址里写下时的样子，按 UTS #46 非过渡规则变成浏览器到的 ASCII 名（`links.ascii_host`），DNS 查询、证书核对与 `Host` 都用它。每个 `xn--` 标签再按 IDNA 2008 检查，浏览器拒绝的名字（例如上下文不对的零宽不连字）一律 `bad_url`；表情符号的名字浏览器收，这里也拒绝。
  - TLS 上下文由出口为每次 https 调用自己建，核对证书与主机名。`trust` 参数只给测试传信任的 PEM 文件；文件加载不了时报 `connection_failed`，未发出，费用 0。
  - 两方（调用方与 `sending`）的请求头都只收普通 `dict`，逐项检查：
    - 名字与值合规；
    - 同一方同名的头（不分大小写）只能有一个；
    - `Host`、`Content-Length`、`Transfer-Encoding`、`Connection`、`Content-Type` 归传输层；

    不符合的都是 `bad_header`。凭据只走 https，否则 `insecure_transport`。`sending` 给的头替换调用方同名的头。
- 密钥不进运行记录、日志与错误。
- 规模：本小片手写 Python 超过“尽量不超过 400 行”（产品代码约 200 行，测试约 600 行），超出的是审核各轮要求补的用例，没有拆。

## 第 4 片第 1 小片做了什么

`testAIProvider`（`POST /api/v1/settings/ai/test`）与 `ai_probe` 任务入队（ADR-036 第 6 条的请求、不入队的错误与入队）。审核记录 `reports/evidence/T029/review-4a.md`：第 4 轮通过（高、中级 5、1、1、0）。第 4 片还有两个子片：worker 执行探测（每次尝试前的判定、带 `job_id` 的运行与预留、结果与重试），以及最后一跳锁任务行的核对、租约回收的收尾与 `capabilities.probe` 写回。在那之前，入队的探测一直排队，`AIProvider.healthy` 与 `last_checked_at` 仍为 null。

- 请求：`allow_billable` 只能是 JSON 的 `true`（1 与 1.0 都是 422）；`max_cost` 0 到 1 美元，至多两位小数（与每日预算同一个读法）；`provider_version` 是 64 位小写十六进制；`Idempotency-Key` 必填；权限 `settings:admin`。
- 同一工作区、同一幂等键的请求取事务级咨询锁排队，取得锁之后先复核凭据（等待期间吊销或过期：401），再找已有的探测任务：同一份请求（条目、美分、version）重放原收据，不看条目现状；另一份 409 `idempotency_conflict`。
- 没找到才查条目：404；422（`body.provider_id`：停用，生成条目而工作区 AI 关闭，connector，实例撤下的 host，remote 价格未知或价格使一次尝试的上限算不成金额）；422（`body.max_cost`：一次尝试的上限精确地大于 `max_cost`，相等放行）；409 `provider_changed`。所有 422 先于 409。host 条目不按 `max_cost` 判；remote 而不生成的条目没有上限，照常入队（出口拒绝它的调用，探测会失败）。
- 入队：`ai_probe`，`max_attempts` 3，载荷是条目 id、确认的 version、`max_cost` 的美分、发起人，去重键 `ai_probe:<Idempotency-Key>`；任务队列的指纹字段增加 `hex64`。
- `version`（getAISettings 与本接口共用）对价格取库里已存数字的精确金额（规范写法：`1.50` 与 `1.5` 相同；不经过双精度，也不按 Decimal 默认 28 位舍入），其他 JSON 值取文本。这改变了带价格条目的 version 值：升级前打开的确认框提交时要重新确认一次。

## 第 4 片第 2 子片前一半做了什么

出口对探测尝试的判定与记录（ADR-036 第 6 条“每次尝试发送之前的判定”）。审核记录 `reports/evidence/T029/review-4b.md`：5 轮后按收敛检查停审，收口复核之后的第 1 次复核通过（高、中级 6、3、2、2、3，收口 1，复核 0）。worker 的处理器在后一半（4b-2）；在那之前出口还没有调用方传 `Call.probe`，入队的探测仍一直排队。

- 条目指纹移到 `backend/app/ai/fingerprint.py`，getAISettings、testAIProvider 与出口共用。存的价格与 `key_mac` 读进来都有上限：价格是 JSON 数字时先在数据库里去掉小数部分末尾的零，256 个字符以内照原样，更长的由数据库算 SHA-256，读出来是 `{"sha256": 摘要}`，与任何短值都不同（第 5 轮 R5-01）。合法条目的指纹不变。
- 探测尝试（`Call.probe`：任务、租约令牌、确认的 version、`max_cost`、调用时限）在决定的事务里：先锁设置行（remote），再锁任务行（`FOR UPDATE`），另一条语句按数据库当前时间核对租约，不通过就 `lease_lost`，什么也不记；然后看这个任务已有运行的 `probe_outcome`，已有 `ok` 或 `failed` 就抛 `ProbeSettled`，什么也不发、不记（先于查条目：条目删掉以后运行还在）。
- 条目被删或指纹不符记 `provider_changed`，盖过其他拒绝原因。
- remote 尝试先核对授权余额（`max_cost` 减各次运行的 `COALESCE(actual_cost, reserved_cost)`，每笔至多算 2 美元，不会溢出），再核对当日预算。余额不够而同一任务有在途运行（`reserved` 或 `running`，在它自己的调用时限加 60 秒以内）时 `probe_waits`，什么也不记。host 条目不核对余额与预算。
- 运行记下 `job_id`、自己的调用时限 `call_timeout` 与 `probe_outcome`：预留时 `none`，结束时按 ADR 分类（`ok`；`failed` 是 4xx、回复不合规、出口因条目或工作区的设置拒绝；其余 `none`，含 `bad_payload`、`provider_changed`）。以 `ok` 或 `failed` 结束的运行同一条 SQL 记下数据库时间 `checked_at`，供 4c 写回检查时间。
- 这个任务的运行不论日期都读（数据库时钟回拨也不漏，第 3 轮 R3-01）。按任务定位运行的索引要改合同，见 ADR-041（PR #70，人合并）；合并之前探测的判定按工作区扫描运行，只影响探测本身与它持设置行的时间。

## 第 4 片第 2 子片后一半做了什么

worker 执行探测任务（ADR-036 第 6 条“结果”与“等待不消耗发送尝试”）。审核记录 `reports/evidence/T029/review-4b2.md`：4 轮后按收敛检查停审（高、中级 4、3、3、3），收口复核 1 个中级（只关于用例），收口复核之后的第 1 次复核通过。

- `backend/app/ai/probe.py` 的 `handler(config)` 是 worker 的处理器，`backend/app/cli.py` 把它注册给 `ai_probe`。每次尝试以入队的用户身份读条目的角色，构造合成请求（生成：`ping` 与 `max_tokens` 1；嵌入：`ping`；重排：`ping`），经出口发送。
- 结果：运行 `ok` 任务成功，`failed` 任务失败、不重试，`none` 重试。出口的 `provider_changed`、`max_cost_exhausted`、`budget_exhausted` 让任务失败；最后一跳的 `price_changed`、`entry_changed`、`entry_not_found` 也以 `provider_changed` 结束。已有确定结果的运行（`ProbeSettled`）直接收尾，不再调用。
- 等待：`probe_waits` 与 `role_changed`（请求所用的角色与条目当前的不同）在同一次领取里每秒重新判定，期间不持数据库锁、心跳续租、`attempt` 不变。到 `WAIT_BOUND`（调用时限 30 秒、宽限 60 秒，再加 30 秒）仍在等：前几次领取按一次失败的尝试重试，最后一次领取什么也不写回，留给回收器。
- 以成功以外的方式结束之前，重读任务的运行（与出口共用 `PROBE_RUNS`）：已有 `ok` 以成功收尾，已有 `failed` 以失败收尾。最后一次领取要以重试收尾、同一任务还有在途的运行时，在同一次领取里等它的结果，不再发送。
- worker 新增两样：`Drop`（什么也不写回），以及 `Handler.keeps_outcome`（任务自己的记录保存着结论：写回抛出异常就再写一次同一结果，仍不行就留给租约，不记 `handler_error`）。看到租约丢失、出口报 `lease_lost`、最后一次领取抛出异常，都 `Drop`。数据库角色不安全时直接抛给 worker 的致命路径。
- 出口：`Probe` 带上请求所用的角色（不同就 `role_changed`，`none`，什么也不发）；`Blocked` 带上这次运行的 `probe_outcome`。
- 替身的生成输出不超过请求的 `max_tokens`（按 UTF-8 字节截成完整字符，0 时内容为空），所以探测的 `max_tokens` 1 在上限之内。

## 第 4 片第 3 子片第 1 部分做了什么

探测尝试的最后一跳锁任务行，结算锁任务行（ADR-036 第 6 条“写出之前再核对一次”）。审核记录 `reports/evidence/T029/review-4c1.md`：5 轮后按收敛检查停审（高、中级 4、4、3、3、3），收口复核 2 个中级，修复后第 1 次复核 2 个中级（1 个修复，1 个写为下面的已知边界），第 2 次复核通过。

- 最后一跳（`egress._decided_again`）：探测尝试在设置行之后取任务行 `FOR SHARE`，持有到请求写完。探测自己的检查（`_probe_checks`）每一项都在能判定时立刻判定，先于等待后面的锁：任务行取得后核对租约与同一任务其他运行的确定结果（有就不发送，本次运行记 `probe_settled`、`none`、结算 0，任务按那条运行收尾）；条目行取得后再核对一次租约，然后核对条目存在与指纹（不同就 `provider_changed`，先于其他一切拒绝）。remote 条目按任务各次运行的 `COALESCE(actual_cost, reserved_cost)` 重算授权余额，放不下是 `max_cost_exhausted`。取齐所有锁之后再核对一次租约，并得到租约还剩的秒数，换成本进程时钟上的终点（从发出语句之前算起）：交出请求头之前、写出方开始写出之前（`ready()`，正式适配器与替身都调用；替身在接收请求的线程里调用）已到终点就 `lease_lost`，不写出。最后那次租约核对之后得到的拒绝（例如密钥解不开），若租约已到终点，也改为 `lease_lost`。
- 进入最后一次判定之前就结束、什么都没写出的尝试（出口拒绝，如 `address_not_allowed`；或没连上）补做探测自己的检查（单独的事务，5 秒之内，不读密钥、不核对地址与策略）：查到的 `provider_changed`、`entry_not_found`、`lease_lost` 或其他运行的确定结果优先于原来的原因；检查通过、到时或期限之后才查到，原来的原因不变；检查出错时先按原来的方式记下运行再抛出；发现数据库角色不安全时什么也不写，原样抛给 worker。
- 结算（`egress._finish`）：探测的运行在设置行之后、写 `ai_runs` 之前取任务行 `FOR NO KEY UPDATE`，所以等正在写出的最后一跳。
- `outbound.post_json` 新增可选参数 `ready`：在最后一次判定的锁里、核对完请求头与期限之后、开始写出之前调用，它抛出的拒绝与 `sending` 的一样，什么都没写出。

## 第 4 片第 3 子片第 2 部分前一半做了什么

探测任务在任务行锁下按它的运行收尾：worker 的失败写回与租约回收器（ADR-036 第 6 条“任务的终态由当前持有租约的 worker 或回收器按上面的规则决定”“回收器同样等待”）。审核记录 `reports/evidence/T029/review-4c2a.md`：5 轮后按收敛检查停审（高、中级 3、2、1、1、1），收口复核 1 个中级，修复后第 1 次复核通过。

- `jobs`：任务类型可以声明 `ends`，返回 `Verdict`（`succeeded`；`failed` 带错误码，可带 `under_way`；`waiting`）。失败写回（`fail`）先锁任务行，在同一个事务里问它：成功就让任务成功；失败让可重试的失败不再重试、以运行的错误码失败（最后一次尝试也一样）；不可重试的失败保留处理器自己的错误码。回收器只对最后一次租约过期的任务问它，先 `SKIP LOCKED` 锁住仍是同一租约、已过期的任务行（别处持有就留到下一轮，完全不等）：成功、失败带码照办；`waiting` 或带 `under_way` 的失败留到下一轮；没有结论是 `lease_expired`。一个类型不能同时有 `when_failed` 与 `ends`。
- `ai_probe` 的 `ends`（`probe._ends`）用出口的 `PROBE_RUNS` 读运行：有 `ok` 就成功；有 `failed` 就失败（第一条失败运行的错误码），另有调用时限加宽限期以内的在途运行时带 `under_way`，回收器等它；只有在途运行是 `waiting`。
- 结算一条探测运行先锁任务行（4c-1），所以处理器最后一次读运行之后才结算的运行，写回看得到：4b-2 写明的那个窗口关上了。

## 第 4 片第 3 子片第 2 部分后一半做了什么

探测任务以确定的结果结束时，把结果写回条目的 `provider_configs.capabilities.probe`（ADR-036 第 6 条“写回”）。审核记录 `reports/evidence/T029/review-4c2b.md`：5 轮后按收敛检查停审（高、中级 4、3、2、2、3），收口复核 3 个中级，修复后第 1 次复核 1 个中级，第 2 次复核通过。

- `jobs`：有 `ends` 的任务类型还可以声明 `ended`（没有 `ends` 时注册被拒绝）。任务最终结束时，在结束它的同一个事务里、持有任务行锁、任务行已写成终态之后调用：`complete` 在成功之后，`fail` 在转换结果不是重试时，回收器在确实改了任务行之后。`ended` 抛出就让这次结束整体回滚。
- `ai_probe` 的 `ended`（`probe._record`）：任务以 `provider_changed` 结束时不写。否则取这个任务的运行里、结果与任务终态一致、`checked_at` 是固定时刻的第一条（`DECIDED`）；没有就不写，条目的健康状态保持原样。然后取条目的锁、按 `app.ai.fingerprint` 重新算指纹，不等于载荷里的 `provider_version` 就不写。`RECORD` 写入是否正常、检查时间、任务 id、运行 id、指纹五项。检查时间是运行记下的原文，只在 PostgreSQL 里转成 `timestamptz` 比先后，因为有的时刻放不进 Python 的 `datetime`。只在已存的 `(checked_at, run_id)` 更小时覆盖；已存的不是这里写的形状就算更旧；`capabilities` 本身不是对象时换成 `{}`。
- 取锁在等待上限内轮询：上限是调用时限加 5 秒，事务里已经设了更短的 `lock_timeout`（回收器的 200ms）就用它。每次先试 `LOCK TABLE provider_configs IN ROW EXCLUSIVE MODE NOWAIT`，再试锁条目行 `FOR NO KEY UPDATE NOWAIT`。只有锁被占用（`55P03`）且没到截止时间才回到保存点（同一个保存点，放掉这次取到的锁）、退避后再试；退避醒来已过截止时间就不再尝试，所以没有一次尝试在截止时间之后开始；到了截止时间，最后一次的 `55P03` 原样抛出，这次结束回滚，worker 再写回一次，之后交给租约与回收器。其他错误（包括取消与语句时限的 `57014`）原样抛出。数据库里不发生锁等待，所以几个持有者先后释放、表锁与行锁分开被占、连接的 `statement_timeout` 比上限短，都不会让写回超过上限或中断回收器的一轮。
- `worker.py` 的模块说明补上过期任务留在 `running` 的第二种情况：回收器等不到条目的锁，留到下一轮。

## 第 4 片第 3 子片第 3 部分前一块做了什么

条目显示它最近一次探测的结果（ADR-036 第 6 条：`AIProvider.healthy` 与 `last_checked_at` 只在 `probe` 的指纹等于条目当前的指纹时才给出，否则为 null），并串起 T029 的整体验收。审核记录 `reports/evidence/T029/review-4c3a.md`：第 2 轮通过（高、中级 3、0）。

- getAISettings（setAISettings 的响应同）：`capabilities.probe` 合乎写回写下的形状（与写回共用 `probe.WRITTEN_RESULT`）时，数据库把检查时间换到 UTC，UTC 年份是 Python 的 `datetime` 表示得了的，才只取是否正常、UTC 的检查时间与指纹三项，其余的键不读。指纹不等于条目当前的指纹（之后改了模型身份、价格或密钥），两项都为 null，与从未探测一样。检查时间以 UTC 给出。
- 整体验收（`tests/security/test_ai_probe_api.py`）：testAIProvider 入队一个 remote 替身条目的探测，worker 用替身完成，收据的 `status_url` 显示 succeeded，条目显示正常，检查时间等于运行记下的时间。替身条目由管理员直接写入：setAISettings 对替身条目的规则在 4c-3b（4c-3b 起改为经 setAISettings 保存）。

## 第 4 片第 3 子片第 3 部分后一块做了什么

替身条目（ADR-036 第 10 条）。审核记录 `reports/evidence/T029/review-4c3b.md`：第 5 轮通过（高、中级 2、4、2、2、0）。

- `create_app` 多一个 `fake` 参数：测试构造应用时注册替身；生产入口（`techvault serve`、worker）都不传，也没有打开它的配置键。
- setAISettings：
  - 没注册替身时，新加的、启用的、改成替身的替身条目在 `provider_type` 422，新指向替身的路由槽位 422。已存的替身条目可以按 ADR-030 第 2 条对撤下 host 条目的规则原样带上并停用：名称与身份不变，`api_key` 为 null，`base_url` 要写出来。这样不挡保存（关掉外发的那次也一样），原来指向它的槽位可以不变。
  - 注册了替身时，remote 替身条目只能没有地址（`base_url` 为空）；host 替身照常要在实例的 `host_models` 里。从别的适配器改成替身、地址发空串时，空串就是替身的地址。
- 已存地址合不合规只有一条规则 `fake.address_taken`：remote 替身只认空串，其余认 `plain_http_url`。setAISettings 与出口共用它，出口最后一跳以 `bad_url` 拒绝带地址的 remote 替身。
- 指纹保持 main 的编码，已有条目的版本不变；remote 替身带地址时另加固定标记，与空地址的、与此前算出的版本都不同。
- 密钥只走 https：
  - 给 remote 替身的密钥在 `base_url` 422，先于没有 `secret_key` 的 503；
  - 保留已存密钥的条目，地址不是 https 就 422；
  - 已存密钥按出口的判据算：有密文，或有 `key_mac` 键（JSON null 也算），作废时也一样；
  - 出口对带密钥的 remote 替身，在记录调用时与解密之前判 `insecure_transport`。
- 整体验收改为经 setAISettings 保存替身条目，同一个 `Fake` 注册给应用与 worker。

## 第 4 片第 3 子片第 3 部分最后一块做了什么

运行不再锁住条目（ADR-036 第 7 条）。审核记录 `reports/evidence/T029/review-4c3c.md`：第 2 轮通过（高、中级 1、0）。

- setAISettings：只有嵌入档案锁住条目。被档案引用的条目改模型身份、删除都 409（档案的向量依赖模型）；只被运行引用的可以改身份，也可以删除。删除以后运行留着，`provider_config_id` 由外键置为 null，用的是什么模型看运行自己记下的 `result.model`；当日已花不变。
- 删除不再先查运行、先锁条目：删除本身等出口记录运行时持有的 `FOR KEY SHARE`，删除提交之后才记录的运行在出口锁条目那一步就找不到条目。
- `provider_in_use` 的文案改为只说嵌入档案，错误码不变。
- 名额的验收（`tests/security/test_egress_settlement.py`）：20 个 remote 替身条目各有运行，再加一个 422；删掉一个、加一个新模型，新条目经出口调用成功；只被运行引用的条目改模型名成功，旧运行仍记着旧名；被档案引用的条目删除、改模型仍 409。

## 第 5 片做了什么

模型设置页（ADR-042）。先写合同 ADR-042（分支 `agent/t029-models-ui-adr`，PR #78，叠在 ADR-041 的 #70 上，人合并）：设置的 `revision` 与 `If-Match`（不匹配 412）、实例本机模型清单 `host_models`、当日无上限的费用未知单独标出（`daily_spent_unbounded`）、探测的确认框与 `max_cost`、结果未知时的处理、模型页的文案键，以及原型（`design/web/app2.js` 的 `models()`）的对应补充。界面再拆成十一个小 PR，逐个叠放，每个都只动界面与它的测试（端到端的两个只改测试）：

- 5a 条目表（只读）：名称、位置、用途、模型与价格、状态（撤下、停用、正常与否，检查时间）；撤下条目与满 20 个的提示；读取的时限、离开页面与往返缓存。
- 5b-1 启停开关与本页的保存：整体写入、`If-Match`、只认 200、30 秒时限、412 重读、明确拒绝；结果未知时先问会话、读设置、按版本判定或重发，换了使用者或工作区就丢掉。
- 5b-2 删除（槽位置空，被嵌入档案引用时 409 `provider_in_use`）与“停用全部撤下的模型”。
- 5b-3 路由面板：AI 生成的总开关、两个生成槽位（仅内网的内容只列 host 与 connector 条目）、密文不用任何模型。
- 5b-4 每日预算一行与预算对话框：已花与预算，费用未知、无上限、已用完各一行说明；显示的设置记着它是哪个 UTC 日读到的，跨日就重读。
- 5c 添加与编辑云端模型（价格至多四位小数、只认 https、密钥只在填了时发送、可删除已存的密钥）与添加本机模型（只从实例清单里选）；对话框按打开时的 `revision` 判定，设置已被别处改过就不保存。
- 5d-1 测试按钮与确认框：不能测试的原因；云端模型先看到并确认 `max_cost`（默认 0.01，至多 1），确认后金额锁定，取消时什么也不发；本机模型直接以 0 请求；随机 UUID 的 `Idempotency-Key`。
- 5d-2a 入队以后按收据的 `status_url` 轮询任务，按结局提示并重读设置。
- 5d-2b 结果未知过的测试请求由页面记着（使用者、工作区、条目版本、键与金额），再测时原样重发同一个请求。
- 5e、5e-2 真实浏览器的端到端测试（三种引擎）：确认框与取消、提交的上限与显示一致、队列跑完后条目“正常”、结果未知时的同键重发与锁定的金额；保存结果未知时的各种接续（412、429、换会话、换工作区、没有主密钥）。

叠放的各分支已依次合上下层的最终提交；最上层 `agent/t029-models-e2e-saves` 的 `93b0794` 上真实浏览器端到端测试 181 个用例全部通过（`reports/runtime/t029-stack-e2e/e2e-93b0794.log`）。5a 到 5e-2 按顺序开 PR 合并，各自合并前跑过的检查见“合并”一节。

## 第 6 片做了什么

G5 的入口（ADR-036 第 12 条）。只改测试与文档，不改产品代码；属护栏改动，由人合并。审核记录 `reports/evidence/T029/review-g5.md`：4 轮后按收敛检查停审（高、中级 9、7、7、7），收口复核 1 高 3 中，修复后第 1 次、第 2 次复核各 1 中，第 3 次复核通过。

- `tests/conftest.py` 的 `pytest_collection_modifyitems` 是最外层的包装：收集到 tests/evaluation 的运行，在第一个用例之前按 `tests/live_model.py` 的 `filtered` 与 `refusal` 判定，有理由就以用法错误（退出码 4）结束，理由里不出现所给的值。
  - `filtered`：带 `--run-live` 的运行只运行 tests/evaluation，并运行它的全部（REQUIRED 的用例各一次，每个 .py 文件都有条目，`-k`、`-m`、`--deselect`、`--lf` 筛选前后条目相同）。
  - `refusal`：依次要 `--run-live`、不带 `--showlocals`、不用 `python -O`、`TECHVAULT_RUN_LIVE_TESTS=1`、模型与金额（https 地址，密钥不在地址与模型名里，金额是 setAISettings 收的数），最后是人签名的 `extra_billable_test_api_calls`：按 `scripts/run_gates.py` 在启动 G5 之前的做法判定，只问本仓库自己配置的 origin，期间去掉 git 的本地变量与 `TECHVAULT_LIVE_*`，出错就不批准。
- G5 的连通性用例经 setAISettings 存下唯一的条目，经出口发一次合成文本的调用（`max_tokens` 16，不给替身），核对：请求由正式适配器经网络发出，没有走替身的最后一跳；服务商的回复写明模型版本，`send` 交给调用方的回复与它一致；运行记下模型、用量与费用，预留不超过每日预算；记下的内容里没有密钥。结果写到 `reports/runtime/g5/`，已发出却失败的调用也写，写之前查密钥（原样、JSON 转义、百分号编码）。
- `tests/evaluation/test_evaluation_set.py` 在人签名的评测集（ADR-025，T099）接入之前一直失败：G5 不会只凭这一次调用通过。
- G6 的 `tests/security/test_live_model_entry.py`（50 个用例）对本机的 https 记录端点验证同样的步骤，不连真实模型、不产生费用。
- docs/20 第 4 节写明 G5 怎么运行、要什么、证据在哪里。

## 验收对照

`tasks/BACKLOG.json` 里 T029 的验收逐条对应到用例。各类用例在这些门禁里跑：

- 后端用例：G6（`tests/security`）。
- 门禁执行器的用例：G0（`verify.py` 的 docs 档，`validation/`）。
- 界面用例：G1（`frontend/apps/web`）。
- 端到端用例：G4（`tests/e2e`，三种引擎）。

这些门禁在 `13f52c0` 上全部通过。`13f52c0` 是界面最上层 5e-2 合进下面各片之后的提交，T029 的代码都在里面。它与 #95 的最新提交 `b0f1a5d` 内容相同（`git diff 13f52c0 b0f1a5d` 为空），`b0f1a5d` 以 #94 合并后的 main 为基础。结果：

| 门禁 | 结果 |
|---|---|
| G0 | PASS（docs、reference、design 三档） |
| G1 | 757 + 3 |
| G2 | 723 |
| G3 | 352 |
| G4 | 181 |
| G6 | 1350 |

- 日志：`reports/runtime/merge-2026-12-07/e2e-saves-13f52c0.out`。
- `gates.json`：`reports/runtime/merge-2026-12-07/e2e-saves-13f52c0-runtime/20261207T175845-gates/gates.json`，SHA-256 `6169553df7ac7d554de2ab9e3b429107758d6356f959d1f77aac9df09a729de4`。

之后的每个 PR 合并前都再跑一次，见下面“合并”一节。T061 的跟进只改 `tests/e2e/account.spec.ts` 的一个用例；它的分支合进 5e-2 之后（`2d31fc6`）也跑过全套检查，G0 至 G4、G6 全部通过，G4 181 个用例：

- 日志：`reports/runtime/merge-2026-12-07/flaky-2d31fc6.out`。
- `gates.json`：`reports/runtime/merge-2026-12-07/flaky-2d31fc6-runtime/20261207T182401-gates/gates.json`，SHA-256 `e42e116896f3c0c680558b0f020980b076f286b2f02882c161c0c8725f8d6cfa`。

`13f52c0` 的状态文件记 T029 为 in_progress，任务表记为 planned；这份收尾把两处都改为完成，合进了 T061 的跟进与最新的 main，开 PR 前在最新提交上跑全套检查，结果写在收尾 PR 的描述里。G0 的 docs 档含 `validation/test_contracts.py`，检查 completed_tasks 与任务表一致、current_task 的依赖已完成。原始结果在开发虚拟机的 `reports/runtime/` 下，不入库。

| 验收 | 用例 |
|---|---|
| 可以配置多个模型条目并分别测试 | `tests/security/test_egress_settlement.py::test_with_all_twenty_entries_used_one_is_removed_or_changed_and_a_new_model_is_added_and_called`（4c-3c：经 setAISettings 存下二十个条目，各调用一次；第二十一个 422；删一个、加一个，新条目经出口调用成功）；`tests/security/test_ai_probe_api.py::test_a_probe_asked_for_through_the_api_ends_through_the_worker_and_shows_on_its_entry`（对一个条目测试，结果写回到这个条目）；`tests/e2e/models.spec.ts` 的测试按钮用例（三种引擎） |
| 每日预算用尽后停止远程调用并提示 | `tests/security/test_egress_budget.py::test_a_remote_call_is_reserved_only_within_the_day_s_budget`、`test_the_last_decision_checks_the_prices_and_the_budget_again`、`test_two_entries_of_a_workspace_reserve_from_one_budget_one_at_a_time`（超出当日预算的远程调用被拒绝、不发出）；界面的预算一行，“已用完”时的说明：`frontend/apps/web/src/models.test.tsx` 的 “the budget row for budget …” |
| 费用未知时记为未知而不是零 | `tests/security/test_egress_budget.py::test_after_a_call_of_unknown_cost_a_budget_set_as_the_next_one_goes_stops_it`（价格未知的调用结算后，实际费用是 null，不是 0）；`tests/security/test_egress.py::test_a_run_known_to_cost_nothing_is_settled_at_zero_and_a_remote_reply_s_cost_stays_unknown`（只有确知不花钱的才记 0，remote 回复的费用记为 null）；`tests/security/test_ai_settings_api.py::test_today_s_spend_is_unbounded_while_a_run_sent_with_no_ceiling_costs_an_unknown_amount`（当日已花标为无上限）；`tests/security/test_egress_budget.py::test_a_remote_call_with_a_price_not_known_and_no_budget_reserves_nothing_and_is_marked` 只证明预留：价格未知又没有预算时预留为 0，并标 `ceiling_unknown`；界面预算一行里费用未知与无上限的说明 |
| 提供替身模型；依赖本任务的任务在普通开发测试里都走它，不发出真实模型请求、不产生费用（T053 的出口复验除外） | 替身与正式适配器走同一个出口、按固定规则回答：`tests/security/test_egress_settlement.py::test_a_fake_entry_is_answered_only_when_a_test_registered_the_fake`、`test_the_fake_is_reached_only_through_every_decision_the_last_one_included`、`test_the_fake_answers_each_role_by_its_fixed_rules`；`tests/security/test_ai_settings_api.py::test_fake_entries_are_written_only_while_a_fake_is_registered`。调用真实模型的用例只在 `tests/evaluation`（G5），pytest 收集到它们就在第一个用例之前停下，除非条件齐全：`tests/security/test_live_model_entry.py::test_a_run_that_collects_tests_evaluation_stops_before_any_test`、`test_a_run_that_leaves_part_of_tests_evaluation_out_stops`。T053 的出口复验用正式适配器连本机的记录端点，`tests/security/test_outbound.py` 的记录端点就是这种用法。边界见“已知边界与后续” |
| 真实模型评测（G5）仍需人签名的计费授权 | `validation/test_approvals.py::test_live_gate_needs_the_verified_billing_approval_on_main`：门禁执行器启动 G5 之前，核验 origin 上 main 的签名授权；有效时 PASS；撤回之后误合入的未签名回退记为 NOT_RUN，命令没有执行。绕过执行器、直接用 pytest 跑 `tests/evaluation` 的入口分步验证：`tests/security/test_live_model_entry.py::test_a_run_that_collects_tests_evaluation_stops_before_any_test` 让缺开关、地址格式错误、带 `--showlocals` 的运行在第一个用例之前停下（缺地址由 `refusal` 的 `test_refusal_says_what_is_missing_and_never_quotes_a_value` 在函数层验证）；`refusal` 的用例在其他条件齐全、授权判定为否时给出 `extra_billable_test_api_calls`，并且最后才问授权（`test_the_approval_is_asked_last`）；`test_an_approval_not_signed_does_not_count` 与 `test_the_approval_is_decided_as_the_gate_runner_decides_it` 验证授权判定本身（未签名的不算，与执行器同样判定）。没有一个用例在其他条件齐全、只缺签名授权时直接跑一次 pytest，边界见“已知边界与后续” |
| 测试连接走真实的任务队列，用替身完成探测，从返回的 status_url 查到完成状态 | `tests/security/test_ai_probe_api.py::test_a_confirmed_probe_is_queued_and_its_status_url_shows_it`、`test_a_probe_asked_for_through_the_api_ends_through_the_worker_and_shows_on_its_entry`；`tests/e2e/models.spec.ts` “confirmed, the amount shown is sent; its job is followed to its end, said, and shown on the entry” |
| 可能计费的探测要用户看到并确认本次的 max_cost，提交的上限与界面一致，取消时没有探测任务入队 | `tests/e2e/models.spec.ts` “testing a cloud model shows what it may spend; cancelled, nothing is sent” 与上一条；`frontend/apps/web/src/models.test.tsx` “a cloud model is tested once confirmed: … 0.01 is what it may spend”、“cancelled, nothing is sent” |
| max_cost 跨重试有效：单次授权不够时不调用；首次结果未知、剩余额度又不够时不再调用（用记录调用次数的替身验收） | `tests/security/test_probe_worker.py::test_an_attempt_that_does_not_fit_fails_the_job_uncalled`、`test_a_first_result_not_known_with_too_little_left_is_not_called_again`；`tests/security/test_ai_probe_api.py::test_max_cost_covers_one_attempt_when_it_equals_the_ceiling`。这些用例证明的是发送前的判定：每次尝试之前，按条目填的价格与请求的词元上界算出这次的费用上限，与剩余额度比较，不够就不调用。它们不保证服务商的实际收费不超过确认的金额：价格填低了，或服务商另加的词元超出预留时，第一次调用就可能超收，超出的部分照实记账，之后的尝试按余额拦下（ADR-036 第 3 条，`reports/evidence/ADR-036/review.md`） |

## 合并

T029 的 PR 都经 PR 合并进 main，合同与护栏 PR 由人合并，或经人授权由代理合并。各 PR 合并前的检查不完全一样，结果都写在各 PR 的描述里：

- #48：描述里记的是 `02095ef`（从 main 的 `5537c79` 切出）上的检查：`verify.py` 六档、`gen_docs.py --check`、`check_contract_adr.py`、`run_gates.py --established`（G0、G1、G2、G3、G6 通过，`gates.json` SHA-256 `8d19b5c547d69183a46cc24815b049f3d32493da72db2716d48ed41452d51bf2`）、授权与检查点。之后分支又合进了 `agent/t037-copy-keys`，最新提交 `332729d` 上的本地检查没有记录。合并时分支没有包含当时的 main：合并提交 `b3dea95` 的第一父 `b3f2c66` 不是第二父 `332729d` 的祖先。审核与开发中各轮的检查见 `reports/evidence/ADR-036/review.md`。
- #63 至 #81（经 #83 合并的除外）合并时，分支都已包含当时的 main，在各自的最新提交上跑过全套检查，CI 通过。
- #70、#73、#78、#82 的分支头由 #83 一起带进 main。#83 以当时的 main 为基础，本地在它的最新提交 `bad6dcd` 上只跑了 manifest 与 docs 两档，CI 跑了 G0 至 G4 与 G6（CI 不跑 G5：G5 要人签名的计费授权，没有授权时记 NOT_RUN，见 `review-g5.md`）；本地的全套检查跑在 `02f4597` 上（#83 合进执行计划用例的分支，即 #84 的基础）。
- #84 至 #95 的全套检查跑在合并 main 之前的提交 X 上；合并 main 以后的最新提交 Y 与 X 内容相同（`git diff X Y` 为空），Y 上重跑与历史有关的检查（manifest、docs、合同改动的 ADR、授权、检查点），CI 通过后合并。
- T061 的跟进 #96 同样检查过（X 为 `2d31fc6`，Y 为 `f7157b5`）。当时 GitHub Actions 正在故障（githubstatus.com 2026-12-07 的“Disruption with GitHub Actions”），#96 的 CI 没有触发；恢复以后它合进了当时的 main（`cb4847e`，T053 第 1 片 #97），最新提交 `26b1716` 上 CI（G0 至 G4、G6）通过后合并（合并提交 `522b543`，第一父 `cb4847e`）。`26b1716` 上本地没有另跑检查。

- ADR-036（合同与最小实现）：#48。
- 第 1 片：#63。
- 第 2 片：#64。
- 第 3 片：#65、#66、#67。
- 第 4 片：
  - #69、#71、#72、#74、#75、#77、#79、#80、#81；
  - 跟进小片 #76；
  - ADR-041 的执行计划用例 #84。
- 合同与护栏：
  - ADR-041 #70、ADR-042 #78、第 6 片 G5 的入口 #82、CI 的 db 作业时限 #73；
  - 这四个经人 2026-12-07 授权，由 #83 一起合并。
- 第 5 片界面：
  - 5a 至 5e 依次是 #85 至 #94；
  - 5e-2 是 #95，2026-12-07 合并（合并提交 `8d51906`，第一父是 #94 的合并提交 `ac1faa1`，第二父是 `b0f1a5d`）。
- 收尾：
  - T061 的跟进 #96（`agent/t061-language-save-wait`，界面语言用例等保存有了回应再刷新，见 `reports/evidence/T061/review-language-wait.md`），2026-12-07 合并；
  - 这份验收对照与状态（`agent/t029-done`）。

## 已知边界与后续

- 直接用 pytest 跑 `tests/evaluation` 时，只缺签名授权的那一种情况没有端到端的用例：入口的各段（停下的时机、`refusal` 在授权为否时拒绝、授权判定本身）分别有用例，串起来的那一次没有，因为它要从 origin 取 main 做签名核验。按 G5 的正常方式经执行器运行时，`validation/test_approvals.py` 有端到端的用例（T029 收尾审核 R2-03）。
- 普通开发测试走替身，靠的是：替身可用，真实模型的用例只在 `tests/evaluation`，并且没有授权时在第一个用例之前停下。测试会话里没有拦截外网的全局开关：下游任务的用例如果给 remote 条目写了真实地址又不注册替身，出口会照常连出去。这一点靠审核把住（T029 收尾审核 R1-03）。
- 第 1、2 片的调用还不带 `job_id`，结算不锁任务行；带任务的调用（探测）在第 4 片。
- 第 2 片起，remote 调用按费用上限预留，按每日预算拦截（审核记录 `review-2.md`）；价格未知、又没有预算的照旧记 `ceiling_unknown`，预留为 0。
- 替身的普通回答按固定回复的字节数报输出词元、不受请求的 `max_tokens` 限制（第 2 片第 2 轮审核的跟进意见）：已在第 4 片 4b-2 解决，生成输出不超过 `max_tokens`；刻意模拟的超收仍用 `fake-cost-`。
- 发往 remote 条目的生成请求按白名单放行（`adapter.bounded`）：只有文字消息（角色 system、developer、user、assistant）、函数工具、回复格式与取样参数。以后的调用方要用别的字段（例如回答工具调用的 `tool` 消息），先扩白名单，并说明它的费用不超出上限按文字字节数算的部分。
- setAISettings 对没注册的替身条目的 422 已在 4c-3b 做（见上）。
- ADR-031 第 4 条旧的验收文字把完整的空 200 与 204 写成 `succeeded`；ADR-036 第 9 条以后它们是 `bad_reply`（本片的测试按后者）。那段是合同文档，留给人在下一次改合同时一并改（第 1 轮审核的跟进意见）。
- `tests/security/test_egress_budget.py` 里先前就有的等锁用例仍用 `waiting_on_a_lock` 匹配整个实例，同一实例上无关的锁等待可能让它提前返回；可以像跨午夜用例那样按持锁连接的 PID 筛选（第 2 片收口后第 2 次复核的跟进意见）。
- 出口最后一跳解密以后，除了比对 `key_mac`，还要检查解出的密钥非空且合规（`keys.well_formed`），否则按 `key_unreadable` 处理、零次发出（第 3 片第 1 小片第 2 轮审核的跟进意见，在第 3 小片做）。
- `plain_http_url` 收下路径里带反斜杠的 https 地址，最后一跳的 `_url` 却以 `bad_url` 拒绝它：使用者能保存，调用时才发现不可用。留给以后统一地址校验时处理（第 3 片第 2 小片第 6 轮与收口复核的跟进意见）。
- 文档矛盾，待人确认：ADR-036 第 1 条“保存时，带密钥（新填的或已存的）而地址是 `http://` 的 remote 条目返回 422”，与第 2 条“ADR-030 第 2 条‘原样带上撤下的条目’要求 `api_key` 为 null 或不写，这一点不变”，对“带密钥、`http://`、地址已不被接受”的已有数据合起来无解。第 2 小片按第 10 条“所以关掉外发的保存不会被它挡住”的用意，豁免原样带上、地址已不被接受的条目，见 `review-3b.md` 第 2 轮 R2-02。下一次改 ADR-036（例如 T029 的界面 ADR）时写明。
- 设置接口（第 2 小片）的 `READ_SETTINGS` 与 `_stored_entries` 仍把 `key_mac` 整段读进 API 进程，没有出口那样的长度上限；getAISettings 展示的价格（`input_price`、`output_price`）也整段读，只有算指纹用的字段有上限（`fingerprint.stored`）。`key_mac` 为 JSON null 时，设置接口按 `->>` 读成没有。在设置接口下次改动时统一（第 3 小片第 3 轮与第 5 轮、第 4 片 4b-1 收口复核的跟进意见）。4c-3b 起，setAISettings 判断已存密钥与作废密钥时按出口的判据（有 `key_mac` 键，JSON null 也算）；读取与指纹（`fingerprint.stored` 的 `->>`）仍把 JSON null 当作没有：条目只因残留的 null 标记探测失败，以 `api_key` 空串清掉标记后，旧的失败结果仍显示（4c-3b 第 5 轮的跟进意见）。
- 收藏链接的 `links.openable` 把 `urlsplit` 转成小写的主机名交给 UTS #46，大写 Σ 被 `str.lower` 变成词尾 ς（第 3 小片第 4 轮审核的跟进意见）：已由 T001 的跟进修复改为取写下时的主机名（#68，`reports/evidence/T001/review-sigma.md`）。
- getAISettings 遇到绕过设置接口写入的非数字价格（或超出四位小数、超出上限的价格）时，响应校验失败，整个工作区的 AI 设置读不出来（`AIProvider.input_price` 是 StrictFloat）。这是已有的行为，可另行处理这类存量数据（第 4 片第 1 小片第 4 轮审核的跟进意见）。
- OpenAPI 的 `TestProviderRequest.provider_version` 与 `AIProvider.version` 只有 `pattern: ^[0-9a-f]{64}$`，部分 Draft 2020-12 校验器按 Python 的 `$` 接受末尾换行；运行时拒绝。下一次改合同时补 `maxLength: 64`（第 4 片第 1 小片第 1 轮与第 3 轮的跟进意见）。
- `tests/security` 与 `tests/integration` 在同一个 pytest 会话里合跑时，`tests/integration/test_database_isolation.py` 按实例计数的用例会数到 security 测试留下的任务行而失败；门禁分开跑这两个目录，不受影响（第 3 小片第 1 轮审核的跟进意见）。
- ADR-041（PR #70，人合并）的执行计划用例在跟进小片 `agent/t029-runs-job-plan` 做（`review-runs-job-plan.md`）：在启用行级安全的运行角色下，`PROBE_RUNS` 与 `DECIDED` 都走 `ai_runs_job`，Index Cond 同时含 `workspace_id` 与 `job_id`。做的时候发现 `DECIDED` 写成一条 `ORDER BY created_at, id LIMIT 1` 时，规划器可以顺着 `ai_runs_recent` 翻整个工作区的运行，改为先取出任务的运行再排序（ADR-041 审核的跟进意见）。
- 第 4 片 4c 分三部分。4c-1（最后一跳锁任务行、核对租约、其他运行的确定结果、指纹先于 `price_unknown` 与授权余额；结算先锁任务行）已合并（#74）。4c-2 再分两半：前一半 4c-2a（任务的写回与租约回收在任务行锁下按运行收尾，回收器对宽限期内的在途运行等待）见前面一节（#75）；后一半 4c-2b（`capabilities.probe` 写回：是否正常、检查时间、任务 id、运行 id、指纹；核对指纹；只在更新时覆盖）见前面一节。4c-3 再分三块：4c-3a（`AIProvider.healthy`、`last_checked_at` 与 `status_url` 的整体验收）与 4c-3b（setAISettings 对替身条目的规则，第 10 条）见前面两节；4c-3c（第 7 条放开只被运行引用的条目改身份与删除）见前面一节。
- 持有租约的 worker 写回失败时，同一任务一条运行已 `failed`、另一条仍在途，任务按“已有 `failed` 就记为失败”收尾，不等在途那条；回收器遇到同样的组合则等到宽限期满（ADR-036 第 6 条“回收器同样等待”）。处理器在预留与最后一跳看到 `failed` 也立刻失败（4b-2、4c-1），与写回一致（4c-2a 第 3 轮 R3-01 的取舍）。
- T029 整体验收要串起 `testAIProvider`、worker 与收据里的 `status_url`：使用者从同一张收据读到最终状态（4b-2 第 1 轮的跟进意见）。已在 4c-3a 做（见上）。
- 部署模板里 worker 只连 internal 网络并配置了 `TECHVAULT_EGRESS_PROXY`，模型传输却直接连目标地址：发布前核对生产拓扑中 remote 探测的出站路径（4b-2 第 1 轮的跟进意见）。
- 出口最后一跳抛出 `RuntimeRoleError` 之后，`_finish` 若又抛普通数据库异常，处理器收到的是后一个，worker 可能漏设致命标志；可在 `_finish` 失败时保留原始的 `RuntimeRoleError`（4b-2 收口复核的跟进意见，范围外的既有路径；4c-1 第 3、4、5 轮的跟进意见同此。4c-1 只改了补做检查的那条路径：角色不安全时不再写，原样抛出）。已由跟进小片处理（`review-role.md`）：最后一跳抛出 `RuntimeRoleError` 时，`send` 什么也不再写、原样抛出，运行保持预留，与 worker 中途退出时一样。
- 探测尝试的租约与调用期限在写出之前都已到时，运行可能记成 `timed_out` 而不是 `lease_lost`（`_by_deadline` 的调用线程、正式适配器的 `deadline.passed()`、替身的期限核对，有的排在 `ready()` 之前或会盖住它）。后果只有运行里的错误码不同：两者都是 `none`、什么都没写出、结算 0，不影响之后任何尝试的判定；处理器对 `timed_out` 返回 `Retry`，但 `jobs` 的写回按数据库时间核对租约，租约在数据库上已过期就写不进去，任务不变，与 `Drop` 一样（4c-1 收口复核之后第 1 次复核 R1C-01，已知边界）。
- 写回取锁是轮询：条目行一直有新的 `FOR SHARE` 持有者接力（最后一跳不断开始）时，可能每次都拿不到，直到等待上限，然后按锁被占用处理（worker 再写回一次、交给回收器，回收器下一轮再试）。等待有上限，不会无限期持有任务行（4c-2b 收口修复的取舍）。第一次尝试总会发出，它之前的两次往返（读 `lock_timeout`、建保存点）已用完上限时也一样；这一次是 `NOWAIT`，不在数据库里等待，所以至多比上限多一次往返（收口复核之后第 1 次复核的跟进意见）。
- `PROBE_RUNS`（4c-2a 的 `ends`）取第一条失败运行的错误码，不看 `checked_at`；`DECIDED`（4c-2b）只取 `checked_at` 是固定时刻的运行。两者只有在运行的 `result` 被绕过出口改坏时才会不一致：任务按前者以 `failed` 收尾，写回找不到合格的 `failed` 运行就不写，条目保持原样（4c-2b 审核时发现）。
- ADR-036 第 7 条放开了“只被运行引用的条目改模型身份、删除”，setAISettings 原来仍按 ADR-030 的旧规则挡住（4c-2b 审核时发现），4c-3c 已放开。
- 执行器启动 G5 之后才在收集阶段发现撤权（pytest 退出码 4）时，`scripts/run_gates.py` 记为 FAIL；ADR-036 第 12 条要求未授权记为 NOT_RUN。要在执行器里约定可识别的撤权结果，属护栏改动，交给人决定；FAIL 比 PASS 保守（第 6 片第 2、3、4 轮与收口复核的跟进意见）。
- 替身条目的版本跨升级：main 的编码把 remote 替身的空地址与显示为空的不合规地址算成同一个版本，4c-3b 保持空地址的版本不变（升级之前的确认仍然有效），所以升级前对不合规地址的替身入队的探测，条目改为空地址后仍会匹配。生产不注册替身，替身条目的探测在生产里总以 `fake_unavailable` 失败，这个方向没有实际后果；测试库每次重建（4c-3b 第 3 轮的跟进意见与第 4 轮 R4-02 的取舍）。
