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


## 落地分支审核第 2 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 1 轮的修复 `dd49825e`、`5e969ac0`、`96687027`、`cfccc034` 与记录 `377254ba`：3 高 6 中，没有低级（第 1 轮 12 条高、中，这一轮 9 条）。九条都成立。F01–F06 先写会失败的用例再修；F07–F09 是用例缺口，原来的代码是对的，用例由变异体证明能分辨。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | 撤销不动已失败到底的图片任务，管理员在撤销以后重试它，它照样抓取、计数，还可能给回收站里的资源写新版本 | 尝试一开始就看所属存入：已撤销时什么也不做，任务成功 |
| F02 | 高 | 图片写回先锁资源、写完才锁任务的行；撤销先锁存入与全部任务、再锁资源，两边互等 | `jobs.JobType.first`：结束任务的事务一开始先锁所属存入的行（`FOR SHARE`），与撤销同一个顺序 |
| F03 | 高 | 结构任务没有写回就结束时（没有模型、预算用完、最后一次尝试没有回答或抛错），先锁住自己的行，排图片任务时引用存入要等撤销，撤销在等这个任务的行 | 同上：结构任务也登记 `first`，无论怎样结束都先锁存入；回收进程也先锁（等待有 `REAP_LOCK_TIMEOUT` 的上限） |
| F04 | 中 | 写回只读一次结构任务的状态，读过以后管理员还能重试失败的结构任务 | 写回在锁资源以前，先锁这份资源可能还在进行或被重试的结构任务的行（失败的也锁），持有到提交；锁到资源以后再读一次状态 |
| F05 | 中 | 计数事务的 `lock_timeout` 只在进入时设一次，两次等待各自不超过它、合起来超过时照样计数 | 每一次等锁以前按那时还剩的时间重设上限 |
| F06 | 中 | 计数事务只看数据库里的租约；心跳先放弃时照样计数、建连接 | 计数事务提交以前在任务行的锁下也看心跳；计数以后、请求以前再看一次 |
| F07 | 中 | 结构任务重试的用例只测了排着的，没有运行中、等再试、等连接器的 | 三种状态，各在图片任务开始以前与抓取期间 |
| F08 | 中 | “不写”的用例分不出写回抛错（任务改为再试）与正常结束 | 两个总额用例与计数超时用例断言任务成功、没有错误码；计数超时用例前面先收下一张图片，写回照样保留它 |
| F09 | 中 | 视频用例的站点一次发出整份 PNG，分不出读了正文再丢掉的实现；没有核对请求顺序 | 新用例：站点只发回复头与正文开头，之后等抓取器继续读或断开，断言它在正文放出以前就断开；直达与重定向各自的请求顺序 |

提交：`f5cdf7bc`（ADR-070 第 1–3 条、验收与代价，docs/29 第五十二批），`e1047606`（`jobs.py`、`imaging.py`、`structuring.py`、`tests/security/test_images_job.py`），`5d0800b5`（存活变异体的用例，见下面的检查）。

**没有照做的建议。** F01 的建议里还有“写回时也在存入锁下复核”。没有加：所属存入撤销时，运行中的图片任务一起撤销、租约清空，写回的最后一步因此作废；撤销又在锁存入的行时等写回提交（第 1 条的顺序）。写回看到“已撤销、任务仍在运行”的情形不会出现，加了也没有用例能走到。

**`jobs.py` 的改动。** `JobType.first` 只在结束任务的事务里取（`complete`、`fail`、`block` 经 `_write_then`，`fail` 原来不带写回时直接锁任务行的那条路也改走它；回收进程在 `REAP_LOCK_TIMEOUT` 之内取）。心跳（`renew`）不取，`_holding` 只剩心跳用。结构任务的写回原来在 `_noted` 里自己锁存入，现在由 `first` 统一取，`_noted` 只锁任务行。

**复现**（`reports/runtime/t006s9-land/r2-repro/`，`imaging.py`、`jobs.py`、`structuring.py` 取 `f5cdf7bc` 时的样子，跑完还原，树干净）：`before.out` 12 failed, 14 passed，12 个都以断言失败：F01 两个（又请求了一次 `/p.png`）、F02（写回没有等存入的行）、F03 五个（结构任务的四种结束与回收进程都没有先取存入的行）、F04（管理员的重试没有等写回）、F05（两次等待合起来超过时限照样计数）、F06 两个（心跳放弃以后照样计数、照样请求）。通过的 14 个是 F07–F09 的用例与沿用的撤销用例：原来的代码就是对的，它们补的是用例缺口，由下面的变异体证明能分辨。

