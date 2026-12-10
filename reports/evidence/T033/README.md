# T033 证据：上传文件（ADR-083）

T033 按 ADR-083 分片做，每片一个分支，叠在前一片上：

| 分支 | 内容 | 合并 |
| --- | --- | --- |
| `agent/T033-contract` | ADR-083 与合同（`Resource.original_asset_id`、15 条文案、依赖 `python-multipart`、`mammoth`、`pypdf`） | 人合并（合同） |
| `agent/T033-original` | 第 1 片：`getResource` 的 `original_asset_id`（第 4 条） | 代理 |
| `agent/T033-parse` | 第 2a 片：`app/uploads.py`（流式读多部分请求体、按内容认类型）、`storage.stage`（暂存，第 1 条） | 代理 |
| `agent/T033-route` | 第 2b 片：`uploadAsset` 路由（先认证、读请求体期间不占数据库连接、两种 413、422 的字段、415、409、503） | 代理 |
| `agent/T033-save-files` | 第 3 片：`createIngestion` 与 `previewIngestion` 的 `asset_ids`，文件项建文档、排转换任务（第 2 条） | 代理 |

以后的片：转换任务（第 3 条）、网页（命令栏上传、预览、回执、阅读器的下载）、端到端。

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
