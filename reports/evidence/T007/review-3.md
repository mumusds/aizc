# T007 第 3 片审核记录：把网页清洗成正文块（ADR-056）

本片叠在 T007 第 2 片 `agent/T007-sandbox` 上（审核范围是相对它的三点差异），审核合同是 ADR-056 第 1–12 条，以及它引用的 docs/10 第 2、3、5、8 节、docs/19、ADR-054（Canonical AST 的界限）与 ADR-055（子进程）。

本片的改动：
- 合同（提交 `cbd3be7`）：ADR-056；docs/29 第三十八批；`MANIFEST.json`。
- 实现（提交 `109d302`、`a741064`、`a7d279a`，合入第 2 片 `7da07f8`，变异测试以后 `c8895f3`、`4c0c0a2`）：新文件 `backend/app/content/extract.py`（清洗规则）；`backend/app/content/child.py` 的入口 `page` 换成 `extract`；新测试 `tests/unit/test_content_extract.py`，`tests/security/test_content_sandbox.py` 加 `extract` 入口的用例。手写约 1000 行，其中测试约 500 行。

审核之前：两个测试文件 154 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；T006 第 4–7 片与 T007 第 1、2 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s3.py`：每个变异体去掉或削弱一条规则（树修成浏览器的样子与嵌套层数；每条删除规则、不记的标签、记录的上限与字数；正文的选择：article、main、role=main、链接文字不算、父元素的父元素算一半、没有得分时整页、不停在列表与段落上；块、空白折叠、换行、各种行内标记、标记两端的空白、外层在前；标题的级别与标记、引用、分隔线、列表的编号与项之间的内容；代码的原文、第一个换行、语言；图片的地址、懒加载、`srcset`、不收的协议、`figure` 的说明；推广折叠及其长度边界；id 的顺序、定位、标题、语言、作者、发布时间；各项界限；子进程的入口），在分离的检出里各跑一次两个测试文件（`-x -W error`）。

- `a7d279a`：日志 `t007s3-mutants-a7d279a.log`（SHA-256 `027d6833b0d5d23769c322b58d4754c363acb17c830cc23f94c345610004dbdd`）。未变异 140 个通过；118 个里 110 个被杀，8 个存活：不提高递归上限、尺寸是任何数字的图片都算跟踪像素、不认 `<main>`、不认 `role=main`、不去掉标记开头的空白、标题都是 1 级、标题丢掉标记、没有图片的 `figure` 也把说明挪到最后。七个是测试缺口；“不提高递归上限”查出一个实现缺口：块嵌套超过 AST 的 32 层时，子进程照样把整棵树写出来，要等父进程的 `canonical.checked` 才拒绝，而树深可达 DOM 的 1024 层（嵌套的 `<blockquote>`）。
- 修复 `c8895f3`：编号改用 `canonical.walk` 遍历，块嵌套超过 32 层在子进程里就是 `AST_LIMIT_EXCEEDED`，什么也不写出；补测试：够大的 `<main>`、`role=main` 胜过得分最高的父元素；两边都大于 1 像素的图片保留；标记开头的空白不算标记的；标题保留级别与标记；没有图片的 `figure` 的说明留在原处；块嵌套 33 层通过、34 层拒绝、DOM 上限以内的 1023 层拒绝（超过 Python 默认的递归上限）。脚本加“编号不按深度设限”。
- `c8895f3`：日志 `t007s3-mutants-c8895f3.log`（SHA-256 `6e1e79570da141fa3dd317597bc4ae6588574fc3b65aa2d32de7bd8fca6b4855`）。未变异 152 个通过；119 个里 117 个被杀：“id 按层次编号”没有套上（它改的那一行在修复里换了写法，记为 NOT_APPLIED），“不限块数”存活（编号的遍历也数块数，测试分不出拒绝发生在构建时还是构建以后）。这一轮跑到一半时，我在同一台机器上跑了一遍测试，其间 `test_a_child_given_up_on_is_killed_with_its_whole_group` 失败一次（单独重跑通过）。负载下这个测试可能不稳，所以这一轮的结果只作参考，以下一轮为准。
- 修复 `4c0c0a2`：测试超出块数的页面在构建时就被拒绝（编号的遍历替换成一碰就失败的函数，没有被走到）；标题退回第一个标题时按文档顺序（引用里的标题先于后面的顶层标题）。脚本把“id 按层次编号”改到新的一行，加“标题按层次找”。
- `4c0c0a2`：日志 `t007s3-mutants-4c0c0a2.log`（SHA-256 `b457391ec8a6c9add0685822db89967be598a42d405b9ccb5d15551d30f4edd1`），脚本 SHA-256 `5756e03d652b9cd6c2d36fd02d14b7df90a52c269eb8ff3e952c9d42a5a8f7ad`。未变异 154 个通过；120 个全部被杀。在第二个测试文件里才被杀的只有子进程入口的三个变异体（`bounds a crash`、`any type cleaned`、`still the page entry`），都是该在那里被杀的；这一轮期间机器上没有跑别的测试。

## 门禁

本片不单独跑门禁：第 4 片叠在它上面，门禁在第 4 片的头上跑，覆盖本片（见 `review-4.md`）。

## 合入第 2 片审核以后的设计（`9ae2d06a`）

第 1 片与第 2 片各自审完（都在收口复核记为 BLOCKED，见 `review-1.md`、`review-2.md` 文末），第 2 片的终稿（含第 1 片的修复，`59561fa0`）合进本片，冲突按第 2 片的新设计解决：
- `extract` 入口改成加载器：导入 `extract` 与它用到的模块、查找 `page.ENCODINGS` 里每种编码的编解码器，然后子进程封住、只解析；`child.ERRORS["extract"]` 是 `WARC_INVALID`、`NOT_HTML`、`AST_LIMIT_EXCEEDED`（ADR-056 第 1 条与验收照此补写）。
- 沙箱用例里问 `page` 的改问 `extract`（参数规则、放行描述符在文件结尾、每种编码在封住以后都能读），编码名是 WHATWG 的（`GBK`）。
- 第 1 片去掉了 `canonical.DATE_TIME`：发布时间改用 ADR-054 的检查 `moment_bound`（真有过的闰秒保留）；补了用例。
- 封住以后的系统调用：在 206 份原件（第 2 片的 83 份，加上 `tests/unit/test_content_extract.py` 交给 `extract` 的每个页面）上跟踪 `extract` 入口，都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-merge/trace/`（`seen-raw.txt` 的 SHA-256 `fd51c622bea836b75c5b9223743e8dcbf9961ef5aaa910b2c41587f39e0c6e4f`）。
- 合并以后：`tests/unit` 与 `tests/contract` 1324 个通过，沙箱用例 153 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过；docs 档只有已知的那 1 个失败（这条栈还没合入 main 上 M1 的批准）。

