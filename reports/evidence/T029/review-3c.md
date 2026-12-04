# T029 第 3 片（第 3 小片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本小片在出口最后一跳解密模型密钥并发出）审核 `1200b46...HEAD`。`1200b46` 是第 2 小片的最后一个提交，第 2 小片单独审过，见 `review-3b.md`。审核合同在 `reports/runtime/t029-3c-mutants/contract-<轮>.txt`，含 T029 的验收与步骤，以及 ADR-036 第 1 条、第 2 条的原文。

本小片的改动：
- `backend/app/ai/egress.py`：
  - 最后一次判定在锁住条目时读密文与 `key_mac`；
  - http 地址带密钥 `insecure_transport`，在解密之前判；
  - 用锁住的条目当前的值作关联数据解密；
  - 解不开、解出的密钥为空或不合规、摘要与 `key_mac` 不符，一律 `key_unreadable`，零次发出，运行记为 failed；
  - 运行记下以后，另开事务、只在条目仍是那份密文时记下 `key_unreadable` 标记；
  - `send` 的 `tls` 参数：测试信任的证书，生产不传。
- `backend/app/ai/outbound.py`：`sending` 给出的请求头随请求发出，只走 https，否则 `insecure_transport`；不合规的头 `bad_header`。
- 新文件 `tests/security/test_egress_keys.py`。
- `tests/security/test_outbound.py`：记录端点多记请求头。

审核之前：`tests/security/test_egress_keys.py` 14 个通过；`tests/security`、`tests/integration`、`tests/unit` 合跑时 1844 个通过、1 个失败。失败的是 `tests/integration/test_database_isolation.py` 按实例计数的用例：它数到了同一会话里 security 测试留下的任务行。门禁 G3 单独跑 `tests/integration`，在 `5d64a30` 上单独跑 323 个全部通过。

变异（`reports/runtime/t029-3c-mutants/spec1.json`，12 个，在 `5d64a30` 上跑）抓到 11 个：
- 不在解密前查 https；
- outbound 让凭据走 http；
- outbound 不查头；
- 不比 `key_mac`；
- 不查字符规则；
- 放过空密钥；
- 关联数据不带条目；
- 不论密文都记标记；
- 不记标记；
- 凭据不发出；
- 按文本比摘要（遇到非十六进制的 `key_mac` 时出错，没有记成 `key_unreadable`）。

没抓到的“去掉没有主密钥时的显式判断”是等价变异：PyNaCl 拿到空密钥时抛的 `nacl.exceptions.TypeError` 是 `CryptoError` 的子类，`keys.unseal` 照样把它变成 `Unreadable`，结果相同。显式判断保留，不依赖 PyNaCl 的异常层次。

日志 `reports/runtime/t029-3c-mutants/batch1/mutants.log`，SHA-256 `cafaad7782597e41ad96ecbaa742a09e6ca22925c1fa85bbced54f0864f60d1e`。

## 第 1 轮

第 1 轮同时跑两次互相独立的审核，各报高 1、中 5，其中 5 条是同一个问题，两次各有 1 条独有。按捕获—再捕获估计，问题总数约 7.2（6 × 6 ÷ 5），两次都没发现的约 0.2。

- 审核的提交：`1200b46...03315c7`（effort xhigh）
- 结论（两次相同）：changes_requested；高 1、中 5、低 0；跟进意见各 2
- 原始结果：`reports/runtime/codex-review-20261204T211214Z-r1.0btqc9/review.json`，SHA-256 `64ef2348bd00efc64cd3e4a477451f1a9624913ec6bd3599e0512774d9ad64cb`（下称 A）；`reports/runtime/codex-review-20261204T211300Z-r1.xiqVG7/review.json`，SHA-256 `13fd5843bc4fa7511d3f97fba107a18bc85d31cd941d8dbee03c2d6182cd0a3d`（下称 B）

