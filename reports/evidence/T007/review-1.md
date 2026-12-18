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

## 第 3 轮

审核 `541f4b38...a5abfa2b`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-r3.json`（审核目录 `codex-review-20261212T013932Z-r3.AU1GWW` 里 `review.json` 的副本，SHA-256 `8ecaf643d0b885b7d39bc46263a231291d0464888e4b4e9b9d12077bced06f3c`）：要修改，0 高 4 中 1 低，一条跟进（重提第 2 轮的两条）。5 条都核实成立。高、中级 4 条，与第 2 轮相同，没有减少（第一轮没减少）。

- **R3-01（中）`checked` 交回的模型按默认导出会补上 null，版本哈希随之改变。** 核实：`checked` 交回 pydantic 的 `Document`，`model_dump()` 给省略的 `source.author`、`source.published_at`、`origin.page` 补 null，固定样例的版本哈希从 `ab41bdb9…` 变成别的值；按输入算哈希、按交回的值写库的调用方，读回来就对不上。后面的分片（`extracting.py`、`structure.py`、`imaging.py`、`markdowning.py`、`converting.py`）现在都不用交回的值，是潜在的隐患。修改：`checked` 原样交回它收到的那一份文档（同一个对象，一处不改），模型只用来校验；ADR-054 第 1 条写明。用例：固定样例交回的就是它自己；可选字段省略与写 null 两种，交回的是同一个对象、内容不变、哈希不变；往返用例存的是 `checked` 交回的那一份，也分省略与 null 两种。
- **R3-02（中）开放属性里不是 JSON 自己的种类的值：算得出哈希，写库时失败，或抛出别的异常。** 核实：`_as_stored` 按 `Mapping` 认对象，嵌套的 `collections.UserDict` 算得出规范 JSON 与块哈希，写库用的 `json.dumps` 却抛 `TypeError`；浮点数的枚举（`float` 的子类）`is_integer()` 为真时 `repr` 是 `<Whole.ONE: 1.0>`，`Decimal` 抛 `InvalidOperation`（不是 `ValueError`），`checked` 接不住。修改：`_as_stored` 按确切的种类认（`type(value) is …`：键是文字的 `dict`、`list`、`str`、`int`、`float`、`bool`、null；`tuple` 当列表），别的一律 `TypeError`，`checked` 转成 `AST_INVALID`；ADR-054 第 4 条写明。用例：`UNWRITABLE` 加嵌套的 `UserDict`、整数值与带小数的浮点数枚举、文字的枚举。
- **R3-03（中）保真的用例分不出冻结块的丢失与合法的段落合并。** 核实：删去带文字的公式块的用例靠文字核对就发现了；把冻结哈希的比较改成逐对比较（`zip`），删去文字为空、内容在 `cells` 里的表格得到真；把文字核对改成逐块比较，现有用例都通过，却会拒绝把两段合成一段。修改：加用例：没有文字、内容在属性里的冻结表格删去或加上都不保真；两段按原来的顺序合成一段保真，换了顺序不保真。
- **R3-04（中）错误码的用例跟着实现的常量走。** 核实：断言都与 `canonical.INVALID` 等常量比较，五个常量改成同一个字符串也区分不出。修改：加用例，五种输入各自触发，`Invalid.code` 与 `str(Invalid)` 都等于 ADR-054 写出的字符串。
- **R3-05（低）ADR 说 jsonb 读回来没有小数部分的是整数，与第 2 轮的实测不符。** 核实：本机 PostgreSQL 17 上 `100.0` 读回来仍是 `100.0`（浮点数），`-0.0` 是 `0.0`。修改：ADR-054 第 4 条与 `_as_stored` 的说明改为：jsonb 存数的十进制值，读回来的写法可能变，驱动给出的可能是整数也可能是浮点数，规范 JSON 一律按十进制值写，没有小数部分的写成整数。

跟进：第 2 轮的两条（大写的 IPvFuture 标记、U+0000）照旧在所属的分片核对。另外，往上合并时要改的一处：本片第 1 轮去掉了 `canonical.DATE_TIME`，T007 第 3 片的 `content/extract.py` 从 `canonical` 导入它（`_published` 按旧的读法校验页面里的发布时间）；本片的修复合并上去时，`_published` 要改用 `app.api.schemas.moment_bound`，否则偏移 60 分钟这样的时间能过 `_published`、整篇被 `checked` 拒绝。这一处随第 3 片的合并做，在那一片的审核里核对。

修复以前的用例输出：`reports/runtime/t007-r3/before-r3-unit.out`（SHA-256 `8f8a16676d612be2e0154aeefd2c663844bc0ee853207c39f5aba9c35ea436d8`；`a5abfa2b` 上 7 个失败、141 个通过：R3-01 的 3 个（固定样例的用例改成了核对交回的对象）、R3-02 的 4 个，都失败在要核对的那一句上；R3-03、R3-04 的用例在修复以前就通过，由变异体证明）。补丁脚本在 `reports/runtime/t007-r3/`。

修复：`14d05c72`（手写的产品代码 `canonical.py` +24 −17，用例：单元 +64 −2，往返用例 +9 −4，ADR-054 改 3 行）。

## 第 4 轮

审核 `541f4b38...14d05c72`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-r4.json`（审核目录 `codex-review-20261212T014702Z-r4.EtxMW5` 里 `review.json` 的副本，SHA-256 `286f69685521372a6b5c8668a582126170a55623ab33240d3b8a7ac0429723a0`）：要修改，0 高 3 中 0 低，一条跟进（重提第 2 轮的两条）。3 条都核实成立。高、中级 3 条，比第 3 轮的 4 条少。

