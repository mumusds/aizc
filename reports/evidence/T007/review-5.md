# T007 第 5 片审核记录：抽取任务从原件建首个正文版本（ADR-058）

本片叠在 T007 第 4 片 `agent/T007-tables` 上（审核范围是相对它的三点差异），审核合同是 ADR-058 第 1–9 条，以及它引用的 docs/09 第 1–4 节、docs/16 第 3 节、docs/06（`content_versions`、`version_artifacts`）、ADR-050 第 1–5 条、ADR-055、ADR-056 第 1 条与 `contracts/content.schema.json`。

本片的改动：
- 合同（提交 `b21a29c`，改订 `cc5a141`）：ADR-058；docs/29 第四十批；`MANIFEST.json`。改订把“项在抓取时结束”改成“项等抽取”：回执在存入结束以后就不再读，项若在抓取时结束，第六片的换标题回执上看不到。
- 实现（提交 `90bf8c0`，变异测试以后 `41bda2f`、`dd75a1c`（注释里 ADR-058 的条号），门禁以后 `09aba17`；其间合入第 4 片 `6b16101`、`62695ea`）：新文件 `backend/app/extracting.py`（抽取任务：排任务、读原件、子进程、核对、写版本、失败到底）；`backend/app/fetching.py`（存下原件时排抽取任务，项留着）；`backend/app/pipeline.py`（`lock_save` 给出存入）；`backend/app/api/ingestions.py`（回执与撤销跟随抽取任务）；`backend/app/content/page.py`、`child.py`（`WARC-Date` 必有，回答 `captured_at`）；`extract.py`（去掉 U+0000）；`sandbox.py`（嵌套过深的回答是 `PARSER_OUTPUT`）；`cli.py`、`tests/conftest.py`、`tests/e2e/backend.py`（worker 加抽取任务）。新测试 `tests/security/test_extract_job.py`（29 个），`test_fetch_job.py`、`test_refresh_api.py` 按资源最后 `ready` 改，单元测试补 `WARC-Date`、U+0000、嵌套过深的回答。手写约 790 行，其中测试约 495 行，超过每个 PR 400 行的目标：抽取任务、回执跟随与它们的验收测试拆开就各自不能验收。

