# T007 第 8 片审核记录：模型的结构操作先核对、再应用，结果整份再核对（ADR-061）

本片叠在 T007 第 7 片 `agent/T007-short` 上（审核范围是相对它的三点差异），审核合同是 ADR-061 第 1–6 条，以及它引用的 docs/10 第 4 节、docs/36 第 4 节、docs/12 第 6 节、docs/05、`prompts/structure.md`、`contracts/structure_ops.schema.json`、ADR-054、ADR-056 第 10 条。

本片的改动：
- 合同（提交 `a56285c`）：ADR-061；docs/29 第四十三批；`MANIFEST.json`。
- 实现（提交 `7b6a789`，变异测试以后 `f848f62`）：
  - `backend/app/content/structure.py`（新，纯函数，不碰数据库与模型）：`parsed` 按合同严格读回复（`level` 照 JSON Schema 读数），是问的那个版本；`applied` 逐个核对、应用操作，只许点名给模型看过的块（给了时），结果整份再核对。
  - `tests/unit/test_content_structure.py`（新）：15 个测试、81 个用例。
  - 手写新增约 550 行，其中测试约 295 行，超过 400 行的建议值：核对与应用是一个不能再拆的单元（拆开以后任何一半都没有可验收的行为），测试占一半以上。

审核之前：`tests/unit` 与 `tests/contract` 1193 个通过（`-W error`）；ruff、mypy 通过；规格校验 docs、reference、design、manifest、db 五档 PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–7 片之后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s8.py`（SHA-256 `8b1ec5dfa41158b012ec2470cc8cebcb3bf29282fd6eba7e74f64f11e292311a`）：41 个变异体，每个去掉或削弱一条规则：
- 读回复：不比版本、比版本分大小写、各操作的条件（没有语言、多个块、没有层级字段、语言为 null）、允许别的字段、不严格的类型、语言标注只比开头、`level` 的整数读法（三个）；
- 逐个核对：没给模型看过的块、一个操作里重复、前面的操作点过名、给非代码块标语言、冻结块、只看块本身是否冻结、层级为 null、任何块都能做标题、合并一个段落、合并别的块、合并不相邻的、合并折叠了的；
- 应用：接口总加空格或从不加、标记不平移、后面段落的标记排到前面、合并掉的段落留着、不交回合并掉的编号、标题不设层级、折叠与建议排除互换（两个）、拒绝了的照样应用、不记点过名的块；
- 整份再核对：块覆盖、文字与冻结块、链接、规范 AST、不重算哈希、改动给的文档。

在分离的检出里各跑一次 `tests/unit/test_content_structure.py`（`-x -W error`）。

- `7b6a789`：日志 `t007s8-mutants-7b6a789.log`（SHA-256 `80b69ce9635a1e51d104de7e5c7167cfd7931f5f41a4fc7c062e645ba1afe8c0`）。未变异 80 个通过；38 个被杀，3 个不成立：
  - “比版本分大小写”活下来：没有测试用大写的版本号。补了测试（合同的 uuid 格式接受大写）。
  - “后面的标记排在前面”的前身是“合并以后不排序”：活下来，因为各段的标记本来有序，平移以后接在后面仍然有序，排序什么也不改。去掉了排序，标记照段落的顺序接上；变异体改为把标记倒过来。
  - “不严格的类型”：替换的字符串在文件里出现两次，没有应用；改为只替换模型的设置。
- `f848f62`：日志 `t007s8-mutants-f848f62.log`（SHA-256 `49b8c7c41019386220479e365e00a7b8cc0666fbcd31d8babd5332cf4f848876`）。未变异 81 个通过；41 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

本片只加了一个纯函数模块，与第 9 片（结构任务，用到它）一起跑门禁，见 `review-9.md`。


## 合入第 7 片审核以后的终版（审核之前）

第 7 片的审核在收口复核通过以后结束（`reports/evidence/T007/review-7.md`），它的终版 `392d7984` 由 `29e7261a` 合入本片。冲突只有两处：
- `docs/26_ADR.md`：保留第 7 片写好的 ADR-060 影响文件清单，ADR-061 接在后面；
- `MANIFEST.json`：重新生成。

合入以后，相对第 7 片只多了本片自己的文件：`backend/app/content/structure.py`、`tests/unit/test_content_structure.py`、`reports/evidence/T007/review-8.md`、ADR-061、docs/29 第四十三批与 `MANIFEST.json`。

### 审核之前的检查与变异测试

`29e7261a` 上（脚本 `reports/runtime/t007s8-merge/run-s8-premut.sh`，SHA-256 `51a92a700c7c9dd90f305a7a882bd2003e4e5623eea4d2cbcac7b28be21a2ba7`；输出 `run-s8-premut.out`，SHA-256 `a24f00853b6d727fe4b4e7f450f9a86a964bb12fb796edf3f9e63d4f2ec91094`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1902 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`validation/test_contracts.py::test_checkpoints_and_agent_state`）（`merge-check.out`，SHA-256 `2d407a1a9850d75b39c630cf6f830ad2e4f5753df5ca729f2937842d32893f64`）。
- 分离检出上本片的 41 个变异：都被杀；未变异 81 个通过（`t007s8-mutants-29e7261a.log`，SHA-256 `8b8629a347258f2b0092b8405e01bd9f34affb4e5cb1be2415aaf7ebd3a5e188`；脚本 `mutants-t007s8.py`，SHA-256 `8b1ec5dfa41158b012ec2470cc8cebcb3bf29282fd6eba7e74f64f11e292311a`）。
- 没有重跑 `tests/security`、`tests/integration` 与门禁 G1、G4。本片只加一个不碰数据库与模型的纯函数模块，没有别的代码引用它；这些在第 7 片终版的代码 `475f0bd4` 上刚跑过（`review-7.md` 第 7 轮以后的批次），`392d7984` 只改了文档。

第 1 轮审核的启动脚本 `reports/runtime/t007s8-merge/t007s8-r1.sh`，SHA-256 `fd19cc74f0ff68d77eaab961bbc42fa69cf2a15786f525ecd7df39e4c49a2ce2`。

## 第 1 轮

审核 `agent/T007-short...29e7261a`，用三点差异。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T180705Z-r1.Dmg5Jc` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s8-r1.json`，SHA-256 `506f9d8f084c22e6abe5f0828c4fcb54c31dae511e920d741600148aac36ff14`。

结论：要修改，2 高 3 中 0 低，没有跟进事项。5 条都先在 `29e7261a` 上核实，全部成立。

- **R1-01（高）合并带子块的段落会改变图文顺序或丢掉子树。**
  - 内容 schema 允许段落有子块，`_refused` 只看兄弟段落是否相邻。
  - 第一段带一张没有字的图片时，合并以后两段文字都排到图片前面，各项核对照样通过。
  - 第二段带图片时，删掉第二段会连同图片一起删掉，整份结果被拒绝，同一回复里合规的操作也作废。
  - 清洗自己不会写出带子块的段落（图片提到段落外面），但本模块接受任何通过核对的文档。
  - 修改：最后一段以外的段落有子块时，这个合并单独拒绝（`not_adjacent`，子块隔开了要接上的文字）。最后一段的子块整个移到第一段下，仍在全部文字之后；移交的是同一个列表，后面的操作还能找到它们。
- **R1-02（高）整份复核漏了 ADR-054 留给本片的数字、否定词、代码标识符检查。**
  - `fidelity.preserved` 去掉全部空白再比较，只改空白就把 `10 20` 接成 `1020`、`NOT IN` 接成 `NOTIN` 的结果照样通过。
  - 修改：整份复核另加两项：
    - 逐块核对文字：没有合并的块原样；别的段落合进来的段落，是各段文字依次接上，每个接口什么也不加或加一个空格。
    - 词序列（按 NFKC 归一以后连续的字母、数字、下划线，宽字符除外）按文档顺序不变。
  - 接口规则同时收紧：两边按 NFKC 归一以后都是宽字符才直接接，全角数字与拉丁字母加空格。原来全角数字合并以后会接成一个数（`１０２０`）。
- **R1-03（中）开放的 `marks` 属性能让应用过程抛出约定以外的错误。**
  - `attrs` 是开放对象。`marks: null`、链接没有 `href`、标记没有 `end` 时，抛出 `TypeError` 或 `KeyError`。
  - 结果树没法遍历时，`AST_INVALID` 原样传出。
  - 修改：行内标记只按清洗写出的样子读（`_marks`：列表；每个是对象，有类型；`start`、`end` 是不超出文字的非负整数，`end` 不在 `start` 之前；链接的地址是字符串）。读不了的，以及遍历、算哈希、核对结果时的任何 `Invalid`，都是 `CONTENT_REVIEW_REQUIRED`。`canonical.checked` 先于其余核对。
- **R1-04（中）块覆盖复核直接信任应用函数交回的已合并编号。**
  - `_apply` 删掉一个没有字的块，再把它的编号报成合并掉的，各项核对照样通过。
  - 修改：可以不在的块只从文档允许的 `merge_adjacent` 操作推出（第一个以后的编号）。`_apply` 不再交回编号，原有的变异“不交回合并掉的编号”因此套不上。
- **R1-05（中）严格读回复的用例漏了上限与类型。**
  - 数量的反例有 102 个操作，上限放宽到 101 照样通过；`evidence` 的类型与 1000 个字符、`reason` 的 500 个字符都没有反例。
  - 修改（只改用例）：合同每个上限与类型，用恰好在上限与超出一个的用例核对，合同自己的校验器读法相同。原来那个数量的反例改成正好 101 个。

修复以前在 `29e7261a` 上核实。脚本 `reports/runtime/t007s8-r1/before.py`，SHA-256 `9a9b6f5d4a1436ce3f4d4dde07bfd972cee961c4c3b269b085e873269824aff4`；输出 `before-fix.out`，SHA-256 `d5757a1ced1ec2484a3021909fe3afff4a3a12122d86fdc984c40f1686a5c539`。写入用例的 `tests.py`，SHA-256 `7f2bddccf30dd515621a9059e2a3a40934a6b7e36187e1c8a40b24e0d6f8a390`。归档的是修复时为 mypy 改过的版本，只改了两处类型标注：`edited` 里的 `# type: ignore[index]`，`labelled` 的参数改为 `Any`；核实时跑的是改之前的版本，行为相同。

