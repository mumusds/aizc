# T006 第 8 片审核记录：读出正文版本（getContent，ADR-069），移到 main

本片原在 `agent/T006-content`（f73f1a97），叠在 T046 与 T007 第 11–13 片上，从未经 Codex 审核。它的产品代码只依赖 main 上已有的东西：`app.api.schemas`、`app.auth`、`app.errors` 与 `content_versions` 表。测试原先用第 13 片的 `markdown` 任务造出生成的文章的版本，那是唯一真正依赖未合并代码的地方。T007 第 5 片的抽取任务（ADR-058）已在 main 上，它同样写下资源的首个正文版本。所以本片从 main（429d7e3e）起移过来，先交付（2026-12-19），测试改用抽取任务写下的版本。

审核合同：
- ADR-069 第 1–4 条；
- 它引用的合同：
  - `contracts/openapi.yaml` 的 `getContent`（`ContentDocument`、查询参数 `version_id` 与 `format`）；
  - docs/07；
  - ADR-051（getAsset：权限、404、回收站、不缓存）；
  - ADR-054（版本写入时整份核对）；
  - ADR-058（测试用它写下的版本）。

本片的改动（相对 main 429d7e3e）：
- 合同（提交 `21ed95bf`，摘自 f3b0067c）：
  - ADR-069，背景加一条，说明为什么移到 main；
  - 代价改为：本片先合并，在导出那一片之前，`format=markdown` 回 422 是用户看得到的；
  - docs/29 第五十一批；`MANIFEST.json`。
- 实现（提交 `7034fbc9`，摘自 f73f1a97，产品代码不变）：
  - `backend/app/api/content.py`（新）：`getContent`。
  - `backend/app/main.py`：接上路由。
  - `tests/contract/test_auth_contract.py`：R006 的两个接口 `getAsset`、`getContent` 都有了，R006 记为已提供。
  - `tests/security/test_content_api.py`（新，9 个用例）：
    - 文章由本地网站抓取、经抽取任务写下首个版本；
    - “还没有版本”的资源是抽取任务还没有跑的那篇；
    - 不带会话的客户端是新开的浏览器。
- 测试加强（提交 `c7a44338`，见下面的变异测试）。
- 手写约 30 行代码与 170 行测试。

## 审核之前的检查

都通过：
- ADR 提交 `21ed95bf` 上的规格校验 manifest、docs、reference、design、db 五档都是 PASS；`gen_docs.py --check` 退出码 0。
- `tests/security/test_content_api.py` 9 个通过（`-W error`，`c7a44338`）。
- `tests/unit` 与 `tests/contract` 1936 个通过（`-W error`，`7034fbc9` 的树；`c7a44338` 只改安全测试）。
- 不带路径的 `uv run --frozen mypy`、`ruff check backend tests`、`ruff format --check backend tests`，都在 `c7a44338` 的树上。

原始结果在 `reports/runtime/t006s8-port/`（不入库）：

| 文件 | SHA-256 |
| --- | --- |
| `adr-verify-manifest.out` | `8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c` |
| `adr-verify-docs.out` | `0aa261690da33fdfb63735e4d384b5641f4e3140d80122e36409003676c07f38` |
| `adr-verify-reference.out` | `2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730` |
| `adr-verify-design.out` | `ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `adr-verify-db.out` | `68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92` |
| `content-api-4.out` | `999f2b8c72c76b95b15b1d3847c8a9dd9243d1307d60d61ce4606af5b8f6461f` |
| `unit-contract-1.out` | `094096a347ed6c9f041ba91b0111bfd2c2ed756da557227eb5ac9eef2492e455` |
| `lint-mypy-4.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `lint-ruff-4.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `lint-format-4.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |

## 审核之前的变异测试

用的是原片的 15 个变异体（原脚本 `reports/runtime/t006-mutants/mutants-t006s8.py`，SHA-256 `b8a53b92ca22391ccee47517b7a273210e10fdcb5029f3e740d1d4deb5097ee9`）。每个变异体去掉或削弱一条规则：
- 路由：没接上。
- 权限：不要权限；要 `resource:write`。
- 读什么：
  - 别的资源的版本也算；
  - 不看 `version_id`；
  - 只读当前版本；
  - 回收站里的不读；
  - 只读 `validated` 的。
- 回复：
  - 缓存；
  - 文档不是存着的那份；
  - 找不到时回 403。
- 参数：
  - `format=markdown` 当成 `ast`；
  - 字段名不对；
  - `format` 收任何值；
  - `version_id` 收任何文字。

一个变异体是等价的，不在名单里：查询里去掉 `r.workspace_id = :ws`。行级安全已经只给调用方工作区的行，这一句是另加的一道（ADR-069 第 1 条）。

判定照所有者 2026-12-18 的规则：
- 杀死：没变异时跑过的用例都又跑了，并且至少一个因断言失败。
- 存活：全部通过。
- 超时记 ERROR。
- 其余都记 INCONCLUSIVE：崩溃、不是断言的错误、用例缺少。

每次运行：
- 都在自己的 systemd 用户作用域里（MemoryMax 4 GiB，不用交换区）；
- 测试文件整份跑（不加 `-x`，`-W error`，`-rf`）；
- 不写字节码。

**第一次，`7034fbc9`：8 个杀死，7 个 INCONCLUSIVE。** 用例都失败了，但失败的原因不是断言：
- 读回复的 `error`、`title` 或缓存头之前，没有先断言状态码，于是是 KeyError：
  - 不要权限；
  - 别的资源的版本；
  - 只读当前版本；
  - 只读 `validated` 的；
  - 缓存。
