# T033 证据：上传文件（ADR-083）

T033 按 ADR-083 分片做，每片一个分支，叠在前一片上：

| 分支 | 内容 | 合并 |
| --- | --- | --- |
| `agent/T033-contract` | ADR-083 与合同（`Resource.original_asset_id`、15 条文案、依赖 `python-multipart`、`mammoth`、`pypdf`） | 人合并（合同） |
| `agent/T033-original` | 第 1 片：`getResource` 的 `original_asset_id`（第 4 条） | 代理 |
| `agent/T033-parse` | 第 2a 片：`app/uploads.py`（流式读多部分请求体、按内容认类型）、`storage.stage`（暂存，第 1 条） | 代理 |
| `agent/T033-route` | 第 2b 片：`uploadAsset` 路由（先认证、读请求体期间不占数据库连接、两种 413、422 的字段、415、409、503） | 代理 |
| `agent/T033-save-files` | 第 3 片：`createIngestion` 与 `previewIngestion` 的 `asset_ids`，文件项建文档、排转换任务（第 2 条） | 代理 |
| `agent/T033-convert` | 第 4a 片：转换任务（第 3 条）的 Markdown、HTML、TXT 与旧版 DOC；文档的图片不去取 | 代理 |
| `agent/T033-convert-docs` | 第 4b 片：转换任务的 DOCX 与 PDF；依赖 `mammoth`、`pypdf` | 代理 |
| `agent/T033-upload` | 第 5a 片：命令栏存文件（本地检查、逐个上传与进度、被拒绝的文件进预览、草稿带着附件）；两个文案目录删去 `command.hint.files` | 人合并（文案目录） |
| `agent/T033-file-receipts` | 第 5b 片：回执里文件项的警告文案、阅读器“原文”视图下载原文件 | 代理 |

以后的片：端到端。

## 第 2 片（2a、2b）审核以前的检查

在 `940d98f`（工作区干净）：

- `tests/security/test_uploads_api.py` 27 个通过（`-W error`，真实 PostgreSQL 与测试自己目录里的对象存储）；`tests/contract`、`tests/unit` 1439 个通过；`tests/integration/test_storage.py` 39 个通过；`tests/security/test_assets_api.py` 与 `test_uploads_api.py` 67 个通过。
- `ruff check`、`ruff format --check`、`mypy`（177 个文件）通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- 解析速度：25 MiB 的文件部分按 64 KiB 一块喂给解析器，随机字节、`\r\n-` 与 `\r\n--` 反复的内容、全是同一个字节的内容，整体都在 0.05 秒以内，最慢的一块 6.6 毫秒：在事件循环里解析，不另开线程。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s2.py`（SHA-256 `3cbddf16dbf4b82c8f536862acf8cbf6c9e7885e175f8deeb7dde31c1dd8c68c`）有 27 个变异体，每个去掉一条规则（路由：声明长度过大不读、存以前再确认凭据、只认 `upload`、认不出的类型 415、隔离的 409、客户端断开、413 的 `details`、认证事务在读请求体以前结束；解析：请求体按收到的字节计、文件的上限、最后的边界、重复的部分、文件名、空文件、`purpose` 的长度、文件名的路径与控制字符；类型：PDF 不信文件名、NUL 不是文本、HTML 看内容、PDF 头在前 1024 字节、DOCX 的条目数、ZIP64 的条目数、只有 ZIP 不是 DOCX；暂存：已有 `available` 的不改、`deleted` 的按这次的名字、新行是 `staged`），每个只跑对应的测试文件（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s2-mutants-940d98f.log`（SHA-256 `10b347ff7748a02b67a7568871e030a45f3192efd92e88434e813f2b0c4b1eff`）：未变异 136 个通过；27 个全部被杀。

## 第 3 片（存入文件）审核以前的检查

`agent/T033-save-files`：ADR-083 第 2 条按实现写定（`9f805ae`），`createIngestion` 与 `previewIngestion` 的 `asset_ids`、文件项建文档与排转换任务、回执的文件项（`9174732`），清单（`0d042b3`）。

