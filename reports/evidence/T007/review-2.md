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

### 第 1 轮修复后的变异测试

`42322a2a` 的分离检出，三个测试文件各跑一次（`-x -W error`）。日志 `reports/runtime/t007-mutants/t007s2-mutants-r1-42322a2a.log`（SHA-256 `776cae70f302bf0bec1f12e4c4bf4cacd0f2f18ffeec0242397d1ba0a573cf80`），脚本 SHA-256 `a4bcc47a7ef81879342d53eb11d3bbcb587509b9d794d8dc6b2dc1d427224f2f`。未变异 240 个通过；99 个里 92 个被杀，7 个存活：
- “头部不按 ASCII 解码”（改成 latin-1）：等价。`HEAD` 每个字符类都是写明的 ASCII 范围、没有忽略大小写，0x80 以上的字节解成的字符怎么都匹配不上。
- 审计钩子去掉套接字、`subprocess`、`exec`、`posix_spawn`、`fork`、信号这 6 类事件：真实的缺口。seccomp 先拒绝了同样的调用，用例分不出是哪一层拦下的，钩子自己的规则没有单独的用例。第 2 轮的修复（`9fec741e`）加了直接测钩子的用例：按 Python 审计事件表里的事件名（`socket.__new__`、`socket.connect`、`socket.getaddrinfo`、`subprocess.Popen`、`os.system`、`os.exec`、`os.posix_spawn`、`os.spawn`、`os.fork`、`os.forkpty`、`os.kill`、`os.killpg`、`pty.spawn`、`ctypes.dlopen`、`ctypes.dlsym`）逐个拒绝，`import` 与只读的 `open` 放行。

## 第 2 轮