## 第 1 轮

审核 `agent/T007-sandbox...e0c10fc5`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s3-r1.json`（审核目录 `codex-review-20261212T051407Z-r1.wD6pPE` 里 `review.json` 的副本，SHA-256 `b6d19340662577913b632018dc7caa68d9946f12aaee619a13068e8356c8d53e`）：要修改，5 高 8 中 0 低，2 条跟进。13 条都核实成立，没有误报。

- **R1-F01（高）一页的块装不进父进程读回答的上限。** 核实：ADR-055 的回答上限是字符串以外 64 KiB，1,023 个普通段落的回答就超过，`PARSER_OUTPUT`；单元用例直接调 `extract`，没经过这道检查。修改：上限改为 4 MiB（`child.SKELETON_MAX`，两万个普通段落约 1.3 MB），父进程（`sandbox.answer`）与子进程用同一个检查（`child.within`）；`extract` 入口写出以前自查，超过就是整页 `AST_LIMIT_EXCEEDED`。父进程解码一份正好在上限上的最坏回答，峰值约 100 MiB（全是空对象；全是 0 时约 20 MiB，本机 tracemalloc 测得），写进 ADR-056 的代价。用例：两万个块的页面经 `sandbox.run` 完整读回；十五万个标记的页面（文字与块都在 AST 的界限以内）是 `AST_LIMIT_EXCEEDED`；父进程与子进程的上限都是 4 MiB；原来靠 4 万个值超限的两条用例改成相对上限构造。
- **R1-F02（高）没有 `href` 的锚点也被当作链接扣掉。** 核实：`_score` 扣所有 `<a>` 的文字，文章里整段包在命名锚点里时选中侧栏。修改：只扣有 `href` 的 `<a>`，链接里的链接不重复扣。
- **R1-F03（高）候选隔着容器落在引用里时，引用与后面的正文丢了。** 核实：只在候选自己属于列表、表格、段落这类块时往上走。修改：看候选的整条祖先链，取最外层那个块外面的容器。用例：引用、列表、定义列表隔着 `div`、`section`。
- **R1-F04（高）删除规则在读代码以前删掉代码里的字。** 核实：`<pre>if <span class='ad'>not </span>ready:</pre>` 得到 `if ready:`。修改：`pre` 里只删不含页面内容的 script、style、template、title、link、meta，别的（广告 class、`aria-hidden`、控件、小图）都留下；`pre` 自己照原规则判断。代价写进 ADR：`pre` 里的“复制”按钮文字留在代码里。
- **R1-F05（高）链接包着图片或段落时，文字丢了链接。** 核实：含块的行内元素当容器读时，它的标记没有传下去。修改：包着块的行内元素的标记加在它里面每个块的整段文字上，正文本身在链接里时也是。用例：链接包着文字与图片、卡片链接包着标题与段落、删除线跨图片。
- **R1-F06（中）只比第一个 `main` 与第一个 `role=main`。** 修改：按文档顺序全部比较。
- **R1-F07（中）区间相同的标记按类型名排序。** 核实：`<a><code>😀</code></a>` 得到 code 在前。修改：标记按进入元素的顺序记下（外层先记），排序只按起止、保持原顺序。用例：两种嵌套方向，非 BMP 字符。
- **R1-F08（中）只看协议，没有主机或端口不合的地址也收。** 修改：http、https 的地址要有主机、端口要合法，图片的不合格地址跳到下一个来源。
- **R1-F09（中）srcset 在地址里的逗号处截断。** 修改：按 HTML 解析 srcset 的办法取第一个候选的地址（跳过开头的空白与逗号，取到空白为止，去掉结尾的逗号）。
- **R1-F10（中）`pre` 开头的换行只认 LF，删掉的控件后面的也去掉。** 修改：在删东西以前去掉紧跟 `<pre>` 开始标签的那一个换行（LF、CRLF 或 CR）。
- **R1-F11（中）列表起始编号限九位。** 修改：32 位有符号整数的范围，可以有前导 0。
- **R1-F12（中）界限的用例取实现里的常量。** 修改：用例按 ADR-056 写的数字（1024、1000、4096、120、200、500、200,000、10,000、20,000、32）。
- **R1-F13（中）删除规则与懒加载的优先顺序没有逐项的用例。** 修改：第 3 条列出的每个标签（不记的六个除外，都核对记录）、每个广告词（class 与 id）、五个懒加载属性逐个按顺序。

两条跟进：U+0000 由第 5 片在解析以前去掉（`agent/T007-extract-job` 的 `extract.py`，`html.replace("\x00", "")`），第 1 片记录那句话说的是那一片；WARC 目标里的孤立 `%` 与 `canonical.checked` 的 `source.url`（每个 `%` 都要构成转义）在第 5 片组装文档时处理，到那一片的审核再核对。

修复以前的用例输出：`reports/runtime/t007s3-r1/before-fix.out`（SHA-256 `1c4490e07a901afcd7a0d9a2f5e64b92c7a7d80482d7f0a61cf38e950b0d1f26`；30 个失败、330 个通过，逐项删除与广告词的新用例在修复以前就通过，是覆盖的缺口）。

修复：`2a02eb7d`（产品代码 +144 −67：`extract.py`、`child.py`、`sandbox.py`；用例 +182 −21；ADR-056 第 3、5–9、12 条、代价、验收，docs/29 第三十八批）。修复以后 `tests/unit` 与 `tests/contract` 1413 个通过，沙箱用例 156 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败。输出 `reports/runtime/t007s3-r1/after-fix.out`（SHA-256 `110959cf316726c66c1f6307dbe100617b55387a9f1d58cc5fee6458e2ca0dfd`）。

### 第 1 轮修复后的系统调用

在 `2a02eb7d` 上重新跟踪 `extract` 入口封住以后的系统调用，300 份原件：第 2 片的 83 份，加上 `tests/unit/test_content_extract.py` 交给 `extract` 的 217 个不同页面（按 `fetching.warc_record` 写成记录）。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r1/trace/`（`seen-raw.txt` 的 SHA-256 `5b3a6dbfc4094463ab2cad36bc4bdd291b442fcb6c56afd7fbd7d065b9b91331`）。沙箱里两个最大的页面（两万个块；回答超过 4 MiB、子进程自查后答 `AST_LIMIT_EXCEEDED`）另外跟踪了一次，调用种类相同（`mmap` 296 次、`munmap` 297 次），见 `reports/runtime/t007s3-r1/trace-big/`（`seen-raw.txt` 的 SHA-256 `d0d47eb40da66d89480facd709abe207b1896ab6a4eb5b2172ce7b62d6d225b4`）。

