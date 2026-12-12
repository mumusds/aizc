# T007 第 1 片审核记录：Canonical AST 的校验、哈希与保真核对（ADR-054）

本片叠在 T006 第 7 片 `agent/T006-blocked-receipt` 上（审核范围是相对它的三点差异），审核合同是 ADR-054 第 1–5 条，以及它引用的 `contracts/content.schema.json`、docs/10 第 2、4、8 节、docs/36 第 2 节、`validation/reference.py` 的 `block_hash`、`frozen_hash`、`flatten_blocks`、`validate_preservation`。

本片的改动：
- 合同（提交 `1fa8ba5`）：ADR-054；docs/29 第三十六批；`MANIFEST.json`。
- 实现（提交 `2c87aa8`，变异测试以后 `2d87f56`）：新文件 `backend/app/content/__init__.py`、`canonical.py`（`checked`、`walk`、`block_hash`、`document_hash`、`canonical_json`）、`fidelity.py`（`frozen_hash`、`frozen`、`preserved`）；新测试 `tests/unit/test_content_canonical.py`。

审核之前：`tests/unit/test_content_canonical.py` 78 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；T006 第 4–7 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s1.py`：31 个变异体，每个去掉或削弱一条规则（模式整串匹配、深度与块数的界及其边界、循环、遍历子块、id 唯一、哈希核对、块哈希的范围、规范 JSON 的键排序、严格类型、不许别的字段、各类型块的属性、`language`/`caption` 不能是 null、`archived` 要有 `artifact_id`、三种格式、标题层级的范围、冻结块的范围与 `language` 例外、冻结属性、冻结块的顺序、文字核对、空白不算改动），在分离的检出里各跑一次 `tests/unit/test_content_canonical.py`（`-x -W error`）。

- `2c87aa8`：日志 `t007s1-mutants-2c87aa8.log`（SHA-256 `255123656540b4f8fe0d2cb8a738bb144bdd4534c408583b8ebfaf18fff501a0`）。未变异 72 个通过；31 个里 28 个被杀，3 个存活：
  - “不严格”（`strict=False`）：测试里没有能被宽松模式转换的值（例如写成文字的页码）。
  - “`caption` 可以是 null”：测试没有给 null 的说明。
  - “冻结块的顺序不算”：调换冻结块的测试同时改变了文字的顺序，文字核对先发现了。
- 修复 `2d87f56`：`REFUSED` 加上页码写成文字、`true`、`3.5`，作者不是文字，说明与 `alt` 是 null；新增两个文字相同、属性不同的表格调换顺序的用例。脚本不变。
- `2d87f56`：日志 `t007s1-mutants-2d87f56.log`（SHA-256 `9bd35f8e70b6e940c4541011417fb5a5a055d91d0ab7a34edae6c804e1ca830c`），脚本 SHA-256 `954bb7a972bbc59c251a05513f1264171dc36f59aa673487bc209b63b62abbf7`。未变异 78 个通过；31 个全部被杀。

## 第 1 轮

审核 `541f4b38...8b7305cc`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-r1.json`（审核目录 `codex-review-20261212T004109Z-r1.Yk9lCE` 里 `review.json` 的副本，SHA-256 `5afc206a91236a46fc393d8769c1fe18578cb72b58ca74a746cc6723dafcce43`）：要修改，2 高 4 中 0 低，没有跟进。5 条核实成立，1 条误报（R1-04）。

