# T005 存入片审核记录：捕获的识别、预览、首个任务里捕获项的建与合并、IRI 写法、撤销

本片是产品代码，叠在合同片 `agent/T005-contract` 上，审核范围是相对它的差异。审核合同：`tasks/BACKLOG.json` 里 T005 的验收与步骤、T028 验收里与服务器有关的一段；ADR-084 全文，以及它引用的 ADR-039、ADR-040、ADR-044、ADR-050、ADR-055 至 ADR-060、ADR-062、ADR-063、ADR-070、ADR-071、ADR-078、ADR-083，docs/06 第 8 节，docs/07 的有关接口，`goal.md` 与 `contracts/decisions.json`。合同片的审核记录是 `review-contract.md`。

本片的改动：捕获的识别（`api/ingestions.py` 的 `_capturing`、`_page`）、预览、首个任务里捕获项的建与合并（`pipeline._captured`、`_claim`、`_join`、`as_captured`）、IRI 写法（`links.iri`）、撤销；用例 `tests/security/test_capture.py`（新）与 `test_save_files.py`、`test_ingestion_preview.py`、`tests/unit/test_links.py` 的有关用例。抽取在 `agent/T005-extract` 里另审。

## 第 1 轮

审核 `00b5f1ea...0999122c`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r1-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `2c5dec7beb1f2bfb1392c5f2aac845f8a544b23d11648b4c2c5d4ebda09d5919`）：要修改，2 高 3 中 0 低，一条跟进。5 条都核实成立。

- **R1-01（高）IRI 写法把末尾编码的空白还原以后，被规范化去掉，捕获合并进不带它的那一页。** 核实：`links._characters` 把 `%C2%A0`（不间断空格）、`%E3%80%80`（全角空格）还原成字符，`identity` 里 `canonical_url(value.strip())` 随后去掉它，`/story%C2%A0` 的 IRI 写法的身份是 `/story` 的。修改：空白字符（`str.isspace`）的转义照留；ADR-084 第 3 条随之写明。用例：先存 `/story`（与 `?q=x`），再捕获末尾带编码空白的地址，预览 `new`、另建文章；`links.iri` 对四种空白的单元用例。
- **R1-02（高）合并的捕获项的抽取任务被管理员取消以后，回执仍显示处理中。** 核实：本片的 `READ_STATUS` 按资源现在的原件（`r.source_artifact_id`）的哈希找抽取任务，合并的项排的任务用的是它自己的文件；文章还没有原件（抓取没跑）时找不到，项一直 `processing`，`cancelIngestion` 却按项找到已取消的任务、回 409。抽取片 `814cedb`（第 2 轮的 R2-06）已按项自己的文件找（`COALESCE(i.asset_id, r.source_artifact_id)`），存入片先合并、没有它。修改：把这一处移到本片。用例：链接存过（没抓取），捕获合并进来，管理员取消排队的抽取任务：项 `cancelled`，存入 `partial`，撤销回 409。
- **R1-03（中）两次别名查询之间提交的存入，让捕获合并进 IRI 写法的资源。** 核实：`as_captured` 先查 `source_url` 的身份、没有再查 IRI 写法的，两条语句各读一个时刻；一次存入在两次之间提交两种写法的两个资源，第一次没看到、第二次看到，捕获合并进后者，而那一刻两者都在。修改：两个身份用一条语句一起查（`ALIASES`，按整个链接核对，与 `_claim` 相同），有 `source_url` 的身份的优先。用例：捕获的首个任务求 IRI 写法时，另一次存入建成两种写法的两个资源并提交，捕获合并进 `source_url` 的身份的那个。
- **R1-04（中）捕获与存下同一链接、同一文件的存入互等成环。** 核实：`_captured` 先锁文件的行、再认领别名；普通存入按链接哈希与文件 id 的次序处理各项，链接的哈希小的先认领别名、再锁文件。两次的首个任务同时处理时，一个等别名、一个等文件的行，PostgreSQL 报死锁，一次写回回滚、多用一次尝试。修改：`_make` 先按 id 的次序锁住这次存入所有项的文件（`FILES`），再认领别名；ADR-084 第 3 条写明（改了 ADR-083 第 2 条的先后）。用例：链接的哈希小于文件 id 的一个链接与一个文件的存入，首个任务停在建文档以前；同一链接与文件的捕获等它，放开以后两个首个任务都在第一次尝试成功。
- **R1-05（中）没写 `client` 的扩展捕获，来源记成命令栏。** 核实：`client` 可以不写，`_make` 没有 `client` 时除了 `source_kind: api` 都记 `command_bar`。这一处 main 上就有（T011），捕获让它显眼。修改：没写 `client` 的按 `source_kind`（`BY_SOURCE`：`extension`、`api`），别的仍是 `command_bar`；ADR-084 第 3 条写明。用例：只写 `source_kind: extension` 的捕获，新建与合并各一次，来源记录的捕获方式是 `extension`。

