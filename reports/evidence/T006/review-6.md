# T006 第 6 片审核记录：抓取受阻以后重新抓取（ADR-052）

本片叠在第 5 片 `agent/T006-assets` 上（审核范围是相对它的三点差异），审核合同是 ADR-052 第 1–5 条，以及它引用的 ADR-040（`retryJob` 的界、`invalid_state`）、ADR-050 第 1、4、5 条、docs/07 第 2 节与第 73 行、docs/16 的 `retryJob`。

本片的改动：
- 新文件 `backend/app/api/resources.py`：`refreshResource`，只有 `content` 目标的一种情形。
- `backend/app/api/schemas.py`：`RefreshRequest`；`backend/app/main.py`：接上路由；`backend/app/fetching.py`：`_fetchable` 改名 `fetchable`（接口问的是同一个问题）。
- `tests/contract/test_auth_contract.py`：`RefreshRequest` 与合同的模式比对；`refreshResource` 先于 R017 只提供一部分（`SERVED_IN_PART`）。
- 新文件 `tests/security/test_refresh_api.py`。
- ADR-052、docs/29、`MANIFEST.json`。

审核之前：`tests/security/test_refresh_api.py` 35 个与 `tests/contract`、`tests/unit` 835 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；第 4、5 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-s6.py`：16 个变异体，每个去掉或削弱一条规则（只有 `content` 目标、资源要值得抓、取最新的抓取任务、只取抓取任务、只有 `blocked` 与 `failed` 可以重新抓取、12 次的总数、锁住以后确认会话、锁住任务行、不存在是 404、`resource:write` 的权限、回执指向那个任务、加的一轮与上限），在分离的检出里各跑一次 `tests/security/test_refresh_api.py` 与 `tests/contract/test_auth_contract.py`（`-x -W error`，真实 PostgreSQL）。

- `24bddfd`：日志 `s6-mutants-24bddfd.log`（SHA-256 `8ced57c91af14fd61f3a5bff7c2eb150a0d8ee15af9a84a7c5d3744bfe05df2b`）。未变异 108 个通过；16 个里 14 个被杀，2 个存活：
  - “不限任务类型”：查询去掉 `type = 'fetch'` 以后测试照样通过，因为测试里没有别的任务的载荷也写着这个资源（现在只有抓取任务有 `resource_id`，以后的阶段会有）。
  - “没有任务也不回 409”：单独的“找不到任务”分支与锁住任务行以后的检查重复。
- 修复 `a47a5b6`（ADR 的说法在 `522f332`）：找最新的抓取任务与锁住它合成一条语句（`… ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE`，等锁以后读到的是那时的状态与次数），去掉重复的分支；新增 `test_only_the_resource_s_fetch_job_is_queued_again`：同一个资源旁边有一个更晚建立、载荷也写着它、已经失败的别种任务，重新抓取只改回抓取任务，那一个不动。脚本随代码改了三个变异体的位置（“锁住任务行”改为去掉 `FOR UPDATE`，“回执指向那个任务”跟随变量名，“没有任务也不回 409”换成“没有任务时不先判断”），其余不变。
- `a47a5b6`：日志 `s6-mutants-a47a5b6.log`（SHA-256 `18797a8c78f04f844363ca22022a1fa96885dc56f2a99a61502b9a95ecc2db57`），脚本 SHA-256 `d9790f7f8999f3a7ed00b35ccdc2adbcb2d968e7e97299b3e10bc30da136fd64`。未变异 109 个通过；16 个全部被杀。

## 门禁（审核之前）

`479f11c`：`run_gates.py --established` 全部 PASS（G1 761 + 3，G2 835，G3 385，G4 187，G6 1992），工作区干净。结果 `reports/runtime/t006-slice6-gates-479f11c/20261209T030601-gates/gates.json`（SHA-256 `2d8276d25b296371f66fc37c6ae4ea4efc29448ad5271b417164eb6303434862`）。
