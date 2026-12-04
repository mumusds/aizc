# T029 第 3 片（第 2 小片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本小片改设置接口里模型密钥的保存）审核 `cfeedb7...HEAD`（`cfeedb7` 是第 1 小片的最后一个提交，第 1 小片单独审过，见 `review-3.md`）。审核合同 `reports/runtime/t029-3b-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 1 条与第 2 条的原文。

本小片的改动：`backend/app/api/ai_settings.py`（`api_key` 的四种写法、密钥跟着地址走、只走 HTTPS、重发的对应、修复损坏的密文、没有主密钥时 503）、`backend/app/errors.py`（错误码 `encryption_unavailable`，503，不可重试）；新文件 `tests/security/test_ai_settings_keys.py`；`tests/security/test_ai_settings_api.py` 去掉“remote 条目带密钥一律 422”的旧参数（没有主密钥时它现在是 503，由新文件的用例验收），并改了一处说明。

审核之前：`tests/security/test_ai_settings_keys.py` 14 个、`tests/security/test_ai_settings_api.py` 与 `tests/contract` 共 239 个通过（`bd86fc0`）。变异（`reports/runtime/t029-3b-mutants/spec1.json`，13 个）全部被抓到：密钥跟着条目去新地址、http 带密钥放行、保留原样的条目不豁免、没有 503、同一密钥重新加密、不理损坏、带密钥的重发不比 `key_mac`、不带密钥的先对应、空串不删除、host 收密钥、摘要不符不算损坏、标记不清除、按空地址加密。日志 `reports/runtime/t029-3b-mutants/batch1/mutants.log`，SHA-256 `0254e292f9d34f34840e679346b30aa75bbe6263c572d0fa062939c4e6aa7859`。

## 第 1 轮

第 1 轮同时跑两次互相独立的审核。两次报的 6 条完全相同（编号不同，下表按第一次），都还有同一条跟进意见。按捕获—再捕获估计，问题总数约 6（6 × 6 ÷ 6），两次都没发现的约为 0。

- 审核的提交：`cfeedb7...b0b0306`（effort xhigh）
- 结论（两次相同）：changes_requested；高 1、中 5、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T200654Z-r1.G2MvIQ/review.json`，SHA-256 `b07b1ef001367e91b1b2f6e8da526c03af47354236bc272aa5101b61272032f3`；`reports/runtime/codex-review-20261204T200721Z-r1.GjiYdN/review.json`，SHA-256 `4ec1f1e405c494d49b6df0b4180ec576e5d2161d82aacffbb52320a68383fe21`

| 编号 | 级别 | 问题 | 核实 | 处理（`717f65b`） |
|---|---|---|---|---|
| R1-01 | 高 | 一次保存的事务先开始、另一个写入者先拿到设置行并建了带密钥的 X；这次保存的两条无 id 条目（一条不写密钥、一条空串）首次保存时前者对应 X，后者新建 Y。Y 的 `created_at` 是事务开始的时刻，排在 X 前面；原样重发时前者对应 Y，空串删掉 X 的密钥 | 成立：`provider_configs.created_at` 默认 `now()`，即事务开始的时刻 | 新条目的 `created_at` 取插入那一刻（`clock_timestamp()`，在设置行锁之后），排在这次保存对应过的所有条目之后。用例：持锁连接占住设置行，保存在线程里等锁；另一个连接（事务在保存的事务之后开始）提交带密钥的 X；放锁后保存对应 X、新建 Y；原样重发，X 的 id、`api_key_configured`、`version` 与密文都不变 |
| R1-02 | 中 | 保留原样并停用的 http 带密钥条目获豁免，却没算作失效条目，新路由可以指向它 | 成立；跟进意见指出 ADR-036 第 1 条原文是“保存时，带密钥（新填的或已存的）而地址是 http:// 的 remote 条目返回 422”，没有这项豁免 | 按 ADR 原文去掉豁免：保留原样并停用也是 422。工作区不会因此存不了别的设置：对这一条传 `""` 删掉密钥即可保存。路由能指向它的问题随之消失。跟进意见因此不需要改 ADR |
| R1-03 | 中 | 没有主密钥时，不带 id、重填同一密钥的条目对应不上原条目，指向原条目的路由先报 422，盖住 503 | 成立 | 没有主密钥时，带密钥的条目按写入字段与“已存条目有密钥”对应（摘要无从比较）；这次请求最终是 503、什么都不保存，所以对应只用来判断其余规则。用例：有主密钥时保存并让 `generation_public` 指向它；换成没有主密钥的实例，不带 id、带同一密钥、路由不变地重发：503，设置与密文不变；在那里传 `""` 删除密钥照样保存 |
| R1-04 | 中 | 接口之外写进密文的 host 或 connector 行，原样保存后仍显示已配置密钥 | 成立：`_key_kept` 不看位置 | 只有 remote 条目保留密钥；非 remote 的行原样保存时，密文与 `key_mac`、`cipher_digest`、`key_unreadable` 一并清掉。用例：host 条目在接口之外写入密文，保存后 `api_key_configured` 为 false，密文与三项都没有了 |
| R1-05 | 中 | 重发用例让请求顺序与库里顺序一起变，漏掉“请求里无密钥在前、库里带密钥在前”的组合 | 成立 | 请求顺序与库里顺序分开参数化（四种组合）；另加两条除密钥外相同、各带不同密钥的条目，库里顺序与请求相反，重发后各自的 id 与密文不变 |
| R1-06 | 中 | 改址用例在重填同一密钥之前已经把密钥删了，验证不了“同一密钥、新地址要重新加密” | 成立：`same` 判断忽略去向的变异不会被抓到 | 用例从仍有密钥的条目出发，同一次保存里改地址（或适配器）并重填同一密钥：id 不变、密文换了、新的关联数据能解开、旧的解不开、`cipher_digest` 是新密文的；再不带密钥改回原地址：密钥删除 |

测试（`717f65b`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_ai_settings_keys.py tests/security/test_ai_settings_api.py tests/contract` 退出码 0，259 个通过；`reports/runtime/t029-3b-mutants/tests-1.out` SHA-256 `2957fc5ca0772dc5c3e3b426d6e8c0b0ea2bd67f51455fc52e5a62121c939226`。

