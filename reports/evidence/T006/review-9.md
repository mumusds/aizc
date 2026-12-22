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

## 落地分支审核第 5 轮（2026-12-20）

`reports/runtime/t006s9-land/review-r5.sh 37aa7397`，基线 `3a365cd4`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s9-land/review-r5/`。结论 changes_requested：1 高 3 中 1 低（高、中合计 4；前四轮 12、9、5、4），1 条跟进。按停审规则（本轮 ≥ 上轮 ≥ 上上轮）：4 ≥ 4，但 4 < 5，不停。五条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R5-F01 | 高 | 第 4 轮让写回锁到资源以后就以 `FOR NO KEY UPDATE` 持有任务的行，直到提交。心跳续租也要这把锁，于是存图片期间续不了租；`storage.put` 可能要等别的事务的 `artifacts` 行，等过租约期限，心跳就放弃租约（`lost`），后面的图片照样存，最后整个事务回滚，文件留在盘上。这是第 4 轮修复带来的回归 | 任务的行改用 `FOR KEY SHARE`（`HOLD_JOB`）：管理员的操作（`admin_job_action` 用 `FOR UPDATE`）仍要等写回提交，心跳的续租（`FOR NO KEY UPDATE`）不用等。每存一张图片以前再看一次心跳，放弃了就 `LeaseLost`，不再存 |
| R5-F02 | 中 | `lock_timeout` 按每一次取锁分别计时：计数的语句可以先等计数表的锁、再等计数行，两次都不超过上限，加起来却超过剩下的时间；之后看时间能回滚计数，但多等的时间收不回来。`ai/probe.py` 的说明里早就写过这一点 | 每条会等锁的语句同时设 `lock_timeout` 与 `statement_timeout`，用同一个上限（`BOUND`）。语句被自己的上限取消，算时间用完：回滚，不计数、不请求。上限还没到就被取消的（例如运维用 `pg_cancel_backend`）照原样抛出 |
| R5-F03 | 中 | 管理员撤销的用例在放开资源以前就已经提交，只核对租约、不锁任务的行也能通过，分不出写回到底锁没锁任务的行 | 新用例让撤销在写回等资源时锁住任务的行、先不提交，再放开资源：写回在任务的行上等撤销，撤销提交以后什么也不存。另一条用例在写回存图片时探测任务的行：按心跳的方式锁得到，按管理员的方式锁不到 |
| R5-F04 | 中 | 续租竞争的用例只记下有没有调用 `first`，断言都在续租提交以后，分不出 `first` 是在锁任务的行以前还是以后取的 | `first` 记下调用时续租是否已经放开；断言它在任务的行以前取，也就是在续租提交以前 |
| R5-F05 | 低 | 第 4 轮记录的复现写“4 failed, 11 passed”，列出的通过项只有 7 个；另外把第 3 轮 F01 的变异体写成“写回不先等存入” | 见下面的更正 |

**更正第 4 轮记录。**
- 第 4 轮复现的筛选词 `takes_its_save_s_row_first_as_a_cancel_does` 还选中了结构任务的四个参数（`test_a_structure_job_s_end_takes_its_save_s_row_first_as_a_cancel_does`：没有模型、没有预算、最后一次没有回答、最后一次抛错）。这四个是第 2、3 轮的用例，本轮没有改，修复以前也通过。通过的 11 个就是记录列出的 7 个加上这 4 个。
- 第 3 轮 F01 的变异体是“锁到存入以后不再核对租约”（`R3-F01 the lease not checked again once the rows first are taken`），不是“写回不先等存入”。新加的断言（写回从没发出 `LOCK_STRUCTURING`）分辨的就是它。
- 第 4 轮的文字保持原样，以这里为准。本轮的复现用 `-rA` 列出每个用例的结果。

**跟进项**（不在第九片里改）：`backend/app/fetching.py` 的 `_leased`（网页抓取与图片的每个请求、重定向都走它）设好 `lock_timeout` 以后直接等任务的行，没有像本片的计数那样再看一次时间，也只设了 `lock_timeout`。它是 T006 第 5–7 片已经落地的代码，另开任务核对。

**修复的提交**：`c0b76333`（ADR-070 第 1、2、3 条与代价、验收，docs/29 第五十二批“审核第 5 轮补”，MANIFEST），`ccf3f4e1`（`backend/app/imaging.py`、`tests/security/test_images_job.py`、`tests/integration/test_jobs.py`）；检查以后补的 `7be3d292`（只改 `tests/security/test_images_job.py`，见下面的检查）。

**新用例与改写的用例**：
- `test_an_administrator_s_cancel_under_way_as_the_write_back_takes_the_job_s_row_is_waited_for`（R5-F03）：写回在等资源时，管理员的撤销锁住任务的行、先不提交；资源放开以后，写回在任务的行上等撤销；撤销提交以后，`storage.put` 一次也没调，任务是撤销，版本不变；
- `test_the_heartbeat_renews_while_the_write_back_stores_and_an_administrator_waits`（R5-F01、F03）：写回存图片时，另一个连接对任务的行试 `FOR NO KEY UPDATE NOWAIT`（心跳续租的锁），拿得到；试 `FOR UPDATE NOWAIT`（管理员的锁），拿不到；图片照常存下，任务成功；
- `test_a_lease_given_up_while_an_image_is_stored_stores_no_other`（R5-F01）：两张图片，存第一张时心跳放弃租约；第二张不存，`LeaseLost`，不写版本；
- `test_a_count_that_waits_for_the_table_then_the_row_ends_by_its_bound`（R5-F02）：剩下 3 秒。另一个事务以 `SHARE` 锁住计数表 1.5 秒，再一个事务一直锁着计数行；计数的语句在 3 秒到时被取消（57014），不再等满一次计数行的 `lock_timeout`（55P03）；不计数，返回 `None`；
- `test_a_count_cancelled_before_its_bound_is_past_is_raised`（R5-F02）：计数等计数行时被 `pg_cancel_backend` 取消，时间还剩很多：照原样抛出；
- `tests/integration/test_jobs.py` 的 `test_a_failure_with_no_write_back_waits_for_a_renew_under_way_and_is_recorded`（R5-F04）：先取行的两种类型，`first` 调用时续租还没放开；
- 计数的三个用例（`test_the_time_running_out_within_the_count_counts_nothing`、`test_a_count_committed_as_the_time_runs_out_is_asked_for`、`test_the_job_s_row_s_wait_has_what_the_counter_s_left`）改为认 `imaging.BOUND`，原来认的是 `fetching.LOCK_WAIT`，断言不变。

**复现**（`reports/runtime/t006s9-land/r5-repro.sh ccf3f4e1`，在 `ccf3f4e1` 上把 `backend/app/imaging.py` 换回 `c0b76333`（修复以前）的样子，只在文件末尾补上用例引用的两个名字：`BOUND = fetching.LOCK_WAIT`（旧代码发出的设上限语句）与 `QUERY_CANCELED = "57014"`，旧代码里什么也不用它们；跑完恢复，工作树干净）：`3 failed, 11 passed`，退出码 1，三个失败都是断言：
- `test_the_heartbeat_renews_while_the_write_back_stores_and_an_administrator_waits`（R5-F01）：旧代码以 `FOR NO KEY UPDATE` 持有任务的行，按心跳的方式锁不到；
- `test_a_lease_given_up_while_an_image_is_stored_stores_no_other`（R5-F01）：旧代码存图片之间不看心跳，没有 `LeaseLost`（`assert [] == [LeaseLost]`）；
- `test_a_count_that_waits_for_the_table_then_the_row_ends_by_its_bound`（R5-F02）：旧代码只设 `lock_timeout`，计数行又等满一次以后才失败（`55P03`，不是 `57014`）。

通过的 11 个（`-rA` 逐个列出）：R5-F03 的 `test_an_administrator_s_cancel_under_way_as_the_write_back_takes_the_job_s_row_is_waited_for`（旧代码以 `FOR NO KEY UPDATE` 取任务的行，也要等管理员的 `FOR UPDATE`：F03 说的是用例分不出，不是代码错）；R5-F04 改写的 `test_a_failure_with_no_write_back_waits_for_a_renew_under_way_and_is_recorded` 的三个参数（`jobs.py` 本轮没有改，F04 也是用例分不出）；R5-F02 的 `test_a_count_cancelled_before_its_bound_is_past_is_raised`（旧代码遇到任何取消都抛出）；改为认 `imaging.BOUND` 的计数用例六个（`test_the_time_running_out_within_the_count_counts_nothing` 四个参数、`test_a_count_committed_as_the_time_runs_out_is_asked_for`、`test_the_job_s_row_s_wait_has_what_the_counter_s_left`）。F03、F04 能不能分辨，由下面的变异体看。

**检查**（串行队列任务 `11-sd-s9-r5`，再加 `11-sd3-s9-r5s`；每一步在限内存的作用域里跑，全部 `oom_kill=0`）：
- 修复后的相关用例（`reports/runtime/t006s9-land/r5-after/`：`tests/security/test_images_job.py`、`tests/integration/test_jobs.py`）：`253 passed`，退出码 0；
- `check-r3.sh ccf3f4e1`（`reports/runtime/t006s9-land/check-ccf3f4e1/`，2026-12-21T00:44Z–04:17Z）：`ruff check`、`ruff format --check`、`mypy` 都是退出码 0；单元、合同与内容、任务相关的安全、集成用例 `3541 passed`，退出码 0；
- 变异体（`mutants-t006s9land-r5.py`，101 个：第 4 轮的 93 个，其中 5 个按本轮改写的代码改了写法，要去掉的规则不变；本轮新加 8 个）：100 个跑完，98 个由断言杀死。没有杀死的三个：
  - `R4-F01 the heartbeat not looked at there` 存活：本轮每存一张图片以前看一次心跳，原用例只有一张要存的图片，由那一处挡住，分不出写回在任务的行下面那一次；
  - `R1-F09 the count waits without bound` 超时（ERROR，不算杀死）：本轮“先等表、再等行”的用例在测试自己的线程里锁着计数行，直到计数返回；计数没有上限就一直等；
  - `R5-F04 a failure with no write-back takes the job's row before the rows first` 没跑：整个变异测试 12000 秒的上限先到了。它被截断时，`backend/app/jobs.py` 还是变异的样子，留在工作树里（`status-after.txt` 为 ` M backend/app/jobs.py`），核对差异正是这个变异体以后用 `git checkout` 恢复。
