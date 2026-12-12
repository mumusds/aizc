# T007 第 2 片审核记录：在有界的子进程里读取原件（ADR-055）

本片叠在 T007 第 1 片 `agent/T007-ast` 上（审核范围是相对它的三点差异），审核合同是 ADR-055 第 1–5 条，以及它引用的 docs/16 第 7 节、docs/17、docs/10 第 3 节、`fetching.warc_record`（ADR-050 第 3 条）、`validation/reference_v2.py` 与 `validation/requirements.txt`。

本片的改动：
- 合同（提交 `577563d`）：ADR-055；docs/29 第三十七批；`MANIFEST.json`。
- 实现（提交 `007d3ef`，合入第 1 片的审核记录 `e78df36`，变异测试以后 `93c0e5b`、`b530a35`、`8108d98`、`d25dff5`）：后端依赖 `beautifulsoup4` 4.14.3（`backend/pyproject.toml`、`uv.lock`，连同 `soupsieve` 4.1.1）；新文件 `backend/app/content/page.py`（`read_record`、`encoding`、`decoded`）、`sandbox.py`（`spawn`、`run`、`answer`）、`child.py`（`guard`、审计钩子、入口 `page`）；新测试 `tests/unit/test_content_page.py`、`tests/security/test_content_sandbox.py`。手写约 600 行，其中测试约 300 行。

审核之前：两个测试文件 83 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；T006 第 4–7 片与 T007 第 1 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s2.py`：44 个变异体，每个去掉或削弱一条规则（WARC 记录的版本、记录类型、长度、结尾、字段重复、不是字段的行、ASCII 头部；编码的字节序标记、回复的 charset 先于 `<meta>`、只读前 1024 字节、WHATWG 标签对应、只用标准里的编码、`<meta>` 里的 UTF-16、去掉字节序标记、坏字节替换；杀整个进程组、自己的会话、不带 worker 的环境、写入上限的代码、非 0 结束、回答的形状与错误代码、坏 JSON；内存、CPU、写入三个上限、恢复 `SIGXFSZ`、不写字节码、审计钩子与它拒绝的每一类事件、以写方式打开、标题的空白折叠、只解析 HTML），在分离的检出里各跑一次两个测试文件（`-x -W error`）。

- `93c0e5b`：日志 `t007s2-mutants-93c0e5b.log`（SHA-256 `09ed155cc97f9bfd07754e6b781d7afdecc76095612f177f9fdf26c2fccc5ceb`）记 44 个全部被杀，**这一次不算数**：“没有审计钩子”的变异体让测试的子进程在固定路径 `/tmp/written-by-a-parser` 真的写出了文件，测试断言“没有写出”，于是之后排在它后面、本该存活的变异体也都因为这个残留文件失败。删掉残留文件，测试改为在 pytest 给每个用例的临时目录里检查（`b530a35`），重跑。
- `b530a35`：日志 `t007s2-mutants-b530a35.log`（SHA-256 `103200cbda2589df5f84cdeabb98ce162d302d0171167a5bab997b3ef506cff7`）。未变异 78 个通过；44 个里 43 个被杀，1 个存活：“不看打开方式的字符串”。查审计事件：内置 `open`、`os.open`、`open_code` 给钩子的参数都是（路径，模式字符串或 None，整数 flags），写方式一定在 flags 里，模式字符串那条判断是多余的。
- 修复 `8108d98`：审计钩子只看 flags，flags 不是整数或缺少时也拒绝；`d25dff5`：直接测试钩子：读不出 flags 的打开与要写的打开被拒绝，只读的打开放行。脚本去掉“不看模式字符串”，换成“flags 缺少或不是整数时放行”。
- `d25dff5`：日志 `t007s2-mutants-d25dff5.log`（SHA-256 `f032fc5c12548ae15dd635e4df2b0b281082fa46c84824695a42b14b50cfdbde`），脚本 SHA-256 `9613f9f90b3ad1f68ac5001e04939d4fbd2b40b9f136203e5d01f798b61b1dda`。未变异 83 个通过；44 个全部被杀。跑完以后 `/tmp/written-by-a-parser` 不存在。

## 门禁

`90df617` 上在分离的检出里跑 `scripts/run_gates.py --established`（`TECHVAULT_TEST_DATABASE_URL` 指向本机的 PostgreSQL 17）：G0、G1、G2、G3、G4、G6 全部 PASS（G2 956 个，G3 385 个，G4 190 个，G6 2032 个用例通过），工作区干净。结果 `reports/runtime/t007s2-gates-90df617/gates.json`（SHA-256 `076636d6dccece3c67f0b31864e31f710d1f9d0b36f5b6b2c9b466780284c15c`），各档日志在同一目录。

## 第 1 轮

审核 `8b7305cc...602194ff`（相对第 1 片 `agent/T007-ast` 的三点差异；xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s2-r1.json`（审核目录 `codex-review-20261212T025024Z-r1.MlEhyE` 里 `review.json` 的副本，SHA-256 `ec58f7ff1aa6f90e7e9c814cc6be75c8614e80e82ec0d876d5c98e641adc8302`）：要修改，5 高 4 中 0 低，没有跟进。9 条都核实成立。