- `version_id` 收任何文字：数据库的 DataError 从服务端抛进了测试。
- 找不到时回 403：名单写的是 `ApiError("forbidden")`。应用的错误码里没有 `forbidden`，变异后服务端自己抛 KeyError，并没有回 403，所以这个变异体本身不忠实。

| 文件 | SHA-256 |
| --- | --- |
| 名单 `mutants-t006s8-port.py` | `e0d9c6cf1a515a0ffe5e10d92c2f23fe1c666aa9b9db1ad2cbb085300db79072` |
| 运行脚本 `mutants-judged.py` | `c211dd022a8d355539210938615946dc4d78f2b14bf2f9b183cf57cfc6438810` |
| 日志 `mutants-7034fbc9.log` | `2415a914fe202ec17580626ed0c6dd134cdc5d658df99db43a3f7832fdcffaa1` |

**修复，`c7a44338`（只改测试）：**
- 先断言状态码（带上回复的正文），再读错误码或标题；
- 缓存头用 `get` 读；
- 422 的请求走一个把服务端错误当作 500 回给它的客户端，与浏览器看到的一样，不抛进测试。

另外，第二份名单把“找不到时回 403”改成合同里的 403 错误码 `insufficient_scope`，其余 14 个不变。

**第二次，`c7a44338`：15 个全部杀死**，都是断言失败。

| 文件 | SHA-256 |
| --- | --- |
| 名单 `mutants-t006s8-port-2.py` | `7fc2159733fc6f5ac5ede7ef5f5d2b9209c7e3d50e0aaca5c99a0f4a94eb930d` |
| 运行脚本 `mutants-judged-2.py` | `0f6d326a56fa023babefe16d2ff9c0c521884804cd36de54900b0f0f5e608889` |
| 日志 `mutants-c7a44338.log` | `59f76fd92c108510ff9139d7f0e3a97d8501c625ec59d356e669eff10f464ad1` |

这两次运行期间，机器上没有跑别的测试。

## 交付时要注意

`agent/T006-content` 与它上面的几片（images、images-retry、markdown-export）还带着本片原来的提交。等 T007 第 6–14 片合并以后，那条链交付时：
- `backend/app/api/content.py`、`tests/security/test_content_api.py`、ADR-069 与本记录取 main 上的版本；
- markdown-export 对 `content.py` 的改动在 main 的版本上重做。

## 审核

### 第 1 轮（受审 `72c8ebd2`，相对 main `429d7e3e`）：0 高 6 中 1 低，不通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh（见 `codex.log`）。`review.json` 的 SHA-256 是 `4ab9d016a6502f1874df75abc89a6044f71a189a92b0d41dd5c7174b28542612`，`codex.log` 的是 `d7f634dc349837a02f66fc338dfb4b03dfe0b687c3003c067bf6cd01b16b12af`，副本都在 `reports/runtime/t006s8-port/r1-review/`。

6 条中级意见逐条核实，都成立，没有误报。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R1-01 | 中 | 合同以外的查询参数被忽略：拼成 `versionId` 时回当前版本 | 已修复。查询参数是禁止多余字段的模型（`ContentQuery`），这时回 422，字段 `query.<参数名>`。ADR-069 第 1 条写明（docs/07 第 7 节）。 |
| R1-02 | 中 | 接口自己回的 404 没有 `no-store` | 已修复。404 与 `format=markdown` 的 422 都带 `Cache-Control: private, no-store`，ADR-069 第 2 条写明（同 ADR-051 第 3 条）。 |
| R1-03 | 中 | 把“查询不写工作区”判为等价，第 1 条的另一道没有测试 | 已修复：在行级安全不起作用的连接（数据库管理员）上直接执行查询，别的工作区找不到、自己的找到。这个变异体进了本轮名单。 |
| R1-04 | 中 | 相同的 404 只比较了错误码 | 已修复：照 getAsset 的测试，去掉追踪号以后比较整个错误对象，并看缓存头。 |
| R1-05 | 中 | 指定版本只测了 `candidate`、只比较标题；默认读分不出当前指针与“第一个已核对的” | 已修复：<br>- 指定版本：`candidate`、`validated`、`rejected` 各一次，标题与块都与当前版本不同，整份比较；<br>- 默认读：当前指针指向三个已核对版本中间的那个，读到的就是它。 |
| R1-06 | 中 | “读不写任何东西”没有测试 | 已修复：两次读以后，资源整行、它的正文版本与工作区的审计事件都不变。 |
| R1-07 | 低 | “不写任何东西”与会话的最近使用时间更新不符 | 已修复：第 3 条写明不改资源、正文版本、审计事件，会话时间照 ADR-016 更新。 |

修复提交：
- 合同 `37445b2d`：ADR-069 第 1–3 条与验收，docs/29，`MANIFEST.json`。
- 实现与测试 `c62ed10c`：`backend/app/api/content.py`、`tests/security/test_content_api.py`（16 个用例）。

**修复前后的复现。** 新测试先在没改的代码上跑，4 个失败：
- 相同的 404 那一个用例（缺 `no-store`）；
- `versionId` 与 `version` 两个参数化用例（回了 200）；
- markdown 的 422（缺 `no-store`）。

其余新测试本来就通过，它们补的是测试缺口。修复以后 16 个通过。

**检查**，都通过：
- `37445b2d` 上的规格校验五档 PASS；`gen_docs.py --check` 退出码 0。
- `c62ed10c` 上：
  - 不带路径的 mypy、ruff、format；
  - `tests/unit` 与 `tests/contract` 1936 个。
- 生成的 OpenAPI 里 `getContent` 的查询参数仍是 `version_id` 与 `format`。