- **R1-01（高）来源地址与时间的格式比 RFC 宽，又拒了真有过的闰秒。** 核实：`_uri` 只看协议名，`https://e.org/a b`、`https://example.org/%GG` 都收（`app.links` 的 `absolute_uri` 都不收）；`_date_time` 收偏移 `+00:60`、拒 `2016-12-31T23:59:60Z`（`app.api.schemas` 的 `moment_bound` 正相反）。ADR-054 第 2 条要断言合同写出的格式，`uri` 与 `date-time` 是 RFC 3986 与 RFC 3339 的。修改：`_uri` 用 `absolute_uri`，`_date_time` 用 `moment_bound`，与仓库里已有的读法同一套；ADR-054 第 2 条与验收写明。用例：`FORMATS` 加带空格的、`%GG` 的地址，偏移 60 分钟的、不是闰秒的第 60 秒的时间；新的 `ALLOWED_FORMATS`：转义了的空格、`mailto:`、`urn:`、闰秒（UTC 与 -08:00 写的）、小写的 `t`、`z` 带小数。
- **R1-02（高）开放属性里写不成 JSON 的值：无穷大照样算出哈希，落单的代理码位抛出固定错误码以外的异常。** 核实：`json.loads("1e400")` 是无穷大，`canonical_json` 写出 `{"result":Infinity}`，按它算的块哈希通过核对；`"\ud800"` 让 `block_hash` 抛 `UnicodeEncodeError`，不是 `Invalid`。同一类的还有嵌套深到写不出的属性（`json.dumps` 抛 `RecursionError`），一起修。修改：`canonical_json` 加 `allow_nan=False`；`checked` 在模型校验以前先把整份文档写一遍规范 JSON，`ValueError`（pydantic 的 `ValidationError` 与 `UnicodeEncodeError` 都是）与 `RecursionError` 都是 `AST_INVALID`；ADR-054 第 4 条与验收写明。用例：嵌套的属性里有无穷大、负无穷大、NaN、落单的代理码位、十万层嵌套；标题与文字里有落单的代理码位（pydantic 本来就拒，作回归）；`canonical_json` 对三种非有限数抛 `ValueError`。
- **R1-03（中）遍历在核对块数以前就为整层的兄弟块分配栈。** 核实：`walk` 先为每个顶层块建一项，进父块时一次压入全部子块；一层一百万个块，要先建一百万项，才在第 20,001 个块报超限。修改：每层一个迭代器，一个一个地读，超限就停；祖先的循环核对不变；ADR-054 第 3 条写明。用例：同一个叶子块重复一百万次（在顶层与在一个块下各一）：`AST_LIMIT_EXCEEDED`，`tracemalloc` 的峰值小于每个兄弟块 8 字节。修复以前峰值 288,450,256 与 72,340,048 字节，修复以后 174,735 与 174,560 字节。
- **R1-04（中，误报）整数值的页码 `3.0` 被拒。** 核实：ADR-054 第 2 条的决定是“值不换类型”，括号里举了标题层级 `1.0` 的例子，页码 `3.0` 不收正是这一条，不是漏定；“代价”只写了层级，审核据此以为页码没定。处理：不放宽；第 2 条的括号与“代价”写明“标题层级与页码”，加用例：schema 收 `3.0`，`checked` 以 `AST_INVALID` 拒绝（修复以前就通过）。
- **R1-05（中）界的用例跟着实现的常量走。** 核实：两个用例用 `canonical.MAX_DEPTH`、`MAX_BLOCKS` 造输入，常量改成 31、19,999 也通过；块数的用例把子块分在四个父块下，去掉单个块的 `children` 最多 10,000 的限制，没有用例失败。修改：用例直接写合同的数：32 层收、33 层不收；两个列表各 9,999 项共 20,000 个块收、再多一个不收；顶层 20,000 个块收、20,001 个不收；一个块 10,000 个子块收，10,001 个（全树 10,002 个，在 2 万以内）schema 拒、`checked` 以 `AST_INVALID` 拒。
- **R1-06（中）哈希的用例漏得过字段，`frozen()` 恒为空也通过。** 核实：版本哈希的用例只改标题、块 id、来源种类；`frozen()` 唯一的直接断言是两次调用相等；公式的用例都改了非空白的文字，从 `FROZEN` 去掉 `math`，文字核对照样发现。修改：版本哈希按另一个程序算出的值固定（`jq -cS . fixtures/canonical_article.json | tr -d '\n' | sha256sum`，`ab41bdb9…`，与实现一致）；14 个部分（标题、语言、来源的种类、地址、作者、捕获时间，块的 id、文字、属性、哈希、origin 的 locator 与页码、子块，块的顺序）各改一处，哈希都变；`frozen()` 对嵌在列表项里的代码、嵌在引用里的公式与顶层的表格，返回按参考实现的 `frozen_hash` 写出的哈希序列，没有冻结块时是空列表；代码、公式、表格只改空白，公式、表格只改属性，`preserved` 都是假。

修复以前的用例输出：`reports/runtime/t007-r1/before-r1.out`（SHA-256 `7ca9d27f48a7a791af379b00ad9a039c43667dd59847d746b4fd7121a17ecfba`；`8b7305cc` 上 13 个失败、108 个通过）。失败的是 R1-01 的 5 个、R1-02 的 6 个、R1-03 的 2 个，都失败在要核对的那一句上。R1-05、R1-06 的新用例补的是用例的空白，在修复以前的实现上通过；它们能发现问题，由第 2 轮以后的变异测试证明（见“第 2 轮以后的变异测试”：第 1 轮的变异体也在里面）。补丁脚本 `tests-r1.py`、`fix-r1.py`、`adr-r1.py` 也在 `reports/runtime/t007-r1/`。

