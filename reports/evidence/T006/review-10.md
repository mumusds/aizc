# T006 第 10 片审核记录：使用者重试取不到的图片（ADR-071）

本片叠在第 9 片 `agent/T006-images` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-071 第 1–5 条；
- 它引用的 ADR-052（`refreshResource` 的 `content` 目标、锁与会话的顺序）、ADR-063、ADR-070，docs/09 第 2 节（`partial` 与 `PARTIAL_MEDIA`）。

本片的改动：
- 合同（提交 `ed82aec`）：ADR-071；docs/29 第五十三批；`MANIFEST.json`。
- 实现（提交 `b5a89cd`）：
  - `backend/app/api/resources.py`：`refreshResource` 的第三种情形（`images_left`、`_images`）。
  - `tests/security/test_images_retry.py`（新）：7 个用例。
  - `tests/security/test_refresh_api.py`：“有了版本”的用例原先写入 `{}` 当作文档。重试图片要读当前版本的块，这个替身让接口出错（`KeyError`）。任何版本写入时都整份核对过，所以改为合格的空文档，不在代码里迁就不合格的文档。
- 手写约 35 行代码与 135 行测试。

审核之前的检查，都通过：
- `tests/security/test_images_retry.py` 7 个，`tests/security/test_refresh_api.py` 与 `tests/security/test_images_job.py` 85 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1299 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–9 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-t006s10.py`（SHA-256 `9537f73263d1e6d727deef10000a997a9bdf30d7cbd67159b3cf04ee0ee239f8`）有 12 个变异体，每个去掉或削弱一条规则：
- 情形：从不排；没有当前版本时出错；回收站里的也排；没有可重试的图片也排；
- 还在进行的任务：不看；只看 `queued`；不看 `running`；不看 `retry_wait`；
- 排什么：每次请求一个自己的键（两个会话同时重试排两个）；键不接在最新任务后面；载荷的版本不对；回执不是这个任务。

下面两处改动测试看不出差别，不在脚本里：
- 找最新图片任务的语句不加锁：同时来的两次请求本来就算出同一个键，只排一个任务（锁是与抓取、读取两种情形共用的语句）。
- 回收站的两个条件（`deleted_at`、`library_state`）只去掉一个：放进回收站时两个一起改。

在分离的检出里，每个变异体各跑一次 `tests/security/test_images_retry.py`（`-x -W error`）。

- `b5a89cd`：日志 `t006s10-mutants-b5a89cd.log`（SHA-256 `0f87b11fc1dabb9ffa987adb0f4548518340e1e64d26e226d25ae94293235e41`）。未变异 7 个通过；12 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`b5a89cd` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 07:26–08:01 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1299） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2197） |

结果在 `reports/runtime/20261209T152640-gates/gates.json`（SHA-256 `89e704167afd3062a8f89409b1a5d962ea2d493676a6c0543e29c96bdb4aa89d`），副本在 `reports/runtime/t006s10-gates-b5a89cd/`（不入库）。


## 移到第九片移植分支第 1 轮修复以后（2026-12-20，审核以前）

原分支 `agent/T006-images-retry` 叠在旧的第九片 `agent/T006-images` 上。第九片另在 `agent/T006-images-land` 上移植，审核第 1 轮 12 条都成立，修复（`dd49825e` ADR-070，`5e969ac0` `imaging.py`）改了本片依赖的几处：图片任务带上存入（`ingestion_id`），去重键接在最新的图片任务后面，结构任务还在进行时图片任务等它。所以本片的 3 个提交挑到 `5e969ac0` 上，新分支 `agent/T006-images-retry-land`，再按第九片修复以后的规则改：

| 原提交 | 新提交 | 冲突与解决 |
|---|---|---|
| `ed82aec` ADR-071 | `85aa4a7e` | `docs/29`：第五十三批按批次号排 |
| `b5a89cd` 代码与用例 | `086d53d4` | 无 |
| `e3c3f37` 记录 | `d060c1a6` | 无 |
| — | `6df422ba` | `MANIFEST.json`（挑过来的提交带的是旧链的） |
| — | `58c65007` | ADR-071 移植补充（下面），docs/29 第五十三批补一句，`MANIFEST.json` |
| — | `e8fb99f0` | `backend/app/api/resources.py`、`tests/security/test_images_retry.py` |
| — | `d09e6dac` | `tests/security/test_images_retry.py`（检查以后补的用例，见下） |

**移植补充**（ADR-071，`58c65007`；代码与用例 `e8fb99f0`）：
- 重试的条件要满足下面每一条，加了两条：不是生成文章（ADR-066 的生成文章不排结构任务，也不排图片任务；图片任务写的版本作者是 `parser`）；没有还在进行的结构任务（图片任务会等它，ADR-070 第 1 条）。
- 重试排的图片任务挂在最新的图片任务所属的存入上，那个存入已撤销时不挂（它的任务已随存入撤销）。撤销存入时，挂在上面的重试任务一起撤销。
- 加锁的顺序与撤销相同：先锁存入的行（`FOR KEY SHARE`），再锁最新的图片任务（`FOR UPDATE`）。等锁以后重新读资源，再按上面的条件判断；键已有任务时，回那个任务。
- 凭据在锁以后再看一次（原来就有，照旧）。

**复现。** 移植的用例写好、`resources.py` 还是挑过来的样子（`6df422ba`，移植的改动暂存起来）时，`tests/security/test_images_retry.py` 16 个用例里 9 个失败，都是断言失败（`reports/runtime/t006s10-land/port-repro/before.out`）：重试排的任务带上存入；没有可归档的图片是 409；结构任务排队、运行、等重试、受阻时都是 409（4 个）；存入还在进行时重试，撤销存入一起撤销（2 个）；重试等存入的锁时撤销提交了，是 409。另外 2 个（等最新图片任务的锁时凭据结束，会话与令牌各一）在移植以前就通过：原来的代码在锁以后已经再看凭据，这两个用例守住这一条不在移植中丢掉。

移植以后先跑过一次快的检查（`port-quick/retry.out`）：`test_images_retry`、`test_refresh_api` 共 88 个通过。

**变异（新的判定）。** `reports/runtime/t006s10-land/mutants-t006s10land.py`：本片原有的 12 个（`t006-mutants/mutants-t006s10.py`，原来只看退出码）按移植以后的写法改了匹配的文字，去掉的规则不变；加移植的 8 个：生成文章也重试；结构任务进行时也重试；任务不挂存入；存入已撤销也挂上；不锁存入；锁以后不重新读资源；键已有任务时不回那个任务；锁以后不再看凭据。判定同第九片：同样的用例全部跑完，以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。

**检查（`e8fb99f0`，2026-12-20 13:39–13:54Z，`reports/runtime/t006s10-land/check-e8fb99f0/`）。** ruff、ruff format、mypy 通过；单元、合同测试与正文、抽取、结构、图片任务、重试、`refreshResource` 等安全测试 3076 个通过。变异 20 个，18 个以断言失败杀死，2 个 INCONCLUSIVE：
- “不看有没有版本”：`test_nothing_left_to_archive_is_409` 里服务端抛出 `NoResultFound`，测试客户端把它直接抛进测试，不是断言失败；
- “键已有任务时不回那个任务”：`test_two_retries_at_once_queue_one` 里回答不合 `JobReceipt`，服务端抛出 `ValidationError`，也不是断言失败。

两处都是变异让服务端出错，而用例没有把出错当成一个回答来断言。

**补的用例（`d09e6dac`）。** 这两个用例改用像浏览器那样把服务端错误当成 500 回答的客户端（`test_content_api.as_a_browser_sees_it`），服务端出错时由回答的断言失败。

**复查（`d09e6dac`，14:04–14:12Z，`check-d09e6dac/`）。** ruff、ruff format、mypy 通过；`test_images_retry` 与 `test_refresh_api` 88 个通过；变异 20/20 以断言失败杀死。前面两个：409 的断言得到 500；`[202, 500] == [202, 202]`。

原始结果的 SHA-256（`reports/runtime/t006s10-land/port-hashes.txt`）：

```
a2f0ad7b5dc88e7a0b0379fca2caf7708f2a99962622ba3df77ddfddf92d92e8  t006s10-land/mutants-t006s10land.py
4c3cc38ad603a4cfda5542109fd720acae0c6583cea4ce3fc0302dba96fe1e14  t006s10-land/port-repro/before.out
7a181063de67a8cb135a29744ad73bd2e986a1509a01bd906430bece03ae7581  t006s10-land/port-quick/retry.out
b648bb8d911d60eeadf55c06d480e9baa1a0872813596a0d90820789b5cce88d  t006s10-land/check-e8fb99f0/head.txt
f8cda27248e413af80fc609ef2c23a1c36b634a953f73cfc44263c30597f5c03  t006s10-land/check-e8fb99f0/exits.txt
32623744fb48b93b9a464ffbd09d55391ebc0cf5f03152277674d95f16eb6cf9  t006s10-land/check-e8fb99f0/tests.out
a2c9cb216e73f1fee4ee5db944399849088f1522792da3468ddb6e9fa559233f  t006s10-land/check-e8fb99f0/mutants.log
df4f3a9f8285d7eb2a6971f3f21959a9f4e5945e1ee95e234e561a0c15267dec  t006s10-land/check-d09e6dac/head.txt
29f601a8f76f1b0615c129587c868ee0995696225f85b611a266330d5609baba  t006s10-land/check-d09e6dac/exits.txt
10942d6731909e68c7fd77d464f1b53252e81c735e915fdfd23e658655004021  t006s10-land/check-d09e6dac/tests.out
2ac696abfd37bd6aa08922ff71350bc3e68e3c015fda8277c8caf9d14f18dd9f  t006s10-land/check-d09e6dac/mutants.log
```

## 移植分支的审核：第 1 轮（2026-12-20）

`reports/runtime/t006s10-land/review-r1.sh 74005638`，基线 `5e969ac0`（第九片的移植分支，审第 1 轮修复以后），模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r1/codex-review-20261220T141748Z-r1.lqturU/`。结论 changes_requested：2 高 3 中（高、中合计 5），3 条跟进。五条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | 管理员撤掉了结构任务，这份资源就没有图片任务；第一次重试排的任务不挂存入，撤销存入撤不到它，它照样给回收站里的资源写版本 | 没有图片任务时，重试的任务挂最近一个结构任务的存入（`STRUCTURE_SAVE`）；存入已撤销时照旧不排 |
| F02 | 高 | 锁以后只看最新的图片任务；管理员重试了较早的失败任务时，它在进行，重试照样再排一个 | 锁住这份资源全部图片任务的行（按编号）；锁以前、锁以后都看有没有任何一个在进行，有就 409 |
| F03 | 中 | 键用锁以后重新读的版本；两个重试一起等锁，等的时候第一个排的任务写了新版本，第二个算出不同的键，又排一个 | 键用锁以前读的版本与最新图片任务（`images:<版本>:images/1:after:<任务|none>`）；锁以后先找这个键的任务，找到就回它 |
| F04 | 中 | 新任务的 `created_at` 是事务开始的时间，可能早于它排在后面的那个任务；以后的重试一直算出旧的键 | 排进去的任务不在最新的之后时，`created_at` 挪到最新的之后一微秒（`LATER`） |
| F05 | 中 | 撤销的并发用例没有核对“先锁存入、再锁任务”的顺序 | 用例在重试等存入时用 `SKIP LOCKED` 断言它一个任务的行都没锁 |

**跟进项。**
- 第九片写回与撤销的锁序：第九片移植分支审核第 2 轮的 F02，已在那边修（`e1047606`，`jobs.JobType.first`：结束任务的事务先锁存入的行），本分支在第九片收敛以后跟着变基。
- 第九片每次从缺失地址的前 100 个开始：写进 ADR-071 的代价（一个任务最多取 100 个地址，每次从还缺的第一个起；前 100 个一直取不到时，重试也取不到后面的；怎么改留给 ADR-070，即第九片）。
- ADR-071 背景引的 PARTIAL_MEDIA 文案在 docs/09 第 6 节，不是第 2 节：已改。

**修复的提交**：`2b834193`（ADR-071 第 1、2 条、代价与验收，docs/29 第五十三批同句，MANIFEST），`b31133e5`（`backend/app/api/resources.py` 与 `tests/security/test_images_retry.py`）；用例的改正 `475ce9c1`、存活变异体的用例 `a3be248c` 与这个用例自身竞态的改正 `925e69b0`，见下面的复现与检查。

**新用例与改写的用例**（`tests/security/test_images_retry.py`）：
- `test_a_retry_while_the_latest_images_job_runs_is_409_and_does_not_wait_for_its_row`（F02）：最新的图片任务在运行、它的行被锁着，重试立刻回 409，不等它结束再排一个；
- `test_a_retry_while_an_older_images_job_an_administrator_retried_is_under_way_is_409`（2 个：管理员的重试在这次重试以前提交，或在它等第一个任务的行时提交；F02）；
- `test_two_retries_at_once_queue_one_while_the_first_s_job_archives_an_image`（F03）：两个会话一起等，第一个排的任务运行、收下一张图片、写出新版本，第二个回第一个的任务；
- `test_a_retry_that_began_before_the_job_it_is_after_is_the_latest_after_it`（F04）：一个重试的事务在另一个会话的重试排队以前开始，排在它后面；下一次重试在这个之后，排新任务；
- `test_a_first_retry_after_an_administrator_cancelled_the_structure_job_is_of_its_save`（F01）：存两篇，管理员撤掉第一篇的结构任务，第一次重试的任务挂那次存入，撤销存入以后它一起撤销，不抓取、不写版本；
- 撤销的并发用例补上锁序的断言（F05）。

**复现**（`reports/runtime/t006s10-land/r1-repro.sh b31133e5`：用例照 `b31133e5`，`backend/app/api/resources.py` 退回 `2b834193` 时的样子，跑完还原，树干净）：`r1-repro/before.out` 6 failed, 1 passed。5 个以断言失败：F02 三个（运行中的最新任务：重试照样 202；较早的任务被管理员重试、在这次重试以前提交：照样 202；在它等待时提交：请求没有等那个任务的行），F03（第二个重试回了另一个任务），F04（下一次重试仍算出旧的键，回了已成功的任务）。F01 的用例以 `ValueError` 失败：我写的用例把 `resource()` 的七列当成三列解包，在修复以后的代码上也一样失败（after-run 1 failed, 93 passed）。这个不是复现。改正用例（`475ce9c1`）以后另跑了一次（`r1-repro-f01.sh 475ce9c1`，同样退回 `resources.py`）：以断言失败，重试排的任务没有挂存入（`[('queued', 'None')]`）。通过的那个是 F05 的撤销用例：原来的代码就是先锁存入的，F05 说的是用例没有核对这个顺序，由变异体证明。

**变异**（`reports/runtime/t006s10-land/mutants-t006s10land-r1.py`，29 个）：移植时的 20 个按这一轮的写法改了匹配的文字（去掉的规则不变；“进行中”现在锁前、锁后各读一次，这些变异体两处一起改），加本轮 9 个：不用结构任务的存入（F01）；只锁最新的图片任务、一个都不锁、锁以前不看、锁以后不看（F02）；键用锁以后的版本、找到键的任务不回它（F03）；不挪到最新的之后（F04）；先锁任务再锁存入（F05）。判定同前。

**第一次检查**（`check-r1.sh 475ce9c1`，`MUT=mutants-t006s10land-r1.py`，`reports/runtime/t006s10-land/check-475ce9c1/`，2026-12-20 16:48–17:11Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与内容安全用例 3082 个通过（`-W error`）。修复以后先跑过重试与 refreshResource 的用例（`r1-after-475ce9c1/`）：94 个通过。变异体 29 个中 28 个以断言失败杀死，每个都跑完 22 个用例；“移植：按键找到的任务不回它”存活。原因：本轮 F03 以后，锁住图片任务的行以后先按键找任务（`FOUND`），原来两个重试同时进行的用例在那里就回了第一个的任务，走不到插入以后再按键读（`KEYED`）的那一段。走到那里只有一种情形：这份资源还没有图片任务（结构任务被管理员撤掉了），两个第一次重试同时进来，`LOCK_IMAGES` 锁不到行，彼此不等；后一个的插入要等前一个提交，什么也插不进去，再按键读出前一个的任务。规则本身没有错，补用例、不改产品代码（`a3be248c`）：`test_two_first_retries_at_once_with_no_images_job_answer_one_job`，第一个重试插入以后停在提交以前（引擎上的 `after_cursor_execute`），第二个的插入等它；放开以后两个都是 202、回同一个任务，只有一个任务。

**第二次检查**（`check-survivor.sh a3be248c`，`reports/runtime/t006s10-land/check-a3be248c/`，2026-12-20 19:32–19:34Z，只改了用例，所以只跑这些项）：ruff、格式、mypy 通过；重试与 refreshResource 的用例 1 failed, 94 passed：新用例自己失败，第一个重试回了 500（`[500, 202] == [202, 202]`），日志里是 `RuntimeError`，出在引擎执行监听器的地方。变异体没有跑（未变异的用例先失败，判 INCONCLUSIVE）。原因在用例：第一个重试停在我挂的监听器里，测试线程放开它以后立刻移除监听器，SQLAlchemy 正在遍历的监听器 deque 被改，第一个重试的请求里抛出 `RuntimeError('deque mutated during iteration')`。用一个临时引擎单独复现过，3 次都是这个错误。产品代码没有问题。改正用例（`925e69b0`）：等两个请求都结束以后再移除监听器，和仓库里其他并发用例的写法一样。

**第三次检查**（`check-survivor.sh 925e69b0`，`reports/runtime/t006s10-land/check-925e69b0/`，2026-12-20 20:01–20:04Z）：ruff、格式、mypy 通过；重试与 refreshResource 的用例 95 个通过；那个存活的变异体（`mutants-t006s10land-r1s.py`：第 1 轮的脚本只留这一个，判定不变）以断言失败杀死，跑完 23 个用例：后一个重试回 500（`[202, 500] == [202, 202]`）。开始与结束时树干净。改过的用例另外单独跑了 5 次（`again-925e69b0/`），5 次都通过。其余 28 个在第一次检查里已经以断言失败杀死，那些用例没有改。