**变异测试**，`c62ed10c`，判定同上：
- 原片 15 个（第三份名单，只是“markdown 当成 ast”“version_id 收任何文字”“找不到时回 403”的锚点随代码移动）；
- 本轮 11 个：
  - 合同以外的参数被忽略；
  - 404 缓存；markdown 的 422 缓存；
  - 查询不写工作区；
  - 默认读第一个已核对的版本；默认读最新的已核对版本；
  - 不读 `rejected`；
  - 指定版本配上当前版本的块；
  - 读时标为在读；读时修订号加一；
  - 404 说出是哪一种。

26 个全部因断言失败被杀死。

| 文件 | SHA-256 |
| --- | --- |
| `r1-repro-before.out` | `15fa59538496ecb42269b81492f22244e8e956fb01c1dd43bed98c50e5acd815` |
| `r1-repro-after.out` | `53c812cb2d626f682b51916bf64d9c8019a16d175c0b08180c80802f757044a5` |
| `r1-unit-contract.out` | `5b9615225bbf7bc8c820499d061fcd7a36c66a775d176a79eea8920adc0df557` |
| `r1-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r1-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r1-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| `r1-adr-verify-manifest.out` | `8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c` |
| `r1-adr-verify-docs.out` | `0aa261690da33fdfb63735e4d384b5641f4e3140d80122e36409003676c07f38` |
| `r1-adr-verify-reference.out` | `2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730` |
| `r1-adr-verify-design.out` | `ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `r1-adr-verify-db.out` | `68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92` |
| 名单 `mutants-t006s8-port-3.py` | `1ef9a3196eff1525d9e682b08c019b2021891677226bc9fd436af3e7bd2e5979` |
| 名单 `mutants-t006s8-r1.py` | `e186c9c7376e7c3a3ac65d7b922e7b1a5b5421934a907ec25b93d37d9c56eafd` |
| 运行脚本 `mutants-judged-3.py` | `8b6902dda96f640ae77d082c8209ad99154132cb070c247ed02b842276ba8e55` |
| 日志 `mutants-c62ed10c.log` | `e9df573f62ce3a09d970534aecf434bfcf0449b912100fcc9765bde9340edb23` |

数据：本轮高、中级 6 条，误报 0 条，修复带进来的新问题 0 条。

### 第 2 轮（受审 `4bed0029`）：0 高 4 中 0 低，不通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `29491ded1328dd43cce24d0c11a6b897e34d1d153889e240c93caafb5f0ee015`，`codex.log` 的是 `f19fc162117709242e14341078d513f83b12bf5c8035ae577984631f2edda9e9`，副本都在 `reports/runtime/t006s8-port/r2-review/`。

4 条都是测试缺陷，逐条核实，都成立。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R2-01 | 中 | 另写的版本改了段落却留着旧的块哈希，版本哈希是 64 个 `d`，通不过 `canonical.checked`；读历史版本时沿用当前版本的块哈希也看不出 | 已修复：重算改过的段落的块哈希（与原来的不同），整份 `canonical.checked`，版本哈希是 `canonical.document_hash`。 |
| R2-02 | 中 | 没有测“资源不指向当前版本、但留着版本”时指定版本的读 | 已修复：清空 `current_version_id` 以后，指定留着的版本整份读到（带 `no-store`）；不指定时是相同的 404。 |
| R2-03 | 中 | 去掉查询里的 `r.id = :id`，服务端抛 MultipleResultsFound 进了测试，不是断言 | 已修复：所有的读都经“把服务端错误当作 500 回给它”的客户端，服务端出错时由对回复的断言判定。 |
| R2-04 | 中 | UUID 的反例 Python 的 UUID 也不收，换成普通 UUID 看不出 | 已修复：<br>- 反例：路径与 `version_id` 各加 32 位不带连字符、花括号、`urn:` 前缀三种写法，期望 422；<br>- 正例：大写带连字符的写法读得到；<br>- 每个探针先按合同里这个参数的 schema（带 format 检查）核对，确认它在合同内还是合同外。 |

修复提交：`de418b40`，只改测试（`tests/security/test_content_api.py`，24 个用例）。

**检查**，`de418b40` 上都通过：
- `tests/security/test_content_api.py` 24 个通过（`-W error`）；
- 不带路径的 mypy、ruff、format。
- 产品代码没有改，`tests/unit` 与 `tests/contract` 沿用第 1 轮在 `c62ed10c` 上的结果。

**变异测试**，判定同上。本轮 5 个变异体：
- 指定版本配上当前版本的块哈希；
- 只读指向当前版本的资源；
- 查询不写资源号；
- 路径的 `id` 用普通 UUID；
- `version_id` 用普通 UUID。

