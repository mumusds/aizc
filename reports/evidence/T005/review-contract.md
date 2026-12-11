# T005 合同片审核记录：ADR-084（服务器抓不到的页面，由客户端提交捕获的内容）

本片是合同，由人合并。它叠在 T033 的 `agent/T033-e2e`（`1bcdc42`）上，审核范围是相对它的差异。审核合同：`tasks/BACKLOG.json` 里 T005 的验收与步骤、T028 验收里与服务器有关的一段；ADR-084 全文（背景、发现的矛盾、决定、代价、验收、影响的文件），以及它引用的 ADR-023、ADR-039、ADR-040、ADR-044、ADR-050、ADR-053 第 4 条、ADR-056 至 ADR-060、ADR-083，docs/02 第 1 节、docs/07 的 `uploadAsset`、`createIngestion`、`previewIngestion`，docs/09 第 1 节、docs/12 第 4 节、docs/15 第 2.1 与 2.4 节，`goal.md` 与 `contracts/decisions.json`。

本片的改动：
- ADR-084（`docs/26_ADR.md`）：捕获的上传（`purpose=capture`，只收 HTML）、捕获的存入（`source_url`，一项，新建与合并）、抽取（同一清洗，`capture` 入口）、撤销、不可信的 HTML；docs/29 第六十六批；`MANIFEST.json`。
- `contracts/openapi.yaml` 与生成的 `contracts/openapi.json`：`uploadAsset` 的 `purpose` 与 `Asset.purpose` 加回 `capture`，`IngestionRequest.source_url` 的说明。
- `uploadAsset` 收 `capture`：`backend/app/api/uploads.py`、`backend/app/api/schemas.py`、`backend/app/storage.py`，用例 `tests/security/test_uploads_api.py`。
- 不新增表、列、命令、枚举值、令牌权限。

存入与抽取的实现在后面两片里，叠在本分支上：`agent/T005-save`、`agent/T005-extract`，各自审核，记录在各自分支的 `reports/evidence/T005/`。

## 第 1 轮