**审核没有核对的。** Codex 按只读限制没有跑用例；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r1-hashes.txt`）：

```
e2bdf9f04b34d866f57530c17fa6117e80b6de3bffe9faf246b388568e456acf  check-475ce9c1/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-475ce9c1/format.out
5edfcecfaa07f3fb681a1e1243e2825f399e354af23882af11c29a6433fa31a7  check-475ce9c1/format.result
edcd053de696431c91e17eba62e13c37991709f81f3db1975411a1b91e367022  check-475ce9c1/head.txt
64dbf7f703c7bf3f1b5d36518a8230a7bc1da35986e55ab8fabd30022c47a0ad  check-475ce9c1/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-475ce9c1/mutants.out
0da8a7c2858801a281d128924a4f59866203ef391945d082576bbc897aa37bdf  check-475ce9c1/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-475ce9c1/mypy.out
2406b8059c71092fc5027b0df177154693b9fe1e929f2b1a3bf21a27832f8a01  check-475ce9c1/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-475ce9c1/ruff.out
d5f567c3245b294b21fcd18228226c240f9dccbb7a6d609e9979710ef15d47b3  check-475ce9c1/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-475ce9c1/status-after.txt
c9b944bca59436758788eeceb893a4be344d699747e86961498586928aa0e2ad  check-475ce9c1/tests.out
b8adface14a057197524b8694d9d845fec2447c97de62848aa4fb672996a7087  check-475ce9c1/tests.result
2c6b9392c3ea35c5617556dd080dae26045dcb1d434e3f4ba8e357d37674f492  check-a3be248c/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-a3be248c/format.out
5edfcecfaa07f3fb681a1e1243e2825f399e354af23882af11c29a6433fa31a7  check-a3be248c/format.result
96f9310f446abaf1a346884752082b9d88e8b970acb9d4fd4fa602112c2e0eed  check-a3be248c/head.txt
4df815dfd7a17519bbc26f048ed02496b35ad655410ce040515fc51287f44d43  check-a3be248c/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-a3be248c/mutants.out
35fcab3336bd10233010edf605d321c10be9b0ff2f84eefc2c36ebbd3ae63280  check-a3be248c/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-a3be248c/mypy.out
314d094d44efbb838dc4392b54b873b49aa9175449babcb8a93b0f58bdf02c17  check-a3be248c/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-a3be248c/ruff.out
1c67ab33a9b5634114cfeacc35b417cfd7db4e48d3310ad27fab5e50d1cf396f  check-a3be248c/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-a3be248c/status-after.txt
6396874dc9174f1e291a8a9bc4f5f137fb232b92f5c5d23ca04e23b31eb646fd  check-a3be248c/tests.out
2e5b3fa71c752a961c7ed472cec3547585257c93fe76310d42d1052ba3916154  check-a3be248c/tests.result
146b4d18dc9dbf3132663fbafe7eda2a917be56978eded3fd1f9e751c6acf395  check-925e69b0/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-925e69b0/format.out
cd340aa66cf16e88e95a0bcb5bb26416559e6014aea1e0420b141547d62362d8  check-925e69b0/format.result
8429b4d01cb2fd4db738ac77ea48b931dd2c8f7b531e7ca9a755b9b32c3f028b  check-925e69b0/head.txt
ec0993defb547939ce6b311ed02568ed94756ce7c7f34b4533c29536217e1a74  check-925e69b0/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-925e69b0/mutants.out
f96bbe234e2dff1b7edcdc310d5bd48f5c8c0fc1de57113b00724285aec183a2  check-925e69b0/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-925e69b0/mypy.out
ab0db3f4d30aa92defd13aed1c9fbb8dd55cd392ad34734ab3722c1a7975d5ae  check-925e69b0/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-925e69b0/ruff.out
c27c55c517b7cad3d5b150830e9f297497830b58601930cb4edd5a7ad6733192  check-925e69b0/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-925e69b0/status-after.txt
f41982f43c11b7b90bc38b861325167a031bd426440330f46d53af9aa0b5b147  check-925e69b0/tests.out
1bdce2bd789172c24d836fbfe08d150cae793aa050ce13c33d34ecba61f2815d  check-925e69b0/tests.result
edcb2c8b6a557301373408de28e30f16c0c04aed9171ec6ffb5fcecaa7e96340  again-925e69b0/exits.txt
a79ebbe923e8bff770a05279b3f915babf05b62410b51a837494cb0ecfd7b567  again-925e69b0/run1.out
41fd421f8cbbaa18aa407276a92d1de8373e0b5ae4938c3287cb4a4ab4605dad  again-925e69b0/run1.result
0d379ce23d101f77fc43932b0b1b8640788a7f4714f65456c1801665aff51f24  again-925e69b0/run2.out
17bbca9b60e996f4a8eb9cdc524bdc59adb36acf00eeb89fb97f3ea27ae71a9a  again-925e69b0/run2.result
a5f63f18d7a692e63e44d52bd10a81abc0aced955f50f344045e028b44a79749  again-925e69b0/run3.out
14088c67aff1d3cfafab558e56963926656156942a126d2c22fd6da31ca14da6  again-925e69b0/run3.result
a79ebbe923e8bff770a05279b3f915babf05b62410b51a837494cb0ecfd7b567  again-925e69b0/run4.out
020bed1a7dfff9001fed2c6d42ed2cae666ad52d2c0ae2284e6be041435a8a51  again-925e69b0/run4.result
e8af427f85f0d87c78be2d3b8dc1947728a77f423918ecf4f42f50410501f796  again-925e69b0/run5.out
6c6c75a1f47620e0ebc86db28783d9df2e849a0c0bce6929b72829d21fbe319e  again-925e69b0/run5.result
67ffa03bc633b00d86f9ab3aef2986b74074abe79acfa245ea36ddb098001e71  r1-repro/before.out
7a04018243afa0d35d415f64c0222958d69584da534958dc4d6f17626dead109  r1-repro/before.result
f1982771ae519a665adfa5cf94ed3cc3713f8cc7cb231c36508dad1a272ed086  r1-repro/exits.txt
5472ed7b454547b6065adc2e1b4e6bcbd1313bc949a7abbf697fbadcfedb034e  r1-repro/tree.txt
e8de077d4ac7f7684423d45511f265c961d2e04cee1fa07d34a218ff3a11f77a  r1-repro-f01/before.out
b211fa82e9f40ec822eff75b2ebcdaa1cce438a61467dca1c66286f4e25be1bd  r1-repro-f01/before.result
398f32b74fc2a7b0d8d4163fdf7a8b6dc472652f0b2b266318d16bb964f124b1  r1-repro-f01/exits.txt
10f28f76a52a892f094527c33b97392acd202dbbfd58372e802853fd49ef7de6  r1-repro-f01/tree.txt
1517df41c067d44f8fcfc69e2a94f53c009cb793bce9b03ba488e1857b57bdc4  r1-after/after.out
4d2a47ba7d24aa02db1d5c77400ab428c484461680b9bd526872173589e54417  r1-after/after.result
2cd2292e691466aeb6dfd160cfba74e4d6616d51095bb4bf60b73de4dd739d92  r1-after/exits.txt
d96c2fc2e36769ae9eed599fa609dc87584ce5755ec3f6163a13186ff38add6b  r1-after-475ce9c1/after.out
4ee495fbb98f1a127f35884224224926fdc9acd6bd60af2d793f42a9ca94ae20  r1-after-475ce9c1/after.result
b87824b445f53d2685d1b6db226ddf910802ea71d8826bc4d0b64a367a17e6f4  r1-after-475ce9c1/exits.txt
c67f9edb08150ee55f01c39c52aa79480cea68241812567a0239e4471d7d058a  mutants-t006s10land-r1.py
a75ad9a51a34d4d58fbc737197005122d7a8a3ab4fe9b58ee7bd9210ce36a871  mutants-t006s10land-r1s.py
146c9ed7efe23895d31bf8fc8d5dbff3da203a6432de91c684243f705dc28398  r1-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r1-repro.log
5858aac4df481fb9d8f1bb34e0d27b4b6506ed6f263df00e1b1940aee095b187  r1-repro-f01.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r1-repro-f01.log
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
0abb8d8e1e2e641a3f9aa585f1772dfe6045fc3bf7a35adab965d7ed51af1633  check-survivor.sh
c72b7ba4de3f80bd7b006742239972851855fb7e9f82311035856c9a2d6a0269  review-r1.out
8b08a3f6bb522f4c23ebf0826ebb7afad3054feb7f5722e4710c9bcc1c8fa380  review-r1.sh
a2715ed517936a78dfed1f67bfd0303511ddd332add363798c9ecbab4ab370b2  review-r1/codex-review-20261220T141748Z-r1.lqturU/codex.log
86cfde643557fc28f12157543483c8e23c024084f40eebfa4c4a2199c018dfd8  review-r1/codex-review-20261220T141748Z-r1.lqturU/meta.txt
68702bb52c20cf16eee6376726442838fa482ab5429d2955e8fea9dd06b144fe  review-r1/codex-review-20261220T141748Z-r1.lqturU/prompt.md
adfa006834a83434d2140eb1107730a6d6229f0b2ebe1ed62453732ffebd3afa  review-r1/codex-review-20261220T141748Z-r1.lqturU/review.json
```


## 移植分支的审核：第 2 轮（2026-12-20）

`reports/runtime/t006s10-land/review-r2.sh c83c1309`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r2/`（工作树里的 `codex-review-20261220T201301Z-r2.s3WmNQ/` 原样复制）。结论 changes_requested：1 高 2 中 2 低（高、中合计 3，上一轮 5），2 条跟进。五条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | 锁以后看过凭据，之后的插入还可能等：没有图片任务时两个第一次重试彼此不等，后一个的插入等前一个提交或回滚；等的时候凭据失效，后一个照样排任务、回 202 | 插入以后再看一次凭据（`still_signed_in`），失效就 401，插入随事务回滚 |
| F02 | 中 | `LOCK_IMAGES` 挡不住管理员重试失败的结构任务：结构任务以版本 V1 失败、图片任务写出 V2 以后，重试过了 `FOUND`，管理员重试结构任务，它结束时按 V1 排一个图片任务，重试按 V2 再排一个，两个键不同 | 锁存入以后、锁图片任务以前，对这份资源可能进行或可能再进行的结构任务（queued、running、retry_wait、blocked、failed）取 `FOR SHARE`（`LOCK_STRUCTURES`），与第九片写回的锁序一致：管理员的重试在这以后来就等这个请求；在它等的时候提交的，锁以后 `images_left` 看得见（409） |
| F03 | 中 | 锁以前分两条语句读最新的图片任务与有没有进行中的；另一个重试在两条之间提交，第二条把它的任务看成进行中，回 409，而同一个键本该回那个任务 | 一条语句（同一个快照）读两样（`LATEST_IMAGES` 带 `under_way`），删掉 `IMAGES_UNDER_WAY`；原本就在进行的任务照旧立刻 409 |
| F04 | 低 | `LATER` 只挪 `created_at`，`updated_at` 仍是事务开始的时间，可能早于挪过的建立时间 | 一起挪：`updated_at = greatest(updated_at, 最新的之后一微秒)`；F04 的用例断言建立时间严格递增、`updated_at` 不早于 `created_at` |
| F05 | 低 | 第 1 轮记录 F01 的修复栏写“存入已撤销时照旧不排”，与代码、ADR-071 第 2 条相反 | 见下面的更正；补用例 |

**更正第 1 轮记录。** 上面第 1 轮表格 F01 的修复栏“存入已撤销时照旧不排”不对。代码与 ADR-071 第 2 条是：存入已撤销时，重试的任务不挂那次存入（`ingestion_id` 为空），资源仍在、还有没取到的图片就照样排；只有资源进了回收站才 409。第 1 轮的表格保持原样，以这里为准。

**跟进项。**
- 第九片写回与撤销的锁序：与第 1 轮的跟进项相同，已在第九片修（`e1047606`），本分支在第九片收敛以后跟着变基，变基以后才合并。
- 管理员重试已撤销存入里失败过的图片任务：第九片移植分支审核第 2 轮 F01 的修复已经覆盖（`imaging.run` 开头看存入是否已撤销，已撤销就不抓取、不写版本），本分支变基以后带上。

**修复的提交**：`74e88696`（ADR-071 第 2 条与代价、验收，docs/29 第五十三批“审核第 2 轮补”，MANIFEST），`48e53960`（`backend/app/api/resources.py` 与 `tests/security/test_images_retry.py`），`2861ba40`（ADR-071 F01 验收的说法，MANIFEST），`8377ac75`（F01 的用例，见下面的复现）。

**新用例与改写的用例**（`tests/security/test_images_retry.py`）：
- `test_a_credential_ended_while_a_first_retry_s_insert_waited_queues_nothing`（8 个：会话或令牌，用户或工作区被停用，另一个事务提交或回滚；F01）：另一个事务先插入同一个键的任务、不提交，重试的插入等它；等的时候凭据的用户或工作区被停用，另一个事务再提交或回滚；重试回 401，任务数 1 或 0；
- `test_an_administrator_s_retry_of_the_structure_job_waits_for_a_retry_that_holds_its_locks`（F02）：结构任务失败，重试停在锁以后，管理员的重试等它；放开以后图片任务 [succeeded, queued]，结构任务 [queued]；
- `test_a_retry_that_read_before_another_committed_answers_its_job`（2 个：有图片任务、没有；F03）：一个重试停在锁以前的读，另一个会话的重试提交；两个都是 202、回同一个任务，只多一个任务；
- `test_a_retry_that_began_before_the_job_it_is_after_is_the_latest_after_it` 加断言（F04）：建立时间两两严格递增，`updated_at` 不早于 `created_at`；
- `test_a_first_retry_after_its_save_was_cancelled_is_of_no_save`（F05）：结构任务被撤掉、没有图片任务，只能存入的调用方撤销存入以后第一次重试：202，任务的 `ingestion_id` 为空。

**第一次复现与检查（用例的毛病，不是产品的）。** 第一次排队（`reports/runtime/queue-s9/11-sa-s10-r2.log`，提交 `48e53960`）：复现 8 个失败、1 个通过（`r2-repro/`）；修复以后那次（`r2-after/`）F01 的 4 个参数在修复以后照样失败（`LockNotAvailable`），完整检查因此没有跑。原因在用例：那时的 F01 用例在重试等着插入的时候撤销会话或令牌，可请求在锁以后第一次确认凭据时就取了凭据的行、持有到提交（`auth.still_signed_in`，`FOR NO KEY UPDATE`），撤销要等这次请求，用例里撤销的语句等到锁超时。产品代码没有错，错的是用例与 ADR-071 F01 验收的写法：撤销会话或令牌本来就排在这次请求以后。改成停用凭据的用户或工作区（这两样的行请求不取，停用在重试等着的时候就能提交）：`2861ba40` 改 ADR-071 的说法，`8377ac75` 改用例。下面的复现与检查都是改过以后重跑的（`queue-s9/11-sc-s10-r2b.sh`）。

**复现**（`reports/runtime/t006s10-land/r2-repro2.sh 8377ac75`，输出在 `r2-repro2/`）：用例照修复的提交，`resources.py` 换回本轮修复以前的（`74e88696`），只跑本轮新增与改写的用例：12 个失败，都是断言失败，1 个通过；跑完换回，树干净。失败的是 F01 的 8 个、F02、F03 的 2 个与 F04 改写的那个；通过的是 F05 的用例（F05 是记录写错，这个用例核对代码原本就这样做）。修复以后同样的文件连同 refreshResource 的用例（`r2-after2/`）：107 个通过。

**检查**（`MUT=mutants-t006s10land-r2.py check-r1.sh 8377ac75`，串行队列 `reports/runtime/queue-s9/11-sc-s10-r2b.sh`，输出在 `reports/runtime/t006s10-land/check-8377ac75/`，2026-12-21 00:08–00:42Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与安全用例 3095 个通过（`-W error`）。变异体 34 个都以断言失败杀死，每个都跑完未变异时的 35 个用例。

**审核没有核对的。** Codex 按只读限制没有跑用例；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r2-hashes.txt`）：

```
50f2f71319a3d964defd26b9f6148b90704ceb35b39c0c38c56b7f4963ae1b17  check-8377ac75/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-8377ac75/format.out
1d187db30c637cb9fc215fc9edce0fd7a21f2e818d62cd0aa15d7ed8a622265c  check-8377ac75/format.result
10f04fb9cdd8eab9df162df944335e6b06fbb6d2d9f05fe485b49813985510e5  check-8377ac75/head.txt
40d700c30a055824f5e0658d17a7393af267942d86ac8095cb76f253c053835b  check-8377ac75/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-8377ac75/mutants.out
48a5274a4429b23a2bfec138d829585b839f6a1d3c0e031d44e8bea82ad20db7  check-8377ac75/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-8377ac75/mypy.out
d0fcd40395d77a91431a6a62f95d13558faaab7285fcb65e264b158caccb3316  check-8377ac75/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-8377ac75/ruff.out
30119c862366ad2e32c8e5340869f9f7dd2d2c91525aa5c96c7ef76834fc9812  check-8377ac75/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-8377ac75/status-after.txt
f143f7fedaf81a905438a545a72a567d82643f4aee2bfb5625a5139bd8a4ce1f  check-8377ac75/tests.out
63236b57016b2c0d3e52047ce1804985d830fa2eda9a48b464383007aa1c5e87  check-8377ac75/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-8377ac75.log
42ebc2f971a5c2cfe60a51b37fb16678ec563249cabe1b2538df609582c4d4e9  r2-repro/before.out
0642b2286077ef13c9d29be5a8573864c811c74ea18680671165e8ac8783ac44  r2-repro/before.result
a54028a1e4f64201d731737d6f0624529e5045f0a3da75d0cb706be667dfec8d  r2-repro/exits.txt
6232146da63dbdbcb654bb0df77d6c4000936ba8f38ef441aa9a087b20a3a492  r2-repro/tree.txt
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r2-repro.log
9807ffb969427daf2b0dba93fda8ccbdc501b59e0dcbf4178d09837e875bdb7c  r2-repro.sh
da18f24b10f38c52574369c624a5e32426e9d81801bfc500a86699195ee467c9  r2-repro2/before.out
7c4d23f0e77a420065e2da2ede413c3636e4dfa58ef4bda11987c316dca4a052  r2-repro2/before.result
1e0ef36f1db8a7506db9129b355ba5077bdb947422cfc433972c3738bdeeb1cd  r2-repro2/exits.txt
c73ed96e0306be6d49c9a39f18e8e140e28dbfd17b04392734d155babd091354  r2-repro2/tree.txt
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r2-repro2.log
a42a4537316be60043089f575b67d0773213b397e6eebef7a1b1fa9b6ba95288  r2-repro2.sh
251b328549f08b14e49cd8369276e2e4dc9fa7c6d01fdd0aa33488914a512564  r2-after/after.out
216e7b25f36f60b82f3788ccfacfec4c5bec2c809e56b1a001c65b249855dead  r2-after/after.result
6d701889ef0febb08fcb54b19025e83ced1c76d74482c971afdb5b579fcaaa36  r2-after/exits.txt
bce82481d28887828a811e26fec82d2ee8b91025ee754069e894efb74ded2c00  r2-after2/after.out
3ea9ee6d8cdbcd463f8aa95dda7043e447cecf18191b7f86b09edaf9ee78f288  r2-after2/after.result
8be5619cf19ef71b2505ece841119eff4647565165813389c964168f3907b6ac  r2-after2/exits.txt
e6399f890683581cd9db8457e95e86730fe2149cd2ae88bd751bcb741ffee956  review-r2/codex.log
12f2f63a50ee1469b74562d562b0dc7d253eec2551a2de73fc618c10c6b87c7a  review-r2/meta.txt
950a8c2cb04539d23c601e619e87c41ef54e90f105623bb7dea087fe3cf83ac3  review-r2/prompt.md
6feafe9b16494a58e1ed2e343ea4713173475a442488af08d313d600cce5454b  review-r2/review.json
1a528f66714a47097270252feaa61ef06dfa5fdf8a2f9e223ddbaa1c7ea71804  review-r2.sh
bb53c0663e91837e4cb213bef4a18f4b2df11b49d122e2f2466cd412aa86d67d  review-r2.out
7f4c7a58a7d54ea87b25e10319502e1fbe0d76a00347e5f253f843deedbac942  mutants-t006s10land-r2.py
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
88112e2d5064b5a42894a91005e71a367ce479317d7c31ae5f705ae0b0f1101c  queue-s9/11-sa-s10-r2.sh.done
8c5b3ff30c5436e95807ff9bbe3287d5575b5d88330f217aa57a77db7607d0e2  queue-s9/11-sa-s10-r2.log
4c5f8368b3424142256b38fe2c86f368562ff7a522df56cd095d7994a2638ab8  queue-s9/11-sc-s10-r2b.sh.done
47f13899b36d37394bf0fe6cd4a30da38f4295703909f12d5b943d01dbb91260  queue-s9/11-sc-s10-r2b.log
```


## 移植分支的审核：第 3 轮（2026-12-21）

`reports/runtime/t006s10-land/review-r3.sh 2177ac38`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r3/`（工作树里的 `codex-review-20261221T004342Z-r3.far2ZB/` 原样复制）。结论 changes_requested：0 高 3 中 1 低（高、中合计 3，前两轮 5、3；按停审规则 3 ≥ 3 ≥ 5 不成立，继续），1 条跟进。四条都成立，各自先用探针与代码核实：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 中 | 最新的图片任务不属于存入时（存入撤销以后第一次重试排的），第二次重试一个存入也不锁，先锁已撤销存入的失败结构任务（`LOCK_STRUCTURES`，`FOR SHARE`），再按 id 锁图片任务，其中有那个存入的；再次撤销同一个存入先锁存入、再按 id 锁它的全部任务，然后才看它是否已撤销。两边的 id 顺序交错时互相等待 | `HOLD_SAVE` 换成 `HOLD_SAVES`：锁任务以前，按 id 锁住这份资源的结构任务、图片任务所属的每一个存入，连同要挂的那个（`FOR KEY SHARE`），要挂的存入的状态从这里读。撤销与重试于是都先存入、再任务。资源的这两种任务只属于建立它的存入或不属于存入（再次存入同一链接只合并，`pipeline._merge` 不排任务），所以读到的就是全部 |
| F02 | 中 | 独立重试排的图片任务（不属于存入）运行期间，管理员重试已撤销存入的失败结构任务：图片写回看到它在排队（`imaging.STRUCTURING`），放弃写回；结构任务因存入已撤销什么也不做，结束时 `imaging.queue` 也不排；取到的图片丢了，也没有任务再排 | `imaging.STRUCTURING` 不算属于已撤销存入的结构任务（它什么也不写、不排图片任务，两者不争当前版本）：图片任务开始时、写回时与重试的 `images_left` 都照这条判断。改的是第九片的文件，原因在本片：不属于存入的图片任务是本片带来的（第九片里同一份资源两次存入时也能遇到，本片一并改） |
| F03 | 中 | 键的版本取自请求开头那次读资源，最新的图片任务取自锁以前的 `LATEST_IMAGES`，两者不在同一个快照：那个任务在两次读之间结束、换了当前版本，这次重试的键是旧版本，之后读的重试是新版本，两个键接在同一个任务后面，各排一个，重复抓取 | 当前版本放进 `LATEST_IMAGES` 同一条语句读（`version`），键用它；`_images` 不再接收版本 |
| F04 | 低 | ADR-071、`resources.py` 的 `LOCK_STRUCTURES` 注释、用例说明与本记录第 2 轮表格 F02 的修复栏都说锁序“与第九片写回一致”，可本分支基底的写回先锁资源、再不加锁地读结构任务；第九片的那次修复还没变基进来 | 改写这几处：那是 ADR-070 第 1 条经第九片移植审核第 2 轮 F04 修改以后的顺序，本分支基底还没有，落地前先变基到它上面。第 2 轮表格保持原样，以这里为准 |

