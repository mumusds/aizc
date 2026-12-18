# T007 第 7–10 片的交付分支：合并与冲突解决的记录

T007 第 7 片（短正文存为链接，ADR-060）、第 8 片（结构操作，ADR-061）、第 9 片（结构任务，ADR-062）、第 10 片（抽取重试，ADR-063）各自叠在第 6 片原来的头 `agent/T007-title`（`51934f2a`）上，没有叠在第 6 片的交付分支 `agent/T007-title-land` 上；第 9 片的修复分支 `agent/T007-structure-job-fix`（`c5f5f25f`，第 3 轮通过）又不在第 10 片里（第 10 片只有第 9 片没通过的头 `57bbf9e1`）。所有者 2026-12-18 的长任务指示要求交付前核实第 9 片的修复已经完整带上，所以单开交付分支 `agent/T007-s7-s10-land`：从第 6 片的交付分支出发，先合第 9 片的修复分支（第 7–9 片随之进来），再合第 10 片，最后合第 6 片交付分支的新头。它改 `docs/26_ADR.md`，PR 由人合并，并且要等第 6 片的 PR 合并以后再开。

## 合进来的分支与各自的审核结论

| 合并提交 | 合进来的 | 那一边的审核结论（记录） |
|---|---|---|
| （起点） | 第 6 片交付分支 `agent/T007-title-land`（`e55b37fe`） | 第 6 片 F01–F04 修复单元，审核中（`review-6.md` 文末）。 |
| `afe1e2fb` | `agent/T007-structure-job-fix`（`c5f5f25f`），其中有第 7 片 `agent/T007-short`（`392d7984`）、第 8 片 `agent/T007-structure`（`f728e059`）、第 9 片 `agent/T007-structure-job`（`57bbf9e1`） | 第 7 片 7 轮后收口复核通过（`review-7.md`）；第 8 片 5、6、6 停审，收口复核通过（`review-8.md`）；第 9 片收口复核没有通过，修复分支第 3 轮通过（`review-9.md` 文末）。 |
| `a9734b85` | 第 10 片 `agent/T007-extract-retry`（`7945d9fd`） | 收口复核通过（`review-10.md`）。 |
| `0f10d9c4` | 第 6 片交付分支的新头（`12c67fe1`） | 没有冲突。 |
| `ad349dec` | 合并后补的用例改动 | 见下文“检查”。 |
| （待定） | 第 6 片交付分支的最终头 | 第 6 片修复单元结束以后再合。 |

第 9 片的修复已经完整带上：`git merge-base --is-ancestor c5f5f25f HEAD` 为真；修复只改测试与文字（`tests/integration/test_jobs.py`、ADR-062 的一句、`review-9.md`、`MANIFEST.json`），合并时这几处没有冲突。

## 冲突与解决

`MANIFEST.json` 每次都重新生成，`.ai/state.json` 用第 6 片交付分支的。其余冲突：

- **`afe1e2fb`，`backend/app/api/ingestions.py`（两处，都是说明文字）。** `cancel_ingestion` 的文档用 main 的写法，加上第 7 片关于 `still_signed_in` 的一句；`ENDING` 处的注释用第 7 片的。代码没有冲突：第 7 片的 `ENDING` 锁与 `still_signed_in` 核对原样在 main 的取消代码里。
- **`afe1e2fb`，`tests/security/test_fetch_job.py`。** 导入两边的并集（含 `end`、`event`、`behind`、`fail_for_good`、`retry`）；页面替身用 main 的证书夹具，正文用第 7 片更长的 `'正文' * 250`（ADR-060：太短的正文存为链接，原来的短正文会改变这些用例要测的路径）。
- **`afe1e2fb`，`tests/security/test_refresh_api.py`。** main 按任务状态参数化的断言 `(job, 1, 3, "http_404")`，后接第 7 片的 R7-F02 用例。
- **`afe1e2fb`，`docs/26_ADR.md` 与 `docs/29_REVIEW_CHANGELOG.md`。** 两边都留：ADR-085/086 在前，ADR-060–062 在后。编号不重复。
- **`a9734b85`，`backend/app/api/resources.py`（`refreshResource`，3 处）。** 按阶段分开：
  - `LATEST` 选出 `id, state, attempt, ingestion_id`（两边要的列的并集）。
  - 抓取阶段保留 main 的规则：所属存入已取消时，抓取任务保持取消时的样子，不再排队（ADR-040、ADR-052），`invalid_state`。
  - 抽取阶段保留第 10 片的规则：在任务那一行以后重新读资源，已不可读（例如已进回收站）时 `invalid_state`；只能存入的调用者取消过的存入，抽取任务仍可重读、且不排结构任务（ADR-063）。
  - 文档把两边的说法合在一起。
