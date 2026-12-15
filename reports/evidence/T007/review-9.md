# T007 第 9 片审核记录：结构任务（ADR-062）

本片叠在 T007 第 8 片 `agent/T007-structure` 上（审核范围是相对它的三点差异），审核合同是 ADR-062 第 1–4 条，以及它引用的 docs/09 第 1、3 节、docs/10 第 4 节、docs/12 第 4、6、7 节、docs/05、docs/06、docs/16 第 3 节、ADR-031、ADR-044 第 3 条、ADR-058、ADR-060、ADR-061。

本片的改动：
- 合同（提交 `58a0956`）：ADR-062；docs/29 第四十四批；`MANIFEST.json`。
- 实现（提交 `b10915a`，变异测试以后 `8a53cdb`）：
  - `backend/app/structuring.py`（新）：结构任务。排队（抽取的写回里）、给模型看的块、请求、读回复、应用、写回新版本；回复的计数与标记、回收进程的判定与警告照意图任务。
  - `backend/app/extracting.py`：写出版本时在同一事务里排结构任务（存入的人记在载荷里）。
  - `backend/app/cli.py`、`tests/e2e/backend.py`：worker 处理结构任务。
  - `backend/app/prompts/structure.md`、`backend/app/contracts/structure_ops.schema.json`：指向仓库里的提示词与 schema 的链接（同意图任务）。
  - `tests/security/test_structure_job.py`（新）：17 个测试、20 个用例；`tests/unit/test_cli.py`：worker 启动时列出的处理类型。
  - 手写新增约 350 行代码（其中模块的说明约 60 行）与 475 行测试，超过 400 行的建议值：任务的排队、请求、应用与写回是一个整体，拆开以后前一半没有可验收的结果（不写版本的结构任务）；测试占一半以上。