- **R4-01（中）开放属性里的元组照样通过。** 核实：第 3 轮的 `_as_stored` 把 `tuple` 当列表写，含元组的文档算得出与列表相同的哈希，`checked` 原样交回含元组的文档，与 ADR-054 第 4 条“只收 JSON 自己的种类”不符（JSON 没有元组）。第 3 轮修复时有意放过元组（写库的 `json.dumps` 也把它写成数组，哈希不会对不上），与它自己的说明不一致，算修复带进来的问题。修改：只收 `list`；ADR-054 第 4 条与验收写明。用例：`UNWRITABLE` 加元组；`canonical_json` 对元组、`UserDict`、浮点数与文字的枚举、字节串都抛 `TypeError`。
- **R4-02（中）文档与块不是 `dict` 时，先读字段再拒绝，读的时候就可能抛别的异常。** 核实：`checked` 对任何 `Mapping` 先调 `.get("blocks")`，`walk` 对块先调 `.get("children")`；`weakref.WeakKeyDictionary().get("blocks")` 抛 `TypeError`（文字不能弱引用），在转成固定错误码以前。修改：文档与块都要确实是 `dict`，否则不读任何字段，直接 `AST_INVALID`（`walk` 里子块的列表仍按 `isinstance(…, list)` 认：数读取次数的用例用列表的子类；列表的子类在规范 JSON 那一步照样被拒）；ADR-054 第 3 条写明。用例：`WeakKeyDictionary` 与 `UserDict` 作文档、作块，都是 `AST_INVALID`。
- **R4-03（中）合法的来源种类没有正例，去掉 `ai_generated` 也没有用例失败。** 核实：交给 `checked` 的来源都是固定样例的 `manual`；T007 要补建的生成文章的来源是 `ai_generated`。修改：加用例，按 `contracts/content.schema.json` 的 `source.kind` 列出的每一种来源，schema 与 `checked` 都收。

修复以前的用例输出：`reports/runtime/t007-r4/before-r4-unit.out`（SHA-256 `8be245b2c2b54b0451d3bf1a2241300cda9663177dc6be42d21ccc1874cffbe1`；`14d05c72` 上 4 个失败、157 个通过：R4-01 的 2 个、R4-02 的 2 个（`WeakKeyDictionary` 作文档、作块），都失败在要核对的那一句上；`UserDict` 的两个与来源的 7 个在修复以前就通过，由变异体证明）。补丁脚本在 `reports/runtime/t007-r4/`。

修复：`9478aab4`（手写的产品代码 `canonical.py` +8 −7，用例 +25，ADR-054 改 3 行）。

## 第 5 轮