- 只改用例的提交 `7be3d292`（`tests/security/test_images_job.py`）：写回等资源时放弃租约的用例加一个参数，同一个键已有经过验证的版本（照原样设为当前，没有图片要存），这时只有任务的行下面那一次看心跳能挡住；“先等表、再等行”的用例改由单独的线程锁计数行，计数返回或超过期限约 10 秒就放开。
- `check-survivor-r5.sh 7be3d292`（`reports/runtime/t006s9-land/check-7be3d292/`，05:00Z–05:08Z）：`ruff check`、`ruff format --check`、`mypy` 都是退出码 0；`tests/security/test_images_job.py` `90 passed`；上面三个变异体（`mutants-t006s9land-r5s.py`，同一个脚本筛出这三个，判定不变）都由断言杀死：没有上限的计数在 `test_the_time_running_out_within_the_count_counts_nothing` 等用例上断言失败（90 个都跑完）；不看心跳的由新参数 `[the key's version]` 杀死（`assert [] == [LeaseLost]`）；R5-F04 由 `test_a_failure_with_no_write_back_waits_for_a_renew_under_way_and_is_recorded` 杀死（164 个都跑完）。跑完工作树干净。

- 前 98 个里，有 4 个在 `ccf3f4e1` 上的失败用例包括 `7be3d292` 改过的两条之一（`R1-F07 the resource not locked`、`R2-F08 a count past its time raises`、`R5-F02 no statement bound, lock_timeout only`，最后一个只由“先等表、再等行”的用例杀死，`R5-F02 a cancel by the bound raised`）。这 4 个在 `7be3d292` 上重跑（`mutants-t006s9land-r5t.py`，同一个脚本筛出这四个；`reports/runtime/t006s9-land/check-7be3d292-b/`）：串行队列任务 `11-sd4-s9-r5t`，2026-12-21T05:53Z–06:21Z，限内存的作用域里跑，峰值约 216 MiB，`oom_kill=0`，跑完工作树干净（`status-after.txt` 为空）。4 个都由断言杀死，每个都跑完 90 个用例：`R1-F07` 由两个参数 `[an image to store]`、`[the key's version]` 杀死（`assert [] == [LeaseLost]`），还有 `test_the_write_back_waits_for_the_resource_and_reads_its_version_after`；`R2-F08` 与 `R5-F02 a cancel by the bound raised` 由“先等表、再等行”的用例（`assert ['57014'] == [None]`）、`test_a_count_that_waits_past_fetch_time_counts_and_asks_nothing` 与 `test_the_count_s_two_waits_together_are_within_fetch_time` 杀死；`R5-F02 no statement bound, lock_timeout only` 由“先等表、再等行”的用例杀死（`assert ['55P03'] == ['57014']`）。