审核之前：`test_structure_job.py` 20 个；跑全部阶段的测试文件（`test_extract_job.py`、`test_fetch_job.py`、`test_ingestions_api.py`、`test_cancel_retry_api.py`、`test_refresh_api.py`）与 `tests/unit/test_cli.py` 338 个；`tests/unit` 与 `tests/contract` 1194 个，都通过（`-W error`）；ruff、mypy 通过；规格校验 docs、reference、design、manifest、db 五档 PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–8 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s9.py`（SHA-256 `88f808be48cadf1f3f87b4fb6fe2017a3b43bf9cbb9f906cad2fe517f98ff253`）：42 个变异体，每个去掉或削弱一条规则：
- 排队：不排、载荷里是别人、去重键没有提示词版本；
- 读版本：不再是当前版本也问；
- 给模型看的：不限块数、不截断、没有父块、只看块本身的类型、没有层级、没有“已折叠”、顶层块倒序、子块倒序、请求里的版本号不对、写的空间小了、不要求 JSON；
- 读回复：任何版本的回复都收、不再问、不合格的不标记、问三次；
- 应用：读到的是别的版本也应用、不比读到的内容、没给模型看过的块也能点名、保真不过时再问、保真不过时把回复记为不合格、正文没变也写版本；
- 写回：不再是当前版本也写、不标记合格、来源哈希取结果的、管线版本不对、解析器版本不对、没有原件、原件不登记、不复用同一个键的版本、`revision` 不加一；
- 报告：不记拒绝、记下理由、不记调用；
- 回收进程等第三次、数别的用途、不警告；没有模型时任务失败、模型没有回复时任务失败。

在分离的检出里各跑一次 `tests/security/test_structure_job.py`（`-x -W error`）。

- `b10915a`：日志 `t007s9-mutants-b10915a.log`（SHA-256 `70db00826ae7682dbd1a4a455a32f6904bdb945feff5730b44586a64c9987039`）。未变异 19 个通过；41 个被杀，“没有‘已折叠’”活下来：没有测试给模型看清洗折叠了的块。补了测试。
- `8a53cdb`：日志 `t007s9-mutants-8a53cdb.log`（SHA-256 `3f004d270fa2e0b064528e9ed668289e68cceb7049e4c4ee8cee04d6871c4acc`）。未变异 20 个通过；42 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

第 8、9 片一起：`8a53cdb` 上 `scripts/run_gates.py --established`（分离的检出，工作区干净，2026-12-09 01:01–01:35 PST）：G0、G1（776 + 3）、G2（1194）、G3（385）、G4（190）、G6（2101）全部 PASS。结果 `reports/runtime/20261209T090132-gates/gates.json`（SHA-256 `238aebdd4e0ee28a92182537f7d0aaa2a3f94458877fa11759c5edbdcaa5287d`），副本在 `reports/runtime/t007s9-gates-8a53cdb/`（不入库）。

## 合入第 8 片审核以后的终版（审核之前）

第 8 片的审核在收口复核通过以后结束（`reports/evidence/T007/review-8.md`），它的终版 `f728e059` 由 `44364408` 合入本片。本地分支比远端多一个提交（`fe209038`：把第 5 片 DNS 替身的修复叠上来的合并，没有推送），它的内容已经在第 8 片的终版里，照本地分支合入。冲突两处：
- `MANIFEST.json`：重新生成。
- `backend/app/extracting.py`：第 7 片的审核把项的查询（`ITEM`）拆成 `LINK` 与 `LINKABLE`、在写回里读，与本片的改动（尝试里读存入的人，`Cleaned.saver`，在写出版本处排结构任务）冲突。取第 8 片的（即第 7 片终版，ADR-060），本片的改动在它上面重做（脚本 `merge-extracting.py`）：存入的人在写回里读（`SAVER`，存入记录的 `created_by`），结构任务在 `_current` 里排，写出的版本与直接用的已有版本（docs/09 第 4 节）都经过它；存入记录不在了就不排。
- 另外，第 8 片第 1 轮（R1-04）让 `structure._apply` 不再有返回值，`tests/security/test_structure_job.py` 里它的替身跟着不返回。

### 审核之前的检查与变异测试

`44364408` 上（脚本 `reports/runtime/t007s9-merge/run-s9-premut.sh`，SHA-256 `7c045efb96be28ac656bcfea79621cb256a5445b727ca63d460ce470ea7ef454`；输出 `run-s9-premut.out`，SHA-256 `d29399e1378a712f0993c8691b8d4117c3229a1df866a09d01441a4571b3f467`；合并脚本 `merge-extracting.py`，SHA-256 `bf1108a39fcac4dc3659cf34e4422659c85e193d7c59fd80d005a62ba20c1617`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`validation/test_contracts.py::test_checkpoints_and_agent_state`）（`merge-check.out`，SHA-256 `799c83a8ee50f1d5581cb16181b6d47c34f01793414c06e0220f9f5455c5967a`）。
- 门禁 G1（792 + 3）、G4（190）PASS（`scripts/run_gates.py --gates G1,G4`，2026-12-13 19:20–19:28 UTC，`gates-g14.out`，SHA-256 `973058dfd6ccafdbc608bf5d54d51cb02ac618d2cf92d33c896602c0c170a69e`；结果 `reports/runtime/t007s9-merge-g14-44364408/gates.json`，SHA-256 `0dbcd550d8f127e9cb7a487496b8f1c92380670ca870968804513ca5344f0fb3`）。
- `tests/security` 2454 个通过（`merge-security.out`，SHA-256 `6c8c11c9fb1f0d7c94f516e5037daad7483ff333ac7e04826800ceec6bb5a358`），`tests/integration` 387 个通过（`merge-integration.out`，SHA-256 `eee1c79df6bfe8af79ad4894120b4d029335dc37b3304e8a6e5cfd0851aef137`），各自一个进程，`-W error`。
- 分离检出上本片的 42 个变异（`mutants-t007s9.py`，SHA-256 `88f808be48cadf1f3f87b4fb6fe2017a3b43bf9cbb9f906cad2fe517f98ff253`）：40 个被杀；“不排”与“载荷里是别人”没有应用（合并重写了那几行），未变异 20 个通过（`t007s9-mutants-44364408.log`，SHA-256 `216270d9057b21271a4cec8a8345e7850b39294925f278de1e0a4b27ab49ec27`）。这两个移植到 `mutants-t007s9-merge.py`（SHA-256 `c00de588e6cb43f9f5890e271e9621dd7c8a5512c86726224e01f005822ae3b8`）：都被杀（`t007s9-merge-mutants-44364408.log`，SHA-256 `1f28f2f9a66a5f4d2cd3ef8ea6e729bf60e31b0aa94c7ee4cc7f07a96786b731`）。

第 1 轮审核的启动脚本 `reports/runtime/t007s9-merge/t007s9-r1.sh`，SHA-256 `8509da42a6f714b99b7253c1865538b4d9c8fe9cd72a09965082fff8f215a229`。

## 第 1 轮

审核 `agent/T007-structure...44364408`，用三点差异。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T191921Z-r1.Huvp2m` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r1.json`，SHA-256 `5ad0520d0c2b492a57a2b552a2244b8a7a33e2c7135f03d5feabf5ed4902bec4`。

结论：要修改，2 高 5 中 0 低。7 条都先在 `44364408` 上核实，全部成立。另有两条跟进事项，都早于本片：T007 验收要求 M1 生成文章版本的作者为 `ai`，库里只允许 `parser` 与 `user`（留给生成文章补建的那一片）；docs/09 第 3 节写默认心跳 20 秒，worker 按 90 秒租约的三分之一续租，即 30 秒。

- **R1-F01（高）同键复用会激活没有核对或已拒绝的版本。** `ADD_VERSION` 冲突以后 `SAME_VERSION` 只读 `id` 就设为当前版本，同键的行可能是 `candidate` 或 `rejected`。
  - 修复：结果的键（同一资源、输入、解析器、带提示词的管线）已经有版本时不问模型，已核对的设为当前版本，不是已核对的任务失败（`version_not_validated`），同抽取任务（ADR-058 第 3、6 条）。读版本的语句一并读出同键版本的状态（`READ_VERSION` 的 `same`）。写回在那一行的锁下（`LOCK_SAME_VERSION`，`FOR SHARE`，到提交）读状态，不是已核对的抛出，写回不成，租约过期以后下一次尝试照第 1 步让任务失败。
  - 用例：再跑一次复用同键版本、不问模型（原来问第二次）；同键版本是 `candidate`、`rejected` 时任务失败、规则版本仍是当前版本；另一个事务锁着那一行把它改为 `rejected`，写回等它提交、不激活，下一次尝试让任务失败。
- **R1-F02（高）保真失败的终态跨不过租约。** 保真失败时 `_mark(..., True)` 先单独提交，失败另开事务写；其间丢了租约，接手的尝试不把这次调用算进去，会再问模型，回收进程也认不出保真失败。
  - 修复：调用记录里另记 `faithful` 为 false（`output_valid` 仍为 true，`UNFAITHFUL`），在失败以前提交。下一次尝试问之前、回收进程（`JobType.ends`）读同一条统计（`TALLY`），有这条记录就以 `CONTENT_REVIEW_REQUIRED` 结束、不再问。`ai_runs.result` 只是多了一个键，不改表与合同。
  - 用例：记下以后、写回失败以前把租约换掉；还有次数时下一次尝试、最后一次时回收进程，都以 `CONTENT_REVIEW_REQUIRED` 结束，模型只问一次。
- **R1-F03（中）读到别的版本时，不合格的回复仍会再问。** 修复：先看读到的是不是这个版本，再看回复合不合格；不是这个版本就结束，回复合不合格照实记。用例：原来的用例加上回复不合格的一组（原来问两次、以 `invalid_output` 失败）。
- **R1-F04（中）回收进程与接手的尝试对“读到了却没核对”的回复数法不一样。** 修复：回收进程照工作进程的数法，被丢弃的与读到了却没核对的（`succeeded` 而没有 `output_valid`）都算没被采用，在途中的调用不算（没读到回复）。用例：一个被丢弃、一个没核对的，回收以 `invalid_output` 结束、有警告；一个被丢弃、一个在途中的，仍是 `lease_expired`。工作进程的数法加了用例（之前的尝试留下一个被丢弃、没核对、在途中的各问一次，两个被丢弃的不问）。意图任务的回收（`pipeline._intent_ends`）有同样的差别，早于本片，不在本片改，记为跟进事项。
- **R1-F05（中）写回等资源的锁以后，`updated_at` 可能倒退。** 修复：`MAKE_CURRENT` 用 `statement_timestamp()`。用例：模型回答期间另一个事务锁住资源，写回等它的时候它改了 `updated_at` 再提交；写回以后的 `updated_at` 晚于它写的，`revision` 加一。
- **R1-F06（中，只缺用例）两个 200 的上限没有独立锁住。** 用例：201 个段落、第一段 201 个字，不改常量：给模型看前 200 个块、第一段前 200 个字；对第 200 个块的操作应用，对第 201 个的拒绝（`unknown_block`）。
- **R1-F07（中，只缺用例）没有私有路由与连接器等待的用例。** 用例：资源自己的策略禁用、生成关闭、只许本地而私有槽空着都不问、任务成功；私有槽是连接器的，任务等待（`waiting_connector`）；第一个回复不合格以后资源改为只许本地，第二问照新的策略不问。

另外：每次尝试的循环改为最多 `TRIES` 次（每次都有一个回复被丢弃），不靠记录也有界。

### 修复以前

脚本 `reports/runtime/t007s9-r1/before.py`（SHA-256 `9f7f14f6131ae6edc4a9198ec0d22dea05e87f3fb6d5808e78ba0d791e702f21`），输出 `before-fix.out`（SHA-256 `e7782147aba2565748845bc9d512362a33521430fd6c9ad2606ecb04fa646d3f`），在干净的 `44364408` 上：
1. R1-F06、R1-F07 说的缺口写成三个变异体（块数 201、截断 201、连接器的条目当作没有模型），原来的 20 个用例都放过（退出码 0）。
2. 写入新用例（`tests.py`，SHA-256 `d445ff7f42b4e615ecb68706ed669e2f0bc8baf38398a315bfa4b4185ddcc5af`）：R1-F01 的 4 个、R1-F02 的 2 个、R1-F03 的 1 个、R1-F04 的 1 个、R1-F05 的 1 个失败；R1-F06、R1-F07 的用例在原来的代码上通过（只缺用例）。
3. 同样三个变异体，新用例都抓到（退出码 1）。

### 修复

提交 `048830ec`（脚本 `fix.py`，SHA-256 `3a59cb11dd0454ab18e4c91d7e50bb2c2ddd7cc2f9ea19a0fc937c096e8d6ade`；`fix-tests.py`，SHA-256 `2d1588aee090d860ce031d2249983535329de3d62b6fce6319616e99cc0ce02e`，mypy 指出的取行写法）：`backend/app/structuring.py`、`tests/security/test_structure_job.py`、ADR-062（第 2 条的第 1、2、4、5 步，第 3 条，代价，验收）、docs/29 第四十四批、`MANIFEST.json`。

提交以前，第 1 轮的变异体在工作树里先跑了一遍（`quick-r1.log`，SHA-256 `9aae6db1ba0dff068b97213cb22d994bc16ca36ab309bdb96911e1249380d6e0`）：27 个里 26 个被杀；移植的“保真不过时再问”活下来：改成 `continue` 以后，下一轮照记录以 `CONTENT_REVIEW_REQUIRED` 结束，只有第二问的结果不保真时才落到 `invalid_output`，没有用例。保真失败的用例加了一组“第一个回复不合格、第二个不保真”（`fix-tests-2.py`，SHA-256 `2f0b18d79d5b965d376e9634022194e09bcd035fcc44cef7f702a72e2ca0c61c`），那个变异体被杀（`quick-survivor.log`，SHA-256 `2e3498e63fb40d553bd5fc2972d2ba90ec8a71f331a39410714771c818e137f7`）。

提交以前的检查（`precommit.out`，SHA-256 `dc5e7ed8ae57e14db6c2c2d6626595957f03936d325a29fc8572e36759bf70c7`）：`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 40 个通过；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`048830ec` 上（脚本 `reports/runtime/t007s9-r1/run-s9r1.sh`，SHA-256 `cbd5d00f0e0f1baae8abefea2ba0f25dea6d0f537267d22a90005d39510eeea7`；输出 `run-s9r1.out`，SHA-256 `675326cab2cf141e0ca31c3a403b059627a5326d72eb39e2a80873b2ab7754e0`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r1-check.out`，SHA-256 `817e78c484842ef3f6787b703038ab56168b89b4ea2bef94777d92b6cc3a0eb4`）。
- `tests/security` 2474 个通过（`r1-security.out`，SHA-256 `780e477914d4164408e3577949b422d8275c7195aa607c0f72ce1ed37c1152bb`），`tests/integration` 387 个通过（`r1-integration.out`，SHA-256 `d57de24f00db504cfb12994026c1e069c9808c6f50bc2438523a4182e9047683`），各自一个进程，`-W error`。
- 分离检出上：第 1 轮的 27 个变异（`mutants-t007s9-r1.py`，SHA-256 `1e66dd47f8ef6d9a6893714ee2fa45674a9dadeef9c4225fe5c7b5fc94dcad63`）都被杀（`t007s9-r1-mutants-048830ec.log`，SHA-256 `3b81ea24e93d8dea5017512fb1216a501380a622464db0fb6d5caffba853f790`）；本片的 42 个里 34 个被杀，8 个没有应用（这一轮与合并重写了那几行），都已移植：6 个在第 1 轮的变异里、2 个在合并的变异里（`t007s9-mutants-048830ec.log`，SHA-256 `a64941df2df213810bcc8135872fc956a8d0cd9538a7b8aa1ff77c4aace303cb`）；合并的 2 个都被杀（`t007s9-merge-mutants-048830ec.log`，SHA-256 `cb192b4f65e63b893cf69f97e176ab6e642dee9dca9fc9cd31930b18453a6600`）。未变异时 40 个通过。

第 2 轮审核的启动脚本 `reports/runtime/t007s9-r1/t007s9-r2.sh`，SHA-256 `024d5a719cb393a01147693ab711b2173565c0f81a6aeec84bc0c5181a19cd94`。

## 第 2 轮

审核 `agent/T007-structure...048830ec`，用三点差异，重点是第 1 轮的修复（`44364408..048830ec`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T202534Z-r2.Jxpt3R` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r2.json`，SHA-256 `5bc50c2d8b6b518e2296a6f93dc5be2a5c1cad0bb3f30ff7c89e5e9d2e970c40`。

结论：要修改，2 高 3 中 0 低（第 1 轮 7 条）。5 条都先在 `048830ec` 上核实，全部成立。

- **R2-F01（高）工作进程把在途中的调用当成被丢弃的回复。** 工作进程按 `spent`（含 `reserved`、`running`）数到两次就以 `invalid_output` 失败，回收进程只数被丢弃的；之前的尝试留下一个在途中的调用、这次的回复不合格，任务就以 `invalid_output` 结束（不可重试，`jobs.fail` 不照回收的数法改）。
  - 修复：工作进程与回收进程共用一个判定（`_decided`），只按读到了回复而没被采用的（被丢弃的、读到了却没核对的）数，到 `TRIES` 才是 `invalid_output`；没有读到回复的调用（在途中、失败、结果不明）不算。每次尝试最多问 `TRIES + 1` 次，问完仍没有结论按 `invalid_output` 结束。
  - 用例：接手计数的用例加上在途中、已预留、失败、结果不明各一个的组（都再问两次）；原来在途中、已预留的两组以 `invalid_output` 结束、只问一次。
- **R2-F02（高）已经记下的保真失败被版本检查与同键复用绕过。** 第一次尝试记下保真失败以后丢了租约，接手以前资源换了当前版本、或结果的键有了版本，接手的尝试先看版本：任务成功、复用别的版本、或以 `version_not_validated` 失败，只有回收进程以 `CONTENT_REVIEW_REQUIRED` 结束。
  - 修复：判定的顺序是保真失败、版本不再是当前的（什么都不做，成功）、结果的键已有版本（已核对的复用，不是的 `version_not_validated`）、被丢弃的到了次数（`invalid_output`），工作进程与回收进程都照它。
  - 用例：保真失败的用例在两次尝试之间分别什么都不变、换了当前版本、键上有已核对的版本、键上有候选版本，接手的尝试与回收进程都以 `CONTENT_REVIEW_REQUIRED` 结束，不激活别的版本。原来换了当前版本、键上有已核对的两组任务成功，键上有候选版本的以 `version_not_validated` 失败。
- **R2-F03（中）丢了租约的尝试仍能写下决定终态的标记。** `_mark` 单独一个事务、只按调用记录更新，不看租约。
  - 修复：标记在任务行的锁下（`jobs.LOCK`）写，拿到锁以后用数据库的时间核对租约（`jobs.STILL_HELD`）；租约已经不是这次尝试的，什么都不写，尝试放弃（`Drop`，`lease_lost`）。
  - 用例：读到回复以后、标记以前租约被换掉：保真失败不记下，调用记录仍是读到了却没核对，下一次尝试再问一次、合格的回复被采用（原来记下了 `faithful` 为 false）；另一个事务锁着任务行、让租约过期再提交，标记等它、什么都不写（原来不等，用例报“没有等待”）。
- **R2-F04（中）最后一次尝试遇到键上的版本没有核对时，失败的原因丢了。** 写回发现键上的版本不是已核对的就抛出，等租约过期；已经是最后一次时回收进程只看调用记录，以 `lease_expired`（或 `invalid_output`）结束。
  - 修复：回收进程读调用记录以外，也读版本（还是不是当前版本、键上版本的状态），照同一个判定结束：键上的版本不是已核对的以 `version_not_validated` 结束，版本不再是当前的成功，键上的版本已核对的仍是 `lease_expired`（写回本可以复用它，只是没写成）。
  - 用例：模型回答期间键上出现候选版本，最后一次尝试（第一个回复，以及一个被丢弃以后的回复）以 `version_not_validated` 结束（原来 `lease_expired`、`invalid_output`）；最后一次租约过期，换了当前版本的成功、键上候选版本的 `version_not_validated`、键上已核对的 `lease_expired`（原来都是 `invalid_output`）。
- **R2-F05（中，只缺用例）没有回复的用例不看后面的尝试。** 用例改为跑完每一次尝试：每次都再问一次（失败的调用记录逐次多一个），之前是 `retry_wait`，最后一次以 `http_status` 失败，规则版本仍是当前版本。

### 修复以前

脚本 `reports/runtime/t007s9-r2/before.py`（SHA-256 `7ac03cc4dfa907c24bee9bafd8bbc53cc229efa35eb9ea4c9c9807b0c5699e20`），输出 `before-fix.out`（SHA-256 `f4941b0402a032b3c8818de0b466761fed8aae908dd82cc1ede41184536a0220`），在干净的 `048830ec` 上：
1. R2-F05 说的缺口写成一个变异体（失败、结果不明的调用也算用过），原来的 40 个用例都放过（退出码 0）。
2. 写入新用例（`tests.py`，SHA-256 `1401b1e67737d5226486a00cf63cb66fa409122c30ffc6839bf9511269a5eac4`）：R2-F01 的 2 个、R2-F02 的 3 个、R2-F03 的 2 个、R2-F04 的 5 个、R2-F05 的 2 个失败。
3. 同样的变异体，新用例抓到（退出码 1，5 个失败）。

### 修复

提交 `ebce2f42`（脚本 `fix.py`，SHA-256 `950d598740e918be7da2ecb2d086a55d7c359c07e75d18fb4f865c40fadd1dfb`）：`backend/app/structuring.py`、`tests/security/test_structure_job.py`、ADR-062（第 2 条第 1 步、第 4、5 步的结尾，第 3 条，一条代价，验收）、`MANIFEST.json`。docs/29 第四十四批的摘要不变。

提交以前，第 2 轮的 22 个变异（`mutants-t007s9-r2.py`，SHA-256 `3fb7271fbd970f21058663dee9b6e1e03f62a09b6ca7a528b80db70bdc340e73`：这一轮的每条规则去掉或放宽、R2-F05 的缺口，以及本片与第 1 轮被这一轮重写的变异的移植）在工作树里先跑了一遍（`quick-r2.log`，SHA-256 `572ded658658d0b973044209c1db0e0a78471170be31d46649aaf7fdafb8c802`）：21 个被杀；移植的“保真不过时再问”（`Fail(REVIEW)` 改为 `continue`）活下来，它与原代码等价：标记已经在租约下提交，下一轮先读到它，同样以 `CONTENT_REVIEW_REQUIRED` 结束、不问模型；能问模型的那一轮之前每一轮都丢弃了一个回复，所以它最多是第 `TRIES` 轮（从 1 数），后面总还有一轮。第 1 轮的 27 个（`quick-r1.log`，SHA-256 `979f9c6df494c593192f3e5a78e81e3f147a55627f070a8081d5e734a87f8569`）18 个被杀，9 个没有应用，都已移植到第 2 轮的变异里。

提交以前的检查（`precommit.out`，SHA-256 `a5ee1522263b4fab09646ab220515cd43b346268ad81acdbca4fe6eeaeeed73b`）：`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 58 个通过；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`ebce2f42` 上（脚本 `reports/runtime/t007s9-r2/run-s9r2.sh`，SHA-256 `283d8c5c33f9771cce83facce0853704b3b524dbe60587d6f7dfbf234830669e`；输出 `run-s9r2.out`，SHA-256 `78afeb6207013a96cd09fed6eee7a64bbd56ccc45ee6f7f2e912e1d3be5f9e17`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r2-check.out`，SHA-256 `0d9f03e3b19a5e7b88480af2daf6add155ad82ed424d82e5457064060edc56c3`）。
- `tests/security` 2492 个通过（`r2-security.out`，SHA-256 `e2c3719619110f722bf0ae19f9043f45b42cd57fbf89e00671c87513a967016c`），`tests/integration` 387 个通过（`r2-integration.out`，SHA-256 `557752cf2ecf146ce28ad02c6008b87a901585573dfcc896bff74f05a67a116c`），各自一个进程，`-W error`。
- 分离检出上，未变异时 58 个通过：第 2 轮的 22 个变异 21 个被杀，活下来的是上面说的等价变异（`t007s9-r2-mutants-ebce2f42.log`，SHA-256 `993f8b335d466947bf6e44253d33d93ee40bec2edfbe7ce2ccfcd5b260023621`）；第 1 轮的 27 个 18 个被杀、9 个没有应用（都已移植到第 2 轮）（`t007s9-r1-mutants-ebce2f42.log`，SHA-256 `9d9ffd7f422155cfb8986b6c17d093ef3942f370d77bd8c15a74406af544031a`）；本片的 42 个 32 个被杀、10 个没有应用（2 个移植在合并的变异里、6 个在第 1 轮、2 个在第 2 轮）（`t007s9-mutants-ebce2f42.log`，SHA-256 `a8f22a8c0ade8cfafd9b192c2973e3fcd8a812ff04c1ae1c24df0b66b33f3af7`）；合并的 2 个都被杀（`t007s9-merge-mutants-ebce2f42.log`，SHA-256 `3c4907b24fa22142c5c8cdee3bf40517f4af93b7fd833b21c770126078f62821`）。

第 3 轮审核的启动脚本 `reports/runtime/t007s9-r2/t007s9-r3.sh`，SHA-256 `2f3b4948ae13634a642fb8c8101ceeaddc6d09d7e66acbd6889fa1480e570aa4`。

## 第 3 轮

审核 `agent/T007-structure...ebce2f42`，用三点差异，重点是第 2 轮的修复（`048830ec..ebce2f42`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T212844Z-r3.3kKH4t` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r3.json`，SHA-256 `fa4be47026207c8483697db51b3f5c1fae8794f08d0bf3660667da10a36ed67a`。

结论：要修改，2 高 3 中 0 低（第 1、2 轮 7、5 条）。5 条都先在 `ebce2f42` 上核实，全部成立；R3-F02 的后果比意见说的窄（见下）。

- **R3-F01（高）撤销还在进行的存入以后，结构任务照样问模型、激活结果。** 结构任务不挂在存入记录上（第 1 条），撤销（`cancelIngestion`）只撤销带这次存入 `ingestion_id` 的任务；一项读成版本、另一项还在等的存入被撤销以后，那一项的结构任务照样问模型，资源进了回收站（会话撤销）或保留（只能存入的令牌撤销）都一样，问模型期间撤销的，结果照样设为当前版本。ADR-040 要撤销停止存入其余的工作，并点名由分阶段的任务（T006、T007）实现。
  - 修复：资源的来源都是已撤销的存入时（`KEPT`；还有别的来源，没撤销的存入或不是存入的，就不算），结构任务什么也不做，与版本不再是当前版本同列（`_decided` 的第二步，工作进程与回收进程一样）。写回先锁资源来自的存入记录（`LOCK_SAVES`，`FOR SHARE`，按 id 顺序），再锁资源的行并读 `KEPT`：撤销先锁存入记录、再锁它建的资源，同一个顺序，先提交的撤销被等到、照它提交以后的状态。不改撤销的接口，也不让结构任务挂在存入上（去重键与载荷不变）。
  - 用例：两项存入，一项读成版本、一项等着再试，会话与只能存入的令牌各撤销一次：问模型以前撤销的，不问；问模型期间撤销的，结果不设为当前版本；都只有规则版本，任务成功。同一个网页另有一次没撤销的存入时照常整理。另一个事务锁着存入记录并把它改为已撤销，写回等它提交、不激活。回收进程把来源都已撤销的任务记为成功。
- **R3-F02（高）标记等调用记录那一行的锁期间租约过期，仍会提交。** `_marked` 锁任务行、核对租约以后才写标记，写可能等 `ai_runs` 那一行的锁（例如删除模型条目时 `ON DELETE SET NULL` 改调用记录），其间任务行的锁挡着心跳，租约可能过期，标记照样提交。后果比意见说的窄：标记的事务一直锁着任务行，回收与领取都要这一行，接手的尝试只能在标记提交以后开始，读到的标记是真的（回复确实不保真）；但它违反 ADR-062 第 3 条“丢了租约的尝试不写标记”的字面要求。
  - 修复：写下标记以后、提交以前，在同一个事务里、仍锁着任务行时核对租约（数据库的时间），租约没了就回滚、返回 False（尝试放弃）。
  - 用例：领取时租约 2 秒；另一个事务锁着那条调用记录，标记等它，等到数据库的时间过了租约再提交：标记返回 False、什么都没写（原来返回 True、写下了结果不保真）。
- **R3-F03（中）结果不保真的标记两次写不成，任务按处理器的错误重试。** `_mark` 第二次抛出的数据库错误逃出 `run`，worker 按 `handler_error` 可重试写失败；调用记录只是读到了却没核对，下一次尝试再问模型（之前有一个被丢弃的，就以 `invalid_output` 结束）。
  - 修复：结果不保真已经定了，标记两次写不成时尝试照样返回 `Fail(CONTENT_REVIEW_REQUIRED)`，失败的写回（`jobs.fail`）核对租约；它也写不成时，这次回复留作读到了却没核对的（写进代价）。
  - 用例：标记两次被拒（替身抛出 `OperationalError`），任务以 `CONTENT_REVIEW_REQUIRED` 失败、模型只问这一次；之前有一个被丢弃的回复时也一样（原来分别是 `retry_wait` 与 `invalid_output`）。
- **R3-F04（中，只缺用例）回复被丢弃以后先看版本的那一轮没有用例。** 第 2 轮把每次尝试改为最多 `TRIES + 1` 轮，最后一轮只读版本、不问模型；把循环改回 `TRIES` 轮，原来的用例都通过。用例：两个回复都不合格，第二个回复期间键上有了已核对的版本，复用它、任务成功；有了候选版本，以 `version_not_validated` 失败；都不记为 `invalid_output`、没有警告；第一个回复期间换了当前版本，不再问。
- **R3-F05（中，只缺用例）跨租约的保真用例走错了路径。** 用例里包着 `_mark` 的替身不返回它的结果（`None`），`run` 因而总是走“租约已丢”（`Drop`），没有走标记成功、`Fail` 被 `jobs.fail` 的租约核对拒绝的路径；`revision` 的断言也在第 2 轮去掉了。修复：替身返回标记的结果并断言它为 True；断言 `revision`，只许用例自己换当前版本的那一次加一。

### 修复以前

脚本 `reports/runtime/t007s9-r3/before.py`（SHA-256 `29f01721c813c3793d6a90c0986c6aeb0045a99a5ba276adfdb37b9edf3b7b20`），输出 `before-fix.out`（SHA-256 `5ade2fe1457ca34cae5bcf31e34b872218ef2f1876ffe3e75fedd4cfd291413c`），在干净的 `ebce2f42` 上：
1. R3-F04 说的缺口写成一个变异体（每次尝试少一轮），原来的 58 个用例都放过（退出码 0）。
2. 写入新用例（`tests.py`，SHA-256 `beae1bf497caed1d4d492c5ced78b6d76cc4c24bcd7bfadb8ff53f701db7b1ef`）：R3-F01 的 5 个失败（回收进程、问模型以前用令牌撤销、问模型期间用会话或令牌撤销、写回等存入记录的锁），2 个通过：问模型以前用会话撤销的，资源已进回收站，原来的 `generate.step` 就不交出它的内容；另有一次没撤销的存入的，照常整理（护着修复不过头）。R3-F02 的 1 个、R3-F03 的 2 个失败；R3-F04、R3-F05 的用例在原来的代码上通过（只缺用例）。
3. 同一个变异体，新用例抓到（退出码 1，2 个失败）。

这份输出之前跑过两次（`before-fix-draft.out`，SHA-256 `4ae1b30ebd2e9c09e4a7da668370c8431e8a85983db65b4a57f54304bd1f643f`；`before-fix-draft2.out`，SHA-256 `d5676c0fd821019c6753a21e5e74931aad1dd18c7b66d6b16b8955a4a60fced7`），用例本身有错，改了重跑：R3-F04 的用例把假模型的调用次数数错了一个（替身在 `after` 之前已经记下这次调用），在第一个回复期间就改了版本；另一次存入的用例数了整个工作区的来源（第二次存入的另一个链接也建了资源），`revision` 也在合并以前取（合并会写资源）。

### 修复

提交 `aae211fa`（脚本 `fix.py`，SHA-256 `21c0c5b9a12d1dc324cd24c3a410a8385ff50f94006b6a9dc06622d85ca80571`）：`backend/app/structuring.py`、`tests/security/test_structure_job.py`、ADR-062（第 2 条第 1、5 步，第 3 条，两条代价，验收）、docs/29 第四十四批、`MANIFEST.json`。

提交以前，第 3 轮的 13 个变异（`mutants-t007s9-r3.py`，SHA-256 `4f6586aaba3edc8ef9f8f8d6b4314f1a8227248e86fa1dcba8eb51f8c0005677`：这一轮的每条规则去掉或放宽、R3-F04 的缺口，以及本片与第 2 轮被这一轮重写的变异的移植）在工作树里先跑了一遍，都被杀（`quick-r3.log`，SHA-256 `5b7cf16334e9423006a48401cd39f2f11c57c77c8489cc1ca2cd49ce1e00842f`）。第 2 轮里的等价变异（保真不过时改为 `continue`）移植过来以后被杀：标记两次写不成时没有记录，`continue` 会再问模型（R3-F03 的用例）。第 2 轮的 22 个（`quick-r2.log`，SHA-256 `afc5e689d01779490501da98b634a74f248240b2a5f0dbe512c835c5dc85c5bd`）20 个被杀，2 个没有应用，都已移植到第 3 轮。

提交以前的检查（`precommit.out`，SHA-256 `6b47ef01ef4dd497829928743cd0fc42e09ddce00fe97f65d0edd9a66dcd2839`）：`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 71 个通过；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`aae211fa` 上（脚本 `reports/runtime/t007s9-r3/run-s9r3.sh`，SHA-256 `ea59881f59a6735e3446c1e3089c03f90bdddbb54a25b86dde3096c9d7806011`；输出 `run-s9r3.out`，SHA-256 `26fe54fc040d5e8f6c3bf0e1f3d5742cbcc211841bc692a2591caf378eccc738`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r3-check.out`，SHA-256 `e6f869d9344c0b22837935b4f6031f0a9da958036b43c7903f8a2d898d5d0f30`）。
- `tests/security` 2505 个通过（`r3-security.out`，SHA-256 `02087a4c36a62e9fdab72231befeab18d020a8a5312d8c476604a99fc7ca6575`），`tests/integration` 387 个通过（`r3-integration.out`，SHA-256 `f097e91df2dd1d188f1883f3f3741f95c7f9ac888726cbfea6bbcdaafefb55cb`），各自一个进程，`-W error`。
- 分离检出上，未变异时 71 个通过：第 3 轮的 13 个都被杀（`t007s9-r3-mutants-aae211fa.log`，SHA-256 `c841b85db9a46163c9386369d230279a25bb8f0c2e9add616b06de12697087ab`）；第 2 轮的 22 个 20 个被杀、2 个没有应用（都已移植到第 3 轮）（`t007s9-r2-mutants-aae211fa.log`，SHA-256 `eca3561266cd1c5f8737d63835f9e17c47d92f6f26e3f0ddf8d5fb7cba9451eb`）；第 1 轮的 27 个 18 个被杀、9 个没有应用（`t007s9-r1-mutants-aae211fa.log`，SHA-256 `5f90d3ab5cc259bd7218fe4526ea00742187b57e2754e5f2acb47de328c600be`）；本片的 42 个 31 个被杀、11 个没有应用（2 个移植在合并的变异里、6 个在第 1 轮、2 个在第 2 轮、1 个在第 3 轮）（`t007s9-mutants-aae211fa.log`，SHA-256 `3fc3d1f7cef8efef0b3172200f5650528ef49615a70b25ceaddd989161da1dc3`）；合并的 2 个都被杀（`t007s9-merge-mutants-aae211fa.log`，SHA-256 `39cea38e18304c288eec3e6030502da9ba7db141f80a97591aaefdc63dfec96e`）。

第 4 轮审核的启动脚本 `reports/runtime/t007s9-r3/t007s9-r4.sh`，SHA-256 `bad6f68ccfbe9b20501d5226a63cde72c698fb1cb62d745d5f3b8636ac26f6c6`。

## 第 4 轮

审核 `agent/T007-structure...aae211fa`，用三点差异，重点是第 3 轮的修复（`ebce2f42..aae211fa`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T224209Z-r4.Th7VWx` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r4.json`，SHA-256 `23d03b9c5ac881fee8a469780d544494fa6a4ef5364a6c8b6dada9b3a7be27bb`。

结论：要修改，2 高 2 中 0 低（第 1–3 轮 7、5、5 条）。4 条都先在 `aae211fa` 上核实，全部成立。R4-F01、F02、F04 都出在第 3 轮按资源的来源判定（`KEPT`）上：这一轮不再修补它，改为让结构任务挂在读这个网页的那次存入上，直接用撤销接口已有的机制，来源判定随之去掉。

- **R4-F01（高）读完版本以后、问模型以前撤销存入，模型照样收到正文。** `_read` 在自己的事务里看 `KEPT`，事务结束以后才问模型；只能存入的令牌在这期间撤销，资源保留，结构任务不挂在存入上，租约照样有效，出口最后核对的只有回收站、路由与租约。
  - 修复：结构任务是读这个网页的那次存入的任务（`jobs.ingestion_id`；不挂条目，`item_id` 仍为空）。撤销存入本来就作废它的任务、清空租约（`CANCEL_JOBS`）：出口发请求以前核对租约，挡住这次调用；问模型期间撤销的，写回核对租约被拒。抽取在写回里排结构任务时带上这次存入（`SAVER` 多读存入的 id）。同一个版本的结构任务已经由另一次存入排过时（另一次存入、另一个人），`jobs.enqueue` 报 `DuplicateJob`；排队时接住，原来的任务不变，抽取照样成功（原来两个人存到同一个版本时抽取会失败：载荷里的请求人不同）。`KEPT`、`LOCK_SAVES` 与回收进程里的那一步都去掉。
  - 用例：抽取排的结构任务挂在这次存入上。两项存入（一项读成版本、一项等着再试），用会话或只能存入的令牌撤销，分别在问模型以前、读完版本以后、模型回答期间：任务都是已撤销，模型最多被问了模型回答期间的那一次，没有新版本。同一个网页另有一次存入、它被撤销：任务是第一次存入的，照常整理。结构任务属于另一次存入时，重新抽取成功，任务不变。
- **R4-F02（高）写回锁的存入集合可能漏掉并发合入的新来源。** `LOCK_SAVES` 与 `LOCK_RESOURCE` 各用自己语句的快照（READ COMMITTED）。写回等第一次存入的撤销期间，另一次存入合入同一个资源并提交：`LOCK_SAVES` 没锁到它，`LOCK_RESOURCE` 却把它算作有效来源；它的撤销不锁这个资源（这个资源在它那里是 duplicate），可以在 `KEPT` 判真以后、写回提交以前完成，于是来源全部撤销了，结构版本照样激活。
  - 修复：不再按来源判定。任务的存入只有一个，排队时定下，以后不变；写回先锁它（`LOCK_SAVE`，`FOR SHARE`），再锁资源，与撤销的顺序（存入、它的任务、它建的资源）一致。撤销先拿到存入记录的，写回等它，而且不先拿任何撤销接着要锁的行，不会死锁；写回先拿到的，撤销等写回提交。
  - 用例：（1）另一个事务锁着存入记录并把它改为已撤销，写回等它；等待期间任务行与资源行都能不等待地锁到；那个事务提交时作废任务、清空租约，写回被拒，任务已撤销。（2）写回等第一次撤销期间，另一次存入把网页合入这个资源（两个来源）；第一次撤销提交（它的任务那一部分多锁一会儿，写回因而过了资源的锁、停在任务行上），另一次存入也撤销：任务已撤销，没有新版本。
- **R4-F03（中）结果不保真的标记两次写不成时，`jobs.fail` 仍可能把任务改判成功。** 成立，不改代码。`jobs.fail` 对每类任务都先看 `JobType.ends` 的判定，这是任务框架的规则；标记两次写不成时没有“结果不保真”的记录，判定按第 1 步的顺序走：版本已不是当前版本的，任务无事可做、记为成功，结果本来也不会被采用。这条界限写进 ADR-062 的代价，用例把它固定下来：回答期间换了当前版本，任务成功、不写版本。意见里的另一种情形（模型回答期间撤销唯一的存入）这一轮起随存入撤销，不再走这条路。
- **R4-F04（中，只缺用例）来源判定的用例没有覆盖不是存入的来源，也没有覆盖多个存入全部撤销。** 把 `KEPT` 的 `LEFT JOIN` 改成 `JOIN`、`IS DISTINCT FROM` 改成 `<>`，原来的用例都通过。成立；这一轮的修复去掉了来源判定，这条随之不再适用。

### 修复以前

脚本 `reports/runtime/t007s9-r4/before.py`（SHA-256 `bf271b2433bb035ef61a631300847412605d81ea818a493a0e778b2744addcfc`），输出 `before-fix.out`（SHA-256 `a70acdc88a80914fd126fc70f285acfe66d16353b94a5d1ed63172110b118fb9`），在干净的 `aae211fa` 上：
1. R4-F04 说的两个缺口写成变异体（`KEPT` 的 `LEFT JOIN` 改成 `JOIN`；`IS DISTINCT FROM` 改成 `<>`），原来的 71 个用例都放过（退出码 0）。
2. 写入新用例（`tests.py`，SHA-256 `80c95a505e24ab5b6c0938ec7cde0468d27cfc13596dc11b80086b3ceee34f38`）：R4-F01 的 9 个失败。排出的结构任务不挂存入；6 种撤销情形里任务都是“成功”而不是“已撤销”，其中令牌在读完版本以后撤销的，模型被问了 1 次（应为 0 次）；另一次存入被撤销的那个用例里，任务不挂第一次存入；结构任务属于另一次存入时，重新抽取撞上 `DuplicateJob`，抽取以 `handler_error` 等着重试。R4-F02：合入期间撤销的用例失败，两次存入都撤销了，结构结果仍被设为当前版本；锁的顺序那个用例在原来的代码上通过（原来的 `LOCK_SAVES` 也在资源之前），留作这一轮锁序的护栏。R4-F03 的 3 个用例在原来的代码上通过：回答期间换了当前版本的，任务就是记为成功，这正是写进代价的那条界限。

这份输出之前跑过一次（`before-fix-draft.out`，SHA-256 `827f0d24d039b0e6eb1fd7d529b9d5bc5428dae477551464bddc91c6b55f334e`；当时的用例 `tests-draft.py`，SHA-256 `9cec65e580ee8c0036ba04052a8af2c1e7f344f8881526b2ceb2547eeab3eac6`），用例有错，改了重跑：结构任务属于另一次存入的那个用例只把抽取任务重新排队，资源已有当前版本，抽取直接结束、根本没走到排结构任务（`queue` 没被调用），改为先清空资源的当前版本，让抽取找到已有的版本（docs/09 第 4 节）、重新设为当前版本再排任务；另外两个用例把“问了几次模型、设了哪个版本”的断言挪到任务状态之前，修复以前的输出才看得出模型被问到、结果被设为当前版本。

### 修复

提交 `3187f4fa`（脚本 `fix.py`，SHA-256 `08f4b2ffa7c98cf499dc51d1fc5ccbe246f4ec62dd5a97029ef67c2c5e11e532`）：`backend/app/structuring.py`、`backend/app/extracting.py`、`tests/security/test_structure_job.py`、ADR-062（第 1 条，第 2 条第 1、5 步，第 3 条，代价，验收）、docs/29、`MANIFEST.json`。

提交以前，第 4 轮的 8 个变异（`mutants-t007s9-r4.py`，SHA-256 `1c3e67c731375e1323c42790347e47a1b1895ba45a37c55d4a35cc4faf39c4d3`：这一轮的每条规则去掉或放宽，以及第 3 轮与合并时被这一轮重写的变异的移植）在工作树里先跑了一遍，都被杀（`quick-r4.log`，SHA-256 `a1ef6572b772455f6e6d67428814c8232c5aaf85c17e0e2fa49c53ab0209aad3`）。第 3 轮的 13 个（`quick-r3.log`，SHA-256 `104118f195fff306fd07dad8ee3b53f0360d0acc8320739b293403a3ccf0c627`）7 个被杀，6 个没有应用：5 个是来源判定的规则，这一轮整条去掉，它们由第 4 轮写回锁存入的两个变异接替；1 个移植到第 4 轮。

提交以前的检查（`precommit.out`，SHA-256 `1d5063b4ad8f6680bc062598d33ff512af250d181cbd0ac837c4fee0d70148ad`）：`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 75 个通过；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。另跑了相邻的抽取、撤销与重试、意图任务的用例，460 个通过。