| 编号 | 级别 | 问题 | 核实 | 处理（`a3643f7`） |
|---|---|---|---|---|
| A/B R1-01 | 高 | 密文丢失而 `key_mac` 还在（第 2 小片当作可修复的损坏），最后一跳当作没有密钥，不带凭据把正文发出 | 成立 | 条目有密文或 `key_mac` 就算持有密钥；只有 `key_mac` 没有密文的，`key_unreadable`，零次发出 |
| A R1-02 / B R1-03 | 中 | http 的检查在建连之后：端口不通的带密钥 http 条目报 `connection_failed`，盖住 `insecure_transport` | 成立 | 记录调用时（`_prepare`）就判：持有密钥而地址是 http，`insecure_transport`，什么都不连；最后一跳在解密之前再判一次，覆盖记录之后才放进去的密钥。用例分三种：端点在听、端点不在、记录之后（查名字时）才放进密钥；都不解密、不记标记 |
| A R1-03 / B R1-02 | 中 | 记标记另开事务，是一次调用第四次从连接池取连接，超过 ADR-031 第 3 条的三次 | 成立 | 标记写在结算的事务里（同一事务里先取设置行，与其他写条目的一方顺序相同）。用例数连接池的取用：解不开的调用共取 3 次 |
| B R1-04 | 中 | 最后一跳把没有长度上限的损坏密文整块读进 worker，失败时再整块传回数据库 | 成立 | 超过任何密钥能封出的长度（4137 字节）的密文不读出，只读它的 SHA-256；标记按 SHA-256 比对。用例：1 MiB 的密文，`key_unreadable` 并记下标记 |
| A/B R1-05 | 中 | `capabilities` 不是 JSON 对象（数组）时，标记被拼进数组，查不到，每次还多一项 | 成立：列只约束非空 | 不是对象就换成只有标记的对象（程序读的键都在对象里，非对象里没有程序用的东西）。用例：`capabilities` 为 `[1]`，标记后是对象 |
| A/B R1-06 | 中 | 轮换用例在调用之前就换好了密钥，验证不了“写出时用的是锁住时的密钥” | 成立 | 新用例：调用记下以后、查名字时经 setAISettings 换成新密钥，发出的是新密钥 |
| A R1-04 | 中 | 调用方的 `headers` 与 `sending` 给的凭据按区分大小写的键合并，可能发出两个 `Authorization` | 成立（当前只有 `sending` 用） | `sending` 给的头替换调用方同名的头，不论大小写。跟进意见一并做了：调用方 `headers` 里的 `Authorization` 也只走 https，在连接之前就拒绝。`test_outbound.py` 里畸形头用例的阳性对照原来用 http 上的 `Authorization`，改为不带凭据的头 |

另外补了两处：
- 标记只在条目仍持有被试的东西时写：同一份密文（按 SHA-256），或者没有密文但有 `key_mac`。期间密钥被删掉的条目不记标记。
- 两份审核的另一条跟进意见（`tests/security` 与 `tests/integration` 合跑时，实例级计数的用例受共享数据影响）记进 README 的已知边界。

测试（`8685a86`，已合入 main，tv-pg17）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/security/test_egress_keys.py tests/security/test_egress.py tests/security/test_outbound.py tests/security/test_egress_budget.py tests/security/test_egress_settlement.py tests/unit/test_provider_keys.py` 退出码 0，418 个通过；`reports/runtime/t029-3c-mutants/tests-1.out` SHA-256 `e161e21324fbb6adccf537debcd130b2a0dc0452a594e80ad6c525786ec564e2`。

变异（`spec2.json`，9 个，在 `a3643f7` 上跑）全部被抓到：
- 只有 `key_mac` 时不带凭据发出；
- 记录时不判 http；
- 最后一跳不判 http；
- 标记另开事务（取 4 次连接）；
- 标记拼进非对象；
- 不论被试的是什么都记标记；
- 没有密钥也记标记；
- 发出两个 `Authorization`；
- 调用方的 `Authorization` 走 http。

日志 `reports/runtime/t029-3c-mutants/batch2/mutants.log`，SHA-256 `f0be0c8945896a52017fdbeb6ac9155b6531ce900999b8055cc7796d8e6a55c4`。没有测“超长密文不读出”的变异：去掉以后行为相同（`keys.unseal` 照样按长度拒绝），只是多读多传，测试看不出来。

高、中级条数：6（两次相同的 5 条，加各自独有的 1 条，共 7 条，全部处理）。

## 第 2 轮

- 审核的提交：`b2d1b05...36ed796`（effort xhigh；`b2d1b05` 是合并了第 2 小片的 main）
- 结论：changes_requested；高 0、中 4、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T214127Z-r2.oZ1P9R/review.json`，SHA-256 `11768137f1295a400c3beb2e738f64135e8d47ffb206091f8430024fcc5620c1`