跟进：撤销的锁的先后（先锁可能放进回收站的资源、再锁会话的行）在抽取片 `fdbc4b72`，合并分片时保留。已核实：抽取片的 `cancel_ingestion` 在 `still_signed_in` 以前取 `MADE`；它随抽取片合并。

修复以前的用例输出：`reports/runtime/t005-r1/save-review1-before-fix.out`（`tests/unit/test_links.py`、`tests/security/test_capture.py`：11 个失败，213 个通过；5 条各有用例失败在要核对的那一句上）。R1-03 的用例第一次写时读条目的 `input_url`，`IngestionItem` 没有这个字段（是 `link`），失败在 `KeyError` 上，不是在核对的地方（`save-review1-before-fix-keyerror.out`）；改成 `link` 以后，在修复以前的代码上失败在“捕获合并进了 IRI 写法的资源”上。

修复：`23eaff4b`（手写的产品代码 +36 −20）。main 上原有的一个 IRI 用例把 `%C2%A0` 还原成不间断空格，与 R1-01 的新规则相反，随之改为照留。

检查：修复以后跑 `tests/unit tests/contract tests/security`（`reports/runtime/t005-r1/save-review1-after-fix.out`）：4181 个通过，3 个失败：上面那个旧的 IRI 用例（随修复改了，再跑 `tests/unit/test_links.py` 173 个通过）；`test_generated_content_api.py::test_the_worker_takes_the_sources_in_their_ids_order` 的前提（顺序扫描先遇到 id 大的那行）在整套测试里没有成立，以及它没关的连接在下一个用例里报的 ResourceWarning。这两个与本片无关（这个文件本片只改了 `READ_STATUS` 的参数，那个用例一行没动），单独跑这个文件两次都是 38 个通过；它的前提依赖行在表里的物理位置，记为既有的不稳定用例。ruff、格式、mypy 都通过。合并合同片以后是 `e67c4dc2`。

第 1 轮：高、中级 5 条，0 条误报，修复带进来的新问题 0 条。

## 第 2 轮