变异（`spec2.json`，7 个，在 `717f65b` 上跑）：7 个全部被抓到：新条目取事务开始的时刻、没有主密钥时仍按摘要对应、带密钥的对应不比摘要（按新写法重跑）、host 行保留密钥、恢复停用豁免、同一密钥不看去向、不带密钥的先对应（按新写法重跑）。日志 `reports/runtime/t029-3b-mutants/batch2/mutants.log`，SHA-256 `3a4f75b3fccffaa4725fbe2a01dd2172507ce595f733b0aa9bb9486c05119a1c`。

高、中级条数：6。

## 第 2 轮

- 审核的提交：`cfeedb7...c4c72aa`（effort xhigh；上一轮之后的修复 `b0b0306..c4c72aa`）
- 结论：changes_requested；高 2、中 3、低 0
- 原始结果：`reports/runtime/codex-review-20261204T202849Z-r2.yA8hh0/review.json`，SHA-256 `07a587d2a4e68e3571b0a9c552ef9f596c512299a49d483ffd25731bb2f43676`

| 编号 | 级别 | 问题 | 核实 | 处理（`38edecd`） |
|---|---|---|---|---|
| R2-01 | 高 | 数据库时钟回拨后，新条目的 `created_at` 可能早于已存的带密钥条目 X；两条无 id 条目（一条不写密钥、一条空串）原样重发时，空串对应到 X，删掉它的密钥 | 成立：`clock_timestamp()` 只保证晚于事务开始，不保证晚于已存的时间 | 新条目的 `created_at` 取 `clock_timestamp()` 与本工作区最晚的 `created_at` 加 1 微秒中较大的一个。设置行在手，其间没有别人加条目，所以新条目在时钟上、在 `(created_at, id)` 顺序上都排在本工作区所有条目之后。用例：把 X 的时间改到一天以后，两条无 id 条目保存两次：X 的 id、密钥与 `version` 不变，新条目也不变 |
| R2-02 | 高 | 带密钥、地址是 `http://` 且设置接口收不下的旧条目（例如带查询串），只能按 ADR-030 第 2 条原样带上（`api_key` 为 null），于是碰上“http 带密钥 422”；传 `""` 又失去原样带上的资格。整份保存都存不了，连关掉外发也不行 | 成立。第 1 轮 R1-02 的理由“传 `""` 删掉密钥即可保存”只对接口收得下的地址成立 | 文档矛盾，见下文。原样带上、地址已不被接受的条目（`stale`）不按 http 带密钥拒绝：它只能原样带回，最后一跳也从不发往它的地址（`bad_url` 在解密之前）。接口收得下的 http 地址照旧 422，传 `""` 删除密钥即可保存。用例：带密钥的条目在接口之外改成 `http://llm.example.com/v1?legacy=1`，按 getAISettings 显示的样子带回并停用：保存通过，密钥保留 |
| R2-03 | 中 | 没有主密钥时，两条写入字段相同、各带不同密钥的条目 A、B，路由指向 B；只重发 B（不带 id、带 B 的密钥）时，对应选中了 A，路由检查报 422，盖住 503 | 成立：没有摘要就分不清是哪一条 | 没有主密钥而请求带非空密钥时，先返回 503，再做任何对应与检查。这样就不会按猜测出的对应报 422。第 1 轮 R1-03 的“按已存条目有没有密钥对应”随之去掉。用例改为 A、B 两条，重发 B：503，设置与密文都不变；在那里对 B 传 `""` 照样保存，A 的密钥不动。另一个用例原来断言“先报 422”，现改为 host 条目带密钥也先得到 503 |
| R2-04 | 中 | 只有密文变成 NULL 时，`key_mac` 与 `cipher_digest` 还在；不带 id、重填同一密钥的条目被 `has_key` 挡在对应之外，修复不了 | 成立：ADR-036 第 2 条只要求写入字段相同且摘要等于已存的 `key_mac` | 带密钥的条目只比写入字段与 `key_mac`，不再要求密文还在；`_save_key` 见到没有密文就重新加密。修复用例加上“密文丢失”一种，三种损坏都改为不带 id 重填，断言 id 与 `version` 不变 |
| R2-05 | 中 | 本小片手写 Python 约 518 行，超过每个 PR 尽量不超过 400 行的约定 | 成立（约定原文是“尽量”） | 不拆。本小片的写入规则、重发映射与修复路径相互依赖：拆出重发映射，前一半的带密钥重发就会多建条目，等于留下一个高级问题。所以记为偏离约定。超出部分主要是测试（新测试文件 449 行），产品代码约 135 行。第 3 小片（出口）控制在 400 行以内 |

