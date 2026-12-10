# T033 证据：上传文件（ADR-083）

T033 按 ADR-083 分片做，每片一个分支，叠在前一片上：

| 分支 | 内容 | 合并 |
| --- | --- | --- |
| `agent/T033-contract` | ADR-083 与合同（`Resource.original_asset_id`、14 条文案、依赖 `python-multipart`、`mammoth`、`pypdf`）；第 1 片并在这里（合同第 2 轮 R2-01） | 人合并（合同） |
| `agent/T033-original` | 第 1 片：`getResource` 的 `original_asset_id`（第 4 条）；已并进合同片（`2779e26`），不再单独合并 | 不合并 |
| `agent/T033-parse` | 第 2a 片：`app/uploads.py`（流式读多部分请求体、按内容认类型）、`storage.stage`（暂存，第 1 条） | 代理 |
| `agent/T033-route` | 第 2b 片：`uploadAsset` 路由（先认证、读请求体期间不占数据库连接、两种 413、422 的字段、415、409、503） | 代理 |

以后的片：`createIngestion` 与 `previewIngestion` 的 `asset_ids`（第 2 条）、转换任务（第 3 条）、网页（命令栏上传、预览、回执、阅读器的下载）、端到端。

## 第 2 片（2a、2b）审核以前的检查

在 `940d98f`（工作区干净）：

- `tests/security/test_uploads_api.py` 27 个通过（`-W error`，真实 PostgreSQL 与测试自己目录里的对象存储）；`tests/contract`、`tests/unit` 1439 个通过；`tests/integration/test_storage.py` 39 个通过；`tests/security/test_assets_api.py` 与 `test_uploads_api.py` 67 个通过。
- `ruff check`、`ruff format --check`、`mypy`（177 个文件）通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- 解析速度：25 MiB 的文件部分按 64 KiB 一块喂给解析器，随机字节、`\r\n-` 与 `\r\n--` 反复的内容、全是同一个字节的内容，整体都在 0.05 秒以内，最慢的一块 6.6 毫秒：在事件循环里解析，不另开线程。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s2.py`（SHA-256 `3cbddf16dbf4b82c8f536862acf8cbf6c9e7885e175f8deeb7dde31c1dd8c68c`）有 27 个变异体，每个去掉一条规则（路由：声明长度过大不读、存以前再确认凭据、只认 `upload`、认不出的类型 415、隔离的 409、客户端断开、413 的 `details`、认证事务在读请求体以前结束；解析：请求体按收到的字节计、文件的上限、最后的边界、重复的部分、文件名、空文件、`purpose` 的长度、文件名的路径与控制字符；类型：PDF 不信文件名、NUL 不是文本、HTML 看内容、PDF 头在前 1024 字节、DOCX 的条目数、ZIP64 的条目数、只有 ZIP 不是 DOCX；暂存：已有 `available` 的不改、`deleted` 的按这次的名字、新行是 `staged`），每个只跑对应的测试文件（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s2-mutants-940d98f.log`（SHA-256 `10b347ff7748a02b67a7568871e030a45f3192efd92e88434e813f2b0c4b1eff`）：未变异 136 个通过；27 个全部被杀。

## 合同审核第 1 轮以后的修改（第 2 片）

合同第 1 轮审核（`reports/evidence/T033/review-contract.md`）的 R1-02、R1-08、R1-09 落在第 2 片：

- `agent/T033-parse`（`ac2bb4c`、`d121e3a`、`7c7a278`）：DOCX 的中央目录按结尾记录（或 ZIP64 记录）写的位置与长度逐条读，每条只读头与名字，不再交给 `zipfile`；条数多于 10,000 的不读，读到的与结尾记录不一致就停（多一条、少一条、目录占的字节不同、目录在结尾记录之后、条目的签名不对、超出文件）。只解压 `[Content_Types].xml`（目录写的大小与解出的都至多 1 MiB，解压按上限截断），它要写明 `/word/document.xml` 是 Word 的主文档（`Override`，部件名与类型都不分大小写，与 OPC 相同）；`.docm` 等别的包类型 415。旧版 DOC 要是复合文档、目录里有名为 `WordDocument` 的流：文件头、DIFAT、FAT、目录扇区链按格式读，列出的 FAT 扇区都要在文件里、不重复，FAT 够用以后不再读，链有环、越界的停下；旧版 Excel、PowerPoint 与只有签名的 415。`storage.stage`：已有 `staged` 或 `available` 的行保留第一次上传的文件名与类型，只有 `deleted` 的行按这次的改写。测试里的复合文档由 `tests/compound_files.py` 现做。
- `agent/T033-route`（`9846f7d`）：`uploadAsset` 的用例改用真正的 DOCX 与 DOC；`.docm`、XLSX、旧版 Excel、PowerPoint、只有签名的复合文档 415；同样的字节以别的名字再上传，回同一个 id，文件名与类型是第一次的。

