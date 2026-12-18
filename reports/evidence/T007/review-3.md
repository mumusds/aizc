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

审核 `agent/T007-sandbox...e0c10fc5`（xhigh，gpt-6.3-astra）。`reports/runtime/t007-review/t007s3-r1.json`（审核目录 `codex-review-20261212T051407Z-r1.wD6pPE` 里 `review.json` 的副本，SHA-256 `b6d19340662577913b632018dc7caa68d9946f12aaee619a13068e8356c8d53e`）：要修改，5 高 8 中 0 低，2 条跟进。13 条都核实成立，没有误报。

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

审核 `agent/T007-sandbox...7210caea`（xhigh，gpt-6.3-astra）。`reports/runtime/t007-review/t007s3-r2.json`（审核目录 `codex-review-20261212T054107Z-r2.i17T8J` 里 `review.json` 的副本，SHA-256 `51437489c388c304f49dd8fdb520df0ca782eb09003ac9b597fd9e1f4abebeb9`）：要修改，6 高 5 中 0 低，1 条跟进（就是第 1 轮的两条）。11 条都核实成立，没有误报。高、中级从 13 条降到 11 条，继续审。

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

## 第 3 轮

审核 `agent/T007-sandbox...3cd6c29b`（xhigh，gpt-6.3-astra）。`reports/runtime/t007-review/t007s3-r3.json`（审核目录 `codex-review-20261212T062412Z-r3.WDLrtE` 里 `review.json` 的副本，SHA-256 `ff6e114409fb964afa2a327e6286a7dc512c05cfaef62ee4a184543c92bd8c50`）：要修改，3 高 6 中 0 低，2 条跟进。9 条都核实成立，没有误报。高、中级从 11 条降到 9 条，继续审。启动脚本的说明里有反引号，bash 把 `_found` 当成命令替换吃掉了（输出里一行 “command not found”），审核员读的是少了这个词的说明；以后的启动脚本不用反引号。

模型的改正：审核目录里 `codex.log` 的 `model:` 行表明，第 2 片的收口复核与本片第 1–3 轮用的都是 gpt-6.3-astra（`~/.codex/config.toml` 的设置；`review.sh` 不指定模型），记录原来照抄成 gpt-6.2-astra，已改正（本文件第 1、2 轮，`review-2.md` 的收口复核）。第 1 片各轮与第 2 片第 1–3 轮确是 gpt-6.2-astra。

- **R3-F01（高）链接里的空白让推荐卡片抢走正文。** 核实：计分先折叠整段文字，再减去各自去掉首尾空白的链接长度，链接之间与里面的空白没减掉；四个链接组成的 `article` 得 3 分，够全页 5 分的一半。修改：计分只收链接（有 `href` 的 `a`）子树以外的文字，再按显示的样子折叠（链接之间、里面的空白也算链接文字）；没有 `href` 的锚点照样算正文。用例：四个首尾带空白的相邻链接组成的 `article`、段落里八个带空白的推荐链接，各同 `main` 里的正文竞争。
- **R3-F02（高）省略 `<body>` 时，顶层段落不参与计分。** 核实：`html.parser` 不补 `body`，顶层段落的父节点是文档根，被 `_found` 排除，只剩侧栏得分。修改：没有 `body` 时文档根就是正文容器，同其他父节点一样计分。用例：同一份页面有、无 `body` 结果一致（顶层段落对嵌套的侧栏）。
- **R3-F03（高）许多图片展开长地址以后，整份写出先耗尽子进程内存。** 核实：累计只算块的文字、定位与链接地址，图片的 `src` 没算，字符数也不是写出的长度（非 BMP 字符写出 12 字节）；4000 个非 BMP 字符的 `base` 加两万个不同的相对图片地址，累计约 1.9 MB，写出要十几亿字节。修改：块的每个字符串（文字、定位、属性、标记的地址）、图注与清洗记录都按 `json.dumps` 写出的长度累计（ADR-056 第 12 条）。用例：单元里这种页面在建块的过程中就拒绝；沙箱里是 `AST_LIMIT_EXCEEDED`，不是 `PARSER_CRASHED`。
- **R3-F04（中）主机与端口里的空白通过地址检查。** 核实：`urlsplit` 先删掉制表符与换行再给 `hostname`、`port`，原来的检查只看 ASCII，`https://a\tb/x`、主机里的 U+3000、`:8\t0` 都收了，带协议的地址还原样写回这些字符。修改：照浏览器读地址的办法（WHATWG URL），先删掉地址里的制表符与换行，去掉两头的 C0 控制字符与空格，再解析；`http`、`https` 的主机里有任何空白（U+3000、U+00A0……）、控制字符或 `%` 就不是主机。用例：主机里的各种空白与控制字符；制表符、换行在地址各处删掉以后的结果。
- **R3-F05（中）相对地址的解析删掉空路径段。** 核实：`urljoin` 把 `images//cover.png` 解析成 `…/images/cover.png`，指向另一个资源。修改：照 RFC 3986 第 5.2 节严格解析、保留空路径段，用 `fetch.py` 里已有的算法：挪进 `app/links.py`（`resolve`、`without_dots`），`extract` 与 `fetch` 共用；重定向照旧继承页面的片段（RFC 9110 第 10.2.2 节），网页里的引用不继承。用例：连续斜杠的相对地址、`base` 里的连续斜杠与 `../`、大写的协议与主机、只有片段、点段，链接与图片各一遍。`tests/security/test_fetch.py` 改用 `links.without_dots`；`fetch`、代理、抓取任务的用例照旧通过（见下面）。
- **R3-F06（中）标题里的引用多包一层容器，前后的标题文字就丢了。** 核实：`<h2>引<div><blockquote><p>原话</p></blockquote></div>结</h2>` 从引用往外只取到 `div`，“引”“结”不进 AST。修改：往外取整块时标题也算，正文落在标题里面时从标题外面整个读（标题里的块照第 2 轮的规则拆开）；第 2 轮在 `extract` 里补的标题级别因此不要了。用例：隔着 `div` 的引用、隔着 `span` 的列表，前后的标题文字都在。
- **R3-F07（中）嵌套 `figure` 把内层的图注也给外层图片。** 修改：`figure` 只认自己的图片与图注（最近的 `figure` 祖先是它的），每个图注只用一次。用例：外层图片在前、内层 `figure` 在前两种顺序，整页只有两个图片块，各带自己的说明。
- **R3-F08（中）图注压成文字时吞掉换行，没有图片接住时还改了顺序。** 核实：`10<br>20` 成了 `1020`；图片只在代码里时，图注被先跳过、最后追加在代码后面。修改：图注照行内文字的规则读（`<br>` 是换行）；没有图片接住时（只有代码里的图片）在原处读，标记照留。用例：`<br>` 的换行；图注在代码前面时顺序不变、标记还在。
- **R3-F09（中）ADR 里父进程解码内存的上界偏低。** 核实：用项目的 Python 3.12 补测审核说的两种回答（`reports/runtime/t007s3-r3/measure.py`，SHA-256 `609979f49a45b2b8d631ca6d2f0d2e6819b7c9ae00b7a2fd13fe38d6530295e8`；输出 `measure-r3.out`，SHA-256 `caec26de2d974188f2ed51d106fdbe93c110fe64faadb3270c7ebb6fc3321cfb`）：字符串以外 4 MiB 的单键嵌套空对象加一个到 64 MiB、末尾带非 BMP 字符的长字符串，峰值 567.5 MiB；空对象加长字符串 535.8 MiB；第 2 轮的五种不变。修改：ADR-056 的代价改成测得约 570 MiB、按各部分估计的上界约 750 MiB（读进的字节、解码前的文字、字符串、解码长字符串的临时空间、对象），工作进程按 750 MiB 留内存。

跟进：
- docs/10 第 3 节与 `validation/reference.py` 的清洗示例删掉 `form`，参考示例还删掉 `footer`；ADR-056 第 3 条要留下表单里的正文与正文的页脚。按事实来源的顺序以 ADR-056 为准（`docs/` 在 ADR 以后；`validation/reference.py` 只验证规格与原型），这一处矛盾留给人决定是否统一说明，本片不改。
- U+0000 与原件地址里孤立的 `%` 仍由第 5 片处理，同第 1、2 轮。

修复以前的用例输出：`reports/runtime/t007s3-r3/before-fix.out`（SHA-256 `7600466394f6fab1036ba57a525d20a62189f06efd216d514b4eb504f92fb88d`；21 个失败、400 个通过）。

修复：`4cbaa2cc`（产品代码 `extract.py`、`links.py`、`fetch.py`；用例；ADR-056 第 5、7、9、12 条、代价、验收、影响的文件；MANIFEST）。修复以后 `tests/unit` 与 `tests/contract` 1469 个通过，沙箱用例 161 个通过，`tests/security/test_fetch.py` 181 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败。输出 `reports/runtime/t007s3-r3/after-fix.out`（SHA-256 `080372cb7df753deef70054421b874e0d6df08ba1947a531d6216874795a3cf3`）。`fetch.py` 改了，另跑用到它的代理与抓取任务的用例：61 个、78 个通过（`after-fix-proxy.out`，SHA-256 `087c494be7e99b8082a404bfd0eb0e81daacc8f5aa14ecde3afa10e801335e8e`）。

`9bdb53ca` 补了累计的用例：回答的上限改成 10,000 字节时，1000 个非 BMP 字符的图注、400 条清洗记录、1000 个非 BMP 字符的 `alt` 都在建块的过程中拒绝，短的图注、40 条记录照样通过（按 `json.dumps` 写出的长度累计，不是字符数）。

### 第 3 轮修复后的系统调用

在 `ddfdcc0d` 上重新跟踪 `extract` 入口封住以后的系统调用，393 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的 308 个页面。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r3/trace/`（`seen-raw.txt` 的 SHA-256 `5cc44bf88d10f39690088bda328d1b1cc0634dc7b4ce892b37f50d8c920fe390`），整批的脚本 `reports/runtime/t007s3-r3/run-s3r3-trace.sh`（SHA-256 `f2f2454c5726b46cacc248c3f5a5e1a088802f879ca025113c43cfac6bfbf0da`）与 `run-s3r3b.sh`（SHA-256 `107ac3df5547d6e713f8869d3dfdcd3ce2c0f8575ffcb683619056bdadba675f`）。在 `9bdb53ca` 上的第一次跟踪没有建转储的目录，没有跑成（`run-s3r3.sh` 的输出里转储的用例 265 个失败、原件 0 份），所以在 `ddfdcc0d` 上重跑。

### 第 3 轮修复后的变异测试

`9bdb53ca` 的分离检出，未变异时两个测试文件 426 个通过、加上 `tests/security/test_fetch.py` 607 个通过（`-x -W error`）。日志都在 `reports/runtime/t007-mutants/`，整批的脚本 `reports/runtime/t007s3-r3/run-s3r3.sh`（SHA-256 `bf15bcdac1e76d0cbe7c75be9d30d4d2f335d920fba723abd5f9bbfea2de0a3b`）：
- 本轮的 32 个（`mutants-t007s3-r3.py`，SHA-256 `4a32209beb14b50315ee9eaa0243c45ac7d55b5565434b5b06cdc721b905bb7a`；计分只收链接以外的文字、注释、文档根、往外取到标题、写出的长度与属性、定位、图注、清洗记录、地址的读法与主机、`links.resolve`、重定向的片段、图注的归属、`<br>` 与回退），用例加上 `test_fetch.py`：27 个被杀，5 个存活（`t007s3-mutants-r3-9bdb53ca.log`，SHA-256 `35c9e283c08915cb6258180bd02c1cb8cbfa9b291562b116263769abc3dc661f`）。
- 以前各轮的，套得上的全部被杀：审核以前的 120 个里 89 个（`t007s3-mutants-pre-9bdb53ca.log`，SHA-256 `5feace005ccb915d5c72f88532bce8dc9eb75312bd938c70dabacebfef64ee85`），审核以前改写过的 22 个里 20 个（`t007s3-mutants-pre-ported-9bdb53ca.log`，SHA-256 `a031924aebb8ebf1f694fdfeb5f99bb7ad11de4a7c9727fb24d3c78472ff0a68`），第 1 轮的 37 个里 32 个（`t007s3-mutants-r1-9bdb53ca.log`，SHA-256 `cb3553e7e28521cb4b664018f45a5ae27e80855a3df44029fcfd222d9be50ac5`），第 2 轮的 27 个里 20 个（`t007s3-mutants-r2-9bdb53ca.log`，SHA-256 `a7ebb3763850182ac8dc6f111ab20f38d9154e37f6965faf0dfb9661d3b60209`），第 2 轮改写的 10 个里 8 个（`t007s3-mutants-r2-ported-9bdb53ca.log`，SHA-256 `548c432d32a99d0eae803f44edc84ed569ba82aa73bdd8c9e6bfb1946ba02754`），第 2 轮缺口的 3 个里 1 个（`t007s3-mutants-r2-gaps-9bdb53ca.log`，SHA-256 `972c13276dcc0c8aafe5ee23e259f30ca44e48c14e9086d22bef76bbc55b9c10`）。
- 本轮改了代码、套不上的：10 个按现在的代码改写成 `mutants-t007s3-r3-ported.py`（SHA-256 `6ff7719a5cc8f59a8dc8c8433b25b5c1705d4de0f91000d8f02b322fe69ce38f`；子进程的整份检查、锚点不是链接、包着块的行内元素的标记、主机、不解析、`%`、图注的取舍、不计地址、丢掉图注），全部被杀（`t007s3-mutants-r3-ported-9bdb53ca.log`，SHA-256 `3b7a4e971dbfec63e7b840507e0d8221d40a56ebe261e38cdb379db1e86f084b`）；另外 5 个的代码已经不在，脚本的说明里写了各由本轮哪个变异代替（链接里的链接算两遍、标题里的正文的级别、旧写法的“正文在列表里面”、按页面补全有协议的地址、`//` 地址用页面的主机）。