**跟进项。** 第九片写回与撤销的锁序、`imaging.run` 对已撤销存入的检查：第九片移植分支第 2 轮以后已经修了（`imaging._save_first`、`imaging.CANCELLED`），第 5 轮仍在审。本分支等第九片收敛以后变基，变基以后在实际结果上重新核对这两条与本轮 F01、F02 的修复，再合并。

**修复的提交**：`7dafa227`（ADR-071 第 1、2 条与代价、验收、影响到的文件，docs/29 第 15 行“审核第 3 轮补”，MANIFEST），`81278dc4`（`backend/app/api/resources.py`、`backend/app/imaging.py`、`tests/security/test_images_retry.py`）。

**新用例与改写的用例**（`tests/security/test_images_retry.py`）：
- `test_a_retry_whose_latest_images_job_is_of_no_save_takes_the_cancelled_save_s_row_before_its_jobs`（F01）：存入撤销以后（只许存入的调用者撤销的，失败的结构任务与已结束的图片任务留着），第一次重试排的不属于存入的任务运行过；一个像再次撤销那样锁着存入的事务期间，第二次重试等它；那个事务随后不用等就锁得到存入的全部任务（`FOR UPDATE SKIP LOCKED` 一个不少）；放开以后重试 202，任务不挂存入；
- `test_an_administrator_s_retry_of_a_cancelled_save_s_structure_job_is_not_waited_for`（3 个：管理员在重试以前、在图片任务运行以前、在它抓图片期间重试那个结构任务；F02）：重试 202，图片归档；结构任务随后运行，什么也不做，也不排图片任务；
- `test_a_retry_that_read_the_version_before_the_latest_images_job_ended_answers_the_job_of_one_that_read_after`（F03）：重试读资源时最新的图片任务还排着；那个任务随后运行、归档一张、换了当前版本；这次重试接着读到它已结束，另一个会话的重试读到同样的、排了任务、提交；这次按键回那个任务，两次都是 202、同一个回执，只排一个；
- `test_an_administrator_s_retry_of_the_structure_job_waits_for_a_retry_that_holds_its_locks` 只改说明（F04）。

**复现**（`reports/runtime/t006s10-land/r3-repro.sh 81278dc4`，在 `81278dc4` 上把 `backend/app/api/resources.py` 与 `backend/app/imaging.py` 换回 `7dafa227`（修复以前）的样子，跑新用例，跑完恢复，工作树干净）：`5 failed`，退出码 1，五个都是断言：
- F01：`the requests never waited`（用例自己的 `wait_until` 断言：旧代码不锁已撤销的存入，第二次重试不等锁着存入的事务）；
- F02 三个参数：`before the retry` 重试 409（`assert (409, [...]) == (202, [...])`，`images_left` 把那个结构任务算作在跑）；另两个图片写回放弃，图片仍是 `missing`（`assert (['queued'], ['missing']) == (['queued'], ['archived'])`）；
- F03：`assert [202, 409] == [202, 202]`（旧版本的键接在已结束的任务后面，另一次重试的键已排了任务，这次 409）。

**检查**（`reports/runtime/t006s10-land/r3-job.sh 81278dc4`，串行队列任务 `11-sd2-s10-r3`，2026-12-21T04:19Z–05:01Z，每一步在限内存的作用域里跑，全部 `oom_kill=0`）：
- 修复后的相关用例（`reports/runtime/t006s10-land/r3-after/`：`tests/security/test_images_retry.py`、`test_images_job.py`、`test_refresh_api.py`）：`160 passed`，退出码 0；
- `check-r1.sh 81278dc4`（`reports/runtime/t006s10-land/check-81278dc4/`）：`ruff check`、`ruff format --check`、`mypy` 都是退出码 0；单元、合同与内容相关的安全、集成用例 `3100 passed`，退出码 0；
- 变异体（`mutants-t006s10land-r3.py`，41 个：第 2 轮的 34 个按本轮改写的代码改了写法，要去掉的规则不变；本轮新加 7 个：只锁新任务的存入、存入在结构任务以后才锁、重试等已撤销存入的结构任务、图片任务开始时等它、写回等它、三处都等、先读版本再读最新的图片任务）：未变异时 `test_images_retry.py` 40 个通过；41 个都由断言杀死（`not_killed=[]`），跑完工作树干净。

两种情形没有写成变异体，理由写在脚本开头：按 id 以外的顺序锁存入（资源的任务最多属于一个存入，ADR-071 第 2 条，没有用例造得出两个）；`in (None, "cancelled")` 改成 `== "cancelled"`（有任务的存入删不掉：`jobs.ingestion_id` 引用它且不级联，读到的存入一定在）。

**审核没有核对的。** Codex 按只读限制没有跑用例；`reports/runtime` 在它的读取范围之外；第九片后续分支变基以后的组合也没有核对（见跟进项）。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r3-hashes.txt`）：

```
37cd035335362a189236801248a084e71a945c45f4730e3f0406531549be72aa  check-81278dc4/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-81278dc4/format.out
282bae11ede343b0fee319b20585dca416e2654ebbf29959667b0cbbf5c04748  check-81278dc4/format.result
f2167987dd8f11ab08667f75448c4f2241ef96f8aea302b3d557231143bdef28  check-81278dc4/head.txt
75129f3ff7bf8f794c4f5042874bfa159669a581c9f5049f5c6c033d4eb2674d  check-81278dc4/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-81278dc4/mutants.out
6b035d40ab5618d6d1ec1cfb8d1f9a94c06e4fcb1c46002e2e905bd30f5a6329  check-81278dc4/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-81278dc4/mypy.out
e9f5b8f55d35e4b9c2338f410338de0f637443e217fa8b915eb79d9302453320  check-81278dc4/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-81278dc4/ruff.out
62d1cf9a6b815a1435916a9fc529a276d0b84db4eae300d10bc49bbb47c955fa  check-81278dc4/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-81278dc4/status-after.txt
28d1a5800768b678a9575705009cdea2aff4f41a7123e3cb4b8aa23266e3c8bc  check-81278dc4/tests.out
0b499533b7d7418dc6e52c9ad011ed6b6a9f3fd3e964538fe1e89f27b3fd3723  check-81278dc4/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-81278dc4.log
61af2554629e8a41a644e6e0e15b44399abf6f18ea7be5531c3df4a6f29e852b  r3-repro/before.out
bea70bc22b2aa83916418b9c07707d550037c56ad22b984d7f5cd04cd2b47656  r3-repro/before.result
ec8a5b1a0e64dd3e29ee38793589dddf874a8ec382ad9633051b0db439ad4479  r3-repro/exits.txt
45ea0810caca038a5360af5e77ae54466aab07245d8527632a8c1ca99963c16c  r3-repro/tree.txt
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r3-repro.log
69c62bc3faabdffe44d87578f203bd8a47d0a9bb7f1ea6d70d512922673550d9  r3-repro.sh
91ffe404bf8ea8f8659f433c8dbf7b23c7cb18bd2369a2cf7c30911a50f075d3  r3-after/after.out
d2399aa9c8efe97bae9692cf97834065b3d459c565ba93df1041dd345acbd250  r3-after/after.result
7324c519f9712783ea55c484333a0fdba5c248f747a514ab95202c3b8b8fc238  r3-after/exits.txt
83aa2b159318b23e3feddc02e8653a266ef3bd5dd27a29393c47c537d9f43c64  review-r3/codex-review-20261221T004342Z-r3.far2ZB/codex.log
4382fa0ad04a416da7d9ec691d50619ebd5e81dde07f9733b25a4edf9fd647ae  review-r3/codex-review-20261221T004342Z-r3.far2ZB/meta.txt
e37cbea8590922a6e59f638cea33fee28a22a5da442277faf150d5a66f3fe110  review-r3/codex-review-20261221T004342Z-r3.far2ZB/prompt.md
6032a3388d986d0c8e19954aeeb85f8f21b8a7e062078a339569bbba5537be86  review-r3/codex-review-20261221T004342Z-r3.far2ZB/review.json
7dfcd185e020263514358cdd1e84d2515772edb6accaadee228d00926c1d4887  review-r3.sh
ca0536fd8daa4fe4477f14690f1100548064051a0b7302550a8d9271dcb9e14d  review-r3.out
90937a35e3d7322f179b89c14049f5c9e0bd3cc01f7512ce696ae3ea404361c0  mutants-t006s10land-r3.py
39bf3ed7fc963117c30b39b50f64c431ebbfb963465f7eff765313913ce7578c  r3-job.sh
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
1b7d189a06816fc2e53d6541055c8458a9a9b6b9d999d6e16673fd8b48763cbf  queue-s9/11-sd2-s10-r3.sh.done
648065c578c431062219018532ab532e6a6c548ace3f6ff7de4ab4d5cc1cbb7d  queue-s9/11-sd2-s10-r3.log
```

## 移植分支的审核：第 4 轮（2026-12-21）

`reports/runtime/t006s10-land/review-r4.sh 25fdc181`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r4/`（工作树里的 `codex-review-20261221T050229Z-r4.1EIfsB/` 原样复制）。结论 changes_requested：0 高 2 中 1 低（高、中合计 2，前三轮 5、3、3；按停审规则 2 ≥ 3 不成立，继续），1 条跟进。三条都成立，各自先对照代码核实：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 中 | 第 3 轮让 `imaging.STRUCTURING` 不算已撤销存入的结构任务。本分支的基底（第九片第 1 轮修复）里，图片任务开始时不看自己所属的存入是否已撤销（第九片移植第 2 轮 F01 的 `imaging.CANCELLED` 不在这里）。存入撤销以后，管理员把那个存入失败的结构任务与失败的图片任务一起重试：图片任务原先被排着的结构任务挡住，改了以后会去抓取，给已撤销存入的资源建版本、加修订号 | 图片任务开始时先看自己所属的存入，已撤销就什么也不做（`imaging.CANCELLED` 与 `run` 里的那一处，照第九片移植第 2 轮 F01 的写法）；ADR-071 第 1 条、代价、验收补上这一条 |
| F02 | 中 | 管理员原地重试最新的图片任务（任务 id 与建立时间不变），它换了当前版本：在那以前读的一次重试与在那以后读的另一次，键的版本不同。后一次排的任务排着时，前一次锁住以后回 409；运行完以后，前一次按自己的键找不到，又接在同一个任务后面排一个，重复抓取 | 锁住以后找接在同一个任务后面的任务，只比键的最后一段（`images/1:after:<id>`，`FOUND` 的 `after`），不论它读到哪个版本，有几个时回最早的：都回它。这样的任务是这次读过以后排的（在那以前提交的，这次读到的最新任务就是它）。结构任务在这次读过以后结束、排的图片任务接在同一个任务后面时，原先回 409，现在回 202 与它的回执（ADR-071 代价补一条） |
| F03 | 低 | 第 3 轮记录 F02 的修复栏说“第九片里同一份资源两次存入时也能遇到”，与上一行、ADR-071 的归属说明矛盾：再次存入同一个链接只合并、登记重复，不排第二条任务链（`pipeline._claim`、`_join`）。复现一段把 F02 两个参数都说成写回放弃，其实 `before the images job runs` 在图片任务开始时就读到结构任务在排队，什么也没抓 | 见下面的更正；ADR-071 第 1 条、`imaging.STRUCTURING` 的注释去掉“别的存入的”图片任务 |

**更正第 3 轮记录。**
- F02 的修复栏“第九片里同一份资源两次存入时也能遇到，本片一并改”不对：资源的结构任务、图片任务只属于建立它的存入或不属于存入，第九片里它们属于同一个存入，那个存入撤销以后图片任务本身也什么也不做（第九片移植第 2 轮 F01）。这个情形只在本片出现：不属于存入的图片任务是本片带来的。
- 复现里 F02 的两个参数：`before the images job runs` 在图片任务开始时读到排着的结构任务，什么也没抓（`imaging.run`）；`while it fetches` 抓到了，写回时读到它，放弃写回。两者图片都仍是 `missing`。
- 第 3 轮的文字保持原样，以这里为准。

**跟进项**（同第 3 轮）：基线的图片写回先锁资源、再由 `jobs._write_then` 锁任务，与撤销先锁任务、再锁资源相反。第九片移植分支已经改了这个顺序（`_save_first`，第 2 轮 F02、F04）。本分支等第九片收敛以后移到它上面（ADR-071 第 2 条），移过去以后在实际结果上重新核对，再交付。

**修复的提交**：`f7ced7ae`（ADR-071 第 1、2 条与代价、验收、影响到的文件，docs/29 第 15 行“审核第 4 轮补”，MANIFEST），`b4b8d8a3`（`backend/app/imaging.py`、`backend/app/api/resources.py`、`tests/security/test_images_retry.py`）；变异检查以后补的 `970c44a3`（ADR-071 代价与验收，docs/29，MANIFEST）与 `c4502ae4`（`tests/security/test_images_retry.py`），见下面的“检查”。

**新用例**（`tests/security/test_images_retry.py`）：
- `test_an_administrator_s_retry_of_a_cancelled_save_s_images_job_with_its_structure_job_fetches_nothing`（F01）：存入撤销以后（只许存入的调用者撤销的），那个存入失败的结构任务与失败的图片任务被管理员一起重试，站点已经有了图片；图片任务在结构任务还排着时运行：什么也不抓，版本与修订号不变，图片仍是 `missing`；结构任务随后什么也不做；
- `test_a_retry_that_read_before_an_administrator_retried_the_latest_answers_the_job_queued_after_it`（2 个：另一个会话排的任务还排着、已经运行完；F02）：一次重试读到最新的图片任务（失败的）与当前版本以后暂停；管理员原地重试那个任务，它归档了一张、换了当前版本；另一个会话的重试读到它与新版本、排了任务；前一次锁住以后回那个任务：两次都是 202、同一个回执，只排一个。

**复现**（`reports/runtime/t006s10-land/r4-repro.sh b4b8d8a3`，串行队列 11-sd5）：`backend/app/api/resources.py` 与 `backend/app/imaging.py` 取 ADR 提交 `f7ced7ae` 的（修复以前的代码），跑新用例：3 个失败，都是断言失败（`r4-repro/before.out`）：
- F01：图片任务去抓了，`assert ['/p.png', '/p.png'] == ['/p.png']`；
- F02 `[queued]`：前一次回 409，`assert [202, 409] == [202, 202]`；
- F02 `[ended]`：前一次又排了一个，两次的回执不同。

跑完还原，工作树干净。修复以后，改动过的三个用例文件（`test_images_retry.py`、`test_images_job.py`、`test_refresh_api.py`）163 个通过（`r4-after/`）。

**检查**（`check-r1.sh b4b8d8a3`，`MUT=mutants-t006s10land-r4.py`，2026-12-21T06:23Z–07:09Z，`check-b4b8d8a3/`）：ruff、ruff format、mypy 通过；全部用例 3103 个通过；变异体 44 个，42 个被断言杀死，2 个存活，跑完工作树干净：
- `R1-F03 the key of the version as it is after the locks`：键用锁以后再读的版本；
- `R3-F03 the version read first`：键用请求开头读资源时的版本。

前几轮靠 `FOUND` 按整个键找来杀死这两个。F02 改成只比 `after` 那一段以后，键的版本只在一种情形起作用：还没有图片任务，两次首次重试同时来，只在插入同一个键时互相等待。原有用例里两次读到的版本相同，所以杀不死。这两个不是等价变异体，是用例的缺口：
- 补的用例：`test_two_first_retries_at_once_with_no_images_job_answer_one_job` 加两个参数（`c4502ae4`）。`made current while the first read`：另一个版本在先到的那次读过资源、还没读最新的图片任务时成为当前版本。`made current after the second's read`：在后到的那次读过以后、加锁以前成为当前版本。两种都应只排一个任务、两次回同一个回执；R3-F03 在前一种、R1-F03 在后一种各排两个。
- ADR-071 代价、验收各补一条（`970c44a3`）。两次读之间正好换了当前版本时，两个键不同，各排一个任务。

补用例那个提交的检查（`check-survivor-r4.sh c4502ae4`，串行队列 11-sd8）：ruff、ruff format、mypy 通过；`test_images_retry.py` 与 `test_refresh_api.py` 117 个通过；两个变异体都被断言杀死，各由预想的那个参数（`R1-F03` 由 `made current after the second's read`，`R3-F03` 由 `made current while the first read`；两次回执不同，排了两个任务），每个都跑满 45 个用例，跑完工作树干净（`check-c4502ae4/`，2026-12-21T08:44Z–08:47Z）。本轮 44 个变异体都被断言杀死：42 个在 `b4b8d8a3` 上，2 个在 `c4502ae4` 上（它只加用例，那 42 个的结论不变）。

