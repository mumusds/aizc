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


## 第 2 轮（2026-12-10，审核到 `b4de513`）

`reports/runtime/codex-review-20261210T080553Z-r2.NOjPDb/review.json`（SHA-256 `832c184496967b5bc70c1bec2de0f0532b1e9427f01cf65b9bbe6d79c02a8389`）：要修改，0 高 3 中（第 1 轮 1 高 4 中），逐条核实都成立。

- **R2-01（中）读一块期间断开，读完的那一块仍会发出。** 线程里的读取不会被取消打断，读完以后 `_send` 直接调用 `send`，中间没有取消检查点；`send` 立刻返回时这一块照样交给服务器。修复：读完以后先 `anyio.lowlevel.checkpoint_if_cancelled()` 再发。用例 `test_a_client_gone_while_a_piece_is_read_is_sent_nothing_more`：第二块的读取在途时客户端断开（读取按线程的样子屏蔽取消），断开以后没有任何消息发出、不再读第三块、文件关闭。
- **R2-02（中）一次一块的用例绕过了应用的中间件。** `errors.install` 用 `@app.middleware("http")`（Starlette 的 `BaseHTTPMiddleware`）设追踪号：它经自己的内存流转交回复，外层向慢客户端发第一块时，内层已经读了第二块，内存里有两块；它还把服务器的 `receive` 换成自己的。修复：改为直接透传 `receive` 与 `send` 的 ASGI 中间件（`errors.TraceId`），追踪号照样放在 `scope["state"]`。用例 `test_a_slow_client_has_one_piece_in_memory_through_the_whole_application`：从 `create_app` 的 ASGI 入口带令牌下载四块的原件，第一块的 `send` 停 0.5 秒，这期间 Python 持有的内存（`tracemalloc` 的峰值）增长不到半块。
- **R2-03（中）部署的 Caddy 会压缩原件的下载，去掉 `Content-Length`。** `ops/Caddyfile` 对整个站点 `encode zstd gzip`。修复：用命名匹配器 `@compressible not path /api/v1/assets/*` 只压缩别的回复。用例 `test_the_proxy_does_not_compress_originals` 核对模板里唯一的 `encode` 带这个匹配器。另在本机用真实的 `caddy:2` 镜像各跑一次修改前后的模板（下一段）。

代理的核对（R2-03）：`reports/runtime/t006-caddy/check.sh`（SHA-256 `41214c0caa6a039460b340b546082eb922d95d8aa30d1426e00cd8d906732fcb`）在本机的 `caddy:2` 镜像里跑给定的模板，上游是 `upstream.py`（每个 GET 回 2 MiB 的文本与它的 `Content-Length`），客户端带 `Accept-Encoding: gzip` 请求一个原件的路径与 `/api/v1/resources`。修改前的模板（`Caddyfile.before`，即 `b4de513` 的 `ops/Caddyfile`）：两个路径都是 200、`gzip`、没有 `Content-Length`；修改后（`Caddyfile.after`，与提交的 `ops/Caddyfile` 同为 SHA-256 `505d92ad114717235bcad689f65ad8e4bbe223311e0d4e7eefeda788184b458d`）：原件的路径 200、不压缩、`Content-Length: 2097144`、收到 2097144 字节，`/api/v1/resources` 照样 `gzip`。结果 `result.txt`（SHA-256 `70acf1856ce758f1adca1e9cb398fbcdd60eff32c5f92f081ac59b8d9d0a8e2c`）。第一次核对没有清掉容器的出口代理环境变量，Caddy 经本机的出口代理去连上游，两个模板拿到的都是代理的 403 错误页；脚本改为在容器里清空 `HTTP_PROXY` 等变量、并打印状态码以后重跑，上面是重跑的结果。