合起来：101 个变异体都由断言杀死，其中 94 个在 `ccf3f4e1` 上判定，7 个在 `7be3d292` 上判定。另外 94 个在 `ccf3f4e1` 上的失败用例都不是 `7be3d292` 改过的那两条。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r5-hashes.txt`）：

```
4ac218323e4a0ed3abdc0e26f82e68264b136a1f536f71d79cb527b0011dff1d  check-7be3d292-b/exits.txt
b1304467a12691adffee6dc260f04aa385fe0208525bd3a07d1bc22d6417edec  check-7be3d292-b/head.txt
e0b02e4a12cc708b37b1ada597f6a71febdcc861bf1740d1233f6c49b64fc71e  check-7be3d292-b/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7be3d292-b/mutants.out
2e3f7d8fd51404934172ffee22cddf39cf38e7ab031b6886122351f53331efa3  check-7be3d292-b/mutants.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7be3d292-b/status-after.txt
e231ea5c3f15b4288934fb1bc8ec46ff7dd92e145e6ab32232ef73b2429a2075  check-7be3d292/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-7be3d292/format.out
2882eb3c560588193def112650c6b6db81f529fb2a205eb717c6903733420177  check-7be3d292/format.result
6d682bc1fce9efae9bdb8598053ae35db782b9b6e2946052430842eff41a7dbc  check-7be3d292/head.txt
995a448990d70a799cf75e64eb9a9c78a6f35fad1ae0a0deadb533d0f57ed673  check-7be3d292/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7be3d292/mutants.out
92c051c47f00f10435e08ceb21d88751931c846d5514df225cc23e2da78da5bc  check-7be3d292/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-7be3d292/mypy.out
4be1edf1fe857e42b22e57a39991605ad7ff6fa8b2a75c74fe824eadfdc08d6f  check-7be3d292/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-7be3d292/ruff.out
b25efaf8c62ed3464217d200a126486348be7936679e4c9315e1474e49bf849a  check-7be3d292/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7be3d292/status-after.txt
a9ccc26ad5e3762c186f5d625e8ab0f3b549551e467caa759b4fef999d430982  check-7be3d292/tests.out
cc3ceed752d2fc7b03e13e281659c646b72cd24ce89df1ed4594cf67db276a23  check-7be3d292/tests.result
4373eb80735382da725a5f5f2d570ccddc1b796b17beb33973f59c5154a18806  check-ccf3f4e1/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-ccf3f4e1/format.out
eec4647b52da86378002ab09e291f88d8aab569152b84397d7284b2b149ed031  check-ccf3f4e1/format.result
8911544cd4825c7fa9d81df4af4dabf306184285f5eb0f39c5a7e0572cdbb27a  check-ccf3f4e1/head.txt
620620b87e4020a0f8e9b43b0f28da4cfbb96e1a13124e152fb07f35f7534b6f  check-ccf3f4e1/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-ccf3f4e1/mutants.out
bbe2155deafd9db130d9aaf87b7f330a7d6a33a57bc3551f49bc7bc95110e627  check-ccf3f4e1/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-ccf3f4e1/mypy.out
ec6cfddf7d56f88db1f4efbde47f921b53c9b31d648b6703ba6b8607e6c929ad  check-ccf3f4e1/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-ccf3f4e1/ruff.out
ce7d1ec52a78a6ac9658a6028aeaaeffd13ddc0818c1f5141a9ee4a504a1a4da  check-ccf3f4e1/ruff.result
bd801a5428c515d056dfa685cede861be40b2a2acedb933140434e002faa36d5  check-ccf3f4e1/status-after.txt
b6a5555b9e5a8d2e283f4c82124ef36baa01f3884e385bef78ade11348a0578e  check-ccf3f4e1/tests.out
6fca26ce8bb9f91c1777963d1b4b96f930d3473424b2400905c1e5802c4dc118  check-ccf3f4e1/tests.result
d6a95b39c6ab6b568a051f3be2f1d6a69f6fbc09593c04d57489cbfe59df91b4  r5-after/after.out
c83e9ff1342f0532b3b44ee57d35786aa260b9b10f53b534cd11109c9c667c72  r5-after/after.result
d223bcbc4139855c8282350541e115901e9b26040fae3f17b2d4b4e082e83340  r5-after/exits.txt
7324e9a704747fa88d9d39f50603384c5923936f323b8cb4e097bf2e115e4630  r5-repro/before.out
735fe2c24ac54bd05389071dde2ed2880d670638512a6fd0a530ad72fa93c26c  r5-repro/before.result
42c93259248e2d3159eeacea222ed2c0404466f5460dfed733e2b8f52778ec46  r5-repro/exits.txt
726521dcdb48654921d8416ce39f1a0acfe97892f25cdc14b5f470eefb29bd56  r5-repro/tree.txt
b5279e5b2cd403c1629bb16db636b7a9524291e569f3c8cd490189e5aff51dbf  review-r5/codex.log
de9e60d28bf0508b0ed39d070bcb2877f3a80ae180b4425033df251f7c963a5b  review-r5/meta.txt
ec8626cca05bf7f608f9dbd24ab74bc10d61e5502d48e9ae3274f7392303db88  review-r5/prompt.md
2482a11e95cacdc4bc864c7818ebd07671eb09899b9d0cff3dace43ccfb150d0  review-r5/review.json
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7be3d292.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-ccf3f4e1.log
0decc119c652d991ca4a2321926d46f093a1fb253776948df955e685bd201c54  check-survivor-r5.sh
4bd569270a7cdc961de97fec3ea946a8611b77adec901f47fc0de2b250c7a37a  mutants-t006s9land-r5.py
9483e55bbef99e564b1b8ba1d68dd7849ed6a776c41375054b015f64e9284113  mutants-t006s9land-r5s.py
3044703905fa60a9dc76df4bee94cea4c04530e24ad19e16ab92652c27c1f9b4  mutants-t006s9land-r5t.py
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r5-repro.log
8186747ae8c4149f945614dbd09381f0d43d646a8f8bc7bbaf73762d004251d7  r5-repro.sh
1b66da4aebc21181e03d267009c289212cde389fa4cea1a1320bb9a4bd269979  review-r5.out
9a1af02d3e0201f1baba1858ba27b6e4417f217b066c63c6c16d6dedc2f601f7  review-r5.sh
3a12ee3f9e05a83889f786daaabbe93d5fa6acd8b367d8574f5b22ab8484541e  ../queue-s9/11-sd-s9-r5.log
19b3524ab82803fe9cdc6950951c47c98f0128e2fcd9fb7399c665e176379126  ../queue-s9/11-sd3-s9-r5s.log
b8ec64f62a3f7505c0a6d4c8d52e79b350e9e79d99864cc39afa64e1dd3590bc  ../queue-s9/11-sd4-s9-r5t.log
3e8bd0e1de091c7b7fc12d91fd34243c49d085e82accbed3811531e700a97344  check-r3.sh
```

## 落地分支审核第 6 轮（2026-12-21）

`reports/runtime/t006s9-land/review-r6.sh c4acc0fe`，基线 `3a365cd4`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s9-land/review-r6/`。结论 changes_requested：0 高 3 中 0 低。高、中合计 3，前五轮依次是 12、9、5、4、4，另有 1 条跟进。停审规则是“本轮 ≥ 上轮 ≥ 上上轮”，3 < 4，不停。三条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R6-F01 | 中 | 写回先锁这份资源的结构任务的行（`LOCK_STRUCTURING`，`FOR SHARE`），再等资源的锁，锁到资源以后才看有没有进行中的结构任务。抓取期间管理员重试结构任务、另一个 worker 领取以后，写回锁住这个正在运行的结构任务的行，再去等资源。结构任务的心跳续租（`FOR NO KEY UPDATE`）与它的写回都要等到资源放开、写回提交。资源被别的事务锁得比结构任务剩下的租期长时，结构任务失去租约，已取得的模型结果作废、重试。ADR-070 代价里“至多是写回存图片的时间”在这条路径上也不对：这条路径根本不存图片 | `LOCK_STRUCTURING` 改为返回锁到的状态。其中有还在进行的（不是失败的），写回就在这里结束，不再等资源。锁到资源以后对 `STRUCTURING` 的复查保留：锁结构任务以后才排进来的，由它看到。ADR-070 第 1 条与代价照此改 |
| R6-F02 | 中 | 计数的语句被取消（57014）时，是不是被上限取消，原先在 `with engine.begin()` 退出以后才看时钟，那时回滚已做完、连接已归还。运维在上限以前取消，回滚或归还连接慢、跨过了上限，就会被当成上限到了：抓取停下，已取得的图片照样写回，任务成功。这违背 ADR-070 第 3 条“上限还没到就被取消的照原样抛出”。原用例留了 30 秒的余量，分不出这一点 | 在事务里面捕获语句的报错，记下报错返回的时刻（`failed`），回滚以前；按它与上限比较。报错在上限以后、不到一次回程就返回的取消，仍当成上限到了：两者的错误码都是 57014，错误信息随服务器的语言（`lc_messages`）而变，分不出来。这一点写进 ADR-070 第 3 条 |
| R6-F03 | 中 | 等锁上限的用例只认出 `imaging.BOUND` 这条语句，记下它的参数，没有核对数据库里实际生效的 `lock_timeout` 与 `statement_timeout`。把 `BOUND` 改成只设 `statement_timeout`，用例照样通过 | `test_the_job_s_row_s_wait_has_what_the_counter_s_left` 在每次设好上限以后，在同一个连接上读回 `current_setting('lock_timeout')` 与 `current_setting('statement_timeout')`，核对两者都等于当次的上限。上限相同时 `statement_timeout` 总是先到（它从语句开始计时，`lock_timeout` 从开始等锁计时），`lock_timeout` 实际上不起作用；照 ADR-070 两者都设，用例核对两者都设上了 |

**跟进项**（不在第九片里改）：`backend/app/fetching.py` 的 `_leased`（第 195–204 行，网页抓取与图片的重定向都走它）只设 `lock_timeout`，设好以后也不再看剩下的时间。与第 5 轮记下的跟进项是同一件事，另开任务核对。