审核 `8b7305cc...11b16e47`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s2-r2.json`（审核目录 `codex-review-20261212T040021Z-r2.VPuL7h` 里 `review.json` 的副本，SHA-256 `f8d7d401c48809b94ea20f30e72b7269482e89d9c62f0e6e3bf843cf234e0b2a`）：要修改，6 高 3 中 0 低，没有跟进。9 条都核实成立，没有误报。高、中合计 9 条，与第 1 轮的 9 条持平：第一次没有下降（连续两轮不下降就停审，见 `.claude/skills/codex-review/SKILL.md`）。

- **R2-F01（高）`fcntl`、`ioctl` 只按调用号放行。** 核实：`fcntl(F_SETOWN)` 可以把任何同用户进程设为描述符 I/O 信号的接收者（`F_SETSIG` 还能把信号换成 `SIGKILL`，目录的 `F_NOTIFY` 也走这条路），绕开 `OWN` 对直接发信号的核对；`ioctl` 能改文件属性。修改：见下面的设计改动，设限以后不放行 `fcntl` 与 `ioctl`。用例：对照组里对邻近进程 `F_SETOWN`、`F_GETFD`、`F_SETSIG`、`FIONREAD` 都成功，设限以后都是 `EPERM`；过滤器的单元用例把两者列进拒绝的调用。
- **R2-F02（高）Landlock ABI 1、2 没有截断权。** 核实：ABI 3 才有 `LANDLOCK_ACCESS_FS_TRUNCATE`，旧内核上 `O_RDONLY | O_TRUNC` 打开运行时里同用户可写的文件会清空它。修改：设限以后不放行任何按名字打开的调用（`open`、`openat`、`openat2`、`creat`）与 `truncate`、`ftruncate`，Landlock 用不着了，去掉。
- **R2-F03（高）路径元数据查询没有限制。** 核实：Landlock 不管 `stat`、`access`、`readlink`；对象键是 `<工作区 UUID>/<前两位>/<sha256>`（`storage.object_key`），知道一个工作区号就能确认那里有没有某份内容、取得大小。修改：设计改动如下，按名字查找、列出文件的调用全部拒绝。
- 设计改动（F01–F03）：子进程先读完输入（只是字节）、加载入口要运行的全部代码（`child.ENTRIES` 改成加载函数：导入用到的模块，把每个编码的编解码器查一遍），再设限，最后解析。设限以后实际用到的系统调用：`reports/runtime/t007s2-r2/trace/`（`tracer.py` SHA-256 `275d762b4fb961b5c9d404c3b9b2638f4db577bc8d0de66267fed0d13c20d6cd`，加记 `ioctl`、`fcntl` 的命令号；`run_child.py` SHA-256 `d5295df49dbd6d84e117f4166deb2df95c4960e4576c1952075c04eb8b10c0f5`，按新的 `child.main` 跑 `page` 入口），第 1 轮的 83 份原件每份都只有 `write`、`munmap`、`rt_sigaction`、`exit_group`（`seen.txt`，SHA-256 `fb8c357f367e7854407c4e69f147851154e795b803f2b22ec71a1e461b3b2044`）。白名单收窄成按描述符读写、定位、关闭、`fstat` 已打开的文件，内存、信号、时间、查询自己、结束这几类；按名字打开、查找、列出文件的调用（`open`、`openat`、`stat`、`lstat`、`newfstatat`、`statx`、`access`、`faccessat`、`faccessat2`、`readlink`、`readlinkat`、`statfs`、`getdents64`、`getcwd` 等）与 `fcntl`、`ioctl`、`dup*`、`uname`、`fadvise64` 拿掉。内核要求从 Linux 5.13 加 Landlock 降到 4.14（`SECCOMP_RET_KILL_PROCESS`），父进程的 pidfd 要 5.4。用例：设限以后运行时的文件、父进程的 `/proc`、别的文件都读不到，`stat`、`lstat`、`statvfs`、`readlink`、`getcwd`、`chdir`、`access`、`truncate` 都不行（对照组都成功），没加载过的模块导入不了；设限以后的子进程读得出 40 个编码中任何一个的网页（编解码器都在设限以前加载）。
- **R2-F04（高）观察到结束以后、按组号发信号以前的回收窗口。** 核实：`WNOWAIT` 只管本次等待，另一个等待者在 `_ended` 返回以后、`killpg` 以前回收它，组号就可能给了别的进程。修改：`sandbox.spawn` 启动子进程后立刻 `pidfd_open`，并用 `waitid(P_PIDFD, WNOHANG | WNOWAIT)` 核对它仍是自己的子进程（`ESRCH` 或 `ECHILD` 就关掉 pidfd、不发信号，记为 `PARSER_CRASHED`）；等待（pidfd 可读）、`SIGKILL`（`pidfd_send_signal`）、回收（`waitid(P_PIDFD)`）都经过 pidfd，不再向任何进程号或组号发信号；子进程启动不了别的进程，组里只有它，杀它就是杀整个组。`Popen` 的 `returncode` 由回收结果写入，被别的等待回收时记为未知，`Popen` 不再按号等待。用例：取 pidfd 以前被别的等待回收、pidfd 指向的不是自己的子进程（换成 init 的 pidfd）、结束以后被杀以前被回收，三种都不向任何进程号发信号（`os.kill`、`os.killpg` 换成记录），最后一种经 pidfd 的信号到不了任何进程；正常超时只经 pidfd 发一次。剩下的一点写进 ADR 的代价：pidfd 打开以前的一瞬，若 worker 里另有等任何子进程的代码、又同时启动子进程，号可能给了自己的另一个子进程。
- **R2-F05（高）抓取原样发出的孤立 `%` 读回时被拒。** 核实：`fetch.PATH_SAFE` 含 `%`，`quote` 不动 `/a%zz`，`request_uri` 与 `warc_record` 就这样写下，`absolute_uri` 要求每个 `%` 后有两位十六进制数，同一原件每次重试都是 `WARC_INVALID`；第 1 轮还把 `/a%zz` 当作写入端写不出的地址加了用例。修改：读回时把不构成转义的 `%` 当作 `%25` 再按 `absolute_uri` 判断，URI 照写下的给出；ADR-055 第 2 条写明。用例：路径与查询里的孤立 `%` 经 `fetch.request_uri`、`warc_record` 往返读回；原来那条换成主机不合语法、`%` 以外还有空格的目标。
- **R2-F06（高）回答整个解码以后才检查。** 核实：64 MiB 的回答可以解成上千万个容器；几千位的整数抛 `ValueError`、很深的嵌套抛 `RecursionError`，都越过了 `PARSER_OUTPUT`。修改：回答先要是 ASCII（子进程按 ASCII 写），再用独占量词的正则一遍扫过：字符串都要闭合，字符串以外不超过 64 KiB（`sandbox.SKELETON_MAX`），才解码；`ValueError`、`RecursionError` 都是 `PARSER_OUTPUT`。用例：值太多、嵌套 10 万层、3 万层、5000 位整数、没闭合的字符串、闭合的长字符串后面值太多、不是 ASCII，都是 `PARSER_OUTPUT`；正好 64 KiB 的与带转义的长字符串照读。
- **R2-F07（中）父进程结束的用例按 `Seccomp: 2` 判断就绪。** 核实：在本身有 seccomp 的容器里，子进程一开始就是 2；子进程现场取 `getppid()`，启动者先被杀时会把收养者当成父进程。修改：启动者像 worker 那样把自己的号传给子进程；子进程的 `Seccomp_filters` 比测试进程多一个，才杀启动者（`guard` 在设死亡信号、核对父进程以后才装过滤器）。
- **R2-F08（中）等待被打断的用例会无限等。** 核实：替代 `_ended` 的函数不看期限，子进程没写标记就结束时一直等下去。修改：替代的等待每 20 毫秒查一次子进程是否已结束，30 秒期限，任一发生就让用例失败。
- **R2-F09（中）标签表的用例用实现自己生成的期望值。** 核实：`LABELS` 由 `ENCODINGS` 生成，用例又按 `ENCODINGS` 核对。修改：用例把 228 个“标签、编码名”按标签排序后的文字的 SHA-256 与常量比较，常量按 WHATWG 的 `encodings.json`（SHA-256 `078212b3697f60b81225b6671bd9da2604497abff0aa8e96e4d46605c02ac9e7`）单独算出，不经过实现。

修复以前的用例输出：`reports/runtime/t007s2-r2/before-fix.out`（SHA-256 `1d04e184f816e4f918635287304be664ee95b6503db44f46272e52c0f62eaf43`；新用例放在 `11b16e47` 的检出上跑，`SKELETON_MAX` 换成字面量才收得起来：54 个失败、71 个通过，不少失败在新的接口上，`confine.confine` 只要父进程号、`ENTRIES` 是加载函数）与 `before-fix-unit.out`（SHA-256 `bac55082140e2ea7457bfc9f167d4b7ab0cf6456ad6665475ee4136659f077f8`：20 个失败，孤立 `%` 的 4 个与新列进拒绝的 16 个调用）。

修复：`9fec741e`（产品代码：`sandbox.py` +81 −41，`child.py` +36 −28，`confine.py` +19 −55，`page.py` +10 −2；用例 +310 −100；ADR-055 第 2、4 条、代价、验收，docs/29 第三十七批）。修复以后 `tests/unit/test_content_page.py`、`tests/unit/test_content_confine.py`、`tests/security/test_content_sandbox.py`、`tests/unit/test_links.py` 466 个通过，`tests/unit` 与 `tests/contract` 1095 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档仍是那 1 个已有的失败。输出 `reports/runtime/t007s2-r2/after-fix.out`（SHA-256 `4862267f4c3008f1ea700ea398987e78d3aacaf10a93906ae1b7bb9acea5b6ca`）。

### 第 2 轮修复后的变异测试

`34927c7a`（第 2 轮修复 `9fec741e`，加上把回答的上限测在正好 64 KiB 的 `34927c7a`）的分离检出，三个测试文件各跑一次（`-x -W error`）。脚本 `reports/runtime/t007-mutants/mutants-t007s2-r2.py`（SHA-256 `0b36c9914510482557ebdbcb0a291a5be9faa1b8399d78f3b7c4ce36dfb9b283`）：第 1 轮还套得上的 87 个，代码挪了位置、改写后的 4 个，第 2 轮新规则的 42 个（白名单加回各个按名字查找文件的调用与 `fcntl`、`ioctl`，加载在封住以后、输入在封住以后读、不查编解码器，pidfd 的核对、`ESRCH`、按组号杀、不杀、被别的等待回收、返回码，回答的 ASCII、上限及其边界、没闭合的字符串、字符串算进上限、转义的引号、长整数、深嵌套，孤立的 `%`）。日志 `reports/runtime/t007-mutants/t007s2-mutants-r2-34927c7a.log`（SHA-256 `4e0c1b1e5f53f54a74ad5329fa0026e81b9fe2e85f6fe220691b8400497e85af`）。未变异 307 个通过；133 个里 129 个被杀，4 个存活：
- “头部不按 ASCII 解码”：等价，同第 1 轮。
- “没有自己的会话”（去掉 `start_new_session`）：真实的缺口，原来靠杀进程组的用例护着，第 2 轮改成 pidfd 以后没有用例。第 3 轮的修复加了用例：子进程的会话号是它自己的号，与父进程的不同。
- “封住以后才读输入”：在本机等价（glibc 2.43 的 `fstat` 是 `fstat` 调用，白名单放行）。第 3 轮把读输入挪到资源上限与死亡信号之后、封住之前，并加了经 `child.main` 的用例，加载入口时输入已经读完（`stdin` 上读不出东西）。
- “没闭合的字符串放过”（去掉 `TOKENS` 的整体匹配）：功能上等价，`STRINGS.sub` 把没闭合的字符串算进字符串以外的部分，照样超限或解码失败；差别只在时间，这个变异体跑了 96 秒（未变异 5 秒），正是从每个引号重扫一遍的平方级。用例不断言耗时（不写墙钟断言），第 3 轮换成逐段扫描，没闭合的字符串当场判不合格。

## 第 3 轮

审核 `8b7305cc...3ab86fbc`（xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s2-r3.json`（审核目录 `codex-review-20261212T043004Z-r3.zusKb8` 里 `review.json` 的副本，SHA-256 `6ca6e443a08233476f1e04cbbfc719699ea3b1a91edc63b0ba49d8a9b5b34664`）：要修改，3 高 6 中 0 低，1 条跟进（docs 档 `test_checkpoints_and_agent_state` 的已有失败在分支同步后单独复核：这条栈合入 main 上 M1 的批准以后就会消失，见第 1 轮一节）。9 条都核实成立，没有误报。高、中合计三轮都是 9 条：连续两轮没有下降，按 `.claude/skills/codex-review/SKILL.md` 第 5 条不再加轮，修好以后对 `3ab86fbc` 之后的修复做收口复核。