审核 `1bcdc42...9440d26`（xhigh）。`reports/runtime/t005-review/contract-r1-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `546b82f53370e3aa407881f0698d6907055d568d3da7309a1339bfc39133e765`）：要修改，5 高 3 中 0 低，没有跟进。8 条都核实成立。规则的改写都在 ADR-084 与 OpenAPI 上（`dbe969d`）；实现的修改落在各条所在的片上：

- **R1-01（高）把 `inherit` 直接写成 `local_only` 会放宽已生效的 `disabled`。** 核实：成员把文章的默认策略设为 `disabled` 时，资源是 `inherit`、有效策略是 `disabled`；第 3 条原来新建写 `local_only`、合并把 `inherit` 改成 `local_only`，资源上写明的策略优先于成员偏好（`backend/app/ai/policy.py`），有效策略反而变宽。改写第 3 条：没写策略的取 `local_only` 与文章此刻继承的有效策略中更严的一个，写在资源上；合并时 `inherit` 同样处理，`remote_allowed` 改成 `local_only`。实现在存入片 `57ad624`（`pipeline._private`）。
- **R1-02（高）共用的清洗仍可能把表单的值与事件属性写进版本。** 核实：`extract.extract` 先定下代码块（`code_first`）再清洗，`code._strings` 读到代码块里 `textarea` 的文字；`_Cleaner.mathml` 原样序列化 MathML，事件属性进 `attrs.mathml`。改写第 6 条：读代码的文字时跳过表单的控件；保留的 MathML 去掉事件属性、`style` 与带地址的属性，抓到的网页也一样。实现在抽取片 `c988221`（`content/code.py`、`content/extract.py`）。
- **R1-03（高）同样字节的两次捕获，`artifact_id` 分不出先后。** 核实：同样的字节是同一个文件，锁下“资源仍指向这个文件”的核对对两次捕获都成立；新建的那次的抽取晚到时，会把合并那次已经写下短正文的文章按 ADR-060 改成网址。改写第 4 条：新建的那次（没有 `merged`）只在资源还没有版本时写，合并进来的照样抽取。实现在抽取片 `c988221`（`extracting.wanted`），`3b98402` 加了合并那次在新建那次读页面时写完的用例（写回在锁下再核对）。
- **R1-04（高）只留链接的捕获合并进已有文章，仍会换掉原件、重新抽取。** 核实：第 3 条只在“新的页面”里看只留链接，“已有的资源”只看是不是文章。改写第 3 条：请求只留链接时，与链接项的合并一样，原件、版本与批注都不动，项 `duplicate`，文件仍是暂存。实现在存入片 `57ad624`（`pipeline._join`、`_link_only`）。
- **R1-05（高）合并的项在抽取以前就结束，存入算作完成，撤销回 409。** 核实：捕获只有一项，项一 `duplicate` 存入就 `completed`，ADR-040 对完成的存入撤销回 409，抽取任务仍在排队。改写第 3、5 条：合并的项是 `processing`，由抽取任务结束为 `duplicate`（与 ADR-083 第 2 条合并进文档、等着转换的项一样），抽取以前可以撤销，运行中的写回整个回滚。实现在存入片 `57ad624`（`pipeline.end_fetch` 的 `merged`、`extracting` 传下去），撤销的用例在抽取片 `c988221`，`962143d` 加了合并的任务晚到、什么都不写时仍把项结束为 `duplicate` 的用例。
- **R1-06（中）同样的 HTML 复用版本时，版本的来源与时间是上一次的。** 核实：版本的唯一键里没有来源（ADR-058 的复用），`artifacts.created_at` 是工作区第一次收到这些字节的时间。改写第 4 条与“代价”：版本属于内容，来源是第一次写下它的那次捕获的，捕获时间是第一次收到这些字节的时间；后来同样字节的捕获，类别与地址在它自己的存入与来源记录里。实现不变（照写下的规则），用例在抽取片 `c988221`：同样的字节从 `api` 与 `extension`、两个地址捕获，一个版本、来源是第一次的，第二次的在它的存入与来源记录里。
- **R1-07（中）通过了链接检查的 `source_url` 仍可能得不出合并用的身份。** 核实：`links_in` 不看端口范围，`http://news.example.org:70000/story` 读出来恰好是整个地址，`pipeline.identity` 得出 `None`，每次存入都新建资源。改写第 3 条：还要按合并用的规范化得出身份，得不出的 422（`body.source_url`），预览相同；OpenAPI 的 `source_url` 说明同步（两份）。实现在存入片 `57ad624`（`api/ingestions._page`）。
- **R1-08（中）拒绝已有的非 HTML 文件以前，已经写过对象存储。** 核实：`_staged` 先调用 `storage.stage`，它会写入或修补不见了的对象，之后才看已有的类型，最终 415 的请求可能写回文件，存储不可写时先回 503。修改（`5ee3fee`）：`storage.stage` 收到这个用途收的类型（`kinds`），锁住文件的行以后、写入或修补对象以前核对已有的类型，不合的抛 `OtherKind`，`uploadAsset` 回 415；`deleted` 的照这次重新暂存。改写第 1 条（`dbe969d`）。用例：同样的字节先以纯文本上传、对象存储里的文件删掉，再以 `capture` 上传：415，不写回；先以纯文本上传、再删除的，照这次暂存为页面；抓取留下的 WARC 记录、文件不见了，以 `upload` 上传同样的字节：415，不写回。前两个用例在修改以前的代码上失败（`reports/runtime/t005-r1/contract-before-fix.out`，SHA-256 `f43e3fede23e98333ec1021dd1b6a5f43beccdd2de13195b313707671e8107ac`，2 个失败）。

检查（`5ee3fee`，工作区干净）：脚本 `reports/runtime/t005-r1/checks/checks.sh`（SHA-256 `17c0b4363704af803c4b234cbd289d0dcf82fcddf909d06dd0583f704521abd6`）的 `contract` 一档，每一步的命令与退出码在 `reports/runtime/t005-r1/checks/summary-contract.txt`（SHA-256 `296d673a46bcef45e76899459946a31b80be920c2f3c67c1661d60bdd2f8227b`），原始输出在同目录：
- `verify.py` 的 docs、reference、design、manifest、db 五档 PASS，`gen_docs.py --check` 一致；
- `tests/contract`、`tests/unit/test_uploads.py`、`tests/security/test_uploads_api.py`、`test_assets_api.py`、`test_resource_api.py` 473 个通过（`contract.pytest.out`，SHA-256 `a02f90d1ffce26675fa9d1add93183013126b4d606aead5e526541ad174ba34c`），`tests/integration/test_storage.py` 39 个通过；
- ruff、ruff format、mypy 通过。