1. 原来的用例对 R1-05 的 6 个缺口变异都照样通过（81 个）：
   - 操作数上限 101；
   - `reason` 501 个字符；
   - `evidence` 不限长度；
   - `evidence` 不限类型；
   - `language` 31 个字符；
   - 块编号 81 个字符。
2. 写入新用例以后，修复以前：
   - R1-01：8 个失败。末段带子块的合并都整个作废（`CONTENT_REVIEW_REQUIRED`）。首段带没有字的图片时合并照样应用（`[0, 1]`）；首段带有字的图片、中段带图片时都整个作废。
   - R1-02：6 个失败。只改空白的 4 种错误结果都被接受（DID NOT RAISE）；接口不加空格的合并被接受；全角数字接成 `共１０２０项`。
   - R1-03：8 个失败。抛出 `TypeError`、`KeyError` 的，没有报错的，以及结果树没法遍历时的 `AST_INVALID`。
   - R1-04：1 个失败，丢掉的分隔线被当成合并掉的接受了。
   - R1-05：21 个通过（只缺用例）。
3. 新用例对 R1-05 的 6 个缺口变异都失败（都被杀）。

修复（写入脚本 `fix.py`，SHA-256 `75b773cbf4785bcd1552cd11a38aed04f7d09855a9fa9d6be297157550b12b69`）：`structure.py` 的 `_wide`、`_marks`、`_words`、`_joined`、`_faithful`；ADR-061 第 2–4 条、代价与验收；docs/29 第四十三批。