**文档矛盾（R2-02）。** ADR-036 第 1 条：“保存时，带密钥（新填的或已存的）而地址是 `http://` 的 remote 条目返回 422”。ADR-036 第 2 条：“ADR-030 第 2 条‘原样带上撤下的条目’要求 `api_key` 为 null 或不写，这一点不变”。对“带密钥、`http://`、地址已不被接受”的已有数据，两句合起来就没有任何请求能保存。ADR-036 第 10 条对替身条目写明了用意：“已存的替身条目可以原样带上并停用……所以关掉外发的保存不会被它挡住”。所以按这个用意处理：只豁免原样带上的这类条目，它的密钥不会发出。这一点要在 T029 的界面 ADR 或下一次改 ADR-036 时写明，交人确认。

测试（`38edecd`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_ai_settings_keys.py tests/security/test_ai_settings_api.py tests/contract` 退出码 0，262 个通过；`reports/runtime/t029-3b-mutants/tests-2.out` SHA-256 `b504eeaee9733f36a92a437e45b849b067b76127f8ea730210723f6eed797312`。

变异（`spec3.json`，5 个，在 `38edecd` 上跑）全部被抓到：新条目只按时钟取时间、原样带上的 http 带密钥条目仍拒绝、凡保留的密钥都豁免、没有提前的 503、对应要求密文还在。日志 `reports/runtime/t029-3b-mutants/batch3/mutants.log`，SHA-256 `8d5f5f22dbb261e664d8b220a83040199dd6422a47308dbe0abbd1de39e58aec`。

高、中级条数：5（第 1 轮 6）。

## 第 3 轮

- 审核的提交：`cfeedb7...109910a`（effort xhigh；上一轮之后的修复 `c4c72aa..109910a`）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T204035Z-r3.EE6xBc/review.json`，SHA-256 `f4aa962deb2cf4b2e5d7b86a5800bfffbb70e68da6a4c2e7f94ed65b05489048`