检查（`48feeb3`）：`tests/security/test_assets_api.py`、`tests/integration/test_storage.py` 与 `tests/contract` 共 211 个通过；追踪号的中间件对每个请求都生效，另跑 `tests/security/test_log_redaction.py` 与 `tests/security/test_ingestions_api.py`（createIngestion 的请求体上限也是 ASGI 中间件，在追踪号之外）共 113 个通过；都是 `-W error`、真实 PostgreSQL 17，输出 `reports/runtime/t006-mutants/s5-r2-related.out`（SHA-256 `5cb8e17f0ed5abc7d99099634743a132e9ddae1af1f9c1a9d27ad52aef1807ce`）。`ruff check`、`ruff format --check`、`mypy`（120 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs（551）、reference（413）、design（50）、manifest（288 个文件）、db（31）五档 PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s5-r2.py`（SHA-256 `10df93103093471c094726e845ce5e4d225666c6f12e27ae85c1bb5485d0e57b`）在 `48feeb3`、工作区干净时逐条放回旧行为（读完不看取消、追踪号改回 `@app.middleware("http")`、模板对全站 `encode`），各跑一次 `tests/security/test_assets_api.py` 与 `tests/integration/test_storage.py`：不变异时 79 个通过，3 个变异都被对应的新用例抓到。日志 `s5-r2-mutants-48feeb3.log`（SHA-256 `fff911b1a86cbf5070e27ac2abc8f418486b7e9b0e02f8e2e28bd7dcd952a71a`）。

第 2 轮：高、中级 3 条（第 1 轮 5 条），误报 0，在减少。修复在 `4257bcd`（ADR-051 第 2 条、验收、影响的文件）、`16805af`（代码、用例、`ops/Caddyfile`）、`48feeb3`（清单）。`ops/Caddyfile` 是部署模板，这一片因此连同第 5 条的合同改动一起由人合并。

## 第 3 轮（2026-12-10，审核到 `d4fdd66`）

`reports/runtime/codex-review-20261210T083211Z-r3.vrMs8O/review.json`（SHA-256 `d3a7c03b1a5ac50b0ee3dcbf6eb85c96b5dd398abfedae12cf777dabb83ba22d`）：要修改，0 高 2 中（第 2 轮 0 高 3 中），审核确认第 2 轮的三项修复已落实。两条都核实成立。

- **R3-01（中）首块读不出时 200 已经发出。** `_send` 先发 `http.response.start`，再从倒回开头的文件读第一块：核对通过以后读第一块仍可能 `EIO`，客户端收到 200 与截断的下载，拿不到第 4 条的 503。修复：核对与读第一块都在回复开始以前（`Original._first`），读不出就回 503 `unavailable`（本接口的错误体，带 `no-store`）、不发 200；第二块以后读不出时状态已经发出，回复就此中断，不发最后一条消息，客户端收到的字节少于 `Content-Length`（第 4 条写明）。用例 `test_a_piece_that_cannot_be_read_is_the_operation_s_error_before_the_reply_begins_and_ends_it_short_after`：经整个应用，两块的原件核对完以后第一块 `EIO`：只发 503 与错误体（按合同的 Error 校验）；第二块 `EIO`：只发 200 与第一块（`more_body` 为真），应用把错误抛给服务器。
- **R3-02（中）核对期间客户端断开，服务端仍读完整个原件，占着工作线程与数据库连接。** 核对在接口里、请求的事务中同步做完，回复开始以后才听客户端。修复：`storage.opened` 只找记录、打开文件（并核对大小），核对改为 `storage.checked`，一块一步，由回复在听着客户端的任务组里一步一步做（每一步在工作线程里，每次进工作线程先看取消）；接口返回时请求的事务已经结束。用例 `test_a_client_gone_while_the_original_is_checked_stops_the_check_and_holds_no_database_connection`：经整个应用，四块的原件核对到第二块时客户端断开：对这个文件一共只读两次（不断开是五次）、什么都没发、文件关闭，第二次读的时候应用的连接池里被占着的连接是 0。

修复时自己发现的：起初在核对的每一步之后、核对之后各加了一次取消检查；变异测试表明这两处都多余（每次进工作线程先看取消），去掉了。读第一块以后的那一次是必要的（紧接着就发），原来的用例只在读第二块时断开、覆盖不到它：用例 `test_a_client_gone_while_a_piece_is_read_is_sent_nothing_more` 改为在读第一块（回复开始以前：什么都不发）与读第二块时各断开一次。

检查（`53678c1`）：`tests/security/test_assets_api.py`、`tests/integration/test_storage.py` 与 `tests/contract` 共 215 个通过（`-W error`、真实 PostgreSQL 17），输出 `reports/runtime/t006-mutants/s5-r3-related.out`（SHA-256 `d117a9914699da6426f8a72bd004749b069e8a4edea4617995820781ddca829a`）；`ruff check`、`ruff format --check`、`mypy`（120 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs（551）、reference（413）、design（50）、manifest（288 个文件）PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s5-r3.py`（SHA-256 `3bd4993b04926d18ab5c2c360679b01da82d1b74dfebcf1048551489b7d43967`）。第一次在 `a00ce42` 上跑了 4 个变异，2 个存活（核对每一步之后、核对之后的取消检查，即上面去掉的两处），日志 `s5-r3-mutants-a00ce42.log`（SHA-256 `80ee5a146cbbb67cc4c89d4992ea5642812a6841e5591b448523055521e097ac`）。去掉以后在 `53678c1`、工作区干净时：不变异 83 个通过，3 个变异（第一块在回复开始以后才读、核对放回接口的事务里、读第一块时断开仍发出）都被抓到，日志 `s5-r3-mutants-53678c1.log`（SHA-256 `51deffbc76c4dec64ba2f877792aefe6f0300f2b37791334dba14f3ad8c65cc4`）。

