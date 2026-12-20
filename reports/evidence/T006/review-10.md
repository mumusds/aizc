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