**修复的提交**：`fe9d1e89`（ADR-070 第 1、3 条与代价、验收，docs/29“审核第 6 轮补”，MANIFEST），`742b4763`（`backend/app/imaging.py`、`tests/security/test_images_job.py`）。

**新用例与改写的用例**：
- `test_a_structure_job_under_way_is_not_held_while_the_write_back_waits_for_the_resource`（R6-F01）：
  - 布置：结构任务因预算用完失败；抓完图片以后，管理员重试它，另一个 worker 领取（运行中，持有租约）；另一个事务锁住资源的行。
  - 写回在结构任务的行上就结束，不等资源。
  - 结构任务续租，什么也不等。
  - 图片任务成功，什么也不写；结构任务仍在运行。
- `test_a_count_cancelled_before_its_bound_is_past_is_raised`（R6-F02）：加参数 `[past the bound]`。剩下 5 秒；计数等计数行时被 `pg_cancel_backend` 取消；回滚的事件睡到上限以后 0.5 秒。照样抛出 57014。原参数改名 `[at once]`，内容不变。
- `test_the_job_s_row_s_wait_has_what_the_counter_s_left`（R6-F03）：两次等待各自读回两项设置，都等于当次的上限。

**复现**（新用例与改写的用例在 `742b4763` 上跑，`backend/app/imaging.py` 换回修复以前 `c4acc0fe` 的；`reports/runtime/t006s9-land/r6-repro/`）：4 个用例，2 个失败、2 个通过（`before.out`，`-rA` 列出每一个）：
- `test_a_structure_job_under_way_is_not_held_while_the_write_back_waits_for_the_resource` 失败（R6-F01）：结构任务的续租在等，`assert []`；
- `test_a_count_cancelled_before_its_bound_is_past_is_raised[past the bound]` 失败（R6-F02）：回滚跨过上限的取消被当成上限到了，没有抛出，`assert [] == ['57014']`；
- `[at once]` 通过：这是原来的用例，改名而已；
- `test_the_job_s_row_s_wait_has_what_the_counter_s_left` 通过：R6-F03 是用例缺口，修复以前的代码已经把两项都设上了，改写的用例在那里照样通过。

两个失败都是断言失败。跑完还原，工作树干净。

**检查**（串行队列任务 `11-sd7-s9-r6`；每一步在限内存的作用域里跑）：- 图片任务与任务队列的用例（`tests/security/test_images_job.py`、`tests/integration/test_jobs.py`，`r6-after/`）：256 个通过。
- `check-r3.sh 742b4763`（`check-742b4763/`，2026-12-21T08:01Z–08:44Z）：ruff、ruff format、mypy 通过，全部用例 3544 个通过。
- 变异体（`mutants-t006s9land-r6s.py`）：从本轮的 104 个（`mutants-t006s9land-r6.py`，有 13 个按改过的代码重写了匹配文本）里取出改动行涉及的 17 个，17 个都被断言杀死（每个都跑了全部 92 个用例），跑完工作树干净。其余 87 个所在的代码本轮没改、用例只增不减，沿用第 5 轮的结论（都被断言杀死）。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r6-hashes.txt`）：

```
445df51f5e4e3ff83b9fab397e4a4765a969fd1c8926955877ea52f50ee3c049  review-r6/codex.log
8da31fe1b099a1eb631f8ccb358b2c452941dc861c74e0091f996946fe4d3ef1  review-r6/meta.txt
d31dbdf0b4ecc1b756f74a0e7f47be0032527ea5d16b363ecf9018b19484c6d7  review-r6/prompt.md
d55c7131483cc137e963a95e629e09701008c2fca06aab4e94bb295a242c6c6e  review-r6/review.json
9d26376008fbff57b92dcc2c015f67710cb8ab087e2ba7d7a7a25877b0433597  review-r6.out
126a06bc0f565826d897b7c1d956c053a7b76a4b87fa4aca412f02ae1b577718  review-r6.sh
8ed81ef7fd2260389505f68eee814fc191aef6e95a4bb808f95de032cbdd6792  r6-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r6-repro.log
5a012b23557f7b74656842de4cebe2eb529271d81dbab5f56fefdece3a8acc55  r6-repro/before.out
8c396a08365640ee7136d71af35ecf8842d3d86f4cfa327cafed339f5cc66218  r6-repro/before.result
1302e9a74cb54ce428baac9655a84a68b2f61e0fda5ae18c83583c40bd9fe913  r6-repro/exits.txt
7de0e2e60b414c6abe21d9e539389b95e7f74391a6e3fb85d062273fe3cde924  r6-repro/tree.txt
1e65b4cc5a8b3f849034f0d98b1c2e7ec4c63b9e0b061864babb5c839df15c7a  r6-after/after.out
3d1894e254955a636d2059ff05ccbc85677213bf87c52d1d275588df547d7272  r6-after/after.result
9ad6e3670df3364d34b229b09635ad9f3cf17a7d6faebba95a12245e765b5398  r6-after/exits.txt
9a5382c348390b02f2985391dc3bd1d6836ab6d67dbec68f8e4f2a9ed4dec53d  mutants-t006s9land-r6.py
b90c61e3ec0583b337cd9b51683fe5f2a8e7584e869b9fafc50157ff4676ddda  mutants-t006s9land-r6s.py
3e8bd0e1de091c7b7fc12d91fd34243c49d085e82accbed3811531e700a97344  check-r3.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-742b4763.log
93d4196cd7dbf177e2f31d7169309dbe07c54652611acc486f48aaf0e47111c6  check-742b4763/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-742b4763/format.out
4672f30c43accca0dcd7b4a22bafe8f3ce40a972c15333f28c68701c6c58f3f2  check-742b4763/format.result
262ab1ea6faed875ee821b88fd6209920c8dfe31bc93367a068840a53afc569e  check-742b4763/head.txt
f3b86fa082216b6d858789cfc935631e95c23dd7163e584e74adb40a3c191b25  check-742b4763/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-742b4763/mutants.out
37113b8a1d7bee463b6e73575c181dec244bc7a93d587b8b28da297919d951bb  check-742b4763/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-742b4763/mypy.out
cdacaa4fce4e94b4eb58e3fa502e08a98df53c3edadad88dac248649f4d90cdf  check-742b4763/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-742b4763/ruff.out
4308eb0895ec9f849cc213020f2c8bc1a7dbe63d45829ecbe13a009d3efa73de  check-742b4763/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-742b4763/status-after.txt
be845fc3d2726f14c77dcbc985e5a20594bdc0441a185df712eb0d7ab84aa057  check-742b4763/tests.out
cb9aee022a65c6209874e115957c3eb33e331b407844dd8c4d56d4638d8dafe7  check-742b4763/tests.result
5dd5d1b1dd578dffa6f8dc7cc9d7d56f29174d11a924d3e596a225e7c9e6af46  ../queue-s9/11-sd7-s9-r6.sh.done
922b0440c201dd3461db96ea2f8b9c19bb43f4d00d96f0d8dbef78ff94597432  ../queue-s9/11-sd7-s9-r6.log
```

## 落地分支审核第 7 轮（2026-12-21）

`reports/runtime/t006s9-land/review-r7.sh b96e1415`，基线 `3a365cd4`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s9-land/review-r7/`。结论 changes_requested：0 高 4 中 1 低。高、中合计 4，前六轮依次是 12、9、5、4、4、3；停审规则是“本轮 ≥ 上轮 ≥ 上上轮”，4 ≥ 3 ≥ 4 不成立，不停；下一轮是第 8 轮（上限）。另有 2 条跟进。五条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R7-F01 | 中 | 写回在还在进行的结构任务的行上结束（第 6 轮 F01），但那把 `FOR SHARE` 锁到提交；`jobs._write_then` 随后还要锁图片任务自己的行（`FOR NO KEY UPDATE`）。管理员这时锁着那一行（`admin_job_action`，`FOR UPDATE`）、还没提交，写回就拿着结构任务的锁等它，结构任务的续租（`FOR NO KEY UPDATE`）与它的写回、结束都要等，超过租期就丢掉模型结果；也与第 6 轮的注释、ADR-070 的代价不符 | `LOCK_STRUCTURING` 改用 `FOR KEY SHARE`，与 `HOLD_JOB` 一样：管理员的操作（`FOR UPDATE`）要等它，结构任务的续租、写回、结束（`FOR NO KEY UPDATE`）不用等；`jobs` 的更新不改键列（`id`、`(workspace_id, id)`、`(workspace_id, dedupe_key)`）。ADR-070 第 1 条与代价照此改 |
| R7-F02 | 中 | `failed` 初值是 `math.inf`，只在里层捕获时才记下时刻。取得连接（连接池的预检查、新连接的角色查询）或提交时报 57014，外层判断直接成立，当成上限到了：抓取停下，已取得的图片照样写回，任务成功，数据库的错误被掩盖 | `failed` 初值改为 `None`，只有计数的语句报错时才记下时刻，才按上限判断；取得连接、提交时的取消照原样抛出 |
| R7-F03 | 中 | `bound` 在设上限以前算，数据库从下一条语句开始才按 `statement_timeout` 计时。设上限那一次往返用掉的时间被算成语句的时间：还剩 5 秒、设上限用了 2 秒，语句在第 5.5 秒被运维取消，实际只运行了 3.5 秒，不可能是它自己的上限，却被吞掉。这超出了 ADR-070 所说只因报错回程而分不出的范围 | 设好上限以后、发语句以前记下时刻，`bound` 从那里加上限算：语句在那以后才发出，它自己的上限只会在那以后取消它。ADR-070 第 2 条第 3 步照此改 |
| R7-F04 | 中 | 第 6 轮 F01 的用例允许写回已经在等资源，只要求结构任务续租成功：从 `LOCK_STRUCTURING` 的条件里漏掉 `running`，写回会等资源，续租照样成功（`FOR SHARE` 只锁到的行），资源放开以后又被 `STRUCTURING` 挡住，用例照样通过。另外，已有的用例都在锁结构任务以前就让它进行，删掉锁到资源以后对 `STRUCTURING` 的复查也没有用例能发现 | 第 6 轮 F01 的用例改为：资源还被锁着时写回就已结束，而且从没发过 `LOCK_RESOURCE`。另加用例：写回锁过结构任务的行以后、锁到资源以前，这份资源排进来新的结构任务；写回锁到资源以后看到它，什么也不存、不换版本 |
| R7-F05 | 低 | 第 6 轮记录把计数取消的规则写成 ADR-070 第 3 条，`fe9d1e89` 实际改的是第 2 条第 3 步；第 3 条是写回 | 见下面的更正 |