**审核没有核对的。** Codex 按只读限制没有跑用例；`reports/runtime` 在它的读取范围之外；第九片后续修复合并进来以后的组合也没有核对（见跟进项）。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r4-hashes.txt`）：

```
52f68ec45c3164ed156590256a8456afe9d90ae3b01f46ce96e8398b0220097e  review-r4/codex-review-20261221T050229Z-r4.1EIfsB/codex.log
2c3597dd16ad072a5b64eb7f9a4fa85ad684aaa9fc4b9433e9ab02bea2f394a1  review-r4/codex-review-20261221T050229Z-r4.1EIfsB/meta.txt
f20e07cf7b8620a7d3e9ba0dcf5983a4f7f4940e2f508a70c2e8d3e2d7a819ab  review-r4/codex-review-20261221T050229Z-r4.1EIfsB/prompt.md
f6763bda0c7232cb17c2ffce393702a127a8bda9edebdb8d405349cbbc37f51d  review-r4/codex-review-20261221T050229Z-r4.1EIfsB/review.json
e50909da9e4d3a00a8b4f7e51e05b341c517b125bb9c7fd7365e849abb343f91  review-r4.out
76043c5cfc38c4dc9cf48451a6911c0ac055744cec7f4eeec1ca6bd5330b756a  review-r4.sh
807f91b279c362130b8f4cab69c400ffc8bf2181f67f5d5e13d8f3b70f2bbe7a  r4-job.sh
ae73c63fe1bc4f6ce5359f605ba9d00ed61f1f6c95f0577662b930efa1d37ff1  r4-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r4-repro.log
6a30ae5d2022e2bcbd6c65eab17e334dc5dbd8df2dd5a3ab10bfdea5873bcc86  r4-repro/before.out
79cc7c803e2911cff4420327f88ab6935edc59bcbc7fc330b8fa26db6ebf8f7b  r4-repro/before.result
9b4d65e191cfab7650169a9b29668129544960a7dfd32f3896d0bdf32e15e680  r4-repro/exits.txt
7c3f20ed45e493bea78726efe2a85372c8846d7e135ab51418bcf782c07e7874  r4-repro/tree.txt
0ca52fafbcb5f1d71d2dfb1db064cdb43e8c54832a1c7678930192b34d3ddf6b  r4-after/after.out
c39ca173fabfb6c803da0328558040f7af0772a3b49056e11d6fe501e86ddd1d  r4-after/after.result
c17534ee39706bd058fabb0dc3b727137d289c5f2b404a1c9e6ad846eaba8270  r4-after/exits.txt
7a38eee1d97aecd6770f2af335be79c93aca4ea4eb98ec8c00c31ddb89f0f9d3  mutants-t006s10land-r4.py
46bdd1762bc7620bc407ed74982fb03210b8b5411ed852f826814098ad2991da  mutants-t006s10land-r4s.py
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b4b8d8a3.log
ac87d7957826cad0461cfaf0178da5c9c3925a07443dc1cd848c0929c1dbd462  check-b4b8d8a3/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-b4b8d8a3/format.out
5113a1e94298aff79a107006a15a830f0850a8c1a920c59dac5e9c621ad804cd  check-b4b8d8a3/format.result
b96d3857864924a72c06f8d22527d3b2afa2c509affc5261bac6ad6e0485a504  check-b4b8d8a3/head.txt
af4d7c5a5a7efd91ba4c2c030d87bcc269e5afe955bb88bcab8f43123bf90531  check-b4b8d8a3/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b4b8d8a3/mutants.out
87d062909ff80764ad4d1bad1309ba823e0ce74467e8064253a592b61cdda44f  check-b4b8d8a3/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-b4b8d8a3/mypy.out
d5fc61115a6c3093ac42313ec3daff67551f47d9d3af2d67d98a843d1cf5162d  check-b4b8d8a3/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-b4b8d8a3/ruff.out
16365648629f02805178db3636948f49fd6d0f176ad0e92c09fe6697041a29c7  check-b4b8d8a3/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b4b8d8a3/status-after.txt
3a3c96dd49c81cf11a974af81735d33e96650ac46a55a502649f3ac75025a86b  check-b4b8d8a3/tests.out
d8d49e851d757cca3e6f5625fabb8f40496ce2dab565738351761886a5bce7d0  check-b4b8d8a3/tests.result
1caf525775ffe655709cc4cdf8fa062d125860e42050dc87a4909c0142d773e8  check-survivor-r4.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c4502ae4.log
0a38b59196a40ba9269264b248db14a11066283d9ffcde8f2fdfb3d26b29a58a  check-c4502ae4/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-c4502ae4/format.out
2718b7daf18177d7c17ffcd356aca5b71be8c20f10edd684171eb84ce81fc872  check-c4502ae4/format.result
726ac155d81634614f908e52958eabd1574a723da3445bd332621892781e2475  check-c4502ae4/head.txt
03def9eb16d38cfdbd5a31378f04abe675a541ac87f20bdb631169a96f79c89f  check-c4502ae4/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c4502ae4/mutants.out
e8e541de8a7d9854295035578f516f11ba24c4fbebccd5767355605b71437f92  check-c4502ae4/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-c4502ae4/mypy.out
82400bacbf871855990cf781172dfef2d666a2530b364972854e53906af0d3f5  check-c4502ae4/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-c4502ae4/ruff.out
874ceda0a56d02cbea77cb09894901358a2038e203fb72d81165acd0faae1a25  check-c4502ae4/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c4502ae4/status-after.txt
14fe702e41dc1376a30745718c8f1d4046ba3872e576b63a90d9f932c97e92b7  check-c4502ae4/tests.out
b2c15ce57024d5006491d6610a879f7ada29a69bc36b24d01bdb454902c444d8  check-c4502ae4/tests.result
126b7428ca48093f46900521c644ecdd22e63fbc6f6d95a5ff9e796bedf877ab  ../queue-s9/11-sd5-s10-r4.sh.done
8cc4c15dd2b5f86cc763147a251debee43a34751dfdadd2b9e72ff35f77588cd  ../queue-s9/11-sd5-s10-r4.log
8fb745a5c20e0c0b041b3edbd2bc17248ec41e36c6ee1fc126c8a3248dd001a4  ../queue-s9/11-sd8-s10-r4s.sh.done
31623e1782ae478a4773d356815caec876514a17bd64766fed515d4427f9ccf3  ../queue-s9/11-sd8-s10-r4s.log
```
## 移植分支的审核：第 5 轮（2026-12-21）

`reports/runtime/t006s10-land/review-r5.sh 673c5bf7`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r5/`（工作树里的 `codex-review-20261221T084857Z-r5.eXYXHN/` 原样复制）。结论 changes_requested：0 高 3 中 1 低（高、中合计 3，前四轮 5、3、3、2；按停审规则 3 ≥ 2 ≥ 3 不成立，继续），1 条跟进。四条都成立，各自先对照代码核实：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 中 | 还没有图片任务时（管理员取消了结构任务），两次首次重试没有任务的行可锁、不互等。一次锁住以后找（`FOUND`）没找到；再读资源以前，另一个会话的重试排了任务、提交，那个任务运行完、归档了剩下的图片。这一次再读资源时已经没有要取的，回 409，走不到插入冲突以后按键读出的那一步。按 ADR-071 第 2 条，同时来的两次应回同一个 202 回执 | 再读资源时不再满足第 1 条，先再找一次接在同一个任务后面的任务（`FOUND`），有就回它；没有才回 409。ADR-071 第 2 条照此改 |
| F02 | 中 | `FOUND` 认定接在最新任务后面的任务都是这次读过以后排的，这依赖建立时间沿着这条链递增。只有重试的路径（`_images`）做 `LATER`，结构任务结束时排的（`imaging.queue`）用建立时间的默认值（事务开始的时间）。数据库的时钟回拨以后，它排的任务建立时间早于它接在后面的那个，那个一直是“最新的”，以后的重试都按键找到这个已经结束的任务、回它，再也不排 | `LATER` 从 `resources.py` 移到 `imaging.py`，`imaging.queue` 排出任务以后也做一次：建立时间不晚于已有最新的一个时，改为那个之后一微秒。还没有部署，没有已经颠倒的数据要处理。ADR-071 第 2 条照此改（原先说结构任务结束时排的不会颠倒，只对事务开始的先后成立） |
| F03 | 中 | 第 4 轮 F01 的用例在撤销以后才把图片任务改成失败：撤销若错把失败的图片任务也撤销了，用例照样通过。用例也只试了管理员把两个任务一起重试，防不住“只在结构任务排队时才看图片任务所属存入”的写法 | 辅助函数可以在撤销以前把图片任务改成失败，撤销以后直接核对两者都是失败、属于那个存入。用例按管理员只重试图片任务、连同结构任务一起重试两种参数化，运行完核对图片任务只有一个、请求次数、版本与修订号 |
| F04 | 低 | ADR-071 代价与第 4 轮记录说两次读之间换了当前版本就各排一个，太绝对：另一次的任务在这次找以前已经提交的，这次按键的最后一段（`after:none`）就会回它；只有两次都在对方的任务可见以前找过，才各排一个。这也与第 3 条“同一份资源一次只有一个”矛盾 | ADR-071 代价、第 3 条、docs/29 改正，分开两种时序；两种都补用例，第二种再加一次在两次以前读的重试，核对它回最早的那个（`FOUND` 的顺序） |

**跟进项**（与第 4 轮同一件事）：基线的图片写回先锁资源再锁任务，撤销先锁任务再锁资源。第九片移植分支已改了这个顺序，本分支移到它上面以后重新核对。

**修复的提交**：`19ad4a4d`（ADR-071 第 2、3 条与代价、验收、影响到的文件，docs/29“审核第 5 轮补”，MANIFEST），`2fb17603`（`backend/app/api/resources.py`、`backend/app/imaging.py`、`tests/security/test_images_retry.py`）。

**新用例与改写的用例**（`tests/security/test_images_retry.py`）：
- `test_a_first_retry_that_found_nothing_answers_another_s_job_that_ran_meanwhile`（F01）：第一次在 `FOUND` 以后暂停；另一个会话的重试排了任务、提交，worker 运行它，图片归档；第一次接着做，两次都是 202、同一个回执，只排一个。
- `test_an_images_job_a_structure_job_s_end_queues_after_one_set_later_is_made_the_latest`（F02）：最新的图片任务建立时间改到一小时以后（像时钟回拨）；像结构任务的写回那样调用 `imaging.queue`，排出的任务接在它后面、建立时间也在它后面；运行完以后重试，接在这个任务后面再排一个。
- `test_an_administrator_s_retry_of_a_cancelled_save_s_images_job_fetches_nothing`（2 个，F03）：原来的用例改名、参数化，图片任务在撤销以前失败；`alone` 时结构任务一直是失败。
- `test_a_first_retry_that_read_before_another_version_answers_the_job_of_one_that_read_after`（F04 第一种时序）。
- `test_two_first_retries_past_their_finds_queue_two_and_one_that_read_before_both_answers_the_earliest`（F04 第二种时序）：两个任务，先提交的那个建立时间在前；第三次回它。

**复现**（`reports/runtime/t006s10-land/r5-repro.sh 2fb17603`，串行队列 `11-sh-s10-r5`）：`backend/app/api/resources.py` 与 `backend/app/imaging.py` 取 ADR 提交 `19ad4a4d` 的（修复以前的代码），跑本轮的 6 个新用例：2 个失败，都是断言失败（`r5-repro/before.out`）：
- F01：先来的一次回 409，`assert [409, 202] == [202, 202]`；
- F02：运行完以后的重试回了那个结束了的任务，没有接在它后面再排（排出的任务的键以 `:after:none` 结尾，`endswith(':after:<那个任务>')` 为假）。

F03 的 2 个、F04 的 2 个修复以前就通过：F03 只改用例（用例的缺口，由下面 `R5-F03` 的变异体证明），F04 改的是说法，两种时序在修复以前就照新的说法运行（用例守住它，`R5-F04` 的变异体证明）。跑完还原，工作树干净。修复以后，改动过的三个用例文件（`test_images_retry.py`、`test_images_job.py`、`test_refresh_api.py`）170 个通过（`r5-after/`）。

**检查**（`check-r1.sh 2fb17603`，`MUT=mutants-t006s10land-r5.py`，2026-12-21T09:38Z–10:32Z，`check-2fb17603/`）：ruff、ruff format、mypy 通过；全部用例 3110 个通过；变异体 48 个都被断言杀死，每个都跑满未变异时的 50 个用例，跑完工作树干净。48 个是第 4 轮的 44 个（4 个按本轮的写法改了匹配的文字：`LATER` 移到 `imaging.py`，`FOUND` 读两次，去掉的规则不变）加本轮 4 个：第二次不再找接在同一个任务后面的任务（F01）；结构任务结束时排的图片任务不改成最新的（F02）；撤销了的存入的图片任务只在结构任务进行中时才什么也不做（F03）；接在同一个任务后面的几个回最晚的（F04）。

**审核没有核对的。** Codex 按只读限制没有跑用例；F02 的时序是它照 SQL 推出来的，没有复现（这里的用例用改建立时间代替时钟回拨）；`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r5-hashes.txt`）：

```
88cb276847a0d9ffc5896ffdd0352ce5ce6d0d9fdda75f29a47ac153d6725daa  review-r5/codex-review-20261221T084857Z-r5.eXYXHN/codex.log
1aae827b62f26b9cb6de07aed1639215fb867bfc8d34a7ca55c096cf9f86cc05  review-r5/codex-review-20261221T084857Z-r5.eXYXHN/meta.txt
4dc3df73bc0fa7fdfa49799c9537afebdff93df50ad1980a488e1d386e198f48  review-r5/codex-review-20261221T084857Z-r5.eXYXHN/prompt.md
ffa1b074b116092fdc7874809e1f062afcffee998b4228a8a3e8b2b845bd9f9f  review-r5/codex-review-20261221T084857Z-r5.eXYXHN/review.json
61421c7a8cdc5670d20cc436c4e06e8d24978330a78885107faa61dd361aff62  review-r5.out
6afb43065982cc76e11db470a23a33e4b34853988becedde0a7b4f0d3096ab06  review-r5.sh
5a8abe42969e2da2115c65d2ace77caf7ca0278401f6a4c50e016c9061568628  r5-job.sh
af6d874defdfb2d5f40c737af25f34e4b3c10ddfc8aff1afff03bbe3583a97a2  r5-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r5-repro.log
e9b53b292182afe23e7af34ef0713283550d9319f5301457c2ceeb4abc7cebce  r5-repro/before.out
337f166fc93b15271b2ecca675accb1849419e009d0f57ce7c5d0b011a1a28cc  r5-repro/before.result
3488d56a88dcc3ea92e5554799deef62212d3b30195da2354cb8c8e12c5e351b  r5-repro/exits.txt
a05c0f200bdf2b2ce991e962c8689cdfb2ae58c3a847d81624f9dbbd4e93a78f  r5-repro/tree.txt
10a12f0be8578c5bedb75c04f9c5c9957276da942729225080a77ded8171583b  r5-after/after.out
e65e02443a1c913b758ff833d34088b43f4e0bcfc8b2815e05ffcade17b8df51  r5-after/after.result
3dc374404519448a57aa1c77c16f3df18b521be43ab91793dd1a37a830c24c7e  r5-after/exits.txt
0193b8e80be69c0b9eb023092805a6a729b3b34d72533264d1aa52a74a77d51e  mutants-t006s10land-r5.py
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2fb17603.log
6fde313e547c97693854bbde57437b3265cc29d88eb312066ab342ff0f32c9b0  check-2fb17603/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-2fb17603/format.out
d96ee173d801b0a6a6d55fcb7286351e2096c6648fa02121d90a16bc03290910  check-2fb17603/format.result
f7eeac4306ef89f03e11a769f51ee5cd7a2803a6de7ba633fac93af5d3a24cb9  check-2fb17603/head.txt
f6faa78b2dceb8540c6fd3e7b7fe7649c7254351764b3a0ad94b1057976c500f  check-2fb17603/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2fb17603/mutants.out
a7bc926c29176d317fab7e74b866423a639a27de9fdbe8ba13cebf87170100b0  check-2fb17603/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-2fb17603/mypy.out
616789c792e79e4530cfc478493541fdff7ab66e79c77f19bb2860cd665a5134  check-2fb17603/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-2fb17603/ruff.out
be189be1979952c286212bc3d68422f0bf99349acf50bc3a85370722708fc3bc  check-2fb17603/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2fb17603/status-after.txt
5104ffcb075ddb6c9638f0b98b956e4bb890bb9ffde3a322dfc29acb23496eb4  check-2fb17603/tests.out
d6b6862b32a5ba9d3bd5370ec856e6b06dd611124f21a955c0ab57677301e2fa  check-2fb17603/tests.result
0a54ad1e961a486439d3a85264be1a74358fd285e8a6f9b03ad6a5bd91a139e9  ../queue-s9/11-sh-s10-r5.sh.done
d2cb661dabfb4219f3223f58eeee40413db34580551a8c082d1f328367c73a20  ../queue-s9/11-sh-s10-r5.log
```

## 移植分支的审核：第 6 轮（2026-12-21）

`reports/runtime/t006s10-land/review-r6.sh 4140b4d8`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r6/`（工作树里的 `codex-review-20261221T103331Z-r6.Zf4anv/` 原样复制）。结论 changes_requested：0 高 2 中 2 低（高、中合计 2，前五轮 5、3、3、2、3；按停审规则 2 ≥ 3 不成立，继续；第 7 轮高、中合计不少于 2 就停审），2 条跟进。四条都成立，各自先对照代码核实：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 中 | 第 5 轮 F04 的第二种时序（两次首次重试都已找过、各排一个），两个事务都还没提交时，各自的 `LATER` 都看不到对方的任务，建立时间各取自己事务开始的时间：先开始、后提交的那个建立时间更早。在两次以前读的重试回它（按建立时间“最早的”），以后的重试把另一个当作最新的，与 ADR-071 第 2 条、代价里“后排的建立时间在后”不符。第 5 轮的用例让后到的一次先提交，再放先到的一次，覆盖不到 | 插入以前先轮到这份资源（`resources.TURN`：以工作区与资源为键的事务级咨询锁，持有到提交，只有重试取，取的时候已锁完别的行）：后插入的一次等先插入的提交，它的 `LATER` 看得到那个任务。ADR-071 第 2 条、代价与验收照此改 |
| F02 | 中 | 换版的并发用例只核对任务 id、先后与回执：把载荷的版本改成锁之前读到的版本（`read.version`），用例照样通过；ADR-071 第 2 条要键用锁之前的版本、载荷用再读时的版本 | 用例按回执找到两个任务，核对各自的完整去重键（锁之前读到的版本，都接在 none 后面）与载荷的版本（都是再读资源时的当前版本）；变异体 `R6-F02` |
| F03 | 低 | 第 5 轮 F01 与 F04 可以同时发生：两次读之间换了版本，新版本那次的任务在旧版本那次再读资源以前已经取完了图片，旧版本那次按第 5 轮 F01 再找一次、回它，只排一个；ADR-071 代价仍说两个键不同就各排一个。`resources.py` 的模块说明也笼统地说同时的两次只排一个 | 代价写明各排一个还要再读资源时仍有要取的图片；模块说明写明各排一个的那种时序；第 5 轮 F01 的用例加一种参数：另一个版本成为当前版本以后，结果相同 |
| F04 | 低 | 第 5 轮记录把 F02 的复现写成了“运行完以后的重试回了那个结束了的任务”：按修复以前的代码，结构任务结束时排的任务建立时间早于它接在后面的那个，按建立时间排的第二个仍是原来的任务，用例在核对它接在谁后面那一步（`endswith(':after:<那个任务>')`）就失败了，后面运行与重试的断言没有走到 | 见下面的更正 |

**第 5 轮记录的更正**（F04）：第 5 轮“复现”里 F02 那一条应为：结构任务结束时排的任务建立时间早于它接在后面的、被调到一小时以后的那个，按建立时间排的第二个仍是原来的任务（键以 `:after:none` 结尾），核对它接在谁后面的断言（`endswith(':after:<原来的任务>')`）失败；“运行完以后的重试回了那个结束了的任务”是照代码的推演，那次复现没有走到。

**跟进项**：
- （与前两轮同一件事）基线的图片写回先锁资源再锁任务，撤销先锁任务再锁资源。第九片移植分支已改了这个顺序，本分支移到它上面以后重新核对。
- 数据库时钟回拨时，`LATER` 可能把建立时间推到当前时钟以后，而 `jobs.CLAIM`、`SUCCEED` 等状态转换把更新时间写成当前时钟：更新时间会早于建立时间，管理视图里的时间也会颠倒。第 5 轮 F02 只要求最新的任务按建立时间排得对；任务的时间在时钟回拨时的一致性留给 ADR-070（任务运行）一并处理，本片不改。

**修复的提交**：`45255fb5`（ADR-071 第 2 条、代价与验收，docs/29“审核第 6 轮补”，MANIFEST），`44228901`（`backend/app/api/resources.py`、`tests/security/test_images_retry.py`）。

**新用例与改写的用例**（`tests/security/test_images_retry.py`）：
- `test_two_first_retries_past_their_finds_queue_two_and_one_that_read_before_both_answers_the_earliest` 按 `second` 参数化（F01、F02）：`committed` 是第 5 轮的时序；`not committed` 让后到的一次排了任务、做过 `LATER` 以后暂停、不提交，先到的一次再读资源以后等它（`pg_stat_activity` 里等锁），放行以后后插入的建立时间在后，第三次回后到的那次的任务；两种都核对两个任务的完整去重键与载荷的版本。
- `test_a_first_retry_that_found_nothing_answers_another_s_job_that_ran_meanwhile` 按 `version` 参数化（F03）：`another made current` 在先到的一次找过以后换当前版本，后到的一次的键是新版本，结果仍是同一个回执、只排一个。
- `test_two_first_retries_at_once_with_no_images_job_answer_one_job` 只改说明：后到的一次现在等的是轮到这份资源，不再是插入。

**复现**（`reports/runtime/t006s10-land/r6-repro.sh 44228901`，串行队列 `11-sl-s10-r6`）：`backend/app/api/resources.py` 取 ADR 提交 `45255fb5` 的（修复以前的代码；本轮没改 `imaging.py`），跑本轮改过的两个用例的 4 个参数：1 个失败，是断言失败（`r6-repro/before.out`）：
- F01：`not committed`（后到的一次排了任务、不提交时先到的一次插入）在第三次重试回的任务上失败，`assert ['ca894471-…'] == ['ffe4500d-…']`：后插入的那个建立时间反而在前，第三次回了它。

修复以前就通过的 3 个：
- `committed` 是第 5 轮的时序，对照。它也核对两个任务的完整去重键与载荷的版本：F02 是用例的缺口，修复以前的代码本来就对，由下面 `R6-F02` 的变异体证明。
- F03 的两个参数：F03 改的是说法与用例，`another made current` 在修复以前也只排一个。

跑完还原，工作树干净。修复以后，三个用例文件（`test_images_retry.py`、`test_images_job.py`、`test_refresh_api.py`）172 个通过（`r6-after/`）。

**检查**（`check-r1.sh 44228901`，`MUT=mutants-t006s10land-r6.py`，2026-12-21T12:43Z–13:42Z，`check-44228901/`）：
- ruff、ruff format、mypy 通过；全部用例 3112 个通过。
- 变异体 50 个都被断言杀死，每个都跑满未变异时的 52 个用例，跑完工作树干净。
- 50 个是第 5 轮的 48 个（1 个按本轮的写法改了匹配的文字：`R2-F01 the credential not looked at after the insert`，它的注释现在也写到轮到资源，去掉的规则不变），加本轮 2 个：
  - 插入以前不轮到资源（`R6-F01`），被 `not committed` 杀死；
  - 载荷用锁之前读到的版本（`R6-F02`），被 `committed` 杀死。

**审核没有核对的。** Codex 按只读限制没有跑用例；F01 的交错是它照 SQL 推出来的，这里的用例用暂停后到的一次的提交复现；`reports/runtime` 在它的读取范围之外；第九片后续修复合并进来以后的组合也没有核对（见跟进项）。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r6-hashes.txt`）：

