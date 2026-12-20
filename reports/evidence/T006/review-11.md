# T006 第 11 片审核记录：正文导出成 Markdown（ADR-072）

本片叠在第 10 片 `agent/T006-images-retry` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-072 第 1–7 条；
- 它引用的合同 `contracts/openapi.yaml` 的 `getContent`（`format=markdown`，200 的 `text/markdown`），docs/36 第 4 节（围栏长度），docs/17 第 3 节（未归档的图默认不直接外连）与第 7 节（管道与换行的转义），ADR-064（应用自己读 Markdown 的 `content.markdown`），ADR-069（查找、404、不缓存）。

本片的改动：
- 合同（提交 `3fa1965`）：ADR-072；docs/29 第五十四批；`MANIFEST.json`。
- 实现（提交 `f57532b`，变异测试的修正 `9fc7c7c`）：
  - `backend/app/content/export.py`（新）：文档转成 Markdown。
  - `backend/app/api/content.py`：`format=markdown` 不再回 422，回 `text/markdown; charset=utf-8`，不缓存。
  - `tests/unit/test_content_export.py`（新）：29 个用例，其中 17 个是读回的用例（应用自己读得出的 Markdown，读成块、导出、再读，块相同）。
  - `tests/security/test_content_api.py`：导出的回复、给了 `version_id` 的导出、404 的各种情形加上 `format=markdown`；422 的用例改为大小写不对的 `Markdown`。
- 手写约 230 行代码与 260 行测试。

审核之前的检查，都通过：
- `tests/unit/test_content_export.py` 29 个，`tests/security/test_content_api.py` 10 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1328 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写代码时的发现（都在提交以前改了，写进了 ADR-072）：
- 用自己的解析器读回导出的文字，找出几处读回不同的写法：
  - 紧凑列表的项后面接代码块、引用、标题时，空一行会让整个列表变成松散列表；
  - 两个同类列表前后相接会被读成一个；
  - `- ---` 会被读成分隔线；
  - 链接地址里的括号用百分号编码会改变地址。
- 一个没有写成链接的标记（比如协议不允许的链接）在行首时，它的文字也要按行首转义，不然 `- a` 会变成列表。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–10 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

在分离的检出里，每个变异体各跑一次 `tests/unit/test_content_export.py` 与 `tests/security/test_content_api.py`（`-x -W error`）。

第一次，`f57532b`：
- 脚本（SHA-256 `072310574ad27b7d0bf50649bf1919614eee57eca09f612e3e7dbd9fadd3b224`）有 54 个变异体；
- 日志 `t006s11-mutants-f57532b.log`（SHA-256 `01b0cc9bd212bf41a2009d4f3a0feff400a1d1ca8d92879df34464de617f7732`）；
- 52 个被杀，2 个活了下来：
  - “只转义第一行的行首”：测试里换行前的文字都不在标记之后。加了一个用例：标记后面的文字换行，新的一行照样按行首转义。
  - “项的文字在段落里时不算松散”：这条判断是多余的。段落本来就不能紧接一行文字，项因此已经算松散。去掉了这条判断，脚本里也去掉了这个变异体。