**更正第 6 轮记录。** R6-F02 的修复栏“这一点写进 ADR-070 第 3 条”应为“第 2 条第 3 步”。第 6 轮的文字保持原样，以这里为准。

**跟进项**（不在第九片里改）：
- `backend/app/fetching.py` 的 `_leased` 只设 `lock_timeout`，设好以后也不再看剩下的时间（第 5、6 轮已记）。
- `backend/app/structuring.py` 在等资源以前，持有自己任务的行（`FOR NO KEY UPDATE`）：结构任务自己的写回等资源太久时，也可能挡住它的续租。这是已经落地的路径，另开任务核对。

**修复的提交**：`a8c90eca`（ADR-070 第 1 条、第 2 条第 3 步与代价、验收，docs/29“审核第 7 轮补”，MANIFEST），`c2c4da28`（`backend/app/imaging.py`、`tests/security/test_images_job.py`）。

**新用例与改写的用例**（`tests/security/test_images_job.py`）：
- `test_a_structure_job_under_way_renews_and_ends_while_the_write_back_waits_for_its_own_job_s_row`（R7-F01）：管理员锁着图片任务的行、还没提交；写回在结构任务的行上结束，在自己的任务行上等管理员；这期间结构任务续租、结束，都不等；之后图片任务成功，什么也不写。
- `test_a_structure_job_under_way_is_not_held_while_the_write_back_waits_for_the_resource`（改写，R7-F04）：资源还被锁着时写回就已结束；`LOCK_RESOURCE` 一次也没有发出。
- `test_a_structure_job_queued_once_the_write_back_locked_the_structure_jobs_is_seen_under_the_resource`（R7-F04）：发过 `LOCK_STRUCTURING` 以后，另一个事务给这份资源排了新的结构任务；写回什么也不存，当前版本不变，图片仍是 `missing`，图片任务成功。
- `test_a_cancel_of_anything_but_the_count_s_statements_is_raised`（2 个：取得连接时、提交时，R7-F02）：都是数据库自己的取消（`statement_timeout` 设成 1 毫秒，再发一条超过它的语句），照原样抛出 57014，不计数。
- `test_a_count_s_bound_is_counted_from_once_it_is_set`（R7-F03）：设计数行上限的那一次往返用掉 3 秒；运维在从设上限以前算的上限以后 1 秒、从设好以后算的上限以前 2 秒取消计数的语句：照原样抛出 57014，不计数。

**第一次检查发现用例自己的错。** 串行队列任务 `11-sg-s9-r7` 在当时的修复提交 `600bd620` 上先跑复现（`r7-repro/`：4 个失败、2 个通过，与下面相同），再跑图片任务与任务队列的用例（`r7-after/`）：260 个通过、1 个失败，是 R7-F01 新用例最后一条断言（`images_jobs_coded == [("succeeded", None)]`）写错了：结构任务结束时照 ADR-070 第 1 条再排一个图片任务（键接在这份资源最新的图片任务之后），实际是 `[("succeeded", None), ("queued", None)]`；用例前面断言的续租、结束都不等（`meanwhile`）已经通过。改正这条断言（并在说明里写明），并进修复提交（本地，未推送），成为 `c2c4da28`；产品代码没有改。之后的复现与检查都在 `c2c4da28` 上重跑（串行队列任务 `11-si-s9-r7b`）。

**复现**（新用例与改写的用例在 `c2c4da28` 上跑，`backend/app/imaging.py` 换回修复以前 `b96e1415` 的；`reports/runtime/t006s9-land/r7b-repro/`）：6 个用例，4 个失败、2 个通过（`before.out`，`-rA` 列出每一个）：
- `test_a_structure_job_under_way_renews_and_ends_while_the_write_back_waits_for_its_own_job_s_row` 失败（R7-F01）：写回在自己的任务行上等管理员时，拿着结构任务行的 `FOR SHARE`，结构任务的续租在等，`assert (False, [True], True) == (True, [True], True)`；
- `test_a_cancel_of_anything_but_the_count_s_statements_is_raised[checkout]`、`[commit]` 失败（R7-F02）：取得连接时、提交时的取消被当成上限到了，没有抛出，都是 `assert [] == ['57014']`；
- `test_a_count_s_bound_is_counted_from_once_it_is_set` 失败（R7-F03）：运维的取消被当成上限到了，`assert [] == ['57014']`；
- `test_a_structure_job_under_way_is_not_held_while_the_write_back_waits_for_the_resource`（改写）与 `test_a_structure_job_queued_once_the_write_back_locked_the_structure_jobs_is_seen_under_the_resource` 通过：R7-F04 是用例缺口，修复以前的代码这两处都是对的；两条用例能发现的错由下面 R7-F04 的两个变异体证明（都被它们杀死）。

四个失败都是断言失败。跑完还原，工作树干净（`tree.txt`）。