| 编号 | 级别 | 问题 | 核实 | 处理（`09305da`、`907d08f`） |
|---|---|---|---|---|
| R3-01 | 中 | 密文已丢失、`key_mac` 还在（第 2 轮 R2-04 的可修复状态）时，带 id 改成新地址并省略 `api_key`：`_save_key` 见没有密文就提前返回，旧的 `key_mac` 留在新地址上，`version` 仍计入它；之后为新地址填入同一密钥，`version` 不变 | 成立 | 不带密钥而去向变了（或条目不是 remote）时，只要还留有密文或 `key_mac`，就一并清掉。去向没变时照旧原样保留，可修复状态不受影响。用例：密文置空后改地址：`api_key_configured` 为 false，`key_mac` 与 `cipher_digest` 都没有了；再为新地址填入密钥，`version` 改变 |
| R3-02 | 中 | 第 2 轮把 503 提到最前，确定的 422 也被盖住：host 条目填密钥看不到 `api_key`，合法的 http 地址填密钥看不到 `base_url` | 成立：这两项判断不需要摘要，不论条目怎么对应都成立 | 没有主密钥而请求带非空密钥时，先查密钥自身的 422：只有 remote 条目能带、字符规则、只走 https（`_key_problems`，保存时的完整检查也用它）。有就 422，没有再 503，然后才做对应。R2-03 的结论不变：依赖对应的 422 不会盖住 503。完整检查里同一字段被两条规则拒绝时只报一次（例如带密钥、http 且带查询串的地址）。用例：没有主密钥时，host 条目带密钥与 http 条目带密钥一起提交，得到 `body.providers.0.api_key` 与 `body.providers.1.base_url` |

测试（`907d08f`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_ai_settings_keys.py tests/security/test_ai_settings_api.py tests/contract` 退出码 0，263 个通过；`reports/runtime/t029-3b-mutants/tests-3.out` SHA-256 `74b816631409ee79c7fc2d2de4b805336dd733fbfbbde743f6e26f7d91c85144`。

变异（`spec4.json`，4 个，在 `907d08f` 上跑）全部被抓到：改址时只在有密文时才清、没有密钥自身的 422、密钥自身的 422 不查 https、同一字段报两次。日志 `reports/runtime/t029-3b-mutants/batch4/mutants.log`，SHA-256 `2d1193151ca042c13977de1cdde220b5a8c37fa27f5766a16a47bc6cdc34013b`。

高、中级条数：2（第 2 轮 5）。

## 第 4 轮

- 审核的提交：`cfeedb7...aae15a4`（effort xhigh；上一轮之后的修复 `109910a..aae15a4`）
- 结论：changes_requested；高 0、中 1、低 1
- 原始结果：`reports/runtime/codex-review-20261204T204853Z-r4.uLACGI/review.json`，SHA-256 `e794e028877565a5dc74dbcde090aedd833f3da7899ff104505b5345a3bcbaed`

| 编号 | 级别 | 问题 | 核实 | 处理（`09478e0`） |
|---|---|---|---|---|
| R4-01 | 中 | 没有主密钥时，密钥自身的 https 检查只认 `http://`：带密钥、地址是 `ftp://model.example/v1` 的 remote 条目得到 503，看不到 `base_url` | 成立：带密钥只走 https，凡不是 https 的地址都不合规，不论条目怎么对应 | `_key_problems` 对带非空密钥的 remote 条目，地址不是 `https` 就报 `base_url`。完整检查里同一字段只报一次。用例：没有主密钥时，host 带密钥、http 与 ftp 地址带密钥一起提交，依次得到 `0.api_key`、`1.base_url`、`2.base_url` |
| R4-02 | 低 | 撤下的 host 条目用例的说明仍写着“没有主密钥时先 503” | 成立 | 改为：有主密钥才判全部规则；没有主密钥时只有密钥自身的 422 排在 503 之前 |

测试（`09478e0`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_ai_settings_keys.py tests/security/test_ai_settings_api.py tests/contract` 退出码 0，263 个通过；`reports/runtime/t029-3b-mutants/tests-4.out` SHA-256 `fc1747c605895e34844ed65d54888ee546e5e6b03a43b5b6bcba52acba95ef80`。

变异（`spec5.json`，1 个，在 `09478e0` 上跑）被抓到：https 规则只认 http。日志 `reports/runtime/t029-3b-mutants/batch5/mutants.log`，SHA-256 `834b91d8019e0221aa83d1f2e31350488f2a53d3e7cf3cee6ce83f7402c982c7`。

高、中级条数：1（第 3 轮 2）。

## 第 5 轮

- 审核的提交：`cfeedb7...0f8518c`（effort xhigh；上一轮之后的修复 `aae15a4..0f8518c`）
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T205432Z-r5.FFXORT/review.json`，SHA-256 `982daff3fb19cd91b61a6a92a6094224d064df3a4f14d13ee807613b48d0fb71`