```
8a8606cf96cbc77491e10b771285a0d03bd91557a3a360d7274c591ef4377b13  review-r6/codex-review-20261221T103331Z-r6.Zf4anv/codex.log
f9512f7c10f5d1e933cbb37d1e1eb4f07b525e9dd91e4bd0f38311ae1acc285d  review-r6/codex-review-20261221T103331Z-r6.Zf4anv/meta.txt
a2385f3ea32b5c984a950865e39593043d99f2f677e97e88e25993c8d6883812  review-r6/codex-review-20261221T103331Z-r6.Zf4anv/prompt.md
3c57cdf4eb6ce3687c2fe67dc5fbcc3a03550318b3d27853a272d1b20983e772  review-r6/codex-review-20261221T103331Z-r6.Zf4anv/review.json
6f8d4f28cec26f1962cfea7a650d39ef2451286ad6d78e86f422d7460f952cc0  review-r6.out
c7ee4379c184b545167fc14cd762cfb174f79c816ddbbdd237dcc7897b45f636  review-r6.sh
700b6174e79faf1fa4f79fe2f452400afd0ea2d83c95caffac3c7c3ca375b9d4  r6-job.sh
042c21824c545ba483ecb0c85c54f5eec7fe709a1411cd2a97c2c7a598a8ebba  r6-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r6-repro.log
2d523306a61a4355651c2188ff8cc9dd709cd30c54f61f0294e5c398e753ac7c  r6-repro/before.out
eabae54426b9f42c985061cf356c0ce8bf0e7a95cf11f75739dafd9a14054c77  r6-repro/before.result
cbf5008348dd00824c960dd3b0477c2060502354b8c1ffb9472d9e4dd1db0366  r6-repro/exits.txt
b9d62ffa0fd257f461fe48ab673e4120d81a95b07bc053aac1455c67a28d4feb  r6-repro/tree.txt
182ff8d906ac063b78a23b559e218d59ec6cb6827641768b8712f0c7ed5c8199  r6-after/after.out
e9fc14a79cf987ddaf0965e0cb8d83be620741631858dd218a96f7625ebbd021  r6-after/after.result
898cfd126cffa68f2822999df25c0d0cd78c8f468603c57d25697991bcea6995  r6-after/exits.txt
46978a12eee24897aa4bd235df6a23da6cd61c688d532682c4b91eff2bf00789  mutants-t006s10land-r6.py
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-44228901.log
0a2cafb51af11a3428a1ba7dc4d42b5d5b3adcd9768149b11781f2273cf5b7b2  check-44228901/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-44228901/format.out
c2eafb85fa9de015094cdbec7c8153b4fea0ca1ab94ea670c9662a8ced9c2155  check-44228901/format.result
f12325635da509541786f970ac6cef4ad49a588fd2df9f5f84c47acbfbddaba1  check-44228901/head.txt
efacd6e264c1c9bca28add87c2e0ba4a55bfa9ca6bcaffa59bf0f55c800f5e58  check-44228901/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-44228901/mutants.out
3ec402096a3163a68432f4e10f8381993a476a3942c2cae4c357772ca6270903  check-44228901/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-44228901/mypy.out
91dc2acbc9cc384125628d27a579b4e0063bef2598339c79635420769a3c9983  check-44228901/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-44228901/ruff.out
71a6e60295579ae42b42ad0fab888f40f57b0004cc421678193b866625f2de6d  check-44228901/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-44228901/status-after.txt
2c8c774e8d4f94997272b91075aa93719d23b8fcc93d572a17bcf69c62339b35  check-44228901/tests.out
a5c82c3608b7cbdf873b441fc15a68be9d9ff9b17adb64db4592347ce9e9b5f1  check-44228901/tests.result
a6156714ff5f5e9e4c7f01ae55dd1a87c536c63a5b36fc209678864e14c25199  ../queue-s9/11-sl-s10-r6.sh.done
d16f2bf02f95024711fc3b70a336fce97157af58822d57f18017547f582a595e  ../queue-s9/11-sl-s10-r6.log
```

## 移植分支的审核：第 7 轮（2026-12-21）

`reports/runtime/t006s10-land/review-r7.sh ab0a31bd`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r7/`（工作树里的 `codex-review-20261221T134350Z-r7.aNNJMI/` 原样复制）。结论 changes_requested：0 高 2 中 2 低。高、中合计 2，前六轮依次是 5、3、3、2、3、2。停审规则要求连续两轮不减少（第 7 轮 ≥ 第 6 轮 ≥ 第 5 轮），这里 2 ≥ 2 ≥ 3 不成立，所以继续。第 8 轮是上限，审完做收口复核。另有 2 条跟进。四条都成立，各自先对照代码核实过：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 中 | 三个会话交错时仍可能重复排队。没有图片任务时，首次重试 A 找过以后暂停；当前版本换了，B 读到新版本，排出任务 J、提交，J 运行完，图片仍取不到。A 接着排出自己的任务 K（接在 none 后面），做完 `LATER`，没提交。这时第三次重试 C 只看得到 J，锁住以后没找到接在 J 后面的任务，等着轮到。K 提交以后，C 只按自己的完整键（新版本、接在 J 后面）查重，又排出 L。结果 K 与 L 同时进行，取同样的图片；L 是以后的重试，不在 ADR-071 给两次首次重试的那个例外里 | 轮到以后先再确认一次会话仍然有效，再查这份资源有没有进行中、接在别的任务后面的图片任务（`resources.AFTER_ANOTHER`：键的最后一段与这次的不同，没有键的也算）。有就回 409，与锁之前读到有任务进行中一样。接在同一个任务后面的照排，那是另一次首次重试的（ADR-071 的代价）。ADR-071 第 2 条、代价与验收照此改 |
| F02 | 中 | 第 6 轮 `not committed` 的用例证明不了“插入以前先轮到”。它只看数据库里有没有等锁的连接，循环还允许先到的一次直接结束。把 `TURN` 挪到插入以后、`LATER` 以前，两个键不同的任务照样先插入、再等着轮到，任务的先后、回执、键与载荷的断言都照样通过 | 用例在两个会话里记下各自的后端进程号，等到先到的一次在 `pg_locks` 里有一把没拿到的咨询锁，再核对两件事：持有这把锁的是后到的那次；后到的那次还没在 `jobs` 上取 `RowExclusiveLock`，也就是还没写任务的行。断言是 `(waited_for, wrote) == (后到的那次, False)`。变异体 `R7-F02` |
| F03 | 低 | 说法过时。ADR-071 的代价仍说两次首次重试“只在插入同一个键时相互等待”，可 `TURN` 让键不同的插入也一个接一个。ADR 第 2 条与 `resources.py`（插入下面的注释）仍说没有图片任务可锁时两次不互等。模块说明说“两次都没找到、读到不同版本就各排一个”，漏了第 6 轮 F03：再读时已经没有图片要取，就只排一个 | 下面三处按现在的代码改了说法：<br>· ADR-071 第 2 条与代价写明，找与再读时不互等，到插入以前才轮流；<br>· 键在插入那一刻被占了，是另一次重试在这次轮到以前已经提交，或不取轮到的结构任务结束时排的；<br>· 模块说明写明，各排一个还要后读的那次再读时仍有图片要取；`_images` 的说明与插入前后的注释也照改 |
| F04 | 低 | 第 6 轮记录又把推演写成了实际失败的断言。记录说 F01 在第三次重试回的任务上失败。实际上 `44228901` 的用例第 1107 行先比较按建立时间排的两个任务，第 1108 行才比较第三次的回执；按记录说的先后，1107 行就失败了，引用的列表形式也对得上 | 见下面的更正 |

**第 6 轮记录的更正**（F04）：第 6 轮“复现”里 F01 那一条应为：`not committed` 在任务先后的断言上失败（第 1107 行，`assert [str(row[0]) for row in jobs_of(saver)] == [two…, one…]`），第 0 项 `'ca894471-…' != 'ffe4500d-…'`：后插入的那个建立时间反而在前。第三次重试已经发出，但核对它回执的断言没有走到。另外，第 6 轮记录说“第 7 轮高、中合计不少于 2 就停审”也不对。停审规则要第 7 轮 ≥ 第 6 轮 ≥ 第 5 轮，第 5 轮是 3，第 7 轮的 2 不满足（见上）。

**跟进项**（与前三轮同一件事，Codex 原话照录在 review.json）：
- 基线的图片写回（`imaging._kept`）先锁资源再锁任务，撤销先锁任务再锁资源。第九片移植分支已改了这个顺序，本分支移到它上面以后重新核对。
- 数据库时钟回拨时，`CLAIM`、`SUCCEED` 等状态转换可能把更新时间写到 `LATER` 调过的建立时间以前。已列在第 6 轮跟进项，留给 ADR-070。

**修复的提交**：
- `2942189b`：ADR-071 第 2 条、代价与验收；docs/29“审核第 7 轮补”；MANIFEST。
- `912a516e`：`backend/app/api/resources.py`、`tests/security/test_images_retry.py`。
- `bbd1ab98`（变异检查以后，只改用例）：`tests/security/test_images_retry.py`，见下面的检查。

**新用例与改写的用例**（`tests/security/test_images_retry.py`）：
- 新增 `test_a_retry_after_an_ended_job_answers_409_for_a_late_first_retry_s_job_committed_as_it_waited_its_turn`，按 `ended` 参数化（F01）。时序：
  - 先到的一次（A）找过以后暂停；
  - 换当前版本，后到的一次（B）排出任务、提交，任务运行完；
  - A 接着排出自己的任务，做完 `LATER` 后暂停、不提交；
  - 第三次重试在别的线程里发出，用例等到它在 `pg_locks` 里等一把咨询锁（等的不是 A 的连接）；
  - `ended = "user"` 时这时结束会话，然后放行 A。

  核对：
  - 第三次回 409 `invalid_state`；会话已结束的回 401 `unauthenticated`，因为轮到以后先确认会话；
  - A、B 都是 202；
  - 只有两个任务：B 的已成功，A 的排队中。
- 改写 `test_two_first_retries_past_their_finds_queue_two_and_one_that_read_before_both_answers_the_earliest`（F02）：`not committed` 等到先到的一次在 `pg_locks` 里等着轮到，再核对持有这把锁的是后到的那次，并且那次还没写任务的行。用例说明补了一句第 7 轮 F02。

**复现**（`reports/runtime/t006s10-land/r7-repro.sh 912a516e`，队列任务 11-sp）：
- 做法：把 `backend/app/api/resources.py` 换回修复以前（`2942189b` 的，`imaging.py` 本轮没改），跑新用例与改写的用例（`-k "past_their_finds or answers_409_for_a_late_first_retry"`，4 个），跑完复原，树干净（`r7-repro.log`）。
- 结果：1 个失败、3 个通过（`r7-repro/before.out`）。
  - F01 的 `[no]` 在断言上失败：`assert (202, '') == (409, 'invalid_state')`，第三次重试又排了一个任务。
  - F01 的 `[user]` 通过：修复以前轮到以后也确认会话，同样回 401。
  - F02 改写的两个参数通过：F02 是用例的缺口，代码没错，由下面的对照证明。
- 修复以后，跑改过的用例所在的三个文件（图片重试、图片任务、refreshResource），174 个都通过（`r7-after/after.out`）。

**对照**（`r7-contrast.sh 912a516e`，队列任务 11-sp）：用第 7 轮以前的用例（`ab0a31bd` 的）跑本轮 5 个变异体，逐个施加、跑完复原，树干净（`r7-contrast/contrast.out`）。
- 4 个都通过，一个也没抓到：
  - 轮到以后不查（R7-F01）；
  - 查放到轮到以前（R7-F01）；
  - 轮到以后不确认会话（R7-F01）；
  - 轮到放在插入以后、`LATER` 以前（R7-F02）。
- “接在同一个任务后面的也算”（R7-F01）被旧用例抓到：两次首次重试同时来、两次都找过以后各排一个的用例共 5 个参数，在回执的断言上失败（回 409，应为 202）。这一个管的是不该回 409 的情形，旧用例本来就管着。
- 用本轮的用例，5 个都被抓到（见下面的检查）。

**检查**（`check-r1.sh`，`MUT=mutants-t006s10land-r7.py`，在 `912a516e` 上，队列任务 11-sp，`check-912a516e/`）：
- ruff、格式、mypy 通过；全部用例 3114 个通过（9 分 22 秒）。
- 变异体 55 个：第 6 轮的 50 个，其中一个（会话在插入以后的确认）只随注释改了匹配的文字；加本轮 5 个。53 个被断言抓到，本轮 5 个都在内。2 个没抓到，跑完树干净：
  - “S10 not waiting”：锁之前与锁以后都不把等着再试的任务算作进行中。原先抓它的用例只核对 409；本轮的 `AFTER_ANOTHER` 轮到以后也把等着再试的任务算作进行中，同样回 409。
    - 它是用例的缺口。最新的图片任务等着再试、行被别的事务锁着（工作进程领取它、管理员操作它时），修复以后的代码锁之前就读到它在进行，立刻回 409。变异体却等它的行；行放开时它已经结束的，又排一个任务（用例里锁着行的事务把它改成成功再提交）。
    - 原先只有“正在运行”时核对不等它的行。`bbd1ab98` 把这个用例改名为 `test_a_retry_while_the_latest_images_job_is_under_way_is_409_and_does_not_wait_for_its_row`，按排着、正在运行、等着再试参数化。
  - “R1-F02 none under way after the locks”：锁以后的 `FOUND` 只按键的最后一段找，不找进行中的任务。
    - 本轮的 `AFTER_ANOTHER` 轮到以后查同一类任务（进行中、不接在这次读到的最新任务后面），回同样的 409。
    - 锁着的任务到这次提交都不会结束。所以由锁着的任务引出的情形，变异体只是多读一次资源、多取一次轮到，再回同样的 409，什么也不写；原先抓它的用例（管理员在重试等锁期间重试了较早的任务）就是这样。
    - 能区分两者的，只有两种先后：持有轮到的另一次重试让这次多等它提交；或者一个锁以后才提交、没被这次锁着的任务，在两次查之间结束。推演没有找到用户能走到、回答因此不同的先后，但也不能排除。
    - 没有加用例，照实记为存活，不算抓到。
- 存活复查（`check-survivor-r7.sh bbd1ab98`，只改用例；队列任务 11-ss，`check-bbd1ab98/`）：2026-12-21 18:56Z–19:00Z。
  - ruff、格式、mypy 通过；图片重试与 refreshResource 的用例 128 个通过。
  - 两个存活的变异体各跑完未变异时的 56 个用例，树干净：
    - “S10 not waiting”被断言杀死：改名后的用例 `[retry_wait]` 参数，`assert (True, (202, '')) == (False, (409, 'invalid_state'))`，即等了行、又排了一个任务；
    - “R1-F02 none under way after the locks”仍然存活，照上面说的记录，不算抓到。

**审核没有核对的。**
- Codex 按只读限制没有跑用例。F01 的三方交错是它照 SQL 推出来的，这里的用例用暂停与 `pg_locks` 复现。
- `reports/runtime` 在它的读取范围之外。
- 第九片后续修复合并进来以后的组合没有核对（见跟进项）。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r7-hashes.txt`）：

