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

## 第 1 轮

审核 `agent/T006-assets` 到 `b2a5ce4`（合并第 5 片的最新提交以后）。`reports/runtime/codex-review-20261210T093335Z-r1.KdWf7r/review.json`（SHA-256 `a3c17eae43776464dd4454e29ac7ec15f48764fc5dd7effb1f8a3228cc98d7bd`）：要修改，1 高 1 中。两条都核实成立。

- **R1-01（高）撤销了的存入留下的失败任务会被改回排队、误报成功。** 两篇文章的存入，第一篇的抓取失败到底、第二篇还在抓，被没有 `resource:delete` 的令牌撤销：撤销留下资源与第一篇失败的任务（ADR-040）。这时重新抓取第一篇，判断只看任务的状态与次数，回 202；worker 见到存入已撤销就直接结束任务（成功），不发请求，项照旧 `needs_action`，再重新抓取又是 409。修复：取得任务行锁以后另用一条语句读它所属存入的状态（不加锁：撤销先锁存入、再锁任务，反过来会互等），已撤销就 409 `invalid_state`、什么也不改。用例 `test_an_article_of_a_cancelled_save_is_invalid_state_and_its_job_left_as_the_cancel_left_it`：照上面的场景，409，抓取任务与撤销留下的一样，之后跑 worker 也不发请求。
- **R1-02（中）测试没有核对只改回这个资源的抓取任务。** 原来的用例放的是同一资源的别种任务，只能查出任务类型选错；去掉 `LATEST_FETCH` 里的 `payload->>'resource_id' = :id` 照样通过，重新抓取先存的文章会改回后存的那篇的任务。修复（只加用例）：`test_of_two_blocked_articles_only_the_one_asked_for_is_fetched_again`：同一工作区先后两篇受阻的文章，重新抓取先存的那篇，回执指向它自己的任务、它改回排队，后一篇的任务仍是 `blocked`，次数、上限与错误码不变。

ADR-052 第 2 条（存入已撤销的 409，与读存入状态的方式）与验收按上面改写。

检查（`00c3402`）：`tests/security/test_refresh_api.py`、`tests/contract`、`tests/unit` 873 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r1-related.out`（SHA-256 `87c7ebeb39cb461b978edacb2a0ef676e35b07b3443e03615ce7240a3fd669fb`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r1.py`（SHA-256 `20e130aec4defecab887c7a7021d7d84b236246e2144b98ff704c1273e2e3e93`）在 `00c3402`、工作区干净时：未变异 2 passed；2 个变异都被杀死（S6-1、S6-2），没有存活，日志 `s6-r1-mutants-00c3402.log`（SHA-256 `8962a5071396604cb172c395ff605fa8c9293690e3b0033e4f4203e07e8940cd`）。

第 1 轮：高、中级 2 条，误报 0。修复在 `89d8a23`（ADR-052）、`f106094`（代码与用例）、`00c3402`（清单）。

## 第 2 轮

审核 `agent/T006-assets` 到 `547aadf`，重点是第 1 轮的修复 `b2a5ce4..547aadf`。`reports/runtime/codex-review-20261210T101346Z-r2.nWHUtk/review.json`（SHA-256 `8483cbdcca2dbb8689d7ddb7e5b836ec00a8c8c666cbc7b2639fae8e7fb7f68b`）：要修改，0 高 2 中（第 1 轮 1 高 1 中）。两条都核实成立，都在用例里，实现不改。

- **R2-01（中）撤销的用例按建立时刻认任务。** 两篇文章的任务在同一事务里建，`created_at` 相同，`fetch_rows` 只按它排序分不出先后；用例把“第一个”任务改为失败、却固定重新抓取 `/a`。轮到 `/b` 在前时，撤销把 `/a` 的排队任务改成 `cancelled`，即使去掉存入状态的检查，重新抓取 `/a` 也是 409，用例照样通过。修复：新的 `one_failed_of_two` 先按链接找到两篇的资源，再按任务载荷里的资源认各自的任务（推迟 `/b` 的，领到的必须是 `/a` 的）；`fetch_rows` 再按 `id` 排出确定的次序；断言按任务 id 取行。
- **R2-02（中）没有用例覆盖撤销在重新抓取等任务行期间提交。** 原来的用例等撤销返回以后才重新抓取；把读存入状态挪到取任务行锁以前，这个串行的用例照样 409。修复（只加用例）：`test_a_cancel_committed_while_a_refresh_waited_for_the_job_s_row_is_seen`：管理员连接锁住这次存入按 id 排在最后的任务行，撤销（只有 `ingest:write` 的令牌）锁完别的任务行、等在那一行；重新抓取随后也等（在撤销后面，或等撤销拿着的失败任务）；放开以后撤销 200、重新抓取 409，失败的任务仍是 `failed`、次数与错误码不变，之后跑 worker 不发请求。

