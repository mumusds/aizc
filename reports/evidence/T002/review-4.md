# T002 第 4 片：审核记录

审核者 Codex（GPT-6.2-Astra，只读），effort 为 xhigh：本片带一处模型外发条件的修复（3b 第 5 次复核的跟进意见）。比较基点 `agent/t002-prereq`（3b 与界面分支合并而成，本片合并它以后树不变），`agent/t002-prereq...HEAD` 正好是本片。原始结果复制在主仓库的运行目录 `reports/runtime/t002-done/raw/`（不入库），变异测试的脚本与结果在 `reports/runtime/t002-done/mutants/`。

合同：本片三部分（显式标签保存率的开发期评测、3b 跟进意见的修复、`README.md` 与任务表、状态），附 3b 的合同（`intent` 任务的入队条件）。

## 修复前：3b 的跟进意见

3b 第 5 次复核（`review-3b.md`）的跟进意见：自动链接外层路径里有 `%20` 时，整段原文解码一次以后自动链接认不出来，编码过的嵌套网址在解码出的 U+00A0 处截断，后面的签名漏检。先写了失败用例（`_askable` 对带 `sig` 的输入返回 `True`），修复在 `a61bfd4`：自动链接的目标在自己的边界内再解码一次。变异测试 `run1.sh`：不解码目标被杀，只读解码后的目标没被杀（没有用例需要写下的样子），补了 `%23` 的用例（解码以后签名成了片段），在 `05027ea` 上重跑 `run1b.log`，两个都被杀。

## 第 1 轮

`raw/codex-review-20261208T060637Z-r1.1ddEpL/review.json`，SHA-256 `f4d281c9d9bbaeed2b41a6b8b9e9866613fe1baae82b12b356c1c689d80a6411`，受审 `c2a6e00`。高 0、中 4、低 1。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | 自动链接的目标会被解码两次，导致合法输入没有建议标签 | 成立：外层已经遍历整段解码一次的原文，内层又解码其中的目标，`<https://e.org/manual/%253Fsn%253Dchapter>` 解码两次才有查询字段 `sn` | 目标只有三种：原文的、整段解码一次的原文的、原文的目标在自己的边界内解码一次的；没有解码两次的。加这条排任务的用例 |
| R1-02 | 中 | 保存率评测用实际返回的资源决定应检查哪些资源 | 成立：漏存第二条链接、链接存成文字片段，旧的断言都能通过 | 按向量核对：每条链接一个资源、按写下的顺序、`links.canonical_url` 以后是向量的 `resource_urls`（与 `intent.urls` 同一个规范化）；没有链接的是一个文字资源；竖线用例（向量不列）单列它存下的地址。然后逐个资源核对标签与备注 |
| R1-03 | 中 | 模型不可用这一行没有用例核对失败后的资源备注 | 成立：两个用例只断言任务状态与标签 | `kept_as_written`：模型不回应、输出被丢弃的用例在 `intent` 任务结束以后读回标签 `ai`（使用者的）与备注“编程笔记” |
| R1-04 | 中 | 57/57 的开发期结果缺少可复核的运行记录 | 成立：没有受测提交、退出码、日志与 SHA-256；本片 PR 还是占位 | 在 `6834d46`（干净）上重跑，日志在主仓库 `reports/runtime/t002-done/retention-6834d46.log`，SHA-256 `0ab14b181e547531108216b9a457a52c5611bd1da976130b5ed8545c2daf17c8`，退出码 0，写进 `README.md`；本片的 PR 写“本 PR”（与 T053 一样） |
| R1-05 | 低 | 验收对照把后端单元测试列入了错误的门禁 | 成立：`quality/gates.json` 的 `tests/unit` 在 G2 | 改成 G2 |

修复在 `6834d46`（代码与用例）与本记录同一提交（`README.md`）。修复后：`test_intent_job.py`、`test_intent_tags_api.py`、`test_ingestions_api.py`、`test_generated_content_api.py`、`test_intent_retention.py`、`tests/unit/test_links.py`、`tests/unit/test_intent.py` 共 535 passed；ruff、mypy 通过。变异测试 `run2.sh`（在 `6834d46` 上）4 个，全部被杀：再解码整段解码过的目标、不解码原文的目标、存入只建第一条链接的项（只跑保存率评测）、链接都存成文字（只跑保存率评测）。

## 第 2 轮

`raw/codex-review-20261208T061626Z-r2.BpiAT5/review.json`，SHA-256 `37c21b3aefa78ae52affc16b8351f5f2f82c85c7bf93df93fe70a4a90d87272c`，受审 `db9b2a0`。高 0、中 3、低 1（第 1 轮是 4）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 29 条纯文字向量都没有核对落库资源的类型 | 成立：没有链接、没有 `type_hint` 的文字是 `note`、`snippet`（D07，`pipeline.kind_of`），评测只看 `original_url` 为空 | 没有链接的输入只有一项，资源是 `note`、`snippet` |
| R2-02 | 中 | 没有用例单独覆盖整段解码后才出现的自动链接 | 成立：每条用例的完整目标都能从原文的自动链接取得 | 加一对用例：`%3C…%3E` 包着、嵌套网址后面是原样写下的 U+00A0，完整目标只有整段解码一次的原文里有；带 `sig` 不排任务，带 `page` 排任务 |
| R2-03 | 中 | 模型持续不可用的用例在重试等待时就核对了标签和备注 | 成立：第一次失败以后任务还在 `retry_wait`，耗尽重试走 `jobs.fail` 的另一条路 | 用例把剩下的每次尝试的等待提前、跑完，任务以 `failed`、`http_status` 结束以后再读回标签与备注；用例改名为 `…_until_it_fails_the_user_s_tag_and_note_kept` |
| R2-04 | 低 | 535 个回归用例和静态检查的通过声明缺少日志依据 | 成立：第 1 轮的 535 passed、ruff、mypy 只有终端输出，没有留日志 | 从本轮起用 `reports/runtime/t002-done/checks.sh`（主仓库运行目录，不入库）在提交上跑，日志记提交、工作区是否干净、环境、每条命令与退出码；第 1 轮的数字以本轮的日志为准 |

修复在 `318053c`。`checks.sh` 在 `318053c`（干净）上：ruff check、ruff format --check、mypy、7 个文件的用例（537 passed）退出码都是 0，日志 `reports/runtime/t002-done/checks-318053c.log`，SHA-256 `d12e25a74a1dbe0f2d329715d38f9e23f435747083364156c9cc129144bd521e`。变异测试 `run3.sh`（在 `318053c` 上；第一条重复了 `run2.sh` 的一条）4 个，全部被杀：不读整段解码后的自动链接、文字存成 `article`（只跑保存率评测）、任务耗尽重试也不失败。
