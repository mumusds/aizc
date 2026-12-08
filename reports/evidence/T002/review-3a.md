# T002 第 3a 片（一次存入的生成）的审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：模型外发）审核分支 `agent/t002-generate-save` 相对 `agent/t002-split-contract`（合同分支，本分支接在它之后）的改动：`generate.step` 按 ADR-044 第 3 条读这次存入的原请求（`Request.ingestion_id`、`Saved`），出口把这次调用的运行交给调用方（`Reply.run`）。原始结果复制在 `reports/runtime/t002-gen/raw/`（开发虚拟机上，不入库）。

## 第 1 轮

受审 `94d1528`（合并合同之后为 `e0e8c3b`）。`raw/codex-review-20261208T012516Z-r1.ruWvmu/review.json`，SHA-256 `280050d108e466a2f746e610a58ac6ade42a0309b56ccc89fa635e07b19c5b7a`。高 1、中 2、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-3a-R1-01 | 高 | 资源集合的核对在读出原文之后 | 成立：`READ_SAVE` 先把整段 `input_text` 交给进程，再由 `_saved` 比较集合 | 核对写进查询的 WHERE（`SAVE_NAMED`）：请求没有点名这次存入的全部资源、或有一项缺资源时查询没有行，原文不出数据库；加直接查这条查询的用例（`a41c00b`） |
| T002-3a-R1-02 | 中 | 路由到连接器时，不合格的请求也会等待 | 成立：`Waiting` 在核对之前返回，任务会一直等 | 只读存入项的核对（`OF_SAVE`）放在连接器等待之前；加连接器条目的用例：全部资源等待，部分资源 `save_changed`（`a41c00b`） |
| T002-3a-R1-03 | 中 | 显式的空字符串绕过“没有文字”的判断 | 成立：`input_text: ""` 得到 `Saved("")` | 空字符串与没有一样算没有文字（查询里 `<> ''`），其余空白照原样；用例参数化两种写法（`a41c00b`） |

修复后：`tests/security/test_generate_save.py tests/security/test_generate.py` 38 passed；ruff、mypy 通过。变异测试（`reports/runtime/t002-gen/mutants/run2.sh`，在 `5df0de2` 上）9 个全部被杀：去掉子集、缺资源、超集、空文字的核对，读原文的查询不带核对，连接器之前不核对，不交给 prompt，类型提示读错字段，出口不给运行。

## 第 2 轮

受审 `3080312`。`raw/codex-review-20261208T013804Z-r2.QzBKqT/review.json`，SHA-256 `5ab4fbc2d7a278140b715fb14821600a18b9098207b7b0823e08d7f389619ae3`。高 0、中 2、低 0（3 → 2）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-3a-R2-01 | 中 | 没有输入文字的存入仍会等待连接器 | 成立：连接器之前的核对不看有没有文字 | 先读的核对（`SAVE_HOLDS`）也核对有文字（不为空），只给进程一个布尔值；读原文的查询照旧带全部条件；无文字的用例加连接器路由，两种写法都是 `save_changed`，不带存入时等待作对照（`591062f`） |
| T002-3a-R2-02 | 中 | 空的模型槽让部分资源的请求得到 `no_model` | 成立：路由在核对之前 | 核对移到路由之前：不合格的请求不论路由都是 `save_changed`；加空槽的用例，点名全部资源时是槽的原因作对照（`591062f`） |

修复后：`tests/security/test_generate_save.py tests/security/test_generate.py` 39 passed；ruff、mypy 通过。变异测试（`reports/runtime/t002-gen/mutants/run3.sh`，在 `591062f` 上）9 个全部被杀：去掉子集、缺资源、超集、有文字的核对，核对放回路由之后，读原文的查询不带核对，不交给 prompt，类型提示读错字段，出口不给运行。

## 第 3 轮

受审 `4b48374`（第 2 轮的记录 `060856c` 合并合同之后）。`raw/codex-review-20261208T014349Z-r3.TS2eVw/review.json`，SHA-256 `1345d91f388c332960fc0c82531a4e66d5cc0c0ef141b46fe989850048a9d29f`。高 0、中 2、低 0（3 → 2 → 2）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-3a-R3-01 | 中 | 带存入的请求点名零个资源时抛出 `ValueError` | 成立：空的检查在核对存入之前 | 带存入的空请求是 `save_changed`（零个不是这次存入的全部资源），不带存入的照旧是调用方的错误；加用例（`55d107d`） |
| T002-3a-R3-02 | 中 | 连接器的用例看不出路由前有没有读原文 | 成立：把核对改成 `_saved(...) is not None`，原有断言都还成立 | 连接器用例记录对 `ingestions g` 的查询：等待之前只执行了核对，它只给一列布尔值（`55d107d`） |

修复后：`tests/security/test_generate_save.py tests/security/test_generate.py` 40 passed；ruff、mypy 通过。变异测试（`reports/runtime/t002-gen/mutants/run4.sh`，在 `55d107d` 上）3 个全部被杀：核对改为先读原文，带存入的空请求抛出，核对放回路由之后。
