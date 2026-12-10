# T033 合同片审核记录：ADR-083（上传文档，转成清洁正文，存为笔记）

本片是合同，由人合并。它叠在 T003 的 `agent/T003-e2e`（`9e8b183`）上，审核范围是相对它的差异。审核合同：ADR-083 全文（决定第 1–6 条、代价、验收、影响的文件），以及它引用的 ADR-037、ADR-040、ADR-044、ADR-048、ADR-051、ADR-054、ADR-055、ADR-056、ADR-062、ADR-064、ADR-082，docs/07 的 `uploadAsset`、`createIngestion`、`previewIngestion`、`getResource`、`getAsset`，`goal.md` 与 `contracts/decisions.json`。

本片的改动：
- ADR-083（`docs/26_ADR.md`）：上传、存入文件、转换任务、原件下载、命令栏存文件、15 个文案键；实现各片做出来以后按实现写定的全文（`74f6856`），合在本分支上，ADR 一次完整进入 main。
- `contracts/openapi.yaml` 与生成的 `contracts/openapi.json`：`Resource.original_asset_id`；`uploadAsset` 的 `purpose` 说明；`IngestionPreviewItem` 与它的 `status` 对文件项的说明。
- `contracts/examples.json`（预览的文件示例）、`contracts/i18n/zh-CN.json` 与 `en.json`（15 个键）；依赖 `python-multipart`、`mammoth`、`pypdf`；docs/29、`MANIFEST.json`。
- 不新增表、列、命令、枚举值、令牌权限。

实现在后面的片里，叠在本分支上：`agent/T033-original`、`-parse`、`-route`、`-save-files`、`-convert`、`-convert-docs`、`-upload`、`-file-receipts`、`-e2e`；分支表与各片的检查在这些分支的 `reports/evidence/T033/README.md`。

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