| 编号 | 级别 | 问题 | 核实 | 处理（`c6638d2`） |
|---|---|---|---|---|
| R2-01 | 中 | `post_json` 在检查之后、写出之前重新读调用方的请求头映射；映射在这之间被改（例如 `sending` 运行时），`Authorization` 就可能经 http 发出 | 成立 | 一进入就复制一份，检查的与发出的是同一份。用例：`sending` 里往调用方的映射加 `Authorization`，经 http 发出的请求不带它 |
| R2-02 | 中 | `send` 与 `post_json` 的 `tls` 参数可以传入不核对主机名、不验证证书的上下文，凭据照样发出 | 成立：ADR-036 第 1 条“发送时验证证书与主机名” | 凭据（`sending` 给的，或调用方的 `Authorization`）只在 https 且上下文 `check_hostname` 为真时发出，否则 `insecure_transport`；`check_hostname` 为真时 `ssl` 不允许 `CERT_NONE`，所以它同时说明证书也验证。用例：同一份受信任的上下文关掉主机名核对，两种来源都拒绝、零次发出 |
| R2-03 | 中 | 带密钥、地址设置接口收不下的 http 条目（路径里有空格）在记录时报 `insecure_transport`，按 ADR-036 第 1 条应报 `bad_url` | 成立 | 记录时的提前拒绝只针对 `plain_http_url` 收得下的 http 地址；其余的到最后一跳，由 `_url` 报 `bad_url`，不解密。用例加一种：带密钥、路径有空格的 http 条目 |
| R2-04 | 中 | 最后一次判定把没有长度上限的 `key_mac` 整块读进 worker | 成立 | 只读不超过摘要长度（64 个字符）的 `key_mac`，另读 `has_mac` 判断条目是否持有密钥，所以过长的 `key_mac` 照样 `key_unreadable`，不会被当成没有密钥。用例加两种：过长的 `key_mac`，以及密文已丢、只剩过长的 `key_mac`；所有“解不开”的用例都核对 worker 读到的密文与 `key_mac` 不超过上限 |

跟进意见（设置接口收下的 https 路径可以有反斜杠，`outbound._url` 在调用时报 `bad_url`）在第 2 小片的 README 里已经记下，不在本小片改。

变异（`spec3.json`，6 个，在 `c6638d2` 上跑）全部被抓到：
- 不复制调用方的请求头；
- 不要求核对主机名；
- 地址设置接口收不下的 http 条目也提前报 `insecure_transport`；
- `key_mac` 整块读出；
- 密文整块读出（第 1 轮没有用例能区分，这次由“worker 读到的长度”的断言抓到）；
- 用截短后的 `key_mac` 判断条目是否持有密钥（密文已丢、只剩过长的 `key_mac` 时不带凭据发出）。

日志 `reports/runtime/t029-3c-mutants/batch3/mutants.log`，SHA-256 `aaf45fe0a8dd6568e440b85aa3012d488c37abe12c89f2f935c84ad4fd86b50b`。

测试（`c6638d2`，tv-pg17）：`uv run --frozen python -m pytest tests/security/test_egress_keys.py tests/security/test_outbound.py tests/security/test_egress.py -W error -q -p no:cacheprovider` 退出码 0，169 个通过。

高、中级条数：4（第 1 轮 6）。