审核之前：受影响的测试（`test_extract_job.py`、`test_fetch_job.py`、`test_refresh_api.py`、`test_ingestions_api.py` 等跑全部阶段的测试与单元测试）656 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–4 片之后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s5.py`：48 个变异体，每个去掉或削弱一条规则（抓取排任务、去重键里原件的哈希、任务行的存入与项；资源不是文章、指向别的原件、已有版本时不抽取，写回时在锁下再判断；租约丢了不写；项在抓取时结束、不必抽取时不结束、写了版本不结束、失败到底不结束；回执与撤销跟随抽取任务、按去重键找它；存储读不了改为失败、超时不重试、子进程的每种错误都重试、不可用记成损坏；回答不核对、键不核对、清洗记录与编码的类型；版本的各列、原件登记、资源的状态、修订号与语言；失败到底只改没有版本的 `partial`；`WARC-Date` 必有与格式；去掉 U+0000；嵌套过深），在分离的检出里各跑一次四个测试文件（`-x -W error`）。

- `90bf8c0`：日志 `t007s5-mutants-90bf8c0.log`（SHA-256 `b84478da00004a7796515b6350684b63cbee35c48692f769f7cb8a55ad0df59d`）。未变异 236 个通过；48 个里 46 个被杀，2 个存活：判断“已有版本”的那一条（再跑一次时版本按唯一键复用，测试只看版本的个数，看不出资源又被改了一次）；失败到底时“没有版本”的那一条（有版本的资源已是 `ready`，`partial` 的条件先挡住了）。都是测试缺口。
- 修复 `41bda2f`：再跑一次以后资源的修订号不变；资源有版本、又被改回 `partial` 时，失败到底不把它改成 `failed`。
- `41bda2f`：日志 `t007s5-mutants-41bda2f.log`（SHA-256 `901456101dde784ad2d2f63f87450679aaed7b491833efc40f6516bde389a101`），脚本 SHA-256 `a9ce5b06b935d97385f8c5b234c66c2c516235e4953f6a6ccea512873adae77e`。未变异 236 个通过；48 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

`2995f9e`（第 6 片的头，含本片）上在分离的检出里跑 `scripts/run_gates.py --established`（`TECHVAULT_TEST_DATABASE_URL` 指向本机的 PostgreSQL 17），2026-12-09 06:45–07:18（UTC）：G0、G1、G3、G4、G6 PASS（G1 776 个与 3 个，G3 385 个，G4 的端到端 190 个，G6 的安全测试 2076 个用例通过；端到端里文章的回执跟到抽取结束），G2 FAIL：`tests/unit/test_cli.py` 的 2 个用例仍期望 worker 启动行里没有 `extract`。本片给 worker 加了抽取任务，这个测试没跟着改；审核之前只跑了受影响的测试文件，没有跑整个单元测试，所以漏了。结果 `reports/runtime/t007s6-gates-2995f9e/gates.json`（SHA-256 `a837de8debe60351516c5399cbb81b1984b8336af007f9f1c0ddebf493064f60`），各档日志在同一目录。

修复 `09aba17`（测试期望的启动行列出 `extract`），合入第 6 片为 `78dee3b`；`78dee3b` 上再跑 G2：PASS（1113 个用例通过），结果 `reports/runtime/t007s6-g2-78dee3b/gates.json`（SHA-256 `6da48e99fdf15c674ed751dc9d0e5d7d790f22d06150341767d8183841fdf76b`）。`2995f9e` 与 `78dee3b` 之间只差这个测试文件。两次门禁期间机器上没有跑别的测试（只跑过 ruff 与 mypy）。本片的门禁以这两次为准，与第 6 片共用。

## 合入第 2–4 片审核以后的设计（审核之前）

第 2–4 片经审核以后（第 1–3 片收口复核没有通过，记为 BLOCKED；第 4 片收口复核通过），本片照它们的终版重新合并：`77f2d6a2`（第 2 片的设计）、`15750fe3`（第 4 片 `18586538`：第 3 片终版的移植与第 4 片 8 轮的修复）、`1fb3d43a`（第 4 片收口复核以后的 `eabb7b88` 与记录 `450330a5`）。冲突在 `extract.py`（本片在解析以前去掉 U+0000，第 4 片的解析与展开以后的界限）、`child.py`（本片的回答带 `captured_at`，照第 2 片的界限核对回答）、`tests/unit/test_content_extract.py`（两边的用例都留）与 `MANIFEST.json`（重新生成）。合并以后与第 4 片的差异正是本片自己的改动（23 个文件，+882 −66）。

`15750fe3` 提交以前的检查：`tests/unit` 与 `tests/contract` 1817 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过（`reports/runtime/t007s5-merge/merge-check.out`，SHA-256 `c352b31d9728adf62f29b14f940775d6c20b571ee79260484133144f6ef33e52`）；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`merge-check-docs.out`，SHA-256 `7c81669a2924b198ed9a4adfe25a765decc3a9b69382f40e0428aa66eb490087`）；`tests/security` 2184 个通过（`t007s5-merge-security.out`，SHA-256 `181cd4fff419d3ac29ccbdb17564103dd9e017e09e9aad3846c9ff01b8959593`）；`tests/integration` 387 个通过（`t007s5-merge-integration.out`，SHA-256 `434552f3364e6a26138b4b2b8beac04f84ae425008121d9a8516d0dbc75c439a`）。`1fb3d43a` 上 `tests/unit` 与 `tests/contract` 1817 个通过。

### 审核之前的跟踪与变异测试

`1fb3d43a` 的分离检出（脚本 `reports/runtime/t007s5-merge/run-s5-premut.sh`，SHA-256 `0dc3091f5ab57407871ab5505c07e85ffc9545eaabdb8b87c2f638f2668c3c73`；输出 `run-s5-premut.out`，SHA-256 `7843a83641b2958e3db58c4f5601220b00898636e2c1a5cdcf27f931d28e16a3`）：
- 跟踪 `extract` 入口封住以后的系统调用（工具同第 4 片），850 份原件（第 2 片的、两个最大的页面，加两个抽取测试文件交给 `extract` 的页面去重以后的）都以 0 结束，只有 `brk`、`exit_group`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`，都在白名单里（`reports/runtime/t007s5-merge/seen-raw.txt`，SHA-256 `4877577d0dcebcff1252299f9dbce709ebcca99bb98e8c14b29826f48d5b7b28`）。
- 未变异 676 个通过。本片的 48 个变异（`mutants-t007s5.py`）：45 个被杀，没有存活，3 个套不上：“不要求时刻”“任何写法的时刻”“嵌套过深的回答出错”。合并第 2 片的终版以后，这三条规则由第 2 片的写法实现（记录头逐行固定，时刻是其中一行，另由 `_moment` 排除不存在的时刻；解码时 `except (ValueError, RecursionError)`），本片原来的变异对着的代码已不在。照合并以后的代码改写成 4 个（`reports/runtime/t007-mutants/mutants-t007s5-ported.py`，SHA-256 `22bceca277aa6ef10cec7638d1fbd5dd0091fda97a845803132deca47cc4144a`：没有 WARC-Date 一行的记录当网页读、时刻是任意文字、不存在的时刻、过深的回答不是 `PARSER_OUTPUT`；一个变异可以是几处替换，每处都要正好套上一次），在第 1 轮的批次里跑（见下）。日志 `reports/runtime/t007-mutants/t007s5-mutants-1fb3d43a.log`（SHA-256 `a0aaba3f687876ff956107cfaaf97dc579dc99534c1a0615048ad3b64fe451db`）。

## 第 1 轮

审核 `agent/T007-tables...1fb3d43a`（三点差异；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261212T185352Z-r1.1Wfx6e` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s5-r1.json`（`review.json` 的副本，SHA-256 `997a5162a1994f8b3788e8b7eda772d4c58762435ee1daa773172398dee79edd`）：要修改，1 高 7 中 0 低，1 条跟进（ADR-052 第 4 条仍写着重新抓到时项结束，与 ADR-058 第 2 条不一致：本轮在 ADR-058 第 2 条写明它也改 ADR-052 第 4 条）。8 条都用先写的用例在 `1fb3d43a` 的产品代码上核实：