**检查**（串行队列任务 `11-si-s9-r7b`；每一步在限内存的作用域里跑）：
- 图片任务与任务队列的用例（`tests/security/test_images_job.py`、`tests/integration/test_jobs.py`，`r7b-after/`）：261 个通过。
- `check-r3.sh c2c4da28`（`check-c2c4da28/`，2026-12-21T10:34Z–11:34Z）：ruff、ruff format、mypy 通过，全部用例 3549 个通过。
- 变异体（`mutants-t006s9land-r7s.py`）：从本轮的 109 个（`mutants-t006s9land-r7.py`：第 6 轮的 104 个，其中 10 个按改过的代码重写了匹配文本，加上 R7 的 5 个）里取出本轮改动行涉及的、第 6 轮作用域里的、和新加的，共 24 个，24 个都被断言杀死（每个都跑了全部 97 个用例），跑完工作树干净。其余 85 个所在的代码本轮没改、用例只增不减，沿用此前各轮的结论（都被断言杀死）。
- 第一次检查（`11-sg-s9-r7`，`r7-repro/`、`r7-after/`）的结果也一并留存，见上文。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r7-hashes.txt`）：

```
55f5341a08ef7207e62cfab92503785f0d280b79a3a6d7678261598286aec337  review-r7/codex.log
b0b16eef1537148a2fe1ef05802e3bf2c607cbd7ccc716ec24264d862a3c6d80  review-r7/meta.txt
9cda982617f95eb2a1f5f8621eac8231963aea8a0bb30659b0ce2ea259d2821f  review-r7/prompt.md
a65446045f382da47033d699100db5dbeebdb314e6e36a935f6ffdf02bbb8e81  review-r7/review.json
b897dff2f76d7847bb4e8ba067d2920692b10436adfa7e90304d3c9750d245b3  review-r7.sh
189537b30c477960690277a200c38b6af3bf0e1d0800ea8638b8683bf2c4c3cb  review-r7.out
2096bd030b8bb45ff5a04dcddea1bfcde9e2773916081add348aff6413b3b10f  r7-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r7-repro.log
71b3a0435f4a53eb00ce868710674a8d9852a6121b85e160356104e38c540cb8  r7-repro/before.out
00217429bd998e26490b733aa8bfd7ea04c5b614e4c9f21f274e995d881d6c70  r7-repro/before.result
f42d7fe783869c2d6931e04cdf16c210746742f251fe2cbc3fa9e2e3acbd62d1  r7-repro/exits.txt
60752bb11b2db8858d676e09e26f55364c15775e96e73fbfe9ab1f7b1fcac329  r7-repro/tree.txt
f1baea04e9167a5c3cafa702f934b31d5892031023bd75d0fd8fbfda3e27db01  r7-after/after.out
c71793b0b25eef84d4254133e094fe7d9c4e0a5be6cd4e7c0438bbb2b0a6b2b3  r7-after/after.result
62f8c7d267837d5ad95c51862044a705628474adb5c71a017037aeda1139057f  r7-after/exits.txt
41c11a437029fe0bfbf2a6f5cede649b3e1a61d0fd0b336c413a484d4908f79a  r7b-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r7b-repro.log
a04ffd80d95766380c5b704377a1ff2eaef3befc67a555424014599b141717ff  r7b-repro/before.out
066f4be02d288447f7a5ae76a85c21d367eb46d5fa6fbfb7f96b67639395e546  r7b-repro/before.result
8af9af7e7b3df12027e0d0dd570d33e341878f562aa84e315400b0bd582c765a  r7b-repro/exits.txt
5d61efb54000a438f8aa88c42f0002f500a512dd06e01c54b5e8765f52411546  r7b-repro/tree.txt
af1c09bf6512dde087990785dd522cc9df65fcd9b55522c618209c839015f0e2  r7b-after/after.out
6af57898497299e045369823c1f178e61ea937d1a918dfb693d13a6f4ac1fd73  r7b-after/after.result
362a830cf5b3c7b8e20e56af3a5817ec64b3ead6e6117861587d05d1bd31ea24  r7b-after/exits.txt
cb9d650cb0dddad92dd7323c935ed3388319a0019e301d3ff65d6b2f18d189ea  mutants-t006s9land-r7.py
7c224424a3e3d585e30829f6531eb8312b802e4297db7bc96d3e0cc1b6fe1028  mutants-t006s9land-r7s.py
3e8bd0e1de091c7b7fc12d91fd34243c49d085e82accbed3811531e700a97344  check-r3.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c2c4da28.log
5827d1b6a1323a98dc7d7e349205574d568b8939ad2002a5ace65b1eb3e533db  check-c2c4da28/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-c2c4da28/format.out
34fde1bc79add18e2c98b5b6f9db350f54784a0de240d54511938dc9122539fe  check-c2c4da28/format.result
f78d8f596493885fd455d8270a7fd51a4bafbebcaf7edf27855b8386a47f8e45  check-c2c4da28/head.txt
4bf89d5d01ae555ad29eb97c69f60e39be86901b444f62b3aaa3e3cfa51ee9e3  check-c2c4da28/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c2c4da28/mutants.out
b7694bdbe237eddf703b3862217c05a0f89674e3b5899fae9ca186ecbf3d64fc  check-c2c4da28/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-c2c4da28/mypy.out
251daeae3ec29653a2e92df8df87fc73b89982201d643cbdd8490379bb2738e2  check-c2c4da28/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-c2c4da28/ruff.out
a0211c93a3c9ac21038ea5f3d2218f5fe79bfd4cbf059357e15bc854fd6e83b8  check-c2c4da28/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c2c4da28/status-after.txt
c06e726325cdcf3bd2696093df876e9df8fe5b2778c97c673a51a3f9630a5517  check-c2c4da28/tests.out
d512fae947b5fc04cc86316ffd067e8726732bfdfb1af1fae8a7d0fd5a3b3f13  check-c2c4da28/tests.result
5bcb54d4851ae2c7952080a0779e092b6888de735b150ce7b5d8dae4d81f1864  ../queue-s9/11-sg-s9-r7.sh.done
343040ddafd16c83efc204c3d7d2c31c9560f3f9b100b8784da6c483f32cc384  ../queue-s9/11-sg-s9-r7.log
b120d929746df7f0dbfa55088065e086f29a423c8c0c1e98bc0158e11363606a  ../queue-s9/11-si-s9-r7b.sh.done
7b710bc7c144538ceb8ecc2a7b44bb5da6885f93e035c0c0e4c4239419da878e  ../queue-s9/11-si-s9-r7b.log
```

## 落地分支审核第 8 轮（2026-12-21）

`reports/runtime/t006s9-land/review-r8.sh ab201f53`，基线 `3a365cd4`，模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s9-land/review-r8/`。结论 changes_requested：0 高 4 中 1 低。高、中合计 4，前七轮依次是 12、9、5、4、4、3、4。按停审规则“本轮 ≥ 上轮 ≥ 上上轮”，4 ≥ 4 ≥ 3 成立，不再加轮；第 8 轮也是上限。下面的修复做完以后，对修复的差异做一次收口复核。另有 2 条跟进，与第 7 轮的相同。五条都成立：

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R8-F01 | 中 | `bound` 只在计数与锁任务行的语句发出以前更新，内层的报错处理却还管着第二次设上限的语句与最后核对租约的 `STILL_HELD`。这两条报错时，判断用的是上一条语句的截止时刻。例如上一条用了 4 秒，后一条在 5 秒的 `statement_timeout` 下运行 1.5 秒就被运维取消：它自己的上限还没到，却被当成上限到了，抓取停下，已取得的图片照样写回，任务成功，违背 ADR-070 第 2 条第 3 步 | 每条在上限下运行的语句，都按它发出时生效的上限、从发出以前那一刻算：第二次设上限的语句在第一个上限下运行，`STILL_HELD` 在最后一个上限下运行。ADR-070 第 2 条第 3 步照此补一句 |
| R8-F02 | 中 | `LOCK_STRUCTURING` 以后才排进来的结构任务没有被锁住。它在写回锁到资源、复查以前就已失败（例如预算用完，没有写回就失败）时，`STRUCTURING` 滤掉了失败的，写回看不到它，照样存图片；管理员这时重试它不必等写回，违背 ADR-070 第 1 条“写回期间来的管理员重试要等写回提交” | 锁到资源以后，不加锁地再读这份资源的这些结构任务（`STRUCTURING_NOW`，状态与 `LOCK_STRUCTURING` 的相同）：有还在进行的，或者有第一次没有锁住的（已经失败的也算），写回就在这里结束，什么也不存。ADR-070 第 1 条、第 3 条与代价照此补 |
| R8-F03 | 中 | 第 7 轮 R7-F01 的用例把可变列表 `ended` 的引用存进 `meanwhile`：结构任务的结束如果被挡住，取样时列表还是空的，放锁以后变成 `[True]`，断言照样通过。所以那条用例只证明了续租不等，没有证明结束不等 | 取样时存 `bool(ended)`，断言 `(True, True, True)`。用例缺口，修复以前的代码在这里是对的；见下面的对照 |
| R8-F04 | 中 | R7-F04 的新用例在 `LOCK_STRUCTURING` 执行以后的回调里同步排入新任务，那时写回还没去锁资源。把 `STRUCTURING` 的复查挪到锁资源以前，用例照样通过 | 改为：另一个事务锁着资源，写回在资源上等它时，由那个事务排入新的结构任务再提交；参数化为排着的与已经失败的两种（后者即 R8-F02）。断言 `storage.put` 一次也没有调用、版本不变、图片仍是 `missing`。用例缺口，修复以前的代码在这里是对的；见下面的对照 |
| R8-F05 | 低 | ADR-070 代价一节说管理员的重试至多等“写回等资源的锁与存图片的时间”，漏了写回在 `_still_held` 里等自己任务的行 | 改为等到写回的事务结束：等资源的行、等自己任务的行（管理员对这个任务的操作还没提交时，可能一张图片也不存就等着）、存图片，再到提交 |

