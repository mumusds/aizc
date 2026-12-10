# T033 合同片审核记录：ADR-083（上传文档，转成清洁正文，存为笔记）

本片是合同，由人合并。它叠在 T003 的 `agent/T003-e2e`（`9e8b183`）上，审核范围是相对它的差异。审核合同：ADR-083 全文（决定第 1–6 条、代价、验收、影响的文件），以及它引用的 ADR-037、ADR-040、ADR-044、ADR-048、ADR-051、ADR-054、ADR-055、ADR-056、ADR-062、ADR-064、ADR-082，docs/07 的 `uploadAsset`、`createIngestion`、`previewIngestion`、`getResource`、`getAsset`，`goal.md` 与 `contracts/decisions.json`。

本片的改动：
- ADR-083（`docs/26_ADR.md`）：上传、存入文件、转换任务、原件下载、命令栏存文件、14 个文案键；实现各片做出来以后按实现写定的全文（`74f6856`），合在本分支上，ADR 一次完整进入 main。
- `contracts/openapi.yaml` 与生成的 `contracts/openapi.json`：`Resource.original_asset_id`；`uploadAsset` 的 `purpose` 说明；`IngestionPreviewItem` 与它的 `status` 对文件项的说明。
- `contracts/examples.json`（预览的文件示例）、`contracts/i18n/zh-CN.json` 与 `en.json`（14 个键）；依赖 `python-multipart`、`mammoth`、`pypdf`；docs/29、`MANIFEST.json`。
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