- **R1-F01（高）地址里有孤立 `%` 的网页抓到以后必然抽取失败。** 抓取照地址原样发送不构成转义的 `%`，记录照样写下（ADR-050 第 3 条），`canonical.checked` 要求每个 `%` 都是转义：`test_content_page.py` 的四种写法都是 `AST_INVALID`（第 3 片的记录把这件事留给本片）。修改：来源的地址里路径与查询中这样的 `%` 写成 `%25`，已有的转义与空查询照旧（`page.source_uri`，`_target` 也用它）。
- **R1-F02（中）子进程失败时不看租约是否丢了。** 实测：子进程运行期间租约丢了，回答 `NOT_HTML` 得 `Fail`、超时得 `Retry`，只有正常的回答得 `Drop`。修改：不论子进程回答什么，先看租约，丢了就什么也不写。
- **R1-F03（中）资源不再指向原件以后，管理员取消抽取，回执与撤销对不上。** 回执按资源现在的原件算去重键，撤销按项取全部抽取任务：资源不再指向原件（或不在了）以后管理员取消抽取，回执显示 `processing`，撤销却按已取消的任务判断，回 409。修改：撤销也按回执的去重键找（`EXTRACT_KEYS`），两者都找不到时这一项照抓取任务显示与判断，可以撤销。
- **R1-F04（中）已有的版本要等再解析成功才用，冲突时也不看状态。** 实测：版本在而资源没有指向它时，子进程起不来就用不上它；冲突分支会激活 `candidate`、`rejected` 的行。修改：读原件以前先找同一原件、解析版本与管线版本的版本（docs/09 第 4 节）：已核对的不起子进程，直接用它；不是已核对的不激活，任务失败（`version_not_validated`）；写回里冲突时只用已核对的（不是就出错，下一次尝试失败）；资源的语言取那个版本的。
- **R1-F05（中）清洗记录能盖掉核对过的编码。** 实测：清洗记录里的 `encoding: null` 盖掉顶层的编码；清洗记录里的 U+0000 让写回出错（`DataError`）。修改：清洗记录照 ADR-056 第 4 条核对（键、规则、定位、字符数、条数的上限、`removed_more`、`folded` 正是文档里折叠的块），编码是 Encoding 标准的名字，由父进程最后写入；文档与清洗记录的字符串里有 U+0000 是 `PARSER_OUTPUT`。
- **R1-F06（中）来源的地址与时刻没有与原件核对。** 实测：子进程回答别的合法地址、别的时刻都写成了版本。修改：父进程自己从核对过的原件读出记录头（`page.read_record`，不解析网页），子进程回答的必须相同（否则 `PARSER_OUTPUT`），来源用父进程读出的。
- **R1-F07（中）写回的并发用例看不出资源的行锁被删掉。** 修改（只加用例）：另一个事务锁着资源、让它不再指向原件，写回等它提交，读到提交后的资源，不写版本；去掉 `FOR UPDATE` 时写回照旧读到原来的行，写下版本并在那个事务提交以后激活它，用例失败（逐个核对，见下）。
- **R1-F08（中）网页没有语言时保留原来语言的用例，原来的语言就是空的。** 修改（只加用例）：先把资源的语言设为 `en`，抽取没有语言的网页以后仍是 `en`；把这一列改成网页的语言（为空就清空）时用例失败。

ADR-058 第 2、3、4、6 条与验收随之修改。

修复以前的用例输出：`reports/runtime/t007s5-r1/before-fix-final.out`（SHA-256 `edd31e73bd87be6111b1f730cf0662803a768d90a2376ae2c132cdc90bf6761c`；`1fb3d43a` 的 `extracting.py`、`page.py`、`ingestions.py` 加 `93220094` 的用例，跑完恢复）：两个测试文件 28 个失败、164 个通过。修复以前也通过的：R1-F07、R1-F08 的用例（只加强证据），以及原有的。最早写的用例在工作区的输出 `before-fix.out`（SHA-256 `875e6f618943cb56fe8dac0c70e65a9a1ebaf8bdd4928189715bd768c8bdda42`）：抽取任务的测试 28 个失败、31 个通过（其中原有的“时刻不合格式”用例后来改成发布时间：时刻现在取记录的，子进程的不同就是 `PARSER_OUTPUT`）。

修复：`93220094`（`extracting.py`、`page.py`、`ingestions.py`；用例；ADR-058；MANIFEST）。提交以前抽取任务与页面的测试 192 个通过，ruff、格式、mypy 通过，manifest 通过。

本轮的变异 `reports/runtime/t007-mutants/mutants-t007s5-r1.py`（33 个，SHA-256 `9ea35832a2fa5e6223404a352eb244adb21e4f9831a336a2a0fe756cb3e81d3a`）逐个拿掉本轮修复加的规则。先在工作区对着修复和还没提交的缺口用例跑了一遍：33 个都被杀。缺口用例（清洗记录或其中一条删除记录是列表、`removed_more` 是布尔值、小于 0、超过上限、定位不是文字、编码是标签而不是标准名、键里有 U+0000、父进程读不出记录、子进程运行期间写下不是已核对的同键版本）在 `80980fc3`。提交以前 ruff、格式、mypy、manifest 通过。

### 第 1 轮修复以后的检查与变异测试