### 修复以后的检查与变异测试

`3187f4fa` 上（脚本 `reports/runtime/t007s9-r4/run-s9r4.sh`，SHA-256 `267fd122bb78cea684fea05ee19829c8c42f18bfd871fde34f44a1bc34cf8ae5`；输出 `run-s9r4.out`，SHA-256 `7b635dbed24bff0ae76a6a66238f88617ccdf164d8307b0213bea2e24d125ea2`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r4-check.out`，SHA-256 `2a324f9f44e63cbd1d86df58456a037cb33d12d71112fb58218ce9608616fa9c`）。
- `tests/security` 2509 个通过（`r4-security.out`，SHA-256 `a2b832cfafeaa3dfbe83c6553683a94e8ce2469a47879a452ac6780e9c7a65aa`），`tests/integration` 387 个通过（`r4-integration.out`，SHA-256 `b97c9470a27fde7804aab54226620ab39945c955dbe5fe56e2a909ca33bc254a`），各自一个进程，`-W error`。
- 分离检出上，未变异时 75 个通过：第 4 轮的 8 个都被杀（`t007s9-r4-mutants-3187f4fa.log`，SHA-256 `f71d91f9974c1c90d3c245d75ee4e4e89667922f3c71056c3b43a3a875156786`）；第 3 轮的 13 个 7 个被杀、6 个没有应用（5 个是去掉的来源判定，1 个移植到第 4 轮）（`t007s9-r3-mutants-3187f4fa.log`，SHA-256 `beb4f9f44f4cbc91afc78df2b9f4fbcf3e653d925ddc8535d854f1d7dc262a66`）；第 2 轮的 22 个 20 个被杀、2 个没有应用（`t007s9-r2-mutants-3187f4fa.log`，SHA-256 `dc5fda0b9015935edfdcaaa8d74d337a7947c1395e1b5b8fc19d2e5d369ac863`）；第 1 轮的 27 个 18 个被杀、9 个没有应用（`t007s9-r1-mutants-3187f4fa.log`，SHA-256 `5b4b2b5e49e82a751145c17405168344d78bda443a38a73867ae77a1700ea5ab`）；本片的 42 个 31 个被杀、11 个没有应用（`t007s9-mutants-3187f4fa.log`，SHA-256 `378d3d68f359240bb0bee82dd4bb72e3605773345fcd85f8958b545a44375191`）；合并的 2 个都没有应用，已移植到第 4 轮并被杀（`t007s9-merge-mutants-3187f4fa.log`，SHA-256 `f981b1ff7091599f76521897ccf8923a5e83d4138664583ed3ed91082203ea20`）。没有应用的都已移植到后来的轮次。

第 5 轮审核的启动脚本 `reports/runtime/t007s9-r4/t007s9-r5.sh`，SHA-256 `5a06d0b51cd5ee8eb2a76e99410e08814640ec0f7333a0138284264cf01f684e`。

## 第 5 轮

审核 `agent/T007-structure...3187f4fa`，用三点差异，重点是第 4 轮的修复（`aae211fa..3187f4fa`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T000256Z-r5.TGONxs` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r5.json`，SHA-256 `b179a928776399f96d5239bbaa3981ec5e9a0178d8fa390d740b2bfc12207538`。

结论：要修改，1 高 2 中 0 低（第 1–4 轮 7、5、5、4 条），另有 3 条后续事项（见下）。3 条都先在 `3187f4fa` 上核实，全部成立。

- **R5-F01（高）存入撤销以后，管理员重试仍能重启结构整理。** 撤销只撤销还没结束的任务（`CANCEL_JOBS`），已失败的结构任务（例如预算用完）保持失败；管理员以后重试它（`admin_job_action`），新租约有效，`_read` 只看版本，任务照样问模型、写回新版本。另一个入口：撤销以后管理员重试已失败的抽取任务，`SAVER` 照样为已撤销的存入排出新的结构任务。
  - 修复：任务所属的存入已撤销，与版本不再是当前版本同样处理（`VERSION` 的 `current` 里加一条，工作进程读版本时与回收进程都看），任务什么也不做、记为成功；`SAVER` 不返回已撤销的存入，抽取不排结构任务。写回不另查存入的状态：撤销总是同时撤销存入还没结束的任务并清空租约，写回最后的租约核对就会拒绝；已失败的任务被重试时，撤销已经提交，读版本那一步就看得到。
  - 用例：两项存入里一项读成版本、另一项等着再试，结构任务（出口报预算用完）或抽取任务（解析器崩溃）先失败，用只能存入的令牌撤销（失败的任务保持失败），管理员重试它：模型没被问，没有新版本，结构任务记为成功；抽取任务重试的，不排结构任务。回收进程把存入已撤销的任务记为成功。
- **R5-F02（中）标记两次写不成、失败写回成功以后，管理员重试会丢掉保真失败的结论。** 失败写回只写失败，调用记录里没有 `faithful=false`；管理员重试清零次数、清掉错误码，那次回复被算作读到了却没核对的，任务再问模型，可能激活新版本；之前有一次不合格回复的，会改判 `invalid_output`。这超出了 ADR-062 写明的界限（标记与失败写回都写不成时才可能再问）。
  - 修复：任务框架允许失败带一个写回（`worker.Fail.write`；`jobs.fail(write=)`，三条路径都照做）。它与失败在同一个事务里，像完成的写回：先核对租约，写完再锁任务的行；类型的 `ends` 读得到它，`when_failed` 的记录排在它后面。结构任务的保真失败总是带着这条标记（先单独写一次，留着跨租约用；失败时再写一次）。这也去掉了第 4 轮 R4-F03 记作代价的那条界限：其间换了当前版本，任务照样以 `CONTENT_REVIEW_REQUIRED` 失败。
  - 用例：标记两次被拒的三种情形（第一个回复、之前有一个被丢弃的、回答期间换了当前版本），任务都以 `CONTENT_REVIEW_REQUIRED` 失败，调用记录带着标记；管理员重试以后照样这样结束，不再问模型。框架的用例：普通类型、有 `ends` 的、有 `when_failed` 的，失败的写回在锁任务行以前写，`ends` 读得到它，`when_failed` 的记录也在；租约没了，两样都不写。
- **R5-F03（中）旧尝试的写回与新租约的出口加锁顺序相反。** 写回先锁资源，最后才锁任务的行；出口最后一次核对时先锁任务的行（`FOR SHARE`），再锁请求涉及的资源。旧尝试过了首次租约核对、锁着资源的时候，租约被接手，新尝试的出口锁着任务行去等资源，旧写回锁着资源去等任务行，两边互相等，数据库中止其中一个，可能白耗新尝试的一次机会。
  - 修复：写回在锁存入以后、锁资源以前锁任务的行（`jobs.LOCK`，到提交为止），与出口、撤销的顺序一致；任务结束时再拿这把锁，不用等待。
  - 用例：回复读完、出口的锁已经放开以后，另一个事务像出口那样锁着任务的行（`FOR SHARE`）；写回等它，等待期间资源的行能不等待地锁到（`FOR SHARE NOWAIT`）；它提交以后，写回照常完成。

后续事项（审核给出，不在本片）：保留期清理还没实现，以后要处理 `ai_runs.job_id` 与 `jobs.ingestion_id` 的外键；意图任务的 `generate.OF_SAVE` 也不看存入是否已撤销，管理员重试已失败的意图任务时的行为另行复核；T007 生成文章补建版本要求作者为 `ai`，数据库只许 `parser` 与 `user`，在补建那一片处理（已记在本片的后续里）。

### 修复以前

脚本 `reports/runtime/t007s9-r5/before.py`（SHA-256 `7c6d999f61aac4aff7c0db15f03cc7edb28f1e689edb2482d3ba29a302658f4c`），输出 `before-fix.out`（SHA-256 `c49df44fc771dfd6aa255c5020449e7bc6aeefb0a2286bc95f239275c70f4f65`），在干净的 `3187f4fa` 上写入新用例（`tests.py`，SHA-256 `31ab4ca9d9de3203a7f28dc72f497ff6f9d2a4d2f575eb993017787b8bfa1c97`），按三条意见各跑一组，都按预期失败：
1. R5-F01：3 个失败。管理员重试撤销以后已失败的结构任务（出口报预算用完）、已失败的抽取任务（解析器崩溃），模型都被问了 1 次（应为 0 次）；回收进程把存入已撤销的任务记为 `invalid_output` 失败（应为成功）。
2. R5-F02：3 个失败。标记两次被拒的三种情形，调用记录都没有 `faithful=false`（`None`，应为 `True`）；回答期间换了当前版本的那一种，任务记为成功（应为 `CONTENT_REVIEW_REQUIRED` 失败）。
3. R5-F03：1 个失败。另一个事务像出口那样锁着任务的行时，写回已经锁着资源的行，`FOR SHARE NOWAIT` 报 `LockNotAvailable`。

`tests/integration/test_jobs.py` 新加的框架用例测的是这一轮新加的参数（`jobs.fail(write=)`），修复以前没有可调用的对象，没在这里跑；它们由修复以后的检查与变异体护住。

提交的用例与 `tests.py` 只差两处：管理员重试的那个用例改为直接替换 `sandbox.run` 与 `generate.step`（原来经 `extracting.sandbox`、`structuring.generate` 取同一个模块，mypy 不认没有显式导出的属性），行为不变。

### 修复

提交 `541cea46`（脚本 `fix.py`，SHA-256 `6de000e450303ed174b08b16be66424adfe25959284b2c6517a0f00563642e64`）：`backend/app/jobs.py`、`backend/app/worker.py`、`backend/app/structuring.py`、`backend/app/extracting.py`、`tests/security/test_structure_job.py`、`tests/integration/test_jobs.py`、ADR-062（第 1 条，第 2 条第 1、4、5 步，第 3 条，代价，验收，影响的文件）、docs/29、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `ab704802ed1297d3a8614ef65d0e92065ac9305bafca9bbbeaaf88b9fcde1276`）。

提交以前，第 5 轮的 17 个变异（`reports/runtime/t007-mutants/mutants-t007s9-r5.py`，SHA-256 `bbcf3092d1b569bdc1667b5e01d1a287fefeb6a8916b1ff9af00e0a82de2ea28`：这一轮的每条规则去掉或放宽，以及第 1–4 轮被这一轮重写的变异的移植；先跑结构任务的用例，再在另一个进程里跑 `tests/integration/test_jobs.py`）在工作树里先跑了一遍，都被杀（`quick-r5.log`，SHA-256 `0e613d904b67ad7412602144dd8b66a189379cb2b6687585d94c599df8d1c3a4`）。第 4 轮的 8 个 7 个被杀，1 个没有应用（写回的锁顺序这一轮重写，移植到第 5 轮）（`quick-r4.log`，SHA-256 `a4811a8c5422133c4662c5bcae571dd50f16e50137ec64ff9754599bdccf33e0`）。第 3 轮的 13 个 4 个被杀，9 个没有应用：5 个是第 4 轮去掉的来源判定，1 个第 4 轮已移植，3 个（标记两次被拒的两条、坏结果再问的移植）移植到第 5 轮（`quick-r3.log`，SHA-256 `0fb4c919ad82ca87c95f8f7979bf8229727a0affe8cf9c4a739f139d8cfaaa62`）。另用 `anchors.py`（SHA-256 `eec4cb12d880f8c9e61e377b3c91b9b89f9692d4f572a5aea096b0ee43fa6794`）只数各变异的锚点、不跑用例：第 2 轮多出 1 个不应用的（回收进程读别的提示词版本的键，移植到第 5 轮），第 1 轮、本片、合并的与第 4 轮的批次一样。

提交以前的检查（`precommit.out`，SHA-256 `16ba75ffd7869d3c3ddf926005de8493ebf7c885c11b1bf792bb32448f72ccf8`）：`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 79 个、`tests/integration/test_jobs.py` 130 个通过；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。另跑了相邻的用例：抽取、撤销与重试、意图任务、抓取任务、探测进程、生成的 713 个，`tests/integration/test_worker.py` 58 个，都通过。