ADR-052 的验收按上面补写。

检查（`9677897`）：`tests/security/test_refresh_api.py`、`tests/contract`、`tests/unit` 874 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r2-related.out`（SHA-256 `b3c435b1267a7ee23c144a7033617573bf24ad9849429a1cc843193fe4623943`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r2.py`（SHA-256 `bd892a27f75a235e9336c0b4027210d49022431ffd5d113f58f8daf617e25ba4`；每个变异是对一个文件的一组改动）在 `9677897`、工作区干净时：未变异 2 passed；3 个变异都被杀死（去掉存入状态的检查，分别对串行与等锁的用例；存入状态与任务在同一条语句里读、锁在等以前取到的快照上：`FOR UPDATE OF j` 以后重新检查的只有任务行，连接的存入行仍是等锁以前的）。日志 `s6-r2-mutants-9677897.log`（SHA-256 `8a49c0289cb5131ebfdaa0e8b991115c457f4b049c13c4d440bc4a93bc5cb455`）。另把第三个变异单独跑了一次核对失败的原因：重新抓取回 `202`，用例要 `409`，正是这条发现说的回归。

第 2 轮：高、中级 2 条（第 1 轮 2 条），误报 0，第一次没有减少。修复在 `fb94632`（ADR-052 的验收）、`943a045`（用例）、`9677897`（清单）。

## 第 3 轮

审核 `agent/T006-assets` 到 `a5a9f5e`，重点是第 2 轮的修复 `547aadf..a5a9f5e`。`reports/runtime/codex-review-20261210T105506Z-r3.FDeCTU/review.json`（SHA-256 `171b10bf39eb917c25e106ff4cbdb0bb17b0a62f85f5115ea5c6d8aff8f524a1`）：要修改，1 中 1 低，另有 1 条跟进。两条都核实成立。

- **R3-01（中）没有用例守住“读存入的状态不加锁”。** 第 2 轮的用例让重新抓取等撤销提交以后才取得任务行，那时撤销已经放开存入行，给 `SAVE_OF_JOB` 加上 `FOR UPDATE` 照样 409、照样通过；而反过来的次序（撤销先拿着存入行、再等任务行，重新抓取先拿着任务行、再读存入）加锁就互等，PostgreSQL 回滚其中一个。修复（只加用例）：`test_a_refresh_reads_its_save_s_state_without_waiting_for_a_cancel_that_holds_the_save`：另一个连接照撤销的 `LOCK_SAVE` 锁住存入行不放，重新抓取要么结束、要么排在它后面等；断言没有等（`pg_locks` 里排在它后面的为 0），202、任务改回排队，之后撤销照样把任务取消。
- **R3-02（低）ADR-052 的验收写错了夹具。** 写的是 `conftest.stages` 与 `page_double`，用例实际用 `test_fetch_job` 的 `site` 与 `run`：真实的抓取器向本机受控站点发请求。验收照实改写，并加上 R3-01 的情形（`21f14ce`）。

跟进（不计入）：现在每篇文章只排一次抓取。以后同一项有几个抓取任务时，`refreshResource`（按建立时间取最新的）、`getIngestion`（按去重键）与 `cancelIngestion`（按 id 的次序）选任务的规则要统一，那时验证重新抓取 202 以后回执立刻显示处理中、可以撤销。