`80980fc3` 上的检查（脚本 `reports/runtime/t007s5-r1/run-s5r1.sh`，SHA-256 `0febc3df64c70c38e4d5557dac12c91790ac4360522af36fb3cee46a874c8723`；输出 `run-s5r1.out`，SHA-256 `9d30ecefb622b92e972d49e76bd78eda27f808b65cedf827fcf8efbe930a92d6`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1817 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`test_checkpoints_and_agent_state`）（`reports/runtime/t007s5-r1/after-fix.out`，SHA-256 `b04bf99c8ac8095fe359ebefc8df24565ccebd4705c000a4e93cc177b5cd2f62`）。`tests/security`：2223 个通过（`r1-security.out`，SHA-256 `8ee3035e538d8d43acca9af0bf01db3d50f18a5152666783670970e26a54d185`）；`tests/integration`（另一个进程）：387 个通过（`r1-integration.out`，SHA-256 `0a14c76031b241a5b4fcf4c9a93033263f5d3e059a55f628df23279e4476c9b0`）。
- 分离检出上的跟踪：850 份原件都以 0 结束，只有 `brk`、`exit_group`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`，都在白名单里（`reports/runtime/t007s5-r1/seen-raw.txt`，SHA-256 `0dbce81280e4ba5a17e1b6781827b668935652575af14fd7d1b4ad4f86b61d57`）。
- 本轮的 33 个：未变异 715 个通过，33 个都被杀。移植的 4 个：4 个都被杀。本片的 48 个重跑：29 个被杀，没有存活，19 个套不上（第 1 轮的修复改了它们对着的代码：3 个是审核之前已改写的时刻与过深的回答；其余 16 个照 `01b0d7bf` 的代码改写进 `mutants-t007s5-r2-ported.py`，或者由后面几轮对着同一规则、套得上的变异代替，见该文件开头，在第 3 轮的批次里跑）。日志 `t007s5-r1-mutants-80980fc3.log`（SHA-256 `d842e305e8d463399df7d90804ec17706183f920a8eb69cbfaebf872746fa16f`）、`t007s5-ported-mutants-80980fc3.log`（`4a57fc4656767e0606038eb9b96392eb368c3ee9cf9b5f93a7356ca3d3664ece`）、`t007s5-mutants-80980fc3.log`（`4d28a0019f80e1ae82d73b735ead511bcfabfccc3d75a60cee39ed48301419dd`），都在 `reports/runtime/t007-mutants/`。

## 第 2 轮

审核 `agent/T007-tables...80980fc3`（三点差异；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261212T200239Z-r2.BjZZzy` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s5-r2.json`（`review.json` 的副本，SHA-256 `d26b25e4b69bf7896855c755195a688392b3c619264c4581f325fee8a181c7b1`）：要修改，0 高 8 中 0 低，没有跟进。高、中级合计 8 条，与第 1 轮相同（还不是连续两轮不减少）。8 条都用先写的用例在 `80980fc3` 上核实：

- **R2-F01（中）复用版本时没有锁住版本行。** 写回在资源的行锁下用普通查询读版本的状态，激活时不再看状态：另一个事务在这之间把它改为 `rejected`，资源仍指向它。实测：另一个事务锁着版本行、把它改为 `rejected`，写回不等它（用例里等不到写回等锁，失败）。修改：写回里用 `FOR SHARE OF v` 读那个版本，持到提交；等它提交，按提交后的状态判断（不是已核对的就出错，下一次尝试失败）。
- **R2-F02（中）租约丢了只在子进程返回以后看一次。** 实测：读资源（不必抽取）、用已有的版本、读存储（读不了）、核对回答时心跳报告丢了，分别得到写回、写回、`Retry`、写回；写回等资源的锁期间丢了，照样提交。修改：尝试结束时不论得到什么都先看（`run` 包着 `_attempt`，丢了就 `Drop`）；两种写回（`_kept`、`_ended`）在等到的锁下最后再看一次，丢了抛 `LeaseLost`，整个回滚，worker 什么也不写。失败的写回（`jobs.fail` 与 `when_failed`）不经过处理器，尝试结束以后只靠数据库的租约围栏，写进 ADR-058 的代价。
- **R2-F03（中）编码或删除规则是数组、对象时进了重试。** 实测：`[]`、`{}` 在字典与集合里查找时抛 `TypeError`，任务记为 `handler_error` 重试。修改：先要是文字再查。
- **R2-F04（中）清洗记录的定位可以有孤立的代理码位、为空或超长。** 实测：`\ud800`、`\udfff` 让写回出错（`jsonb` 存不下，重试）；空定位与 2049 个字符的定位照样存下。修改：定位是 1 到 2048 个字符（`extract` 留它的末尾 2048 个字符，ADR-056 第 6 条）；文档与清洗记录的字符串里有孤立的代理码位是 `PARSER_OUTPUT`（`_storable`）。2048 个字符的定位照样存下（用例）。
- **R2-F05（中）父进程接受不是网页的原件的回答。** 实测：`text/plain` 的原件，子进程照网页回答了文档（地址与时刻都是记录的），写成了版本。修改：父进程读出的记录的媒体类型必须是网页的，否则是 `PARSER_OUTPUT`。
- **R2-F06（中）图片可以带伪造的归档引用。** 实测：顶层与引用里的图片改成 `archived` 加任意 UUID、`missing` 加 UUID、`excluded`，重新算哈希，都写成了版本。修改：每个图片都要是 `extract` 建的样子：`missing`、`artifact_id` 为空。网页的图片照样是 `missing`（用例）。
- **R2-F07（中）“另一份原件”的用例只验证了空引用。** 修改（只加用例）：同一工作区另存一页（另一个哈希，它的抽取任务取消），在任务开始以前、子进程运行期间、写回等资源的锁期间让资源指向它，都不写版本、项照样结束；回执与撤销的用例加上指向它的情形。去掉“指向载荷里的原件”的比较（只看有没有原件）、回执或撤销按项而不按原件找任务时，用例失败（逐个核对，见下）。
- **R2-F08（中）复用版本的用例看不出提前读原件。** 修改（只加用例）：复用的那次尝试用读不了的存储（`object_store_path` 为空），照样成功、版本复用、修订号加一、不起子进程；把读原件挪到找版本之前时用例失败。

修复以前的用例输出：`reports/runtime/t007s5-r2/before-fix.out`（SHA-256 `25b14710fce92ca7918633a1539e9288611de4f4a2c2b918fdc2da1fcc96b747`；`80980fc3` 的产品代码加本轮的用例）：19 个失败、74 个通过。修复以前也通过的：R2-F07、R2-F08 的用例与网页图片、2048 个字符的定位的用例（只加强证据），以及原有的。写回等锁期间租约丢了的用例在这次输出以后加了“不建版本”的情形（`_ended` 的检查，等的是存入的行），没有在修复以前的代码上跑；它护着的规则由变异“F02 no item ended looked at”核对（见下）。

修复：`51d9f8e7`（`extracting.py`；用例；ADR-058 第 4、6 条、代价与验收；MANIFEST）。提交以前抽取任务与页面的测试 227 个通过，ruff、格式、mypy 通过，manifest 通过，`gen_docs.py --check` 一致。

本轮的变异 `reports/runtime/t007-mutants/mutants-t007s5-r2.py`（24 个，SHA-256 `bd1718a7a6d4a83069e01aa55638e703f8074f5ef8fd958622dd08bf62855567`）逐个拿掉本轮修复加的规则；前两片与第 1 轮的变异里因本轮与上一轮的修复套不上的，照修复以后的代码改写在 `mutants-t007s5-r2-ported.py`（20 个，SHA-256 `2f429f8a3814417e382f78db360b73f81366bf0e2da70a3a13a47d95784b8e9f`，文件开头写明哪些不改写、由哪个变异代替）。两个脚本都按 `01b0d7bf` 的代码写（第 3 轮把写回最后的检查改成 `held(w)`，见下），在第 3 轮的批次里跑。

## 第 3 轮

审核 `agent/T007-tables...51d9f8e7`（三点差异；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261212T203656Z-r3.namDdR` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s5-r3.json`（`review.json` 的副本，SHA-256 `d7f95e9499181d77b8190fd3282465f6498f30ad852f9e60660c6193b4b2fcf4`）：要修改，2 高 6 中 0 低，3 条跟进。高、中级合计 8 条：第 1–3 轮是 8、8、8，第 3 轮不少于第 2 轮、第 2 轮不少于第 1 轮，按停审规则停审，修复以后做一次收口复核（不算一轮）。8 条都用先写的用例在 `51d9f8e7` 上核实：

- **R3-F01（高）等任务行锁期间租约丢了，照样提交版本。** 写回最后的检查在写回函数里，`jobs` 在它返回以后才锁任务行（`_write_then`）；等这把锁期间心跳报告丢了，而数据库还认这份租约，版本、资源与项都提交了。实测：另一个事务锁着任务行，写回等它，其间心跳报告丢了，有版本与不建版本两种写回都提交了。修改：写回最后先锁任务行（`jobs.LOCK`，`jobs` 接着锁的就是它，此后不再等别的行），再看租约。
- **R3-F02（中）尝试抛出异常时不看租约。** 实测：心跳报告丢了以后子进程起不来（`OSError`），在最后一次尝试上任务记为 `handler_error` 并失败到底，资源 `failed`。修改：`_attempt` 抛出异常时也看租约，丢了就 `Drop`；数据库角色能绕过行级安全的错误照旧抛出（用例）。
- **R3-F03（高）解析以前删掉 U+0000 会拼出新的标签。** 实测：`<pre>a<`U+0000`b>c</pre>` 的代码成了 `ac`；`<scr`U+0000`ipt>` 成了脚本，里面的正文被删；`<pre>` 后面先是 U+0000 再是换行时换行被当成紧跟的换行去掉；`&am`U+0000`p;` 成了 `&`。修改：解析以前换成 U+FFFD（HTML 的分词在标签名、属性、注释与原样文字里就这样换），不再删；正文里显示为 U+FFFD 写进 ADR-058 的代价。原有的用例随之改：标题、正文、代码与地址里是 U+FFFD。
- **R3-F04（中）文档里的孤立代理码位得到 `AST_INVALID`。** `canonical.checked` 先把文档写成 UTF-8，孤立的代理码位在那里就失败，到不了 `_storable`。实测：标题、作者、属性里的孤立代理码位是 `AST_INVALID`（属性的那一个连块的哈希都算不出，用例不重算哈希）。修改：先查 `jsonb` 存不下的字符，再 `canonical.checked`。
- **R3-F05（中）折叠的核对放过不是 `true` 的值与不是段落的块。** 实测：段落的 `attrs.folded` 是 1、字符串、`false`（清洗记录的 `folded` 为空），代码块折叠并记在 `folded` 里，都写成了版本。修改：有 `folded` 的块必须是段落、值必须是 `true`（ADR-056 第 10 条），清单照旧与清洗记录比较。另补关注推广折叠的正例。
- **R3-F06（中）写回把资源的 `updated_at` 写回等锁以前的时刻。** 实测：另一个事务锁着资源、写下 `updated_at`，写回等它提交以后，建版本与失败到底都把 `updated_at` 改成了更早的事务开始时刻。修改：`MAKE_CURRENT` 与 `FAIL_RESOURCE` 用 `statement_timestamp()`，失败到底（`_failed`）先锁资源。
- **R3-F07（中）不必抽取的用例看不出先读原件、先起子进程。** 修改（只加用例）：任务开始以前就不再是文章、不再指向原件、指向别的原件、不在了、已有版本，用读不了的存储与起不来的子进程，第一次尝试照样结束。
- **R3-F08（中）写回的竞争用例只有被拒的版本。** 修改（只加用例）：子进程运行期间另一次运行写下同一键的已核对的版本（语言是 `en`），写回用它：第一次尝试就成功、没有第二个版本、原件只登记一次、修订号加一、语言是它的、项结束。

3 条跟进（不在本片改，交给人）：第 1–3 片收口复核的遗留照旧由人决定；docs/09 第 3 节写心跳默认 20 秒，worker 按 90 秒租约的三分之一续租（30 秒），是本片以前就有的文档与实现的差异；`fetching.py` 存下原件的写回（第 64 行一带）也用事务开始时的 `now()` 写资源的更新时刻，与 R3-F06 同类，属抓取任务（ADR-050），不在本片。

修复以前的用例输出：`reports/runtime/t007s5-r3/before-fix.out`（SHA-256 `4172be25e413b58ecae0d668a6a7582f2f01c67613b95873207b97d65e74fde6`；`51d9f8e7` 加本轮的用例，输出开头有提交与工作区状态）：抽取任务与清洗的两个测试文件 17 个失败、448 个通过。修复以前也通过的：R3-F07、R3-F08 的用例、关注推广折叠的正例与“不安全的角色照旧抛出”，以及原有的。

修复：`01b0d7bf`（`extracting.py`、`extract.py`；用例；ADR-058 第 4、6、7 条、代价与验收；MANIFEST）。提交以前抽取任务、清洗、页面与沙箱的测试 761 个通过，`tests/unit` 与 `tests/contract` 1821 个通过，ruff、格式、mypy 通过，manifest 通过，`gen_docs.py --check` 一致。本轮的变异 `mutants-t007s5-r3.py`（15 个，SHA-256 `40fa723700182bd55659a9acee363bf6f271e660b3d5323402ca9e9dd58524b0`，含按新写法改写的本片“U+0000 kept”）。

### 第 3 轮修复以后的检查与变异测试

`01b0d7bf` 上的检查（脚本 `reports/runtime/t007s5-r3/run-s5r3.sh`，SHA-256 `05095d86dab5af35ba7045278cfbf41033bbba5b963a28176175dad804a9e5be`；输出 `run-s5r3.out`，SHA-256 `4b473f0ce1c73081ef18b037703cd2bfd6da9764b58e2efe3ab7744b9d3577d6`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`test_checkpoints_and_agent_state`）（`reports/runtime/t007s5-r3/after-fix.out`，SHA-256 `63be914f268178e847bdce755fe5fecc78429e486fa6854ddf9e22c447c5488f`）。`tests/security`：2265 个通过（`r3-security.out`，SHA-256 `0c5480fd413edfe409c839d639d7ef685e0f035bb8591616a69b4d7f9ebdae13`）；`tests/integration`（另一个进程）：387 个通过（`r3-integration.out`，SHA-256 `35266089a1964beeca1fc290d21c580200b57342dd21c5bdc7f4ac779a66aafb`）。
- 分离检出上的跟踪：865 份原件都以 0 结束，只有 `brk`、`exit_group`、`mmap`、`mremap`、`munmap`、`rt_sigaction`、`write`，都在白名单里（`reports/runtime/t007s5-r3/seen-raw.txt`，SHA-256 `d543d49692b073dc03776040a6e36734d7b86594e2f30c6510bd19c3e4d4ce3d`）。
- 变异（未变异 761 个通过），日志都在 `reports/runtime/t007-mutants/`：
  - 第 3 轮的 15 个（`mutants-t007s5-r3.py`）：14 个被杀，1 个存活：“F05 folded any value”（去掉 `attrs.folded` 必须是 `true` 的检查），就是收口复核的 C-F01（日志 `t007s5-r3-mutants-01b0d7bf.log`，SHA-256 `0f199446d796c06049c797bdc3038f9220e3d7f48c965bbbea65c11ba5b5c8c2`）。
  - 收口复核的 2 个（`mutants-t007s5-closing.py`，SHA-256 `d10892a6f49682fffeda64d288f0e7adb7b527c7f144c818ff999a38e199a576`：去掉 `MAKE_CURRENT`、`FAIL_RESOURCE` 里的 `updated_at` 赋值）：都存活，就是 C-F02（日志 `t007s5-closing-mutants-01b0d7bf.log`，SHA-256 `8f69c180123311df682d0debf010c97a69fc5aac55d24cba099d50143bdbf05d`）。
  - 第 2 轮的 24 个（`mutants-t007s5-r2.py`）：都被杀（`t007s5-r2-mutants-01b0d7bf.log`，SHA-256 `30181cf20935ac1b67fc344d1ed73cf95c846cc8723adb9951a77888ead5cb07`）。
  - 改写的 20 个（`mutants-t007s5-r2-ported.py`）：都被杀（`t007s5-r2-ported-mutants-01b0d7bf.log`，SHA-256 `01d9b4fa3caad4c936564dad638965524d6710bbd4766e720e72f9a428a0bb65`）。
  - 审核之前改写的 4 个（`mutants-t007s5-ported.py`）：都被杀（`t007s5-ported-mutants-01b0d7bf.log`，SHA-256 `cbafedfb7b7ebde5f66e6ca75f629a978d8c3385ff2f210b9720b3d129b8992d`）。
  - 第 1 轮的 33 个（`mutants-t007s5-r1.py`）：26 个被杀；6 个套不上（R1-F05 的规则，第 2、3 轮的修复改了它们对着的代码，已改写进 `mutants-t007s5-r2-ported.py`，都被杀）；1 个存活：“F06 a record unread trusted”（`t007s5-r1-mutants-01b0d7bf.log`，SHA-256 `c25a32c531d112242d3cd5c4b539cb2ba58399a18e5cfeff0bec26c5695407c2`）。它在 `80980fc3` 上被杀。核实：这个变异在父进程读不出记录时编一条记录，媒体类型是空的；第 2 轮加的“记录必须是网页的”（R2-F05）拦下它，结果仍是 `PARSER_OUTPUT`，所以存活的原因是变异的写法，不是用例缺口。照现在的代码改写为媒体类型是 `text/html` 的记录（`mutants-t007s5-r3-ported.py`，SHA-256 `c6ad1699d387e18e460ea36009bb1ea00af1d714ad5ce310eeb8a8e3b8082018`），在同一个检出里跑：被杀（日志 `t007s5-r3-ported-mutants-01b0d7bf.log`，SHA-256 `5eb86cc1ba49488f85903e3e110abc700b1efc46d2271794d8d4fa725ff8bead`）。
  - 本片的 48 个（`mutants-t007s5.py`）：27 个被杀，没有存活，21 个套不上：13 个改写在 `mutants-t007s5-r2-ported.py`（“去重键里没有原件的哈希”拆成回执与撤销两个），其余 8 个由套得上的变异代替（租约丢了照写：第 2 轮的 F02；清洗记录不核对：第 1 轮的 F05；语言的两个：第 1 轮的 F04、F08；U+0000：第 3 轮的“U+0000 kept”；时刻与过深的回答：`mutants-t007s5-ported.py`），见 `mutants-t007s5-r2-ported.py` 开头（`t007s5-mutants-01b0d7bf.log`，SHA-256 `c7f07a2e450a467c34f8087dc2d0378cab4b9cce756b95d6ffb7c65ba8a04cce`）。
  - 合计：存活的只有收口复核指出的两处用例缺口（3 个变异：C-F01 1 个、C-F02 2 个），其余规则都有用例护着。

## 收口复核：不通过，BLOCKED

审核 `51d9f8e7..01b0d7bf` 的修复差异（`01b0d7bf`；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261212T205846Z-rclosing.TTRcPs` 里 `codex.log` 的 `model:` 行）。启动脚本 `reports/runtime/t007s5-r3/t007s5-closing.sh`（SHA-256 `f51e3c0a4eac8fc2e12028c8c70e1593028f1ce134848cdb133d8b704cfbba24`）。`reports/runtime/t007-review/t007s5-closing.json`（`review.json` 的副本，SHA-256 `aa65598d453dd634ed1284f5659f2acb1ca1d5ac49465ab6bda9f5d7d79e8f91`）：要修改，0 高 2 中 0 低，没有跟进；结论里写明修复与修改后的 ADR-058 一致，没有发现新的高、中级运行时缺陷。2 条都只涉及用例，都核实成立：

