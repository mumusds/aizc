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

同一批变异体先跑过一次，作废，日志改名为 `mutants-ad349dec-narrow.log` 保留。作废的原因：pytest 按 80 列截断失败摘要，失败原因被截掉，pytest 的五个都判成了 INCONCLUSIVE。之后加 `COLUMNS=10000` 重跑，才得到上面的结果。日志与脚本的 sha256 在 `reports/runtime/t007-s7-s10-land/hashes.txt`。（第 3 轮 F02：那个目录不入库，实际的 sha256 已列进第 3 轮一节。）

## 落地审核第 1 轮：0 高 1 中；成立，已修复（2026-12-18）

审核范围从 `e55b37fe` 到 `0a9b35e5`，只看落地新做的东西：三个合并提交与 `ad349dec`。模型 gpt-6.3-astra，推理强度 xhigh。启动脚本与审核结果在 `reports/runtime/t007-s7-s10-land/`：`review-r1.sh`、`review-r1/review.json`。

审核确认的部分：
- 抓取与抽取两阶段的重试规则都还在；
- 取消时的 `ENDING` 锁还在；
- 回执行的类型与标题规则都还在；
- 第 9 片的修复已经完整带上。

**F01｜结构任务在心跳已经放弃租约以后，仍能提交影响下次重试的标记（中）。**

- **核实：成立。**
  - 结构任务的处理器（第 9 片）不理会 worker 传来的 `lost`。回复的标记在它自己的事务里写，只按数据库的时间核对租约（`jobs.STILL_HELD`）。
  - main 的 ADR-050 第 2 条要求，心跳已经放弃的租约什么都不写，即使数据库里的租约还在，“对所有任务都一样”。main 的抽取任务照这条做：`extracting._held`，以及 `test_a_lease_lost_*` 那几个用例。
  - 所以，标记在等调用记录那一行的锁时，心跳如果放弃了租约，“结果不保真”的标记照样提交。worker 丢掉这次尝试的失败，但下一次尝试或回收进程会照这条标记结束任务。结果是，失租的尝试决定了任务的结局。
  - 第 9 片写在 main 加上这一条以前，两边各自的用例都碰不到这种情况。产品代码在这里确实缺一条规则。
- **修复（`323a99cd` ADR-062，`25fee5a9` 代码与用例）：**
  - 处理器把 `lost` 传给 `run`。`run` 每一轮开始时，已经认定失租就放下这次尝试，不再问模型。
  - `_mark` 与 `_marked` 也收到 `lost`：已经认定失租的，不开事务；在任务行的锁下、提交以前认定失租的，整个回滚。
  - ADR-062 第 3 条与验收写明这些。改动的范围是 ADR-050 第 2 条已经要求的，没有新增规则。
- **新用例（`tests/security/test_structure_job.py`）：**
  - 标记等调用记录那一行的锁时，心跳放弃了租约，数据库里的租约还在：标记什么都不写，任务仍在运行。
  - 模型答复时，心跳放弃了租约：不合格的回复不写标记，也不再问模型，尝试放下。尝试开始以前已经认定失租的，经 worker 的处理器传入，什么都不问。接手的尝试把那次回复算作读到了却没核对的，再问一次，任务成功。
  - 原有两个直接调用 `_mark` 与 `_marked` 的用例，补传一个事件。
- **检查：**
  - `tests/security/test_structure_job.py` 92 个用例全部通过；ruff、ruff format、mypy 也都通过。
  - 变异体（`mutants-r1fix.py`，判定规则与 `mutants.py` 相同，在 `25fee5a9` 上，日志 `mutants-r1fix-25fee5a9.log`）5 个，杀死 4 个：
    - 锁下不看 `lost`；
    - 每一轮开始不看 `lost`；
    - 处理器传自己的事件；
    - 不合格回复的标记不看 `lost`（即修复以前的写法）。
  - 存活 1 个，判为等价：去掉开始前的检查。理由是锁下的检查照样回滚，什么都不写；开始前的检查只是省掉一个事务。
  - （第 2 轮 F02 更正：这个变异体并不等价。它会取连接、锁任务的行、改调用记录，到提交以前才回滚；调用记录被别的事务锁着时，已经失租的尝试还会占着任务的行。第 2 轮补了用例，它已被杀死。）
  - 运行前后工作区都干净。