- 在 `0d042b3`（工作区干净）按门禁的范围分开跑：`tests/unit` 与 `tests/contract` 1449 个通过；`tests/integration` 393 个通过；`tests/security` 2365 个通过；三次退出码都是 0（`-W error`，真实 PostgreSQL）。输出 `reports/runtime/t033-mutants/t033s3-related.out`（SHA-256 `a9681564ad2669e3fbd08cea2f9c6882e74f0d8e00dd833d532544b5304c95e1`）。
- 第一次变异测试（`0d042b3`，日志 `t033s3-mutants-0d042b3d.log`，SHA-256 `9cd980c8929aabec24a0e0b4a783fe8b494122f14bb85e1285e51c85b2543e7d`）：24 个里 1 个存活、1 个无效。存活的是“去掉请求检查里的写两次”：持有幂等键的请求查文件时，写两次的文件查到的比写的少，与找不到的同样 422，那一条是多余的；已删去（`9e91dd1`），ADR-083 第 2 条照此改写（`5a2c12b`），变异体改成去掉文件检查里的这一条。无效的是“不排转换任务”：替换以后语法错误，测试是因为导入失败才失败，不算杀死；改成把调用换成什么都不做的函数。
- 修复以后（`9e91dd1`）：`tests/unit` 与 `tests/contract` 1449 个通过；`test_save_files.py`、`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_uploads_api.py` 153 个通过；两次退出码都是 0。输出 `reports/runtime/t033-mutants/t033s3-fix-related.out`（SHA-256 `fca8de18ff18b3f98eef4981cc9dbc149e68a055812ed4bbe7af2525f5ba1ece`；跑在提交以前、改动与提交相同的工作区上）。`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s3.py`（SHA-256 `94d061263cec7ef23893289c937fafba2c704eec0d61ba25a825b7ee3774ec0a`）有 24 个变异体，每个去掉一条规则（检查：写两次、找不到、隔离或删除、抓取的原件、合计超过 100 MiB 与恰好 100 MiB、`details.limit`、预览照做检查；存入以后文件 `available`；项的次序；回执在第一个任务以前的文件项；预览里文件旁的文字不单独成项；预览里存过的文件是 `existing`、令牌看不到标题；文件行锁；存过的文件合并；文件不在了只让它那一项失败；只有文件时文字是备注；排转换任务；`ai_policy`；文档指向文件；标题的三条规则），每个只跑对应的测试（`-x -W error`）。在 `9e91dd1`（工作区干净）：未变异 23 个通过；24 个全部被杀。日志 `reports/runtime/t033-mutants/t033s3-mutants-9e91dd1a.log`（SHA-256 `4c72e24223b2d627e941fe65236440300eab79b06fe7c88b08311a87161eb628`）。

## 第 4a 片（转换任务：Markdown、HTML、TXT、旧版 DOC）审核以前的检查

`agent/T033-convert`：ADR-083 第 3 条按实现写定（`060a7d3`），转换任务 `app/converting.py`、子进程里的 `app/content/convert.py` 与三个入口、文件项的结束与失败到底、文档的图片不去取（`d6a72c3`），清单（`fa6aa4c`），补的用例（`987178a`）。DOCX 与 PDF 在第 4b 片；在那以前这两种文件的转换任务按“没有转换器”失败，项 `FILE_UNREADABLE`（原件照样可以下载）。