**新用例与改写的用例**（`tests/security/test_images_job.py`）：
- `test_an_images_job_of_a_cancelled_save_an_administrator_retries_does_nothing`（2 个：能删除与只能存入的调用方；F01）：一次存两篇，第一篇的图片任务因存储不可用、唯一一次尝试用完而失败到底，撤销，管理员重试它；不再请求、不计数、不存、版本数不变，资源照撤销以后的样子（能删除的调用方撤销时进了回收站），任务成功；
- `test_the_images_write_back_takes_its_save_s_row_first_as_a_cancel_does`（F02）：抓图期间另一个事务锁住存入的行，写回等它；那时任务的行与资源都能不等待地锁到（`SKIP LOCKED`）；撤销提交以后写回作废；
- `test_a_structure_job_s_end_takes_its_save_s_row_first_as_a_cancel_does`（4 个：没有模型、预算用完、最后一次尝试没有回答、最后一次尝试抛错；F03），`test_the_reaper_takes_a_structure_job_s_save_s_row_first`（F03，回收的锁等待上限在用例里放宽到 10 秒，让等待看得到）；
- `test_images_write_nothing_while_the_retried_structure_job_is_under_way`（6 个：运行中、等再试、等连接器，各在开始以前与抓取期间；F07）；
- `test_an_administrator_s_retry_of_the_structure_job_waits_for_the_images_write_back`（F04）：写回存图片时管理员重试结构任务，重试等写回提交，等的时候结构任务仍是失败；之后结构任务不问模型、不写版本；
- `test_the_count_s_two_waits_together_are_within_fetch_time`（F05），`test_a_lease_given_up_while_the_count_waits_counts_nothing`、`test_a_lease_given_up_as_the_count_commits_asks_for_nothing`（F06）；
- `test_a_video_s_body_is_not_read`（3 个：直达、重定向、视频网站的页面；F09）；原来一次发出整份 PNG 的视频用例保留；
- 两个总额用例与 `test_a_count_that_waits_past_fetch_time_counts_and_asks_nothing` 断言任务成功、没有错误码，后者前面先收下一张图片（F08）；
- 撤销的两个用例共用 `two_pages_one_failed`。

**变异。** `reports/runtime/t006s9-land/mutants-t006s9land-r2.py`：第 1 轮的 63 个（6 个按这一轮改写的地方改了匹配的文字，去掉的规则不变：时限、两张之间的心跳、计数、计数事务的租约、计数的等待上限），加本轮 16 个，每条修复至少一个：撤销的存入照样抓（F01）；图片任务、结构任务不登记 `first`，结束任务的事务不先取，回收不先取（F02、F03）；不锁结构任务的行、不锁失败的、只读不锁（F04）；两次等待共用一个上限（F05）；计数事务不看心跳、计数以后不看心跳（F06）；只等排着的结构任务，运行中、等再试、等连接器的各去掉一个（F07）；计数等锁超时照样抛出（F08）；读了视频正文再按类型丢掉（F09）。检查脚本 `check-r2.sh` 比原来多跑任务队列、撤销、抓取网页与探测的用例（`jobs.py` 改了）。

**第一次检查**（`reports/runtime/t006s9-land/check-e1047606/`，2026-12-20 14:30–16:23Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；3523 个用例通过（`-W error`）；变异体 79 个中 78 个以断言失败杀死，每个都跑完 74 个用例；“第 9 片：两张之间不看心跳”存活。原因：本轮 F06 让计数事务在任务行的锁下也看心跳，心跳已放弃就回滚；去掉两张之间那一次以后，下一张的计数照样开始、随即回滚，提交的计数、请求与写出的东西都和原来一样，用例只核对这些，分不出来。差别在于失租的任务还去等、去锁工作区的计数行与任务行（最多等到 `FETCH_TIME` 用完）。规则本身没有错，补用例、不改产品代码（`5d0800b5`）：失租的用例在引擎上挂 `before_cursor_execute`，断言心跳放弃以后没有执行任何读写 `usage_counters` 的语句。

修复以后先跑了图片任务的用例（`r2-after/`）：74 个通过。

