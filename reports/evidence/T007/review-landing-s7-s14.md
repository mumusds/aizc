# T007 第 7–14 片的交付分支：合并与冲突解决的记录

第 7–10 片的交付分支 `agent/T007-s7-s10-land`（`583c603d`，合并审核第 4 轮通过，见 `review-landing-s7-s10.md`）以后，第 11–14 片的终审头各自叠在旧的第 11 片上：
- 第 11 片 `agent/T007-markdown`（`1703922f`，Markdown 原件转成块，ADR-064）；
- 第 12 片 `agent/T007-author-ai`（`c593eda0`，正文版本的作者加 `ai`，ADR-065）；
- 第 13 片 `agent/T007-markdown-job`（`e131c93a`，生成文章的首个正文版本，ADR-066）；
- 第 14 片 `agent/T007-markdown-backfill-fix`（`f831bbdf`，迁移 0002，ADR-067）。

它们都没有叠在第 7–10 片的交付分支上，而且 main 在此期间合入了 #123（T006 第 8 片 `getContent`，ADR-069，`7cf70ce5`）。所有者 2026-12-19 的指示要求按最新已审核的成果集成，不丢任何已审核的修复，集成后的代码重新验证。所以单开交付分支 `agent/T007-s7-s14-land`：
- 从 `583c603d` 出发；
- 先合最新 main，再按试合记录的顺序合第 11、12、14、13 片的终审头；
- 第 6 片的最终头在它的修复单元结束以后再合。

这个分支改 `docs/26_ADR.md`、`database/`（第 12 片）与生产依赖（第 11 片的 markdown-it-py 4.3.0 与 mdurl 0.1.2，所有者 2026-12-19 已批准），PR 由人合并。

## 合进来的分支与各自的审核结论

| 合并提交 | 合进来的 | 那一边的审核结论（记录） |
|---|---|---|
| （起点） | `agent/T007-s7-s10-land`（`583c603d`） | 合并审核第 4 轮通过（`review-landing-s7-s10.md`）。 |
| `a5f982a0` | main `7cf70ce5`（#123） | 所有者已合并；T006 第 8 片的审核在 `reports/evidence/T006/review-8.md`。 |
| `b32fa396` | 第 11 片 `agent/T007-markdown`（`1703922f`） | 见 `review-11.md`。 |
| `9bbd175c` | 第 12 片 `agent/T007-author-ai`（`c593eda0`） | 见 `review-12.md`。 |
| `dcce0396` | 第 14 片 `agent/T007-markdown-backfill-fix`（`f831bbdf`） | 见 `review-14.md`。 |
| `f4891035` | 第 13 片 `agent/T007-markdown-job`（`e131c93a`） | 见 `review-13.md`。 |
| `6597abdd` | ADR-066 与 main 对齐（不是合并） | 见下文。 |
| `85bf31f8` | main 的 `getContent` 用例按第 7 片的短正文规则调整（不是合并） | 见下文“检查”。 |
| （待定） | 第 6 片交付分支的最终头 | 第 6 片 C01、C02 修复单元结束以后再合。 |

第 11–14 片的终审头都是各自分支现在的头（`git rev-parse` 与 origin 一致，2026-12-20 核对），合并以后都是本分支的祖先。

## 冲突与解决

`MANIFEST.json` 每次都重新生成；`.ai/state.json` 用本分支的，开 PR 以前统一改写一次。冲突的文字由两个脚本按同一规则处理（`reports/runtime/t007-s7-s14-land/resolve_docs.py`、`resolve_log.py`）：

