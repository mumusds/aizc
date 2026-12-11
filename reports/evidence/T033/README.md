# T033 证据：上传文件（ADR-083）

T033 按 ADR-083 分片做，每片一个分支，叠在前一片上：

| 分支 | 内容 | 合并 |
| --- | --- | --- |
| `agent/T033-contract` | ADR-083 与合同（`Resource.original_asset_id`、14 条文案、依赖 `python-multipart`、`mammoth`、`pypdf`）；第 1 片并在这里（合同第 2 轮 R2-01） | 人合并（合同） |
| `agent/T033-original` | 第 1 片：`getResource` 的 `original_asset_id`（第 4 条）；已并进合同片（`2779e26`），不再单独合并 | 不合并 |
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

## 端到端片（拖入文件存成笔记）审核以前的检查

`agent/T033-e2e`：`tests/e2e/uploads.spec.ts`（ADR-083 验收的最后一条）与 `tests/e2e/files.ts`（测试里现做的文件：DOCX 是不压缩的 ZIP，里面是 WordprocessingML；PDF 有两页 Helvetica 的行；PNG 是一个像素，字节都在代码里看得到），`tests/e2e/backend.py` 加账号 `uploads` 与转换任务的处理器（与 worker 进程相同，每个文件在自己的子进程里转换），`5d52674`。

用例：在命令栏拖入 MD、DOCX、PDF 与一个 PNG，按回车。检查以下几点：

- 四个文件逐个上传，前一个回答了才发下一个；PNG 回 415。
- 预览请求只带三个文件的 id，按拖入的次序，不带 `input_text`。
- 预览的四个数是 3、0、0、1。PNG 一行标“不支持”和“这种文件存不了”，另外三行是“笔记”，标题是文件名去掉扩展名。
- 确认以后，存入请求只带那三个 id，不再上传。
- 回执三行都是“笔记”，转换完都是“完成”，PDF 一行说“已保留原文件，排版需检查”。
- 从回执逐行打开阅读器：标题对；正文里有文件写的那一句，PDF 两行连成一段、中间一个空格。
- 在“原文”视图点“下载原文件”：链接是 `/api/v1/assets/<上传回的 id>`，下载的文件名是拖入时的名字，字节与拖入的相同。

- 整个 G4（`npx --no-install playwright test -c tests/e2e/playwright.config.ts`，即 `npm run test:e2e` 的入口）在 `5d52674`（工作区干净）：三个引擎共 217 个通过，退出码 0，9.9 分钟。日志 `reports/runtime/t033-mutants/t033e2e-all-5d52674.out`（SHA-256 `0869395c41ed88cde19bc95799bcaed4b36d16d7dcc84cec983cde2ff6061bc4`）。
- `uploads.spec.ts` 单独在三个引擎各跑一次：3 个通过，退出码 0。这次是在提交 `5d52674` 以前跑的，当时工作区里的内容就是后来提交的内容。输出 `reports/runtime/t033-mutants/t033e2e-run1-5d52674.out`（SHA-256 `d81e3fcce3f93c6882e8dd63ff67e6bedacbc1b37574eaab24111d1e32bfaa04`）。另外几项检查：`tsc -p tests/e2e`、`eslint`、`prettier --check` 通过；`ruff check`、`ruff format --check` 通过；`tests/unit/test_e2e_holds.py` 2 个通过。
- 变异测试：脚本是 `reports/runtime/t033-mutants/mutants-t033e2e.py`（SHA-256 `06afe578d502e5bdae100397e2fa3589472e8a4e675e3084103b9cec756ccc39`），共 11 个变异体，每个去掉一条规则：
  - 拖入只留第一个文件；
  - 同时发全部上传；
  - `purpose` 不是 `upload`；
  - 415 当成没有回答；
  - 只有文件时也发文字；
  - 被拒绝的文件不进预览、直接存入；
  - 预览不显示“不支持”的数；
  - PDF 不转换；
  - 回执不说文件的警告；
  - 阅读器没有下载链接；
  - 下载的文件没有原来的名字。

  每个变异体在 Chromium 里跑一次 `uploads.spec.ts`。每次运行，配置里的 web 服务器都带着变异体重新构建；后端从这个工作区的代码启动。在 `5d52674`（工作区干净）：未变异的通过，11 个全部被杀。日志 `reports/runtime/t033-mutants/t033e2e-mutants-5d52674.log`（SHA-256 `cfa9b6e544af345ee234521beb717f38224b38b2307530c5ce224c85108de255`）。
- 一个没查明的现象：“同时发全部上传”这个变异体在批量运行里，是因为等预览的请求超时才失败的，不是被次序断言抓住的；也就是说，那次有上传没有得到回答。那次运行没有留下服务器输出。我把这个变异体单独重跑了三次，三次都是四个上传都回答了，由次序断言杀掉（`t033e2e-parallel-rerun1.out`、`-rerun2.out`、`-rerun3.out`，SHA-256 依次是 `ffa99c1ea82db2348ff3aa515fa276b630908d67d28520bc7a7c6794cb6280cf`、`1f965be43b208c2ac8168e71e6f8b8bb3cc4620e51139f02ddbc61f1f9750712`、`5bfbeee7bbb142cd8a5625fb94b40527a8e64d7066ead3f6ffb6c0c1aeaaa80d`）。又用一次性的探测用例（没有入库）在同一会话里并发上传 160 次，4 个一组，全部 201。产品的命令栏是逐个上传的，碰不到这种情况；两个标签页同时上传才会碰到。这一条记为后续待办：在真实服务器上测并发上传。

## 合同审核第 1 轮以后的修改（第 2 片）

合同第 1 轮审核（`reports/evidence/T033/review-contract.md`）的 R1-02、R1-08、R1-09 落在第 2 片：

- `agent/T033-parse`（`ac2bb4c`、`d121e3a`、`7c7a278`）：DOCX 的中央目录按结尾记录（或 ZIP64 记录）写的位置与长度逐条读，每条只读头与名字，不再交给 `zipfile`；条数多于 10,000 的不读，读到的与结尾记录不一致就停（多一条、少一条、目录占的字节不同、目录在结尾记录之后、条目的签名不对、超出文件）。只解压 `[Content_Types].xml`（目录写的大小与解出的都至多 1 MiB，解压按上限截断），它要写明 `/word/document.xml` 是 Word 的主文档（`Override`，部件名与类型都不分大小写，与 OPC 相同）；`.docm` 等别的包类型 415。旧版 DOC 要是复合文档、目录里有名为 `WordDocument` 的流：文件头、DIFAT、FAT、目录扇区链按格式读，列出的 FAT 扇区都要在文件里、不重复，FAT 够用以后不再读，链有环、越界的停下；旧版 Excel、PowerPoint 与只有签名的 415。`storage.stage`：已有 `staged` 或 `available` 的行保留第一次上传的文件名与类型，只有 `deleted` 的行按这次的改写。测试里的复合文档由 `tests/compound_files.py` 现做。
- `agent/T033-route`（`9846f7d`）：`uploadAsset` 的用例改用真正的 DOCX 与 DOC；`.docm`、XLSX、旧版 Excel、PowerPoint、只有签名的复合文档 415；同样的字节以别的名字再上传，回同一个 id，文件名与类型是第一次的。

在 `9846f7d`（工作区干净）：`tests/unit` 与 `tests/contract` 1500 个通过；`tests/integration/test_storage.py` 39 个通过；`tests/security/test_assets_api.py` 与 `test_uploads_api.py` 72 个通过（都带 `-W error`，真实 PostgreSQL 17）；`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s2a-r1.py`（SHA-256 `676725c532b31186daa8912900a51774ae5eaafadc6353a6fcccb2a2a7735576`）有 30 个变异体，每个去掉这次加的一条规则（DOCX 的目录：条数上限、目录在结尾记录之后、读过条数、条目签名、条目超出目录、少于条数、ZIP64 的条数、指向不存在的 ZIP64 记录；`[Content_Types].xml`：加密、1 MiB、解压不设上限、本地头的签名、压缩方法、解出的大小、坏的压缩流、主文档的类型、部件名与类型的大小写、不读它、`word/document.xml` 必须有；DOC：任何 OLE2 都算、扇区大小、DIFAT 链的环与越界、不读 DIFAT、FAT 扇区越界或重复、目录链的环、目录链越界、`WordDocument` 是存储不是流；暂存：`staged` 的行被改写、`deleted` 的行不回到 `staged`），在 `7c7a278`（工作区干净）每个只跑对应的测试文件（`-x -W error`，目录链有环的那个靠 180 秒超时杀掉）。日志 `reports/runtime/t033-mutants/t033s2a-r1-mutants-7c7a278.log`（SHA-256 `2d7b1448d211c688a62e9106439e7486cbfd5979a0fdd3b00e2c3320e20b98e8`）：未变异 169 个通过；30 个全部被杀。第一次跑（`d121e3a`）有两个活下来：本地头签名的用例把签名改在了整个文件的开头（文件因此不再以 `PK` 开头，不是这条规则拦下的），改成在不是第一个的条目上改；FAT 扇区数的检查在 FAT 读法改严以后已经多余（列出的扇区越界或重复就停），删掉。

## 合同审核第 1 轮以后的修改（第 3 片）

合同第 1 轮审核的 R1-01、R1-04、R1-05、R1-07 落在第 3 片（`agent/T033-save-files`，`b525d12`、`91cf5fe`）：

- R1-04：文字里的链接数加文件数（项数）至多 200（`batch_max_items`），与链接数的检查在同一处、在文件的其他检查以前；多了 422，`details.fields` 是写了的 `body.asset_ids` 与 `body.input_text`，`details.limit` 是 `batch_max_items`。`createIngestion` 与 `previewIngestion` 都照做（同一个 `_check`）。
- R1-07：`options.link_extract` 不是 `none` 时带文件的 422（字段 `body.asset_ids`）：按行把文本附件拆成链接是 T049 的，它做出来以前不把这样的文件当笔记存。用例取 `contracts/examples.json` 的 `command_open_source_with_link_file`；同样的请求 `link_extract` 是 `none` 时照常存入，只有文字、没有文件的 `/开源` 照常预览与存入。
- R1-01：文件合并进还没有内容版本的文档时，这一项也排一个转换任务（载荷与去重键照常，用这一项）；项照旧是 `duplicate`。先建文档的那次存入被撤销、它的转换任务随之取消以后，文档仍由这一项的任务转出来（转换任务的那一片有完整的用例：先合并、再撤销、最后只有一个版本）。已有内容版本的不再排。
- R1-05：文件的合并与链接一样用 `pipeline.merged_policy`；补了用例：`remote_allowed` 再存 `local_only`、`local_only` 再存 `remote_allowed` 都是 `local_only`，`remote_allowed` 再存 `disabled` 是 `disabled`。