```
e6d596983d26857acfe45ee0e6e9714d168900ab1ed0eec6d7238bc5e53f8a0a  review-r7/codex-review-20261221T134350Z-r7.aNNJMI/codex.log
f35ef01c01dba5b9a10bade3239dea7ceec91a58861a45db21ec54f23ab9c9bc  review-r7/codex-review-20261221T134350Z-r7.aNNJMI/meta.txt
3495164ad740eacfdd1be68a10cad9fa5b7ce5fab90ec6c7e81df0c6b33716b8  review-r7/codex-review-20261221T134350Z-r7.aNNJMI/prompt.md
24e4303b506e9cb8f330f09a5aee303205ce47c67cc1f9acdfad0723b2278672  review-r7/codex-review-20261221T134350Z-r7.aNNJMI/review.json
d9e3a441dace5e27979a1dd0503de89c914d6f7ece6b715923ffe0da87e8472b  review-r7.out
b567fd92e2dbfc2591a9ac26b92c086ab14118651956089307686316110eeeeb  review-r7.sh
f6d5fcb8272c0dbbb6167b09ac7555ddb275ed16656ed282be928dc8a0a1462e  r7-job.sh
fbc59bb8f3c19237152b72c8a27aade5545a9309f486f28f6a771d7581b1a9e9  r7-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r7-repro.log
ea5ae6217d99d874dd398bfcd7663e85dcc54f6ef316d4f5719719fe0e32ab01  r7-repro/before.out
41c97bd71323aea0ac59d9b034231c358ec6b2b60556f3ee9152f91472e73768  r7-repro/before.result
642864b27e401eb1d3afcfe91213be7fdddb31c2e09687c6c860302d374ea20d  r7-repro/exits.txt
73a47e861f4b33d2098d0e0ef5a717279d5ed1f5806f0b6f7194dbb92591cb71  r7-repro/tree.txt
a9a0fc62c4b93468f3e5d5fbd2a631c41aadce986977bc934aeae3291c9cacea  r7-after/after.out
acd89328499d6149b3eac534dc1eadb0c7f4ad0754eba30656a9ffc7310504cd  r7-after/after.result
e3ca04d5f1d7b52d7f1c664f0465b857278679da359bbc65320ababcce96e933  r7-after/exits.txt
e79b5ba22cc55b6054b255ca31464af0f77d874e2926343b4af50aa6e2bb46ba  r7-contrast.sh
9a311387fe3215c44e7be79b127fb325dd73862456bfcd280c518f4810e5fc43  r7-contrast/contrast.out
fa60b6905fa14e769d8f7e6bc3a6b4f43ac9be5a1fd60c507354a3b637cc69ba  mutants-t006s10land-r7.py
63cd2455d814dd012ec8c73510d0634ca3a7919a6f115b1021f5cf1e6905fe40  mutants-t006s10land-r7s.py
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-912a516e.log
d0eaa0720b24c0b2d5fccad8a2d4e092b5f037d5cc34f533f959db543ada2db0  check-912a516e/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-912a516e/format.out
1dd6787b7de402b4dd41c8914d1deabcb8718035e5e33a116eddccdad99b0468  check-912a516e/format.result
bb4b3fab7d6023fcf9c19a10abaf2d5ffc7b342f924143a09395d2aa80a98533  check-912a516e/head.txt
0692fbc2b50a633f1353f2ae7f11e4877da1f4901ec1e568868575e533d4872a  check-912a516e/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-912a516e/mutants.out
89e063e0cab4c315968ca31258ca821be47792ec3672ae30c18e9161417278c0  check-912a516e/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-912a516e/mypy.out
c1e688353b84241932777da6874833673f2d71f5aeadcbcd4e8ed243b475bb91  check-912a516e/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-912a516e/ruff.out
fe215e7dea4e5888bb79a7927d95047bb8adadafee9fefde55dbe7d5fdeb9929  check-912a516e/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-912a516e/status-after.txt
bc6dfc72baf87dc961c926fd29d36d842feb8f7d7674517916d54ea2aed7528e  check-912a516e/tests.out
a6403fd6966db3365a817bd85ab7a5c839169e31a7ad79227479a7b4d0be0a31  check-912a516e/tests.result
764794ac992a7a6ed6c6700bb1e4543cfce216a72d7dc78c449b4dd0f10d559a  check-survivor-r7.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-bbd1ab98.log
e30a70e60d841124e2b2af1b6e15f791a271a6015931fe24f9aa339d82f0ad66  check-bbd1ab98/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-bbd1ab98/format.out
0a063cbbcd836a4037aa7727c47b97af25b6df111018f319eab10834616dbcbd  check-bbd1ab98/format.result
7cbe43247d7f5efcc29c572ea4ee280bf2ec4f93c0f4ecc7d23e5b4a9f94428f  check-bbd1ab98/head.txt
b0b112d1575a0a654ce7999bbd157879cc7db84c64096463ab80f882f19eeef5  check-bbd1ab98/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-bbd1ab98/mutants.out
755f3d7a08435831a2c262f679091eb9190afeac3a3d32b2db7667ea51ea0be5  check-bbd1ab98/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-bbd1ab98/mypy.out
9bc58e02622d8761ede8f579366f64832338e0fe836c5a7081ad2e07b4ed2ada  check-bbd1ab98/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-bbd1ab98/ruff.out
2faca91192113cd66dec74aeb338ca5a1773878f31d2c1605d17febff11eb1d1  check-bbd1ab98/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-bbd1ab98/status-after.txt
3e93307bd2eb0910750bb1137ac6294cbdaa1f0ac6102c748902fd0c90280428  check-bbd1ab98/tests.out
ea2a55fcefd6f486245aaba72fd9bada7342b6df62d092fe4d09837796696a47  check-bbd1ab98/tests.result
dd00c739965786ce620668b0b8120d69015a9c3d3b1d37ccd431ac8d14ca1178  ../queue-s9/11-sp-s10-r7.sh.done
bac98cdfc7846276a15f2b638b20885a5e4d55ee36485388f184ada8c35085b6  ../queue-s9/11-sp-s10-r7.log
2caebe1cf091dd24ab1b43d3d1edbf390f61278d924ba535633d225a1a73c866  ../queue-s9/11-ss-s10-r7s.sh.done
16fb71566faca419a69dedf3b13980ec352fc79e2befe9fa2da9725fd2f2091a  ../queue-s9/11-ss-s10-r7s.log
```

## 移植分支的审核：第 8 轮（2026-12-21，上限）

`reports/runtime/t006s10-land/review-r8.sh 8a6db1ca`，基线 `5e969ac0`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-land/review-r8/`（工作树里的 `codex-review-20261221T190110Z-r8.PLW7o3/` 原样复制）。结论 changes_requested：0 高 3 中 2 低。高、中合计 3，前七轮依次是 5、3、3、2、3、2、2。本轮是上限：修完以后只对修复的差异做一次收口复核（基线 `8a6db1ca`），不通过就记 BLOCKED。另有 2 条跟进，与第 7 轮的相同。五条都成立，各自先对照代码核实过：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 中 | 轮到以后的查会抢在键相同的已有任务之前回 409。没有图片任务时，首次重试 A 找过以后暂停；B 读到同一个版本（同一个键），排出 J、提交，J 运行完，图片仍取不到；C 把 J 读作最新的，接在它后面排出 K、提交。A 轮到以后，`AFTER_ANOTHER` 先看到进行中、接在别的任务后面的 K，回 409；可 J 占着 A 的整个键，照 ADR-071 第 2 条应回 J。第 7 轮以前的代码经 `enqueue_unless_taken` 与 `KEYED` 回 J | 轮到并确认会话以后，先按整个键找任务（`resources.KEYED`），有就回它；没有，才查 `AFTER_ANOTHER`。新用例 `test_a_first_retry_answers_the_job_with_its_key_once_it_has_its_turn_though_one_after_that_job_is_under_way`：照上面的先后，A 回 202，回执与 B 的相同，只有 J（已成功）与 K（排队中）两个任务，K 的键接在 J 后面。ADR-071 第 2 条、代价与验收照此改 |
| F02 | 中 | 第 7 轮 F01 的用例等第三次重试时，只排除 A 的进程号，数据库里任何别的连接在等任何咨询锁都能让循环退出；循环也允许第三次直接结束，没有断言它真的等过 | 用例在第三次的 `FOUND` 记下它的后端进程号，循环等到 `turn_held_by(第三次)` 有值；第三次在这以前结束、或 10 秒没等上，都让用例失败；最后断言它等的轮到由 A 持有 |
| F03 | 中 | 锁以后查进行中任务的存活变异体（“R1-F02 none under way after the locks”）有能区分的先后：第三次 C 在 A 的任务 K 提交以前锁完，只锁到运行完的 J；A 在 C 的 `FOUND` 以前提交 K；K 在 C 的 `FOUND` 以后、`AFTER_ANOTHER` 以前运行完，图片仍取不到。原来的代码由 `FOUND` 看到 K 进行中，回 409；变异体漏掉 K，轮到以后 K 已运行完，接在 J 后面又排一个 | 新用例 `test_a_retry_answers_409_for_a_first_retry_s_job_committed_after_its_locks_though_it_ended_before_its_turn`：用监听器让 C 停在 `LOCK_IMAGES` 以后与 `FOUND` 以后，两次停之间提交 K，第二次停时跑完 K；断言 C 回 409，任务只有 J、K 两个，都已成功 |
| F04 | 低 | 第 7 轮记录把还没写任务的那次写反了：F02 那一行与“改写的用例”一段说后到的那次还没在 `jobs` 上取 `RowExclusiveLock`。用例查的是 `pids["first"]`：后到的一次已插入、做完 `LATER`、持有轮到；还没写任务的是正在等的先到的一次 | 见下面的更正 |
| F05 | 低 | ADR-071 的代价说有图片任务时重试本来就为任务的行一先一后，轮到时不再等。第 7 轮 F01 的验收就是反例：第三次锁住了运行完的 J，仍要等没锁到图片任务行的首次重试放开轮到 | 代价改为：两次都锁到了同一个图片任务的行时轮到不再等；一次没锁到那一行时，另一次仍可能等它的轮到 |

**第 7 轮记录的更正**：
- F04：第 7 轮问题表 F02 一行与“改写的用例”一段里“后到的那次还没在 `jobs` 上取 `RowExclusiveLock`”“那次还没写任务的行”，应为：持有轮到的是后到的那次（已插入、做完 `LATER`）；正在等的先到的那次还没在 `jobs` 上取 `RowExclusiveLock`，即还没写任务的行。断言 `(waited_for, wrote) == (后到的那次, False)` 里的 `wrote` 是先到的那次的。
- F03：第 7 轮记“R1-F02 none under way after the locks”存活时说“推演没有找到用户能走到、回答因此不同的先后”。Codex 本轮给出了这样的先后（上表 F03），本轮的用例照它复现。

两处原文保持原样，以这里为准。

**跟进项**（与第 7 轮相同，Codex 原话照录在 review.json）：
- 基线的图片写回（`imaging._kept`）先锁资源再锁任务，撤销先锁任务再锁资源。第九片移植分支已改了这个顺序，本分支移到它上面以后重新核对。F03 的用例要在 C 持锁时跑完 K：第九片定稿（`7180f025`）的写回取存入的行用 `FOR SHARE`、结构任务的行用 `FOR KEY SHARE`，与 C 持有的 `FOR KEY SHARE`、`FOR SHARE` 都相容，移过去以后照样走得到。
- 数据库时钟回拨时，状态转换可能把更新时间写到 `LATER` 调过的建立时间以前。留给 ADR-070。

**修复的提交**：
- `10e5e779`：ADR-071 第 2 条（F01）、代价（F01、F05）与验收（F01 到 F03）；docs/29“审核第 8 轮补”；MANIFEST。
- `e0d72c0b`：`backend/app/api/resources.py`（轮到以后先 `KEYED`；`KEYED`、`AFTER_ANOTHER` 的注释与 `_images` 的说明）、`tests/security/test_images_retry.py`（F01、F03 两个新用例；F02 改写第 7 轮 F01 的用例）。
- `d6ba5dcf`、`da0f7179`：检查以后补的用例与注释，以及这个用例改用浏览器的客户端（见“存活的变异体与补的用例”）。

**复现**（`reports/runtime/t006s10-land/r8-repro.sh e0d72c0b`，队列任务 11-sv）：
- 做法：把 `backend/app/api/resources.py` 换回修复以前（`10e5e779` 的，即 `8a6db1ca` 的；`imaging.py` 本轮没改），跑新用例与改写的用例（`-k "answers_409_for_a_late_first_retry or answers_the_job_with_its_key or committed_after_its_locks"`，4 个），跑完复原，树干净（`r8-repro.log`）。
- 选中的 4 个：F01 的新用例 1 个，改写的第 7 轮 F01 用例 2 个（参数 `no`、`user`），F03 的新用例 1 个。
- 结果：1 个失败、3 个通过（`r8-repro/before.out`）。失败的是 F01 的新用例，断言失败：`assert [409, 202, 202] == [202, 202, 202]`（A 回 409）。
- 另外 3 个在修复以前也通过：F02 加强的是用例本身；F03 的用例管的是第 7 轮存活的变异体，修复以前的代码本来就对（见下面的对照）。

**修复以后**（`r8-after/`）：`test_images_retry.py`、`test_images_job.py`、`test_refresh_api.py` 共 178 个用例通过。

**对照**（`r8-contrast.sh e0d72c0b`，同一个队列任务）：用第 8 轮以前的用例（`8a6db1ca` 的）跑本轮 3 个变异体与第 7 轮存活的“R1-F02 none under way after the locks”，逐个施加、跑完复原，树干净（`r8-contrast/contrast.out`）。
- “轮到以后不按键找”“按键找放到 `AFTER_ANOTHER` 以后”：在旧用例上全部通过（56 个）；检查里都被 F01 的新用例以断言杀死。是新用例补上的缺口。
- “按键找换成按最后一段找”：在旧用例上就有 4 个以断言失败，旧用例已经管住它，它守的是本轮的写法。这 4 个是 `test_two_first_retries_past_their_finds_queue_two_and_one_that_read_before_both_answers_the_earliest` 与 `test_a_retry_after_an_ended_job_answers_409_for_a_late_first_retry_s_job_committed_as_it_waited_its_turn`，各两个参数。
- “R1-F02 none under way after the locks”：在旧用例上通过（56 个）；检查里被 F03 的新用例以断言杀死（`assert (202, '') == (409, 'invalid_state')`）。

**变异**（`reports/runtime/t006s10-land/mutants-t006s10land-r8.py`，58 个）：
- 第 7 轮的 55 个：53 个照原样；“查放到轮到以前”“轮到放在插入以后”两个改写成本轮代码的样子（`KEYED` 一段夹在轮到的会话确认与 `AFTER_ANOTHER` 之间，两个都把它留在轮到以后），去掉的规则不变。
- 加本轮 3 个（F01）：轮到以后不按键找；按键找放到 `AFTER_ANOTHER` 以后；按键找换成按最后一段找（回接在同一个任务后面、版本不同的任务）。
- 不在这里的：按键找放到轮到以前。轮到期间提交的同键任务在插入时被占（`enqueue_unless_taken`），插入以后的 `KEYED` 照样回它，回执相同。

**检查**（`check-r1.sh`，`MUT=mutants-t006s10land-r8.py`，在 `e0d72c0b` 上，队列任务 11-sv，`check-e0d72c0b/`，2026-12-21T20:32Z–21:46Z）：
- ruff、ruff format、mypy 通过；全部用例 3118 个通过。
- 变异体 58 个：57 个被断言杀死，每个都跑了全部 58 个用例，跑完工作树干净。
- 1 个存活：“port the key's job not answered”（插入发现键已被占时不按键找任务，回执里的任务号为空）。见下一段。

**存活的变异体与补的用例。**
- **为什么现在存活。** 第 7 轮以前杀死它的是两个首次重试同时到的用例（`test_two_first_retries_at_once_with_no_images_job_answer_one_job`）：后一次等前一次放开轮到，插入时键已被占，靠这条分支回前一次的任务。本轮 F01 把按键找放到轮到以后，后一次在 `KEYED` 就回答了，走不到插入。
- **还有谁会走到。** 这条分支只剩不拿轮到、持有同一个键的事务。第 2 轮 F01 的用例就用这样的事务，让插入等它。在产品里，另一种同键的写入是结构任务结束时排的图片任务（`imaging.queue`，不拿轮到）。它在任务的行锁下写，而重试持有 `LOCK_STRUCTURES`；推演认为产品里走不到这条分支。分支留作 `enqueue_unless_taken` 回 None 时的处理，不是等价变异体，所以补用例管住它。
- **补的用例**：`test_a_first_retry_whose_insert_waited_for_a_transaction_with_its_key_answers_that_job_once_it_commits`，照第 2 轮 F01 的做法。另一个连接插入同键的任务、不提交，重试的插入等它；它提交以后，重试回 202，回执是那个任务，只有这一个任务。
- **提交**：`d6ba5dcf`，只加这个用例，并把分支的注释改为说明现在是谁占的键。

复验：
- **第一次**（队列任务 11-sx，`r8s-job.sh d6ba5dcf`，`r8s/`）：重试的用例 59 个通过。变异体让新用例失败，但失败的是服务端的 `pydantic_core.ValidationError`，没有到断言，判为 INCONCLUSIVE，不算杀死。原因是用例用使用者自己的客户端发请求，服务端的异常直接抛进用例。
- **改正**：`da0f7179` 让这个用例像别的核对重试回答的用例一样用浏览器的客户端（`as_a_browser`，服务端出错时是它的 500）。
- **第二次**（队列任务 11-sy，`r8s2-job.sh da0f7179`，`r8s2/`）：2026-12-21T22:52Z–22:55Z。重试的用例 59 个通过；这个变异体被新用例以断言杀死（`assert (500, 'internal_error') == (202, '')`），跑完工作树是干净的。第 8 轮的 58 个变异体由此全部以断言杀死。`d6ba5dcf`、`da0f7179` 只加了这个用例、改了一行注释，没有改代码，全部用例与别的变异体没有重跑；它们在移到第九片定稿以后的完整检查里再跑。

**审核没有核对的。**
- Codex 按只读限制没有跑用例与 PostgreSQL。F01、F03 的交错是它照 SQL 推出来的，这里的用例用暂停与 `pg_locks` 复现。
- `reports/runtime` 在它的读取范围之外。
- 第九片后续修复合并进来以后的组合没有核对（见跟进项）。

原始结果的 SHA-256（`reports/runtime/t006s10-land/r8-hashes.txt`）：

```
26d403ea74c28135e0b248c5f1dd86a8e7f3c375fb16d4657381e4b6c865d815  review-r8/codex-review-20261221T190110Z-r8.PLW7o3/codex.log
af09228a46d0cbe67eb8e8e7b5cb524b229a3ea59c04aa772b546681bc630f98  review-r8/codex-review-20261221T190110Z-r8.PLW7o3/meta.txt
8bab080a64c304fcba3964b38ab4ad328a9ef950048c4aa5a2f8b736c93b6377  review-r8/codex-review-20261221T190110Z-r8.PLW7o3/prompt.md
058e00a20569f8292ad98f9baa884132f10d8adf951670f0bd4a5634538af89e  review-r8/codex-review-20261221T190110Z-r8.PLW7o3/review.json
607f65298fca8d8c90653a4124302033d30cf3d1fd1d295c24ca3567d7dfdd01  review-r8.sh
35c8a6a40ecc1d3c2699553b0a342e5ef45cdb3f30e16ab14e952f46d4a97651  review-r8.out
e0167a8dd9773bbae17aa4a9930c1c96177797ecd3aeaeb1895818d6f9c11830  mutants-t006s10land-r8.py
6b6e131e965b1addcb7dcaf38fe02ff7b861c3b09b2fcc8bb8be9b33135ec7b3  r8-job.sh
d4b2b07927ad9542829653dc7dceeb962bacf0999b30a420e72466ec8603703e  r8-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r8-repro.log
20b7482155852eb034e1fd321b6d486f613e5b8a4dbdd066faa61c626d326fbf  r8-repro/before.out
bb70914312641bff66995ba8d985d5cc160576b650cc9dbe4fdf4085ff117edc  r8-repro/before.result
c89f1f4b540dff584acfed0b926003dd927d3c885809745309eb382a862d550e  r8-repro/exits.txt
af9852e3a2b8234bd35674e1416f54ca10c2103893195559618280ccfd3acc5b  r8-repro/tree.txt
ef1a5206c6dd40f4628f56c5899c23db18354b762aadc7bbd35157603b70e578  r8-after/after.out
be6234d44f1d0f2eb8bea67598c418f5a0219c2e40b46d08f05f67b52345c032  r8-after/after.result
d06ebf17f6a10eca46e4ac3723e8f93852833406657d8478d9af61abd590bab8  r8-after/exits.txt
8fa55e307de482d8cf888608353bd71094cfabac6b950c9d0041cab877132ec4  r8-contrast.sh
7fa07e4b36f3d6d991644512c0825bf8379f0384eb75f685d3fc5e17c7179d76  r8-contrast/contrast.out
179b6abdb9182e50280c79e15b9734e6bff5b04d253a85e14fa26ca7b1414f8f  check-r1.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e0d72c0b.log
06ccc23c248d90697943f7f17a9e0d4ba75a2b3dded66a4d613029c9d3b11811  check-e0d72c0b/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-e0d72c0b/format.out
dc18e8d653c370bf13aea2e9a6c68c8dd2a8dd1ca689299f1a9e82c985b52561  check-e0d72c0b/format.result
10abce5b01806ff4bc05b574e0ca10c8b5f9dbc4259464ce5c88c5e8da4e11ac  check-e0d72c0b/head.txt
eaef3968b362ce55f4b7856e72c87c7d282ca255d7e4a32d09aebab4d908dd49  check-e0d72c0b/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e0d72c0b/mutants.out
1ce5313f4dc87b84b08fb86d6e71cbabc7c76cad30df97790e75370e3828bb6a  check-e0d72c0b/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-e0d72c0b/mypy.out
5596cdab5b64aca34887ecf1ffc6cafafdcc42346767f5ff53fd1d2b1ee5388e  check-e0d72c0b/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-e0d72c0b/ruff.out
58510a0241ea874ab65ad4c85cd989fd970e16ab12c7e775541496a4021ed325  check-e0d72c0b/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e0d72c0b/status-after.txt
87692653fb43bb7821e3f103e65c8e945e920ce1a635612bf8649d4716a0b554  check-e0d72c0b/tests.out
94a767b0224abb53ad827b221e47264bff1b9eede47f16456382e3ee7a8cd994  check-e0d72c0b/tests.result
b2b4ef62d08708b97e994c9b900f1e4e086014faf60bc34c3fb29e5dc605e380  mutants-t006s10land-r8s.py
c02118f8e02787ac0ecf6382be30a19aeb93aedfcb184ca0139406f4d883052a  r8s-job.sh
1234a700fa490a5fd13091c135c4d05f6fc4c81b20c7050afa2494975c0d11f3  r8s/after.out
35cdf6d38cf4d8ae828be9c1a897fc1d920e140d3f46eee8da047183a459923d  r8s/after.result
58eee664e2bd7fc10f52c3b8f53188c907d50c0d76f0a0316811cc4dad714d86  r8s/exits.txt
15c1ca2b1b7e34399c9a76e9ebd8db26f2c1df49b52982ad244809ac7567ce01  r8s/head.txt
580e448591ef3e2c6366ca1397b2ec25d234dd7f2b320c8f00797de466d755c1  r8s/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r8s/mutants.out
fdb69aa50a460e08ff09812a97ef3fb46029e67aeb94a73d849a6dae591b5c20  r8s/mutants.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r8s/status-after.txt
d10f22195355d3cc017caecaceea367e2aacab8a9bd2615f647b9b483b1671cc  r8s2-job.sh
cf78da5c3497fcee86c0656871f14d12be4efa1dcf8ed27fc879c89f53903998  r8s2/after.out
bc2cc0ce6845a589eb4f3eeefbdfc16553b16d428b461f423b622db111db5a0e  r8s2/after.result
a2dc5ba21cceb2fce922c1b7a33db2377fce9fa5e9e1ae2dc4f05acea9857fa5  r8s2/exits.txt
76c73e72759269af3da3d4a196a7b5b57af9927cc97299fa3fd886c176e3b856  r8s2/head.txt
d9478175ca78e31033047b3186f31d41c50ebd68d8102cbc58a452c168c54222  r8s2/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r8s2/mutants.out
5a3e2580109db3afa924abeebfbffd3175edcd2d2243ef154d5ed88646b7ee8f  r8s2/mutants.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r8s2/status-after.txt
a097e2033323f2ab1a5d48ba96ceb77a67aa62dd6af598432877cfae73275a1e  ../queue-s9/11-sv-s10-r8.sh.done
3605db7fd226f9d7674b592aa41f7b202a3bdd0e4e51b05a0dad1b75b4a421f2  ../queue-s9/11-sv-s10-r8.log
b55926b46843e22f84bd1f4995415e969d900e84c72a87d74995ec7c64a9c553  ../queue-s9/11-sx-s10-r8s.sh.done
e857f7fa5ac4bc6204f9ff7d394b391e3fceb243111de5316ef1fd47d5a1a0e2  ../queue-s9/11-sx-s10-r8s.log
2f0867176d852ebe2eafac9c680bcf5cd227ccb398f257c4cb0500c095aaffb3  ../queue-s9/11-sy-s10-r8s2.sh.done
93b31d608bc04fbe87308d81872b7718dfd91534bc14ab6bc19dc417e312ae9f  ../queue-s9/11-sy-s10-r8s2.log
```

## 移植分支的收口复核（2026-12-21）：不通过，BLOCKED

`reports/runtime/t006s10-land/review-closing.sh ff406ef5`：
- 只审第 8 轮的修复差异 `8a6db1ca..ff406ef5`（`10e5e779`、`e0d72c0b`、`d6ba5dcf`、`da0f7179` 与第 8 轮记录）；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s10-land/review-closing/`，从工作树里的 `codex-review-20261221T225743Z-rclosing.UKJiIb/` 原样复制。