审核 `191ad12d...e67c4dc2`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r2-review.json`（SHA-256 `09c5a6ec4d657d9fe72032eabf702a2b0f4e6a8755cd29cfc74877159cef2b93`）：要修改，0 高 3 中 1 低，两条跟进。4 条都核实成立。

- **R2-01（中）同一页面再捕获时，首个任务与版本的写回互等成环。** 核实：`_captured` 先锁文件的行（`FILES`、`FILE`，`FOR UPDATE`），合并时再等文章的行；结构任务、图片任务的写回与 `activateContentVersion` 先锁文章的行，再写一行指向这个文件的版本（`content_versions.raw_artifact_id` 的外键检查对文件的行取 `KEY SHARE`），`FOR UPDATE` 挡住它，成环，PostgreSQL 报死锁。`FILE` 的锁 main 上就有（T033），捕获的合并让它与写回相遇；R1-04 的 `FILES` 是同一种锁。修改：两处都改成 `FOR NO KEY UPDATE`：两次存入仍一次一个，外键检查的 `KEY SHARE` 不再等它；ADR-084 第 3 条写明。用例：同一页面捕获过、再捕获一次；另一个连接锁住文章的行，首个任务等它的时候，这个连接写一行出自这个文件的版本：写得进去，回滚以后首个任务在第一次尝试成功（修复以前首个任务死锁，任务是 `retry_wait`）。
- **R2-02（中）有来源地址、带一个文本文件、链接太多的请求，先报了别的错。** 核实：形如捕获（有 `source_url`、一个文件）的请求在 `_check` 里不数项（等文件的类型），却照样先查“按行拆链接的命令带文件”，`_page` 又在查完文件以后才数；文件不是 HTML 的是一篇笔记（ADR-084 第 2 条“不是捕获的请求：照旧”），ADR-083 第 2 条：项数的检查“与链接数的检查在同一处、在别的检查以前”。修改：这样的请求先读文件的类型（`MEDIA`），不是 HTML 的先数项，再查命令（`_not_listed`），再查文件（`_files` 移进 `_page`）；是 HTML 的照旧不数。ADR-084 第 2 条写明。用例：文本文件、来源地址、文字里 200 个链接，再带一个按行拆链接的命令、或文件已被隔离，预览与存入都是 422，字段是 `body.asset_ids` 与 `body.input_text`，限制是 `batch_max_items`，什么都没写。
- **R2-03（中）R1-03 的用例分不出一条语句与两条语句。** 核实：用例在 `links.iri` 里提交另一次存入，那时两次查别名都还没开始；改回两条语句（先查 `source_url` 的身份，再查 IRI 写法的）照样通过。修改用例：`as_captured` 拿到的连接在第一条语句返回以后才提交另一次存入。产品代码不变；把两条语句的写法放进变异测试，这个用例要杀死它。
- **R2-04（低）R1-04 的用例偶尔在起并发任务以前失败。** 核实：用例从 1000 个链接里找哈希小于文件 id 的一个，文件 id 是随机的，找不到时 `next()` 抛 `StopIteration`。修改：取 1000 个里哈希最小的（以 `0001780d` 开头），文件 id 比它小时（约四万四千分之一）换一份字节再上传，最多五次，再明确断言链接的哈希在前。

跟进两条：一是合片时保留抽取片里与本片交接的两处（服务器抓取项在原件被替换以后的回执查询；撤销先锁可能放进回收站的资源、再锁会话的行），抽取片的差异里都在，随它合并。二是幂等层的一个时序：`idempotency.create_once` 查不到键以后调 `create`，`_files` 在插入 `ingestions`（真正占住唯一键）以前执行，同一个键的请求先被受理、随后文件被隔离时，并发的重放可能回 422。这是 main 上就有的（T033 起），不是本片带来的，记入遗留，交给幂等层另行复核。

修复以前的用例输出：`reports/runtime/t005-r1/save-review2-before-fix.out`（`tests/security/test_capture.py` 里这四条与 R1-03、R1-04 的用例：5 个失败，2 个通过）。R2-01 失败在首个任务的状态（`retry_wait`，日志里是死锁的 `OperationalError`）上，R2-02 的四种情形失败在错误的字段（只有 `body.asset_ids`）上；改过的 R1-03、R1-04 的用例在修复以前的代码上通过（R1-03 的修复早已在），由变异测试核对。

修复：`cf610360`（手写的产品代码 +32 −13）。

检查：修复以后跑 `tests/security/test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_cancel_retry_api.py` 与 `tests/unit`（`reports/runtime/t005-r1/save-review2-after-fix.out`）：1769 个通过。ruff、格式、mypy 都通过。整片的检查见文末“审完以后的检查”。

变异测试：这一轮的批次（脚本 `mutants-t005-save-r2.py`）在 `76d47e90` 上跑到第 2 个时停下（`reports/runtime/t005-mutants/t005-save-r2-mutants-76d47e90.stopped.log`：2 个都杀死），没有补跑；之后几轮只跑新加的与改了目标的。这一轮的变异体都在最后的整批里，在最后的提交上跑，见文末“整批变异测试”。

第 2 轮：高、中级 3 条，0 条误报；修复带进来的新问题：产品代码 0 条，第 1 轮修复的用例 2 条（R2-03 中、R2-04 低）。从第 1 轮的 5 条降到 3 条。

## 第 3 轮

审核 `cdee5202...76d47e90`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r3-review.json`（SHA-256 `e15037fb6c7077382258e25286e8118af9f02f443ac6dea2774bc6528404f005`）：要修改，0 高 1 中 0 低，两条跟进。这 1 条核实成立。

- **R3-01（中）形如捕获的请求，定类型与查文件各读一次文件的行。** 核实：R2-02 的修复先用 `MEDIA` 读文件的类型，`_files` 再用 `FILES` 读一次；READ COMMITTED 下两条语句之间，已删除的文件按别的类型重新上传（`storage._put` 在原来的行上换类型、改回 `staged`），同一个请求先按网页、又按笔记查，可能受理一篇 201 项的笔记。这是 R2-02 的修复带进来的。修改：`_named` 用一条语句读一次，`_page` 定类型、`_files` 查文件都按这一次读到的行；去掉 `MEDIA`。ADR-084 第 2 条写明。用例：名为 `page.html` 的文本（按名字是 HTML）设为已删除，存入或预览时在两次检查之间用令牌把同样的字节按 `notes.txt` 重新上传（同一行，类型变成纯文本、`staged`）：仍按第一次读到的查，422，什么都没写。