- **C-F01（中）折叠的非法值的反例护不住“只能是 `true`”。** 核实：三个反例把段落的 `attrs.folded` 改成 1、字符串、`false`，清洗记录的 `folded` 仍是空的；去掉 `_reported` 里的 `is not True`，折叠的段落与清洗记录对不上，三个用例照样得到 `PARSER_OUTPUT`。第 3 轮的变异“F05 folded any value”（只去掉这个检查）在 `01b0d7bf` 上存活（见上一节），与它一致。
- **C-F02（中）`updated_at` 的用例放过不写时间。** 核实：持锁的事务把资源的 `updated_at` 写成 `dated[0]`，断言只要求 `changed >= dated[0]`；去掉 `MAKE_CURRENT` 或 `FAIL_RESOURCE` 里的赋值，值不变，用例照样通过（数据库没有改写更新时刻的触发器）。照这条写的两个变异（`mutants-t007s5-closing.py`）在 `01b0d7bf` 上都存活（见上一节）。

按停审规则（`.claude/skills/codex-review/SKILL.md` 第 6 条；所有者 2026-12-11 的要求：收口复核不通过不追加复核）记 BLOCKED，`.ai/state.json` 的 `blockers` 记上本片。建议的修改（没有做，要人决定是否连同复核一起做；或者本片合并以后由代理开一个从第 1 轮审起的小修补 PR）：
1. C-F01：三个非法值的反例同时把那个段落的 ID 写进清洗记录的 `folded`，只剩值不对；关注推广折叠的正例断言存下的 `attrs.folded` 是 `true`。
2. C-F02：持锁的事务提交以前取一个严格更晚的数据库时刻（例如 `clock_timestamp()` 再取一次），断言写回以后的 `updated_at` 不早于它；建版本与失败到底两种写回都这样断言。

