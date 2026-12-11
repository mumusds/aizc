# T033 合同片审核记录：ADR-083（上传文档，转成清洁正文，存为笔记）

本片是合同，由人合并。它叠在 T003 的 `agent/T003-e2e`（`9e8b183`）上，审核范围是相对它的差异。审核合同：ADR-083 全文（决定第 1–6 条、代价、验收、影响的文件），以及它引用的 ADR-037、ADR-040、ADR-044、ADR-048、ADR-051、ADR-054、ADR-055、ADR-056、ADR-062、ADR-064、ADR-082，docs/07 的 `uploadAsset`、`createIngestion`、`previewIngestion`、`getResource`、`getAsset`，`goal.md` 与 `contracts/decisions.json`。

本片的改动：
- ADR-083（`docs/26_ADR.md`）：上传、存入文件、转换任务、原件下载、命令栏存文件、14 个文案键；实现各片做出来以后按实现写定的全文（`74f6856`），合在本分支上，ADR 一次完整进入 main。
- `contracts/openapi.yaml` 与生成的 `contracts/openapi.json`：`Resource.original_asset_id`；`uploadAsset` 的 `purpose` 说明，请求与 `Asset` 的 `purpose` 只能是 `upload`；`IngestionRequest` 带文件时的条件；`IngestionPreviewItem` 与它的 `status` 对文件项的说明。
- `contracts/examples.json`（预览的文件示例，带文件的链接清单的反例与带文件的正例）、`contracts/i18n/zh-CN.json` 与 `en.json`（14 个键）；依赖 `python-multipart`、`mammoth`、`pypdf`；docs/29、`MANIFEST.json`。
- 第 1 片（合同第 2 轮 R2-01 以后并进本片）：`getResource` 返回 `original_asset_id`（`backend/app/api/resource.py`）与 `tests/security/test_resource_api.py` 的用例。
- 不新增表、列、命令、枚举值、令牌权限。

实现在后面的片里，叠在本分支上：`agent/T033-parse`、`-route`、`-save-files`、`-convert`、`-convert-docs`、`-upload`、`-file-receipts`、`-e2e`；分支表与各片的检查在这些分支的 `reports/evidence/T033/README.md`。

## 第 1 轮

审核 `9e8b183...4d9b2be`（xhigh）。`reports/runtime/t033-review/contract-r1-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `b54d606399a25af0ac51af7e4e9b569708b74a0b0bae988eddd2e2cc42cb7576`）：要修改，7 高 5 中 0 低。12 条都核实成立。规则的改写都在 ADR-083 与 OpenAPI 上（`354ffb2`）；实现的修改落在各条所在的片上：

- **R1-01（高）撤销首次存入会取消别的来源仍需要的转换。** A 存入文件、排上转换任务；转换以前 B 存入同样的字节，合并进同一份文档、不排任务；撤销 A 时 ADR-040 保留有 B 来源的文档，却取消了唯一的转换任务，文档一直没有正文。改写第 2、3 条：文件合并进还没有内容版本的文档时，这一项也排一个转换任务（项照旧 `duplicate`，任务结束时不改它）。实现：第 3 片 `b525d12`（`pipeline._join` 的 `BODILESS`），第 4a 片 `31e4b11`、`f5d7ff5` 的用例：先合并、再撤销 A，A 已撤销、文档转出来、只有一个版本，B 的项仍是 `duplicate`；文档已有版本时不再排；B 的任务因原件不在而失败也不改 B 的项。
- **R1-02（高）DOCX 的条目上限依赖文件自报的计数。** 改写第 1 条：中央目录按结尾记录写的位置与长度逐条读，每条只读头与名字；条数多于 10,000 不读；读到的与结尾记录不一致、读到第 10,001 条、超出文件就停。实现：第 2a 片 `ac2bb4c`、`d121e3a`、`7c7a278`（不再用 `zipfile` 列目录）。
- **R1-03（高）原件已不可用时回执仍说“已保留原文件”。** 改写第 3 条：文件被隔离、删除或字节与哈希不符，转换任务按 `original_unavailable`、`original_corrupt` 失败到底，这一项 `failed`（`ITEM_FAILED`）；管理员重试转出来以后回到 `succeeded`、带这次的警告，存入的状态随之。实现：第 4a 片 `31e4b11`（`FAIL_FILE`、`RECOVERED`，`REOPEN_SAVE` 也从 `failed` 重开）、`f5d7ff5`。
- **R1-04（高）链接与文件分开计数，混合请求可超过 200 项。** 改写第 2 条：项数（文字里的链接数加文件数）至多 200，与链接数的检查在同一处、在文件的其他检查以前，422 写明 `batch_max_items` 与写了的字段。实现：第 3 片 `b525d12`。
- **R1-05（高）文件的合并漏了更严的 AI 策略。** 改写第 2 条：文件合并照链接的合并规则，策略只会更严（`pipeline.merged_policy`）。实现本来就经 `_merge`；第 3 片 `b525d12` 补了三个方向的用例。
- **R1-06（高）每页 20 个字的门槛会把文本型 PDF 当成扫描件。** 改写第 3 条：只有全部页面都没有非空白字符才是 `PDF_NO_TEXT`；取得出字就转成正文。实现：第 4b 片 `f9e6a52`。
- **R1-07（高）把附件存成笔记改变了链接清单命令的语义。** 改写第 2 条：`link_extract` 不是 `none` 时带文件的 422（`body.asset_ids`），按行拆链接是 T049 的。实现：第 3 片 `b525d12`、`91cf5fe`（用 `contracts/examples.json` 的 `command_open_source_with_link_file`；只有文字的链接清单照收）。
- **R1-08（中）后一次暂存能改掉前一次上传的类型与文件名。** 改写第 1 条：已有 `staged` 或 `available` 的行保留第一次的文件名与类型，只有 `deleted` 的按这次的改写。实现：第 2a 片 `ac2bb4c`（`storage.stage`），第 2b 片 `9846f7d` 的用例。
- **R1-09（中）容器签名不足以说明是 Word 文档。** 改写第 1 条：DOCX 要 `[Content_Types].xml` 写明 `/word/document.xml` 是 Word 的主文档（只解压这一个条目，至多 1 MiB）；DOC 要复合文档的目录里有 `WordDocument` 流（文件头、DIFAT、FAT、目录链按格式读，有界）；旧版 Excel、PowerPoint、`.docm` 等 415。实现：第 2a 片，第 2b 片 `9846f7d` 的用例。
- **R1-10（中）已有文件的预览状态与 OpenAPI 的说明相反。** `IngestionPreviewItem` 与它的 `status` 的说明按文件项改写（两份 OpenAPI），`contracts/examples.json` 加新文件与已有文件的预览示例（`354ffb2`）。
- **R1-11（中）`purpose` 的支持范围没有写进机器合同。** `uploadAsset` 的 `purpose` 说明写明只收 `upload`，`capture`、`generated` 422（`body.purpose`）（`354ffb2`）。
- **R1-12（中）“没有写任何临时文件”的验收与对象存储的原子写入冲突。** 验收改为“解析请求体时不写临时文件（对象存储按 ADR-048 写入时的临时文件写完就改名，不算）”（`354ffb2`）；第 2b 片的用例改名为 `test_the_body_is_parsed_with_no_temporary_file`（`9846f7d`）。

后续（审核的 follow_ups）：没有被存入引用的上传 24 小时回收与工作区的存储配额，包括同一 artifact 被重新暂存或在回收期间被引用的情形，归 T031、T057。

各片修改以后的检查与变异测试见实现分支上 `reports/evidence/T033/README.md` 的“合同审核第 1 轮以后的修改”各节：第 2 片 30/30、第 3 片 7/7、第 4a 片 7/7、第 4b 片 5/5。

第 1 轮：高、中级 12 条，误报 0。

## 第 2 轮

审核 `9e8b183...b721280`（xhigh，重点是第 1 轮以后的修复提交 `4d9b2be..b721280`）。`reports/runtime/t033-review/contract-r2-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `00db4afcd518af58cfae80774607cc040b4f677e6c75acd59b544887f467effa`）：要修改，6 高 3 中 0 低。9 条都核实成立。规则的改写在 ADR-083（`a760b0e`、`d1dfa30`），实现的修改落在各条所在的片上：

- **R2-01（高）新增的必填字段使现有资源的响应不符合合同。** 合同片把 `Resource.original_asset_id` 列为必填，而填它的代码在第 1 片；合同单独合进 main 时 `getResource` 的响应缺这个字段。第 1 片（`getResource` 返回 `original_asset_id`）并进合同片（`2779e26`，带 `test_resource_api` 的用例），合同与填它的代码一起进 main；原来的 `agent/T033-original` 不再单独合并。
- **R2-02（高）命令栏的链接清单请求能绕过新增的检查。** 第 1 轮只按 `options.link_extract` 拒绝，`/开源`、`/网页` 这两个按命令拆链接的请求不带它。改写第 2 条：`command` 是 `contracts/commands.json` 里拆链接的命令时带文件也 422（`body.asset_ids`）。实现：第 3 片 `7671d50`（`ingestions.LINK_LISTS`，两个命令各一个用例）。
- **R2-03（高）原件在转换期间被隔离，正文仍可能成为当前版本。** 改写第 3 条：写回时先锁存入、再以 `FOR SHARE` 读文件的行（与第一次存入的锁序一致：文件再文档），文件已不是 `available` 或字节已变就不写版本、不排结构任务，这一项按原件不可用失败；只保留不读（旧版 Word、加密或不支持的 PDF）的写回也照此检查。实现：第 4a 片 `d675db1`（`converting.held`），第 4b 片 `a5faf24`（不支持的 PDF）。
- **R2-04（高）合并项会丢掉唯一那次转换的降级或失败结果。** 第 1 轮让合并进没有正文的文档的项排自己的转换任务，但项一直是 `duplicate`、不看任务的结果。改写第 2、3 条：这样的项先是 `processing`，任务带 `merged` 标记，结束时与新文档的项一样带警告或失败，只是成功时记 `duplicate`。实现：第 3 片 `7671d50`（`pipeline.MERGED`），第 4a 片 `d675db1`（`end_file`、`RECOVERED`、`_convert_failed` 按标记），第 4b 片 `a5faf24`。
- **R2-05（高）部分成功以后放回草稿会重发成功的项，或漏掉失败的文件。** 改写第 5 条：做出或合并了一部分、又有失败的存入，放回失败的链接与失败的文件项各自的文件；做出、合并或上传时被拒的不放回。实现：第 5a 片 `f5350e3`（草稿记下每个文件项来自哪个文件，`backText`、`backFiles` 按项取）。
- **R2-06（高）单个超限的文件会挡住同批合法文件的保存。** 改写第 5 条：命令栏只在文件数超过 20、合计（不算单个超过 25 MiB 的）超过 100 MiB 时整批不发；单个超过 25 MiB 的不上传，在预览里作为那个文件的“不支持”（`batch.unsupported.size`），其余照常上传、存入。文案键 `command.upload.too_big` 随之去掉，文案键由 15 个变 14 个（`d1dfa30`）。实现：第 5a 片 `f5350e3`。
- **R2-07（中）管理员取消转换任务以后回执没有结束规则。** 改写第 3 条：回执按转换任务的状态显示这一项，与抓取、抽取一样（ADR-058），取消就显示已取消；运行中被取消的任务租约已失，晚到的写回什么也不写。实现：第 4a 片 `d675db1`（`getIngestion` 读 `convert:<项>:<sha256>` 的任务）。
- **R2-08（中）复用已有的 WARC 能返回无法用于存入的上传 ID。** 同样的字节已作为别的类型存过（抓取保存的 WARC）时，上传 415，库里的行不变。实现：第 2b 片 `aaafdda`。
- **R2-09（中）DOCX 的验收漏掉 J05 要求保真的代码与表格。** 改写第 3 条与验收：代码样式（按名字或常用的样式 ID）的段落、全部文字是等宽字体的段落成为代码块，行、空行、空格与制表符照原样；表格的合并单元格成为 `colspan`、`rowspan`；代价里写明认不出的写法。实现：第 4b 片 `a5faf24`、`9393c50`。