5 个存活都是用例缺口，`ddfdcc0d` 补了用例：
- “注释也算分”：补一行正文的选择：`article` 里的长注释不让它压过 `main`（第 7 条：注释不算文字）。
- “不计定位”：累计的用例补两行：100 层包装里的 30 个段落（每个定位约 600 字符）在上限 10,000 字节时拒绝，5 个段落通过。
- “空的地址当成页面”：图片懒加载属性的空占位（空的、只有空格、制表符与换行、控制字符）要跳到 `src`，空的链接地址不成链接。ADR-056 第 7 条原来没写这一点，补了一句：什么都不剩的不是地址（不当成页面自己）。
- “没有路径的 base 不补斜杠”：解析的用例补 `<base href='https://cdn.e.org'>` 加 `c` 是 `https://cdn.e.org/c`（RFC 3986 第 5.2.3 节）。
- “图注之间不隔开”：两个图注是 `甲 乙`。

五个缺口的变异单独重跑（`mutants-t007s3-r3-gaps.py`，SHA-256 `f5c6110e0077247574f0b89dffe2da47e060b260097ee9c814d7b6516560aea4`）：未变异 615 个通过，5 个都被杀（`t007s3-mutants-r3-gaps-ddfdcc0d.log`，SHA-256 `e5c93f6c5206d06877b5d2689640a628d41a5b3b05afffbb8b70eebdc12e4fc4`）。`ddfdcc0d` 只加用例与 ADR 的一句，没有改产品代码与原有用例，已经被杀的变异不会因此存活，没有重跑。`ddfdcc0d` 上 `tests/unit` 与 `tests/contract` 1482 个通过，沙箱用例 161 个通过（`-W error`），ruff、格式、mypy 通过（`reports/runtime/t007s3-r3/after-gaps-ddfdcc0d.out`，SHA-256 `8c80eae02ddf0982fcd7aaf885744b419428430abe3df1f83d0f7a4c51f1a631`）；ADR 补了那一句以后 manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败。

## 第 4 轮

审核 `agent/T007-sandbox...b7800a69`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3-r4.json`（审核目录 `codex-review-20261212T072720Z-r4.cGFYVN` 里 `review.json` 的副本，SHA-256 `f7d3a70727b863a65f9f1ef2400bcd082b754c5501c392df1f6b4404a1d0e155`）：要修改，3 高 5 中 0 低，2 条跟进（form、footer 的矛盾与第 5 片的 U+0000、孤立 `%`，同第 3 轮）。8 条都成立，没有误报：在审核的提交 `b7800a69` 上，用项目的 Python 3.12 与 `html.parser` 逐条复现（R4-F02 在真实的子进程里）。高、中级从 9 条降到 8 条，继续审。

- **R4-F01（高）链接之间的空格夹在文字中间时，仍算正文。** 核实：`<article>甲<a>X</a> <a>Y</a>乙</article><main>正文页</main>` 选中 `article`（读出“甲X Y乙”），删掉两个链接之间的空格就选 `main`。第 5 条说“链接之间只剩的空白”不算。修改：计分时按链接把文字分成一段段，两个链接之间只有空白的那段不算，其余照显示的样子折叠。用例：`article`、`main`、段落的父元素三种候选各一行，一个空格就决定胜负；两个链接之间夹着正文的文字照样算（自查补的）。
- **R4-F02（高）一段里的链接地址全部展开以后才累计。** 核实：在真实子进程里，4000 个非 BMP 字符的 `<base>` 加一段里七万个不同的相对链接，修复以前是 `PARSER_CRASHED`（内存耗尽），不是 `AST_LIMIT_EXCEEDED`。修改：读文字时只记链接在页面里写的地址，建块时才逐个解析、逐个累计（标记在字符串以外的字节与地址写出的长度），超过上限就拒绝，不再解析下一个；没有文字的链接不成标记，地址从不解析。用例：单元里一段一千个链接，回答上限 10,000 字节时，解析了不到 200 个地址就拒绝；一千个没有文字的链接一个地址也不解析。沙箱里上面那个页面是 `AST_LIMIT_EXCEEDED`，七万个没有文字的链接照样读出。
- **R4-F03（高）图片接住图注时丢掉了行内标记。** 核实：`10<sup>9</sup> 次，<a>来源</a>` 成了说明“109 次，来源”。`attrs.caption` 是字符串（`contracts/content.schema.json`），放不下标记。修改：图注只在是纯文字（不含块，按第 7 条读也没有行内标记）时才作图片的说明；带标记的在原处读成段落，标记保留，有图片时也一样。不成标记的东西（`<b>`、地址不收的链接）不影响。用例：有图、无图两种；`<b>` 与 `javascript:` 链接的图注仍是说明；`figure` 包在链接里时，外层链接的标记也加在图注上，所以图注在原处读（自查补的）。
- **R4-F04（中）全页没有链接以外的文字时，空的候选吞掉正文。** 核实：`<article></article><main><p><a>正文</a></p><img></main>` 一块都不剩。修改：全页没有链接以外的文字时，整页就是正文。用例：空 `article`、只有链接的 `article`、只有图片的 `main`、两个零分的 `article`。
- **R4-F05（中）去掉点段以后才冒出来的主机被收下。** 核实：`https:/.//cdn.example/x`、`https:/a/..//cdn.example/x` 都成了 `https://cdn.example/x`。修改：解析以后，主机只能是地址自己写的（有协议或以 `//` 开头）或页面的；路径去掉点段才以 `//` 开头的没有主机。`fetch` 的重定向不变。用例：链接、图片的懒加载属性（跳到 `src`）、`<base>`（不用，退回 URI）各三行。
- **R4-F06（中）嵌套的图注与代码里的图注重复收进说明。** 核实：`甲<figcaption>乙</figcaption>丙` 的说明是“甲乙丙 乙”；`<pre>` 里的 `figcaption` 既在代码里，又在说明里。修改：说明只取最近的 `figure` 是它、不在别的 `figcaption` 里、也不在代码里的 `figcaption`；含块的（别的 `figcaption`、段落……）在原处读。用例：嵌套的图注按文档顺序读成三段、各一次；代码里的图注只在代码里。原来“`<p>` 包着的图注照样是说明”的用例改成在原处读（段落是块）。
- **R4-F07（中）`template` 里的 `<base>` 改写了整页的地址。** 修改：`<base>` 取第一个有 `href`、属于页面的：不在 `template`（不属于文档）、`noscript`（浏览器运行脚本时把它读成文字）、`svg`、`math`（那里没有 HTML 的 `base`）里。`iframe`、`title`、`textarea` 里的，项目的 Python 3.12 的 `html.parser` 已经读成文字。用例：四种容器各一行，有、没有真的 `<base>` 两种。
- **R4-F08（中）XHTML 的 CDATA 里的代码被当成注释。** 核实：项目的 `html.parser` 把 `<![CDATA[…]]>` 读成 `CData` 节点，代码的原文是空的。修改：入口把媒体类型传给 `extract`（`xhtml`）；XHTML 页面按 XML 的规定读：CDATA 段是文字，`pre` 开头的换行保留（去掉它是 HTML 解析器的规定，自查补的）。HTML 页面照旧（CDATA 是注释）。用例：单元里 XHTML 与 HTML 各一遍（代码、段落、注释，`pre` 开头的换行）；沙箱里经入口读同一份原件，XHTML 读成代码，HTML 不是。

ADR-056 改了第 5、7、8、9、12 条与验收。

修复以前的用例输出：`reports/runtime/t007s3-r4/before-fix.out`（SHA-256 `25a72786b4b74ba24676c638a51ed37c85e99ceaabfd19f1aea20001e3dfd51a`；两个测试文件 21 个失败、433 个通过）。

修复：`aebdff42`（`extract.py`、`child.py`；用例；ADR-056；MANIFEST）与 `5f06c7bd`（自查补的两条用例）。修复以后（`aebdff42` 的树）`tests/unit` 与 `tests/contract` 1500 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败。输出 `reports/runtime/t007s3-r4/after-fix.out`（SHA-256 `224f743aefaad1155544e54f9ca83b0d085e9412c7082fa8b93f212a9d693e01`）。

### 第 4 轮修复后的系统调用

入口现在把媒体类型传给 `extract`，转储与生成原件的工具也跟着改：XHTML 的页面按 `application/xhtml+xml` 生成原件。在 `5f06c7bd` 上跟踪 `extract` 入口封住以后的系统调用，430 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的 345 个页面（2 个是 XHTML）。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r4/trace/`（`seen-raw.txt` 的 SHA-256 `120203c1bc7636a5b63c69a34696ef820e6995e8cb6c34679e1d5c8afed50874`），整批的脚本 `reports/runtime/t007s3-r4/run-s3r4.sh`（SHA-256 `54811818a187a16ca29a4d2fcd66d00c3d68325b9ae8d53dc7a1cc8986c544b0`）与 `run-s3r4-trace.sh`（SHA-256 `e95b9f3a1d38fbc31ad6c55e8c9248ffe1d30d674fdaf18507247d288747f0d5`）。

### 第 4 轮修复后的变异测试

`5f06c7bd` 的分离检出，两个测试文件（`-x -W error`）未变异 455 个通过，加上 `tests/security/test_fetch.py` 636 个通过。产品代码改了，以前各轮的脚本全部重跑。日志都在 `reports/runtime/t007-mutants/`：
- 本轮的 27 个（`mutants-t007s3-r4.py`，SHA-256 `96efe6538ec9f93bdfddc82afa61ba11c980647bf2e7967f8642df2455e000cc`；链接之间的空格与夹着的文字、没有文字的页面、主机的来历、建块时才解析与逐个累计、无效地址的去掉、图注的取舍（标记、外层的标记、嵌套与代码里的、容器）、`<base>` 的四种容器、XHTML 的 CDATA 与换行、入口的媒体类型）：全部被杀（`t007s3-mutants-r4-5f06c7bd.log`，SHA-256 `c54aa1b89630464590361c2bfd8a9d51ac9977a8c70444975b6ac377ba307234`）。
- 本轮改了代码、套不上的：9 个按现在的代码改写成 `mutants-t007s3-r4-ported.py`（SHA-256 `0c462eaa652fb1d847234a40a8f4b545142539d89ccc34074b577a92c4d45122`；收的协议、两处“没有别的标记”、不计标记、不计地址、注释算分、计分不折叠、不计属性、图注的取舍）：8 个被杀，1 个存活（`t007s3-mutants-r4-ported-5f06c7bd.log`，SHA-256 `606e839f28931333c134980e7d87eba53c08319d77c59cf8952c38c5b9b0447c`）。
- 以前各轮的，套得上的：第 3 轮的 32 个里 29 个，28 个被杀、1 个存活（`t007s3-mutants-r3-5f06c7bd.log`，SHA-256 `4ab90aa5c5a4fca2807831714ef8fef44b13ad15efe0a1b487a6e9454978b3ec`）；其余都被杀：第 3 轮改写的 10 个里 8 个（`t007s3-mutants-r3-ported-5f06c7bd.log`，SHA-256 `66dfeb3c8b12b34cd926dbc52323bc1b6e47172d7cbfbb2f9b174a658e12ad38`），第 3 轮缺口的 5 个里 4 个（`t007s3-mutants-r3-gaps-5f06c7bd.log`，SHA-256 `0aaa87b619ab06e840e0ee8ef5506bd8b3ca3665c366709a1ce7c63e6e021b29`），第 2 轮缺口的 3 个里 1 个（`t007s3-mutants-r2-gaps-5f06c7bd.log`，SHA-256 `5bec64f13e41020f653ba83245aa8082d1e42945d02643341895273495fa09d0`），第 2 轮的 27 个里 19 个（`t007s3-mutants-r2-5f06c7bd.log`，SHA-256 `b03b3c2f8df59b4f1dfbabf8d10c73ae4c7fec532355aed6ea51a6e4cc0f9812`），第 2 轮改写的 10 个里 8 个（`t007s3-mutants-r2-ported-5f06c7bd.log`，SHA-256 `927db73e59bc3368db41e2a3848877d66bbb7ddb74e5847449d4ac07a3131f57`），第 1 轮的 37 个里 32 个（`t007s3-mutants-r1-5f06c7bd.log`，SHA-256 `0e1734638ee7f4285979cbf3097b682a4ed46e99fa9648913677bc7738d7ece6`），审核以前改写过的 22 个里 18 个（`t007s3-mutants-pre-ported-5f06c7bd.log`，SHA-256 `8077fbd766f00ae8f793518d9be2a1ac4d6400a8247052e9dc6483f1c474a70c`），审核以前的 120 个里 89 个（`t007s3-mutants-pre-5f06c7bd.log`，SHA-256 `46cb84d4aae07adb94ebaecb800ed22de93ffdc87a8cd7edcde570f19504d768`）。

2 个存活都是用例缺口：
- “计分不折叠空白”：第 3 轮靠链接之间的空格杀死它，本轮那些空格另有规则（R4-F01），就没有用例分得出折叠与不折叠了。补一行：`article` 的段落里两个字之间隔着 40 个空格，不让它压过 `main`。先写的一行（标签之间多行缩进）没有咬住：BeautifulSoup 把只有空白、带换行的字符串变成一个换行，缩进根本不进计分（`40e98b15`，变异仍存活，`t007s3-mutants-r4-gaps-40e98b15.log`，SHA-256 `a914f866404ece54ba079b1b3445bc1eea44af56487ba8034746847fc3c8d4be`），`3d4f01f6` 换成段落里的空格。
- “空的 authority 用页面的”（`links.resolve`）：第 3 轮靠 `extract` 的 `///x` 用例杀死它，本轮 `_url` 新加的主机检查（R4-F05）也挡住了这种地址，`links.resolve` 本身对空 authority 就没人测了（`fetch` 的 RFC 3986 示例里没有）。`tests/unit/test_links.py` 补了直接测 `links.resolve` 的用例：`///x`、`//`、`//?y` 的 authority 是空的、不用页面的，没有路径的页面地址合并时补 `/`，空路径段保留。

