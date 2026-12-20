# T006 第 9 片审核记录：正文里的图片归档（`images` 任务，ADR-070）

本片叠在第 8 片 `agent/T006-content` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-070 第 1–6 条；
- 它引用的 docs/06（对象先落盘、`version_artifacts`、版本激活）、docs/09 第 5 节（单图与每资源的上限）、docs/10 第 3、7 节与 docs/17（不直接外连原图、抓取规则），ADR-047、ADR-048、ADR-049、ADR-050 第 2 条、ADR-051、ADR-056 第 9 条、ADR-062。

本片的改动：
- 合同（提交 `95d3e4c`）：ADR-070；docs/29 第五十二批；`MANIFEST.json`。
- 实现（提交 `305efef`，变异测试以后 `8f0c446`）：
  - `backend/app/imaging.py`（新）：图片任务（排队、读、逐张抓取、认图片、写回新版本）。
  - `backend/app/structuring.py`：结构任务结束（`ended`）时排图片任务。
  - `backend/app/cli.py`：`techvault worker` 处理图片任务；`tests/unit/test_cli.py` 随之改。
  - `tests/security/test_images_job.py`（新）：33 个用例（其中 16 个是按字节认图片的单元用例）。
- 手写约 130 行代码（不算文档字符串与 SQL）与 420 行测试，超过每个 PR 400 行的建议：测试要逐条覆盖 ADR-070 的规则（变异测试的 43 个变异体），没有再拆。