**第二次检查**（`check-5d0800b5/`，2026-12-20 16:43–16:47Z，只改了用例，所以只跑这些项）：ruff、格式、mypy 通过；图片任务的 74 个用例通过；那个存活的变异体（`mutants-t006s9land-r2s.py`：第 2 轮的脚本只留这一个，判定不变）以断言失败杀死：心跳放弃以后执行了 `INSERT INTO usage_counters …`。开始与结束时树干净。其余 78 个在第一次检查里已经以断言失败杀死，那些用例没有改。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r2-hashes.txt`）：

```
c1473c4f58b968f53e07a8bfc1dbdf64f35f21451c12d386a070a36c95654db8  check-e1047606/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-e1047606/format.out
16365648629f02805178db3636948f49fd6d0f176ad0e92c09fe6697041a29c7  check-e1047606/format.result
009ef2e4e05c69859014154e0ee37d08ec7363a02ecb7444f6546089f9248723  check-e1047606/head.txt
9e2ace69e212171411231990fa10b114dd2e28243e5f520668e0ed71d62b7e36  check-e1047606/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e1047606/mutants.out
dd9fea042abb950c19da897fabbef5689d7fae7ac6a72d85820d6d87a8b97f41  check-e1047606/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-e1047606/mypy.out
cc6e1fc4244f722f923cb62c658a2b930531965c3ed1cb95c5bd652f3136c436  check-e1047606/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-e1047606/ruff.out
04394a4a1fe74da80bf7437b70154c3c4980c9eae53e1687ebecc0f9696d36df  check-e1047606/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e1047606/status-after.txt
cda372b49066114df2010f4e8c2c8c7d49fc9cd1f12b29fca007bff51c645d21  check-e1047606/tests.out
c896f1748109d1a9d3ab3239930046a0db49ae8acff44ec565dc06da04b08690  check-e1047606/tests.result
2fc413d17deae6e3545550746693e103ae684878fda3f7126c24c639a066b6e4  check-5d0800b5/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-5d0800b5/format.out
2f87c44019054661e5f687575d73b0dc9ecc3670f6b7ec3d7c6475ec0eec148f  check-5d0800b5/format.result
c840fa23bb5b13ddd87d7174de063df7f547588504e46d74999ce4506cabdffe  check-5d0800b5/head.txt
8c8d153d3b12da47979ac5a27ce5dcc241fd36daa216028b91a713504316c81b  check-5d0800b5/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5d0800b5/mutants.out
e8e541de8a7d9854295035578f516f11ba24c4fbebccd5767355605b71437f92  check-5d0800b5/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-5d0800b5/mypy.out
5a6f9f23450d3e29c2084235066de947983a2922130d1f64f231c05b7fa4ed83  check-5d0800b5/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-5d0800b5/ruff.out
0eec07912525d687f28724b4842e4002da34fb4f3c64732a0eced51cc5e9d6b0  check-5d0800b5/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5d0800b5/status-after.txt
8cc3d8012653194d6fcf061288ce2b70e917da67d2f80a5f074adef5728bde91  check-5d0800b5/tests.out
abe4debf7d0346c38bf9514d0a2224c3f90c8a9dbd490f726465985cbd0e9055  check-5d0800b5/tests.result
252a7e52842452ea80cd1a529d6eebc093ffa62fd815748b578d4dbcfb9bb6e2  r2-repro/before.out
f43c83abee0d5f325687fa6552523c96a53f93b9cb3d64c4d5fbcf702060fc57  r2-repro/before.result
5740efc0c4eafa6b4892e72d285d4c3c9df1728664e00cf7e0317722814a2de6  r2-repro/exits.txt
3bbb47138e23e79fac8603eae357794349d1dbe7d0467d4553b4c43609b95349  r2-repro/tree.txt
b8a6360b0a1dc9f98c6ce0d46e81d383f1d8007363e51c752da22bbcb28f932d  r2-after/after.out
18f69a16ddef9abfb5db3aa3d89e50e07c6240a4a1d74bdf06360f0d559c4bb1  r2-after/after.result
59bbf09ef7479e96a030d21c3f1fb2efc4d4f44bb3f8a864f7275999ec87f899  r2-after/exits.txt
7d2cb799148f842fb0d37f7fe447c75a487b3549be2ba57b379e4acfc23bc3d0  mutants-t006s9land-r2.py
7cee509a7042afbbc49d646f80e41987bcbc226c6f1aece9e930e69ecb3e1862  mutants-t006s9land-r2s.py
0748a3b7349afd4d930494e6ca301f42fcac881cb5ec9745d7f7aa184e7d8abe  r2-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r2-repro.log
f18211b3fb55158c1fa41af905e2cd7fe287a1fee7be96ecb3d1878dab008b2e  check-r2.sh
70f9289fc843bd7a8a5406eaa4f45fd5a76358d5a0460245cc5d42aee82c0070  check-survivor.sh
1cc2a2e6feb90e9ac277775e48740d68bf1ed3c1671f015ad885be20efcc064c  review-r2.out
8b18e84787803faa36ee599589c593c85585805b44fb4204edf67aefc25321c2  review-r2.sh
eda78fd720abc84a19b2c1c6320341a7bf5f226512de17474483408fd1284a59  review-r2/codex.log
14c34380fc092b3c0b2713b82524d0c7f8d2222c9098f8f5fbb47b3971b2eb36  review-r2/meta.txt
856409b03d8416010ea1dca103bf635321129bc740496cb7f1d9898af5971cbf  review-r2/prompt.md
68e068d6f1f402410f924b4e7fb0fee48338059bc9743a4ddfe4e8de135b05ac  review-r2/review.json
```

## 落地分支审核第 3 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 2 轮的修复 `f5cdf7bc`、`e1047606`、`5d0800b5` 与记录 `f17798fe`（`reports/runtime/t006s9-land/review-r3.sh f17798fe`，基线 `3a365cd4`；原始结果在 `reports/runtime/t006s9-land/review-r3/`）：1 高 4 中 1 低（高、中合计第 1 轮 12、第 2 轮 9、这一轮 5）。六条都成立，逐条对着代码与 PostgreSQL 的锁语义核实过。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R3-F01 | 高 | 写回在等存入的锁以前核对租约，锁到以后不再核对；撤销提交时任务已撤销，写回照样调用 `storage.put` 把图片写进存储，事务回滚撤不掉已写的文件（ADR-048 第 5 条） | 有 `first` 的类型，锁到这些行以后再核对一次租约，才做写回 |
| R3-F02 | 中 | 计数事务的等锁上限至少 1 毫秒：时间已经用完、锁又能立刻拿到时，计数照样提交，随后因为没有时间不发请求，多计一次 | 每次等锁以前与提交以前看剩下的时间，用完了就回滚（`_Late`）；`_counted` 交回提交以前剩下的时间，计数了就按它请求，提交本身的时间不再扣 |
| R3-F03 | 中 | 没有写回的 `fail` 原来先锁任务的行、再在锁下核对；第 2 轮改成先做一次不加锁的核对，没有 `first` 的类型也受影响：同一租约的续租已更新、未提交，旧期限刚过时，失败被当成失租丢掉 | 没有写回时照原来的顺序：先取 `first` 的行，再锁任务的行，由最后那条语句在锁下核对 |
| R3-F04 | 中 | F04 的用例在存图片时才暂停，那时结构任务与资源都已锁住，分不出两把锁的先后 | 新用例：抓取期间另一个事务锁住结构任务的行，写回等它，等的时候资源的行用 `SKIP LOCKED` 拿得到，放开以后照常写回 |
| R3-F05 | 中 | 慢回复的用例都把 `FETCH_TIME` 设得比单张的 `TIMEOUT` 短，去掉单张时限分不出来 | 新用例：`TIMEOUT` 1 秒、`FETCH_TIME` 10 秒，第一张 2 秒才回复、不收，第二张照常收下 |
| R3-F06 | 低 | 说明称回收进程的每个事务都先取 `first`；批量转入等待再试的那一句只锁任务的行 | 模块说明、`First` 的注释与 ADR-070 限定为回收进程结束最后一次租约过期的任务的事务 |

**更正第 2 轮记录。** 第 2 轮记录“没有照做的建议”一段说，写回看到“已撤销、任务仍在运行”的情形不会出现，加复核没有用。这个说法不对：写回不需要看到那种状态。它在撤销以前核对过租约，然后等存入；撤销提交以后，写回拿到锁，没有再核对就开始存图片，到最后那条语句才被拒绝，那时文件已经写进存储（R3-F01）。所以复核放在锁到存入以后、写回以前，不在写回里面。

提交：`cb937387`（ADR-070 第 1 条、第 2 条第 3 步、验收与代价，docs/29 第五十二批，MANIFEST），`f95c0857`（`backend/app/jobs.py`、`backend/app/imaging.py`、`tests/security/test_images_job.py`、`tests/integration/test_jobs.py`）。

**`jobs.py` 的改动。** `_first` 交回这个类型有没有要先取的行。`_write_then`：核对租约，取 `first` 的行；取了就再核对一次，再做写回，最后锁任务的行。`_ending`（只有 `fail` 用）：有写回时同 `_write_then`；没有写回时先取 `first` 的行，再锁任务的行，不在锁以前核对。没有 `first` 的类型，`complete`、`block`、`fail` 的语句与第 2 轮以前完全相同。

**复现**（`reports/runtime/t006s9-land/r3-repro.sh f95c0857`：用例照 `f95c0857`，`jobs.py` 与 `imaging.py` 取 `cb937387` 时的样子，跑完还原，树干净）：`r3-repro/before.out` 5 failed, 6 passed，5 个都以断言失败：F01（撤销提交以后 `storage.put` 照样调用了一次，存的是 a.png）、F02 三个（计数行或任务行锁到时用完：照样计数，没有请求；提交时用完：计数了却没有请求）、F03（`fail` 在锁以前核对，读到旧期限，抛出 `LeaseLost`，没有记下失败）。通过的 6 个：F04、F05 的用例（原来的代码就是对的，用例缺口，由变异体证明），以及按名字一起选中的结构任务四种结束先取存入的用例。修复以后先跑了图片任务与任务队列的全部用例（`r3-after/`）：241 个通过。

**新用例与改写的用例：**
- `test_the_images_write_back_takes_its_save_s_row_first_as_a_cancel_does`（R3-F01）：加上 `storage.put` 一次也没有调用；
- `test_the_time_running_out_within_the_count_counts_nothing`（2 个：计数行锁到时、任务行锁到时用完；R3-F02）：把 `imaging` 用的时钟换成可以拨快的，在那条语句执行以后拨过 `FETCH_TIME`；不计数、不请求、图片仍缺、任务成功；
- `test_a_count_committed_as_the_time_runs_out_is_asked_for`（R3-F02）：在计数事务提交时拨过 `FETCH_TIME`；图片照样请求、收下，计数一次；
- `tests/integration/test_jobs.py::test_a_failure_with_no_write_back_waits_for_a_renew_under_way_and_is_recorded`（R3-F03）：管理连接以同一租约更新期限、不提交，等已提交的期限过去，再调用 `fail`；它等续租提交，记下 `retry_wait`；
- `test_the_images_write_back_takes_the_structure_jobs_rows_before_the_resource_s`（R3-F04）；
- `test_each_image_has_its_own_time_within_fetch_time`（R3-F05）。

**变异。** `reports/runtime/t006s9-land/mutants-t006s9land-r3.py`，87 个：第 2 轮的 79 个，6 个按本轮改写的地方改了匹配的文字（时限、两张之间的心跳、计数的等待上限与从单张时间里扣、两次等待共用一个上限、计数超时照样抛出；去掉的规则不变），“结束任务的事务不先取”改为两处一起去掉；加本轮 8 个：锁到 `first` 的行以后不再核对（F01）；等锁以前不看时间、提交以前不看时间、计数以后重新量时间（没有就不请求）（F02）；没有写回的失败在锁以前核对、不先取（F03，前者跑任务队列的用例）；先锁资源再锁结构任务（F04）；单张的时间就是 `FETCH_TIME` 剩下的（F05）。判定同前。检查脚本 `check-r3.sh` 同 `check-r2.sh`，变异体的总时限放宽到 12000 秒。

**第一次检查**（`reports/runtime/t006s9-land/check-f95c0857/`，2026-12-20 17:23–19:32Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；3529 个用例通过（`-W error`）；变异体 87 个中 85 个以断言失败杀死，每个都跑完它那组用例（图片任务的 79 个；F03 那一个跑任务队列的 162 个）；两个存活：
- “第 2 轮 F05：两次等待共用一个上限”（只在计数行以前设 `lock_timeout`）。第 2 轮的用例让任务行的等待超过计数行留下的时间：原来靠第二次等待超时、计数回滚来分辨。本轮 F02 在提交以前再看一次时间以后，这个变异体等到任务行放开、拿到锁，提交以前看到时间已经用完，照样回滚：提交的计数、请求与写出的东西都一样，分不出来。差别在于它等过了 `FETCH_TIME` 的终点（最多多等计数行用掉的那一段）。
- “第 3 轮 F02：等锁以前不看时间”。时间在计数行上用完以后，它照样以 1 毫秒的上限去锁任务行，再由提交以前那一次看时间回滚，结果也一样；差别是时间已到还开始一次等待。
规则本身都没有错，补用例、不改产品代码（`9634b2ed`）。两个用例都看计数发出的语句（引擎上的 `after_cursor_execute`，按应用的 `text()` 语句认）：
- 新增 `test_the_job_s_row_s_wait_has_what_the_counter_s_left`：计数行拿到时把 `imaging` 的时钟拨过 `FETCH_TIME` 的一半，断言任务行那次等待的 `lock_timeout` 小于一半、计数行那次大于一半；图片照样请求、收下，任务成功。
- `test_the_time_running_out_within_the_count_counts_nothing` 加一条断言：时间用完以后计数不再发出任何语句（计数行上用完：只有设上限与计数两条；任务行上用完：再加上限与任务行两条）。

**第二次检查**（`check-survivor-r3.sh 9634b2ed`，`reports/runtime/t006s9-land/check-9634b2ed/`，2026-12-20 20:03–20:09Z，只改了用例，所以只跑这些项）：ruff、格式、mypy 通过；图片任务的 80 个用例通过；两个存活的变异体（`mutants-t006s9land-r3s.py`：第 3 轮的脚本只留这两个，判定不变）都以断言失败杀死，每个都跑完 80 个用例：“两次等待共用一个上限”让任务行那次等待的上限是 299999 毫秒，不小于一半的 150000，任务行以前也少发了一次设上限；“等锁以前不看时间”在计数行上时间用完以后照样设上限、锁任务行。开始与结束时树干净。其余 85 个在第一次检查里已经以断言失败杀死；这次改的两个用例只加了断言、新增了一个，没有去掉原来的断言。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r3-hashes.txt`）：