两个缺口的变异单独重跑（`mutants-t007s3-r4-gaps.py`，SHA-256 `e45b294b7e6705edafbef85e45a274f276d7678d577d992a2ae9d68c6f07e715`，用例加上 `tests/unit/test_links.py` 与 `test_fetch.py`）：未变异 801 个通过，2 个都被杀（`t007s3-mutants-r4-gaps-3d4f01f6.log`，SHA-256 `25e5911f6374142da06bb6cca900e0c4e36e5bce3033abf9308d7df880eb0fab`）。`40e98b15`、`3d4f01f6` 只加用例，没有改产品代码与原有用例，其余变异没有重跑。`3d4f01f6` 上 `tests/unit` 与 `tests/contract` 1507 个通过，沙箱用例 163 个通过（`-W error`），ruff、格式、mypy 通过（`reports/runtime/t007s3-r4/after-gaps-3d4f01f6.out`，SHA-256 `843ea2f7692c02ddb319c56bb66a58c36b05d370167e589c2234bcc3772eb02d`）。

## 第 5 轮

审核 `agent/T007-sandbox...604e6dc3`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3-r5.json`（审核目录里 `review.json` 的副本，SHA-256 `7891959f6bde5e4659d74d32731d4b2b62358eec03e5e53d03dd85301836d596`）：要修改，2 高 4 中 0 低。6 条都成立，没有误报：R5-F01 到 R5-F04、R5-F06 在审核的提交上用项目的 Python 3.12 与 `html.parser` 写成用例，修复以前都失败；R5-F05 在同一环境里复现（`<x:pre>` 读成段落“first second”，`title` 里的 CDATA 定界符留在标题里）。高、中级从 8 条降到 6 条，继续审。

- **R5-F01（高）只有不换行空格的候选仍算有文字。** 核实：`<article><p>&nbsp;</p></article><main><a>正文</a><img></main>` 选中 `article`，它唯一的段落只有空白，不成块，一块都不剩；两个链接之间只有 U+00A0 或 U+3000 时，第 4 轮的规则不起作用。计分用 `_collapsed`（只折叠 ASCII 空白），建段落时用 `str.strip()`（所有空白），两处不一致。修改：只有空白（U+00A0、U+3000 也算）的元素没有文字，同第 6 条不成段落一样；两个链接之间只有这些空白的也不算。用例：三行（只有 U+00A0 的 `article`，链接之间的 U+00A0、U+3000）。
- **R5-F02（高）`figure` 与图注之间的链接、删除线丢了。** 核实：`<figure><a href='/more'><img><figcaption>标题</figcaption></a></figure>` 的“标题”成了图片的说明，链接没了；换成 `del`，划掉的字成了普通说明。第 4 轮只看了图注自己与包着整个 `figure` 的标记。修改：图注只在没有标记时才作图片的说明：它自己的、它与 `figure` 之间每一个行内元素的、包着 `figure` 的，都照页面写的样子看。用例：链接、删除线、隔着容器的删除线加链接三行，都在原处读成段落，标记外层在前。
- **R5-F03（中）判断图注与包着块的链接时解析了地址。** 核实：`figure` 先对每个候选图注解析一遍链接地址，建块时再解析一遍，一千个带链接的图注在第一次累计以前全部解析；`<a href='/unused'><p></p></a>` 没有文字也解析了地址。第 12 条要求逐个解析、逐个累计、没有文字的不解析。修改：判断图注时，链接不论地址都算标记，不解析（地址不收的链接在建块时不成标记，图注照样在原处读）；包着块的链接也只记页面写的地址，到建它里面的块时才解析。用例：解析计数的用例加两条，包着空段落的链接不解析，一千个带链接的图注在不到 200 次解析时就拒绝；`javascript:` 链接的图注在原处读，没有标记。
- **R5-F04（中）可打印的非法主机字符被收下。** 核实：`https://bad|host/img` 当链接、图片地址与 `<base>` 都收了，而 `links.FORBIDDEN_HOST` 列出了 `|`（`links.absolute_uri` 拒绝它）。修改：http、https 的主机要么是方括号里的 IPv6 地址，要么是不含 `links.FORBIDDEN_HOST`（WHATWG 不许主机含的字符）、控制字符与任何空白的名字。用例：`|`、`^`、`<`、`>`、`\`、`[`、`]` 各一行，链接不成标记，图片跳到下一个地址，`<base>` 不用；方括号里的 IPv6 地址带端口照收。
- **R5-F05（中）XHTML 仍按 HTML 建树。** 核实：带命名空间前缀的 `<x:pre>` 不认作代码，读成段落“first second”；`title` 里的 CDATA，定界符留在标题里。不改，写进 ADR-056 的代价：XHTML 页面也用 `html.parser` 读，只照 XML 改两处，“不换 XML 解析器（要另加依赖与界限）：带命名空间前缀的元素（`<x:pre>`）不认作 HTML 元素，按不认识的元素读（文字留下，代码的换行与缩进按段落折叠）；`title` 这类 `html.parser` 当纯文字读的元素里的 CDATA，定界符留在文字里；这两种写法在真实网页里极少见”。换解析器要加生产依赖，不在本片。
- **R5-F06（中）没有 `<body>` 时顶层文字的定位是空的。** 核实：`<span>正文</span>` 与 `<p>普通段落</p><span>尾注</span>` 的顶层段落，`origin.locator` 是空字符串，不是 CSS 选择器。修改：页面本身的定位是 `:root`。用例：两种页面。

ADR-056 改了第 5、6、7、9、12 条、代价与验收。

修复以前的用例输出：`reports/runtime/t007s3-r5/before-fix.out`（SHA-256 `220da23c3dcf2fcad477bd26ef8ef299e00c76fc4f96a13d4bac370113910dfc`；`604e6dc3` 的产品代码加本轮的用例，两个测试文件 14 个失败、457 个通过）。

修复：`f1a72c52`（`extract.py`；用例；ADR-056；MANIFEST）。修复以后 `tests/unit` 与 `tests/contract` 1522 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；docs 档只有已知的那 1 个失败。输出 `reports/runtime/t007s3-r5/after-fix.out`（SHA-256 `58b1d79719795bf4d27a7b71888327e36b5ba067189eb73a51889f9b6e63b3c1`）。

### 第 5 轮修复后的系统调用

在 `f1a72c52` 上跟踪 `extract` 入口封住以后的系统调用，工具同第 4 轮，464 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的 379 个页面（2 个是 XHTML）。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r5/trace/`（`seen-raw.txt` 的 SHA-256 `dc837500d1bfd35ce670752f20d5380c79f11d44bc3202dbad40886be3a4c071`），整批的脚本 `reports/runtime/t007s3-r5/run-s3r5.sh`（SHA-256 `3e7c41183cc827548191b757a2768e2071dff83d1dc1e08b47c2bb70094d323e`）与 `run-s3r5-trace.sh`（SHA-256 `37b01880544c16a392eaa68080efbeb6885789afdc5c3be871c40c42a8c6b933`）。

### 第 5 轮修复后的变异测试

`f1a72c52` 的分离检出，两个测试文件（`-x -W error`）未变异 471 个通过。产品代码改了，以前各轮的脚本全部重跑。日志都在 `reports/runtime/t007-mutants/`：
- 本轮的 9 个（`mutants-t007s3-r5.py`，SHA-256 `3ca81db807d40bf36b4c45820faaaff99740622b5587128efbe35d50a987da21`；只有空白的元素与链接之间的 U+00A0、U+3000，图注与 `figure` 之间的标记，包着块的链接、根的外层链接、图注的链接都不在读文字时解析，IPv6 主机，以前的主机规则，`:root`）：8 个被杀，1 个存活（`t007s3-mutants-r5-f1a72c52.log`，SHA-256 `f8d944e5ef30200f7ea8e30d6fb90a112570aecd77def152e86788c6e59f8ad7`）。
- 本轮改了代码、套不上的：13 个按现在的代码改写成 `mutants-t007s3-r5-ported.py`（SHA-256 `62520057657fa29dc4633b5d54a781e728a4937d260cc5b7cc26ec7a8405b42a`；链接标记、包着块的元素的标记、主机的四种检查与控制字符、链接之间的空白与文字、图注的标记与容器、计分的折叠），全部被杀（`t007s3-mutants-r5-ported-f1a72c52.log`，SHA-256 `949855f6b1805a5bb94ce1f8cfd3a5242fc2a8356a4434f5417b95797e253b5d`）。两个不再改写，代码已经没有了：“没有地址的链接算标记”（判断图注时不再解析地址，由本轮的“判断图注时解析链接”代替）、“包着块的其他标记”（`_mark_of` 去掉了，读文字与包着块共用一处，第 4 轮改写的“读文字时没有别的标记”已覆盖，本轮被杀）。
- 以前各轮的，套得上的，全部被杀，只有一个例外：第 4 轮的 27 个里 22 个（`t007s3-mutants-r4-f1a72c52.log`，SHA-256 `2b68a8c0a22fca02e2ea12d9bffadd396352d79cb66a564de7c0d9915d9f424a`），第 4 轮改写的 9 个里 6 个（`t007s3-mutants-r4-ported-f1a72c52.log`，SHA-256 `3ed8d8db5a7a07edde6af4bc0f3ecaeb1c12c3f85a8bd3e4172343db3b636cd2`），第 4 轮缺口的 2 个里 1 个（`t007s3-mutants-r4-gaps-f1a72c52.log`，SHA-256 `01587768f7471a199295c47e874ba3c4a42dbae5fd2e622f9edf8b722fb5475b`，未变异 816 个通过），第 3 轮的 32 个里 27 个，26 个被杀、1 个存活（`t007s3-mutants-r3-f1a72c52.log`，SHA-256 `6adb829a278b585680b3bc4d47ef700db816802ef4b8638693eaf6e09abe7727`），第 3 轮改写的 10 个里 4 个（`t007s3-mutants-r3-ported-f1a72c52.log`，SHA-256 `e6c27e3dd03a7a90f4c0fd01cf847ab39500718473c94a5f4ecd983e6fc1d4c3`），第 3 轮缺口的 5 个里 4 个（`t007s3-mutants-r3-gaps-f1a72c52.log`，SHA-256 `fbfa90eac59c2990c74810f62bf2e3dcc9d1a037da571316e264111162e3f2e1`），第 2 轮缺口的 3 个里 1 个（`t007s3-mutants-r2-gaps-f1a72c52.log`，SHA-256 `9d13819e40e01e6b24fe295b25ea3304fb4eb7984fe78d7c91a66971eb483525`），第 2 轮的 27 个里 19 个（`t007s3-mutants-r2-f1a72c52.log`，SHA-256 `6d1e34fa684ad2db8467b6a851d32e0f62142a80c0a5a3664c43e595f1febcc2`），第 2 轮改写的 10 个里 7 个（`t007s3-mutants-r2-ported-f1a72c52.log`，SHA-256 `dc060be5b1debb4659267671ffab211635aca9cd8833f33e6d365b2e2d2d30e1`），第 1 轮的 37 个里 32 个（`t007s3-mutants-r1-f1a72c52.log`，SHA-256 `000b71eeb47bf14dd94ed6113e6441db36fae3f8fce7b5703fed5457960ecdc5`），审核以前改写过的 22 个里 18 个（`t007s3-mutants-pre-ported-f1a72c52.log`，SHA-256 `2e85a03d7b163032c97a8282d350124db0d8d5e7e887708e4ae61bd3ff27c588`），审核以前的 120 个里 89 个（`t007s3-mutants-pre-f1a72c52.log`，SHA-256 `12bb952ccceef34563d30f65c893962db54a2d8cd5c94252088fcb12c044c2ae`）。套不上的，这一轮新出现的都已在 `mutants-t007s3-r5-ported.py` 里改写，或在上面说明了不改写的原因。

存活的 2 个：
- 第 3 轮的“空的 authority 用页面的”（`links.resolve`）：第 3 轮的脚本只跑两个测试文件加 `test_fetch.py`，不跑 `tests/unit/test_links.py`，同第 4 轮一样存活；它在第 4 轮缺口的脚本里（跑 `test_links.py`）被杀，不是新的缺口。
- 本轮的“根的外层链接在读文字时解析”：用例缺口，没有用例把链接包在 `<body>` 外面。`fe71d448` 在解析计数的用例里补上：`<a href='/unused'><body><p></p></body></a>` 一块都没有，地址也不解析；`<a href='/x'><body><p>正文</p></body></a>` 的段落带链接的标记，地址只解析一次。单独重跑（`mutants-t007s3-r5-gaps.py`，SHA-256 `d3b1df11563f855762761359f14fc4996cb51d951a45b1e3622007c655ee5688`）：未变异 471 个通过，被杀（`t007s3-mutants-r5-gaps-fe71d448.log`，SHA-256 `9634d9969bd0eb0ee3edbb0d65a9016df24810a4f6f27b96cabb2595ad1f3a0a`）。`fe71d448` 只加了断言，没有改产品代码，其余变异没有重跑。`fe71d448` 上 `tests/unit` 与 `tests/contract` 1522 个通过，沙箱用例 163 个通过（`-W error`），ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败（`reports/runtime/t007s3-r5/after-gaps-fe71d448.out`，SHA-256 `0ab5e4e7d80c1512c8663e8e305cf0cccd71c93fc953be25aebd03b2d5181975`）。

## 第 6 轮

审核 `agent/T007-sandbox...4b95ef3e`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3-r6.json`（审核目录 `codex-review-20261212T093258Z-r6.I7iS5x` 里 `review.json` 的副本，SHA-256 `3de294702378f31ddcd44f8abf0ceebba87b6f18b92e0f3944b5c6ad690592a6`）：要修改，1 高 5 中 0 低，2 条跟进（同第 5 轮）。6 条都成立，没有误报：在审核的提交 `4b95ef3e` 上用项目的 Python 3.12 与 `html.parser` 逐条复现（R6-F06：一个约 1 MB 的 `data:` 地址包着 100 个段落，解析 100 次，约 1 秒 CPU）。高、中级 6 条，与第 5 轮相同，第一次没有减少；第 4 轮是 8 条，按停审规则（连续两轮不减少）还可以审第 7 轮。

计分里的空白已经是第四轮出问题（R3-F01 链接里的空白、R4-F01 链接之间的空格、R5-F01 只有不换行空格的候选、R6-F01 只有不换行空格的段落），每一轮补一条空白的规则，下一轮就在新规则的边上找到一处。本轮不再补，收窄规则：计分时任何空白都不数。