### 修复以后的检查与变异测试

`541cea46` 上（脚本 `reports/runtime/t007s9-r5/run-s9r5.sh`，SHA-256 `a5bc419f96ffc3cc60a0421679dfe101c1d15aded3d8a8349722a036572e05e5`；输出 `run-s9r5.out`，SHA-256 `47c49fc98bc44f77c2d2855c3ce8a3ad709077a0e6123bb8404d7416d254d063`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r5-check.out`，SHA-256 `54ee0b1a364fd74b8e4d04088f3ad1df289e20bb6ff9df02a9168ab57040d85d`）。
- `tests/security` 2513 个通过（`r5-security.out`，SHA-256 `9a8abdef52e0029d76bc4a312cedfc0e46eb97aab04bdd62caf85cb5d0a0ec21`），`tests/integration` 393 个通过（`r5-integration.out`，SHA-256 `21e9e2377ddbd630e6db9d7b467e3ae3a0a3882dce2e38473d06871f2bca32b8`），各自一个进程，`-W error`。
- 分离检出上，未变异时结构任务 79 个、任务框架 130 个通过：第 5 轮的 17 个都被杀（`t007s9-r5-mutants-541cea46.log`，SHA-256 `65b8c63e29bec4b530972bfd75f6bfe21368dc97417c0271db15d9ddd2602ac7`）；第 4 轮的 8 个 7 个被杀、1 个没有应用（`t007s9-r4-mutants-541cea46.log`，SHA-256 `e27d739bf5488646fa9304d8af5fc24efdb5c0c65a9d9f63e1ff9302cef43616`）；第 3 轮的 13 个 4 个被杀、9 个没有应用（`t007s9-r3-mutants-541cea46.log`，SHA-256 `027db9a5d584389c412d4a8e35be335d79db6da6cf63b90a779bfdaab541b30b`）；第 2 轮的 22 个 19 个被杀、3 个没有应用（`t007s9-r2-mutants-541cea46.log`，SHA-256 `97a8dda3c1c41c2b194433f87b832db8814db7cd99103d3a94fc9f7be7d991b6`）；第 1 轮的 27 个 18 个被杀、9 个没有应用（`t007s9-r1-mutants-541cea46.log`，SHA-256 `6ed3bf220a862966e2e33a303c509951adddea3539bb05b1aa5c67c7dd93e632`）；本片的 42 个 31 个被杀、11 个没有应用（`t007s9-mutants-541cea46.log`，SHA-256 `9412a59d7bf94036f42c2d8323c1494dc9e174e659e58fb801246d1f11730f3a`）；合并的 2 个都没有应用（`t007s9-merge-mutants-541cea46.log`，SHA-256 `82bd0fc00dcf9d487f0f9619aea2ccf639f1e47d18a1d9534015cdcd9b58a276`）。没有应用的与提交以前数锚点的结果一致，都已移植到后来的轮次并被杀。

第 6 轮审核的启动脚本 `reports/runtime/t007s9-r5/t007s9-r6.sh`，SHA-256 `2576735e0f3c614f040661816c5537050b53d856e53ae4f0a4cadbb2a5e6018e`。

## 第 6 轮

审核 `agent/T007-structure...541cea46`，用三点差异，重点是第 5 轮的修复（`3187f4fa..541cea46`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T013923Z-r6.wTRab0` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r6.json`，SHA-256 `da9260638cd24d68892cc5d607e1a44947afd6dc56bd6f7d75a277955f120543`。

结论：要修改，0 高 4 中 0 低（第 1–5 轮 7、5、5、4、3 条），另有 1 条后续事项（T007 补建生成文章的版本要求作者为 `ai`，数据库只许 `parser` 与 `user`，已记在本片的后续里）。4 条都先在 `541cea46` 上核实，全部成立；R6-F02、F03 是按锁顺序的静态推断，用例把各自要求的锁顺序固定下来。

- **R6-F01（中）`when_failed` 的返回值被丢掉。** 第 5 轮给失败加写回时，`when_failed` 那条路径的包装函数只把失败写回的返回值交给 `_write_then` 核对，`when_failed` 误写成协程、生成器或返回别的值时，失败照样提交，它该写的记录可能没写。没有带写回时也是这样，是这一轮引入的回退。
  - 修复：返回值的核对抽成 `jobs._plain`，`_write_then` 与这条路径都用它：失败的写回、`when_failed` 的记录，各自返回的不是 None 就拒绝、整体回滚。
  - 用例：`when_failed` 返回协程、生成器、异步生成器、上下文管理器或别的值（不带写回、带一个正常的写回），以及正常的 `when_failed` 带返回这些东西的写回：都拒绝（`TypeError`），任务仍在运行，什么也没写。原来的写回用例加上普通的失败（`jobs.fail(write=)`）。
- **R6-F02（中）结构任务的写回先锁调用记录，可能与意图任务的写回、删除模型条目互相等待。** `_store` 先写调用记录（`_checked`）再锁存入记录；意图任务的写回先锁存入记录再写自己的调用记录；删除模型条目经外键（`ON DELETE SET NULL`）改写指向它的调用记录。三者可能围成一圈。失败的标记、只记调用的写回（什么也没改变、正文是别的版本的）也是先写调用记录，再由框架最后锁任务的行。
  - 修复：任务的每个写回都先锁存入记录、再锁任务的行、再写调用记录（`structuring._noted`），结果的写回再锁资源；顺序与撤销（存入、任务、资源）、出口（任务、资源）、意图任务（存入、调用记录、资源）一致。
  - 用例：四种写回（结果、带标记的失败、什么也没改变、正文是别的版本的），别的事务锁着存入记录时都等它，其间调用记录那一行能不等待地锁到；放开以后照常结束。
- **R6-F03（中）同一版本的结构任务已属于别的存入时，抽取可能与那次存入的撤销互相等待。** 抽取的写回锁着资源去排任务，`jobs.enqueue` 遇到已有的去重键要以 `FOR KEY SHARE` 读那个任务；那次存入的撤销先锁它的任务（`FOR UPDATE`），再锁它建的资源。
  - 修复：任务框架加 `jobs.enqueue_unless_taken`：载荷照样核对，键空着才插入，已有任务时返回 None，不读也不锁那个任务；结构任务排队用它。
  - 用例：同一版本的任务属于另一次存入，别的事务像撤销那样锁着那个任务时重新抽取：抽取不等它，那个事务随后不等待地锁到资源；抽取成功，任务不变。框架的用例：键空着时排上，键已被同一个或别的任务占着时返回 None、不报错，占着键的任务被锁着也不等。
- **R6-F04（中，只缺用例）失败写回的用例证明不了顺序。** 把 `jobs.fail` 里失败的写回与 `when_failed` 的记录对调、或带写回时不问 `ends`，原来的用例都通过；也没有可重试的失败、写回期间丢租约的情形，工作进程的步骤时限用例没有覆盖失败的写回。
  - 用例：`ends` 据失败的写回判为成功（读不到就照失败），`when_failed` 的记录写下它读到几条失败的写回；四种情形（失败到底、可重试、写回之前租约已没、写回期间租约丢了）× 三种类型（普通、有 `ends` 的、有 `when_failed` 的）；工作进程两个步骤时限用例加上带写回的失败。

### 修复以前

脚本 `reports/runtime/t007s9-r6/before.py`（SHA-256 `c3cdab2322db40871f0e1f9208fe54d8cb242161efaa8c4537177a166b8c8847`），输出 `before-fix.out`（SHA-256 `d224359f29ff72dfc8d746563c997b20a7d86e10d7fe8d1ed8451aba82323ae3`），在干净的 `541cea46` 上：
1. R6-F04 说的两个缺口写成 `jobs.fail` 的变异体（失败的写回挪到 `when_failed` 的记录之后；带写回时不问 `ends`），原来的 6 个用例都放过（退出码 0）。
2. 写入新用例（`tests.py`，SHA-256 `6f619dcfbd9c8e2f17be84990163a46556ad0f450cf8a6d962f9aa04beae94a4`），各条意见的用例都按预期失败：R6-F01 10 个失败（`when_failed` 返回别的东西时都没报 `TypeError`，带不带写回都一样；返回协程的两个另报协程没被等待），失败的写回返回这些东西的 5 个，以及普通失败的写回的 5 个，在原来的代码上就会拒绝，留作护栏；R6-F02 4 个失败（结果的写回等存入时调用记录那一行已被它锁着，`LockNotAvailable`；另外三种写回根本不等存入，`the request never waited`）；R6-F03 结构任务的用例失败（抽取等着那个任务、锁着资源，`LockNotAvailable`），框架的用例因为还没有 `jobs.enqueue_unless_taken` 失败；R6-F04 的 12 个新用例在原来的代码上通过（这一条只缺用例），工作进程的两个新参数也通过（护栏）。
3. 同样两个缺口的变异体在新用例下都被杀：前一个 1 个失败（记录读到 0 条写回），后一个 2 个失败（应判为成功的成了失败与等待重试）。

提交的用例与 `tests.py` 只差一处：抽出 `another_body` 时，原来那个用例的参数化装饰器留在了新函数上，改回到用例上（修复以前的选择没有跑那个用例；四种写回的用例经 `another_body` 跑过，不受影响）。

### 修复

提交 `d93394fa`（脚本 `fix.py`，SHA-256 `6dbc0f2e38e2ad97c4014e2b52f39af4ce10328e42e0530f7ddfa0888faf3007`）：`backend/app/jobs.py`、`backend/app/structuring.py`、`tests/security/test_structure_job.py`、`tests/integration/test_jobs.py`、`tests/integration/test_worker.py`、ADR-062（第 1 条，第 2 条第 4、5 步，第 3 条，验收，影响的文件）、docs/29、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `92b8d9b85455d1df0f57f821e5c8b3f39766449df5723432407da50923bdcbf2`）。

提交以前，第 6 轮的 21 个变异（`reports/runtime/t007-mutants/mutants-t007s9-r6.py`，SHA-256 `93428a832c775ac2cc20b6b20d091321e933f1fdca33b3ae45602204ff033172`：这一轮的每条规则去掉或放宽，R6-F04 说的缺口，以及第 2、4、5 轮被这一轮重写的变异的移植；先跑结构任务的用例，再在另外的进程里跑 `tests/integration/test_jobs.py` 与 `tests/integration/test_worker.py`）在工作树里先跑了一遍，都被杀（`quick-r6.log`，SHA-256 `6b2e4326c94c7779b693ee6d0bc66ed38bb67f0995d510a20914703f544fe488`）。第 5 轮的 17 个 14 个被杀，3 个没有应用（`when_failed` 那条路径与写回的锁顺序这一轮重写，移植到第 6 轮）（`quick-r5.log`，SHA-256 `39a3e87b3c0e59855d13f310158320595a239a0388e8f46bd785ca33731cc8d8`）。第 4 轮的 8 个 5 个被杀，3 个没有应用：1 个第 5 轮已移植，2 个（别的存入的任务让抽取失败、存下的回复没有标记的移植）移植到第 6 轮（`quick-r4.log`，SHA-256 `d1a1090900c8b6b9cb6d0b9515ba9fde0dea3f55fcef246282ecbed7b772c2fc`）。第 2 轮的 22 个 18 个被杀，4 个没有应用：3 个以前已移植，1 个（关于别的版本的回复被丢弃后再问的移植）移植到第 6 轮（`quick-r2.log`，SHA-256 `cfe85d95c684b729c1423667873cc8447aff4aa7d01ab9835d37665daecc26d9`）。另用 `anchors.py`（SHA-256 `eec4cb12d880f8c9e61e377b3c91b9b89f9692d4f572a5aea096b0ee43fa6794`）只数各变异的锚点、不跑用例：第 3 轮、第 1 轮、本片、合并的与第 5 轮的批次一样。

提交以前的检查（`precommit.sh`，SHA-256 `f4d5dd8cc3b92f9872bde5bf6f06634fd2c074242bf51398d0d7e47b8b7dd95a`；输出 `precommit.out`，SHA-256 `15579fb6f999b2da3a1ad436364fe292bf9c697f0b3386cda6b5789f1dbc9947`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 84 个、`tests/integration/test_jobs.py` 157 个、`tests/integration/test_worker.py` 60 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。另跑了相邻的用例（`neighbours.out`，SHA-256 `94b5f955ef074c045b8276de5799dd05630cf798d481eebde3ea504007f83d4c`）：抽取、撤销与重试、意图任务、抓取任务、探测进程、生成、存入接口的 810 个，都通过。

### 修复以后的检查与变异测试

`d93394fa` 上（脚本 `reports/runtime/t007s9-r6/run-s9r6.sh`，SHA-256 `d80111c1006b346e04b44be48b9dad4a084c6a71d24d937c0446f4bd35fbbcf5`；输出 `run-s9r6.out`，SHA-256 `bcf5bba5eae5bbcb2bb84914ae8978abf3006bf01c84c07cd308bf027e57a3d4`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r6-check.out`，SHA-256 `f16420955ca7d164489230a3b3cab3d4d912039632c5eb03bb0cfad474f6b9d7`）。
- `tests/security` 2518 个通过（`r6-security.out`，SHA-256 `17db38ae78d1b16012f4263f37c959862dc9bafbc4084df6ed6364f32d8a69b9`），`tests/integration` 422 个通过（`r6-integration.out`，SHA-256 `2d6fa0601b5da2a6c8a4504c27b4441a793d7d376707e59f78d8a4a9487cb6b0`），各自一个进程，`-W error`。
- 分离检出上，未变异时结构任务 84 个、任务框架 157 个、工作进程 60 个通过：第 6 轮的 21 个都被杀（`t007s9-r6-mutants-d93394fa.log`，SHA-256 `e7854fe5626c90b844b053fd27b51d743e89687e5b656b3ef1cf67df761979a2`）；第 5 轮的 17 个 14 个被杀、3 个没有应用（`t007s9-r5-mutants-d93394fa.log`，SHA-256 `be4c7a715e6090ccb4348be19571c389edfcd53bd4ba5db553b8d6023cd7599a`）；第 4 轮的 8 个 5 个被杀、3 个没有应用（`t007s9-r4-mutants-d93394fa.log`，SHA-256 `ce08f57383feb674f6d9be44d9b213cf89f76513c34ffce1e1e04a902a8023d5`）；第 3 轮的 13 个 4 个被杀、9 个没有应用（`t007s9-r3-mutants-d93394fa.log`，SHA-256 `3786c9cfe141a89421906e13a8c02c1783e8c44052b2deabca7db324028f30b0`）；第 2 轮的 22 个 18 个被杀、4 个没有应用（`t007s9-r2-mutants-d93394fa.log`，SHA-256 `df69cda9f768b258682f79e182a5f8a5df52d75ed8b23ebc89211dcc38130adf`）；第 1 轮的 27 个 18 个被杀、9 个没有应用（`t007s9-r1-mutants-d93394fa.log`，SHA-256 `320ab08b7db64ed662f959a31bc14bc644906c77848df3c13d110028175d3ed3`）；本片的 42 个 31 个被杀、11 个没有应用（`t007s9-mutants-d93394fa.log`，SHA-256 `4d49d52ce675bc2df6630de4238743b951868d5e38605dd0de44bdfe6c1db7d8`）；合并的 2 个都没有应用（`t007s9-merge-mutants-d93394fa.log`，SHA-256 `f1795d7834057b83903fb0c051d91833c21ebd34eb764e62d3877c799dd46483`）。没有应用的与提交以前跑的、数锚点的结果一致，都已移植到后来的轮次并被杀。