在 `91cf5fe`（工作区干净）：`tests/unit` 与 `tests/contract` 1510 个通过；`tests/security/test_save_files.py` 24 个通过；`ruff check`、`ruff format --check` 通过。在 `b525d12`（只差 `91cf5fe` 加的一条断言）：`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_generated_content_api.py`、`test_cancel_retry_api.py` 226 个通过，`mypy`（179 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s3-r1.py`（SHA-256 `abc45efbcb528978b81b506a4438db1dfacee33d7f483eb07a39583627907db4`）有 7 个变异体（文件不算进项数、限额的字段只写文字、带文件的链接清单照收、没有文件的链接清单也拒、合并进没有正文的文档不排任务、有正文的也排、合并不改 AI 策略）。第一次在 `b525d12` 跑（日志 `t033s3-r1-mutants-b525d12.log`，SHA-256 `d030d3cfa13382e8ddaad0ad43611dbb43dea1446d6d8d77e33d993f2777132b`），“没有文件的链接清单也拒”活下来：没有用例说只有文字的链接清单照收，`91cf5fe` 补上。在 `91cf5fe`（工作区干净）：未变异 121 个通过，7 个全部被杀，日志 `reports/runtime/t033-mutants/t033s3-r1-mutants-91cf5fe.log`（SHA-256 `142fcb0347345176423b8a20b8d8396b54f8e0f44aac7437297c530f942929fb`）。

## 合同审核第 1 轮以后的修改（第 4a 片）

合同第 1 轮审核的 R1-03 与 R1-01 的转换一侧落在第 4a 片（`agent/T033-convert`，`31e4b11`、`f5d7ff5`；先合并了第 3 片的修改 `9730e88`）：

- R1-03：转换任务因文件不在（隔离、删除，`original_unavailable`）或字节与哈希不符（`original_corrupt`）失败到底时，这一项 `failed`、错误码 `ITEM_FAILED`（回执上是它的警告），存入的状态随之（只有这一项时 `failed`）：原件已经下载不了，不说“已保留原文件”。别的失败照旧是 `succeeded` 加 `FILE_UNREADABLE`。管理员重试这个任务、转出来以后，这一项回到 `succeeded`、带这次的警告，存入按各项重新算状态（`REOPEN_SAVE` 现在也从 `failed` 重开）；存入已撤销的不动。文件不再 `available` 时阅读器不给原件（`original_asset_id` 为 null）；字节坏了的仍给（读的时候才查出来，ADR-051）。
- R1-01：先合并、再撤销先建文档的那次存入：撤销的项 `cancelled`、它的任务取消，文档留在资料库，由合并那一项的任务转出来，只有一个版本，那一项仍是 `duplicate`；文档已经转出来以后再合并不排任务；合并那一项的任务因原件不在而失败也不改它的项。
- 测试里的旧版 DOC 改用 `tests/compound_files.py` 做的真正的复合文档（只有签名的那种现在上传时就是 415）。

在 `31e4b11` 提交以前、改动与提交相同的工作区上：`tests/unit` 与 `tests/contract` 1515 个通过；`test_fetch_job.py`、`test_cancel_retry_api.py`、`test_save_files.py`、`test_ingestions_api.py` 274 个通过；`mypy`（183 个文件）、`ruff check`、`ruff format --check` 通过。在 `f5d7ff5`（工作区干净）：`tests/security/test_convert_job.py` 37 个通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s4a-r1.py`（SHA-256 `dac4b943823a08fa944ab96f86aaba009b80aed450b8b8cd25dbb75dbd1e91d4`）有 7 个变异体（原件不在仍算读不出、转出来也不恢复失败的项、恢复以后存入的状态不动、`failed` 的存入不重开、已撤销的存入的项也恢复、不论项的状态都改成失败、项失败以后存入不重算），在 `f5d7ff5`（工作区干净）每个跑 `tests/security/test_convert_job.py`（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s4a-r1-mutants-f5d7ff5.log`（SHA-256 `fbec1fe1b3676d7173ff0c39ebfff4a1f8b4ce4f8f460ea19c91990b26f2ad2e`）：未变异 37 个通过；7 个全部被杀。

## 合同审核第 1 轮以后的修改（第 4b 片）

合同第 1 轮审核的 R1-06 落在第 4b 片（`agent/T033-convert-docs`，`f9e6a52`；先合并了第 4a 片的修改 `c56fc5b`）：PDF 只有在全部页面都没有非空白字符时（NUL 先去掉；没有页面的也算）才是 `PDF_NO_TEXT`；取得出字就转成正文，字再少也是，项照样带 `CONTENT_REVIEW_REQUIRED`。原来按每页平均 20 个字的门槛（`PDF_CHARS_PER_PAGE`）去掉了。用例：只有一个词的单页 PDF、文字页加空白页的 PDF 都转出来（空白页没有段落）；只有空白的、只有 NUL 与空白的是 `PDF_NO_TEXT`。

在 `f9e6a52` 提交以前、改动与提交相同的工作区上：`tests/security/test_convert_job.py` 56 个通过；`tests/unit` 与 `tests/contract` 1537 个通过；`mypy`（183 个文件）、`ruff check`、`ruff format --check` 通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s4b-r1.py`（SHA-256 `61ca4fa7338a2efb9a56053db322d1342b7517ba275ac5f1deda35626753b0b2`）有 5 个变异体（没有字也转、回到每页 20 个字、NUL 算字、空白算字、每页都要有字），在 `f9e6a52`（工作区干净）每个跑 `tests/security/test_convert_job.py` 里名字带 pdf 的用例（`-x -W error -k pdf`）。日志 `reports/runtime/t033-mutants/t033s4b-r1-mutants-f9e6a52.log`（SHA-256 `6c3622e519598424244dee23be7b7cce60ab942c4567f789d2a8cab2dab1a2d9`）：未变异 9 个通过；5 个全部被杀。

## 合同审核第 2 轮以后的修改（第 2b 片）

合同第 2 轮审核（`reports/evidence/T033/review-contract.md`）的 R2-08 落在第 2b 片（`agent/T033-route`，`aaafdda`）：同样的字节已作为别的类型存过（抓取保存网页时的 WARC，`application/warc`）时，`storage.stage` 按 R1-08 保留第一次的类型，这一行不是能存入的上传；上传 415（`unsupported_media_type`），行照旧（类型、状态、文件名不变）。用例：先以 WARC 的类型存下一份字节，再把同样的字节当 Markdown 上传。

第 1 片（`getResource` 的 `original_asset_id`）按 R2-01 并进了合同片（`2779e26`）：合同要求的字段与填它的代码一起进 main。`agent/T033-original` 不再单独合并，第 2a 片直接叠在合同片上。

在 `d17f002`（合并了合同片的第二部分 `d1dfa30` 以后，工作区干净）：`tests/unit` 与 `tests/contract` 1500 个通过；`tests/security/test_uploads_api.py`、`test_assets_api.py`、`test_resource_api.py` 79 个通过（都带 `-W error`，真实 PostgreSQL 17）；`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s2b-r2.py`（SHA-256 `d1168b1fd0f87ba767e6d3719b174ff57e565c6e8f881350c218af85c52970b9`）有 1 个变异体（已存为别的类型的字节当上传收下），在 `d17f002`（工作区干净）跑 `tests/security/test_uploads_api.py`（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s2b-r2-mutants-d17f002.log`（SHA-256 `1438a213b72c01b0b517387696b6791fd200578c028e3dd506ec55109071fe5e`）：未变异 33 个通过；1 个被杀。

## 合同审核第 2 轮以后的修改（第 3 片）

合同第 2 轮审核的 R2-02、R2-04 落在第 3 片（`agent/T033-save-files`，`7671d50`；先合并了第 2b 片的修改 `3ef2834`）：

- R2-02：`command` 是 `contracts/commands.json` 里把文件当链接清单的命令（`/开源`、`/网页`：`ingestions.LINK_LISTS`）时，带文件的请求 422（`body.asset_ids`），不论 `options.link_extract`；命令栏发 `/开源` 不带 `link_extract`，第 1 轮只看 `link_extract` 的检查拦不住它。两个命令各一个用例。
- R2-04：文件合并进还没有内容版本的文档时，这一项先是 `processing`（不是 `duplicate`；同一个文件的两次存入同时处理时，后一次也是），它的转换任务的载荷带 `merged: "yes"`（`pipeline.MERGED`）；任务结束时按转换的结果结束这一项（转换任务的那一片），存入的回执因此有这次转换的警告或失败。已有内容版本的照旧 `duplicate`、不排任务。

在 `7671d50` 提交以前、改动与提交相同的工作区上：`test_ingestions_api.py`、`test_ingestion_preview.py`、`test_generated_content_api.py`、`test_cancel_retry_api.py` 226 个通过；`ruff check`、`ruff format --check`、`mypy`（179 个文件）通过。在 `3ef2834`（工作区干净）：`tests/security/test_save_files.py` 26 个通过，`tests/unit` 与 `tests/contract` 1510 个通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s3-r2.py`（SHA-256 `7b884216482d3c3e6166caeeedb4a28ce8697a6e96cce51da5501fffee491d28`）有 3 个变异体（链接清单命令的文件存成笔记、合并的项一开始就是 `duplicate`、合并排的任务不带 `merged`），在 `3ef2834`（工作区干净）每个跑 `tests/security/test_save_files.py`（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s3-r2-mutants-3ef2834.log`（SHA-256 `57d905e9cbd8ba87c9ef1578ab745fcea18a25f532a44efeb13c2bf5d6d011f2`）：未变异 26 个通过；3 个全部被杀。

## 合同审核第 2 轮以后的修改（第 4a 片）

合同第 2 轮审核的 R2-03、R2-04、R2-07 落在第 4a 片（`agent/T033-convert`，`d675db1`；先合并了第 3 片的修改 `2b2689b`）：

- R2-03：写回时先锁存入，再 `FOR SHARE` 读文件的行（`converting.HELD`；与第一次存入先锁文件、再锁文档的顺序一致），再锁文档。文件已不是 `available`，或 `sha256` 已不是读到的那份（`converting.held`），就不写版本、不排结构任务，这一项按原件不可用失败（`pipeline.fail_file`：`failed`、`ITEM_FAILED`）。旧版 Word 文件（`DOC_LEGACY`，保留不读）的写回也先查文件。用例：子进程读完以后文件被隔离、`sha256` 变了，各一个；旧版 Word 文件在写回以前被隔离。
- R2-04：合并进来的项（任务带 `merged`）与新文档的项一样由它的任务结束：转出来、文档已有正文、`FILE_UNREADABLE`、`DOC_LEGACY` 都带各自的警告，成功时是 `duplicate`；原件不在就 `failed`，管理员重试转出来以后回到 `duplicate`（`RECOVERED`）。用例：先撤销建文档的那次存入，合并的项因原件被隔离失败、恢复以后重试成为 `duplicate`；旧版 Word 文件的警告；子进程拒绝的文件（`FILE_UNREADABLE`）；两次存入都排了任务，第一个转出来，第二个 `duplicate`、没有警告、只有一个版本。
- R2-07：`getIngestion` 读文件项的转换任务（去重键 `convert:<项>:<sha256>`），按它的状态显示这一项，与抓取、抽取一样（`fetching_now`）：管理员取消排队中的任务，回执显示已取消、存入 `partial`；取消正在跑的任务，租约已失，晚到的写回什么也不写（没有版本，文档仍是 `partial`）。

在 `d675db1`（工作区干净）：`tests/security/test_convert_job.py` 45 个通过；`test_save_files.py`、`test_ingestions_api.py`、`test_cancel_retry_api.py`、`test_fetch_job.py`、`test_extract_job.py` 323 个通过；`tests/unit` 与 `tests/contract` 1515 个通过；`mypy`（183 个文件）、`ruff check`、`ruff format --check` 通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s4a-r2.py`（SHA-256 `0d671e0d725cf9ca9aa7ac3bc6794f775c894f80d9b856d47d9d1f34711f8c25`）有 10 个变异体（写回不再查文件、只查状态不查哈希、保留不读的写回不查文件、旧版 Word 文件的写回不给文件、合并的项成功时记 `succeeded`、`END_FILE` 总记 `succeeded`、恢复总记 `succeeded`、失败到底时不看 `merged`、不读任务的 `merged`、回执不读转换任务），在 `d675db1`（工作区干净）每个跑 `tests/security/test_convert_job.py`（`-x -W error`）。日志 `reports/runtime/t033-mutants/t033s4a-r2-mutants-d675db1.log`（SHA-256 `e28cf0df2a1b2a308aac9eb10ed7c7ebe901c8d06536e60f4d7f7631f4afe066`）：未变异 45 个通过；10 个全部被杀。