- **R3-F01（高）取不到或核对不了 pidfd 时子进程没人管。** 核实：`_held` 只接住 `ESRCH` 与 `ECHILD`；`EMFILE`、`ENOSYS`、`EPERM`、核对时的 `EINVAL` 或中断都把原始异常抛给调用方，已经取到的描述符也漏掉，子进程照常解析，墙钟与回收都不管它。修改：加一个放行管道：`spawn` 把读端的号作为命令最后一个参数传给子进程，取到并核对过 pidfd 以后才写一个字节 `child.GO`；`child.main` 设好资源上限与死亡信号以后先读这个字节，读到文件结尾就以 2 结束，输入一个字节也不读。取不到 pidfd 时关掉写端（子进程自己结束）、关掉已取到的描述符、按号等它结束（只等，不发信号），记为 `PARSER_CRASHED`，中断照样抛出。用例：`pidfd_open` 与 `waitid` 各报 `EMFILE`、`ENOSYS`、中断，子进程读到的是文件结尾、被回收、没有任何信号、描述符数不变；持有的子进程读到 `GO`；`child.main` 的放行描述符在文件结尾时返回 2，输入原样留在 `stdin` 上。
- **R3-F02（高）预扫描先拼出整个替换结果。** 核实：`STRINGS.sub` 要把字符串之间的每一段收集起来再拼接，几百万个短字符串的回答在判出超限以前就分配了上百 MB。修改：`_within` 逐个记号匹配（字符串或字符串以外的一段，独占量词），只记位置与计数，字符串的两个引号也算进去（每个记号至少算 1，循环不超过 64 Ki 次），超过就停。用例：300 万个空字符串的回答，扫描时 `tracemalloc` 的峰值小于回答长度加 1 MiB（只有解出的文字）；4 万个空字符串超限。
- **R3-F03（高）时钟调用能看别的进程。** 核实：`clock_gettime`、`clock_getres` 只按调用号放行，进程的 CPU 时钟以进程号命名（`((~pid) << 3) | 2`），能看出邻近进程在不在、用了多少 CPU。修改：三个时钟调用的第一个参数只能是 0–7（`CLOCK_REALTIME` 到 `CLOCK_BOOTTIME`，自己的 CPU 时钟在内）。用例：过滤器的单元用例（0–7 放行，8、11、别的进程的与按号写的自己的 CPU 时钟拒绝）；设限以后读邻近进程的 CPU 时钟是 `EPERM`（对照组成功），读自己的与固定的时钟、睡眠可以。
- **R3-F04（中）读原件时还没有内存上限与死亡信号。** 核实：第 2 轮把读输入挪到设限以前，1 GiB 的上限与 `PR_SET_PDEATHSIG` 都在那之后。修改：设限分两步：`child.bound`（资源上限、`confine.tie`：死亡信号、核对父进程、不可转储）在读任何东西以前，`child.seal`（`confine.seal`：`no_new_privs`、seccomp；审计钩子）在读完输入、加载完以后。用例见 R3-F08。
- **R3-F05（中）崩溃时原件可能进核心转储。** 核实：没有禁核心转储。修改：`RLIMIT_CORE` 设为 0，`PR_SET_DUMPABLE` 设为 0（也挡住同用户进程的 ptrace）。用例：设限以后 `RLIMIT_CORE` 是 (0, 0)，加载入口时不可转储（见 R3-F08）。
- **R3-F06（中）孤立 `%` 的兼容放宽了主机，也收下用户信息与片段。** 核实：`_escaped` 改的是整个 URI，主机里的孤立 `%` 也被放过；`absolute_uri` 收用户信息与片段，`request_uri` 都写不出。修改：目标要合 `page.TARGET`（http 或 https、有主机、可以带端口、没有用户信息、有路径、可以有查询、没有片段），只有路径与查询里的孤立 `%` 当作 `%25`，主机照原样按 `absolute_uri` 判断。用例：主机里的孤立 `%`、用户信息、片段、没有主机、没有路径、端口不是数字都是 `WARC_INVALID`，原来的往返正例照样读回。
- **R3-F07（中）`NaN` 与正负 `Infinity` 被当作回答。** 核实：`json.loads` 默认收这三个字面量。修改：`parse_constant` 一律拒绝，归 `PARSER_OUTPUT`。用例：三个字面量是 `PARSER_OUTPUT`，名叫 `NaN`、`Infinity` 的字符串照读。
- **R3-F08（中）真实入口漏掉 `guard` 时用例照样通过。** 核实：内核限制的用例都自己调 `guard` 或 `confine`，经 `sandbox.run` 的用例只看结果。修改：新用例按 worker 的方式运行 `child.main`，带一个测试自己的入口：加载时看资源上限、核心转储、死亡信号（`PR_GET_PDEATHSIG`）、可否转储、`stdin` 是否已读完、是否已封住（`os.getcwd` 是否被拒），解析时看是否已封住；去掉 `seal`、把它挪到解析以后、把 `bound` 挪到加载以后，都会失败。
- **R3-F09（中）父进程死亡的用例要 Linux 5.9 的 `Seccomp_filters`。** 核实：ADR 写的是 5.4 以上。修改：子进程在设限以前打开测试建的 FIFO，`guard` 返回以后写一个字节；测试有界地等这个字节（30 秒），收到才杀启动者。

修复以前的用例输出：`reports/runtime/t007s2-r3/before-fix.out`（SHA-256 `7e7c0354c623075e45382dcff3a8b313d5f4535bde2954ebb622d0b64f000878`；新用例放在 `34927c7a` 的检出上跑：18 个失败、132 个通过）与 `before-fix-unit.out`（SHA-256 `e382614968900abecd1dac809d7f34ede6f69f86ef7487f9cb78c8ce0cb74c37`：8 个失败，目标的 5 个与时钟的 3 个）。会话的用例与放行描述符在文件结尾的用例在修复以前就通过（前者是变异测试补的缺口，后者旧的 `main` 对三个参数也返回 2）。

修复：`079ddb18`（产品代码：`sandbox.py` +88 −46，`confine.py` +40 −17，`child.py` +38 −14，`page.py` +12 −7；用例 +200 −35；ADR-055 第 2、4 条、代价、验收，docs/29 第三十七批）。修复以后 `tests/unit/test_content_page.py`、`tests/unit/test_content_confine.py`、`tests/security/test_content_sandbox.py`、`tests/unit/test_links.py` 500 个通过，`tests/unit` 与 `tests/contract` 1104 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致；docs 档仍是那 1 个已有的失败。输出 `reports/runtime/t007s2-r3/after-fix.out`（SHA-256 `074d9f4699bc06ddb3cf3363765e0f85fd01243bd19d9ae0f057913f220da48b`）。

### 第 3 轮修复后的变异测试

`1940e88d`（第 3 轮修复 `079ddb18` 与记录）的分离检出，三个测试文件各跑一次（`-x -W error`）。脚本 `reports/runtime/t007-mutants/mutants-t007s2-r3.py`（SHA-256 `02efcb8a82be75be09e9c75f10bf18de9e246c151aebad8d64c1101b71c8b6c0`）：第 2 轮还套得上的 115 个；代码挪了位置、改写或拆开后的 21 个；第 3 轮新规则的 28 个：读之前设限、核心转储、可否转储、参数的个数与长度；放行（不等、什么都当放行、文件结尾当放行、不关描述符、不放行、持有以前放行、没持有也放行、不等子进程结束、不归 `PARSER_CRASHED`、漏掉 pidfd、两端的描述符、`BrokenPipeError`、不传描述符）；时钟（全放行、多放一个、都不放）；`NaN`；目标（用户信息、片段、没有路径、主机里的孤立 `%`）。日志 `reports/runtime/t007-mutants/t007s2-mutants-r3-1940e88d.log`（SHA-256 `b014753c0e6f03a1f2e7b3b4216cf920fd9880f61b57995286499908f122fb81`）。未变异 341 个通过；164 个里 155 个被杀，9 个存活：
- “头部不按 ASCII 解码”：等价，同第 1 轮。
- “没闭合的字符串放过”（`_within` 遇到没闭合的字符串返回真）：等价。没闭合的字符串后面再没有引号，`json.loads` 读到它就报错（`PARSER_OUTPUT`）；它前面的部分已经计过数，在上限以内。
- “不关放行描述符”（子进程读完 `GO` 不关它）：等价。父进程已经关了写端，再读只得到文件结尾。
- “读完输入才设限”（`bound` 挪到读输入以后、加载以前）：真实的缺口，就是收口复核的 C-F03。
- “任何协议”（`TARGET` 收任何小写字母的协议）：真实的缺口。协议的用例只有 `file:///etc/passwd`，它没有主机，本来就不合 `TARGET`；缺一条有主机的别的协议（`ftp://e.org/a`）。
- “已回收的子进程按号等”（`pidfd_open` 报 `ESRCH` 时不 `_forget`，改为按号 `wait`）：结果一样（Popen 遇到 `ECHILD` 记返回码 0，再按 `OSError` 归 `PARSER_CRASHED`），差别是按号等了一次，而这个号可能已经是别的进程的。用例没有断言不按号等待，是真实的缺口。
- “启动失败时不关写端”“放行以后不关写端”：真实的缺口。只有取不到 pidfd 的用例数描述符，启动失败与正常解析之后都没数；后一种情况每解析一次就漏一个描述符。
- “写放行字节遇到 `EPIPE` 就抛出”：真实的缺口。没有用例让子进程在放行以前就结束（例如设限失败），与 C-F01 是同一处。