变异测试：脚本 `reports/runtime/t005-mutants/mutants-t005-r1-contract.py`（SHA-256 `af6520df9c132d14296c1e786af2ec69b578890ce5144709917cde60425459ea`），5 个变异体（写入以后才看已有的类型；删除的也按旧类型拒绝；捕获收上传收的任何类型；上传收任何已有的类型；已有别的类型的照已存回答），在 `5ee3fee` 上 5 个都被杀死（`reports/runtime/t005-mutants/t005-r1-contract-mutants-5ee3feea.log`，SHA-256 `644937ab5f29256fd240b1b5c64147c9acc7c4f30b5f9ab203d3e8ecd3eddb4a`）。

第 1 轮：高、中级 8 条，0 条误报，修复带进来的新问题 0 条。第 2 轮审核 `5ee3fee`，重点是这一轮的修复 `9440d26..5ee3fee`（本记录在第 2 轮以后提交）。

## 第 2 轮

审核 `5ee3fee`，重点是第 1 轮的修复 `9440d26..5ee3fee`（xhigh）。`reports/runtime/t005-review/contract-r2-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `e8c3bb9443512aa9879b39ca4d91e540932c76183b16e21b3fe5841c39135990`）：要修改，5 高 2 中 0 低，一条跟进（`IngestionPreviewItem` 的说明仍说文字里的每个链接、每个文件各成一项）。7 条都核实成立，跟进也照做。规则的改写都在 ADR-084 与 OpenAPI 上（`d1433a5`）；实现的修改落在各条所在的片上：

- **R2-01（高）同样字节的两次捕获，新建那次先写回时仍会把文章改成网址。** 核实：第 1 轮只让新建那次在资源已有版本时不写；合并那次还没写、新建那次先写回时，资源仍没有版本，按 ADR-060 改成 `website`，合并那次随后看到资源不是文章、不写，两张回执都结束，正文却读不到。改写第 4 条：新建那次写回时（锁下）已有捕获合并进这篇文章（那次的抽取任务没有撤销）的，不按网址保存，正文再短也写版本；合并那次随后按“同样的内容”结束。实现在抽取片 `814cedb`（`extracting.MERGED_IN`）。
- **R2-02（高）抽取的写回不再核对原件。** 核实：写回只核对资源的类型、删除与 `source_artifact_id`；子进程读完以后原件被隔离，这三样都不变，正文照写、结构任务照排，已经禁止读取的内容经 `getContent` 可读；同样的文件走转换时，`converting.held` 在写回里锁住原件、核对状态与哈希。改写第 4 条：写回以前核对原件，按存入、原件、资源的顺序取锁，不再 `available` 的按 `original_unavailable`、哈希不同的按 `original_corrupt` 失败到底，什么都不写。实现在抽取片 `814cedb`（`_kept` 调用 `converting.held`）。
- **R2-03（高）同样的内容再捕获，会把整理过的当前版本换回整理以前的。** 核实：`_version` 复用已有的解析版本并设为当前版本，它的结构任务按版本与提示词版本去重、已经成功，不再跑；另一个成员再捕获时任务键相同、`requested_by` 不同，`jobs.enqueue` 抛 `DuplicateJob`。改写第 4 条：同样的内容再抽取不排结构任务；这个版本或由它整理出来的版本已是当前版本的，什么都不改；不是的，其中最新的那个（整理过的优先）成为当前版本，批注随之迁移，修订号加一。实现在抽取片 `814cedb`（`extracting.NEWEST`）。
- **R2-04（高）正文里的 `datalist` 候选值仍进版本。** 核实：`content/extract.py` 的 `DROPPED` 没有 `datalist`、`option`，正文里的 `datalist` 被当作行内元素收集文字。改写第 6 条（“三处漏洞”）：正文里的 `datalist` 与它的选项（以及 `select` 以外的 `option`、`optgroup`）不留，前后的文字照留。实现在抽取片 `814cedb`（`DROPPED`）。
- **R2-05（高）“只留链接时策略不变”与请求写明的隐私选项冲突。** 核实：已有文章是 `remote_allowed`、只留链接的捕获写明 `ai_policy: disabled` 时，链接的合并（`pipeline.merged_policy`）把它收紧为 `disabled`，验收那一行却写“策略不变”。改写第 3 条与验收：策略只照链接的合并，请求写明的 `ai_policy` 照样让它更严，捕获本身不收紧它。实现原本如此，存入片 `8c202d8` 加了用例：写明 `disabled` 的收紧为 `disabled`；没写策略的照链接的合并（`merged_policy`，ADR-028：没有明确选择的内容不承接别人的明确授权）回到 `inherit`，捕获本身不把它收紧为 `local_only`。
- **R2-06（中）原件换过以后，前一次捕获的回执找不到自己的任务。** 核实：`READ_STATUS` 用资源现在的原件的哈希拼项的抽取任务键；第二次捕获换了原件，前一次的项就查不到自己的任务；管理员取消它以后工作者不再结束这一项，回执一直是 `processing`，撤销却按任务行判断已结束、回 409。改写第 4 条：一项的抽取任务按这一项自己的文件找。实现在抽取片 `814cedb`（`READ_STATUS` 取 `COALESCE(i.asset_id, r.source_artifact_id)`）。
- **R2-07（中）按读文字的规则拆 `source_url`，拒绝合法的页面地址。** 核实：`links_in` 把结尾的 `!` 当作句末标点，`https://example.org/Yahoo!` 作为 Markdown 链接的目标是合法的、能存；扩展把同一地址写进 `source_url` 捕获，拆出来少了结尾，回 422。改写第 2 条：`source_url` 是单独的字段，http 或 https 的绝对地址、有主机，不按读文字的规则拆，仍要得出合并用的身份。实现在存入片 `8c202d8`（不再用 `links_in`），`d7c39ac` 又把检查减到只看身份：`pipeline.identity` 只给有主机的 http(s) 地址（`links.canonical_url`：不带凭据、端口不超过 65535），模式先按 RFC 3986 收绝对地址（没有空白与控制字符、方括号闭合；git 的 SCP 写法不是绝对地址），`8c202d8` 里另写的协议、主机、方括号三处检查拒绝不了身份收下的任何地址（变异测试里这三处都存活，见下）。