第 7 轮审核的启动脚本 `reports/runtime/t007s9-r6/t007s9-r7.sh`，SHA-256 `05020141c902025457e7c387bb7b5ee549d24fa6eff0f13167d9b5815150421d`。

## 第 7 轮

审核 `agent/T007-structure...d93394fa`，用三点差异，重点是第 6 轮的修复（`541cea46..d93394fa`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T040000Z-r7.HhZfFD` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r7.json`，SHA-256 `5e3f1d151265b31e04342c468bcf922fcda0cccefcd1d9e83405f5fa8008100b`。

结论：要修改，0 高 2 中 0 低（第 1–6 轮 7、5、5、4、3、4 条），另有 3 条后续事项。两条都先在 `d93394fa` 上核实，都成立；R7-F01 审核说没有在实库上复现，修复以前的用例复现了那次等待（见“修复以前”第 2 步）。

- **R7-F01（中）撤销已把任务改成已撤销时，排队的插入仍会等它。** `jobs.enqueue_unless_taken` 直接 `INSERT … ON CONFLICT DO NOTHING`；插入撞上去重键时，那一行被别的事务改过、还没提交的，插入要等那个事务结束（只锁着、没改的不等）。撤销先锁存入的任务、把它们改成已撤销（`CANCEL_JOBS`），再锁存入建的资源（`MADE`）；抽取这时锁着资源，排同一版本的结构任务就等撤销，撤销又等资源，两者互相等待。第 6 轮的用例只让撤销锁着任务，没有改它。
  - 修复：先不加锁地读一次去重键（`TAKEN`），有已提交的任务就返回 None、不插入；没有才插入，`ON CONFLICT DO NOTHING` 兜住读过以后才排上的；载荷照样先核对。读过以后才排上、还没提交的任务插入时照样要等，同一版本的结构任务都由抽取在锁着资源时排，不会出现。
  - 用例：框架的用例与结构任务的用例各加一种情形：别的事务锁着那个任务，并已把它改成已撤销、还没提交，排队仍返回 None、不等它，抽取随后放开资源，任务是撤销留下的样子。