合计：155 个被杀，3 个等价，6 个是用例缺口（其中 1 个就是 C-F03）。按停审规则，这些缺口连同收口复核的结论交人决定，没有补用例。

## 收口复核：不通过，BLOCKED

审核 `3ab86fbc..1940e88d` 的修复差异（`34927c7a`、`079ddb18`、`1940e88d`；xhigh，gpt-6.2-astra）。`reports/runtime/t007-review/t007s2-closing.json`（审核目录 `codex-review-20261212T044828Z-rclosing.funxy9` 里 `review.json` 的副本，SHA-256 `fd8115dd68b5a0e0f9747a89e87ee0b1ca9d18c84c42ee92ff7a619022a0d022`）：要修改，0 高 3 中 0 低，1 条跟进（docs 档 `test_checkpoints_and_agent_state` 的已有失败，同第 3 轮）。3 条都核实成立：

- **C-F01（中）写放行字节时出了别的错，pidfd 与子进程都没人管。** 核实：`_held` 核对过 pidfd 以后写 `GO`，只接住 `BrokenPipeError`；别的 `OSError`，或者写的时候来的中断，关掉写端就抛出，这时 `spawn` 还没进管 `_end` 与关描述符的 `finally`：pidfd 漏掉，子进程没人杀、没人回收。`GO` 已经写进去时，子进程照常解析，墙钟管不到它（它仍受 60 秒 CPU 与死亡信号的限制）。
- **C-F02（中）目标地址的方括号与端口比 `request_uri` 写得出的宽。** 核实：ADR-055 第 2 条写的是“`fetch.request_uri` 写出的那种”“方括号里的 IPv6 地址”；`TARGET` 把方括号里的内容与端口交给 `links.absolute_uri`，它收 IPvFuture（`https://[v1.example]/a`），也不查端口的范围（`https://e.org:65536/a`），两条记录 `read_record` 都收下；`links.reached_host` 两个都不收，抓取器写不出这样的记录。只有存储里坏掉或伪造的原件会走到这里，读出的 URI 不会被拿去请求。
- **C-F03（中）真实入口的探针看不出“读完输入才设限”。** 核实：探针第一次看资源上限、死亡信号与可否转储是在 `load()` 里；把 `bound` 挪到读输入以后、加载以前，看到的都一样。上一节变异测试里的“读完输入才设限”存活，与它一致。

按停审规则（`.claude/skills/codex-review/SKILL.md` 第 6 条；所有者 2026-12-11 的要求：收口复核不通过不追加复核）记 BLOCKED，`.ai/state.json` 的 `blockers` 记上第 1 片与本片。建议的修改（没有做，要人决定是否连同复核一起做；或者本片合并以后由代理开一个从第 1 轮审起的小修补 PR）：
1. C-F01：核对过 pidfd 以后，写 `GO`、等待与回收放进同一个清理范围：写的时候出任何异常，都先经 pidfd 杀掉并回收子进程、关掉描述符，再抛出；用例让写 `GO` 报 `EIO` 与中断，子进程被回收、描述符数不变。
2. C-F02：`_target` 里方括号中的要是 IPv6 地址（不带区域），端口是 `request_uri` 写得出的（1–65535，没有前导 0）；用例：IPvFuture、端口 65536 与 0 是 `WARC_INVALID`，正常的 IPv6 地址与端口照读（对照）。
3. C-F03：探针包住 `sys.stdin.buffer.read`，第一次读以前记下资源上限、死亡信号与可否转储。
4. 上一节的另外 5 个用例缺口：有主机的别的协议是 `WARC_INVALID`；`ESRCH` 时不按号等待（记下 `os.waitpid` 的调用）；启动失败与正常解析之后描述符数不变；子进程在放行以前结束时照常 `PARSER_CRASHED`、描述符不漏。

本片的结论：BLOCKED（第 1–3 轮的 27 条高、中级意见都成立、都已修复，没有误报；收口复核的 3 条：1 条产品代码的异常路径，1 条读回原件的校验比合同宽，1 条用例；变异测试另有 5 个用例缺口）。

## 修复分支 `agent/T007-sandbox-fix`（C-F01、C-F02、C-F03，2026-12-14）

按 BLOCKED 的标准处理办法（向人提议的 D4，还在等人回复）：修复分支从 `59561fa0` 开出，单独审核修复的差异，轮数上限照旧。

**修复 `b93f9e81`**：
- C-F01：`sandbox._held` 已经持有子进程以后，写放行字节失败（子进程已经结束的那种除外）或被打断，不论写之前还是写之后，都经 pidfd 杀掉并回收子进程、关掉 pidfd；写失败是 `PARSER_CRASHED`，打断照样传出。
- C-F02：`page._target` 的方括号里只收 IPv6 地址（不收 IPvFuture；带区域号的 `absolute_uri` 本来就不收）；端口只收 1–65535、没有前导 0 的写法，所以位数多到转不成整数的也不收。
- C-F03：入口探针包住子进程的标准输入，在第一次读取时记下资源上限、核心转储、死亡信号与不可转储状态。
- ADR-055 的验收补上这些用例。

证明（`reports/runtime/t007s2-fix/`；脚本 `edits.py` SHA-256 `0bdb9cf8f40baa28e63146c4dc867e06191226704839c499947809d970b5118a`，`mutants.py` SHA-256 `7d8397ae8151648a4684b362ef427e6015948717cf5f461ed80bf7df9e274ddd`，`run.sh` SHA-256 `80336ce9ea7d38b633b4417b5f1c77d7ff0de7e975fee809707c38b8c3113690`）：
1. 在 `59561fa0` 上，“输入读完以后才设限”的变异体存活（`gap-before.log`，SHA-256 `b658408d067b2d0555e9248de78028ed88d4478a4014eee8e13ff28edf031adc`）。
2. 新用例在 `59561fa0` 的代码上失败 9 个：放行被打断 4 个；IPvFuture、端口 65536、端口 0、前导 0、超长端口 5 个。对照用例（方括号里的 IPv6、1 与 65535 的端口）与带区域号的用例在旧代码上就通过。
3. 加上修复以后，8 个变异体都被杀（`mutants-fix.log`，SHA-256 `09fdd9394106bfcf89bbccba416fe0be85ee75c92df199cbc76d992d4f631fa0`）。这 8 个是：
   - 输入读完以后才设限；
   - 放行被打断时不杀子进程；
   - 不关 pidfd；
   - 写失败不报 `PARSER_CRASHED`；
   - 方括号里什么都收；
   - 端口上限放到 65536；
   - 收前导 0；
   - 端口不限位数。
4. `tests/unit tests/contract` 1219 个通过，`tests/security/test_content_sandbox.py` 154 个通过；ruff、格式、mypy 通过（输出 `run.out`，SHA-256 `52f917736154bcbcabc104dd80479898ff67aa208aa18c4a10cc60a1466ca503`）。
5. 前两次运行作废，留作记录：`run-1-void.out` 里有两处用例写错，`.uri` 应为 `.url`，`sandbox.parser` 应为 `child`；`run-2-mutants-fixed.out` 里有一个变异体的模式不唯一，没有应用，另有一个变异体存活，它是等价变异体，也就是方括号里的区域号检查与 `absolute_uri` 重复（已去掉这项检查）。
6. 规格校验：manifest、`gen_docs.py --check`、`check_contract_adr.py` 通过。docs 档还是那 1 个既有失败（`test_checkpoints_and_agent_state`：分支还没有同步 main 上 M1 的检查点批准与签名人配置，即 `.ai/checkpoints.json` 与 `.ai/approvers`；收口复核的后续待办里记过，分支与 main 同步以后再核对。第 1 轮 R1-F05 改正：原先误写成 `.ai/state.json`）。