```
5c8e57e72258127c9ccd3ff44d5a69c0299b68dea573376f1ef4e31111eeff56  check-f95c0857/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-f95c0857/format.out
95fa1169f3bfcaaf102dac09f1e7b7c94a3fa08d492f08b8107852c16ee63bb6  check-f95c0857/format.result
c35966448ac8a744886b665f2471478571604b7327f38ff3e474ce5eb5193d1d  check-f95c0857/head.txt
0455234a08327e58f5319c45ae39f8ba60db8b1ab314991705417146c347269a  check-f95c0857/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-f95c0857/mutants.out
bf62f92288edfbf517e7ddac3943d16e9ef3a659fb22ed809c2ed4a031569bdb  check-f95c0857/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-f95c0857/mypy.out
fe1415987d968dca201350d1ce9f2c85725e962a1332b49d25e55e7166a82648  check-f95c0857/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-f95c0857/ruff.out
84b6aed29cdeb951340c9ccc93cd27e218ddee5b684f83a20bdecb8cbdf5ed68  check-f95c0857/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-f95c0857/status-after.txt
0017247d56c6947cf1c135d746b71842d26e6b9d8658d628ea1a8866ef326ca9  check-f95c0857/tests.out
b75cceeb141c0d9af3dbf698dc49900228e3cd2ed6d275fea29e48ff140e250c  check-f95c0857/tests.result
5c55a81c89c4bd423c2e588ad440fc851f7014fef0a3f5bfe0e7d0b5cb7c2644  check-9634b2ed/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-9634b2ed/format.out
f2d37f2d1493ede107b8d847d74ea3c2e8d826222ae4df7cc6a31068d833c9e1  check-9634b2ed/format.result
956c9eac1047a90490787341ecb2f604f16409aaf14575000026b8ff41897cda  check-9634b2ed/head.txt
6d09f90cef8032259f0b38aef598b811879b79734a131d7df952109b1b3526a9  check-9634b2ed/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-9634b2ed/mutants.out
b10e809c741831553f296c0cf201b061f7ca86ef2c5c3378156b67546dea129b  check-9634b2ed/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-9634b2ed/mypy.out
3596e1daa41ff123d55b7a56fe20c0657644f9bf543a156be761ec1c4f38be7f  check-9634b2ed/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-9634b2ed/ruff.out
e7d8f7409d2f59f5cf6ab832ace234bff568f42df8945a950fc42eb3a92d2895  check-9634b2ed/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-9634b2ed/status-after.txt
4a83e719dea26ef960b9b8fb2c3ed241e726e2e818373b33fcd12d4f6d07c6e0  check-9634b2ed/tests.out
f6dc7d97bd149bf8e71af82309d0dcf4d959194c18876f0b5212cca6a3901c90  check-9634b2ed/tests.result
de6dc2ede214d53b3b3075ed4b91b804f00a55ba057041605e7f6d8cf802cb57  r3-repro/before.out
d6b5f80a5632d3a2faf2067cb284658b9b2b0780b46037625f7c3abb2f67d24b  r3-repro/before.result
805d7429bf644d48c870a32d216eb1833ffdefca208da56b568cfb6b1a02daad  r3-repro/exits.txt
6926617afc6108219fff8e36a6defaccb61257893c546b042df6f34001c16ef1  r3-repro/tree.txt
c6e68e182c4b7fe5971533d34dfa8326a929e3716cb92a8e2e19d782bb2a96c9  r3-after/after.out
bfe6a2326c329b9055167150654710dae03dd5fc770468f76724eff028e07b67  r3-after/after.result
8b67fe99849039683b84204e15417a82ecdb062a5f60e037a4cdf8bf2bd4d5f8  r3-after/exits.txt
28d47c33ab0e38b77e82c379a33ec12ad97dae7fede9f2e0e13e4c9ec6ce6ae6  mutants-t006s9land-r3.py
73624e8a7a768c1e4037afa5bad9dd2c01f47e1809ba07575cf5af0a96d4f344  mutants-t006s9land-r3s.py
54ec13a4b3c96b2fd74615bb3f218d3a34410564b9b6987e606cb3132ebfe6a1  r3-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r3-repro.log
3e8bd0e1de091c7b7fc12d91fd34243c49d085e82accbed3811531e700a97344  check-r3.sh
ecdefaade1d49cc09da4ec83591f86518d5a02d422fbc0d067b7cbf8edba69b8  check-survivor-r3.sh
49a26448cac4252343cb9863702b210c4371fa5dd99a8eebdbda58213b4f6144  review-r3.out
521997a6270fb61c1dd44ffd0fb2970c488d27c64df2264a3c38d6aef9b7dd64  review-r3.sh
3f2bd2cec23b2a9681f0dcd7134d6ce97dd38b99156f6330dde6776e60447d7a  review-r3/codex.log
bbfa8a1f96daa545b2cfaeb0f1e3b11272e1c57e0a65a566174be39d8b739edd  review-r3/meta.txt
e7ac8d4d114348411111a9ce9aa93c723a9fc44d5c2a0fa92743dbf24ba39c7d  review-r3/prompt.md
530d729127c942a9ffa95c9df3d48933c3bb28793f07868f08949a402d69d056  review-r3/review.json
```