**main 原有的同类情况（不在落地范围，不阻塞）。** main 的意图任务 `ai/suggest.py` 的 `_dropped` 同样在自己的事务里写标记，而且不核对租约，也不看 `lost`。这是 main 原有的写法，落地没有碰它，记为后续待办。

## 落地审核第 2 轮：0 高 2 中；都成立，已修复（2026-12-18）

审核范围同第 1 轮，重点是第 1 轮以后的修复提交（`0a9b35e5..1d259fdb`）。模型 gpt-6.3-astra，推理强度 xhigh。启动脚本与审核结果：`review-r2.sh`、`review-r2/review.json`。

审核再次确认：两阶段的重试规则、取消锁、回执共享规则都还在，第 9 片的修复也都还在。

**F01｜结构任务在读版本期间失租以后，仍可能发出模型请求（中）。**

- **核实：成立。** 第 1 轮只在每一轮开始时看 `lost`。心跳要是在 `_read` 期间放弃租约，代码照样走到 `_ask`；出口又只按数据库里的租约拦，于是请求发了出去。这与第 1 轮写进 ADR-062 的“每次问以前看一次”不符。
- **修复（`c9ef7c37` ADR-062，`bff24cae` 代码与用例）：**
  - 改为读完版本以后、问模型以前看一次，与 main 的探测任务的做法相同：它在发送以前看一次（`probe.py`，R2-03）。
  - 此后到出口写出请求之间才认定失租的，出口只按数据库里的租约拦：在任务行的锁下核对（ADR-036 第 6 条）。这个窗口与探测任务一样，ADR-062 写明了：发出了的请求，回复算读到了却没核对的，仍按第 3 条“丢一次租约最多多问一次”处理。
  - 没有把 `lost` 传进出口。出口由意图任务与探测任务共用，没有任务这样做，落地不改它。
- **新用例：** 读版本的时候心跳放弃租约，结果什么都不问、什么都不写。

**F02｜新用例保证不了“已经失租的标记不开事务”（中）。**

- **核实：成立。** 第 1 轮的用例只看返回值与最后的数据库状态。第 1 轮把“去掉开始前的检查”判为等价，这个判断不对，第 1 轮一节已原地更正。
- **修复（`bff24cae`）：** 新用例先认定失租，再调用 `_mark`，同时数引擎取出连接的次数，断言一次也没有。

**后续建议。**

- main 的 `suggest._dropped`：第 1 轮已记为后续待办。
- 第 9 片记录 `review-9.md` 末尾多出的空行：已在 `cb678cb8` 去掉，`git diff --check e55b37fe HEAD` 现在通过。

**检查：**

- `tests/security/test_structure_job.py` 93 个用例全部通过；ruff、ruff format、mypy 也都通过。（第 4 轮以后更正：mypy 当时没有按 `pyproject.toml` 的配置整体跑。整体跑 `uv run --frozen mypy`（G1 的 `npm run check` 也这样跑），这个文件第 603 行有一处缺类型标注（`taken`，第 2 轮加的），G1 会因此失败；第 4 轮以后补上标注，见第 4 轮一节。）
- 变异体（`mutants-r2fix.py`，判定规则同前，在 `cb678cb8` 上，日志 `mutants-r2fix-cb678cb8.log`）6 个，全部杀死：
  - 锁下不看 `lost`；
  - 开始前不看 `lost`（第 1 轮误判为等价的那个）；
  - 问以前不看 `lost`；
  - 照第 1 轮的写法，在读版本以前看；
  - 处理器传自己的事件；
  - 不合格回复的标记不看 `lost`。
- 运行前后工作区都干净。

## 落地审核第 3 轮：0 高 1 中 1 低；都成立，已修复（2026-12-18）

审核范围同前，重点是第 2 轮以后的修复提交（`1d259fdb..0ff12dd1`）。模型 gpt-6.3-astra，推理强度 xhigh。启动脚本与审核结果：`review-r3.sh`、`review-r3/review.json`。

审核再次确认：两阶段的重试规则、取消锁、回执共享规则、第 9 片的修复都还在，第 2 轮的两项修复也已落实。

**F01｜失租用例没有覆盖“结果不保真”从处理器到标记的整条路（中）。**