- **R6-F01（高）只有空白的段落仍给它所在的候选加分。** 核实：`<article><p>短</p><p>&nbsp;</p><p>&nbsp;</p></article><main>正文页</main>` 选中 `article`（3 分，全页 6 分的一半），两个只有空白的段落不成块，只剩“短”，`main` 的正文丢了；U+3000 一样。修改：计分只数链接以外的文字，任何空白都不数（含 U+00A0、U+3000）：显示出多少空白看页面的样式，只有空白的元素也不成段落。链接之间的空白、折叠、只有空白的元素这些规则都不再需要。用例：两种空白各一行；文字里的空格不算分（`甲 乙 丙` 不压过 `正文页文`）。
- **R6-F02（中）方括号里的 IPvFuture 与带区域的地址当成主机。** 核实：`https://[v1.example]/a/`、`https://[fe80::1%25eth0]/a/`、`https://[fe80::1%bad space]/a/` 都收了：`urlsplit` 认可 IPvFuture 与带区域的写法，`links.reached_host` 不收这些。修改：方括号里只收不带区域的 IPv6 地址（同 `links.reached_host`）。用例：三种地址，链接不成标记，图片跳到下一个地址，`<base>` 不用。
- **R6-F03（中）只有不换行空格的链接成了标记，地址也解析了。** 核实：`<p>正<a href='/unused'>&nbsp;</a>文</p>` 有 `[1,2)` 的链接标记，解析了地址；U+3000 一样。修改：区间里没有文字、或只有空白的标记去掉（第 7 条），地址就不解析。用例：两种空白，没有标记，地址不解析。
- **R6-F04（中）图注里的空链接不算标记，同第 9 条不一致。** 核实：`<figure><img><figcaption>图<a href='/ref'></a>注</figcaption></figure>` 的“图注”是图片的说明；第 9 条写的是“有 `href` 的 `a` 都是”。图注里面的标记按读出来的算（空的去掉），图注外面的按写的算，两套规则。修改：一条规则：图注在原处读时文字上有标记（它自己的、它与 `figure` 之间的、包着 `figure` 的，照页面写的样子，链接不论地址都算），就不当说明；空链接不在文字上，什么也没丢，照旧是说明。第 9 条按这条改写。用例：空链接、只有 U+00A0 的链接的图注都是图片的说明（后者修复以前在原处读）。
- **R6-F05（中）标题里的图注读了两次。** 核实：`<figure><img><h2>标题<span><figcaption>图注</figcaption></span></h2></figure>` 既有说明“图注”，又有标题“标题图注”：标题里的容器是标题的文字，经行内元素读进来，跳不过已经当说明的图注。修改：标题里的 `figcaption` 是标题的文字（第 6 条），不当说明。用例：直接在标题里与隔着 `span` 两种，都只在标题里。
- **R6-F06（中）包着许多块的链接，每块都解析一次地址。** 核实：见上。地址不收时不成标记，回答的累计挡不住重复的解析。修改：同一个写法的地址只解析一次（第 12 条）。用例：包着一百个段落的 `data:` 链接，地址只解析一次。

ADR-056 改了第 5、7、9、12 条与验收。

修复以前的用例输出：`reports/runtime/t007s3-r6/before-fix.out`（SHA-256 `9c954324d3a3c0b73ea28f5bee00167033ac48daad73ce3e0df955a4eb231a63`；`4b95ef3e` 的产品代码加本轮的用例，两个测试文件 9 个失败、468 个通过）。

修复：`b1dec535`（`extract.py`；用例；ADR-056；MANIFEST）。修复以后 `tests/unit` 与 `tests/contract` 1528 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败。输出 `reports/runtime/t007s3-r6/after-fix.out`（SHA-256 `ab5074e4c704a7cc5d0c5838f0fc30d11fa914b4c5fa0c9ddabc81483d87432d`）。

### 第 6 轮修复后的系统调用

`extract.py` 新导入了 `ipaddress`（方括号里的主机）。在 `b1dec535` 上跟踪 `extract` 入口封住以后的系统调用，工具同第 4 轮，485 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的 400 个页面（2 个是 XHTML；含本轮方括号主机的页面）。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r6/trace/`（`seen-raw.txt` 的 SHA-256 `23d3c022b6290effbf87631fa8e15f9107a16d7c683297f43f4936fed1d6e24e`），整批的脚本 `reports/runtime/t007s3-r6/run-s3r6.sh`（SHA-256 `693ccb9e8e33f49029c75dace318ec4746753905147d1e8f94f2144f87a35d95`）与 `run-s3r6-trace.sh`（SHA-256 `b6bb13fc879fbe18e2d4f25c38c2fa335a7f6d196a19904bdb53cb891c8ebb3a`）。

### 第 6 轮修复后的变异测试

`b1dec535` 的分离检出，两个测试文件（`-x -W error`）未变异 477 个通过。产品代码改了，以前各轮的脚本全部重跑。日志都在 `reports/runtime/t007-mutants/`：
- 本轮的 8 个（`mutants-t007s3-r6.py`，SHA-256 `5da079ecd6674eb2969e0469f18a2b77747be88c0ab9fbad88db54bee4c47a62`；计分数空白、只不数 ASCII 空白，带区域的与 IPvFuture 的主机，只有空白的标记与包着块的标记，地址每次都解析，标题里的图注当说明）：7 个被杀，1 个存活（`t007s3-mutants-r6-b1dec535.log`，SHA-256 `9bf04bf01aa12708a27f3fff4d5e888b1e0db9e60c8fd85d71ecdd72d0486c0f`）。
- 本轮改了代码、套不上的：10 个按现在的代码改写成 `mutants-t007s3-r6-ported.py`（SHA-256 `c54e455b44049c6f7fc6f49681ab6f00382af4e1f2a857b23e7f48343d03d67b`；图注与 `figure` 之间的标记、包着 `figure` 的标记，没有 IPv6 主机，链接后面的文字不计分，读文字时解析地址，嵌套的与代码里的图注，注释计分，包着块的标记，空标记），全部被杀（`t007s3-mutants-r6-ported-b1dec535.log`，SHA-256 `f07dff3f69e0dfb129abb25160914e5d267aa9afb0453697c8d7f19718918f34`）。计分里空白的几条规则（第 5 轮的“只有空白也计分”“只有 ASCII 空格不算”，第 4、5 轮的“链接之间的空格计分”“计分不折叠空白”“链接后面不另起一段”）代码已经没有了，不再改写，由本轮的“计分数空白”“只不数 ASCII 空白”代替。
- 以前各轮的，套得上的，全部被杀，只有一个例外：第 5 轮的 9 个里 5 个（`t007s3-mutants-r5-b1dec535.log`，SHA-256 `8b269a22256f0db1b437615f97d9511a685e7a7ec64ec2731526f248045d99d0`），第 5 轮改写的 13 个里 10 个（`t007s3-mutants-r5-ported-b1dec535.log`，SHA-256 `48dc751610c37c3b04a24c23b3d5edd0e6c889b16e0e4646be64aa400e2d887e`），第 5 轮缺口的 1 个（`t007s3-mutants-r5-gaps-b1dec535.log`，SHA-256 `1c0860b6511da0ae34d7c35bb8a22c9024fb9578afcc1ac87d0fa673b4073b8e`），第 4 轮的 27 个里 17 个（`t007s3-mutants-r4-b1dec535.log`，SHA-256 `af4e3cab06be32a3292912fe5263209e331056caed6ff0a745408e7095e5173a`），第 4 轮改写的 9 个里 5 个（`t007s3-mutants-r4-ported-b1dec535.log`，SHA-256 `b2cefb0e0cdde59baa13d7173657ea499bac96fdbe8c853ce9432bf80195d6f7`），第 4 轮缺口的 2 个里 1 个（`t007s3-mutants-r4-gaps-b1dec535.log`，SHA-256 `d1596314724ed022fca00a55760d5150faad9751af67a8090c2596a88633b322`，未变异 822 个通过），第 3 轮的 32 个里 27 个，26 个被杀、1 个存活（`t007s3-mutants-r3-b1dec535.log`，SHA-256 `08d6049458c2a1da1f573e81fb0679bb02639ba3d69cf0dffd577c25359a5689`；“空的 authority 用页面的”，同第 4、5 轮：这个脚本不跑 `tests/unit/test_links.py`，它在第 4 轮缺口的脚本里被杀），第 3 轮改写的 10 个里 4 个（`t007s3-mutants-r3-ported-b1dec535.log`，SHA-256 `f9f61445c8faee5bc314f76bdbd0cecca713bbdb4315947036b73ae1767f0bff`），第 3 轮缺口的 5 个里 4 个（`t007s3-mutants-r3-gaps-b1dec535.log`，SHA-256 `1aaf2379354fc19fb23ab232926b24e6aa4e85058e895c30fc23ef07f3987266`），第 2 轮缺口的 3 个里 1 个（`t007s3-mutants-r2-gaps-b1dec535.log`，SHA-256 `cc5f9385969d4e03294f1a7f3d86e607545d7b2b6d2f3ea8f960d5b8fe5e6e33`），第 2 轮的 27 个里 19 个（`t007s3-mutants-r2-b1dec535.log`，SHA-256 `665a2910531a0b367c84604156936449faf9ce12c95c2e4c02316b74c45729d1`），第 2 轮改写的 10 个里 7 个（`t007s3-mutants-r2-ported-b1dec535.log`，SHA-256 `8e4a8788167fbbd72e92159bfce63f9514a80bb729f9f36a9ef1c914ab14a7ec`），第 1 轮的 37 个里 31 个（`t007s3-mutants-r1-b1dec535.log`，SHA-256 `e0c574e91340af253e508f36adaa776af7b18991d44d8721236fd48d8248c04b`），审核以前改写过的 22 个里 18 个（`t007s3-mutants-pre-ported-b1dec535.log`，SHA-256 `53203544bef657b02b21461a6e962c16609e2d109d81fcf2f4b437bceef21db9`），审核以前的 120 个里 88 个（`t007s3-mutants-pre-b1dec535.log`，SHA-256 `e8b67b819a1cf0b82c808fa4caadf024f0ecb5728f465c5a26f16ea3cbbf98c5`）。这一轮新出现的套不上的，都已在 `mutants-t007s3-r6-ported.py` 里改写，或在上面说明了不改写的原因。

本轮存活的 1 个，“包着块的标记落在只有空白的文字上也保留”，是用例缺口：没有用例让包着块的标记遇到只有空白的文字（段落只有空白时不成块，看不出来）。`9467c4ee` 补上：链接（U+00A0）与删除线（U+3000）包着一个自己的文字只有空白的引用，引用上没有标记，标记在它的段落上。单独重跑（`mutants-t007s3-r6-gaps.py`，SHA-256 `6f4539900c48c60f825c13978440300d0e1e325b7c15d9d4b0f31697be561202`）：未变异 479 个通过，被杀（`t007s3-mutants-r6-gaps-9467c4ee.log`，SHA-256 `3b4e54a238be5ea33e2d9565f53a1f9e3844aa65f61661fb7d8a37038f20311c`）。`9467c4ee` 只加用例，没有改产品代码，其余变异没有重跑。`9467c4ee` 上 `tests/unit` 与 `tests/contract` 1530 个通过，沙箱用例 163 个通过（`-W error`），ruff、格式、mypy 通过（`reports/runtime/t007s3-r6/after-gaps-9467c4ee.out`，SHA-256 `8c9b237cadfbcea1b7d1c364dde281335ce841c1fd329edc6e269b51b7291fcf`）。

## 第 7 轮

审核 `agent/T007-sandbox...9337162c`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3-r7.json`（审核目录 `codex-review-20261212T102910Z-r7.i5OwNE` 里 `review.json` 的副本，SHA-256 `1cc51613934c1aa7eea25865a5029f8733b4d9a4b9acbba198e19c1e997744cf`）：要修改，1 高 4 中 0 低，3 条跟进（form、footer 的矛盾与第 5 片的 U+0000、孤立 `%`，同前几轮；第三条说以前的记录里 docs 档的失败与第 1、2 片收口复核的 BLOCKED 各自跟进，已记在各自的记录里）。5 条都成立，没有误报：在审核的提交 `9337162c` 上用项目的 Python 3.12 与 `html.parser` 逐条复现。高、中级从 6 条降到 5 条，继续审；下一轮是第 8 轮，即上限。

- **R7-F01（高）全页的分数只算 body，候选却在整个页面里找。** 核实：`<body><main>正文内容</main></body><article>短文</article>`：`html.parser` 把 `</body>` 后面的 `article` 放在 body 外面，全页（body）4 分，一半是 2，`article` 2 分被选中，只剩“短文”。浏览器把 `</body>` 后面的内容放进 body。修改：全页就是整个页面（`</body>` 后面的也算），候选也在整个页面里找；什么都没有时整页是正文，读法不变（`html`、`body` 都是容器，定位照旧）。用例：上面的页面读出 `main`。
- **R7-F02（中）只有空白的代码外面的标记照样加上，地址也解析了。** 核实：`<a href='/unused'><del><pre>&nbsp;</pre></del></a>` 的代码块有链接与删除线两个标记，解析了 `/unused`。第 6 轮只改了文字的读法，代码块另有一处。修改：只有空白的代码没有外面的标记（第 6 条），地址不解析。用例：U+00A0、U+3000、ASCII 空白三种代码，都没有标记；解析计数的用例里地址不解析。
- **R7-F03（中）包着图片的 `span` 把标题拆成四段。** 核实：`<h1>如何<span>使用<img>新的</span>接口</h1>` 是“如何”“使用”、图片、“新的”“接口”四个标题；没有 `<title>` 时页面的标题只取到“如何”。段落也一样（`<p>如何<span>使用<img>新的</span>接口</p>` 是四段）。包着块的行内元素当作容器读，是为了把它的标记加在里面每个块上（第 6 条），没有标记的就没有理由分开文字。修改：包着块、没有标记的行内元素（`span`、`b`、没有 `href` 的锚点、不认识的元素；在标题里还有容器）不分开文字，里面的块前后的文字与外面的连着读；有标记的照旧当作容器读。本片第一批用例里 `<div>text <span>in <img> it</span> after</div>` 的一行原来写的是旧读法（五块），按新规则改成“text in”、图片、“it after”。用例：标题里的 `span` 与 `div`、段落里的 `span` 各一行，没有 `<title>` 时页面的标题是第一个标题的全部；删除线（有标记）照旧分开。
- **R7-F04（中）定位里的标签名没有按 CSS 转义。** 核实：`<my-card.v1><p>正文</p></my-card.v1>` 的定位是 `my-card.v1 > p`，CSS 把 `.v1` 读成类；`x:y` 的 `:` 读成伪类。修改：标签名按 CSSOM 的 serialize an identifier 转义（第 6 条，`ee2b3ce2`）；`html.parser` 读出的标签名以 ASCII 字母开头、不含 NUL，CSSOM 里数字或连字符开头与 NUL 的规则用不上，`cf4d1655` 去掉了这几支。用例：`.`、`:`、引号、控制字符各一行，非 ASCII、字母数字连字符下划线原样。
- **R7-F05（中）`<br>` 前的空格留在文字里。** 核实：`<p>甲 <br><sup>乙</sup></p>` 是“甲 \n乙”、上标 `[3,4)`；空格挪到 `<br>` 后面就是“甲\n乙”、`[2,3)`。推广折叠的边界上，多一个空格就从 120 字符变成 121，不再折叠。浏览器不显示行尾的空格。修改：`<br>` 前后的空格都去掉（第 7 条）。用例：两行（空格在标记外、在标记里）；推广折叠的两个边界各加一遍 `<br>` 前带空格的写法。