在 `9846f7d`（工作区干净）：`tests/unit` 与 `tests/contract` 1500 个通过；`tests/integration/test_storage.py` 39 个通过；`tests/security/test_assets_api.py` 与 `test_uploads_api.py` 72 个通过（都带 `-W error`，真实 PostgreSQL 17）；`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s2a-r1.py`（SHA-256 `676725c532b31186daa8912900a51774ae5eaafadc6353a6fcccb2a2a7735576`）有 30 个变异体，每个去掉这次加的一条规则（DOCX 的目录：条数上限、目录在结尾记录之后、读过条数、条目签名、条目超出目录、少于条数、ZIP64 的条数、指向不存在的 ZIP64 记录；`[Content_Types].xml`：加密、1 MiB、解压不设上限、本地头的签名、压缩方法、解出的大小、坏的压缩流、主文档的类型、部件名与类型的大小写、不读它、`word/document.xml` 必须有；DOC：任何 OLE2 都算、扇区大小、DIFAT 链的环与越界、不读 DIFAT、FAT 扇区越界或重复、目录链的环、目录链越界、`WordDocument` 是存储不是流；暂存：`staged` 的行被改写、`deleted` 的行不回到 `staged`），在 `7c7a278`（工作区干净）每个只跑对应的测试文件（`-x -W error`，目录链有环的那个靠 180 秒超时杀掉）。日志 `reports/runtime/t033-mutants/t033s2a-r1-mutants-7c7a278.log`（SHA-256 `2d7b1448d211c688a62e9106439e7486cbfd5979a0fdd3b00e2c3320e20b98e8`）：未变异 169 个通过；30 个全部被杀。第一次跑（`d121e3a`）有两个活下来：本地头签名的用例把签名改在了整个文件的开头（文件因此不再以 `PK` 开头，不是这条规则拦下的），改成在不是第一个的条目上改；FAT 扇区数的检查在 FAT 读法改严以后已经多余（列出的扇区越界或重复就停），删掉。

## 合同审核第 2 轮以后的修改（第 2b 片）

合同第 2 轮审核（`reports/evidence/T033/review-contract.md`）的 R2-08 落在第 2b 片（`agent/T033-route`，`aaafdda`）：同样的字节已作为别的类型存过（抓取保存网页时的 WARC，`application/warc`）时，`storage.stage` 按 R1-08 保留第一次的类型，这一行不是能存入的上传；上传 415（`unsupported_media_type`），行照旧（类型、状态、文件名不变）。用例：先以 WARC 的类型存下一份字节，再把同样的字节当 Markdown 上传。

第 1 片（`getResource` 的 `original_asset_id`）按 R2-01 并进了合同片（`2779e26`）：合同要求的字段与填它的代码一起进 main。`agent/T033-original` 不再单独合并，第 2a 片直接叠在合同片上。