- **`a9734b85`，`tests/security/test_refresh_api.py`。** 导入两边的并集（`reached`、`record_of`；`from app import extracting, jobs, pipeline, worker`）。
- **`a9734b85`，`docs/29_REVIEW_CHANGELOG.md`。** 两边都留（补一个空行）；`docs/26_ADR.md` 补上一次合并漏掉的、ADR-060 标题前的空行。

自动合并、没有冲突、但两边都改了的：`frontend/apps/web/src/ingest.ts` 与 `src/receipts.test.tsx`（第 7–9 片约 +150 行，叠在第 6 片修复单元新的测试替身上）。它们由下面的全量检查与变异体覆盖。

## 检查

`reports/runtime/t007-s7-s10-land/gates.sh`：在 `0f10d9c4` 上一次跑完全部检查，放在一个 systemd 用户作用域里（内存上限 20 GiB，不用交换区，两小时超时），用了 2322 秒，内存峰值 3.6 GB，没有 OOM。开始与结束时工作区都干净，HEAD 没变，origin/main（`429d7e3e`）是它的祖先。

- `verify.py`：manifest、docs、reference、design、db、prototype 六档 PASS（288 个文件；551、413、50、31、56 项通过）；`check_contract_adr` 通过。
- `run_gates.py --established`：G0、G1（网页 1007 个、另 3 个）、G2（2114 个）、G3（428 个）、G4（190 个）通过。
- G6 一个失败：main 的 `test_a_page_whose_charset_was_written_quoted_is_read_in_it`（T007 交付分支审核 R1 F01）。2642 个通过。
  - 原因：它存入的页面正文只有 63 个字符。第 7 片把短于 `SHORT_CHARS`（500）的正文存为链接，不写版本（ADR-060），所以用例找不到版本。
  - 这是合并第 7–9 片（`afe1e2fb`）产生的语义冲突，两边各自的用例都碰不到。产品没有缺陷。
  - `ad349dec` 把正文改成九句（575 个字符），页面就作为文章保存，用例照旧核对带引号的字符集。改动以前这条用例失败，改动以后通过。
- `approvals.py` 通过（merge_to_main 为 true，没有违规）；`checkpoint.py` 的结论是 continue。

全部检查要在最终候选上重跑一次：合进第 6 片的最终头以后。

## 合并决议的变异体

`reports/runtime/t007-s7-s10-land/mutants.py`：每个变异体撤掉一条合并时必须带上的规则，只跑对应的用例。判定规则同所有者 2026-12-18 的规定：未变异时选中的用例都通过，变异后同样的用例都跑了，并且以断言失败，才算杀死。在 `ad349dec` 上 6 个全部杀死，运行前后工作区都干净（`mutants-ad349dec-wide.log`）：

| 变异体 | 撤掉的规则 | 杀死它的用例（断言） |
|---|---|---|
| 抓取阶段不再拒绝已取消存入的任务 | main 的 ADR-052 | `test_an_article_of_a_cancelled_save_is_invalid_state_and_its_job_left_as_the_cancel_left_it` 等（`(202, '') == (409, 'invalid_state')`） |
| 抽取阶段也按已取消拒绝 | 第 10 片 ADR-063 | `test_an_article_of_a_save_cancelled_by_a_caller_that_may_only_save_is_read_again_with_no_structure_job` |
| 抽取阶段不在任务那一行以后重读资源 | 第 10 片 | `test_an_article_put_in_the_trash_while_its_refresh_waits_for_its_job_is_not_read_again` |
| 只能存入的取消不取 `ENDING` 锁 | 第 7 片 | `test_a_cancel_of_an_item_fetched_again_waits_for_a_request_carrying_its_resource`（the requests never waited） |
| 回执行只按标题判断两次读是否相同，不看类型 | 第 7 片 ADR-060 第 4 条 | 回执用例 `(ADR-060, R1-F04)` 4 个（ERR_ASSERTION） |
| 不读带引号的字符集 | main 交付分支审核 R1 F01（加长以后的用例仍护住） | `test_a_page_whose_charset_was_written_quoted_is_read_in_it` |

同一批变异体先跑过一次，作废，日志改名为 `mutants-ad349dec-narrow.log` 保留。作废的原因：pytest 按 80 列截断失败摘要，失败原因被截掉，pytest 的五个都判成了 INCONCLUSIVE。之后加 `COLUMNS=10000` 重跑，才得到上面的结果。日志与脚本的 sha256 在 `reports/runtime/t007-s7-s10-land/hashes.txt`。