- **`docs/26_ADR.md`（`a5f982a0`）。** main 的文字原样不动：ADR-069 紧接 ADR-058。本分支的一组 ADR（059、085、086、060–063）接在它后面。编号不重复。
- **`docs/29_REVIEW_CHANGELOG.md`（每次合并）。** 两边的批都留，按批号从新到旧排：68、67、51、49–41、40。
- **`tests/security/test_content_sandbox.py`（`b32fa396`）。** 导入两边的并集：第 11 片的 `Callable`，本分支的 `cast`。
- **`backend/app/worker.py`（`f4891035`）。** 与试合记录（`reports/runtime/t007-land-trial-s13`）相同：
  - **保留本分支的 `_write`**：它用 main 的 `_before_commit(deadline, lost)`。这个检查对每个写回都在任务行锁下、任务标记为 `succeeded` 以后、提交以前看心跳（ADR-050 第 2 条、ADR-058 的代价）。
  - **去掉第 13 片的 `_unless_lost`**：它是第 13 片第 6 轮（R6-F01）为成功写回加的同一检查，现在与 `_before_commit` 重复。（合并审核第 1 轮注：这个判断不对，已恢复，见文末。）
  - **`jobs.complete` 改传 `last`**。
  - **保留第 13 片其余的改动**：模块说明，以及 `_write_back` 里 `jobs.fail` 以前看 `lost` 的一句（R3-F01、R4-F01）。这样 `worker.py` 相对本分支的改动与试合记录逐行相同。
- **`tests/security/test_markdown_job.py`（`f4891035`，语义冲突）。** 存入回滚的用例替换了 `worker._before_commit`，替身原来是一个参数的旧写法，合并后这个用例失败（试合时 `seen == []`，任务停在 running）。现在替身取 `(deadline, lost)`，并把两个参数都转给真的检查。
- **`docs/26_ADR.md`（`f4891035`）。** ADR-066 的“影响的文件”一行用第 13 片的；第 14 片的 ADR-067 接在它后面。
- **ADR-066 的文字（`6597abdd`）。** 原来写的是“任务开始失败（`jobs.fail`）以后，只靠数据库的租约围栏”，与 main 的 ADR-058 代价一节矛盾：那一节说失败的写回与别的写回一样看心跳。现在改为与 main 一致，并写明第 6 轮的成功检查在落地时由 `_before_commit` 承担，行为不变。

自动合并、没有冲突、两边都改了的文件由下面的检查覆盖。

## 检查

`reports/runtime/t007-s7-s14-land/check.sh 6597abdd` 只跑一次 pytest，放在限内存的作用域里，用了 834 秒，内存峰值 0.67 GB，没有 OOM；开始与结束时工作区都干净。它跑本分支相对 main 改过的全部测试文件，外加 main 的 `tests/security/test_content_api.py`。

- **结果：** 1710 个通过，11 个失败，失败的全在 `test_content_api.py`。产品没有缺陷，是合并 #123 带来的语义冲突，两边各自的用例都碰不到：
  - 第 7 片把正文少于 `SHORT_CHARS`（500）的网页按网址保存，不写版本（ADR-060）。所以“没有块的版本”那个用例（`EMPTY`）拿不到版本。
  - 第 7 片把共用的 `ARTICLE` 加长成两段（ADR-060 第 5 条）。`another_version` 原来要求文章正好一段，所以另外 10 个用例在取段落时出错（`ValueError`）。
- **修复 `85bf31f8`：**
  - 空页面以 `hints.type_hint: article` 存入。按 ADR-060 第 3 条，指明是文章的照样写版本，这正是“没有块的版本”这个用例需要的前提。
  - `another_version` 改文章的第一段。
  - ADR-060 第 5 条补一句，说明这两处。
- **修复以后：** `test_content_api.py` 36 个全部通过（`content-api-uncommitted/`：在提交以前的同一份改动上跑，提交时没有再改）。
- ruff、ruff format、mypy（全部 153 个源文件）通过。
- 生产依赖只多了 markdown-it-py 4.3.0 与 mdurl 0.1.2（`backend/pyproject.toml`、`uv.lock`），所有者 2026-12-19 已批准。

最终候选（合进第 6 片的最终头以后）要重跑全部检查：verify 六档、`check_contract_adr`、`run_gates.py --established`、`approvals.py`、`checkpoint.py`。

## 合并决议的变异体

`reports/runtime/t007-s7-s14-land/mutants.py` 的运行与判定沿用 `t007-s7-s10-land/mutants.py`，只换了变异体清单。在 `6597abdd` 上：