后续（审核的 follow_ups）：24 小时暂存回收与工作区配额已归 T031、T057；同一 artifact 被重新上传或被存入引用时与回收任务的竞争，随它们一起覆盖。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 2 轮以后的修改”各节：第 2b 片 1/1、第 3 片 3/3、第 4a 片 10/10、第 4b 片 9/9（第一次活下来 1 个，补了用例）、第 5a 片 10/10。端到端片合并了这些修改以后（`0d6eb4e`），`tests/e2e/uploads.spec.ts` 在三个浏览器里通过（`reports/runtime/t033-mutants/t033e2e-r2-0d6eb4e.out`）。合并以前，`1890f19`（第 1 轮修改以后的端到端片）上的既有门禁 G0–G4、G6 全部通过（`reports/runtime/t033-gates-1890f19/20261210T143634-gates/gates.json`，SHA-256 `9c6a30e276ae78e1f39fdb0b7f71bd2bd679b976a3f7505c6c5a20cbde551242`）。

第 2 轮：高、中级 9 条，误报 0。

## 第 3 轮

审核 `9e8b183...4d595a1`（xhigh，重点是第 2 轮以后的修复提交 `b721280..4d595a1`）。`reports/runtime/t033-review/contract-r3-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `5f7e10c0fa85f9db7f9e4ee49094280fb47259c5ec7e7cb1d98955f47ebd20a3`）：要修改，4 高 3 中 0 低。7 条都核实成立。规则的改写在 ADR-083（`335933a`），实现的修改落在各条所在的片上：

- **R3-01（高）转换写回与重复存入按相反的顺序加锁。** 第 3 条写的写回锁序（先锁文档，再以 `FOR SHARE` 读文件）与第一次存入的（先文件、再文档）相反，照它实现，同一个文件的写回与另一次存入会死锁；第 2 轮记录写的“文件再文档”才是代码的顺序。改写第 3 条：写回先锁存入，再以 `FOR SHARE` 读文件，最后锁文档。代码本来就是这个顺序；第 4a 片加了真实 PostgreSQL 的并发用例（写回停在文档上、另一次存入停在文件上，放开以后两个都提交，只有一个版本），写回改成先锁文档时用例因死锁失败。
- **R3-02（高）DOCX 代码经网页的清洗以后不能逐字符保真。** 代码块的 `raw_code` 在整个产品里只用一种规则（T046 对网页代码块的），Word 的代码不另开一种：改写第 3 条，不间断空格（U+00A0）当作空格，开头的空行与结尾的空白去掉，行首与行中的空格、制表符和中间的空行照旧，代价里写明这几处不保真。代码本来就这样做（`code.text`）；第 4b 片加了从真实 DOCX 转出的用例。
- **R3-03（高）网页的排版判断会把 Word 的数据表拆成段落。** 改写第 3 条：ADR-057 第 2 条按单元格字数（超过 1000 个字符）认排版表格的那一条对 Word 的表格不用；只有一格的、单元格里有表格或标题的照旧当容器。实现：第 4b 片（`extract.extract` 的 `long_cells`，`convert.docx_file` 传 `False`）。
- **R3-04（高）只差审计字段 `command` 就改变存入结果。** 保留按 `command` 拒绝的决定（命令栏发 `/开源`、`/网页` 不带 `link_extract`，R2-02），改写第 2 条、两份 OpenAPI 里 `command` 的说明与 docs/07 第 9.3 节：`command` 不只用于审计与统计，只差 `command` 的两个请求，带这两个命令之一与文件的 422，不带的照常存入。第 3 片的用例加了这个对照。
- **R3-05（中）对象存储一直读不了时，回执仍说原件已保留。** 改写第 3 条：`storage_unavailable` 重试用完，这一项 `failed`（`ITEM_FAILED`）；存储恢复以后管理员重试转出来，回到 `succeeded`。实现：第 4a 片（`pipeline.ORIGINAL_LOST`）。
- **R3-06（中）文本的兜底会把 SVG 图片存成笔记。** 改写第 1 条：文本开头 1024 字节是一张 SVG 图片的（可以先有 XML 声明、注释与 `<!doctype svg…>`），415（图片归 T048），不论文件名。实现：第 2a 片（`uploads.sniff`）；第 2b 片的接口用例（`.svg`、`.txt`、`.md`）。网页端对 415 的文件照旧在预览里标“不支持”，与 PNG 走同一条路。
- **R3-07（中）原件的新用例没有下载返回的 ID。** 合同片 `tests/security/test_resource_api.py` 的用例改为写入与接口用同一个临时对象目录，取 `getResource` 返回的 `original_asset_id`，用同一个会话 `getAsset`：200，字节与写入的相同；隔离、删除以后仍是空值（`335933a`）。

后续（审核的 follow_ups）：docs/07 第 3 节把上传的回复写成 `asset_id`，机器合同 `Asset` 的字段是 `id`；在这一轮的记录提交里改正为 `Asset`（`id`、`size_bytes`、`media_type`、`purpose`）。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 3 轮以后的修改”各节：第 2 片 5/5（2a 4 个、2b 1 个）、第 3 片 2/2、第 4a 片 2/2、第 4b 片 6/6。第 5a、5b 片与端到端片没有修改，只合并了下面各片。端到端片合并以后（`f311c1a`，工作区干净）：`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1566 个、`tests/security` 2457 个、`tests/integration` 393 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。日志在 `reports/runtime/t033-review/regress-r3-f311c1a/`，SHA-256：`summary.txt` `173a44fe919db1579f35b0588f38060ffda18057fc40706fb5b81cd5901bb82c`、`e2e.out` `c68a28bd406bfacbf05caff7c0f6d4e2f976d330efd610c114da132ebfa45487`、`unit-contract.out` `ea1bbe35f27ce4aaba7d65c7f9831a464e41ce1a4f79e0da96a0d44890e3f9ec`、`security.out` `1c39374720bf6788b994990843d27eced9df4d2a369fed67ae65fffc0af17d89`、`integration.out` `58bf31c3e311b9cabd3f638f24978e4188112d8e7b097dd1169ffad4bbae7d5f`。

第 3 轮：高、中级 7 条，误报 0。

## 第 4 轮

审核 `9e8b183...429191d`（xhigh，重点是第 3 轮以后的修复提交 `4d595a1..429191d`）。`reports/runtime/t033-review/contract-r4-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `312d614df975dc1bc703696e29a6032a588635d7589db95bfcd57077c5ee3994`）：要修改，2 高 4 中 0 低。6 条都核实成立。规则的改写在 ADR-083 与 OpenAPI（`bf41d1c`），实现的修改落在各条所在的片上：

- **R4-01（高）单元格用了标题样式，整张 Word 数据表就拆成段落。** 第 3 轮只把按单元格字数认排版表格的那一条对 Word 停用，单元格里有标题的那一条还在，表头用了标题样式的数据表照样拆成段落，各列的值对不上表头。改写第 3 条：ADR-057 第 2 条按单元格内容认排版表格的两条（超过 1000 个字符、单元格里有标题）对 Word 的表格都不用，标题的文字就是单元格的文字；只有一格的、单元格里套着表格的照旧按容器读（表格块的单元格只有文字，放不下里面的表格）。实现：第 4b 片（`by_content`）；用例是表头用标题样式又有合并单元格的表格。
- **R4-02（高）同样字节的两个附件只剩一项结果。** 同样的字节上传回同一个 id，原来第 2 条把写两次当 422、网页端去掉重复，第二个附件在预览与回执里都没有自己的一项。改写第 2 条：同一个文件写了几次就是几项，次序照 `asset_ids`，后面的项与文字里重复的链接一样，预览里 `repeated`，存入时合并进前一项的文档，只建一份文档；合计的字节只算一次。实现：第 3 片（`_files`、预览）、第 4a 片（只有一个版本，后一项 `duplicate`）、第 5a 片（每个附件一项，失败的各自放回）。
- **R4-03（中）取消一个转换任务的验收与存入的汇总规则相反。** 验收写的是项与存入都 `cancelled`，第 3 条与代码是 ADR-058 按各项汇总。改写验收：回执里这一项 `cancelled`，存入按各项汇总（只有这一项时 `partial`；同批还有项在处理时 `processing`，都结束以后 `partial`）。代码本来就这样（`pipeline.state_of`）；第 4a 片加了同批两项的用例。撤销整次存入（`cancelIngestion`）的预期在 ADR-040，这一轮没有改。
- **R4-04（中）存入收的类型写成五种，漏了旧版 DOC。** 改写第 2 条：类型是第 1 条收下的六种之一（五种转换，旧版 DOC 只保留原件）。代码本来就收六种（`uploads.TYPES`）；第 3 片加了旧版 DOC 预览与存入的用例，第 4a 片的用例加上下载原件、核对字节。
- **R4-05（中）链接清单带文件的请求在 OpenAPI 里仍然合格。** `IngestionRequest` 加了条件：`asset_ids` 不为空时，`options.link_extract` 只能是 `none`，`command` 不能是 `open_source`、`web`；`link_extract` 的说明写明文本附件按行拆链接是 T049 的；`contracts/examples.json` 的 `command_open_source_with_link_file` 改为不合格的例子，另加只有文字的链接清单 `command_open_source_link_list_in_text` 作合格的例子；docs/07 照此加了说明。接口的检查本来就照 ADR-083 第 2 条做（第 3 片 R2-02、R3-04 的用例）。
- **R4-06（中）根元素在开头 1024 字节以后的 SVG 仍当文本收下。** 改写第 1 条：去掉 BOM 以后跳过 XML 的序言（空白、XML 声明、注释、处理指令与 `<!doctype …>` 连同内部子集），第一个元素是 `svg`（可以带命名空间前缀，不分大小写）的是 SVG，序言多长都往后读，不限于开头 1024 字节，从头到尾只读一遍，不解析实体。实现：第 2a 片（`uploads._svg`）；第 2b 片的接口用例（根元素前有长注释的 SVG 也是 415，什么都不存）。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 4 轮以后的修改”各节：第 2 片 9/9（2a 8 个、2b 1 个）、第 3 片 4/4、第 4a 片 1/1、第 4b 片 5/5、第 5a 片 1/1。第 5b 片与端到端片没有修改，只合并了下面各片。端到端片合并以后（`6544fb6`，工作区干净）：`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1607 个、`tests/security` 2463 个、`tests/integration` 393 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。日志在 `reports/runtime/t033-review/regress-r4-6544fb6/`，SHA-256：`summary.txt` `173a44fe919db1579f35b0588f38060ffda18057fc40706fb5b81cd5901bb82c`、`e2e.out` `482a500ac737f2cfe408046e19dac9e9e64dd8ccd9a000a2bf462ff34deadca7`、`unit-contract.out` `2188464c4348c918a346616c746fa1b855231373743a0857ab9ffef3e152e5d5`、`security.out` `7db9f56684b769bbbd5a7c42b33f1a9d320a638d360077a1be5fdaa7c1441dda`、`integration.out` `77e61c138db06ebab5564c36a6a26385d2efdcea9d084220e957049a812886e4`。