检查（`c83901c`，工作区干净）：`tests/security/test_refresh_api.py`、`tests/contract`、`tests/unit` 875 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r3-related.out`（SHA-256 `192666a6d5f9dd853d3cc84d94690e8dff1cf686b5289e258111a2b967427567`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r3.py`（SHA-256 `adb1353d82a5d84e8ab2852ed07995d5c33c99f192b850dbf043e1e79453c203`）在 `c83901c`、工作区干净时：未变异 1 passed；4 个变异（读存入时加 `FOR UPDATE`、`FOR NO KEY UPDATE`、`FOR SHARE`、`FOR KEY SHARE`）都被杀死，日志 `s6-r3-mutants-c83901c6.log`（SHA-256 `df578d53baba5033b857f9ddba2a8950b16498343c1c366cfd7d1d842aeeb26b`）。

第 3 轮：高、中级 1 条（第 1、2 轮 2、2 条），误报 0，比上一轮少。修复在 `21f14ce`（ADR-052 的验收）、`696743b`（用例）、`c83901c`（清单）。

## 第 4 轮

审核 `agent/T006-assets` 到 `7f421f5`，重点是第 3 轮的修复 `a5a9f5e..7f421f5`。`reports/runtime/codex-review-20261210T112743Z-r4.F4tqq3/review.json`（SHA-256 `0392d6d6bc86c3d58d5bd6cf8e957c1c1ce4535a1b6d5d39f4a91dc34b08389f`）：要修改，2 中。两条都核实成立，都只缺用例。

- **R4-01（中）等锁的撤销用例绕开了资源行。** 用例里的撤销用只有 `ingest:write` 的令牌，撤销不锁这次存入建的资源（`MADE`）；给重新抓取读资源的 `RESOURCE` 误加 `FOR UPDATE`，用例照样 200 与 409。浏览器会话有 `resource:delete`，同样的次序下撤销拿着任务行等资源、重新抓取拿着资源等任务行，互等。修复：`test_a_cancel_committed_while_a_refresh_waited_for_the_job_s_row_is_seen` 按撤销的凭据参数化（只有 `ingest:write` 的令牌；浏览器会话，撤销以后 `/a` 在回收站）。
- **R4-02（中）凭据失效的用例没有验证 401 先于任务状态的 409。** 持锁的连接提交时任务仍可重新抓取，把 `still_signed_in` 挪到任务状态的判断之后照样 401。修复：`test_a_credential_ended_while_its_request_waited_for_the_job_s_row_changes_nothing` 加一组参数：持锁的连接在提交以前同时把任务改成 `cancelled`（这时任务本该 409），仍是 401。

ADR-052 的验收照此补写（`08f3f4a`）。

检查（`5d8fcef`，工作区干净）：`tests/security/test_refresh_api.py`、`tests/contract`、`tests/unit` 878 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r4-related.out`（SHA-256 `22326124eead258c049ad802ac987f2fa9cb49fbe41c5ac9953227e582297287`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r4.py`（SHA-256 `f1bb6185d1d11a0230265b018c92b0a900ac404630e7811811cb6a432138278a`）在 `5d8fcef`、工作区干净时：未变异 3 passed；2 个变异（读资源时加 `FOR UPDATE`；会话的检查挪到任务状态的判断之后）都被杀死，日志 `s6-r4-mutants-5d8fcef4.log`（SHA-256 `5fb5d4fdc07874a6e9c56b05738d4e017b7381824d0691f4d38e50ebb2d7e9b6`）。

第 4 轮：高、中级 2 条（第 1 至 3 轮 2、2、1 条），误报 0，没有减少（第一次是第 2 轮，第 3 轮减少了，所以这是不减少的第一轮）。下一轮仍不减少就停审、做收口复核。修复在 `08f3f4a`（ADR-052 的验收）、`a0e3a00`（用例）、`5d8fcef`（清单）。

## 第 5 轮

审核 `agent/T006-assets` 到 `7a5ce3a`，重点是第 4 轮的修复 `7f421f5..7a5ce3a`。`reports/runtime/codex-review-20261210T120214Z-r5.VjOVYI/review.json`（SHA-256 `460f7f0a59e4ce812303b44d4c41d7d6aecd1035226eb8fd3f42c05db18cbf2a`）：要修改，1 中，另有 1 条跟进。核实成立。