审核 `541f4b38...9478aab4`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-r5.json`（审核目录 `codex-review-20261212T015209Z-r5.zr3Liw` 里 `review.json` 的副本，SHA-256 `bbf25786755166e085d1aabdffc2599f4835c6dd4d7acf5fe87b11c52b3a5c8a`）：要修改，0 高 3 中 0 低，两条跟进（第 2 轮的两条；这一叠合并 main 以后再核 docs 档的授权检查）。3 条都核实成立。高、中级 3 条，与第 4 轮相同，没有减少。

- **R5-01（中）列表的子类在认出种类以前就被读。** 核实：`checked` 用 `isinstance(blocks, list)`、`walk` 用 `isinstance(children, list)` 放过列表的子类，都在转成固定错误码以前经子类的迭代器读它；子类不让读（`__iter__` 抛 `TypeError`）时，调用方收到的是 `TypeError`。与 R4-02 同一类：第 4 轮只管了对象，没管数组，算第 4 轮修复没修全。修改：文档的 `blocks` 与块的 `children` 都要确实是 `list`，否则不读、`AST_INVALID`；`walk` 自己的参数照给的读（`checked` 给它的是文档自己的列表）。第 2 轮数读取次数的用例改为直接经 `walk` 读一个列表的子类（顶层）：一层一个迭代器，子块的读法与顶层相同。ADR-054 第 3 条与验收写明。用例：不让读的列表子类作 `blocks`、作 `children`，都是 `AST_INVALID`。
- **R5-02（中）冻结块的顺序分不出父块在前还是子块在前。** 核实：顺序的用例里冻结块都没有冻结的祖先，前序与后序得到同一个序列；改成后序，表格（文字为空）里的代码移到表格前面，冻结序列与文字都相同，`preserved` 为真。修改：加用例：表格里有代码时，`frozen` 依次是表格、代码的参考哈希；代码移到表格前面（文字相同）不保真。
- **R5-03（中）合法的块类型与图片状态没有正例。** 核实：`checked` 收过的块只有固定样例的段落、代码、图片（`missing`）与几个用例里的标题、表格、列表、引用、`archived` 的图片；从 `Kind` 里去掉 `math`、`divider` 或 `footnote`，或从图片状态里去掉 `excluded`，没有用例失败（公式的用例只调哈希与保真）。修改：加用例，按 `contracts/content.schema.json` 列出的每一种块类型（带各自必需的属性）与每一种图片状态，schema 与 `checked` 都收。

修复以前的用例输出：`reports/runtime/t007-r5/before-r5-unit.out`（SHA-256 `8c266ff04f035d6d7a3ec0f91e584b550beca99a493372f75cccf9103f6f0df0`；`9478aab4` 上 2 个失败、175 个通过：R5-01 的 2 个，失败在要核对的那一句上；R5-02、R5-03 的用例在修复以前就通过，由变异体证明）。补丁脚本在 `reports/runtime/t007-r5/`。

修复：`26eb6bf3`（手写的产品代码 `canonical.py` +5 −5，用例 +63 −8，ADR-054 改 2 行）。

## 第 6 轮

审核 `541f4b38...26eb6bf3`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-r6.json`（审核目录 `codex-review-20261212T015842Z-r6.8diCpa` 里 `review.json` 的副本，SHA-256 `4ee63914c322b03d184304fd78e4a7facb8b50ce6e068da0df38b785135c6abc`）：要修改，0 高 3 中 0 低，两条跟进（第 2 轮的两条）。3 条都核实成立，都是用例的空白。高、中级 3 条，与第 5 轮相同：连续两轮（第 5、6 轮）没有减少，按停审规则本轮以后停审，修完本轮的 3 条，对修复的差异做一次收口复核。

- **R6-01（中）冻结表格里两个相邻的大整数算成同一个哈希，用例也通过。** 核实：数的用例只核对该相等的两种写法；把整数先转成浮点数再写的实现，现有用例都通过，表格单元格从 `9007199254740992` 改成 `9007199254740993` 时块哈希不变、`preserved` 为真。实现本身没有这个问题（整数照写）。修改：加用例：2 的 53 次方与它的下一个整数的规范 JSON 各是自己的全部数字；表格里只改这一位，块哈希、冻结哈希都变，`preserved` 为假。
- **R6-02（中）第 5 轮去掉了嵌套子块的读取次数核对。** 核实：第 5 轮以后只有直接交给 `walk` 的顶层列表数读取次数；`walk` 进子块以前先把整层子块读一遍（常量内存），顶层的计数与两个内存峰值的用例都照样通过。算第 5 轮修复带进来的问题（R5-01 要求子块是确实的 `list`，原来的嵌套计数用例随之改掉）。修改：加用例：两份文档到超限为止相同，一份在超限以后多一倍的块，`sys.settrace` 数 `walk` 执行的行数（计数，不是计时），两份相同，顶层与一个块下各一。读完整层再走的实现，行数随块数增加。
- **R6-03（中）开放属性的正例绕过了三种有专门属性的块。** 核实：带别的键的属性只在 `table` 上（它没有专门的属性模型）；交给 `checked` 的 `code`、`heading`、`image` 都只带各自声明的键；把 `_Attrs` 的 `extra` 从 `allow` 改成 `forbid`，用例照样通过，却会拒绝合同允许的文档。修改：加用例：三种块的属性除了必需的还带别的键，schema 与 `checked` 都收。