## 合同审核第 2 轮以后的修改（第 4b 片）

合同第 2 轮审核的 R2-09 与 R2-03、R2-04 的 PDF 一侧落在第 4b 片（`agent/T033-convert-docs`，`a5faf24`、`9393c50`；先合并了第 4a 片的修改 `0a06e55`）：

- R2-09（J05）：DOCX 里样式是代码的段落（`CODE_STYLES`：`Code`、`Code Block`、`Source Code`、`HTML Preformatted`，按样式名或去掉空格的样式 ID 认），以及全部文字都是等宽字体的段落（`MONOSPACE`，不分大小写），连着的几段成为一个代码块：Mammoth 的样式映射给 `pre` 并以换行分隔，空段落不丢（`ignore_empty_paragraphs=False`），空格与制表符照原样；清洗后是代码块（`raw_code`）。表格的合并单元格成为 `colspan`、`rowspan`。用例：按样式 ID、按样式名（样式 ID 是别的）、按等宽字体的三段代码，带缩进、空行、开头的制表符；夹着一个等宽字体的词的段落仍是段落；一个有横向与纵向合并单元格的表格。
- R2-03：加密或不支持的 PDF（保留不读）的写回也先查文件：子进程读完以后被隔离，这一项失败。
- R2-04：合并进来的项由它的任务结束：加密的 PDF 带 `PDF_ENCRYPTED`，成功时是 `duplicate`。

在 `a5faf24`（工作区干净）：`tests/security/test_convert_job.py` 67 个通过；`test_save_files.py` 与 `test_uploads_api.py` 59 个通过；`tests/unit` 与 `tests/contract` 1537 个通过；`mypy`（183 个文件）、`ruff check`、`ruff format --check` 通过。都带 `-W error`，真实 PostgreSQL 17。`9393c50` 只改了一个用例，改后 `test_convert_job.py` 67 个通过（变异测试的未变异一次）。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s4b-r2.py`（SHA-256 `2fda71538cfdcc4b695c18799f7807cfb5f982bd9d40262c9c8ac5d4f2ddc75b`）有 9 个变异体（不给代码样式映射、等宽字体的段落不算代码、只按样式名认、只按样式 ID 认、丢掉代码里的空行、字体按写法比较、有一段等宽字体就算代码、不支持的 PDF 的写回不给文件、不支持的 PDF 的合并项记 `succeeded`），每个跑 `tests/security/test_convert_job.py`（`-x -W error`）。第一次在 `a5faf24` 跑（日志 `t033s4b-r2-mutants-a5faf24.log`，SHA-256 `2b4a7ad5a6759c65056af5f5a3b9666878f4a9794cb3e2b4abcd7817962f91f9`），“有一段等宽字体就算代码”活下来：用例里没有夹着代码的普通段落，`9393c50` 补上。在 `9393c50`（工作区干净）：未变异 67 个通过；9 个全部被杀，日志 `reports/runtime/t033-mutants/t033s4b-r2-mutants-9393c50.log`（SHA-256 `351af4e9ab8b70a5aaaf2d2acc2f42e4934f6e1c7e7161ce739dc70968abc47c`）。

## 合同审核第 2 轮以后的修改（第 5a 片）

合同第 2 轮审核的 R2-05、R2-06 落在第 5a 片（`agent/T033-upload`，`f5350e3`，然后合并了第 4b 片 `9986fb1`）：

- R2-06：命令栏的本地检查只剩文件数（至多 20）与合计（至多 100 MiB，不算单个超过 25 MiB 的）；单个超过 25 MiB 的文件不上传，在预览里列为那个文件的“不支持”（`batch.unsupported.size`），其余照常上传、存入。合同里的 `command.upload.too_big` 随之去掉（合同片 CONTRACT_B）。用例：一个超大文件加一个小文件，只上传小的，预览列出两项，确认后只存小的。
- R2-05：草稿记下每个文件项来自哪个文件（`itemFiles`，按 `asset_ids` 的顺序；同样的字节两次是第一个文件）。做出或合并了一部分、又有失败的存入，放回失败的链接与失败的文件项的文件；做出的、合并的、上传时被拒的都不放回；都没做出或都没失败的照旧放回原样。用例：回执已知前、都失败、都成功、只有文件失败、链接与文件各失败一个；首页上两个存入（不经预览、经预览且有一个被拒的文件），一个文件做出、一个失败，放回以后命令栏只有失败的那个。

在 `9986fb1`（工作区干净）：网页的测试（`npm test`，`frontend/apps/web`）898 个通过；`eslint`、`prettier --check`、`tsc --noEmit` 通过。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033s5a-r2.py`（SHA-256 `69818580258dce76b2b96b4f5acbd631027abccf7f20e0728b0336e74befc0ec`）有 10 个变异体（超大的文件算进合计、超大的文件也上传、超大的文件不进预览、不放回失败的文件、按全部附件的位置取文件、做出的链接也放回、草稿不记文件项的文件、上传时不记文件项的文件、不经预览存入时不带、经预览存入时不带），在 `9986fb1`（工作区干净）每个跑 `src/uploads.test.tsx`。日志 `reports/runtime/t033-mutants/t033s5a-r2-mutants-9986fb1.log`（SHA-256 `bcf3bb2d905116ce7774f08fc52668d176bece2c49ec7d225df02fc00d3f2c2d`）：未变异的通过；10 个全部被杀。

## 合同审核第 3 轮以后的修改（第 2 片）

合同第 3 轮审核（`reports/evidence/T033/review-contract.md`）的 R3-06 落在第 2 片：

- 第 2a 片（`agent/T033-parse`，`f1df9dd`；先合并了合同片的第 3 轮修改 `4fa4c0f`）：`uploads.sniff` 认定是文本以后，开头 1024 字节（去掉 BOM 与空白，小写）是一张 SVG 图片的（`SVG_START`：可以先有 XML 声明、注释与 `<!doctype svg…>`，然后是 `<svg` 加空白、`/` 或 `>`），不取类型（415，图片归 T048），不论文件名。只是提到 `<svg` 的文本、`<svgs>`、内嵌 SVG 的 HTML 页面、不是 SVG 的 XML 照旧。
- 第 2b 片（`agent/T033-route`，`0814c73`；先合并了第 2a 片 `cb71e24`）：同一张 SVG 以 `.svg`（`image/svg+xml`）、`.txt`、`.md` 上传都是 415（`unsupported_media_type`），库里没有行，对象存储里没有文件。

在 `f1df9dd` 提交以前、改动与提交相同的工作区上：`tests/unit/test_uploads.py` 159 个通过；`ruff check`、`ruff format --check`、`mypy`（176 个文件）通过。在 `0814c73` 提交以前、改动相同的工作区上：`tests/security/test_uploads_api.py` 36 个通过；`ruff check`、`ruff format --check` 通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r3.py`（SHA-256 `37a15dcbfafd361890069a1589c368c37b891a5aa2de164eecbc835dba30d402`，按片分组）。`parse` 组 4 个变异体（SVG 当文本、只认没有序言的 `<svg`、`<svg` 后面不要求空白或 `/`、`>`、开头以外的 `<svg` 也算），在 `f1df9dd`（工作区干净）跑 `tests/unit/test_uploads.py -k svg`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r3-parse.log`（SHA-256 `21f0e5e1208de7ec2e19e0e22ae4f20f210f60ac6efaaeae8382d56b97038413`）：未变异 29 个通过，4 个全部被杀。`route` 组 1 个变异体（SVG 当文本），在 `0814c73`（工作区干净）跑 `tests/security/test_uploads_api.py -k svg`；日志 `mutants-t033-r3-route.log`（SHA-256 `cdb6b1e0955212c028116f4871d9c926b17d6db7b88b4e4d897e5423e1a2e273`）：未变异 3 个通过，被杀。

## 合同审核第 3 轮以后的修改（第 3 片）

合同第 3 轮审核的 R3-04 落在第 3 片（`agent/T033-save-files`，`4d466e4`；先合并了第 2 片的修改 `fb6f014`）：合同保留按 `command` 拒绝带文件的链接清单请求，改写了 `command` 的含义（不只用于审计与统计；两份 OpenAPI 与 docs/07 第 9.3 节在合同片改写）。代码不用改，检查本来就只看 `command` 与 `options.link_extract`；R2-02 的用例加了对照：命令栏构造的同一个请求去掉 `command`（`hints`、`options` 与文件都不变）照常预览（200）、存入（202），文件建成文档。