随修复加的用例与整理（`fix-tests.py`，SHA-256 `c9b6b9d0fd8e1656023ae1d2599725feab8c277522e8ac48afb2522bf46a9b19`），护住修复自己的取舍：
- 移到第一段下的段落还能再合并（移交的是同一个列表）；
- 接口不加空格接上全角数字、接口加两个空格，结果都不要；
- 标记的 `end` 在 `start` 之前、偏移为负数、偏移是 `true`，结果都不要；
- `_apply` 不再交回编号，用例里替它的函数也不交回。

修复提交 `c22126ca`（`29e7261a..c22126ca`）。提交以前的检查（`precommit.out`，SHA-256 `f30aff7e37895d88b7c765667407b0a5786c0b794cf2f0316abfbe60e84381de`）：
- `tests/unit` 与 `tests/contract` 1952 个通过；
- mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；
- manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s8-r1.py`（SHA-256 `ce3934bef4af356f34756ac13ccebd86add9693248eb0ae162924dfd1ba30b87`，36 个）：
- R1-01 的 4 个；R1-02 的 6 个；R1-03 的 12 个；R1-04 的 2 个；R1-05 的 6 个缺口变异；
- 本片原有的变异里，6 个被本轮改写的代码移植过来：恒加空格、从不加空格、不核对块覆盖、不核对文字与冻结块、不核对链接、不做规范核对。

提交以前在工作树上先跑了一遍：第 1 轮的 36 个都被杀（`quick-mutants.log`，SHA-256 `e18a8636d8248dfd030fb4c68265b5126daf5ec5e469b9217fd676edae58b0f9`）。本片原有的 41 个里，34 个被杀，7 个套不上：6 个已移植，另 1 个是“不交回合并掉的编号”（`quick-s8.log`，SHA-256 `533a2a0f0c76aa958789290ef8dc91c5458f3eb85bec7a7685c86a303144e4a2`）。

第 1 轮以后的批次：`reports/runtime/t007s8-r1/run-s8r1.sh`（SHA-256 `68617b76599c7ca57e34b081d5bb3e470533cc0924a4b55c12332e6aa35a6e2f`）在 `c22126ca` 上。第 2 轮审核的启动脚本 `reports/runtime/t007s8-r1/t007s8-r2.sh`，SHA-256 `989222ac51ed629a9b7758478beb9fea5653eee50e56bc16c448cccca96c9f98`。

### 第 1 轮以后的检查与变异测试

`c22126ca` 上（输出 `reports/runtime/t007s8-r1/run-s8r1.out`，SHA-256 `6e008d6070fb53ca70dc47fba6496358c404444819125550366d22e92599cfbd`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1952 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r1-check.out`，SHA-256 `7e369eacc2fffb75f24904e8ba98d723596eb0e2fefb02abef80515aa1b93bf2`）。
- 分离检出上的变异：
  - 第 1 轮的 36 个：都被杀（`t007s8-r1-mutants-c22126ca.log`，SHA-256 `ac0e4c38a7860ea20bdc7247cbae69df5ad3c58d17a8c0a9e9661c910c1a32e6`）。
  - 本片原有的 41 个：34 个被杀，7 个套不上（6 个已移植进第 1 轮的脚本并被杀；“不交回合并掉的编号”对应的返回值已去掉）（`t007s8-mutants-c22126ca.log`，SHA-256 `d79a8bfd52a3ea2816646294360d0955bf3d4bd14b9f9c8bf71261ed1d0d45fd`）。

