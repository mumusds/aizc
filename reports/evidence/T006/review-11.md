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