| 变异体 | 撤掉的规则 | 结果 |
|---|---|---|
| main 的 `_before_commit` 不再看心跳 | 第 13 片 R6-F01，落地后由它承担 | 杀死：`test_a_lease_lost_once_the_write_back_s_last_check_is_done_writes_nothing` 等 6 个用例跑完，以 `AssertionError` 失败 |
| 成功写回不带最后检查 | 第 13 片 R6-F01、R7-F01 | 杀死：同上 |
| 去掉第 13 片在 `jobs.fail` 以前看 `lost` 的一句 | 第 13 片 R3-F01、R4-F01 | 存活（合并审核第 1 轮注：不等价，判断错了，见文末），原判为等价：紧挨在它前面的 `last()` 就是 `_before_commit`，同一个事件已经置位时它先抛出 `LeaseLost`，由外层按租约丢失处理，什么也不写；两者之间没有会等待的操作。保留这一句是为了不改第 13 片审核过的代码。 |

原始结果的 SHA-256（`reports/runtime/t007-s7-s14-land/`）：

```
8f1b71c9e577b5bd77e28de418200db681d72b569c51c58887f9eddf0ee477a3  check.sh
c62bf3a0b77ae8e0e26de151caf4fea83e7421b14cdb3771020ac2e74b92c7db  mutants.py
86fa9f452a660a5ab8983bceceb4581979c46f73272e57d8eebdf617519ff406  resolve_docs.py
f8d65a7413baf30525c0c71847f622de0e36a5eb4e52d89ac6df860972bc506a  resolve_log.py
2be82b2e31cec9241528f6e119a7866df186e9c887258ae5a14d105cc3cfbf38  check-6597abdd/head.txt
4c28d2a69db328de8b234a8272fbd410fd9394e58047c83a5efafa07447a6887  check-6597abdd/exits.txt
32baf1b36e130df4e758bd2e17f3101844139506a6dc63635e5b9d0538780b36  check-6597abdd/pytest.out
0bb0207ee39381f813e156c95d91801dc2c084d27ccf6162950bffb3382a3d7a  check-6597abdd/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-6597abdd/status-after.txt
530a347e99725ff5783b66ae0663f8af2e23b568956751903da0964f5b51a279  content-api-uncommitted/exits.txt
491a32f17a5cea582435f30a8fd3143559b1a632508c950b7dfca69ea323298f  content-api-uncommitted/pytest.out
```

## 合并审核第 1 轮：0 高 2 中 2 低；全部成立，全部修复（2026-12-20）

**审核。** Codex（`gpt-6.3-astra`，xhigh，只读）审 `583c603d..011cc660` 里本分支做的部分：各次合并的冲突解决、两次改动，以及两边相遇处自动合并的代码。启动脚本 `reports/runtime/t007-s7-s14-land/review-r1.sh`，原始结果的副本在 `review-r1/`。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| F01 | 中 | 去掉 `_unless_lost` 改变了成功写回最后两项检查的顺序。main 的 `_before_commit` 先看心跳、再读步长时钟；第 13 片在它之后再看一次心跳。心跳恰在读时钟时报告租约丢了，合并版照样提交，第 13 片会回滚。“行为不变”不成立。 | 成立：新用例在合并版的写法上失败（下表变异体 #4）。 | 恢复第 13 片的 `_unless_lost`，成功写回传 `_unless_lost(last, lost)`，并改写它的说明：`last` 已经看过一次心跳，它在读时钟以后再看一次，所以提交以前最后看的仍是心跳；失败的写回由 `last` 看（ADR-050 第 2 条）。ADR-066 改回第 13 片的说法，并写明这一点。新用例：成功写回在这时丢了租约，整个回滚。 |
| F02 | 中 | 去掉 `jobs.fail` 以前看 `lost` 的那一句不是等价变异：心跳恰在 `last()` 读时钟时报告丢了，原代码不开始 `jobs.fail`，变异后会开始，会取连接，最后一次尝试还会等文章的行锁，虽然最后回滚。 | 成立：原来的“等价”判断错了。 | 更正上文的判定；新用例在同一时机断言不调用 `jobs.fail`，变异体 #3 被杀死。 |
| F03 | 低 | `markdowning.py` 的模块说明仍写“任务开始失败以后只靠数据库的租约”。 | 成立。 | 改为：失败的写回在任务行锁下也看心跳，外加数据库的租约，丢了就连同文章的结束一起回滚。 |
| F04 | 低 | ADR-064 第 2 条（空标题补资源的标题）与 ADR-066 第 5 条（worker 启动时补排）已被后面的决定改写，合并时没有标出。 | 成立：`review-13.md` 把这两处留给合并时统一。 | 两条原地注明以 ADR-066 第 2 条、ADR-067 第 2 条为准，原文保留。 |