本片的结论：BLOCKED（第 1–3 轮的 24 条高、中级意见都成立、都已修复，没有误报；收口复核的 2 条都是用例缺口，产品代码没有新的意见）。

## 修复分支 `agent/T007-extract-job-fix`（C-F01、C-F02，2026-12-14）

按 BLOCKED 的标准处理办法（向人提议的 D4，还在等人回复）：修复分支从 `2aeaa25a` 开出，单独审核修复的差异，轮数上限照旧。收口复核的两条都只涉及用例，产品代码不改。

**修复 `34ea4e27`**（只改 `tests/security/test_extract_job.py` 与 ADR-058 的验收，另重新生成 `MANIFEST.json`）：
- C-F01：`attrs.folded` 是 1、字符串、`false` 的三个反例照收口复核的建议，同时把那一段记进清洗记录的 `folded`，只剩值不对；新加对照用例：同一段以 `true` 折叠、记进 `folded` 的回答照样收下，版本里这一段是折叠的段落、记在 `folded` 里。关注推广折叠的正例另断言存下的 `attrs.folded` 是 `true`（布尔值，不是 1）。
- C-F02：持锁的事务给资源写下时刻以后，在放开资源以前再取一个严格更晚的数据库时刻（`clock_timestamp()`），断言建版本与失败到底两种写回以后，资源的 `updated_at` 不早于它。写回不写时刻时，留下的是持锁事务写的更早的时刻，断言不通过。