修复以前的用例（加了用例、没改代码）：
- 存入片在 `2085ec0` 上：`reports/runtime/t005-r1/save-r2-before-fix.out`（SHA-256 `451320c7149ee3d3b499fb270f2a16957a49c256b4501bed40e906dfb3f4b634`），2 个失败（R2-07 的 `!`、`.` 两种结尾）；R2-05 的两个与拒绝的地址照旧通过，它们钉住修复以后也要保持的行为。
- 抽取片在 `1d6d8b2` 上：`reports/runtime/t005-r1/extract-r2-before-fix.out`（SHA-256 `725711b22993dd832494533bc85f264634293acc2ce8f69dc96a85c69f3beffe`），11 个失败：R2-01 一个（文章成了 `website`），R2-02 两个（新建、合并各一，任务 `succeeded`），R2-03 三个（同一个成员：当前版本换回整理以前的、修订号加一；另一个成员：`DuplicateJob`，任务 `retry_wait`；别的内容成了当前版本以后：换回的是整理以前的），R2-04 四个（捕获一个、清洗的单元用例三个），R2-06 一个（回执是 `processing`）。合并进来又撤销的那个用例照旧通过：撤销的合并不算，新建那次仍按网址保存。

变异测试：
- 存入片：脚本 `reports/runtime/t005-mutants/mutants-t005-r2-save.py`（SHA-256 `b6fbff741e516ea7a8948dbca60fa42b072a7011d9eec6f331d8c4ba94888d90`），在 `d7c39ac` 上 20 个变异体杀死 19 个（`reports/runtime/t005-mutants/t005-r2-save-mutants-d7c39ac2.log`，SHA-256 `e6cc52d1e717f2f8ab3414530c514c4e369f15126b057b1985361a791f323281`）。存活的“捕获的上传收任何类型”是第 1 轮已经核实的等价变异体：上传处与存储处的类型核对各自都够，两处一起去掉就被杀死（`t005-double-mutant.py`，SHA-256 `ed2b90216b9a35064abd9ca6bed96bf6940cfbeb7c76c25241f329d67e7bf199`；`t005-r1-save-double-57ad6248.log`，SHA-256 `1a040a358ac5e800824919d572686f8e07b60efc647ed16b9853888bb08f363a`），`uploads.py` 与 `storage.py` 从 `57ad624` 以后没有改动。在 `8c202d8` 上先跑的一次（`t005-r2-save-mutants-8c202d8f.log`，SHA-256 `4e8f13c60428859980282a35730643e8d5a5cf0521a55087464a6b14171aa2e9`）协议、主机、方括号三处检查的变异体都存活：核实是身份检查与模式已经拒绝它们能放过的每一个地址，所以 `d7c39ac` 删去这三处，不留测不到的代码。
- 抽取片：脚本 `reports/runtime/t005-mutants/mutants-t005-r2-extract.py`（SHA-256 `667dea553b04b83bababa74cfb6bf7c98b60a239ce4cd1bafe8fe1d9b57d5646`），39 个变异体（第 1 轮的 23 个照修复以后的代码改写，加上这一轮的：写回不核对原件；新建那次不看有没有合并进来的捕获；撤销的合并也算；资源的任何抽取任务都算；别的资源的合并也算；同样的内容不管当前版本是什么都设为当前；先取它自己的版本而不是整理过的；先取最旧的整理版本；不找整理出来的版本；它自己的版本不算在内；再设为当前时批注不迁移；同样的内容又排结构任务；`select` 以外的 `option`、`datalist`、`optgroup` 各留下；回执按文章现在的原件找任务），在 `90f4aae` 上 39 个都被杀死（`reports/runtime/t005-mutants/t005-r2-extract-mutants-90f4aaae.log`，SHA-256 `14b758fc813a90a4c2be69931799e7383e8f0afa7e8331df30ba50acab3c69ab`）。在 `814cedb` 上先跑的一次（40 个，`t005-r2-extract-mutants-814cedbd.log`，SHA-256 `78b1ef7f3b24e05a0f3bc667a6e70a36439bd65638551fff6784317ba469d1b0`）存活 3 个，都是这一轮的修复让它们看不出来了：合并进来的不按网址保存，现在由 `MERGED_IN` 管（它算上自己的任务），`as_link` 里另写的 `not merged` 拒绝不了任何情况，`90f4aae` 删去；新建那次只在资源没有版本时写（R1-03）的两处（读的时候、写回时在锁下），同样的内容复用以后，只有当前版本是别的内容（比如用户的编辑）时才看得出来，`90f4aae` 加了两个用例：用户编辑以后再跑一次、读页面时用户编辑了，都不写。