**第 1 轮**（`59561fa0..d8ff3f0e`，xhigh，gpt-6.3-astra）：要修改，0 高 3 中 2 低。`reports/runtime/t007-review/t007s2fix-r1.json` 是审核目录 `codex-review-20261215T015621Z-r1.tZvVgb` 里 `review.json` 的副本，SHA-256 `402c2aa64d03520876e73e07bc963f32837d935efeec51034ddbeddf0e83da01`。C-F02 的规则核对无误。逐条核实：
- **R1-F01（中）成立：放行成功以后到 `spawn` 接管之间，子进程与 pidfd 可能丢掉。** `_held` 的清理只包住写放行字节，`return handle` 与 `spawn` 的 `try` 之间被打断时，已经叫继续的子进程没人等、没人杀。修改：`_held` 只取并核对 pidfd；新的 `_go` 写放行字节（失败是 `PARSER_CRASHED`，描述符照样关掉），在 `spawn` 那个最终杀掉并回收子进程的 `try` 里面调用，所以叫过继续的子进程一定被杀掉并回收。在这以前，启动与取 pidfd 之间被打断，只可能留下一个一个字节也没读、等着被叫继续的子进程，它随父进程结束；这写进了 `_go` 的说明与 ADR-055 第 4 条。新用例：`_go` 写完以后、开始等待以前被打断，子进程经 pidfd 被杀掉并回收、描述符不留、打断照样传出。
- **R1-F02（中）按“已知边界”处理：`_end` 自己失败会盖过原来的异常。** 核实：`pidfd_send_signal` 对自己这个用户、不改身份的子进程的 pidfd 不会有 `EPERM`、`EINVAL`、`EBADF`，`ESRCH` 已处理；`waitid(P_PIDFD)` 只有 `ECHILD`（已处理）与 `EINTR`（PEP 475 自动重试，除非信号处理函数抛出）。审核用内存模拟注入的 `PermissionError` 与回收的 `OSError` 在真实环境里碰不到；剩下的是回收时又被打断：这个打断照 Python 的规矩抛出，原异常是它的上下文，已被杀的子进程之后由 `Popen` 按进程号回收（回收以前这个号不会给别的进程）。这些写进了 `_end` 的说明与 ADR-055 第 4 条，代码不改。
- **R1-F03（中）成立：首读探针没有核对全部资源上限，加载时还能自己补出首读记录。** 修改：探针在第一次读输入时与加载时都记下地址空间、CPU、写入、核心转储四项的软、硬上限；加载时先记下“已经读过输入”，再从原来的输入读剩下的，不经过包装。
- **R1-F04（低）成立：** ADR-055 的验收把方括号里的合法 IPv6 与端口的正例也写进了 `WARC_INVALID` 那一句。已改成两句。
- **R1-F05（低）成立：** 本节第 6 项把 docs 档的既有失败归到 `.ai/state.json`，实际是分支还没有同步 main 上 M1 的 `.ai/checkpoints.json` 与 `.ai/approvers`。已改正。
- 后续待办（不计入本轮）：收口复核另列的既有测试缺口（别的协议、`ESRCH` 以后按号等待、启动失败与正常返回的描述符检查、放行前子进程已结束）；`fetch.request_uri` 省略默认端口，而 `page._target` 仍收显式的 `:443` 与 `:80`，要不要完全一致留给 ADR-055 以后明确。

**第 1 轮的修复 `15dbb317`**，证明见 `reports/runtime/t007s2-fix/r1/`（`tests.patch` SHA-256 `d8f621170da112c829b4d6c18f9b0fa8e9ce14f2ff470c2920f759c05f0921b1`，`code.patch` SHA-256 `19e85a78e2cd36bd29cf0579faa98ae4ec487cc3ee3601fba87b3f1bdcc43def`，`mutants.py` SHA-256 `4822159f13bbb18683b77583bbf0308ad002cf9b3281dca59ecae7394cb71c4b`，`run-r1.sh` SHA-256 `d368832b8366459ce28b22416b4c65451939bac5f56dc80a80632da541f79c19`）：
1. 在 `d8ff3f0e` 上，4 个缺口变异体都存活（`gap-before.log`，SHA-256 `6471a6bc895a716fc7f98f6f5d3cd9979730d2a780cf321fbb8e7af25f21864b`）：
   - CPU 上限读完输入以后才设；
   - 写入上限读完输入以后才设；
   - 地址空间的硬上限读完输入以后才设；
   - 输入绕过探针读，CPU 上限在那以后才设。
   这 4 个变异体都让 `guard()` 仍然设好全部上限，只有 `child.main` 的那条路晚设，所以“设好上限的子进程”那个用例看不出来。
2. 加上本轮的代码与用例以后，这 4 个与另外 4 个共 8 个都被杀（`mutants-r1.log`，SHA-256 `8379436dbdd3672cc195ec124b459beb61facdbb29bcacbe44d7326c038370d9`）。另外 4 个是：放行在 `spawn` 的清理范围以外（R1-F01）；放行写失败不报 `PARSER_CRASHED`；放行的描述符不关；等待被打断时不杀已叫继续的子进程。
3. 新的 R1-F01 用例单独就能杀掉“放行在清理范围以外”的变异体（`spot.py` SHA-256 `cafc47245a1d152f6a6c74ab905e6eb80ad62e3590d786989b229b5a9b912aba`，输出 `spot.out` SHA-256 `7eb0b387e11c3f5d998ac20baf82a925ad4dc47fda0e99a03d1d75635cd70e45`：不变异 1 个通过，变异 1 个失败）。这个用例在 `d8ff3f0e` 上跑不了（那时还没有 `_go`），所以修复前的证明就是这个变异体。
4. `tests/unit tests/contract` 1219 个通过，`tests/security/test_content_sandbox.py` 155 个通过；ruff、格式、mypy 通过（`run-r1.out`，SHA-256 `30834b975925200fc9aabea8e457994914a94417996f8113a06cab7e0ff44824`）。

**第 2 轮**（`59561fa0..6946447e`，xhigh，gpt-6.3-astra）：要修改，0 高 4 中 0 低（上一轮 3 条，增加）。`reports/runtime/t007-review/t007s2fix-r2.json` 是审核目录 `codex-review-20261215T030053Z-r2.rXfhPq` 里 `review.json` 的副本，SHA-256 `6cdab7cbbdd28c4298301673e5b0ac65da821f53fbb0928abbe0da4535a5b113`。C-F02 的修复、用例数与两个补丁的哈希核对无误。逐条核实：
- **R2-F01（中）清理被打断时仍可能留下在跑或没回收的子进程；同一用户也不足以证明环境允许经 pidfd 发信号。** 审核在超时返回以后、发 `SIGKILL` 以前，以及回收的 `waitid` 前后注入中断，都能留下子进程。核实：这些注入的都是异步的异常（信号处理函数抛出的）。`spawn` 只在 worker 的任务线程里跑：任务在 `threading.Thread` 里执行（`worker.py` 第 446 行），Python 只在主线程运行信号处理函数，worker 还在启动任何线程以前就屏蔽了它的停止信号（第 496 行），停止信号由主线程的 `sigtimedwait` 收（第 529 行）。所以 worker 里没有异步的异常落到 `spawn` 的两步之间。处理：照“写明边界”收窄，不再追逐每个窗口。模块说明与 ADR-055 第 4 条写明：保证针对 `spawn` 调用的函数抛出的异常；异步的异常在 worker 里到不了；在信号处理函数会抛出的主线程里（交互运行、测试）可能留下一个没读输入的子进程（随父进程结束）、一个被杀了还没回收的子进程（`Popen` 在下一次启动子进程时回收）或没关的描述符。部署环境必须允许进程经 pidfd 向自己的子进程发信号、等它（没有禁止它的 seccomp、LSM 策略），否则不受支持。代码不改。
- **R2-F02（中）取到 pidfd 以后、`_go` 接管写端以前仍有泄漏窗口。** 核实：这两处之间没有会抛出的调用，能落进去的只有异步的异常，同上处理，写进同一段边界。
- **R2-F03（中）成立：首读探针会把先读一部分、再设限、再经包装读剩下的当成首次读。** 修改：包装第一次被读时，再记下原来的输入已经读到哪里（`tell()`），应是 0。
- **R2-F04（中）成立：放行异常的用例没有核对发的是 `SIGKILL`。** 修改：用例记录信号的夹具只把 `SIGKILL` 记成 `pidfd`，别的信号写出名字；所有期望 `pidfd` 的用例因此都要求是 `SIGKILL`（worker 屏蔽了 `SIGTERM`，子进程会继承，换成它就杀不掉）。
- 后续待办（不计入本轮）：显式的默认端口；收口复核列的其余既有测试缺口；分支与 main 的 `.ai/checkpoints.json`、`.ai/approvers` 差异，同步以后再核对 docs 档。