第 4 轮：高、中级 6 条，误报 0。

## 第 5 轮

审核 `9e8b183...03c8e48`（xhigh，重点是第 4 轮以后的修复提交 `429191d..03c8e48`）。`reports/runtime/t033-review/contract-r5-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `aaf20857e001bbe90b6c4d06b488507ce389728ef61ff89766544feda9e1d956`）：要修改，2 高 4 中 0 低。6 条都核实成立。规则的改写在 ADR-083、OpenAPI 与样例（`0ad981e`、`97bb9c7`），实现的修改落在各条所在的片上：

- **R5-01（高）转换合同没有写抽取层怎么独立保存。** D10 与 docs/10 第 1 节要原件、抽取结果、清洁正文、AI 派生四层各自保存，ADR-083 只写了原件与版本。不另建表（不新增表、列）：照网页的抽取（ADR-056、ADR-062）写明四层各在哪里，第 3 条加一段：原件是文件（不变，读时按哈希核对，可以下载）；抽取结果是转换建的版本（作者 `parser`，流水线 `rules/1`，来源 artifact 是文件，块按原文件的次序、各带它在原文件里的位置），连同清洗记录（ADR-056 第 4 条：删了的元素按规则、位置与字符数记下，不存文字，被删的内容按位置回到原件就能看到）；清洁正文是文档的当前版本，结构任务的结果另存为新版本、成为当前版本，转换建的版本照旧留着；AI 派生的各存各的。清洗以前的块不另存，写进代价（DOCX 的位置是 Mammoth 转出的 HTML 里的路径）。代码本来就这样；第 4a 片加了验收的用例：带导航的 HTML 文件，版本的清洗记录有 `tag:nav`、位置与字符数、没有导航的文字，下载的原件与上传的字节相同。docs/10 第 1 节把抽取结果写成“解析器抽取的有序原始块”，ADR-056 让清洗在解析器里做、清洗记录不存被删的文字：两者的读法不同，这里按 ADR-056（已接受）与 D10 的“分离”写定，在本轮报告里指出，由人在检查点确认。
- **R5-02（高）原件在写回以前丢了，任务成功、项失败，管理员没法重试。** 写回发现文件被隔离、删除或换了哈希时，原来是任务 `succeeded`、项 `failed`，`admin_job_action('retry')` 只收失败的任务。改写第 3 条：写回写下的都撤回，任务照读文件时的同一情形失败到底（`original_unavailable`、`original_corrupt`），同一个事务里项 `failed`；原件恢复以后管理员重试，转出来的照旧回到 `succeeded`。实现：第 4a 片（`jobs.Refused`：写回抛出它，事务回滚，`worker` 改记 `jobs.fail(retryable=False)`，类型的 `when_failed` 在同一个事务里让项失败；`converting.held` 按情形抛出）。用例：隔离与换哈希两种，任务 `failed` 带对应的错误码，放回以后管理员重试，文档 `ready`、项 `succeeded`、存入 `completed`；旧版 DOC 的写回以前被隔离的任务同样失败；`tests/integration/test_worker.py` 加了通用的用例（写回先写一行再抛出，行不在，任务 `failed`）。
- **R5-03（中）命令栏与服务器算合计的方法不同。** 服务器对 `asset_ids` 的合计同一个文件只算一次（第 2 条），命令栏却把每个附件的大小相加，五个同样字节的 25 MiB 附件在命令栏被拒。改写第 5 条：命令栏同样的内容只算一次；简单相加不超过 100 MiB 时不细算，超过时才用 WebCrypto 算大小相同的附件的 SHA-256。实现：第 5a 片（`overFiles` 改为异步，逐个读、逐个算；检查挪到上传开始时，输入或附件变了就作罢）。用例：五个同样内容的 25 MiB 附件照常上传、存成五项；五个不同的超过；两个只差最后一个字节的文件是两份内容。
- **R5-04（中）以注释开头的整页 HTML 叫 `.txt` 就成了纯文本。** 改写第 1 条：去掉 BOM 以后跳过开头的空白、注释与处理指令（多长都往后读，从头到尾只读一遍），以 `<!doctype html` 或 `<html` 开头的是 `text/html`，不论文件名；没有结束的注释照文件名。实现：第 2a 片（`uploads._markup`：HTML 与 SVG 共用一次读序言）；第 2b 片的接口用例（注释超过 1024 字节的也是 `text/html`）；第 4a 片的转换用例（转出来是 HTML 的正文块）。
- **R5-05（中）上传请求的枚举仍列着两个必定被拒的用途。** OpenAPI 里 `uploadAsset` 请求的 `purpose` 与回答的 `Asset.purpose` 都只能是 `upload`（`Asset` 只由 `uploadAsset` 回），别的用途做出来时由它的任务改合同加回去；第 1 条写明。先写成只有一项的 `enum`（`0ad981e`），回归里 `tests/contract` 按写法比对接口的模型（`Literal["upload"]` 生成 `const`）失败，改成本合同对单值字段的写法 `const: upload`（`97bb9c7`，与 `IngestionReceipt.status` 相同）。实现：第 2b 片（`schemas.Asset.purpose` 同样只有 `upload`；用例核对请求的 schema 不收 `capture`、`generated`、别的值，三者上传都是 422 `body.purpose`）。
- **R5-06（中）链接清单的反例检不出任一条件失效。** `contracts/examples.json` 加了只违反一个条件的四个反例（都带文件：只带 `command` 为 `open_source`、只带 `web`、只有 `link_extract` 为 `github`、只有为 `any`）与一个带文件、`link_extract` 照默认的正例 `files_saved_as_notes`。在内存里分别去掉命令的限制、`link_extract` 的限制、各去掉一个值、或把条件改成拒绝一切带文件的请求，七种改法都有例子的判定变（`validation/test_contracts.py` 的样例检查随之失败）。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 5 轮以后的修改”各节：第 2 片 8/8（2a 5 个、2b 3 个），改成 `const` 以后 2b 重跑 4/4（“第 2 片，补”）；第 4a 片 8/8（转换 6 个、工作进程 2 个）；第 5a 片 6/6。变异脚本第一次跑时，一个与原文等长的变异体留下的字节码让下一组的未变异运行失败；脚本改为不写字节码、每次改写与复原以后删掉缓存，五组都重跑了（见“第 2 片”一节）。第 3 片、第 4b 片、第 5b 片与端到端片没有修改，只合并了下面各片。端到端片第一次合并以后（`6e8f09d`）的回归：`tests/e2e/uploads.spec.ts`、`tests/security` 2469 个、`tests/integration` 394 个通过，`tests/unit` 与 `tests/contract` 1623 个通过、1 个失败（上面 R5-05 的 `const`；日志在 `reports/runtime/t033-review/regress-r5-6e8f09d/`）。改了以后再合并（`d3dc0d4`，工作区干净）：`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1624 个、`tests/security` 2469 个、`tests/integration` 394 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。日志在 `reports/runtime/t033-review/regress-r5-d3dc0d4/`，SHA-256：`summary.txt` `173a44fe919db1579f35b0588f38060ffda18057fc40706fb5b81cd5901bb82c`、`e2e.out` `7b5f33c377f484910a058c8a3c3eea16145070420004dceb92d4678faef166a4`、`unit-contract.out` `464f3e7b193d7114e1761891a0596e58c0ed7b536e83376aafd41d776fbf6e75`、`security.out` `b0fccb651507ae95d2a08e0fc65e3459341f170e86064806a97d8140d4b90113`、`integration.out` `a99c990690effecefdf268b25bb7525b78baf8e4740423504b4f3f1f5ba5b75b`。

第 5 轮：高、中级 6 条，误报 0。

## 第 6 轮