证明（`reports/runtime/t007s5-fix/`；`tests.patch` SHA-256 `a2df7b66c9c8f94fa0c732ea0a6a5f82326f3f54dc693af37c7c097443f1396b`，`code.patch`（ADR）SHA-256 `7c9e7263e1835915929a4398a7cb43abf26cccbd9c4a7dc6bf1b988dee2592b8`，`mutants.py` SHA-256 `b634024114b2b7ee8c81a1a499e51c8373dd9af2c0c442e4ff82bec546d0fcf3`，`run.sh` SHA-256 `cfcba6c3ffaab64aede472b595497d901ef51bf339c85112efa7ad102e453436`；输出 `run.out` SHA-256 `ec62890c3ae5ffb5b252a87657f1f55921248cc6f41ecb2f363f198df9103ac7`；提交里用例与 ADR 的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 修复以前的缺口不重跑：`2aeaa25a` 的代码与用例同 `01b0d7bf`（`run.sh` 核对两者在 `backend`、`tests` 下没有差异），那里“折叠可以是任何值”与两个“不写时刻”的变异体存活，日志见上面“收口复核”一节。
2. 加上新用例，6 个变异体都被 `tests/security/test_extract_job.py` 一个文件杀掉（`mutants.log`，SHA-256 `7b919ff764c940f5ecffe1c43e51931d4227b0e6b7d20db30c8990532a9bdd53`）：收口复核的 3 个（折叠可以是任何值；建版本、失败到底不写时刻），第 3 轮同一规则的 3 个（任何块都能折叠；建版本、失败到底用事务开始的时刻）。
3. `tests/security/test_extract_job.py` 111 个通过（多了对照用例）；ruff、格式、mypy 通过；manifest、`gen_docs.py --check` 通过。只改了一个用例文件与 ADR，没有跑别的测试集。