在 `d17f002`（合并了合同片的第二部分 `d1dfa30` 以后，工作区干净）：`tests/unit` 与 `tests/contract` 1500 个通过；`tests/security/test_uploads_api.py`、`test_assets_api.py`、`test_resource_api.py` 79 个通过（都带 `-W error`，真实 PostgreSQL 17）；`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s2b-r2.py`（SHA-256 `d1168b1fd0f87ba767e6d3719b174ff57e565c6e8f881350c218af85c52970b9`）有 1 个变异体（已存为别的类型的字节当上传收下），在 `d17f002`（工作区干净）跑 `tests/security/test_uploads_api.py`（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s2b-r2-mutants-d17f002.log`（SHA-256 `1438a213b72c01b0b517387696b6791fd200578c028e3dd506ec55109071fe5e`）：未变异 33 个通过；1 个被杀。

## 合同审核第 3 轮以后的修改（第 2 片）

合同第 3 轮审核（`reports/evidence/T033/review-contract.md`）的 R3-06 落在第 2 片：

- 第 2a 片（`agent/T033-parse`，`f1df9dd`；先合并了合同片的第 3 轮修改 `4fa4c0f`）：`uploads.sniff` 认定是文本以后，开头 1024 字节（去掉 BOM 与空白，小写）是一张 SVG 图片的（`SVG_START`：可以先有 XML 声明、注释与 `<!doctype svg…>`，然后是 `<svg` 加空白、`/` 或 `>`），不取类型（415，图片归 T048），不论文件名。只是提到 `<svg` 的文本、`<svgs>`、内嵌 SVG 的 HTML 页面、不是 SVG 的 XML 照旧。
- 第 2b 片（`agent/T033-route`，`0814c73`；先合并了第 2a 片 `cb71e24`）：同一张 SVG 以 `.svg`（`image/svg+xml`）、`.txt`、`.md` 上传都是 415（`unsupported_media_type`），库里没有行，对象存储里没有文件。

在 `f1df9dd` 提交以前、改动与提交相同的工作区上：`tests/unit/test_uploads.py` 159 个通过；`ruff check`、`ruff format --check`、`mypy`（176 个文件）通过。在 `0814c73` 提交以前、改动相同的工作区上：`tests/security/test_uploads_api.py` 36 个通过；`ruff check`、`ruff format --check` 通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r3.py`（SHA-256 `37a15dcbfafd361890069a1589c368c37b891a5aa2de164eecbc835dba30d402`，按片分组）。`parse` 组 4 个变异体（SVG 当文本、只认没有序言的 `<svg`、`<svg` 后面不要求空白或 `/`、`>`、开头以外的 `<svg` 也算），在 `f1df9dd`（工作区干净）跑 `tests/unit/test_uploads.py -k svg`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r3-parse.log`（SHA-256 `21f0e5e1208de7ec2e19e0e22ae4f20f210f60ac6efaaeae8382d56b97038413`）：未变异 29 个通过，4 个全部被杀。`route` 组 1 个变异体（SVG 当文本），在 `0814c73`（工作区干净）跑 `tests/security/test_uploads_api.py -k svg`；日志 `mutants-t033-r3-route.log`（SHA-256 `cdb6b1e0955212c028116f4871d9c926b17d6db7b88b4e4d897e5423e1a2e273`）：未变异 3 个通过，被杀。

## 合同审核第 4 轮以后的修改（第 2 片）

合同第 4 轮审核（`reports/evidence/T033/review-contract.md`）的 R4-06 落在第 2 片：

- 第 2a 片（`agent/T033-parse`，`35d323d`；先合并了合同片的第 4 轮修改 `81ab373`）：`uploads.sniff` 认定是文本以后，去掉 BOM，用 `_svg` 从头读一遍 XML 的序言（不再是开头 1024 字节里的正则 `SVG_START`）：跳过空白、处理指令（`<?…?>`，XML 声明是其中之一）、注释与 `<!doctype …>`（引号里的字面量整段跳过；内部子集 `[…]` 里的字面量、注释、处理指令也整段跳过，里面的 `>`、`]` 不会提前收尾），序言以后的第一个元素是 `svg`（可以带命名空间前缀，不分大小写，后面是空白、`/` 或 `>`）的，415（图片归 T048），不论文件名。序言多长都往后读，每个字节至多读一次，不解析实体；序言没有收尾的（注释、doctype、字面量、XML 声明没有结束）照旧是文本。用例（五种文件名各一次）：根元素前有超过 1024 字节的注释、700 个空白、一个处理指令、内部子集的注释里有 `>` 与 `]`、命名空间前缀 `svg:svg`、doctype 的字面量里有 `>[`、子集的字面量里有 `]` 加一个处理指令；对照仍是文本：长序言以后是别的根元素、不收尾的注释、不收尾的 doctype、不收尾的 XML 声明、`<svg:svgs/>`、不收尾的字面量。
- 第 2b 片（`agent/T033-route`，`3ac1199`；先合并了第 2a 片 `3c79ade`）：根元素前有一段超过 1024 字节的注释的 SVG，与原来的 SVG 一样，以 `.svg`（`image/svg+xml`）、`.txt`、`.md` 上传都是 415（`unsupported_media_type`），库里没有行，对象存储里没有文件。

在 `35d323d`（工作区干净）：`tests/unit/test_uploads.py` 200 个通过；`ruff check`、`ruff format --check`、`mypy`（176 个文件）通过。在 `3ac1199`（工作区干净）：`tests/security/test_uploads_api.py` 39 个通过；`ruff check`、`ruff format --check`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r4/checks.sh`（SHA-256 `4fb57de5319d55c7f1f538e256df845a6cca454355d2ac5d424b3241568ebacc`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `06887c27089f691abb9f12561e60679791a8c98cca4bb7551e21a9e553d48adf`。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r4.py`（SHA-256 `8dee37e0f80669e9fbcc66e6ee5bf4160ae1d20e7643c9404701a003d0743ee2`，按片分组）。`parse` 组 8 个变异体（只读开头 1024 字节、处理指令只跳过 XML 声明、内部子集不当一段读、doctype 的字面量不跳过、子集的字面量不跳过、子集的注释不跳过、根元素不认命名空间前缀、不收尾的序言当图片），在 `35d323d`（工作区干净）跑 `tests/unit/test_uploads.py -k svg`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r4-parse.log`（SHA-256 `3bdcefa740ac8f570d0c299c17017877bbce21b0958e93a4e8a437b6fe828b00`）：未变异 70 个通过，8 个全部被杀。`route` 组 1 个变异体（只读开头 1024 字节），在 `3ac1199`（工作区干净）跑 `tests/security/test_uploads_api.py -k svg`；日志 `mutants-t033-r4-route.log`（SHA-256 `76d09664b6a14139b1e123f1c533c9d258f0e4bd74d86e982536585df6848d1d`）：未变异 6 个通过，被杀。