审核 `9e8b183...cb1da45`（xhigh，重点是第 5 轮以后的修复提交 `03c8e48..cb1da45`）。`reports/runtime/t033-review/contract-r6-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `b13a9bdc153cbf3d37324eff0e9fb2d5ccd10280daebcc590d80e1f629821553`）：要修改，2 高 2 中 0 低，另有 1 条后续事项。R6-02、R6-03、R6-04 与后续事项核实成立；R6-01 是误报（证据在下面）。规则的改写在 ADR-083（`0cdb72a`），实现的修改落在各条所在的片上：

- **R6-01（高，误报）清洗以前的抽取结果没有单独保存。** 审核把 docs/10 第 1 节的抽取层（Extracted）读成清洗以前的块，要合同另外指定存它的地方，并加一个关闭模型时读出带导航文字的抽取结果的验收。这与规格的写法不合：docs/10 第 3 节写的是“确定性解析器优先移除 script/style/表单/导航/推荐容器/追踪像素”，删除是解析器的一步，第 1 节的抽取结果是“解析器抽取的有序原始块”，就是删除以后的块；已接受的 ADR-056（main 上）第 4 条对网页同样只把被删的元素按规则、位置与字符数记进 `content_versions.cleaning_report`，不存文字：“被删的内容都还在原件里，任何时候都能回到原件。”ADR-083 照它写（第 3 条的四层一段）：原件是文件，抽取结果是转换建的版本（作者 `parser`）连同清洗记录，清洁正文是当前版本，结构任务的结果另存为新版本，转换建的版本不改。要再存一份清洗以前的块，得新加表、列或 artifact 的种类，网页的抽取也得跟着改，这超出本任务，也与已接受的决定不同。ADR-083 把 docs/10 第 3 节与 ADR-056 第 4 条的原话写进第 3 条（`0cdb72a`），没有改行为。按 codex-review 第 7 条记为有证据的误报：以后同样的理由再提不算阻塞。这一读法（docs/10 第 1 节的“原始块”指解析器删除以后的块）在本轮报告里指出，由人在检查点确认。
- **R6-02（高）同样字节的附件按内容只算一次，却每个都传一遍，一次的字节超过上限。** docs/31 把 `batch_files_max_bytes` 定为“一次拖入的文件总字节上限”，五个同样的 25 MiB 附件实际传了 125 MiB。第 5 轮 R5-03 的改法（命令栏按内容只算一次）撤回：第 2 条改为 `asset_ids` 里同一个文件写了几次就算几次，第 5 条改为命令栏把每个附件的大小相加。实现：第 3 片（`ingestions._files` 对 `asset_ids` 的每一次都加上它的大小；预览与存入用同一个检查）；第 5a 片（撤回 `0ccce02`、`2877d38`：`overFiles` 回到同步的逐个相加，检查回到 `saveNow`）。用例：同一个 25 MiB 的文件写 5 次、写 4 次再加一个 1 字节的、中间夹着别的文件的，预览与存入都是 422（`limit: batch_files_max_bytes`），什么都不写；写 4 次可以；命令栏里五个同样字节的 25 MiB 附件（不论是不是同一个 `File`）说明合计超过上限、不发请求。
- **R6-03（中）转换任务的去重键没有流水线版本。** docs/09 第 3 节：“job dedupe_key = stage + item_id + input_hash + pipeline_version”，docs/06 第 3 节：“`job.dedupe_key` 含 pipeline_version，避免升级后重处理被旧记录阻挡。”第 3 条改为 `convert:<项>:<文件的 SHA-256>:<转换的版本>`，回执按同一个键读任务。实现：第 3 片（`pipeline.CONVERT_VERSION`、`CONVERT_KEY_HEAD`、`CONVERT_KEY_TAIL`，`convert_key` 带上版本）；第 4a 片（转换器的生产者 `convert/<n>` 用同一个数；回执的查询加上 `:convert_tail`）。用例：存入排的转换任务的键带 `:1`；旧的转换器读不出（子进程的回答不受信任）、任务失败以后，以同一个版本再排是原来那个任务，什么都不跑；以新的版本再排是新的任务，跑起来，没有正文的文档转出版本、`ready`，项 `succeeded`；管理员取消排队中的转换任务，回执显示 `cancelled`（回执按带版本的键读到任务）。
- **R6-04（中）部分失败以后放回，丢了原来的斜杠命令。** `/待看` 带两个附件，一个存成、一个失败，放回的只有失败的附件，再按回车不带 `command: later` 与 `options.read_later`。第 5 条改为：草稿以命令开头时，放回的文字以输入的那个命令词加一个空格开头，失败的链接接在后面（只有文件失败时就只是命令词与空格）；只放回失败的链接的（ADR-082 第 3 条）也是这样。实现：第 5a 片（`ingest.backText` 前面加上 `commandOf`：草稿选中了命令时取到第一个空白为止的命令词，原样）。用例：页面上 `/待看 ` 带两个附件、一个失败，放回的是 `/待看 ` 与失败的附件，再按回车的请求只有它的 id，带 `command: later` 与 `options.read_later: true`；单元用例：失败的链接与文件、别名 `/dk` 后面是换行、没有选中命令的词（`/没有这个`）不留、开头有空格的不算命令。
- **后续事项：阅读器给文档的图片重试的按钮。** 文档的图片从不去取（第 3 条，`refreshResource` 对文档的图片 409），阅读器却按别的资源一样给缺的图片重试的按钮。第 3、5 条写明文档没有这个按钮。实现：第 5b 片（`Reader.tsx` 对 `document` 不给 `Retry`）。用例：文档的正文里两张缺的图片只说缺了，没有按钮，不发 `refreshResource`。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 6 轮以后的修改”各节：第 3 片 2/2，第 4a 片 3/3，第 5a 片 5/5，第 5b 片 1/1（脚本 `reports/runtime/t033-mutants/mutants-t033-r6.py`，不写字节码）。第 2a、2b 片只合并了合同片，第 4b 片与端到端片只合并了下面各片，都没有代码的修改。端到端片合并以后（`8aae24e`，工作区干净）的回归：`npm test --workspace frontend/apps/web` 903 个通过；`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1624 个、`tests/security` 2471 个、`tests/integration` 394 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。日志在 `reports/runtime/t033-review/regress-r6-8aae24e/`，SHA-256：`summary.txt` `96bcd1849a4ded3f65af1bcef2512a4d19bb630a0c2004619a3e950b583bae3f`、`web.out` `a9fc46f7974527ab7fce44a38b6bcf7380658a1f47d07292dd890b9fe08aeb82`、`e2e.out` `71f412d0bae7bb67e7b61899bb8f5681dac03d02da0dc63f844d6bc0b584d8df`、`unit-contract.out` `175b295fed3cf85b757cb6467448c0cfdef3e868311f3e576e469fbc30b4689d`、`security.out` `8344b1e57732dd8db8ecabd197a3f71e3617973d716b77f4f54711bfc8224055`、`integration.out` `33e4fc7694fdeb6bed6448405d708d0060ce731f0eb792be669a03aa415e734f`。

第 6 轮：高、中级 4 条，误报 1（R6-01）。

## 第 7 轮

审核 `9e8b183...bd112a3`（xhigh，重点是第 6 轮以后的修复提交 `cb1da45..bd112a3`）。`reports/runtime/t033-review/contract-r7-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `9803b1aa97e1eca59270d4f03027a8a4e6f9466473bc19b38a61bf0e874d0173`）：要修改，3 高 1 中 0 低，另有 1 条后续事项。5 条都核实成立。规则的改写在 ADR-083（`3364c7f`），实现的修改落在各条所在的片上：

- **R7-01（高）上传期间会话结束，文字与附件丢了。** 上传回 401 时 `useApi` 结束会话，页面回到登录页，首页卸下；上传完以前没有回执，草稿只在首页的组件里，同一用户重新登录也找不回来。第 5 条改为：上传遇到 401，剩下的不再上传，输入、输入模式与附件照存入因会话被拒（ADR-037）那样留在本页的回执里（没存成）；同一用户在同一工作区重新登录以后放回空着的命令栏，换了账号或工作区就丢弃，什么都不发。实现：第 5a 片（`uploads.upload` 对 401 回 `signed_out`；`App.uploadThen` 遇到它把草稿交给 `receipts.keep`；`ingest.useReceipts` 的 `keep` 与 `save` 共用建回执的一步，`keep` 建的回执是 `refused`、不发请求）。用例（真的登录页）：第二个附件上传时 401，页面是登录页；同一用户登录以后命令栏里是原来的文字与两个附件，回执说没存成，没有存入的请求；换了用户登录的，命令栏是空的，没有回执。
- **R7-02（高）同一次存入里重复的附件让撤销留下新建的文档。** 后一项合并进前一项建的文档时 `pipeline._merge` 把 `user_revision` 从 1 加到 2，撤销的回收（`TRASH`）只收 `user_revision = 1` 的资源，文档因此留在资料库里、没有正文。第 2 条改为：合并进的资源只有这次存入一个来源时（同一次存入先建了它），这次合并不算使用者的修改，`user_revision` 不加；文字里重复的链接合并进同一次存入建的资源也是这样。实现：第 3 片（`_merge` 带上存入的 id，`user_revision` 只在资源有别的来源、或没有这次存入的来源时加一）。用例：同一个文件写两次的存入，第一个任务以后撤销，文档进回收站，`user_revision` 是 1；另一份文件被第二次存入合并进去（`user_revision` 是 2），撤销第一次存入，它不进回收站。
- **R7-03（高）存入撤销以后，管理员重试失败的转换任务仍建出正文。** 抓取任务对撤销了的存入不抓取（ADR-050），转换任务没有这一查。第 3 条改为：这一项所在的存入已撤销的，不转换，什么都不写，开始时查一次，写回时锁住存入的行以后再查一次；合并进同一份文档的另一次存入的任务照常。实现：第 4a 片（`converting.SAVER` 多读存入的状态；`run` 开始时撤销了的照“不再要正文”结束；`_kept` 的写回在 `lock_save` 以后再读一次）。用例：一批两个文件，一个因原件被隔离失败、另一个排队时撤销，原件放回以后管理员重试失败的那个，任务 `succeeded`，没有版本、没有结构任务，两项照撤销时的样子；子进程转完、写回以前把存入改成撤销（租约还在，只有写回的这一查能挡住），没有版本、没有结构任务。原有的用例照旧：另一次存入合并进同一份文档的，先建它的那次撤销以后照样转出来。
- **R7-04（中）回执按现在的转换版本拼键，升级以后旧的任务读不到。** 管理员取消的转换任务，项在库里仍是 `processing`，回执要读到任务的 `cancelled` 才显示取消；版本加一而不重排时读不到，又显示成处理中。第 3 条改为回执按同样的写法查从 1 到现在的各个版本的键，取最后排的那个。实现：第 4a 片（`pipeline.convert_versions`；`READ_STATUS` 的转换任务子查询用 `dedupe_key = ANY(…)`，按 `created_at` 取最后一个，仍走 `(workspace_id, dedupe_key)` 的唯一索引）。用例：管理员取消排队中的转换任务以后，把 `pipeline.CONVERT_VERSION` 加一（不重排），回执仍显示 `cancelled`。
- **后续事项：`cancelIngestion` 判断存入是否还在进行时不看转换任务。** `getIngestion` 已经按被取消的转换任务把唯一的项显示成 `cancelled`、存入 `partial`，`cancelIngestion` 却按库里的 `processing` 收下撤销、把文档移进回收站。第 3 条写明两者按同样的逐项状态判断。实现：第 4a 片（`LOCK_JOBS` 多读 `created_at`，转换任务按排的先后并进逐项的状态，取最后排的）。用例：唯一的项的转换任务被管理员取消以后，撤销回 409（`invalid_state`，按 OpenAPI 校验），文档不进回收站。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 7 轮以后的修改”各节：第 3 片 3/3，第 4a 片 6/6，第 5a 片 4/4（脚本 `reports/runtime/t033-mutants/mutants-t033-r7.py`，不写字节码）。写变异体时发现有三处规则没有用例覆盖，先补了用例再跑：一次存入把另一次存入建的文档写两次，两次合并各加一（第 3 片 `27d466a`）；版本加一以后再排的转换任务，回执与撤销读最后排的那个（第 4a 片 `2806847`）；撤销了的存入的任务开始时就结束，转换器不跑（第 4a 片 `b706219`）。第 2a、2b 片只合并了合同片，第 4b 片、第 5b 片与端到端片只合并了下面各片，都没有代码的修改。端到端片第一次合并以后（`1d35f26`）的回归：`tests/security` 3 个失败，是第 4a 片的 R7-04 修改漏了自己读状态行的用例（`READ_STATUS` 多了参数 `convert_versions`，那三个用例按 `KEY_ENDS` 给参数）；第 4a 片改为 `key_ends()`（`127a879`，见“第 4a 片，补”一节），别的几项都通过（日志在 `reports/runtime/t033-review/regress-r7-1d35f26/`）。改了以后再合并（`44ffad5`，工作区干净）：`npm test --workspace frontend/apps/web` 905 个通过；`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1624 个、`tests/security` 2474 个、`tests/integration` 394 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。日志在 `reports/runtime/t033-review/regress-r7-44ffad5/`，SHA-256：`summary.txt` `96bcd1849a4ded3f65af1bcef2512a4d19bb630a0c2004619a3e950b583bae3f`、`web.out` `737adb209cb6beeed15b01e5f63607766c006c65ffca42c0b419120d1424b7cd`、`e2e.out` `f81a47da1627d5fac54a7a8a4fa125d6bc9c1c2750c1c52f17e3d97588e094d6`、`unit-contract.out` `4e4f8fa57c9d4473b6898b07bf5d3f615d9dfbc4f665920ccb227e33717e20c2`、`security.out` `f21a3de5005ea78763886852992f4a1d906991c0e26d957d377d25e50d9589da`、`integration.out` `69885fd8438a25331ec842649d981343e661914d054be71cb04e904ec3c0a91d`。

