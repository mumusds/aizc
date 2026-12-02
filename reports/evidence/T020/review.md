# T020 幂等与错误合同：审核记录

审核者 Codex（只读，xhigh），规则见 `.claude/skills/codex-review/SKILL.md`；停审以后的做法按人 2026-12-01 交给代理的决定（`reports/evidence/T018/review.md`「停审以后怎么办」）。

## 第 1 片：错误码表、If-Match 前置条件与错误结构

分支 `agent/t020-idempotency`。交付：
- `backend/app/errors.py` 的错误码表 `CODES`：每个码一个状态码、一个 retryable、一条默认提示；
- `backend/app/precondition.py`：If-Match 与当前 revision 比较，不符 412；
- 只在测试里挂载的路由做的验收：每个码与每种内部失败都以 Error 结构返回、不带埋进去的哨兵；在真实的 `reminders` 表上，If-Match 不符 412 且不改数据，同一 revision 的两次并发写只有一次通过。

开审前的变异检验（受测提交 `106d748`，测试解释器 Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17）：
- 命令：`uv run --frozen python -m pytest -q -p no:cacheprovider tests/unit/test_precondition.py tests/contract/test_error_contract.py tests/integration/test_preconditions.py`
- 不改入变异：退出码 0。14 处变异都抓到，每处退出码 1。
- 原始日志：`reports/runtime/mutants-20261202T140431Z-t020a/mutants.log`，SHA-256 `d497f45bec472946c8e7f1d165349c178d433cc5849368ef5cf2d29c2c67b252`。

合同之间的矛盾（报告，不在本任务改）：`createVaultItem`、`createReminder`、`createImport` 的 Idempotency-Key 在 OpenAPI 里是 8–200 个字符，数据库三张表的 `idempotency_key` 是 `varchar(128)`；129–200 个字符的键合同允许、库里存不下。三个接口在 M4，改合同要走 ADR，由人决定。

### 第 1 片第 1 轮

- 审核的提交：`origin/main...5ce94b0`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 3 条
- 原始结果：`reports/runtime/codex-review-20261202T140506Z-r1.sup4z8/review.json`，SHA-256 `b0e2414c7c5e0043c39877ce6a4bebde7ca62af47a36f8e3368f0aab4b20496c`

| 编号 | 级别 | 问题 | 核实 | 处理（`1d7c18f`） |
|---|---|---|---|---|
| R1-01 | 高 | 路由把 If-Match 绑定成单个字符串，同名头发两行时只取一行；那一行等于当前 revision 时写入通过 | 成立：按 RFC 9110 第 5.3 节，两行等于一个列表，按本片约定应当不匹配 | `precondition.if_match` 作为读取 If-Match 的依赖，取出所有行并像 HTTP 那样用逗号合并，于是两行永远不匹配；缺头仍是 422。用例：两行都是当前 revision、两行不同、两行裸值，都 412 且内容与 revision 不变 |
| R1-02 | 中 | `strip()` 会去掉 U+00A0 等 Unicode 空白，HTTP 不允许的空白包着的数字被当成有效版本 | 成立 | 只去掉空格与水平制表符；用例：U+00A0、U+2003、换行都不匹配，空格与制表符照常匹配 |
| R1-03 | 中 | 错误码验收的预期值取自被测的码表，码表里的状态码配错测不出来 | 成立 | 在测试里另列 docs/07 承诺的码及其状态码与 retryable，逐个经抛错路由核对 |

后续待办：
- 405 丢了框架给的 `Allow` 头：顺手修了，框架异常带的响应头原样保留，用例断言 `Allow`。
- `extra_forbidden` 的字段路径里有请求自己带的未知属性名，名字里有敏感文字会被带回：基线已有的行为，不在本片改；记下，留给统一处理请求校验的任务。
- Idempotency-Key 长度与库列的矛盾：同上面“合同之间的矛盾”。

变异检验（受测提交 `1d7c18f`）：原有 14 处，改写 2 处，另加 6 处，共 20 处。不改入变异时退出码 0；20 处都抓到。日志 `reports/runtime/mutants-20261202T141225Z-t020a-r1/mutants.log`，SHA-256 `e88e2efb35b81d509ea56f83b7f297c608e1549836279c6d93de3a4592bca9a6`。

高、中级条数：3。

### 第 1 片第 2 轮