## 第 2 轮

审核 `agent/T007-short...c22126ca`，用三点差异，重点是第 1 轮的修复（`29e7261a..c22126ca`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T182713Z-r2.JWvWSE` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s8-r2.json`，SHA-256 `e9fc97126292120f76bfd7e9fd287587967c76d318c1883b23935324ed13c5af`。

结论：要修改，1 高 5 中 0 低，没有跟进事项。6 条都先在 `c22126ca` 上核实，全部成立。第 1 轮 5 条，本轮 6 条，比上一轮多；第 3 轮不少于 6 条就停审，做收口复核。

- **R2-01（高）应用或核对时的别的错误绕过了 `CONTENT_REVIEW_REQUIRED`。**
  - 约束只接住 `Invalid`。算哈希缺字段抛 `KeyError`，写不成 JSON 的值（无穷大、集合、落单的代理码位）抛 `ValueError` 或 `TypeError`。
  - 应用在约束外面：前一个操作弄坏了后一个操作点名的块（子块不是列表）时，核对后一个操作抛出的 `AST_INVALID` 原样传出。
  - 修改：复制、逐个核对与应用、算哈希、规范核对与整份复核都在同一个约束里。`Invalid`、`KeyError`、`IndexError`、`TypeError`、`ValueError`、`RecursionError` 都是 `CONTENT_REVIEW_REQUIRED`，别的错误（程序本身的毛病）照样抛出。
- **R2-02（中）合并以后链接挪到别的文字上、公式丢了或改了，整份复核照样通过。**
  - 原来只按文档顺序比较链接的地址：链接从 `[4,5)` 挪到 `[5,6)`、去掉或改掉一个公式标记都不会被发现。
  - 修改：逐块核对文字与行内标记（类型、位置，以及所带的全部内容：链接地址、MathML）。别的段落合进来的段落，按第 3 条的规则从原来各段重新推出（`_expected`）：接口两边都是宽字符或有一边是空的才什么也不加，否则加一个空格；各段的标记平移到它的文字现在开始的位置。链接映射的单独比较因此去掉（`_links`）。
- **R2-03（中）可以不在的块编号读的是应用以后还能被改的操作。**
  - 原来在全部应用以后，才从 `reply.operations` 读文档允许的合并。应用出错时，可能往操作的 `block_ids` 里加一个丢掉的块编号，块覆盖照样通过。
  - 修改：在核对通过、应用以前，把每个合并第一个以后的编号记成元组。
- **R2-04（中）词序列发现不了 `1` 与 `.5` 接成 `1.5`。**
  - 原来的逐块文字核对允许接口什么也不加；词把 `1.5` 读成 `1` 与 `5`，与原来一样。
  - 修改：
    - 逐块核对改为按规则重新推出的精确接口（见 R2-02），所以这样的合并在文字一项就不过；
    - 词把数字连同小数点、千分位算一个（`\d+(?:[.,]\d+)*`）。接口规则自己出错，把数字当成宽字符时，这一条仍能发现。
- **R2-05（中）逐块从正文编译正则，长驻的 worker 留下大量缓存。**
  - `_joined` 每个块编译一个由正文组成的模式，进入 `re` 模块的缓存。
  - 修改：只比较字符串（`_expected`），`_joined` 去掉，核对时不从正文编译任何模式。
- **R2-06（中）用例没有护住排除的段落不能合并与标题层级的上限。**
  - 把 `HIDDEN` 改成只有 `folded`、把层级上限改成 5，原来的用例都照样通过。
  - 修改（只改用例）：首段或后段折叠了、建议排除了的合并单独拒绝，别的操作照样应用；层级 `6`、`6.0` 与 `1` 照 schema 读。

修复以前在 `c22126ca` 上核实。脚本 `reports/runtime/t007s8-r2/before.py`，SHA-256 `ff6e154ca7c836dcca4edc0729f6f2f0bac24ac85cc053e6a19af793f7bd1e78`；输出 `before-fix.out`，SHA-256 `af237efc24eb3a35973797adbb091376c99dfcc60fc7d5087b11c5accd3f22af`。写入用例的 `tests.py`，SHA-256 `82f905bfb552864a43c34df60d7a4e5780178a92a4810f2d1ee4cee08766b162`。

1. 原来的用例对 R2-06 的 2 个缺口变异都照样通过（131 个）：`HIDDEN` 只有 `folded`；层级上限 5。
2. 写入新用例以后，修复以前：
   - R2-01：5 个失败。4 种算不了哈希的结果分别抛出 `KeyError`、`ValueError`、`TypeError`、`UnicodeEncodeError`；前一个操作弄坏后一个操作点名的块时传出 `AST_INVALID`。
   - R2-02：3 个失败（DID NOT RAISE）：链接挪到别的文字上、公式丢了、MathML 改了。改了标记类型的那一个原来就被拒绝（链接的地址列表变了），用例照样留着。
   - R2-03：1 个失败，丢了分隔线又把它加进合并操作的编号，被接受了。
   - R2-04：2 个失败：接口规则什么也不加时 `1` 与 `.5` 接成 `1.5` 被接受；把数字当成宽字符时也被接受。两个数字的那一个原来就被拒绝。
   - R2-05：1 个失败，拿走模块的 `re` 以后核对抛出 `AttributeError`。
   - R2-06：18 个通过（只缺用例）。
