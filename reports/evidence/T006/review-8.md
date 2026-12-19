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