第 7 轮：高、中级 4 条，误报 0。

## 第 8 轮

审核 `9e8b183...59f8b94`（xhigh，重点是第 7 轮以后的修复提交 `bd112a3..59f8b94`）。`reports/runtime/t033-review/contract-r8-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `83fb06b40bf7d2bf5d29d52ff41c231ea5a2d843691d6c2b9259cd25204c40ae`）：要修改，2 高 2 中 0 低，另有 2 条后续事项。R8-01、R8-02、R8-04 与两条后续事项核实成立，照改；R8-03 核实成立，但它说的是整个任务系统的回滚规则，不只是转换任务的，这一轮写进合同、交给 T036（理由在下面）。规则的改写在 ADR-083（`d476b35`），实现的修改落在各条所在的片上：

- **R8-01（高）别的请求先回 401 时，正在上传的草稿丢了。** 第 7 轮只在上传自己回 401 时把草稿留进回执；第二个附件上传期间回执的轮询先回 401 的，`useApi` 结束会话，首页卸下，上传被中止，草稿就丢了。第 5 条改为：会话在上传期间因别的原因结束的（别的请求先回 401；在本页或别的标签页退出），首页卸下、还在传的放弃，草稿同样留在回执里；会话没有变、只是离开首页的，照旧什么都不留。实现：第 5a 片（`307087b`：上传开始时记下当时的会话，首页卸下时会话已经变了的调用同一个 `keep`）。用例（真的登录页）：第二个附件上传挂起时回执的轮询回 401，同一用户登录以后输入与两个附件回到命令栏、回执说没存成，换了用户登录的没有；会话没变、离开首页再回来的没有回执。
- **R8-02（高）单元格里套着表格的 Word 数据表丢了行列。** 第 4 轮把单元格里套着表格的 Word 表格照 ADR-057 按容器读，报价单的品名、数量、金额因此拆散，项也没有提示。第 3 条改为：单元格里套着表格的（不止一个单元格）仍是一个表格块，外层的行、列与合并照原文，套着的表格成为那个单元格的文字（它的每个单元格一行，表格块的单元格只有文字），项的警告加 `CONTENT_REVIEW_REQUIRED`（“已保留原文件，排版需检查”）；只有一个单元格的照旧按容器读。代价里写明里面的行列不留。实现：第 4b 片（`78bd10b`）。用例：三列的报价表、一个单元格套着两行两列的表、合计一行跨两列，仍是一个表格块，单元格与 `colspan` 照原文，警告是 `CONTENT_REVIEW_REQUIRED`。
- **R8-03（中）转换的版本写进了去重键，领取任务的工作进程却不看它。** 核实成立：`jobs.CLAIM` 按任务的种类领取，回滚到旧版本的工作进程会领取新版本排的转换任务、按旧的规则写出正文，以后再按新版本排是同一个已完成的任务。但这不是转换任务独有的：抓取、抽取任务的键同样带版本（ADR-050、ADR-058，已接受），领取时同样不看版本；只给转换任务加领取时的版本检查，要改 `jobs` 的领取（所有任务共用）或给载荷加合同里没有的字段，而回滚时各种任务怎样处理是部署与回滚的规则（T036，docs/21 第 8 节）。这样的结果与升级以前转的文档相同：已有内容版本的文档不再转换，转不出来的照失败处理、由管理员重试。第 3 条与代价写明这一点，交给 T036：领取时按版本挑任务是整个任务系统的回滚规则。这一读法在本轮报告里指出，由人在检查点确认。
- **R8-04（中）回执按文件现在的哈希拼键，会漏掉已取消的转换任务。** 文件的行的哈希在排队以后变了的（产品里没有改它的地方，只有直接改库才会），回执读不到管理员取消了的任务、显示 `processing`，撤销却按存入的全部任务读到它、回 409，两者不一致。第 3 条改为撤销按同一条规则选每一项的转换任务（同一段查询），并写明键按现在的哈希与版本拼、读不到时两者都照库里的 `processing`。实现：第 4a 片（`398cf82`：`CONVERT_JOB` 是回执与撤销共用的一段查询，撤销用 `SHOWN_CONVERTS` 读出每一项回执上的任务）。用例：管理员取消排队中的转换任务以后改掉文件的行的哈希，回执是 `processing`，撤销回 200。审核建议回执按 `jobs` 的 `ingestion_id`、`item_id` 与种类查；这两列在 `database/001_initial.sql` 里没有索引（只有 `jobs_claim`、`jobs_lease` 与两个唯一约束），回执被轮询，这样查要扫这个工作区的全部任务，加索引是改表的合同修改；按键查走 `(workspace_id, dedupe_key)` 的唯一索引，所以这一轮让撤销照回执的查法，不改表。哈希被直接改、服务回滚时两者都读不到的情形写进第 3 条与代价。
- **后续事项：另一次存入转出正文以后，管理员重试先前失败的项，项仍显示失败。** 第 3 条改为：已有内容版本时，这一项已经因原件失败或读不出结束的照“转出来了”结束（回到 `succeeded`，没有警告）；写回时发现别的任务刚写了正文的也是这样。实现：第 4a 片（`398cf82`：`converting.bodied`；`6645f52`：撤销了的存入除外；`a39ff1a`：写回时的用例）。用例：项因原件被隔离失败，放回以后另一次存入转出正文，重试前一个任务，任务与项 `succeeded`、存入 `completed`；重试的任务转换期间另一次存入的任务先写了正文的，同样 `succeeded`、只有一个版本；撤销了的存入里读不出的项照撤销时的样子。
- **后续事项：上传的 HTML 文件的 `<base>` 给了相对地址一个地址。** 第 3 条写明 `<base>` 也不给它地址。实现：第 4a 片（`398cf82`：`extract.extract` 只在有页面地址时用 `<base>`）。用例：带绝对地址的 `<base>` 的与不带的，相对的链接都没有地址。

各片修改以后的检查与变异测试见 `reports/evidence/T033/README.md` 的“合同审核第 8 轮以后的修改”各节：第 4a 片 8/8，第 4b 片 4/4，第 5a 片 3/3（脚本 `reports/runtime/t033-mutants/mutants-t033-r8.py`，不写字节码）。第 4a 片第一次跑是 7/8：写回时发现别的任务刚写了正文、照“转出来了”结束这一条没有用例，先补了用例（`a39ff1a`，在原代码上通过、在变异体上失败）再跑，8/8。第 2a、2b、3 片只合并了合同片，第 4b 片以后的各片与端到端片只合并了下面各片（第 4b、5a 片另有自己的修改），别的没有代码的修改。端到端片合并以后（`4d67ac2`，工作区干净）的回归：`npm test --workspace frontend/apps/web` 908 个通过；`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1624 个、`tests/security` 2480 个、`tests/integration` 394 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。日志在 `reports/runtime/t033-review/regress-r8-4d67ac2/`，SHA-256：`summary.txt` `96bcd1849a4ded3f65af1bcef2512a4d19bb630a0c2004619a3e950b583bae3f`、`head.txt` `173a9db2f7e61688e0ede4cdcffad9c5478855d8de6f7b5c5c4d010ee0073290`、`web.out` `8bf99ee5cedcac70472ba5e2cba8c6374209e2c4e5585d0fa7d06993c5ac0335`、`e2e.out` `6c111c0e7b56a6014e9c0a8a099f726d42d7ffd6753d510929b56a26cd35a103`、`unit-contract.out` `6cb3d6ab057dac7ef4fdb8f51ca0a929013c7d4fe12f8f7010fe94047586a2bf`、`security.out` `d8759e1a3752adafb74bfcf21ec7bc3ded5d5801406baeaa53780ac2cad29ff0`、`integration.out` `6182b4503fc9d2a69da11d761f840c7ec98ead4535e179963b7708c6c95ca5ae`。

第 8 轮是最后一轮（上限 8 轮），高、中级意见各轮是 12、9、7、6、6、4、4、4：按 codex-review 第 4、6 条，接着对第 8 轮以后的修复（`59f8b94` 以后）做一次收口复核，不再加轮。

第 8 轮：高、中级 4 条，误报 0。

## 收口复核

第 8 轮是最后一轮，按 codex-review 第 4、6 条对第 8 轮以后的修复做收口复核：审核 `59f8b94..39f94f8`（ADR-083 的改写 `d476b35` 与第 8 轮的记录；第 8 轮各条的实现提交 `307087b`、`78bd10b`、`398cf82`、`6645f52`、`a39ff1a` 在提示里写明，审核者在同一仓库里读）。`reports/runtime/t033-review/contract-closing-review.json`（审核目录里的 `review.json` 的副本，SHA-256 `a4d323156115871eca0a4aea11de9ccec41468d8047a991808b78bb8dcdf37c7`）：要修改，2 高 3 中 0 低，另有 1 条后续事项，都是第 8 轮修复里的问题或它们引起的，5 条与后续事项都核实成立：