**第 2 轮的修复 `5c725cda`**，证明见 `reports/runtime/t007s2-fix/r2/`（`tests.patch` SHA-256 `5dbf079cc3f2f3d658147d0eab0483a369efcf9ad30a4c638810537e4ffc0d74`，`code.patch` SHA-256 `b4a3ea0e00b4c734ee29a23457fcf8a2c019ec3dd0b540084ff78474fc915828`，`mutants.py` SHA-256 `d8430bdd9f24700ec5dcb5e1ec5a14a3b261ff34b2845041b133c44d5b9aa98d`，`run-r2.sh` SHA-256 `36ca2956d451f4eabec879adb9d924eb734fad3d63cc0056383ec21133cdaa69`；提交的差异与两个补丁逐字节一致）：
1. 在 `6946447e` 上，2 个缺口变异体都存活（`gap-before.log`，SHA-256 `b97ef869335cd960370c66331ae5fcd25b4c87806b6ab242525ef169d4a4b58d`）：用 `SIGTERM` 结束子进程；被叫继续以后先绕过探针读 3 个字节、再设限、再读剩下的。
2. 加上本轮的用例以后，这 2 个与第 1 轮的 8 个共 10 个都被杀（`mutants-r2.log`，SHA-256 `daac0f89980a84d6d5dcc5bb2dd45e8a2c002b498779a347f4b88937ff921da3`）。
3. `tests/unit tests/contract` 1219 个通过，`tests/security/test_content_sandbox.py` 155 个通过；ruff、格式、mypy 通过（`run-r2.out`，SHA-256 `17a31e049d2b3f90b8bcf755db90e7fc980db0e284996157a1d44d17bd56fa13`）。
4. 收敛：第 1、2 轮依次 3、4 条中级。第 3 轮还有不少于 4 条时，按“连续两轮不减少”停审，做收口复核。

**第 3 轮**（`59561fa0..5cc8505f`，xhigh，gpt-6.3-astra）：要修改，0 高 4 中 0 低（上一轮 4 条，没有减少）。`reports/runtime/t007-review/t007s2fix-r3.json` 是审核目录 `codex-review-20261215T031530Z-r3.sj06tG` 里 `review.json` 的副本，SHA-256 `746fd45890fcd3251c338ead801f1afa8c53f4591948e64eae61d6a5bceae91d`。审核核对了 worker 的信号处理、两轮补丁的哈希与 1219、155 的用例数，都与记录相符。逐条核实：
- **R3-F01（中）成立：启动子进程以后关掉父进程那份放行读端（`os.close(reading)`）在保护范围以外。** 它在 `Popen` 那个 `try` 的 `finally` 里、进 `_held` 以前；它抛出时 `going` 不关，子进程没人等。审核也说没证实 Linux 上关管道会自然出这个错，问题在说明的保证比实现宽。修改：启动失败时两端都关（关读端出错也照样关写端）；启动成功以后，关读端移进 `_held` 的 `try`，它出错或被打断时同取不到 pidfd 一样处理：关掉写端，子进程读到文件结尾自己结束，等它回收，`PARSER_CRASHED` 或中断照样抛出。
- **R3-F02（中）成立：已知边界漏了已被叫继续、还在运行的子进程。** 超时返回以后、发 `SIGKILL` 以前来的异步中断会留下它，它不再受墙钟限制。处理：同 R2-F01，写明边界，不追逐窗口。模块说明、`_end` 的说明与 ADR-055 第 4 条都补上：这时 CPU 时间与内存的上限照旧，它随父进程结束；`Popen` 下一次启动子进程时回收的，是已经结束的那些。
- **R3-F03（中）成立：首读探针看不出不移动文件位置的提前读取。** 例如设限以前 `os.pread(0, 3, 0)`，`tell()` 仍是 0。修改：探针先把输入复制到一个自己的描述符，只经 `child.main` 读的那个包装读得到；标准输入换成只写打开的 `/dev/null`，所以在包装以外读它（按位置读或不按位置读）都出错，子进程失败，用例不通过。
- **R3-F04（中）成立：放行出错的用例没核对回收也经 pidfd。** 修改：新夹具 `reaped` 记录回收的方式（经 pidfd 的 `waitid`，或按进程号的 `waitpid`、`waitid`）；放行出错、放行以后被打断、超时被杀的三个用例都要求只经 pidfd 回收一次。
- 后续待办（不计入本轮）：`cli.py` 与 `pipeline.HANDLERS` 还没接上 `sandbox.run`，接入时再核对调用位置；显式的默认端口等 `page._target` 的写法；收口复核列出的其余既有用例缺口。

**第 3 轮的修复 `c2bf7c0f`**，证明见 `reports/runtime/t007s2-fix/r3/`（`tests.patch` SHA-256 `989c80e76974905764aa2949cb4dd6e78951ae7919235729b311aa77add7f40c`，`code.patch` SHA-256 `01ccfd4475ac84f737461d2707e45a19fd07eb4804c0e95e7d3048ae4a0aace0`，`mutants.py` SHA-256 `53d87b1281f42227cbf4ce99f5840eff97e11a30259644911b6d05d5749c1e7a`，`run-r3.sh` SHA-256 `c6cff6122e5ce83433b5be4564b83d66abb9664f174bbc9d0d781d55da31d0b8`；提交的差异与两个补丁逐字节一致）：
1. 在 `5cc8505f` 的代码与用例上，4 个缺口变异体都存活（`gap-before.log`，SHA-256 `9871ae1032cd888b134c2d64efc58608c8ad3766f9bbfbfff891a7a934ae1de0`）：设限以前按位置读 3 个字节；设限以前读 3 个字节、再把位置移回去；放行出错时经 pidfd 杀掉、再按进程号等它；被杀的子进程按进程号回收。
2. 本轮的用例在 `5cc8505f` 的代码上：只有新的 R3-F01 用例失败（出错、被打断两种），其余 155 个通过。
3. 加上本轮的代码与用例，这 4 个、本轮的 R3-F01（关读端放回保护范围以外）、第 2 轮的 2 个、第 1 轮的 8 个，共 15 个都被杀（`mutants-r3.log`，SHA-256 `9c56db0dc934c315b5b61d835a6813391bbc037f1b9412c4ce5f402015ccb88e`）。用例与 `spawn` 都改了，所以前两轮的变异体重跑。
4. `tests/unit tests/contract` 1219 个通过，`tests/security/test_content_sandbox.py` 157 个通过；ruff、格式、mypy 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过（`run-r3.out`，SHA-256 `239e91f59a7481e1037c8d77803988858939035e994d146f9139d215494e049a`）。
5. 排队的脚本第一次误把 S3 批次输出里 `mutants.log` 的 `ends` 行当成那一批结束，本批的守卫看到 pytest 还在跑就拒绝了，什么都没执行（`run-r3-refused.out`）；改成等那一批自己的 `took` 行以后重跑。