| 运行 | 结果 |
| --- | --- |
| 修复前：本轮名单单独跑，测试是 `4bed0029` 的（分离的检出） | 4 个存活，1 个 INCONCLUSIVE（不写资源号：MultipleResultsFound）。四条意见都由此得到证实。 |
| 修复后：`de418b40` 上原片 15、第 1 轮 11、本轮 5，共 31 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| `r2-tests.out` | `94f39aede78de616848f162242a02dd129c3b977b3c0868d54fcbc8397aa4af2` |
| `r2-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r2-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r2-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| 名单 `mutants-t006s8-r2.py` | `583e7fc93aa9600f36a6071b7a9a5eba725541e384b3b1aa924801fec180ee97` |
| 运行脚本 `mutants-judged-4.py` | `d7ed4ec5209f64a596f4c550a7d83a3913c968627ef0d3e056ebb51c4e4911d6` |
| 修复前 `mutants-r2-before-4bed0029.log` | `cc9b40bb3256070b09a8b1d1ee8614e3c82979d37caae20b582af4aa2c4a5636` |
| 修复后 `mutants-de418b40.log` | `95b2c0da17b94093986c666001d83179bdaa941a36b8b3831085e48c233768dc` |

数据：本轮高、中级 4 条（上一轮 6 条），误报 0 条，修复带进来的新问题 0 条。

### 第 3 轮（受审 `fe3e8cb4`）：0 高 4 中 2 低，不通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `b2de1b1330fd60d0223aa79915e770e31066d1431d997ef1cb17415bab8d1822`，`codex.log` 的是 `5bad27704751f89d71e2aae33d53d2b8d4f9a1bf29fde4d2aab491140c6066d4`，副本都在 `reports/runtime/t006s8-port/r3-review/`。

6 条逐条核实，都成立。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R3-01 | 中 | 成功读的资源都是 `ready`，查询只读 `ready` 的看不出；ADR-058 第 4 条会留下抽取失败、`failed`、没有当前版本、版本未核对的资源 | 已修复：照抽取任务的测试做出这样的资源（`candidate`、`rejected` 各一次），确认任务 `version_not_validated` 失败、资源 `failed`、没有当前版本。指定版本整份读到；不指定是相同的 404。 |
| R3-02 | 中 | 没有测原站失效以后照样读到归档正文（T006 的验收，用本地受控站点模拟失效） | 已修复：抽取以后把站点的文章改回 404，读到整份文档，站点没有收到新的请求。 |
| R3-03 | 中 | 令牌读用的客户端会把服务端错误抛进测试，令牌读成功时也不看状态码与头 | 已修复：<br>- 令牌也经“把服务端错误当作 500 回给它”的客户端读；<br>- 200 先看状态码、`no-store` 与整份文档；<br>- 401、403 按合同核对。<br>第 2 轮记录说“所有的读”都走这种客户端，当时漏了令牌这一个用例，本轮补上。 |
| R3-04 | 中 | 回复违反合同的 schema 时，`contract.check` 抛 jsonschema 的异常，不是断言失败 | 已修复：本文件的 `checked` 先看媒体类型，再把 schema 的错误收集起来断言为空，错误写进断言的信息。所有回复都用它核对。 |
| R3-05 | 低 | 人工编辑的版本的来源哈希是固定的 64 个 `e` | 已修复：来源哈希取编辑进来的文档的规范哈希（docs/06）。 |
| R3-06 | 低 | 引用的条款号不对 | 已修复：ADR-069 背景改为 ADR-051 第 6 条；`content.py` 改为 docs/07 第 4 节。 |

修复提交：
- 合同 `6d8f92f6`：ADR-069 背景的引用与验收，`MANIFEST.json`。
- 测试与文档字符串 `445b0bfc`：`tests/security/test_content_api.py`（26 个用例）、`backend/app/api/content.py` 的模块说明。产品代码没有改。

**检查**，都通过：
- `6d8f92f6` 上的规格校验五档 PASS；
- `445b0bfc` 上 26 个用例通过（`-W error`）；
- 不带路径的 mypy、ruff、format。

**变异测试**，判定同上。本轮 5 个变异体：
- 只读 `ready` 的资源；
- 读时再去原站；
- 原站答 200 时才回正文；
- 令牌读不带 `no-store`；
- 404 缺合同要求的 `details`。

去原站的两个变异体请求本地受控站点，不经代理（`trust_env=False`）。

| 运行 | 结果 |
| --- | --- |
| 修复前：本轮名单单独跑，测试是 `fe3e8cb4` 的（分离的检出） | 4 个存活，1 个 INCONCLUSIVE（缺 `details`：jsonschema 抛 ValidationError）。四条意见都由此得到证实。 |
| 修复后：`445b0bfc` 上 15 + 11 + 5 + 5，共 36 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| `r3-tests.out` | `5bcb5ae9c4ec8680da3e18138931f746d3618ecdec336b6ed6b67694dd871703` |
| `r3-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r3-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r3-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| `r3-adr-verify-manifest.out` | `8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c` |
| `r3-adr-verify-docs.out` | `0aa261690da33fdfb63735e4d384b5641f4e3140d80122e36409003676c07f38` |
| `r3-adr-verify-reference.out` | `2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730` |
| `r3-adr-verify-design.out` | `ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `r3-adr-verify-db.out` | `68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92` |
| 名单 `mutants-t006s8-r3.py` | `f07b6ab69cc128e5142738848cd95b8c9c7d4e87e729a4761377405b28f39a4b` |
| 运行脚本 `mutants-judged-5.py` | `9b356227d1595ea55f6285c255b34577b7b6730a588c25e6e8ca6c18352b0229` |
| 修复前 `mutants-r3-before-fe3e8cb4.log` | `f78602703763ff8d8d387964bcfd09730dd83795cef98a406fc8a5b8aec1d674` |
| 修复后 `mutants-445b0bfc.log` | `054426a6068eb6a56ce10b01201a88f09393c386a8b0bbd65295277a5e6e2c1d` |

数据：本轮高、中级 4 条（前两轮 6、4 条），误报 0 条，修复带进来的新问题 0 条。第 3 轮不少于第 2 轮，但第 2 轮少于第 1 轮，还没有连续两轮不减少，照第 5 条继续第 4 轮。

### 第 4 轮（受审 `e02418d1`）：0 高 3 中 1 低，不通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `3808d804521400f626db340a980fc96595182da5c872c54069cad7eb5286c3ca`，`codex.log` 的是 `30fb2af29ae18615f37da859aa47536bc84f4a91ab960267fc89f2da69a2a08a`，副本都在 `reports/runtime/t006s8-port/r4-review/`。

4 条逐条核实，都成立。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R4-01 | 中 | 回收站、`format=ast`、换了当前版本等成功的读只比较 JSON，不看状态码、`no-store` 与合同 | 已修复：所有成功的读都经同一个断言，依次看 200、`no-store`、合同的 `ContentDocument`，再比较整份文档。 |
| R4-02 | 中 | 回复不是 JSON 时，`checked` 抛解码异常，不是断言 | 已修复：解不出 JSON 是断言失败，信息里带着正文。 |
| R4-03 | 中 | 行级安全不起作用时的查询测试只测了不指定版本 | 已修复：不指定、指定当前版本、指定别的版本三种各一次，别的工作区都找不到，自己的找到对应的文档。 |
| R4-04 | 低 | ADR-069 把建版本与切换版本的接口都归到 T027 | 已修复：`createContentVersion` 归 T007（R007），`listContentVersions`、`activateContentVersion` 归 T027（R027）。 |

修复提交：
- 合同 `e985fafe`：ADR-069 第 1 条与验收，`MANIFEST.json`。
- 测试 `924ab81e`：`tests/security/test_content_api.py`，28 个用例。产品代码没有改。

**检查**，都通过：
- `e985fafe` 上的规格校验五档 PASS；
- `924ab81e` 上 28 个用例通过（`-W error`）；
- 不带路径的 mypy、ruff、format。

**变异测试**，判定同上。本轮 5 个变异体：
- 回收站里的读不带 `no-store`；
- 给了 `format=ast` 的读不带 `no-store`；
- 指定版本时回 202；
- 正文不是 JSON；
- 只在不指定版本时查询才写工作区。

| 运行 | 结果 |
| --- | --- |
| 修复前：本轮名单单独跑，测试是 `e02418d1` 的（分离的检出） | 3 个存活，1 个 INCONCLUSIVE（正文不是 JSON：JSONDecodeError），1 个杀死（回 202：指定版本的用例原来就看状态码）。三条中级意见都由此得到证实。 |
| 修复后：`924ab81e` 上 15 + 11 + 5 + 5 + 5，共 41 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| `r4-tests.out` | `5b203decbc85e65199af7c6857a6bb236970a8da38f446a112022b55569b3a1b` |
| `r4-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r4-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r4-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| `r4-adr-verify-manifest.out` | `8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c` |
| `r4-adr-verify-docs.out` | `0aa261690da33fdfb63735e4d384b5641f4e3140d80122e36409003676c07f38` |
| `r4-adr-verify-reference.out` | `2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730` |
| `r4-adr-verify-design.out` | `ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `r4-adr-verify-db.out` | `68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92` |
| 名单 `mutants-t006s8-r4.py` | `092afbab04f4ce9cea5a4f426f05271a2534f85fd41084207f847c56cfe53114` |
| 运行脚本 `mutants-judged-6.py` | `815d7b7189fa7e627180b6d0fe2738045e1303c4976b3e4fda1b4cb4015389b8` |
| 修复前 `mutants-r4-before-e02418d1.log` | `dc3de0a3d1d6820224e43cd9a3399977e68096fbc8f887e2537d86f6c41342f2` |
| 修复后 `mutants-924ab81e.log` | `2b263479d37a21820ef0d06b0c6cb15eff4f115aae64c1bc4a50d96a4acf80ea` |

数据：本轮高、中级 3 条（前三轮 6、4、4 条），误报 0 条，修复带进来的新问题 0 条。

**后续待办**（第 4 轮的 follow_ups）：R006 的发布证明门禁是 G3，本片的测试在 `tests/security`，由 G6 执行。R006 完成时（图片归档等其余部分），要确认 G3 的集成证据也覆盖原站失效以后读正文。

### 第 5 轮（受审 `fb85282b`）：0 高 2 中 1 低，不通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `9bab112fbf89409f7477d6a42b1a5b39a8572112981ef674261637010ef15eea`，`codex.log` 的是 `88967a3019484e8cf3e2e4ae91e129112bbad4efab11a57a0a97a21b0edb1ffe`，副本都在 `reports/runtime/t006s8-port/r5-review/`。

3 条逐条核实，都成立。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R5-01 | 中 | 样本都是平铺的块，看不出丢了块里的块；也看不出把没有块的版本当成“还没有版本” | 已修复，两个用例：<br>- 引用里有段落与图片的网页（`test_extract_job.PICTURED`）：先确认嵌套，再整份读回。<br>- 什么也读不出的网页：抽取任务照样写下 `blocks` 为空的版本（实测如此），照原样读到，不是 404。 |
| R5-02 | 中 | 没有测同时给 `version_id` 与 `format` 的请求（docs/07 第 4 节的写法） | 已修复：<br>- `version_id` 加 `format=ast` 读到那个版本；<br>- 加 `format=markdown` 仍是相同的 422，带 `no-store`。 |
| R5-03 | 低 | 读不写东西的用例只比较了另一版的标题 | 已修复：比较整份文档。 |

修复提交：`0d49e7b7`，只改测试（`tests/security/test_content_api.py`，31 个用例）。

**检查**，`0d49e7b7` 的树上都通过：
- 31 个用例（`-W error`）；
- 不带路径的 mypy、ruff、format。

**变异测试**，判定同上。本轮 4 个变异体：
- 块里的块丢掉；
- 没有块的版本当成没有版本；
- 给了 `format` 时不看 `version_id`；
- 指定版本时 markdown 照 ast 读。

| 运行 | 结果 |
| --- | --- |
| 修复前：本轮名单单独跑，测试是 `fb85282b` 的（分离的检出） | 4 个都存活，两条中级意见都由此得到证实 |
| 修复后：`0d49e7b7` 上 15 + 11 + 5 + 5 + 5 + 4，共 45 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| `r5-tests.out` | `ec1f37613d148abb1ed7221994af068d4f8725368c2877bed2d1085c6e0ca302` |
| `r5-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r5-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r5-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| 名单 `mutants-t006s8-r5.py` | `b94096876a51d05712d1b28a7411083a95a5552000900d25d0525f33e0611f86` |
| 运行脚本 `mutants-judged-7.py` | `2cafe887ef0ed277be68ea672969fb4d87d78cd2e29b56940910052ed66cf955` |
| 修复前 `mutants-r5-before-fb85282b.log` | `8508f15c8964793b0970f6c5a4886889313671e8e3620aff4fbfce6bc2c336d9` |
| 修复后 `mutants-0d49e7b7.log` | `e91ab181b304e9f69339a6de7d5d9bc9522e4bc6e2183c53ade15cf079153be6` |