ADR-056 改了第 5、6、7 条与验收。

修复以前的用例输出：`reports/runtime/t007s3-r7/before-fix.out`（SHA-256 `dfff476207b705c7d1cdb6d7af4f4eddffefdb0d338f38ed27b906449a8b865d`；`9337162c` 的产品代码加本轮的用例，两个测试文件 13 个失败、477 个通过）。

修复：`ee2b3ce2`（`extract.py`；用例；ADR-056；MANIFEST）与 `cf4d1655`（标签名转义只留用得上的几支，加两行用例）。`ee2b3ce2` 的树上 `tests/unit` 与 `tests/contract` 1541 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败（`reports/runtime/t007s3-r7/after-fix.out`，SHA-256 `a3618cda591664f943f4eb1030a055532bcbf6ebdfc839f990c49010bb2972cd`）。`cf4d1655` 上 1543 个与 163 个通过（`reports/runtime/t007s3-r7/after-identifier.out`，SHA-256 `960e6ed8a39749940b7618f0d16b45bf2ec1b9afb06303c60cafa6a891672f8c`）。

### 第 7 轮修复后的系统调用

在 `cf4d1655` 上跟踪 `extract` 入口封住以后的系统调用，工具同第 4 轮，506 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的 421 个页面（2 个是 XHTML）。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r7/trace/`（`seen-raw.txt` 的 SHA-256 `a15b7258aedfdeb61a2278ac9885c8450f4790b3dfa3c39de288a585bdea09ac`），整批的脚本 `reports/runtime/t007s3-r7/run-s3r7.sh`（SHA-256 `aba8747116d4dae42c8bb7a7eab793cb4d622f9c0eea8de11e15365b92e849d9`）与 `run-s3r7-trace.sh`（SHA-256 `633468aa0250daab35dea2015c403afc554e5911a73eddd8211665092aeffc78`）。

### 第 7 轮修复后的变异测试

`cf4d1655` 的分离检出，两个测试文件（`-x -W error`）未变异 492 个通过。产品代码改了，以前各轮的脚本全部重跑。日志都在 `reports/runtime/t007-mutants/`：
- 本轮的 12 个（`mutants-t007s3-r7.py`，SHA-256 `26cb78cde0e1c2ea7e12b86075550f2bd00944651364f04d51ee6f52a82e3f91`；只算 body 的分数，只有空白的代码上的标记，包着块的行内元素一律当容器、有标记的也不分开、标题里的容器分开文字、拉平时倒序，`<br>` 前的空格留下、去掉空格不减长度，标签名不转义、控制字符、非 ASCII、连字符与下划线）：全部被杀（`t007s3-mutants-r7-cf4d1655.log`，SHA-256 `13edf92bd12c9c4fb6964325de0c5e5eec8fe214914b4757f96b2b299a9c4945`）。
- 本轮改了代码、套不上的：5 个按现在的代码改写成 `mutants-t007s3-r7-ported.py`（SHA-256 `15e68377fc01f09912f7771eef5ca6eebc64df4d292ef313b1e43ae3a50028eb`；没有 body 就什么都没有、空代码上的标记、代码上没有标记、`<br>` 当空格、不加 `:nth-of-type`），全部被杀（`t007s3-mutants-r7-ported-cf4d1655.log`，SHA-256 `2c083bbfbe8ae145fa9a4e956161ced3ba8d594406686073ca7bbc9af0f7d344`）。
- 以前各轮的，套得上的，除下面两个以外全部被杀：第 6 轮的 8 个（`t007s3-mutants-r6-cf4d1655.log`，SHA-256 `04e04e75f6c83fc555766e34005463aefd3d9a988ccfcd317d74f374d75dbca9`），第 6 轮改写的 10 个（`t007s3-mutants-r6-ported-cf4d1655.log`，SHA-256 `25b2381aeb4c91c4cb45a2528b99e94b60a2d41c9ab1440565a7f3cfe4d326b6`），第 6 轮缺口的 1 个（`t007s3-mutants-r6-gaps-cf4d1655.log`，SHA-256 `58e6fee1186b3484bb8d813b252d86ed0a65f85d286e362069f1762e0ab8bb16`），第 5 轮的 9 个里 5 个，4 个被杀、1 个存活（`t007s3-mutants-r5-cf4d1655.log`，SHA-256 `4961168a4a0c709fc92b14ce83999877f0531cf382fdfec49ccdef0a19f1557d`），第 5 轮改写的 13 个里 10 个（`t007s3-mutants-r5-ported-cf4d1655.log`，SHA-256 `8ee31fdb1afae82d48948c762c2d84594186f595d6308e0ad2e00c00688ec539`），第 5 轮缺口的 1 个存活（`t007s3-mutants-r5-gaps-cf4d1655.log`，SHA-256 `2db085b306b2578588e7954cd5a8bb03ab3f16830bdbb154bfe7edffc44a4284`），第 4 轮的 27 个里 17 个（`t007s3-mutants-r4-cf4d1655.log`，SHA-256 `8380118bf484b12b989915586edb9fc08cf9e5db088db1eef90950e609aa0e67`），第 4 轮改写的 9 个里 5 个（`t007s3-mutants-r4-ported-cf4d1655.log`，SHA-256 `4c8b280e60dcc131f16cfee4a96d2b7077d7b2f5dd295ce0aa3fe9fdd085eb4f`），第 4 轮缺口的 2 个里 1 个（`t007s3-mutants-r4-gaps-cf4d1655.log`，SHA-256 `ca26f6c17905de062cfc3745e98f908db0fd66e441c2bfe4477e11c6d7e95077`，未变异 837 个通过），第 3 轮的 32 个里 26 个，25 个被杀、1 个存活（`t007s3-mutants-r3-cf4d1655.log`，SHA-256 `4f2fc6a13ff5e39ee3741e40813ff6c7268792783a6ae0df8366be5ed58ab79b`），第 3 轮改写的 10 个里 4 个（`t007s3-mutants-r3-ported-cf4d1655.log`，SHA-256 `eb4ba4bd4bf6382295e299c1de5141490d287a6553094442180d0a5955088464`），第 3 轮缺口的 5 个里 4 个（`t007s3-mutants-r3-gaps-cf4d1655.log`，SHA-256 `f40afe26f3c382d9da142ba3c7eda6f2ffb0a0dd32d7a2b5eafbad8141c26dac`），第 2 轮缺口的 3 个里 1 个（`t007s3-mutants-r2-gaps-cf4d1655.log`，SHA-256 `4c1e934b1ada650d6a683d206f14b2f9f7d79afb41939e57a8dffbec5a4cf57f`），第 2 轮的 27 个里 17 个（`t007s3-mutants-r2-cf4d1655.log`，SHA-256 `728ce71fec05eb8a7741b5f2e624e26d0f770a8f4cb19114378470cc6bfc01b5`），第 2 轮改写的 10 个里 7 个（`t007s3-mutants-r2-ported-cf4d1655.log`，SHA-256 `c226428a689e55341e35fd5723b1417b76419d6072303327df2d3e43872d2cc3`），第 1 轮的 37 个里 31 个（`t007s3-mutants-r1-cf4d1655.log`，SHA-256 `1b04d9e0a82925afbe50df617ef25b99602c75e3b8c0461a5a6456355e3e6b1e`），审核以前改写过的 22 个里 18 个（`t007s3-mutants-pre-ported-cf4d1655.log`，SHA-256 `59bae51ac7772d583c9f99aa73ad254b314c802a2e3316e94e4f47f61ade9c0f`），审核以前的 120 个里 86 个（`t007s3-mutants-pre-cf4d1655.log`，SHA-256 `41330dc03f5beebcaff1fb715c86f0bae471a55e52974027b9c473ac5a8e537f`）。这一轮新出现的套不上的，都已在 `mutants-t007s3-r7-ported.py` 里改写。

存活的 2 个都不是缺口：
- 第 3 轮的“空的 authority 用页面的”：同前几轮，这个脚本不跑 `tests/unit/test_links.py`，它在第 4 轮缺口的脚本里被杀。
- 第 5 轮的“根的外层链接在读文字时解析”（第 5 轮的脚本与它缺口的脚本里各一次）：R7-F01 以后是等价变异。全页就是整个页面，链接里的元素都是 0 分，正文（`article`、`main` 要至少一半、段落的父元素要大于 0）不会是链接、也不在链接里，往外取整块时取到的是它的祖先，同样不在链接里；什么都没有时正文是整个页面，没有祖先。所以根的外层标记里不会有链接，这一支走不到。`<a href><body>…</body></a>` 现在从页面读起，链接是包着块的元素，按延后解析的那条路走（`fe71d448` 的用例照样护着：没有文字时不解析，有文字时解析一次）。实测：本轮跟踪转储的 431 个页面（`tests/unit/test_content_extract.py` 交给 `extract` 的），430 个找到正文（1 个超过嵌套界限被拒绝），没有一个正文是链接或在链接里（`reports/runtime/t007s3-r7/root-not-in-a-link.py`，SHA-256 `079ab6403e9ea9546815eac5d48781093632dc99448528e5b4f3a581d54d67b9`；输出 `root-not-in-a-link.out`，SHA-256 `fc448e83e3a7997d58d92edb5945e67271bceab4c56d9c0f38b1111a21b4c99f`）。根的外层标记那一处仍留着，删除线、上下标这些包着正文的标记要靠它。

本轮没有补用例。

## 第 8 轮

审核 `agent/T007-sandbox...acce59d9`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3-r8.json`（审核目录 `codex-review-20261212T112807Z-r8.9Ez1Qh` 里 `review.json` 的副本，SHA-256 `0cf62c64bb3d04b4ca1d8d9a151e4835cb574e8136d0ecba3b91274a2d94cf1e`）：要修改，1 高 3 中 0 低，3 条跟进（form 与 footer 同 docs/10、`validation/reference.py` 的差异；U+0000 与孤立的 `%` 留给第 5 片；第 7 轮记录里 421 与 431 两个页面数）。高、中 4 条，比第 7 轮的 5 条少。第 8 轮是上限：本轮修完以后只对修复差异做一次收口复核，不再加轮。

- **R8-F01（高）正文选区停在没有标记的行内元素上，丢掉它外面的文字。** 核实：`<div>不<span>建议<blockquote><p>示例</p></blockquote>这样</span>做</div>`：段落计分选中 `blockquote`，往外取整块取到 `span`，只读出“建议”、引用、“这样”，丢了“不”和“做”，意思反了。第 7 轮让没有标记的行内元素不分开文字，但正文的根停在它上面时，它外面的文字已经不在读的范围里。`<div>前<span><p>…</p><p>…</p></span>后</div>`（段落的父元素就是 `span`）也一样。修改：选中的或往上取到的是行内元素时，再往上取到最近的块、容器或自定义元素，连同它前后的文字整块读（第 5 条）；页面用 `role="main"` 标明的行内元素除外，正文就是它。名称带连字符的自定义元素（网页组件）在标题以外当作容器读（第 6 条）：页面多半把它排成块，往外取时停在它上面，不把它旁边的东西读进来。用例：`span` 包着引用、`del` 包着引用（有标记的照容器读，标记在每块上）、`span` 是段落的父元素、自定义元素是段落的父元素（停在它上面）、`role="main"` 的 `span`（不往外取）、正文里的自定义元素分开文字、标题里的自定义元素是标题的文字。
- **R8-F02（中）列表项外面没有标记的包装把同级的项变成前一项的子块。** 核实：`<ol><li>甲</li><span><li>乙</li></span><li>丙</li></ol>`：`span` 不是 `li`，归前一项，“乙”成了“甲”的子项；包装在第一项之前时多出一个空项。`<ul><a href><li>…</li></a>…</ul>` 这种写法同样。修改：包着列表项的行内元素里的项是这个列表自己的项；元素有标记时，标记加在每一项上，它里面项以外的内容照容器读（标记在每块上）、同样归前一项；自定义元素包着的项照容器归前一项（第 6 条）。用例：包装在中间、在开头、包着项以外的文字，两个链接各包一项，自定义元素包着的项；有标记的元素前、里、后的文字与项各自的标记。
- **R8-F03（中）噪声残留的断言只认整条噪声。** 核实：两份样本各加上拆成两行的推广（`Buy our\ncourse`、`长按识别二维码\n关注我们`），旧的算法得 0。修改：噪声按连续四个字符找，空白折叠成一个空格，拆在几块里或只显示一部分也找得到；正文里本来就有的四个字符（` to `、`ated` 这类）不算噪声，先把黄金正文去掉再找。另照建议逐块核对：两份样本显示的正是黄金正文、顺序一致、没有别的文字，图片是正文的。用例：残留率本身的四行（拆开、只显示一部分，两份样本各两行），加上去的全部算出来。
- **R8-F04（中）合法的 http 地址没有正向用例。** 核实：抽取的用例里留下的地址都是 https，从 `LINK_SCHEMES` 去掉 `http`、图片与 `<base>` 只收 https，用例都不失败。修改（只加用例）：http 的页面下的相对链接、http 的绝对链接与图片、http 的 `<base>` 下的相对地址，都同 https 的一样留下。

