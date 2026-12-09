# T007 第 14 片审核记录：迁移 0002（ADR-067）

本片叠在 T007 第 13 片 `agent/T007-markdown-job` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-067 第 1–4 条；
- 它引用的 ADR-065、ADR-066，docs/06 第 7 节，docs/21。

本片的改动：
- 合同（提交 `dffbeb4`）：ADR-067；docs/29 第四十九批；`MANIFEST.json`。ADR-067 第 2 条改了 ADR-066 第 5 条：M1 存下的生成文章由迁移补排，不在 worker 启动时。
- 实现（提交 `ab88039`，改测试以后 `a79d52e`）：
  - `backend/app/migrations/versions/v0002_generated_versions.py`（新）：迁移 0002。
    - 把 `content_versions.author_kind` 的约束建回 ADR-065 的样子；
    - 逐个工作区给 M1 存下、还没有版本的生成文章排 `markdown` 任务，最后清空 `app.workspace_id`；
    - 不可回退。
  - `tests/security/test_migration_0002.py`（新）：6 个用例。`tests/integration/test_runtime_role.py`：版本到 `0002`。
  - `a79d52e` 把照 `techvault migrate` 升级以后的约束改为与 ADR-065 的字面比较。原先比的是测试库自己的约束，而测试库本身就是被测的迁移建的：迁移多收一个值时测不出来。ADR-067 的验收一句随之改了措辞（同一提交）。
- 手写约 70 行代码与 190 行测试。

审核之前的检查，都通过：
- 上面两个测试文件与 `tests/security/test_markdown_job.py` 一起 29 个（`-W error`，两种顺序各一次）；
- `tests/integration/test_runtime_role.py` 8 个（单独一个进程）；
- `tests/unit` 与 `tests/contract` 1230 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写测试时的两处发现：
- 测试库是整个会话共用的，里面已经有 `ai` 的版本。把约束改回 M1 的样子时要加 `NOT VALID`（只管以后写的行），否则改不回去。真正按 M1 建好的库里不会有 `ai` 的版本，迁移照常校验全部行。
- 测试里 worker 默认只处理本测试自己的工作区（`test_fetch_job.alone`）。两个工作区的用例把第二个工作区也加进去。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–13 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s14.py`（SHA-256 `a10dad3c94a939c44680a7f304be457dfbd493192119ef31341f1e28393ce120`）有 19 个变异体，每个去掉或削弱一条规则：
- 约束：没有 `ai`；多收一个 `model`；升级时不改约束；
- 补排的条件：升级时不排；任何处理状态、已有版本、不是生成的、不是文章、存入里没有 Markdown 也排；回收站里的不排；
- 任务：同一个键再排（不 `ON CONFLICT DO NOTHING`）；去重键的版本号不对；去重键不含 Markdown 的哈希；任务类型不对；载荷里没有存入；
- 工作区：不逐个设置；最后不清空；只排第一个工作区；报的个数只算最后一个工作区。

两个变异体是等价的，没有放进脚本：
- `set_config` 的第三个参数改成会话级：最后照样清空。
- 查询里去掉 `r.workspace_id = %s`：行级安全已经只给当前工作区的行。

在分离的检出里，每个变异体各跑一次 `tests/security/test_migration_0002.py`（`-x -W error`）。

- `a79d52e`：日志 `t007s14-mutants-a79d52e.log`（SHA-256 `46438114ce5cf97d3ebaeb55a28b8f5c97be4386bc006a6564650b49b50f0692`）。未变异 6 个通过；19 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`a79d52e` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 04:29–05:03 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1230） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2148） |

结果在 `reports/runtime/20261209T122919-gates/gates.json`（SHA-256 `6a7fd7c7ce7defa6092955746bf71f4800e93e54a5af49ea4587961006d276b1`），副本在 `reports/runtime/t007s14-gates-a79d52e/`（不入库）。