在 `4d466e4` 提交以前、改动相同的工作区上：`tests/security/test_save_files.py`、`test_ingestion_preview.py`、`test_uploads_api.py` 78 个通过；`ruff check`、`ruff format --check` 通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本同上，`save-files` 组 2 个变异体（按 `hints` 而不是 `command` 认链接清单、不看 `command`），在 `4d466e4`（工作区干净）跑 `tests/security/test_save_files.py -k link_list`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r3-save-files.log`（SHA-256 `a7ef2055d267106b9df2f7bf3f0bd9bec8d0c69b07f98028ae3292bda7453f7e`）：未变异 4 个通过，2 个全部被杀。

## 合同审核第 3 轮以后的修改（第 4a 片）

合同第 3 轮审核的 R3-01、R3-05 落在第 4a 片（`agent/T033-convert`，`76062f7`；先合并了第 3 片的修改 `be642c7`）：

- R3-01：写回的锁序（存入、`FOR SHARE` 的文件、文档）本来就与另一次存入的第一个任务（存入、`FOR UPDATE` 的文件、文档）一致，写反的是 ADR 正文（合同片已改）。加了真实 PostgreSQL 的并发用例：另一个连接锁住文档的行，转换的写回停在文档上（已持有文件的共享锁），同一个文件的第二次存入的第一个任务停在文件上；放开以后两个都提交，只有一个版本，第二次存入的项是 `duplicate`、不排自己的转换任务。把写回改成先锁文档时，第二次存入的任务死锁（`OperationalError`），用例失败。
- R3-05：`pipeline.ORIGINAL_LOST` 加上 `storage_unavailable`：对象存储重试用完仍读不了，这一项 `failed`（`ITEM_FAILED`），文档 `partial`、没有版本，存入 `failed`；存储恢复以后管理员重试转出来，项回到 `succeeded`，存入 `completed`，文档 `ready`。原来的用例（重试用完以后项 `succeeded`、带 `FILE_UNREADABLE`）按新规则改写。

在 `76062f7` 提交以前、改动相同的工作区上：`tests/security/test_convert_job.py`、`test_save_files.py` 72 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本同上，`convert` 组 2 个变异体（存储读不了到底时项仍是 `FILE_UNREADABLE`、写回先锁文档再锁文件），在 `76062f7`（工作区干净）跑 `tests/security/test_convert_job.py -k "store or never_wait_on_each_other"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r3-convert.log`（SHA-256 `3bfb4d9ac91f4bbe720f4c49e9ea05fb947e9a4929d8d67e7b1c792051c8dafa`）：未变异 2 个通过，2 个全部被杀。

## 合同审核第 3 轮以后的修改（第 4b 片）

合同第 3 轮审核的 R3-02、R3-03 落在第 4b 片（`agent/T033-convert-docs`，`a886c89`；先合并了第 4a 片的修改 `ff7a673`，解决了 `converting.py` 模块说明的冲突）：

- R3-03：`extract.extract` 与 `_Cleaner` 加参数 `long_cells`（默认照旧），`convert.docx_file` 传 `False`：Word 的表格不因单元格超过 `LAYOUT_TEXT`（1000 个字符）当排版表格；只有一格的、单元格里有表格或标题的照旧拆成容器，网页照旧。DOCX 的正文整个在一个 `<article>` 里，第 3 步取它，不再经 `_part` 判断单元格。用例：带合并表头（`tblHeader`、`gridSpan`）与一个超过 1000 字符单元格的表格是一个表格块，表头与跨度照原文；只有一格的表格、单元格里有标题的表格拆开。
- R3-02：合同改为照 T046 对网页代码块的规则（不间断空格当作空格，开头的空行与结尾的空白去掉，行首与行中的空白、中间的空行照旧）；代码本来就这样做（`code.text`）。用例：开头有空行、用四个不间断空格缩进、中间有空行、结尾有不间断空格与空行的 Word 代码，`raw_code` 是 `def f():\n    return 1\n\nf()`。

在 `a886c89` 提交以前、改动相同的工作区上：`tests/security/test_convert_job.py`、`tests/unit/test_content_convert.py`、`test_content_tables_math.py`、`test_uploads.py` 302 个通过；`tests/unit` 1419 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：脚本同上，`convert-docs` 组 6 个变异体（Word 表格照网页的长单元格规则、哪里都不按长单元格认排版表格、Word 只有一格的表格当数据、Word 单元格里有标题的表格当数据、代码里的不间断空格不换、代码开头的空行与结尾的空白不去），在 `a886c89`（工作区干净）跑 `tests/security/test_convert_job.py` 与 `tests/unit/test_content_tables_math.py`（`-k "however_long or written_as_a_page or code_and_tables or tables_math" -x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r3-convert-docs.log`（SHA-256 `4ef603d660a3150ae7b954a4cb2d8f25f39dffd65b265b74ee9e3df348e00b5e`）：未变异 39 个通过，6 个全部被杀。

## 合同审核第 4 轮以后的修改（第 2 片）

合同第 4 轮审核（`reports/evidence/T033/review-contract.md`）的 R4-06 落在第 2 片：

- 第 2a 片（`agent/T033-parse`，`35d323d`；先合并了合同片的第 4 轮修改 `81ab373`）：`uploads.sniff` 认定是文本以后，去掉 BOM，用 `_svg` 从头读一遍 XML 的序言（不再是开头 1024 字节里的正则 `SVG_START`）：跳过空白、处理指令（`<?…?>`，XML 声明是其中之一）、注释与 `<!doctype …>`（引号里的字面量整段跳过；内部子集 `[…]` 里的字面量、注释、处理指令也整段跳过，里面的 `>`、`]` 不会提前收尾），序言以后的第一个元素是 `svg`（可以带命名空间前缀，不分大小写，后面是空白、`/` 或 `>`）的，415（图片归 T048），不论文件名。序言多长都往后读，每个字节至多读一次，不解析实体；序言没有收尾的（注释、doctype、字面量、XML 声明没有结束）照旧是文本。用例（五种文件名各一次）：根元素前有超过 1024 字节的注释、700 个空白、一个处理指令、内部子集的注释里有 `>` 与 `]`、命名空间前缀 `svg:svg`、doctype 的字面量里有 `>[`、子集的字面量里有 `]` 加一个处理指令；对照仍是文本：长序言以后是别的根元素、不收尾的注释、不收尾的 doctype、不收尾的 XML 声明、`<svg:svgs/>`、不收尾的字面量。
- 第 2b 片（`agent/T033-route`，`3ac1199`；先合并了第 2a 片 `3c79ade`）：根元素前有一段超过 1024 字节的注释的 SVG，与原来的 SVG 一样，以 `.svg`（`image/svg+xml`）、`.txt`、`.md` 上传都是 415（`unsupported_media_type`），库里没有行，对象存储里没有文件。

在 `35d323d`（工作区干净）：`tests/unit/test_uploads.py` 200 个通过；`ruff check`、`ruff format --check`、`mypy`（176 个文件）通过。在 `3ac1199`（工作区干净）：`tests/security/test_uploads_api.py` 39 个通过；`ruff check`、`ruff format --check`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r4/checks.sh`（SHA-256 `4fb57de5319d55c7f1f538e256df845a6cca454355d2ac5d424b3241568ebacc`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `06887c27089f691abb9f12561e60679791a8c98cca4bb7551e21a9e553d48adf`。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r4.py`（SHA-256 `8dee37e0f80669e9fbcc66e6ee5bf4160ae1d20e7643c9404701a003d0743ee2`，按片分组）。`parse` 组 8 个变异体（只读开头 1024 字节、处理指令只跳过 XML 声明、内部子集不当一段读、doctype 的字面量不跳过、子集的字面量不跳过、子集的注释不跳过、根元素不认命名空间前缀、不收尾的序言当图片），在 `35d323d`（工作区干净）跑 `tests/unit/test_uploads.py -k svg`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r4-parse.log`（SHA-256 `3bdcefa740ac8f570d0c299c17017877bbce21b0958e93a4e8a437b6fe828b00`）：未变异 70 个通过，8 个全部被杀。`route` 组 1 个变异体（只读开头 1024 字节），在 `3ac1199`（工作区干净）跑 `tests/security/test_uploads_api.py -k svg`；日志 `mutants-t033-r4-route.log`（SHA-256 `76d09664b6a14139b1e123f1c533c9d258f0e4bd74d86e982536585df6848d1d`）：未变异 6 个通过，被杀。

## 合同审核第 4 轮以后的修改（第 3 片）

合同第 4 轮审核的 R4-02、R4-04 落在第 3 片（`agent/T033-save-files`，`9565b85`；先合并了第 2 片的修改 `8fa20b3`）：

- R4-02：同样的字节拖进来几份，上传回的是同一个 id，命令栏把它写几次。`_files` 按去掉重复以后的 id 查，查到的比去掉重复以后的少才 422，合计的字节同一个文件只算一次；写了几次就是几项，次序照 `asset_ids`。预览里后面的项是 `repeated`（`resource_id` 是前一项合并进的文档，还没有的为空）；存入只建一份文档，后一项合并进去，那份文档还没有正文，后一项也排自己的转换任务（带 `merged`，R2-04）。用例：同样字节的 `a.md` 与 `copy of a.md` 预览是 `new`、`repeated`（标题都是 `a`），存入以后一份文档，两项都 `processing` 且指向它，转换任务是第 0 项不带 `merged`、第 1 项带；再预览是 `existing`、`repeated`，都指向那份文档。100 MiB 的用例加了一条：四个最大的文件再写一次第一个，预览 200。原来把写两次列为 422 的参数去掉。
- R4-04：代码本来就收旧版 DOC（`uploads.TYPES` 是六种）；加了用例：一份旧版 DOC 预览是 `new`、`document`、标题是文件名，存入以后建成文档（`partial`，原件保留，不转换）。

在 `9565b85`（工作区干净）：`tests/security/test_save_files.py`、`test_ingestion_preview.py`、`test_uploads_api.py` 82 个通过；`ruff check`、`ruff format --check`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r4/checks.sh`（SHA-256 `4fb57de5319d55c7f1f538e256df845a6cca454355d2ac5d424b3241568ebacc`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `06887c27089f691abb9f12561e60679791a8c98cca4bb7551e21a9e553d48adf`。

变异测试：脚本同上，`save-files` 组 4 个变异体（写两次的仍 422、合计把重复的也算上、后一项预览成与前一项一样、存入不收旧版 DOC），在 `9565b85`（工作区干净）跑 `tests/security/test_save_files.py -k "same_bytes or old_word or at_most_100 or refused_by"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r4-save-files.log`（SHA-256 `9996e05286c36d6043a8a82b0d6b343a0fa57e4323c10bb3ac5d612ed1707042`）：未变异 8 个通过，4 个全部被杀。

## 合同审核第 4 轮以后的修改（第 4a 片）

合同第 4 轮审核的 R4-02、R4-03、R4-04 在第 4a 片只加了用例，代码不用改（`agent/T033-convert`，`4989466`；先合并了第 3 片的修改 `2d316e0`）：

- R4-03：合同的验收改为照 ADR-058 按各项汇总（管理员取消一个转换任务，回执里这一项 `cancelled`，存入不跟着 `cancelled`）。用例：两个文件的存入，第一个的转换任务被管理员取消，另一个还没转：存入 `processing`，项是 `cancelled`、`processing`；另一个转完：存入 `partial`，项是 `cancelled`、`succeeded`。原来只有一项的用例（存入 `partial`）照旧。
- R4-02：同一个文件在一次存入里写两次，两个转换任务谁先转谁写版本，另一个看到版本已在：只有一个版本，文档 `ready`，项是 `succeeded`、`duplicate`，存入 `completed`。
- R4-04：旧版 DOC 的用例加上下载原件：`getAsset` 200，字节与上传的相同。

在 `4989466`（工作区干净）：`tests/security/test_convert_job.py`、`test_save_files.py` 75 个通过；`ruff check`、`ruff format --check`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r4/checks.sh`（SHA-256 `4fb57de5319d55c7f1f538e256df845a6cca454355d2ac5d424b3241568ebacc`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `06887c27089f691abb9f12561e60679791a8c98cca4bb7551e21a9e553d48adf`。