## 第 3 轮

- 审核的提交：`b2d1b05...313284f`（effort xhigh）
- 结论：changes_requested；高 1、中 2、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T215728Z-r3.8RzbXP/review.json`，SHA-256 `c013ce249e3825ab6b687f6e385ee76492c916a19e5f7f988cd3a0776a31fed7`

| 编号 | 级别 | 问题 | 核实 | 处理（`8ba15c8`） |
|---|---|---|---|---|
| R3-01 | 高 | 设置接口收下国际化域名（如 `faß.example`）；`post_json` 把 Unicode 主机名直接交给 DNS 与 TLS，Python 的 IDNA 2003 编码得到 `fass.example`，浏览器到的是 `xn--fa-hia.example`。后者之外的 `fass.example` 若证书有效，密钥就发给了它 | 成立：本小片之前就会这样把请求正文发出，本小片起还带上密钥 | `outbound._url` 用仓库已有的 UTS #46 非过渡规则（`links.ascii_host`，即 `links._host`）把主机名变成浏览器到的 ASCII 名，查询、证书核对与 `Host` 头都用它；IP 字面量不变；变不出的 `bad_url`。用例：带密钥的 `https://faß.test` 条目，查询的只有 `xn--fa-hia.test`，`Host` 是它，证书只为它签发，`fass.test` 也解析到同一地址而从未被查 |
| R3-02 | 中 | 密文已丢而 `capabilities` 里 `key_mac` 为 JSON null 时，`->>'key_mac' IS NOT NULL` 为假，条目被当成没有密钥，不带凭据把正文发出；设置接口删除密钥时去掉整个键，所以这样的行只能是损坏 | 成立 | `keyed`、`has_mac` 与标记的条件改为 `capabilities->'key_mac' IS NOT NULL`（键在，值是什么都算）。用例：密文已丢、`key_mac` 为 null 的 https 条目 `key_unreadable`、零次发出、记下标记；同样的 http 条目在端点不在时仍报 `insecure_transport` |
| R3-03 | 中 | `verified` 在解析之前读一次，握手用的是调用方传入的同一个可变 `SSLContext`；解析期间别处关掉主机名核对，凭据照样发出 | 成立（只有显式传 `tls` 的调用） | `send` 与 `post_json` 不再收 `SSLContext`，改收 `trust`：测试信任的 PEM 文件。上下文每次调用自己建，核对证书与主机名，别处拿不到。第 2 轮 R2-02 的用例改为：证书不包含的名字（同一地址）零次收到，`sending` 给的与调用方的凭据都一样；阳性对照用证书里的名字 |

跟进意见（设置接口的 `READ_SETTINGS` 与 `_stored` 仍会把超长的 `key_mac` 整段读进 API 进程）记进 README 的后续事项，与 JSON null 的 `key_mac` 在设置接口里怎么算一起，在设置接口下次改动时处理。

变异（`spec4.json`，5 个，在 `8ba15c8` 上跑）全部被抓到：
- 主机名保持 Unicode 交给 DNS 与 TLS；
- 记录时把 JSON null 的 `key_mac` 当成没有密钥；
- 最后一跳把它当成没有密钥；
- 标记的条件把它当成没有密钥；
- 出口自己建的上下文不核对主机名。

日志 `reports/runtime/t029-3c-mutants/batch4/mutants.log`，SHA-256 `d77cfd304a378f5d3a564a31ff4dff07b51584ba3a0ed360cfb708c166cc189c`。

测试（`8ba15c8`，tv-pg17）：`uv run --frozen python -m pytest tests/security/test_egress_keys.py tests/security/test_outbound.py tests/security/test_egress.py tests/unit/test_links.py -W error -q -p no:cacheprovider` 退出码 0，326 个通过。

高、中级条数：3（第 2 轮 4，第 1 轮 6）。

## 第 4 轮