审核之前的检查，都通过：
- `tests/security/test_images_job.py` 33 个（`-W error`）；
- 与内容有关的安全测试（`test_images_job`、`test_structure_job`、`test_extract_job`、`test_markdown_job`、`test_content_api`）124 个（`305efef` 上，`-W error`）；
- `tests/unit` 与 `tests/contract` 1299 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–8 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-t006s9.py`（SHA-256 `941add5f0c87057f5e6272dfbe47532c87b78c01f248cd0f8d20e763078dfefc`）有 43 个变异体，每个去掉或削弱一条规则：
- 排队：不排；只在结构任务成功时排；去重键不含步骤；
- 认图片：五种格式的开头字节各自缩短、放宽或去掉一种（PNG、JPEG、两种 GIF、WebP 的 RIFF 与 WEBP、AVIF 的 ftyp 与两种品牌）；
- 找图片：不看状态；不看有没有原址；同一地址按出现次数抓；不限张数；先限张数再去重；
- 抓取：不限总时间；每张都给满 30 秒；两张之间、全部抓完以后不看租约；不计数；不累计总额；总额差一个字节；任何正文都收；不许访问的地址、没有可用回复时抛错；
- 写回：读的时候、写回的时候没有当前版本时出错；隔离的内容抛错；块仍是 `missing`；没有 `artifact_id`；块的哈希不重算；没有块改了也写；`source_hash`、`pipeline_version`、清洗报告、原件不对；同一个键不复用；不登记原件；只登记这一次存的图片；不设为当前版本；`revision` 不加一。

下面几处改动测试看不出差别，不在脚本里：
- 写回时不锁资源的行：测试里没有同时写这份资源的别的事务（与结构任务的写回同一种锁）；
- 不深拷贝读到的文档、同一地址的图片存两次（第二次是同一条原件记录）、写回以前不整份核对（只改图片的两个属性，文档本来合格）、登记图片时不看块的类型（只有图片块有 `artifact_id`）：结果都一样。

在分离的检出里，每个变异体各跑一次 `tests/security/test_images_job.py`（`-x -W error`）。

- `305efef`：日志 `t006s9-mutants-305efef.log`（SHA-256 `dd6214ff5b637ea82928d44a2d4ebfc95d38ef2aa495d1c417ddc0e224d99509`）。未变异 33 个通过；43 个里 42 个被杀，“不限总时间”活了下来。原因：时间用完以后，下一张的时限是负数，抓取器不发请求就失败，测试只看了请求，没看计数，而这一张已经计数了。
- `8f0c446` 在那个用例里加了计数的断言。日志 `t006s9-mutants-8f0c446.log`（SHA-256 `1a9ea92d2094c96ca37b9201bc84c5843786ec224c057a6304ca5863c3ab0716`）：未变异 33 个通过；43 个变异体全部被杀。这两轮期间机器上没有跑别的测试。

## 门禁

`8f0c446` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 06:45–07:20 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1299） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2190） |

结果在 `reports/runtime/20261209T144504-gates/gates.json`（SHA-256 `5c1962326a558e7f55d7d1c818d7bd5b9d7da1820329f3284954084cf2c4d5fa`），副本在 `reports/runtime/t006s9-gates-8f0c446/`（不入库）。

## 移到 T007 第 3–14 片的落地分支（2026-12-20，审核以前）

原分支 `agent/T006-images` 叠在旧的第 8 片（`agent/T006-content`）与旧 T046 上，那两样都没有照原样合并：第 8 片经修复单元另行合进了 main（#123，`7cf70ce5`），T046 另在 `agent/T046-code-blocks-land` 上移植、审核。所以本片只把它自己的 4 个提交挑到落地分支 `agent/T007-s7-s14-land` 的 `3a365cd4`（#125，已含 main 的 `7cf70ce5`）上，新分支 `agent/T006-images-land`：

| 原提交 | 新提交 | 冲突与解决 |
|---|---|---|
| `95d3e4c` ADR-070 | `4ce2cd11` | `docs/26`：落地分支的全文，后面接 ADR-070 一节（三方合并会把旧链上的 ADR-068、069 一起带进来，弃用）；`docs/29`：第五十二批按批次号排在第六十七批以后；`MANIFEST.json` 重新生成 |
| `305efef` 代码 | `a7dbe30b` | `structuring.py` 的模块说明：落地的文字照旧，后面接本片的一句（结构任务结束时排图片任务）；代码没有冲突 |
| `8f0c446` 用例 | `437ed9ca` | 无 |
| `e008441` 记录 | `adb5ad03` | 无 |
| — | `07bbced5` | `MANIFEST.json`（挑过来的提交带的是旧链的） |

**与落地代码的关系**（逐条核对过，审核时再看）：
- 结构任务结束的钩子（`JobType.ended`）在落地的 `jobs.py` 里，worker 结束、租约到期由回收结束，两条路都调用它（`jobs.py` 第 570、678、727 行），所以两种结束都排图片任务。
- 落地的结构任务写回按“存入（`FOR SHARE`）、任务、调用记录、资源”的顺序加锁。图片任务的写回先锁资源的行，再由 `jobs._write_then` 锁它自己的任务行。取消存入按存入、它的任务（`ingestion_id`）、它建的资源加锁；图片任务排队时不带存入，不在其中，两边没有相反顺序的锁。存入取消以后，已经排上的图片任务是否还该抓图，交审核核对（ADR-070 第 2 条第 1 步只说资源不在了）。
- 生成文章（ADR-066 的 `markdown` 任务）不排结构任务，所以也不排图片任务，ADR-070 第 1 条照旧。图片任务写的版本作者是 `parser`（ADR-065：结构与图片都不写文字）。
- 本片不碰 `extract.py`、`code.py`，与 T046 的分支互不依赖；两边都往 `docs/26`、`docs/29` 末尾追加，合并时按批次与编号排。

**变异（新的判定）。** `reports/runtime/t006s9-land/mutants-t006s9land.py` 把本片原有的 43 个变异体从 `t006-mutants/mutants-t006s9.py`（SHA-256 `941add5f…fefc`）原样读进来，判定照 `t046-land/mutants-t046land.py`：同样的用例全部跑完（不再 `-x`），以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。原来的脚本凡退出码非零都算杀死。移植没有改代码，没有另加变异体。

**检查。** `reports/runtime/t006s9-land/check.sh 07bbced5`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净（2026-12-20T08:17–08:38Z）：
- ruff、ruff format、mypy 通过；
- `tests/unit`、`tests/contract` 与内容有关的安全测试（`test_content_sandbox`、`test_extract_job`、`test_markdown_job`、`test_structure_job`、`test_generated_content_api`、`test_migration_0002`、`test_content_api`、`test_images_job`）共 2973 个通过（`-W error`）；
- 变异体 43 个全部以断言失败杀死，每个都跑完 33 个用例。

挑完以后先跑过一次快的检查（`port-quick/`）：ruff、mypy，`test_images_job`、`test_cli`、`test_structure_job` 共 141 个通过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/hashes.txt`）：