- **R1-F01（高）子进程读得到 worker 的配置与各工作区的原件。** 核实：子进程与 worker 同一个用户、同一套挂载（生产模板里 worker 挂 `app_config` 与 `objects` 卷），审计钩子放行任何只读的打开；不带环境变量只是不带，读文件不受限。docs/17 第 4 节要解析进程“不带 cloud/GitHub token”，配置文件里有数据库口令与加密主密钥。修改：新的 `backend/app/content/confine.py` 用 Landlock 限制子进程：只能读运行时（`sys.path` 里的目录，`child.runtime()`），任何地方都不能写、建、删、改名、链接、执行文件（这一版 Landlock 有的文件权利全部处理，只给运行时读的两种），已打开的输入与回答不受影响。ADR-055 第 4 条写明。用例：只有内核限制、没有审计钩子的子进程读不到测试目录里的“配置文件”、列不了目录、读不到父进程的 `/proc/<pid>/environ`（`EACCES`），追加、新建都不行（`EACCES`），删、改名、建目录、建链接都不行（`EPERM`，seccomp 先拦），文件原样；每条都与不设限的子进程对照，那边都能做到。能读运行时、导入没导入过的模块。
- **R1-F02（高）禁网与禁止进程只靠审计钩子的黑名单。** 核实：审计事件只在经过 Python 的路径上触发（PEP 578 写明审计钩子不是沙箱），子进程仍在 worker 的网络命名空间里；原有用例只断言 `PARSER_CRASHED`，分不出是钩子拦下还是连接本身失败。修改：`confine.py` 在 Landlock 之后装 seccomp 白名单（x86_64 的系统调用号）：只放行读文件、内存、自己的信号处理、时间与等待、查询自己、结束这几类调用；`kill`、`tkill`、`tgkill`、`rt_sigqueueinfo`、`rt_tgsigqueueinfo` 只能对自己，`prlimit64` 只能对自己或 0；别的调用（套接字、`fork`、`clone`、`exec`、`ptrace`、`process_vm_*`、`pidfd_*`、`perf_event_open`、`io_uring_*`、`prctl` 等）都是 `EPERM`，别的 ABI 的调用杀死进程；先 `no_new_privs`。白名单是用 ptrace 记下本机 CPython 3.12 解析 83 份原件（每个编码各一份回复里写的、一份 `<meta>` 里写的，GBK 页面、不是 HTML、不是 WARC）时实际用到的 16 种调用，再加同类调用的各种写法定下的（脚本 `reports/runtime/t007s2-r1/trace/`）。内核设不了（不是 x86_64、没有 Landlock）就不读输入。审计钩子保留为第二层。ADR-055 第 4 条与“代价”写明。用例：单元用例按内核的方式运行过滤器（白名单放行，28 种别的调用与 x32 的调用 `EPERM`，32 位 x86 的调用杀死，信号与资源上限只对自己，对自己的进程组、对 -1 都不行）；安全用例在只有内核限制的子进程里：建不了四种套接字、连不上本机监听的端口（监听方确实没收到连接）、`fork`、`posix_spawn`、`exec` 不行、向邻近进程发信号、取它的 pidfd、读它的资源上限不行，对自己可以；每条都与不设限的同一操作对照。
- **R1-F03（中）失去回收权以后仍按号杀进程组。** 核实：`SIGCHLD` 被忽略或别的 wait 先回收了子进程时，`waitid` 报 `ECHILD`，`finally` 照样 `killpg(child.pid)`。修改：`spawn` 在 `SIGCHLD` 被忽略时不启动（`RuntimeError`）；`_ended` 报 `ECHILD` 时不发任何信号，记 `PARSER_CRASHED`；别的异常（任务丢了、中断）照样先杀整个进程组再抛出。ADR-055 第 4 条写明。用例：等待以前别的 wait 回收了子进程：`PARSER_CRASHED`，`killpg` 一次也没调用；`SIGCHLD` 被忽略时不启动；等待被打断时子进程留下的进程被杀。
- **R1-F04（中）worker 异常结束时子进程失去墙钟时限。** 核实：时限全靠父进程的 `_ended` 与 `finally`；worker 的看门狗 `SIGKILL`、`os._exit` 都跳过它们，子进程在自己的会话里，阻塞着不耗 CPU。修改：子进程设 `PR_SET_PDEATHSIG` 为 `SIGKILL`，再核对父进程仍是命令行传来的那个（已经结束就不读输入）；seccomp 不许 `prctl`，撤不掉。用例：一个起动进程经 `sandbox.spawn` 启动设了限的子进程，子进程设好限（`/proc/<pid>/status` 里 `Seccomp: 2`）以后起动进程被 `SIGKILL`，子进程随之结束；父进程号不对时设不了限；设了限的子进程撤不掉 `PR_SET_PDEATHSIG`（`EPERM`，不设限时可以）。
- **R1-F05（高）WARC 读回收写入端不会写出的记录，几千位的长度让子进程崩溃。** 核实：缺 `WARC-Record-ID`、`WARC-Date` 的记录照样读出；4,301 位的 `Content-Length` 通过 `isdigit` 以后 `int()` 抛 `ValueError`（子进程里是 `PARSER_CRASHED`，不是 `WARC_INVALID`）。修改：头部整段按 `warc_record` 写出的七行匹配（字段名的写法、顺序、冒号后的一个空格、值的格式：小写的第 4 版 UUID、真有的 UTC 时刻、http(s) 的绝对 URI、小写的媒体类型与可选的 charset、没有前导 0 的长度），长度按文字与正文的实际长度比较，不转成整数。ADR-055 第 2 条写明。用例：缺记录号、日期、类型，记录号不是 UUID 或大写，日期不存在、带时区、带小数，类型大写、不是媒体类型、带别的参数，长度有前导 0、有 5,000 位、带正号，字段换顺序、多一个字段、名字换大小写、冒号后没有空格，目标不是 URI、不是 http(s)、带空格、带坏的转义，结尾换成别的字节：都是 `WARC_INVALID`。
- **R1-F06（高）`<meta>` 用正则找，注释里的也算，声明了不支持的编码就不再找。** 核实：`META.search` 只取第一处文字匹配，注释里的 `<meta charset=gbk>` 让 UTF-8 的标题成了乱码；先声明 UTF-7、再声明 GBK 的页面回落到 UTF-8。修改：按 HTML 标准 13.2.3.2 的预扫描整个实现（`page.prescan`：UTF-16 的 XML 声明开头；注释、别的标签与 `<!`、`</`、`<?` 照算法跳过；属性照“get an attribute”读；`charset` 属性，或 `http-equiv` 为 `content-type` 时 `content` 里的 charset；同名属性取第一个；声明了标准里没有的编码的 `<meta>` 跳过、找下一个；字节用完时读 XML 声明）。ADR-055 第 3 条写明。用例 33 个，含审核的两个样本（断言解出的标题文字）。
- **R1-F07（高）标签按 Python 的编解码器别名读。** 核实：标准的标签 `iso-8859-9`（windows-1254）因为 Python 的 `iso8859_9` 不在允许的集合里回落到 UTF-8；标准以外的 `utf_8` 被收下，压过了页面里有效的 GBK。修改：标签只认 WHATWG Encoding 标准的标签表（`page.ENCODINGS`、`LABELS`，按 `encodings.json` 写下 40 个编码、228 个标签，SHA-256 `078212b3697f60b81225b6671bd9da2604497abff0aa8e96e4d46605c02ac9e7`），每个编码用最接近的 Python 编解码器，replacement 与 x-user-defined 按标准自己做；`encoding` 给出标准里的名字。ADR-055 第 3 条与“代价”写明。用例：`iso-8859-9`、`ISO_8859-1:1987`、带空白的 `Koi8-R` 对到标准的编码，`utf_8`、`latin_1`、`u8`、`cp936` 不认；windows-1254 的无点 i、x-user-defined 的私用区码位、replacement 的一个 U+FFFD；228 个标签都对到自己的编码，每个编解码器 Python 都有。
- **R1-F08（中）任意大写的 ASCII 都能当错误代码传回。** 核实：`isascii()` 与 `isupper()` 放过空格、标点、换行。修改：错误代码按入口列出（`child.ERRORS`，`page` 只有 `WARC_INVALID` 与 `NOT_HTML`），`answer` 只收其中的，别的都是 `PARSER_OUTPUT`。ADR-055 第 4 条写明。用例：入口没列的代码、父进程自己的代码 `PARSER_TIMEOUT`、带换行的、带空格的、不是文字的，都是 `PARSER_OUTPUT`。
- **R1-F09（中）测试收尾按旧的进程号补发 SIGKILL。** 核实：两个回收用例在确认进程结束以后，收尾仍按文件里的号无条件 `os.kill`。修改：留下的进程的号与启动时间一起记下；收尾先 `pidfd_open`，再核对启动时间，一致才经 pidfd 发信号（pidfd 指着打开时的那个进程，启动时间一致就是原来那个）；`gone` 也按启动时间认进程。