本轮只加用例，修改以前没有失败的用例可列；修复以后 `tests/unit/test_content_canonical.py` 183 个通过（`reports/runtime/t007-r6/after-r6-unit.out`，SHA-256 `c96debf0ef70bd01153ccdd805dce9d2e87780a59a7d371dda0c52a75806cda4`）。新用例能发现问题，由下面的变异体证明（“R6-01 整数先转成浮点数”“R6-02 子块先读一遍”“R6-02 顶层先读一遍”“R6-03 专门的属性不许别的键”）。

修复：`8c2962bd`（用例 +64，ADR-054 的验收 1 行）。

## 第 6 轮以后的检查与变异测试

检查（`8c2962bd`，`TECHVAULT_TEST_DATABASE_URL` 指向本机 PostgreSQL 17，`-W error`；输出 `reports/runtime/t007-r6/checks-8c2962bd.out`，SHA-256 `faa2c323991f0f25d6020c352b1ec21d6138b5c9bf6bcf5077a6c81c31c57435`）：`tests/integration/test_content_canonical_pg.py tests/unit/test_content_canonical.py` 185 个通过；`tests/unit tests/contract` 1018 个通过；ruff、格式通过；manifest、reference、design 档与 `gen_docs.py --check` 通过；docs 档仍是那 1 个授权内容的失败（见第 2 轮以后的检查）。mypy 报 2 个错：第 4、5 轮加的用例从 `SCHEMA.schema`（类型是 `bool | Mapping`）取下标。修改 `568fc4d2`：用例另读一份 schema 的字典（`CONTENT_SCHEMA`）；mypy 通过，本文件 183 个通过。这两处是第 4、5 轮的修复带进来的（只在类型检查上）。

变异测试：脚本 `reports/runtime/t007-mutants/mutants-t007s1-r6.py`（SHA-256 `7f260f7d34058fc9b60cb85f2cd476cdcb746e023a9b51cd8569480ed0c741d8`）：77 个，第 2 轮以后的 55 个（随第 3–5 轮的代码改了模式）加第 3 轮的 8 个（交回模型、任何映射、浮点数与文字的子类、冻结块逐对比较、文字逐块比较、两个错误码）、第 4 轮的 4 个（元组当列表、任何映射当文档、任何映射当块、没有生成文章的来源）、第 5 轮的 6 个（`blocks` 与 `children` 收列表的子类、`frozen` 与 `preserved` 按后序、没有公式块、没有 `excluded` 的图片）、第 6 轮的 4 个（整数先转成浮点数、子块先读一遍、顶层先读一遍、专门的属性不许别的键）。在 `568fc4d2` 的分离检出里各跑一次 `tests/unit/test_content_canonical.py`（`-x -W error`）：日志 `t007s1-mutants-568fc4d2.log`（SHA-256 `5f72e9e25a1cba3fafe03358e03db5dda27114b6a628855c67da1ea333bfd6a7`），未变异 183 个通过，77 个全部被杀。第 3–5 轮各自的脚本（`mutants-t007s1-r3.py` 至 `r5.py`）没有单独跑，它们的变异体都在第 6 轮的脚本里。

## 停审

各轮的高、中级：6、4、4、3、3、3（第 1 轮 1 条误报）。第 5、6 轮连续两轮没有减少，按停审规则第 6 轮以后不再开新的一轮，对第 6 轮的修复（`26eb6bf3..568fc4d2`：第 6 轮的用例、ADR-054 的验收与 mypy 的修改）做一次收口复核。

修复带进来的新问题：R4-01（第 3 轮有意放过元组，与它自己的说明不符）、R6-02（第 5 轮改掉了嵌套的读取计数）、mypy 的 2 处（第 4、5 轮的用例），共 4 条；R5-01 是第 4 轮没修全（只管了对象、没管数组），不算新问题。误报 1 条（R1-04）。