- 审核的提交：`b2d1b05...8bab6b2`（effort xhigh）
- 结论：changes_requested；高 1、中 2、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T221012Z-r4.D5ePP6/review.json`，SHA-256 `58bfd4f7f12c2e7f874bdb0136acb5a2773d190ad5069542b33c40c784856493`

| 编号 | 级别 | 问题 | 核实 | 处理（`3fcf789`） |
|---|---|---|---|---|
| R4-01 | 高 | 交给 UTS #46 的是 `urlsplit` 的 `hostname`，已经被 `str.lower` 转过小写：连字符前的大写 Σ 变成词尾 ς，`ΟΣ-model.test` 被映射成 `xn---model-h0ey.test`，浏览器到的是 `xn---model-h0e6a.test` | 成立：在本机复现，`plain_http_url` 收下这个地址 | 从 `netloc` 取写下时的主机名（用户信息已被拒绝，端口之前的部分就是主机名）再映射；IP 字面量不变。IDN 用例参数化为两种：`faß.test` 与 `ΟΣ-model.test`；证书对两种写法都有效、两种写法都解析到同一地址，只查询浏览器的那个，`Host` 也是它 |
| R4-02 | 中 | 调用方或 `sending` 给的 `Host` 头原样进入请求，TLS 核对的是条目的名字，HTTP 却可以指向另一个虚拟主机，凭据随之送到那里 | 成立（`egress.send` 只给 `Authorization`，`post_json` 两种来源都收） | 构成请求框架与目的地的头归传输层：`Host`、`Content-Length`、`Transfer-Encoding`、`Connection`、`Content-Type` 不论来源、不论大小写，一律 `bad_header`，零次发出。用例加三种：`sending` 给的 `Host`、调用方的 `host`、调用方的 `Content-Length` |
| R4-03 | 中 | `ssl.create_default_context` 在建连的异常处理之外、http 调用也会执行；信任文件读不出时异常落进 `send` 的 `BaseException` 分支，零次发出的运行被记为 unknown/interrupted、费用未知，还占着当日预留 | 成立（只有测试传 `trust`） | 只在 https 调用建上下文；加载失败是 `Unavailable("connection_failed", sent=False)`，运行 failed、费用 0。用例：缺失与损坏的信任文件各一次，零次发出，两条运行都是 failed/connection_failed、`actual_cost` 为 0；http 调用带着缺失的信任文件照常发出 |

跟进意见（`links.openable` 同样把小写后的 `hostname` 交给 `_host`，收藏的链接可能因此打开另一个域名）不在本小片：它属于收藏链接（T001），记进 README 的后续事项，单独修。

变异（`spec5.json`，5 个，在 `3fcf789` 上跑）全部被抓到：
- 映射小写后的 `hostname`；
- 放过 `Host`；
- 放过 `Content-Length`；
- 加载失败的异常不转换；
- http 调用也加载信任文件。

日志 `reports/runtime/t029-3c-mutants/batch5/mutants.log`，SHA-256 `7290131985291bd0382611449eba8441d268109d46827d0a2d6dd5217f88c428`。

测试（`3fcf789`，tv-pg17）：`uv run --frozen python -m pytest tests/security/test_egress_keys.py tests/security/test_outbound.py tests/security/test_egress.py tests/unit/test_links.py -W error -q -p no:cacheprovider` 退出码 0，332 个通过。

高、中级条数：3（第 3 轮 3，第 2 轮 4）。第 4 轮没有减少；第 5 轮也不减少就停审，做收口复核。

## 第 5 轮

- 审核的提交：`b2d1b05...a086760`（effort xhigh）
- 结论：changes_requested；高 1、中 2、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T222118Z-r5.mTkk1c/review.json`，SHA-256 `327a4c7697c44c6859d9c62cc378b59f2913390649869b1acd9a01adaabf15de`