3. 新用例对 R2-06 的 2 个缺口变异都失败（都被杀）。

修复（写入脚本 `fix.py`，SHA-256 `2dcc87309239c68a0527ec13b2543da7db77534d5c67d52d76703b138d8c79fd`）：
- `structure.py`：`WORD`、`_words`、新的 `_expected`、`_faithful`、`applied`，去掉 `_links` 与 `_joined`；
- ADR-061 第 3 条（空文字一边什么也不加）、第 4 条与验收；
- docs/29 第四十三批。

随修复加的用例（`fix-tests.py`，SHA-256 `20e9e20d91efb86a9a44d3fd8e775a8de199aaafe3610c6336dc4337f20d27be`），护住修复自己的取舍：
- 应用操作时遇到约束接住的 5 种错误，结果都是 `CONTENT_REVIEW_REQUIRED`；
- 词：全角数字（按 NFKC 读）与千分位；
- 空文字的段落在最前面或后面合并，接口什么也不加；
- 核对自己推出接口：第 1 轮“接口加两个空格”的用例里替 `_joint` 的函数，改成只在两边都有文字时出错；原来那个在开头也多加，借用 `_joint` 的核对照样能发现，护不住这条；
- 行内标记：类型不是字符串、结束位置是 `true`、合并进来的段落标记是空字符串或空对象。最后两种在“标记不是列表也读”的变异下会随合并消失、结果被接受（见下面的探针）。

修复提交 `aee40721`（`c22126ca..aee40721`）。提交以前的检查（`precommit.out`，SHA-256 `ab3a4a553fbfef2c27801ee7b7b27ac7a94f514073c0b4a192ae2ab3bcc70088`）：
- `tests/unit` 与 `tests/contract` 1986 个通过；
- mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；
- manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s8-r2.py`（SHA-256 `3d579f1e98f2ed7d409ee9dde05c8fe9d409c2f18d2325a596ebfa74e1602063`，30 个）：
- R2-01 的 7 个（约束只接 `Invalid`、去掉每一种错误、应用移到约束外）；
- R2-02 的 5 个（不比标记、只比标记的类型与位置、标记不平移、先平移后加接口、不逐块核对）；
- R2-03 的 2 个（应用以后才记、每个操作都算合并）；
- R2-04 的 7 个（数字连小数点拆成两个词、千分位拆开、不核对词、核对借用 `_joint`、每个接口都加空格、空文字旁边加空格、最前面加空格）；
- R2-05 的 1 个（用正则匹配文字）；
- R2-06 的 4 个（排除的段落能合并、层级 6 不收、层级 7 收、层级 0 收）；
- 本片原有的 4 个移植过来：不核对冻结块与文字；以及三个所在的行因进了约束而多缩进一层的：不记点名过的块、拒绝的操作照样应用、合并时标记不平移。

提交以前在工作树上先跑了一遍：
- 第 2 轮的 30 个都被杀（`quick-mutants.log`，SHA-256 `d1e5c4f3e7b934b2f143d3448f090e066df1314f5c02b698b9ae14c35c200f8d`；当时 163 个用例，之后只加了用例）。
- 第 1 轮的 36 个：28 个被杀，7 个套不上（都已移植），1 个存活（`quick-r1.log`，SHA-256 `598cab9f268884a5ca9dd7443faef6534cc27b92cbc333be6f7add954ef2d16a`）。
  - 第一次跑时还有 5 个存活：
    - 词不按 NFKC 读、类型不是字符串也收、结束位置不查：随修复的用例补上；
    - 标记不是列表也读：起初以为等价，探针发现不是，补上用例；
    - 合并时直接读标记：等价。
  - 等价的那一个：核对时 `_expected` 用 `_marks` 重读原来每一段的标记，合并时读到的坏标记都在那里被拒绝。探针（`equivalent-probe.py`，SHA-256 `ac6d60311f56e858a3efc9e0ea8f1df738da78499db9c1d30577e258f57ecbb3`；输出 `equivalent-probe.out`，SHA-256 `21f21a190b56e81cebe605e05602692d48117d19d6db32be1e82e2e1e56a3539`）用 23 种清洗写不出的标记值，分别放在先合并、后合并、没合并的段落里：
    - 不变异时 69 种全是 `CONTENT_REVIEW_REQUIRED`；
    - 这个变异下也全是；
    - “标记不是列表也读”的变异下，后合并的段落标记是 `""` 或 `{}` 时结果被接受。这次探针跑在补用例以前。
- 本片原有的 41 个：32 个被杀，9 个套不上（7 个与第 1 轮相同；“合并时标记不平移”现在出现两次，“拒绝的操作照样应用”多缩进了一层，都已移植）（`quick-s8.log`，SHA-256 `9ffbc864783335f9f6cb40bbc9ba7192e1a87983c6d98985fb7b06efb0ce83f2`）。被杀的里面，“不记点名过的块”是因替换以后缩进错了、语法错误才失败的，不是要测的变异，已按新的缩进移植。

第 2 轮以后的批次：`reports/runtime/t007s8-r2/run-s8r2.sh`（SHA-256 `056b44b0b2a9b08ffe2d551400b881de193fc087594373235c4a3783d33e5c72`）在 `aee40721` 上。第 3 轮审核的启动脚本 `reports/runtime/t007s8-r2/t007s8-r3.sh`，SHA-256 `a264fe3d3675e283f4126aa80e36da5fdedcdef4b068bec45e9447fa4042a306`。

### 第 2 轮以后的检查与变异测试

`aee40721` 上（输出 `reports/runtime/t007s8-r2/run-s8r2.out`，SHA-256 `f5973111b1bcee76492bd0c027b2d240c164d53a65665defd9a1f8560f4abce3`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1986 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r2-check.out`，SHA-256 `2e4e00d81aadd0e5ee7a16748afe7b846dce5aedf3c3bd950b29d94df698804b`）。
- 分离检出上的变异：
  - 第 2 轮的 30 个：都被杀（`t007s8-r2-mutants-aee40721.log`，SHA-256 `a20ee4bd273f980bdb03472052e6767343047ef04d901805b6823421fa46c72b`）。
  - 第 1 轮的 36 个：28 个被杀，7 个套不上（都已移植进第 2 轮的脚本并被杀），1 个存活，就是探针证明等价的“合并时直接读标记”（`t007s8-r1-mutants-aee40721.log`，SHA-256 `6ad4e9a3eaab5cf20af40ca894b316a93747a02bd4e06c7c459d05fcc201cb7f`）。
  - 本片原有的 41 个：32 个被杀，9 个套不上（7 个与第 1 轮以后相同，2 个已移植进第 2 轮的脚本）；被杀的“不记点名过的块”是语法错误，已按新的缩进移植（`t007s8-mutants-aee40721.log`，SHA-256 `b286ff6e57ffcc547ce319451666cf009136767f52a7b3b21a2afc0d3ac3b741`）。