变异测试：脚本同上，`convert` 组 1 个变异体（还有项在处理时存入也按结束的汇总），在 `4989466`（工作区干净）跑 `tests/security/test_convert_job.py -k "summed_up or same_bytes_twice"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r4-convert.log`（SHA-256 `625eb86b54a779196f581f5f0dcfb6c14b1e2dc6f8824cc3a6ab2f5e1c94d15f`）：未变异 2 个通过，被杀。

## 合同审核第 4 轮以后的修改（第 4b 片）

合同第 4 轮审核的 R4-01 落在第 4b 片（`agent/T033-convert-docs`，`184a043`；先合并了第 4a 片的修改 `b851d2e`）：`extract.extract` 与 `_Cleaner` 的参数 `long_cells` 改名 `by_content`，管 ADR-057 第 2 条按单元格内容认排版表格的两条（超过 `LAYOUT_TEXT` 个字符、单元格里有标题）；`convert.docx_file` 传 `False`，Word 的表格不因单元格里有标题当排版表格，标题的文字成为单元格的文字。只有一格的、单元格里套着表格的照旧拆成容器；网页照旧两条都用。用例（替换原来的 `however_long` 用例）：表头一行用标题样式、带合并单元格（`gridSpan`），中间一行有超过 1000 字符的单元格，最后一行“小计”也用标题样式，是一个表格块，表头与跨度照原文；只有一格的表格成为段落；套着表格的表格拆开，里面的表格是表格块（`里左\t里右`），外面的单元格成为段落（`外右`）。

