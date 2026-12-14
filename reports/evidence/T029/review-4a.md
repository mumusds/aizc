# T029 第 4 片（第 1 子片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本子片新增一个带费用授权的接口）审核 `b2d1b05...HEAD`。`b2d1b05` 是合并了第 3 片第 2 小片的 main。审核合同在 `reports/runtime/t029-4a-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 6 条的原文与本子片的实现说明。

第 4 片（探测，ADR-036 第 6 条）分三个子片：
1. 本子片：`testAIProvider` 接口与 `ai_probe` 任务入队；
2. worker 执行探测（每次尝试前的判定、带 `job_id` 的运行与预留、结果与重试）；
3. 最后一跳锁任务行的核对、租约回收的收尾、`capabilities.probe` 写回。

本子片的改动：
- 新文件 `backend/app/api/ai_probe.py`：`POST /api/v1/settings/ai/test`。先按工作区与幂等键找探测任务，同一份请求重放原收据，另一份请求 409；没找到才查条目：404，422（停用、工作区 AI 关闭的生成条目、connector、实例撤下的 host、remote 价格未知、`max_cost` 不够一次尝试的上限），409 `provider_changed`；然后入队，202。
- 新文件 `backend/app/ai/probe.py`：任务类型 `ai_probe`（3 次尝试）、载荷（条目、确认的 version、美分、发起人）、去重键、每次尝试的请求、美分换算。
- `backend/app/jobs.py`：载荷字段类型 `hex64`（64 位小写十六进制）。
- `backend/app/errors.py`：`provider_changed`（409）。
- `backend/app/api/schemas.py`：`TestProviderRequest`。
- `tests/contract/test_auth_contract.py`：R029 记为已实现，`TestProviderRequest` 与合同核对。

审核之前：`tests/security/test_ai_probe_api.py` 22 个通过；`tests/unit`、`tests/contract`、`tests/integration/test_jobs.py`、`tests/security/test_ai_settings_api.py` 与它合跑 945 个通过（`e65dc60`，R029 记为已实现之后）。

变异（`reports/runtime/t029-4a-mutants/spec1.json`，14 个，在 `e65dc60` 上跑）抓到 13 个，没抓到的是“connector 条目放行”：设置接口不收 connector 条目的价格，它同时被“价格未知”拒绝。用例改为在接口之外写入价格（`40f0634`），再跑（`spec2.json`）被抓到。日志 `reports/runtime/t029-4a-mutants/batch1/mutants.log`（SHA-256 `fdfff35cc98c48fcb3de889d3c495df3fadcfe6dda0c4bf4461dda06bc4a7819`）、`batch2/mutants.log`（SHA-256 `4aa782050519985ffa926642dddc3edf09448e63f1f5d5ef63af2584175f67f5`）。

## 第 1 轮

审核 `b2d1b05..ed022ca`，合同 `contract-1.txt`。按规定跑两次，求捕获—再捕获估计：

| 运行 | 审核结果 | SHA-256 | 结论 |
|---|---|---|---|
| A | `reports/runtime/codex-review-20261204T224845Z-r1.A4EhjQ/review.json` | `48e8b409c77a90b071a24e5a01df3d61893a6aa08fa4d18fc2db137ca7f272c4` | 2 高 2 中 |
| B | `reports/runtime/codex-review-20261204T224932Z-r1.7hyEYS/review.json` | `0454bbb8848674dcac476d8a883fcab43797b8853bfa6114ae4662b0ddc736a8` | 1 高 3 中 |

两次合起来是 5 个不同的问题。A 与 B 各报 4 个，共同的 3 个（同键竞态、费用比较、等待后不复核凭据），估计总数 4 × 4 ÷ 3 ≈ 5.3，没看到的约 0～1 个。A 的第 4 条（竞态用例只看线程活着）在 B 的第 1 条建议里也有；B 的第 4 条（`allow_billable` 为 1）A 列为没核实的事项。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 查任务与查条目是两次 READ COMMITTED 读：重发请求查任务时首个请求还没提交，查条目时首个请求已提交、条目又被停用或删除，重发就得到 422 或 404，拿不到原任务的收据 | 成立 | 同一工作区、同一幂等键的请求先取事务级咨询锁（`pg_advisory_xact_lock` 的两个 int4 键，与 `BOOTSTRAP_LOCK` 的单键空间分开），排队之后再查任务；取得锁之后的语句用新快照，看得见前一个请求提交的任务。锁内只有本操作入队，`DuplicateJob` 的分支去掉 |
| R1-02 | 高（B 为中） | 绕过设置接口写入的价格（输入价 `1e-16383`）使一次尝试的上限算不成金额（`None`），比较被跳过；`ceiling * 100` 按默认 28 位精度舍入，`0.010000000000000000000000000001044` 美元与 1 美分比较相等 | 成立：用 `ed022ca` 的 `probe.attempt_ceiling` 算过这两个数 | remote 生成条目的上限算不成金额，按“价格未知”422（`body.provider_id`），与出口把它当作上限未知一致；上限与 `Decimal(美分).scaleb(-2)` 直接比较 |
| R1-03 | 中 | 同键请求在入队时等另一事务，等待期间凭据被吊销，仍从 `_replayed` 得到 409，知道这个键被占用 | 成立 | 取得锁之后、查任务之前调 `still_signed_in`，等待之后的任何结果都在复核之后 |
| R1-04（A） | 中 | 竞态用例只用 `racing.is_alive()`，不能证明请求真在等锁 | 成立 | 用例取得与请求相同的锁，用 `pg_blocking_pids` 确认请求在等持锁会话，再提交 |
| R1-04（B） | 中 | `allow_billable: Literal[True]` 在宽松解析下收数字 1 与 1.0，OpenAPI 的 `const: true` 不收 | 成立：锁定版本的 Pydantic 对 `{"a": 1}`、`{"a": 1.0}` 都给出 True | 校验前要求原始值就是 `True`（`BeforeValidator`），生成的 schema 不变（`const: true`） |