第二次，`9fc7c7c`：
- 脚本 `reports/runtime/t006-mutants/mutants-t006s11.py`（SHA-256 `2b910dd2ed96e21947ba272c28a44761ec87da633c004591fff9cd4ebf533ba6`）有 53 个变异体，每个去掉或削弱一条规则：
  - 文字：`*`、`|`、`\` 不转义；行首的 `-`、数字不转义；只转义第一行的行首；软换行；表格里的换行照正文写；首尾空白照留；没有写成链接的标记在行首不转义；换行后的标记不算行首。
  - 标记：反引号不够；代码片段不加空格；表格里代码的管道不转义；公式里有 `$` 也写；不写公式；任何协议都写成链接；地址里的括号、管道、空白不转义；链接里的链接；不写删除线、上下标；交叉的标记照写。
  - 块：围栏只用三个反引号；任何语言都写；公式块不用围栏；分隔线 `---`；引用的空行带空格；总有表头；不占跨格；表格不写说明；已归档的图片不写；没归档的写成图片；排除的图片照写；图片不写说明。
  - 列表：任何起始编号；编号不封顶；缩进不看标记的宽度；总是紧凑；总是松散；起始编号不是 1 的有序列表也紧凑；空的第一项也紧凑；只有列表能紧接文字；两个引用也紧凑；不轮换标记；排除的项照写。
  - 文档：排除的块照写；标题总写；标题从不写。
  - 接口：`markdown` 当成 `ast`；别的媒体类型；导出的回复可以缓存。
- 日志 `t006s11-mutants-9fc7c7c.log`（SHA-256 `9afdf25391ff01f76b0f684f718ea25e9249d277a8143a407044eebcee66bd33`）。未变异 39 个通过；53 个变异体全部被杀。

两次期间机器上都没有跑别的测试。

## 门禁

`9fc7c7c` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 08:07–08:43 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1328） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2198） |

结果在 `reports/runtime/20261209T160757-gates/gates.json`（SHA-256 `102d2ea04cddd4a3ed963b9de4af642362df8a3a8cfae6dc30cd18d5919c548c`），副本在 `reports/runtime/t006s11-gates-9fc7c7c/`（不入库）。


## 移到第十片的移植分支（2026-12-20，审核以前）

原分支 `agent/T006-markdown-export` 叠在旧的第十片上，旧链上的第 8 片（getContent）没有照原样合并：它经修复单元另行合进了 main（#123，`7cf70ce5`），接口与用例都改写过（ADR-069：本接口自己的 404、422 不缓存，合同以外的查询参数是 422，`id` 只认合同的 UUID 写法，用例改用抽取任务写下的版本）。所以本片的 4 个提交挑到第十片的移植分支 `agent/T006-images-retry-land` 的 `e8fb99f0` 上，新分支 `agent/T006-markdown-export-land`：

| 原提交 | 新提交 | 冲突与解决 |
|---|---|---|
| `3fa1965` ADR-072 | `c154e7a7` | `docs/29`：第五十四批按批次号排；`MANIFEST.json` 重新生成；ADR-072 加移植补充（下面） |
| `f57532b` 代码与用例 | `685a3cb8` | `backend/app/api/content.py`：落地的 `ContentQuery` 与 404、422 的头照旧，`format=markdown` 在找到版本以后回 Markdown；`tests/security/test_content_api.py`：用落地的用例，本片的用例按落地的辅助函数重写（下面） |
| `9fc7c7c` 变异的修正 | `f84861f6` | 无 |
| `5c0dcb7` 记录 | `f42ad160` | 无 |
| （移植时加） | `6ad5c844` ADR-072、`84341df7` 代码与用例 | 代码以换行结尾时不再多加一个换行（下面“结尾的换行”） |

**移植补充**（ADR-072 第 1 条与验收，`c154e7a7`）：
- ADR-069 第 4 条留到本片的 422 不再回；本接口自己回的 404、422 照旧不缓存；合同以外的参数与取值（包括大小写不对的 `Markdown`）照旧 422。
- 导出也是读：什么都不写（ADR-069 第 3 条）。
- 验收里的接口用例补上令牌、403、`Markdown` 的 422 与读前读后不变。

**用例的改写**（`685a3cb8`，`tests/security/test_content_api.py`）。落地的用例读抽取任务写下的版本（一篇从本地受控站点存入、抓取、清洗的文章），另一个版本由数据库管理员写在旁边。本片的用例改成：
- `test_format_markdown_sends_the_version_as_markdown_not_cached`（4 个：会话与有 `resource:read` 的令牌，当前版本与指定的另一个版本）：受控页面 `MARKED` 有管道在行内代码与单元格里、地址里有括号的链接、内容里有三个反引号的代码块；回复 200、`text/markdown; charset=utf-8`、`private, no-store`，正文等于 `export.markdown(那个版本的文档)`，不等于另一个版本的导出，开头是文档标题与页面的一级标题，几处转义照 ADR-072 第 3–5 条；令牌没有 `resource:read` 时 403。
- 404 的用例加 4 种 `format=markdown` 的请求（别的工作区、不存在的版本、别的资源的版本、还没有版本），10 个回复去掉追踪号以后整个错误对象相同，都带 `no-store`。
- 422 的用例加 `format=Markdown`。
- “读不写东西”的用例每次读以后再读一次 Markdown，资源的行、版本与审计事件都不变。
- 去掉落地的 `test_markdown_is_a_422_not_kept_till_its_slice`。

**结尾的换行**（`6ad5c844`、`84341df7`）。挑过来的 4 个提交在 `f42ad160` 上做完整检查：3103 个通过，3 个失败（`check-f42ad160/tests.out`），都是 `tests/unit/test_content_export.py` 里读回的往返用例中带代码块的三个（列表项里的、引用里的、单独的）。原因：现在的链上，应用读 Markdown 围栏得到的代码以换行结尾（`content.markdown` 逐字保留），导出又在代码后面加一个换行，读回时多出一个空行；原来的链上读回的代码没有结尾的换行，所以没有暴露。修法：代码以换行结尾时，那个换行就结束最后一行，结尾的围栏紧接着写（`export._fenced`）；ADR-072 第 5 条与验收补上这一点（移植补充），docs/29 第五十四批同句。单元用例加两条按文字的断言（`"a\n"` 写成 ```` ```py\na\n``` ````，`"a\n\n"` 保留那个空行），变异脚本加两个变异体（照旧多加换行；把结尾的空行也吃掉）。

**复现。** 接口：用例照移植后的样子，接口退回第十片移植的 `e8fb99f0`（`format=markdown` 是 422）：7 个失败、30 个通过（`port-repro/before.out`），失败的都是 Markdown 的读拿到 422（Markdown 的四个读、404 的用例、“读不写东西”的两个）。导出：上面 `f42ad160` 的 3 个失败。

**变异（新的判定）。** `reports/runtime/t006s11-land/mutants-t006s11land.py`：本片原有的 53 个（`t006-mutants/mutants-t006s11.py`，原来以 `-x` 跑、只看退出码），接口那 1 个按落地的写法改了匹配的文字（`query.format`），去掉的规则不变；加移植的 4 个：留着第 8 片的 422；`Markdown` 不论大小写都收；Markdown 的 404 可以缓存；Markdown 的读把文章记成正在读。加结尾换行的 2 个（上面），共 59 个。导出的变异体跑 `tests/unit/test_content_export.py` 与上面的 Markdown 用例，接口的变异体跑整个 `tests/security/test_content_api.py`。判定同第九片：同样的用例全部跑完，以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。

**检查**（`reports/runtime/t006s11-land/check.sh`，每一步在有内存上限的作用域里）：
- `f42ad160`（挑过来的 4 个提交）：ruff、format、mypy 通过；用例 3 个失败、3103 个通过（上面“结尾的换行”）；变异体的基线（不变异）就失败，没有跑变异体。
- `84341df7`（修复以后）：ruff、format、mypy 通过；单元、合同与内容、抽取、结构、图片、迁移等安全用例 3106 个通过（`-W error`）；变异体 59 个全部以断言失败杀死，没有 ERROR、INCONCLUSIVE，跑完树是干净的。

本片从没经过 Codex 审核（上面“审核”一节）：移植以后做完整的第 1 轮，基线是 `e8fb99f0`。

原始结果的 SHA-256（`reports/runtime/t006s11-land/port-hashes.txt`）：

```
83ab31c8abf284b5a8717112e5f77694c068f7b06443c1a6d595a6553cea3aa8  t006s11-land/mutants-t006s11land.py
3e724ebfa660135a42ec1e9b5784c2d5d0b260c5e93f6dda99df649d02d5609e  t006s11-land/port-repro.sh
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  t006s11-land/check.sh
68528b8cf977b94e2a1553d1d9efe2b43b66602d3c2c64e3d756185a0535105e  t006s11-land/port-repro/before.out
ae5b2ad795b24f05d4bec4616498e4c4aa984dde8260284e684ef1f9ad45e05a  t006s11-land/port-repro/tree.txt
efb620fda567746dbb0a2573a50b70f75e62c1ec3a95fcfdf12f450474d7276c  t006s11-land/check-f42ad160/head.txt
624c3665076b64fcf7af6bee0681395e1111797d4a0a0498cb222aa41b7886d1  t006s11-land/check-f42ad160/exits.txt
693c79008c1731f2070ee279cc2cf0b234923eb9dde050fb26aabcc7c445ba56  t006s11-land/check-f42ad160/tests.out
41ae9232ec9d631581f3aca8691f67f01f76a23ae00bc8ff83f81149db86617c  t006s11-land/check-f42ad160/mutants.log
01bfdf686820d5e2c033af385c4ca8f51795e61e448e88b1fa19a8854e8c2cba  t006s11-land/check-84341df7/head.txt
ea106f22050fafc97674d0f6a4244218e4b2ee6a2a4262b6d87cfb65798827f4  t006s11-land/check-84341df7/exits.txt
ee2b1ffec9cc2e2272fc2f240e2b220b2f432532e01ba4a35dd14b10091d2277  t006s11-land/check-84341df7/tests.out
dc1eb9a375e51fe8871e33f7f85de6545051095efe76d44c0a27c5224a539f12  t006s11-land/check-84341df7/mutants.log
```