| 编号 | 级别 | 问题 | 核实 | 处理（`ade99d9`） |
|---|---|---|---|---|
| R5-01 | 高 | `_host` 做完 UTS #46 映射就直接 Punycode 编码，不查标签：`model.example` 的 `o` 与 `d` 之间夹一个 U+200C（零宽不连字），`plain_http_url` 收下（IDNA 2003 编码丢掉它），`ascii_host` 得到 `xn--model-st3b.example`，浏览器拒绝这个名字。能解析、证书有效时，出口就向它发出密钥 | 成立：在本机复现（idna 3.20） | `links.ascii_host`（只有出口用）在 `_host` 之后再按 IDNA 2008 检查每个 `xn--` 标签（`idna.ulabel`：上下文规则、双向文字、码位），不合规的没有主机名，`bad_url`。表情符号的名字浏览器收、这里也拒绝：出口宁可不发。收藏链接用的 `_host` 不变。用例：夹着 U+200C 的名字，以及直接写成 `xn--model-st3b` 的名字，都是 `bad_url`、零次查询、不解密、零次发出；第 4 轮的两个合法 IDN 用例照常通过 |
| R5-02 | 中 | 同一方（`sending` 或调用方）给出 `Authorization` 与 `authorization` 两个头时，两个都会发出，接收方自己挑一个 | 成立 | 同一方给的头按不分大小写的名字只能各出现一次，否则 `bad_header`（`_headers_ok`，两方都用）。用例：两方各自给两个，零次发出 |
| R5-03 | 中 | 目标是 http 时，`sending` 给的 `Host` 先因“有凭据而不是 https”报 `insecure_transport`，没有按第 4 轮的约定报 `bad_header` | 成立：两条路径都没发出，只是原因不同 | `sending` 给的头先查是否合规，再查 https。用例：http 上 `sending` 给 `Host`，`bad_header`，零次发出 |

跟进意见（`review-3c.md` 说已经记进 README 的两项后续事项，目标提交的 README 里还没有）：README 的本小片一节在开 PR 之前写，两项一并写进去。


变异（`spec6.json`，3 个，在 `ade99d9` 上跑）全部被抓到：不查 `xn--` 标签；同一方的同名头放过；先判 https 再查头。日志 `reports/runtime/t029-3c-mutants/batch6/mutants.log`，SHA-256 `90e1fdf20cf828aa71bd1cace6bb650d0b680efd245264e8150ae48ff712d512`。

测试（`ade99d9`，tv-pg17）：`uv run --frozen python -m pytest tests/security/test_egress_keys.py tests/security/test_outbound.py tests/security/test_egress.py tests/unit/test_links.py -W error -q -p no:cacheprovider` 退出码 0，337 个通过。

第 5 轮的高、中级条数是 3，第 4 轮 3，第 3 轮 3：连续两轮没有减少，按审核规则停审，修完第 5 轮以后对修复差异做收口复核。

## 收口复核

- 审核的提交：`a086760...5e27040`，只审第 5 轮之后的修复差异（effort xhigh）
- 结论：changes_requested；高 0、中 1、低 0；跟进意见 1。R5-01 与 R5-03 的修复认可
- 原始结果：`reports/runtime/codex-review-20261204T223407Z-rclosing.38zlx7/review.json`，SHA-256 `8d8a235b3060a79641cce93576ddbc412358f309359a4be4533c9650f3bfe61c`

| 编号 | 级别 | 问题 | 核实 | 处理（`eea0652`） |
|---|---|---|---|---|
| C-01 | 中 | R5-02 的修复在 `dict()` 之后才查重名：符合 `Mapping[str, str]` 的多值请求头映射（同名两项）被 `dict()` 合并成一个以逗号连接的值，通过检查，两份凭据随一个 `Authorization` 发出 | 成立（生产出口只给普通字典） | 两方的头都按 `.items()` 逐项复制（`_copied`），复制时就查每项是否合规，按不分大小写的名字见到第二项就 `bad_header`；原来的 `_headers_ok` 去掉。调用方的头仍在 `_url` 之后、任何读取之前复制。用例：同名出现两次的多值映射，分别由 `sending` 与调用方给出，都 `bad_header`、零次发出 |

跟进意见（README 补记两项后续事项）在开 PR 之前的 README 一节里做。