- 在 `fa6aa4c`（工作区干净）按门禁的范围分开跑：`tests/unit` 与 `tests/contract` 1449 个通过；`tests/integration` 393 个通过；`tests/security` 2394 个通过；三次退出码都是 0。输出 `reports/runtime/t033-mutants/t033s4a-related.out`（SHA-256 `6a88c14580fe672581f2da4dad4c16ddc567d42068475ed7c1d65b9f71d005a8`）。
- `987178a` 只加用例（转换期间文档变了不写版本；写回先锁存入再锁文档；子进程的块数上限在编号以前、U+0000、不是 UTF-8）：在它上面（工作区干净）`tests/security/test_convert_job.py` 与 `tests/unit` 1339 个通过，退出码 0，输出 `reports/runtime/t033-mutants/t033s4a-tests.out`（SHA-256 `b22ba88ae9e3ee44cff4226d9cff110e2ed1ea8473bc69c5afb65bdb85ae74a1`）。`ruff check`、`ruff format --check`、`mypy`（182 个文件）通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s4a.py`（SHA-256 `be3e1017f746250177863edd9f64640376216ebbe5e5e920d52c89e2d676f25e`）有 30 个变异体，每个去掉一条规则（转换任务：结构任务、来源 artifact、设为当前版本、语言、版本的标题是文件名、DOC 不进子进程、超时与存储不可用重试、回答的键与警告的类型、已有正文与不再是文档的不转换、写回时再看文档、先锁存入、租约丢失；文件项：失败到底的 `FILE_UNREADABLE`、之后转出来的换掉它、存入状态重算、警告写入；文本：空行、三种行尾、两头空白、BOM、U+0000、块数在编号以前的上限、一行的上限；没有自己的地址；HTML 的入口；文档的图片任务不排、`refreshResource` 不排），每个只跑对应的测试（`-x -W error`）。在 `987178a`（工作区干净）：未变异 19 个通过；30 个全部被杀（都是断言失败，没有导入或语法错误）。日志 `reports/runtime/t033-mutants/t033s4a-mutants-987178a2.log`（SHA-256 `dd309e48ed7561176dce6dc1a45a8e28282b77e834e8a1461ddb02f168ec9224`）。
- 没有变异的一条：文件项结束只改 `processing` 的项（`END_FILE`）。撤销在同一个事务里把项与它的转换任务一起取消，取消了的任务不能重试（`admin_job_action` 只重试 `failed` 的），能写回的转换遇不到撤销结束了的项；去掉这个条件在能到达的状态里与原来相同（与抽取任务的 `END_FETCH` 一样留着它防万一）。

## 第 4b 片（转换任务：DOCX、PDF）审核以前的检查

`agent/T033-convert-docs`：ADR-083 第 3 条补写 DOCX 与 PDF（`3c90d9d`），子进程里的 `file_docx`（先只读中央目录查 ZIP：条目数、合计、压缩比、条目名；Mammoth 不开外部文件、不用文件自带的样式表，图片不留、有图片时警告 `PARTIAL_MEDIA`）与 `file_pdf`（pypdf；加密的 `PDF_ENCRYPTED`、平均每页不到 20 个非空白字符的 `PDF_NO_TEXT`，都是项成功、文档留在 `partial`、原件可下载；按页、按空行分段，段内的行按 CJK 规则相接，来源是页码；警告 `CONTENT_REVIEW_REQUIRED`），新的生产依赖 `mammoth` 1.13.0 与 `pypdf` 7.1.0（`95a5a04`），清单（`e2a6678`），补的用例（`b7455f6`：文件自带的样式表不用）。

- 在 `e2a6678`（工作区干净）按门禁的范围分开跑：`tests/unit` 与 `tests/contract` 1476 个通过；`tests/integration` 393 个通过；`tests/security` 2412 个通过；三次退出码都是 0。输出 `reports/runtime/t033-mutants/t033s4b-related.out`（SHA-256 `b5d94abe11b8b5ab90bbb3f283a9a5ab611886545fd0b019fb825e57b0567071`）。`ruff check`、`ruff format --check`、`mypy`（182 个文件）通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- `b7455f6` 只加用例：在它上面（工作区干净）`tests/security/test_convert_job.py` 与 `tests/unit` 1378 个通过，退出码 0，输出 `reports/runtime/t033-mutants/t033s4b-tests.out`（SHA-256 `93854fb72a27381560cb9f9b7eeb35393350ff8a7dd5cd417515d8d9485a7ed4`）。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s4b.py`（SHA-256 `b452ef9bc8513134d621db4f6c91129cc701363d4e11940b4f5b0de195b0b25c`）有 21 个变异体，每个去掉一条规则（ZIP：不查、条目数、合计、压缩比、反斜杠当分隔符、绝对路径、盘符、`..`，以及把名字里任意位置的 `..` 都当越界（过严）；DOCX：入口、图片的警告、文件自带的样式表；PDF：入口、加密、不支持的项按失败处理、没有字的下限、下限按平均而不是每页、来源里的页码、排版要检查的警告、CJK 相接、只有空白的行也分段），每个只跑对应的测试（`-x -W error`）。在 `b7455f6`（工作区干净）：未变异 27 个通过；21 个全部被杀（都是断言失败，没有导入或语法错误）。日志 `reports/runtime/t033-mutants/t033s4b-mutants-b7455f60.log`（SHA-256 `74604b5d563fc72422b1b9fcd1132c84bd524ef10ca5d3e97514e713855d0a82`）。
- 没有写变异体的两条：`external_file_access=False` 与外部实体。前者在 `convert_image` 不打开任何图片时是等价变异（外部的图片只在打开时才读），留作第二道防线；后者是 Mammoth 自己的 XML 解析（用例 `test_a_docx_file_s_external_entity_is_not_read` 验它不解析外部实体），不是本片的代码。