- 审核的提交：`origin/main...a317bab`，重点是 `5ce94b0..a317bab`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条（同第 1 轮的 `extra_forbidden`）
- 原始结果：`reports/runtime/codex-review-20261202T141258Z-r2.nRGfLz/review.json`，SHA-256 `e6050082017828a3a8d9b805b97dd9e03b79ffa97ce9edcb89e5e1aeb13cd5e4`

| 编号 | 级别 | 问题 | 核实 | 处理（`e2bc053`） |
|---|---|---|---|---|
| R2-01 | 中 | 单行的空 If-Match 返回 412；合同要求这个必填头至少 1 个字符，格式错误应是 422 | 成立 | 缺头与单行空值都是 422 `invalid_request`；多行仍按列表处理、412。用例：空头 422，内容与 revision 不变 |
| R2-02 | 中 | 为保留 `Allow`，框架异常的响应头全量带上，`Content-Type`、`Content-Length`、`Content-Encoding` 会和新的 Error 正文冲突 | 成立 | 只保留 `Allow`、`Retry-After`、`WWW-Authenticate`；用例：异常带冲突的内容头与一个调试头，响应的类型与长度对应 JSON 正文，没有 `Content-Encoding` 与调试头，`Retry-After` 保留 |

变异检验（受测提交 `e2bc053`）：22 处（改写 2 处，另加 2 处），不改入变异时退出码 0；22 处都抓到。日志 `reports/runtime/mutants-20261202T142103Z-t020a-r2/mutants.log`，SHA-256 `789e01546cf294e59c2844738d9865808961009f958ccaf51df079039a90fd10`。

高、中级条数：3、2。

### 第 1 片第 3 轮

- 审核的提交：`origin/main...` 第 2 轮记录之后的 HEAD，重点是 `a317bab..` 之后的 `e2bc053`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261202T142134Z-r3.dF4GmT/review.json`，SHA-256 `f37ac5ca854bb7b7166955d6fd5946e7950095c5f37d2c4446fc5421065c9b6b`。审核意见：If-Match 的两轮修复符合本片约定

| 编号 | 级别 | 问题 | 核实 | 处理（`8020825`） |
|---|---|---|---|---|
| R3-01 | 中 | 错误码表缺少 docs/07 列出的 413 与 415，调用方无法经统一入口返回这两种错误 | 成立 | 登记 `payload_too_large`（413）与 `unsupported_media_type`（415），加入测试里另列的承诺表；哪些请求超限、哪些类型不支持由上传与存入的任务判定 |

后续待办：
- 不安全角色的日志没带 trace_id，与模块文档不符：顺手修了；用例核对三种内部失败的日志都带着客户端拿到的 trace_id。
- `extra_forbidden` 的未知属性名：同第 1 轮，不在本片改。

变异检验（受测提交 `8020825`）：25 处，不改入变异时退出码 0；25 处都抓到。日志 `reports/runtime/mutants-20261202T142726Z-t020a-r3/mutants.log`，SHA-256 `754369bf204a91c19d8971e4d8b345ddcb1d4ce5254ee61988e8b9e3be2dce6b`。

高、中级条数：3、2、1。

### 第 1 片第 4 轮

- 审核的提交：第 3 轮记录之后的 HEAD，重点是 `e1b1fb5..`（`8020825` 是修复）
- 结论：changes_requested；高 0、中 1、低 0；后续待办 2 条（`extra_forbidden`、Idempotency-Key 长度矛盾，同前）
- 原始结果：`reports/runtime/codex-review-20261202T142757Z-r4.L8AEPD/review.json`，SHA-256 `551b63909d8b245608f3b1fdc5ee8d1ebd3c0b29d43fdd03c1ab590c71adeb5c`。审核意见：413、415 与日志 trace_id 已补齐

| 编号 | 级别 | 问题 | 核实 | 处理（`bca3eae`） |
|---|---|---|---|---|
| R4-01 | 中 | 码表漏了合同点名的 422 `secret_in_plaintext`（docs/07 第 1 节，R001、R016），抛出它会变成 500 | 成立 | 登记 `secret_in_plaintext`（422、不可重试，提示改在命令栏或扩展里存），加入承诺表；哪些输入算明文密钥由 T001、T037 判定。另把 docs 与合同里点名的错误码都扫了一遍：只剩 docs/07 第 7 节的 `CURSOR_EXPIRED`，没写状态码，由实现分页的任务登记 |

变异检验（受测提交 `bca3eae`）：26 处，不改入变异时退出码 0；26 处都抓到。日志 `reports/runtime/mutants-20261202T143402Z-t020a-r4/mutants.log`，SHA-256 `f1414056a1a83f9041ec739fd152c4138eea9994db53809e65db31d3ce5b42a3`。

高、中级条数：3、2、1、1。

### 第 1 片第 5 轮

- 审核的提交：第 4 轮记录 `a7e3acd` 为止，重点是 `bca3eae`
- 结论：changes_requested；高 0、中 1、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261202T143437Z-r5.0fMDne/review.json`，SHA-256 `8b6879ff04bc747c258b19d08779a5dad739516ea08ecfba50385b5535078f4c`。审核意见：`secret_in_plaintext` 已正确登记