## 落地分支审核第 4 轮（2026-12-20）

`reports/runtime/t006s9-land/review-r4.sh c57c90e1`，基线 `3a365cd4`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s9-land/review-r4/`。结论 changes_requested：1 高 3 中 1 低（高、中合计 4；前三轮 12、9、5），没有跟进项。五条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R4-F01 | 高 | 写回在 `LOCK_STRUCTURING` 或 `LOCK_RESOURCE` 上等待时，管理员单独撤掉图片任务（`admin_job_action` 只锁任务的行）并提交；写回放开以后不再核对租约，照样 `storage.put`，数据库事务回滚了，文件留在盘上 | 取完写回可能等的锁（结构任务、资源）以后、存任何东西以前，锁任务的行，核对数据库里的租约与心跳（`_still_held`：`jobs.LOCK`、`jobs.STILL_HELD`、`lost`），不在了就 `LeaseLost`，什么也不存 |
| R4-F02 | 中 | 设 `lock_timeout` 本身是一次往返；回来时时间已经用完，照样开始等计数行或任务行 | 设好上限以后再看一次时间，用完就 `_Late` 回滚，不发取锁的语句；多等的最多是设上限那一次往返（写进 ADR-070 第 2 条第 3 步） |
| R4-F03 | 中 | 提交时限的用例只在提交时拨钟，分不出请求拿到的是不是扣过任务行等待以后的余量 | 用例在任务行拿到以后拨钟，记录传给 `_got` 的 `timeout`：只有一个，大于 0、不超过余量，小于 `imaging.TIMEOUT`；提交时再拨钟不影响它 |
| R4-F04 | 中 | 续租竞争的用例只用没有 `first`、`ends` 的类型 | 用例按 `test_fetch`、`test_first`（声明 `first`）、`test_first_ends`（`first` 与 `ends`）三种参数化，断言失败的事务确实在等续租持有的行，再核对失败的状态与 `first`、`ends` 被调的次数 |
| R4-F05 | 低 | 第 3 轮记录说时间用完以后计数“不再发出任何语句”，用例只认设上限、计数、任务行三种语句 | 用例的注释已改；记录见下面的更正 |

**更正第 3 轮记录。** 上面第 3 轮“第一次检查”里 `test_the_time_running_out_within_the_count_counts_nothing` 那一条说“时间用完以后计数不再发出任何语句”，说多了：用例只看设上限（`LOCK_WAIT`）、计数行（`COUNT`）、任务行（`LOCK_JOB`）三种语句；时间在任务行上用完的那一支照样发 `jobs.STILL_HELD`，不在断言里。准确的说法是：时间用完以后不再设新的上限、不再请求下一个行锁。第 3 轮的文字保持原样，以这里为准。

**修复的提交**：`6c6b500e`（ADR-070 第 1、2、3 条与代价、验收、影响的文件，docs/29 第五十二批“审核第 4 轮补”，MANIFEST），`8a73d389`（`backend/app/imaging.py`、`tests/security/test_images_job.py`、`tests/integration/test_jobs.py`）。

**新用例与改写的用例**：
- `test_an_administrator_s_cancel_while_the_write_back_waits_for_the_resource_stores_nothing`（R4-F01）：另一个事务锁着资源的行，写回在等它；管理员撤掉图片任务并提交；放开以后 `storage.put` 一次都没调，版本不变；
- `test_a_lease_given_up_while_the_write_back_waits_for_the_resource_stores_nothing`（R4-F01）：写回等资源时心跳放弃了租约（`lost`，数据库里租约还在）；写回抛 `LeaseLost`，什么也没存；
- `test_the_time_running_out_within_the_count_counts_nothing` 改为 4 个参数（计数行的上限设好时、计数行拿到时、任务行的上限设好时、任务行拿到时，时间用完）：断言发出的语句正好到那一步，之后不再设上限、不再请求行锁（R4-F02，R4-F05 的注释）；
- `test_a_count_committed_as_the_time_runs_out_is_asked_for`（R4-F03）：任务行拿到时把时钟拨到只剩 10 秒，提交时再拨过 `FETCH_TIME`；`_got` 只被调一次，`0 < timeout <= 10 < imaging.TIMEOUT`；
- `tests/integration/test_jobs.py` 的 `test_a_failure_with_no_write_back_waits_for_a_renew_under_way_and_is_recorded` 按三种类型参数化（R4-F04），断言等过（`waited`）与 `first`、`ends` 的调用次数；
- 撤销存入的用例（第 3 轮 F01）加一条：写回从没发出 `LOCK_STRUCTURING`。本轮 F01 以后，第 3 轮 F01 的变异体（写回不先等存入）会被后面的 `_still_held` 接住，结果相同；这条断言让它仍能分辨。

**复现**（`reports/runtime/t006s9-land/r4-repro.sh 8a73d389`：用例照 `8a73d389`，`backend/app/imaging.py` 退回 `6c6b500e` 时的样子，只跑本轮新增与改动的用例，跑完还原，树干净）：`r4-repro/before.out` 4 failed, 11 passed，4 个都以断言失败：R4-F01 两个（管理员撤销时照样存了图片，`[(b'\x89PNG…',)] == []`；心跳放弃租约时没有抛 `LeaseLost`，`[] == [LeaseLost]`）、R4-F02 两个参数（计数行、任务行的上限设好时时间用完，照样请求了那一行的锁：`['wait', 'time up', 'counter']`）。通过的 11 个：R4-F02 另两个参数（拿到行以后时间用完，原来就对）；R4-F03 的用例（用例缺口：原来就把扣过两次等待的余量交给请求，由变异体证明）；R4-F04 的三个参数（用例缺口，`jobs.py` 本轮没改）；撤销存入的用例（加的断言原来就成立）。修复以后先跑了图片任务与任务队列的全部用例（`r4-after/`）：248 个通过。

**检查**（`MUT=mutants-t006s9land-r4.py check-r3.sh 8a73d389`，`reports/runtime/t006s9-land/check-8a73d389/`，2026-12-20 20:54–23:26Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；3536 个用例通过（`-W error`）；变异体 93 个全部以断言失败杀死，每个都跑完它那组用例（图片任务的 84 个；F04 与第 3 轮 F03 那两个跑任务队列的 164 个），没有存活、没有出错。93 个是第 3 轮的 87 个（照本轮的代码改写了一处：设上限以前看时间的那一处，去掉的规则相同）加本轮 6 个：R4-F01 三个（写回在资源的锁以后不核对、只看心跳不看数据库里的租约、只看数据库里的租约不看心跳），R4-F02 一个（设上限以后不再看时间），R4-F03 一个（请求拿到的是任务行等待以前的余量），R4-F04 一个（有 `first` 的类型没有写回的失败先查租约再等锁）。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r4-hashes.txt`）：