### 第 1 轮修复后的变异测试

`2a02eb7d` 的分离检出，两个测试文件（`-x -W error`）。脚本 `reports/runtime/t007-mutants/mutants-t007s3-r1.py`（SHA-256 `a45a7067f00b4ca50937e0177c23b7f8886048a1bcd755afc1a78a92b621d3f7`）：本轮修复的每条规则去掉或减弱一次，共 37 个（回答上限退回 64 KiB、子进程不自查；没有 `href` 的锚点算链接、链接里的链接重复扣；只比第一个 `main`、取最里层的块；`pre` 里照删；标记在子元素以后才记；区间相同的标记按类型排序；不查主机与端口；srcset 在逗号处截断；`pre` 开头的换行在删除以后才去、只认 LF；列表起始编号的范围；八个界限各少 1；`textarea`、`dialog`、`ad-wrapper` 不删）。日志 `reports/runtime/t007-mutants/t007s3-mutants-r1-2a02eb7d.log`（SHA-256 `e08b5cd971dc2487990f74d93bf2fe0e32c395bcc2155220b9526c30f5b7bb51`）。未变异 360 个通过；37 个里 35 个被杀，2 个存活，都是用例缺口，`3a33d5fd` 补了用例：
- “链接里的链接重复扣”：没有页面在链接里套链接（`html.parser` 照原样嵌套）。补一行：文章正好占全页文字的一半，链接里的链接重复扣就不够一半，选中侧栏。
- “`URL_MAX` 少 1”：只有超过上限的地址不留，没有正好在上限上的。补一句：正好 4096 个字符的地址留下。