后续事项（B）：`provider_version` 的 `pattern` 在 Draft 2020-12 校验器里接受末尾换行；运行时（pydantic-core 的正则）拒绝，接口用例里有这一条。合同里给 `TestProviderRequest.provider_version` 与 `AIProvider.version` 加 `maxLength: 64` 要走改合同流程，记入 README 的后续事项。

修复在 `775f483`（代码与用例）与 `2bcb0b9`（用例）。`tests/security/test_ai_probe_api.py` 27 个通过；`uv run --frozen python -m pytest tests/unit tests/contract tests/integration/test_jobs.py tests/security/test_ai_settings_api.py tests/security/test_ai_probe_api.py -q` 在 `775f483` 上退出码 0，953 个通过（本机虚拟机，Python 3.12.14，PostgreSQL 17 容器 `tv-pg17`；日志 `reports/runtime/t029-4a-mutants/regress-r1.log`，SHA-256 `dd52ad11421ceebed9afb82fda7c967ad0421989653ab7d68cd83430aa4707fc`）；`uv run --frozen ruff check backend tests` 退出码 0；`uv run --frozen mypy backend/app` 退出码 0（日志 `mypy-r1.log`，SHA-256 `522d7b3a15704213950b7053c882b6ddd0c41149631300ce6c1933d21b5971c3`）。

变异（`spec3.json`，8 个，在 `775f483` 上跑）全部被抓到：去掉同键锁、锁只按工作区、先复核凭据再等锁、不复核凭据、上限算不成金额时放行、按 28 位精度比较、remote 嵌入条目也要求上限、`allow_billable` 宽松比较。日志 `reports/runtime/t029-4a-mutants/batch3/mutants.log`（SHA-256 `9c77df3ece8e9a014a969cd601bc1cdd5f1e284e139947bb686f05a6d22fae16`）。其中“先复核凭据再等锁”是靠 900 秒超时抓到的：变异后请求先锁住会话行再等咨询锁，用例让会话过期的更新等这一行，持锁的用例又在等那条更新，于是挂住。用例给那条更新加上 5 秒 `lock_timeout`（`2bcb0b9`），再跑（`spec4.json`）10 秒内被抓到，日志 `batch4/mutants.log`（SHA-256 `e75430beeea345b6457985a9a353b8048ca4d9048873570a7b27723c556abe1b`）。

## 第 2 轮