- **R7-F02（中，只缺用例）写回的用例没有固定任务的行先于调用记录。** 四种写回的用例只在别的事务锁着存入记录时看调用记录能不能锁到；把 `_noted` 改成先锁存入、再写调用记录、最后锁任务的行，原来的用例都通过，出口那条用例也查不出。
  - 用例：四种写回各加一种情形：写回开始时（`_noted` 被调用时；带标记的失败在它自己的那次标记之后）别的事务以 `FOR SHARE` 锁着任务的行，像出口那样，写回等它期间调用记录那一行能不等待地锁到，放开以后照常结束。

后续事项（不在本轮修改）：
1. 回收进程调用 `when_failed` 时不核对返回值（`jobs.reap` 经 `_when_failed`，在本片以前就有）；现有的回调都返回 None。这一轮不改，另开任务统一用 `_plain`。
2. 用例说明里把外键写成了 `ai_runs.model_entry_id`，表里的列是 `provider_config_id`：这一轮随用例一起改正。
3. 意图任务的 `_intent_ends` 与 `generate.OF_SAVE` 不看存入是否撤销：已记为后续，按本轮指定的范围不改。

### 修复以前

脚本 `reports/runtime/t007s9-r7/before.py`（SHA-256 `edbc9752be983c82d3105857dceee28d84b1f7d1c4ac2e54a053d06be115491d`），输出 `before-fix.out`（SHA-256 `ccc6ab248082422269b2b6af51c9130090c55c0e401ec02b18e4b782d8832cd0`），在干净的 `d93394fa` 上：
1. R7-F02 说的缺口写成 `structuring._noted` 的变异体（锁存入以后先写调用记录、再锁任务的行），原来的 4 个写回用例都放过（退出码 0）。
2. 写入新用例（`tests.py`，SHA-256 `a6d4d0f9020db7a7def94d00b0e694dc40b8301430266801ea2437740e6cd089`）：R7-F01 两个新情形都失败，框架的用例排队等着那个任务（`it waited for the job there`），结构任务的用例抽取锁着资源等撤销，撤销随后锁不到资源（`LockNotAvailable`），原来的“锁着”情形照样通过；R7-F02 的 8 个用例在原来的代码上通过（这一条只缺用例）。
3. 同一个缺口的变异体在新用例下被杀：锁着任务行的 4 种写回都失败，调用记录那一行被写回锁着（`LockNotAvailable`）。这次另有一个锁着存入记录的情形（什么也没改变）失败；它紧跟在一个失败的用例之后，那个用例的后台写回还在跑。单独跑那个情形、再跑一遍整组，它都通过，失败的正好是锁着任务行的 4 个（脚本 `gap-alone.py`，SHA-256 `d61a292fa8f469421847231be8a404ef362fe87fcb308dee5f4bf0ec6912fc21`；输出 `gap-alone.out`，SHA-256 `bd2cf7646cdc0317506d40f382798c521c5dac6cf2008f1b098197ad37bf95e9`）。变异批次用 `-x`，第一个失败就停，不受这种干扰。

### 修复

提交 `6104d8d7`（脚本 `fix.py`，SHA-256 `efe64b64845af953097002a76c48fa99acb48c779cb3acac5692baa891ca9dac`）：`backend/app/jobs.py`、`backend/app/structuring.py`（模块说明）、`tests/security/test_structure_job.py`、`tests/integration/test_jobs.py`、ADR-062（第 1 条，第 2 条第 5 步，验收）、docs/29、`MANIFEST.json`。提交说明 `commit-msg.txt`（SHA-256 `886ccf2f5bec08f3f6df664c6e17ad2dd3803bbedfd0f7a2d0ef7d750407a8c6`）。

提交的用例与 `tests.py` 差一处：框架的用例参数化以后，两个情形用同一个会话级的数据库，`count_key` 按全库数去重键，两个情形都用 `free` 就数到 2；改为各用各的键。修复以前“已撤销”那个情形在等待处就失败了，走不到这一步；修复以后第一次跑才暴露（`quick-r7.first.log`，SHA-256 `6773c4f1218a841f4d28702dc4cef04bd561c5f3044601f54ceec28aa66b2372`；`quick-r6.first.log`，SHA-256 `acb307958fbdabd6061afc45182ec6304a214f1d18a7f75bcd591fda00f6821c`：未变异的用例就失败，没有跑变异）。

提交以前，第 7 轮的 5 个变异（`reports/runtime/t007-mutants/mutants-t007s9-r7.py`，SHA-256 `f5073a8b34244e5846dc44fbbf93a390f15e88ddc7ac54a9bc7689924d07b575`：去掉先读键、读键时加锁、键被占时不核对载荷、写回先写调用记录再锁任务的行，以及第 6 轮被这一轮重写的“读那个任务”的移植；先跑结构任务的用例，再在另一个进程里跑 `tests/integration/test_jobs.py`）在工作树里先跑了一遍，都被杀（`quick-r7.log`，SHA-256 `31447d069eae3c0532140ff5886601990889d161d89b2f35e8d922f0f5b77783`）。第 6 轮的 21 个 20 个被杀，1 个没有应用（排队这一轮重写，移植到第 7 轮）（`quick-r6.log`，SHA-256 `72ec03c6b27a7033e924ec65987f189948c9134bcf5f0613970ceeef38598b35`）。按 `reports/runtime/t007s9-r6/anchors.py` 数锚点，其他轮次与本片、合并的批次与第 6 轮的批次一样。

提交以前的检查（`precommit.sh`，SHA-256 `07600ef008673bc5093773fc02fd860489f857f4f9ec6794429b28fa08fb9ac0`；输出 `precommit.out`，SHA-256 `278e2459c4e23bb473c8cd3225cf8631bb0e79bb4bf6425669a158071d71c168`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 89 个、`tests/integration/test_jobs.py` 158 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。另跑了 `tests/integration/test_worker.py` 60 个、`tests/security/test_extract_job.py` 208 个，都通过（`after-tests.out`，SHA-256 `5b74a67aa8ad0cb6676ab41ed92eb1945cf798db99d42d4e0fca9b4a0b28adab`，其中框架用例那次的失败就是上面说的键）。

### 修复以后的检查与变异测试