修复：`c4d9a576`（手写的产品代码 `canonical.py` +32 −24，用例 +192 −9，ADR-054 5 行）。修复以后 `tests/unit/test_content_canonical.py` 121 个通过（`-W error`），ruff 通过。

## 第 2 轮

审核 `541f4b38...a225c5a6`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-r2.json`（审核目录 `codex-review-20261212T005341Z-r2.LQLvtQ` 里 `review.json` 的副本，SHA-256 `c0e553450de45d6036b001a4c8b9a27c9f707b14c8225c07468c79765d0e3839`）：要修改，1 高 3 中 1 低，两条跟进。5 条都核实成立。

- **R2-01（高）版本哈希经 jsonb 存取以后对不上。** 核实：本机 PostgreSQL 17 上 `CAST('1e+20' AS jsonb)` 读回来是整数 `100000000000000000000`，`1e+300`、`1.7976931348623157e+308` 也是整数，`100.0` 仍是 `100.0`，`-0.0` 是 `0.0`；Python 的 `json.dumps` 把浮点数 `1e20` 写成 `1e+20`、把整数写成全部数字，于是同一个块存进去与读回来的块哈希不同。后面的分片按读回来的版本重算哈希（`agent/T007-structure-job` 的 `structuring.py` 第 203 行 `canonical.document_hash(read) == version.content_hash`），属性里有这样的数就会误判。修改：`canonical_json` 先按 jsonb 读回来的样子写数（`_as_stored`）：没有小数部分的浮点数写成它写出来的十进制的整数（`int(Decimal(repr(value)))`，不用 `int(value)`：`1e300` 的二进制值不是 10 的 300 次方，jsonb 存的是十进制的 `1e+300`），`-0.0` 写 `0`，别的数照写。块、冻结与版本的哈希都经过它。ADR-054 第 4 条写明，并写明与 `validation/reference.py` 的 `block_hash`、`frozen_hash` 的不同（只在没有小数部分的浮点数上；固定样例里没有，三个块的哈希不变）。用例：九对同一个数的两种写法（`1e20`、`1e300`、最大的浮点数、`100.0`、`1E2`、`-0.0`、`-0`、`1.5e-7`、`0.1` 与 jsonb 读回来的写法）规范 JSON、块哈希、冻结哈希都相同；有小数的数与真假值照写；新文件 `tests/integration/test_content_canonical_pg.py`：按正文版本的写法（`json.dumps` 以后 `CAST(:ast AS jsonb)`）存进 PostgreSQL 再读回来，数确实换了写法，`checked` 照样通过，版本、块与冻结的哈希都不变，`preserved` 为真。
- **R2-02（中）JSON 没有的值让 `checked` 抛出 `TypeError`。** 核实：属性里有字节串或集合，`json.dumps` 抛 `TypeError`，`checked` 只接 `ValueError` 与 `RecursionError`；键不是文字的对象被 `json.dumps` 默默写成文字键。修改：`_as_stored` 对键不是文字的对象抛 `TypeError`，`checked` 把 `TypeError` 也转成 `AST_INVALID`。用例：`UNWRITABLE` 加字节串、集合、键是数的对象。
- **R2-03（中）保真的用例漏过只改嵌套段落文字的情况。** 核实：容器的用例改的是父块的文字；把文字核对改成只读顶层，现有用例都通过。修改：加用例，引用与列表里的段落只改自己的文字，`preserved` 为假（`validation/test_reference.py` 的 `test_nested_paragraph_text_preservation`）。
- **R2-04（中）一百万兄弟块的用例只量内存，不管读到哪里。** 核实：先用常量内存读完所有兄弟块再报超限的实现，那两个用例照样通过。修改：加用例，兄弟块放在一个数读取次数的列表子类里（三万个）：顶层读到第 20,001 个、一个块下读到第 20,000 个子块就报 `AST_LIMIT_EXCEEDED`，不再往下读。
- **R2-05（低）第 1 轮的记录说由“下面的变异体”证明，却没有列出结果。** 核实：写记录时修复以后的变异测试还没跑（提取片的变异体整批占着机器）。修改：本轮修复以后跑一次包含第 1、2 轮的整批变异体（见下面“第 2 轮以后的变异测试”），第 1 轮那句改为指向它。

跟进（不在本片范围）：
- `app.links.absolute_uri` 只认小写的 IPvFuture 版本标记 `v`，RFC 3986 的 ABNF 不分大小写，`https://[V1.example]/doc` 应当收。这是 T001/T002 的链接校验，本片只是复用；记作那里的跟进，不在本片改。
- U+0000 能写进规范 JSON，PostgreSQL 的 jsonb 存不了。写正文版本的分片（`agent/T007-extract-job` 起）要处理；抽取在解析以前去掉了 HTML 里的 `\x00`（`content/extract.py`），ADR-039 在生成文章入库时处理过同一边界；结构操作与 `createContentVersion` 写进来的文字到那几片再核对。

