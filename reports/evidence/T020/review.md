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

## 第 2 片：幂等层

分支 `agent/t020-idempotency-layer`，叠在第 1 片上（审核时以第 1 片的 `a317bab` 为基点）。交付 `backend/app/idempotency.py`：按操作的唯一约束（保险箱按所有者）查键、比较载荷哈希、同体重放、异体 409、在保存点里创建；以及只在测试里挂载的三条创建路由（提醒、导入、保险箱条目）在真实表上的验收。

开审前的变异检验（受测提交 `e37a497`，测试解释器 Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17）：
- 命令：`uv run --frozen python -m pytest -q -p no:cacheprovider tests/integration/test_idempotency.py`
- 不改入变异：退出码 0。12 处抓到 10 处。日志 `reports/runtime/mutants-20261202T141616Z-t020b/mutants.log`，SHA-256 `732e990f08623f674165324dff471215b2eead2faab8bbc0f4ef619788e37a20`。
- 没抓到的两处：
  - 哈希不排序键：路由对请求模型的输出求哈希，字段顺序由模型固定，经路由分不出；`00d464b` 补单元用例，用字面的规范串钉死格式（键在各层排序、无空白、UTF-8 原样），这处变异与“转义非 ASCII”都被它抓到；
  - 查键时不带所有者条件：近似等价，保险箱的行级安全本来只让所有者看到自己的行，SQL 里的条件是多一层保险。

### 第 2 片第 1 轮

- 审核的提交：`a317bab...c549ae3`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 2 条（Idempotency-Key 长度矛盾，同第 1 片；“至少保留 30 天”的保留与清理，归后续记录保留策略）
- 原始结果：`reports/runtime/codex-review-20261202T142200Z-r1.srtrLY/review.json`，SHA-256 `65b81d53dc00f99c2cf5f2488e2d642e45d57756c4f3b2e08fbc09f055361ce2`

| 编号 | 级别 | 问题 | 核实 | 处理（`ebb8c65`） |
|---|---|---|---|---|
| R1-01 | 高 | 重查与插入在同一个外层事务里；服务器默认隔离是 REPEATABLE READ 时，重查看不到对方刚提交的记录，该重放或 409 的都变成 503 | 成立 | `create_db_engine` 对所有引擎固定 READ COMMITTED（psycopg 在每个 BEGIN 里带上，连接池的 `RESET ALL` 不影响），`create_once` 遇到别的隔离级别直接报错。用例：服务器默认 REPEATABLE READ 时，引擎的事务仍是 READ COMMITTED（新连接与池里复用的连接都是），并发用例也在这样的服务器上跑；以 REPEATABLE READ 调用 `create_once` 报错 |
| R1-02 | 中 | 第三次撞上唯一约束后直接 503，没有再查一次胜出的记录 | 成立 | 每次输掉竞争之后都再查一次，最后一次也一样；再查仍没有才 503。单元用例（替换数据库）：前几次胜出的记录被删、最后一次的留着，返回它；一直找不到时 3 次创建后 503 且可重试 |
| R1-03 | 中 | 并发用例的屏障在发请求之前，两个请求可能串行完成，走不到撞约束后的恢复；写两行的保险箱也没在并发下测 | 成立 | 屏障放进测试路由的创建回调里：两个事务都查空之后才插入；改用写两行（resource 与条目）的保险箱路由、同一所有者：同体时恰好一次新建一次重放，异体时一个 200 一个 409，最后只有一条条目、一个 resource |
| R1-04 | 中 | 测试路由用 `model_dump()` 的默认模式，日期与 UUID 是 Python 对象，`json.dumps` 序列化不了；测试模型只有字符串，掩盖了这一点 | 成立 | `create_once` 改为接收请求模型，自己按 JSON 模式导出再求哈希；测试模型加上日期与 UUID 字段，用例：同体重放、换一个 UUID 就 409 |

全部测试在修复后的提交上跑过一遍（单元、合同、集成、安全）：673 个通过，固定隔离级别没有影响别的功能。