## 第 3 轮

审核 `agent/T007-short...aee40721`，用三点差异，重点是第 2 轮的修复（`c22126ca..aee40721`）。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T185133Z-r3.Iw6CB1` 里 `codex.log` 的 `model:` 行与 `meta.txt`。`review.json` 的副本是 `reports/runtime/t007-review/t007s8-r3.json`，SHA-256 `0ec6dac07723ce0e2fb99aa434a3804a4a6edf14c838215c0f4881d8389a2c40`。

结论：要修改，1 高 5 中 0 低，没有跟进事项。6 条都先在 `aee40721` 上核实，全部成立。高、中级条数依次是 5、6、6：第 3 轮不少于第 2 轮，第 2 轮不少于第 1 轮，按收敛检查停审。本轮的修复之后不再加轮，只对修复差异做收口复核。

- **R3-01（高）前一个操作弄坏后面合并点名的段落时，仍抛出约定以外的错误。**
  - 段落被移出原来的位置时，查位置的 `next` 抛 `StopIteration`；它的属性被改成 `None` 或列表时，读属性抛 `AttributeError`。这两种都不在约束接住的范围里。
  - 修改：按审核的建议，不放宽约束，改为明确检查：
    - 操作点名的块，属性不是对象时 `CONTENT_REVIEW_REQUIRED`；
    - 合并的第一段不在记下的位置时，同样 `CONTENT_REVIEW_REQUIRED`。
- **R3-02（中）以数字开头的分词会漏掉数字接上标识符、否定词。**
  - 原来的规则数字优先，`1e5`、`0xFF`、`1NOT`、`1_000` 都拆成两个词，与接上以前一样。
  - 修改：词是连续的字母、数字、下划线，夹在两个中间的小数点或逗号也算在内（`\w+(?:[.,]\w+)*`）。`obj.` 与 `method` 接成 `obj.method` 时也能发现。
- **R3-03（中）半角片假名被当成宽字符直接接上。**
  - `_wide` 只看 NFKC 以后的宽度。半角片假名写出来是 H，归一以后才是 W。ADR-061 第 3 条要求原字符与归一以后都是宽字符。
  - 修改：原字符不是 W 或 F 就不算宽字符；第 4 条的说法与第 3 条统一。
- **R3-04（中）内存里共用 `attrs` 的文档，会让操作改到没点名的块。**
  - `canonical.checked` 接受几个块共用同一个 `attrs` 对象，`deepcopy` 保留这种共用。只能点名 `b_1` 时，折叠 `b_1` 会把 `b_2` 也折叠起来，核对照样通过。
  - 修改：副本是文档的 JSON 读回来的，不留任何共享的对象。
- **R3-05（中）整份文档的两份词列表，峰值内存过高。**
  - 修改：只在合并的段落里比较词（原来各段的词依次，对合并后的词）。别的块文字整个相同，词也就相同；只折叠时一个词也不读。
- **R3-06（中）去掉单独的链接比较以后，没有只改链接地址的用例。**
  - 把比较里的 `href` 去掉，原来的用例照样通过。
  - 修改（只改用例）：只改地址时整个结果不要。没合并的块与合并移过来的链接各有一个用例。

修复以前在 `aee40721` 上核实。脚本 `reports/runtime/t007s8-r3/before.py`，SHA-256 `214f9ad333750b8a40337fb6116b0a86799fb535b5f8317808c0d8f72af3061d`；输出 `before-fix.out`，SHA-256 `6374310031ea9bee8baf5dfbac15b9cb77e09f6f7a0766a47b4152ee7d69c3a9`。写入用例的 `tests.py`，SHA-256 `ab760beff4ddaa6dc0cb87722d502038f0ccb4fbc44ec2b8ef214dea4a062dbb`。

1. 原来的用例对 R3-06 的缺口变异（比较标记时不看 `href`）照样通过（165 个）。
2. 写入新用例以后，修复以前：
   - R3-01：3 个失败：段落被移走时抛 `StopIteration`；属性是 `None` 或列表时抛 `AttributeError`。
   - R3-02：5 个失败（DID NOT RAISE）：`1` 与 `e5`、`0` 与 `xFF`、`1` 与 `NOT`、`1` 与 `_000`、`obj.` 与 `method` 在接口规则出错时接上，都被接受。原有的 4 个照样通过。
   - R3-03：1 个失败，半角片假名接成 `ｶﾀ`；全角的那一个照样通过。
   - R3-04：1 个失败，`b_2` 也被折叠了，哈希也变了。
   - R3-05：1 个失败，只折叠时也把 20 个块读了两遍（40 次）。
   - R3-06：6 个通过（只缺用例）。
3. 新用例对 R3-06 的缺口变异失败（2 个，被杀）。

修复（写入脚本 `fix.py`，SHA-256 `71d3265b02b5b07e6e77d280efc218bed2e450d9364b73cac036480547b60d74`）：
- `structure.py`：`WORD`、`_wide`、`_refused`、`_words`、`_faithful`、`applied` 的复制；
- ADR-061 第 3 条（副本不留共享的对象）、第 4 条（宽字符照第 3 条；只在合并的段落里比较词；后面的操作点名的块已不在原处或属性不是对象）与验收；
- docs/29 第四十三批。

本轮没有另加随修复的用例：修复自己的取舍都由上面的新用例护住（见下面的变异）。

修复提交 `0183a5c7`（`aee40721..0183a5c7`）。提交以前的检查（`precommit.out`，SHA-256 `dd1d67f3cc4cdd6404c51ca82c56ff7a80270a2a10a73721363faacf6a782246`）：
- `tests/unit` 与 `tests/contract` 2000 个通过；
- mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；
- manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s8-r3.py`（SHA-256 `711b52141da7f35de344f00b04cde888d602d0f97faf44d023b3d330ee92857c`，15 个）：
- R3-01 的 2 个：合并的位置不查、点名的块不查属性；
- R3-02 的 3 个：词照旧拆开、只有数字能越过点号、点号逗号断开词；
- R3-03 的 1 个：只看 NFKC 以后的宽度；
- R3-04 的 1 个：副本保留共享（`deepcopy`）；
- R3-05 的 1 个：每个块都读词；
- R3-06 的缺口变异；
- 移植的 6 个：
  - 第 2 轮的：应用移到约束外、不核对词、不核对冻结块与文字、不逐块核对文字与标记；
  - 第 1 轮的：词不按 NFKC 读；
  - 本片原有的：给的文档被改动（复制改成浅复制）。

  其中“不逐块核对文字与标记”在第 2 轮的脚本里还套得上，但替换以后连带去掉了新加的词核对（剩下的成了不会执行到的代码），所以按本轮的代码精确移植了一个。