## 第 5a 片（命令栏存文件）审核以前的检查

`agent/T033-upload`：ADR-083 第 5 条按实现写定（`a0250c0`：上传期间命令栏拿着输入与附件、进度在提示行，每种回答的意思，预览里被拒绝的文件，草稿带着附件），实现与用例、两个文案目录删去 `command.hint.files`（`0b5aebd`），清单（`11d8389`），补的用例（`3fb2b09`：被隔离与空文件、429、草稿的附件何时回来）。

- 在 `3fb2b09`（工作区干净）：网页的全部用例 894 个通过，退出码 0，输出 `reports/runtime/t033-mutants/t033s5a-web.out`（SHA-256 `1ad669b0a191efefac79cd6b6cef36e9a97a0ffad33f3290c4f235e268ac9f15`）。改动以前的两个用例照新行为改写：`home.test.tsx` 拖入文件回车以后提示没能上传（那里的替身不收上传）；`receipts.test.tsx` 偏好未到时带附件回车立即上传、移除附件就放弃。原来“带附件回车什么都不发”的用例删去（行为按 ADR-083 改了，`uploads.test.tsx` 验新的行为）。`tsc`、`eslint`、`prettier --check` 通过；`tests/contract` 146 个、`tests/unit` 1330 个通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s5a.py`（SHA-256 `19de5e5afc4d2464412bb4a42ed4259b8cd5ac95712e3be44d9c098add98802b`）有 24 个变异体，每个去掉一条规则（三个上限各一、命令栏截到 20 个；同时发全部上传、不显示进度、`purpose`、表单按 JSON 的类型发、没有时限、413 的原因、409 与 422、没回答不说、没回答当成不支持、同样的字节存两次、只有文件时发空文字、栏变了不放弃、再按回车重新开始；被拒绝的直接存入、文件不计入项数、没有可存的也去预览、确认按钮可用、“不支持”的数；草稿的附件不回来、只有文件的回执没有标题），每个只跑 `uploads.test.tsx`。在 `3fb2b09`（工作区干净）：未变异全部通过；24 个全部被杀。日志 `reports/runtime/t033-mutants/t033s5a-mutants-3fb2b098.log`（SHA-256 `e04970d35fbe274d869ffcc14a3f50eee6d34c4be5e845e72d594469400343b3`）。

## 第 5b 片（回执的警告、阅读器的下载）审核以前的检查

`agent/T033-file-receipts`：ADR-083 第 5 条补写回执与阅读器（`817fbe8`），实现与用例（`f37f9dd`），清单（`ad9d6aa`）。

- 在 `ad9d6aa`（工作区干净）：网页的全部用例 896 个通过，退出码 0，输出 `reports/runtime/t033-mutants/t033s5b-web.out`（SHA-256 `300b8f330f35698ca5b9ede35f0250ecf0d9d9ae283e1b7436a28f1a9a73c1a5`）。`tsc`、`eslint`、`prettier --check` 通过；`verify.py --write-manifest`、`gen_docs.py --check`，docs、reference、design、manifest PASS。
- 变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s5b.py`（SHA-256 `00504a659baf69fac302a4de723b0b591b22dc90de636afaa4b053acd1d2230a`）有 6 个变异体（不说警告、只看第一个警告；上传的文档说没有原文、没有下载链接、链接打开而不是下载、有地址时只给下载），每个只跑对应的用例文件。在 `ad9d6aa`（工作区干净）：未变异全部通过；6 个全部被杀。日志 `reports/runtime/t033-mutants/t033s5b-mutants-ad9d6aae.log`（SHA-256 `a4685e6e8d307ff470364b84a2bf2f2aa82f4d509e3d458b56fbbf460d92f494`）。