在 `184a043`（工作区干净）：`tests/security/test_convert_job.py`、`tests/unit/test_content_convert.py`、`test_content_tables_math.py`、`test_uploads.py` 345 个通过；`ruff check`、`ruff format --check`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r4/checks.sh`（SHA-256 `4fb57de5319d55c7f1f538e256df845a6cca454355d2ac5d424b3241568ebacc`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `06887c27089f691abb9f12561e60679791a8c98cca4bb7551e21a9e553d48adf`。

变异测试：脚本同上，`convert-docs` 组 5 个变异体（Word 的表格照网页的规则读、Word 单元格里的标题仍让表格当排版、网页单元格里的标题不再让表格当排版、Word 单元格里套着表格不再拆、Word 只有一格的表格当数据），在 `184a043`（工作区干净）跑 `tests/security/test_convert_job.py` 与 `tests/unit/test_content_tables_math.py`（`-k "whatever_its_cells_hold or tables_math" -x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r4-convert-docs.log`（SHA-256 `44be38e53c629554d920227318ab3e3e930886ab94a7670248d7011ead715aca`）：未变异 37 个通过，5 个全部被杀。

## 合同审核第 4 轮以后的修改（第 5a 片）

合同第 4 轮审核的 R4-02 在网页端落在第 5a 片（`agent/T033-upload`，`f595bab`；先合并了第 4b 片的修改 `70790cd`）：同样字节的几个附件上传回同一个 id，`asset_ids` 不再去掉重复，每个附件写一次、各是一项，草稿的 `itemFiles` 也按附件记，所以哪个附件的项失败了就放回哪个。用例：只有文件的存入发的 `asset_ids` 是同一个 id 两次；同样字节的两个附件的项都失败时，两个附件都放回命令栏。

在 `f595bab`（工作区干净）：网页的测试（`npm test`，`frontend/apps/web`）899 个通过；`eslint`、`prettier --check`、`tsc --noEmit` 通过。检查由 `reports/runtime/t033-review/checks-r4/checks.sh`（SHA-256 `4fb57de5319d55c7f1f538e256df845a6cca454355d2ac5d424b3241568ebacc`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `06887c27089f691abb9f12561e60679791a8c98cca4bb7551e21a9e553d48adf`。

变异测试：脚本同上，`upload` 组 1 个变异体（同样的字节只发一次），在 `f595bab`（工作区干净）跑 `src/uploads.test.tsx`；日志 `reports/runtime/t033-mutants/mutants-t033-r4-upload.log`（SHA-256 `b200c02445343700d074544aee02f529fcc5f49b0bc9aed3e81247ddab4f32c8`）：未变异的通过，被杀。

## 合同审核第 5 轮以后的修改（第 2 片）

合同第 5 轮审核（`reports/evidence/T033/review-contract.md`）的 R5-04、R5-05 落在第 2 片：

- 第 2a 片（`agent/T033-parse`，`93123d9`；先合并了合同片的第 5 轮修改 `16e4e0b`）：`uploads.sniff` 认定是文本以后，去掉 BOM，用 `_markup` 从头读一遍序言（原来的 `_svg` 并进来，HTML 与 SVG 共用）：跳过空白、处理指令（`<?…?>`，XHTML 开头的 XML 声明是其中之一）与注释，遇到 `<!doctype html` 或 `<html`（不分大小写）就是 `text/html`，不论文件名；遇到别的 `<!doctype …>` 照旧连同内部子集跳过，再看是不是 SVG。序言多长都往后读（不再只看开头 1024 字节），每个字节至多读一次；注释或处理指令没有结束的不是 HTML，照文件名。用例（`.txt`、`.md`、没有文件名各一次）：注释开头的整页、注释超过 1024 字节、BOM 加 XML 声明的 XHTML、两个注释加一个处理指令；对照：没有结束的注释（`.txt` 是文本，`.html` 照名字）、没有结束的处理指令（`.md` 是 Markdown）、注释以后只有片段、只是提到 `<html>` 的文字。
- 第 2b 片（`agent/T033-route`，`58cccbe`、`f86c0c6`；先合并了第 2a 片 `8b431e6`）：注释开头的整页 HTML 以 `.txt`、`text/plain` 上传是 `text/html`（注释超过 1024 字节的也是）；`purpose` 为 `capture`、`generated` 与别的值都是 422（`body.purpose`），什么都不存，合同里请求的 `purpose` 只收 `upload`（用例按 `contracts/openapi.json` 的请求 schema 核对）；`schemas.Asset.purpose` 只有 `upload`，与合同的 `Asset` 相同。

在 `93123d9`（工作区干净）：`tests/unit/test_uploads.py` 217 个通过；`ruff check`、`ruff format --check`、`mypy`（176 个文件）通过。在 `f86c0c6`（工作区干净）：`tests/security/test_uploads_api.py` 44 个通过；`ruff check`、`ruff format --check`、`mypy`（178 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r5/checks.sh`（SHA-256 `f64e096e46df7e291ab0f606af6f248fbe6f9fcc7bc8074abd2dfa62934a5854`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `56f78b569676d99b5f8e1f21125b4f7bdcc9c7711db5b5cdc22a9ce5c89669d6`。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r5.py`（SHA-256 `19369be39a94996afa4ddfbdfcacd8d9308e265df57cc845f1da92fb2da49996`，按片分组）。`parse` 组 5 个变异体（HTML 只在文本开头认、处理指令不跳过、没有结束的注释当 HTML、只读开头 1024 字节、文件名先于内容），在 `93123d9`（工作区干净）跑 `tests/unit/test_uploads.py -k "html or svg or the_type_is_found"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r5-parse.log`（SHA-256 `91a57eb95fdea1ae0905a673a132af21035c655326dc9c758956c91f81fe1a61`）：未变异 101 个通过，5 个全部被杀。`route` 组 3 个变异体（HTML 只在文本开头认、合同的请求又收 `capture`、别的用途也收下），在 `f86c0c6`（工作区干净）跑 `tests/security/test_uploads_api.py -k "kept_staged or purpose"`；日志 `mutants-t033-r5-route.log`（SHA-256 `cb6eeb75d68b128653a2a0aefe416888a7cc19b6c33e2ee63e82e937f35edd3d`）：未变异 13 个通过，3 个全部被杀。

变异脚本不让被测的进程写字节码，每次改写、复原文件以后删掉它的缓存：第一次跑时，`parse` 组最后一个变异体与原文一样长，在同一秒内写入又复原，它的字节码对复原的源文件仍算有效，接着跑的 `route` 组的未变异运行因此失败（测到的是那个变异体）。修了脚本以后五组（`parse`、`route`、`convert`、`worker`、`upload`）都重跑了，上面与下面各节的日志都是重跑的。

## 合同审核第 5 轮以后的修改（第 4a 片）

合同第 5 轮审核（`reports/evidence/T033/review-contract.md`）的 R5-01、R5-02 落在第 4a 片（`agent/T033-convert`，`4f4b64b`；先合并了第 3 片 `5b21a80`）：

- R5-02：写回发现文件不再是读到的那一个（隔离、删除，或哈希变了），原来让项失败、任务照样成功，管理员的重试（只收失败的任务）因此用不上。新加 `jobs.Refused(code)`：写回抛出它，事务回滚（写下的都不留），`worker._write` 改记 `jobs.fail(retryable=False)`，转换任务的 `when_failed`（`pipeline._convert_failed`）在记失败的同一个事务里让项 `failed`（`ITEM_FAILED`），存入的状态随之。`converting.held` 按情形抛出：不再 `available` 的 `original_unavailable`，哈希不是读到的 `original_corrupt`；转出来的写回（`_kept`）与旧版 DOC、“不支持”的写回（`_ended`）都先核对。用例：读完文件、写回以前文件被隔离或换了哈希，任务 `failed` 带对应的错误码，没有版本、没有结构任务，项 `failed`；文件放回以后管理员重试，转出一个版本，文档 `ready`，项 `succeeded`，存入 `completed`。旧版 DOC 的写回以前被隔离的，任务同样 `failed`（`original_unavailable`）。`tests/integration/test_worker.py` 加了通用的用例：写回先写一行再抛出 `Refused`，那一行不在，任务 `failed` 带它的错误码。
- R5-01：带导航、以注释开头、名为 `.txt` 的整页 HTML：转出来是 HTML 的正文块（R5-04）；转换建的版本作者 `parser`、流水线 `rules/1`、来源 artifact 是文件、来源哈希是文件的；清洗记录的 `removed` 是 `tag:nav`、`html > body > nav` 与导航文字的字符数，记录里没有导航的文字；下载的原件与上传的字节相同。代码本来就这样，这是 D10 四层的验收。

在 `1454492`（第 4a 片合并第 3 片以后的清单提交，工作区干净）：`tests/security/test_convert_job.py` 与 `tests/security/test_save_files.py` 76 个通过；`tests/integration/test_worker.py`（另一个 pytest 进程）59 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。第 4b 片合并以后（`48245a7`，工作区干净）：`tests/security/test_convert_job.py`、`tests/unit/test_content_convert.py`、`tests/unit/test_content_tables_math.py`、`tests/unit/test_uploads.py` 363 个通过，`ruff`、`mypy` 通过。检查的脚本与输出同第 2 片一节（`checks-r5/`）。

变异测试：同一个脚本。`convert` 组 6 个变异体（拒绝的写回改成再试、`Refused` 不接住（当处理器出错）、写回不再核对哈希、换了哈希说成不可用、旧版 DOC 的写回不核对、版本不带清洗记录），在 `1454492`（工作区干净）跑 `tests/security/test_convert_job.py -k "lost_while or quarantined_once_read or extraction_records"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r5-convert.log`（SHA-256 `f7d8cfe5d0f668ec8a905de520edf69706592996a9dd44978feabf05273f846c`）：未变异 5 个通过，6 个全部被杀。`worker` 组 2 个变异体（再试、不接住），同一个提交，跑 `tests/integration/test_worker.py -k cannot_succeed`；日志 `mutants-t033-r5-worker.log`（SHA-256 `f2fe2f5595a88208aab267ef0f9f832dd38d9e87181e1cfa65af7967839e2d3c`）：未变异 1 个通过，2 个全部被杀。

## 合同审核第 5 轮以后的修改（第 5a 片）

合同第 5 轮审核（`reports/evidence/T033/review-contract.md`）的 R5-03 落在第 5a 片（`agent/T033-upload`，`0ccce02`、`2877d38`；先合并了第 4b 片 `aba6375`）：命令栏的合计与服务器对 `asset_ids` 的算法相同，同样的内容只算一次。`overFiles` 改为异步：先看个数；再把不超过 25 MiB 的附件的大小相加，不超过 100 MiB 就不再细算；超过时按大小分组，只有一个的照它的大小算，同样大小的几个逐个读出、用 WebCrypto 算 SHA-256（一次只读一个，不同时占着几个 25 MiB），每种内容算一次。检查挪到 `uploadThen` 开头（上传以前、同一个异步过程里）：输入或附件变了、再按回车、页面离开，就作罢；超过的照旧说明、什么都不发、输入与附件留着。用例：五个同样内容的 25 MiB 附件照常逐个上传，存入的 `asset_ids` 是同一个 id 五次；`overFiles` 的单元用例：五个同样的不超、四个同样加一个不同的不超、两个同样加四个不同的超过、三个同样加两个 1 字节加四个不同的超过；两组真实的 25 MiB 字节（五个相同的不超；五个只差最后一个字节的超过：整个文件都读、都算）。原来“附件超过上限”的页面用例改为等哈希算完再看提示。

在 `55b01aa`（第 5a 片合并第 4b 片以后，工作区干净）：`npm test --workspace frontend/apps/web` 901 个通过；`npm run lint`、`npm run format:check`、`npm run typecheck` 通过。检查的脚本与输出同第 2 片一节（`checks-r5/`）。

变异测试：同一个脚本。`upload` 组 6 个变异体（每个附件都算、同样大小的只算一次不看内容、只看大小相加、按文件名分不按字节、只算开头的字节、上传以前不检查），在 `55b01aa`（工作区干净）跑 `node --import tsx --test src/uploads.test.tsx`（在 `frontend/apps/web`）；日志 `reports/runtime/t033-mutants/mutants-t033-r5-upload.log`（SHA-256 `b28156f3aa12a1f699863e68a5008a647be229169664e884a6a1f2771ac7254e`）：未变异的运行通过（退出码 0，这个文件 19 个用例），6 个全部被杀。

## 合同审核第 5 轮以后的修改（第 2 片，补）

第 5 轮修改以后在端到端片（`6e8f09d`）跑的回归里，`tests/contract/test_auth_contract.py::test_body_models_accept_exactly_what_the_contract_schema_accepts[Asset]` 失败：合同把 `Asset.purpose` 写成只有一项的 `enum`，接口的模型 `Literal["upload"]` 生成的是 `const`，两者认的值相同、写法不同，这个用例按写法比。本合同只有一个值的字段都写成 `const`（如 `IngestionReceipt.status`），合同片改为请求的 `purpose` 与 `Asset.purpose` 都是 `const: upload`（`97bb9c7`）；第 2a、2b 片合并了它（`d45ca61`、`9d71cd2`）。上面一节的检查只跑了 `tests/security/test_uploads_api.py`，没有跑 `tests/contract`，所以没有发现。

在 `d3d1094`（工作区干净）：`tests/unit` 与 `tests/contract` 1587 个通过；`tests/security/test_uploads_api.py`（另一个 pytest 进程）44 个通过。都带 `-W error`，真实 PostgreSQL 17。

变异测试：`route` 组按 `const` 的写法重跑，脚本 `reports/runtime/t033-mutants/mutants-t033-r5b.py`（SHA-256 `17c7aa6dfedd0361a55df67bacdc4245cbcd27cde8ce59b2e3b505ac1716b462`；与 `mutants-t033-r5.py` 的 `route` 组相同，合同的变异体改成 `const` 的写法，另加 `Asset` 回答 `capture` 的一个；先跑 `tests/contract/test_auth_contract.py -k Asset`，再在另一个 pytest 进程跑 `tests/security/test_uploads_api.py -k "kept_staged or purpose"`），在 `d3d1094`（工作区干净）；日志 `reports/runtime/t033-mutants/mutants-t033-r5b-route.log`（SHA-256 `f2e54f38f6447e0c241b9ac5a65bbedc3fd9ea58a419d35090dbbcc876b4ace3`）：未变异的两个进程都通过，4 个全部被杀（合同的请求又收 `capture` 由接口的用例杀，`Asset` 回答 `capture` 由合同的用例杀）。

## 合同审核第 6 轮以后的修改（第 3 片）

合同第 6 轮审核（`reports/evidence/T033/review-contract.md`）的 R6-02、R6-03 落在第 3 片（`agent/T033-save-files`，`dba6c08`；先合并了合同片的第 6 轮修改 `a917518`）：

- R6-02：`ingestions._files` 的合计对 `asset_ids` 的每一次都加上那个文件的大小（同一个文件写了几次就算几次：`batch_files_max_bytes` 是一次拖入的文件总字节上限，同样的字节拖进来几份就传了几份）；预览与存入用同一个检查。用例：同一个 25 MiB 的文件写 5 次、写 4 次再加一个 1 字节的文件、两次夹着别的文件再两次，预览与存入都是 422（`details` 是 `body.asset_ids` 与 `limit: batch_files_max_bytes`），之后什么都没写、文件仍是暂存；写 4 次（恰好 100 MiB）预览与存入都可以。原来“同一个文件写两次只算一次”的那一句去掉。
- R6-03：`pipeline.CONVERT_VERSION`（1）与 `CONVERT_KEY_HEAD`、`CONVERT_KEY_TAIL`，`convert_key` 是 `convert:<项>:<文件的 SHA-256>:<转换的版本>`。用例：新建文档与合并进还没有正文的文档时排的转换任务的键都带 `:1`。

在 `dba6c08`（工作区干净）：`tests/security/test_save_files.py`、`tests/security/test_ingestion_preview.py`、`tests/security/test_uploads_api.py` 88 个通过；`ruff check`、`ruff format --check`、`mypy`（179 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r6/checks.sh`（SHA-256 `a8bbbd05079ce6afaab78b87bcabb31a77ca082e0e2314e6a6a4b648d61a471b`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `3443bf81046ab11ab3886a672edc4eefb562baae4ae7eafd040e735b9a266b33`。第 2a、2b 片只合并了合同片（ADR-083 与清单），没有代码的修改。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r6.py`（SHA-256 `977d1c17ab9b53c36d1fe53662ee46ec44da6121512817fe0601fc0856ba8d9c`，按片分组，不写字节码、每次改写与复原以后删掉缓存）。`save-files` 组 2 个变异体（同一个文件写几次只算一次、转换的键不带版本），在 `dba6c08`（工作区干净）跑 `tests/security/test_save_files.py -k "100_mib or named_again or files_are_items or merged_into_its_document_still"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r6-save-files.log`（SHA-256 `4e769ba84715e0e5e1621e78e861d20e86fad420bca2d4c2692588010725e715`）：未变异 4 个通过，2 个全部被杀。

## 合同审核第 6 轮以后的修改（第 4a 片）

合同第 6 轮审核（`reports/evidence/T033/review-contract.md`）的 R6-03 落在第 4a 片（`agent/T033-convert`，`c62487f`；先合并了第 3 片 `c7ded26`）：转换器的生产者 `convert/<n>` 用 `pipeline.CONVERT_VERSION`，与任务的键是同一个数；回执（`getIngestion`）按同一个键（加上 `:convert_tail`）读转换任务。用例：旧的转换器读不出（子进程的回答不受信任，任务 `failed`，项 `FILE_UNREADABLE`）以后，以同一个版本再排（`jobs.enqueue` 用 `convert_key`）回的是原来那个任务，再跑什么都不变；以新的版本再排是新的任务，跑起来，文档转出一个版本、`ready`，新任务 `succeeded`，项 `succeeded`。原有的用例照旧盖住另外两处：Markdown 的版本生产者以 `convert/1` 开头；管理员取消排队中的转换任务，回执显示 `cancelled`（键不对就读不到任务）。第 4b 片只合并了第 4a 片（`5e4ad08`，测试的导入合在一起），没有别的修改。

在 `c62487f`（工作区干净）：`tests/security/test_convert_job.py`、`tests/security/test_save_files.py`、`tests/security/test_ingestions_api.py` 175 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。在 `5e4ad08`（第 4b 片，工作区干净）：`tests/security/test_convert_job.py`、`tests/security/test_save_files.py`、`tests/unit/test_content_convert.py`、`tests/unit/test_uploads.py` 356 个通过，`ruff`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查的脚本与输出同第 3 片一节（`checks-r6/`）。

变异测试：同一个脚本。`convert` 组 3 个变异体（转换的键不带版本、回执按不带版本的键读任务、转换器的版本不是键的版本），在 `c62487f`（工作区干净）跑 `tests/security/test_convert_job.py -k "keyed_by_the_convert_version or cancel_of_a_queued or markdown_file_becomes"`；日志 `reports/runtime/t033-mutants/mutants-t033-r6-convert.log`（SHA-256 `b14fdf5ecdba2c1c41d3a0ba5d63a16db7f59917087b68a2f6c4a5fec3e37865`）：未变异 3 个通过，3 个全部被杀。

## 合同审核第 6 轮以后的修改（第 5a 片）

合同第 6 轮审核（`reports/evidence/T033/review-contract.md`）的 R6-02、R6-04 落在第 5a 片（`agent/T033-upload`，`d5cb4dd`；先合并了第 4b 片 `5fd7e4e`）：

- R6-02：撤回第 5 轮的 `0ccce02`、`2877d38`（同样的内容只算一次）：`overFiles` 回到同步的逐个相加（不超过 25 MiB 的各个附件的大小），检查回到 `saveNow`（上传以前）。用例：同一个 `File` 四次不超、五次超过，五个同样字节的 25 MiB 附件超过；页面上五个同样字节的 25 MiB 附件说明合计超过上限，什么都不发，输入与附件留着。
- R6-04：`ingest.backText` 放回失败的项时，前面加上草稿的命令词（`commandOf`：草稿选中了命令时，取到第一个空白为止的词，原样，加一个空格；没有选中命令的不加）。用例：页面上 `/待看 ` 带两个附件，第一次存入带 `command: later` 与 `options.read_later: true`，一个存成、一个失败，放回的是 `/待看 ` 与失败的附件，再按回车只上传、存入它，请求同样带 `command: later` 与 `options.read_later: true`；单元用例：只有文件失败时是 `/待看 `，链接与文件都失败时是 `/待看 ` 加失败的链接，别名 `/dk` 后面是换行的照输入的 `/dk` 加空格，没有选中命令的词（`/没有这个`）与开头有空格的不加。

在 `d5cb4dd`（工作区干净）：`npm test --workspace frontend/apps/web` 900 个通过；`npm run lint`、`npm run format:check`、`npm run typecheck` 通过。检查的脚本与输出同第 3 片一节（`checks-r6/`）。

变异测试：同一个脚本。`upload` 组 5 个变异体（同名同大小的只算一次、同一个附件只算一次、放回丢了命令词、没有选中命令的词也留、命令词后面没有空格），在 `d5cb4dd`（工作区干净）跑 `node --import tsx --test src/uploads.test.tsx`（在 `frontend/apps/web`）；日志 `reports/runtime/t033-mutants/mutants-t033-r6-upload.log`（SHA-256 `11f37aa78a08488f50fcffa179ee268815f49cdac5a8f3f6064074fc2fdf6e66`）：未变异的运行通过（退出码 0），5 个全部被杀。

## 合同审核第 6 轮以后的修改（第 5b 片）

合同第 6 轮审核（`reports/evidence/T033/review-contract.md`）的后续事项落在第 5b 片（`agent/T033-file-receipts`，`1094c96`；先合并了第 5a 片 `1f8f691`）：文档的图片从不去取（ADR-083 第 3 条，`refreshResource` 对文档的图片 409），阅读器对 `document` 不给图片的重试（`Retry` 是 null）。用例：文档的正文里两张缺的图片只说“这张图片没取到”（`reader.image_missing`），没有按钮，没有发 `refreshResource`。

在 `1094c96`（工作区干净）：`npm test --workspace frontend/apps/web` 903 个通过；`npm run lint`、`npm run format:check`、`npm run typecheck` 通过。检查的脚本与输出同第 3 片一节（`checks-r6/`）。

变异测试：同一个脚本。`file-receipts` 组 1 个变异体（文档也给图片的重试），在 `1094c96`（工作区干净）跑 `node --import tsx --test src/reader.test.tsx`（在 `frontend/apps/web`）；日志 `reports/runtime/t033-mutants/mutants-t033-r6-file-receipts.log`（SHA-256 `eb7a432f32e37cb0ba661111d781f731a248889316a650cf4bdbe8c501ce0ff9`）：未变异的运行通过（退出码 0），1 个被杀。

## 合同审核第 7 轮以后的修改（第 3 片）

合同第 7 轮审核（`reports/evidence/T033/review-contract.md`）的 R7-02 落在第 3 片（`agent/T033-save-files`，`dd1654c`、`27d466a`；中间合并了第 2b 片 `bfe08b7`，带来合同片的第 7 轮修改 `3364c7f`）：`pipeline._merge` 带上存入的 id，合并进的资源只有这次存入一个来源时（同一次存入先建了它：同一个文件或链接在这次存入里写了两次），`user_revision` 不加；资源有别的来源、或还没有这次存入的来源时照旧加一。用例：同一个文件写两次的存入，转换以前撤销，文档的 `user_revision` 是 1、进回收站；另一份文件被第二次存入合并进去（`user_revision` 是 2），撤销第一次存入，它不进回收站；另一次存入建的文档被一次存入写两次，两次合并各加一（`user_revision` 是 3）。

在 `27d466a`（工作区干净）：`tests/security/test_save_files.py`、`tests/security/test_ingestion_preview.py`、`tests/security/test_uploads_api.py`、`tests/security/test_ingestions_api.py`、`tests/security/test_cancel_retry_api.py` 261 个通过；`ruff check`、`ruff format --check`、`mypy`（179 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。检查由 `reports/runtime/t033-review/checks-r7/checks.sh`（SHA-256 `89b71eff233c60f2dd752f1fb174f6dbbf3933430b620b56533adcaf69ba8fe8`）逐片切到各片的提交跑，输出在同一目录，`summary.txt` 的 SHA-256 是 `327ae69d33f5d1cdb2ec2b7ddbba13d249f892e290115e4df29d015d3b7f556c`。第 2a、2b 片只合并了合同片（ADR-083 与清单），没有代码的修改。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r7.py`（SHA-256 `63f541556ea5a7ec1abaa4eb7dfd414619b6fb3c4875039983b434dddd554ba2`，按片分组，不写字节码、每次改写与复原以后删掉缓存）。`save-files` 组 3 个变异体（合并进这次存入自己新建的资源也加一、哪一次合并都不加、不看资源别的来源），在 `27d466a`（工作区干净）跑 `tests/security/test_save_files.py -k "names_its_file_twice or files_are_items or merged_into_its_document_still"`（`-x -W error`）；日志 `reports/runtime/t033-mutants/mutants-t033-r7-save-files.log`（SHA-256 `fea48bbc42bb80a4529f67df01444e8ee9203fccafb3711e99f0e81a79fff906`）：未变异 3 个通过，3 个全部被杀。