```
2ee5114fc6a84b25c05c740ca0e00f400f8636aa7ae7d8d3f76ca803f138d52a  check-07bbced5/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-07bbced5/format.out
ddfb2e2726467aa37932b55b9f22cc5fc386db0470b69e202cf0d8f388942413  check-07bbced5/format.result
753fa7df9d5656816d9eedbd5bbf0f9c121474e831e0f8347353ccb06129a7b2  check-07bbced5/head.txt
cb82840212ef6d4e4ebd5bebc7ba85a025a6b9f2612538fef5af6d2a8814391f  check-07bbced5/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-07bbced5/mutants.out
05849200b839078dbaa0e2b8569ced225f53cb7ccdb980bfa1b6963c399bc223  check-07bbced5/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-07bbced5/mypy.out
616789c792e79e4530cfc478493541fdff7ab66e79c77f19bb2860cd665a5134  check-07bbced5/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-07bbced5/ruff.out
0c9ff317f55e19119628701d0512aacc1fed11deed36c34f6b4fc67be834b954  check-07bbced5/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-07bbced5/status-after.txt
6b114d3899f4c8cb869dfc5506b2fddf8db3e9d0cc380bc5a873b159e67ea2b2  check-07bbced5/tests.out
d8e8fa2a17efca89187f77286df31b7f4a6b5ab3a5fca44f55fe4cfdeca647e1  check-07bbced5/tests.result
c5a3ca1465a27efe4368bbfa9d9c5cdf5dbb8b1423cf22c887a1cdc663d862b3  check.sh
1ca0130cc1812fe7a4c74bf9cb090c6f2d280a751a86df45b1f8eb5f58cd47fe  mutants-t006s9land.py
83711aa3a2f3ed24223ec97448ff50e58acd6cf951dbcdf92a1f92bd89848a6d  port-quick/exits.txt
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  port-quick/mypy.out
7ab5a309d1a2f9c388231b7cf16c9dc877fc04f05a9e083c9af7fdd26ccd3f5a  port-quick/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  port-quick/ruff.out
f0faa4696e7285595aa4d4dab2e587ecb9f9fbb9071b1566f6a37b6b7f319ea5  port-quick/ruff.result
847efc0f506ee032e375d7667196135c0751227c0af784e114a1044e1c93b307  port-quick/tests.out
1886208431f859049b3c81dfcff9a598696334fdc6ee2d023cef3a27cf2d41e8  port-quick/tests.result
```