第 7 轮记录里的 421 与 431：跟踪时转储的是 `tests/unit/test_content_extract.py` 每次交给 `extract` 的页面，共 431 个（`.html` 文件）；生成原件时去掉媒体类型与内容都相同的重复页面，剩 421 个，跟踪的是这 421 个；等价变异的探针读的是转储的 431 个文件（重复的也读）。两个数都对，口径不同。

ADR-056 改了第 5、6 条、代价与验收。

修复以前的用例输出：`reports/runtime/t007s3-r8/before-fix.out`（SHA-256 `952dcf209a27244559512e41f16360adecf13a1629f41aa1fb163a124a8b6f54`；`acce59d9` 的产品代码加本轮最早写的用例，8 个失败、494 个通过）。其中 R8-F03 的 2 个失败是那一版残留率算法自己的误报（`Related` 的 `ated`、`Subscribe to the newsletter` 的 ` to ` 在黄金正文里也有），不是产品代码的问题；改好算法以后，用本轮最终的用例（`59bd9225`）在 `acce59d9` 的 `extract.py` 上重跑：10 个失败、503 个通过，失败的都是 R8-F01、R8-F02 与缺口的行；R8-F03、R8-F04 只加了用例，在修复以前也通过（`reports/runtime/t007s3-r8/before-fix-final.out`，SHA-256 `87a699751713eb0964f2bf51b0f65b3dc497878389c8dc829a30ac0492b5a89c`）。

修复：`272d36e3`（`extract.py`；用例；ADR-056；MANIFEST）。修复以后 `tests/unit` 与 `tests/contract` 1561 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档只有已知的那 1 个失败（`reports/runtime/t007s3-r8/after-fix.out`，SHA-256 `af549b1ece402ce2122efc6e09897ad625a7a8f960838ade87a3a87dd2ac02c2`）。

### 第 8 轮修复后的系统调用

在 `272d36e3` 上跟踪 `extract` 入口封住以后的系统调用，工具同第 4 轮，521 份原件：第 2 片的 83 份，两个最大的页面，加上这时 `tests/unit/test_content_extract.py` 交给 `extract` 的页面去重以后的 436 个（转储 450 个，2 个是 XHTML）。都以 0 结束，只有 `brk`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`、`exit_group`，都在白名单里。脚本与结果在 `reports/runtime/t007s3-r8/trace/`（`seen-raw.txt` 的 SHA-256 `452b51bf94eaf703dd2416b0c6a9b20d1d849562eecb0fd1497ce9071fe8523b`），整批的脚本 `reports/runtime/t007s3-r8/run-s3r8.sh`（SHA-256 `1360790f319be7d01a4963953caa9a8ec51318329ac5574a9ce34aaa3e561f79`）与 `run-s3r8-trace.sh`（SHA-256 `22372a5b80d2ae7ad98ae6e184bf00dbc233795701476b0c91e5d2da9148a06e`）。

### 第 8 轮修复后的变异测试

`272d36e3` 的分离检出，两个测试文件（`-x -W error`）未变异 510 个通过。产品代码改了，以前各轮的脚本全部重跑。日志都在 `reports/runtime/t007-mutants/`：
- 本轮的 18 个（`mutants-t007s3-r8.py`，SHA-256 `c035b8925c68c32d0eb6b17a484a0e6ab3d6bc650de637259e90d1975efad946`；自定义元素算行内、行内元素不往外取、`role="main"` 也往外取、只往外取一层，正文里的自定义元素不分开文字、标题里的自定义元素分开文字，列表里的行内元素不拆开、自定义元素也拆开、不含项的也拆开、标记不加在项上、元素前的文字也带标记、元素里最后的文字不带标记、标记留到元素后面、拆开时倒序，http 的链接、图片、`<base>` 不收，追踪像素不删）：16 个被杀，“只往外取一层”与“不含项的也拆开”存活，是缺口，见下（`t007s3-mutants-r8-272d36e3.log`，SHA-256 `953d1ddbe82588e0011c6783628271d01439a26a4a457b3cffe919c746d3341a`）。
- 本轮改了代码、套不上的：5 个按现在的代码改写成 `mutants-t007s3-r8-ported.py`（SHA-256 `c00a880bde8aa9618af07cdd43bad4ea19e9ed3a8084fe0d2883d0055d4983f5`；光秃的列表当正文、正文在列表里，包着块的行内元素一律当容器、有标记的也不分开、标题里的容器分开文字），全部被杀（`t007s3-mutants-r8-ported-272d36e3.log`，SHA-256 `046b7d12113299cf398ee28094df30edc18c7d3b195299f2658ea5bc1d8e2342`）。
- 以前各轮的，套得上的，除下面三个以外全部被杀：第 7 轮的 9 个（`t007s3-mutants-r7-272d36e3.log`，SHA-256 `a5aca2536513ea73a686ecaaaa284c298b6b63c295a05f3f64a137129e9dc65a`），第 7 轮改写的 5 个（`…-r7-ported-272d36e3.log`，SHA-256 `b1badbf8b7f6b1cc092c5ca0bcc4e0281b75a47b1a03dba0af51f4639b6fceeb`），第 6 轮的 8 个（`…-r6-272d36e3.log`，SHA-256 `5cc119cca1087e5e03348bb09d29631f55df3a3b5cfea718bafb404c0b319bdc`），第 6 轮改写的 10 个（`…-r6-ported-272d36e3.log`，SHA-256 `9b0862a77f948c1b008086d6951a08bfb2249f68ab94974e839f09d6ab0eb146`），第 6 轮缺口的 1 个（`…-r6-gaps-272d36e3.log`，SHA-256 `7b42dead076ce078d32e491b4fab05d4cf77b54810c0d6e2ca794393818351e7`），第 5 轮的 5 个里 4 个（`…-r5-272d36e3.log`，SHA-256 `38fb7e623cc2fa4fa425f21e78a92c26cf2a816b2d8f357c0a14d4e66ce60ec0`），第 5 轮改写的 10 个（`…-r5-ported-272d36e3.log`，SHA-256 `563bb49e2cc1ccb56ffd58181d67f543a7372ac9048ed27d8b1152a3bbd99a95`），第 5 轮缺口的 1 个里 0 个（`…-r5-gaps-272d36e3.log`，SHA-256 `5b3085bf8aa764b54da27b9443d220612f4d91bdd75135e7ad6d1f37dc224ca6`），第 4 轮的 17 个（`…-r4-272d36e3.log`，SHA-256 `0ed72dd87ce4cec1c3c3e31cd607bdc85c08ff6428e71c9fb037befa0ad98f7e`），第 4 轮改写的 5 个（`…-r4-ported-272d36e3.log`，SHA-256 `0ec7d7c34a190938bdd0ad5e5755141876dceba3203f15f8b0ce47cee819e1cc`），第 4 轮缺口的 1 个（`…-r4-gaps-272d36e3.log`，SHA-256 `d722eda843724f9b05fbb011b5e98a087e5cc28566384ce1464fee9156002de7`），第 3 轮的 26 个里 25 个（`…-r3-272d36e3.log`，SHA-256 `5803e754320c3c4c7706e76c4829513de90046b3149ab53f581ff2b93f1125ec`），第 3 轮改写的 4 个（`…-r3-ported-272d36e3.log`，SHA-256 `896247dd7a115d0cdd44a4f9c785653313335386686e4b6b432dabcb2e45cc59`），第 3 轮缺口的 4 个（`…-r3-gaps-272d36e3.log`，SHA-256 `da9fa6e6c1ae036444015ce1c7b09c0237e460b39b6ac87f324f5fc8bed339a1`），第 2 轮缺口的 1 个（`…-r2-gaps-272d36e3.log`，SHA-256 `53ede77b4b415f528ece109cb663938df2d5a6fe54e4bdb13f9d7ffb990442e9`），第 2 轮的 17 个（`…-r2-272d36e3.log`，SHA-256 `f04690842217d0bd76d52223d11aa11a07107e85f1c04cc19270409838c7a2a4`），第 2 轮改写的 6 个（`…-r2-ported-272d36e3.log`，SHA-256 `cecc4f76da5ebc85eb3c74504ddb21c5a18d353f295f91ef1eb36fea0eab5926`），第 1 轮的 31 个里 30 个（`…-r1-272d36e3.log`，SHA-256 `9bbb29db1b38aada71733ab93c8c7f38df66016e3d84a6716d0c67cea400e3ae`），这一片以前改写的 17 个（`…-pre-ported-272d36e3.log`，SHA-256 `e31554d6f8eba543b59ad04b2af0821c8396b90205d13b2b3a55934343078dd7`），这一片最早的 83 个（`…-pre-272d36e3.log`，SHA-256 `89aa7dc7901940b6bbbca81b9edf42a25a5f745a8892adc45fd5315ed2f20a15`）。套不上的除了本轮改写的 5 个，都是以前各轮已经改写过的。

存活的三个：
- 第 3 轮的“空的 authority 用页面的”：同前几轮，这个脚本不跑 `tests/unit/test_links.py`，它在第 4 轮缺口的脚本里被杀。
- 第 5 轮的“根的外层链接在读文字时解析”（第 5 轮的脚本与它缺口的脚本里各一次）：仍是等价变异，理由同第 7 轮：正文不会是链接、也不在链接里；本轮往外取时取到的是祖先，同样不在链接里。实测：本轮转储的 450 个页面，449 个找到正文（1 个超过嵌套界限被拒绝），没有一个正文是链接或在链接里（探针同第 7 轮，`reports/runtime/t007s3-r7/root-not-in-a-link.py`，SHA-256 `079ab6403e9ea9546815eac5d48781093632dc99448528e5b4f3a581d54d67b9`；输出 `reports/runtime/t007s3-r8/root-not-in-a-link.out`，SHA-256 `bfb42e3ddab72af10da3c178d1b7cb63d402cc103e6d21f8c0b13b7e6bc92c0c`）。
- 第 1 轮的“正文自己的标记丢了”（找到的正文与它外面的行内元素的标记不加）：是缺口。以前护着它的行（`<del><blockquote>…</blockquote></del>` 这类）现在往外取到页面，删除线照容器读，不再走这一支；这一支在正文是块、外面包着有标记的行内元素时还用得上（`<del><div><p>…</p><p>…</p></div></del>`，段落的父元素是 `div`）。

### 第 8 轮的缺口用例

`59bd9225` 补了三行：`span` 里再包一层 `b` 的引用（往外取每一层，不只一层）；列表里不含项的行内元素照文字读（`<ul><li>甲</li>注<del>删</del>后<br>尾</ul>` 是“甲”下的一段“注删后\n尾”，`<br>` 是换行，删除线不自成一段）；正文是块、外面包着删除线时，删除线加在正文的每一块上（ADR-056 的验收加了这一句；MANIFEST 重新生成）。补完以后 `tests/unit` 与 `tests/contract` 1564 个通过，沙箱用例 163 个通过，其余检查同上（`reports/runtime/t007s3-r8/after-gaps.out`，SHA-256 `102f201cf54fa1b971f5ab0b745491a3f775a81f9964c0c84c2004c5bde20087`）。三个变异写成 `mutants-t007s3-r8-gaps.py`（SHA-256 `0d7705dc7781b59541f0c0dcdfbccc8e7c26aaebceb245f22dfd76bbf99b9056`），在 `59bd9225` 上未变异 513 个通过，三个全部被杀（`t007s3-mutants-r8-gaps-59bd9225.log`，SHA-256 `610778568d60f8d76d5f1f3d8fefda7f30aaad19861d5baba9d830f88479d833`；脚本 `reports/runtime/t007s3-r8/run-s3r8-gaps.sh`，SHA-256 `5474b7c88cd43657560ee29a084a9c9a6806f7b51c83f0a619e3330c6a291875`，同一批里重跑了修复以前的用例与探针）。

第 8 轮到了上限：下一步只对本轮的修复差异（`acce59d9..` 本轮最后的提交）做一次收口复核，没有高、中级意见就合并，有就记 BLOCKED，不再加轮。

## 收口复核（不算一轮）：没有通过，BLOCKED

审核 `acce59d9..4bebea12`，只审第 8 轮的修复差异（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3-closing.json`（审核目录 `codex-review-20261212T124347Z-rclosing.IrVynl` 里 `review.json` 的副本，SHA-256 `cbc1e1d227998bf565042a6abe340d9ed27459e01e5b8a1e53ac20e19d10a18e`）：要修改，1 高 4 中 0 低。五条都核实成立：

- **C-F01（高）只有文字的自定义元素照样按行内文字读。** 核实：`<article>正文<follow-card>欢迎关注</follow-card>结论</article>` 是一段“正文欢迎关注结论”，整段因推广的说法折叠。`blocks_of` 先看元素自己或它里面有没有已知的块，再看 `_flows`；只有文字的自定义元素走不到那一步。第 6 条说自定义元素在标题以外当作容器读，应当是三段，只折叠推广那段。
- **C-F02（中）段落里的 `role="main"` 行内元素照样被越过。** 核实：`<div>旁注<del><p><span role=main>…</span></p></del>尾注</div>`：选中的是 `span`，先往外取到段落外的 `del`，再越过 `del` 取到 `div`，“旁注”“尾注”也读进来；修复以前只读 `del`。第 5 条的例外只看了往外取到的元素，没看选中的那个。
- **C-F03（中，实为回归）直接嵌套的列表在界限以内也会 `RecursionError`。** 核实：`list_of` 新加的 `settle` 让每层多一个栈帧（`blocks_of`、`of`、`blocks`、`list_of`、`settle`），1022–1024 层直接嵌套的 `ul` 超过 `extract` 设的递归上限：修复以前空的读成 0 块、有文字的是 `AST_LIMIT_EXCEEDED`，现在都是 `RecursionError`，子进程里会是 `PARSER_CRASHED`（`reports/runtime/t007s3-r8/closing-probe.py`，SHA-256 `3e3c4a3e02845fc946961576ef2a10f1b688906832dcb1090d2c5c72e79d4ab1`；输出 `closing-probe.out`，SHA-256 `d4791202827ecb01272096473261e47c1e21be1e42ae444b97132a4f39353314`，两版各跑一次）。用例里 1025 层的隐式结束列表项走的不是这条路。
- **C-F04（中）拆开带标记的包装以后，项以外的段落的定位变成列表本身。** 核实：`<ul><li>甲</li><del>删<li>乙</li>尾</del>后</ul>` 里“删”“尾”的 `origin.locator` 从 `ul > del` 变成 `ul`，同包装外面的“后”一样。`settle` 总把列表当作来源。
- **C-F05（中）样本的逐块核对与残留率仍有盲点（只涉及用例）。** 核实：`shown` 把块与块之间、块里的换行都写成换行，图片另比，图片挪了位置、两段并成一段带换行的段落，断言照样通过；噪声在四个字符以内被拆开（`Ho\nme`、`长按\n识别`）时残留率是 0。