数据：本轮高、中级 2 条（前四轮 6、4、4、3 条），误报 0 条，修复带进来的新问题 0 条。

**后续待办**（第 5 轮的 follow_ups）：
- 合同没有规定同名的查询参数重复出现时怎么处理（`version_id`、`format` 各给两次），以后统一定。
- Markdown 导出那一片交付时，把本片“`format=markdown` 是 422”的验收换掉（ADR-069 第 4 条）。

### 第 6 轮（受审 `96959d5e`）：0 高 3 中 0 低，不通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `81f9146c8403968f49fc7ee5d40d6c577e20c521fd36484f00215704533456c9`，`codex.log` 的是 `916221d2bb7d219ddfc6ad757d3b0f504d7ea79ab3e349bac8f706e5b8ba4fc5`，副本都在 `reports/runtime/t006s8-port/r6-review/`。

3 条逐条核实，都成立。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R6-01 | 中 | 指定版本的用例每次只有一个不是当前的版本，把指定的旧版本读成另一个旧版本也看不出；不存在的版本号只在没有旧版本的资源上试过 | 已修复：三个版本、当前的是中间那个，按 id 逐个读回，整份比较；同一个资源上不存在的版本号，回的 404 与没有这个资源时一样。 |
| R6-02 | 中 | 整份比较用的是 Python 的 `==`，`1` 与 `1.0`、`true` 与 `1` 都算相等；ADR-054 第 2 条不接受 `1.0` 的标题层级 | 已修复：<br>- 每次读到的文档都按键排序写成 JSON 文本再比较，值的 JSON 类型不同就不相等；<br>- 加一篇带“欢迎关注我们。”的文章，抽取任务把这一段折叠（`attrs.folded` 为 `true`），先核对标题层级是整数、折叠是布尔，再整份读回。 |
| R6-03 | 中 | 只有会话请求过 Markdown，没测令牌请求时同样是不缓存的 422（ADR-069 第 4 条与代价） | 已修复：会话与只有 `resource:read` 的令牌各请求一次，带不带 `version_id` 都试，都是 422、`query.format`、`private, no-store`。 |