## 合同审核第 5 轮以后的修改（第 2 片）

合同第 5 轮审核（`reports/evidence/T033/review-contract.md`）的 R5-04、R5-05 落在第 2 片：

- 第 2a 片（`agent/T033-parse`，`93123d9`；先合并了合同片的第 5 轮修改 `16e4e0b`）：`uploads.sniff` 认定是文本以后，去掉 BOM，用 `_markup` 从头读一遍序言（原来的 `_svg` 并进来，HTML 与 SVG 共用）：跳过空白、处理指令（`<?…?>`，XHTML 开头的 XML 声明是其中之一）与注释，遇到 `<!doctype html` 或 `<html`（不分大小写）就是 `text/html`，不论文件名；遇到别的 `<!doctype …>` 照旧连同内部子集跳过，再看是不是 SVG。序言多长都往后读（不再只看开头 1024 字节），每个字节至多读一次；注释或处理指令没有结束的不是 HTML，照文件名。用例（`.txt`、`.md`、没有文件名各一次）：注释开头的整页、注释超过 1024 字节、BOM 加 XML 声明的 XHTML、两个注释加一个处理指令；对照：没有结束的注释（`.txt` 是文本，`.html` 照名字）、没有结束的处理指令（`.md` 是 Markdown）、注释以后只有片段、只是提到 `<html>` 的文字。
- 第 2b 片（`agent/T033-route`，`58cccbe`、`f86c0c6`；先合并了第 2a 片 `8b431e6`）：注释开头的整页 HTML 以 `.txt`、`text/plain` 上传是 `text/html`（注释超过 1024 字节的也是）；`purpose` 为 `capture`、`generated` 与别的值都是 422（`body.purpose`），什么都不存，合同里请求的 `purpose` 只收 `upload`（用例按 `contracts/openapi.json` 的请求 schema 核对）；`schemas.Asset.purpose` 只有 `upload`，与合同的 `Asset` 相同。

