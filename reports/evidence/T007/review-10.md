# T007 第 10 片审核记录：抽取失败的文章重新抽取（ADR-063）

本片叠在 T007 第 9 片 `agent/T007-structure-job` 上（审核范围是相对它的三点差异）。审核合同：
- ADR-063 第 1–4 条；
- 它引用的 ADR-040、ADR-052、ADR-058、ADR-059、ADR-060、ADR-062，docs/07 第 2 节，docs/10。

本片的改动：
- 合同（提交 `8d26b40`）：ADR-063；docs/29 第四十五批；`MANIFEST.json`。
- 实现（提交 `f4afd7e`，补测试以后 `9a20484`）：
  - `backend/app/api/resources.py`：`refreshResource` 的 `content` 目标增加一种情况。文章已有原件、还没有正文版本、不在回收站，并且最新的抽取任务是 `failed`、没做满 12 次时，把这个抽取任务重新排队。界、锁与会话核对都同 ADR-052。没有原件的文章照旧重新抓取。
  - `tests/security/test_refresh_api.py`：新增“read again”一节，共 4 个测试、16 个用例：
    - 重新抽取以后资源 `ready`；
    - 最多做 12 次；
    - 13 种不该重新抽取的情况都回 409 且什么也不改；
    - 有原件时抓取任务失败也只重新抽取。
- 手写约 35 行代码与 185 行测试。