`6104d8d7` 上（脚本 `reports/runtime/t007s9-r7/run-s9r7.sh`，SHA-256 `e379b34c8b69c376832e454c04e1ed14b84beaa98a2563190fca3097b47ba955`；输出 `run-s9r7.out`，SHA-256 `b3c7378e43d35997ec05fca752fe1a728880d8433d19473df206256b8b993d33`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r7-check.out`，SHA-256 `885999df4c119260510a1f9ab39b2b2822b16acea7379dfc3843b2e68fa7275c`）。
- `tests/security` 2523 个通过（`r7-security.out`，SHA-256 `97f2ba561f78761997fcd4c4aff37f9032b0e6194368a3415601f1f3a279de49`），`tests/integration` 423 个通过（`r7-integration.out`，SHA-256 `52b10f55e5d7ee1ebca6885fe77a384fe094c905a6c137e370be3764f3fc0950`），各自一个进程，`-W error`。
- 分离检出上，未变异时结构任务、任务框架与工作进程的用例都通过：第 7 轮的 5 个都被杀（`t007s9-r7-mutants-6104d8d7.log`，SHA-256 `277199c6cbe20321ca7f49edb1dcb284dce05ed99bf310810e0e0e640fb0b500`）；第 6 轮的 21 个 20 个被杀、1 个没有应用（`t007s9-r6-mutants-6104d8d7.log`，SHA-256 `2221a73b4f0a4e66e61a79abe99bda3d3b17e54230300ce340c9ec05fe73aa60`）；第 5 轮的 17 个 14 个被杀、3 个没有应用（`t007s9-r5-mutants-6104d8d7.log`，SHA-256 `d4e84cb7aa82463ccbc51a6a9495c9e4ff634c04ea3dc0453c5231a7f92f78d8`）；第 4 轮的 8 个 5 个被杀、3 个没有应用（`t007s9-r4-mutants-6104d8d7.log`，SHA-256 `37bedc86709f23f6659887cd6c0bebe6d72e1a9c9905efacf23014111174546e`）；第 3 轮的 13 个 4 个被杀、9 个没有应用（`t007s9-r3-mutants-6104d8d7.log`，SHA-256 `916e0d12f2da707e72f882bd05350952e6ed3d31dc58b62c25039b79672539bc`）；第 2 轮的 22 个 18 个被杀、4 个没有应用（`t007s9-r2-mutants-6104d8d7.log`，SHA-256 `74f47a3465a96c2252e8d5b81c639580eab0dc1af2e59436aedacfe41ac8748f`）；第 1 轮的 27 个 18 个被杀、9 个没有应用（`t007s9-r1-mutants-6104d8d7.log`，SHA-256 `90d0fc4614f5d367e54132c448a662ab3c92e3989a3573248b52e3a0511a1bef`）；本片的 42 个 31 个被杀、11 个没有应用（`t007s9-mutants-6104d8d7.log`，SHA-256 `d3e657c213453e000a8c8025d0891bdc80a1795660d82a6ba3ec247efd5ccc36`）；合并的 2 个都没有应用（`t007s9-merge-mutants-6104d8d7.log`，SHA-256 `4e9829c56d59b1abc7996a9c0df90dea199352ad3d092ac7ddbfed1433e107f3`）。没有应用的与提交以前跑的、数锚点的结果一致，都已移植到后来的轮次并被杀。

第 8 轮审核的启动脚本 `reports/runtime/t007s9-r7/t007s9-r8.sh`，SHA-256 `df65d931434323728660ca3d105fea589eab7386338465210144b7a4f9fe67ee`。

## 第 8 轮

审核 `agent/T007-structure...6104d8d7`，用三点差异，重点是第 7 轮的修复（`d93394fa..6104d8d7`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261214T062504Z-r8.LrCM9t` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s9-r8.json`，SHA-256 `c49c21aac354626f5ee767caa812a5ee727f603f40d9eec26371e113fa12cde7`。

结论：要修改，0 高 2 中 1 低（第 1–7 轮 7、5、5、4、3、4、2 条），另有 2 条后续事项。第 8 轮是上限，修复以后对修复差异做一次收口复核。三条都先在 `6104d8d7` 上核实，都成立；两条中级都只缺用例，审核按静态检查说出的变异体在原来的用例下都通过。

- **R8-F01（中，只缺用例）读过键以后才发生的冲突没有用例。** 框架与结构任务的用例都先提交了占着键的任务，排队都在读键那一步返回；`enqueue_unless_taken` 读过键、插入以前别的事务排上同一键并提交，插入什么也不做、返回空，这一支没有用例：把插入的 `scalar_one_or_none()` 改成 `scalar_one()`，原来的用例照样通过，遇到这种竞争时调用方会报错回滚。抽取有资源锁挡着，但框架的说明承诺了这一支。
  - 用例：读过键、插入以前（SQLAlchemy 的 `before_cursor_execute` 事件），另一个事务以不同的载荷排上同一键并提交；调用返回 None、不报错，它的事务照常提交，只留下那个任务和它的载荷。
- **R8-F02（中，只缺用例）没有用例固定调用记录先于资源。** 新旧用例固定了等存入记录、任务的行时调用记录能锁到，等任务的行时资源能锁到，没有固定等调用记录时资源能锁到：把 `_store` 改成先锁存入与任务、再锁资源、最后写调用记录，原来的用例照样通过；这样写回会锁着资源等调用记录，与删除模型条目、意图任务的写回（锁着自己的调用记录再锁资源）可能围成等待环。
  - 用例：结果的写回在出口结算以后，由另一事务锁着它的调用记录那一行，写回等它期间资源那一行能不等待地锁到，放开以后结果设为当前版本、任务成功、调用记录记为合格。
- **R8-F03（低）撤销并发用例的说明还是旧的锁顺序。** 说明写的是写回过了资源的锁才在任务的行等；第 5 轮以后任务的行先于资源。改为写回过了存入记录以后在任务的行等，任务的行先于资源的行。

后续事项（不在本轮修改）：
1. 保留期清理实现时要写明：`enqueue_unless_taken` 返回 None 只表示读的时候已有任务，不保证那一行留到调用方提交；普通的 `enqueue` 靠 `FOR KEY SHARE` 挡住重放期间的删除。
2. 意图任务的回收计数、撤销以后的生成判断，以及 `jobs.reap` 不核对 `when_failed` 的返回值：已记为后续。

### 修复以前

脚本 `reports/runtime/t007s9-r8/before.py`（SHA-256 `e8382c56ebdc0fd9916d59c4a2d24b2e7a53004ce6ced21758de4084d7f998ae`），输出 `before-fix.out`（SHA-256 `32e8980cc4cfac3a7c69d521d36a167819fa482dc172fa3dd28e6a468d52edc0`），在干净的 `6104d8d7` 上：
1. 两条缺口写成审核说的变异体：R8-F01 插入改取恰好一行（`scalar_one()`，读过键以后才排上的任务让调用报错）；R8-F02 结果的写回先锁存入与任务的行、再锁资源、最后写调用记录（`_store`）。整个结构任务的用例（89 个）与框架的用例（158 个）在两个变异体下都通过（退出码 0）：缺口成立。
2. 写入新用例（`tests.py`，SHA-256 `5d05a8f8ca1b73b78c48d96cfa720aa22854ccf254a558db453b3f1273fdb453`，R8-F03 的说明也在里面）：两个新用例在原来的代码上都通过（这两条只缺用例）。
3. 两个变异体在新用例下都被杀：R8-F01 的调用报 `NoResultFound`；R8-F02 的写回锁着资源等调用记录，另一事务锁不到资源（`LockNotAvailable`）。

### 修复

没有改产品代码。新用例与 R8-F03 的说明就是 `tests.py` 写入的；ADR-062 的验收加上这两条规则（脚本 `fix.py`，SHA-256 `f831a455b8aefea64a1ea35655075c9a3ea13e5ca6cf5dbe7999cc81bd0651ab`）：结果的写回在别的事务锁着调用记录时等它，其间资源能不等待地锁到；读过键以后、插入以前别的事务排上同一键并提交的，什么也不插入、返回 None，调用方的事务照常提交，那个任务不变。

第 8 轮的 2 个变异（`reports/runtime/t007-mutants/mutants-t007s9-r8.py`，SHA-256 `01532a30408ab5c4cab1c768e44552acf43372092dc218431292e9d9eb2a9f33`：就是上面两个缺口；先跑结构任务的用例，再在另一个进程里跑 `tests/integration/test_jobs.py`）在工作树里先跑了一遍，都被杀（`quick-r8.log`，SHA-256 `223ef4c9d413b04c7fe49693c51db16357d25e4d30dbe7321f1af44fdc88d2d9`）；第 7 轮的 5 个也都被杀（`quick-r7.log`，SHA-256 `c7c01edd1936a649c205cb47121b458c960d8c69fb92ce5cea17a9e1c9ebc403`）。产品代码没有改，别的轮次与本片、合并的变异与第 7 轮的批次一样，不再跑。

提交 `32e38355`（`tests/integration/test_jobs.py`、`tests/security/test_structure_job.py`、ADR-062 的验收、`MANIFEST.json`），提交说明 `commit-msg.txt`（SHA-256 `3c6631471f92ef9cf2b6d1283ddf823e874ccb42558b77d35dc50636fabd448b`）。提交以前的检查（`precommit.sh`，SHA-256 `ef9698b1abf4a53bbf5dd63d55426f3c313576e630f784cf30701715c7ae42e2`；输出 `precommit.out`，SHA-256 `7740575b74d1309d8215a3f877c84a00934f8edb3404d798f1e961cc37c991c1`）：写好 manifest 以后，`tests/unit` 与 `tests/contract` 2000 个、`test_structure_job.py` 90 个、`tests/integration/test_jobs.py` 159 个通过，各自一个进程，`-W error`；mypy、ruff、格式通过；manifest 档通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。

### 修复以后的检查与变异测试

`32e38355` 上（脚本 `reports/runtime/t007s9-r8/run-s9r8.sh`，SHA-256 `e0c8fcac7b6f28f36fb34339f4dde19277c93b3ac2bafe98daac14224c07e7de`；输出 `run-s9r8.out`，SHA-256 `4780b266a12a8945ff8774e9d224f9e8b450c0f4d1018b544d769264df1f9ac1`）。这一轮只加了用例：脚本先核对 `6104d8d7` 以来 `backend/` 没有改动，变异只跑第 8、7 轮的；别的轮次、本片与合并的变异在 `6104d8d7` 上已由第 7 轮的批次跑过，加用例只会多杀，套不套得上只看产品代码。
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r8-check.out`，SHA-256 `3b751a65644a20adb9f7850239d08a8eb387aa7aae3772f6e97565542752ebd4`）。
- `tests/security` 第一次跑 6 个失败、2518 个通过（`r8-security.out`，SHA-256 `ac499dd2a6dd34834e3168e31d7f65b031ffc9fa54c44bd1b0f6236a2204b166`），都是出口的用例（`test_egress.py` 1 个、`test_egress_keys.py` 1 个、`test_egress_settlement.py` 4 个）：`waiting_on_a_lock` 还没等到自己的会话就返回了。原因是第 7 轮批次留下的一个 pytest：第 5 轮的变异“F02 the write under the job's row”超时，脚本的 `subprocess.run(timeout=...)` 只杀了 `uv`，它起的 python 成了孤儿（父进程 1），带着变异的模块在自己的测试库里一直等锁（`FOR NO KEY UPDATE`），而 `waiting_on_a_lock` 数的是整个集群里等锁的会话，不分库。停掉那个进程（集群里不再有客户端会话）以后在同一提交上重跑（脚本 `run-s9r8-suites.sh`，SHA-256 `682d12270a43d056636115215d286b8adb39b601a87e09b2eab231dcaba56a7c`；输出 `run-s9r8-suites.out`，SHA-256 `5979e4f4be5bc061061eca31461283968b78a4020d1191110952552aa14e6288`）：`tests/security` 2524 个通过（`r8-security.again.out`，SHA-256 `6243cc1d7ded2c8b007963aafd233b407398520f4865ab03d8ec14d8b07d63e4`），`tests/integration` 424 个通过（`r8-integration.again.out`，SHA-256 `9bc718d98863c28db35f219dd7795e92cd5ddc2046554c18369bb59b56936cb0`；第一次的 424 个也通过，`r8-integration.out`，SHA-256 `81652e68e62d44fbdbaaa7322d526159122117c8a113a9a01d3045030088ec2c`），各自一个进程，`-W error`。那个进程从第 7 轮批次跑第 5 轮变异时起一直在：第 7 轮批次的两个套件在它出现以前跑完；它在的时候跑的结构任务与任务框架的用例（第 7 轮批次其后的变异、本轮修复以前的核实、快速变异、提交以前的检查与本批次的变异）按本库或按锁着的会话找等锁的会话（`datname = current_database()`、`pg_blocking_pids`），不受它影响，结果也与预期一致。
- 分离检出上，未变异时结构任务与任务框架的用例都通过：第 8 轮的 2 个都被杀（`t007s9-r8-mutants-32e38355.log`，SHA-256 `cd2a162fb687b991292a06c7997717a6414a6a3086adbf34755d180265f7c2e6`）；第 7 轮的 5 个都被杀（`t007s9-r7-mutants-32e38355.log`，SHA-256 `d541c0fa26bfdae5d5a88b3200c997fea5b200aeb1553bb429c2a7fabea41d30`）。

## 收口复核：不通过，BLOCKED