修复以前的用例输出：`reports/runtime/t007s2-r1/before-fix.out`（SHA-256 `cfffd1a6a765d6ae71b9d80a6df0c9a56d795d1b481b8b2dac93243c565eb621`；新用例放在 `602194ff` 的检出上跑：141 个失败、61 个通过）。页面的单元用例里 21 个是 R1-F05 的记录（不收写入端不会写出的记录；几千位的长度失败在 `ValueError` 上），66 个是编码（R1-F06、R1-F07；其中一部分只因为 `encoding` 改给标准里的名字），安全用例失败在新的接口（`guard` 要父进程号、`answer` 要入口的代码、没有 `confine`）与要核对的那一句上；等待被打断的用例在修复以前就通过（原来的 `finally` 也杀进程组，是为变异测试补的）。页面单元用例另有一份只跑它的输出 `before-fix-unit.out`（SHA-256 `2357cadb378cd7ccab7506009a9d1c404e33f106b84ff114e5a35164c9c6d34f`）。

修复：`42322a2a`（手写的产品代码：`confine.py` +132，`page.py` +242 −78（另有按 `encodings.json` 生成的标签表 52 行），`sandbox.py` +37 −20，`child.py` +21 −9；用例 +495 −43；ADR-055 第 2–4 条、代价、验收与影响的文件，docs/29 第三十七批）。修复以后 `tests/unit/test_content_page.py`、`tests/unit/test_content_confine.py`、`tests/security/test_content_sandbox.py` 240 个通过（`-W error`，`reports/runtime/t007s2-r1/after-fix.out`，SHA-256 `8e203c9bb532c72df9f32fb5d3ff4d28670c6a54a3118c2210811e1c8c06436e`）；ruff、格式、mypy 通过；`--write-manifest` 以后 reference、design、manifest 三档通过，`gen_docs.py --check` 一致；docs 档 1 个失败（`test_checkpoints_and_agent_state`：这条栈还没有合入 main 上 M1 的批准，权威文件与 `origin/main` 不同，第 1 片也是这样，不是本片带来的）。

变异测试：`reports/runtime/t007-mutants/mutants-t007s2-r1.py`（99 个：新的页面规则与内核限制，原有的规则按代码挪动重定位），在 `42322a2a` 的分离检出上跑，结果见下一节。