按 codex-review 第 6 条：收口复核仍有高、中级问题，第 3 片不合并，记为 BLOCKED（`.ai/state.json` 的 blockers），不再加轮。修改建议（留给人决定是否另开小 PR）：
- C-F01：标题以外，自定义元素不论里面有没有块都当容器（`blocks_of` 里先看 `_flows`），补只有文字的、外面包着 `span` 的、推广折叠的三行。
- C-F02：在用段落外的容器替换选中的元素以前，先看选中的元素是不是 `role="main"` 的行内元素；补段落里、外面又有行内包装的一行。
- C-F03：`settle` 只并已经建好的块，`blocks_of` 回到 `list_of` 这一层调用（或者 `extract` 的递归上限按每层 5 帧算）；补 1024 层直接嵌套的空列表与有文字的列表两行，核对子进程的错误代码。
- C-F04：拆开带标记的包装时记下当前的来源元素，结清时传给 `blocks_of`，出包装时恢复；补多个、嵌套的包装的定位。
- C-F05：按遍历顺序比较可见块的类型、文字与图片地址；残留率在块与块之间另算断点，补图片移位、段落合并、四个字符的噪声拆在两块里的反例。

本片 8 轮的高、中级意见：13、11、9、8、6、6、5、4，收口复核 5。第 8 轮改动带进的回归（C-F03）在收口复核才被发现：本轮的变异测试只改写了规则本身，没有在界限上重跑深度用例。

## 修复分支 `agent/T007-extract-fix`（C-F01 至 C-F05，2026-12-14）

按 BLOCKED 的标准处理办法（向人提议的 D4，还在等人回复）：修复分支从 `3bec4e99` 开出，单独审核修复的差异，轮数上限照旧。

**修复 `21a615bd`**：
- C-F01：标题以外，块是会把文字分开的元素（`_parts`：块、容器、自定义元素，只有文字的也算），或者里面有这种元素的元素，外面包着没有标记的行内元素时也找得到；含自定义元素的 `figcaption` 不当说明。标题里仍只认不是容器的块（`_own`）。
- C-F02：选中的元素是页面用 `role="main"` 标明的行内元素时，正文就是它，在段落、标题里面也是：外面的行内标记照样加在它的文字上，在标题里的读作那一级的标题；在代码（`pre`）里的不算，照旧往外取，代码整块照原样读（D11）。
- C-F03、C-F04：`list_of` 不再用嵌套的 `settle` 函数，项以外的内容在自己这一层结清，所以直接嵌套的列表每层仍是 4 个栈帧（`list_of`、`blocks_of`、`of`、`blocks`）；另用一个来源栈记下包着它的带标记的元素，项以外的块定位在那个元素上，几个、套着的各是各的。
- C-F05（只改用例）：两个样本逐块比对类型与文字，图片在它原来的位置；残留率把各块去掉空白以后接起来再找四个字符的噪声，拆在一块之内或两块之间都找得到；另有反例：图片挪到末尾、两段并成一段，逐块比对都不通过。
- ADR-056 第 5、6、9 条与验收同步。

证明（`reports/runtime/t007s3-fix/`；`tests.patch` SHA-256 `ed05a0d4868f79c72bb7c18aa5949ffcd61d9169418afe98ce074c64ab390e2d`，`code.patch` SHA-256 `64c576732ef649cd14ca90f06a16cf04f69ac80622187fc3b80d20a46482b767`，`mutants.py` SHA-256 `4ccb05c8122df68107b354c3aa69ac3de9ee78d9e33105be37718875a5647671`，`run.sh` SHA-256 `750002d36426bbd08f9a14de26bdb4c2cf4d44ffa644d2c6393e8a1cda89d783`；输出 `run.out` SHA-256 `6506e4711e118d7c76df68000a85964a616d2ff275280746ee94439507df5778`）：
1. 新用例在 `3bec4e99` 的代码上失败 11 个：段落里的 `role="main"` 3 个、标题里的 1 个、标记留在主区文字上 1 个、只有文字的自定义元素 3 个、包装里项以外的定位 1 个、含自定义元素的图注 1 个、直接嵌套的列表 1 个（`RecursionError`）；其余 356 个通过。代码里的 `role="main"` 那一行在旧代码上也通过，它护的是例外的边界。C-F05 的用例在旧代码上通过：它们改的是核对的办法，不是规则。
2. 加上修复以后，9 个变异体都被杀：只有文字的自定义元素照文字读；行内元素里的自定义元素找不到；含自定义元素的图注当说明；段落里的主区被越过；代码里的主区也当正文；标题里的主区读成段落；项以外的内容多一层调用（`RecursionError`）；项以外的块都定位在列表上；都定位在最外层的包装上（`mutants.log`，SHA-256 `ece1ab7c966eedab3c9af9f4f1178e2f3d4e893d686e5f9b9393ace221553727`）。
3. `tests/unit tests/contract` 1581 个通过，`tests/security/test_content_sandbox.py` 164 个通过（加了 1024 层直接嵌套、末层有文字的列表经子进程是 `AST_LIMIT_EXCEEDED`）；ruff、格式、mypy 通过。manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。
4. 修复前那次运行用了 494 秒：`--durations` 显示最慢的用例只要 1.07 秒，时间花在 pytest 把旧代码约 5000 层的 `RecursionError` 回溯写成失败报告上；“多一层调用”的变异体那次同样用了 485 秒。修复后的代码不走这条路。
5. 没有重跑系统调用的追踪：本轮只改纯 Python 的读法，不加新的调用。


### 修复分支第 1 轮：5 中，全部修复

审核 `3bec4e99..ab61dd6a`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3fix-r1.json`（审核目录 `codex-review-20261215T030149Z-r1.wVxUwS` 里 `review.json` 的副本，SHA-256 `78eb5acb340346624f11edfb78563b1a1067844d7425e124a65e897bb0dcb047`）：要修改，0 高 5 中 0 低，另有 1 条后续。都核实成立：

- **F01（中）行内主区从标题外面继承级别，隔着引用、列表也继承。** 核实：`<h2>题<blockquote><p><span role=main>…</span></p></blockquote></h2>` 读成二级标题。`extract` 往上看祖先时遇到标题就设级别，没有像 `_Cleaner.of` 那样在不是容器的独立块（`OWN_BLOCKS`）处清掉。修复：祖先是 `OWN_BLOCKS` 时级别清空，标题设自己的级别；补引用（里面另有自定义元素）、列表项、图注三行，另有一条核对二、三级标题的用例。
- **F02（中）包着列表项的行内主区丢了列表。** 核实：`<ol start=7><del role=main><li>甲</li>注<li>乙</li></del></ol>` 读成三个顶层块，`start=7` 没了，“注”不再归第一项。修复：选中的行内主区在列表里（包着项，或者散在项之间）时，按那个列表读它（`list_of` 新加 `within`，只读主区这一段），主区的标记加在各项上、不重复加；补有序列表带删除线、无标记的 `span`、主区以外还有项三行。
- **F03（中，只涉及用例）逐块核对看不到图片自己的文字与没有文字的块。** 核实：在图片的 `text` 里放噪声、插一个分隔线，旧的 `visible` 照样相等。修复：`visible` 列出每一块的类型与它自己的文字（空的也列），图片后面再列地址、alt、图注；样本的期望补上列表、引用、图片这几块。
- **F04（中，只涉及用例）正文拆在两块里时被误报为噪声。** 核实：博客样本第三段在 separate 与 database 之间拆成两块，残留率 4/218（约 1.83%，拼起来的 `separatedatabase` 含噪声 `Related` 的四字符片段 `ated`）。修复：先把各块去空白后接起来，再从整串里去掉正文（长的先去），剩下的才找噪声。
- **F05（中，只涉及用例）每层带一项的深度用例超过了 DOM 上限。** 核实：`"<ul><li>a</li>" * DOM_DEPTH + "x"` 最里层的项在第 1025 层，在 `_bounded` 就被拒，走不到 `list_of`。修复：改成 `"<ul><li>a</li>" * (DOM_DEPTH - 1) + "<ul>x"`，正好到上限。
- 后续（低，基线已有）：残留率按噪声里的位置计数，`Home` 显示两次只算 4 个字符。已改成按输出里的位置取并集（两次算 8 个），补一行。

ADR-056 第 5 条与验收同步（标题级别不隔着引用、列表、图注继承；列表里的行内主区按那个列表读；逐块核对与残留率的说法）。

**修复 `e5c0e5bc`**。证明（`reports/runtime/t007s3-fix/r1/`；`tests.patch` SHA-256 `cdbee59e41c09d0847beeb2645ca3a0033a2b9a32517bbf2628d631a41f04527`，`code.patch` SHA-256 `a834538bfb025a19610b5002a481a289b4616beec8744bf892273b04e3b03b0e`，`mutants.py` SHA-256 `c332d1a0bec0e230571b398ad58043748cc11c3048cdb88b32879c4ae01f5c22`，`helpers_before.py` SHA-256 `82caf82fbd772c45de87ff3791484a64fdc3eb61e83fee23720cdd11ded04a46`，`depth_before.py` SHA-256 `3ba70bde540d1f4117ca5b729f42232454325d9a190d7d71902f80c9aab69640`，`run-r1.sh` SHA-256 `65399b40328f62706e582623ee98b4d81373bfc822494a3b0fba0d4b951efbb3`；输出 `run-r1.out` SHA-256 `4a5af045f0d04d2288120ef6256f8b580468ce812a1d8fa0f20a0695db730ac2`；提交的改动与两个补丁逐字节相同）：
1. 新用例在 `ab61dd6a` 的代码上失败 4 个：标题里隔着引用、列表项、图注的主区 3 个（F01），列表里的主区 1 个（F02）；其余 371 个通过。二、三级标题里的主区那条在旧代码上也通过，它护的是级别本身（下面“固定为一级”的变异体靠它杀）。
2. `ab61dd6a` 的核对函数（`helpers_before.py`，直接调用旧文件里的函数）：正文拆在两块里，残留率 0.0183（4/218，F04）；`Home` 显示两次只算 4 个字符（后续）；插一个分隔线、图片自己的文字里放噪声，逐块比对照样相等（F03）。
3. 深度（`depth_before.py`）：本轮的输入（每层一项，正好到上限）在 `3bec4e99` 的代码上是 `RecursionError`，在 `ab61dd6a` 与本轮的代码上是 `AST_LIMIT_EXCEEDED`；原来的输入（多一层）三份代码都是 `AST_LIMIT_EXCEEDED`，在 `_bounded` 就被拒。所以新输入走到了 `list_of`，护的是 C-F03 的修复。
4. 加上本轮的改动，17 个变异体都被杀（`mutants.log`，SHA-256 `aba82dab16fcb2bcad9fa8d77c19c9772ae21b322e72652afa51c3d3ac5cdbf5`，对整个 `test_content_extract.py`）：本轮 9 个（级别隔着独立块照样继承、标题里的主区固定为一级、列表里的主区单独读、主区的标记在项上加两次、列表的其他项也读进来、没有文字的块看不到、图片自己的文字不读、正文按块去掉、噪声片段只算第一次出现）；修复时的 8 个重跑。修复时的第 9 个（“标题里的主区读成段落”）套不上了：那一行已改写，同一规则由本轮的两个级别变异体守着。
5. `tests/unit tests/contract` 1589 个通过，`tests/security/test_content_sandbox.py` 164 个通过；ruff、格式、mypy 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。整批 585 秒，其中“项以外的内容多一层调用”的变异体占 485 秒（pytest 写 `RecursionError` 的长回溯，同修复时）。

### 修复分支第 2 轮：4 中，全部修复

审核 `3bec4e99..4ee88851`（xhigh，gpt-6.3-astra：审核目录 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3fix-r2.json`（审核目录 `codex-review-20261215T033416Z-r2.CWeubB` 里 `review.json` 的副本，SHA-256 `e5c37316fb8d84a91666d58a996722af699ce0147c00ee33f06c531ae9fdca33`）：要修改，0 高 4 中 0 低（上一轮 5 条，减少）。审核核对了补丁哈希与用例数，都与记录相符。都核实成立：

- **F01（中）隔着容器的行内主区也被当成列表的。** 核实：`<ol start=7><li>前</li><my-card><span role=main>正文内容</span></my-card><li>后</li></ol>` 读成带 `start=7` 的列表和空的项。`find_parent(["ul", "ol", "li"])` 越过了中间的自定义元素。修复：主区所在的是它外面第一个会把文字分开的元素（块、容器、自定义元素），只有那是 `ul`、`ol` 时才按列表读；隔着容器、自定义元素或在列表项里的，只读主区自己。补三行（自定义元素、`div`、列表项）。
- **F02（中）主区在带标记的元素里时，项外内容的定位丢了那个元素。** 核实：`<ol start=7><del><span role=main><li>甲</li>注<li>乙</li></span></del></ol>` 里“注”的定位是 `ol`，`role=main` 移到 `del` 上时是 `ol > del`。修复：列表与主区之间带标记的行内元素作为 `list_of` 来源栈的起点（它们的标记已经加上），`list_of` 只收自己打开的那些。补一条用例：两种写法的定位与标记相同，都是 `ol > del`。
- **F03（中，只涉及用例）噪声夹在一段黄金正文中间时，正文被算成噪声。** 核实：博客第三段在 `It is` 后断开、中间插一块 `Home`，残留率是 8/222，只有 4 个字符是噪声：整段替换落空，`separatedatabase` 里的 `ated` 又被当成 `Related` 的片段。修复：先用 `difflib` 按顺序对上黄金正文、去掉它占的字符，再在剩下的文字里找噪声。
- **F04（中，只涉及用例）不包着项的列表主区没有用例。** 补 `<ol start=7><li>前</li><del role=main>独立正文</del><li>后</li></ol>`：自成一项的有序列表，从 7 开始，删除线在那一段上。