**提交 `a5aa2ac0`。**
- `backend/app/worker.py`：恢复 `_unless_lost`。现在它相对第 13 片只多了 main 的改动和说明里的一句。
- `backend/app/markdowning.py`：模块说明。
- `docs/26_ADR.md`：ADR-064、ADR-066。
- `tests/security/test_markdown_job.py`：
  - 新的 `StepClock` 替换 worker 用的 `time`，其他名字仍是真的 `time` 模块。只有在 `_before_commit` 的检查里读步长时钟，并且已经到了用例设定的时机，它才把这次尝试自己的事件置位，而且只置位一次。
  - 两个新用例：
    - `test_a_lease_lost_as_the_success_s_last_check_reads_the_step_clock_writes_nothing`（F01）；
    - `test_a_lease_lost_as_the_last_check_before_failing_reads_the_step_clock_begins_no_failure`（F02）。

**检查。** `reports/runtime/t007-s7-s14-land/r1fix-check.sh a5aa2ac0`，在限内存的作用域里跑，开始与结束时工作区都干净。
- 两个新用例通过。
- `test_markdown_job.py`、`tests/integration/test_worker.py`、`tests/integration/test_jobs.py` 共 341 个通过。
- ruff、ruff format、mypy 通过。

**合并决议的变异体（`mutants-r1fix.py`，判定同前）。** 第一次运行（`r1fix-a5aa2ac0/mutants.log`）里，#1 只跑第 13 片的成功用例，结果存活：恢复 `_unless_lost` 以后，成功写回由它兜住。#1 撤掉的是 main 的规则（每个写回都看心跳，失败的也算，ADR-050 第 2 条），所以改成跑 main 那个“租约丢了以后写回失败”的用例，重跑全部 4 个（`mutants-2.log`）：

| 变异体 | 撤掉的规则 | 结果（`mutants-2.log`） |
|---|---|---|
| #1 main 的 `_before_commit` 不再看心跳 | main 的 ADR-050 第 2 条 | 杀死：`test_a_failure_written_back_once_the_lease_was_lost_while_it_waited_writes_nothing`，以 `AssertionError` 失败 |
| #2 成功写回不带任何最后检查 | 第 13 片 R6-F01、R7-F01 | 杀死：`test_a_lease_lost_once_the_write_back_s_last_check_is_done_writes_nothing` 等 6 个用例 |
| #3 去掉第 13 片在 `jobs.fail` 以前看 `lost` 的一句 | 第 13 片 R3-F01、R4-F01（F02） | 杀死：F02 的新用例 |
| #4 去掉 `_unless_lost`，成功写回只带 `last`（即 `6597abdd` 的写法） | 第 13 片 R6-F01（F01） | 杀死：F01 的新用例 |

原始结果的 SHA-256（`reports/runtime/t007-s7-s14-land/r1fix-hashes.txt`）：

