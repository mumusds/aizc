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