- **R5-01（中）凭据失效的用例遇到锁的次序回归时会一直等。** 主线程拿着任务行锁时同步调用 `end()`，它另开连接改凭据，没有锁等待的上限；若 `still_signed_in` 被挪到锁任务行以前，重新抓取先锁住凭据再等任务行，`end()` 等凭据，主线程走不到 `holder.commit()`；最后一段等待在 Python 里，PostgreSQL 看不到环，用例挂起而不是失败。修复（只改用例）：共用的 `test_cancel_retry_api.end` 在改凭据以前设 `lock_timeout = '10s'`，等不到就 `LockNotAvailable`、用例失败；跟进里说的 `test_cancel_retry_api.py` 里同样的等锁用例一并受它约束。

检查（`741c3db`，工作区干净）：`tests/security/test_refresh_api.py`、`tests/security/test_cancel_retry_api.py`、`tests/contract`、`tests/unit` 953 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r5-related.out`（SHA-256 `f1388ed6901b27a25214ce7293806f2507ad857bb772bd25803f3f27ce148730`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；清单不变（manifest PASS）。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r5.py`（SHA-256 `694b1e2978cae1c0d9c2910eb13eb7d46845ebc5ea8542423efecc6923729128`）在 `741c3db`、工作区干净时：未变异 2 passed；把会话的检查挪到锁任务行以前的变异被杀死，整个脚本 14 秒结束（以前会挂起），日志 `s6-r5-mutants-741c3dbc.log`（SHA-256 `eee541f87fb3049c2b4c7cdbdef16d8cd39415f6b6808730537e4e84fb7fca93`）。

第 5 轮：高、中级 1 条（第 1 至 4 轮 2、2、1、2 条），误报 0，比上一轮少。修复在 `741c3db`（用例）。

## 第 6 轮

审核 `agent/T006-assets` 到 `5ce9d7b`，重点是第 5 轮的修复 `7a5ce3a..5ce9d7b`。`reports/runtime/codex-review-20261210T121026Z-r6.mkGJ2U/review.json`（SHA-256 `f7614c8535d9a36209019fc573f500d46df4e192745d23d8dbeab82c1d912014`）：要修改，2 中，另有 1 条跟进。两条都核实成立。

- **R6-01（中）刷新接口接受超过 2 MiB 的 JSON 请求体。** docs/07 写明 JSON 与文本请求至多 2 MiB（`contracts/enums.json` 的 `request_text_max_bytes`），而 `BodyLimit` 只匹配 `createIngestion` 的路径，`refreshResource` 的请求体由 FastAPI 整个读进来再校验：`{"target": "content"}` 后面补空白到超过 2 MiB 照样 202。修复：`BodyLimit` 按 `LIMITED`（`createIngestion` 与 `refreshResource` 的路径）匹配，`refreshResource` 的请求体同样按字节在读成 JSON 以前数，超过就 413 `payload_too_large`，多出的部分不读。用例 `test_a_body_over_2_mib_is_refused_before_it_is_read`：多 1 字节 413、任务仍是 `blocked`，恰好 2 MiB 的 202、任务排队。ADR-052 第 2 条、验收与影响的文件照此补写。
- **R6-02（中）拒绝地址的重试用例看的是另一个地址的监听。** `elsewhere.test` 解析到 127.0.0.2，`site` 只监听 127.0.0.1，`site.requests == []` 看不到发往 127.0.0.2 的请求：抓取器若先发请求再按 `address_not_allowed` 拒绝，用例照样通过。修复：`test_fetch_job.unlisted` 在 127.0.0.2 上、登记站点的同一个端口另起一个站点（端口登记过，拒绝它的只能是地址），两个用例看它的请求记录，最后直接向它发一个请求，确认它的监听记得到（`reached`），断言不是空的。跟进里说的 `test_fetch_job.py::test_an_address_the_fetcher_refuses_is_blocked_without_a_request` 一并改用它。

其余：别的 JSON 接口（M1 以来的）同样没有经 `BodyLimit`，早于本片，不在本片改，记为跟进（见下）。