审核之前的检查，都通过：
- `test_refresh_api.py`：52 个（`-W error`）；
- `tests/unit` 与 `tests/contract`：1194 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档：PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–9 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s10.py`（SHA-256 `2cd34772605bed6c3b9c6c366ff479e03dd84eccf3527316ef36c9af6b976dd5`）有 15 个变异体，每个去掉或削弱一条规则：
- 能否重新读：任何类型都读、有版本也读、只记了删除时间也读、只标了删除状态也读、从不读；
- 任务的选择：有原件时取抓取任务、抽取任务按抓取任务的结束状态算、成功或排队或已取消的抽取任务也重新排队、取最早的任务、不分任务类型；
- 界：允许第 13 次、没有任务时不回 409、别的目标也重新读。

两个变异体不在其中，因为它们是等价的：
- “不要求有原件”：没有原件、又不能重新抓取的资源，一定是类型或删除状态不对，这两条重新读的判断里也有。
- “重新读的判断放在重新抓取之前”：两条按有没有原件互不重叠。

在分离的检出里，每个变异体各跑一次 `tests/security/test_refresh_api.py`（`-x -W error`，带测试数据库）。

审核之前，`f4afd7e` 的测试只用“放进回收站”一种情况，它同时改了删除状态与删除时间，所以只删其中一条判断的变异体会活下来。同理，阻塞（`blocked`）的抽取任务也没有用例。跑变异体以前在 `9a20484` 补了这三种情况。

- `9a20484`：日志 `t007s10-mutants-9a20484.log`（SHA-256 `a3173f1d3f04bbbe29efc895c3cb26a90e4643d63c54c175b72ff58102716907`）。未变异时 52 个通过；15 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`9a20484` 上跑了 `scripts/run_gates.py --established`（分离的检出，工作区干净，2026-12-09 01:46–02:20 PST）。G0、G1（776 + 3）、G2（1194）、G3（385）、G4（190）、G6（2117）全部 PASS。

结果在 `reports/runtime/20261209T094634-gates/gates.json`（SHA-256 `fbc8e8a756f84aa7a02e379f27208a960d7e6024156780af83ded64b088e44fc`），副本在 `reports/runtime/t007s10-gates-9a20484/`（不入库）。

## 合入第 9 片审核以后的终版（审核之前）

第 9 片的审核在收口复核没有通过以后记为 BLOCKED（`reports/evidence/T007/review-9.md` 文末），它的终版 `57bbf9e1` 由 `2a4e6f99` 合入本片（合并说明 `reports/runtime/t007s10-merge/merge-msg.txt`，SHA-256 `1150ee3004c9c1f99596b3b9a679b5e8256cdc1a52ec9e4d2da16933d081e309`）。本片的 `backend/app/api/resources.py` 第 9 片没有改，合并没有碰它。冲突三处：
- `docs/26_ADR.md`：先是第 9 片改过的 ADR-062（影响的文件一行取第 9 片的），再是 ADR-063。
- `tests/security/test_refresh_api.py`：先是第 9 片加的“撤销重新抓取的项，等写着它的资源的请求”的用例，再是本片的“read again”一节。
- `MANIFEST.json`：重新生成。

另外，第 9 片让 `test_extract_job` 从 `test_refresh_api` 导入 `refresh`，本片原来从 `test_extract_job` 导入 `due_now`，合在一起是循环导入，`test_refresh_api` 收集时出错。改为 `test_refresh_api` 自己定义 `due_now`（把等着再试的抽取任务改成到期，与 `test_extract_job` 的相同）。合并以前：`test_refresh_api.py` 53 个、`tests/unit` 与 `tests/contract` 2000 个通过（`-W error`），ruff、格式、mypy、manifest 通过，`gen_docs.py --check` 一致。

### 审核之前的检查与变异测试

`2a4e6f99` 上（脚本 `reports/runtime/t007s10-merge/run-s10-premut.sh`，SHA-256 `fd840c7e0054b40d8e720410638bba0a0a3ba502e428b91ef19f686d436cfc99`；输出 `run-s10-premut.out`，SHA-256 `17fa28aaba77f74ea6eb2917bb2e8ae44042c347cc1a2545b7f1a052124392ce`）。脚本先核对集群上没有留下的 pytest 与客户端会话（第 9 片第 8 轮的批次遇到过一个超时的变异留下的 pytest，见 review-9.md），两样都是 0。本片只改 `refreshResource` 与它的用例，没有网页与端到端，不跑门禁 G1、G4（G2 是整套检查里的 `tests/unit` 与 `tests/contract`）。
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`test_checkpoints_and_agent_state`）（`merge-check.out`，SHA-256 `02f7dc43e3c2e537a2880ea37999972a35fce40be6049e6649f271ba7961871c`）。
- `tests/security` 2540 个通过（`merge-security.out`，SHA-256 `dd30d0d2d2e82df8142a141be92cee818c2e58aa195bfbf612b71e3078673fc1`），`tests/integration` 424 个通过（`merge-integration.out`，SHA-256 `543e87132919b12ddf292718fc99968dab0234cefd380baa628da126ef0ccef6`），各自一个进程，`-W error`。
- 分离检出上，未变异时 `test_refresh_api.py` 53 个通过：本片的 15 个变异（`reports/runtime/t007-mutants/mutants-t007s10.py`，SHA-256 `2cd34772605bed6c3b9c6c366ff479e03dd84eccf3527316ef36c9af6b976dd5`）都被杀（`t007s10-mutants-2a4e6f99.log`，SHA-256 `3b03c7e5b4e93519d87c1f5d9f06a19c4608d2abf0d2f3f8c208046b4c53b0ec`）。

第 1 轮审核的启动脚本 `reports/runtime/t007s10-merge/t007s10-r1.sh`，SHA-256 `d4e7b7aff47289206274f7480a68de56060494fc46fa320e285b080f96e0968e`。

## 第 1 轮

审核 `agent/T007-structure-job...2a4e6f99`，三点差异。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T104446Z-r1.HGOl8b` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s10-r1.json`，SHA-256 `3a0f6e40876c5777f289de484cbccdfc376771e7bc542c37259fbcb934c77f09`。

结论：要修改，0 高 3 中 0 低，另有 1 条跟进。3 条都先在 `2a4e6f99` 上核实，都成立。审核另注明没有核验不入库的运行日志，`review-10.md` 里的门禁证据对应 `9a204848`、不是两次合并以后的 `2a4e6f99`：合并以后的检查见上一节。

- **R1-F01（中）撤销先提交以后，等着任务锁的刷新仍会重新抽取已进回收站的文章。** 刷新先读资源（还不在回收站），再等抽取任务那一行的锁；能删除的调用方撤销存入时锁着这次存入的全部任务（`LOCK_JOBS`），失败到底的抽取任务不在 `CANCEL_JOBS` 之列，接着把它建的资源放进回收站（`TRASH`）并提交。刷新拿到锁以后只看任务的状态与次数，仍回 202、重新排队；工作进程照 ADR-058 会抽取回收站里的文章（`extracting.wanted`），在撤销以后写出正文版本。
  - 修复：抽取那一支锁住任务行、确认会话以后，再单独读一次资源，仍满足 `readable` 才重新排队，否则 409；不锁资源行。ADR-063 第 1 条写明，也写明只能存入的调用方撤销以后（资源留着，失败的抽取任务不变）同样可以重新抽取，读出版本以后不排结构任务（ADR-062）；代价写明再读以后才提交的删除（使用者删除资源不锁抽取任务）挡不住，照 ADR-058 版本写在回收站里的文章上。
  - 用例：撤销的两步（锁任务行、放进回收站）由测试的事务做，刷新在等那一行时读到的文章不在回收站：409、任务仍是失败、处理以后没有版本；另一个用例走真的撤销（只能存入的令牌）：重新抽取以后资源 `ready`、有版本、没有结构任务。
- **R1-F02（中）ADR-063 对重新抽取正文太少的网页的说法与 ADR-060 的终版不一致。** ADR-063 第 3 条写“正文太少照 ADR-060 存成链接”，而 ADR-060 第 2 条只在项还在处理时存成链接（`extracting.LINKABLE`）；抽取失败到底时项已是 `succeeded`，重新抽取写的是文章的版本，存入没撤销时还排结构任务。原来成功的用例用的 `PAGE` 正好 500 个字，看不出来。
  - 修复（只改文档与用例）：ADR-063 第 3 条改为项早已结束，正文太少也照文章写版本、仍是文章，同管理员在项结束以后的重试；代价写明这种网页不再改成网址书签。用例：正文太少的网页重新抽取以后仍是文章、`ready`、有版本、排了结构任务、回执不变。
- **R1-F03（中）用例看不出重新排队的是同一工作区另一篇文章的抽取任务。** `extract_job` 假定工作区只有一个抽取任务，唯一造出第二个抽取任务的 `a_later_extract_job` 抄的是原任务的载荷；从 `LATEST` 去掉 `payload->>'resource_id' = :id`，原来的用例照样通过。
  - 用例（只加用例）：同一工作区另存一篇文章、读成版本（它的抽取任务更晚、成功），刷新第一篇：回执指向它自己的任务，重新排队的字段按界，另一篇的任务一字不变；两种情形：失败到底（做过 3 次），只做过一次就失败（`max_attempts` 改为 4）。
- **跟进：** ADR-063 背景里“按目标更新元数据或派生内容”不是 docs/07 第 2 节的话，而是 `openapi.yaml` 的概要与 docs/07 第 9.4 节；docs/07 第 6 节仍写“更新外部信息，与重做正文/AI区分”。这是文档之间的矛盾：按事实来源的顺序以机器合同为准，ADR-063 背景改正引用并写明这处不一致，docs/07 第 6 节随之改写（按目标更新外部信息或原件的派生内容，不重做 AI）。

### 修复以前

脚本 `reports/runtime/t007s10-r1/before.py`（SHA-256 `e4025e0d8d33ad28fdefa85737da162ccbffaeb6c640da5b88b251a9d04f501f`），输出 `before-fix.out`（SHA-256 `27f092ff2dc0d8c15a94bf356a68618d68d48ecd1fa2bd733a699214308281c7`），在干净的 `2a4e6f99` 上：
1. R1-F03 的缺口写成变异体（`LATEST` 不看资源），原来的 53 个用例都通过：缺口成立。
2. 写入新用例（`tests.py`，SHA-256 `26e0e802cbf478c646343bd6b0be1642c95932376cae81ccb423ad2369eda2be`）：R1-F01 等锁的用例失败，刷新回 202，处理以后有了版本（断言里第三项是版本号）；只能存入的调用方撤销以后重新抽取、R1-F02 正文太少、R1-F03 两篇文章的 4 个用例在原来的代码上通过（它们固定的行为已经是这样，R1-F02 错的是 ADR 的文字）。
3. 同一个变异体在 R1-F03 的新用例下两种情形都失败（409）。

### 修复

提交 `9962ba24`（脚本 `fix.py`，SHA-256 `d89d3f98b96ee39109680e24094c01a3f2fedbd485ca6e98e27a3f05468f7edc`）：`backend/app/api/resources.py`（抽取那一支锁住任务行、确认会话以后再读一次资源；模块与函数说明）、`tests/security/test_refresh_api.py`（`tests.py` 写入的 5 个用例，`unread` 可以给别的网页）、ADR-063（背景、第 1、3 条、代价、验收）、docs/07 第 6 节、docs/29、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `3bbbf5b1dae4c4637dfd34ecfee45c995b983e01a9ad5b489fdd1b29aa61f5a5`）。`now is None` 一支只为类型：资源的行现在不会被删掉（回收站只做标记），不做变异。

提交以前，第 1 轮的 3 个变异（`reports/runtime/t007-mutants/mutants-t007s10-r1.py`，SHA-256 `da09d8ed2a6be21f894debd22e482cbbdfdcc197079530504bcb529543220dfb`：去掉锁以后的再读、把再读挪到锁以前、`LATEST` 不看资源）在工作树里先跑了一遍，都被杀（`quick-r1.log`，SHA-256 `c3312b82c9ad2d5cd596cdaa84190be057532d41b34864454ee0988af06fbb08`）；本片的 15 个也都被杀（`quick-s10.log`，SHA-256 `0327fbc67ecc9d3e9f0e680f3d1fe5f5d14fe7210483df10bd6b15866e7636f8`）。

提交以前的检查（`precommit.sh`，SHA-256 `3091a4736ba3e3caf3543576b76ebc1b657c39ef08d3417361fc254a9bbdd97d`；输出 `precommit.out`，SHA-256 `ca94bcf1f8102c3279f791a2330fb5bcaa6540c84d0beb61117dc0d8459eef7c`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_refresh_api.py` 58 个、`test_extract_job.py` 208 个（它从 `test_refresh_api` 导入）通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，docs 档（改了 docs/07）只有已知的那 1 个失败，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`9962ba24` 上（脚本 `reports/runtime/t007s10-r1/run-s10r1.sh`，SHA-256 `2b62d527e078bc74207f2b15d468f076778b5ff35cd44b76aac06f90c8d89cf9`；输出 `run-s10r1.out`，SHA-256 `e7ee9e41cac26eb62045e68c3c35d0d8f385c2f7db0719b3550c655b49c90b09`；开跑以前确认集群上没有留下的 pytest 进程与客户端会话）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r1-check.out`，SHA-256 `88a5e9ffde48973a78d6fff63aca5e90428fa1c8daa3f61b3694e0f310f68c70`）。
- `tests/security` 2545 个通过（`r1-security.out`，SHA-256 `5c96836587ced4434b63dbe280cb0fd1abb20d1ef1fd3f344cdf584375ecdb99`），`tests/integration` 424 个通过（`r1-integration.out`，SHA-256 `c3af9decf669f7252c83c0738e83cfff570d2387a3333c97607f186f1e015ff0`），各自一个进程，`-W error`。
- 分离检出上：第 1 轮的 3 个变异都被杀（`t007s10-r1-mutants-9962ba24.log`，SHA-256 `b9bb88bb3963715f9e163f9e9e10bde84b996475889ef318caf056421f1588c7`）；本片的 15 个都被杀，没有未应用的（`t007s10-mutants-9962ba24.log`，SHA-256 `0e64c85001978dc7e907b4b256b336e502e60e30673a891b51eafa8d74d99653`）。未变异时 58 个通过。

第 2 轮审核的启动脚本 `reports/runtime/t007s10-r1/t007s10-r2.sh`，SHA-256 `147cd323864619d51a5276178d1afcbb0b2b14c7547aac7bfcb233f2cbfdcac9`。

## 第 2 轮

审核 `agent/T007-structure-job...9962ba24`，三点差异，重点是第 1 轮的修复（`2a4e6f99..9962ba24`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T111034Z-r2.fvKWKr` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s10-r2.json`，SHA-256 `179843bc1618ffe6c8e6778cca29a2a1ef653a553ca86ef2982f9233da6db10a`。

结论：要修改，0 高 3 中 0 低，另有 1 条跟进。审核认为第 1 轮的实现符合 ADR-063，3 条都是用例的缺口与验收的措辞。3 条都先在 `9962ba24` 上核实，都成立。

- **R2-F01（中）撤销与刷新并发的用例护不住“刷新不锁资源”。** 第 1 轮的用例在刷新开始以前就锁住了任务行与资源行，`held` 只确认刷新在等这个事务，不确认等的是任务行。把第一次读资源改成 `FOR UPDATE`，刷新先等资源锁，撤销提交以后读到回收站，照样满足全部断言；而真的撤销先锁任务、再锁资源，这样的刷新会与它互相等待，违反 ADR-063 第 1 条。
  - 用例（只改用例与 ADR 的文字）：撤销的替身先只锁抽取任务，刷新等上它以后，再 `FOR UPDATE NOWAIT` 锁资源的行、放进回收站、提交；另加一个用例：另一事务锁着资源的行（`FOR UPDATE`，同撤销的 `MADE`）时刷新照样完成、回 202、重新排队，不等它。ADR-063 第 1 条写明两次读资源都不加锁及其理由，验收补上这两条。
- **R2-F02（中）“更晚的抓取任务失败了”的用例用的其实是更早的抓取任务。** `unread` 先建抓取任务，抓取成功以后才建抽取任务；用例只把抓取任务改成 `failed`，没改建立时间。把 `LATEST` 的类型条件放宽成 `type IN (:type, 'fetch')`，它仍选中较新的抽取任务，用例照样通过。
  - 用例：把失败的抓取任务的建立时间改成比抽取任务晚 1 秒，先核对先后，再断言回执的 `job_id` 是抽取任务、它按界重新排队，抓取任务的各列一字不变。ADR-063 验收写明“更晚的抓取任务失败了”“抓取任务不变”。
- **R2-F03（中）正文太少的网页重新抽取以后回执并非完全不变，用例也没看排队期间。** ADR-063 验收写“回执不变”，但写回时 `extracting.MAKE_CURRENT` 把项的标题从链接换成网页的标题（ADR-059），`getIngestion` 读的就是它；用例只比存入状态、项状态与警告，刷新以后马上运行工作进程，看不出排队期间回执是否显示处理中。
  - 用例：刷新以前、回 202 以后工作进程运行以前、写回以后各读一次 `getIngestion`：存入状态、项状态与警告始终不变，排队期间整份回执不变，写回以后标题换成“短页”。ADR-063 验收改为回执的存入状态、项状态与警告在排队期间与写回以后都不变，项的标题照 ADR-059 换成网页的标题。
- **跟进（不在本片修）：** 没有原件的抓取那一支（ADR-052，T006 的范围）：只能存入的调用方撤销存入以后，资源与失败的抓取任务留着，`refreshResource` 仍回 202，而 `fetching.run` 遇到已撤销的存入直接结束，任务成了 `succeeded`，网页没有重新抓取。这是本片以前就有的行为，记下交给 ADR-052 所在的任务定。

### 修复以前

脚本 `reports/runtime/t007s10-r2/before.py`（SHA-256 `2287074907d97d408b4c68c18e73443202270e6f581c89ebb1485e0d7eb5f483`），输出 `before-fix.out`（SHA-256 `c692a8b1adab748f18e713e1687b32354a435856105182861a3b2a206d915229`），在干净的 `9962ba24` 上：
1. 3 条缺口写成 4 个变异体（第一次读资源加 `FOR UPDATE`；锁以后的再读加 `FOR UPDATE`；`LATEST` 把抓取任务也算进来；排队期间回执把项显示为处理中），原来的 58 个用例在每一个下都通过：缺口成立。
2. 写入新用例（`tests.py`，SHA-256 `9e94c32d9e70fc06fb2f35af8afe60bb35e1dcd74af4006789aa7da1af725562`）：改过与新加的 4 个用例在原来的代码上通过（代码是对的，缺的是用例）。
3. 4 个变异体在新用例下都失败：第一次读资源加锁时，撤销的替身 `NOWAIT` 锁不到资源（`LockNotAvailable`），另一事务锁着资源时刷新在等它；再读加锁时刷新在等资源；抓取任务算进来时回执指向抓取任务；排队期间回执的项是 `processing`。

### 修复

提交 `25849d1a`，只改用例与文档：`tests/security/test_refresh_api.py`（`tests.py` 写入的改动：R2-F01 撤销替身的先后与另一事务锁着资源的新用例、R2-F02 更晚的失败抓取任务、R2-F03 回执的三次读取）、ADR-063（脚本 `fix.py`，SHA-256 `883dc19b7bc9741b7f818b993adb1388105ec16dbd8dc8a6bf323a858b598603`：第 1 条写明两次读资源都不加锁及理由，验收补上更晚的抓取任务不变、撤销能不等待地锁到资源、另一事务锁着资源时刷新照样完成、回执的状态与警告在排队期间与写回以后都不变而标题照 ADR-059）、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `732dfcef7918107560357574e3faf086e15fad4424a7f36fa5d43fc0192fe184`）。

提交以前，在工作树里依次跑了三组变异（`quick.sh`，SHA-256 `213a2db941bcfcb83db5a8ba243484bb42cec5c52a1f4c74c24308de4da344d5`；输出 `quick.out`，SHA-256 `c5d8f86a1f1a7f39cd396739340d1b15c72760b62ce13e7e7ab4edf056ccc1d4`），未变异时 59 个通过：第 2 轮的 4 个（`reports/runtime/t007-mutants/mutants-t007s10-r2.py`，SHA-256 `e86fb4bb46dab650c1dbc59be2e75095690c3fc416e3507a56d09e57e514a069`）都被杀（`quick-s10-r2.log`，SHA-256 `da69ac170d8422d0feed462b2aaee1c20640c864558f8e0ded2a1fae878f5962`）；第 1 轮的 3 个都被杀（`quick-s10-r1.log`，SHA-256 `3d23a8a79cd4eec2b74f44745a705153bbbe7f9680ed981297367874e97a3983`）；本片的 15 个都被杀（`quick-s10.log`，SHA-256 `51a1c49818181c513ea2276e19792bb5d4d6ba38208d40a45b9bdea0285f41d8`）。

提交以前的检查（`precommit.sh`，SHA-256 `f85c0e382692701d702241db136f357192e3be33a8ac4491799e63e30c4af03f`；输出 `precommit.out`，SHA-256 `5037313b92850607bbd03e6712b014bd8449d58165b78adad530438b2a79fbdf`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_refresh_api.py` 59 个、`test_extract_job.py` 208 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`25849d1a` 上（脚本 `reports/runtime/t007s10-r2/run-s10r2.sh`，SHA-256 `41e3e13cef0efd9561577fd0500b07efa0daf80c70ddb2a306055c2dd0b3953a`；输出 `run-s10r2.out`，SHA-256 `cffbaff99ed83f607db05acf60751afb43a9f107fa85695147d8d4b294a06664`；开跑以前确认集群上没有留下的 pytest 进程与客户端会话）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r2-check.out`，SHA-256 `9e05c460e7d7fed1ae8bd9c5879fd932db57ef70c00ff772f2cabbb2b98c2c80`）。
- `tests/security` 2546 个通过（`r2-security.out`，SHA-256 `2ecef3fafccb4a898abd885926e8eea66859dc2cec5edbad40a883bd7a73189e`），`tests/integration` 424 个通过（`r2-integration.out`，SHA-256 `ddc32eefe92d70b468553c79219f9333e8c165dcfb1ef05e1aeca505bcf74017`），各自一个进程，`-W error`。
- 分离检出上，未变异时 59 个通过：第 2 轮的 4 个变异都被杀（`t007s10-r2-mutants-25849d1a.log`，SHA-256 `47ce3c6d34be944c3980e5ea56c63ac070e95a47b27f6bba7ffef47208fe4976`）；第 1 轮的 3 个都被杀（`t007s10-r1-mutants-25849d1a.log`，SHA-256 `c637f73fa8b864d1ea5a69ada96a6abf5c79622160639d42f15b5b295ad84715`）；本片的 15 个都被杀，没有未应用的（`t007s10-mutants-25849d1a.log`，SHA-256 `24c5ee1276484f92b3427a455327f3a6ede59f7b20ac37f92c4cfa77eafe300d`）。

第 3 轮审核的启动脚本 `reports/runtime/t007s10-r2/t007s10-r3.sh`，SHA-256 `3abfd95441cb99c59b481ee46ee392527ebbebdce7ea0a8784ac953789d74b35`。

## 第 3 轮

审核 `agent/T007-structure-job...25849d1a`，三点差异，重点是第 2 轮的修复（`9962ba24..25849d1a`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T121044Z-r3.Rk72bP` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s10-r3.json`，SHA-256 `e402fbcd06b7963faf5ee008b305411784b8c62668b09ee335b4521e5f01328b`。

结论：要修改，0 高 2 中 2 低，没有跟进。审核认为 R2-F01 的并发先后可靠、实现层面没有高危缺陷，缺的是两处验收的用例与 ADR-063 的两处措辞。高、中级意见 3、3、2，没有达到停审的条件（本轮少于上一轮），继续第 4 轮。4 条都先在 `25849d1a` 上核实，都成立。

- **R3-F01（中）正文太少的网页的用例看不出回执的标题确实从链接换成网页的标题。** `shown()` 只取四个字段，刷新以前的标题只要求不是“短页”；契约允许 `title` 为 null，回执若在抽取失败以后与排队期间一直没有标题、写回以后才是“短页”，用例照样通过；排队期间 `resource_id`、资源类型或标签变了也看不出。
  - 用例：刷新以前的回执整份留下，断言项的 `resource_id`、`resource_type` 与标题（等于链接）；排队期间整份比较；写回以后与留下的回执只差项的标题（“短页”）。ADR-063 验收改为回执在排队期间整份不变，写回以后只有项的标题照 ADR-059 换成网页的标题。
- **R3-F02（中）别的目标回 409 的用例没有走到重新抽取那一支。** 目标参数化的用例只用抓取受阻、没有原件的文章，重新抽取的用例都用 `content`；把目标检查挪进抓取那一支，能重新抽取的文章就会接受 `metadata`、`ai`、`index`，用掉抽取的重试次数，原来的用例照样通过。
  - 用例：用 `unread` 建能重新抽取的文章，三个别的目标各回 409 `invalid_state`，工作区的全部任务与资源的行一字不变。ADR-063 验收补上这一条。
- **R3-F03（低）更晚失败的抓取任务只比了部分列。** 快照少了 `payload`、`dedupe_key`、`ingestion_id`、`item_id`、`priority`、`lease_expires_at`；`jobs` 上没有自动更新 `updated_at` 的触发器（`database/001_initial.sql` 只有管理视图的只读触发器），单独误改这些列看不出。
  - 用例：抓取任务用 `SELECT *` 按 `id` 排序整行比较，保留先后与 `job_id` 的断言。
- **R3-F04（低）ADR-063 的两处措辞。** 背景说 ADR-058“第 6 条只给了管理员的重试”，管理员的重试在第 3、7 条，第 6 条是写回；第 2 条末句说 ADR-052 第 2 条的“已有原件回 409”只对没有失败的抽取任务的资源成立，而最新抽取任务失败、已做满 12 次的资源同样回 409（本片已有用例）。
  - 修复：背景改为第 3、7 条只给了管理员的重试（成功时照第 6 条写回）；第 2 条末句改为已有原件的资源满足第 1 条的全部条件时重新抽取，其余仍回 409。

### 修复以前

脚本 `reports/runtime/t007s10-r3/before.py`（SHA-256 `e230dba89e04e87c1174eab568dea83f2173be9d6de5aac5474f79bfc75338c4`），输出 `before-fix.out`（SHA-256 `f93b35f8c9adc72087346275eb64bb100e19daeddfb3067293ef4a2e23d1fcc4`），在干净的 `25849d1a` 上：
1. 3 条用例缺口写成 3 个变异体（回执的项在抽取任务成功以前没有标题；目标只在抓取那一支检查；重新排队时动了文章的抓取任务的 `priority`），原来的 59 个用例在每一个下都通过：缺口成立。R3-F04 是文字，读 ADR-058 第 3、6、7 条与本片“做满 12 次以后 409”的用例核实。
2. 写入新用例（`tests.py`，SHA-256 `054ec96d5ed03e181238110fccee1ba884e021820cec695b29cedb26eb8cccf8`）：改过与新加的 5 个用例在原来的代码上通过（代码是对的，缺的是用例）。
3. 3 个变异体在新用例下都失败：刷新以前项的标题是 null 而不是链接；三个别的目标都回 202 而不是 409；抓取任务的整行变了。

### 修复

提交 `d56e4a3e`，只改用例与文档：`tests/security/test_refresh_api.py`（`tests.py` 写入的改动：R3-F01 回执整份比较、R3-F02 三个别的目标对能重新抽取的文章各回 409、R3-F03 抓取任务整行比较）、ADR-063（脚本 `fix.py`，SHA-256 `7cceddaf2d8bb30133dec7f44b7e6e8fb34462d0726e914d0ee72c879c5fa19b`：背景改为 ADR-058 第 3、7 条给了管理员的重试，第 2 条末句改为满足第 1 条全部条件才重新抽取、其余仍回 409，验收补上别的目标与整份回执）、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `2f3e97110619a0e7d886663348ca268539b60d016b0622673340500a5bf536a6`）。

提交以前，在工作树里依次跑了四组变异（`quick.sh`，SHA-256 `a27f23c430b4286c59da835f9d462a0f1c73b0c0dfd90ebb99678a83bb717699`；输出 `quick.out`，SHA-256 `a7a0d0c30b49ebe23cc88cf1991673c25312a966f75be7d6a9a392372c98dc10`），未变异时 62 个通过：第 3 轮的 3 个（`reports/runtime/t007-mutants/mutants-t007s10-r3.py`，SHA-256 `232f6b885c0a203d745505ab3884662113e7598472596562377963274103c395`）都被杀（`quick-s10-r3.log`，SHA-256 `c09c3c7a1bce96b2a2356ab1fe2136b1a8539d43b1a086c3bee4790e00c5ac07`）；第 2 轮的 4 个（`quick-s10-r2.log`，SHA-256 `0d6ddaac0052194d4a44a893b121dc2fcbf42a0613a757daefb7284a7dd4c34a`）、第 1 轮的 3 个（`quick-s10-r1.log`，SHA-256 `cf521ff00a4d1c10bb99820684e31bd7be7bb30440654707bafa334008dbadbd`）、本片的 15 个（`quick-s10.log`，SHA-256 `7b7d68f2195a55c6a6357a25b6c71a5c68ac87f0d939fcd7c75a413c85f010ef`）都被杀。

提交以前的检查（`precommit.sh`，SHA-256 `2c49051e881d06a72e718ad3ccfafb5100f6685a12dc0b6d4afb6d3440c81a03`；输出 `precommit.out`，SHA-256 `7a60d670e74f3b3f87dd7928fce753ba372f8bbbf53ad7678a1e4bbb1a17cdf4`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_refresh_api.py` 62 个、`test_extract_job.py` 208 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`d56e4a3e` 上（脚本 `reports/runtime/t007s10-r3/run-s10r3.sh`，SHA-256 `3b65f6019bb86d10d3c0d07e2e760ea92d903ac22704d26b9d0aeb1013b3819d`；输出 `run-s10r3.out`，SHA-256 `fde75201e702ee9ffe5dcfdf3d7bcd0b8a3039c0471ade7ab135e4e2a3889c02`；开跑以前确认集群上没有留下的 pytest 进程与客户端会话）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r3-check.out`，SHA-256 `100275837fa74627ac13e6b0191fcb72311641d77bfda049baf7ab088215b700`）。
- `tests/security` 2549 个通过（`r3-security.out`，SHA-256 `a864ef61612aa13a44160d596797c22ace69429bdaa3282e6468c35995a83059`），`tests/integration` 424 个通过（`r3-integration.out`，SHA-256 `c3af9decf669f7252c83c0738e83cfff570d2387a3333c97607f186f1e015ff0`），各自一个进程，`-W error`。`r3-integration.out` 与第 1 轮的 `r1-integration.out` 逐字节相同（哈希相同）：两次都是 424 个通过、用时都是 204.19 秒，文件是这次批次写的（修改时刻 05:44，第 1 轮的是 03:40，太平洋时间）。
- 分离检出上，未变异时 62 个通过：第 3 轮的 3 个变异都被杀（`t007s10-r3-mutants-d56e4a3e.log`，SHA-256 `edd0a849e1af104a5f591caa8e4d4264a9b94dcddfdee6b0f2e35f6e8db953e5`）；第 2 轮的 4 个（`t007s10-r2-mutants-d56e4a3e.log`，SHA-256 `825ad00f2d74ed36e19871afa82158bbc298ad46570c0335f8f93960df648d14`）、第 1 轮的 3 个（`t007s10-r1-mutants-d56e4a3e.log`，SHA-256 `ba2f0b4a660c7c5fd190390f9123fa259673084ee659e6c72f58ef7e90523924`）、本片的 15 个（`t007s10-mutants-d56e4a3e.log`，SHA-256 `396b8fae66f1c4dc33ebe3c65dfa3d43932f406679563030cc8612cdd2c3c994`）都被杀，没有未应用的。

第 4 轮审核的启动脚本 `reports/runtime/t007s10-r3/t007s10-r4.sh`，SHA-256 `de336ec6b5207fd75e0ab7fd1b265a0191a7728d0bfb3388db5f99779795ebdb`。

## 第 4 轮

审核 `agent/T007-structure-job...d56e4a3e`，三点差异，重点是第 3 轮的修复（`25849d1a..d56e4a3e`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T131450Z-r4.nOr6im` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s10-r4.json`，SHA-256 `272d9db1c4ca6c248f40e270e1142d6d3471d4adcc732f7eca667bfb437ed937`。

结论：要修改，0 高 2 中 0 低，没有跟进。审核认为第 3 轮的四项修复都有效、没有新的实现错误，还有两处验收缺口。高、中级意见 3、3、2、2，没有达到停审的条件（2、2 之前是 3），继续第 5 轮。2 条都先在 `d56e4a3e` 上核实，都成立。

- **R4-F01（中）重新抽取期间资源保持 `failed` 的验收没有覆盖运行与等候重试。** ADR-063 第 3 条与验收要求资源在任务结束以前一直是 `failed`；成功的用例只在排队时看一次，接着直接跑到成功；次数上限的用例从第 11 次开始，下一次超时就失败到底；`retry_wait` 的用例只是手改任务状态以后看刷新被拒。工作进程若在重新抽取开始时把资源改回 `partial`（成功时 `MAKE_CURRENT` 改成 `ready`，失败到底时 `FAIL_RESOURCE` 改回 `failed`），原来的断言照样通过，用户在几分钟的退避期间看到的状态就错了。
  - 用例：从真的三次超时失败开始刷新，第 4 次又超时：任务 `retry_wait`、次数 4/6，资源仍是 `failed`、回执整份不变；每次尝试启动解析子进程时从另一连接读到任务 `running`、资源 `failed`；第 5 次读出，资源 `ready`。ADR-063 第 3 条写明排队、运行、等候重试时都是 `failed`，验收补上。
- **R4-F02（中）重新抽取的用例没有核对用户的原始输入在失败与重试以后完整保留。** T007 的验收要求解析失败时用户的原始输入仍在；`unread` 只存一个裸链接，看资源状态、原件引用与回执，不看 `ingestions.raw_payload` 与 `resource_sources.raw_input`；回执的标题与类型来自资源行，重新抽取读的是原件，失败或刷新的路径丢了备注、空白或请求的其他字段，这些用例照样通过。`test_cancel_retry_api.py` 的原文保留断言走的是存入任务失败，不经这条重新抽取的路径。
  - 用例：链接写在多行文字里、带首尾空白，hints 带两行备注与标签；存入请求在任何任务运行以前留下（`input_text` 与 `hints` 与请求一致），资源来源的 `raw_input` 是原文；抽取失败到底、刷新排队、读出以后，存入请求、资源来源的整行与原件引用都不变。ADR-063 验收补上。

### 修复以前

脚本 `reports/runtime/t007s10-r4/before.py`（SHA-256 `61ae2a9b02721e41269161b9a507292c821121191be839ee8b03044bd069f558`），输出 `before-fix.out`（SHA-256 `cf0a49d83130f383e711cbec88d06a479dd418448fe9be9d008207e80d69c64c`），在干净的 `d56e4a3e` 上：
1. 2 条缺口写成 3 个变异体（工作进程的一次尝试读到失败的资源时把它改回 `partial`；抽取失败到底时裁掉原文首尾的空格；刷新时去掉存入请求里的 `hints`），原来的 62 个用例在每一个下都通过：缺口成立。
2. 写入新用例（`tests.py`，SHA-256 `6ea737211daed03df14e05a4733c4c7af0e2f9da2b7bb125548b7f135aa57636`）：新加的 2 个用例在原来的代码上通过（代码是对的，缺的是用例）。
3. 3 个变异体在新用例下都失败：运行期间读到的资源是 `partial`；资源来源的原文少了开头的两个空格；存入请求少了 `hints`。

### 修复

提交 `9a709004`，只改用例与文档：`tests/security/test_refresh_api.py`（`tests.py` 写入的 2 个用例；另外用例改为自己导入 `app.content.sandbox`，见下）、ADR-063（脚本 `fix.py`，SHA-256 `5e86061ee780a2e48b1a3535e1f5cac409b565d109ddac08b3d91445298fea02`：第 3 条写明排队、运行、等候重试时资源都是 `failed`；验收补上运行与等候重试期间、用户的原始输入）、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `85d1f26b8d31f1f0dcf8dbdf6671eafd20e0a9d7a23953f9230d94d1348b1aad`）。

提交以前，在工作树里依次跑了五组变异（`quick.sh`，SHA-256 `11042fb2d87f239a60b14bb37a10b21733adc1700b95a4a3981dddef4f583616`；输出 `quick.out`，SHA-256 `df509ab207a0f547b7ade4e0b1822627af985f75e4aa12629f3b6b44aad0e10b`），未变异时 64 个通过：第 4 轮的 3 个（`reports/runtime/t007-mutants/mutants-t007s10-r4.py`，SHA-256 `07107773d41a2fff35dc92b744f3b55864318f65f19ed5f4c6c825e742fc5e58`）都被杀（`quick-s10-r4.log`，SHA-256 `5240b18101cf778d41dbb5bc233eeb65020427bdc31d766841de0da664298206`）；第 3 轮的 3 个（`quick-s10-r3.log`，SHA-256 `dd231794729686985c397ea0b20c16d4b59078baf2f19cd8422ca520781a466a`）、第 2 轮的 4 个（`quick-s10-r2.log`，SHA-256 `6102d34a93d2f8769109243ff2a6d301ba46abc6f254236625a9952d8fa09bcd`）、第 1 轮的 3 个（`quick-s10-r1.log`，SHA-256 `8b17814caf1dda542f0eaa613745e8eb569f750f1fd020eb105706dcfc528070`）、本片的 15 个（`quick-s10.log`，SHA-256 `87f3fa984444382ecdabe93b16a6656cb6d4ea71504e37ce389aff0983de48a5`）都被杀。

第一次提交以前的检查（`precommit.sh`，SHA-256 `b75776784840e2577ae5d70f4c5cf3099d9ba843d921f278f51bc9a3881ea040`）mypy 不通过（`precommit-mypy-failed.out`，SHA-256 `00a20ae53c4675ea0fea3546e534f65abeea0b0e12165ed2bdb8ba5b7074eb7c`）：用例经 `extracting.sandbox` 取解析子进程的模块，`app.extracting` 没有显式导出它。改为用例自己 `from app.content import sandbox`（同一个模块对象），mypy 通过；第 4 轮的 3 个变异在改过的用例下再跑一遍，都被杀（`quick2.sh`，SHA-256 `ca4610e32928c0c6613299574db5bd9bebfc224f4763e7978070ad42382b92f6`；`quick2.out`，SHA-256 `5afec7392bf4123fc5a30d87c63945967b80ef48181a9da585b0de000abf857b`；`quick2-s10-r4.log`，SHA-256 `839ffaa1433eed1fa992730395fa96786db18630f2b234fcc88323c9bac863bf`）。再做的提交以前的检查（`precommit.out`，SHA-256 `8f6756188f490380588951243374e9772749c158004d144c25926c7d76a71706`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_refresh_api.py` 64 个、`test_extract_job.py` 208 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`9a709004` 上（脚本 `reports/runtime/t007s10-r4/run-s10r4.sh`，SHA-256 `a787b9ba015d0c1fb05a8d878ca418704fd8b6f9ab361715e235e520d79c05e6`；输出 `run-s10r4.out`，SHA-256 `b103d427aa8b8e9e7cbf6d59cb31ede968f116e63d11f69db6e8482f815c365f`；开跑以前确认集群上没有留下的 pytest 进程与客户端会话）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r4-check.out`，SHA-256 `852ed699dd9fbc4c7ef1c75280a9efa93d7baa5c2d35872e94dfbe412c91009b`）。
- `tests/security` 2551 个通过（`r4-security.out`，SHA-256 `52d6dffc826683c91d589add77dacc34368acd8d0683d33ae582dfa8f3f10950`），`tests/integration` 424 个通过（`r4-integration.out`，SHA-256 `e59c7e2218cd4af7c9ccd840a942e0c9a341574aacdeab55c5b00e9b9c33cc0c`），各自一个进程，`-W error`。
- 分离检出上，未变异时 64 个通过：第 4 轮的 3 个变异都被杀（`t007s10-r4-mutants-9a709004.log`，SHA-256 `050f857e940fa826e0ad179345327e1ee3e8016f3f3d295ad14d8ea8d04e96d7`）；第 3 轮的 3 个（`t007s10-r3-mutants-9a709004.log`，SHA-256 `b23419b821a6b6e2bd64c68cef144306a136ced796f210b7de726cf40fcb59d4`）、第 2 轮的 4 个（`t007s10-r2-mutants-9a709004.log`，SHA-256 `e68adf29c178988cfbed17ccf2b0ddc73876ad9617a4a1b40c286a2b6be27e98`）、第 1 轮的 3 个（`t007s10-r1-mutants-9a709004.log`，SHA-256 `9b29728125acf484090b965098bd91573da2753120ce596d2ea9b5ffbfc310a4`）、本片的 15 个（`t007s10-mutants-9a709004.log`，SHA-256 `03d255457738ca970e5a891a947faf090f873cd03d48b37634e671701e345bd4`）都被杀，没有未应用的。

第 5 轮审核的启动脚本 `reports/runtime/t007s10-r4/t007s10-r5.sh`，SHA-256 `decb15ab0544bec64362397d3a7af5767088ea2b8c0867356788cc32189dd44c`。

## 第 5 轮

审核 `agent/T007-structure-job...9a709004`，三点差异，重点是第 4 轮的修复（`d56e4a3e..9a709004`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T143233Z-r5.heDl8I` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s10-r5.json`，SHA-256 `971709dede3d8be33ef491f1eff4a6f1492b0b350c0541219462ae373757bbad`。

结论：要修改，0 高 2 中 1 低，没有跟进。审核认为刷新的实现没有新的运行时缺陷，第 4 轮的两项验收仍有漏检，ADR-063 对撤销范围的描述不够准确。第 1–5 轮的高、中级意见是 3、3、2、2、2：第 5 轮 ≥ 第 4 轮 ≥ 第 3 轮，连续两轮没有减少，按收敛检查停审，修好第 5 轮的意见以后只对修复差异做收口复核。3 条都先在 `9a709004` 上核实，都成立。

- **R5-F01（中）重新抽取运行期间没有核对回执不变。** ADR-063 第 3 条与验收要求任务运行与等候重试期间回执都不变；`watched` 在第 4、5 次尝试时只记任务与资源的状态，整份回执只在第 4 次超时、进入 `retry_wait` 以后比了一次。`getIngestion` 按抽取任务的状态算项的状态（`fetching_now`），它若在任务 `running` 时把已成功的项显示为处理中、等候重试时又恢复，用例照样通过。
  - 用例：`watched` 也读整份回执，两次运行期间都与刷新以前留下的回执相同。
- **R5-F02（中）原件保留只比了引用编号。** `kept()` 的第三项只是 `resources.source_artifact_id`；外键只保证 `artifacts` 那一行在，允许它成为 `deleted` 或 `quarantined`。重新抽取成功写回时误把原件标为删除，资源照样 `ready`、版本在、编号不变，原来的断言都通过，而 `storage.read` 与下载都要求 `available`。
  - 用例：`kept()` 加上原件那一行（`SELECT *`）与经 `storage.read` 读出的记录（`test_fetch_job.record_of`，用例为此引入 `config` 夹具）；失败到底以后断言那一行 `available`、没有删除时刻；失败到底、刷新排队、读出以后都不变。ADR-063 验收补上。
- **R5-F03（低）ADR-063 把能删除的调用方撤销说成必然把新建资源放进回收站。** ADR-040 的回退与 `ingestions.TRASH` 还要求没有别的来源、使用者没改过（`user_revision = 1`）、没有标注；浏览器会话撤销存入，被另一次存入用过的失败文章也会留下，仍能重新抽取，且因原来的存入已撤销而不排结构任务。
  - 修复：ADR-063 第 1 条写明只放合 ADR-040 回退条件的新建资源，撤销以后留下的文章（只能存入的调用方撤销，或不合回退条件）仍满足条件时同样重新抽取。读 `ingestions.TRASH` 核实。

### 修复以前

脚本 `reports/runtime/t007s10-r5/before.py`（SHA-256 `1c94f8e80febb8e73e26c81d08ff08294baf11376f68cced465e94a661df34db`），输出 `before-fix.out`（SHA-256 `91a050304698c1f53e80cfb8cb2775f3d3ddd4523e32df36bb6e76a60e870408`），在干净的 `9a709004` 上：
1. 2 条中级的缺口写成 2 个变异体（抽取任务 `running` 时回执把项显示为处理中；读出曾失败的文章时把原件标为删除），原来的 64 个用例在每一个下都通过：缺口成立。R5-F03 是文字，读 `ingestions.TRASH` 的条件核实。
2. 写入新用例（`tests.py`，SHA-256 `5e54b0591f100e83d5620e9a4aeaf04d4e0b3e5a307dd65d82dc08da8e4e60a7`）：改过的 2 个用例在原来的代码上通过（代码是对的，缺的是用例）。
3. 2 个变异体在新用例下都失败：运行期间读到的回执里项是 `processing`；读出以后经存储读原件得到 `NotAvailable`。

### 修复

提交 `550fc77f`，只改用例与文档：`tests/security/test_refresh_api.py`（`tests.py` 写入的改动：R5-F01 运行期间也读整份回执、R5-F02 原件的行与读出的记录，引入 `config` 夹具、`AppConfig` 与 `test_fetch_job.record_of`）、ADR-063（脚本 `fix.py`，SHA-256 `af416c8194bf4a47069b87faa31d7bd984fc3200645be132d9ed49ac673bf1b0`：第 1 条写明撤销只回退合 ADR-040 条件的新建资源，撤销以后留下的文章仍满足条件时同样重新抽取；验收写明原件的行与读出的记录不变）、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `52a91dc8016a15ac0419b1395bc7482be9047fc919540e2ac60928a1143381d9`）。

提交以前，在工作树里依次跑了六组变异（`quick.sh`，SHA-256 `a114a7475bb8d70187ca167fc7e491fb6ef30468e412e3420807be8bf094856e`；输出 `quick.out`，SHA-256 `fff4ffcd1a06d8838cb93e58cc55811e20853e861e33f2a98b0401f53f7f9e97`），未变异时 64 个通过：第 5 轮的 2 个（`reports/runtime/t007-mutants/mutants-t007s10-r5.py`，SHA-256 `062fecb2835f982691a89da7336702846bbf718bb3f6725de2583062c276fd19`）都被杀（`quick-s10-r5.log`，SHA-256 `df061dde998bfd9ad6c73db94d85756cdb5a0b5fd514dbaf973400358b6c6deb`）；第 4 轮的 3 个（`quick-s10-r4.log`，SHA-256 `c834f6c4843b327734607f540acb61426ac98cc1fb18289b3313750c73985a9c`）、第 3 轮的 3 个（`quick-s10-r3.log`，SHA-256 `c21c8d4fe49b29815000aac40fd0c5f450e39e9aa6701cae2bdabe9fd907da7f`）、第 2 轮的 4 个（`quick-s10-r2.log`，SHA-256 `27a64c2d4436a9e7b0fd856b5bb61e275ca573bdc51b7ff24ff6f6f8ba06e52b`）、第 1 轮的 3 个（`quick-s10-r1.log`，SHA-256 `78aae6cef0d527872dc674908f9300a4030280b268d28aa461d9aa7642808cd8`）、本片的 15 个（`quick-s10.log`，SHA-256 `65b9afe1e96b937c625c0f914bf7aec737b7b3ea029a9d9c8f3cf80aa6979d31`）都被杀。

提交以前的检查（`precommit.sh`，SHA-256 `1d1ffd159dba32b8553ad93cf86df163f146b142c1ce74c0fc9cc36de854ba9d`；输出 `precommit.out`，SHA-256 `1e2aabdc52fe186600224842050c86add36396b81ca7289dc6249fe4ae430130`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_refresh_api.py` 64 个、`test_extract_job.py` 208 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`550fc77f` 上（脚本 `reports/runtime/t007s10-r5/run-s10r5.sh`，SHA-256 `b2246be9ae752bf1ad017ac57e24be13dd1ad2f042924bda7f010cddad20d04a`；输出 `run-s10r5.out`，SHA-256 `ebcb5023be5a7b62df94a5f38236eeb04ab3265fcd8deb50b0456d65eb0fa904`；开跑以前确认集群上没有留下的 pytest 进程与客户端会话；与收口复核同时跑）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r5-check.out`，SHA-256 `88de034a3e9f75627419f8791420b32e9bcf94d2876a18e1d909656ee4609296`）。
- `tests/security` 2551 个通过（`r5-security.out`，SHA-256 `0559f9ac8a421bca043b8693421e85a1aea26d1b93e63102ac513a9f7702bf2b`），`tests/integration` 424 个通过（`r5-integration.out`，SHA-256 `f088333866d5ef4eb594ad3a494225a1da7db4b62f560d0ba82eb0366d7dde45`），各自一个进程，`-W error`。
- 分离检出上，未变异时 64 个通过：第 5 轮的 2 个变异都被杀（`t007s10-r5-mutants-550fc77f.log`，SHA-256 `10703c44c2bb484cbf25fa3463ee3a1b24ca087abd3081f365ae3f0affa6a2e7`）；第 4 轮的 3 个（`t007s10-r4-mutants-550fc77f.log`，SHA-256 `a6276017ddd021670be0856fd4009019d36710b9e3bddf185653c81e1f25ed75`）、第 3 轮的 3 个（`t007s10-r3-mutants-550fc77f.log`，SHA-256 `1edb8e6be80907c3760dc4f0bc6a757a6517765b05a8eeaaaf45ec828b65778b`）、第 2 轮的 4 个（`t007s10-r2-mutants-550fc77f.log`，SHA-256 `912710748ac45d24347c35e7f95b83c73a5b97536bd7c6946831d6d76e0c2a56`）、第 1 轮的 3 个（`t007s10-r1-mutants-550fc77f.log`，SHA-256 `597776f434178900354c87e6e7b5e4d90dac7c40af501e36b232cb743905fe95`）、本片的 15 个（`t007s10-mutants-550fc77f.log`，SHA-256 `928978673732230ecc47c2fd23e30bbde0ae986959e3e7186fba76e7e00eef59`）都被杀，没有未应用的。

## 收口复核

只审第 5 轮的修复差异 `9a709004..550fc77f`。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T154802Z-rclosing.9g16NW` 里 `codex.log` 的 `model:` 行与 `meta.txt`。启动脚本 `reports/runtime/t007s10-r5/t007s10-closing.sh`，SHA-256 `9f72d156f25841eae970c5f5c08271dfb82bfa12c0739b19883f3d29e52c38bf`。`review.json` 的副本是 `reports/runtime/t007-review/t007s10-closing.json`，SHA-256 `c338ed997e7e1932a00279cbe0fc8e3eccb22337bc8faea401a08b906bf3a603`。