`3a33d5fd` 上重跑（同一个分离检出，`-x -W error`）：
- 本轮的 37 个：全部被杀（日志 `reports/runtime/t007-mutants/t007s3-mutants-r1-3a33d5fd.log`，SHA-256 `1a4ed49a0a614776dad6fcc742bf88f3a386b3afe603e70d144f32058ee79d20`；未变异 361 个通过）。
- 审核以前的 120 个（`mutants-t007s3.py`，SHA-256 `5756e03d652b9cd6c2d36fd02d14b7df90a52c269eb8ff3e952c9d42a5a8f7ad`）：98 个被杀，22 个所在的代码在本轮或合入第 2 片的设计时改写过，套不上（日志 `t007s3-mutants-pre-3a33d5fd.log`，SHA-256 `f341d168c0cdbb7537950bd1b2f1188fcf8b0bcb0bbe6fd3a9bc350898504f35`）。这 22 个按现在的代码改写成 `mutants-t007s3-pre-ported.py`（SHA-256 `642efb0ddba525f7c1817ccc68f02a882e9b6a25c2de9c2111c2fcced0199d48`；`main` 与 `role=main`、正文在列表里、链接的协议与长度、标记、容器自己的文字、列表起始编号、`pre` 开头的换行、srcset、图注、发布时间、只清洗 HTML、`page` 入口），全部被杀（日志 `t007s3-mutants-pre-ported-3a33d5fd.log`，SHA-256 `7f01c22996fe99cb138adef5623fc93125b1e94667b5e17b19bbde7f4c1dc12f`）。

