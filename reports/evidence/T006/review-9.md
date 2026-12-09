# T006 第 9 片审核记录：正文里的图片归档（`images` 任务，ADR-070）

本片叠在第 8 片 `agent/T006-content` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-070 第 1–6 条；
- 它引用的 docs/06（对象先落盘、`version_artifacts`、版本激活）、docs/09 第 5 节（单图与每资源的上限）、docs/10 第 3、7 节与 docs/17（不直接外连原图、抓取规则），ADR-047、ADR-048、ADR-049、ADR-050 第 2 条、ADR-051、ADR-056 第 9 条、ADR-062。

本片的改动：
- 合同（提交 `95d3e4c`）：ADR-070；docs/29 第五十二批；`MANIFEST.json`。
- 实现（提交 `305efef`，变异测试以后 `8f0c446`）：
  - `backend/app/imaging.py`（新）：图片任务（排队、读、逐张抓取、认图片、写回新版本）。
  - `backend/app/structuring.py`：结构任务结束（`ended`）时排图片任务。
  - `backend/app/cli.py`：`techvault worker` 处理图片任务；`tests/unit/test_cli.py` 随之改。
  - `tests/security/test_images_job.py`（新）：33 个用例（其中 16 个是按字节认图片的单元用例）。
- 手写约 130 行代码（不算文档字符串与 SQL）与 420 行测试，超过每个 PR 400 行的建议：测试要逐条覆盖 ADR-070 的规则（变异测试的 43 个变异体），没有再拆。

审核之前的检查，都通过：
- `tests/security/test_images_job.py` 33 个（`-W error`）；
- 与内容有关的安全测试（`test_images_job`、`test_structure_job`、`test_extract_job`、`test_markdown_job`、`test_content_api`）124 个（`305efef` 上，`-W error`）；
- `tests/unit` 与 `tests/contract` 1299 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–8 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-t006s9.py`（SHA-256 `941add5f0c87057f5e6272dfbe47532c87b78c01f248cd0f8d20e763078dfefc`）有 43 个变异体，每个去掉或削弱一条规则：
- 排队：不排；只在结构任务成功时排；去重键不含步骤；
- 认图片：五种格式的开头字节各自缩短、放宽或去掉一种（PNG、JPEG、两种 GIF、WebP 的 RIFF 与 WEBP、AVIF 的 ftyp 与两种品牌）；
- 找图片：不看状态；不看有没有原址；同一地址按出现次数抓；不限张数；先限张数再去重；
- 抓取：不限总时间；每张都给满 30 秒；两张之间、全部抓完以后不看租约；不计数；不累计总额；总额差一个字节；任何正文都收；不许访问的地址、没有可用回复时抛错；
- 写回：读的时候、写回的时候没有当前版本时出错；隔离的内容抛错；块仍是 `missing`；没有 `artifact_id`；块的哈希不重算；没有块改了也写；`source_hash`、`pipeline_version`、清洗报告、原件不对；同一个键不复用；不登记原件；只登记这一次存的图片；不设为当前版本；`revision` 不加一。

下面几处改动测试看不出差别，不在脚本里：
- 写回时不锁资源的行：测试里没有同时写这份资源的别的事务（与结构任务的写回同一种锁）；
- 不深拷贝读到的文档、同一地址的图片存两次（第二次是同一条原件记录）、写回以前不整份核对（只改图片的两个属性，文档本来合格）、登记图片时不看块的类型（只有图片块有 `artifact_id`）：结果都一样。

在分离的检出里，每个变异体各跑一次 `tests/security/test_images_job.py`（`-x -W error`）。

- `305efef`：日志 `t006s9-mutants-305efef.log`（SHA-256 `dd6214ff5b637ea82928d44a2d4ebfc95d38ef2aa495d1c417ddc0e224d99509`）。未变异 33 个通过；43 个里 42 个被杀，“不限总时间”活了下来。原因：时间用完以后，下一张的时限是负数，抓取器不发请求就失败，测试只看了请求，没看计数，而这一张已经计数了。
- `8f0c446` 在那个用例里加了计数的断言。日志 `t006s9-mutants-8f0c446.log`（SHA-256 `1a9ea92d2094c96ca37b9201bc84c5843786ec224c057a6304ca5863c3ab0716`）：未变异 33 个通过；43 个变异体全部被杀。这两轮期间机器上没有跑别的测试。

## 门禁

`8f0c446` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 06:45–07:20 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1299） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2190） |

结果在 `reports/runtime/20261209T144504-gates/gates.json`（SHA-256 `5c1962326a558e7f55d7d1c818d7bd5b9d7da1820329f3284954084cf2c4d5fa`），副本在 `reports/runtime/t006s9-gates-8f0c446/`（不入库）。