审核 `6104d8d7..32e38355` 的修复差异（`32e38355`；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261214T085059Z-rclosing.4gBge3` 里 `codex.log` 的 `model:` 行与 `meta.txt`）。启动脚本 `reports/runtime/t007s9-r8/t007s9-closing.sh`（SHA-256 `d49cc1b7b39f14a03ec290f8138c5cf56c5636e8e5a7d67f04f7572a842f5e68`）。`reports/runtime/t007-review/t007s9-closing.json`（`review.json` 的副本，SHA-256 `d387bce04679c9e1b2cb4c4c1bbb372d5541e309f30643a552d39fe53d52db85`）：要修改，0 高 1 中 0 低，没有跟进；结论里写明 R8-F02、R8-F03 没有发现新的高、中级问题。这一条在 `32e38355` 上核实成立（`reports/runtime/t007s9-closing/verify.py`，SHA-256 `27475f5546174b06d48e454e99bd35568d7ad7f873167b678dc2393a05940556`；输出 `verify.out`，SHA-256 `f9b1e0b4446556fc68d48d5ba4c1235d27aca418ade9fdb4e9e0a7b1ca3d649a`；跑完还原，工作树干净）：

- **R8-C01（中）同键竞争的用例看不出调用方的事务提交了。** R8-F01 的用例里调用方的事务除了排队没有别的写入，事务结束以后只看另一事务排上的任务；冲突时把调用方的事务回滚再返回 None，断言照样都通过。抽取在排队以前已经写了版本、改了资源，这样的回归会丢掉它们；ADR-062 验收新写的“调用方的事务照常提交”没有用例护住。核实：`enqueue_unless_taken` 插入什么也没插入时回滚调用方的事务（`Connection.rollback()`，或者直接执行 `ROLLBACK`），两个变异体下 R8-F01 的用例都通过；照审核的建议写的检查（调用方先在同一事务里排一个自己的键的任务，事务结束以后它还在）在原来的代码上通过，在两个变异体下都失败（`the caller's own job is gone`）。

按停审规则（`.claude/skills/codex-review/SKILL.md` 第 6 条；所有者 2026-12-11 的要求：收口复核不通过不追加复核）记 BLOCKED，`.ai/state.json` 的 `blockers` 记上本片。建议的修改（没有做，要人决定是否连同复核一起做；或者本片合并以后由代理开一个从第 1 轮审起的小修补 PR）：R8-F01 的用例照核实的检查改：装上事件以前，调用方在同一事务里先排一个自己的键的任务，事务结束以后断言它还在（载荷不变），原有的断言保留；两个回滚的变异体都要失败。只改用例，不改产品代码。

本片的结论：BLOCKED。第 1–8 轮的 32 条高、中级意见都成立，没有误报，都已修复（R4-F03 当轮写进 ADR-062 的代价，第 5 轮 R5-F02 修复以后去掉）；收口复核的 1 条是用例缺口，产品代码没有新的意见。

## 修复单元 `agent/T007-structure-job-fix`（收口复核的 R8-C01，2026-12-15）

按向人提议的 D4（还在等人回复）：收口复核的这一条只涉及用例，于是从 `57bbf9e1` 开一个修复单元，单独审核，轮数上限照旧；合并的顺序照旧在下面各片之后。

**修复 `bbe34216`**（只改用例与 ADR-062 验收的一句话）：R8-F01 的用例照收口复核核实的检查改：装上事件以前，调用方在同一事务里先排一个自己的键的任务；事务结束以后断言它还在、载荷不变，原有的断言都保留。ADR-062 验收的“调用方的事务照常提交”后补“（它在调用以前排的任务还在）”。

证明（`reports/runtime/t007s9-fix/`；各文件的 SHA-256 在 `run.out` 开头；`run.out` SHA-256 `ac6f5a2f5645a582a5c789f4a3ca8e64c2c4068599bd2e217fe3e943947e77ee`；提交里 ADR 与用例的改动与 `code.patch`、`tests.patch` 逐字节相同，`MANIFEST.json` 是重新生成的，与 `manifest.patch` 相同）：
1. 缺口：`enqueue_unless_taken` 插入什么也没插入时回滚调用方的事务（`Connection.rollback()`，或直接执行 `ROLLBACK`），两个变异体在 `57bbf9e1` 的 `tests/integration/test_jobs.py` 上都存活，159 个通过（`gap-before.log`，SHA-256 `db7f78193b6592f6f035d720287382ac5c622c2937e13fcfc0e6536826f15cc9`）。
2. 加上新用例，两个都被 R8-F01 的用例杀死（`mutants.log`，SHA-256 `b97590ad60f6cded4ee682a7299137078f4a9fec5c44d0d70e6b18b1d5e1efa5`）。产品代码没改，以前各轮的变异体不重跑（用例只增不减）。
3. `tests/integration/test_jobs.py` 159 个、`tests/security/test_structure_job.py` 90 个通过（两个进程）；ruff、格式、mypy、manifest 通过。整批 265 秒。

### 修复单元第 1 轮：1 中，已修复

审核 `57bbf9e1..f5eccb51`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T044516Z-r1.s9P92E` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s9-fix/review-r1.sh`，SHA-256 `87118ba8a9d09387d3b989cf0bac070105420fa08916e0b8d8243d8513b1fbbd`）。`reports/runtime/t007-review/t007s9fix-r1.json`（`review.json` 的副本，SHA-256 `c2cdfa91c9bc93c2d74748d09105486e38866eac53f06d096cda9f82966784c1`）：要修改，0 高 1 中 0 低，没有跟进。结论里核对了原有断言都保留，159 与 90 的用例数、提交范围与 `MANIFEST.json` 都与记录一致。核实成立：

- **R1-F01（中，只涉及用例）同键竞争用例看不出调用提前提交了调用方的事务，也没有保存点的情形。** 新加的断言都在 `engine.begin()` 退出以后：`enqueue_unless_taken` 什么也没插入时执行 `COMMIT`（或 `Connection.commit()`）再返回，调用方先排的任务提前落库，竞争方的任务不变，断言照样通过。核实（`reports/runtime/t007s9-fix/r1/gap-before.log`，SHA-256 `aaa9a8a92c5e80c029fc9982a3d90709b607b53c68db5cfa1d6538757c511a09`）：这两个变异体在 `f5eccb51` 的 `tests/integration/test_jobs.py` 上都存活，159 个通过。修复：用例分两组参数，在事务里调用、在事务的一个保存点里调用；调用方在调用以前排一个自己的键的任务，保存点的那一组在保存点里再排一个；调用返回以后、事务提交以前，经另一个连接断言这两个都看不见；提交以后，事务里的那个在，保存点的那组两个都在，载荷不变。ADR-062 验收改为“调用方的事务既不被提交也不被回滚，照常由调用方提交（它在调用以前、在调用所在的保存点里排的任务，调用返回时还没提交，提交以后都在）”。

**修复 `bf03b328`**（只改用例、ADR-062 验收一句与重新生成的 `MANIFEST.json`）。证明（`reports/runtime/t007s9-fix/r1/`；`run.sh` SHA-256 `6385693d9864c1cde4bfc7d2275d2c2ff6987dbdfcedf85f62375365e7c7e9ed`，`mutants.py` SHA-256 `e0506a14867d0f1dd1d2d6e837db23ed2c919c22629e3c106d61f249b80ce2a2`，`tests.patch` SHA-256 `a60d4b0bf46f857932baba7520406904e67929253141463a414d0f3cd4b1210f`，`code.patch` SHA-256 `ddf68e00d87b4c9f011c3a05180c9f53102b6452eb4f5168179892e5fcb10c24`，`manifest.patch` SHA-256 `dff3543e330adc7a2c7f3f6d5e8087c93d4e5da570fe873aaee91688fae654e5`；输出 `run.out` SHA-256 `a754875c6cd1bd7dcb07f09deff9f93fe50f7cce82becd09993dc967ab85f88b`；提交里的改动与三个补丁逐字节相同）：
1. 缺口：见上。
2. 加上新用例，5 个变异体都被杀（`mutants.log`，SHA-256 `c7955064ef03dad9be7f00ee1f285ae6303ae1377808849fc41f3ee5a60e1764`）：提前提交两个（`COMMIT`、`Connection.commit()`），回滚到调用方的保存点（`ROLLBACK TO SAVEPOINT sa_savepoint_1`），上一次的两个回滚（`Connection.rollback()`、`ROLLBACK`）。批次带 `-x`，保存点的变异体停在第一组（那里没有这个保存点，执行出错）；另用 `nested.sh`（SHA-256 `ee4b47de230300b90743f3c8cead0cd1f6e609a377d5c32d87a9354cc85470dd`）只跑这条用例，保存点的那一组照样失败（“the caller's own jobs are gone: rolled back”）（`nested.out`，SHA-256 `50b26a2e6147a452ed804f3571d120214e1eff7b1a7b6ac9e82b0c2c676ea0f2`；跑完还原 `jobs.py`）。
3. `tests/integration/test_jobs.py` 160 个通过；ruff、格式、mypy、manifest 通过。产品代码没改，`tests/security/test_structure_job.py` 不重跑。整批 286 秒。

### 修复单元第 2 轮：1 中，已修复

审核 `57bbf9e1..bbee050a`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T051143Z-r2.vo6U5u` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s9-fix/review-r2.sh`，SHA-256 `4354d703856c65b0331fd0814da24f0e7f475093f22821cad72acebbc8fbe925`）。`reports/runtime/t007-review/t007s9fix-r2.json`（`review.json` 的副本，SHA-256 `3587fed5f94f068c06c376908d821ffd9308114c1e9123121634cbb43afae013`）：要修改，0 高 1 中 0 低，1 条跟进。结论里核对了用例数、提交范围、三个补丁的 SHA-256 与 `MANIFEST.json` 都与记录一致。核实成立：

- **R2-F01（中，只涉及用例）用例看不出调用提前释放了调用方的保存点。** 保存点那一组在退出 `begin_nested()` 以后才查；调用在插入什么也没插入时用 `conn.get_nested_transaction().commit()` 释放保存点，外层事务照旧开着，两个任务提交以前都看不见、提交以后都在，断言照样通过，调用方却已不能单独回滚保存点里的写入。核实（`reports/runtime/t007s9-fix/r2/gap-before.log`，SHA-256 `32f647378b475d0c97f20696c1c5738fffe03a140e5e7c157cb66003306f0339`）：这个变异体在 `bbee050a` 的 `tests/integration/test_jobs.py` 上存活，160 个通过。修复：保存点那组在调用返回以后断言保存点仍是活的、仍是连接当前的保存点，再由用例释放它；另加一组“在保存点里调用，调用方随后回滚它”，断言只撤下保存点里排的，事务里排的与竞争方的任务不变。ADR-062 验收补“调用所在的保存点照旧开着，由调用方释放或回滚（回滚它只撤下保存点里排的）”。第 1 轮加的 `contextlib` 用不到了，删去。
- 跟进（不是本轮引入的）：竞争方的任务只核对键的计数与载荷，没核对状态等别的列。记在这里，没有改。

**修复 `61bbbf47`**（只改用例、ADR-062 验收一句与重新生成的 `MANIFEST.json`）。证明（`reports/runtime/t007s9-fix/r2/`；`run.sh` SHA-256 `9fa7ab09ea4646dc7a095ceabb4792fc925a3b242cec61172d30753ceb6eb8f7`，`mutants.py` SHA-256 `e6a0f173cc239f44f17bf7a5e90a8d7522eba76abe6985780091150dc2ced08f`，`tests.patch` SHA-256 `ae187e246ce25346d82cdde1d573127081c56e729de133261721b3fcc4b90a20`，`code.patch` SHA-256 `ea48a80f30cfb6eb8d88e9f314c8f030074d8f65724e8469eb78df124d7f425b`，`manifest.patch` SHA-256 `a6afdc865fd2c50e10d52f75b20f507ba0b807c4015a88dcda1c1f15f65dab05`；输出 `run.out` SHA-256 `f2ed8ed87a99829110a9e4ee732f9df779fff2e0b483acb638baa6cc5bdbdb26`；提交里的改动与三个补丁逐字节相同）：
1. 缺口：见上。
2. 加上新用例，7 个变异体都被杀（`mutants.log`，SHA-256 `ea6bbe91f1bd0b6039c8df55063f9690a112ee9c5b2696ddf16d1435121c909e`）：本轮的两个（`NestedTransaction.commit()`、直接执行 `RELEASE SAVEPOINT sa_savepoint_1`）与第 1 轮的 5 个。整个文件带 `-x`，直接执行的那几个停在第一组（没有保存点，执行出错）；另把动保存点的 3 个只对两组保存点的参数跑（`-k "between_the_read_and_the_insert and savepoint"`），都被保存点那组杀（`savepoint.log`，SHA-256 `66f2049f9582253f446e14f9f14951edb107d54052592158993a908b13f2956f`）。
3. `tests/integration/test_jobs.py` 161 个通过；ruff、格式、mypy、manifest 通过。产品代码没改，`tests/security/test_structure_job.py` 不重跑。整批 321 秒。
4. 收敛：第 1、2 轮都是 1 条中级；第 3 轮仍有 1 条就按停审规则停审。

### 修复单元第 3 轮：通过

审核 `57bbf9e1..4d7ae2f1`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T052154Z-r3.eNVNSW` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s9-fix/review-r3.sh`，SHA-256 `be9e996b5ea4efa10abeebff4f730f181fa91b850fc63506cc8f972a73b7a87c`）。`reports/runtime/t007-review/t007s9fix-r3.json`（`review.json` 的副本，SHA-256 `1fbd57d72b7f82559ee6b6e0438af4cd62d175b5a2365bb3997385e78c898b09`）：通过，0 高 0 中 0 低，1 条跟进（同第 2 轮的跟进：竞争方的任务没核对状态等别的列，已记，没有改）。结论：修复与 ADR-062 第 1 条及验收一致，三组用例识别得出事务提前提交、回滚，保存点提前释放、回滚；用例数 159、160、161，结构任务的用例 90 个，两轮的补丁与 `MANIFEST.json` 都与记录一致；没有新的高、中级问题。

**结论：修复单元通过。** 3 轮依次 1、1、0 条中级，都只改用例与 ADR-062 验收（收口复核的 R8-C01 与本单元两轮的缺口），产品代码没改。按 D4，合并顺序照旧：下面各片与 T006 的堆栈合入以后，这一片连同修复单元开 PR。