提交以前在工作树上先跑了一遍：
- 第 3 轮的 15 个都被杀（`quick-mutants.log`，SHA-256 `c51e32484184579b843fc275c1cfba4efa9c12b05fd771587a2841216eff16e3`）。
- 第 2 轮的 30 个：26 个被杀，4 个套不上（都已移植）（`quick-r2.log`，SHA-256 `e051b9ee1f4291c8c1178b50e053e5e230c229df7d070c881e42575f0a77831d`）。
- 第 1 轮的 36 个：27 个被杀，8 个套不上（都已移植），1 个是第 2 轮探针证明等价的“合并时直接读标记”（`quick-r1.log`，SHA-256 `fb50caaa64e34ac068f726fe5411ca577a7b881ded456a81d3ef77da0bb52402`）。
- 本片原有的 41 个：31 个被杀，10 个套不上（都已移植）（`quick-s8.log`，SHA-256 `d49213093a68d99b68106fa248294ebbf5654e67208df1aa1e1d31b12e547a68`）。

第 3 轮以后的批次：`reports/runtime/t007s8-r3/run-s8r3.sh`（SHA-256 `eec0514c9c2831f67a55b3a9ab173eb71074d97b692b558e33bbc8eed30dc518`）在 `0183a5c7` 上。收口复核的启动脚本 `reports/runtime/t007s8-r3/t007s8-closing.sh`，SHA-256 `e921036510abd2918379302bea7a21b6c4ce6ecccc4190a230e83bc8bd6cf8aa`。