跟进两条：都是前几轮已有的（抽取片里与本片交接的两处随抽取片合并；幂等层 `create_once` 与 `_files` 的时序记入遗留）。

修复以前的用例输出：`reports/runtime/t005-r1/save-review3-before-fix.out`（2 个失败：预览回 200、存入回 202，都是按笔记受理了 201 项）。

修复：`7174c4f8`（手写的产品代码 +21 −15）。ADR-084 的补充 `05d3e774`（合同分支，合入了 main 上人签名的 M1 批准 `04a1cdee`）。

检查：修复以后跑 `tests/security/test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_cancel_retry_api.py`、`test_uploads_api.py`、`test_generated_content_api.py` 与 `tests/unit`（`reports/runtime/t005-r1/save-review3-after-fix.out`）：1862 个通过。ruff、格式、mypy 都通过。

第 3 轮：高、中级 1 条，0 条误报；修复带进来的新问题：第 2 轮修复带进来 1 条（R3-01）。从第 2 轮的 3 条降到 1 条。

## 第 4 轮

审核 `05d3e774...f22d5ada`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r4-review.json`（SHA-256 `be9c795c3e6e0965fcab80dc042004241998ab862a55c0dc991261358711a98b`）：要修改，0 高 2 中 0 低，两条跟进。2 条都核实成立。

- **R4-01（中）预览给笔记定标题时又读了一次文件的行。** 核实：`_page` 按第一次读到的判为笔记以后，预览的 `DOCUMENTS` 再读 `artifacts` 取文件名与类型；两次之间文件被删、按 `page.html` 重新上传（同一行换了名字与类型），预览给出一篇标题是 `page` 的新文档，哪一次读到的都得不出这个组合。与 R3-01 同类，是 R3-01 修得不全。修改：`FILES` 一并读出 `original_filename`，`_page` 连同类型一起返回查过的文件行，预览用这一次读到的名字与类型定新文档的标题；`DOCUMENTS` 只按 `source_artifact_id` 找已有的文档，不再读文件行。ADR-084 第 2 条写明。用例：文本 `notes.txt`，预览时在读过文件的行以后把它设为已删除、按 `page.html` 重新上传同样的字节：仍是一篇新文档，标题 `notes`（修复以前是 `page`）。
- **R4-02（中）R3-01 的用例没有核对 422 的原因。** 核实：用例只看 422 与什么都没写，按笔记先数项（`batch_max_items`）的实现也能通过；ADR-084 的验收我写成了“项数的 422”，也不对：先读到的是已删除的网页，拒绝的原因是文件（`body.asset_ids`）。修改：用例核对 `error.code` 是 `invalid_request`、`details` 恰是 `{"fields": ["body.asset_ids"]}`；ADR-084 的验收改为文件的 422，并写明先读到重新上传的文本时才按笔记先数项。

跟进两条：都是前几轮已有的（同第 3 轮）。

修复以前的用例输出：`reports/runtime/t005-r1/save-review4-before-fix.out`（R4-01 的用例失败在标题 `page` 上；收紧以后的 R3-01 用例在修复以前就通过，产品代码本来就按文件拒绝，缺的是用例的核对）。

修复：`1387c582`（手写的产品代码 +28 −24）。ADR-084 的补充 `93cf107e`。

检查：修复以后跑 `tests/security/test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_cancel_retry_api.py`、`test_uploads_api.py`、`test_generated_content_api.py` 与 `tests/unit`（`reports/runtime/t005-r1/save-review4-after-fix.out`）：1863 个通过。ruff、格式、mypy 都通过；合同片的 docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。

第 4 轮：高、中级 2 条，0 条误报；修复带进来的新问题：第 3 轮修复带进来（修得不全）1 条（R4-01），第 3 轮的用例 1 条（R4-02）。从第 3 轮的 1 条变成 2 条，没有下降（第一次）。

## 第 5 轮

审核 `93cf107e...7dde7800`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r5-review.json`（SHA-256 `93eeb068b3e4e1ae1d460baf3e0a8a8ba005f6d26c9632cb25176b8e24cac6f7`）：要修改，0 高 1 中 0 低，两条跟进。这 1 条核实成立。