## 合同审核第 7 轮以后的修改（第 4a 片）

合同第 7 轮审核（`reports/evidence/T033/review-contract.md`）的 R7-03、R7-04 与后续事项落在第 4a 片（`agent/T033-convert`，`c2a528f`、`2806847`、`b706219`；中间合并了第 3 片 `9ec3fe5`、`1c34d64`）：

- R7-03：`converting.SAVER` 多读存入的状态；`run` 开始时这一项所在的存入已撤销的，照“不再要正文”结束，不跑转换器；`_kept` 的写回在 `pipeline.lock_save` 以后再读一次，已撤销的什么都不写。用例：一批两个文件，一个因原件被隔离失败、另一个排队时撤销，原件放回以后管理员重试失败的那个，转换器没有跑，任务 `succeeded`，没有版本、没有结构任务，两项照撤销时的样子；子进程转完、写回以前把存入改成撤销，没有版本、没有结构任务，文档仍没有正文。原有的用例照旧：另一次存入合并进同一份文档的，先建它的那次撤销以后照样转出来。
- R7-04：`pipeline.convert_versions`（从 1 到现在的版本）；回执的转换任务子查询用 `dedupe_key = ANY(…)` 查各个版本的键，按 `created_at`、`id` 取最后排的。用例：管理员取消排队中的转换任务以后把 `pipeline.CONVERT_VERSION` 加一（不重排），回执仍是 `cancelled`、存入 `partial`；再以新的版本排一次转换任务，回执的项与存入回到 `processing`（读最后排的那个）。
- 后续事项：`cancelIngestion` 的 `LOCK_JOBS` 多读 `created_at`，转换任务按排的先后并进逐项的状态（取最后排的），与 `getIngestion` 相同。用例：唯一的项的转换任务被管理员取消以后，撤销回 409（`invalid_state`，按 OpenAPI 校验），文档不进回收站；以新的版本再排以后，撤销回 200，新的任务 `cancelled`，文档进回收站。

在 `b706219`（工作区干净）：`tests/security/test_convert_job.py`、`tests/security/test_save_files.py`、`tests/security/test_ingestions_api.py`、`tests/security/test_cancel_retry_api.py` 253 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。第 4b 片只合并了第 4a 片（`c44eb82`），没有别的修改；在 `c44eb82`（工作区干净）：`tests/security/test_convert_job.py`、`tests/security/test_save_files.py`、`tests/unit/test_content_convert.py`、`tests/unit/test_uploads.py` 359 个通过，`ruff`、`mypy` 通过。都带 `-W error`，真实 PostgreSQL 17。检查的脚本与输出同第 3 片一节（`checks-r7/`）。

变异测试：同一个脚本。`convert` 组 6 个变异体（开始时不看存入是否撤销、写回时不再看、回执只按现在的版本的键读、回执读最先排的任务、撤销不看转换任务、撤销读最先排的转换任务），在 `b706219`（工作区干净）跑 `tests/security/test_convert_job.py -k "cancelled_save_s_item or cancelled_while_its_file or last_queued or cancel_of_a_queued or keyed_by_the_convert_version or markdown_file_becomes or leaves_the_conversion_to_the_one_merged"`；日志 `reports/runtime/t033-mutants/mutants-t033-r7-convert.log`（SHA-256 `2ac0759c713d63c715ae27184bfb08a0e5d1b7c2574187d2fe19d655bd029e35`）：未变异 7 个通过，6 个全部被杀。

## 合同审核第 7 轮以后的修改（第 5a 片）

合同第 7 轮审核（`reports/evidence/T033/review-contract.md`）的 R7-01 落在第 5a 片（`agent/T033-upload`，`588997c`；之后合并了第 4b 片 `9b1c099`、`e47ade7`、`f8d1d7b`）：`uploads.upload` 对 401 回 `signed_out`；`App.uploadThen` 遇到它不再上传剩下的，把草稿（输入、输入模式与附件，`draftOf`）交给 `receipts.keep`；`ingest.useReceipts` 的 `keep` 与 `save` 共用建回执的一步，`keep` 建的回执是 `refused`、不发请求。同一用户在同一工作区重新登录以后，草稿照因会话被拒的回执（ADR-037）放回空着的命令栏；换了用户的丢弃。用例（真的登录页）：两个附件，第二个上传时 401，页面是登录页；同一用户登录以后命令栏里是原来的文字与两个附件，回执说没存成，没有存入的请求；换了用户登录的，命令栏是空的，没有回执，也没有存入的请求。

在 `f8d1d7b`（工作区干净）：`npm test --workspace frontend/apps/web` 902 个通过；`npm run lint`、`npm run format:check`、`npm run typecheck` 通过。检查的脚本与输出同第 3 片一节（`checks-r7/`）。第 5b 片与端到端片只合并了下面各片，没有代码的修改。

变异测试：同一个脚本。`upload` 组 4 个变异体（401 当作上传失败、会话结束时不留草稿、留下的草稿照样发出、留下的回执仍是发送中），在 `f8d1d7b`（工作区干净）跑 `node --import tsx --test src/uploads.test.tsx`（在 `frontend/apps/web`）；日志 `reports/runtime/t033-mutants/mutants-t033-r7-upload.log`（SHA-256 `7cd88fa7947c975a51fea8cbc87187d87b2eef67ca29c362505a5bd185b1c0e1`）：未变异的运行通过（退出码 0），4 个全部被杀。