修复以前的用例输出：`reports/runtime/t007-r2/before-r2-unit.out`（SHA-256 `7c7a651d98f53e9cb8051e0cc7344c9aac8879b91610ba650a68289686e8123c`；`a225c5a6` 上 9 个失败、129 个通过：R2-02 的 3 个、R2-01 的 6 个，都失败在要核对的那一句上；`-0`、`1.5e-7`、`0.1` 三对在修复以前就相同）；`reports/runtime/t007-r2/before-r2-pg.out`（SHA-256 `9aeae94540b431cb6f261f5c64f2fdc1bc1ccdda4de59194b7f5184fb28fa063`；新的往返用例放在 `a225c5a6` 的检出里跑：读回来的版本 `checked` 报 `AST_HASH_MISMATCH`）。R2-03、R2-04 的用例补的是用例的空白，在修复以前的实现上通过，由下面的变异体证明。补丁脚本 `tests-r2.py`、`fix-r2.py`、`adr-r2.py` 在 `reports/runtime/t007-r2/`。

修复：`682a332d`（手写的产品代码 `canonical.py` +30 −9；用例：单元 +66 −1，新的往返用例 55 行；ADR-054 改 4 行）。

修复以后的检查（`682a332d`，`TECHVAULT_TEST_DATABASE_URL` 指向本机 PostgreSQL 17，`-W error`）：`tests/integration/test_content_canonical_pg.py tests/unit/test_content_canonical.py` 139 个通过；`ruff check backend tests`、`ruff format --check backend tests`、`mypy` 通过；`verify.py` 的 manifest、reference、design 档通过，`gen_docs.py --check` 通过；docs 档 550 个通过、1 个失败：`validation/test_contracts.py::test_checkpoints_and_agent_state` 报“当前分支的授权内容与 origin/main 不同”。这一条不是本片带来的：main 上有人签名的 M1 批准提交（`04a1cdee`），本片的基 `agent/T006-blocked-receipt` 还没合并 main（T006 第 1–4 片已合并，第 5 片合并第 4 片时 ADR-050 冲突：第 4 片审核以后的修复还没合并进第 5–7 片，要在这一叠落地时依次合并），合并以后这一条就过。

## 第 2 轮以后的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s1-r2.py`（SHA-256 `2195971e3f4a055853de4e37e83f15e8065f73d2932630b3578275df260defc0`）：55 个变异体，审核以前的 31 个按新代码改写（遍历的界、地址与时间的校验换了写法，“没有真实日期”一条随 `moment_bound` 并进“时间不校验”），加第 1 轮的 17 个（地址只看协议名、时间按原来的读法、写出 NaN、不先写整份文档、不接 `RecursionError`、顶层与子块先摆出来、页码宽松、31 与 33 层、19,999 与 20,001 个块、子块不限 10,000、版本哈希漏掉语言、版本哈希只算块的载荷、`frozen` 恒为空、公式不冻结、代码不冻结）与第 2 轮的 7 个（数照 `json.dumps` 写、整数取二进制值、留下负零、不接 `TypeError`、不查键、只核对顶层的文字、超限以前读完其余的兄弟块）。第 1 轮的脚本 `mutants-t007s1-r1.py`（SHA-256 `cd37696e7ac15a744d4655d64dff6a680d9dd9f5c6132a44aee9421fc42046a4`）没有单独跑：它的 48 个都在第 2 轮的脚本里。在 `682a332d` 的分离检出里各跑一次 `tests/unit/test_content_canonical.py`（`-x -W error`）：日志 `t007s1-mutants-682a332d.log`（SHA-256 `08a7904b83adf6127ddf6f969cc0f6f2d284a534452e67073fc8202414376537`），未变异 138 个通过，55 个全部被杀。

第 1 轮：高、中级 6 条（5 条成立，1 条误报），修复带进来的新问题 0 条。第 2 轮：高、中级 4 条（都成立），低级 1 条，修复带进来的新问题 0 条（R2-01 在审核以前就有）。
