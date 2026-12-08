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

## 第 3 轮

`raw/codex-review-20261208T062510Z-r3.4hewGi/review.json`，SHA-256 `22aa6f38bf81c6f7e25128784dcdc1c43749f0e7a73422d463bb9ecf815f8c93`，受审 `9de9ec8`。高 0、中 3、低 0（第 1、2 轮是 4、3，没有连续两轮不减少，接着审）。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 保存率评测会掩盖链接回执中的重复项 | 成立：先按 `resource_id` 去重，回执多出一项 A 也通过 | 回执的每一项都核对，不去重：多一项就与向量的链接数对不上 |
| R3-02 | 中 | 持续返回 503 的用例允许任务提前耗尽重试 | 成立：没有核对每次提前唤醒都更新了任务，也没有核对用掉的尝试数 | 每次提前唤醒恰好更新一行；结束时 `attempt = max_attempts` |
| R3-03 | 中 | 无可用模型时保留链接备注的声明缺少验收用例 | 成立：没有模型的用例存的是没有链接的文字，只读回标签；空槽位走 `generate.Skipped`，任务以 `succeeded` 结束 | 加 `test_a_save_with_no_model_to_ask_keeps_the_user_s_tag_and_note`：公开内容的槽位为空，存入 ACCEPTANCE，任务以 `succeeded` 结束、没有调用模型，读回标签 `ai` 与备注“编程笔记”；列入验收对照 |

修复在 `4996ec0`。`checks.sh` 在 `4996ec0`（干净）上：ruff check、ruff format --check、mypy、7 个文件的用例（538 passed）退出码都是 0，日志 `reports/runtime/t002-done/checks-4996ec0.log`，SHA-256 `3b461cace22c12f7ed639c8582d292cc555a50a690cb65074b5be8cf055aac7c`。变异测试 `run4.sh`、`run4b.sh`（在 `4996ec0` 上，每个变异只跑它针对的用例，日志记下第一条失败的断言）3 个，全部被杀：存入多建一项重复的（保存率评测：链接对不上）、任务少一次尝试就失败（第二次提前唤醒没有更新到行）、没有模型时清空备注（备注是空串，不是“编程笔记”）。最后一个第一次写错（`user_note` 不许 NULL、没有设工作区、bash 引号），在 `run4b.sh` 里改对，日志里是备注的断言失败，不是处理器报错。

## 第 4 轮

`raw/codex-review-20261208T063357Z-r4.I2Y5tt/review.json`，SHA-256 `a51c4eeee9a3f04ae810dfd31ccff15e6bb08714147ac23c1b68986cd2d00b9a`，受审 `db1faa7`。高 1、中 2、低 0：高、中级合计 3，第 2 至 4 轮是 3、3、3，连续两轮没有减少，按停审规则不再加轮，修复以后对 `db1faa7..HEAD` 做收口复核。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 高 | T002 完成后，current_task 仍指向 T002，阻断 G0 | 成立：`validation/test_contracts.py` 要 `current_task` 是依赖已满足、尚未完成的任务（ADR-014、docs/40 第 89 行）；改回 T002 时 `verify.py --profile docs` 1 failed。本片开审之前没有在本片上跑 docs 档 | `current_task` 指向 T003（M2 里依赖已满足的第一个 P0 任务），`status` 为 `planned`：M1 是硬检查点，人批准以后才开工；`next_action` 写明这一点。M0 出关时也是把 `current_task` 指向下一个任务 |
| R4-02 | 中 | 保存率评测漏查回执之外多写的资源 | 成立：只查回执列出的资源 | 每条输入的工作区是新的：工作区里的全部资源恰好是回执的资源 |
| R4-03 | 中 | 503 重试用例只统计任务领取次数，漏查模型调用次数 | 成立：`attempt` 在领取时递增，不调用模型直接重试也能耗尽尝试 | 保留交给处理器的 `Fake`，第一次与每次唤醒以后，`calls` 恰好多一次对 `down` 条目的 `intent` 调用 |

修复在 `fecb43c`。`checks.sh` 在 `fecb43c`（干净）上：ruff check、ruff format --check、mypy、7 个文件的用例（538 passed）退出码都是 0，日志 `reports/runtime/t002-done/checks-fecb43c.log`，SHA-256 `41f7a51dc5090fe85e42f31bd5d36eb59aef62a95e5ecc09f650faf5d09e5f34`；`verify.py --profile docs` PASS（551 通过）。变异测试 `run5.sh`（在 `fecb43c` 上）3 个，全部被杀：`current_task` 留在 T002（docs 档 1 failed）、存入多写一个不在回执里的资源（保存率评测）、之后的尝试不再问模型（调用只有一次）。

## 收口复核：通过

只审第 4 轮的修复（`db1faa7..cc39948`）。`raw/codex-review-20261208T064453Z-rclosing.NI9GVE/review.json`，SHA-256 `50a438ae2fcd9eea3587b4f49fa011cd9b9596ca06e8b240ee2dfef75eda86b7`。高 0、中 0、低 0：通过，受审的提交是 `cc39948`。

### 最终验证

`cc39948`，开发虚拟机，PostgreSQL 17（`tv-pg17`），`reports/runtime/merge-2026-12-07/verify_all.sh`：

- `verify.py` 的 manifest、docs、reference、design、db、prototype 六档 PASS；`gen_docs.py --check` 退出码 0；`check_contract_adr.py --base origin/main` 通过。
- `run_gates.py --established` 退出码 0：G0、G1（761 + 3）、G2（786）、G3（352）、G4（187）、G6（1596）PASS。`gates.json` 原件复制在主仓库 `reports/runtime/merge-2026-12-07/t002done-cc39948-runtime/gates.json`，SHA-256 `a59add434649caa079f6125d6c97dac08753343da7b5ff8079004cf7081f2d28`；日志 `reports/runtime/merge-2026-12-07/t002done-verify.out`。

## 通过以后：CI 超时与一处低级修复

#108 的 CI 在 `a29e4b0` 上，G3 与 G6 那一项跑过了它的 40 分钟，被取消（`gh run` 48009439679，其余各项通过）。原因：全套 G6 里保存率评测用了 91 秒，单跑只要 8 秒。它的 49 次存入每次都让 worker 走一遍这次会话建过的全部工作区（`cc39948` 的 `junit-G6-1.xml`：`test_intent_retention` 91 秒，G6 共 794 秒；3b 的 `f22ca17` 上 G6 共 688 秒）。修复在 `10512f9`：与 `test_intent_job.py` 的 `alone` 一样，worker 只取这次存入的工作区；断言不变，只改测试。这是低级修复，不再送审。

### 最终验证

`10512f9`，开发虚拟机，PostgreSQL 17（`tv-pg17`），`reports/runtime/merge-2026-12-07/verify_all.sh`：

- `verify.py` 的 manifest、docs、reference、design、db、prototype 六档 PASS；`gen_docs.py --check` 退出码 0；`check_contract_adr.py --base origin/main` 通过。
- `run_gates.py --established` 退出码 0：G0、G1（761 + 3）、G2（786）、G3（352）、G4（187）、G6（1596，708 秒，其中保存率评测 6.3 秒）PASS。`gates.json` 原件复制在主仓库 `reports/runtime/merge-2026-12-07/t002done-10512f9-runtime/gates.json`，SHA-256 `3ff295c81546059a36ce8743709eaa9ddb4d5dbe05f5102f583ddf4eab5d467d`；日志 `reports/runtime/merge-2026-12-07/t002done-verify-2.out`。