R8-F02 在现在的代码里走不到：只有抽取写出首个版本时才排结构任务（`extracting.wanted` 要求资源还没有版本），而图片任务的资源已经有当前版本。但 ADR-070 第 3 条把等锁期间排进来的结构任务列为要处理的情形（第 7 轮 R7-F04 的用例就是这样排进来的），所以按同样的理由修；ADR-070 的代价写明了这一点。

**更正第 7 轮记录。** 第 7 轮记录说 R7-F01 的用例证明了“这期间结构任务续租、结束，都不等”。那条用例只证明了续租不等（R8-F03）；改过的用例证明两者都不等。第 7 轮的文字保持原样，以这里为准。

**跟进项**（不在第九片里改，与第 7 轮相同）：
- `backend/app/fetching.py` 的 `_leased` 只设 `lock_timeout`，设好以后也不再看剩下的时间。
- `backend/app/structuring.py` 在等资源以前持有自己任务的行，等得太久时可能挡住它自己的续租。

**修复的提交**：`77a8f85a`（ADR-070 第 1 条、第 2 条第 3 步、第 3 条、代价与验收，docs/29“审核第 8 轮补”，MANIFEST），`46dc8901`（`backend/app/imaging.py`、`tests/security/test_images_job.py`）。

**新用例与改写的用例**（`tests/security/test_images_job.py`）：
- `test_a_count_s_statement_is_told_against_the_bound_in_force_as_it_is_sent`（2 个，R8-F01）：上一条语句（计数，或锁任务行）用掉 3 秒。受测的语句（第二次设上限，或 `STILL_HELD`）在服务器端被 `pg_sleep` 拖住，直到运维在终点以后 1 秒取消它。那时已过上一条的上限，离它自己的上限还有 2 秒。断言照原样抛出 57014，不计数。
- `test_a_structure_job_queued_while_the_write_back_waits_for_the_resource_is_seen_under_it`（2 个：`queued`、`failed`，R7-F04 的用例改写，R8-F02、R8-F04）：另一个事务锁着资源；写回在资源上等它时，那个事务排入新的结构任务（排着的，或已经失败的）再提交。断言写回什么也不存（`storage.put` 一次也没有调用），当前版本不变，图片仍是 `missing`，图片任务成功。
- `test_a_structure_job_under_way_renews_and_ends_while_the_write_back_waits_for_its_own_job_s_row`（改写，R8-F03）：续租与结束是否完成，在写回还在等的时候取样。

**复现**（新用例与改写的用例在 `46dc8901` 上跑，`backend/app/imaging.py` 换回修复以前 `ab201f53` 的；`reports/runtime/t006s9-land/r8-repro/`）：5 个用例，3 个失败，都是断言失败（`r8-repro/before.out`）：
- R8-F01 的两个：第二次设上限的语句与 `STILL_HELD` 被取消时，修复以前的代码拿上一条语句的截止时刻判断，当成上限到了，不再抛出：`assert [] == ['57014']`。
- R8-F02（`failed`）：已经失败的结构任务被滤掉，写回照样存了图片：`assert stored == []` 失败，`[True] == []`。

修复以前就通过的 2 个是两条用例缺口：
- `queued`（R8-F04）：修复以前的代码在锁资源以后复查，本来就对。
- R8-F03 改写的用例：结束本来就不等。

两者由下面的对照证明。跑完还原，工作树干净。

**对照**（两条用例缺口：在修复以后的代码上放进各自要杀死的变异体，分别跑第 7 轮的用例与第 8 轮的用例；`r8-repro/contrast-*.out`）：
- R8-F04：放进“锁资源以前复查结构任务”的变异体。
  - 第 7 轮的用例（`queued_once_the_write_back_locked`）照样通过：1 个通过。
  - 第 8 轮的用例两个参数都失败，`assert stored == []`（`[True] == []`）。
- R8-F03：放进“图片任务的存入以 FOR UPDATE 锁住”的变异体（结构任务的结束要等它）。
  - 第 7 轮的用例照样通过：1 个通过。
  - 第 8 轮的用例失败，`assert meanwhile == (True, True, True)` 得到 `(True, False, True)`：取样时结束还没完成。

两个变异体都是在第 8 轮的代码上放进去的，跑完还原，工作树干净。

**检查**（串行队列任务 `11-sm-s9-r8`；每一步在限内存的作用域里跑）：
- 改过的两个用例文件（`test_images_job.py`、`tests/integration/test_jobs.py`）在 `46dc8901` 上 264 个通过（`r8-after/`）。
- `check-r3.sh 46dc8901`，`MUT=mutants-t006s9land-r8s.py`，2026-12-21T13:45Z–15:09Z，`check-46dc8901/`：
  - ruff、ruff format、mypy 通过；全部用例 3552 个通过。
  - 变异体 32 个都被断言杀死，每个都跑满未变异时的 100 个用例，跑完工作树干净。
- 这 32 个是第 8 轮变异体脚本 `mutants-t006s9land-r8.py`（114 个）里的一部分：
  - 匹配的文字在第 8 轮改过的行上或紧挨着的（`git diff -U0 ab201f53 46dc8901`）；
  - 第 7 轮范围内的；
  - 本轮新加的 5 个：
    - R8-F01 两个，被各自的参数杀死；
    - R8-F02 一个，被 `failed` 杀死；
    - R8-F04 一个，被 `queued` 与 `failed` 杀死；
    - R8-F03 一个，被改写的用例杀死。
- 另外 82 个在本轮没动的代码上，它们的用例只增不减，以前各轮被断言杀死的结论不变。按交付优先的指示，全部 114 个留到落地前的全量门禁一起跑。