变异检验（受测提交为本轮修复）：16 处（加了隔离检查、引擎固定隔离、最后一次再查、JSON 模式 4 处），不改入变异时退出码 0；抓到 14 处。日志 `reports/runtime/mutants-20261202T143456Z-t020b-r1/mutants.log`，SHA-256 `d52473d1c76b3f5aec4e7ef3597d2db03dc39f0aa8ddcc3b1324414dae740623`。没抓到的两处：
- 哈希不排序键：变异的用例选择没包含哈希的单元用例；改了选择后重跑抓到，日志 `reports/runtime/mutants-20261202T143523Z-t020b-r1b/mutants.log`，SHA-256 `b725043129d7bbbd8b3985681672c00fc77ff386318464aef4894ebab34f9117`；
- 查键时不带所有者条件：近似等价，同开审前。

高、中级条数：4。

### 第 2 片第 2 轮

- 审核的提交：`a317bab...` 第 1 轮记录之后的 HEAD
- 结论：changes_requested；高 0、中 3、低 0；后续待办 2 条（同第 1 轮）。审核意见：保存点回滚与最后一次冲突后的重查符合设计
- 原始结果：`reports/runtime/codex-review-20261202T143550Z-r2.qpVALp/review.json`，SHA-256 `f2de6b1496a71acbd3a9d132b1034c115f762231818d6a2730c2cff09bdc23a3`

| 编号 | 级别 | 问题 | 核实 | 处理（`3350a1e`） |
|---|---|---|---|---|
| R2-01 | 中 | 同一作用域里只用过一个键；查找时去掉 `idempotency_key` 条件，用例照样通过 | 成立 | 用例：同一账户用两个键提交同样的载荷，两次都新建、两条记录，各自的键各自重放 |
| R2-02 | 中 | 测试往已有 `options` 的连接串再追加一个 `options`，与测试库原有设置冲突 | 成立 | 把隔离级别合并进原有 `options`；用例：预设 `lock_timeout` 的连接串，两项设置都生效 |
| R2-03 | 中 | 673 个用例通过的说法没有命令、退出码、日志与 SHA-256 | 成立 | 在 `3350a1e` 上重跑并留下日志，见下 |

全部测试（受测提交 `3350a1e`，Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17）：命令 `uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/unit tests/contract tests/integration tests/security`，退出码 0，674 个通过。日志 `reports/runtime/fullrun-20261202T144612Z-t020b/pytest.log`（首行是提交号、命令与环境，末行是退出码），SHA-256 `f20b97177713c481eae31358bdc1a247fd3d8aec41368016bab8d3093fdfa43b`。

变异检验（受测提交 `3350a1e`）：17 处（加了查找不看键），不改入变异时退出码 0；抓到 16 处，剩下的是近似等价的“查键时不带所有者条件”。日志 `reports/runtime/mutants-20261202T144552Z-t020b-r2/mutants.log`，SHA-256 `3edf6ac83f57856ffdbba8a962d929b3aaba4114c42fa6f5e3fd877d1ef1da65`。

高、中级条数：4、3。

### 第 2 片第 3 轮

- 审核的提交：`a317bab...` 第 2 轮记录之后的 HEAD
- 结论：changes_requested；高 0、中 2、低 0；后续待办 2 条（同前）。审核意见：保存点回滚与冲突后的重查符合设计
- 原始结果：`reports/runtime/codex-review-20261202T145022Z-r3.n8WzWp/review.json`，SHA-256 `df52cfc72e918497dc88fe019d4adee8517cf92c8ec3b3ad8484c7665f5020bc`

| 编号 | 级别 | 问题 | 核实 | 处理（`9aefc35`） |
|---|---|---|---|---|
| R3-01 | 中 | 跨操作用例只往导入路由发了一次；把导入误配成查 `ingestions` 也能通过 | 成立 | 同一用例里再向导入路由重放与换载荷：返回首次的 id 且 replayed、换载荷 409 |
| R3-02 | 中 | 测试的连接串辅助函数用 `parse_qsl`，把字面的 `+` 解成空格（`Etc/GMT+8`） | 成立 | 只解百分号转义（与 libpq 一致），其他参数原样保留；用例：预设 `TimeZone=Etc/GMT+8` 与 `lock_timeout`，两项与新加的隔离级别都生效 |

变异检验（受测提交 `9aefc35`）：18 处（加了“导入查错表”），不改入变异时退出码 0；抓到 17 处，剩下的是近似等价的“查键时不带所有者条件”。日志 `reports/runtime/mutants-20261202T150114Z-t020b-r3/mutants.log`，SHA-256 `f4a1b967fcd2e8c7946504e24845b16c13d9a3dad3300f876f64040598e54b95`。

高、中级条数：4、3、2。