结论 changes_requested：0 高 1 中 1 低，2 条跟进。按审核规则第 6 条，收口复核仍有中级问题：不合并，第十片的移植记为 BLOCKED（`.ai/state.json` 的 blockers）。生产代码的修复顺序 Codex 认为正确；两条都成立，都对照代码核实过：

| 编号 | 级别 | 问题 | 核实 |
|---|---|---|---|
| C-F01 | 中 | 第 8 轮 F01 的新用例守不住“轮到以后才按整个键找”。用例让 A 停在 `FOUND` 以后，等 B 的同键任务 J 运行完、C 接在 J 后面的 K 提交，才放 A 走。把 `KEYED` 整段挪到 `TURN` 以前，A 放开以后才执行它，照样看到已提交的 J，回 202，用例通过。可若 A 在挪前的 `KEYED` 没找到以后、取轮到以前停下，B、C 再做上面的事，A 轮到以后由 `AFTER_ANOTHER` 回 409，走不到插入时键被占的处理。第 8 轮记录“不在这里的：按键找放到轮到以前”的理由（轮到期间提交的同键任务在插入时被占，回执相同）只看了轮到期间提交的，不成立 | 对照用例：暂停只在 A 的 `FOUND`（`"AS ours"`）上，挪前的 `KEYED` 在暂停以后执行。对照 `resources.py`：`AFTER_ANOTHER` 在 `KEYED` 之后，挪前的 `KEYED` 在暂停以前没找到时，A 轮到以后只剩 `AFTER_ANOTHER`，看到进行中、接在 J 后面的 K，回 409 |
| C-F02 | 低 | ADR-071 第 2 条仍把“另一次重试排的，在这次轮到以前已经提交”列为插入时键被占的来源。按第 8 轮的代码，这样的任务在轮到以后的 `KEYED` 就回了，与第 8 轮补的注释、第 8 轮记录不一致 | 对照 `docs/26_ADR.md` 第 2643 行与 `resources.py` 第 222–232 行 |

**跟进项**（与第 7、8 轮相同，Codex 原话照录在 review.json）：
- 基线的 `imaging._kept` 与撤销的锁顺序，移到第九片定稿以后复核；
- 数据库时钟回拨，留给 ADR-070。

**下一步。** C-F01 是本轮补的用例守不住它所说的规则（用例缺口），连同第 8 轮记录的错；C-F02 是文档的错。都在所有者 2026-12-19 指示的修复单元范围里（至多 3 轮正式审核加 1 次收口复核，不改名重来，停下就记 BLOCKED）。修复单元从本记录开出：`agent/T006-images-retry-fix`，审核以本记录为基线。

**审核没有核对的。**
- Codex 按只读限制没有跑用例、PostgreSQL 与变异体，并发的结论是照代码与 SQL 的先后推出来的。
- `reports/runtime` 在它的读取范围之外。
- 第九片后续修复合并进来以后的组合没有核对。

原始结果的 SHA-256（`reports/runtime/t006s10-land/closing-hashes.txt`）：

```
cdff19bf8278730add20264392e95ffc09472fbb10807a1ed7c3cd020d72f34e  review-closing/codex.log
3f4c2228381e60b33dbc5e220629f314c1f1da6d7ea9b3d25fa464f2a9414b4b  review-closing/meta.txt
a65ebb16eaa4df475d200ecc97105d66fd3ca4aeab94303b0b8c0d4e1aa55a86  review-closing/prompt.md
ede2b1de04ca2ea27aedd699f8c8c7a1ff2a6b2dd86160c1631eabdd8281fc7a  review-closing/review.json
555fa37048285fe21eb220a3e3f18263ee3dcfecf53286aa1571b25094d9930b  review-closing.out
e39d01fbc9d08feedf14972d7be775c1e77d83ca37069c25e3c2dea679b65d61  review-closing.sh
```

## 收口复核修复单元（2026-12-21）

所有者 2026-12-19 的指示：核实过的用例缺口与文档错误走限定范围的修复单元，至多 3 轮正式审核加 1 次收口复核，不改名重来，停下就记 BLOCKED。收口复核的 C-F01 是第 8 轮补的用例守不住它所说的规则，连同第 8 轮记录的一处错；C-F02 是 ADR 的错。所以开修复单元：分支 `agent/T006-images-retry-fix`，从收口记录 `24cbd3f7` 开出，审核以 `24cbd3f7` 为基线。生产代码不改：收口复核认为第 8 轮的修复顺序正确。

| 编号 | 修复 |
|---|---|
| C-F01 | 第 8 轮 F01 的用例（`test_a_first_retry_answers_the_job_with_its_key_once_it_has_its_turn_though_one_after_that_job_is_under_way`）加一个参数：A 停在取轮到的语句（`pg_advisory_xact_lock(`）执行以前（`before_cursor_execute`）。`KEYED` 若挪到轮到以前，这时已经执行过、什么也没找到。原来停在 `FOUND` 以后的一种照留（参数 `past its FOUND`）。两种都断言：A 回 202，回执与 B 的相同；只有 J（已成功）与 K（排队中）两个任务，K 的键接在 J 后面 |
| C-F02 | ADR-071 第 2 条：插入时键被占，只能是不取轮到、在这次按整个键找以后才提交的事务，插入等它提交；另一次重试排的任务，在轮到以后按整个键找时就回了。验收补 C-F01 的先后：A 停在取轮到以前时也一样，按整个键找在轮到以后（在轮到以前找、没找到时，轮到以后回 409）。docs/29 照改 |

**提交**：
- `f414601a`：ADR-071 第 2 条与验收，docs/29，MANIFEST；
- `632d5c3e`：`tests/security/test_images_retry.py`，C-F01 的参数与用例说明。

**第 8 轮记录的更正**：第 8 轮“变异”一段说“不在这里的：按键找放到轮到以前。轮到期间提交的同键任务在插入时被占（`enqueue_unless_taken`），插入以后的 `KEYED` 照样回它，回执相同”。这个理由只看了轮到期间提交的同键任务。同键任务也可能在挪前的 `KEYED` 以后、轮到以前提交，接在它后面的另一个任务也已排出、还在进行。那样 A 轮到以后先由 `AFTER_ANOTHER` 回 409，走不到插入（收口复核 C-F01）。所以这个变异体应当在里面：本单元的变异脚本加了它（见下）。原文保持原样，以这里为准。

**复现与对照**：生产代码没改，没有修复以前与以后的复现。缺口用变异体对照（`reports/runtime/t006s10-fix/r1-contrast.sh 632d5c3e`，`r1-contrast/contrast.out`）：
- 变异体“C-F01 the job with this key looked for before the turn”：把 `KEYED` 整段挪到取轮到以前，经 `t006s9-land/apply8.py` 施加。
- 在收口记录时的用例（`24cbd3f7` 的 `test_images_retry.py`）上，59 个全部通过，跑完复原，树干净。这就是 C-F01 说的缺口。
- 在 `632d5c3e` 的用例上，它被新参数以断言杀死（`[before its turn]`：`assert [409, 202, 202] == [202, 202, 202]`，A 回 409）。见下面的检查。

**变异**（`reports/runtime/t006s10-fix/mutants-t006s10fix-r1.py`，59 个）：第 8 轮的 58 个照原样，加上面的 C-F01 一个。

**检查**（串行队列任务 `11-ta-s10-fix-r1`，`r1-job.sh 632d5c3e`）：
- 先跑重试、图片任务与 `refreshResource` 的用例（`r1-after/`）：180 个通过。
- 再跑 `MUT=mutants-t006s10fix-r1.py check.sh 632d5c3e`（`check-632d5c3e/`，2026-12-21T23:52Z–2026-12-22T01:07Z）：
  - ruff、ruff format、mypy 通过；全部用例 3120 个通过。
  - 变异体 59 个全部被断言杀死，每个都跑了重试的全部 60 个用例，跑完工作树干净。
- 第 8 轮存活、由 `da0f7179` 的用例单独杀死的“port the key's job not answered”，这次在完整检查里也被它以断言杀死（`assert (500, 'internal_error') == (202, '')`）。

**没有核对的**：第九片后续修复合并进来以后的组合。移到第九片定稿 `7180f025` 以后，与第十一片一起再做完整检查。

原始结果的 SHA-256（`reports/runtime/t006s10-fix/r1-hashes.txt`）：

```
a91daf743b83d9aa2d897617d4d97d11401313bde25ae7be089f0aad323d4b0a  mutants-t006s10fix-r1.py
786b956a8947017938d508956e287ed82b0607d0d75cda4579802da56c7924f0  r1-job.sh
475d248c121b2a23612473fea152bd56be1e028c811c1043664d6077d0b0927d  r1-after/after.out
f0613fe3165781e36313cb3570479149bd20410461480ca20d00613e873f4dab  r1-after/after.result
0ec8c322e190c961bdf84d05e8827db83c4effe1b739080330657dab24307ee6  r1-after/exits.txt
578d6122b09fa0789d2a35f5520ae79390b7c8a7eba4c4632e404d5f0fabe68e  r1-contrast.sh
c0851f734562fbf3cb3663c196d1a47f7a0e0cd8f858a8514f34aaf31b6fda89  r1-contrast/contrast.out
a4fef1ebca178ed137f146c3041c6e9ddf57b8457d7c189b067134f0805ba310  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-632d5c3e.log
4da870d6a5b3e23a58a0e2fa2241062f2738a01101c3a4176a149439aac1274a  check-632d5c3e/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-632d5c3e/format.out
90726783bdb6f34ffc8b6c52ecf27acfe6c5050539eb18799a6d54e989a28e2c  check-632d5c3e/format.result
3386f657eef4df8badede1d5827eda7deec895aa899fea91e08fa9bf89eec1b9  check-632d5c3e/head.txt
cace184ee5c68e96b16c30e35732b6870c66bf002b2250d4807a96a3848daf50  check-632d5c3e/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-632d5c3e/mutants.out
9ca8a6378855007eb2e8a086863fe4a221cd90c0804c16760cbf23c48dc959cb  check-632d5c3e/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-632d5c3e/mypy.out
b2b09f5c59caf7613c76b0ef46ce7b43da6e983ee108496feadc60d2fb0598ba  check-632d5c3e/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-632d5c3e/ruff.out
fcc4666fd2d1f9762d4d990ed1d5bff17b10a208753acc967f4bbfaec346c307  check-632d5c3e/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-632d5c3e/status-after.txt
0a366b5ad344857ca2c29eb161635e846fcc83fd602528487d7ddfa29e315d05  check-632d5c3e/tests.out
686dac21b2f23a33553fb7bce82e630b03b45951829b55c7fc5de06290a411ce  check-632d5c3e/tests.result
711102ea324d525320ef4c868822e5cad768f9ecbdefe7f088b0924b7c0d66fa  ../queue-s9/11-ta-s10-fix-r1.sh.done
719bb31862f62107d5df47b42fea053346fa63c4528be3e974557f4b70232825  ../queue-s9/11-ta-s10-fix-r1.log
```

## 修复单元审核第 1 轮（2026-12-21）

`reports/runtime/t006s10-fix/review-r1.sh e9d2b70f`：基线 `24cbd3f7`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-fix/review-r1/`，从工作树里的 `codex-review-20261222T011025Z-r1.oTNOBA/` 原样复制。

结论 changes_requested：0 高 1 中 1 低，2 条跟进。高、中合计 1。本单元至多 3 轮，这是第 1 轮，修完进第 2 轮。两条都成立，都先对照代码核实过：

| 编号 | 级别 | 问题 | 核实与修复 |
|---|---|---|---|
| F01 | 中 | C-F01 的参数管住了把 `KEYED` 整段挪到轮到以前，管不住在轮到以前多找一次。多找的这一次找到就回，没找到仍走原来的查。`past its FOUND` 放开时 J 已经提交，A 不取轮到就回 J，也跳过轮到以后那次会话确认；`before its turn` 多找的一次在暂停以前，没找到，放开以后照常回 J。两个参数都通过，用例说明里“轮到以后才按整个键找”没有断言管住。例如 C 提交以后、A 放开以前用户被停用，这样的实现仍回 202 | 核实：`resources.py` 第 207 行 `FOUND` 与第 222 行 `TURN` 之间只有 `RESOURCE` 与 `images_left`，会话确认在第 204 行与第 223 行。照 Codex 的写法，`FOUND` 以后多找一次、找到就回，A 放开以后不取轮到、不再确认会话就回了 J，与两个参数的断言都相符。修复：用例在 `after_cursor_execute` 上记下每次执行 `TURN` 与 `KEYED` 的后端进程号。A 的进程号在暂停时取得；只看 A 的，断言先取轮到、再按整个键找，只找一次（`["TURN", "KEYED"]`）。另加一种：停在 `FOUND` 以后，C 提交以后停用用户（A 持有会话的行，不持有用户的行），A 轮到以后回 401，不按键找（`["TURN"]`），任务仍只有 J 与 K。ADR-071 的验收照补 |
| F02 | 低 | ADR-071 第 2 条说插入时键被占的不取轮到的事务，“插入等它提交”，并非都要等。在 `KEYED` 以后、`jobs.enqueue_unless_taken` 的 `TAKEN` 以前提交的，`TAKEN` 读到，回 None，根本不插入；在 `TAKEN` 以后、插入以前提交的，插入撞上已提交的键，也不等。本单元记录 C-F02 那一行重复了这句话 | 核实：`jobs.py` 第 325–327 行。修复：ADR-071 第 2 条分三种写：插入以前已提交的，`TAKEN` 读到或插入撞上，都不等；插入时还没提交的，插入等它提交。`resources.py` 那个分支的注释原写“插入等它的时候提交”，同样不准，改为“不取轮到的事务在 `KEYED` 以后占了键”。注释改动不碰任何变异体的匹配文字。记录的更正见下 |

**本单元记录的更正**：上一节 C-F02 一行“插入时键被占，只能是不取轮到、在这次按整个键找以后才提交的事务，插入等它提交”，应为：只能是不取轮到、在这次按整个键找以后提交的事务；插入以前已经提交的，`TAKEN` 读到或插入撞上，都不等；插入时还没提交的，插入等它提交。原文保持原样，以这里为准。

**跟进项**（Codex 原话照录在 review.json）：
- 基线 `test_images_retry.py` 第 488 行的用例判断第二次重试在等，看的是数据库里任何一个连接在等，注释也仍说等的是插入。可以照 `turn_held_by` 按后端进程号核对它实际等的咨询锁。这不在本单元的差异里：本单元只修收口复核的两条与本轮的两条，留待移到第九片定稿以后的审核。
- 基线 `imaging._kept` 与撤销的锁顺序，以及数据库时钟回拨以后任务的更新时间可能早于建立时间：与第 7、8 轮和收口复核相同。

**修复的提交**：
- `aee8b669`：ADR-071 第 2 条（F02）与验收（F01），docs/29，MANIFEST。
- `0fd49b6b`：`tests/security/test_images_retry.py`（F01：执行顺序的断言与停用用户的一种）；`backend/app/api/resources.py`（F02，只改一行注释）。

**对照**（`reports/runtime/t006s10-fix/r2-contrast.sh 0fd49b6b`，`r2-contrast/contrast.out`）：F01 的两个变异体放到第 1 轮记录 `e9d2b70f` 的用例上，都是 60 passed（退出码 0）：修复以前的用例确实管不住，缺口成立。

**变异**（`reports/runtime/t006s10-fix/mutants-t006s10fix-r2.py`，61 个）：第 1 轮的 59 个照原样，加 F01 两个：
- 轮到以前也按整个键找，找到就回；
- 同上，但多找以前先确认一次会话。这一个停用用户的那一种管不住，只有执行顺序的断言管得住。

**检查**（串行队列任务 `11-tc-s10-fix-r2`，`r2-job.sh 0fd49b6b`）：修复上先跑改过的用例文件连同图片任务与 refreshResource 的用例，181 passed（`r2-after/`）。完整检查在 `0fd49b6b` 上（2026-12-22T01:56:58Z–03:14:23Z，`check-0fd49b6b/`）：ruff、format、mypy 退出码 0；全部用例 3121 passed；变异体 61 个，61 个都以断言失败杀死（每个都跑了 61 个用例；没有 OOM、超时、崩溃），检查以后工作树干净。F01 的两个变异体都由 `test_a_first_retry_answers_the_job_with_its_key_once_it_has_its_turn_though_one_after_that_job_is_under_way` 杀死：`[past its FOUND]` 断言 `['KEYED'] == ['TURN', 'KEYED']` 失败，`[before its turn]` 断言 `['KEYED', 'TURN', 'KEYED'] == ['TURN', 'KEYED']` 失败。

**审核没有核对的**：
- Codex 按只读限制没有跑用例、PostgreSQL 与变异体，并发的结论是照代码与 SQL 的先后推出来的；
- `reports/runtime` 在它的读取范围之外；
- 移到第九片定稿 `7180f025` 以后的组合。

原始结果的 SHA-256（`reports/runtime/t006s10-fix/r2-hashes.txt`）：

```
e768e120683fdf36630f64787238cf7e787779175f5da2607734586acf38e4bb  review-r1/codex.log
9c2ccaf4b1dc27cd99a16eaf6cdad394500c320f2c77d9208a12ad76cd4cab88  review-r1/meta.txt
1531537e782643a04bf688e5cff7abb759e898cb66345f533c3c57253238931a  review-r1/prompt.md
64e75673615f804895634a7dad77562aaf47c2f6f6fabaf0c86540479b8aface  review-r1/review.json
668a0567aeaeea26512793873e2f0fd9dca78063de70c39500cf959bfc4b0640  review-r1.sh
753f3c57eb9ce08ba29f0a554bf17c467ceb24b0b051e4eeec851cf7aaf0949c  review-r1.out
bcfe884cab128d3bd2c86787b76bb7282aeed6226cf1c19604f8d70198028fa7  mutants-t006s10fix-r2.py
f3d7d5da54287c9995eed51bc4ee855048323e410d509da07bb6d307acfcb614  r2-contrast.sh
f5ca07e0b039062d6f85de61909dac88faef865eaff55b97a1392efb36180c95  r2-contrast/contrast.out
8e84bf06d1438e48ad7f79e722d980ccc5debbdea20b6838cbea7b045987a952  r2-job.sh
a488242525af6c8a7a68da443d263e1465956baf6f4fe08c3a7ca5e835518185  r2-after/after.out
df8db3b4f346d184258464c7c6287610f8328f1c6784c1012aed537738013010  r2-after/after.result
7dc8ab1ea790199d51de5591a973481bcd903c7863f2a177539b4f242a6b430a  r2-after/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-0fd49b6b.log
af8ebc058df04591f9ee3dfcf49bf9b645cb715e149873d7189d13c863071a95  check-0fd49b6b/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-0fd49b6b/format.out
5f7e852deff7fa311d20fafcbaf8b9b15b6f82a9328e686b7efc3fd0889844b4  check-0fd49b6b/format.result
545d61f2d0a4886279180116685888cb682159a777a32f171f93fc61d792e8a4  check-0fd49b6b/head.txt
9fc23e6a3c6daee5c2b6aa74e20a67a61e613a7b83e26d3330f070b326c49281  check-0fd49b6b/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-0fd49b6b/mutants.out
b9dfa9419287f4397631381d3cc93ed753d5e32073175536a88edffa9913e26d  check-0fd49b6b/mutants.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-0fd49b6b/mypy.out
4f56f02908d0dbf68f0c093ad42ab8eda1a68f531fade5da3c93a7aca3ea16bd  check-0fd49b6b/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-0fd49b6b/ruff.out
7642bb655a49a15be1e52b75412e4291ab19a60023a41122f84928dc59745eb1  check-0fd49b6b/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-0fd49b6b/status-after.txt
9da595ad13520d81e880e2a27b993ec01eb2911ce1c98b816ec3a9215c14bb15  check-0fd49b6b/tests.out
c07b6dd3f4edebb11e58ffc884bb251c4b0959e3701513652831b392789ab35b  check-0fd49b6b/tests.result
c8093101faa3e72d757378f5bf37306d1a4c6d86cc9fa2c2879cfea15e861b83  ../queue-s9/11-tc-s10-fix-r2.sh.done
157f46fd2b97844aa15bafb00e23498348109ff0ce64ecf37d3a2cb379d1806d  ../queue-s9/11-tc-s10-fix-r2.log
```

## 修复单元审核第 2 轮（2026-12-21，通过）

`reports/runtime/t006s10-fix/review-r2.sh 1d79de96`：基线 `24cbd3f7`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s10-fix/review-r2/`，从工作树里的 `codex-review-20261222T031638Z-r2.YOEglI/` 原样复制。