- **核实：成立。** 修复以前，失租用例只经处理器走过不合合同的回复；不保真的用例则是靠改数据库里的租约来造失租。（第 4 轮 F01 更正：当时经处理器的只有“尝试开始以前已经放弃”那一种；不合合同的回复与读版本时放弃的两种直接调用 `structuring.run`。第 4 轮已把这两种也改成经处理器。）把不保真那次标记（`structuring.py` 第 464 行）收到的 `lost` 换成一个新的事件，在 `0ff12dd1` 上整个 `test_structure_job.py` 都选中跑，93 个用例全部通过，变异体存活（`mutants-r3before.py`，日志 `mutants-r3before-0ff12dd1.log`）。产品代码传参是对的，缺的是护住它的用例。
- **修复（`752e627a`，只改用例）：** 新用例 `test_a_result_not_faithful_seen_once_the_heartbeat_gave_the_lease_up_is_not_marked`。
  - 复用已有的“应用以后改了正文”的替身，经 `structuring.handler(...).run` 走；模型答复时心跳放弃租约，数据库里的租约还在。
  - 断言：尝试放下（`Drop`）；调用记录既没有 `output_valid` 也没有 `faithful`；任务仍在运行。
  - 租约过期以后，接手的尝试再问一次，任务成功，只有这一次的调用记录标了 `output_valid`。

**F02｜记录把哈希留在不入库的目录（低）。**

- **核实：成立。** `reports/runtime/` 被 `.gitignore` 排除，干净的检出核对不了日志。
- **修复：** 下面列出实际的 sha256。门禁目录 `gates-0f10d9c4/` 有 382 个文件，逐个的 sha256 在 `gates-0f10d9c4-sha256.txt`，这里列它自己的 sha256。前端那个变异体的选中数与断言失败数分开记：选中 4 个用例，4 个都跑了，2 个以断言失败。

**后续建议（不在落地范围，不阻塞）。**

- main 的 `suggest._dropped`：第 1 轮已记为后续待办。
- 第 7 片的回执用例 `two types` 同时改了类型与子类型，单独去掉类型的比较也能得到相同结果。以后补一个子类型相同、只有类型不同的样本。

**检查：**

- `tests/security/test_structure_job.py` 94 个用例全部通过；ruff、ruff format 也都通过。
- 变异体（`mutants-r3fix.py`，判定规则同前，在 `752e627a` 上，日志 `mutants-r3fix-752e627a.log`）13 个，全部杀死：
  - 合并决议的 6 个；其中前端那个选中 4 个用例，2 个以断言失败（ERR_ASSERTION）；
  - 第 2 轮的 6 个失租变异体，选中的失租用例从 3 个变成 4 个；
  - 第 3 轮 F01 的变异体：被新用例杀死。
- 运行前后工作区都干净。

**sha256（`reports/runtime/t007-s7-s10-land/` 下的文件）：**

```
1904037398d02fd86f661e6c92aad211ce6a71990e3fcf09935b621d1c9cc97d  gates.sh
3e1dc68741c01c254c354ef537254b9b341b6fc82633986f0387dd36d52c3ee2  gates-0f10d9c4-sha256.txt
01af96ac6399686da1c663b0510b8588eca929f2f635663cc337a679662efa5f  gates-0f10d9c4/final.out
49b2a8c5354c45386e24d31aedf55b9769538aeed32c3e66999615a823ed6ff7  gates-0f10d9c4/run-gates.out
c63dc02f29069492cd7514e1eea08caf56c1c529f05dd1818c3e0860aa509bb5  gates-0f10d9c4/20261218T185853-gates/gates.json
3bef7f3bbafa2cfe3399f01e148243ed24453aa874e45d208665d3d9cd545767  mutants.py
512190319cf6d8bc510efb6da95b9c90713d97afca72818d31a11859a6607230  mutants-ad349dec-narrow.log
178bb5f9ad8eb76d74675031f2c42a978b26e04894020992eca489044302ffff  mutants-ad349dec-wide.log
7cfb9c97bf62fb6b7c827f27bf436b1b2c01efee9ddda7bf90a3b8df38acc9d3  mutants-r1fix.py
7f7b523909bbfc05528d8cb63f435009e18a80382156fb99faa4b441ea3dc17b  mutants-r1fix-25fee5a9.log
4a63357a4ab71454ead75b61cbcc6acecd0a389b96feb41b62311c2a69f4974e  mutants-r2fix.py
f95ec4b8ec20e088609a6c9d70984e2ff113c63df8d326ba7577e9cbc59ee1da  mutants-r2fix-cb678cb8.log
b3bb738b71976ae361695b10073fec7a20c3581e2311a66461ea839f2cc0d4e8  mutants-r3before.py
9a1c08be69cc400ee05b9cb16cd3742c9ef096f5cc37f8b5b49e015c8c266a44  mutants-r3before-0ff12dd1.log
a8f313ee6c7f4fc6dabb293591fa98658a5c52d00302477bb53731763f8fea11  mutants-r3fix.py
c0c6b74b16dfe8d74962b53861136b101d1fcf40e1cb9606ceb80a11bce13c42  mutants-r3fix-752e627a.log
32e4320135efa1b2b7c8a2f8615bcffb8524c674c531ee954b3c891dddc1f611  review-r1.sh
bdedc22d966537acc1ce62bb3301412cff6adca630cd7e6a8861a3c3ec303df1  review-r1/review.json
631e06e230dd7550f0ba8871c251dd8ca288f9485d6fbce157806121e8dfdf70  review-r2.sh
a20f215681183cf2747b6445e9d93c4f9719e4fffaceada1773a22de34811a52  review-r2/review.json
7453deafdd2c616465363e0c54b6bdf3a5076a59fbb873ad187fe27f5cbc2645  review-r3.sh
92a43a7f46d01b892bc68ec79ce7f699eed1b5856e7c0d461475587058b5abd4  review-r3/review.json
```