检查（三片各在自己的提交上，工作区干净）：脚本 `reports/runtime/t005-r2/checks/checks.sh`（SHA-256 `46efcacc4c0f3982c1d438722a30d56f02389fb1a9dbf6efb0dcce9b985bd66c`），每一步的命令与退出码在同目录的 `summary-<片>.txt`，原始输出也在同目录：
- 合同片 `d1433a5`（`summary-contract.txt`，SHA-256 `52934cef91d1a006b7983a5c96def7ddcfda16d1e17f4c8bd5b9a092661c1217`）：`verify.py` 的 docs、reference、design、manifest、db 五档 PASS，`gen_docs.py --check` 一致；`tests/contract`、`tests/unit/test_uploads.py`、`tests/security/test_uploads_api.py`、`test_assets_api.py`、`test_resource_api.py` 473 个通过（`contract.pytest.out`，SHA-256 `d767dcd9d55741bedbab18dc5789b56f7607280fe4b4b2dcc42a424735de3f30`），`tests/integration/test_storage.py` 39 个通过；ruff、ruff format、mypy 通过。
- 存入片 `d7c39ac`（`summary-save.txt`，SHA-256 `9b0fcbc0451a70d49c34142b9b9f254626057a09d078b7a695dd4f76855656ef`）：manifest PASS；`tests/security` 的 `test_capture`、`test_save_files`、`test_ingestion_preview`、`test_ingestions_api`、`test_cancel_retry_api`、`test_ai_policy`、`test_uploads_api` 363 个通过（`save.pytest.out`，SHA-256 `26164fa49a6de032b417708ec5236b0671130763da9bed2fa28b38a8b241875c`）；ruff、ruff format、mypy 通过。
- 抽取片 `90f4aae`（`summary-extract.txt`，SHA-256 `7e7c06eae3c72df22c942722f4e4ed610d1bff1016ee248fba01398fa5078370`）：manifest PASS；`tests/unit` 与 `tests/contract` 1638 个通过，`tests/security` 2561 个通过（`extract.security.out`，SHA-256 `e5af88731d5f05541afff31b6e592d69ff7987c663eb58c82273e5b4f9c7b39d`），`tests/integration` 394 个通过（`extract.integration.out`，SHA-256 `2038ba2f30c389f6c959f3f3a0a8d7dc2ffd43a805fc338a34d076b1c1447192`），前端单元测试 0 个失败；ruff、ruff format、mypy 通过。