## 第 2 轮

审核 `agent/T007-sandbox...7210caea`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s3-r2.json`（审核目录 `codex-review-20261212T054107Z-r2.i17T8J` 里 `review.json` 的副本，SHA-256 `51437489c388c304f49dd8fdb520df0ca782eb09003ac9b597fd9e1f4abebeb9`）：要修改，6 高 5 中 0 低，1 条跟进（就是第 1 轮的两条）。11 条都核实成立，没有误报。高、中级从 13 条降到 11 条，继续审。

- **R2-F01（高）链接里的候选把链接文字算回正文。** 核实：整页计分时链接里的摘要被扣掉，单独给链接里的 `article` 计分时又全算回来，于是它够一半、抢在 `main` 前面。修改：候选自己或祖先是链接时，文字全是链接文字（得 0 分），同整页计分时一样。用例：链接包着 `article`、`main`、普通段落，各同真正的正文竞争。
- **R2-F02（高）`article`、`main` 提前返回，绕过了往外取整块。** 核实：`<blockquote><article>…</article></blockquote><p>反驳</p>` 丢了引用与反驳；`<pre role=main>` 的代码按段落折叠了空白。修改：选出候选（`_found`）与往外取整块分开，三种候选都往外取；候选自己是列表、引用、代码这类块时也算。用例：引用里的 `article`、列表里的 `main`、`<pre role=main>`。
- **R2-F03（高）包着代码块的删除线与链接没有传给代码块。** 核实：`code()` 不看外层的标记。修改：代码非空时，外层每个标记加在原文的全部上（按码位，外层在前），原文不变。用例：删除线；链接与删除线包着带缩进、换行、非 BMP 字符的代码；空代码不加。
- **R2-F04（高）标题里的图片被丢掉，用例还固定了错误结果。** 核实：标题整个交给 `gather`，图片只走它的空子节点。修改：标题当容器读，里面不是容器的块（图片、代码、列表、引用、分隔线、`figure`）照样是块、读在标题外面，前后的文字各是同级的标题；标题里容器（`div`、`p`）的文字仍是标题的文字（照旧）。改了 `figure` 用例原来固定的结果。用例：文字加图片、只有图片、图片在中间、容器里的文字、标题里的引用与列表保持原来的类型、标记留在标题上。
- **R2-F05（高）`figure` 的图注里的代码被压成说明文字。** 修改：只含文字与容器的 `figcaption` 才当说明；含代码、列表、图片这类块的在原处读成块。用例：图注里的代码逐字符一致、不当说明、正文不重复；`<p>` 包着的图注照样是说明。
- **R2-F06（高）外层标记逐块复制，子进程在自查以前就可能耗尽内存。** 核实：512 层删除线包着两万个段落，修复以前沙箱里是 `PARSER_CRASHED`；4096 字符的链接包着两万个段落，回答超过 64 MiB，修复以前写出时被内核截断，父进程得到 `PARSER_OUTPUT`。修改：子进程建每个块时从下往上累计回答的大小（块与标记在字符串以外至少占的字节，块的文字、定位与链接地址的字符数），超过 4 MiB（字符串以外）或 64 MiB（`OUTPUT_MAX`）立刻是 `AST_LIMIT_EXCEEDED`；入口写出以前再核对整份回答的长度与 `within`。下界只会比真实的小，所以不会拒绝最后的检查会接受的回答。用例：单元里 64 层删除线包着两万个段落在建块过程中就拒绝（编号一步没到）；沙箱里上面两种页面都是 `AST_LIMIT_EXCEEDED`，十二万个标记（字符串以外约 3.86 MB）完整读回；入口写出正好 `OUTPUT_MAX` 字节的回答，多一个字节就拒绝。
- **R2-F07（中）同协议不写主机的地址被补成页面的地址。** 核实：`urljoin` 把 `https:///x` 补成 `https://e.org/x`，`https://` 补成页面本身，`https:// /x` 照收。修改：有协议的地址原样取（RFC 3986 第 5.2.2 节），`//` 开头的要有自己的主机，主机里不能有空白、控制字符或 `%`。用例：`https:///x`、`https://`、`https:`、`https:x`、`HTTPS:///x`、`///x`、`https:// /x`、`https://a b/x`、`https://%20/x`；图片的懒加载属性不合时跳到 `src`。
- **R2-F08（中）ADR 里父进程最坏内存约 100 MiB 的说法不成立。** 核实：4 MiB 只管字符串以外，长字符串（含非 BMP 字符时每字 4 字节）没算。修改：用项目的 Python 3.12 测五种在子进程两个上限上的回答（`reports/runtime/t007s3-r2/measure.py`，输出 `measure.out`，SHA-256 `3d35d5c84eb566c83210f576e3e8034315f5f580383651280ca7c5141c487a2f`）：字符串以外 4 MiB 的空对象 76 MiB；64 MiB 的带非 BMP 字符的字符串 309–325 MiB；空对象 2 MiB 加字符串到 64 MiB 346 MiB。ADR-056 的代价改成：测得峰值约 350 MiB，按各部分估计的上界约 460 MiB，工作进程要留出这么多内存。
- **R2-F09（中）`child.main` 在设限与放行以前导入 `canonical`。** 核实：它带进 Pydantic 与 `app.api.schemas`（模块顶层读时区库）。`page.NotAPage` 的导入是第 2 片的，同样提前。修改：两个导入都挪到读完输入、加载入口以后，封住以前。用例：没放行的子进程结束时，`extract`、`canonical`、`page`、`app.api.schemas`、`pydantic`、`bs4` 都没加载。
- **R2-F10（中）深度检查在修正隐式结束以前。** 核实：1025 个 `<p>x` 被 `html.parser` 嵌套成 1025 层而整页拒绝。修改：`_bounded` 挪到 `_unnest` 以后。用例：省略结束标签的 1025 个段落、列表项、定义；真正嵌套超过 1024 层的照样拒绝。
- **R2-F11（中）`pre` 开头换行的用例没有真正被删的首元素。** 修改：补 `script`、`style`、`template` 在最前、后面跟 LF、CRLF、CR 的三行，原文保留那个换行。这三行在修复以前就通过（覆盖的缺口）；调换删除与去换行顺序的变异见下面。