- **R5-01（中）按 IRI 找到的文章，合并以前没有再看一次。** 核实：`as_captured` 按 IRI 的身份找到文章 A 以后，`_captured` 带着这个身份直到 `_join` 才锁 A；两步之间，同一地址按百分号编码写法的普通存入可以新建文章 B 并提交，A 已排队的短正文抽取可以按 ADR-060 把 A 改成 `website`。`_recaptured` 看到 A 是网址，捕获项以 `duplicate` 结束，文件留在 `staged`，没有抽取任务；按 ADR-084 第 3 条的身份次序，这时该合并进去的是 B。预览分两条语句先选身份、再读类型，同样的时序下会把 A 显示成网址。这是第 3 轮 R3-01 的修复（先按自己的身份、找不到再按 IRI 的身份找）留下的时序。修改：存入按 IRI 的身份找到文章时，先像合并那样锁住这篇文章（`HOLD_ALIASED`，`FOR UPDATE OF r`），再用一条新语句按两个身份重新找一次（锁住以后它改不成网址；这期间提交的 B 会被新语句看到）；预览把两个身份连同资源的类型与标题在一条语句里读出来（`captured_identities` 给出两个身份，`KNOWN` 一次读）。ADR-084 第 3 条写明。用例：先按中文写法存入文章，捕获按百分号编码写法提交；在 `as_captured` 读过以后、合并以前，存入百分号编码写法的普通链接并跑完它的任务，再把找到的那篇文章改成 `website`：捕获项进入 `processing`，抽取任务指向新文章 B，文件 `available`。

另外，加第 4 轮的变异测试时（`t005-save-r4-new-mutants-7dde7800.log`，8 个里杀死 7 个）发现一处用例的空白：“看命令的捕获请求”（R2-02，按命令识别捕获）去掉以后没有用例失败。补了用例：形如捕获、文件是 `page.html` 或 `notes.txt`、命令是 `web`、`open_source` 或任意 `link_extract` 的请求，在 T049 以前一律 422 `body.asset_ids`，文件仍是 `staged`。

跟进两条：都是前几轮已有的（同第 3 轮）。

修复以前的用例输出：`reports/runtime/t005-r1/save-review5-before-fix.out`（R5-01 的用例失败：捕获项是 `duplicate`）。

修复：`6b0c169b`（手写的产品代码 +43 −12）。ADR-084 的补充 `31343175`（合同分支），合并下来是本片 `9bd76287`、抽取片 `bd411b5c`。

检查：修复以后跑 `tests/security/test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_cancel_retry_api.py`、`test_uploads_api.py`、`test_generated_content_api.py` 与 `tests/unit`（`reports/runtime/t005-r1/save-review5-after-fix.out`）：1870 个通过。ruff、格式、mypy 都通过；合同片的 docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。抽取片合并本片的修复以后（`bd411b5c`）再跑 `tests/security/test_capture.py`、`test_ingestion_preview.py`、`test_ingestions_api.py`（`reports/runtime/t005-r1/extract-merged-save-r5.out`）：179 个通过。

变异测试只跑新加的与改了目标的 8 个（`reports/runtime/t005-mutants/t005-save-r5-new-mutants-9bd76287.log`）：6 个杀死，2 个存活。存活的是第 1 轮 R1-03 与第 2 轮 R2-03 的变异（`as_captured` 分两条语句查两个身份）：R5-01 的修复让存入按 IRI 的身份找到资源时锁住它再查一次，预览也改用自己的一条语句（`KNOWN`），两条语句之间提交的存入让第一次查到 IRI 的资源，再查一次就找到 `source_url` 的身份的，结果与一条语句相同，我当时判断这两个变异已是等价的，从第 6 轮的变异脚本里拿掉了。这个判断不对（第 7 轮 R7-01）：其间只提交 IRI 写法的存入时，第二条语句找得到它，锁住以后再查也找得到，捕获合并进它；一条语句两样都没找到，捕获另建文章。第 7 轮补了用例，把两个变异放回。

第 5 轮：高、中级 1 条，0 条误报；修复带进来的新问题：第 3 轮修复留下的时序 1 条（R5-01）。从第 4 轮的 2 条降到 1 条。

## 第 6 轮