- **C-01（高）会话不经登录页直接换成别的账号时，旧首页把草稿写进新账号的回执。** 核实：`Root` 按 `session.since` 换首页（`<App key={session.since} />`）；`recheck`（请求因 CSRF 令牌被拒以后重查谁在登录）可以从账号 A 直接 `start(B)`。新的首页先渲染，`useReceipts` 发现所有者变了，清空回执、把 `store.owner` 改成 B；旧首页随后卸下，R8-01 加的清理发现会话变了，调用 `keep`，`add` 把草稿追加进共享的回执，不看所有者。B 的命令栏是空的，`putBack` 就把 A 的文字与附件放进去。R8-01 的用例都经过登录页，碰不到这个次序。修改：第 5a 片（`d19351c`）：`receipts.keep` 只在回执的所有者仍是上传开始时的那个时写入（`store.owner === owner`），否则丢弃、什么都不发。ADR-083 第 5 条写明（`0fc85e5`）。用例（去掉这一查就是原来的代码，它在那上面失败，见下面的变异测试）：第二个附件上传挂起时回执的轮询被拒（403 `csrf_failed`），本页重查：是别的账号的，换到那个账号的首页，命令栏空、没有附件、没有回执；是同一个账号的，草稿回到命令栏。
- **C-02（高）Word 表格单元格里的代码丢了首行的缩进。** 核实：`_Inline.done` 去掉整格首尾的空格与换行，`code` 标记里的也去；R8-02 以后套着表格的外层表格逐格走 `cell()`，以四个空格缩进开头的代码段落成了 `indented()`。普通的 Word 表格本来就这样（第 4 轮 R4-01 以后 Word 表格都按数据读），R8-02 把套着表格的那种也带进来。修改：第 4b 片（`8ddd784`，`8ca1d2a` 收窄）：去首尾空白时不越过单元格（或标题）里 `pre` 的文字，它的 `code` 标记也不去空格（D11）；行内的 `code`、`kbd` 照旧去掉两头的空格。`8ddd784` 起初对所有 `code` 标记都不去，`tests/unit/test_content_extract.py` 有 2 个失败（段落末尾的行内代码留了空格），`8ca1d2a` 改为只记下 `pre` 的范围。网页表格单元格里的 `pre` 同样受益。ADR-083 第 3 条写明。用例：套着表格的表格与普通表格里，首行缩进四个空格的两行代码，单元格的文字照原文，`code` 标记从 0 到 21。
- **C-03（中）回滚以后回执读到旧版本的已取消任务，撤销回 409，新版本的任务照样排着。** 核实：`CONVERT_JOB` 只查到现在的服务认识的版本；回滚到 1 时，同一项有 1 版被管理员取消、2 版排着的，回执读到 1 版的 `cancelled`，只有这一项的存入是 `partial`，撤销回 409。第 8 轮的代价写的“读不到、显示 `processing`、撤销照常收下”只对没有旧版本任务的项成立。审核建议按 `jobs` 的 `ingestion_id`、`item_id` 与种类查最后排的任务：这两列没有索引，回执被轮询，这样查要扫这个工作区的全部任务，加索引是改表的合同修改；回滚是 T036 的事（R8-03）。处理：ADR-083 第 3 条与代价按代码写准回滚期间的两种情形（有旧版本的任务时读其中最后排的、撤销可能 409 而新版本的任务照样排着；没有时照库里的 `processing`、撤销照常收下，存入的全部任务一起取消），交给 T036 的回滚规则与回滚演练（`0fc85e5`）。不改代码。
- **C-04（中）回滚说明里的“由管理员重试”对按“不支持”结束的任务不适用。** 核实：`converting.run` 对 `PDF_NO_TEXT`、`PDF_ENCRYPTED` 结束为 `worker.Done`，任务 `succeeded`；`admin_job_action('retry')` 只重试 `failed` 的任务（`database/001_initial.sql`）；升级回来以后以同一个版本再排是那个已完成的任务。处理：ADR-083 第 3 条把“失败到底”与“按旧的规则成了不支持”分开写，后者这一版没有让它重转的办法，列为 T036 回滚规则与回滚演练要处理的情形；代价同样（`0fc85e5`）。不改代码。
- **C-05（中）写回时复用别的任务的正文，项仍带这次转换的警告。** 核实：`_kept` 在 `made` 为假、`bodied` 为真时仍把 `converted.warnings` 交给 `end_file`；第 3 条与代价写的是复用的项没有警告（开始时就看到正文的那条路也是这样）。修改：第 4a 片（`bf74c8e`）：这次转换的警告只跟着它写的正文，没写正文的（别的任务写了、或不再要正文）没有警告。用例：`a39ff1a` 的并发用例让每次转换都带 `CONTENT_REVIEW_REQUIRED`（像有文字的 PDF）：写了正文的那一项带警告，重试的那一项没有。
- **后续事项：代价里一句旧的说法。** “套着表格的表格按容器读，成为段落”与 R8-02 以后的规则相反，已删去（`0fc85e5`）。

修复以后的检查，各片在自己的提交上、工作区干净，一次只跑一样（`reports/runtime/t033-review/checks-closing/`）：

- 第一次（`checks.sh` SHA-256 `fb4a6482effd1dfd1cb2e4c3e56e431bb59204e420f0d5d66e5720218fa1434b`，`summary.txt` `d31434470c2dc36c08249642eac30127727e26106f80c60eeb801f713a42fff4`）：
  - 合同片 `0fc85e5`：docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。
  - 第 4a 片 `bf74c8e`：转换、存入文件、存入、撤销与重试四个文件的 pytest 258 个通过；ruff、`ruff format --check`、mypy 通过。
  - 第 5a 片 `d19351c`：`npm test --workspace frontend/apps/web`、lint、prettier、typecheck 通过。
  - 第 4b 片 `8ddd784`：`tests/unit` 有 2 个失败（段落末尾的行内代码留了空格，见 C-02），由 `8ca1d2a` 收窄。
  - 抽取网页的那组 pytest 挂在 `tests/security/test_extract_job.py` 管理员重试的用例上，用 SIGABRT 结束，faulthandler 打出的栈在 `convert-docs.pytest.out`（exit 134）。原因不在这次修改：这台机器的系统解析器现在对外部名字不回答（`getent hosts pages.test` 超时）；那个用例为了把 `WALL_S` 改回来调用 `monkeypatch.undo()`，连 DNS 桩一起撤了，重试的抓取就去真的查名字。这是 T007 第 5 片的测试的错：在它自己的分支上改为只把 `WALL_S` 设回原值（`agent/T007-extract-job` 的 `ff31f40`，`test_extract_job.py` 29 个通过，`reports/runtime/t007-mutants/s5-dns-fix-ff31f40.out` SHA-256 `0b2502071c1d8d668ca3dfcb748740735a776790dd57ddae4a08f835fd9aaead`），合并进合同片（`a872fef`），再逐片合并上来。
- 第二次（`checks-b.sh` `8a111a5eda37cca92892a1ccb0cbe92c1bd4e081ef0ad57ab583538efe998e06`，`summary-b.txt` `b30e4fb4cc22b254b4b49071bf866fec7863858cc65ee4d6157ac71aa5618432`）：
  - 第 4b 片 `8ca1d2a`：`tests/unit` 与 `tests/contract` 1624 个通过；ruff、format、mypy 通过；抽取网页的那组仍挂在同一个用例上，被结束（exit 143），那时还没有合并 `ff31f40`。
  - 第 5a 片 `b2a0cac`：网页的测试、lint、prettier、typecheck 通过。
- 第三次（`checks-c.sh` `55fb92b4b368435804ec995735037abcbdc3390bfc558a003d677adc3c6808d9`，`summary-c.txt` `47edd9a45730a83cbfdf26b9b116889cb3dcc8f24f3a2e8cc157ed58646bc5f1`），`ff31f40` 合并上来以后：
  - 第 4b 片 `eee0455`：抽取网页的那组（转换、存入文件、抽取、抓取、图片、元数据、结构七个文件）315 个通过（3 分 05 秒，原来挂住的那个用例照常跑完）；ruff、`ruff format --check`、mypy 通过。
  - 端到端片 `b7385a7` 的回归：`npm test --workspace frontend/apps/web` 910 个通过；`tests/e2e/uploads.spec.ts` 在三个浏览器里通过；`tests/unit` 与 `tests/contract` 1624 个、`tests/security` 2481 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）；`tests/integration` 第一次 393 个通过、1 个失败，另有它收尾时的错误（没关的套接字）：`tests/integration/test_worker.py::test_a_database_that_stops_answering_an_open_connection_ends_the_worker` 最多等约 20 秒让 worker 被自己的看门狗杀掉，这次没等到。这是 M1 的用例，与本任务的修改无关；2026-12-09 的门禁里它也这样失败过一次，那次另有检查同时在跑，这次没有别的测试在跑。单独跑 3 次都通过，整个 `tests/integration` 再跑一次 394 个通过。日志在 `reports/runtime/t033-review/regress-closing-b7385a73/`，SHA-256：`summary.txt` `56e05e911fa17a110b4e85c51f45728b4ff9bf159603300a74e53dc5d9be45c8`、`head.txt` `48b295e6e9b1917184a79d3a73e86a75dd9c60954918b8935ed6d4c8f7cdc47e`、`web.out` `559eb6426e51487e5f5b375eb88ed1d457d25f9d445a68b3b8155c0ec0031d90`、`e2e.out` `36137f48548dd111e2c1393d38563c9073296f73106735894aee3cc57137a0f5`、`unit-contract.out` `fd2ef5caf167ae99c46034e2536d889c8368222770fcafafa130324edd969e8a`、`security.out` `8cb59813467ad8874f3121e1c28d59dd4cfc4d98500a219665d6a5f5dc81e259`、`integration.out` `efadb12ef00622e3162e3e9d8b6a070d3448fd34615009172c24881adb607623`（第一次）、`worker-rerun-1.out` `ff22bc889a0f6ba01db54910c49b0ee943a0888f7de35071d27d618d5cee2e47`、`worker-rerun-2.out` `ed053e5ebcefc9cc54500e67a6637f901125b66325a527171263308fb12d74aa`、`worker-rerun-3.out` `2748c2f69dc32783cefda8046a63fa63cadb974fbe6f4bca5595e5c2d5170e4e`、`integration-2.out` `b8ec9b9e793f08dbf381cb331fe8c7d36fdc3203418feba8ff1e7a0d93c7f09f`（再跑）。

变异测试（脚本 `reports/runtime/t033-mutants/mutants-t033-closing.py`，SHA-256 `a7a41b6e02914d1be99c02d0164659caaf58bcf44ab4fa1b8e785c15f255551a`，不写字节码；每个变异体都是去掉修复、回到原来的代码）：