第 2 轮：高、中级 7 条，0 条误报，修复带进来的新问题 1 条（R2-05：`dbe969d` 的 R1-04 验收写了“策略不变”），R2-01 是 R1-03 没覆盖的另一种先后。第 3 轮审核 `d1433a5`，重点 `5ee3fee..d1433a5`（本记录在第 3 轮以后提交）。

## 第 3 轮

审核 `d1433a5`，重点是第 2 轮的修复 `5ee3fee..d1433a5`（xhigh）。`reports/runtime/t005-review/contract-r3-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `5ca0fd2d793fe111f2bd4648c48c48f6b9e28ff6ff9c4aa861f826c1eccdeb0d`）：要修改，3 高 2 中 0 低，没有跟进。5 条都核实成立。规则的改写都在 ADR-084、docs/06 第 8 节与 OpenAPI 上（`5d0adab`）；实现落在存入片与抽取片：

- **R3-01（高）中文路径的原始链接与扩展提交的 URI 会命中不同资源。** 核实：命令栏写下的 `https://news.example.org/中文手册` 按写下的样子得出身份（ADR-044，`links.canonical_url` 不解码路径），浏览器给扩展的是百分号编码的 URI，两个身份不同，捕获新建了另一篇文章，预览也是 `new`。改写第 3 条（新增“按哪个身份找”）：先按 `source_url` 的身份找；没有资源的，再按它的 IRI 写法（RFC 3987 第 3.2 节）的身份找；都没有才新建，别名是 `source_url` 的身份。“代价”写明反过来（先捕获、再在命令栏写下中文路径）仍是两个资源。实现在存入片 `243db64`：
  - `links.iri`：路径、查询与片段里，合成 UTF-8 非 ASCII 字符的转义还原成字符。照留的有：ASCII 字符的转义、不成字符的字节、私用区字符、非字符、第 14 平面开头的 4096 个、双向格式符（含 Unicode 6.3 的隔离符），以及协议与主机。
  - `pipeline.as_captured`：存入的 `_captured` 与预览共用。
- **R3-02（高）撤销后一次捕获会阻断前一次仍有效的抽取。** 核实：合并时就把原件换成后一次的文件。后一次撤销（或抽取失败到底）以后，前一次的抽取核对到原件已换，不写：新建的文章没有版本，合并进来的文章原件指着一个没有写下版本的页面。改写第 3、4、5 条与“代价”：
  - 合并进来的捕获，在抽取写下它的版本时才换原件。
  - 前一次只被之后（按任务排入的先后）合并进同一篇文章、抽取已经成功结束的那次取代；撤销了、失败到底的不算。

  实现：
  - 存入片 `243db64`：合并时不再改原件，`RECAPTURED` 只看是不是文章。
  - 抽取片 `3904474`：`RESOURCE` 的 `superseded`；`wanted`；`MAKE_CURRENT` 设当前版本时同时换原件；捕获时间按任务自己的文件取。
