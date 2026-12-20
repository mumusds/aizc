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
  - **去掉第 13 片的 `_unless_lost`**：它是第 13 片第 6 轮（R6-F01）为成功写回加的同一检查，现在与 `_before_commit` 重复。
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
| 去掉第 13 片在 `jobs.fail` 以前看 `lost` 的一句 | 第 13 片 R3-F01、R4-F01 | 存活，属于等价：紧挨在它前面的 `last()` 就是 `_before_commit`，同一个事件已经置位时它先抛出 `LeaseLost`，由外层按租约丢失处理，什么也不写；两者之间没有会等待的操作。保留这一句是为了不改第 13 片审核过的代码。 |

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