修复提交：`0cc55888`，只改测试（`tests/security/test_content_api.py`，34 个用例）。

**检查**，`0cc55888` 的树上都通过：
- 34 个用例（`-W error`）；
- 不带路径的 mypy、ruff、format。

**变异测试**，判定同上。本轮 5 个变异体：
- 指定的不是当前版本时，一律读最新的那个不是当前的版本；
- 同上，一律读最早的那个；
- 标题层级以浮点数发出；
- 折叠的 `true` 以 `1` 发出；
- 只对会话拒绝 Markdown。

| 运行 | 结果 |
| --- | --- |
| 修复前：本轮名单单独跑，测试是 `96959d5e` 的（分离的检出） | 5 个都存活，三条意见都由此得到证实 |
| 修复后：`0cc55888` 上 15 + 11 + 5 + 5 + 5 + 4 + 5，共 50 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| `r6-tests.out` | `75aaa931f419211f51d144ad065f47d7443041388872e622e9f9ecee5bda77f3` |
| `r6-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r6-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r6-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| 名单 `mutants-t006s8-r6.py` | `3fe02bb5ea1d328c96e486db308beaa6d019a5cf187120c127542ea92528434f` |
| 运行脚本 `mutants-judged-8.py` | `9e2473c1bec80756d1a81dfcac405717e6624cb25873f5fce66b475ba3b5bee3` |
| 修复前 `mutants-r6-before-96959d5e.log` | `f4734ae1936757f78a10749226095b44d4ed7d38d5278e2f210caf4fdb043093` |
| 修复后 `mutants-0cc55888.log` | `2e23ed8d6223b4e05afb4a28dc115b5bdf468bcf548224e0126668385814016c` |

数据：本轮高、中级 3 条（前五轮 6、4、4、3、2 条），比上一轮多 1 条，但没有连续两轮不减少，不停审，审第 7 轮。误报 0 条，修复带进来的新问题 0 条；3 条都是测试缺口，产品代码没有改。

### 第 7 轮（受审 `70a8a629`）：0 高 3 中 0 低，不通过；停审，转收口复核

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `8678abf6840547aedee6b48f0324086d26ac091732d2a9fb9d93cb2f4e3156da`，`codex.log` 的是 `bd40e77c70aaef9d5a2eb4beab9f7895bc86b30b8d169d3961900edc538616f6`，副本都在 `reports/runtime/t006s8-port/r7-review/`。

3 条逐条核实，都成立。

| 编号 | 级别 | 意见 | 处理 |
| --- | --- | --- | --- |
| R7-01 | 中 | 令牌只读过唯一的当前版本，带 `version_id` 的令牌请求都在 Markdown 那里先回了 422；也没有令牌读别的工作区的资源 | 已修复，在令牌的用例里：<br>- 只有 `resource:read` 的令牌按 `version_id` 读回另一版，整份比较；<br>- 别的工作区的令牌读这个资源、读这个版本，回的 404 与会话读没有的资源时一样，不缓存。 |
| R7-02 | 中 | 读不写东西的用例用的文章都不在待看里，读时把待看标成已看、或者清掉待看也看不出（D08：`read_later_at` 与 `read_later_done_at`） | 已修复：<br>- 文章用 `options.read_later` 存入，先确认它在待看、没看完；<br>- 读当前版本、读另一版，每读一次都核对资源整行、各版本与审计事件不变。 |
| R7-03 | 中 | 存入地址与来源地址总是同一个，把文档的 `source.url` 换成 `resources.original_url` 也看不出 | 已修复：新用例存入一个会跳转的地址，先确认版本的 `source.url` 是跳转后的地址（ADR-058 第 4 条：WARC-Target-URI），与 `original_url` 不同，再整份读回。 |

R7-03 的建议还提到另可让旧版本的语言或来源与当前版本不同。原先的另一版只改了标题和段落，语言与来源都与当前版本相同：读指定版本时混进当前版本的语言或来源，比较看不出。这一点也采纳了：测试写下的另一版换成别的语言（`en`）和别的采集时间（`source.captured_at`），并断言两者都与当前版本不同。

修复提交，都只改测试（`tests/security/test_content_api.py`，35 个用例）：
- `ec709c40`：R7-01 至 R7-03；
- `6a88936f`：R7-03 的另一点。

**检查**，两个提交的树上都通过：
- 35 个用例（`-W error`）；
- 不带路径的 mypy、ruff、format。

**变异测试**，判定同上。本轮 6 个变异体：
- 令牌的请求不看 `version_id`；
- 令牌的 404 不带 `no-store`；
- 令牌的 404 换一句话；
- 读时把待看的文章标成已看；
- 读时把文章移出待看；
- 文档的 `source.url` 换成存入的地址。

R7-03 的另一点另有 2 个变异体（名单 `mutants-t006s8-r7b.py`）：指定版本时，语言或来源取自当前版本。

| 运行 | 结果 |
| --- | --- |
| 修复前：本轮 6 个单独跑，测试是 `70a8a629` 的（分离的检出） | 6 个都存活，三条意见都由此得到证实 |
| 修复后：`ec709c40` 上 15 + 11 + 5 + 5 + 5 + 4 + 5 + 6，共 56 个 | 全部因断言失败被杀死 |
| 另一点修复前：那 2 个单独跑，测试是 `ec709c40` 的（分离的检出） | 2 个都存活，这一点由此得到证实 |
| 另一点修复后：`6a88936f` 上 56 + 2，共 58 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| `r7-tests.out` | `b21004cae7204b614bc8d09352f508b645cfb9dd9d63c754161c1fe8bb55ec8c` |
| `r7-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r7-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r7-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| 名单 `mutants-t006s8-r7.py` | `c4cf1a062ce17a079e5ae5a04af5ac0c8135ae708219ece0a43669d1a2d13a47` |
| 运行脚本 `mutants-judged-9.py` | `6025cbab69c97b38ecfaae089ae6968b8211b7394e339ed5c428a8ab7bf99c2f` |
| 修复前 `mutants-r7-before-70a8a629.log` | `c41b8f097a90dbb6bb8a4f679f500a760436b3c7839e13bccb885411ed5f8f26` |
| 修复后 `mutants-ec709c40.log` | `0a14bf107428df4cfb9a178d143669bb0b48ccf3cb1842be9a9aee0ad1851ce0` |
| `r7b-tests.out` | `4cb3a0c5d415d9abfa7313f5cb07211b43dee125df7848ab6b59affe593a8483` |
| `r7b-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `r7b-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `r7b-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| 名单 `mutants-t006s8-r7b.py` | `c35f9ceb25577356b3aab04a7ca3fe5fb137fed263bcb9f534aababbdd2b1369` |
| 运行脚本 `mutants-judged-10.py` | `2686ccdfed8d7a8d7764ad11818d3e8470029a93fe9bafedabdd698672deccf7` |
| 另一点修复前 `mutants-r7b-before-ec709c40.log` | `bb3e57d276c9a9fae8733086690ba7b10676cb41de997e99d14faf21392b8093` |
| 另一点修复后 `mutants-6a88936f.log` | `9b443de14cfd6fe6695acef929d5b7f0a1304e82ce07567499c5287bedecda0c` |

数据：本轮高、中级 3 条（前六轮 6、4、4、3、2、3 条）。第 7 轮 ≥ 第 6 轮 ≥ 第 5 轮（3 ≥ 3 ≥ 2），连续两轮没有减少，按审核规则第 5 条停审：不做第 8 轮，对本轮修复（`70a8a629..HEAD`）做一次收口复核。误报 0 条，修复带进来的新问题 0 条；3 条都是测试缺口，产品代码没有改。

**后续待办**（第 7 轮的 follow_ups，与前几轮相同）：
- R006 完成时确认 G3 的集成证据覆盖原站失效后读正文；本片的用例由 G6 跑。
- Markdown 导出交付时换掉临时的 422 验收；同名查询参数重复时怎么处理，仍待统一约定。

### 收口复核（只审 `70a8a629..34d5e4f6`）：0 高 1 中 0 低，不通过 → BLOCKED

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `b59790eabdfa45aaf80e86321647ef151dcbcd41e877dca41ccca77e4ff1f226`，`codex.log` 的是 `1acbd67f1d6cc2d8228af7a974b2d9a1ab5e279a59f0642e9c60cf24ce6b096e`，副本都在 `reports/runtime/t006s8-port/closing-review/`。

| 编号 | 级别 | 意见 | 核实 |
| --- | --- | --- | --- |
| R7-C01 | 中 | R7-02 把读不写东西的用例整个换成了待看的文章，普通文章的那一份没有了：读时只给 `read_later_at` 为空的文章填上时间（把普通文章加进待看），新用例与其他用例都照样通过 | 成立，是第 7 轮修复带进来的覆盖回退（ADR-069 第 3 条：读后资源整行不变）。 |

follow_ups（没有验收依据的新建议，记进后续待办）：
- 令牌的用例只有一个不是当前的版本；只对令牌把任意 `version_id` 读成最新的那个不是当前的版本，仍可能通过（三个版本的选择用的是会话）。
- 指定版本时 `source.url` 仍与当前版本的相同；只在指定版本时混进当前版本地址的实现仍可能通过。

按审核规则第 6 条，收口复核仍有中级问题：本片记为 BLOCKED，不开 PR。修复按所有者的 D4 另开修复单元（`agent/T006-content-fix`，从本记录的提交开始）：只修 R7-C01 这一条及其直接回退，先写失败的复现，独立审核最多 3 轮加 1 次收口复核。

## 修复单元（`agent/T006-content-fix`，从 BLOCKED 的记录 `020a44bf` 开始）

依据所有者的 D4：只修收口复核确认的 R7-C01 及其直接回退，先写失败的复现，再独立审核（最多 3 轮加 1 次收口复核），以前各轮的意见与记录都保留。收口复核的两条 follow_ups 没有验收依据，不在本单元修，记进后续待办。

**复现**：名单 `mutants-t006s8-fix1.py` 的 2 个变异体都只写不在待看里的文章：
- 读时把它加进待看（填上 `read_later_at`）；
- 读时把它记成在读（`read_state` 为 `reading`）。

在 `020a44bf` 上单独跑这 2 个，都存活，R7-C01 由此得到证实。

**修复** `a0a5a844`，只改测试：`test_a_read_writes_nothing` 按 `later` 参数化，分为普通存入与存入待看两种。
- 每种先核对读前的状态：未读；`read_later_at` 普通的为空、待看的有值；`read_later_done_at` 为空。
- 读当前版本、读另一版，每读一次都比较资源整行、各版本与审计事件。

**检查**，`a0a5a844` 的树上都通过：
- 36 个用例（`-W error`）；
- 不带路径的 mypy、ruff、format。

| 运行 | 结果 |
| --- | --- |
| 修复前：本单元名单单独跑，`020a44bf`（工作区，未改动） | 2 个都存活 |
| 修复后：`a0a5a844` 上 58 + 2，共 60 个 | 全部因断言失败被杀死 |

| 文件 | SHA-256 |
| --- | --- |
| 收口复核的运行脚本 `closing.sh` | `6dfa6db022ff09c834cf2ea0f27558eeab98e03e223cf5b692c2caa0ac3fc359` |
| `fix1-tests.out` | `0346ccf83cb10205cc7cb98d86bd240a90a34778576baa7ae58b4e2f19e51656` |
| `fix1-lint-mypy.out` | `4c4a665426bd7e2c31c03fe0525ff1f36866379468f399322f0e59d63cd7d4f7` |
| `fix1-lint-ruff.out` | `82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18` |
| `fix1-lint-format.out` | `964318833f36fc4b46ef2579d502bee6dacc9e35a11a75f619e781887df03cb9` |
| 名单 `mutants-t006s8-fix1.py` | `7631f2402e740e4e065061519f9eb721595d210b6c91f753ccb17cdc9e1016fd` |
| 运行脚本 `mutants-judged-11.py` | `8638ceda6d4abb7361a067d58e0ec5e5d2592d2510b319c821d6141e603d5054` |
| 修复前 `mutants-fix1-before-020a44bf.log` | `afeb914f71b1b63e7e6e817ea9094969ed8c159ebd8ca897395d3306b16e934a` |
| 修复后 `mutants-a0a5a844.log` | `fd0e531947f255a43b9fe905008985dc88b8c0cfa9d5fc71ed1e2506f2bc811e` |

### 修复单元第 1 轮（受审 `020a44bf..c0e03368`）：0 高 0 中 0 低，通过

审核者 Codex `gpt-6.3-astra`，推理 xhigh。`review.json` 的 SHA-256 是 `6d93d5b785ac73f8e440c91937e821c8b8890f4079f03766d46ee650274eeb0a`，`codex.log` 的是 `f4819795944831262d66a9b1d2be9bbf578cd5ccc9f686f17f38b7297e2516b8`，副本都在 `reports/runtime/t006s8-port/fix-r1-review/`。运行脚本 `fix-r1.sh` 的 SHA-256 是 `8cfa2616acfceeab20fe49cfbdbaea1753df08ab7822ac36b3749ade09432795`。

结论：R7-C01 已修复。两种文章每读一次都核对 `resources` 的整行，两个只改普通文章的变异体都会让断言失败。没有新的高、中级问题，没有低级问题要统一修改。本片的 BLOCKED 由此解除，`.ai/state.json` 里的这一条 blocker 一并撤下。

数据：修复单元审 1 轮，高、中级 0 条；误报 0 条，修复带进来的新问题 0 条。

**后续待办**（本片全部 follow_ups，都没有验收依据，不在本片修）：
- R006 的门禁是 G3，本片的用例在 `tests/security`，由 G6 跑；R006 完成时确认 G3 的集成证据覆盖原站失效后读正文。
- Markdown 导出交付时，换掉本片 `format=markdown` 是 422 的验收（ADR-069 第 4 条）。
- 合同没有规定同名的查询参数重复出现时怎么处理（`version_id`、`format` 各给两次），以后统一定。
- 令牌读指定版本只用了一个不是当前的版本，三个版本的选择用的是会话。
- 指定版本时 `source.url` 仍与当前版本相同（采集时间与语言已不同）。
- `written()` 比较版本快照用的是 Python 的 `==`，`canonical_ast` 里值的 JSON 类型变了看不出；以后改成 `exactly()` 那样按类型比较。

最终候选是本记录的提交。全部门禁在它上面跑，结果写在 PR 的描述里，不再为此另加证据提交。