**修复 `0ab8848c`**。证明（`reports/runtime/t007s3-fix/r2/`；`tests.patch`、`code.patch`、`mutants.py`、`helpers_before.py`、`run-r2.sh` 的 SHA-256 在 `run-r2.out` 开头；`run-r2.out` SHA-256 `67b6199c1dfed868243e2a60a0b1023cd43af8ccbd6d1074d75cd2ca6463a369`；提交里代码、ADR 与用例的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 新用例在 `4ee88851` 的代码上失败 2 个（F01、F02），其余 375 个通过。F04 那一行在旧代码上也通过：它护的是规则（下面“不包着项的主区不按列表读”的变异体靠它杀）。
2. `4ee88851` 的残留率（`helpers_before.py`，直接调用旧文件里的函数）在 F03 的输入上是 8/222。
3. 加上本轮的改动，21 个变异体都被杀（`mutants.log`，SHA-256 `7e59aa53ad07c5ce54213a5d32b56ed46b2fab1e124d16404b6df536979080af`）：本轮 5 个（隔着容器也按列表读；项外内容定位在列表上；不包着项的主区不按列表读；正文只在整段出现时去掉，即第 1 轮的写法；正文按块去掉，第 1 轮 F04 的变异体改写到新代码上）；第 1 轮的 8 个与修复时的 8 个重跑。
4. `tests/unit tests/contract` 1591 个通过，`tests/security/test_content_sandbox.py` 164 个通过；ruff、格式、mypy 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。整批 585 秒，“项以外的内容多一层调用”的变异体占 481 秒（同前）。
5. 收敛：第 1、2 轮依次 5、4 条中级。

### 修复分支第 3 轮：2 中，全部修复

审核 `3bec4e99..be8df37b`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T040309Z-r3.Cw82Io` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3fix-r3.json`（`review.json` 的副本，SHA-256 `a4bbdcfab2a02a6fb5f2459eee167186d62bbd6906cfea4fbddfc11456e701b2`）：要修改，0 高 2 中 0 低（上一轮 4 条，减少）。都核实成立：

- **F01（中）带标记、不包着项的列表主区，项外内容的定位丢了主区。** 核实：`<ol start=7><li>前</li><del role=main>独立正文</del><li>后</li></ol>` 里那一段的定位是 `ol`，第 5 条说是包着它的带标记的元素，即 `ol > del`。主区自己被排除在来源栈以外，`list_of` 又只把含 `li` 的行内元素当包装。修复：列表里的主区按它里面的内容读，主区自己有标记时，它是 `list_of` 起始来源里最里面的一个（标记同正文外面别的标记一样加上），所以它里面项外的内容，不论包不包着项，都定位在它上面。F04 那一行补核对定位。
- **F02（中，只涉及用例）先对齐正文、再按四个字符找噪声，会漏掉噪声。** 核实：标题后面插一块 `Tags`，`SequenceMatcher` 把它末尾的 `s` 对到标题末尾，剩下 `sTag`，找不到 `Tags`，残留率是 0；博客八条噪声放在八个位置上（七块之间、最前与最后；第 4 轮 F03 更正，原写作九个），64 种里漏 2 种。修复：残留率改成“黄金正文按顺序对不上的字符都算噪声”，不论是哪一条噪声：黄金正文都显示时（保留率同一用例核对），算出的数不会少于正文以外显示的字符。新用例把两个样本的每一条噪声单独成块，放到每两块之间、最前与最后，都照它的字符数算。

**修复 `dbb87fdb`**。证明（`reports/runtime/t007s3-fix/r3/`；各文件的 SHA-256 在 `run-r3.out` 开头；`run-r3.out` SHA-256 `928b9842022e8e4996bcf6a42f506dec74a4cbeff0ad9222d307ba2270f00ff0`；提交里代码、ADR 与用例的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 新用例在 `be8df37b` 的代码上失败 1 个（F01 的定位），其余 378 个通过。
2. `be8df37b` 的残留率（`helpers_before.py`，直接调用旧文件里的函数）：博客 64 种摆法里算错 2 种（`Home` 放在第 4 块后、`Tags` 放在第 1 块后，都算成 0，应为 4），公众号 6 种都对。
3. 加上本轮的改动，22 个变异体都被杀（`mutants.log`，SHA-256 `56d707438f64c8225a9424dd5a6a8f2b423356522ab81d1c0a7a9f3746d04265`）：本轮 2 个（主区自己不进来源栈；主区当作列表的一个子元素读，标记加两次，即第 1 轮那个变异体在新代码上的写法）；残留率的 3 个（第 2 轮的对齐以后按四个字符找；第 1 轮的整段才去掉；按块去掉）；第 2 轮的 3 个、第 1 轮的 6 个与修复时的 8 个重跑。第 1 轮“噪声片段只算第一次出现”的变异体去掉了：残留率不再按片段找。
4. `tests/unit tests/contract` 1593 个通过，`tests/security/test_content_sandbox.py` 164 个通过；ruff、格式、mypy 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。整批 587 秒（同前，482 秒是那个多一层调用的变异体）。
5. 收敛：第 1、2、3 轮依次 5、4、2 条中级。

### 修复分支第 4 轮：2 中 1 低，全部修复

审核 `3bec4e99..32b1e220`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T042515Z-r4.5k1tvB` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3fix-r4.json`（`review.json` 的副本，SHA-256 `6cd3525a0b950cf822f67feb4b94a11780f821939c0af9e0afd32a4e03f2b36a`）：要修改，0 高 2 中 1 低（上一轮 2 条，没有减少；连续两轮不减少才停审，继续）。都核实成立，都只涉及用例与记录，代码没改：

- **F01（中，只涉及用例）残留率的 `SequenceMatcher` 不是最长公共子序列。** 核实：`residue(["10000"], ["10", "Home", "000"])` 得 5/9，应为 4/9；博客第三段写成 `querie[Rela]s [t]st[ed]ay`（方括号里是插入的噪声块）得 8/225，应为 7/225。修复：残留率 = 显示的字符数减去黄金正文与它们的最长公共子序列的长度（`_accounted`，逐行的动态规划），除以显示的字符数；去掉 `difflib`。新用例：上面两个反例；只显示了一部分黄金正文（`10000` 对 `10`、`Home`，4/6）；博客每一条噪声逐字插进黄金正文里（每隔 1 个、每隔 2 个字符插一个，起点每 11 个字符一个；第 5 轮 F04 指出，末尾放不下时最后几个字符挤在正文末尾，第 5 轮起只取放得下的起点），都照它的字符数算。
- **F02（中，只涉及用例）列表主区外面有两个带标记的元素时，起始来源的顺序没有用例。** 核实：把 `reversed([root, *between])` 改成 `[root, *between]`，`<ol><del><sub role=main>…</sub></del></ol>` 里项外内容的定位从 `ol > del > sub` 变成 `ol > del`，现有用例全部通过。修复：补这个包着项与不包着项的两种写法，定位是 `ol > del > sub`，两个标记依次是 `del`、`sub`。
- **F03（低）第 3 轮的记录把博客的插入位置写成了九个。** 更正为八个（上面第 3 轮那一条）。

**修复 `cd667a54`**。证明（`reports/runtime/t007s3-fix/r4/`；各文件的 SHA-256 在 `run-r4.out` 开头；`run-r4.out` SHA-256 `e011e122b6be53954cff3491540ada3a345eaa29fd3de7f112eb74db57e995ba`；提交里用例的改动与 `tests.patch` 逐字节相同）：
1. 缺口：F02 的变异体在 `32b1e220` 的用例上 379 个全部通过。
2. 加上本轮的用例，7 个变异体都被杀（`mutants.log`，SHA-256 `e6d134d1c3d8afb85cca9fe50dd7a0624a9d29c84d1eddd9d892ad4dfa141764`）：F02 的一个；残留率回到第 3 轮的贪心匹配；动态规划的两处错误（匹配时取上方而不是对角线，同一个显示的字符会被算多次；对角线不往下带）；以前各轮残留率的 3 个改写在新函数上。代码没改，代码的变异体不重跑（用例只增不减）。第一次跑（`first/`，`run-r4.out` SHA-256 `4c3c8bf23c410b40c935dd4ee493d10e487d5e49a83ba2427b248c0b81c062be`）“取上方”的那个存活：黄金正文全部显示时它与最长公共子序列相等，于是补了只显示一部分的那一行，第二次全部被杀。
3. `tests/unit/test_content_extract.py` 381 个通过；ruff、格式、mypy 通过。整批 32 秒。
4. 收敛：第 1 到 4 轮依次 5、4、2、2 条中级。

### 修复分支第 5 轮：3 中 1 低，全部修复；停审

审核 `3bec4e99..81174280`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T043830Z-r5.cOlWY8` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s3fix-r5.json`（`review.json` 的副本，SHA-256 `8fb4165fba613d88a7ac584ef0bbe4435d18236e96644c84ac995a78e5e8de6d`）：要修改，0 高 3 中 1 低，1 条跟进。第 3 到 5 轮依次 2、2、3 条中级，连续两轮没有减少：按停审规则（`.claude/skills/codex-review/SKILL.md` 第 6 条）本轮修完以后停审，对修复差异做一次收口复核。都核实成立，都只涉及用例与记录，代码没改：

- **F01（中，只涉及用例）显示的内容去掉空白以后为空时，残留率除以 0。** 核实：`residue(["正文"], ["\u3000"])`、`residue(["正文"], [])` 抛出 `ZeroDivisionError`；只有空白的代码块、没有文字的图片是抽取允许的输出。修复：什么都没显示（或只有空白）时残留率是 0。
- **F02（中，只涉及用例）没有用例分得出不管先后的算法。** 核实：`_accounted` 换成两个 `Counter` 的交集，或者不匹配时取对角线而不是上方，`81174280` 的用例全部通过。修复：补 `residue(["abcde"], ["bc", "a"]) == 1/3`（`a` 在黄金正文里排在 `bc` 前面，显示在它们后面就不算它的）。
- **F03（中，只涉及用例）列表主区外面确有两个带标记的元素的情况没有用例。** 核实：把 `reversed([root, *between])` 改成 `[*between, root]`，`81174280` 的用例全部通过；`<ol><del><sub><span role=main>…</span></sub></del></ol>` 的定位应是 `ol > del > sub`。修复：补这一行，定位是 `ol > del > sub`，两个标记依次是 `del`、`sub`。
- **F04（低）第 4 轮记录说逐字插入的间隔是 1 或 2，末尾放不下的组合并非如此。** 修复：用例只取放得下的起点（不再截到末尾），第 4 轮那一条的记录随之补注。
- 跟进（不是本轮引入的）：样本核对的保留率按整块黄金正文是否出现来算；以后若用于只保留了一部分正文的评测，要另做按字符的保留率。记在这里，没有改。

**修复 `67170376`**。证明（`reports/runtime/t007s3-fix/r5/`；各文件的 SHA-256 在 `run-r5.out` 开头；`run-r5.out` SHA-256 `c4a00319c9aff86937ea4cd3f5431e364f4bb40cc386f5e94eb11a5405892670`；提交里用例的改动与 `tests.patch` 逐字节相同）：
1. 缺口：F02 的两个、F03 的一个变异体在 `81174280` 的用例上 381 个全部通过（`gap-before.log`，SHA-256 `0634b98c9f4c34181d745fdb5391609e8aea62a223fb9f06cf5e099cdbe3626c`）。
2. 加上本轮的用例，11 个变异体都被杀（`mutants.log`，SHA-256 `e2d31feeb7a4fae3192a219b76496cf62607d6eec6b28d735c483103c68d7bb6`）：本轮的 3 个；去掉空的判断（F01，除以 0）；第 4 轮的 7 个重跑（6 个改残留率，1 个改 `extract.py` 的来源顺序；杀死其中几个的逐字插入用例改了）。更早各轮只改代码的变异体不重跑：代码没改，杀死它们的用例也没改（收口复核 F01 更正，原写作“代码的变异体不重跑”）。
3. `tests/unit/test_content_extract.py` 381 个通过；ruff、格式、mypy 通过。整批 60 秒。
4. 收敛：第 1 到 5 轮依次 5、4、2、2、3 条中级，停审；下一步对 `81174280..` 本轮修复的差异做收口复核（不算一轮）。

### 修复分支的收口复核（不算一轮）：通过

审核 `81174280..9a18ad32`，只审第 5 轮的修复差异（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T044756Z-rclosing.kqIJAZ` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s3-fix/review-closing.sh`）。`reports/runtime/t007-review/t007s3fix-closing.json`（`review.json` 的副本，SHA-256 `f3d60fa0037effea91f524ef6b35d6be357f49687215bd5bc215afcf9d4e5d13`）：通过，0 高 0 中 1 低，1 条跟进。结论：F01–F04 修复正确，符合 ADR-056 第 5 条及验收；残留率与独立枚举的 132,496 组输入一致，新断言能识别目标变异，修复前后都是 381 个用例；没有新的高、中级问题。

- **F01（低）第 5 轮记录里变异体重跑范围的说法前后矛盾。** “第 4 轮的 7 个重跑”里有一个改的是 `extract.py`，与“代码的变异体不重跑”不能同时成立。已在上面第 5 轮那一条更正（只改记录）。
- 跟进：同第 5 轮的跟进（保留率按整块算），已记，没有改。

**结论：修复分支通过。** 修复了这一片收口复核的 C-F01 至 C-F05 与修复分支 5 轮的 16 条中级、2 条低级，都只在测试与说明之外动了 `extract.py`（C-F01 至 C-F04 与第 1 至 3 轮的代码修复）。按 D4，合并顺序照旧：第 1、2 片与 T006 的堆栈合入以后，这一片连同修复分支开 PR。