```
4fba9527429651689198c3813c54aa5e7fdaedee5a78a0ffa45ad46da4421408  check-8a73d389/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-8a73d389/format.out
9a4b0fd364de767c1998f158e1042c834f6342695ea44c24eb8faceefb01aa2f  check-8a73d389/format.result
862d19c13b18c9bf1bffe6f35e40a43800379617b66ed4f80c7d3b8fbb94b68d  check-8a73d389/head.txt
8846b1ecd025baac3bc7b1710b50baea3d3220c5928a3b03ae43114dc23796e4  check-8a73d389/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-8a73d389/mutants.out
f3ad7fb4e87ab102c50069a056ccb38b7603d232fe19c2f33e604f0a8eefa921  check-8a73d389/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-8a73d389/mypy.out
8e247849aea3d305ace039d46e6b1e978e08c36b6371ea0ea5d2b23cf4731a4f  check-8a73d389/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-8a73d389/ruff.out
b2b0c2b75f0ef2144718cc647ac1d2c9cbb4715ab016e5d53830343a6e8073f7  check-8a73d389/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-8a73d389/status-after.txt
1180252e3cbb4b1e6ecc7a9f052f9d5cd82fd1560e5306de6c7e1d4b137647c0  check-8a73d389/tests.out
c09984557f944b63f19ba85b0722db855fbbf17ab3d9f90968aa6f47be8a032f  check-8a73d389/tests.result
bf4d7d1333c9d61c0b738e429cbfad0eefe5d96e15d78832f852b20fdf5acf81  r4-repro/before.out
856d76309829fe8848e4324fc702cc36bd2c800d8cc627431014c3df10028a47  r4-repro/before.result
d844932ab2986f9b70089786514ca310073c8288f01cae2a1f421a314df9b516  r4-repro/exits.txt
00bc268fe097321454182f61bebacfff13c6d8e9ac1559e177cb940d37e49514  r4-repro/tree.txt
1fa2238afaf142d7ec9ffbfce351b2c37e0b3f7b7bab2fb84584414eabf0c384  r4-after/after.out
5bea5032828c106efa374999cc22e33dec3abf90a152ef5190cd04e1fac5a947  r4-after/after.result
76cbde145ebc1aaccc335a9b6cc25360a7e38d8c85488bfddede967685fbe6e7  r4-after/exits.txt
751ef2f68f2d3595d5b5bf8a4e1eab3b77a83cac563c5e6af10894125d4d5109  mutants-t006s9land-r4.py
0848297d8f479eb6ec313063da630f4e3bf041ee89be9bde6e9680b8d00367bc  r4-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r4-repro.log
3e8bd0e1de091c7b7fc12d91fd34243c49d085e82accbed3811531e700a97344  check-r3.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-8a73d389.log
270fe07e400f4f6ee4138b830976df85522e9959e3188988b16a9437e149b973  review-r4.out
214736400af503477aba24400b3ea9da9a31507d9efbdbb3b947560b28d8fadd  review-r4.sh
54edd296bdded66e4b5912224958b47959e71c517c1d867734be8c5453284c1b  review-r4/codex.log
d03582cdc7dc951f94c52709a2f0240a20737bf9a870846bd1a382889a290d8b  review-r4/meta.txt
f81fb4e65a820555cef6476c3520292131d2b1c5ab6bcf988e75c640e87644d6  review-r4/prompt.md
1aa2c126e8d68331ec6a25dbaf64e74883c29d0d5bc00073d489cff6f7d3a36b  review-r4/review.json
```