检查（`a734cd8`，工作区干净）：`tests/security/test_refresh_api.py`、`tests/security/test_fetch_job.py`、`tests/security/test_ingestions_api.py`、`tests/contract`、`tests/unit` 1054 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r6-related.out`（SHA-256 `0916c47060263e1f2b7dd2ba1a43ca809f0c3fbe7a87513aafa8027fb3d9acda`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r6.py`（SHA-256 `208993f80f234adfac4d247760fc588dc7421e74954974c1314983884a51e43f`）在 `a734cd8`、工作区干净时：未变异 3 passed；4 个变异（`refreshResource` 的请求体不受上限；抓取器先向被拒绝的地址发出请求、再照样按 `address_not_allowed` 拒绝，对重新抓取与抓取任务的用例各一次；没有登记的本机地址放行）都被杀死，日志 `s6-r6-mutants-a734cd8a.log`（SHA-256 `248a3c893caa447300e0f45cf306740a98de1470938843ac77285561a247522d`）。对照：同一个“先发请求”的变异放在修复以前的 `5ce9d7b` 上（临时检出，跑完已删），两个旧用例都通过（2 passed），即第 6 轮说的漏洞确实存在。

第 6 轮：高、中级 2 条（第 1 至 5 轮 2、2、1、2、1 条），误报 0，比上一轮多，没有减少（第 4 轮也没有减少，但第 5 轮减少了，所以这是新的一次，不是连续第二次）。修复在 `cb39b14`（ADR-052）、`1f2f17f`（代码与用例）、`a734cd8`（清单）。下一轮（第 7 轮）不比 2 条少就是连续两轮没有减少：停审、做收口复核。

**跟进（不计入本轮）。** docs/07 的 2 MiB 对所有 JSON 请求，M1 以来别的 JSON 接口（`patchResource`、搜索等）的请求体仍由 FastAPI 整个读进来、只受 Caddy 的 26 MiB 约束；要 `BodyLimit` 按“除了文件上传的路径，所有带请求体的请求”匹配，影响全部接口，单开一个修复（不属于 T006）。

## 第 7 轮

审核 `agent/T006-assets` 到 `332d277`，重点是第 6 轮的修复 `5ce9d7b..332d277`。`reports/runtime/codex-review-20261210T125236Z-r7.ozZT0y/review.json`（SHA-256 `b0b93130ce18ec92ff4edcf3954f068f4e0c815d597fa268b2dc4cc628a1cbd1`）：要修改，1 中，另有 1 条跟进（与第 6 轮记下的相同：M1 以来别的 JSON 接口的 2 MiB）。核实成立，只缺用例。

- **R7-01（中）刷新接口的用例验不出分块请求超限后照样读完。** 第 6 轮的用例两次都带 `Content-Length` 发整块的请求体，只看回答与任务；中间件按块读、到上限就停的用例只走 `createIngestion` 的路径。若以后 `refreshResource` 的路径只查声明的长度，没有 `Content-Length` 的请求体会被整个读进来，用例照样通过。另外用例用实现里的常量 `REQUEST_BYTES_MAX` 定边界：实现把上限改小一个字节，恰好 2 MiB 的合法请求会被 413，用例也照样通过。修复（只改用例）：中间件的用例 `test_the_body_limit_stops_reading_where_the_body_passes_2_mib` 按两个路径（`createIngestion`、`refreshResource`）参数化，先断言上限是 docs/07 的 2 MiB，再加名字相近的别的路径（多一段、前面多一段、搜索）原样交给路由、不受限制；路由的用例用写明的 2 MiB（`MIB_2`），不取实现的常量。ADR-052 的验收与影响的文件照此补写（`10302f5`）。

检查（`cbec990`，工作区干净）：`tests/security/test_refresh_api.py`、`tests/security/test_ingestions_api.py`、`tests/contract`、`tests/unit` 977 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r7-related.out`（SHA-256 `af88e0370c815cbf8b86dd8bc2e939bb4efc0b23f0374241f18103ddb2d5ee85`）；`ruff check`、`ruff format --check`、`mypy`（122 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s6-r7.py`（SHA-256 `4fbe63b7a1c06e2f38de9ecb02608981274799b2741cf5d33e5799085a075560`）在 `cbec990`、工作区干净时：未变异 3 passed；4 个变异（`refreshResource` 的路径只查声明的长度、分块的照样读完；上限小一个字节；路径只按开头匹配；路径任意位置匹配）都被杀死，日志 `s6-r7-mutants-cbec9908.log`（SHA-256 `d0e0ad51dadca54306b1219f20717f8d85800740fe3302a4685c33698d571e7b`）。