## 落地审核第 4 轮：0 高 0 中 1 低，通过（2026-12-18）

审核范围同前，重点是第 3 轮以后的修复提交（`0ff12dd1..19010647`）。模型 gpt-6.3-astra，推理强度 xhigh。启动脚本与审核结果：`review-r4.sh`、`review-r4/review.json`。结论：可以合并；没有发现落地丢掉任何一侧的规则，第 9 片的修复完整带上，第 3 轮的新用例覆盖了结果不保真时失租的路径。

**F01｜ADR-062 说失租的几种尝试都经工作进程的处理器传入，用例并非如此（低）。**

- **核实：成立。** 读版本时放弃、不合合同的回复两种，用例直接调用 `structuring.run`；第 3 轮一节对修复以前的说法也不准确。
- **修复（`0e323dc5`）：** 这两种也改成经 `structuring.handler(...).run`；ADR-062 的验收写明几种都经处理器传入事件，并补上结果不保真的那一种（第 3 轮 F01）；第 3 轮一节原地更正。

**审核以外自己发现的：mypy。** 按 `pyproject.toml` 的配置整体跑 `uv run --frozen mypy`（G1 的 `npm run check` 也这样跑），`tests/security/test_structure_job.py` 有一处缺类型标注（第 2 轮加的 `taken`），G1 会因此失败。第 2 轮一节写的“mypy 也都通过”不对（当时没有按配置整体跑），已原地更正；`0efff085` 补上标注，现在 144 个文件没有问题。

**后续建议（同第 3 轮，不阻塞）：** main 的 `suggest._dropped`；第 7 片回执用例 `two types` 补一个只有类型不同的样本。

**检查（在 `0efff085` 上）：**

- `tests/security/test_structure_job.py` 94 个用例全部通过（`pytest-structure-0efff085.out`）。
- `uv run --frozen mypy`：144 个文件没有问题；`ruff check backend tests`、`ruff format --check backend tests` 通过；`verify.py` 的 docs、manifest 两档 PASS（551 项，288 个文件）。
- 变异体（`mutants-r3fix.py`，同第 3 轮的 13 个，日志 `mutants-r4low-0efff085.log`）全部杀死；前端那个选中 4 个用例，2 个以断言失败。运行前后工作区都干净。
- 全部门禁要在最终候选上重跑一次：合进第 6 片的最终头以后。

**sha256（`reports/runtime/t007-s7-s10-land/` 下的文件）：**

```
b1d11b72058c8cab983e078d03cdbf230ae632e43d07586d91043cea3916ee6f  review-r4.sh
959bb4c7ef56acfb41e0ce6ececa83f82e1df77897beee45202a5d3c35e9aedc  review-r4/review.json
cdc1c47f6e87a21ca4266ebc0a20436ea7d47f22091c6d14835870e24c9df234  pytest-structure-0efff085.out
078cbcfd82d829c2feb265f1577d411d1cfe9190bc88a291bd59d6a5065b2b13  mutants-r4low-0efff085.log
a8f313ee6c7f4fc6dabb293591fa98658a5c52d00302477bb53731763f8fea11  mutants-r3fix.py
```