- **R3-03（高）重复捕获会把已归档图片的当前版本切回缺图版本。** 核实：R2-03 的 `NEWEST` 只找一步：来源是这个版本的内容哈希、管线以 `rules/1 ` 开头。图片任务的版本（ADR-070：来源是结构版本的内容哈希）不在里面，当前版本是它时，再捕获同样的内容会把整理版本设为当前版本。改写第 4 条：这个版本与由它一步步派生的版本都算（每一步的来源哈希是上一个的内容哈希，解析器相同，管线是上一个的加一段）；有一个已是当前版本的什么都不改，都不是的由最新的那个成为当前版本。实现在抽取片 `3904474`（递归的 `NEWEST`）。
- **R3-04（中）仅凭 HTML 字节复用版本会保留错误的相对链接和图片地址。** 核实：版本的来源哈希是文件的哈希，唯一键里没有地址。同样的字节从另一个地址捕获，相对链接按那个地址补全，得出的正文不同，却复用了第一次的版本。改写第 4 条：来源哈希是子进程读的输入（地址那一行加字节）的 SHA-256；同样的地址与字节是一个版本，地址不同是另一个版本。R1-06 的验收随之改写。实现在抽取片 `3904474`：抓到的网页，输入就是原件，哈希不变。
- **R3-05（中）只留链接时仍可能长期保留登录页的完整 HTML。** 核实：docs/06 第 8 节把 `ingestion_items.asset_id` 算作 GC 的活引用。只留链接、别的类型的捕获，项结束以后文件仍被它引用，永远不回收。改写：ADR-084 新增“文件的回收”，捕获项的 `asset_id` 只在项进行中算活引用；docs/06 第 8 节同步。这一条只改规格：文件的收集器（ADR-048 第 5 条）还没有实现，仓库里没有读这条规则的代码。`asset_id` 不清空，回执仍按它找这一项的抽取任务（R2-06）。

修复以前的用例（加了用例、没改代码）：
- 存入片在 `d7c39ac` 上：`reports/runtime/t005-r1/save-r3-before-fix.out`（SHA-256 `5a35ac31ae9b3b8d871e4718f4bb71c10fd0c4f5e2e2278fc2da71d7f9b15e1e`），17 个失败：
  - `links.iri` 的单元用例 10 个（还没有这个函数）；
  - R3-02 的 6 个：合并时原件已换成捕获的文件；
  - R3-01 的 1 个：先存中文路径、再按浏览器的地址捕获，预览是 `new`。

  照旧通过的 4 个：只按浏览器的地址存过的、两种写法都存过的（按 `source_url` 自己的身份先找），以及 R2-07 的两个。
- 抽取片在 `d27b914` 上（存入片的修复已经合并进来，抽取片的没改）：`reports/runtime/t005-r1/extract-r3-before-fix.out`（SHA-256 `4954113adee78e730c242799321caa0a59fd162aa32d447b32a81fd664c79180`），20 个失败：
  - R3-02 的 17 个：合并时不再换原件以后，旧的抽取只认原件是自己文件的，合并的抽取什么都不读、不写。包括：先后两次捕获、后一次先读或照先后读，后一次撤销或失败到底，另一篇文章的捕获，之后才抓到的网页，抓取受阻的文章，有版本的文章，原件被隔离，运行中撤销，抽取失败到底。
  - R3-03 的 2 个：图片任务的版本是当前版本时被换成整理版本；别的内容成了当前版本以后，换回的是整理版本。
  - R3-04 的 1 个：两个地址只有一个版本。

  照旧通过的 17 个里有新建文章在合并的捕获撤销以后照常写下版本的那一个：存入片的修复已经让合并不换原件。