跟进：U+0000 与原件地址里孤立的 `%` 由第 5 片处理，同第 1 轮。

修复时自己的用例另查出一处：正文落在标题里面时（标题里引用的段落最多，往外取到标题），`extract` 直接读标题的子节点，标题的文字成了段落。修改：`extract` 对正文与它的祖先照 `of()` 的办法设好标题级别（`451993c8`）。

修复以前的用例输出：`reports/runtime/t007s3-r2/before-fix.out`（SHA-256 `c716b4f30b802cf8ce7814cbc760ae82be0d796b856f334a99ced878e566eafa`；30 个失败、365 个通过）。

修复：`cfc5a375`（产品代码 `extract.py`、`child.py`；用例；ADR-056 第 1、2、5、6、7、9、12 条、代价、验收；MANIFEST）与 `451993c8`（标题里的正文；入口的长度检查与标题里的块的用例）。修复以后（`cfc5a375`）`tests/unit` 与 `tests/contract` 1445 个通过，沙箱用例 159 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败。输出 `reports/runtime/t007s3-r2/after-fix.out`（SHA-256 `1543c4b8541fe7d4ac76573a0690b0952fa0a5e46545a40598c8f5647ba7807e`）。

### 第 2 轮修复后的系统调用

在 `451993c8` 上重新跟踪 `extract` 入口封住以后的系统调用，340 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的 255 个不同页面。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r2/trace/`（`seen-raw.txt` 的 SHA-256 `79141a4ee548abc8feb13d30513ba1faf6938890538ac78e06f5dfb6d57fd81a`），整批的脚本 `reports/runtime/t007s3-r2/run-s3r2.sh`。

### 第 2 轮修复后的变异测试

`451993c8` 的分离检出，两个测试文件（`-x -W error`），未变异 397 个通过。日志都在 `reports/runtime/t007-mutants/`：
- 本轮的 27 个（`mutants-t007s3-r2.py`，SHA-256 `1406b280c6b0db5966bea278922d7338860f3d6be65106f0f96580daf1d01f4e`；链接里的候选、往外取整块、代码上的标记、标题、图注、累计的上界与整份检查、地址、导入的时机、深度检查与去换行的顺序）：25 个被杀，2 个存活（日志 `t007s3-mutants-r2-451993c8.log`，SHA-256 `38be0a2d77f9b7231040c6fba2b8844ad09874e1e9c9250021f503f2a0453cc7`）。
- 以前各轮的：第 1 轮的 37 个里 34 个套得上，全部被杀（`t007s3-mutants-r1-451993c8.log`，SHA-256 `8115f06db919542d30393acddba1d76f2da05e27e0dbe9c70438449925bd41b0`）；审核以前改写过的 22 个里 21 个套得上，20 个被杀、1 个存活（`t007s3-mutants-pre-ported-451993c8.log`，SHA-256 `0f67e33a204eebc48557e1fd92e2e828411f06a5904acea3c4c2714b6ac9b1f9`）；审核以前的 120 个里 92 个套得上，全部被杀（`t007s3-mutants-pre-451993c8.log`，SHA-256 `9554d269b55d09c48182618c40ac1756a0707ee67b2a1de0b519b2de85090dee`）。本轮改写了代码、套不上的 10 个按现在的代码改写成 `mutants-t007s3-r2-ported.py`（SHA-256 `b219195b1912d80ef588a83900ac8055f53c90fd548bfb92aa3bfec22222380c`），全部被杀（`t007s3-mutants-r2-ported-451993c8.log`，SHA-256 `eac59dab6f259433c533f85d04aa12af2f250cc2b7f1937b4d5a6d9f99b366d4`）。

3 个存活都是用例缺口，`115e9870` 补了用例：
- “不计地址”“不按 64 MiB 累计”：4096 字符的链接包着两万个段落，入口最后的整份检查也会拒绝，所以沙箱用例照样通过。补一条单元用例：这个页面在建块的过程中就拒绝（编号一步没到）。
- “说明没有图片接住时丢掉”：原来靠标题里的图片被丢掉才走到这一支，R2-F04 修好以后没有页面走到。补一句：图片只在代码里（代码原样，不成图片块）时，说明自成一段。

三个缺口的变异单独重跑（`mutants-t007s3-r2-gaps.py`，SHA-256 `565e703a43348c419b097e81fba5b3b3ab6ab0a03a7708832ab9c5b50d8f3dcd`），都被杀（`t007s3-mutants-r2-gaps-115e9870.log`，SHA-256 `c25295a62dd408c40f1560e445f55283c86df83d8bdad81cc6bc11483d7e23c5`）。`115e9870` 上 `tests/unit` 与 `tests/contract` 1447 个通过，沙箱用例 160 个通过（`-W error`），ruff、格式、mypy 通过（`reports/runtime/t007s3-r2/after-mutants-115e9870.out`，SHA-256 `913dd70107205ee190efbb72ec2c29069e7fa232749258ea3b36931daeb65d88`）。