- 第 4a 片（C-05）1/1：写回时复用别的任务的正文，仍带这次的警告（`mutants-t033-closing-convert.log` `a69d369483a5e707335776beb954ee7dee99bc74346a398d8226e5f6b5a85624`）。
- 第 4b 片（C-02）：在 `8ddd784` 上 2/2（`mutants-t033-closing-convert-docs.log` `ad656370c0e97925c74b950c5e6fa50d7f7592d569e2baa8c2f4d8b628371dd9`）；在 `8ca1d2a` 上 3/3，其中“行内代码也不去空格”由 `tests/unit/test_content_extract.py` 杀死（`mutants-t033-closing-convert-docs-b.log` `e5138f37dd91132f1209919fc36cb947fe6236a2b668800d585bd06fd5d37505`）。
- 第 5a 片（C-01）：在 `d19351c` 与 `b2a0cac` 上都是 1/1，草稿写进别的账号的回执（`mutants-t033-closing-upload.log` `c7e8e14589062ff75c69e93c7b327a0b493f02c387d8ddd2f6c34799eb84ef7c`、`mutants-t033-closing-upload-b.log` `ec73b5078e91f42c1e1cdead2ff2031988181bc82478cba6644135110c7f62e7`）。

收口复核：高、中级 5 条，误报 0，都是第 8 轮修复带进来的或没写准的（C-01、C-02、C-05 是代码，C-03、C-04 是合同的说法）。按项目的做法（2026-12-01 人授权代理处理收口复核，`reports/evidence/T018/review.md` 的“收口再复核”）：修好以后只对这些修复再做一次收口复核，不加轮。

## 收口再复核（第 1 次）

只审收口复核以后的修复：合同片 `39f94f8..667961b`（ADR-083 的改写 `0fc85e5` 与收口复核的记录），实现片的 `d19351c`、`b2a0cac`（第 5a 片，C-01）、`8ddd784`、`8ca1d2a`（第 4b 片，C-02）、`bf74c8e`（第 4a 片，C-05），与经 `a872fef` 合并进来的 `ff31f40`。`reports/runtime/codex-review-20261211T040107Z-rclosing.9qV8Ns/review.json`（SHA-256 `d94803ca4a0379d6cc1ae151da973b61cf6bf6da329f40335e73efbcd055b4f7`）：要修改，0 高 3 中 0 低，2 条跟进。3 条都核实成立。

- **RC-01（中）C-02 保住了代码的缩进，包着代码的链接却可能丢了。** 核实：`_Inline.done()` 对 `<pre>` 自己的 `code` 标记不去空白，包着它的链接、删除线照旧去两端的空白；`<a href><pre>    x</pre>note</a>` 成了 `code` 0–5 与链接 4–9，两个标记交叉，阅读器（ADR-074：跨过另一个标记边界的去掉）里链接没了。表格里有别的正文时才复现（单独一张表时页面选了别的正文，第一次写的用例因此没有失败）。另查出一处同源的：范围相同的几个标记按类型的名字排，`code` 在 `link` 前，阅读器与 Markdown 导出都不在代码里放别的标记，`<a href><code>f()</code></a>`（网页与 Markdown 的段落里也是）的链接同样没了。修改（第 4b 片 `e8e27eb`、`1790e9f`）：去两端的空白时只去 `<pre>` 的文字以外的空格与换行，外面的标记仍包住整段代码；范围相同的标记里代码排在最里层。用例：表格单元格里被链接、删除线包着的缩进代码，与只有链接包着的代码（`tests/unit/test_content_tables_math.py`）；段落里范围相同的链接与代码、删除线与代码、上标与代码（`tests/unit/test_content_extract.py`）；阅读器的表格单元格里链接包着代码、代码保留缩进（`frontend/apps/web/src/reader.test.tsx`；把用例的标记手工换成原来交叉的、代码在外的，这个用例都失败，没有存日志）。ADR-083 第 3 条与验收写明（`10a5a15`）。
- **RC-02（中）C-01 的换号用例走的不是真实的路径。** 核实：两个用例都让回执的轮询（`GET`）回 403 `csrf_failed`；读取不带 CSRF 令牌，真实的服务器不这样回。别的账号的会话下，旧回执的读取是 404（找不到那次存入），由 `store.confirm` 核对、换过去；同一个账号的新会话下读取照常回 200，只有写请求因令牌被拒才看得出，而上传自己正是写请求：上传回 403 `csrf_failed` 时 `upload()` 当作没能上传，`uploadThen` 清掉了上传中的记号，`useApi()` 的重查随即换首页，旧首页卸下时草稿就丢了（审核的第 2 条跟进）。修改（第 5a 片 `e99b8bd`、`eb52480`）：上传因令牌被拒是单独的一种结果（`refused`），提示照旧是没能上传，页面记下这份草稿，首页卸下时会话已变的照会话结束留在回执里；命令栏改了、再按回车就不再记；别的 403 照旧是没能上传。用例改成真实的路径：别的账号——回执的读取 404、`/auth/me` 是新账号，命令栏空、没有附件、没有回执；同一个账号——第二个附件的上传回 403 `csrf_failed`，换到新会话的首页，输入与附件回到命令栏、回执说没存成、什么都没有发。另加三个：令牌被拒、重查回 503（会话没变），以后回执的读取回 401、同一用户登录回来，命令栏没改的草稿放回、改过的不放回；别的 403 以后会话结束，什么都不留。ADR-083 第 5 条与验收写明（`10a5a15`）。
- **RC-03（中）C-04 把“原来的任务不能重试”写成了“文件不能再转”。** 核实：`pipeline._join` 对还没有正文的文档（`current_version_id` 为空）给新的项排一个转换任务（键是新项的 id），按当时的规则转换；原来的任务、项与回执不动。修改（只改合同的说法，`10a5a15`）：ADR-083 第 3 条与代价写明原来的结果不变、升级以后再存一次同一个文件按新的规则转，T036 的回滚演练分清这两种操作。

跟进：阅读器的表格单元格用行内的 `<code>`，`reader.css` 的 `white-space: pre` 只给代码块与公式，单元格里代码的四个空格在浏览器里会并成一个（转出的文字里缩进在，显示时看不出）：留给阅读器的任务（T008）在浏览器里核对；上传自己因令牌被拒的那一条已在 RC-02 里修好。

修复以后的检查（`reports/runtime/t033-review/checks-recheck1/`，`checks-d.sh` SHA-256 `7fb76f7fee4e90ad860a0f01619366d896b5c40c448966881084c6239b6a4ce3`，`summary-d.txt` `f69062bdd4fdd1319696c4b2a10fbc11462917bd0b2e7ee49df6e58d2e8c6f4f`），ADR-083 的改写逐片合并上来以后，各片在自己的提交上、工作区干净，一次只跑一样：

- 新用例在修改以前的代码上失败：RC-01 两个（`reports/runtime/t033-mutants/rc01-before-fix.out`，SHA-256 `2616535cefdb4484a84b9604fffeb6cc35ac515dc02cb95c7e916b4174b57cb3`），RC-02 同一个账号的那个（`rc02-before-fix.out`，`de8fbbec4a3281249efb8fea25a6e995b8bb41c17198cea8aa9c989ede988503`；改写成 404 的别的账号的用例在原来的代码上本来就通过）。
- 合同片 `10a5a15`：docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。
- 第 4b 片 `c1b1fd4`：`tests/unit` 与 `tests/contract` 1629 个通过；抽取网页的那组（转换、存入文件、抽取、抓取、图片、元数据、结构七个文件）315 个通过；ruff、`ruff format --check`、mypy 通过。
- 第 5a 片 `771d1bf`：`npm test --workspace frontend/apps/web` 912 个通过，lint、prettier、typecheck 通过。
- 端到端片 `0f7d59c`：ruff、format、mypy、lint、prettier、typecheck 通过；回归（`regress-recheck1-0f7d59c7/`，`summary.txt` `0cfee936595ff33dd69f51f7e70d1c3aa50ba10360314aa324d15885218eee74`）：网页 915 个通过；`tests/e2e/uploads.spec.ts` 三个浏览器通过；`tests/unit` 与 `tests/contract` 1629 个、`tests/security` 2481 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）；`tests/integration` 第一次 1 个失败 1 个错误（`integration.out`，`9f1480a72cdbea2f348be632c0c9a0cca486fd29858283c00aa058e1be0061c0`）：失败的是已知不稳的 `test_worker.py::test_a_database_that_stops_answering_an_open_connection_ends_the_worker`（等子进程超过 20 秒），错误是它被杀的子进程留下的未关闭管道在 `-W error` 下算到下一个用例的准备阶段；单独再跑一次全部 394 个通过（`integration-2.out`，`d73427ea75801ab67215420f1639228cbb03d890ffb45c4710b45fddd6357386`），与收口复核那次相同，不是这次的修改。

变异测试（脚本 `reports/runtime/t033-mutants/mutants-t033-recheck.py`，SHA-256 `48a90be763f64974a2d1b65ea0a62efb10837e72f648c69f7b7acad11d4ac485`，不写字节码；每个变异体都是去掉修复）：

- 第 4b 片（RC-01）在合并以后的 `c1b1fd4` 上 3/3（`mutants-t033-recheck-convert-docs-c1b1fd41.log` `fcbe9f8e19611e5a9332bed40890073588544ed2867c437c42861ed496fbdfbf`）：包着 `<pre>` 的标记照旧去开头的空格；所有标记都去空白（`<pre>` 自己的代码标记也去）；范围相同的标记按类型的名字排（代码在外）。第一次在 `e8e27eb` 上跑时还有一个“照旧去末尾的空格”，它存活（`mutants-t033-recheck-convert-docs-first.log` `7167652b2ff582b3e3783eefb8a61d35408a4fd49be2929b51532b4a0170584b`）：`<pre>` 的文字结尾的空白已经去掉（T046 的规则），标记的末尾落不到代码里的空格上，这个变异体与原来的代码等价，从脚本里去掉了。
- 第 5a 片（RC-02）在合并以后的 `771d1bf` 上 4/4（`mutants-t033-recheck-upload-771d1bfd.log` `32ea6cfe12ec9017e100bb36964d86a82ec972bdf16df47d666d6758eada8038`）：令牌被拒照旧当作没能上传；任何 403 都当作令牌被拒（第一次在 `e99b8bd` 上它存活，`mutants-t033-recheck-upload-first.log` `29d8edcfa3016d2cfb093ce414b5d70f87f103ccb2b753707679746e01c102ad`，补了“别的 403 以后会话结束什么都不留”的用例 `eb52480`）；首页卸下时不看被拒的那份草稿；命令栏改了仍留着。收口复核的 C-01 变异体（草稿写进别的账号的回执）在改写以后的用例上仍被杀死（`mutants-t033-closing-upload-c.log` `71598a3afaa924b76b274c2a2a0b0c1aac4218a8c2236d0e008ab5aa3f0050f2`）。

收口再复核第 1 次：高、中级 3 条（收口复核 5 条），误报 0，比收口复核少。修好以后对这些修复做第 2 次收口再复核。

## 收口再复核（第 2 次）