| 编号 | 级别 | 问题 | 核实 | 处理（`1b7b7c7`） |
|---|---|---|---|---|
| R5-01 | 中 | `ApiError` 构造后 `status`、`retryable` 是可写属性，调用方可以把 412 改成 200，违背“调用处不能换状态码” | 成立 | `code` 只读，`status` 与 `retryable` 每次从码表取；用例：改写三者都报 AttributeError，值不变 |

后续待办：
- 框架异常的 `http_error` 一律不可重试，503 却带着 `Retry-After`：顺手修了，框架的 429 与 5xx 记为可重试（与码表里这些状态的码一致），4xx 不可重试；用例核对 418、500、503。
- `extra_forbidden`：同前。

变异检验（受测提交 `1b7b7c7`）：29 处，不改入变异时退出码 0；29 处都抓到。日志 `reports/runtime/mutants-20261202T144417Z-t020a-r5/mutants.log`，SHA-256 `78ba6752d191e0bda89dfcfa456c90d78f37fd974eb29ccda019e20a98b1840a`。

高、中级条数：3、2、1、1、1。第 3、4、5 轮都是 1 条，连续两轮没有减少，按规则停审；对本轮的修复做收口复核。

### 第 1 片收口复核：没有通过

- 审核的差异：`a7e3acd..46c4731`（第 5 轮的修复与记录）
- 结论：changes_requested；高 0、中 1、低 0；后续待办 1 条（`extra_forbidden`，同前）。审核意见：`ApiError` 的只读属性修复正确
- 原始结果：`reports/runtime/codex-review-20261202T144451Z-rclosing.iF01P9/review.json`，SHA-256 `cde8e9080c8c3c00897c4bd152ceb993738880a23b031d2b42ad68523776aabc`

| 编号 | 级别 | 问题 | 核实 | 处理（`f1f17d0`） |
|---|---|---|---|---|
| R5-C01 | 中 | 框架 429 可重试没有用例：现有 429 用例走的是 `ApiError("rate_limited")`，绕过了框架异常的处理器；参数表还用 `status >= 500` 推导预期 | 成立 | 加一条抛 `HTTPException(429)` 的测试路由；参数表的预期 retryable 改为独立的一列 |

变异检验（受测提交 `f1f17d0`）：框架异常的三处（429 不可重试、5xx 不可重试、4xx 可重试），不改入变异时退出码 0；三处都抓到。日志 `reports/runtime/mutants-20261202T144822Z-t020a-c/mutants.log`，SHA-256 `821b0c895ca82162e4ad6014a81eef9976ba7f7e1a392d18450b1f544f27fdef`。

按停审以后的做法，修复后只复核修复差异。

### 第 1 片收口复核之后的复核，第 1 次：通过

- 审核的差异：`46c4731..10a4ae8`（R5-C01 的修复与记录）
- 结论：pass；高 0、中 0、低 0；后续待办 1 条（`extra_forbidden`，同前）。审核意见：可合并。R5-C01 已修复：新增测试路由抛出 HTTPException(429)，经应用注册的框架异常处理器返回响应。用例独立断言状态码为 429、错误码为 http_error、retryable 为 true。若处理器把 429 判为不可重试，该断言会失败。本次差异未发现新增高、中级缺陷。
- 原始结果：`reports/runtime/codex-review-20261202T144835Z-rclosing.Eee3cf/review.json`，SHA-256 `11d532b85ce3d6d2cb9ed20165c033ee5425293aa5b1cfa570deeb90b65cac24`

高、中级条数：各轮 3、2、1、1、1；收口复核 1，再复核 0。

**结论：第 1 片在收口复核之后的第 1 次复核通过（受审提交 `10a4ae8`）。** 之后只有本记录的提交。