第 3 轮：高、中级 2 条（第 1、2 轮 5、3 条），误报 0，在减少。修复在 `ce9d40f`、`78bd6ef`（ADR-051 第 2、4 条、验收、影响的文件）、`200064b`、`8d08abc`（代码与用例）、`a00ce42`、`53678c1`（清单）。

## 第 4 轮

审核 `agent/T006-fetch-job` 到 `f58fcce`。`reports/runtime/codex-review-20261210T085651Z-r4.yjcX0B/review.json`（SHA-256 `5a93a5c971d64584b8423db621a09b1acd86c9bf2a568d65fb52a81090240476`）：要修改，0 高 3 中（第 3 轮 0 高 2 中）。三条都核实成立。

- **R4-01（中）首块读到不足一块时，完好的原件回 500。** `os.read` 可以少给字节而文件没有结束；`_first` 把首块的任何短读都当成损坏。修复：首块读到多少就发多少，余下的在后面几块里发出；只有一个字节都没读到（核对过的文件不该如此）才算损坏。用例 `test_a_first_piece_read_short_is_followed_by_the_rest`：两块的原件，核对以后的第一次读只给 64 字节：200，内容逐字节完整，对这个文件共读 6 次。
- **R4-02（中）大小的核对还在请求的事务里。** `storage.opened` 在接口的事务里用 `fstat` 比大小，那时听客户端的回复对象还没有建起来；存储卡住时请求一直占着数据库连接。修复：`opened` 只找记录、打开普通文件；大小改为 `storage.checked` 的第一步（一个字节也不读），事务结束以后才做。用例 `test_an_original_of_another_size_is_found_so_before_any_of_it_is_read_and_with_no_database_connection_held`：文件比记录多一个字节：500 `internal_error`，对它一次也没读；对这个文件的第一次 `fstat`（打开时，还在事务里）连接池里占着 1 个连接，最后一次（比大小）占着 0 个。
- **R4-03（中）客户端断开时读又失败，错误回复照发。** 取消打不断线程里的读；读失败时 `run_in_threadpool` 以读的错误结束，而不是以取消结束，`_send` 直接调 `failed`，服务器的 `send` 立刻返回时 503 与错误体都写出去了。修复：`failed` 发错误回复以前先看一次取消。用例 `test_a_client_gone_while_a_read_fails_is_sent_no_error`：经整个应用，核对读第二块时、读第一块时各一次：读的时候客户端断开，读随后 `EIO`：什么都不发，文件关闭。

ADR-051 第 2 条、验收按上面改写。