**审核没有核对的。** Codex 按只读限制没有跑用例、数据库与本地站点；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/r8-hashes.txt`）：

```
e656f2b33671b2e2ff066d39e8c451585856f429184cab03fa31802077920192  review-r8/codex.log
bb2a7c0661acf63b171fcabea678755729116a0433c5531284b86f14112e70bd  review-r8/meta.txt
ec39b8109be201430a08faa4788ad884483f82e7e20bdcb5b323340f7b28023c  review-r8/prompt.md
64dbbb4eb408e24ea4609dfeb4aae119de9110928ca7e8185ec476fda8ff5810  review-r8/review.json
cc8131e4e52cc1e070541427a3ecde465ed7912d49178f124de2921dcd293369  review-r8.sh
c6d4e048ed6d70c281e527429af2dd1c66c785c2c214f978fee7a2a25d5b33ff  review-r8.out
682e620e0ac2244f9689168a88bbe8a5a78da1f6b1bbae6b115f9c0e42f8935d  r8-job.sh
cee55ab9ba15a678707de37020446170d19bdf98cb73b6135324e776c00300b4  r8-repro.sh
13347c76b9d456da0a22ab67c7c018d76e3b62143d8e9a8ccde0f67b10ff477a  r8-repro.log
ce8c65f293e626ea17218ba661a345f5014d9a25d05550d890a37f89a3a9aba8  r8-repro/before.out
bb85259483b0fa857847725fd7d77f7e553dab668ecefcf6d3399b3cd1e67780  r8-repro/before.result
682e4c55b4a32397e1a7e19f7241701934891556e09a127ace21ae421f49a4fb  r8-repro/contrast-f03-r7test.out
25b6cc9a1f4dbd107c33d21da90be272ebe3cb296ab2b0b7b10ea7f7a1f562eb  r8-repro/contrast-f03-r7test.result
b54e88b7788949b2a56ff19bbcdd371bf9852cc981c203b8ec83c41f1aa51f2b  r8-repro/contrast-f03-r8test.out
c509f23d631613270e7335c65a7f1ec969eafa81d5274d79625e4aa3db5df802  r8-repro/contrast-f03-r8test.result
bfb878321a9ba7434681eb24fc451a2ed8299a1e5099510b08587804e06170cd  r8-repro/contrast-f04-r7test.out
990afc9f504c029d8a01d9e2ae17d9747f48b45aadea2441deb4182c1bf25c48  r8-repro/contrast-f04-r7test.result
33f89e8ca098a1434aaa946fe01fd026ede21da21b745d24413708985481bd6d  r8-repro/contrast-f04-r8test.out
87eef3d5b4f70890cb66c4a1a72038b3df723e6b158b70365b0d9881af624d46  r8-repro/contrast-f04-r8test.result
57e472aaada882d453fc5f3acacbb7b42ad5da3b43419e00248b9ca08c78e737  r8-repro/exits.txt
0388efc731b18a83ce46383e654148e90f25490d32dc7b3200b822f3ede91665  r8-repro/tree.txt
438ce28e7b6c7c318b58ffd31c2c132a90c7a7d20ef6fab295cef61bd14383c3  r8-after/after.out
f9ce002833278c94e14a348b6c5bfad10a9822881be0ae8ddca61d9c6a947546  r8-after/after.result
1b837d5e0041b3875396e03b6c6b4bebe8c8f6498c885cdd3550107912467bb3  r8-after/exits.txt
a5a4c3382d318b53d94ec340dcb3f351510d7a932ff8db62bf538e0168edba22  apply8.py
efb2a38c336696e816a0e9abb3a4d6eba58f54df34e72c388a5f1b1dbb74e1a7  mutants-t006s9land-r8.py
d373cff65782f3eb9b8a6e959c335ca5b0183ddf5168eb7a746afd3ff370c27d  mutants-t006s9land-r8s.py
3e8bd0e1de091c7b7fc12d91fd34243c49d085e82accbed3811531e700a97344  check-r3.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-46dc8901.log
422cda1708c7165e8b7f628c6d2c16ba0de46fe66a2dd21f2a69330cf13898ff  check-46dc8901/exits.txt
47af550dc3c4df8f13f8a7dc6712db595f835203b01930932a20bb4df9ffce43  check-46dc8901/head.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-46dc8901/status-after.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-46dc8901/format.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-46dc8901/mutants.out
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-46dc8901/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-46dc8901/ruff.out
544607ffbf69779428421e43948d5696a3e7bad7e6144c5f8040a97deb66099a  check-46dc8901/tests.out
36be33bf239333f7db9dafd83d29c3a0ca1d0debb239ffa91bc170f7782c0d42  check-46dc8901/format.result
65f8fbab4162e0cc2d3d2e5d3dc24908c211863597154de3a89b36d05ebb98c1  check-46dc8901/mutants.result
632265b27d4cbebdb2934aeac19ca8b1811063f4d4998f9f862ee38ed23abb49  check-46dc8901/mypy.result
5b3439de20f4c29689fc611af2c118bc93b4dcc06dcc6e86acf8360e45513c22  check-46dc8901/ruff.result
e6150c09e3ef578fe3c8a3e8d8d9a5c362ae2b28245be2bdd51fe0c96916a7cb  check-46dc8901/tests.result
cb9e7fa5ebf11017fcf2d0f5dee8188a56a2af3aedc2dc8cd7c2d15492555fa1  check-46dc8901/mutants.log
f438a80d1e935f45cceb87a9b47244631b530116d7ade3cb97be4d03d28133a6  ../queue-s9/11-sm-s9-r8.sh.done
0c89a4dba75ca43a34e5f3e86d90a36e1f6f37365eb38a89a72b89667cd95e30  ../queue-s9/11-sm-s9-r8.log
```

## 落地分支的收口复核（2026-12-21）

`reports/runtime/t006s9-land/review-closing.sh e410b9e8`：
- 只审修复差异 `ab201f53..e410b9e8`，即第 8 轮的修复与第 8 轮记录；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s9-land/review-closing/`，从工作树里的 `codex-review-20261221T151105Z-rclosing.ggAiKJ/` 原样复制。

结论 pass：0 高 0 中 0 低。Codex 的原话：“第 8 轮修复符合 ADR-070，计时、锁顺序及并发测试断言正确，未发现新增高、中级缺陷。”**第九片移植的审核到此通过。**

**跟进项**：2 条，都是已有的问题，已在第 7、8 轮记过，不在第九片里改：
- `fetching._leased` 只设 `lock_timeout`；
- `structuring` 的写回等资源以前持有自己任务的行。

**审核没有核对的**：
- Codex 按只读限制没有跑用例、数据库与受控站点；
- `reports/runtime` 在它的读取范围之外。

上面第 8 轮的检查在本机跑过（`check-46dc8901/`）。落地前的全量门禁要在第十、十一片移到本分支以后，对合在一起的分支再跑一次，包括全部 114 个变异体。

原始结果的 SHA-256（`reports/runtime/t006s9-land/closing-hashes.txt`）：

```
079aed2e774b1cfa8025082589736af1b4e51fde4645bff98ed9aa0f181342f9  review-closing/codex.log
17c21a10ef77d308b0845cbb381696db1a7f8aef8a36dc6ded8d66c02ca53117  review-closing/meta.txt
389bef7805caaa8e3927915945b6360fbf4562bcda3e0ec204142613dff950bf  review-closing/prompt.md
63016ab4dde6c8006fa1d770e2ef2e9c20c2ce228e80d31a8379b0433ef8fe12  review-closing/review.json
6a45e558fea4898bb6b40efba544d8f9646512017019791ba56eeb3d23f4a8fe  review-closing.sh
977999e7ce9647c95596b96ef9336da04b8807c4fc04045c5729c513b77c4211  review-closing.out
```