收敛：第 1、2、3 轮依次 3、4、4 条中级，连续两轮没有减少，按 codex-review 停审。修完本轮以后，只对本轮的修复差异做一次收口复核（不算一轮）：没有高、中级问题就算通过，有就记 BLOCKED。

## 修复分支的收口复核（不算一轮）：没有通过，仍是 BLOCKED

审核 `5cc8505f..ff0786f4`，只审第 3 轮的修复差异（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T033630Z-rclosing.qZbklF` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s2-fix/review-closing.sh`）。`reports/runtime/t007-review/t007s2fix-closing.json`（`review.json` 的副本，SHA-256 `1ab9f1d0434086cc71c3ece07b5da2f756a3a27353318fe44b3ac36c5ee1aa2e`）：要修改，0 高 1 中 0 低。结论里写明 R3-F01 至 R3-F03 的修复没有新的高、中级问题，补丁哈希、清单与用例数与记录一致。

- **C-F01（中，只涉及用例）成立：回收夹具在调用 `waitid` 以前就记下 `pidfd`，没取到退出状态的调用也算回收。** 核实：`by_waitid` 先记再调用；`WNOHANG` 的 `waitid` 在子进程还没结束或已是僵尸但没被取走时可能返回 `None`，照样记成 `pidfd`。超时用例的 `wait_gone` 又把僵尸（`Z`）当成已结束。所以“超时以后只发 `SIGKILL`、只做一次非阻塞的 `waitid` 就放弃回收”这种退化，超时用例的断言照样全部通过。产品代码用的是阻塞的 `waitid`，没有实际泄漏。

按 codex-review 第 6 条：收口复核仍有中级问题，修复分支不合并，第 2 片照旧是 BLOCKED，不再加轮。修改建议（留给人决定，按向人提议的 D4 另开小修补）：`by_waitid` 只在调用返回了结果（不是 `None`）时记下回收；超时用例改用 `stat` 断言子进程已不在（僵尸也不算结束），另加一个“只发信号、非阻塞等一次就放弃”的变异体，修复前存活、修复后被杀。

后续（不计入，交给人）：模块说明里“`Popen` 下一次启动子进程时回收已结束的那些”要加条件：中断的回溯还引用着那个 `Popen` 对象时，它不进 `Popen` 的待回收表，下一次启动以后它仍可被等待。

修复分支三轮依次 3、4、4 条中级，都成立、都已处理（修复或写明边界）；收口复核 1 条中级，只涉及用例。

## 第二个修复单元 `agent/T007-sandbox-fix2`（修复分支收口复核的 C-F01，2026-12-14）

按向人提议的 D4（还在等人回复）：第 2 片在堆栈最底下、在关键路径上，修复分支收口复核的这一条只涉及用例，于是从 `140b58ee` 再开一个修复单元，单独审核，轮数上限照旧。

**修复 `4327a631`**：
- C-F01：`reaped` 夹具只在等待取到了子进程的退出状态时才记一次回收（`WNOHANG` 没取到的不算）；超时用例用 `stat` 核对子进程已不在（或那个进程号已是别的、启动时刻不同的进程），不再接受僵尸进程。
- 收口复核的跟进：已知边界里“`Popen` 下一次启动子进程时回收”加上前提：没有谁还引用着它的 `Popen` 对象（中断的回溯可能引用着）。模块说明与 ADR-055 第 4 条同改；ADR-055 验收补上“只算取到了退出状态的等待，`spawn` 返回时不留僵尸进程”。产品代码只改说明。

证明（`reports/runtime/t007s2-fix/fix2/`；`tests.patch` SHA-256 `a4b489a65f459dca6195ca73e4d0681674299d9b4ba8ba9e983c4a338b246613`，`code.patch` SHA-256 `b20fa420a546489734b14c7e7749f54f8389dc1e8593365fdc016c26ad78cfe7`，`mutants.py` SHA-256 `b9c442abc1a1d6ea3986ee302f5a7845bc6c9aa092e324f0870c64af39a52195`，`run.sh` SHA-256 `494e6300433cf6acfb6de41b5773a79169598f85fd0bb15a68d20682da0e6ea5`；输出 `run.out` SHA-256 `6baf170e8aa371f0bd492a5c9b426dfc03fd093734437c97d9d7da869623509c`；提交里代码、ADR 与用例的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 在 `140b58ee` 的代码与用例上，收口复核说的退化存活（`gap-before.log`，SHA-256 `59d59e70cef99dd629cf61611ed61b6cefa147fb170fa44b060468884ec68489`）：超时以后先用一次非阻塞的 `waitid`，见它还在运行就经 pidfd 发 `SIGKILL`、不再等它（只在超时这一条路上，别的路照旧）。
2. 加上新用例，它与修复分支三轮的 15 个共 16 个都被杀（`mutants.log`，SHA-256 `40a15295267c1d879a8187412345bef0bb898a0527ada01e78adaa7b63ac6fba`）。用例改了，所以三轮的变异体重跑。
3. `tests/unit tests/contract` 1219 个通过，`tests/security/test_content_sandbox.py` 157 个通过；ruff、格式、mypy 通过；manifest 通过。

### 第二个修复单元第 1 轮：1 中，已修复

审核 `140b58ee..c97fe9e2`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T043036Z-r1.frxqYz` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s2fix2-r1.json`（`review.json` 的副本，SHA-256 `62101690efd69dd88ff7c96fd118413b4b9e006ab3f8917b0eb41a0a35082e39`）：要修改，0 高 1 中 0 低，1 条跟进。核实成立：

- **R1-F01（中，只涉及用例）按进程号的等待没取到状态就不记了。** 上一单元的夹具把按进程号的等待与经 pidfd 的等待一样只在取到状态时记，ADR-055 第 4 条要的是持有 pidfd 以后一次也不按进程号等：超时以后先按进程号试等一次（`WNOHANG`），子进程恰好在那之前结束就会被它回收。核实：超时这条路上加一次 `os.waitpid(child.pid, os.WNOHANG)` 或 `os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG)`，`c97fe9e2` 的用例全部通过。修复：按进程号的等待一调用就记，不论取到了什么；经 pidfd 的等待仍只在取到状态时记。ADR-055 验收写明“按进程号的等待一次也不许，没取到状态的也算”。
- 跟进（不是本轮引入的）：超时用例 2 秒的墙钟包括子进程启动、写进程号文件的时间，机器极忙时可能还没写完就被杀，读文件失败。已有的偶发风险，记在这里，没有改。

**修复 `cdad949e`**。证明（`reports/runtime/t007s2-fix/fix2/r1/`；各文件的 SHA-256 在 `run.out` 开头；`run.out` SHA-256 `babecdcdd49e7d7ff2e57950de1dba3855d79b7864afe6a4cc3f223e8214d3c0`；提交里 ADR 与用例的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 缺口：上面两个变异体在 `c97fe9e2` 的代码与用例上都存活（`gap-before.log`，SHA-256 `1dd9f2915dd16ae99c4411d630e09d0dcfce5e664dd6c74215ed2e5d6a7648e0`）。
2. 加上新用例，它们与以前的 16 个共 18 个都被杀（`mutants.log`，SHA-256 `2fad5b78e29cde567d73d83df7497c408fd7455e542d12307c6623228f50167d`）。几个用例共用的夹具改了，所以以前的变异体重跑。
3. `tests/security/test_content_sandbox.py` 157 个通过；ruff、格式、mypy、manifest 通过。产品代码没改，没跑 `tests/unit tests/contract`。整批 113 秒。

### 第二个修复单元第 2 轮：1 中 1 低，已修复

审核 `140b58ee..47d80b7d`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T044024Z-r2.tOyl8A` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s2fix2-r2.json`（`review.json` 的副本，SHA-256 `fc017030a030931aceca543bfeec028a60b23c16b86b7b3931202d6cd1c9e272`）：要修改，0 高 1 中 1 低，2 条跟进。第 1、2 轮都是 1 条中级（没有减少；第 3 轮不少于 1 条就停审）。都核实成立：