审核 `31343175...9bd76287`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r6-review.json`（SHA-256 `1fdab5cb834a06a9297da41ebf0006a786008d1fa7f92c1868b1051d94c37156`）：要修改，0 高 3 中 0 低，一条跟进。3 条都核实成立。

- **R6-01（中）再查换成了别的资源，先找到的仍锁着，与批量的存入互等。** 核实：R5-01 的修复锁住按 IRI 的身份找到的文章 A 以后再查，找到了其间提交的 `source_url` 的身份的文章 B，A 的锁却一直留到提交，`_join` 再经 `_merge` 锁 B。同时存入两种写法的批量，按 `_make` 的资源 id 次序合并：B 的 id 在 A 之前时，批量先锁 B、再等 A，捕获拿着 A、等 B，互等，数据库中止其中一个。这是 R5-01 的修复带进来的。修改：锁 A 以前设保存点，再查找到的不是 A 时回滚到这个保存点（保存点以后取的行锁随之放开），再合并进 B；一次存入只拿着一个资源的锁。ADR-084 第 3 条写明。用例：中文路径的文章 A 的 id 是最大的 UUID（用 SQL 建这一行与它的别名，才能定下 id 的次序）；另一个事务锁着 A，捕获按 IRI 的身份找到 A、等它的行；其间浏览器的地址存成文章 B，再提交一次存入两种写法的批量，等到它也在等 A；放开 A：三次存入的首个任务都在第一次尝试成功（修复以前批量的首个任务因死锁被中止，`retry_wait`）。
- **R6-02（中）沿用用过的幂等键，带文件的 `web` 命令回 409 而不是 422。** 核实：形如捕获的请求，`_check` 不查命令（R2-02 起留到读了文件类型以后的 `_page`），`_page` 在 `create_once` 认领幂等键以后才跑；沿用一个受理过的键、加上 `web` 命令再提交，`create_once` 先因载荷不同回 `idempotency_conflict`。这样的请求不合 `IngestionRequest` 的 `allOf`，main 上在幂等层以前就 422。这是第 2 轮 R2-02 的修复留下的。修改：形如捕获、带按行拆链接的命令或选项的请求，在 `create_once` 以前先按 `_page` 的先后查（不是 HTML 的先数项、再查命令），这样的请求总是在这里 422；`_listed` 从 `_not_listed` 里拆出来。ADR-084 第 2 条写明。用例：页面与文本各一次，先用一个键受理，再用这个键加上 `web` 命令提交：422，`details` 恰是 `body.asset_ids`。
- **R6-03（中）R5-01 的用例查不出锁被去掉。** 核实：原来的用例在第一次 `as_captured` 返回以前就提交了 B、把 A 改成网址，去掉锁、只留再查一次也通过，护不住“锁住以后再查”。修改：用例改为另一个事务锁着 A，捕获等 A 的行期间存入 B，再在这个事务里把 A 改成网址、提交；锁以前就再查的找不到 B，捕获以 `duplicate` 结束。用例本来就通过（产品代码是对的），由这一轮的变异测试核对它护住了锁与再查的先后。

跟进一条：`_files` 在幂等层认领键以前读文件的行，同键同载荷的两个请求的时序问题，是前几轮已有的（幂等层 `create_once` 与 `_files` 的时序，记入遗留）。

修复以前的用例输出：`reports/runtime/t005-r1/save-review6-before-fix.out`（3 个失败：R6-01 批量的首个任务 `retry_wait`；R6-02 页面与文本两个都回了 409；R6-03 改过的用例通过）。

修复：`5da02135`（手写的产品代码 +21 −3）。ADR-084 的补充 `af4e41a8`（合同分支），合并下来是本片 `747f7e7f`、抽取片 `cd461a93`。

检查：修复以后跑 `tests/security/test_capture.py`、`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_cancel_retry_api.py`、`test_uploads_api.py`、`test_generated_content_api.py` 与 `tests/unit`（`reports/runtime/t005-r1/save-review6-after-fix.out`）：1873 个通过。ruff、格式、mypy 都通过；合同片的四档通过，`gen_docs.py --check` 一致。抽取片合并本片的修复以后（`cd461a93`）再跑 `tests/security/test_capture.py`、`test_ingestion_preview.py`、`test_ingestions_api.py`（`reports/runtime/t005-r1/extract-merged-save-r6.out`）：182 个通过。

变异测试只跑新加的与改了目标的 6 个（`reports/runtime/t005-mutants/t005-save-r6-new-mutants-747f7e7f.log`）：6 个都杀死，其中“锁以前就再查”与“不锁”两个由 R6-03 改过的用例杀死，“先找到的一直锁着”由 R6-01 的用例杀死。

第 6 轮：高、中级 3 条，0 条误报；修复带进来的新问题：第 5 轮修复带进来 1 条（R6-01），第 5 轮的用例 1 条（R6-03），第 2 轮修复留下的 1 条（R6-02）。从第 5 轮的 1 条升到 3 条，没有下降（第 4 轮以后的第一次；第 4 轮的不降之后第 5 轮降过）。

## 第 7 轮

审核 `af4e41a8...747f7e7f`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r7-review.json`（SHA-256 `b0de72b982210ce0dde6a2a165f7b044ac5873f120ccfcb52a36a102ce251d89`）：要修改，0 高 1 中 0 低，一条跟进。这 1 条核实成立。