| 编号 | 级别 | 问题 | 核实 | 处理（`c68e743`） |
|---|---|---|---|---|
| R5-01 | 中 | 密钥自身的 https 检查按冒号切出协议，没有冒号的 `https` 也算 https：没有主密钥时得到 503，看不到 `base_url` | 成立 | 带密钥的 remote 条目，地址要是设置接口收得下的（`plain_http_url`）而且协议是 https。完整检查对别的地址本来也报 `base_url`，不论条目怎么对应。用例：没有主密钥时再加一条带密钥、地址为 `https` 的条目，得到它的 `base_url` |

测试（`c68e743`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_ai_settings_keys.py tests/security/test_ai_settings_api.py tests/contract` 退出码 0，263 个通过；`reports/runtime/t029-3b-mutants/tests-5.out` SHA-256 `2dfbd1cc62e02d8f8d0498d2c06213285ced8c4186ed25bc65567e4d0416d99f`。

变异（`spec6.json`，1 个，在 `c68e743` 上跑）被抓到：按冒号切出协议。日志 `reports/runtime/t029-3b-mutants/batch6/mutants.log`，SHA-256 `4418672fc44a12c3baeef416f5be7df3d8da46725ae55fbd48da9f0aecdf28c6`。

高、中级条数：1（第 4 轮 1；与上一轮持平一次，还没到连续两轮不减少）。

## 第 6 轮

- 审核的提交：`cfeedb7...1b38ab9`（effort xhigh；上一轮之后的修复 `0f8518c..1b38ab9`）
- 结论：changes_requested；高 0、中 1、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T205954Z-r6.iDQnPs/review.json`，SHA-256 `33a6ce129e04a2007bfbaf36c3ef28cbe979d98e9d9cfbf206c2c51e7f4e71d7`

| 编号 | 级别 | 问题 | 核实 | 处理（`677083c`） |
|---|---|---|---|---|
| R6-01 | 中 | 测试辅助函数 `_reorder` 只给其他行的 `created_at` 加一秒；两行本来相差一秒以上时，指定的行并没有排到首位，而调用方没有断言实际顺序，重发用例可能没测到“库里顺序与请求相反” | 成立 | 把指定行的 `created_at` 设为本工作区最早时间减一秒，并在辅助函数里断言它按 `(created_at, id)` 排在首位。变异（`spec7.json`：重排不生效）被抓到 |

跟进意见（不在本小片）：`plain_http_url` 收下路径里带反斜杠的 https 地址，而最后一跳的 `_url` 对它返回 `bad_url`，使用者能保存、用的时候才发现不可用。留给以后统一地址校验时处理，记进 README 的已知边界。

测试（`677083c`，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_ai_settings_keys.py tests/security/test_ai_settings_api.py tests/contract` 退出码 0，263 个通过；`reports/runtime/t029-3b-mutants/tests-6.out` SHA-256 `15ec96143a0d25d6ecf1e53f8bfd297786f7be358428edbe451c980dba6ab776`。变异日志 `reports/runtime/t029-3b-mutants/batch7/mutants.log`，SHA-256 `f5e9b54e59188a5e63543151cdf4c8e644fba175bec52e1cb81556c3f2ce08d0`。

高、中级条数：1（第 4、5 轮各 1）。第 4、5、6 轮连续两轮没有减少，按 codex-review 第 5 条停审，对 `1b38ab9` 之后的修复做收口复核。

## 收口复核（通过）

- 审核的提交：`1b38ab9..4a932e9`（第 6 轮之后的修复 `677083c` 与第 6 轮的记录；effort xhigh）
- 结论：pass；高 0、中 0、低 0；跟进意见 1（与第 6 轮的跟进意见相同：`plain_http_url` 与最后一跳 `_url` 对路径里反斜杠的处理不一致，记进 README 的已知边界）
- 原始结果：`reports/runtime/codex-review-20261204T210917Z-rclosing.5WEeUT/review.json`，SHA-256 `c3036a7c4ab54c6e18e25c1402e10f9bb53845bb5d42219482d319e9d943c935`

**收口复核通过。** 共六轮：高、中级条数 6、5、2、1、1、1，然后收口复核 0。没有低级问题要统一修改。受审的最后一个代码提交是 `677083c`；之后只有审核记录、README 与 `.ai/state.json` 的提交，以及合并 main。