只审第 1 次再复核以后的修复：合同片 `667961b..0db96db`（ADR-083 的改写 `10a5a15` 与第 1 次的记录），实现片的 `e8e27eb`、`1790e9f`（第 4b 片，RC-01）、`e99b8bd`、`eb52480`（第 5a 片，RC-02）。`reports/runtime/codex-review-20261211T054938Z-rclosing.TdsBUn/review.json`（SHA-256 `bc68cfd15062586cc489df8f768813f412ff27e80bc6ace46ecb467bf0b68734`）：要修改，0 高 2 中 0 低，1 条跟进。2 条都核实成立。

- **RC2-01（中）上传被拒以后，只按 Tab 换了模式，旧草稿没有作废。** 核实：`App.tsx` 记下被拒的那份草稿以后，只在输入或附件变了时丢掉它，Tab 只改 `forced`；草稿带着当时的模式（`draftOf`），以后会话结束、同一用户登录回来，放回命令栏的是存入模式与附件，再按回车就又上传，与 ADR-083 第 5 条“命令栏改了就不再留”不符。修改（第 5a 片 `b1c44f5`）：上传记下当时 Tab 的选择，命令栏的输入、附件、Tab 的选择任一样变了，被拒的草稿就不再留；上传还没回答时按了 Tab 的，被拒时就不记。用例：被拒以后只按 Tab 换到搜索，再 401、同一用户登录回来，命令栏空、没有附件，只有原来的回执；上传还没回答时按 Tab、随后被拒，同样不放回（给 `refusedUnchecked` 加了上传等着回答时做的事）。前一个用例在修改以前的代码上失败（`reports/runtime/t033-mutants/rc2-01-before-fix.out`，SHA-256 `6e1b60d70cb8b13c767437310e3c7add0315e7f1cab15a37128bf466c88967ec`）；后一个是修改以后加的，由变异体证明（见下）。ADR-083 第 5 条与验收写明（`c20da8a`）。
- **RC2-02（中）404 换号的用例在旧首页只被清空时也通过。** 核实：回执的读取回 404、`/auth/me` 是别的账号时，`inThisSession` 先 `forget()`、`dropBar()` 再 `recheck(from)`；清空命令栏的同时上传也放弃了，原来的断言（上传放弃、有输入框、没有附件与回执）不看换没换首页，漏掉 `recheck(from)` 也全部满足。修改（只改用例，`b1c44f5`）：断言原来的输入框已经卸下（换成那个账号的首页），并且下一次存入带的是那个账号的会话的 CSRF 令牌（`t-someone-else-elsewhere`，测试的服务器给 `someone-else` 的令牌）；为此测试的 `type`、`attach`、`enter` 改成对页面上现在的输入框操作，记下每次存入带的令牌。去掉 `recheck(from)` 时这个用例失败（变异体，见下）。ADR-083 的验收写明（`c20da8a`）。

跟进：阅读器的表格单元格里代码的缩进在浏览器里核对（与第 1 次相同，留给 T008）。

修复以后的检查（`reports/runtime/t033-review/checks-recheck2/`，`checks-e.sh` SHA-256 `05c6f658a203bd2d85ef74e8743a491f30afe806f5e1c7ae1f388f05df0422e9`，`summary-e.txt` `5e40f849926b6d831438696122a180c9ca795e301e9eef1e61bc791689e23dc4`），ADR-083 的改写逐片合并上来以后，各片在自己的提交上、工作区干净，一次只跑一样：

- 合同片 `63a52c0`：docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。
- 第 5a 片 `baadfd8`：`npm test --workspace frontend/apps/web` 914 个通过，lint、prettier、typecheck 通过。
- 端到端片 `782c48a`：ruff、format、mypy、lint、prettier、typecheck 通过；回归（`regress-recheck2-782c48af/`，`summary.txt` `96bcd1849a4ded3f65af1bcef2512a4d19bb630a0c2004619a3e950b583bae3f`）：网页 917 个通过；`tests/e2e/uploads.spec.ts` 三个浏览器通过；`tests/unit` 与 `tests/contract` 1629 个、`tests/security` 2481 个、`tests/integration` 394 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17；这次 `tests/integration` 一次通过）。

变异测试（脚本 `reports/runtime/t033-mutants/mutants-t033-recheck2.py`，SHA-256 `9c20828d2d39eb951ff0894ee87c72dc636d15e06a109b63ed92a4a789fee96d`，不写字节码；每个变异体都是去掉修复），第 5a 片在 `b1c44f5` 上与合并以后的 `baadfd8` 上都是 8/8（`mutants-t033-recheck2-upload-first.log` `86d4c4dc74897286d390068656ef12a6c24a3932a03ae28f1dce24d22655c52e`、`mutants-t033-recheck2-upload-baadfd83.log` `b53d9ef0cf52009664ff1590ff90d2ce6d1a102224381a49abe8d347c09f35a5`）：第 1 次的四个（令牌被拒照旧当作没能上传；任何 403 都当作令牌被拒；首页卸下时不看被拒的草稿；命令栏改了仍留着）与这次的四个：不比较 Tab 的选择；只有 Tab 的选择变了时不检查；上传还没回答时按的 Tab 不算；404 找到别的账号以后不 `recheck(from)`（只清空命令栏）。

收口再复核第 2 次：高、中级 2 条（第 1 次 3 条），误报 0，比上一次少。修好以后对这些修复做第 3 次收口再复核。

## 收口再复核（第 3 次）

只审第 2 次再复核以后的修复：合同片 `0db96db..3f9b2f5`（ADR-083 的改写 `c20da8a` 与第 2 次的记录），实现片的 `b1c44f5`（第 5a 片，RC2-01、RC2-02）。`reports/runtime/codex-review-20261211T065036Z-rclosing.6vwCIY/review.json`（SHA-256 `c3f43d82994768176f99090b93bf8e964e4c930c71eceb6fca6eff115805cb21`）：要修改，0 高 1 中 0 低，1 条跟进。审核认为 RC2-02 的新断言能分辨旧首页只是被清空的情况；那 1 条核实成立。

- **RC3-01（中）上传还没回答时按两次 Tab，切到搜索又切回存入，被拒的草稿仍会放回。** 核实：`b1c44f5` 只在收到拒绝时比较当时的 `forced` 与上传开始时的；切过去又切回来，两头都是 `null`，403 `csrf_failed` 照旧记下草稿，以后会话结束、同一用户登录回来，旧输入与附件回到命令栏，与第 2 次修改的说法“上传还没回答时按的也算”不符。修改（第 5a 片 `a3ec65d`）：每次上传记下 Tab 是否换过模式（`switched`），只要命令栏的 Tab 选择与上传开始时不同就记上，切回原来的模式也不取消；拒绝时只有没换过的才记下草稿。原来在渲染时记的 `forcedNow` 不再需要，去掉了。用例：上传还没回答时按两次 Tab（标签回到存入），随后被拒、401、同一用户登录回来，命令栏空、没有附件，只有原来的回执；它在修改以前的代码上失败（`reports/runtime/t033-mutants/rc3-01-before-fix.out`，SHA-256 `580b89d86f88c0791e4dae7c2b1e7e5da3afcf3f60a4d3c371f46f1ca015bef5`）。ADR-083 第 5 条与验收写明（`d5d2d86`）。

跟进：阅读器的表格单元格里代码的缩进在浏览器里核对（与前两次相同，留给 T008）。

修复以后的检查（`reports/runtime/t033-review/checks-recheck3/`，`checks-f.sh` SHA-256 `90456856e202929a438795459b2e90ac03c683ce8d6ba4f3c547dfac2d817e17`，`summary-f.txt` `c96b568b410ee4f64171e53449bd90db73ba43de7e67902b7ae10ebf15fc868e`），ADR-083 的改写逐片合并上来以后，各片在自己的提交上、工作区干净，一次只跑一样：

- 合同片 `3254573`：docs、reference、design、manifest 四档通过，`gen_docs.py --check` 一致。
- 第 5a 片 `d3d0bcf`：`npm test --workspace frontend/apps/web` 915 个通过，lint、prettier、typecheck 通过。
- 端到端片 `ae316bb`：ruff、format、mypy、lint、prettier、typecheck 通过；回归（`regress-recheck3-ae316bbf/`，`summary.txt` `96bcd1849a4ded3f65af1bcef2512a4d19bb630a0c2004619a3e950b583bae3f`）：网页 918 个通过；`tests/e2e/uploads.spec.ts` 三个浏览器通过；`tests/unit` 与 `tests/contract` 1629 个、`tests/security` 2481 个、`tests/integration` 394 个通过（分开的 pytest 进程，都带 `-W error`，真实 PostgreSQL 17）。

变异测试（脚本 `reports/runtime/t033-mutants/mutants-t033-recheck3.py`，SHA-256 `817c455e5d2db6d7a91cda68afdb4a3c0afef199f6ecd1cad31c55af34dcd718`，不写字节码；每个变异体都是去掉修复），第 5a 片在 `a3ec65d` 上与合并以后的 `d3d0bcf` 上都是 10/10（`mutants-t033-recheck3-upload-a3ec65da.log` `f0f24006bd5dde185d2df6e478073a88d7626e9a5e31144ddcf7deb83de2cb5e`、`mutants-t033-recheck3-upload-d3d0bcfa.log` `e7882f1bf3875a00653fc762a802e17e4b7c4e18e033b2835bc26e21eff36e32`）：第 1、2 次的八个（其中“上传还没回答时按的 Tab 不算”改成去掉 `switched` 的判断）与这次的两个：Tab 在上传期间不记；切回原来的模式就取消记号。

收口再复核第 3 次：高、中级 1 条（第 2 次 2 条），误报 0，比上一次少。修好以后对这个修复做第 4 次收口再复核。

## 收口再复核（第 4 次）

只审第 3 次再复核以后的修复：合同片 `3f9b2f5..b29fe28`（ADR-083 的改写 `d5d2d86` 与第 3 次的记录），实现片的 `a3ec65d`（第 5a 片，RC3-01）。`reports/runtime/codex-review-20261211T073409Z-rclosing.2S6aMe/review.json`（SHA-256 `e40740b1c38e181cbe1e8b1e9c366af8d9d434c18907128adcf7d8faf41fe334`）：通过，0 高 0 中 0 低，1 条跟进（阅读器的表格单元格里代码的缩进在浏览器里核对，留给 T008，同前三次）。审核认为每次上传单独记下 Tab 是否换过模式、切回存入也不清除，新用例在两次切换以后才回 403 `csrf_failed`、断言同一用户登录回来以后不放回旧输入与附件、也不重发，与 ADR-083 第 5 条及验收一致。

收口复核以后的高、中级条数：收口复核 5，再复核 3、2、1、0，逐次减少，第 4 次通过。T033 的审核到此结束；合并照里程碑的规则，等 M1 批准以后按 `merge-pr` 逐片开 PR。