### 第 3 轮以后的检查与变异测试

`0183a5c7` 上（输出 `reports/runtime/t007s8-r3/run-s8r3.out`，SHA-256 `bb632ebf8b4e9536daff8b7f2356f9ae718d9d71596b1e1edd551709196bf106`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2000 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r3-check.out`，SHA-256 `97cb44ac81271160b900265388b9cfb12300bd5cd0edf9df65087ad2ba4e8698`）。
- 分离检出上的变异：
  - 第 3 轮的 15 个：都被杀（`t007s8-r3-mutants-0183a5c7.log`，SHA-256 `9b27fa7be415c0ec9f6ed8da40b375c40265fed7076859005dd305a3454ebd0a`）。
  - 第 2 轮的 30 个：26 个被杀，4 个套不上（都已移植进第 3 轮的脚本并被杀）（`t007s8-r2-mutants-0183a5c7.log`，SHA-256 `4def4f131f2e420cd4d99ab70896e4e44431ec8e19c64b2933b26710a83a2fea`）。
  - 第 1 轮的 36 个：27 个被杀，8 个套不上（都已移植），1 个是等价的“合并时直接读标记”（`t007s8-r1-mutants-0183a5c7.log`，SHA-256 `646568fc25ccc858000a1c07a18db45554a384ff63f89ad9adb940dbf079c43b`）。
  - 本片原有的 41 个：31 个被杀，10 个套不上（都已移植）（`t007s8-mutants-0183a5c7.log`，SHA-256 `af4cda1ded56327db08f95f18b41a5a7009379bf4a35da1493bd95d30b012ce9`）。

## 收口复核

只审第 3 轮的修复差异 `aee40721..0183a5c7`。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T190657Z-rclosing.sCS6Bm` 里 `codex.log` 的 `model:` 行与 `meta.txt`。启动脚本 `reports/runtime/t007s8-r3/t007s8-closing.sh`，SHA-256 `e921036510abd2918379302bea7a21b6c4ce6ecccc4190a230e83bc8bd6cf8aa`。`review.json` 的副本是 `reports/runtime/t007-review/t007s8-closing.json`，SHA-256 `aaed87c6b2ee86668041b116002311f7ba91a5cebaef3a1c0d1d9ab50341a217`。

结论：**通过**，0 高 0 中 0 低。原话：“可以合并。R3-01 至 R3-06 的修复符合指定范围，未发现新增的高、中级缺陷。”

没有核查的（审核自己写明）：
- 审核环境是 Python 3.14，没有项目要求的 Python 3.12 与 Pydantic，没有跑完整的 pytest；相关纯函数在两个提交上做了只读的内存对照。这些用例在提交以前的检查与第 3 轮以后的批次里跑过。
- 没有审查修复范围以外的实现、数据库与模型集成。

跟进 1 条：前一个操作出错，把要合并的第二段挪到第一段的子块下、文档顺序不变时，这个合并被拒绝（`not_adjacent`），整份复核照样通过（块覆盖只看文档顺序）；正常操作没有这样的路径。ADR-061 第 4 条“后面的操作点名的块已不在原来的位置”比实际的检查（合并的第一段在不在记下的位置）宽。

收口复核以后只改文档（写入脚本 `reports/runtime/t007s8-r3/closing-docs.py`，SHA-256 `1e9a0b609847f2bd9023255f0f9b03c30f9f5b005babfea7553c1b0a0fe8bbe0`）：
- ADR-061 第 4 条改为“后面的合并点名的第一段已不在记下的位置”，与检查一致；
- ADR-061 代价补一条：块覆盖按文档顺序核对，不核对每个块的父块，应用出错时这样的移动发现不了。

后续待办：块覆盖可以另核对每个块的父块（合并只把最后一段的子块整个交给第一段），交给本片以后动到结构核对的任务；代码要改时重新审核。

第 8 片的审核到此结束：第 1–3 轮的高、中级是 5、6、6，第 3 轮停审，收口复核通过；没有误报。修复带进来的新问题有 5 条，都由后一轮发现并已修复：
- 第 2 轮的 R2-04、R2-05 出自第 1 轮的修复（`_joined` 允许接口什么也不加，逐块从正文编译正则）；
- 第 3 轮的 R3-02 出自第 2 轮的词规则；R3-03、R3-05 出自第 1 轮的修复（`_wide` 只看归一以后的宽度，整份文档的词列表）。

本片叠在第 7 片（`agent/T007-short`，审核已完成）上，第 7 片又叠在 BLOCKED 的第 6 片与更下面的 T007 第 1–3、5 片、T006 第 4 片上，所以本片的 PR 要等它们处理完；ADR-061 改了 `docs/26_ADR.md`，按合并分级由人合并。
