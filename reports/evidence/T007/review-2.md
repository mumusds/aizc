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