- **R7-01（中）用例查不出两个身份分两条语句查。** 核实：R1-03 的用例在捕获的第一条语句以后同时提交两种写法的存入；R5-01 的再查让分两条语句查的实现也合并进浏览器的地址的文章，用例照样通过。我在第 5 轮的记录里据此把两个变异判为等价、从第 6 轮的变异脚本里拿掉，这是错的：其间只提交 IRI 写法（中文路径）的存入时，一条语句两样都没找到，捕获以浏览器的地址另建文章；分两条语句，第二条找到中文路径的文章，锁住以后再查仍只有它，捕获合并进它，资源数与抽取任务的归属都不同。ADR-084 第 3 条的“一条语句一起查”仍要用例护住。产品代码没有问题，是用例的空白，由第 5 轮修复使原来的用例变弱、加上我对变异的误判一起留下。修改：用例加一支，其间只存入中文路径：捕获是自己的文章，抽取任务属于它、不是合并的，与中文路径的文章不同；两个变异放回变异脚本（`mutants-t005-save-r7.py`）。

跟进一条：同前几轮（幂等层 `create_once` 与 `_files` 的时序，记入遗留）。

修复以前：新的一支在现在的代码上通过（产品代码对；`reports/runtime/t005-r1/save-review7-before-fix.out`，2 个通过），两个放回的变异由它杀死（`reports/runtime/t005-mutants/t005-save-r7-restored-mutants-2ff80a07.log`，脚本 `mutants-t005-save-r7.py`：2 个都杀死，都死在中文路径那一支）。

修复：`176734c2`（只有用例，+18 −9）。ADR-084 第 3 条的验收补一句，在合同片 `86dacf96`（与抽取片第 6 轮的一起），合并下来是本片 `2ff80a07`、抽取片 `12b2489f`。

检查：修复以后跑本片的各套用例与 `tests/unit`（`reports/runtime/t005-r1/save-review7-after-fix.out`）：1874 个通过。ruff、格式都通过（只改了用例）。合并进抽取片以后再跑 `tests/security/test_capture.py`（`reports/runtime/t005-r1/extract-merged-save-r7.out`）：70 个通过。

第 7 轮：高、中级 1 条，0 条误报；修复带进来的新问题：第 5 轮修复使原来的用例变弱、加上第 5 轮的变异误判，1 条（R7-01）。从第 6 轮的 3 条降到 1 条。

## 第 8 轮（上限）