审核 `b2d1b05..6113b8e`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261204T233218Z-r2.gaNHzI/review.json`（SHA-256 `33824ab3376aa1065fc3f7f360dfcb1a7ed82c856c059244e6a7952cc07036b8`）：0 高 1 中 1 低。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | `version` 用 JSON 解码成双精度的价格算指纹，费用检查用十进制原值：绕过设置接口把输入价从 `100.0` 改成 `100.000000000000001`，两者是同一个双精度值，指纹不变，旧的确认仍能入队 | 成立 | getAISettings 与 testAIProvider 都改为对每个价格已存的 JSON 文本（`::text`）取指纹，JSON null 与没有价格一样读作 NULL（否则只是把 null 写成显式 null 也会换指纹，`test_a_connector_entry_never_shows_or_keeps_a_model_address` 抓到了这一点）。testAIProvider 里按出口读法读的价格改名为 `egress_*_price`，与之区分。新用例：先存 `100.0`、再存 `100.000000000000001`，getAISettings 显示的价格相同而 version 不同，旧 version 409 `provider_changed`、不入队，新 version 入队 |
| R2-02 | 低 | 第 1 轮 953 个通过的记录没有命令、环境、退出码与日志 | 成立 | 补上命令、环境、退出码与日志路径和 SHA-256（见上一节）；以后每轮照此记录 |

修复在 `8e95af6`。`tests/security/test_ai_probe_api.py` 28 个通过；第 1 轮同一条命令退出码 0，954 个通过（日志 `reports/runtime/t029-4a-mutants/regress-r2.log`，SHA-256 `4690bc6459cb7b0b6d595f135cef326ef301133eac4963e46c2481081a87cc0d`；跑的是 `6113b8e` 加上随后提交为 `8e95af6` 的改动）；ruff 与 mypy 退出码 0。

变异（`spec5.json`，6 个，在 `8e95af6` 上跑）全部被抓到：testAIProvider 或 getAISettings 一方仍按双精度取指纹、一方把 JSON null 当成文本、指纹不含输入价、两方都按双精度（原来的缺陷）。日志 `batch5/mutants.log`（SHA-256 `8b25dd59885a4ac822ca2015c39c157bcd1945c0318dede5d59d21e6787a8fd0`）。

## 第 3 轮

审核 `b2d1b05..f3a0642`，合同 `contract-3.txt`。结果 `reports/runtime/codex-review-20261204T234346Z-r3.GuYF87/review.json`（SHA-256 `335d7aa31a62a01a82c7f93ad55f65aafb9054508030e0df6193a35bfb221552`）：0 高 1 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 第 2 轮改为对价格的 JSON 文本取指纹之后，同一金额的不同写法（`1.50` 与 `1.5`）是不同的 version：设置接口每次保存都按 `json.dumps` 重写价格，只改条目名称也会让确认框里的 version 变成 409；出口按 Decimal 比较价格，把两者当作同价 | 成立：这是第 2 轮修复带来的回归 | `version` 对每个已存的数字取精确金额的规范写法（`Decimal` 在不舍入的上下文里 `normalize`：去掉小数末尾的零，保留全部有效数字），其他 JSON 值仍取文本。新用例：绕过设置接口存 `1.50` 与 `1e2`，只改名保存后库里是 `1.5` 与 `100.0`，version 不变，原来的确认照常入队；第 2 轮的用例把差别放到第 29 位有效数字之后，同时排除双精度与 Decimal 默认 28 位精度两种舍入 |

修复在 `c53f967`。`tests/security/test_ai_probe_api.py` 29 个通过；同一条回归命令退出码 0，955 个通过（日志 `reports/runtime/t029-4a-mutants/regress-r3.log`，SHA-256 `d07b4f81612f3fa5907b9fdc371b880833b784cf1f7d67950546afe822517a99`；跑的是 `f3a0642` 加上随后提交为 `c53f967` 的改动）；ruff 与 mypy 退出码 0。

变异（`spec6.json`，4 个，在 `c53f967` 上跑）抓到 3 个：不规范化、按 28 位精度规范化、按双精度取指纹。没抓到的是“非数字的价格当作没有价格”：这在接口上看不出来。`AIProvider.input_price` 是 StrictFloat，存着非数字价格的工作区 getAISettings 给不出这个条目，使用者拿不到它的 version；remote 条目的这种价格在比较 version 之前就按价格未知 422。所以保留“取文本”（任何改动都是新 version），不另加用例。日志 `batch6/mutants.log`（SHA-256 `2b8ecac34d6a924bbe67934b451a052d754293c4ffc118d1808fe830f76f7687`）。

收敛：第 1 轮 5 个（两次合并），第 2 轮 1 个，第 3 轮 1 个，第 2 轮到第 3 轮持平，还没有触发收敛检查（原来把第 2 轮写成 2 个；它的明细是 1 条中级、1 条低级，2026-12-08 改正）。

## 第 4 轮：通过

审核 `b2d1b05..220b78c`，合同 `contract-4.txt`。结果 `reports/runtime/codex-review-20261204T235249Z-r4.KumbQG/review.json`（SHA-256 `4f175bd3e4b90c819b1d098947187959509e6a62f9d2833e809869e3c2b69713`）：**通过**，没有高、中、低级问题。审核者的结论：同键重放先于条目检查，422 与 409 的判定顺序符合约定，入队载荷保留了后续子片需要的授权信息；升级前拿到的带价格的 version 会变（取指纹的写法变了），跨版本提交旧确认时要重新确认一次。

后续事项：getAISettings 遇到绕过设置接口写入的非数字价格时响应校验失败，整个工作区的 AI 设置读不出来（`AIProvider.input_price` 是 StrictFloat）。这是已有的行为，记入 README 的后续事项。

审核在第 4 轮通过。收敛：5、1、1、0（原来写成 5、2、1、0；第 2 轮的明细是 1 条中级、1 条低级，2026-12-08 按明细改正，与 README 一致）。