### 修复分支第 1 轮：1 中 1 低，都已修复

审核 `2aeaa25a..b9b0aaa0`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T034820Z-r1.9Nz82H` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s5fix-r1.json`（`review.json` 的副本，SHA-256 `af2dae8ad3b896940c3ddbb28e603171f5937e5572bc83b9690c8a23c2290d3f`）：要修改，0 高 1 中 1 低。结论里写明 C-F02 的两条写回路径都能识别不写时刻与用事务开始的时刻。都核实成立：

- **F01（中）换掉旧反例以后，没记在清单里的非法值没人守了。** 核实：三个反例都改成记在 `folded` 里以后，把检查改成只看值是 `true` 的块（`block["attrs"].get("folded") is True`），新反例仍因清单对不上而被拒，对照与正例也通过，但“非法值、没记在清单里”的回答会被收下，正是第 3 轮 R3-F05 的原始场景。修复：两种反例都留：第 3 轮的三个（没记在清单里）与收口复核的三个（记在清单里、只有值不对）。
- **F02（低）记录漏写了修复提交里重新生成的 `MANIFEST.json`。** 修复：上一节的说法改成“另重新生成 `MANIFEST.json`”“提交里用例与 ADR 的改动与两个补丁逐字节相同”。

**修复 `1ac0e5d4`**。证明（`reports/runtime/t007s5-fix/r1/`；`tests.patch` SHA-256 `7aceb63576791e67a38d7b12f82727c07987d4079a26b093d9ea0212cbd34e6f`，`code.patch`（ADR）SHA-256 `378ff9a6d51919ffb46120adef8e05750a9fcea0c46a9c68c636fda0f907c758`，`mutants.py` SHA-256 `a14f2a5a83778270276c8cb256f5b5b29911508b10c419d59b1106d1289d5a2f`，`run-r1.sh` SHA-256 `fa8335895b52af228b029b3f42d803186c561f3ae94789ad3297044f4c2429a0`；输出 `run-r1.out` SHA-256 `8bd2f30ed1076881f9bd13d2a9aadbb8f4af6b565d831854d9c7d993bc9b872a`；提交里用例与 ADR 的改动与两个补丁逐字节相同，`MANIFEST.json` 是重新生成的）：
1. 在 `b9b0aaa0` 的用例上，“只看值是 `true` 的块”的变异体存活（`gap-before.log`，SHA-256 `d152332422ba004499fb29a95a886077131c3237d646797277827034eeed956a`）。
2. 加上本轮的用例，它与修复时的 6 个共 7 个都被 `tests/security/test_extract_job.py` 杀掉（`mutants.log`，SHA-256 `be7b4e1d3397d46d92ac4c737d7dd9b02d80ac371f94f6dec72fea96428edc07`）。
3. `tests/security/test_extract_job.py` 114 个通过；ruff、格式、mypy 通过；manifest 通过。

### 修复分支第 2 轮：通过（0 高 0 中 1 低）

审核 `2aeaa25a..9af7dae1`（xhigh，gpt-6.3-astra：审核目录 `codex-review-20261215T041522Z-r2.PzqLum` 里 `codex.log` 的 `model:` 行）。`reports/runtime/t007-review/t007s5fix-r2.json`（`review.json` 的副本，SHA-256 `9984f51d0a369e42cce127d728316146826451951fb118611e7c4149c331fbd9`）：可以合并，0 高 0 中 1 低。结论里写明两组折叠反例拦得住互补的校验错误，两条写回路径都识别得出漏写时刻与用事务开始的时刻；111、114 个用例数、四份补丁的 SHA-256 与 `MANIFEST.json` 都与提交相符。

- **F01（低）成立：对照用例用字典相等核对折叠标记，`{"folded": 1} == {"folded": True}` 也成立。** 修复 `142ebe43`：另断言存下的值是布尔值（关注推广的正例已有同样的断言）。`tests/security/test_extract_job.py` 114 个通过，mypy 通过（`reports/runtime/t007s5-fix/r2-low.out`，SHA-256 `a7c5e87cbe51485bda30322788e9681d571e103cd73c478a389f6826c5011eaa`；改动 `r2-low.patch`，SHA-256 `354c7040208e44b6d87e96212a476bd3b9dea90dd3db3945cc0f6e963de1f6f2`，与提交逐字节相同）。

按 codex-review：这一轮没有高、中级问题，修复分支通过。两条跟进（不在本分支改，交给人）：
1. 清单一致性在 `2aeaa25a` 以前就有的覆盖缺口：把 `_reported` 里清单的比较改成只比长度、忽略空清单或只比集合，现有的折叠用例都看不出。建议补：合法的 `true` 折叠却漏记、等长但 ID 不对、ID 重复、多段逆序的反例。
2. 时刻用例只证明写回在锁住以后取时刻，分不出锁住以后调用的是 `clock_timestamp()` 还是 `statement_timestamp()`；两条写回的 SQL 都明写着 ADR-058 指定的 `statement_timestamp()`。

修复分支两轮依次 1、0 条中级。第 5 片连同本分支，按向人提议的 D4，等第 1 至 4 片落地以后一起开 PR。