## 落地分支审核第 1 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审 `3a365cd4..64878147`：6 高 6 中，没有低级。十二条都成立，先写会失败的用例再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | 图片任务不挂在存入上，撤销存入（一次存两篇，第一篇已结构化、第二篇还在等抓取时）以后它照样抓取、写新版本，回收站里的资源也加 `revision` | 任务挂在结构任务所属的存入上（`ingestion_id`），与存入的其他任务一起撤销；存入已撤销时不排 |
| F02 | 高 | 计数与请求不在数据库里核对租约，计数等待期间失租仍计数、发请求；重定向不经发送钩子 | 计数的事务锁任务行、核对 `jobs.STILL_HELD`；每个请求与重定向经 `fetching._leased` |
| F03 | 高 | 图片地址可以是视频，正文照读 | `fetching.UNWANTED` 与 `links.video_page`，同抓取网页（D09） |
| F04 | 高 | 同键版本是 `candidate`、`rejected` 时也直接设为当前版本 | 尝试时看到就失败（`version_not_validated`），写回时看到就作废（下一次尝试失败） |
| F05 | 高 | 复用同键版本时把这一次的图片登记到它名下，它的正文里并没有 | 复用只设为当前版本，不登记 |
| F06 | 高 | 50 MiB 只算这一次收下的，不是每资源 | 版本已归档的图片（每张一次）加上收下的，尝试与写回时都算 |
| F07 | 中 | 写回用连着版本一起 `FOR UPDATE OF r` 的语句，READ COMMITTED 下等锁期间版本换了就读不到行，什么也不写 | 先单独锁资源的行，再读版本 |
| F08 | 中 | 管理员重试失败的结构任务时，与已排的图片任务争当前版本 | 有还在进行的结构任务时图片任务不抓不写；每次结构任务结束都按“接在最新的图片任务后面”的键再排一个 |
| F09 | 中 | 计数等待不算在 `FETCH_TIME` 里 | 计数事务的锁等待以剩余时间为上限，计数以后重算剩余时间 |
| F10 | 中 | 按会话时区归月 | 用 `fetching.COUNT`（UTC 的月份），与抓取网页同一条语句 |
| F11 | 中 | 写回用 `now()`，等锁以后资源时间可能倒退 | `statement_timestamp()`，同结构任务 |
| F12 | 中 | 排队用例分不出版本来源（结构任务没写新版本），回收进程结束的路径没测 | 结构任务写出新版本的排队用例；回收进程结束的用例；用例核对键、存入 |

提交：`dd49825e`（ADR-070 第 1–3 条、验收与代价，docs/29 第五十二批）、`5e969ac0`（`imaging.py`、`structuring.py`、`tests/security/test_images_job.py`）。

**复现**（`reports/runtime/t006s9-land/r1-repro/`，`backend/` 的修复暂存在 stash，跑完还原）：
- `before.out`：18 failed, 29 passed。其中 4 个（F04、F05、F06 的用例与改写过的已归档用例）因为 `queue()` 多了一个参数，以 `TypeError` 失败，不是缺陷本身的复现，这几条由变异体证明；撤销的用例那时还是一次存一篇，以 409 失败；
- `before-f01.out`：改成一次存两篇以后的撤销用例，2 failed（`['succeeded'] == ['cancelled']`）。

**新用例与改写的用例**（`tests/security/test_images_job.py`）：
- 排队：结构任务写出新版本时载荷仍是它的输入版本，键 `…:after:none`，挂在那次存入上；失败的、回收进程结束的也一样（F01、F12）；
- `test_the_images_job_is_cancelled_with_its_save`（2 个：能删除与只能存入的调用方；F01）；
- `test_images_wait_for_a_structure_job_an_administrator_retried`（2 个：运行以前、抓取期间；F08）；
- `test_a_run_again_on_the_same_version_uses_the_version_there`（F05）、`test_a_key_held_by_a_version_not_validated_fails_the_job`（2 个，F04）、`test_the_images_a_version_archived_count_in_max_total`（F06）；
- `test_a_lease_the_database_no_longer_holds_sends_no_request_more`（2 个：被接走、被撤销；F02）、`test_an_image_that_is_a_video_is_neither_asked_for_nor_read`（3 个，F03）、`test_a_count_that_waits_past_fetch_time_counts_and_asks_nothing`（F09）、`test_the_write_back_waits_for_the_resource_and_reads_its_version_after`（F07、F11）；
- 失租的用例改用 `jobs.claim` 领真实的任务。

**变异与检查。** `MUT=mutants-t006s9land-r1.py check.sh <head>`：第 9 片原来的 43 个（12 个按修复后的写法改了匹配的文字，去掉的规则不变；“不复用”拆成尝试时与写回时两个），加本轮 20 个，每条修复至少一个（F10 是共用的 `fetching.COUNT`，在抓取网页的用例里测）。