## 收口复核：不通过，BLOCKED

审核 `26eb6bf3..709e2eae` 的修复差异（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s1-closing.json`（审核目录 `codex-review-20261212T024437Z-rclosing.oImrAt` 里 `review.json` 的副本，SHA-256 `efffdb60cf8b5a70abb70dae00546db19648bea7bead1dff3bde1c072891bf37`）：要修改，0 高 2 中 0 低。它核对了 R6-01、R6-03 的用例有效，提交的行数、183 个单元用例与 77 个变异体的分项合计与记录相符。2 条都核实成立，都在第 6 轮加的 R6-02 的用例上：

- **CLOSE-01（中）先把整层子块扫一遍的实现仍能通过 R6-02 的用例。** 核实：用例只数 `walk` 自己的 Python 行事件；C 层的扫描（例如进子块以前 `None in block["children"]`）读完整个列表却不产生行事件，30,000 与 60,000 个子块的行数相同。这样的实现把超限以后的一个非法块（`None`）当成 `AST_INVALID`，而不是 `AST_LIMIT_EXCEEDED`，违反“超限就停”。纯粹读一遍、不看内容的扫描在普通列表上观察不到，看了内容的才有后果，用例应当从后果上核对。
- **CLOSE-02（中）行数探针关掉调用方已有的跟踪器。** 核实：`_lines_walked` 退出时无条件 `sys.settrace(None)`，在覆盖率工具或调试器下跑时，同一线程后面的用例不再被跟踪。

按停审规则收口复核不通过就记 BLOCKED，不再追加复核。建议的修改（没有做，要人决定是否连同复核一起做）：
1. CLOSE-01：加用例，在顶层与一个块下，第 20,001 个块以后放一个非法块（`None`、没有 `children` 的块），`checked` 仍是 `AST_LIMIT_EXCEEDED`；变异测试加“进子块以前 `None in children`”与“顶层先 `None in blocks`”两个变异体。
2. CLOSE-02：`_lines_walked` 进入时保存 `sys.gettrace()`，`finally` 里恢复它；或者在第 1 条的用例加上以后去掉行数探针（行数探针能发现的 Python 层扫描，第 1 条的用例在扫描看内容时也能发现）。

本片的结论：BLOCKED（第 1–6 轮的 23 条高、中级意见里 22 条成立、都已修复，1 条误报，收口复核的 2 条只涉及用例，产品代码 `canonical.py`、`fidelity.py` 在收口复核里没有新的意见）。

## 修复分支 `agent/T007-ast-fix`（CLOSE-01、CLOSE-02，2026-12-14）

按 BLOCKED 的标准处理办法（向人提议的 D4，还在等人回复）：修复分支从 `abc4a9cd` 开出，单独审核修复的差异，轮数上限照旧。只改了用例，`canonical.py` 没动。

**修复 `d8ce76e2`**：
- CLOSE-01：在顶层与一个块下，第 30,001 个兄弟位置放一个 `None`，`checked` 仍是 `AST_LIMIT_EXCEEDED`。
- CLOSE-02：`_lines_walked` 进入时保存线程已有的跟踪器，退出时放回去；另加一个用例，核对预先装好的跟踪器在探针退出以后仍收到事件。

证明（`reports/runtime/t007s1-fix/`，脚本 `mutants-t007s1-fix.py`，SHA-256 `5fcd38dd3cfa4d423fb38924b45dbbe4b20be461d4d313614a0bc5e3c844c476`）：
- 在 `abc4a9cd` 上，“先把整层扫一遍”（`None in blocks`、`None in children`）的 2 个变异体都存活（`gap-before.log`，SHA-256 `c321c20ed6d432cf7d8c1edc9e6f635b454bf6388edc11f9d8bd4037a685a1d9`）。
- 加上用例以后，这 2 个和“探针不放回跟踪器”共 3 个变异体都被杀（`mutants-fix.log`，SHA-256 `ce9b0bba7c80ff12c4e5a75596112ef665762d2aa30f2ca98405aaa9c3894726`）。
- `tests/unit tests/contract` 1021 个通过；ruff、格式、mypy 通过（`run-fix.out`，SHA-256 `ccc1e55b189ab59ccd150a51885c2d5105c9a7764a35925338a699f76e126fd9`）。

**第 1 轮**（`abc4a9cd..d8ce76e2`，xhigh，gpt-6.3-astra）：要修改，0 高 2 中 0 低。`reports/runtime/t007-review/t007s1fix-r1.json` 是审核目录 `codex-review-20261215T010436Z-r1.roNJHu` 里 `review.json` 的副本，SHA-256 `f6df09bd45424c8427a0c8d2763da39e517bc8abdf9870c2a6298bf5e01c4c39`。审核确认探针的恢复是对的，没有发现新的高级问题。2 条都核实成立：
- **R1-01（中）按比较扫描整层仍能通过。** `{} in children` 把整层读完，但末尾的 `None` 与空字典不相等，用例看不出来。修改：超限以后的位置另放一个“一比较就让用例失败”的块，与 `None` 一起作为参数。
- **R1-02（中）第一个超限的块本身非法时，用例分不出错误码的先后。** 修改：第 20,001 个块、第 20,000 个以后的子块、第 33 层的块各放一个 `None`，都应是 `AST_LIMIT_EXCEEDED`。
- 后续待办（不计入本轮）：既有的内存用例会关掉调用方已经开着的 tracemalloc，峰值也会把已有分配算进去。这是本片原来的用例，修复分支没有改它。

**第 1 轮的修复 `ae3817e4`**（只改用例），证明见 `reports/runtime/t007s1-fix/r1/`：
- 脚本：`tests_r1.py`（SHA-256 `e27b20d8529c70cfe723336d59be068ed18691cedf7f1d75bad5ef606fe43c78`）、`mutants-r1.py`（SHA-256 `e392cfca116e60e803cb60412d61f95049add253197bf1781bc39ad004c71146`）。
- 在 `d8ce76e2` 上，4 个缺口变异体都存活（`gap-before.log`，SHA-256 `3cbcd26e565a27955bc033e2a688acb971ef3193b17afddb88c63df10c56647d`）：
  - 顶层先 `{} in blocks`；
  - 进子块前 `{} in children`；
  - 超过块数以后先看块的类型；
  - 超过深度以后先看块的类型。
- 加上用例以后，这 4 个和修复前的 3 个共 7 个都被杀（`mutants-r1.log`，SHA-256 `dd46cc76cea76b9bc7154726f2ebe986aafea7ef51da10863080a85ef369567b`）。
- `tests/unit tests/contract` 1026 个通过；ruff、格式、mypy 通过（`run-r1.out`，SHA-256 `470c3a413bcf48e96abaf499245d5fa7ea24bad76fa0d785f56fd84457b1c38f`）。

**第 2 轮**（`abc4a9cd..1aa74f93`，xhigh，gpt-6.3-astra）：要修改，0 高 1 中 0 低（上一轮 2 条，减少）。`reports/runtime/t007-review/t007s1fix-r2.json` 是审核目录 `codex-review-20261215T014803Z-r2.XW1Pd5` 里 `review.json` 的副本，SHA-256 `dd87e0847c2c5fce23562e2154b1735b8019195b80987d91b0da3d932b83d1d3`。审核复现了 7 个变异体，核对了跟踪器的恢复，以及 1021、1026 两个用例数与提交一致。
- **R2-01（中）核实成立：第一个超限的位置只放了 `None`。** 把找环的检查挪到上限检查之前，或把“这一层读完了”的判断从 `is` 改成 `==`，用例都看不出来。修改：三个位置依次放 `None`、一比较就失败的块，有父块的两个位置再放父块自己；每种都应是 `AST_LIMIT_EXCEEDED`。
- 后续待办与上一轮相同（既有的内存用例与 tracemalloc），本轮不改。

**第 2 轮的修复 `5f69b946`**（只改用例），证明见 `reports/runtime/t007s1-fix/r2/`：
- 脚本：`tests_r2.py`（SHA-256 `0db5f303612092b503fd4beed7e569f728e0676c6895047006dac15b3c5770c6`）、`mutants-r2.py`（SHA-256 `d507267efad7d73b8e5c1bec33faf0177030a72134da54e236b7ec60aebf95f4`）。
- 在 `1aa74f93` 上，2 个缺口变异体都存活（`gap-before.log`，SHA-256 `1a73a59d221148ac8c725de46e9960c307f6342676797e4e08acd75c98a80efc`）。
- 加上用例以后，这 2 个与前两次的 7 个共 9 个都被杀（`mutants-r2.log`，SHA-256 `40f279d108b9b8bd450867f40767878774727352bc3d44bea37af74999357d6f`）。
- `tests/unit tests/contract` 1031 个通过；ruff、格式、mypy 通过（`run-r2.out`，SHA-256 `a598887683b75b14b64babde6f7aa956b8a93290cddfc6ff97015b63511c0d35`）。

**第 3 轮**（`abc4a9cd..76c5114c`，xhigh，gpt-6.3-astra）：要修改，0 高 1 中 0 低（上一轮 1 条，持平）。`reports/runtime/t007-review/t007s1fix-r3.json` 是审核目录 `codex-review-20261215T015610Z-r3.WpCIVF` 里 `review.json` 的副本，SHA-256 `32aef6cb291c10445c03845759ca658314c485b3b87ecbc030dfbf8ab76d13f3`。审核确认原有 9 类变异都能被拦住、跟踪器的恢复正确，1021、1026、1031 三个用例数与提交一致。
- **R3-01（中）核实成立：超限位置没有 `children` 非法的字典。** `None`、比较即失败的块都不是字典，父块自己的 `children` 又是合法的列表，所以把“字典的 `children` 不是列表”的检查挪到上限检查之前，用例看不出来。修改：`bad_block` 一处给出各种坏块，超限以后的兄弟位置与三个第一个超限的位置都加一个 `children=None` 的段落块，都应是 `AST_LIMIT_EXCEEDED`。
- 后续待办之一（不计入本轮，顺手补上）：第 555 行的行数比较在两边都是 0 时也成立，`checked` 先按整层的长度拒绝时看不出来；而这样一来，第一块就坏、长度超限的一层会从 `AST_INVALID` 变成 `AST_LIMIT_EXCEEDED`，与 ADR-054 第 3 条“一个一个地读块”不合。补了对照用例：顶层与一个块下，第一块是 `None` 或 `children=None`、后面再跟 30,000 个块，都应是 `AST_INVALID`。
- 后续待办之二与前两轮相同（既有的内存用例与 tracemalloc），本轮不改。

**第 3 轮的修复 `681a7a0c`**（只改用例），证明见 `reports/runtime/t007s1-fix/r3/`：
- 脚本：`tests_r3.py`（SHA-256 `f3191fce32dec6e6b042d57724387eff811d65149e0d0f8e35c9ab4e74bfa68e`）、`mutants-r3.py`（SHA-256 `7cc2ca5f03ec95edf95ae7beebe43996f30c76d75552d2861156d2d2e705a315`）、`run-r3.sh`（SHA-256 `6ce0c07ce018865562a2ef796a9317daf47a343d1872d1b121278806c2b0da4d`）。
- 在 `76c5114c` 上，3 个缺口变异体都存活（`gap-before.log`，SHA-256 `3a70768a968580c18d6fed665a411d63a3eee32ebc60fb389ceec62b45873c04`）：
  - 先看块的 `children` 再看上限（R3-01）；
  - 走之前先数顶层的长度；
  - 进子块前先数子块的长度。
- 加上用例以后，这 3 个与前几次的 9 个共 12 个都被杀（`mutants-r3.log`，SHA-256 `9fca64be37a6887f8977abb4de0cd83d904d3c9003e4f51091fee39577b4317f`）；`test_content_canonical.py` 由 196 个用例变成 205 个。
- `tests/unit tests/contract` 1040 个通过；ruff、格式、mypy 通过（`run-r3.out`，SHA-256 `564193def47f09d61fd4c975ee263f1aec894757933f35e61716fa43e61be262`）。
- 停审的判断：第 1 至 3 轮依次 2、1、1，第 4 轮还有高、中级问题时，按“连续两轮不减少”停审，做收口复核。

**第 4 轮**（`abc4a9cd..59a45422`，xhigh，gpt-6.3-astra）：要修改，0 高 2 中 0 低。`reports/runtime/t007-review/t007s1fix-r4.json` 是审核目录 `codex-review-20261215T025946Z-r4.KTzzfA` 里 `review.json` 的副本，SHA-256 `0b402e5c34346e6f3a181106d1faf4cbe0ff8509bbbff7f2dbc3ef6fe994cca0`。审核重建的 12 类变异都被拦住，各阶段的用例数（1018、1021、1026、1031、1040）与提交一致。2 条都核实成立：
- **R4-01（中）超限的用例都由同一层的叶块触发，漏了按文档顺序跨子树用完限额的情形。** 在整层里只扫到上限（`None in blocks[:MAX_BLOCKS]`）的变异能通过：两棵子树各 1 + 9,999 个块正好用完 20,000 个，第三个顶层元素是 `None` 时被提前判成 `AST_INVALID`；`[nested(33), None]` 同样。修改：新用例 `test_a_bad_block_after_a_subtree_that_goes_past_a_limit_is_never_looked_at`，顶层与一个块下，前面的子树用完块数或超过深度，后面的兄弟位置放各种坏块，都应是 `AST_LIMIT_EXCEEDED`。
- **R4-02（中）`children=None` 的哨兵看不出提前读取缺失的字段。** 所有坏的字典都有 `children` 键；把读 `block["children"]` 提前到上限之前、`KeyError` 时报 `AST_INVALID` 的变异能通过。修改：坏块里加一个根本没有 `children` 键的块，超限位置、超限以后的兄弟位置都用它，也加进“第一块就坏”的对照组（应是 `AST_INVALID`）。
- 后续待办与前几轮相同（既有的内存用例与 tracemalloc），本轮不改。

**第 4 轮的修复 `2eec8d84`**（只改用例），证明见 `reports/runtime/t007s1-fix/r4/`：
- 脚本：`tests_r4.py`（SHA-256 `0306ffb4df4827129ee037fcc3711d57989f643fd623c35c417e153bbb4703bd`）、`mutants-r4.py`（SHA-256 `2916543497414f673ecced4afc1cf5f6ee72ee8bea8cd55b3e87b9ac35497f50`）、`run-r4.sh`（SHA-256 `3f61004d757830136fa5ca110ea4269ad2b7cf09b5195d68197743c109020b9f`）。
- 在 `59a45422` 上，3 个缺口变异体都存活（`gap-before.log`，SHA-256 `53e21fd2ae7f7bbcb8fd619e1238a263cf2402ffb4bd9efcaa403f25df1f1005`）：顶层扫到上限；子块扫到剩下的限额（只在子块不超深度时）；在上限之前读块的 `children`。
- 加上用例以后，这 3 个与前几次的 12 个共 15 个都被杀（`mutants-r4.log`，SHA-256 `4dfd96e006ace6270bc2ea4e749de5d5911870947a7e5e25e148e38a7c55e205`）；`test_content_canonical.py` 由 205 个用例变成 228 个。
- `tests/unit tests/contract` 1063 个通过；格式、mypy 通过；ruff 在批次里报了 1 处（新用例注释里的乘号 `×`，RUF003），改成文字以后 ruff 通过、本文件 228 个通过；改动只在注释里，变异的结果不受影响，`tests_r4.py` 也同样改了，按它重做的文件与提交一致（`run-r4.out`，SHA-256 `1870a06c322da0ac460d4a7b216313fb35ee0a763021f727049966115289c1be`）。

**停审。** 第 2 至 4 轮依次 1、1、2，第 4 轮不少于第 3 轮、第 3 轮不少于第 2 轮，按收敛规则停审，对第 4 轮的修复差异（`59a45422..` 本节的提交）做收口复核，不算一轮。

**收口复核：通过**（`59a45422..07e219bb`，只审第 4 轮的修复差异，xhigh，gpt-6.3-astra，不算一轮）：0 高 0 中 0 低。`reports/runtime/t007-review/t007s1fix-closing.json` 是审核目录 `codex-review-20261215T031047Z-rclosing.IfklZi` 里 `review.json` 的副本，SHA-256 `a75b06a6d0995da555cbabc6e852119e3b384786b1bbef094969127835576028`。审核确认三个缺口变异体修复前都存活、修复后分别有 4、4、5 个用例失败；20,000 块与深度 33 的构造准确；没有 `children` 键的对照组有效；记录里的用例数、变异体数与停审判断与提交一致。后续待办仍是既有的内存用例与 tracemalloc（第 688–694 行），不在本分支改。

修复分支的结论：收口复核的 CLOSE-01、CLOSE-02 已修，修复差异的审核 4 轮（2、1、1、2 条中级，全部成立并修复）加一次收口复核通过。按向人提议的 D4，修复分支与第 1 片一起作为一个 PR 交付；第 1 片叠在 T006 第七片上，等 T006 那几片合并以后再开 PR。