变异（`spec7.json`，2 个，在 `eea0652` 上跑）全部被抓到：用 `dict()` 复制映射；不查重名。日志 `reports/runtime/t029-3c-mutants/batch7/mutants.log`，SHA-256 `921a40fb7a7630164521f812e21cc84703db8ae4de6865303e47dfb6615c73cf`。

测试（`eea0652`，tv-pg17）：`uv run --frozen python -m pytest tests/security/test_egress_keys.py tests/security/test_outbound.py tests/security/test_egress.py tests/unit/test_links.py -W error -q -p no:cacheprovider` 退出码 0，339 个通过。

收口复核没通过，按审核规则只再复核修复差异，至多 5 次。

## 收口复核之后的再次复核（第 1 次）

- 审核的提交：`5e27040...a14f67f`，只审 C-01 的修复差异（effort xhigh）
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T224215Z-rclosing.UHlNou/review.json`，SHA-256 `13dbcb6bb2994df59f080f4d54fb732e1fb186c47a4902259798af508194a38d`

| 编号 | 级别 | 问题 | 核实 | 处理（`c264c1b`） |
|---|---|---|---|---|
| C-01（续） | 中 | 逐项复制仍依赖 `.items()`：有的多值映射的 `.items()` 本身就把同名项合并成一个值（httpx 的 `Headers` 给出 `('authorization', 'a, b')`），查重看不见 | 成立：本机用 httpx 的 `Headers` 复现 | 收紧输入约定：`post_json` 的 `headers` 与 `sending` 给的头只收普通 `dict`（每个键只有一个），别的映射一律 `bad_header`、零次发出；类型标注同步改为 `dict[str, str]`。用例：httpx 的 `Headers` 分别由两方给出，都 `bad_header`、零次发出；上一次的 `Repeated` 用例照旧 |

变异（`spec8.json`，2 个，在 `c264c1b` 上跑）全部被抓到：收任何映射；按 `Mapping` 判断。日志 `reports/runtime/t029-3c-mutants/batch8/mutants.log`，SHA-256 `c0912cce265512337cd090bf11f7a19ecb659d0e92916995e56e0e3649bc6a3a`。

测试（`c264c1b`，tv-pg17）：`uv run --frozen python -m pytest tests/security/test_egress_keys.py tests/security/test_outbound.py tests/security/test_egress.py tests/unit/test_links.py -W error -q -p no:cacheprovider` 退出码 0，341 个通过。

## 收口复核之后的再次复核（第 2 次）：通过

- 审核的提交：`a14f67f...23cacd2`，只审上一次复核之后的修复差异（effort xhigh）
- 结论：pass；高 0、中 0、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T224820Z-rclosing.zmVCc4/review.json`，SHA-256 `a8efeb0e87390dd33afddb41ffefdab1b1548a3dff2005e50321ba5050e58333`

跟进意见（补一个 `dict` 子类的用例，防止以后把精确类型检查放宽成 `isinstance`）按低级问题处理（`e997d7e`）：`items()` 把两个键的值合成一个头的 `dict` 子类，分别由两方给出，都 `bad_header`、零次发出。变异（`spec9.json`）“改成 `isinstance(headers, dict)`”被抓到，日志 `reports/runtime/t029-3c-mutants/batch9/mutants.log`，SHA-256 `2a5c7a9175ec528d453bffb16dc33ed9f291729b95b17e89c4c8b1cb00e5938b`。

## 结论

第 1 至 5 轮的高、中级条数是 6、4、3、3、3，第 4、5 轮连续两轮没有减少，按规则停审。收口复核有 1 条中级问题（C-01），修复后再次复核两次，第 2 次通过。审核期间共跑变异 9 批，45 个变异中 44 个被抓到，没抓到的 1 个是等价变异（第 1 批）。

受审的最后一个代码提交是 `c264c1b`。之后只有：低级问题的用例（`e997d7e`，只改测试）、README（`ad4bbcb`）、本记录与 `.ai/state.json`，以及合并 main。