- **R2-F01（中，只涉及用例）`Popen.poll()`、`os.wait4` 按进程号试等，夹具不记。** 夹具只换了 `os.waitpid` 与 `os.waitid`；`Popen` 的 `poll` 用的是 `subprocess` 加载时绑定的 `os.waitpid`，换不到。核实：超时这条路上加 `child.poll()`、`os.wait4(child.pid, os.WNOHANG)` 或 `os.wait3(os.WNOHANG)`（等任何子进程），`47d80b7d` 的用例全部通过。修复：`os.waitpid`、`os.wait`、`os.wait3`、`os.wait4` 一调用就记；测试期间启动的 `Popen` 换成一个子类，它的 `_internal_poll` 在还不知道子进程怎么结束时（那时才按进程号问系统）记一次 `Popen.poll`；用这个夹具的用例不等别的子进程。ADR-055 验收把这几种等待写明。
- **R2-F02（低，只涉及用例）经 pidfd 取到停止状态也记成回收。** 修复：经 pidfd 的等待只在取到结束状态（`CLD_EXITED`、`CLD_KILLED`、`CLD_DUMPED`）时记；产品代码只等 `WEXITED`，影响只在夹具的判定上，没有写变异体。
- 跟进（不是本轮引入的）：夹具换的是全局函数，分不出等的是哪个子进程；用它的三个用例没有别的等待，取 pidfd 失败、允许按进程号等的用例不用它。超时用例 2 秒的窗口见上一轮。都记在这里，没有改。

**修复 `0bb8d3d4`**。证明（`reports/runtime/t007s2-fix/fix2/r2/`；各文件的 SHA-256 在 `run.out` 开头；`run.out` SHA-256 `93da28fda9e2fd7a1603046e3d61f9a9113a68a0e560d928427c26d9e57d3c1e`；提交里 ADR 与用例的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 缺口：上面三个变异体在 `47d80b7d` 的代码与用例上都存活（`gap-before.log`，SHA-256 `4eed7ebb37ff6927d74d30dc5077467b7990c388171387bd211448347e459778`）。
2. 加上新用例，它们与以前的 18 个共 21 个都被杀（`mutants.log`，SHA-256 `a5a6ade4e3ca8925cbf6f9c2d607b5cee1ba090663bb6865e1c3f33ca039e5fa`）；夹具改了，以前的都重跑。
3. `tests/security/test_content_sandbox.py` 157 个通过；ruff、格式、mypy、manifest 通过。产品代码没改。整批 126 秒。

### 第二个修复单元第 3 轮：1 中，已修复；停审

审核 `140b58ee..c4a0aa64`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T045024Z-r3.e9Gy7y` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s2fix2-r3.json`（`review.json` 的副本，SHA-256 `09479b79345e7e4acd7f1dccc4874f55353ffcd31138af877abb6891cefe86e4`）：要修改，0 高 1 中 0 低，1 条跟进。第 1 到 3 轮都是 1 条中级，连续两轮没有减少：按停审规则（`.claude/skills/codex-review/SKILL.md` 第 6 条）本轮修完以后停审，对修复差异做一次收口复核。核实成立：

- **R3-F01（中，只涉及用例）`Popen` 析构时按进程号的等待来得太晚，夹具记不到。** `pytest.raises` 留着异常的回溯，回溯引用着 `Popen`，它在用例的断言以后才被回收；`spawn` 若没把子进程怎么结束告诉 `Popen`（`returncode`），析构时它按进程号去问。核实（`reports/runtime/t007s2-fix/fix2/r3/own-test.out`，SHA-256 `27a8963c81a298c180fcd2f547099d3cb5bb95b2221d4a1e8e48b3d0446f9871`）：`spawn` 因异常结束时不回填 `returncode` 的变异体下，`c4a0aa64` 的放行失败用例（4 组参数，都用 `pytest.raises`）全部通过；换上本轮的夹具，4 组都失败（`Popen left to wait`）。整个文件跑时，这个变异体与第一次写的那个（被 `SIGKILL` 结束时不回填）在 `c4a0aa64` 上也都被杀：`-W error` 下 `Popen` 析构发出的 ResourceWarning（子进程“仍在运行”）让回收它时正在跑的那个用例失败（`which.out`，SHA-256 `e7e84b0c5ce0457aeb47ebf66df9fddab704ff8fcbd9a17ff0f09869c343a5f5`：失败的是两个别的用例），不在出问题的用例上，也不一定发生。修复：夹具包住 `sandbox.spawn`，`spawn` 返回或抛出时，其间启动的 `Popen` 有 `returncode` 还没设的，记一次 `Popen left to wait`。ADR-055 验收补一句。
- 跟进（不是本轮引入的）：正常结束、等待期间被外面打断的用例只核对进程已不在，没核对回收方式，以后可以也用这个夹具。记在这里，没有改。

**修复 `963dee5c`**。证明（`reports/runtime/t007s2-fix/fix2/r3/`；各文件的 SHA-256 在 `run.out` 开头；`run.out` SHA-256 `e5b178fa9b95be9a0cb2abd2d06b4c7f97800bb6889fc3f4ebe470a0e2842ed6`；提交里 ADR 与用例的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 缺口：见上（按用例）。整个文件的变异批次里，本轮的变异体在 `c4a0aa64` 上也被杀（`gap-before.log`，SHA-256 `24a30e5441775ec3b27659d811091ccbbd321cc9a9e638f67876653179a3827a`；第一次跑的在 `first/`，`run.out` SHA-256 `07e92bd2374a5036d928ac8795bd8255384b92a4b80eabc60d4f29b7629073df`），原因同上。
2. 换上本轮的夹具（用例没有增加，仍是 157 个），本轮的 2 个与以前的 21 个共 23 个都被杀（`mutants.log`，SHA-256 `f1165a38003bc59d9f17bc42c6795b41f5a2a3da31936105410e9680f23b1e68`）；夹具改了，以前的都重跑。
3. `tests/security/test_content_sandbox.py` 157 个通过；ruff、格式、mypy、manifest 通过。产品代码没改。整批 116 秒。
4. 收敛：第 1 到 3 轮都是 1 条中级，停审；下一步对 `c4a0aa64..` 本轮修复的差异做收口复核（不算一轮）。

### 第二个修复单元的收口复核（不算一轮）：通过

审核 `c4a0aa64..7abe6733`，只审第 3 轮的修复差异（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T050757Z-rclosing.S7qc2j` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s2-fix/fix2/review-closing.sh`，SHA-256 `8242c0cfd369a23e9d9260e304c05b2a7abaac220959079351a0a23bd99d9c08`）。`reports/runtime/t007-review/t007s2fix2-closing.json`（`review.json` 的副本，SHA-256 `16e2a0af0ca1eaec65130224bd7bf3f528a759755ce17f76adc8537f1d4e74a9`）：通过，0 高 0 中 0 低，1 条跟进。结论：R3-F01 的修复符合 ADR-055 第 4 条及验收，能在断言以前识别没回填的 `returncode`，受影响的六个用例没有误报或相互干扰；没有新的高、中级问题。

- 结论里指出第 3 轮记录把增强的夹具说成“新用例”（用例数仍是 157）：已在上面第 3 轮那一条更正（只改记录）。
- 跟进：同第 3 轮的跟进（正常结束、等待期间被打断的用例没核对回收方式），已记，没有改。

**结论：第二个修复单元通过。** 修复了修复分支收口复核的 C-F01 与本单元 3 轮的 3 条中级、1 条低级，改的是用例、ADR-055 第 4 条与验收、`sandbox.py` 的模块说明（产品代码的逻辑没改）。按 D4，合并顺序照旧：T006 的堆栈与下面各片合入以后，这一片连同修复单元开 PR。