结论：**通过**，0 高 0 中 0 低，没有跟进。原话：“收口复核通过。R5-F01、R5-F02 的新增断言能捕捉所述回归，R5-F03 的撤销条件与实际实现一致。未发现修复引入新的高、中级缺陷，可合并本次修复。”

没有核查的（审核自己写明）：
- 受只读限制，没有跑 PostgreSQL 的集成测试，也没有复现变异测试，只静态核对断言、夹具与执行路径。这些用例在提交以前的检查与下面的批次里跑过。
- 没有重新审查指定提交范围以外的既有实现与已明确排除的问题。

最终验证就是受审的提交 `550fc77f` 上的批次，见第 5 轮“修复以后的检查与变异测试”（`reports/runtime/t007s10-r5/run-s10r5.out`，SHA-256 `ebcb5023be5a7b62df94a5f38236eeb04ab3265fcd8deb50b0456d65eb0fa904`）。收口复核以后没有再改代码与用例，只有这份记录的提交。

第 10 片的审核到此结束：第 1–5 轮的高、中级是 3、3、2、2、2，第 5 轮按收敛检查停审，收口复核通过；15 条意见（12 中 3 低）全部核实成立，没有误报。产品代码只在第 1 轮改过（R1-F01：抽取那一支锁住任务行以后再读一次资源）；第 2–5 轮都是用例缺口与 ADR-063 的措辞，每条用例缺口修复以前都写成变异体，在旧用例下存活、新用例下被杀，变异体留在 `reports/runtime/t007-mutants/mutants-t007s10-r1.py` 至 `-r5.py`，以后每次批次都重跑。修复带进来的缺口 7 条，都由后一轮发现并已修复：
- R2-F01、R2-F03 出自第 1 轮（撤销并发用例的先后；ADR-063 验收的“回执不变”与正文太少的网页的用例）；
- R3-F01、R3-F03 出自第 2 轮的用例（回执只取四个字段；抓取任务只比部分列）；
- R5-F01、R5-F02 出自第 4 轮的用例（运行期间不读回执；原件只比引用编号）；
- R5-F03 出自第 1 轮写进 ADR-063 第 1 条的撤销说法。

后续待办（不在本片）：第 2 轮的跟进，没有原件的文章在只能存入的调用方撤销存入以后刷新回 202，抓取任务直接结束为成功、没有重新抓取，属于 ADR-052 与 T006 的范围。

本片叠在第 9 片（`agent/T007-structure-job`，BLOCKED）上，第 9 片又叠在 BLOCKED 的第 5、6 片与更下面的 T007 第 1–3 片上，所以本片的 PR 要等它们处理完；ADR-063 改了 `docs/26_ADR.md`，按合并分级由人合并。
