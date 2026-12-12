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
