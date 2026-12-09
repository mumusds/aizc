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
