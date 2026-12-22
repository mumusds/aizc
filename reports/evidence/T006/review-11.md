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



## 移植分支的审核：第 1 轮（2026-12-20）

`reports/runtime/t006s11-land/review-r1.sh d9443721`，基线 `e8fb99f0`（第十片的移植分支），模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s11-land/review-r1/codex-review-20261220T143017Z-r1.u60gFQ/`。结论 changes_requested：8 高 7 中（高、中合计 15），没有跟进项。逐条用探针核实（直接调用 `export.markdown`，再用应用的读取器 `content.markdown` 读回），15 条都成立：

| 编号 | 级别 | 问题 | 核实 |
|---|---|---|---|
| R1-01 | 高 | 文字里的 `!` 紧挨链接，读成图片（会加载外部地址） | 成立：文字以 `!` 结尾、后面是链接时，读回是图片 |
| R1-02 | 高 | 表格按跨格展开，没有总量限制 | 成立：8 KB 的文档峰值 317 MB |
| R1-03 | 高 | 合并单元格摊平，违反 docs/10 第 2 节；格数不同的行被补齐 | 成立 |
| R1-04 | 高 | 文末没关上的围栏读回时多一个换行 | 成立；按 CommonMark 无法写出，记为第 6 条的例外 |
| R1-05 | 高 | 单元格里有换行的代码丢掉换行与缩进；单独的回车不算换行 | 成立 |
| R1-06 | 高 | 相接的代码片段的反引号连在一起，改写了代码；`~~` 挨着标点读不成删除线 | 成立 |
| R1-07 | 高 | 公式写显示的文字，不写标记存的 `tex`；TeX 可以拼出外部图片 | 成立 |
| R1-08 | 高 | 标题、代码、公式、表格、图片、分隔线里的块不写 | 成立 |
| R1-09 | 中 | 代码里的链接丢掉 | 成立 |
| R1-10 | 中 | 地址里的 `&copy;` 读回时成了字符 | 成立 |
| R1-11 | 中 | 512 层嵌套的标记递归出错；标记逐个扫描剩下的全部，2 万个用 6.8 秒 | 成立 |
| R1-12 | 中 | 以 `- 3. 乙` 开头的项写成松散列表；`* + -` 成了分隔线 | 成立 |
| R1-13 | 中 | 多行的标题写两遍 | 成立 |
| R1-14 | 中 | 图片的文字不写；mailto 的图片地址写成链接 | 成立 |
| R1-15 | 中 | 说 422 不缓存，可请求校验回的 422 不带 Cache-Control | 成立：校验的 422 由 `errors.py` 回；422 不是缓存默认会存的回复，改写说法 |

**修复**（`6f6eb60b` ADR-072 就地修订与 docs/29 第五十四批、MANIFEST；`ec8acd2e` 代码与用例，`backend/app/content/export.py` 重写，`backend/app/api/content.py` 只改文档字符串；自查补的 `e71b5c34` ADR-072 与 `67e56255` 代码与用例，见下面“自查”；存活变异体的用例 `73c081e2`，见下面的检查）：
- R1-01：`!` 加进 ESCAPED。
- R1-02、R1-03：每格只占一格、代码放得进 GFM 格子的表格写 GFM，每行照自己的格数；别的写成安全的 HTML 表格，跨格是 `colspan`、`rowspan` 属性，不展开。
- R1-04：照写并记为第 6 条的例外（只有文末没关上的围栏读得出没有结尾换行的代码）。
- R1-05：换行按 CommonMark 读（`\r\n`、`\r`、`\n`）；HTML 表格里有换行的代码写成 `pre`，换行写成字符引用，整张表仍是一个 HTML 块。
- R1-06：相接的代码片段写成一个（第 6 条的例外）；`~~` 只在按左右侧规则读得成删除线时写，否则只写文字。
- R1-07：写标记的 `tex`；TeX 里有 `](`，或 `<` 后面是字母、`/`、`!`、`?` 时只写文字（UNSAFE_TEX）。
- R1-08：每种块都在后面写它里面的块；紧凑列表的判断把有块的块当作不能紧接。
- R1-09：代码在链接开始、结束的地方断开，链接写在外面。
- R1-10：地址里的 `&` 加反斜杠。
- R1-11：标记至多嵌套 32 层（MAX_NESTING），更深的只写文字；标记按下标扫描，每个标记只看一次。工作量线性没有按时间断言的用例（规则不许按墙钟断言），HTML 表格的用例按输出长度断言跨格不展开。
- R1-12：没有文字的项第一个块可以是任何列表；`-` 项里第一个无序列表用 `+`。修这条时发现按旧写法检查第一项是否写出东西（`_item(items[0])`）随嵌套层数指数增长，改成只走一遍的 `_writes`。
- R1-13：标题与第一个块比较时换行当空格；一、二级标题里有换行时写成 setext 标题，别的标题换行写成空格。
- R1-14：图片后面写说明，再写图片块的文字；没归档的图片只认 http、https 的地址。
- R1-15：ADR-072 第 1 条与 `content.py` 的文档字符串改成：本接口自己只回 404，不缓存；422 由请求校验回。

**自查**（提交上面两个以后，送审以前）：
- HTML 表格的路径没有照 R1-09 断开代码：格里代码中的链接照旧丢掉。`67e56255`：HTML 表格的标记也经 `_cut`，代码在链接开始、结束的地方断开；先加的断言在 `ec8acd2e` 上以断言失败（`a b c` 整段是代码、`b` 是链接的一格），修了以后通过。ADR-072 第 5 条 HTML 表格一项与验收同句（`e71b5c34`），docs/29 第五十四批同句。
- GFM 表格每行照自己的格数写，比表头长的行：应用的读取器留下表头以后的格（ADR-064），照 GFM 规范读的阅读器丢掉它们；比表头短的行，阅读器（应用的也是）补上空的格（探针：`| c |` 读成 `['c', '']`）。保留这个写法（应用读得回），写进 ADR-072 的代价（`e71b5c34`）。

**复现**（`reports/runtime/t006s11-land/r1-repro.sh 67e56255`：用例照 `67e56255`，`export.py` 与 `content.py` 退回 `6f6eb60b`，跑完还原，树干净）：`r1-repro/before.out` 25 failed, 64 passed。24 个以断言失败（读回的往返用例 10 个、照 ADR-072 读回的 3 个、其余 11 个各测一类写法），合起来覆盖 R1-01–R1-03、R1-05–R1-08、R1-10、R1-12–R1-14，每个用例对应哪条见各自的文档字符串与 `before.out` 的 FAILED 行。R1-11 的用例读 `export.MAX_NESTING`，修复以前没有这个常量，以 `AttributeError` 失败，不算复现；补跑 `r1-repro-f11.sh`：同样退回的 `export.py` 只加上这一个常量（不动别的行），用例以断言失败（`'RecursionError' == …`，`r1-repro-f11/before.out`）。没有失败用例复现的：R1-04 照写、记为例外，不改代码；R1-15 只改说法；R1-09 在相接代码的用例里排在先失败的断言后面，由“代码不在链接处断开”的变异体证明；R1-11 的线性扫描没有按时间断言的用例（规则不许按墙钟断言）。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r1.py`，101 个）：移植时的 59 个，36 个照旧，23 个按重写的代码改了匹配的文字（去掉的规则不变）；每条审核意见至少一个（R1-15 只改说法，没有）；HTML 表格的转义、协议、表头、嵌套、代码在链接处断开各一个。判定同前：同样的用例全部跑完，以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。

**第一次检查**（`check.sh 67e56255`，`MUT=mutants-t006s11land-r1.py`，`reports/runtime/t006s11-land/check-67e56255/`，2026-12-20 16:25–16:43Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与内容安全用例 3129 个通过（`-W error`）。修复以后先跑过导出与 getContent 的用例（`r1-after/`）：89 个通过。变异体 101 个中 90 个以断言失败杀死，11 个存活。都是用例没有单独走到那条规则，规则本身没有错；补用例，不改产品代码（`73c081e2`）：

| 变异体 | 为什么存活 | 补的用例 |
|---|---|---|
| R1-03：没有表头时空表头只照第一行宽 | 没有表头的用例里第一行最宽 | 第二行比第一行宽：空表头照最宽的一行（照 GFM 读的阅读器才留得下那一格） |
| R1-05：GFM 收下有换行的代码 | 用例里同一张表还有边上带空白的代码，照样写成 HTML | 每个原因单独一张表（另一格是普通文字）：只有换行、只有边上的空白，各写成 HTML |
| R1-05：GFM 收下边上带空白的代码 | 同上 | 同上 |
| R1-06：结尾的 `~~` 不看外侧 | 只测了开头一侧 | `a.b` 删除 `a.`：里侧是标点、外侧是字母，只写文字 |
| R1-06：不看里侧的空白 | 原来的用例外侧是字母，开头一侧的规则已经挡住 | 外侧是标点或边界、里侧是空白（`a, b` 删除 ` b`，`a ,` 删除 `a `）：只写文字 |
| R1-09：与前面的代码重叠的代码不丢 | 重叠的代码在 `_marked` 里也被当成跨界的丢掉，只有被链接切开的那一段会回来 | 代码 0–2、代码 1–5、链接 3–5：后一段代码整个不写，链接里是文字 |
| R1-11：HTML 表格不限嵌套层数 | 嵌套上限的用例只走 Markdown | 同样 1000 层的上标放进要写成 HTML 的格子：至多 33 层，没有 `RecursionError` |
| R1-12：带说明的表格也算能紧接 | 列表项里的表格用例没有说明 | 带说明的表格跟在项的文字后面：松散（不然说明与项的文字读成一行） |
| HTML：代码不转义 | HTML 的用例里代码没有要转义的字符 | 格里的代码是 `<b>&`：写成 `&lt;b&gt;&amp;` |
| HTML：链接里的链接照写 | 只在 Markdown 的用例里测过 | HTML 格里的链接套链接：里面的只写文字 |
| HTML：跨界的标记留下 | 同上 | HTML 格里删除 0–2、上标 1–4：上标不写，文字照写一次 |

每个补的情形先用探针（`reports/runtime/t006s11-land/s11surv.py`，只在内存里套上变异体，不改文件）核对过：提交的代码与对应变异体的输出不同，读回的结果符合 ADR-072。

**第二次检查**（`check-survivors.sh 73c081e2`，`check-73c081e2/`，2026-12-20 17:11–17:21Z，只改了用例，所以只跑这些项）：ruff、格式、mypy 通过；导出的 53 个单元用例通过；变异体 101 个全部以断言失败杀死（94 个跑完导出的用例与 getContent 的 Markdown 用例共 57 个，7 个跑完 getContent 的 37 个用例）。开始与结束时树干净。

**审核没有核对的。** Codex 按只读限制没有跑用例；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r1-hashes.txt`）：

```
3ea0f9593a6aee46cef2153ce86267ce01a4de3871935363379cea12965a2393  check-67e56255/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-67e56255/format.out
8fb8238949e0810f74af2141cb09bd14132cd4a580815962101d1b5efa8536cb  check-67e56255/format.result
d929de980432797003096b282501ca895c5e17b229445062760f37e6d328dbe3  check-67e56255/head.txt
c4f07e9a0af470d334270c820bb6046f56b1fc9d99eb604dea8b517f5c56f053  check-67e56255/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-67e56255/mutants.out
1859b4d5f30b02091bae2382a5ca47a8a001b7e42758882f51ba972ee2975894  check-67e56255/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-67e56255/mypy.out
5e04a84276ba68ded0d98f530831c98a6616a22b83727167fa3a0651c2de2837  check-67e56255/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-67e56255/ruff.out
530e269537b5ef2cf948a9bf2d638ad50d244defd0cfcf5cb5ccc21fd3315230  check-67e56255/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-67e56255/status-after.txt
f0b549029aef8125f72d1c2f1d264094ed2ed5ea62ff1cbd0c17174cccb18e52  check-67e56255/tests.out
d51afa214f954132d37db2fcb7f1fc7cec8e5ef1560d27421f03f2291d35fb1c  check-67e56255/tests.result
928916e029434bb69502ec92645265be0c468bfd8c67b2c94179df51d6cb6684  check-73c081e2/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-73c081e2/format.out
e5a76315cd2b3978628b2a10d91e9a0cccc4df782cbedea4a1b9a8e509dc4967  check-73c081e2/format.result
12e52e38a2dacec970fcf60c3e01d6fc742bcb81605c413cdf5f2f520d394c6d  check-73c081e2/head.txt
f427372ce3032ffc6e9b25e6080cd8792f68f5087575354ae3d8bce14fbb696a  check-73c081e2/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-73c081e2/mutants.out
a88b6a770bc12a8fcc489aea3c1ffd8a9f2eb40733c1f5d83c9f9ee91b1ad486  check-73c081e2/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-73c081e2/mypy.out
3596e1daa41ff123d55b7a56fe20c0657644f9bf543a156be761ec1c4f38be7f  check-73c081e2/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-73c081e2/ruff.out
aefbe667575896944992e7e3ea68e15a70035e2a5802f0f0cd05c171c9024dcc  check-73c081e2/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-73c081e2/status-after.txt
199487b79d92d9ce142106c55ffbddaedc1679ceb35912aad7cab2849a7e2609  check-73c081e2/tests.out
071deff422834335da3d590047d9941bfd366fb6c074e73ba2eed3ba2abd2760  check-73c081e2/tests.result
c7db441b324aababff6e89dd4d60bf7841adab99c9642593dbe93173d531beda  r1-repro/before.out
321b559c81837e64987d1157d27de5adcdc1c8a3b4e19580d34d03950aad72e9  r1-repro/before.result
7a6cd24e1d1f96ed700ad5da67e95d00b19c6d4dd3fa7c7f9da99e06da36fd8a  r1-repro/exits.txt
ad22168ec28564a9cd5bd6533ca4e63fd7415e61667439684d3255d9f6cd9f61  r1-repro/tree.txt
5f7bcf45e160f53371ccc4a54ce5fb9decdabd6f98a4068a3c40495d32304e28  r1-repro-f11/before.out
0eadc5190f9955d5f64a1411a2b8968ef49d94ab2801219d46d838cff2bde39a  r1-repro-f11/before.result
0998399e681649e2e920c1cbc084e691f77f8450a10d3d96973b5e7dda0d831a  r1-repro-f11/exits.txt
a88f20d34d3015582c35695549f3cc0e294794b45da3795e463f5be516a0309f  r1-repro-f11/tree.txt
2615af82d0f96c643a368a667709a52eb65e8f08b04e343f17093e62f781c082  r1-after/after.out
92d53f04eeca7136a12d66a069cb772ccd8ceb5646d10c5af431d52ff7f1d580  r1-after/after.result
f09b0d12c857c8b1dc80600ec75413ba1edd203c73629c1a3d5b4d0da25f9f48  r1-after/exits.txt
9b5b53060cefa563fe8bf6c6153c5c37e9d3825d20e2b0cc127b7c84d8939b8e  mutants-t006s11land-r1.py
bbdb510581c67a116c73c4b281c735936974efd6f63b665bbee410c61cbb67c0  r1-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r1-repro.log
1c3fee9d72fe7a8772c2182fc984469de91a0d888511e3553d00ded1d1f8a105  r1-repro-f11.sh
7fcb674ea4584e0a1ff2ab2596a7a12f2f5b2003cac0c3e34b0c436de9cc2f23  r1-repro-f11.log
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
b603094bc184882a63252a3c0c21c60524d6b45bf3f4483eddb1cada88f4409b  check-survivors.sh
86f8aa645d2c22693e0074a8e24aa2acfc3f953ece89239c3d7f401d792d1f0e  s11surv.py
d47d9b57e3bf45d6767931ecf28f283d7bca17000f0885b8a5f184e66012cc58  review-r1/codex-review-20261220T143017Z-r1.u60gFQ/codex.log
686bb82531f9b0f0467fb1a601431cc1873f1bccc12ec3a98eb00eb5e523438e  review-r1/codex-review-20261220T143017Z-r1.u60gFQ/meta.txt
b4ace7b157e45661dd79da100599520057fba0d4fa71c62bdd0dc86ceb62983b  review-r1/codex-review-20261220T143017Z-r1.u60gFQ/prompt.md
ed805d0f8272ad3fcd48e2c193bea4f31c93394377143e35ba7a009d9acc7939  review-r1/codex-review-20261220T143017Z-r1.u60gFQ/review.json
```


## 移植分支的审核：第 2 轮（2026-12-20）

`reports/runtime/t006s11-land/review-r2.sh ddeac16e`，基线 `e8fb99f0`，关注点只列第 1 轮以后的修复提交（规则 8）。模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s11-land/review-r2/codex-review-20261220T172413Z-r2.zgHTgb/`。结论 changes_requested：7 高 7 中（高、中合计 14，第 1 轮 15），没有跟进项。审核自己写明它的探针用的是本地的 markdown-it-py 3.0.0，没能跑完整的 `content.markdown.blocks`；这里逐条用探针（`export.markdown` 写出，再用应用的读取器读回，锁定的 4.3.0）核实，14 条都成立：

| 编号 | 级别 | 问题 | 核实 |
|---|---|---|---|
| R2-01 | 高 | 列表项、引用里的代码只按 `\n` 加前缀，单独的回车后面那一行没有前缀，围栏提前结束 | 成立：列表项里 `abc\rdef` 的代码，后面的项被吞进代码 |
| R2-02 | 高 | 行首两个起止相同的删除写成 `~~~~a~~~~`，读成围栏，吞掉后面的段落 | 成立 |
| R2-03 | 高 | 紧凑列表里，引用后的表格、两张 GFM 表格、HTML 表格后的代码连成一块 | 成立，三种都是 |
| R2-04 | 高 | 项的文字后紧接 setext 标题，文字读进标题 | 成立 |
| R2-05 | 高 | 只写文字的删除让前后两段拼出 `1.`、`23)`，读成有序列表 | 成立 |
| R2-06 | 高 | `$x$` 后面紧接 ASCII 字母或数字，应用不读成公式；以数字开头、末尾反斜杠的 TeX 同样 | 成立 |
| R2-07 | 高 | HTML 表格不写公式标记存着的 TeX | 成立：`a  b` 写成 `a b` |
| R2-08 | 中 | 范围相同的链接总写在删除外面，读回顺序变了 | 成立 |
| R2-09 | 中 | 代码块、公式块上的标记丢掉，ADR 没有说 | 成立（读代码） |
| R2-10 | 中 | 判断 GFM 表格时逐段重读重叠的代码，平方级 | 成立（读代码，5000 字的格要读 1250 万字） |
| R2-11 | 中 | 嵌套上限实际是 33 层；用例从常量推出预期 | 成立：32 个、33 个同范围的上标都写 33 层 |
| R2-12 | 中 | 标题比较把回车换行当两个空格，标题写两遍 | 成立：`甲\r\n乙` 的标题与 `甲\n乙` 的一级标题 |
| R2-13 | 中 | 能读回的说法没提读取器的界限：补上的标题、换行让正好在界限上的文档超限 | 成立：20,000 个块、200,000 个字符的代码，读回被拒 |
| R2-14 | 中 | 接口用例删掉了 `format=markdown` 的合同断言 | 成立：合同去掉 `markdown` 时成功用例照样通过 |

核实时另外发现两处，一并处理：
- 起止不同的嵌套删除同样读错：`~~a~~b~~c~~` 读成并排的两个删除。所以 R2-02 的规则扩大成：删除里的删除（起点相同的也算），以及正好从前一个删除的终点开始的删除，都只写文字。
- 只有一列、只有表头一行的 GFM 表格，应用的读取器读成一段文字；两列以上的、有表体的照样读成表格。导出照写 GFM：照 GFM 读的阅读器读得成表格。这一条写进 ADR-072 的代价。

**修复**（`7692d248` ADR-072 就地修订、docs/29 第五十四批、MANIFEST；`edbfc27d` 代码与用例，`backend/app/content/export.py`、`tests/unit/test_content_export.py`、`tests/security/test_content_api.py`）：
- R2-01：`_indented` 按 CommonMark 的三种换行分行，每行保留原来的换行，都加前缀。
- R2-02：标记经 `_cut` 排好以后，`_apart` 去掉起点在前一个写出的删除里面、或正好在它终点上的删除，文字照留。
- R2-03：紧凑的判断只算写出东西的块。相邻两块会连成一块时写成松散列表：两个引用；列表或表格后面的表格；HTML 表格后面的任何块。引用后面是表格时，引用以一行空的 `>` 结束，仍然紧凑。
- R2-04：多行的一、二级标题（setext）不算能紧接文字；`_setext` 与 `_heading` 共用。
- R2-05：行首的转义改在整行写好以后做（`_line_starts`）：标记的各段先拼起来，再看每一行的开头。代码片段、地址、TeX 里没有换行，所以写出的换行都是硬换行。
- R2-06：公式成了一种片段，写的时候看后面：紧接的 ASCII 字母或数字写成字符引用（`&#116;`）。以数字开头的 TeX，以及末尾奇数个反斜杠的 TeX，只写文字。
- R2-07：HTML 表格的公式写 `$…$`：TeX 照 Markdown 的取法，按 HTML 转义，有 `$` 或换行时只写文字。
- R2-08：范围相同的标记照原来的先后里外嵌套，只有代码放在最里面。
- R2-09：文字公式带上它的标记写成段落。代码块与 TeX 公式块上的标记写不出，列入 ADR-072 的代价。用例用抽取器的输入（包住 `<pre>` 的链接与删除）。
- R2-10：每段代码的范围在格里换行的位置中二分查找，不再切片重读。
- R2-11：深度从 0 起，到 32 就停（`>=`）。用例写死 31、32、33、1000 层的预期（31、32、32、32），Markdown 与 HTML 表格都测。
- R2-12：比较与文档标题都用 `NEWLINE`，回车换行算一个空格。单行标题的回车换行折成一个空格时，标记跟着移位（`_one_line`）。
- R2-13：ADR-072 第 6 条写明读回受读取器的界限（ADR-056 第 12 条），代价里也写。用例测界限上与少一个的两种：19,999 个块补上标题后读回 20,000 个，20,000 个块被拒；199,999 个字符的代码读回 200,000 个，200,000 个被拒。这条只改说法与用例，不改代码。
- R2-14：成功用例先断言合同接受请求里的每个查询参数（`format=markdown`，给了 `version_id` 时也算）。

**复现**（`reports/runtime/t006s11-land/r2-repro.sh edbfc27d`：用例照 `edbfc27d`，`backend/app/content/export.py` 退回 `7692d248` 时的样子，跑完还原，树干净）：`r2-repro/before.out` 23 failed, 93 passed，23 个都以断言失败：R2-01（列表项与引用里代码的单独回车）、R2-02 与另外发现的那一处（4 个：行首同范围的删除、相接的删除、删除里的删除两种）、R2-03 与 R2-04（2 个：引用后接表格的项读回、会连成一块的各种相邻块与 setext 标题）、R2-05（2 个：两段拼出的序号、写出的行首）、R2-06（2 个）、R2-07、R2-08（2 个：链接与删除的里外读回、范围相同的标记）、R2-09、R2-10（5000 字的格读了 12,507,502 个字，上限 20,000）、R2-11（33 层与 1000 层的两个；31、32 层原来就对）、R2-12（5 个：4 种回车换行的标题比较、单行标题跨回车换行的标记）。通过的 93 个里有 R2-13 与 R2-14 的用例：R2-13 只改说法，界限上的行为原来就如此；R2-14 是用例缺口，接口原来就对，由合同变异体证明。修复以后先跑了导出与内容接口的全部用例（`r2-after/`）：116 个通过。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r2.py`，136 个；由 `s11mkr2.py` 从第 1 轮的脚本生成，生成后逐个核对过匹配的文字只出现一次、改动以后能编译）：
- 第 1 轮的 101 个：79 个照旧；22 个按重写的代码改了匹配的文字，去掉的规则不变。行首转义的三个改成针对 `_line_starts`：只看第一行；不转义；按片段转义，也就是 R2-05 以前的写法。
- 第 2 轮每条至少一个（R2-13 不改代码，没有），共 35 个。R2-14 的一个从合同里删掉 `format` 的 `markdown`。

判定同前：同样的用例全部跑完，以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。

**第一次检查**（`MUT=mutants-t006s11land-r2.py check.sh edbfc27d`，`reports/runtime/t006s11-land/check-edbfc27d/`，2026-12-20 19:34–20:01Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与内容安全用例 3156 个通过（`-W error`）。变异体 136 个中 135 个以断言失败杀死（129 个跑完导出的单元用例与 getContent 的 Markdown 用例共 83 个，7 个跑完 getContent 的 37 个用例）。存活的是 R2-14 的合同变异体，原因在变异体脚本：它从 `contracts/openapi.yaml` 删掉 `markdown`，而用例读的是由它生成的 `contracts/openapi.json`（`tests/conftest.py`；两份由 `scripts/gen_docs.py --check` 保持一致），改了一个用例不读的文件，没有测到什么。改正变异体，改在 JSON 上（`mutants-t006s11land-r2s.py`：第 2 轮的脚本只留这一个，判定不变），树没有改动，单独再跑。

**第二次检查**（`reports/runtime/t006s11-land/check-r2s.sh`，`check-r2s-edbfc27d/`，2026-12-20 20:51–20:52Z，树没有改动，只跑这一个变异体）：改正的变异体以断言失败杀死，跑完 83 个用例：getContent 的 Markdown 用例 4 个参数都在 R2-14 加的断言上失败，合同不再收这次请求带的 `format=markdown`（`['format'] == []`）。开始与结束时树干净，没有 OOM。其余 135 个在第一次检查里已经以断言失败杀死。

**审核没有核对的。** Codex 按只读限制没有跑用例；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r2-hashes.txt`）：

```
5ad2e618b0b0b96cf5f70b757059edc3b5088a802043d2bb443745cc79368549  check-edbfc27d/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-edbfc27d/format.out
b99e2a554b49784cbc251ac968925214bb8974b8da41f6a4b591f945eaaea54b  check-edbfc27d/format.result
6cec585c81bd94188b0f10ec50becfa172fec14c4503e7f28b1094cbbb005360  check-edbfc27d/head.txt
f532f9fe4480be5539372b3a7cdcf4b719e70657decb6aa97840f56dcc292b4a  check-edbfc27d/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-edbfc27d/mutants.out
46a221100bd6cf10b722ea5731f51b3b01aa47c50d99bea5e5ba8d5ed457e81e  check-edbfc27d/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-edbfc27d/mypy.out
a8b33b714d53188ac044d14a9d17ed88423a8e12c2e1f8b929f7b1bed78aab39  check-edbfc27d/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-edbfc27d/ruff.out
f21eacccf9152902ac9be6da0f791592ca6c5d8835053dba5c9660c77b370e7e  check-edbfc27d/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-edbfc27d/status-after.txt
5e5c36cb4ec6fdae96fe5b7ff82bec244d935fbf028d9b4049e68cb4de355d21  check-edbfc27d/tests.out
b8adface14a057197524b8694d9d845fec2447c97de62848aa4fb672996a7087  check-edbfc27d/tests.result
a95ccfcb10429b359ee5aa88235d079019f1c0b407d00d83147a135870ae0e5e  check-r2s-edbfc27d/exits.txt
ffb46bcd016add1069b32cad9529efe8863ba27411a0d516a530354a5b51cd05  check-r2s-edbfc27d/head.txt
6d9770d2ef2ac8e5bbc8d8645f34696d9804b5682e1a9053e1903271648b5a87  check-r2s-edbfc27d/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-r2s-edbfc27d/mutants.out
5fbf9033b227e40b0ed4654282ca9aa37df4afd143a980029e317512730e2a54  check-r2s-edbfc27d/mutants.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-r2s-edbfc27d/status-after.txt
f20baf8c7103ecbdbc9177b66fa6421842c15a097b42ae489b21a63ae603df12  r2-after/after.out
576e8df4a81182f0efca477b7e36ea8df33324a1e9f093e330773a2a45f718fe  r2-after/after.result
7da510744cd73856efa4fdf894b22e6cffbef0e96e4410b8ec5a6018fe57f76b  r2-after/exits.txt
e4850f033fb5e3f5c7f487919b554ea446ea25cac737ac4c1330f314d665d852  r2-repro/before.out
9df4e416f4ba6085dc9d33c727a861304fd927a2efe7af3cd6e37e8907977212  r2-repro/before.result
ced5f0a957179bbd0f4ebdf7603bcc0c5a5ab25759c4fabfd9cdfe8f7e242512  r2-repro/exits.txt
f2aece0f44c686edcb76a41c0dc035a120d04241cb0f3f53f576fb9cb49c911c  r2-repro/tree.txt
57796a90f1014dbd6d6915e605e998b6f36418c547f187e48fc6082c414e12a2  review-r2/codex-review-20261220T172413Z-r2.zgHTgb/codex.log
cbf53b798783bd28d4ce04e0a7aec789cb62cbf750aa922bd173fd72f7dedb01  review-r2/codex-review-20261220T172413Z-r2.zgHTgb/meta.txt
ff881070ae71d49be29b924fe7193b8b50f164da3b75e3eb5cdf7c4393af3f7f  review-r2/codex-review-20261220T172413Z-r2.zgHTgb/prompt.md
a8149c4d2016f98b241ba0c93583d22f72974e106af977303c8d7e3640e620ef  review-r2/codex-review-20261220T172413Z-r2.zgHTgb/review.json
09dec57f580a9b7c8186a0d2bbb373734f493226478d9961d0194c8843a79ab6  mutants-t006s11land-r2.py
777021917cf8212b5ce311b78014c3ee4b84a74cb84788c810fc2eb4cda858a9  mutants-t006s11land-r2s.py
5cf0940e37e9c20ad90144c77d5c099d1a49116a4bad66fb52305ea82142b620  r2-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r2-repro.log
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
ce51acea723c6c43de8b26b0eb9008180ff7d94b6fd92177ef244b2890917ff4  check-r2s.sh
f26f92426acaa70cd1a95e78675158f7925d580dc9921b86a90a7f7c9e00994f  review-r2.sh
05d19000ceaae5e1922973d57f62a3d9d98439478690d023b3d1fae73bc47eb9  review-r2.out
```


## 移植分支的审核：第 3 轮（2026-12-20）

`reports/runtime/t006s11-land/review-r3.sh 41f6f24c`，基线 `e8fb99f0`，关注点只列第 2 轮以后的修复提交（规则 8）。模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s11-land/review-r3/codex-review-20261220T205321Z-r3.SiSYV6/`。结论 changes_requested：3 高 6 中 1 低（高、中合计 9；前两轮 15、14），没有跟进项。

**审核脚本的一处错误。** 关注点写在 shell 的双引号里，其中“空的 `>` 行”的反引号被当成命令替换，Codex 收到的是“the empty  line before a table”（`prompt.md` 第 9 行；`review-r3.out` 里有 `command substitution` 的报错）。只少了这一个字符，所指的规则（引用后接表格时以空的 `>` 行结束）照样点得出来。以后的审核脚本，关注点里不再在双引号中写反引号。

十条都在本机用锁定的依赖（markdown-it-py 4.3.0）复核过（临时目录里的只读探针，输出不留档），都成立：

| 编号 | 级别 | 问题 | 复核 |
|---|---|---|---|
| R3-01 | 高 | 表头格是 `:---:` 的 GFM 表格紧接项的文字时，表头一行本身是合法的分隔行，带管道的项文字成了表头 | 成立：文字里有带管道的代码的项后接这样的表格，读回项没有文字，表格多出一行；段落里硬换行后的 `:-:` 也一样（另外发现） |
| R3-02 | 高 | 二级 setext 标题的最后一行有管道（`\|` 也算）时，与下面的 `---` 被读成表格，标题没了 | 成立：第二行有管道的二级 setext 标题读回成两段 |
| R3-03 | 高 | 代码里的删除、上下标、公式整个不写；HTML 表格里也是；范围相同的代码与公式丢了代码 | 成立：`cmd --old` 上的代码与 `--old` 上的删除写成 `` `cmd --old` `` |
| R3-04 | 中 | 以单独回车结尾的代码又补了一个换行 | 成立：`abc\r` 写成 `abc\r\n` 再接围栏，单独的、项里、引用里都是 |
| R3-05 | 中 | 只写识别文字的图片 `_writes` 判为不写，表格后的文字成了表格的一行 | 成立 |
| R3-06 | 中 | 没有文字的项开头的 setext 标题、标题后不从 1 起的有序列表也让列表变松散 | 成立：两例读回的块都不同 |
| R3-07 | 中 | 标记的边界落在回车换行中间时写成两个换行 | 成立：段落、GFM 与 HTML 表格的格里都是 |
| R3-08 | 中 | 判断 GFM 表格的用例只数交给 `NEWLINE` 的字符，逐段切片重读的写法看不出来 | 成立：加回逐段切片或逐段查找的变异体，原来的用例照样通过 |
| R3-09 | 中 | ADR 的读回界限漏了转义增加的记号；“两列以上、有表体的照样读成表格”与排版表格的 1000 字上限矛盾 | 成立：十段各 49,999 个 `a!`，原文读得出，导出的以 `AST_LIMIT_EXCEEDED` 拒绝；1,001 字的格原文就不读成表格 |
| R3-10 | 低 | 第 2 轮记录两处事实错误 | 成立，见下面的更正 |

**更正第 2 轮记录。**
- 第 2 轮表格 R2-11 的复核栏“32 个、33 个同范围的上标都写 33 层”不对。在 `7692d248` 的导出上实测：31、32、33 个同范围的上标分别写 31、32、33 层，32 层原来就对，只有 33 个时多写一层（与同一轮复现里“31、32 层原来就对”一致）。
- 第 2 轮“第一次检查”里说 `contracts/openapi.json` “由它生成”、“两份由 `scripts/gen_docs.py --check` 保持一致”，不对。`scripts/gen_docs.py` 只读 JSON 生成文档；比较 YAML 与 JSON 两份合同的是 `validation/test_contracts.py` 的 `test_openapi_is_valid_and_yaml_identical`。
第 2 轮的文字保持原样，以这里为准。

**修复的提交**：`8a48f040`（ADR-072 原地补第 3 轮：第 3、4、5、6 条，代价，验收；docs/29 第五十四批“审核第 3 轮补”与读回保证的条件；MANIFEST），`e6074081`（`backend/app/content/export.py`、`tests/unit/test_content_export.py`）：
- R3-01：行首的 `:` 也转义（`LINE_START`）。
- R3-02：setext 标题文字里的管道写成 `&#124;`；二级标题的最后一行仍被表格规则分成一格（代码或地址里的 `\|`）时，照别的标题写成一行。判断照 markdown-it 的 `escapedSplit`。
- R3-03：代码在任何别的标记的边界断开（`_cut`），各段写在所在范围的标记里；公式范围里不写代码，只写文字的公式照写其中的代码；HTML 表格同样。原来与别的标记交叉而不写的代码，现在断开以后写出。
- R3-04：以 `\r` 结尾的代码也算以换行结尾。
- R3-05：图片的 `_writes` 算上它的文字。
- R3-06：`_starts_tight` 按前一块判断要不要打断段落：项的文字后、引用、列表、表格后算紧接文字；没有文字时的第一块、标题、围栏、分隔线后不算。
- R3-07：标记的边界落在回车与换行之间时移到回车前（`_whole`），段落、GFM 格与 HTML 格都是。
- R3-08：`_flat` 不再对格的文字调 `str()`（本来就是字符串），用例用一个数读取的字符串子类直接核对 `_flat`。
- R3-09：ADR 与 docs/29 写明往返只在导出以后仍在读取器与抽取器的界限以内成立，并补上记号与排版表格的界限。

**新用例与改写的用例**（`tests/unit/test_content_export.py`）：
- `test_a_line_that_would_be_a_table_s_delimiter_row_is_escaped_at_its_start`（3 个，R3-01）；
- `test_a_level_2_setext_heading_writes_its_pipes_as_references`（R3-02：顶层、项、引用里读回；一级、二级；代码与地址里的管道写成一行，分成两格的照写 setext）；
- `test_code_is_cut_where_any_other_mark_begins_or_ends_in_it`（R3-03：删除、上标、只写文字的链接、公式两种顺序、只写文字的公式、读回留着删除、HTML 表格）；
- `test_code_that_ends_with_a_carriage_return_ends_its_last_line_with_it`（3 个：`abc\r`、`abc\r\n`（对照）、`abc\r\r`，每个都核对单独、项里、引用里；R3-04）；
- `test_an_image_written_as_its_text_alone_counts_in_an_item`（R3-05：在项的文字、GFM 表格、HTML 表格后）；
- `test_a_block_after_no_text_a_heading_a_fence_or_a_divider_keeps_an_item_tight`（5 个）、`test_a_block_after_a_quote_a_list_or_a_table_is_after_text`（3 个）、`test_a_list_with_an_empty_first_item_after_a_heading_keeps_an_item_tight`（R3-06）；
- `test_a_crlf_a_mark_ends_or_begins_within_is_one_line_break`（R3-07）；
- `test_checking_a_table_for_gfm_reads_each_cell_once_whatever_its_code_ranges` 加上从格的文字里读出的字符数（R3-08）；
- `test_read_back_is_within_the_reader_s_and_the_extractor_s_bounds`（R3-09）；
- `test_marks_are_written_as_they_nest_and_one_that_crosses_another_is_left_out` 里与删除交叉的那个标记由代码改成下标：代码现在在交叉处断开（R3-03），交叉不写的规则改由下标核对，预期的输出不变。

**复现**（`reports/runtime/t006s11-land/r3-repro.sh e6074081`，输出在 `r3-repro/`）：用例照修复的提交，导出模块换回本轮修复以前的（`8a48f040` 的 `export.py`；本轮没改 `content.py`），跑导出的单元用例与内容接口的用例：15 个失败，都是断言失败，121 个通过；跑完换回，树干净。失败的是 R3-01 的 3 个、R3-02、R3-03、R3-04 的 2 个（`abc\r`、`abc\r\r`）、R3-05、R3-06 的 6 个（紧接的 5 个、第一项为空的列表）、R3-07。修复以前也通过的：R3-04 的 `abc\r\n`（对照）；“引用、列表、表格后的块算紧接文字”3 个（R3-06 的对照）；R3-08、R3-09 的用例（缺口在用例与 ADR，修的也是它们）；改写的交叉标记用例（预期不变）。修复以后同样的用例（`r3-after/`）：136 个通过。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r3.py`，154 个，由临时目录里的脚本按第 2 轮的生成）：第 2 轮的 136 个（R2-14 用改在 JSON 上的那个），14 个按本轮的写法改了匹配的文字（去掉的规则不变），加本轮 18 个：行首不转义 `:`（R3-01）；setext 标题的管道照写 `\|`、最后一行会成表头时仍写 setext、几格都算表头（R3-02）；代码只在链接处断开、不断开（R3-03）；单独的回车不算换行（R3-04）；图片的文字不算（R3-05）；任何块都算紧接文字，引用、列表、表格后各自不算，第一项为空的列表在哪里都要能打断段落（R3-06）；回车换行仍切成两段、段落或 HTML 格不移边界（R3-07）；逐段切片重读、逐段查找换行（R3-08）。判定同前。提交以前在本机只用导出的单元用例试过本轮新增与改写的 32 个，都让用例失败（不作为记录，判定以下面的检查为准）。

**检查**（`MUT=mutants-t006s11land-r3.py check.sh e6074081`，串行队列 `reports/runtime/queue-s9/11-sb-s11-r3.sh`，输出在 `reports/runtime/t006s11-land/check-e6074081/`，2026-12-20 23:31Z–2026-12-21 00:06Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与安全用例 3176 个通过（`-W error`）。变异体 154 个中 153 个以断言失败杀死，每个都跑完未变异时的用例数（导出的 103 个，或内容接口的 37 个）。一个存活：“`|` 不转义”（从 `ESCAPED` 去掉 `|`）。它与产品等价：本轮 R3-02 以后，`_plain` 先把 `|` 写成 `bar`（默认 `\|`，setext 标题里 `&#124;`），不再拿 `|` 去查 `ESCAPED`（`bar if c == "|" else "\\" + c if c in ESCAPED else c`），而 `ESCAPED` 只在这一处用，去掉 `|` 什么输出都不变；第 2 轮杀死它的读回用例，本轮由 `bar` 的写法保证，`bar` 有本轮自己的变异体（setext 标题的管道照写 `\|`），已以断言失败杀死。`ESCAPED` 里的 `|` 留着，是模块说明里“会开始行内语法的字符”的清单；不为它改代码、不重跑。

**审核没有核对的。** Codex 按只读限制没有跑用例与接口；它的环境是 Python 3.14、markdown-it-py 3.0.0，没有 bs4 与 Pydantic；`reports/runtime` 在它的读取范围之外。上面的复核与检查在本机用锁定的依赖跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r3-hashes.txt`）：

```
c77d7506a5b30dff9828e89cea7d923d4906200b832d342d718e991e81bb388f  check-e6074081/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-e6074081/format.out
08568e0630744eb368d9d3a43b2701f4239b0808917c9b43286183923855d077  check-e6074081/format.result
702f788c9cfdae2bb602a41358cabb3fd864e6955e6f49daaa876702714da8cb  check-e6074081/head.txt
e90984457d87e8dc7ed805f9b07b28cfceb0098c743a62bba7133a56b3b6b2e9  check-e6074081/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e6074081/mutants.out
789120d82979c812a117344f53deb2e2eb8fa98b967e9ab5bbbfba1047fa79d5  check-e6074081/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-e6074081/mypy.out
99b7b3c6ddd6f20d754d0134b153b347f0503c9f86b65db402619dd2fbe85689  check-e6074081/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-e6074081/ruff.out
91bbb9e0294d147918ab11ef6820fe520151a120980c075d85bebba6e46822f0  check-e6074081/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e6074081/status-after.txt
d4357b4e8e1c27de6a060ad566488de0a6e3f56137ddf50820e8558539a08c5f  check-e6074081/tests.out
dfede6ca1002cef0d8ae010c2ed86600d40523c24754086838f14ab982bf7d03  check-e6074081/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-e6074081.log
721bb90bfb1896508258d7630c2ad32146c974cd6651090c639505299c1d7361  r3-after/after.out
7c356ca880199aae75625cb79c885ca0d1c90f09e446ea36804a26c6de17369a  r3-after/after.result
490d1246851a417b4916119e6ad2553a0541fcbf4093d053602a1f966715d56d  r3-after/exits.txt
464981060c23c6016e2697e169a4624e91967571d0998707b3c2f6dbef2ea8a9  r3-repro/before.out
9aa0104a828ed3380758ba94d8b230ece9c2343fea7e5aecb85013320e7a10bb  r3-repro/before.result
756d2374632c79f57280d145e83781c45fb53c3c22316c496e0ccc4e34cccd59  r3-repro/exits.txt
b90b5d04ebf5928c6a0fbba60fe496206c6cc26224f54ab636f5d7b8e9b9b495  r3-repro/tree.txt
d2d56c83d125e03982bd980aebc2a57b946640d850e54aaca38a2a6ed08bb8ef  review-r3/codex-review-20261220T205321Z-r3.SiSYV6/codex.log
4f3057a4a1e5cb36f4859c1be31053d5835e7d520eb1e6414a81bee1177a5b2e  review-r3/codex-review-20261220T205321Z-r3.SiSYV6/meta.txt
de080ce27fc3b89cdd53e32ad40b0a49cef3a8e0fe96b624cfc51fe61eb2af4a  review-r3/codex-review-20261220T205321Z-r3.SiSYV6/prompt.md
2abe6ee81efc41c93912f129cbddc5ba70229daebd226ac8d791a373bc63051b  review-r3/codex-review-20261220T205321Z-r3.SiSYV6/review.json
62be6b91b3f7a1f8f20911c307ae8d858697bf7938ce56fdb7ecd71d5666efce  mutants-t006s11land-r3.py
51cfc60cd6541af882d22d883d38fe26189db79e686d3b1e7cf55b63a4e11623  r3-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r3-repro.log
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
a7d23c896e28e06dbd49546f7b0e043d69b876d190e43e030b7c4782155ef9d9  review-r3.sh
835c019ea44def6c306a27125e8f17494a770fce069fbe03b80262cfe5287cca  review-r3.out
6946b54d13b4c80c95ecd6ebcd0884d59d5fb5ffc757f963e4d4aa010c37b948  queue-s9/11-sb-s11-r3.sh.done
edc5afc20a3faad39b38dc42d80e22b34d879823371c1eeac945af1f90bd1f73  queue-s9/11-sb-s11-r3.log
```


## 移植分支的审核：第 4 轮（2026-12-21）

`reports/runtime/t006s11-land/review-r4.sh ca88bff9`，基线 `e8fb99f0`，关注点只列第 3 轮以后的修复提交（规则 8），关注点的文字写在单引号里（第 3 轮的反引号问题不再有）。模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s11-land/review-r4/codex-review-20261221T000902Z-r4.f07Iqb/`。结论 changes_requested：0 高 9 中 0 低（高、中合计 9；前三轮 15、14、9），没有跟进项。按收敛检查不停：要第 2、3、4 轮依次不减（9 ≥ 9 ≥ 14 不成立）；第 5 轮高、中合计不少于 9 就停审、做收口复核。九条都成立：每条先在本机用锁定的依赖对照了受审的导出（`ca88bff9`）与修复以后的（`reports/runtime/t006s11-land/r4-verify/`：`probe.py` 的输出 `ca88bff9.out`、`dcef1cd7.out`，R4-09 的 `r409.out`），再写会失败的用例、再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R4-01 | 中 | 第 3 轮让代码在别的标记处断开，Markdown 里没写出东西的两段由 `_rendered` 合成一个，HTML 表格里却各写一个元素：`ab cd` 的代码与 `[1,4)` 的 ftp 链接（只写文字）写成 `<code>a</code><code>b c</code><code>d</code>`，有换行的拆成 `code`、`pre`、`code`。第 3 轮的回归 | HTML 表格也先出片段（`_html_span`、`_html_marked` 回列表），`_html_rendered` 把相接的代码合成一个元素，合起来有换行的写成一个 `pre` |
| R4-02 | 中 | 写成一行的标题先把回车换行换成空格，再移标记：`a\r\nb` 上 `[0,2)` 的删除终点落在空格后面，读不成删除线，写成 `### a b`；第 3 轮写成一行的二级标题也是 | `_one_line` 先照 `_whole` 把落在回车换行中间的边界移到回车前，再换成空格 |
| R4-03 | 中 | `_flat` 用标记原来的范围找换行，写的时候才由 `_whole` 移边界：格里 `a\r\nb` 上 `[0,2)` 的代码写出来只有 `a`，GFM 写得下，整张表却写成 HTML；`[1,2)` 移过以后是空的，也一样 | `_flat` 照写出来的范围判断（`_whole`） |
| R4-04 | 中 | `_starts_tight` 只看一、二级标题里有没有换行，没算第 3 轮写成一行的二级标题：它能打断段落，整个列表却写成松散的，读回时别的项的文字也成了段落。第 3 轮的回归 | `_setext` 回写好的 setext 标题或 None（`_heading` 与 `_starts_tight` 都用它），写成一行的标题能紧接文字 |
| R4-05 | 中 | 写得进 `$` 的公式直接回 `_Math`，范围相同、排在它后面的链接、删除、上下标成了它里面的标记，不写：`x` 上先公式、后链接写成 `$x$`，反过来才是 `[$x$](https://e.org)`；HTML 表格里一样 | 范围相同的标记里公式排在别的后面、代码前面（`_inner`），别的写在它外面；范围在公式里面、不是整个公式的标记不写（`$` 里只写 TeX），ADR-072 写明 |
| R4-06 | 中 | 只有一项、项里只有一个段落的松散列表没有空行可写，读回是紧凑列表，那个段落成了项的文字；ADR-072 只写了紧凑变松散的代价 | 写进 ADR-072 第 6 条的例外与代价：Markdown 只有在项里多写一个不显示的块（空行后的链接引用定义）才写得出这样的松散列表，导出不写；用例照这个例外核对 |
| R4-07 | 中 | ADR-072 说两列以上、格里不超过 1,000 字的表格读回是表格，可 GFM 格里的换行写成 `<br>`，应用的读取器把行内 HTML 读成文字：`a$$x$$b` 的格 `a\nx\nb` 读回是 `a<br>x<br>b`；996 个 `a` 加上它正好 1,000 字，读回 1,006 字，成了排版表格 | 写进第 6 条的例外与代价（格每个换行长 3 个字，可能过 1,000 字的界限）；`<br>` 是 docs/17 第 7 节的转义，不改；用例照这个例外核对 |
| R4-08 | 中 | `_cut` 为每段代码复制整个标记，`attrs.marks` 里的对象没有限制别的键：带 n 个键的代码标记被 n 个标记断开时复制约 n² 个键（本机 `probe.py`：n 从 128 到 256，断开以后共 33,920→133,376 个键；修复以后 1,152→2,304） | `_valid` 只取导出要读的键（`READ`：类型、地址、记法、TeX）与范围，之后断开、移动只复制这些 |
| R4-09 | 中 | 第 3 轮 R3-08 的计数器只数一部分字符串操作，最后只断言上限：先 `str()` 复制一份再逐段切片查找换行，5,000 段共查 25,005,000 个字符，计数是零，用例照样通过；`rfind` 也数不到 | 计数用的字符串 `str()` 回它自己，加数 `rfind`、`rindex`、`startswith`、`endswith`、`split`、`splitlines`、`lstrip`、`rstrip`，并断言至少数到检查本身读的一遍（`n <= read + seen <= 4n`） |

**修复的提交**：`c0074ad5`（ADR-072 第 3–6 条、代价与验收，docs/29 第五十四批“审核第 4 轮补”，MANIFEST），`dcef1cd7`（`backend/app/content/export.py` 与 `tests/unit/test_content_export.py`）。

**新用例与改写的用例**（`tests/unit/test_content_export.py`）：
- `test_code_cut_where_nothing_is_written_is_one_element_in_an_html_table`（R4-01：只写文字的 ftp 链接处断开的代码，单行与有换行的；写出的链接与删除照样分开）；
- `test_a_mark_s_edge_within_a_crlf_is_before_it_in_a_heading_on_one_line`（3 个，R4-02：三级标题的回车换行、换行的对照、写成一行的二级标题）；
- `test_code_whose_edge_is_within_a_crlf_fits_a_gfm_cell`（2 个，R4-03：到回车换行中间的代码、只有回车的代码；整个回车换行在代码里的仍是 HTML 表格）；
- `test_a_level_2_heading_written_on_one_line_keeps_an_item_tight`（R4-04：写成一行的紧凑、读回项的文字还在；写成 setext 的对照照旧松散）；
- `test_a_formula_is_written_within_the_marks_of_its_range`（6 个，R4-05：链接、删除、上标、删除加链接、代码加链接，两种先后，HTML 表格里的链接）与 `test_a_mark_within_a_formula_s_range_is_not_written`；
- `test_a_loose_list_of_one_item_with_one_block_reads_back_tight`（R4-06）、`test_a_line_break_in_a_gfm_cell_reads_back_as_text`（R4-07：读回的 `<br>`，1,000 字的格读回不是表格）：第 6 条的例外照写；
- `test_a_mark_s_other_keys_are_not_copied_where_it_is_cut`（R4-08：带 64 个别的键、被 64 个上标断开的代码标记写出来与没有这些键时相同，断开以后的 192 个标记（128 段代码、64 个上标）只有导出要读的键）；
- `test_checking_a_table_for_gfm_reads_each_cell_once_whatever_its_code_ranges` 的计数器（R4-09）。

**复现**（`reports/runtime/t006s11-land/r4-repro.sh dcef1cd7`，串行队列任务 `11-sf-s11-r4`：导出的单元用例与内容接口的用例照 `dcef1cd7`，`backend/app/content/export.py` 换回修复以前 `c0074ad5` 的，跑完复原，`r4-repro/`）：12 个失败、141 个通过，12 个都是断言失败（`before.out`）：R4-01 1 个；R4-02 2 个（三级标题的回车换行、写成一行的二级标题；换行的对照通过）；R4-03 2 个；R4-04 1 个；R4-05 5 个（先链接、后公式的那个是对照，修复以前就写对，通过）；R4-08 1 个（`assert False`：断开以后的标记带着别的键）。修复以前就通过的：`test_a_mark_within_a_formula_s_range_is_not_written`（修复以前公式也不写它里面的标记，用例守住修复以后的写法）、R4-06 与 R4-07 两个写下来的例外（没有改代码）、R4-09 的计数器（只改用例；它让变异体可判，见下面）。修复以后（`r4-after/`）：153 个都通过。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r4.py`，163 个）：第 3 轮的 154 个去掉“`|` 不转义”（第 3 轮记录里说明的等价变异体），17 个按本轮的写法改了匹配的文字（去掉的规则不变），加本轮 10 个：HTML 表格里相接的代码不合、每段在原处写（R4-01）；写成一行的标题不移边界（R4-02）；格里代码照原来的范围判断（R4-03）；一、二级有换行的标题一律不能紧接文字（R4-04）；公式照原来的先后、公式在最外面（R4-05）；标记的键全留（R4-08）；格的文字复制一份再逐段读、从后往前找（R4-09）。R4-06、R4-07 是写下来的例外，没有可去掉的规则。判定同前。提交以前在本机只用导出的单元用例试过本轮新增与改了匹配文字的，都以断言失败（不作为记录，判定以下面的检查为准）；R4-09 的两个变异体用第 3 轮的计数器核对过，计数都是零（`r4-verify/r409.out`）。

**检查**（`MUT=mutants-t006s11land-r4.py check.sh dcef1cd7`，串行队列 `reports/runtime/queue-s9/11-sf-s11-r4.sh`，输出在 `reports/runtime/t006s11-land/check-dcef1cd7/`，2026-12-21 08:57Z–09:33Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与安全用例 3193 个通过（`-W error`）。变异体 163 个都以断言失败杀死，每个都跑完未变异时的用例数（导出的单元用例加内容接口的那一个共 120 个，或内容接口的 37 个）。

**审核没有核对的。** Codex 按只读限制没有跑用例与接口；它的环境是 Python 3.14、markdown-it-py 3.0.0，没有 bs4 与 Pydantic；`reports/runtime` 在它的读取范围之外。上面的复核与检查在本机用锁定的依赖跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r4-hashes.txt`）：

```
f9a162313676ad872db764b76849c8a9b5b834b97ae29a17e82ef777f1b1be6e  check-dcef1cd7/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-dcef1cd7/format.out
50132452c4442555c0b83f95d6502a8b4b9c7a7bef469b8063280990cf6cd532  check-dcef1cd7/format.result
f9675e8a46d8a24ae4107e79032eacffeb13d3621646d00d5ee40294e0b2cd57  check-dcef1cd7/head.txt
9fcdbe462cca2f413709e794597a931b4e63f6781aad2523b33b5da64fed3981  check-dcef1cd7/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-dcef1cd7/mutants.out
5f5d562957a77c9add1b78fdda98643e92bb0b28e93a4403137605fe91b580fd  check-dcef1cd7/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-dcef1cd7/mypy.out
2b32f9cd7e13c121d2a696f150659054e914eaa13309e357ca27288195158d99  check-dcef1cd7/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-dcef1cd7/ruff.out
32d44bba7f3cb51e054455689a3570c6e1634f157fc8d7febee0e5a88a5c786b  check-dcef1cd7/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-dcef1cd7/status-after.txt
8577d96a9235354b163560c7ef0218cd0c6e086c261943d3208b185c323a9f1e  check-dcef1cd7/tests.out
db3eddcd820298282fcc5657bc18ba07a932ad031880f5c017374040d38d14bc  check-dcef1cd7/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-dcef1cd7.log
8191a6f78ce6bfcb6af20dfb259893dd52ba36d56f56d61705b40bfabbf022d2  r4-after/after.out
94abf8cb88df4d693ee971a19c015df6ea3b79077b29cf248a2d315f91b30777  r4-after/after.result
fc74b69e2f37f270d6c484c8c3977cf71b0b4bc401255bc442ee673fa0cb258f  r4-after/exits.txt
22cc5f61a110f553e9e04da98b989b4d2bd64bd101039d22dc3a3e70dcabd13b  r4-repro/before.out
07df296270057d9f4b32e0722f752159eb5164944c9a449a9fa4c121ea9d256b  r4-repro/before.result
ae1f7d8047a02f1332ae92ad104a0a75e2e91a6967a6aeac54c4fdc15fa63864  r4-repro/exits.txt
e0d88c4021e5be23d7c9ceb1429b9e3b12055b4b13d62eebf48387558c25855b  r4-repro/tree.txt
cddea2abdd4cf56bbefed183a6f5ad9fd4a39c9b397563d5f649fd5ea1892589  review-r4/codex-review-20261221T000902Z-r4.f07Iqb/codex.log
15e999087b14fd0de0cc24bfce239c5dfa1ddc669b3deaef1c72c622c31414dc  review-r4/codex-review-20261221T000902Z-r4.f07Iqb/meta.txt
90d85d05f8148c6c79c449625f64f950753e04d2f7a7049d4b8f611c397f539e  review-r4/codex-review-20261221T000902Z-r4.f07Iqb/prompt.md
65db5d1bd276bf933ab468a57a4a67520879e9f2d282692953aea8d016d1d2c5  review-r4/codex-review-20261221T000902Z-r4.f07Iqb/review.json
b4592a96683d1918351b6d38a7f83dcd2815f815bb4d3c53def7d43ea5f62e1c  r4-verify/probe.py
f6d8eacc5cc972753dca03b58b142d32a07acaf4c1f9d52e7364cacef209bb29  r4-verify/expect.py
31f2a20fe34264fcac1d4b0db8a17595f56f7edac84e3e64c1f34dd90d682ab2  r4-verify/ca88bff9.out
9283d89bba55f50d5e7ffd4bba3178bb244f4a899cbc3a9e2ff5e14516403b9b  r4-verify/dcef1cd7.out
b0cd5753f24a95cc4696588bb70bb366bce2c8de423fc9a3a20f566a47b7c8a3  r4-verify/r409.py
2e80e22306d37b8d05c92d1056da92368cf0c3a48238c0942dc806f862d8bae3  r4-verify/r409.out
78894151314efea9fa66fb343b3ae75be7c86586e3cc6a0829dc4815caf78e61  mutants-t006s11land-r4.py
b7c9d162a398a10db37c6301f296547ff815ff5790fdb98793844d796470573a  r4-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r4-repro.log
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
3b79342f6565c45ac88500cc99f399a323a8e530e214688372f9d25c989584c0  review-r4.sh
a432ae5797f787c0c9dc5ee3f8dbcdb07744ead8b6717cdcb209ee58d07e8e71  review-r4.out
1434dc0ce9c396cedd7cb7d4946e72e382d30057e4cc95a748393de5f4e77a7c  queue-s9/11-sf-s11-r4.sh.done
89ca061ed94d6c7c4d2d7f61976e31e6043199230b00ad2c797c0baf40669d2d  queue-s9/11-sf-s11-r4.log
```

## 移植分支的审核：第 5 轮（2026-12-21）

`reports/runtime/t006s11-land/review-r5.sh 7ae1ffd8`，基线 `e8fb99f0`，关注点只列第 4 轮以后的修复提交（规则 8）。模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s11-land/review-r5/codex-review-20261221T093452Z-r5.nrJkOT/`。结论 changes_requested：1 高 4 中 1 低（高、中合计 5；前四轮 15、14、9、9），没有跟进项。按收敛检查不停：要第 3、4、5 轮依次不减（5 ≥ 9 ≥ 9 不成立）；第 6 轮高、中合计不少于 5 就停审、做收口复核。六条都成立：R5-01 到 R5-03 与 R5-05 先在本机用锁定的依赖对照了受审的导出（`7ae1ffd8`）与修复以后的（`reports/runtime/t006s11-land/r5-verify/`：`probe.py` 的输出 `7ae1ffd8.out`、`b404f61d.out`），R5-04 到 R5-06 用变异体对照了第 5 轮以前与以后的用例（`contrast.out`、`r504.out`），再写会失败的用例、再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R5-01 | 高 | `_dollars` 只在 TeX 里找 `](`，没算外面链接自己的 `](`：`n![a,b)` 上范围相同的公式与链接，两种先后都写成 `[$n![a,b)$](https://example.org/lemma)`，不认 `$` 的 CommonMark 读成 `<img src="https://example.org/lemma" …>`，打开文档就加载 | `_dollars` 加 `linked`：写出的链接里（不论隔着几层别的标记）TeX 有 `[` 或 `]` 时只写文字；ADR-072 第 4 条写明 |
| R5-02 | 中 | `_flat` 看格里所有的代码标记，没算 `_cut` 淘汰的重叠代码、写成 `$…$` 的公式里的代码与超过 32 层的代码：`ab\nc` 上 `[0,2)`、`[1,4)` 两段，后一段不写，整张表却写成 HTML | `_flat` 与行内共用 `_pieces`，看写出来的代码片段（`_Code` 带着范围，判断时不读代码的文字，写的时候才读）；压在格子首尾空白上的代码由 `_valid(edges=True)` 记下，照第 1 轮的规则写成 HTML |
| R5-03 | 中 | GFM 格里单独的行间公式 `$$a  b$$`（抽取照原样存 `a  b`，ADR-057）写成 `$a  b$`，读回按行内公式折成 `a b`，标记终点从 4 变成 3 | GFM 格里，范围里的文字就是照原样的 TeX、TeX 里有会被折叠的空白的公式写成 `$$…$$`，读回不变；别的照旧写成 `$…$`；与别的文字在一起时读回另起一行，写进第 6 条的例外与代价 |
| R5-04 | 中 | 计数器的 `Read.__getitem__` 回普通字符串，复制以后的读取数不到；另用正则逐段查找也数不到；下限证明不了数到检查本身读的一遍 | 切片、拼接与复制的方法回的副本照样计数；导出模块里的每个正则、经 `re` 编译或使用的正则都数给它的字符；断言整格文字只走一遍（`walks.count(n) == 1`）；ADR 与第 4 轮记录的说法在 ADR-072 验收里更正 |
| R5-05 | 中 | R4-07 的 1,000 字用例只断言读回里没有表格，整张表丢了也通过 | 断言导出的整行，与读回的每个段落（996 个 `a`、两个 `<br>`、公式、其余三格，按顺序） |
| R5-06 | 低 | ADR 说同范围标记在 HTML 表格里各种先后都核对了，用例只放前两个标记、只断言公式与链接 | 各组标记全部放进 HTML 表格逐个断言；公式里面的链接在 HTML 表格里也断言 |

**修复的提交**：`c300e6ad`（ADR-072 第 4、5、6 条、代价与验收，docs/29 第五十四批“审核第 5 轮补”，MANIFEST），`b404f61d`（`backend/app/content/export.py` 与 `tests/unit/test_content_export.py`）。

**新用例与改写的用例**（`tests/unit/test_content_export.py`）：
- `test_a_formula_with_a_bracket_in_a_link_written_is_its_text`（2 个，R5-01：两种先后；不认 `$` 的 CommonMark 读不出图片；隔着删除的 `a]b`、`a[b`；链接外与只写文字的链接里照样是 `$…$`）；
- `test_code_not_written_takes_no_table_to_html`（4 个，R5-02：重叠的、在格子边上重叠的、在公式里的、超过 32 层的代码不让表格写成 HTML；同样的代码写出来的对照照样是 HTML）；
- `test_a_formula_in_a_gfm_cell_whose_text_is_its_tex_as_written_is_display_math`（4 个，R5-03：两个空白、制表符的行间公式读回不变；折叠过的、没有这种空白的写成 `$…$`；段落里的写成 `$…$`）；
- `test_checking_a_table_for_gfm_reads_each_cell_once_whatever_its_code_ranges` 的计数器（R5-04）；
- `test_a_line_break_in_a_gfm_cell_reads_back_as_text` 的 1,000 字用例（R5-05）；
- `test_a_formula_is_written_within_the_marks_of_its_range` 与 `test_a_mark_within_a_formula_s_range_is_not_written` 的 HTML 表格断言（R5-06）。

**复现**（`reports/runtime/t006s11-land/r5-repro.sh b404f61d`，串行队列任务 `11-sk-s11-r5`：导出的单元用例与内容接口的用例照 `b404f61d`，`backend/app/content/export.py` 换回修复以前 `c300e6ad` 的（本轮没改 `content.py`），跑完复原，`r5-repro/`）：8 个失败、155 个通过，8 个都是断言失败（`before.out`）：R5-01 2 个（两种先后）；R5-02 4 个（重叠的、在格子边上重叠的、在公式里的、超过 32 层的代码）；R5-03 2 个（两个空白、制表符的行间公式；折叠过的、没有这种空白的、段落里的是对照，通过）。修复以前就通过的：R5-04 到 R5-06 的用例（缺口在用例与 ADR，修的也是它们；由上面的对照与本轮的变异体证明）。修复以后（`r5-after/`）：163 个都通过。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r5.py`，182 个）：第 4 轮的 163 个，18 个按本轮的写法改了匹配的文字（去掉的规则不变），加本轮 19 个：链接里的方括号照写、只拒 `[`、只拒 `]`、公式不知道在链接里、链接里别的标记不传下去（R5-01）；格里的代码全算、重叠的也算（R5-02）；从不写 `$$`、格外也写、照文字折不折、照 TeX 折不折、只有空格算折叠、`$$` 写成 `$`（R5-03）；逐段扫描复制的文字、每段用自己的正则查找（R5-04，不改结果，只加读取）；含换行的长格截到 999 字、整张表不写（R5-05）；HTML 表格里有公式时只写前两个标记、里面有标记的公式写成文字（R5-06）。判定同前。提交以前在本机只用导出的单元用例试过本轮新增的，都以断言失败（不作为记录，判定以下面的检查为准）。R5-04 到 R5-06 的 6 个用第 5 轮以前的用例对照（`r5-verify/contrast.sh`，`contrast.out`）：每段用自己的正则查找、长格的两个、HTML 表格的两个都通过；逐段扫描复制的文字只因复制本身多数了一份而失败（`20001 <= 20000` 不成立，逐段读的 12,502,500 个字符一个没数到，`r504.out`）。用本轮的用例 6 个都以断言失败（计数器的两个在 `walks.count(n) == 1` 上：4、5001）。

**检查**（`MUT=mutants-t006s11land-r5.py check.sh b404f61d`，串行队列 `reports/runtime/queue-s9/11-sk-s11-r5.sh`，输出在 `reports/runtime/t006s11-land/check-b404f61d/`，2026-12-21 12:02Z–12:41Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与安全用例 3203 个通过（`-W error`）。变异体 182 个都以断言失败杀死，每个都跑完未变异时的用例数（导出的单元用例 126 个加内容接口的 Markdown 用例 4 个，共 130 个；或内容接口的 37 个）。

**审核没有核对的。** Codex 按只读限制没有跑用例与接口；它的环境是 Python 3.14、markdown-it-py 3.0.0，没有 bs4 与 Pydantic；`reports/runtime` 在它的读取范围之外。上面的复核与检查在本机用锁定的依赖跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r5-hashes.txt`）：

```
a73c6f8fffdcef2a9c5842c4d516be382fc5a39278430bd99898b601c8c9f6a6  review-r5/codex-review-20261221T093452Z-r5.nrJkOT/codex.log
e13267f276a9096da251d4b2753203596df30917cb499ece82178c6db30dde14  review-r5/codex-review-20261221T093452Z-r5.nrJkOT/meta.txt
12506bb529f9a3296577eaf1f44600a27032e97ce4981cb94e9b63fe59fbc569  review-r5/codex-review-20261221T093452Z-r5.nrJkOT/prompt.md
566c2576be5128471dbee4757b67ef309c9c1112ded4948fd4ad6b79e11bb6f7  review-r5/codex-review-20261221T093452Z-r5.nrJkOT/review.json
48eb977fa52ddc8c979d71be9ca56cc3c0a02486a54f0d4264d4e676e39fbfb9  review-r5.sh
dad696dc9bde08cf966ede7f070fa7f5b96a63bac460742f04ca188676a2538e  review-r5.out
fe8ffed68a1db0fb74c2baab9e2c6e8a883633e43ef7aa3a82d713ea05ec64b7  r5-verify/probe.py
81a5d1e5bfb7ea921fbd47bebc7967c2c7fc726edbdd82cc0d50d092ccf0769c  r5-verify/7ae1ffd8.out
edf99c8f18e31b71040e99d96fdc35170857f7ad364e11558010df99ebfeb354  r5-verify/b404f61d.out
b596088784b864f3be95374dff460953d8d21824dd0ae7dcabfd8474293aeaf8  r5-verify/contrast.sh
1678509219c290d695a2f8547a29cffaebd623cab1e96c62c48b37dc3a39c90a  r5-verify/contrast.out
88489ad97ce74fef167b37226409bff80d7db00e35777dd72724306b45bd6648  r5-verify/premut.py
a67c01951c21422d6c6909878a00ef8a66f54a1757aef0b91ccff086cbaa34da  r5-verify/r504.py
38628fca118e2222a0ecd2340e59f4d880e187ae3bdbdb9b7da0709f612dddc4  r5-verify/r504.out
668f0462df26930778780efa38eed193e12774af5c9b0f12d94588b3c1f8bd86  r5-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r5-repro.log
471b07edca515c999ee7f5e43e227b764190b5fe6b03130c1e4c10b90a0049dd  r5-repro/before.out
200d83d76064aea0ab42a5eba60e495dc5a53b5ba4acae188b95a94a1597f8f1  r5-repro/before.result
c7a15e07758d12ca45718a8843c4a3e81a326dd3c5c8881aab4c47454c1ae46d  r5-repro/exits.txt
01897efe9613b71e51cd7252c12d979d3fed59b5c5e842394cb94c77d7fdfdea  r5-repro/tree.txt
7706a60b604ed8e21d04dbb4adc8bc309e27f85cc631c39536c0e045ef619266  r5-after/after.out
6ceb41bd9ff4de045be2066fd6c011b9f8fe78d5b02b9a8aa76ecf887f6c7fd3  r5-after/after.result
5acb194f66ba178676f86fde7f222ca7363ebad4620e4aaa94dc0a0d05ea8ec0  r5-after/exits.txt
d728d579f446a7cb289ca394c29f4864c7c096a0e15a6d86a5a4baa9bf1fedf0  mutants-t006s11land-r5.py
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b404f61d.log
b224eee1e15af1b977675e4cea83c368ba795fbd4a9060528df3caf922e51ea7  check-b404f61d/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-b404f61d/format.out
0c729e6d218319f5b6bf5d8159c531aa1c322f1b6014672a449625d1b36a3863  check-b404f61d/format.result
4a83d28f4ba9b0b86d0e1e336b93b9ffe74bec310fffa55c82194dac3c974f6f  check-b404f61d/head.txt
1744ccc346fbe544653668cf304265951b02aadba95bf9757db301ba584e59a5  check-b404f61d/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b404f61d/mutants.out
0e65259ea9236dd3b0b43818436c3e7f623dc883821f22e229cb6aec49feb9e6  check-b404f61d/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-b404f61d/mypy.out
fffcbf2b0a59782d19888dcf9ff29bdc38dd18e9b873264e68797182aca6fad4  check-b404f61d/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-b404f61d/ruff.out
66a2af3097570e0fb4a41292f30b44a83e8a00031eddeeb35e137d9fb9e0cf48  check-b404f61d/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b404f61d/status-after.txt
7e978e0fcbfff2ddaf91c6a4256dcd75f19012b8dc4e10d336b633f7ae5d048a  check-b404f61d/tests.out
b09ce7aa2eec85b1b67bf4ca530a45739adf26d6dc40c7c86b7d5120874a8d86  check-b404f61d/tests.result
750487323ed50137cea66f95dd6f662ad878bcbe8cf5b31938ad1ac9fa7f63ff  ../queue-s9/11-sk-s11-r5.sh.done
5339db21f30c7822a248caf8957c77c65ebcabd80f83187c63105fa54da9e670  ../queue-s9/11-sk-s11-r5.log
```

## 移植分支的审核：第 6 轮（2026-12-21）

`reports/runtime/t006s11-land/review-r6.sh a5560a21`，基线 `e8fb99f0`，关注点只列第 5 轮以后的修复提交（规则 8）。模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t006s11-land/review-r6/codex-review-20261221T124327Z-r6.CS14SH/`。

结论 changes_requested：0 高 4 中 0 低，高、中合计 4（前五轮依次 15、14、9、9、5），没有跟进项。按收敛检查不停：要第 4、5、6 轮依次不减，4 ≥ 5 ≥ 9 不成立。第 7 轮也不会因收敛检查停（第 6 轮少于第 5 轮）；第 8 轮是上限。

四条都成立：
- R6-01、R6-02 先在本机用锁定的依赖对照了第 5 轮修复以前的导出（`c300e6ad`）与受审的导出（`a5560a21`）。探针是 `reports/runtime/t006s11-land/r6-verify/probe.py`，输出在 `c300e6ad.out`、`a5560a21.out`。
  - R6-01 的第一例是第 5 轮带来的回归：`x\r\n` 上 `[0,2)` 的代码，修复以前写成 GFM，受审的写成 HTML。
  - 第二例（公式盖住代码压着的空白）两边都写成 HTML，是第 5 轮规则没有做全。
  - R6-02 两边都把 `$$2  x$$` 写成文字，读回折成 `2 x`；`$$a  b\$$` 读回折成 `a b\`；包着它的链接终点从 4 变成 3。
- R6-03、R6-04 是计数器的缺口，用变异体对照了第 6 轮以前与以后的用例（见下面的“对照”）。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R6-01 | 中 | `_valid` 在 `_whole` 把起止移出回车换行以前就记下代码压没压着格子首尾的空白（`edge`），`_cut` 又把它抄给断开以后的每一段：`x\r\n` 上 `[0,2)` 的代码只写 `x`，整张表却写成 HTML；`ab ` 上 `[0,3)` 的代码与 `[1,3)` 的公式，公式盖住了末尾的空白，前面写出来的 `a` 仍算压着 | 新增 `_held`：先照第 3 条移起止，再看压没压着首尾的空白，分开记前面（`before`）与后面（`after`）；`_cut` 断开代码时只让最前一段带 `before`、最后一段带 `after`。格子首尾的空白里不会有回车换行的起止，先截到首尾再移与先移再截得到同样的范围，写在 `_held` 的说明里 |
| R6-02 | 中 | `_span` 先过 `$` 的规则才决定用不用 `$$`：GFM 格里照原样的 `$$2  x$$`（数字开头）、`$$a  b\$$`（末尾奇数个反斜杠）只写文字，读回折了空白；包着它的链接终点变了 | `_dollars` 加 `display`：`$` 与 `$$` 共有的限制照旧，数字开头、末尾奇数个反斜杠只限 `$`（应用读 `$$` 到下一个 `$$`）。GFM 格里文字就是照原样的 TeX、`$` 会折它的空白或写不成它的公式，写成 `$$…$$`；文字折叠过的、格外的照旧只写文字。ADR-072 第 4 条写明 |
| R6-03 | 中 | 计数器第一步把 `NEWLINE` 换成只数位置参数的包装，第二步按 `re.Pattern` 换计数器时跳过了它：按关键字逐段查找数不到，用它走一遍整格又数成零遍 | `NEWLINE` 一开始就换成与别的正则相同的计数器（位置参数与关键字参数里的文字都数，整格给它算走一遍） |
| R6-04 | 中 | 复制的方法回列表、元组时（`split`、`splitlines`、`partition` 等），里面的字符串是普通字符串，在它们上面逐段查找数不到 | 方法回的列表、元组里的字符串也换成计数的；回的字节（`encode`）不计，写进 ADR 的验收。计数器自己加对照：按关键字逐段查找、在 `splitlines` 与 `partition` 分出的副本里逐段查找，都要超过上限；用 `NEWLINE.finditer` 走一遍整格，只算一遍。第 5 轮记录与 ADR 验收里“副本照样计数”“正则都数到”的说法，在 ADR-072 验收里更正 |

**修复的提交**：
- `29f68bb0`：ADR-072 第 4、5 条与验收（原地修改），docs/29 第五十四批“审核第 6 轮补”，MANIFEST。
- `36bda189`：`backend/app/content/export.py` 与 `tests/unit/test_content_export.py`。

**新用例与改写的用例**（`tests/unit/test_content_export.py`）：
- `test_code_holds_a_cell_s_edge_only_where_it_is_written_holding_it`（3 个，R6-01）：
  - 落在格子末尾回车换行中间的代码；
  - 公式盖住格子末尾、开头空白的代码。
  - 三个都写成 GFM；压着整个回车换行或空白的同样代码写成 HTML，作对照。
- `test_a_formula_in_a_gfm_cell_that_dollar_alone_would_not_hold_is_display_math`（5 个，R6-02）：
  - 数字开头的、末尾一个反斜杠的（各带与不带要折叠的空白），以及在链接里的，读回不变；
  - 文字折叠过的、段落里的只写文字；
  - 在链接里、TeX 有方括号的只写文字。
- `test_checking_a_table_for_gfm_reads_each_cell_once_whatever_its_code_ranges` 的计数器（R6-03、R6-04）与它自己的四个对照。

**复现**（`reports/runtime/t006s11-land/r6-repro.sh 36bda189`，串行队列任务 `11-so-s11-r6`）：导出的单元用例与内容接口的用例照 `36bda189`，`backend/app/content/export.py` 换回 ADR 提交 `29f68bb0` 的，即修复以前的代码；本轮没改 `content.py`。跑完复原，结果在 `r6-repro/`。171 个里 8 个失败、163 个通过，8 个都是断言失败（`before.out`）：
- R6-01 3 个：落在回车换行中间的代码、公式盖住格子末尾与开头空白的代码。三张表都写成了 HTML，不是 GFM。
- R6-02 5 个：`$$2  x$$`、`$$a  b\$$`、`$$2x$$`、`$$a\$$`、链接里的 `[$$2  x$$](https://e.org)`。读回的块与原来不同。

修复以前就通过的 163 个，是以前各轮的用例，加 R6-03、R6-04 改写的计数器用例。计数器的缺口在用例，由下面的对照与本轮的变异体证明。R6-01、R6-02 用例里的对照（写成 HTML 的、文字折叠过的、段落里的、链接里 TeX 有方括号的）是同一个用例里的断言，不单独计数。

修复以后（`r6-after/`）：171 个都通过。

**对照**（`reports/runtime/t006s11-land/r6-verify/contrast.sh`，本机，只跑导出的单元用例；`premut.py` 逐个施加、跑完复原，树干净；输出 `contrast.out`）：
- 本轮的 11 个变异体用第 6 轮以前的用例（`a5560a21`）跑：9 个通过，没有被抓到。其中有 R6-03 的按关键字逐段查找、R6-04 的在分出的行里逐段重读，正是 Codex 说的计数器漏掉的两种。被抓到的 2 个是“不看后面”与“`$` 写不成的从不用 `$$`”：前者有第 5 轮管末尾空白的用例，后者有第 5 轮 `$$a  b$$` 一类的用例。
- 用本轮的用例跑，11 个都以断言失败。按本轮改写的 12 个，连同同一前缀的第 5 轮变异体，用本轮的用例跑也都以断言失败。
- 第一次对照（`contrast-first.out`）里的 R6-04 变异体是另加一遍 `splitlines`。第 6 轮以前的用例也抓到了它：整格多走了一遍，`walks.count(n) == 1` 不成立。所以它证明不了 R6-04 的缺口。改成用分出的行代替原来那一遍、再在行的副本里逐段重读以后，旧用例通过、新用例失败，变异体脚本里换成了这一个。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r6.py`，193 个）：
- 第 5 轮的 182 个照原样都跑。其中 12 个按本轮的写法改了，去掉的规则不变：
  - 9 个改了匹配的文字：R2-06 三个，`R3-07 inline not whole`，`R5-01 a formula never in a link`，R5-03 四个；
  - 3 个只改了写进去的代码，因为 `_valid` 不再收 `edges`，改由 `_held` 记：`R4-03 a cell's code ranges as given` 与 R5-02 两个。
- 加本轮 11 个：
  - R6-01：起止移出回车换行以前就记首尾；每一段都带代码的首尾；任何一段都带前面的；任何一段都带后面的；不看前面；不看后面。
  - R6-02：`$` 写不成的从不用 `$$`；`$$` 也照 `$` 的规则；`$$` 不知道在链接里。
  - R6-03、R6-04：在 `_flat` 里按关键字逐段查找；用分出的行走一遍、在行的副本里逐段重读。这两个不改结果，只加读取。
  - 第 5 轮的 R5-03 “display wherever the TeX folds”“display math out of cells”改写以后，分别就是“文字折叠过的也用 `$$`”“格外也用 `$$`”，没有再加。
- 判定同前。

**检查**（`MUT=mutants-t006s11land-r6.py check.sh 36bda189`，串行队列 `reports/runtime/queue-s9/11-so-s11-r6.sh`，2026-12-21 15:42Z–16:25Z，输出在 `reports/runtime/t006s11-land/check-36bda189/`）。每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：
- ruff、格式、mypy 通过；单元、合同与安全用例 3211 个通过（`-W error`）。
- 变异体 193 个都以断言失败杀死，每个都跑完未变异时的用例数：
  - 186 个跑导出的单元用例 134 个加内容接口的 Markdown 用例 4 个，共 138 个；
  - 7 个跑内容接口的 37 个。
- 本轮 11 个各被谁杀死：
  - R6-01 五个被 `test_code_holds_a_cell_s_edge_only_where_it_is_written_holding_it` 杀死，“不看后面”被 `test_code_not_written_takes_no_table_to_html` 杀死；
  - R6-02 “从不用 `$$`”被第 5 轮的 `$$` 用例杀死，另外两个被本轮的 `$` 写不成的用例杀死；
  - R6-03、R6-04 被计数器用例杀死。

**审核没有核对的。** Codex 按只读限制没有跑用例与接口。它的环境是 Python 3.14、markdown-it-py 3.0.0，没有 bs4 与 Pydantic；`reports/runtime` 在它的读取范围之外。上面的复核与检查在本机用锁定的依赖跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r6-hashes.txt`）：

```
fa24001d5d05756851ef1fa9ef600ed6dcef790abf1405cac0de78383ad26274  review-r6/codex-review-20261221T124327Z-r6.CS14SH/codex.log
812410060dc04bda3d8887647504b95aaaef1effd6216ee5983fb253c8bb33a5  review-r6/codex-review-20261221T124327Z-r6.CS14SH/meta.txt
5049c4f6fa548944f1069c77ef6ab24f6f008bc43bf51e4e2963cb83c1755d92  review-r6/codex-review-20261221T124327Z-r6.CS14SH/prompt.md
335b495c929f03b183321248cae90b0278d365623a339ed5bf1a95902f612e44  review-r6/codex-review-20261221T124327Z-r6.CS14SH/review.json
95db1fc08df8e71ba1b4bb749af35a140d393d11a7972904a370b178559da5a5  review-r6.out
27989a75e5d28176b901fef08d3ae9e02c6d25fd46010655ffa74a86b12436b1  review-r6.sh
35d9327ce98e8cbdfc57762c9360f4a518b6da62846ab87ab4dfa1ec6690c13d  r6-verify/a5560a21.out
cd7a9abdbd3459348c6b1522e2a40d0008f5a594c93a9eb61ded45c07a8527b7  r6-verify/c300e6ad.out
6ba7db64e87fa060b894f2e74cbde036d2dfb86d16a840d1464d235277f48637  r6-verify/contrast-first.out
665e6e7c5b81233d047b1d0c20ffbc530fd58b3dafbda8b60216f285aae5ad0d  r6-verify/contrast.out
b38b29dd774e42e344b5aa6f40ad5ebb5d3014e73070526f4789a678ead7563f  r6-verify/contrast.sh
88489ad97ce74fef167b37226409bff80d7db00e35777dd72724306b45bd6648  r6-verify/premut.py
fe10abf73e8bdf6c4e31dd1fd27406ae287dea89f4dd5a5d40a5fc23ef0611e9  r6-verify/probe.py
7c3c08a3621c1b061d94e55703e17a3df37f88079eb9d7e4b38e8190f5037b2b  r6-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r6-repro.log
48b8b144307695d17db3f4eed2298b801a8aa5f9eccbbbcc127be95af652f2b6  r6-repro/before.out
f08088bb6a31c23f587c6137015e726d2c5b62bc6a09d8d50f90b5a5747a0e79  r6-repro/before.result
c81dbf0ead3b926cc3cc364b76154c98533404480fd4c6053aa8f3c694f6c14b  r6-repro/exits.txt
3d1e75f12bfed971fd799c51bc60297d0671a39f736b71fb38ee29313bdeaddc  r6-repro/tree.txt
013c38aebb11a93218626e3d1b4fc6e5f70fb192a8bd8cd6610e69467298e830  r6-after/after.out
5bff746448cd3b29aabee623e2e6f4a70f32ed02ec43724a800b9e43cca8cf55  r6-after/after.result
8dec6077b4a20ef4508b743366cc50690e4880a4ed5e78993accfa729ddd8517  r6-after/exits.txt
b3f2ca553eb79344856e7b802c86353e10f1600dbf6437230113567d82e915e0  mutants-t006s11land-r6.py
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-36bda189.log
2beac9fc1e23220f743f6f8f3af0c8e1ef1f0e7fa09e00be2b310f58196d9b8c  check-36bda189/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-36bda189/format.out
1b9cbc2fde8399bd58e7da1f3946d432de65389c7a4428b1a82bd2ee54f40399  check-36bda189/format.result
8d633646edff078466d6caee7ecb82af0736f1bef3371eb4d107fde20cb2b262  check-36bda189/head.txt
731ff82bd72c14b134599c4b4b307017188c55f46f1ee0bcd8621600b204aeb6  check-36bda189/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-36bda189/mutants.out
c746cba99779351603e201fcdbe5165d00580e7dace5d966a894d5fee38ac4b7  check-36bda189/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-36bda189/mypy.out
83fb90bb6e4aa6090215b6619a826934df66b4c032602ae351e2c02730069125  check-36bda189/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-36bda189/ruff.out
32a555b74ef7e72b6b240e4789270fc4a3f18a4a31fe3f99fffd7f7e4bd79a1d  check-36bda189/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-36bda189/status-after.txt
f77d5b3fe213d63f7594d6303aa0d1e6236fd530091a2bc3f88bf20e8a4209c3  check-36bda189/tests.out
55ad26327e2616b7346653a96f143ee805382ab4bb19916cdd22dcf8860f5634  check-36bda189/tests.result
3d8d5738ec4960d23c87ea59ce6eb09b5f67cc920fb9e026140e1e5ab3c39d22  ../queue-s9/11-so-s11-r6.sh.done
0a9ddfe8758597fe2735aad3a61590c8e59f24a71439075a44251d05afa90be3  ../queue-s9/11-so-s11-r6.log
```

## 移植分支的审核：第 7 轮（2026-12-21）

`reports/runtime/t006s11-land/review-r7.sh 599db446`：
- 基线 `e8fb99f0`，关注点只列第 6 轮以后的修复提交（规则 8）；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-land/review-r7/codex-review-20261221T162705Z-r7.Q31eKF/`。

结论 changes_requested：0 高 4 中 1 低，没有跟进项。高、中合计 4，前六轮依次是 15、14、9、9、5、4。
- 按收敛检查不停：要第 5、6、7 轮依次不减，即 4 ≥ 4 ≥ 5，不成立。
- 第 8 轮是上限，审完对修复的差异做一次收口复核。

五条都成立，各自先在本机用锁定的依赖核实过：
- R7-01、R7-02、R7-04 是用例的缺口：被管的行为在 `599db446` 上是对的，用例没有管住。由下面的对照证明：旧用例放过 Codex 说的变异体，新用例抓住。
- R7-03 是 ADR 的漏写，探针复现了（`reports/runtime/t006s11-land/r7-verify/probe.py`，在 `c3ecd0ec` 上用锁定的依赖跑，输出 `probe.out`）：GFM 格里 `[$$2  [x]$$](https://e.org)` 导出成 `[2  \[x\]](https://e.org)`，读回 `2 [x]`，链接终点从 6 到 5。
- R7-05 是说明的文字。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R7-01 | 中 | 计数器里，`Scanned` 只数给正则的文字，正则回的东西原样交回：`NEWLINE.split`、`re.split`、`subn` 回的列表、元组里的字符串不是 `Read`。用 `NEWLINE.split` 代替整格扫描、再在分出的第一行里逐段切片查找，重读 12,502,500 个字符，计数器只数到一万多，整格也只算走了一遍，断言都通过。ADR-072 与第 6 轮记录说副本都计数，不成立 | 计数器先定义 `Read`，再用 `made()` 包装方法与正则回的东西：字符串成 `Read`，列表、元组里的逐个包装，匹配包成 `Matched`（它给的分组、`string` 也是 `Read`），`finditer` 逐个包装。`Scanned` 与复制方法都用它。计数器自己的对照多两个：在 `NEWLINE.split` 分出的行里、在匹配的分组里逐段查找，都超过上限 |
| R7-02 | 中 | R6-01 的两个公式用例里，压着空白的代码段都被公式盖住；要写成 HTML 的对照却都没有切开代码。把 `_cut` 改成只给没有切点的代码留 `before`、`after`，三个用例与对照都照样通过；但 `ab ` 上 `[0,3)` 的代码配 `[0,1)` 的公式，会从 HTML 变成 GFM，末尾的空格丢了。开头的空白、被链接切开的也一样 | 新用例 3 个：被公式切开、最后一段压着末尾空格；被公式切开、最前一段压着开头空白；被链接切开。都写成 HTML 表格 |
| R7-03 | 中 | ADR-072 第 6 条只说只写文字的 TeX 读回是文字。GFM 格里文字照原样、`$` 与 `$$` 都写不成的公式（如写出的链接里 TeX 有方括号）只写文字，读回时文字里要折叠的空白折成一个空格，链接终点也跟着前移，比“只去掉公式标记”多。第 6 轮的用例用了连续空格，却只核对了导出的文字 | ADR-072 第 6 条把这一种列为读回的例外，写上例子。R6-02 的用例接着核对读回：`n![a, b)`，链接终点 8。HTML 表格里的文字读回也折叠空白，所以改写成 HTML 也保不住；它是公式只写文字的代价，不改代码 |
| R7-04 | 中 | R6-02 只用链接里的方括号核对 `$` 与 `$$` 共有的限制。文字与 TeX 相同、走 `display=True` 的公式里有管道、反引号、`$`、换行、HTML 的，没有用例：只给 `display=True` 放开管道，用例都通过，但 `2|x` 会写成 `$$2|x$$`，把表格的列断开。ADR 第 6 轮的验收说核对了末尾三个反斜杠，新参数最多只有一个，三个的旧用例只看段落 | 新用例 `test_a_formula_in_a_gfm_cell_that_neither_dollar_holds_is_its_text`（6 个：管道、反引号、`$`、HTML、图片写法、换行）：都只写文字，照常转义。R6-02 的用例加末尾三个反斜杠的参数 `$$a\\\$$`，读回不变 |
| R7-05 | 低 | `_held` 的说明说文字首尾的空白里不会有回车换行的起止，第 6 轮记录 R6-01 那一行也这么说；可新用例 `x\r\n` 的末尾空白里正有一个完整的回车换行。成立的是 `lo`、`hi` 不会落在回车与换行之间，所以先截再移与先移再截得到同样的范围 | `_held` 的说明照此改。第 6 轮记录的更正见下 |

**第 6 轮记录的更正**（R7-01、R7-05）：
- 第 6 轮的问题表里 R6-01 一行说“格子首尾的空白里不会有回车换行的起止”，应为：`lo`、`hi` 不会落在回车与换行之间，首尾的空白连同其中的回车换行整个截掉。
- 第 6 轮说计数器数复制方法回的列表、元组里的字符串，这一句对；但正则回的同样东西当时没有计数（R7-01）。

两处原文保持原样，以这里为准。

**修复的提交**：
- `e9c1b848`：ADR-072 第 1 条（R7-02）、第 6 条（R7-03）、验收（第 6 轮补的更正与审核第 7 轮补），docs/29“审核第 7 轮补”，MANIFEST。
- `c3ecd0ec`：`tests/unit/test_content_export.py`；`backend/app/content/export.py` 只改 `_held` 的说明。

**对照**（`reports/runtime/t006s11-land/r7-verify/contrast.sh`，本机，只跑导出的单元用例；`r6-verify/premut.py` 逐个施加、跑完复原，树干净；输出 `contrast.out`）：
- 本轮 7 个变异体用第 7 轮以前的用例（`599db446`）跑，都通过，一个也没抓到。
- 用本轮的用例跑，7 个都失败：
  - R7-01：计数器在整格走的遍数上失败；
  - R7-02：新用例 3 个都失败；
  - R7-04 五个：各自那一个参数失败，“`$$` 收 HTML”是 HTML 与图片写法两个参数失败。

本轮没有改代码的行为，所以没有“修复以前的代码跑新用例”的复现；缺口由这里的对照证明。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r7.py`，200 个）：
- 第 6 轮的 193 个照原样都跑。本轮只改了 `export.py` 的说明，匹配的文字都没变。
- 加本轮 7 个：
  - R7-01：用 `re.split` 带分组切开整格，由切出的段算换行的位置，再在第一段里逐段重读（不改结果，只加读取）；
  - R7-02：切开的代码各段都不带首尾；
  - R7-04：`$$` 收管道、收反引号、收 `$`、收换行、收 HTML 与链接、图片的写法。
- 判定同前。

**修复以后**（串行队列 `reports/runtime/queue-s9/11-sr-s11-r7.sh`，结果在 `reports/runtime/t006s11-land/r7-after/`）：导出的单元用例与内容接口的用例 181 个通过（`-W error`）。

**检查**（`MUT=mutants-t006s11land-r7.py check.sh c3ecd0ec`，同一个队列任务，2026-12-21 18:11Z–18:56Z，输出在 `reports/runtime/t006s11-land/check-c3ecd0ec/`）。每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：
- ruff、格式、mypy 通过；单元、合同与安全用例 3221 个通过（`-W error`）。
- 变异体 200 个都以断言失败杀死，每个都跑完未变异时的用例数：
  - 193 个跑导出的单元用例 144 个加内容接口的 Markdown 用例 4 个，共 148 个；
  - 7 个跑内容接口的 37 个。
- 本轮 7 个各被谁杀死：
  - R7-01 被计数器用例杀死（`assert 3 == 1`：整格走了三遍）；
  - R7-02 被切开代码的新用例杀死；
  - R7-04 五个各被 `test_a_formula_in_a_gfm_cell_that_neither_dollar_holds_is_its_text` 里对应的参数杀死，“`$$` 收 HTML”是 HTML 与图片写法两个参数。

**审核没有核对的。**
- Codex 按只读限制没有跑用例与接口。它的环境是 Python 3.14、markdown-it-py 3.0.0，没有 bs4 与 Pydantic。
- `reports/runtime` 在它的读取范围之外。

上面的复核、对照与检查在本机用锁定的依赖跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r7-hashes.txt`）：

```
4a690c3d634e064b890a1eeadcd031cc5ba974982aceefe17037eb55a0479f1c  review-r7/codex-review-20261221T162705Z-r7.Q31eKF/codex.log
319522f54d5e78477c86a5f1f69aaaa5b55f819f221bc514409c00ade667f5a8  review-r7/codex-review-20261221T162705Z-r7.Q31eKF/meta.txt
8e6d7c00e7a694cc01206f0464376756fd66d653abe047ec87310a1a3d35c9dd  review-r7/codex-review-20261221T162705Z-r7.Q31eKF/prompt.md
52e0f632957f3032c71d7509ce9ee912a465d1765f585c2e7b698fcfa2cefa50  review-r7/codex-review-20261221T162705Z-r7.Q31eKF/review.json
6cb8b446d1df99c9166efef80cd5860cbb953068b14f2abe0a3562cb88e05d28  review-r7.out
f78baacc88fd957685cda2c4653ca60298d532ae4ea21afa1a7237f47bd18b86  review-r7.sh
2eb88e35c7151738e1919accf83a05b2238271789b6e17e098c1f44eee0d1719  r7-verify/contrast.out
bfca3d656a9457a412a576a8686a5b951887fcdb5fa6d3c3fefd54c093ee6f0b  r7-verify/contrast.sh
8b9bb580afc0baceb36bd07446874b4cb4ca3ae1eb35e9b9cc04aa55762769b0  r7-verify/probe.out
f6ea13a5ac390f748d2897667ec572625b0e0be59a76bbf671ff7c1aa16e6a0a  r7-verify/probe.py
47b672166ceae71cd5c742d6975e1f8acb6844c65853dd9bdf5de9fde1eb6b85  r7-after/after.out
9a0dfa345b6c6e6ac3839336bb45f29341f6f3b63d10ce511a06b37d7019da02  r7-after/after.result
4481f53c90f3fa5d1825c06b8f90b74ee4bff3165b81d0ed1daed431412a1a82  r7-after/exits.txt
a323a5ed1ee13a03f61249f270fd8be7083e303c9a7f5b928d3f5b9356b248d4  mutants-t006s11land-r7.py
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c3ecd0ec.log
9a2e571df8867c46921dfc18adedf2b84b04e7425200cf8c219429f20ee43f7f  check-c3ecd0ec/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-c3ecd0ec/format.out
6ceea378926f430690e0300a5c55b2ad27531f415e1d5b233146811305309738  check-c3ecd0ec/format.result
5f29112a8fabbf9e1b8370e3f3f35453c6402465d43fc4b9e5f7a9bce9f2144d  check-c3ecd0ec/head.txt
9845f1cb1382a5cfaa193032f3882bba9f27203beb8f87e80a2ca9c90dcec44e  check-c3ecd0ec/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c3ecd0ec/mutants.out
b6400c9c42a264dfe162eaf88c786e0685548c011b425fe66f6681d3d3c7a517  check-c3ecd0ec/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-c3ecd0ec/mypy.out
cf9066adb517f019c55aa4ba915c7fbb7d230afa9cf9c0b7f296f80e93f7433f  check-c3ecd0ec/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-c3ecd0ec/ruff.out
e513e4df5df0e28dc3de1599b73dd2fcf66703cdeea03c79f7bd72cd93cf57b3  check-c3ecd0ec/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-c3ecd0ec/status-after.txt
2dbc46e4757f9566c5b24eefc2b4e9905d5b0f5eb85fa4da4e1a927a202807e9  check-c3ecd0ec/tests.out
e72e81462b6e5c7dd2622f9a614c3d354b0cfeb9a7eae5882f8c87c67f681e86  check-c3ecd0ec/tests.result
a1d2a595ef6b23e4748d30cdb0e9d7e73011ad6f109ed85556a9e73d76c2fc92  ../queue-s9/11-sr-s11-r7.sh.done
dbecc35f1aeda7121398a23f79cf0d701c36e09023130c767320fb9318df8afc  ../queue-s9/11-sr-s11-r7.log
```

## 移植分支的审核：第 8 轮（2026-12-21，上限）

`reports/runtime/t006s11-land/review-r8.sh d8512949`：
- 基线 `e8fb99f0`，关注点只列第 7 轮以后的修复提交（规则 8）；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-land/review-r8/codex-review-20261221T185715Z-r8.22uclv/`。

结论 changes_requested：1 高 3 中 2 低，没有跟进项。高、中合计 4，前七轮依次是 15、14、9、9、5、4、4。本轮是上限：修完以后只对修复的差异做一次收口复核（基线 `d8512949`），不通过就记 BLOCKED。

六条都成立，各自先在本机用锁定的依赖核实过：
- R8-01 是代码的错，探针复现了（`reports/runtime/t006s11-land/r8-verify/probe.py`，在 `d8512949` 的一份副本与修复后的树上各跑一次，输出 `probe.out`）：`ab ` 上 `[0,3)` 的代码配 `[1,2)` 的公式，`d8512949` 导出 GFM 的 `` `a`$b$ ``，代码里末尾的空格丢了；开头的空白、末尾的回车换行也一样；配 `[1,3)` 的公式时空格在公式里，GFM 是对的。修复以后前三种写成 HTML，`<code>a</code>$b$<code> </code>` 等，第四种仍是 GFM。
- R8-02、R8-03、R8-04 是用例的缺口：被管的行为在 `d8512949` 上是对的，用例没有管住。由下面的对照证明。
- R8-05：探针核对了，`[$$2  [x]$$](u)` 第一次读就没有链接（相对地址被读取器丢掉），导出的仍是 `$$2  [x]$$`；换成 `https://e.org` 才是第 6 条说的例外：导出 `[2  \[x\]](https://e.org)`，读回 `2 [x]`，链接终点 5。
- R8-06：`e9c1b848` 改的是 ADR-072 第 5 条的表格规则、第 6 条与验收，没有改第 1 条。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R8-01 | 高 | `_pieces` 先用 `_held` 截去格子首尾的空白，再由 `_cut` 切开代码，看不出公式盖没盖住那段空白：`ab ` 整格是代码、公式只在 `b` 上时，公式后面压着末尾空格的那段代码截掉以后不见了，判断成 GFM，空格丢了 | `_flat` 改为照留着首尾空白、整格写出来的代码判断（`_pieces(..., whole=True)`）：写出来的代码有一段落在首尾的空白（含回车换行）上，就写成 HTML。原来逐段带的 `edge`、`before`、`after` 都去掉。代价：公式盖到首尾空白、GFM 格里只能写成 `$$…$$` 的（数字开头等），整格写时范围里的文字与 TeX 不同，只写文字，它里面压着空白的代码让整张表写成 HTML（`2a ` 整格是代码、整格是公式；去掉首尾空白时是 GFM 的 `$$2a$$`），写进 ADR-072 的代价。用例：切开代码的用例加 3 个参数（公式在中间、后一段只有末尾空格；开头的空格；末尾的回车换行），盖住空白的旧参数仍是 GFM |
| R8-02 | 中 | 计数器的 `made()` 不包装字典，`groupdict()` 给的字符串不是 `Read`；`Read` 也没有包装 `removeprefix`、`removesuffix` 等复制方法。用一次 `re.finditer` 代替整格扫描、再在 `groupdict()["line"]` 里逐段切片查找，重读 12,502,500 个字符，计数仍只有一万多，整格只走一遍 | `made()` 逐个包装字典的值；`looking` 加上 `removeprefix`、`removesuffix`、`center`、`ljust`、`rjust`、`zfill`、`capitalize`、`title`、`format`、`format_map`、`join`、`%`、`*`。计数器自己的对照多两个：在按名字的分组里、在 `removesuffix` 的副本里逐段查找，都超过上限。说明写明计数器跟到哪里：普通字符串自己的方法拿它做出的副本（如 `"".join([text])`）不跟 |
| R8-03 | 中 | R7-02 的三个参数只核对输出以 `<table>\n<tr><td>` 开头：只把切开的首尾那段代码的格边空白去掉，三个输出都错了，断言仍成立；也没核对公式、链接的位置 | 切开代码的用例逐个写出整格的 HTML 比较；加三个参数：链接切在开头的空白里、删除与上标切开代码 |
| R8-04 | 中 | R7-04 的参数里只有 `2![a](b)` 有 `](`，普通链接的写法没有单独的参数：把 `UNSAFE_TEX` 缩成只拒绝图片与 HTML，六个参数都通过，`2[x](https://e.org)` 却写成 `$$2[x](https://e.org)$$`，不认 `$` 的阅读器读成链接 | 加参数 `2[x](https://e.org)`：只写文字，照常转义；每个参数都用不认 `$` 的 CommonMark（开表格）读一遍，格里没有链接、没有图片 |
| R8-05 | 低 | ADR-072 第 6 条的例子 `[$$2  [x]$$](u)` 用了相对地址，读取器丢掉它，例子说的例外不发生 | 例子改用 `https://e.org` |
| R8-06 | 低 | 第 7 轮记录把 R7-02 记成第 1 条 | 见下面的更正 |

**第 7 轮记录的更正**（R8-06）：第 7 轮“修复的提交”一段说 `e9c1b848` 改了 ADR-072 第 1 条（R7-02），应为第 5 条的表格规则（R7-02），另有第 6 条（R7-03）与验收。原文保持原样，以这里为准。

**修复的提交**：
- `a2a4766b`：ADR-072 第 5 条表格规则（R8-01）、第 6 条的例子（R8-05）、代价（R8-01）、验收（审核第 8 轮补），docs/29“审核第 8 轮补”，MANIFEST。
- `1885da41`：`backend/app/content/export.py`（`_flat`、`_pieces`、`_held`、`_cut`、`_span`、`_Code` 与模块说明）、`tests/unit/test_content_export.py`。

**复现**（`reports/runtime/t006s11-land/r8-repro.sh 1885da41`，本机，只跑导出的单元用例；`export.py` 取 `d8512949` 的，跑完复原，树干净；输出 `r8-repro/before.out`）：3 个失败，都是断言失败，就是 R8-01 的三个新参数（输出是 GFM，应为 HTML）；其余 148 个通过。

**对照**（`reports/runtime/t006s11-land/r8-verify/contrast.sh`，本机，只跑导出的单元用例；`r6-verify/premut.py` 逐个施加、跑完复原，树干净；输出 `contrast.out`）：
- 本轮 8 个用第 8 轮以前的用例（`d8512949`）跑：
  - R8-02 两个、R8-03“去掉格边空白”、R8-04 都通过，一个也没抓到，即 Codex 说的缺口；
  - R8-01 三个与 R8-03“删除、上标里是代码时不写标签”旧用例也抓到（7 或 8 个失败）：R8-01 的规则本身由上面的复现证明，这三个管的是本轮新判断的写法。
- 用本轮的用例跑，8 个都失败：R8-01 三个各 12 到 14 个失败；R8-02 两个都在计数器用例上失败；R8-03 两个各 9 个、4 个失败；R8-04 是新参数失败。
- 改写的 17 个用本轮的用例跑，也都失败，各 1 到 12 个。

第一版的 R8-02“按名字分组”变异体另加了一次 `re.match` 整格扫描，旧用例在整格走的遍数上抓到它，不是 Codex 说的缺口；改成 Codex 说的写法（用一次 `re.finditer` 代替原来的整格扫描），重跑了整份对照，上面是重跑的结果。

**变异**（`reports/runtime/t006s11-land/mutants-t006s11land-r8.py`，208 个）：
- 第 7 轮的 200 个：183 个照原样；17 个改写成本轮代码的样子，去掉的规则不变（白空保留、GFM 格的换行与首尾、行内先移出回车换行、HTML 里代码逐段写、格里代码照给的范围、不写的代码也算、逐段重读两个、R6-01 六个、R7-02）。R6-01 与 R7-02 原来去掉的是逐段带的首尾标志，本轮没有这些标志了，改为在整格写出来的代码上去掉同一条规则（照移出回车换行以前的范围、照代码标记的范围、只看前或后、只看没切开的代码）。
- 加本轮 8 个：
  - R8-01 三个：照去掉首尾空白的格子判断；整格写、标记却截去首尾空白；首尾空白也算在文字里；
  - R8-02 两个：一次 `re.finditer` 找换行、在第一行的按名字分组里逐段重读；在 `removesuffix` 的副本里逐段重读（都不改结果，只加读取）；
  - R8-03 两个：HTML 里切开的代码去掉格边的空白；删除、上标里是代码时不写标签；
  - R8-04：`UNSAFE_TEX` 只拒绝图片与 HTML。
- 判定同前。

**修复以后**（串行队列 `reports/runtime/queue-s9/11-su-s11-r8.sh`，结果在 `reports/runtime/t006s11-land/r8-after/`）：导出的单元用例与内容接口的用例 188 个通过（`-W error`）。

**检查**（`MUT=mutants-t006s11land-r8.py check.sh 1885da41`，同一个队列任务，2026-12-21 19:39Z–20:25Z，输出在 `reports/runtime/t006s11-land/check-1885da41/`）。每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：
- ruff、格式、mypy 通过；单元、合同与安全用例 3228 个通过（`-W error`）。
- 变异体 208 个都以断言失败杀死，每个都跑完未变异时的用例数：
  - 201 个跑导出的单元用例 151 个加内容接口的 Markdown 用例 4 个，共 155 个；
  - 7 个跑内容接口的 37 个。
- 本轮 8 个各被谁杀死：
  - R8-01 三个被 `test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans` 等杀死；
  - R8-02 两个被计数器用例杀死；
  - R8-03“去掉格边空白”被切开代码的用例杀死；“删除、上标里是代码时不写标签”被 `test_code_is_cut_where_any_other_mark_begins_or_ends_in_it` 杀死；
  - R8-04 被新参数 `2[x](https://e.org)` 杀死。

**审核没有核对的。**
- Codex 按只读限制没有跑完整的用例与接口。它的环境是 Python 3.14.4、markdown-it-py 3.0.0，没有 bs4 与 Pydantic；它在 `d8512949` 上跑过只读探针，输出没有写进日志文件。
- `reports/runtime` 在它的读取范围之外。

上面的复核、复现、对照与检查在本机用锁定的依赖跑过。

原始结果的 SHA-256（`reports/runtime/t006s11-land/r8-hashes.txt`）：

```
f38cb66a97c6052f11ee8db611cc69bc3b621d2caadd485ee13bde310ea487b9  review-r8/codex-review-20261221T185715Z-r8.22uclv/codex.log
14bc03a6964ef7b024805a5d07511d180a60cb8a83a308ad6134ce72ab403f73  review-r8/codex-review-20261221T185715Z-r8.22uclv/meta.txt
d11642fee2d7c1d9d23afbdf0ebad336d0c677aca48e1c5f94e89f6f6b2a8db6  review-r8/codex-review-20261221T185715Z-r8.22uclv/prompt.md
8cfd887a696dcdcf18ed742b6ead2c6c1fa6bcecd831236763278f42b6100160  review-r8/codex-review-20261221T185715Z-r8.22uclv/review.json
6b678195c5d3988ce2d30451177ec8abd8deb1163fcbb0e28efd772b50c8f745  review-r8.out
b7bec10299b0304564368da7ff4586521ef50d082f39d00a5160e549b337da1c  review-r8.sh
84b97cf3b053fcd88507b5a9e335f6cfaece82a4582007d366a6e80c7d8c83da  r8-verify/probe.py
102cee5855e42aa7d55c995cb950a4ba4d3e87af2b24293d434b2c7fe9db426b  r8-verify/probe.out
ba2758fe5f43ab5bfca70d62574dc900b844f4545547c841241c92790051b2df  r8-verify/contrast.sh
d76967a630e127d0bfd76ff0921cb3b22b10b0030dd8ea8c48cdf0b85a96c72a  r8-verify/contrast.out
0917a64089ff36a4b28c1c687c781e3a9a2ea80faf0db9aa4160552de5ddfae6  r8-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r8-repro.log
c5dface8d793345f3a7c402175df97711898ac152265a41b792b9e2fc4eba952  r8-repro/before.out
e3b8f8d9f2588bcadbb75191f9cab56d2c3f8b9208b25fb53a9c27128a82aa22  r8-repro/before.result
03619e92dfcc4d345bbf90aa2dfbaedb4a76a40be36f012930d019cfc8e474d1  r8-repro/exits.txt
837a96b9c79a32d65684f3b1a3afd7deb0968110f67ef307959bc3ecbf70bfb1  r8-repro/tree.txt
1dcb84db0174e6b30850c4bbfbc7d39c8bf66846fa32d5a3e0e3dd0f8deff11d  r8-after/after.out
4225c3656501880b69de56f4d78375e8c12367e20e907d98d66b9878a9163133  r8-after/after.result
bfbf1e278fde42efd303d796d9cea3d6dcfcbe5de8cb6768ce5bc6fc877a45e7  r8-after/exits.txt
84e0f009fe742216d4bdefdb685b29141595a0acc4a374cd27082bee090a2ce1  mutants-t006s11land-r8.py
db99a627da5065fd6661f001e3e36087d96633ccf03a2dc477cdf52628918281  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-1885da41.log
8599f3d281a745a1bdcdf11fc52d79c98b8be9ed124249cc116fe694ba5121a3  check-1885da41/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-1885da41/format.out
700551b5911a529b8ad18270373b282461f0e2ed5bef14c508a33bb71ca8ad7d  check-1885da41/format.result
e7afb55da2ec694116bca5e93ffd6d98f73a8f8961b85091b557b6046fc9e19f  check-1885da41/head.txt
7cf8d48431826d0317c66609ba3c83f90d43b2327ce52442c93fdd65c1b5b477  check-1885da41/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-1885da41/mutants.out
809282cb673ecbc361791aff2317642a423c1c0e49fa13d0df5e7086600fd020  check-1885da41/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-1885da41/mypy.out
cbe8e6ecd8310ac28f7c41a4cf9f6e59993dd14f99657b54214ef1d3ef077412  check-1885da41/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-1885da41/ruff.out
3730cc24986ce30cf2b79de2c2c7eff82168e03798e3426ec0bdf7e03aed6e16  check-1885da41/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-1885da41/status-after.txt
a2bd66e3e338fd640f8f0d433399ecd83ce1cc4cacdba1885bad74ad37239225  check-1885da41/tests.out
459c3393ef9e2bac403d7e388539be41a353215ffb06cfe0a6e692b88256a194  check-1885da41/tests.result
49289edce3a112b4d510335a133f44f9248aabd5ed4213428a2d7c3da101b4be  review-closing.sh
842e9b27ee8ff3e958a9b6a77bdec578cc0f1e731a46a5de349c125709f470d4  ../queue-s9/11-su-s11-r8.sh.done
73644c13a3621941c45d6d62008a7eae31d110cad6deca44f25e638931011081  ../queue-s9/11-su-s11-r8.log
```

## 移植分支的收口复核（2026-12-21）：不通过，BLOCKED

`reports/runtime/t006s11-land/review-closing.sh caacd240`：
- 只审第 8 轮的修复差异 `d8512949..caacd240`（`a2a4766b`、`1885da41` 与第 8 轮记录）；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-land/review-closing/`，从工作树里的 `codex-review-20261221T202745Z-rclosing.cuNxY4/` 原样复制。

结论 changes_requested：1 高 0 中 1 低，1 条跟进。按审核规则第 6 条，收口复核仍有高级问题：不合并，第十一片的移植记为 BLOCKED（`.ai/state.json` 的 blockers）。

两条都成立，用锁定的依赖在第 8 轮修复以前（`d8512949`）与以后（`1885da41`，与 `caacd240` 的代码相同）的副本上复核过：
- 探针是 `reports/runtime/t006s11-land/closing-verify/probe.py`，输出在 `probe.out`；
- 副本由 `git archive` 取出。

| 编号 | 级别 | 问题 | 本机复核（修复以前 → 以后） |
|---|---|---|---|
| C-01 | 高 | 第 8 轮 R8-01 修复带来的回归。`_flat` 照整格写出来的代码判断，实际写 GFM 的 `inline` 却先截去首尾空白，再取舍重叠的代码，两边选的代码不同。` ab\nc` 上 `[0,2)`、`[1,5)` 两段代码，加 `[0,2)` 的公式（TeX `a`）：整格判断时前一段在公式里不写，后一段与它重叠也不写，判成 GFM；截去开头空格以后两段都从 1 起，长的后一段反而先选上，跨行的 `b\nc` 写成代码，换行折成空格 | `d8512949`：HTML 表格 `$a$b<br>c`。`1885da41`：GFM `` $a$`b c` ``，读回文字 `ab c`，换行丢了。回车换行的同样 |
| C-02 | 低 | ADR-072 第 8 轮补的代价说 HTML 表格照原样留着格子，不对：`2a ` 整格是代码、整格是公式时，HTML 照第 5 条先写公式，是 `$2a$`，代码与末尾的空格也不在。`_flat` 的说明把会折叠空白的公式也算进整格写时只写文字的一类，可 `a  b ` 配同范围的代码与 TeX `a  b` 时，整格写仍是公式，表格照旧是 GFM 的 `$$a  b$$` | `2a `：`d8512949` 是 GFM 的 `$$2a$$`，`1885da41` 是 HTML 的 `$2a$`。`a  b `：两边都是 GFM 的 `$$a  b$$`，读回不变 |

**跟进项**（Codex 原话照录在 review.json）：计数器仍跟不到格式化做出的副本（f-string 补宽再切回原长，得到普通字符串）。第 8 轮的记录与用例说明已写明计数器不跟普通字符串自己的方法拿它做出的副本，这是同一类。

**下一步。** C-01 是第 8 轮修复直接带来的回归，C-02 是文档的错，都在所有者 2026-12-19 指示的修复单元范围里（至多 3 轮正式审核加 1 次收口复核，不改名重来，停下就记 BLOCKED）。修复单元从本记录开出：`agent/T006-markdown-export-fix`，审核以本记录为基线。

**审核没有核对的。**
- Codex 的环境是 Python 3.14.4、markdown-it-py 3.0.0，没有 bs4、Pydantic 与锁定的依赖，没有跑用例。
- 它在 `caacd240` 与 `d8512949` 上跑过只读的内存探针，输出只在它的会话里；它也说没有确认现有的导入会做出这样重叠的标记。
- `reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t006s11-land/closing-hashes.txt`）：

```
21de3cf7456847db816b59d963aac7a8d5032580169985bceb55a0b1407a86cb  review-closing/codex.log
adbddf40c808ee1b53f14af15293957ca65292bb28c0fe709d5979891aabb2ea  review-closing/meta.txt
e0ef6730355a1e51bb27eb7015b079cf5ab147955073d3d0eae21cf3973de396  review-closing/prompt.md
fd0b8d8bc4345595145d2676724918d951cc80aee4299feb71f15063b9df7e7b  review-closing/review.json
5169dbc34888e06c2b236d2e0b46955098f3ecba7a109124f8376e8233ae1684  review-closing.out
49289edce3a112b4d510335a133f44f9248aabd5ed4213428a2d7c3da101b4be  review-closing.sh
f78c68c908d76b2275553b07b815e5a9b3d0ccc3c1b22f52dcc1ddd4582483ba  closing-verify/probe.py
7a349a8266ee2672ede0060810e15d242ef5e03ac03c4158be20139c3f33bf5d  closing-verify/probe.out
```

## 收口复核修复单元（2026-12-21）

所有者 2026-12-19 的指示：核实过的直接回归走限定范围的修复单元（至多 3 轮正式审核加 1 次收口复核，不改名重来，停下就记 BLOCKED）。收口复核的 C-01 是第 8 轮 R8-01 修复带来的回归（上一节的复核：修复以前写成 HTML 表格、不丢换行，以后 GFM 把换行折成空格），C-02 是文档的错，所以开修复单元。分支 `agent/T006-markdown-export-fix`，从收口记录 `bd5ef58a` 开出；审核以 `bd5ef58a` 为基线。

**收口记录里的修法没有照做。** 收口记录以后原打算让 `_pieces` 先在整段文字上取舍重叠的代码、再截去首尾空白。这样只对齐了重叠的代码一种分歧，而且改变段落（表格以外）的写法。本机还找到同一类的另一种分歧：整格写时与前面的删除交叉、因而不写的链接，截去首尾空白以后不再交叉，包住了公式；公式的 TeX 里有方括号，写出的链接里 `$` 写不成，公式只写文字，里面跨行的代码写了出来。两个空格与 `a`、换行、`bc` 上 `[0,3)` 的删除、`[1,6)` 的链接、`[3,6)` 的公式（TeX `[x]`）与代码：`1885da41` 写成 GFM 的 `` [~~a~~`  bc `](https://e.org) ``，换行折成空格（`reports/runtime/t006s11-fix/c01b/probe.py`，输出在 `probe.out`；对照组在 `controls.py`、`controls.out`）。所以改为两种写法都看。

| 编号 | 修复 |
|---|---|
| C-01 | `_flat` 照整格写出来的代码（R8-01，管首尾空白）与照 GFM 实际写出来（去掉首尾空白）的代码各看一遍，任一种写出来的代码有换行，或整格写出来的代码压在首尾的空白上，表格写成 HTML。格里的标记只取一次、只移出回车换行一次（新增 `_moved`、`_edges`，`_pieces` 改为接收移好的标记与范围），两遍共用，判断表格读的字符数仍在计数器的上限以内。`inline` 的写法不变。 |
| C-02 | ADR-072 的代价改正：HTML 表格照第 5 条 HTML 的规则写公式，`2a ` 写成 `$2a$`，代码与末尾的空格都不在，不是照原样留着格子；`_flat` 的说明改为只有 `$$` 写得成的公式（数字开头、末尾奇数个反斜杠）盖到首尾空白时整格写成文字，`a  b ` 那样 `$` 写得成的仍是公式。 |

ADR-072 第 5 条、代价与验收，docs/29 照上面补；代价里加一条：两种写法各走一遍，工作量仍随格的大小线性增长，整格写出来的代码有换行而 GFM 不写那段代码时，表格照样写成 HTML。

**提交**：`9b36ed95`（ADR-072，docs/29，MANIFEST），`225bce8f`（`backend/app/content/export.py`、`tests/unit/test_content_export.py`）。

**新用例**：`test_a_table_is_html_where_the_code_either_the_cell_whole_or_gfm_writes_does_not_fit_a_gfm_cell`（8 个，每个核对整张表的输出）：
- C-01 的原例，换行与回车换行各一，写成 HTML 的 `$a$b<br>c`；没有重叠代码的对照仍是 GFM；
- 交叉的链接那一种，换行与回车换行各一，写成 HTML；TeX 里没有方括号的对照仍是 GFM（公式包住代码）；
- C-02：`2a ` 写成 HTML 的 `$2a$`，`a  b ` 仍是 GFM 的 `$$a  b$$`。

**复现**（`reports/runtime/t006s11-fix/r1-repro.sh 225bce8f`：新用例照 `225bce8f`，`export.py` 换回 `bd5ef58a` 的，跑完复原；`r1-repro/`）：159 个用例，4 个失败，都是断言失败：C-01 的两例与交叉链接的两例都写成了 GFM（`assert '# T\n\n|  | ...\n| d | e |\n' == '# T\n\n<tabl...>\n</table>\n'`）；两个对照与 C-02 的两例在修复以前也对，留作对照。工作树复原以后是干净的。

**变异**（`reports/runtime/t006s11-fix/mutants-t006s11fix-r1.py`，213 个）：第 8 轮的 208 个，13 个按新写法改了匹配的文字（去掉的规则不变：`_edges`、`_moved`、`_pieces` 与 `_flat` 两遍的写法），加本单元 5 个：
- 只看整格（第 8 轮的写法）；
- 收口记录原打算的修法（先在整段上取舍重叠的代码），只看整格；
- 只在格子首尾没有空白时看 GFM 的写法；
- 两遍各自重取、重移标记（计数器管）；
- 盖到首尾空白的公式照去掉空白的文字比 TeX（C-02 的输出管）。

**对照**（`reports/runtime/t006s11-fix/r1-contrast.sh 225bce8f`，`r1-contrast/contrast.out`）：前三个与最后一个通过修复以前（`bd5ef58a`）的用例，被新用例以断言杀死，是新用例补上的缺口；“各自重取、重移标记”在两边都被计数器以断言杀死，它管的是本单元的新结构。提交以前在本机只用单元用例试过新增与改了匹配文字的变异体，都以断言失败（`premut-r1.out`，不作为记录，判定以下面的检查为准）。

**检查**（串行队列任务 `11-sw-s11-fix-r1`）：
- 先跑导出与正文接口的用例（`r1-after/`）：196 个通过。
- 再跑 `MUT=mutants-t006s11fix-r1.py check.sh 225bce8f`（`check-225bce8f/`，2026-12-21T21:46Z–22:33Z）：ruff、ruff format、mypy 通过；全部用例 3236 个通过。
- 变异体 213 个全部被断言杀死：206 个跑了导出的单元用例与接口的 Markdown 用例（163 个），7 个跑了正文接口的用例（37 个）。跑完工作树是干净的。
- 本单元的 5 个：前三个与最后一个被新用例杀死；“两遍各自重取、重移标记”被计数器杀死（`assert 34999 <= (4 * 5000)`）。

原始结果的 SHA-256（`reports/runtime/t006s11-fix/r1-hashes.txt`）：

```
c0dcf3316bbdc4f701a5c44176d816f454b845c22ed72333a105d825ba5bd9cd  mutants-t006s11fix-r1.py
dfe7803f319a6ff1a8b6b9b1afcfa0a1cb9fe87225633a2e76aa6edc0ae09ed8  premut-r1.out
7a9c16858971863c11d93caadd3bac364d1c46e64d3ac1a3d3c8b76937c7da60  c01b/probe.py
3533e550b22591af4c738f192b07d141216cc771581fb82c63b2f6e86198a702  c01b/probe.out
972b2804ba0132fada8b4481a402f0aa78144095652cecd7224f4289ec3deba1  c01b/controls.py
fadfaafc8582b683a410a720dd6a0268e39b741b83b85a0ac55e33512be81ebc  c01b/controls.out
067a386513ce703b2950be1415c5f277011b7c20843bb84eeead9baa74b3f34b  r1-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r1-repro.log
7f7dcc9c3c9843758742e48bd8296cb40584f0ac88e4a999cd189f41dd57c826  r1-repro/before.out
e3b8f8d9f2588bcadbb75191f9cab56d2c3f8b9208b25fb53a9c27128a82aa22  r1-repro/before.result
03619e92dfcc4d345bbf90aa2dfbaedb4a76a40be36f012930d019cfc8e474d1  r1-repro/exits.txt
f198f1c7557764343df8cadf74e56dcd02a12be5069fdae90f5505eeae7c531d  r1-repro/tree.txt
05088276b053a615d23094bac52b6a07ffa14942f6a0b1165e0df3d54ee2bd2f  r1-contrast.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r1-contrast.log
b42fa5ac20caeb069e3932bd8813ebac77c7a478966a8ce24cf7e152c97f4930  r1-contrast/contrast.out
f6f0d6b4f5d01bcce163f6d8f470b5cee800e0481f4a310c11ca966704d81211  r1-after/after.out
46af4b376b32c8c9e0e9752bbf92688733def4b3cffbfc8f77776ea6e5da4fa0  r1-after/after.result
b7caa302202addafda8ea14691d8f60e7137c39a7ef29b69eb30fa78babba1c6  r1-after/exits.txt
861bd94c72754e160a725f5eaa357f997a07cf27dc213e32a54650e68c7d5079  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-225bce8f.log
5d2aa67505bb6e3c2fde23d8bf3b1e6e77aa30ec2f5355d55d5adea023de7c32  check-225bce8f/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-225bce8f/format.out
5d0e5756f898311e3c8977134a9f5651f4a03c850022364f10d1093d0e3dc9fa  check-225bce8f/format.result
f83905761c756dce790ef74cbaf8a45da1636d2b1d890a9792be7e05ade8a7a2  check-225bce8f/head.txt
70dcb5e989220711f382f7bad70044c8c59ed307ad2d9911e680e6c7a0b4506f  check-225bce8f/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-225bce8f/mutants.out
a42a4a1b2c6a4306b2b9efb9f7fcef8b028355c54dbf9cfe55dd05fb85f69b50  check-225bce8f/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-225bce8f/mypy.out
f001572a8169853b575ebf29eab18ebc75df672c2c8208baa170b48c28870efd  check-225bce8f/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-225bce8f/ruff.out
32d44bba7f3cb51e054455689a3570c6e1634f157fc8d7febee0e5a88a5c786b  check-225bce8f/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-225bce8f/status-after.txt
69174dea796507fddb4c589b085f218070cf3a8309ff1cb28c365c16937db19a  check-225bce8f/tests.out
7a0fdc5693da21bf69a9d289eee139f54c8c0f67a947301d3fc27036ae9ca6e1  check-225bce8f/tests.result
d10e3fda04ac934053ebbfb693b1c1c71a066c05030167280c4fe07263fb5265  ../queue-s9/11-sw-s11-fix-r1.sh.done
439988cc17b54892dd0115dce2ba3f781424ed0622c3a69c87e3e747c148478f  ../queue-s9/11-sw-s11-fix-r1.log
```

## 修复单元审核第 1 轮（2026-12-21）

`reports/runtime/t006s11-fix/review-r1.sh 18177df5`：
- 审 `bd5ef58a..18177df5`，即本单元的 `9b36ed95`、`225bce8f` 与上一节记录；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-fix/review-r1/`，从工作树里的 `codex-review-20261221T223541Z-r1.XQInCW/` 原样复制。

结论 changes_requested：0 高 1 中 1 低，没有跟进项。高、中合计 1，本单元第 1 轮，不通过，做第 2 轮（至多 3 轮）。两条都成立，各自先对照代码核实过：

| 编号 | 级别 | 问题 | 本机核实 | 修复 |
|---|---|---|---|---|
| R1-01 | 中 | 要靠第二遍（GFM 实际写的格子）才判成 HTML 的新用例，都只在格子开头有空白。把第二遍的范围从 `(lo, hi)` 改到文字末尾 `(lo, len(text))`，新用例全部通过。Codex 的反例：`ab`、换行、`c`、回车换行上 `[0,5)` 的删除、`[1,6)` 的链接、`[1,4)` 的公式（TeX `[x]`）与代码：整格写时链接与删除交叉，不写；去掉末尾的回车换行以后链接在删除里，公式只写文字，跨行的代码写了出来 | `reports/runtime/t006s11-fix/r1-verify/probe.py`（输出在 `probe.out`）。`18177df5` 上，末尾是回车换行或空格时都写成 HTML（`<del>a$[x]$</del><br>`、`<del>a$[x]$</del> `）。把第二遍取到文字末尾（在内存里改）以后都写成 GFM 的 `` ~~a[`b c`](https://e.org)~~ ``，换行折成空格。TeX `x` 的对照两边都是 GFM | 新用例的参数加三个：末尾回车换行、末尾空格两例断言 HTML 的整张表，TeX `x` 的对照断言 GFM 的整张表；用例说明补上格子末尾。ADR-072 验收照此补 |
| R1-02 | 低 | ADR-072 本单元加的代价说两遍以后工作量仍随格的大小线性增长，不对：两遍都排序标记，每段代码的两端各在换行的位置里二分查找，随标记的数目 n 是 n log n。计数器只数读文字的字数，证明不了总工作量是线性的。上一节记录也照抄了这句 | 对照代码成立：`_cut` 排序，`_flat` 对每段代码 `bisect_left` 两次 | 代价改为：读文字的字数随格的大小线性增长，标记的排序与二分查找随标记的数目是 n log n，两遍各一次。docs/29 同步 |

**上一节记录的更正**：上一节写“代价里加一条：两种写法各走一遍，工作量仍随格的大小线性增长”。应为：读文字的字数随格的大小线性增长；标记的排序与二分查找随格里标记的数目是 n log n，两遍各一次（R1-02）。原文保持原样，以这里为准。

**修复的提交**：
- `4a9bfe66`：ADR-072 的代价（R1-02）与验收（R1-01）；docs/29；MANIFEST。
- `19d105b4`：`tests/unit/test_content_export.py`（R1-01 的三个参数与用例说明）。代码没有改。

**对照**（`reports/runtime/t006s11-fix/r2-contrast.sh 19d105b4`，`r2-contrast/contrast.out`，只跑单元用例，跑完复原）：
- “第二遍取到文字末尾”：在第 1 轮的用例（`18177df5` 的）上通过（159 个），被新用例以断言杀死（2 个失败）。是新用例补上的缺口。
- “第二遍从文字开头取”：两边都被 C-01 的用例以断言杀死。
- 前缀“R1-01”还选中了移植第 1 轮的旧变异体“R1-01 no ! escaped”，两边都被杀死，与本轮无关。

代码没有改，不做修复以前的复现。

**变异**（`reports/runtime/t006s11-fix/mutants-t006s11fix-r2.py`，215 个）：第 1 轮的 213 个照原样（本轮只改了用例与 ADR），加 R1-01 的两个（第二遍取到文字末尾、从文字开头取）。

**检查**（串行队列任务 `11-sz-s11-fix-r2`）：
- 先跑导出与正文接口的用例（`r2-after/`）：199 个通过。
- 再跑 `MUT=mutants-t006s11fix-r2.py check.sh 19d105b4`（`check-19d105b4/`，2026-12-21T23:03Z–23:49Z）：ruff、ruff format、mypy 通过；全部用例 3239 个通过。
- 变异体 215 个全部被断言杀死：208 个跑了导出的单元用例与接口的 Markdown 用例（166 个），7 个跑了正文接口的用例（37 个）。跑完工作树是干净的。
- R1-01 的两个：取到文字末尾的被末尾回车换行那一例杀死，从文字开头取的被 C-01 的原例杀死。

**审核没有核对的**：
- Codex 的环境是 Python 3.14.4、markdown-it-py 3.0.0，缺 bs4 与 Pydantic，没有跑锁定依赖下的用例与 PostgreSQL。
- 它在 `18177df5` 与 `bd5ef58a` 上跑过只读的内存探针（26,277 组单元格的差异检查与 82 个输出用例，用简化的块构造，没有经过 `canonical.checked`），输出只在它的会话里。
- `reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t006s11-fix/r2-hashes.txt`）：

```
def0eae185850db8c07cedeb6e7a318561e6d2454f24366790989a0aa8c8e361  review-r1/codex.log
59e1989f33aac78e60fcb7976c19fa15d5f19ceeec56852c9766ceb60f200bb2  review-r1/meta.txt
1bf8274e0932676cea509ca1d9c7e190704c41e21303bddb266745333f69ee22  review-r1/prompt.md
54904c62d7e31536b1d1336c784bef30034ffee49ef6d52c0b12abb5481360f0  review-r1/review.json
2cc74b0a4a37889dca55cf84986e9dd68433a412559ef28ddef55a8124102e51  review-r1.sh
df0640b72869408ad6c7272653ee1bce3b17f8e7664cd2c9234462a6d5931d7e  review-r1.out
48c73e6f92162c0b869d930dc19ad34d4bcaf3c286149460f3fa52a9ed349e1f  r1-verify/probe.py
0c730179c5cb5fe75469b15484b291eb3022cff584cc5c322d55791a74473669  r1-verify/probe.out
c3d18dd6cb12ce4b8c2c23154410f4c43c0bb2fbf298e9f458fb8c2559851959  mutants-t006s11fix-r2.py
6bfde61b29f6e3a50d270de5fb78fcb493c2efff8ca4d9f338a8c2908f812ee8  r2-contrast.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r2-contrast.log
570f60c9d7c4b94cd6e91e3580f5950fb41a1d68767dbcbfa4f9ab27c4eade11  r2-contrast/contrast.out
8a975e787203ef39147f5c217eaf5516d7af0906d213f8f5b43a0f5fd8723665  r2-after/after.out
7384906e2b82f3ad042f1aab058c23fee9faf587feaab1b749641ef94e5d8256  r2-after/after.result
180764ac9d924406ebcae558a6a93fd6f5a0a32070cb9897ff773d1f63c1640a  r2-after/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-19d105b4.log
0a281519ab464f626dbab7cb68e634309b3aa37c94919462dc5cf4c99f05c7d3  check-19d105b4/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-19d105b4/format.out
60a51f8f19045c9fc469ff7f698f0f979d43336a0ac8d0a5d698dab9e0b21fd5  check-19d105b4/format.result
2e03e54a47cf0749f244ff3c7613ea70cdeee4213fbc6db7104e81b6a68abfc7  check-19d105b4/head.txt
ca9916917dfe63b08984a37a2c33e1f3c62430112b4b8085415a99e480b74259  check-19d105b4/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-19d105b4/mutants.out
1438ceeacdd8afb8ae09597977a337693ca5dd429ee339426514bbd03aa927fd  check-19d105b4/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-19d105b4/mypy.out
494585834d5646f079bed5851a8d209d72a5abd0590d469187a56673d95185f9  check-19d105b4/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-19d105b4/ruff.out
1cae62f273b4d04036a6617fa8719d4b8202848bfa5156e0ca5f8eb0064cf4db  check-19d105b4/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-19d105b4/status-after.txt
8adf549f48ea11aa3a11b1bed673b3406fc7b47e07e4a1fa98fc481dedc3c6e4  check-19d105b4/tests.out
6e3281cf09dae7bef02cb6339b8a9d1edd0f0596a99caa5775855f9db38ebaf5  check-19d105b4/tests.result
37a64f58ff96ca1ec4b3e698712760d37c3c5c6e7e9dc7001bc5987fb51dbfcd  ../queue-s9/11-sz-s11-fix-r2.sh.done
eb83fbf272e4bb2b601397f020e15f726dfc1314d6b532b6bfeee384894e2300  ../queue-s9/11-sz-s11-fix-r2.log
```

## 修复单元审核第 2 轮（2026-12-21）

`reports/runtime/t006s11-fix/review-r2.sh fa4fee2a`：
- 审 `bd5ef58a..fa4fee2a`，重点是第 1 轮以后的 `4a9bfe66`、`19d105b4` 与上一节记录；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-fix/review-r2/`，从工作树里的 `codex-review-20261221T235029Z-r2.sQZzvC/` 原样复制。

结论 changes_requested：0 高 1 中 1 低，没有跟进项。高、中合计 1，两轮依次是 1、1。下一轮是本单元的第 3 轮，也是最后一轮：仍有高、中级问题就对第 3 轮的修复做收口复核，收口复核不通过就记 BLOCKED。两条都成立，各自先对照代码核实过：

| 编号 | 级别 | 问题 | 本机核实 | 修复 |
|---|---|---|---|---|
| R2-01 | 中 | 用例没有管住只有整格写法写出跨行代码的情形。把 `_flat` 改成整格只看首尾空白、去掉首尾空白的只看换行，有关的用例全部通过。Codex 的反例：`ab`、换行、`c`、空格上 `[0,4)` 的删除、`[1,5)` 的公式（TeX `x`）与 `[1,4)` 的代码。整格写时公式与删除交叉，不写，跨行的代码写了出来；去掉末尾的空格以后公式在删除里、包住代码。ADR-072 写明两种写法任一种写出来的代码放不进 GFM 的格子都写成 HTML，变更测试的要求也没有满足 | `reports/runtime/t006s11-fix/r2-verify/probe.py`（输出在 `probe.out`）。`fa4fee2a` 上，换行与回车换行两种都写成 HTML（`<del>a<pre><code>b&#10;c</code></pre></del> `，回车换行是 `b&#13;&#10;c`）。照 Codex 的改法（在内存里改）都写成 GFM 的 `~~a$x$~~`，跨行的代码丢了。代码里不跨行的对照两边都是 GFM | 新用例的参数加三个：换行、回车换行两例断言 HTML 的整张表，代码里是空格的对照断言 GFM 的整张表；用例说明补上这一种。ADR-072 验收照此补 |
| R2-02 | 低 | 第 1 轮的更正把换行位置的二分查找也算在标记的数目上。`bisect_left` 查的是格里换行的位置，个数由回车、换行决定，与标记数无关。上一节记录也照写了 | 对照代码成立：`_flat` 的 `breaks` 是格里回车、换行的位置 | 代价分开写：标记的排序随格里标记的数目 n 是 n log n；换行位置的二分查找随写出的代码段数 k 与格里换行的个数 b 是 k log b；两遍各一次。docs/29 同步 |

**上一节记录的更正**：上一节 R1-02 一行与“上一节记录的更正”一段都写标记的排序与二分查找随（格里）标记的数目是 n log n。应为：标记的排序随标记的数目是 n log n，换行位置的二分查找随写出的代码段数与格里换行的个数是 k log b（R2-02）。原文保持原样，以这里为准。

**修复的提交**：
- `79d453a0`：ADR-072 的代价（R2-02）与验收（R2-01）；docs/29；MANIFEST。
- `b37aa291`：`tests/unit/test_content_export.py`（R2-01 的三个参数与用例说明）。代码没有改。

**对照**（`reports/runtime/t006s11-fix/r3-contrast.sh b37aa291`，`r3-contrast/contrast.out`，只跑单元用例，跑完复原）：
- “整格只看首尾空白、去掉首尾空白的只看换行”：在第 2 轮以前的用例（`fa4fee2a` 的）上通过（162 个），被新用例以断言杀死（2 个失败）。是新用例补上的缺口。
- “整格只看换行”：两边都被 R8-01 的用例以断言杀死。
- 前缀“R2-01”还选中了移植第 2 轮的旧变异体“R2-01 an indent split on \n alone”，两边都被杀死，与本轮无关。

代码没有改，不做修复以前的复现。

**变异**（`reports/runtime/t006s11-fix/mutants-t006s11fix-r3.py`，217 个）：第 2 轮的 215 个照原样（本轮只改了用例与 ADR），加 R2-01 的两个（上面两种）。

**检查**（串行队列任务 `11-tb-s11-fix-r3`）：
- 先跑导出与正文接口的用例（`r3-after/`）：202 个通过。
- 再跑 `MUT=mutants-t006s11fix-r3.py check.sh b37aa291`（`check-b37aa291/`，2026-12-22T01:07Z–01:52Z）：ruff、ruff format、mypy 通过；全部用例 3242 个通过。
- 变异体 217 个全部被断言杀死：210 个跑了导出的单元用例与接口的 Markdown 用例（169 个），7 个跑了正文接口的用例（37 个）。跑完工作树是干净的。
- R2-01 的两个：“整格只看首尾空白、去掉首尾空白的只看换行”被本轮的换行那一例杀死；“整格只看换行”被 R8-01 的用例（`test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans`）杀死。

**审核没有核对的**：
- Codex 没有跑锁定依赖（Python 3.12）下的用例、静态检查与 PostgreSQL。
- 它的只读内存探针用 Python 3.14.4，简化了文档的构造，没有经过 `canonical.checked` 与 Markdown 读取器。
- 它没有确认现有的导入会做出反例里那样交叉的标记；这样的形状符合表格 attrs 开放的合同。
- `reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t006s11-fix/r3-hashes.txt`）：

```
37b271c3beba8e7718e7a8e2e20d948eb5353a917ab3bec8122315d34759070e  review-r2/codex.log
f97a402d5f9fd31bdead46384e3dcbd5ad40ca2e84f7922751568c9c8a6dfd90  review-r2/meta.txt
caa36bc563c4f84e95fff28751416f966424e5eef76297c8f9e416c1a5d9f57e  review-r2/prompt.md
15b7a8514015ab388f3346b05a09e5b7ba977e2f430f36ab3e62431728817488  review-r2/review.json
5c05b69b254d1f640bbefcf9b310260fe5a38983e162f91d58f8e0b5a8625d86  review-r2.sh
6fe597e2611f58c8030f20480a868bf4367984e848b309273b05c4687eb27120  review-r2.out
98abf3cebf67617554e30b54859d70dc99181774d94c523c3410ca19b71d21cb  r2-verify/probe.out
794ec0e31f9e726e4c8c9994f7edd7060ad25a202e8d1e151d3b204d6739d1c7  r2-verify/probe.py
924194307409d935349d8033126e30d35ee9ecc34882774113a9617686368415  mutants-t006s11fix-r3.py
1bcc03946dba2649575eae12309b99820dcb96d73e1a27befb85bbdcfae1ed21  r3-contrast.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r3-contrast.log
17bf9b2bc2cdcab0cc3e0fb75d3e5bd28108f717a4332d127dda9cf46d1641b2  r3-contrast/contrast.out
2d28ba39947003782ef4a6aa9cd85ea53c6c45e3fda77e4e51f06129b21d2032  r3-after/after.out
53d94c7dae1eea1ab1acd535a7a140360304096363ee1425292a0218fef64f55  r3-after/after.result
02e739e69e841aba31de8e1cf52ef51fca58bfaafbe58e887fe1e9d43d6615ae  r3-after/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b37aa291.log
99f847c9184d3a6a72245052f446f4331addb02bd717556b72c0641ab94b2ebe  check-b37aa291/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-b37aa291/format.out
4308eb0895ec9f849cc213020f2c8bc1a7dbe63d45829ecbe13a009d3efa73de  check-b37aa291/format.result
4a71d9d28a5993122b914e2818afee70ffd26c4964f8b0eed4d9a3e7dc55a361  check-b37aa291/head.txt
fdcc0bfd9a0d74cf807b90605036257bd239fd0077e0b92f42bc032c75fc8bca  check-b37aa291/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b37aa291/mutants.out
8bced183cd1c90e4882c239c976b5ab0fc7a51dd07226096edb9cfba430882ee  check-b37aa291/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-b37aa291/mypy.out
a6844c98704288bb45f6a149e10490e75a2a17158cba760f0216895a15494b9f  check-b37aa291/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-b37aa291/ruff.out
411e4b2d9e1029c87e757c377286aec756b5f6d5c569a8ca3a106490242783d7  check-b37aa291/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b37aa291/status-after.txt
07073458e2262d42215c89083018d487c8d048ea73855be34b2155460d5e1c0b  check-b37aa291/tests.out
36d9b6ec6452f5b76d9900dc570ead3a5f63bcebff8faac35cccf2999a176a89  check-b37aa291/tests.result
c18a9bd8a632dca7cce266416e3b77935d71c4dc84b35df2307a2e1c18ca54b8  ../queue-s9/11-tb-s11-fix-r3.sh.done
43927002498851fdaf9dfcef4ef275c4cd80f94cf1cc9f3b95d303e1753b49f8  ../queue-s9/11-tb-s11-fix-r3.log
```

## 修复单元审核第 3 轮（2026-12-21，本单元最后一轮）

`reports/runtime/t006s11-fix/review-r3.sh c3dfa24a`：
- 审 `bd5ef58a..c3dfa24a`，重点是第 2 轮以后的 `79d453a0`、`b37aa291` 与上一节记录；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-fix/review-r3/`，从工作树里的 `codex-review-20261222T015430Z-r3.V7ygKb/` 原样复制。

结论 changes_requested：0 高 1 中 1 低，1 条跟进。三轮的高、中合计依次是 1、1、1。本轮是本单元的最后一轮，修完以后只对本轮修复的差异（`c3dfa24a` 以后）做一次收口复核；收口复核不通过，第十一片的移植记为 BLOCKED。两条都成立，各自先核实过：

| 编号 | 级别 | 问题 | 本机核实 | 修复 |
|---|---|---|---|---|
| R3-01 | 中 | 新加的跨行用例里，一种写法写出跨行代码时，另一种写出的代码都是空的。把 `_flat` 改成只看两种写法里第一个写出代码的，现有用例全部通过。Codex 给了两个方向的反例（见右栏），ADR-072 变更测试的要求没有满足 | `reports/runtime/t006s11-fix/r3-verify/probe.py`（输出在 `probe.out`），在 `c3dfa24a` 的代码上跑。第一例：` ab`、换行、`c` 上 `[0,3)`、`[1,5)` 两段代码与 `[0,2)` 的公式（TeX `a`）。整格写时两段代码重叠，只写出前一段被公式切剩的 `b`；去掉开头的空白以后，两段都从同一处开始，写出长的那段，切剩的 `b`、换行、`c` 跨行。现在的代码写成 HTML（`$a$<code>b</code><br>c`）；只看整格的变异写成 GFM 的 `` $a$`b c` ``，换行丢了。第二例：`ab`、换行、`c`、空格上 `[0,4)` 的删除、`[2,5)` 的公式（TeX `x`）与 `[1,4)` 的代码。整格写时公式与删除交叉、不写，代码跨行；去掉末尾的空格以后公式在删除里，只写出它前面的 `b`。现在的代码写成 HTML；先看 GFM 的变异写成 GFM 的 `` ~~a`b`$x$~~ ``。回车换行同样。换行换成空格的对照，三种写法都是 GFM | 用例的参数加六个：两个方向各有换行、回车换行两例，断言 HTML 的整张表；各有一个换行换成空格的对照，断言 GFM 的整张表。用例说明补上这一种。ADR-072 验收照此补，docs/29 同步 |
| R3-02 | 低 | 上一节记录说“整格只看换行”被 R8-01 的用例 `test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans` 杀死。这个用例管首尾空白的断言来自 `73c081e2`，在 R8-01 修复以前的 `d8512949` 上也通过；R8-01 的专项参数在 `test_content_export.py` 第 1382–1384 行 | `git log -S` 与 `git merge-base --is-ancestor 73c081e2 d8512949` 成立。在 `d8512949` 的归档里，用它自己的 `backend` 跑这个用例，1 个通过。先确认过导入的确实是归档里的 `export.py`：第一次没设 `PYTHONPATH`，导入的是工作树里的，那次不算 | 见下面的更正 |

**上一节记录的更正**（R3-02）：上一节“对照”第二条“‘整格只看换行’：两边都被 R8-01 的用例以断言杀死”，与“检查”最后一条“‘整格只看换行’被 R8-01 的用例（`test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans`）杀死”，应为：
- 这个变异体在两边都被 13 个用例以断言杀死（`r3-contrast/contrast.out`）。
- `mutants.log` 记下的第一个是 `test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans`。它管首尾空白的断言是移植审核第 1 轮检查以后补的（`73c081e2`），不是 R8-01 的用例。
- R8-01 的专项参数在 `test_a_piece_of_cut_code_holds_the_white_space_its_code_held_at_a_cell_s_edge`，即“R8-01”注释下的三例。

原文保持原样，以这里为准。

**跟进项**（Codex 原话照录在 review.json）：已有的表格用例没有代码里单独一个回车的情形；把换行的位置改成只认换行符，它重放的 77 个用例仍通过。不在本单元的差异里，留待移到第九片定稿以后的审核。

**修复的提交**：
- `404cd223`：ADR-072 的验收（R3-01）、docs/29、MANIFEST。
- `654532c5`：`tests/unit/test_content_export.py`，R3-01 的六个参数与用例说明。代码没有改。

**对照**（`reports/runtime/t006s11-fix/r4-contrast.sh 654532c5`，`r4-contrast/contrast.out`）：只跑单元用例，跑完复原，树干净。
- “只看第一个写出代码的，先看整格”（Codex 的变异）：在本轮以前的用例（`c3dfa24a` 的）上通过（165 个）；被新用例以断言杀死，2 个失败。是新用例补上的缺口。
- “只看第一个写出代码的，先看 GFM 的写法”：在本轮以前的用例上就有 14 个以断言失败，旧用例已经管住它；新用例上 16 个失败，多出的两个是新加的第二个方向。
- 前缀“R3-01”还选中了移植第 3 轮的旧变异体“R3-01 no : at a line's start”，两边都被杀死，与本轮无关。

代码没有改，不做修复以前的复现。

**变异**（`reports/runtime/t006s11-fix/mutants-t006s11fix-r4.py`，219 个）：上一节的 217 个照原样（本轮只改了用例与 ADR），加 R3-01 的两个（上面两种）。

**检查**（串行队列任务 `11-td-s11-fix-r4`）：
- 先跑导出与正文接口的用例（`r4-after/`）：208 个通过。
- 再跑 `MUT=mutants-t006s11fix-r4.py check.sh 654532c5`（`check-654532c5/`，2026-12-22T03:14Z–04:00Z）：ruff、ruff format、mypy 通过；全部用例 3248 个通过。
- 变异体 219 个全部被断言杀死：212 个跑了导出的单元用例与接口的 Markdown 用例（175 个），7 个跑了正文接口的用例（37 个）。没有 OOM、超时、崩溃；跑完工作树是干净的。
- R3-01 的两个：“先看整格”被本轮新加的两例（换行、回车换行）以断言杀死；“先看 GFM 的写法”记下的第一个是 `test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans`，与对照里旧用例已经管住它一致。

**审核没有核对的**：
- Codex 没有跑锁定依赖（Python 3.12）下的用例、静态检查与 PostgreSQL 的接口用例。
- 它在 `c3dfa24a` 上跑过只读的内存探针：重放 77 个用例，比对 15,555 组单元格。文档用简化的方法构造，没有经过 `canonical.checked` 与 Markdown 读取器；输出只在它的会话里。
- `reports/runtime` 在它的读取范围之外。
- 它没有确认现有的导入器能不能产生反例里那样交叉的标记；表格的 attrs 合同允许这样的形状。

原始结果的 SHA-256（`reports/runtime/t006s11-fix/r4-hashes.txt`）：

```
d91564d35f61b562f1bf6e7800a2c7f245a60ac53cc4c0f3e539a2dd94778bc0  review-r3/codex.log
83762d3f33651a4ef972e963b388c441991e680bca7603ed760c8757335e60c6  review-r3/meta.txt
ae46bae1be2d5ab272c15e06d109834c83d857792abc40a9a67615fc14abd355  review-r3/prompt.md
d0f389a6f43d8dfa5840b383af08291197a1ed237de19a1164f713f10c0c5d3b  review-r3/review.json
0b9d48cc6323821f1bffec16088d261980ba268eab36a197498b423a9d9de4c9  review-r3.sh
941680b8c7a343e96648ae176efdd07cd770758522eec756d80441c56b197777  review-r3.out
c4e88212ec2619c220507f7e6ee84efa8624024bd703482130361d9b75baf898  r3-verify/probe.out
8f3c29db9c7856d8c1b5ec42fbb5d5fa020d3029dc8373db322a2d434d7fc135  r3-verify/probe.py
d030c21ac4e714502e19fc61916fd7c9319fed9e393dbfeae525a570932b8a9a  mutants-t006s11fix-r4.py
9ec12b9703ec38d22d87a685c5d191b40278b8a2d0540ad148fc2e6023291d30  r4-contrast.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  r4-contrast.log
e7b9e9873a4f1a48d65ba5d3faa4b560d182ad295fe350e856f9cc952cbc9a6b  r4-contrast/contrast.out
680e077cc106fc5118b276aba389d7c1b5f3aa6c545447e20c8f4674a7f98a1f  r4-after/after.out
c292f33b3d62f5c4dce36c2ffae8cbadd74a405d01e9ef8b8edd37692cbc77ff  r4-after/after.result
329c309f7c2f7a61548552ea1114acccae9ac8bed99ae0f813ce95fecdb475a5  r4-after/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-654532c5.log
15173718c3df2a92dbedd20862012490e792095b65047e05f296e257bae993ce  check-654532c5/exits.txt
c7a0bcb17dd5241a1dbb2b254c0354df368df4aaa0047285c2c961a709803a57  check-654532c5/format.out
efcc7cda200d5169e443197cb035b1f4788aa2ab1922f5f8c01398e8389d6577  check-654532c5/format.result
21c76f42237ec4909469beda48329c54693119dd6d203f614417f56d22fe471d  check-654532c5/head.txt
b46c0d7e48931152df2f556fac112fdc39d1116bb905eaebf4083dfa03416b57  check-654532c5/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-654532c5/mutants.out
4cead574c0fb346cba89703fb8ac4bed46cb81fd5d8d4119f91617ea98dc3e69  check-654532c5/mutants.result
a4be80670a49e40967d7663defa16bbef3d09cd6a5dbd3e7d61ae68cbaf7a2e4  check-654532c5/mypy.out
a6844c98704288bb45f6a149e10490e75a2a17158cba760f0216895a15494b9f  check-654532c5/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-654532c5/ruff.out
1ca623d03f8d28d62cc8829b4a3c8ed019e5c48844a6c947efe63656d20184d1  check-654532c5/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-654532c5/status-after.txt
3def3dbb7f987e897b0a84367c0709e6a7379d7e5bd5bd5260d4d66e6542696e  check-654532c5/tests.out
5ef317b8215130007f4640c868c7d33f4737cc578d318be7511ce31b2e2f4083  check-654532c5/tests.result
53116cdb9739ad116dece08d77938519375c441732c0cb58ccfc8eae54ff5770  ../queue-s9/11-td-s11-fix-r4.sh.done
53bf98b5ebc6ca75c73e2f4c4acc8dc84cafa7c408423d53685e14997b3c3779  ../queue-s9/11-td-s11-fix-r4.log
```

## 修复单元的收口复核（2026-12-21）：通过

`reports/runtime/t006s11-fix/review-closing.sh 14070374`：
- 只审第 3 轮以后的修复差异 `c3dfa24a..14070374`（`404cd223`、`654532c5` 与上一节记录）；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t006s11-fix/review-closing/`，从工作树里的 `codex-review-20261222T040226Z-rclosing.FbKWfk/` 原样复制。

结论 pass：0 高 0 中 0 低，1 条跟进。Codex 的说法：六组参数断言了完整的表格；两种错误的判断顺序，各有两个新加的用例拦住；ADR-072、用例说明与 R3-02 归属的更正，都与代码和提交历史一致；没有新增高、中级问题。

**跟进项**（Codex 原话照录在 review.json）：已有的表格用例仍没有代码里单独一个回车的情形，只认换行符的变异实现能通过它重放的相关用例。与第 3 轮的跟进相同，留待移到第九片定稿以后的审核。

**审核没有核对的**：
- `reports/runtime` 在它的读取范围之外，原始日志、哈希、3248 个用例与 219 个变异体的结果它没有自己核对；
- 它没有跑锁定依赖（Python 3.12）下的用例、静态检查与 PostgreSQL 的接口用例；
- 它的只读内存探针用 Python 3.14.4 与 markdown-it-py 3.0.0（不是锁定的 4.3.0），在 `14070374` 上退出码 0，输出只在它的会话里；六组输入经过 JSON Schema 校验，没有经过 `canonical.checked` 与应用的 Markdown 读取器。

**结论**：第十一片移植的收口复核两条（C-01 高、C-02 低）由本修复单元修好，三轮加收口复核通过，`.ai/state.json` 里第十一片的 BLOCKED 由本提交解除。之后与第十片一起移到第九片定稿 `7180f025` 上，做完整门禁，随 T006 图片与重试、Markdown 导出交付。

原始结果的 SHA-256（`reports/runtime/t006s11-fix/closing-hashes.txt`）：

```
3f52c29c56771b0fb2c965018fa8eaf282a149a4b25d929a473dac955201579c  review-closing/codex.log
4f1a80d136272d0108459e5f55adc1698066b146afcb30a6740a4fbb1668ad63  review-closing/meta.txt
499573f3bb461901b1715d4e1c6efd32a68ad7e774871c58a46b6bf7a46f12fa  review-closing/prompt.md
99ad176acd826d570b07b51782a4aadcec1404c0b12bbf9691d4a58b30cd37bb  review-closing/review.json
c3d3480b58f7c50bbe1e748dd3af21c36ed1767b556a4932ba88595baa911880  review-closing.sh
86ecf7dd28c3d9be22535ea1cf13710dacd8017163c48da8f7d8625578b558d4  review-closing.out
```