变异测试（前两轮的变异体照修复以后的代码改写，一起重跑）：
- 存入片：脚本 `reports/runtime/t005-mutants/mutants-t005-r3-save.py`（SHA-256 `2dbced30bc8919f6feacc4d2da760861972b770b5bbebe25fb002075b33be390`），命令加上 `tests/unit/test_links.py`，共 34 个变异体。这一轮加的 14 个是：
  - 合并时就把原件换成捕获的文件；
  - 别的类型也读捕获的页面；
  - 不按 IRI 写法找；
  - 先按 IRI 写法找；
  - 存入只按 `source_url` 的身份找；
  - 预览只按 `source_url` 的身份找；
  - 主机也解码；
  - 双向格式符解码；
  - ASCII 字符的转义解码；
  - 不换行空格不解码；
  - 私用区字符解码；
  - 非字符解码；
  - 第 14 平面开头的字符解码；
  - 不成字符的字节之后的几个字节被丢掉；

  以及小写的转义不认。在 `243db64` 上 34 个杀死 33 个（`reports/runtime/t005-mutants/t005-r3-save-mutants-243db643.log`，SHA-256 `f18e650f23ea051fa9b4ede794a75515d98ab38355a4031bb12d06fb4cc71f24`）。存活的“捕获的上传收任何类型”是第 1 轮核实过的等价变异体，`uploads.py` 与 `storage.py` 从 `57ad624` 以后没有改动。
- 抽取片：脚本 `reports/runtime/t005-mutants/mutants-t005-r3-extract.py`（SHA-256 `0db79c47d5c3f825538fcfd6fa378c3fa4f459177329e7f299181f9966824d90`），命令加上 `tests/security/test_extract_job.py` 里资源不再要正文、读的时候资源变了的用例：新建那次不看原件，只有那里能杀死。共 51 个变异体，这一轮加的有：
  - 合并的捕获从不被取代；
  - 撤销或失败的后一次也算取代；
  - 早一次的也算取代；
  - 另一篇文章的捕获也算取代；
  - 之后抓到的网页也算取代；
  - 写下版本时不换原件；
  - 捕获时间按文章现在的原件取；
  - 只找一步；
  - 别的管线做的也算；
  - 别的解析器做的也算；
  - 最旧的先；
  - 不找派生的；
  - 不含它自己的版本；
  - 来源哈希是文件的哈希；
  - 来源哈希只算字节。

  在 `3904474` 上 51 个都被杀死（`reports/runtime/t005-mutants/t005-r3-extract-mutants-39044741.log`，SHA-256 `75581179bb875f81e01ffb89ec68de8dadd43f97fde4cc4f00eabbd985d31f86`；日志开头未变异的一轮 186 个通过）。

检查：脚本 `reports/runtime/t005-r3/checks/checks.sh`（SHA-256 `69f5bcc8b382257f4232000ec80df7d7f2307e2c51c2b3f203711213239a5891`；存入片一档加上 `tests/unit/test_links.py`），原始输出在同目录：
- 合同片 `5d0adab`，工作区干净（`summary-contract.txt`，SHA-256 `4a418ccdb0335dd8c1b72b819f03316bd17912c3640e1159aadfc0d7fef0f648`）：
  - `verify.py` 五档 PASS，`gen_docs.py --check` 一致；
  - pytest 473 个通过（`contract.pytest.out`，SHA-256 `5f765d1b0446d83fbccae4fce5b6039db216b022efabda4fee20ed7a1b50346a`），`test_storage.py` 39 个通过；
  - ruff、ruff format、mypy 通过。
- 存入片 `727f61c`（合并了合同片），工作区干净（`summary-save.txt`，SHA-256 `6cc1895126569f9b4ee2bec73e9c828e6858936d6e2e1af87d2ed9f0d89422d4`）：
  - manifest PASS；
  - pytest 535 个通过（`save.pytest.out`，SHA-256 `f2395650e600d6c6638eefe8ebd08cbca82704873694660c5a66fc5ad65f6f45`）；
  - ruff、ruff format、mypy 通过。
- 抽取片：整套检查（`tests/unit`、`tests/contract`、`tests/security`、`tests/integration`、前端）与第 4 轮的修复一起跑，记在第 4 轮。

第 3 轮：高、中级 5 条，0 条误报，修复带进来的新问题 2 条：R3-03 是第 2 轮 R2-03 的修复只找一步；R3-04 是第 1 轮 R1-06 的修复把版本定为只看字节。第 4 轮审核 `5d0adab`，重点 `d1433a5..5d0adab`（本记录在第 4 轮以后提交）。