审核 `86dacf96...2ff80a07`（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-r8-review.json`（SHA-256 `df06f5677bfe9ed82e54a10882c31608c4cd04ede8fcd3ed8551139ea6639dd9`）：要修改，0 高 1 中 0 低，一条跟进。这 1 条核实成立。

- **R8-01（中）R7-01 的用例按实际的回执挑预期。** 核实：第 7 轮改写的用例用 `AS_SENT in made` 决定走哪一支：存入两种写法时，并发的存入若漏掉浏览器的地址，用例转进只有中文路径的一支，把捕获另建文章当成对的；只存入中文路径时，它的项若失败（`resource_id` 为空），捕获另建文章照样通过，而第二条语句此时什么都看不到，用例护不住“一条语句一起查”。`worker.cycle()` 返回真只说明领到过任务。是第 7 轮修复（R7-01 的用例）带进来的。产品代码没有问题。修改：预期按参数（存入的写法）定：先断言并发存入的项逐个是存入的链接、都是 `article`、资源 id 不空且互不相同，再按存入了两种还是一种写法断言合并进浏览器的地址的文章，或者自己一篇、抽取任务不是合并的。

跟进一条：同前几轮（幂等层 `create_once` 与 `_files` 的时序，记入遗留）。

修复以前：改过的用例在现在的代码上通过（产品代码对；`reports/runtime/t005-r1/save-review8-before-fix.out`，2 个通过）。

修复：`d388b581`（只有用例，+6 −2）。ADR-084 不用改（第 7 轮的验收已写明这两支）。

检查：修复以后跑本片的各套用例与 `tests/unit`（`reports/runtime/t005-r1/save-review8-after-fix.out`）：1874 个通过。ruff、格式都通过（只改了用例）。改过的用例对放回的两个变异（`reports/runtime/t005-mutants/t005-save-r8-mutants-4d14d9f2.log`）：2 个都杀死。合并进抽取片以后再跑 `tests/security/test_capture.py`（`reports/runtime/t005-r1/extract-merged-save-r8.out`）：70 个通过。

第 8 轮：高、中级 1 条，0 条误报；修复带进来的新问题：第 7 轮的用例 1 条（R8-01）。与第 7 轮的 1 条相同，没有下降。第 8 轮是上限，停审；对第 8 轮的修复差异做一次收口复核。

## 收口复核（第 8 轮以后）

第 8 轮到了上限，停审，只对第 8 轮以后的修复差异（`2ff80a07..d388b581`，只有用例）做一次收口复核（xhigh，gpt-6.2-astra）。`reports/runtime/t005-review/save-closing-review.json`（SHA-256 `7ee0c85139dd7e08fc20c32551e77ca728d2ebacdf94df199bc0926ec5813c97`）：通过，0 高 0 中 0 低，没有跟进。

本片的代码审核结束：8 轮加一次收口复核。各轮高、中级意见 5、3、1、2、1、3、1、1 条，共 17 条，0 条误报；其中是前几轮的修复（含它们的用例）带进来或留下的 10 条（第 2 轮起：1、1、2、1、3、1、1，见各轮的“修复带进来的新问题”；第 7 轮那条还连着我在第 5 轮把两个变异误判为等价）。跟进一条贯穿各轮：幂等层 `create_once` 与 `_files` 的时序，记入遗留。

## 审完以后的检查

脚本 `reports/runtime/t005-r8/checks/checks.sh`（SHA-256 `0e32dee513d41e59f0adb7a58e29f8d0a342b5d64195cf26f5f1f71b7de05970`），原始输出在同目录，三片一片一片跑，没有别的测试同时跑：
- 合同片 `51e72416`，工作区干净（`summary-contract.txt`，SHA-256 `c17ae82c4e51b796f6e7a6656f4332d4e949f32654bb848dc1e330e3177c1fc1`）：`verify.py` 的 manifest、docs、reference、design、db 五档 PASS，`gen_docs.py --check` 一致；pytest 473 个通过（`contract.pytest.out`，SHA-256 `87b72aeafac853b0228b63c9df0afed963bd1326a2d549878b248c3d0ae21247`），`test_storage.py` 39 个通过；ruff、ruff format、mypy 通过。
- 本片 `2ee2207d`（合并了合同片的最后一次补充），工作区干净（`summary-save.txt`，SHA-256 `2c080d5a5c362aa341903cd8c4c487d6321f085477ccab2d86b32834d9583777`）：manifest PASS；pytest 566 个通过（`save.pytest.out`，SHA-256 `c2c9caa733a93b8c5c631ae3ccf60ba75d5178ea5c994f133f07ebdcaeb06856`）；ruff、ruff format、mypy 通过。
- 抽取片 `984c7f4a` 的整套检查见 `review-extract.md`。

## 整批变异测试

审完以后在本片最后的代码提交 `2ee2207d` 上跑整批（脚本 `reports/runtime/t005-mutants/mutants-t005-save-r7.py`，SHA-256 `ff31e7b53d50a7e242ac8b2823ad3ba7163647f4b9d68ea40696861f3e46e025`，各轮的变异体都在里面，含第 1、2 轮没单独跑的）：55 个杀死 53 个（`reports/runtime/t005-mutants/t005-save-full-mutants-2ee2207d.log`，SHA-256 `45dee9271107a862d4a87c634b1a950fe4d7b41a4fe768f0514df2792ab94c80`）。存活的两个都是等价的：
- “R3-01 不间断空格照留转义”（`UCSCHAR` 从 `0xA1` 起）：`links.py` 还原转义时先看 `str.isspace`，U+00A0 是空白，在看范围以前就照留了（存入片审核 R1-01 的规则），范围的起点只影响它一个字符。第 3、4、5 轮的批次里它也存活，当时没有记下原因，这里补上。
- “捕获的上传收任何类型”：合同片审核第 1 轮核实过的等价变异体（上传处与存储处的类型核对各自都够，两处一起去掉就被杀死，见 `review-contract.md` 第 2 轮）。
