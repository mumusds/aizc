# T002 第 3b 片（intent 任务）的审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：模型外发与存入）审核分支 `agent/t002-intent-job` 相对 `agent/t002-generate-save`（第 3a 片，本分支接在它之后）的改动：存入任务按 ADR-044 第 3 条排 `intent` 任务，任务经 `generate.step` 请模型补充标签，严格校验输出，存为 AI 标签，记 `ai_runs.result.output_valid`。原始结果复制在 `reports/runtime/t002-job/raw/`（开发虚拟机上，不入库）。

本片的手写代码约 340 行、测试约 345 行，合计超过 400 行的建议上限：入队条件、提示词、输出校验与存标签是一条路径，拆开以后哪一半都验不了验收，所以作为一个 PR。

## 第 1 轮

受审 `4d7e308`。`raw/codex-review-20261208T015520Z-r1.Q0ox2a/review.json`，SHA-256 `8aed46cf23d94d103605e048036a703e9006ad1f5013b260cee1f6a3a48a8cff`。高 2、中 4、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-R1-01 | 高 | 凭据检查漏掉 Markdown 链接显示文字里的 URL | 成立：`[https://hooks.slack.com/services/T/B/X](https://example.com)` 只有目标进入 `link_spans`，`_askable` 返回 True | `_askable` 另外按写下的样子读出每个 http(s) URL（到第一个链接不会含有的字符为止），与 `link_spans` 的一起查；参数化用例加显示文字是机器人回调、签名地址的两条与一条对照 |
| T002-R1-02 | 高 | 置信度按 float 解析会放过越界值、丢精度；严格的 int 拒绝写成 4.0 的位置 | 成立：`1.0000000000000001` 读成 1.0 通过；JSON Schema 2020-12 的 integer 包括 4.0 | 回应的数字按写下的样子读（小数为精确的 `Decimal`），置信度是 `Decimal`、原样存进 `numeric`，`numeric` 存不下的（小数点后超过 16383 位）不收；位置是 JSON 整数，没有小数部分的数（4.0、6e0）读成 int，太大的不转换、直接不收；NaN 与 Infinity 读成 float，不是 `Decimal`，不收。用例逐条核对 13 种写法，另有一条核对数据库里原样存下 30 位小数 |
| T002-R1-03 | 中 | 租约回收会重新计不合格输出的补问次数 | 成立：`range(TRIES)` 每次进入 `run` 从零开始 | 任务开始时数这个任务已记下 `output_valid=false` 的运行（同一用途），只再问剩下的次数；没有剩下的就以 `invalid_output` 失败。`intent` 任务不能由使用者重试（`retryJob` 只收存入任务），所以不用区分重试。用例预先记下 1 条、2 条不合格的运行（外加一条合格的、一条别的用途的不算），模型只被问 1 次、0 次 |
| T002-R1-04 | 中 | 并发合并时同一资源可以同时有同键的用户标签与 AI 标签 | 成立：两边的 `NOT EXISTS` 互相看不到未提交的行，主键含 `assignment_source` | `_store` 存之前按编号锁住这次存入的资源（`FOR UPDATE`，与 `_merge` 锁同一行）；`_tag` 同样锁住资源，写使用者的标签时删掉同键的 AI 标签。用例：任务正要存时另一个事务锁住资源、写使用者的同键标签，任务的写入等它提交后不存那个键；AI 标签先存、再存入同一链接带同键 #标签，AI 标签换成使用者的 |
| T002-R1-05 | 中 | 回应过大、主机解析不到时任务直接失败 | 成立：两者都没有可读的输出，却不在 `UNANSWERED` 里 | 加进 `UNANSWERED`，按任务的尝试次数稍后重试；用例对 `UNANSWERED` 的每个原因核对重试，预算用完核对失败 |
| T002-R1-06 | 中 | 测试的 worker 会领取别的用例遗留的 intent 任务 | 成立：`worker.cycle` 遍历所有工作区 | 用例里的 worker 只看这个存入者的工作区（`alone`） |

修复在 `d06b882`、`c709495`、`be8e8e4`、`3d6a8fc`。修复后：`tests/security/test_intent_job.py` 87 passed；连同 `test_intent_tags_api.py`、`test_generate_save.py`、`test_generated_content_api.py`、`test_ingestions_api.py`、`tests/unit/test_intent.py` 共 299 passed；ruff、mypy 通过。变异测试 `reports/runtime/t002-job/mutants/run3.sh`（在 `c709495` 上）15 个，14 个被杀。存活的是“`_store` 不锁资源”，原因有两层：
- 用例里的标签是新的，任务插入 `tags` 时先等对方未提交的唯一键；
- 模型给了两个键，前一个键的插入在外键检查时等资源行锁，等到后面那个键时对方已提交。

用例改成工作区已有这个标签、模型只给冲突的那一个键（`be8e8e4`、`3d6a8fc`），之后被杀（`run3b.sh`，在 `3d6a8fc` 上）。