## 合同审核第 7 轮以后的修改（第 4a 片，补）

端到端片合并以后（`1d35f26`，工作区干净）的回归里，`tests/security` 有 3 个失败（日志 `reports/runtime/t033-review/regress-r7-1d35f26/security.out`，SHA-256 `9866e79b57b893aa89e6dc33eca26331f8f653bca7e7a2e674a0e922bb6e2d1e`）：`test_generated_content_api.py` 的两个与 `test_intent_tags_api.py` 的一个自己读状态行，按 `**KEY_ENDS` 给 `READ_STATUS` 的参数，第 7 轮给 `READ_STATUS` 加的 `convert_versions` 只有 `getIngestion` 给了，这三个用例因此报“缺参数”。第 4a 片的检查只跑了转换与存入的几组用例，没有跑到它们。修改（`127a879`）：`KEY_ENDS` 改为 `key_ends()`，调用时读，连同 `convert_versions()`（版本加一时也读得到），`getIngestion` 与两个用例文件都用它。

在 `127a879`（工作区干净）：`tests/security/test_generated_content_api.py`、`tests/security/test_intent_tags_api.py`、`tests/security/test_convert_job.py`、`tests/security/test_save_files.py`、`tests/security/test_ingestions_api.py`、`tests/security/test_cancel_retry_api.py` 297 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。脚本 `reports/runtime/t033-review/checks-r7/checks-b.sh`（SHA-256 `ebb3a063b9a950d86d7d85d43f1d40987d92d5d52691479110f9e48bb70b78d3`），`summary-b.txt` 的 SHA-256 是 `1a181590b96018ee430acd42890cf37f617ebb39575217b674770e693cf7173f`。回归改在合并了这一修改的端到端片上重跑。

## 合同审核第 8 轮以后的修改（第 5a 片）

合同第 8 轮审核（`reports/evidence/T033/review-contract.md`）的 R8-01 落在第 5a 片（`agent/T033-upload`，`307087b`；之后合并了第 4b 片）：每次上传记下开始时的会话（`useSession().current`）与留下草稿的办法（`keep`，就是上传自己回 401 时那一步：`receipts.keep(draftOf(...))`）；首页卸下时还在传、会话已经变了的（别的请求先回 401，比如回执的轮询；在本页或别的标签页退出），放弃剩下的上传，草稿同样留在本页的回执里：同一用户重新登录以后放回空着的命令栏，换了用户的丢弃。会话没有变、只是离开首页的，照旧什么都不留。用例（真的登录页）：先存一个链接，第二个附件上传时挂起，回执的轮询回 401：页面是登录页；同一用户登录以后命令栏里是原来的文字与两个附件，回执说没存成，只有先前那一次存入、两次上传；换了用户登录的，命令栏是空的，没有回执；会话没变、离开首页再回来的，没有回执。

在 `7e779a6`（工作区干净）：`npm test --workspace frontend/apps/web` 905 个通过；`npm run lint`、`npm run format:check`、`npm run typecheck` 通过。检查的脚本与输出同第 4a 片一节（`checks-r8/`）。第 5b 片与端到端片只合并了下面各片，没有代码的修改。

变异测试：同一个脚本。`upload` 组 3 个变异体（会话因别的请求结束时不留草稿、离开首页都留草稿、上传自己回 401 时不留草稿），在 `7e779a6`（工作区干净）跑 `node --import tsx --test src/uploads.test.tsx`（在 `frontend/apps/web`）；日志 `reports/runtime/t033-mutants/mutants-t033-r8-upload.log`（SHA-256 `42e4d3109ccc1cdb13fa641dea4b37e31ac23de3461cacbe71adca9ec9f086c4`）：未变异的运行通过（退出码 0），3 个全部被杀。

## 合同审核第 8 轮以后的修改（第 4b 片）

合同第 8 轮审核（`reports/evidence/T033/review-contract.md`）的 R8-02 落在第 4b 片（`agent/T033-convert-docs`，`78bd10b`；之后合并了第 4a 片）：Word 的表格（不按单元格的内容认排版，`by_content=False`）单元格里套着表格的，`extract._laid_out` 不再按容器读，仍是一个表格块，外层的行、列与合并照原文，套着的表格成为那个单元格的文字（它的每个单元格一行）；`extract.extract` 对 Word 的文件数出这样的表格（`tables_in_cells`），`convert._cleaned` 据此给项加 `CONTENT_REVIEW_REQUIRED`，`docx_file` 的 `PARTIAL_MEDIA` 加在它前面。只有一个单元格的表格照旧按容器读，网页的表格照旧。用例：一张三列的报价表，一个单元格套着一张两行两列的表，合计一行跨两列：仍是一个表格块，三行的单元格与 `colspan` 照原文，套着的表格是那个单元格的四行文字，项的警告是 `CONTENT_REVIEW_REQUIRED`；原有的用例改为只有一个单元格的外层表格（里面的表格成为自己的表格块，没有警告）。

在 `7f31926`（工作区干净）：`tests/security/test_convert_job.py`、`tests/security/test_save_files.py` 110 个通过；`tests/unit` 与 `tests/contract` 1624 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。都带 `-W error`，真实 PostgreSQL 17。检查的脚本与输出同第 4a 片一节（`checks-r8/`）。

变异测试：同一个脚本。`convert-docs` 组 4 个变异体（单元格里套着表格的 Word 表格又按容器读、不数这样的表格、不加 `CONTENT_REVIEW_REQUIRED`、`PARTIAL_MEDIA` 顶掉别的警告），在 `7f31926`（工作区干净）跑 `tests/security/test_convert_job.py -k "docx or word or table"`；日志 `reports/runtime/t033-mutants/mutants-t033-r8-convert-docs.log`（SHA-256 `c08caf5c37edcffa4d25b4579e60618c029c0761467213ab97f3bbf23a0d108a`）：未变异 17 个通过，4 个全部被杀。

## 合同审核第 8 轮以后的修改（第 4a 片）

合同第 8 轮审核（`reports/evidence/T033/review-contract.md`）的 R8-04 与两条后续事项落在第 4a 片（`agent/T033-convert`，`398cf82`、`6645f52`、`a39ff1a`；中间合并了合同片的 `d476b35`）：

- R8-04：回执与撤销按同一个转换任务看各项。`ingestions.CONVERT_JOB` 是两者共用的一段查询（按文件现在的哈希与从 1 到现在的各个版本拼键，取最后排的那个）；`READ_STATUS` 用它，`cancelIngestion` 先用 `SHOWN_CONVERTS` 读出每一项回执上的那个任务，锁住的转换任务里只并进它（不另按存入的全部任务看）；`LOCK_JOBS` 不再读 `created_at`。用例：管理员取消排队中的转换任务以后，把文件的行的哈希改掉，回执的项与存入是 `processing`，撤销回 200（两者一致）。
- 后续事项（已有正文的文档）：`converting.bodied`（文档已有内容版本）；`run` 开始时文档已有正文的，项照“转出来了”结束（`_ended(..., converted=True)`），已撤销的存入除外；写回时（`_kept`）发现别的任务刚写了正文的也是这样（`done = made or bodied(...)`）。用例：一个文件的项因原件被隔离失败（`ITEM_FAILED`），放回以后另一次存入合并进来并转出正文，管理员重试前一个任务：任务 `succeeded`，项 `succeeded`、没有警告，存入 `completed`，只有一个版本；同样失败的项，管理员重试它的任务、转换期间另一次存入的任务先写了正文：重试的任务不再写版本，项 `succeeded`、没有警告（`a39ff1a`，见下面的变异测试）；撤销了的存入里读不出（`FILE_UNREADABLE`）的项，另一次存入转出正文以后管理员重试它的任务，项仍带 `FILE_UNREADABLE`，存入仍是 `cancelled`。
- 后续事项（`<base>`）：`extract.extract` 只在有页面地址时用 `<base>`。用例：上传的 HTML 文件带绝对地址的 `<base>` 与不带的，相对的链接都没有地址（链接标记的位置照旧）。

在 `6645f52`（工作区干净）：`tests/security/test_convert_job.py`、`tests/security/test_save_files.py`、`tests/security/test_ingestions_api.py`、`tests/security/test_cancel_retry_api.py`、`tests/security/test_generated_content_api.py`、`tests/security/test_intent_tags_api.py`（读状态行的用例都在里面）301 个通过；`tests/unit` 与 `tests/contract` 1602 个通过；`ruff check`、`ruff format --check`、`mypy`（183 个文件）通过。补了用例以后在 `a39ff1a`（工作区干净）：同样的六个文件 302 个通过，`ruff`、`mypy` 通过（脚本 `checks-b.sh`，SHA-256 `a0949f0a2eddb3dfc62480fc7549a7269ee6e51320e53667724b1db74532c541`；`summary-b.txt` 的 SHA-256 `fbaa542c9e75dbabb1bcbcd60690ca55eb8798256aadaab17b6f7104dace2ee8`）。都带 `-W error`，真实 PostgreSQL 17。脚本 `reports/runtime/t033-review/checks-r8/checks.sh`（SHA-256 `7a88aada952f527d411ef3f437dc4655c61e724d1d024a9aea7544ef9d06e815`），输出在同一目录，`summary.txt` 的 SHA-256 是 `da3527c7435855a0e80cace942fc655241e575b3ba48652d397b6c4d5c611788`。

变异测试：脚本 `reports/runtime/t033-mutants/mutants-t033-r8.py`（SHA-256 `e72d0c5e007df8f4d0ff96346ab2ea543c6922c27c95371cd8dde362f2e399a9`，不写字节码）。`convert` 组 8 个变异体（撤销看这一项的全部转换任务、撤销不看转换任务、回执与撤销读最先排的任务、回执只按现在的版本的键读、开始时已有正文的项不算转出来、撤销了的存入的项也算转出来、写回时别的任务刚写了正文的不算转出来、上传的 HTML 文件用 `<base>` 的地址），跑 `tests/security/test_convert_job.py`。在 `6645f52`（工作区干净）：未变异 56 个通过，7 个被杀，“写回时别的任务刚写了正文的不算转出来”活下来了：这条规则没有用例（日志 `reports/runtime/t033-mutants/mutants-t033-r8-convert.log`，SHA-256 `0789799cef8ea832da3c668356426d52bef83e1141e6105d2f8bbc4f2dd95071`）。补了上面的用例（`a39ff1a`：重试的任务在子进程里转换时，让另一次存入的任务跑完、写出正文）；先在原代码上通过，换上这个变异体失败在“项 `succeeded`”那一句。在 `a39ff1a`（工作区干净）再跑：未变异 57 个通过，8 个全部被杀（日志 `reports/runtime/t033-mutants/mutants-t033-r8-convert-b.log`，SHA-256 `27d03402ca40424c4b91d6167368700da868f7a48330e40067175a39dee5f4e4`）。