```
36c8fbe79a23cb0a304ca7c2eb264c75fc0e86a057b423f0c1ea5b4aa94b75a7  review-r1.sh
35f52806d9c6619c1ea7cfb5c70df5105771f5c27d6f6e85ba9ab90eed8907d4  review-r1.out
316fcc612c71452b12df398dcb453e8fff6386fa313ff27a9a39120a7d8e7a44  review-r1/review.json
207d0a96f7588ed1e5818206026928e35bdb0d6b82fca5c6e8b4ad97bc73c91d  review-r1/codex.log
31332d9e7f98b8e7d865e99b8734e2e50f981e982306ff970113ddd8fd162637  review-r1/prompt.md
475bc092ea36d073971101c4ee967dd07f562bb9238a8224160c9c826b018555  review-r1/meta.txt
dd3f6ebf66eca504afab3cb8108f66c11f61579e6a5ac75524fa2e0513cffeb8  mutants-r1fix.py
3cf65b9c564ae6737e2e696eb9ba98e4f1e009a82a31e610d6bfc966fcceb888  r1fix-check.sh
80ef39d17378593b7d053bb45a7d279453f5c9880bae0f06b1892ea6eced93c8  r1fix-a5aa2ac0/head.txt
2f0a3ea91ddcac2d3453c1e9f430849e01ba325e4677a4f40834263388c2f813  r1fix-a5aa2ac0/exits.txt
72fbac0bec34d21ce79c977b03cb216d985aff45bc5fec62ec79a4be2a40c512  r1fix-a5aa2ac0/new-tests.out
48becc7a0489311a8bbd41d52f4e0132bd458957484ec6db4bb302a14be2ed2a  r1fix-a5aa2ac0/markdown-job.out
51f8f8840b2cded5e461a71b70c99c8c1cc72d54d2c9b8f78a961aa097e341c3  r1fix-a5aa2ac0/mutants.log
c5d15a210a4b2414dadb57d91fbe7450d01ab99bd968858cd081668d9ae36c65  r1fix-a5aa2ac0/mutants-2.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r1fix-a5aa2ac0/status-after.txt
```

## 合并审核第 2 轮：0 高 0 中 0 低；通过（2026-12-20）

**审核。** Codex（`gpt-6.3-astra`，xhigh，只读）审 `583c603d..32fced34`，只看第 1 轮的修复 `a5aa2ac0` 与记录 `32fced34`。启动脚本 `reports/runtime/t007-s7-s14-land/review-r2.sh`，原始结果的副本在 `review-r2/`。

**结论：可以合并。** F01–F04 都已修复：
- main 在行锁里看心跳的检查保留，第 13 片的检查顺序也保留；
- 在现有夹具下，`StepClock` 只在受测的那次尝试里触发；
- 两个新用例分别截住变异体 #4 和 #3；
- 文档与修复后的行为一致。

**没有核对的（Codex 的 `not_checked`）。**
- 审核是只读的，所以没有跑 PostgreSQL 集成测试、完整变异与静态检查。控制流靠读代码和在内存里挂回调核对：用 `git show` 配 `python3 -I -B -S -c`（Python 3.14.4），在 `6597abdd`、`7cf70ce5`、`32fced34` 上跑，都以 0 退出。
- `reports/runtime/` 不在工作树里，原始审核结果、341 个用例的运行记录、4 个变异体的实际输出及它们的 SHA-256 没有独立核对。
- 按本轮范围，各切片与落地的其他改动没有再审。

本轮计数（高加中）是 0，按 codex-review 第 3 条通过。第 6 片的 PR 合并以后，把它合进本分支，再跑最终检查。

原始结果的 SHA-256（`reports/runtime/t007-s7-s14-land/r2-hashes.txt`）：

```
341b4c8602c3311b2316bb59e31276ccf3fe48d223eb888f0dcc4956f9d2148d  review-r2.sh
84acf6b9c98c57c88109c55a352b2177d1c162d7b450b9592293f4190920ebd3  review-r2.out
222e755b69b48d602919454e572b4c435f95a0af9e63a7990ef9c7a4f1deb41f  review-r2/review.json
a94ccf3cfe8b5fd3227ef356dde2448e544703add8593b3043ed2552af88a51a  review-r2/codex.log
71daf52dcc33e363fca408b153a4f4bae7c93d022a28b1a5b7ea33212fabebbc  review-r2/prompt.md
b155c02a9a0291dae6499f66931d7b0fe3da77c02749bae6ca364f28a125ac40  review-r2/meta.txt
```

## 合入第 6 片的终版（2026-12-20）