结论 pass：0 高 0 中 2 低，2 条跟进。两轮的高、中合计依次是 1、0。这一轮没有高、中级问题，本单元通过，不再做收口复核。两条低级问题都对照代码核实过，统一在一次提交里修好（`0e0ae6ef` 改注释，本记录改正上一节的说法）：

| 编号 | 级别 | 问题 | 核实与修复 |
|---|---|---|---|
| F01 | 低 | 上一节说第二个 F01 变异体（轮到以前先确认会话再按整个键找）停用用户的那一种管不住。按那个变异的位置，A 从 `FOUND` 以后放开，在 `TURN` 以前就因用户停用回 401；状态码虽然相符，同一个参数还要过第 1326 行执行顺序的断言，A 的序列是空的，应为 `["TURN"]`，仍会失败 | 核实：`test_images_retry.py` 第 1326 行的断言对三个参数都执行，停用用户的那一种预期 `["TURN"]`。实跑见下。修复：更正见下 |
| F02 | 低 | `resources.py` 第 231 行的新注释说不取轮到的事务“在 `KEYED` 以后占了键”。第 599–607 行的用例恰好让另一个事务在重试开始以前就插入同键的任务，等重试的插入在等它时才提交。`KEYED` 以后才能确定的只是它的提交，插入可以早于 `KEYED`；ADR-071 第 2 条已经分清了这一点 | 核实：那个用例的 `holder` 在 `held(...)` 以前插入，在重试的插入等它以后才 `commit()`。修复（`0e0ae6ef`，只改一行注释）：改为不取轮到的事务在 `KEYED` 读以后提交了这个键的任务（`KEYED` 看得到另一次重试的）。没有变异体匹配这一行，变异体干检 61 个都能套上 |

**上一节记录的更正**：上一节“变异”一段第二个变异体后面说“这一个停用用户的那一种管不住，只有执行顺序的断言管得住”，应为：只看停用用户以后的 401 管不住它（它在轮到以前确认会话，同样回 401），执行顺序的断言管得住，停用用户的那一种也在内。原文保持原样，以这里为准。

**实跑**（串行队列任务 `11-te-s10-fix-r3`，`reports/runtime/t006s10-fix/r3-verify.sh 0e0ae6ef`，`r3-verify/`）：提交以前 ruff、ruff format、mypy 通过，变异体干检 61 个都能套上。
- 修复上（`0e0ae6ef`，只改一行注释）跑重试的用例文件：61 个通过。
- F01 的两个变异体各自套上以后，只跑那个用例的三个参数（`r3-verify/params.out`），都是 3 个失败，都是断言：
  - `past its FOUND`：两个变异体都失败在执行顺序，`['KEYED'] == ['TURN', 'KEYED']`；
  - `before its turn`：两个都失败在执行顺序，`['KEYED', 'TURN', 'KEYED'] == ['TURN', 'KEYED']`；
  - `past its FOUND, its user disabled`：第一个失败在状态码，`(202, '') == (401, 'unauthenticated')`；第二个（先确认会话）状态码相符，失败在执行顺序，`[] == ['TURN']`。这正是 F01 说的。
- 跑完复原，树干净。

**跟进项**（Codex 原话照录在 review.json）：
- 基线 `test_images_retry.py` 第 488 行的用例判断第二次重试在等，仍然看任何一个连接在等；第 553–554 行仍把不取轮到、占了键的事务说成另一次重试。可以按后端进程号核对它等的咨询锁，并改正旧说明。与上一轮的跟进相同，不在本单元的差异里，留待移到第九片定稿以后的审核。
- 移到第九片定稿以后，复核 `imaging._kept` 与撤销的锁顺序，以及数据库时钟回拨时任务的 `updated_at` 可能早于 `created_at`：与第 7、8 轮和收口复核相同。

**审核没有核对的**：
- Codex 按只读限制没有跑用例、PostgreSQL 与变异体，连接、锁与执行顺序的结论来自静态核对；
- `reports/runtime` 在它的读取范围之外；
- 移到第九片定稿 `7180f025` 以后的组合。

**结论**：第十片收口复核的两条（C-F01、C-F02）由本修复单元修好，第 2 轮通过，`.ai/state.json` 里第十片的 BLOCKED 由本提交解除。之后把第十片移到第九片定稿 `7180f025` 上，做完整门禁，随 T006 图片与重试交付。

原始结果的 SHA-256（`reports/runtime/t006s10-fix/r3-hashes.txt`）：

```
28551ed684676d1cb60e6441d90124e7706a5cfa30603380e855a18bed05343c  review-r2/codex.log
2021dac09e56c8f1087013ce304e0a7cf82543345b5a93aba1acf05459209ff4  review-r2/meta.txt
7738cc0b9ee9a9707466d3b140273c65fd36bf4ecf67216bfaf88875b7b6d3d0  review-r2/prompt.md
e3cbacb21f320bf7c7e3315fcb8da7bd907e42766e146c288bb7f2809c6197bc  review-r2/review.json
6b17f378ab3f0dd758b264511b2737f48eae1e6dd3273c8ec0d51e9d861d0781  review-r2.sh
cebff3e4415c68b09479aa999f2305d90a23cfab422cd4d69036f2e46fc33060  review-r2.out
189600d736193ad1ca7104530073862d95a497e5a8b3624854d8eead06d3ef58  r3-verify.sh
bccf22fb52ffc7495de8c2b36127db5bc9e0af6fc34817213a87632d22982ee0  r3-verify/after.out
35cdf6d38cf4d8ae828be9c1a897fc1d920e140d3f46eee8da047183a459923d  r3-verify/after.result
b1d63494ac3b79819823c59d5e717c1ba21794501a097d4dc47ca1d53a80a97a  r3-verify/exits.txt
e62b6b7e53916010ec4877cd96e279d84516fdf4040d7eb11feae5edcfe7bf34  r3-verify/params.out
ccc4ac735dce41b9be4e8f38f1c9900a9b7ab9293d833fc61be52a27028b56ea  ../queue-s9/11-te-s10-fix-r3.sh.done
51c6e86e9a885a2ad14f3125c8d4e134d5caaaaafe58a6e2aeaedcbc1e0bb60a  ../queue-s9/11-te-s10-fix-r3.log
```


## 移到第九片终版（2026-12-21）

第十片的修复单元通过以后（上一节，`43adabad`），把 `agent/T006-images-retry-land` 快进到 `43adabad`，再合入第九片的终版 `7180f025`（收口复核通过，review-9.md 文末）。第十片原先建在第九片第 1 轮修复（`5e969ac0`）上；ADR-071 第 2 条写着落地前要移到第九片后来的锁顺序上（审核第 3 轮 F04）。

**合并**（`8e3f4fde`，`git -c rerere.enabled=false merge`）。冲突四处：
- `backend/app/imaging.py`：
  - 模块说明第 1 条合成一条：先看所属存入已撤销（第九片第 2 轮 F01、第十片第 4 轮 F01），再看还在进行、不属于已撤销存入的结构任务（第十片第 3 轮 F02）。
  - 常量两边都留：第九片的 `LOCK_SAVE`、`HOLD_JOB`、`BOUND`，第十片的 `LATER`。`CANCELLED` 两边都加过，内容相同，只留一份，注释写两边的来由。
  - `run` 里 `CANCELLED` 的查两边加在同一处，自动合成一次。`queue` 用第十片的 `LATER`，自动合并。
- `docs/26_ADR.md`：ADR-070 的“影响的文件”用第九片的（多了 `jobs.py`、`test_jobs.py`），其后接 ADR-071 全文。
- `.ai/state.json`：用第九片的，`next_action` 开头写两片的状态。
- `MANIFEST.json`：取第九片的，再 `verify.py --write-manifest`。

合并时第十片“写回不等已撤销存入的结构任务”这一条，还没有进第九片后来给写回加的两处：锁资源以前先锁的结构任务（`LOCK_STRUCTURING`，第九片第 2 轮 F04），与锁到资源以后再读的（`STRUCTURING_NOW`，第九片第 8 轮 F02）。第十片原先的写回用 `STRUCTURING`，第十片改的就是它。

**移植补的**：
- `c76a5c65`：ADR-071 第 1 条补上写回的这两处；第 2 条写明移到第九片终版以后已是那个锁顺序，重试对结构任务仍取 `FOR SHARE`（写回取 `FOR KEY SHARE`，第九片第 7 轮 F01）及其理由；验收与“影响的文件”照补；docs/29 同步。
- `4ca11d6a`：`LOCK_STRUCTURING` 与 `STRUCTURING_NOW` 都不含属于已撤销存入的结构任务（与 `STRUCTURING` 同一个 `NOT EXISTS`）；`LOCK_STRUCTURING` 改成 `FOR KEY SHARE OF j`，只锁任务的行，存入只读。`resources.LOCK_STRUCTURES` 的注释写明为什么仍是 `FOR SHARE`。

**复现**（`reports/runtime/t006s10-port/port-job.sh 4ca11d6a`，串行队列任务 `11-tf-s10-port`，`repro/`）：把 `backend/app/imaging.py` 与 `backend/app/api/resources.py` 换回合并 `8e3f4fde` 的样子（`status-mutated.txt` 只这两个文件），跑第十片第 3 轮 F02 的用例 `test_an_administrator_s_retry_of_a_cancelled_save_s_structure_job_is_not_waited_for`：退出码 1，3 个参数（before the retry、before the images job runs、while it fetches）全部按断言失败，`assert (['queued'], ['missing']) == (['queued'], ['archived'])`：重试 202、图片任务也取了图，但写回把那个已撤销存入的、排着队的结构任务算作还在进行，什么也没存，图片没有归档。换回以后工作区干净（`status-after.txt` 为空）。合并以后、补上以前，写回确实等已撤销存入的结构任务，ADR-071 第 1 条补的这一句有复现为据。

**移植以后**（`after/`）：重试的、图片任务的、`refreshResource` 的与任务队列的用例（`test_images_retry.py`、`test_images_job.py`、`test_refresh_api.py`、`tests/integration/test_jobs.py`）：退出码 0，397 passed。

**变异**：
- `mutants-t006s10port.py`，63 个：第十片修复单元第 2 轮的 61 个，其中“R3-F02 the write-back waits for it”原先改写回里的 `STRUCTURING`，合并以后写回不再用它，改成让 `LOCK_STRUCTURING` 与 `STRUCTURING_NOW` 都含已撤销存入的结构任务；另加两个，各只改其中一处（P-01、P-02）。用例照第 2 轮（重试的）。
- `mutants-t006s10port-s9.py`，11 个：第九片第 8 轮的 114 个里，落在合并与移植改过的 `imaging.py` 行上或紧挨着（前后两行内）的。其中 7 个的匹配文字被移植改写了，照改（规则不变：`LOCK_STRUCTURING` 与 `STRUCTURING_NOW` 读 `j.*`、不含已撤销存入的，`LOCK_STRUCTURING` 锁 `OF j`；`STRUCTURING` 是第十片的写法）。别的 103 个落在没改的行上，以 `7180f025` 的用例判的结果仍有效；全部 114 个在最后的全量门禁里跑。用例照第 8 轮（图片任务的、任务队列的）。

**检查**（`check.sh 4ca11d6a`，`check-4ca11d6a/`）：`4ca11d6a`，2026-12-22T04:24:58Z–06:11:23Z（UTC）。ruff、format、mypy（156 个源文件）通过；第十片修复单元第 2 轮的用例清单加 `tests/integration/test_jobs.py`：3337 passed；`mutants-t006s10port.py` 63/63 按断言判死（每个都跑满 61 个用例），P-01、P-02 都由第 3 轮 F02 的用例判死（`(['queued'], ['missing']) == (['queued'], ['archived'])`）；`mutants-t006s10port-s9.py` 11/11 按断言判死（每个都跑满 100 个用例）；跑完工作区干净（`status-after.txt` 为空）。每一步都没有 OOM（`exits.txt` 的 `oom_kill=0`，峰值内存最高约 731 MB）。

原始结果的 SHA-256（`reports/runtime/t006s10-port/port-hashes.txt`）：

```
bb79bcd39f4bbd3857164fce33658cc1d22ff73b5f14037c9b86dbd5c1926255  repro/exits.txt
c499db9a9d1cc6440000921b325fc4088309067e69244e7b19c4b167cdd790be  repro/repro.out
86b66289b1081e7ae8bc47ac4d6645ecfe2405ce0891352fbc873f5983449875  repro/repro.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  repro/status-after.txt
e55c6b68801026883d865cb3068298c15af0bd41da6c9523e97517919898804c  repro/status-mutated.txt
66ea0af076503e9fae2d92bc02b1d1fef799a2c049c308054ffa5718eaa0d4d4  after/after.out
6c8a257d6f8caadb195c3ee70532ae6b3b856746150cd985f9ad75bb4413bcc9  after/after.result
6e7b5dca56cef94bff6c9a031c0a4ef80f22ffa03252565a1694dbbdfba2f983  after/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ca11d6a.log
402a122bb342cd3840f59e9aa70e67089677a502ac3e64dedbed38dd74f0c604  check-4ca11d6a/exits.txt
1e2a3e2494e870c6c9673511106baaea0670f3f2754bba81ff924dc4a504d597  check-4ca11d6a/format.out
9589e12e21f8dc9f4ce23bf764db5fb3fe34c1bb617ff58d5f59f0ccbf93d60a  check-4ca11d6a/format.result
b8a5d11fabb142541a2d6f5b8e7b1b54b9576eca01d569fe95e7a33a2e264b9f  check-4ca11d6a/head.txt
c326db00b3ea6dcdfabd8e03721fd7e3ed51fe9f3c370eee355954b1a8c2e85a  check-4ca11d6a/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ca11d6a/mutants.out
ee7f5b54c51713779bb8d4035e1bf30aa491fdd38c55581aa7e70774bc3e5e21  check-4ca11d6a/mutants.result
8cb3b137c20d808c3f4fcac02754d60934974f5f22c57ddffccd76a58e16d7df  check-4ca11d6a/mutants9.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ca11d6a/mutants9.out
31112d6fb2afea58996c28f0f87076872d487f77fe1d90a9e0de59c19fb33d4d  check-4ca11d6a/mutants9.result
610c3f8aec7dd5bdcb599052a5d122d72c10c912cff4f281c3166f8dc0e3ff46  check-4ca11d6a/mypy.out
2dd6bb244818afff4d21dcfd2621846c26a9a8cc8d956cacc67a3a65b73ac332  check-4ca11d6a/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-4ca11d6a/ruff.out
0b9c11867be2d7e52ac74ffb8be0b786172156b010b295d66a48c450a4ea70ea  check-4ca11d6a/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ca11d6a/status-after.txt
0459ebe53b6880efd8a6145328db7c9ee7087aba1b071638f02ef9c0d34c9b25  check-4ca11d6a/tests.out
40e6236c1c65bf4be0160109cb137a1e557378fdbe4d15fd5ee1e6b6271a0e20  check-4ca11d6a/tests.result
beef129081064229be8a46622c0f0b70b153ca837d0c88b51fad7d0e1e48c500  mutants-t006s10port.py
e3effd56243617f60063c87670f99250e3471857c329b97c24e4192655aaf885  mutants-t006s10port-s9.py
fa179b4f2694841ba9ec3d4f643d0e00ce6ff87054eb4e0f516427696a8526ca  check.sh
735d96bb7ef2fabc4db89ba2cd230860c3fc3ce6ba578e695fc41af499176e0e  port-job.sh
5e8be8dc22166558892d8416f39e32cfaca5c33a1c3e324ec120cc1932fbb2a2  ../queue-s9/11-tf-s10-port.sh.done
54dfa1cb50a8c56e699c23f58faf625854e0c6a2e940b0bbf1bb48f01ba9a3ec  ../queue-s9/11-tf-s10-port.log
1ba05bfddfd0dc65131c26de1cda57698b881bcbc16621f6732166885477efbe  review-r1.sh
```
