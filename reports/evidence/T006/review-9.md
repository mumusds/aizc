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

## 移到 T007 第 3–14 片的落地分支（2026-12-20，审核以前）

原分支 `agent/T006-images` 叠在旧的第 8 片（`agent/T006-content`）与旧 T046 上，那两样都没有照原样合并：第 8 片经修复单元另行合进了 main（#123，`7cf70ce5`），T046 另在 `agent/T046-code-blocks-land` 上移植、审核。所以本片只把它自己的 4 个提交挑到落地分支 `agent/T007-s7-s14-land` 的 `3a365cd4`（#125，已含 main 的 `7cf70ce5`）上，新分支 `agent/T006-images-land`：

| 原提交 | 新提交 | 冲突与解决 |
|---|---|---|
| `95d3e4c` ADR-070 | `4ce2cd11` | `docs/26`：落地分支的全文，后面接 ADR-070 一节（三方合并会把旧链上的 ADR-068、069 一起带进来，弃用）；`docs/29`：第五十二批按批次号排在第六十七批以后；`MANIFEST.json` 重新生成 |
| `305efef` 代码 | `a7dbe30b` | `structuring.py` 的模块说明：落地的文字照旧，后面接本片的一句（结构任务结束时排图片任务）；代码没有冲突 |
| `8f0c446` 用例 | `437ed9ca` | 无 |
| `e008441` 记录 | `adb5ad03` | 无 |
| — | `07bbced5` | `MANIFEST.json`（挑过来的提交带的是旧链的） |

**与落地代码的关系**（逐条核对过，审核时再看）：
- 结构任务结束的钩子（`JobType.ended`）在落地的 `jobs.py` 里，worker 结束、租约到期由回收结束，两条路都调用它（`jobs.py` 第 570、678、727 行），所以两种结束都排图片任务。
- 落地的结构任务写回按“存入（`FOR SHARE`）、任务、调用记录、资源”的顺序加锁。图片任务的写回先锁资源的行，再由 `jobs._write_then` 锁它自己的任务行。取消存入按存入、它的任务（`ingestion_id`）、它建的资源加锁；图片任务排队时不带存入，不在其中，两边没有相反顺序的锁。存入取消以后，已经排上的图片任务是否还该抓图，交审核核对（ADR-070 第 2 条第 1 步只说资源不在了）。
- 生成文章（ADR-066 的 `markdown` 任务）不排结构任务，所以也不排图片任务，ADR-070 第 1 条照旧。图片任务写的版本作者是 `parser`（ADR-065：结构与图片都不写文字）。
- 本片不碰 `extract.py`、`code.py`，与 T046 的分支互不依赖；两边都往 `docs/26`、`docs/29` 末尾追加，合并时按批次与编号排。

**变异（新的判定）。** `reports/runtime/t006s9-land/mutants-t006s9land.py` 把本片原有的 43 个变异体从 `t006-mutants/mutants-t006s9.py`（SHA-256 `941add5f…fefc`）原样读进来，判定照 `t046-land/mutants-t046land.py`：同样的用例全部跑完（不再 `-x`），以断言失败才算杀死；超时是 ERROR，别的都是 INCONCLUSIVE。原来的脚本凡退出码非零都算杀死。移植没有改代码，没有另加变异体。

**检查。** `reports/runtime/t006s9-land/check.sh 07bbced5`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净（2026-12-20T08:17–08:38Z）：
- ruff、ruff format、mypy 通过；
- `tests/unit`、`tests/contract` 与内容有关的安全测试（`test_content_sandbox`、`test_extract_job`、`test_markdown_job`、`test_structure_job`、`test_generated_content_api`、`test_migration_0002`、`test_content_api`、`test_images_job`）共 2973 个通过（`-W error`）；
- 变异体 43 个全部以断言失败杀死，每个都跑完 33 个用例。

挑完以后先跑过一次快的检查（`port-quick/`）：ruff、mypy，`test_images_job`、`test_cli`、`test_structure_job` 共 141 个通过。

原始结果的 SHA-256（`reports/runtime/t006s9-land/hashes.txt`）：

```
2ee5114fc6a84b25c05c740ca0e00f400f8636aa7ae7d8d3f76ca803f138d52a  check-07bbced5/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-07bbced5/format.out
ddfb2e2726467aa37932b55b9f22cc5fc386db0470b69e202cf0d8f388942413  check-07bbced5/format.result
753fa7df9d5656816d9eedbd5bbf0f9c121474e831e0f8347353ccb06129a7b2  check-07bbced5/head.txt
cb82840212ef6d4e4ebd5bebc7ba85a025a6b9f2612538fef5af6d2a8814391f  check-07bbced5/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-07bbced5/mutants.out
05849200b839078dbaa0e2b8569ced225f53cb7ccdb980bfa1b6963c399bc223  check-07bbced5/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-07bbced5/mypy.out
616789c792e79e4530cfc478493541fdff7ab66e79c77f19bb2860cd665a5134  check-07bbced5/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-07bbced5/ruff.out
0c9ff317f55e19119628701d0512aacc1fed11deed36c34f6b4fc67be834b954  check-07bbced5/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-07bbced5/status-after.txt
6b114d3899f4c8cb869dfc5506b2fddf8db3e9d0cc380bc5a873b159e67ea2b2  check-07bbced5/tests.out
d8e8fa2a17efca89187f77286df31b7f4a6b5ab3a5fca44f55fe4cfdeca647e1  check-07bbced5/tests.result
c5a3ca1465a27efe4368bbfa9d9c5cdf5dbb8b1423cf22c887a1cdc663d862b3  check.sh
1ca0130cc1812fe7a4c74bf9cb090c6f2d280a751a86df45b1f8eb5f58cd47fe  mutants-t006s9land.py
83711aa3a2f3ed24223ec97448ff50e58acd6cf951dbcdf92a1f92bd89848a6d  port-quick/exits.txt
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  port-quick/mypy.out
7ab5a309d1a2f9c388231b7cf16c9dc877fc04f05a9e083c9af7fdd26ccd3f5a  port-quick/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  port-quick/ruff.out
f0faa4696e7285595aa4d4dab2e587ecb9f9fbb9071b1566f6a37b6b7f319ea5  port-quick/ruff.result
847efc0f506ee032e375d7667196135c0751227c0af784e114a1044e1c93b307  port-quick/tests.out
1886208431f859049b3c81dfcff9a598696334fdc6ee2d023cef3a27cf2d41e8  port-quick/tests.result
```