检查（`0fc2a5a`）：`tests/security/test_assets_api.py`、`tests/integration/test_storage.py` 与 `tests/contract` 共 219 个通过（`-W error`、真实 PostgreSQL 17），输出 `reports/runtime/t006-mutants/s5-r4-related.out`（SHA-256 `20c52da3f5c7d7496cab2378129ea4c83aa79a9cb2caef19dda6ec40c971dbeb`）；`ruff check`、`ruff format --check`、`mypy`（120 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s5-r4.py`（SHA-256 `859f0ad8d0d82cf41d8073ad7c7966cc858b56a28cb0cf9b87a77f9e003d4a45`；一个变异可以在同一个文件里替换几处）在 `0fc2a5a`、工作区干净时：不变异 87 个通过，4 个变异（首块短读当成损坏、大小放回接口的事务里比、不比大小就读、断开后仍发错误回复）都被抓到，日志 `s5-r4-mutants-0fc2a5a.log`（SHA-256 `076882dba9fa9b3fe4e1bbf30b7a44e8eea526c8e3867465be7ce25622ef058e`）。

第 4 轮：高、中级 3 条（第 1 至 3 轮 5、3、2 条），误报 0；比上一轮多一条，是第一轮没有减少。按审核规则，第 5 轮再不少于 3 条就停审，做收口复核。修复在 `77bb8b8`（ADR-051）、`724cffb`（代码与用例）、`0fc2a5a`（清单）。

## 第 5 轮

审核 `agent/T006-fetch-job` 到 `6ac6274`。`reports/runtime/codex-review-20261210T091604Z-r5.iJtK2F/review.json`（SHA-256 `75ab5c9b9ba451c06d36abe35678f4c6ed4f0aab43ba298ef4905d22b2298338`）：要修改，0 高 1 中（第 4 轮 0 高 3 中）。核实成立。

- **R5-01（中）看大小的时候客户端断开，仍读第一块。** `storage.checked` 在同一步里先 `fstat`、再读第一块，读完才第一次交回：监听在 `fstat` 期间收到断开、取消了任务组，工作线程在大小对上以后照样读最多 1 MiB，慢存储上多占线程、晚关文件。修复：大小对上以后先交回一步，第一次读在下一次进工作线程时做（进线程先看取消）。用例 `test_a_client_gone_while_the_size_is_looked_at_has_none_of_the_original_read`：经整个应用，核对的 `fstat`（对这个文件的第二次，第一次是接口打开时）等到客户端断开再返回：大小对，对文件一次也没读，什么都不发，文件关闭。

ADR-051 第 2 条、验收按上面改写。

检查（`b78b96d`）：`tests/security/test_assets_api.py`、`tests/integration/test_storage.py` 与 `tests/contract` 共 220 个通过（`-W error`、真实 PostgreSQL 17），输出 `reports/runtime/t006-mutants/s5-r5-related.out`（SHA-256 `3d2787db10949379bf38d3acd782639af32543ae11691f8d6d2ce208d31bb020`）；`ruff check`、`ruff format --check`、`mypy`（120 个文件）通过；`verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s5-r5.py`（SHA-256 `516b35ef6b8e8d370a4289455c42681f374580e9d58d6ad2be1ee404c0e9033f`）在 `b78b96d`、工作区干净时：不变异 88 个通过，变异（大小与第一次读放回同一步）被抓到，日志 `s5-r5-mutants-b78b96d.log`（SHA-256 `63123b439539f3da17ee886fa2af00fe98674e704f8aa8f3a489694b9d072616`）。

第 5 轮：高、中级 1 条（第 1 至 4 轮 5、3、2、3 条），误报 0，又在减少。修复在 `b78431f`（ADR-051）、`4aa433f`（代码与用例）、`b78b96d`（清单）。

## 第 6 轮（通过）

审核 `agent/T006-fetch-job` 到 `79660e2`。`reports/runtime/codex-review-20261210T092137Z-r6.tizdOe/review.json`（SHA-256 `a1ceac53c577746dc2edb99e97552694fdfb1917b0aa91bcfcf1854a33170c0f`）：通过，0 高 0 中 1 低。审核确认第 5 轮的修复落实：比完大小就停下的核对，文件的偏移仍在开头。

- **R6-01（低）`Opened` 的说明提前说了文件大小已经对上。** 大小是 `checked` 的第一步才比的，`opened` 对比记录多一个字节的文件照样返回；下载接口按正确的次序调用，别的调用方可能误信。修复（`ddc8eb9`，只改说明）：`Opened` 只说是开头处打开的普通文件，大小与字节都由 `checked` 核对、用以前核对。

只改了说明文字：`ruff check`、`ruff format --check` 通过；代码与用例与第 5 轮检查过的 `b78b96d` 相同（第 5 轮：220 个通过、变异被抓到）。

第 6 轮：高、中级 0 条（第 1 至 5 轮 5、3、2、3、1 条），按审核规则通过。第 5 片改合同（`getAsset` 的媒体类型）与 `ops/Caddyfile`，由人合并。
