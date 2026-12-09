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