第 7 轮：高、中级 1 条（第 1 至 6 轮 2、2、1、2、1、2 条），误报 0，比上一轮少。修复在 `10302f5`（ADR-052 的验收）、`1b2b9ca`（用例）、`cbec990`（清单）。下一轮是第 8 轮（上限）：没有高、中级就通过；仍有就停审、做收口复核。

## 第 8 轮（上限）

审核 `agent/T006-assets` 到 `eff38de`，重点是第 7 轮的修复 `332d277..eff38de`。`reports/runtime/codex-review-20261210T130121Z-r8.yrxUCW/review.json`（SHA-256 `2b65adad6753917e60fc431b35b91e215cb20784e839731282c1aab74b21fdd1`）：要修改，1 中，另有 1 条跟进（同第 6、7 轮：别的 JSON 接口的 2 MiB）。核实成立，只改用例。

- **R8-01（中）路径匹配的用例要求搜索接口放过超过 2 MiB 的请求体。** 第 7 轮给中间件的用例加的反例里有真实的 JSON 接口 `/api/v1/search`，断言它的 3 MiB 分块原样交给路由：这把已记下的跟进（别的 JSON 接口也应受 2 MiB 约束）写成了相反的验收，以后照跟进把中间件用到搜索上，正确的 413 会让这条断言失败。修复：去掉搜索，只留只差一段、不是合同里任何接口的路径（后面多一段、前面多一段），验的是整条路径匹配；ADR-052 的验收照此改写（`5f874a7`）。

检查（`0b4cf82`，工作区干净）：`tests/security/test_refresh_api.py`、`tests/security/test_ingestions_api.py`、`tests/contract`、`tests/unit` 977 passed，退出码 0，输出 `reports/runtime/t006-mutants/s6-r8-related.out`（SHA-256 `622b1a8be7ff9205ec74b8fef0b5c5dabeff8a6d4c04391deb749f6d83639c83`）；`ruff check`、`ruff format --check` 通过；`verify.py --write-manifest`，docs、reference、design、manifest PASS。第 7 轮的变异脚本在 `0b4cf82` 上重跑：未变异 3 passed，4 个变异（含按开头、按任意位置匹配路径）仍都被杀死，日志 `s6-r8-mutants-0b4cf82f.log`（SHA-256 `03cc22751695b8b3e4357ea2833c427cbfb758c675d2c577436cbac6515fdc9c`）。

第 8 轮：高、中级 1 条（第 1 至 7 轮 2、2、1、2、1、2、1 条），误报 0。到了 8 轮上限、仍有中级问题：按 codex-review 第 4、6 条，对第 8 轮之后的修复（`5f874a7`、`bdc1d1d`、`0b4cf82` 与这份记录）做收口复核。

## 收口复核

审核第 8 轮之后的修复 `eff38de..480d3f2`（`5f874a7` ADR-052 的验收、`bdc1d1d` 用例、`0b4cf82` 清单、`480d3f2` 第 8 轮的记录）。`reports/runtime/codex-review-20261210T130743Z-rclosing.fWolH3/review.json`（SHA-256 `21fa851fb6d9aec0d8cc9da673eb81128c61c05d4719e874439b5670c4a8f80a`）：**通过**，高、中、低级 0 条：四个相近路径都不是 OpenAPI 里的 POST 操作，用例仍验得出按开头、按任意位置的误匹配，要求搜索接口放过超限请求的断言已去掉；ADR-052 与用例一致，清单里 ADR 的字节数与哈希相符。跟进 1 条，同第 6 至 8 轮：M1 以来搜索等别的 JSON 接口落实 docs/07 的 2 MiB 上限，另开修复，不属于本片。

第 6 片收口复核通过，受审到 `480d3f2`；之后只有这份记录的提交。最终验证：`0b4cf82` 上的 `reports/runtime/t006-mutants/s6-r8-related.out`（SHA-256 `622b1a8be7ff9205ec74b8fef0b5c5dabeff8a6d4c04391deb749f6d83639c83`）与变异日志 `s6-r8-mutants-0b4cf82f.log`（SHA-256 `03cc22751695b8b3e4357ea2833c427cbfb758c675d2c577436cbac6515fdc9c`）。合并要等 M1 的签名批准、第 4、5 片先合并（第 4 片 BLOCKED，见 `.ai/state.json`）。
