# T006 第 5 片审核记录：下载原件（ADR-051）

本片叠在第 4 片 `agent/T006-fetch-job` 上（审核范围是相对它的三点差异），审核合同是 ADR-051 第 1–5 条，以及它引用的 docs/07 第 3 节、docs/17、ADR-048。

本片的改动：
- 新文件 `backend/app/api/assets.py`：`getAsset`，头部的规则与分块发出（`Original`）。
- `backend/app/storage.py`：`opened`（分块读一遍核对大小与哈希，再交出从头打开的文件）。
- `backend/app/main.py`：接上路由；`tests/contract/test_auth_contract.py`：`getAsset` 先于 R006 的其余部分提供。
- 新文件 `tests/security/test_assets_api.py`。
- ADR-051、docs/29、`MANIFEST.json`。

审核之前：`tests/security/test_assets_api.py` 与 `tests/contract/test_auth_contract.py` 共 108 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；第 4 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-s5.py`（SHA-256 `889cb5a0dad589dda92512dd3dc8198cdc2f4806787ffba7816d2c9685872220`）：20 个变异体，每个去掉或削弱一条规则（四个响应头、只有光栅图片内联、媒体类型的校验与小写、RFC 8187 的文件名与其中的斜杠、`Content-Length`、核对以后倒回文件开头、哈希的核对、只读 `available` 的原件、损坏是 500 而不是 404、没有对象存储是 503、没发出的回复也关文件、空文件也发出最终的 body 消息、`resource:read` 的权限、不跟随符号链接），在分离的检出里各跑一次 `tests/security/test_assets_api.py` 与 `tests/contract/test_auth_contract.py`（`-x -W error`，真实 PostgreSQL）。

- `68a0a23`（合并第 4 片 `9e237bb` 以后）：日志 `s5-mutants-68a0a23.log`（SHA-256 `5c72b91309097480d5aa992f1dee6f003bc42971c1305eaec0e07c1a3faebe7c`）。未变异 108 个通过；18 个被杀。两处没有证明：
  - “文件名照写”这个变异体本身写错了（替换进 f-string 的双引号没有转义，导入时 `SyntaxError`），被“杀死”不算数。改正脚本里这一条的替换文字（其余不变）以后重跑。
  - “空文件不发最终的 body 消息”存活：测试客户端按 `Content-Length: 0` 就认为回复完整，看不出 body 有没有结束；真实的服务器会一直等，或在应用返回时断开连接。
- 修复 `f3184ea`：新增 `test_the_reply_s_last_message_ends_its_body`，按服务器的方式逐条接住回复发出的 ASGI 消息（大小 0、1、一块、一块加一），要求第一条是 200 的 start，其余都是 body，只有最后一条 `more_body` 为假，拼起来是原件的字节。
- `f3184ea`：日志 `s5-mutants-f3184ea.log`（SHA-256 `63f07d108432a0a41649323180033b7a7c7a6d2c544d7a701caeacd5d25c428e`）。未变异 112 个通过；20 个全部被杀，“文件名照写”在 `test_the_original_file_name_is_given_as_rfc_8187_has_it` 失败，“空文件不发最终的 body 消息”在新用例失败。

## 门禁（审核之前）

`346fa66`：`run_gates.py --established` 全部 PASS（G1 761 + 3，G2 834，G3 385，G4 187，G6 1956），工作区干净。结果 `reports/runtime/t006-slice5-gates-346fa66/20261209T022821-gates/gates.json`（SHA-256 `0a268fc0f5e3fac3ab2f6dc87d6f5205154d7af052a38987700dbcdf399f726d`）。

## 第 1 轮（2026-12-09，审核 `bd516f7`）

`reports/runtime/codex-review-20261210T074322Z-r1.evQrms/review.json`（SHA-256 `75573c8a1c75f3f2ffe9969bee012cf239c046ac2b74f7160d68a28ca72b9ff2`）：要修改，1 高 4 中，逐条核实都成立。

- **R1-01（高）正常下载回了合同没有声明的媒体类型。** 合同里 `getAsset` 的 200 只写了 `application/octet-stream`，而 ADR-051 第 3 条与 docs/07 第 3 节要按记录的媒体类型回（WARC、位图），按合同校验回复的客户端会拒绝。按 ADR 流程先改 ADR-051（新的第 5 条“合同”，原第 5 条成第 6 条，提交 `47d6c92`），再把 `contracts/openapi.yaml` 与 `openapi.json` 的 200 改为任意媒体类型（`*/*`）的二进制，说明写明按记录的媒体类型发出（`fcbaa8d`）。测试的合同夹具加 `Contract.media`：回复的媒体类型要在合同声明的范围里（同名、`type/*` 或 `*/*`），WARC 与各类型的 200 用例都校验它。**这是合同变更，本片改由人合并。**
- **R1-02（中）客户端断开以后，下载仍可能读完整个原件。** uvicorn 的 HTTP/1.1 是 ASGI 2.3：断开以后的 `send` 不报错、只是丢掉，只有 `receive` 会说 `http.disconnect`。`Original.__call__` 改为一边发送、一边在同一个任务组里等 `receive`，等到断开就取消发送，`finally` 关闭文件。新用例 `test_a_client_gone_away_stops_the_reply_and_its_file_is_closed`：四块的原件，第一块发出以后 `receive` 给出断开、`send` 照常返回，要求发出的 body 少于三条、文件描述符已关闭。
- **R1-03（中）404 可以被缓存。** 本接口自己回的 404、503、500 都带 `Cache-Control: private, no-store`（`NO_STORE`），各个 404 用例（别的工作区、不存在、非 `available`）与 503、500 的用例都校验它。
- **R1-04（中）读下一块时还握着上一块。** 核对（`storage._digest`）与发出（`Original._send`）都在读下一块以前 `del` 掉上一块。新用例 `test_one_piece_of_an_original_is_in_memory_at_a_time`：四块的原件核对一遍、发出一遍，`tracemalloc` 的峰值低于一块半。
- **R1-05（中）跨工作区的用例单独证明不了查询写明了工作区。** 新用例 `test_opened_keeps_to_the_workspace_it_is_given_even_where_row_level_security_does_not_apply`（`tests/integration/test_storage.py`）：在不受行级安全限制的管理员连接上调用 `storage.opened`，传错工作区得到 `NotAvailable`，传对的读回同一个原件、文件随后关闭。

检查（`0b80ce9`）：`tests/security/test_assets_api.py`、`tests/integration/test_storage.py` 与 `tests/contract` 共 208 个通过（`-W error`）；`ruff check`、`ruff format --check`、`mypy` 通过；`verify.py --write-manifest`，`gen_docs.py --check`（文档与合同一致），docs（551）、reference（413）、design（50）、manifest（288 个文件）、db（31）五档 PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s5-r1.py`（SHA-256 `230e5181f4839b95561bc98d166fb6e28e24b785833fd924cac3734bfe453d59`），在 `0b80ce9`、工作区干净时，每个变异体放回一条发现所说的旧行为（不听断开、发出或核对时握着上一块、404/503/500 不带 `no-store`、查询不写工作区、200 只声明 `application/octet-stream`），各跑一次 `tests/security/test_assets_api.py` 与 `tests/integration/test_storage.py`（`-x -W error`，真实 PostgreSQL）。未变异 76 个通过；8 个全部被杀，日志 `s5-r1-mutants-0b80ce9.log`（SHA-256 `85560d11881e56f090c286a81f50f639f98332543fa0d781604a98e9a1bf8213`）。第一次运行“查询不写工作区”没有套上（那一句在 `storage.py` 里出现两次），把替换的文字加长到只出现一次以后重跑全部 8 个。

第 2 轮审核修复的提交 `47d6c92`、`fcbaa8d`、`0b80ce9`。