**第一次检查**（`reports/runtime/t006s9-land/check-5e969ac0/`，2026-12-20 09:57–10:40Z）：ruff、格式、mypy 通过；单元、合同与内容安全用例 2988 个通过；树干净。变异体 63 个中 55 个按断言失败杀死，8 个存活。存活的都是一条规则在两处各查一次、一处掩盖另一处，或者用例没走到的竞态路径，规则本身没有错；为每一个补了用例，不改产品代码：

| 变异体 | 为什么存活 | 补的用例 |
|---|---|---|
| 第 9 片：两张之间不看心跳 | 每个请求写出以前 `_leased` 还会核对，心跳丢了也发不出请求；差别只在多计了一次 | 失租的用例核对计数：`fetch_requests` 只多了发出的请求数 |
| 第 9 片：收下的不累加 | 写回时还按 `MAX_TOTAL` 再算一次，多收的被写回丢掉 | `taken_of` 记下尝试交给写回的图片：只有 a、c，没有放不下的 b |
| F02：计数以后不核对租约 | 随后 `_leased` 发现租约不在，请求照样发不出；差别只在多计了一次 | 数据库不再认租约的用例加“被接走、有回复”：计数不多 |
| F04：写回采用不是已核对的同键版本 | 尝试时没有同键版本、写回时才有的情形没有用例 | 抓取期间同键版本出现、是 `candidate`：写回作废，下一次尝试失败（`version_not_validated`），资源、版本与原件照旧 |
| F05：复用时登记这一次的图片 | 同上，复用只在写回时发生的情形没有用例 | 抓取期间同键版本出现、已核对：设为当前版本，它的登记与原件不变，`revision` 加一 |
| F06：尝试时只算这一次的 | 写回时再算一次，多收的被丢掉 | 已归档的图片计入：尝试只交 c 给写回 |
| F06：写回时只算这一次的 | 尝试时已经按版本算过；写回时换了当前版本的情形没有用例 | 抓取期间当前版本换成归档了更多的那个：尝试收下 a，写回放不下、什么也不写 |
| F09：计数的等待不从这张图片的时间里扣 | 没有等得够久、让剩下的时间不够一张图片的用例 | 计数行被锁 1.5 秒（`FETCH_TIME` 2 秒），图片要 1 秒：请求发出、超时，图片仍缺 |

用例：`test_the_images_kept_add_up_to_max_total_at_most`、`test_the_images_a_version_archived_count_in_max_total`（改写）、`test_a_lease_lost_while_fetching_writes_nothing`、`test_a_lease_the_database_no_longer_holds_sends_no_request_more`（加一种）、`test_what_the_count_waited_is_off_the_image_s_time`、`test_a_version_the_key_gets_while_fetching_is_made_current_as_it_was_made`、`test_a_version_not_validated_the_key_gets_while_fetching_fails_the_job`、`test_the_write_back_counts_what_the_version_current_then_archived`（新），提交 `96687027`。

**第二次检查**（`check-96687027/`，2026-12-20 11:17–12:07Z）：ruff、格式、mypy 通过；2993 个用例通过；变异体 62 个以断言失败杀死，“F06：写回时只算这一次的”仍然存活。原因在我写的用例：尝试读的是第一个版本，它的键已经有第一次运行写出的版本，尝试照第 1 条直接复用、什么也不抓，写回走的是复用，没有走到算空间的那一段；用例照样通过，只是没有测到它说的事。改正（`cfccc034`）：先把第一次运行写出的版本从键上挪开（`pipeline_version` 改为别的值，同 `keyed_while_fetching`），站点不再有 b.png，再用 `taken_of` 核对尝试确实收下了 a。改正以后在本机单独套上这个变异体跑了一次这个用例，以断言失败（当前版本不再是归档了 b 的那个；输出没有留存，以下面的检查为准）。

