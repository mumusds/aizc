# T007 第 9 片审核记录：结构任务（ADR-062）

本片叠在 T007 第 8 片 `agent/T007-structure` 上（审核范围是相对它的三点差异），审核合同是 ADR-062 第 1–4 条，以及它引用的 docs/09 第 1、3 节、docs/10 第 4 节、docs/12 第 4、6、7 节、docs/05、docs/06、docs/16 第 3 节、ADR-031、ADR-044 第 3 条、ADR-058、ADR-060、ADR-061。

本片的改动：
- 合同（提交 `58a0956`）：ADR-062；docs/29 第四十四批；`MANIFEST.json`。
- 实现（提交 `b10915a`，变异测试以后 `8a53cdb`）：
  - `backend/app/structuring.py`（新）：结构任务。排队（抽取的写回里）、给模型看的块、请求、读回复、应用、写回新版本；回复的计数与标记、回收进程的判定与警告照意图任务。
  - `backend/app/extracting.py`：写出版本时在同一事务里排结构任务（存入的人记在载荷里）。
  - `backend/app/cli.py`、`tests/e2e/backend.py`：worker 处理结构任务。
  - `backend/app/prompts/structure.md`、`backend/app/contracts/structure_ops.schema.json`：指向仓库里的提示词与 schema 的链接（同意图任务）。
  - `tests/security/test_structure_job.py`（新）：17 个测试、20 个用例；`tests/unit/test_cli.py`：worker 启动时列出的处理类型。
  - 手写新增约 350 行代码（其中模块的说明约 60 行）与 475 行测试，超过 400 行的建议值：任务的排队、请求、应用与写回是一个整体，拆开以后前一半没有可验收的结果（不写版本的结构任务）；测试占一半以上。

审核之前：`test_structure_job.py` 20 个；跑全部阶段的测试文件（`test_extract_job.py`、`test_fetch_job.py`、`test_ingestions_api.py`、`test_cancel_retry_api.py`、`test_refresh_api.py`）与 `tests/unit/test_cli.py` 338 个；`tests/unit` 与 `tests/contract` 1194 个，都通过（`-W error`）；ruff、mypy 通过；规格校验 docs、reference、design、manifest、db 五档 PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–8 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s9.py`（SHA-256 `88f808be48cadf1f3f87b4fb6fe2017a3b43bf9cbb9f906cad2fe517f98ff253`）：42 个变异体，每个去掉或削弱一条规则：
- 排队：不排、载荷里是别人、去重键没有提示词版本；
- 读版本：不再是当前版本也问；
- 给模型看的：不限块数、不截断、没有父块、只看块本身的类型、没有层级、没有“已折叠”、顶层块倒序、子块倒序、请求里的版本号不对、写的空间小了、不要求 JSON；
- 读回复：任何版本的回复都收、不再问、不合格的不标记、问三次；
- 应用：读到的是别的版本也应用、不比读到的内容、没给模型看过的块也能点名、保真不过时再问、保真不过时把回复记为不合格、正文没变也写版本；
- 写回：不再是当前版本也写、不标记合格、来源哈希取结果的、管线版本不对、解析器版本不对、没有原件、原件不登记、不复用同一个键的版本、`revision` 不加一；
- 报告：不记拒绝、记下理由、不记调用；
- 回收进程等第三次、数别的用途、不警告；没有模型时任务失败、模型没有回复时任务失败。

在分离的检出里各跑一次 `tests/security/test_structure_job.py`（`-x -W error`）。

- `b10915a`：日志 `t007s9-mutants-b10915a.log`（SHA-256 `70db00826ae7682dbd1a4a455a32f6904bdb945feff5730b44586a64c9987039`）。未变异 19 个通过；41 个被杀，“没有‘已折叠’”活下来：没有测试给模型看清洗折叠了的块。补了测试。
- `8a53cdb`：日志 `t007s9-mutants-8a53cdb.log`（SHA-256 `3f004d270fa2e0b064528e9ed668289e68cceb7049e4c4ee8cee04d6871c4acc`）。未变异 20 个通过；42 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

第 8、9 片一起：`8a53cdb` 上 `scripts/run_gates.py --established`（分离的检出，工作区干净，2026-12-09 01:01–01:35 PST）：G0、G1（776 + 3）、G2（1194）、G3（385）、G4（190）、G6（2101）全部 PASS。结果 `reports/runtime/20261209T090132-gates/gates.json`（SHA-256 `238aebdd4e0ee28a92182537f7d0aaa2a3f94458877fa11759c5edbdcaa5287d`），副本在 `reports/runtime/t007s9-gates-8a53cdb/`（不入库）。