在 `93123d9`（工作区干净）：`tests/unit/test_uploads.py` 217 个通过；`ruff check`、`ruff format --check`、`mypy`（176 个文件）通过。在 `f86c0c6`（工作区干净）：`tests/security/test_uploads_api.py` 44 个通过；`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r5/checks.sh`（SHA-256 `f64e096e46df7e291ab0f606af6f248fbe6f9fcc7bc8074abd2dfa62934a5854`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `56f78b569676d99b5f8e1f21125b4f7bdcc9c7711db5b5cdc22a9ce5c89669d6`。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r5.py`（SHA-256 `19369be39a94996afa4ddfbdfcacd8d9308e265df57cc845f1da92fb2da49996`，按片分组）。`parse` 组 5 个变异体（HTML 只在文本开头认、处理指令不跳过、没有结束的注释当 HTML、只读开头 1024 字节、文件名先于内容），在 `93123d9`（工作区干净）跑 `tests/unit/test_uploads.py -k "html or svg or the_type_is_found"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r5-parse.log`（SHA-256 `91a57eb95fdea1ae0905a673a132af21035c655326dc9c758956c91f81fe1a61`）：未变异 101 个通过，5 个全部被杀。`route` 组 3 个变异体（HTML 只在文本开头认、合同的请求又收 `capture`、别的用途也收下），在 `f86c0c6`（工作区干净）跑 `tests/security/test_uploads_api.py -k "kept_staged or purpose"`；日志 `mutants-t033-r5-route.log`（SHA-256 `cb6eeb75d68b128653a2a0aefe416888a7cc19b6c33e2ee63e82e937f35edd3d`）：未变异 13 个通过，3 个全部被杀。

变异脚本不让被测的进程写字节码，每次改写、复原文件以后删掉它的缓存：第一次跑时，`parse` 组最后一个变异体与原文一样长，在同一秒内写入又复原，它的字节码对复原的源文件仍算有效，接着跑的 `route` 组的未变异运行因此失败（测到的是那个变异体）。修了脚本以后五组（`parse`、`route`、`convert`、`worker`、`upload`）都重跑了，上面与下面各节的日志都是重跑的。

## 合同审核第 5 轮以后的修改（第 2 片，补）

第 5 轮修改以后在端到端片（`6e8f09d`）跑的回归里，`tests/contract/test_auth_contract.py::test_body_models_accept_exactly_what_the_contract_schema_accepts[Asset]` 失败：合同把 `Asset.purpose` 写成只有一项的 `enum`，接口的模型 `Literal["upload"]` 生成的是 `const`，两者认的值相同、写法不同，这个用例按写法比。本合同只有一个值的字段都写成 `const`（如 `IngestionReceipt.status`），合同片改为请求的 `purpose` 与 `Asset.purpose` 都是 `const: upload`（`97bb9c7`）；第 2a、2b 片合并了它（`d45ca61`、`9d71cd2`）。上面一节的检查只跑了 `tests/security/test_uploads_api.py`，没有跑 `tests/contract`，所以没有发现。

在 `d3d1094`（工作区干净）：`tests/unit` 与 `tests/contract` 1587 个通过；`tests/security/test_uploads_api.py`（另一个 pytest 进程）44 个通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：`route` 组按 `const` 的写法重跑，脚本 `reports/runtime/t033-mutants/mutants-t033-r5b.py`（SHA-256 `17c7aa6dfedd0361a55df67bacdc4245cbcd27cde8ce59b2e3b505ac1716b462`；与 `mutants-t033-r5.py` 的 `route` 组相同，合同的变异体改成 `const` 的写法，另加 `Asset` 回答 `capture` 的一个；先跑 `tests/contract/test_auth_contract.py -k Asset`，再在另一个 pytest 进程跑 `tests/security/test_uploads_api.py -k "kept_staged or purpose"`），在 `d3d1094`（工作区干净）；日志 `reports/runtime/t033-mutants/mutants-t033-r5b-route.log`（SHA-256 `f2e54f38f6447e0c241b9ac5a65bbedc3fd9ea58a419d35090dbbcc876b4ace3`）：未变异的两个进程都通过，4 个全部被杀（合同的请求又收 `capture` 由接口的用例杀，`Asset` 回答 `capture` 由合同的用例杀）。