**第三次检查**（`check-cfccc034/`，2026-12-20 12:49–13:39Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净：ruff、格式、mypy 通过；2993 个用例通过（`-W error`）；变异体 63 个全部以断言失败杀死，每个都跑完 53 个用例。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r1-hashes.txt`）：

```
8eb50c2d4ee03554e38c4b02494e8ab8cb6da966ffa20905341bb19a6c921358  check-5e969ac0/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-5e969ac0/format.out
b1559735edd4cbadf842cef3d0ae37369052f0587aa6371a71b1367a6588e390  check-5e969ac0/format.result
cfd909190eba0956b9abb7536f091e5adf9fec3622822672fe35bb09a1981449  check-5e969ac0/head.txt
e8f2f7e0c7e044417075379c4722dcfafbec87d1fa91a3db9b858b6b4038726f  check-5e969ac0/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5e969ac0/mutants.out
4e962ca2b0d326da56767b3ea9238163e3cc5c01db1c2fd4dc73362c5f3cd37c  check-5e969ac0/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-5e969ac0/mypy.out
3596e1daa41ff123d55b7a56fe20c0657644f9bf543a156be761ec1c4f38be7f  check-5e969ac0/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-5e969ac0/ruff.out
5cafef0c16257f932d1095a6a1ccb25cfbca492eea95e2dc9dccf48a407bdbf6  check-5e969ac0/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5e969ac0/status-after.txt
a84f9554013169ae3dd390b594f5c733add9d6a8c5e3e9163fdbf79df7a40f9a  check-5e969ac0/tests.out
24c5a2a6beddb0f55a95f8d17c361573e54e9b6d9e82768b3688f95be777f90c  check-5e969ac0/tests.result
7eb3cbf4bb497f9feb5a8e1be473d0bec8c0d2fdfd38e806101d1422c0c1b9f7  check-96687027/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-96687027/format.out
dfab17a03d914476714503a65dc49c704d09af3a7ccb93bd55514c8ca0f8c6b6  check-96687027/format.result
4d4618718befd826e53ae06c14b263e664d9836c281e711a845e0e9aec8a25bc  check-96687027/head.txt
ee9d8bc866e0d2c12383d88fcc5a65f8933f1c6ae1a946e9e480f9f9f6d1fcbe  check-96687027/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-96687027/mutants.out
8252b447808f83335cd6f8c4913c7dee242da00945042163136f0c215c565311  check-96687027/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-96687027/mypy.out
99b7b3c6ddd6f20d754d0134b153b347f0503c9f86b65db402619dd2fbe85689  check-96687027/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-96687027/ruff.out
282bae11ede343b0fee319b20585dca416e2654ebbf29959667b0cbbf5c04748  check-96687027/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-96687027/status-after.txt
e9cc5b781a40ee9083a556ff499b35091422d8c82f2da7e52978f30152a0053b  check-96687027/tests.out
391936c3277ef84160884924c35d7420765055e6781cc7dd52173ce01361d408  check-96687027/tests.result
173f545b11cc68bc7989a3435610ebd22a5654b88c76d4cddf544a091d7de00f  check-cfccc034/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-cfccc034/format.out
ecea67971590689cdd5d8305ce26c65256145b61056983add10ff9df4bc3389f  check-cfccc034/format.result
3f5c0267e4a1e7aee8dc17273c4a9ca021617a647c14a7bf2be9e96dd1bd71ff  check-cfccc034/head.txt
b66f36cb1911cfc516a6f64a74b172d397545e580f3cd58c911854259ba36fb3  check-cfccc034/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-cfccc034/mutants.out
ff7902f68dd7b32f37835c009eaff6e7b6326ad8065a1ae3b00ca10044c8552d  check-cfccc034/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-cfccc034/mypy.out
4bf4ee342936fc5588f248c0ce6a1bfef178574a90a6df23a1554cb25bf60f5a  check-cfccc034/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-cfccc034/ruff.out
e6bd513a5d1e19e9f41b7be4b710c8284d8de07ec37aeb944c05a11a25325f6a  check-cfccc034/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-cfccc034/status-after.txt
4eb8258d41589666fcb79b69572e852c9d9a5aa120fe33b951c1ed77c7f53400  check-cfccc034/tests.out
1587d0afb8085355beb6eae05dd53d17d12d818d198de9b292bc06ab7769bf13  check-cfccc034/tests.result
12a47050daea8fe54619057e4371e7fb721f547b8430309517e5186ea3f5104b  mutants-t006s9land-r1.py
c8aa418e79efd92ec755bbd756bf0ef8198f2a5895827766b20d1117d319758d  r1-after/exits.txt
21f384c0cbb472fe204e7f18a33535a0f37dcfda0e19bbd000c2618b54c382a9  r1-after/images1.out
72792c1ed27901d7ee61fc8fd88fa8763d7833974dbb71de9dc71073e83d4f47  r1-after/images1.result
97268ca9db8beef3ba506dc0c756059371454e4d415308ceb73ef290e135c653  r1-after/images2.out
588d7f67f423986dcc4775e30447ba18f9150b4113cfa50e43879256a6ce6a94  r1-after/images2.result
fe6adb19c5ce1bc4066c84a66691e41ccdaf533cfa106962e11e7abae85e2828  r1-after/images3.out
e127b5fd727f9382ffe8990d7aa7606aa1f618a30eafcc7e28dc53f09e1e80cf  r1-after/images3.result
807f7f1f39baefb2f7303678fc3b18cf783c56bbd5538b59dcbbadd0f116251c  r1-repro/before-f01.out
764ebb1292ceb766b086ec35770f08368c0f2eb5f682cb19103dca2ecd6bdad8  r1-repro/before-f01.result
db46503fd879f327d260413e10804685635bb4807068a87fc087b893adce88c7  r1-repro/before.out
9c8e4b818464532c1df6dd92fcd9c8b4a39565a7f641d0b482d867666a32dc83  r1-repro/before.result
c629904b6dd65fe70e15add663f3e479b393b9765d9ae4557885e8d8cff417cd  r1-repro/exits.txt
6c4624d1a9fe22a6bb951ed75ecbfab8080a206dda6c000586e57d3905e94588  r1-repro.sh
2beb67b23186919d9611bcc358c5312d413238e6eccc79e35df5cae2ab0cb8e9  r1-repro-k.sh
c3f4a462b3fb986ead48dbb15412c29b5b587df47a7f0f2e42ec26a6f2c6d707  r1-repro-tree.txt
f1ee78dc8944821ee385942bcd0e3ef60ed19adf258f3431de629d9acc88a2ef  r1-repro.log
9e42e9f02f538eda1f75f3be28c77d8f61ff0097b4f023a8c25a72e317785c1f  r1-repro-f01.log
c8f9d5a85df64c7f563b6dc024af6748708e4e37575324af411de161e2694e53  r1-survivors/exits.txt
c3a004bb633110623f6a18938bbefbfafa54e3d31ae1aadc2fe1c97213da63ad  r1-survivors/images-job.out
64d3f54e27c5710b59672fcd016c8796a0454779cae54cd614cba8d4f4af870f  r1-survivors/images-job.result
91f4b4a6dcea87325359506beca7481e52e43264b93589086915122db8513038  review-r1.out
e54bd96c8e52bdcc3581e65926af2f66027cf3bf5d5f92fd28fedbd25efb24b8  review-r1.sh
cf75f12aeda280c8cb1fbbfb72ae138d6a83275a4eeb0e87a401557fc4d6e365  review-r1/codex.log
39dad3878002a4eec8e2b147050e39176ad9059a9a60f5649626b8bc0955d497  review-r1/meta.txt
7909d6fd8a7c5bb5d475419716d235ce68f0477e7e487d31d7af8b961a423d30  review-r1/prompt.md
df9686b4f589ae26cee77b702cb8e34c9b909bac8a15aa52799bbba478aae0d7  review-r1/review.json
```