第 6 片的 C01、C02 修复单元第 2 轮通过以后，它的交付分支合入 main `7cf70ce5`，终版是 `a5c66978`（PR #124，交人合并）。本分支以前只含第 6 片到 `1c79244c` 为止的提交，现在把终版合进来：合并提交 `420d7b83`。

**冲突与解决。**
- 只有 `docs/26_ADR.md`、`docs/29_REVIEW_CHANGELOG.md` 与 `MANIFEST.json` 冲突。前两个文件各有一处，第 6 片那一侧是空的（它只改了冲突上方 ADR-086 的几行），所以保留本分支一侧：
  - docs/26 是 ADR-060 到 ADR-067；
  - docs/29 是第四十二到四十九批。
- 核对：合并后 ADR-059 到 ADR-086 的全文与 `a5c66978` 逐字相同；main 的全文仍在前面；docs/29 相对 `a5c66978` 没有删掉一行。`MANIFEST.json` 重新生成。
- `receipts.test.tsx` 与 `ingest.ts` 没有冲突，自动合并。但第 7–10 片也改过这两个文件（相对 `a5c66978`，回执用例多 116 行，`ingest.ts` 差 52 行），所以第 7–10 片的回执用例现在跑在第 6 片终版的替身下面，要重新跑一遍。
- `.ai/state.json` 自动合并，取了第 6 片一侧；本节同一提交把它改写成真实状态。

**检查。** `reports/runtime/t007-s7-s14-land/s6merge-check.sh 420d7b83`，每项都在有内存上限的作用域里一次跑一项，没有 OOM，开始与结束时工作区都干净。
- 回执 380 个、前端 1016 个通过；
- 种子 1–1000、1001–3000 通过；
- tsc、prettier、eslint 通过。

最终门禁在本节的提交上跑，结果写进 PR 描述。

原始结果的 SHA-256（`reports/runtime/t007-s7-s14-land/s6merge-hashes.txt`）：

```
e5e89ee1f2419954a807504813f3d3e3095729813613df7137e6d3bce9d54253  s6merge-check.sh
3549eca3ee148d4458bf0e212aa254e6bec2644720da0b2b257517aaad7a2059  s6merge-420d7b83/exits.txt
16d93e73869bb5ca2364b847ad414a986bfdd0ef6876f2ef7041fb044318e235  s6merge-420d7b83/head.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  s6merge-420d7b83/status-after.txt
17aa973d3f004560237d9a95171210b0671deff23d61628eecf7322ff5938f20  s6merge-420d7b83/lint.out
2d204e75070b62f08786139992b7f445f2b3c1c33894c23bdc5e0c4833ba5b98  s6merge-420d7b83/receipts.out
28a3cb3fcf589ec71dad18653c5cab2effb621f824b7dfad4224f092d34f4761  s6merge-420d7b83/seeds-1-1000.out
0d3804df85bd972b925377aee66f1c61e59ae36e95da8fce19d866af4a026354  s6merge-420d7b83/seeds-1001-3000.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  s6merge-420d7b83/typecheck.out
263a8203ec7bdf513632793f2cdb6b703c928c61a18e6e4f96788ce32b633830  s6merge-420d7b83/web.out
b77c3b08b924298cf6c2df926518c4efec5bd402689586dfffcada4f50872ded  s6merge-420d7b83/lint.result
618067128bacd266cd5dff8b26971b8be0ae2239de203671578e1054b559950b  s6merge-420d7b83/receipts.result
20f1e7c7bd418daf1d15710300d2314c5f9160997e2d7dd114f747fe02b65de9  s6merge-420d7b83/seeds-1-1000.result
aeda026c699faffb86279b4422b80fcea121978d43f8304b8459d1b16a94e695  s6merge-420d7b83/seeds-1001-3000.result
54644ecbcaf704c9ee5621cb7ba0b82d9c7e79e95ce5075f105e9377afbb9d9d  s6merge-420d7b83/typecheck.result
406de97b3a9ad5bc0ea953621b4cbee1a7f83889deebc1f403a3eade52d1ed48  s6merge-420d7b83/web.result
```
