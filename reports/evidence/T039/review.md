# T039 审核记录：网址的标题与简介、资源列表、网址页（ADR-081）

两条分支叠在 T023 第 3 片 `agent/T023-e2e` 上：
- `agent/T039-contract`：ADR-081（`f553fab`，合同：`page_description` 列、`Resource.description`、7 个文案键），第 1 片（`7b1c093`）。合同 PR 由人合并。
- `agent/T039-metadata`（叠在上一条上）：ADR-081 的三次修订与第 2 到第 5 片。

审核合同：ADR-081 全文（第 1 条元数据任务，第 2 条列与 `description`，第 4 条 `listResources`，第 5 条网址页与 `/网址` 的回车，“验收”一节），它引用的 ADR-047、ADR-049、ADR-050（取页、出口、计数）、ADR-058（清洗的入口）、D09（视频不下载）；`contracts/openapi.yaml` 的 `listResources`、`Resource`、`SearchRequest`；设计 `w14-links`；旅程 J18。

## 各片

| 片 | 提交 | 内容 | 手写行数（不含 MANIFEST） |
| --- | --- | --- | --- |
| 1 | `7b1c093` | `getResource` 返回 `description`（`resources.page_description`） | 14 |
| 2a | `f6a27aa` | 清洗读页面自己的简介（`meta description`，没有就是 `og:description`），短页面存成链接时也写进 `page_description` | 123 |
| 2b | `b39ea2b` | 元数据任务：网站存入后按抓取任务的办法取页（计数、出口、上限），经清洗的入口读，写标题、简介、语言，`ready`；读不出也 `ready` | 615 |
| 2c | `79b23fa` | 迁移 0003：补列与 CHECK，给已有的、还是 `partial` 的网站排任务 | 247 |
| 2 | `f4381f2` | 测试补充（最早的存入项的链接、资源已不是网站时失败不动它、迁移跳过的情形） | 59 |
| 3 | `eb80730`、`b051ae8`、`de917d4` | `listResources`：七种过滤、四种排序、按 id 定序、游标翻页；`getResource` 与它读同样的列 | 562 |
| 4 | `92d7cbd`、`4a3e53e` | 网址页 `/links`；`/网址` 加回车去网址页 | 889 |
| 5 | `eb060e5` | 端到端 J18（三个引擎） | 145 |

第 2、3、4 片都超过 400 行（第 4 片里测试 430 行、样式 92 行）。开 PR 时按片分开；第 4 片的页面、样式与测试拆开就各自不完整，不再拆。

## ADR-081 的修订（都在 `agent/T039-metadata`，ADR-081 还没进 main）

- `10711c7`：元数据任务取存入时写的链接（存入项都没了才用原始链接），每次尝试照抓取任务计一次，经清洗自己的入口从内存里的记录读页；取页永久失败时任务失败、资源照样 `ready`。
- `e66b669`：`listResources` 用不了的游标是 422 `invalid_request`（`fields: cursor`），与 `searchKnowledge` 一样。原文写的 `validation_error` 不在错误码表里，按事实来源的顺序以合同为准。R039 在 `listResources` 上线以后算已提供，`getResource` 改为部分提供（R004 的 GitHub 数字是 T004 的）。
- `08ffaf3`：原文“打字时首页的实时搜索照旧（`scope=urls`）”与原型、与现有代码都不符：命令栏里有命令时本来就不做实时搜索（原型 `core.js` 的 `!found.command`）。改为：首页不再在原处按 `scope=urls` 搜，回车去网址页找。

`scripts/check_contract_adr.py --base main` 通过；对 `agent/T039-contract` 查会报“ADR 只追加”，因为修订改的是还没进 main 的 ADR-081。开 PR 时先把基改成 main 再推送。

## 审核之前的检查

- 页面测试（第 4 片以后）：`npm test`（`frontend/apps/web`，`NODE_OPTIONS=--max-old-space-size=4096`）862 个通过（`reports/runtime/t039-e2e/web-test-s4.log`，SHA-256 `19b8da0ca2de47854682e0afddf2584871b6afa3f0218ab1f004783e58405a23`）；`npm run check` 退出码 0。
- 端到端：`links.spec.ts` 三个引擎各 1 个通过，第一次跑就通过（`reports/runtime/t039-e2e/e2e-links-1.log`，SHA-256 `ef0b66e596e45b9cccd3d21fbc288bf36606007867383243bdfe3b4bc68c36b1`）；在 `eb060e5` 上整套端到端 211 个通过（`e2e-full-eb060e5.log`，SHA-256 `991e9d47b526a0eb79c1c9f96d5da68f69a529a84e77f9a304f3a6d1b948e9d6`）。

## 审核之前的变异测试

脚本与日志在 `reports/runtime/t039-mutants/`（不入库）。每个变异体去掉或削弱一条规则，只跑它的测试；都在分离的检出里、工作区干净、机器上没有跑别的测试。

| 片 | 提交 | 变异体 | 结果 | 日志 SHA-256 |
| --- | --- | --- | --- | --- |
| 2 | `f4381f2` | 51 | 全部被杀 | `759cbd94c689ebb4851de245e7cd650901f329568067eb247ebd7103400a0bb0` |
| 3 | `de917d4` | 36 | 全部被杀 | `87f942803a3a1f75967bcac2d00fbe2fad00ea89cda65f3db4bb534cac9a26c8` |
| 4 | `08ffaf3` | 44 | 全部被杀 | `8f4b8e2545891f132619917532f9117ddff628cb987289a40ed419d73bad41a6` |
| 5 | `eb060e5` | 9（端到端，Chromium，每个重新构建应用） | 全部被杀 | `9207032fccae14ebcb82a420736a247e71de06680027518abd97ea893f7df857` |

脚本：`mutants-t039s2.py`（`d7beb81df98711d98c6e6babebee58c3d972adb44eb6ff48f9420948241816f3`）、`mutants-t039s3.py`（`3ab7897551bb5a5fe15561b5f08ce7211aa5fe7890498a989aa94998593ba227`）、`mutants-t039s4.py`（`79069b130fe23234992d080a110c1b8a82866f736fca1c98bf2ec8cbf565fe43`）、`mutants-t039s5.py`（`66616344c0113cde2c65c855982865ae64adef6f8d1dc851a0d6c8958cc112d2`）。

变异测试找到的缺口（都在受审提交以前补上）：
- 第 3 片第一次（`eb80730`，37 个，日志 `0bcee851910847de005129f567307fb851219f47882c5d3a5b4f4c2cf1bc9dfd`）6 个存活：
  - 标签、分类过滤不看是哪个标签、分类；“有原始链接”过滤不看链接；资源的标签不看是哪个资源的：测试只用了一个资源、一个标签。`b051ae8` 加了别的资源上的标签与分类、一个不能给出主机的链接、逐条比对的模型标签。
  - 游标长度：除了 `zip(…, strict=True)` 还另查了一遍长度，两处互相掩护。`b051ae8` 去掉多余的那处。
  - 不带 `r.workspace_id = :ws`：等价变异体。事务限定在调用者的工作区，行级安全只给这个工作区的行；条件照 `getResource` 保留，不再跑（脚本开头写明）。
  - 还有两个变异体（下一页从头开始、下一页含上一页的最后一条）让翻页测试的循环永远不结束，各卡到 15 分钟超时，超时只结束了 `uv`，pytest 进程留在机器上继续占 CPU。`de917d4` 给循环加上限（页数比条数还多就算失败）；脚本改为在自己的进程组里跑、超时结束整组。
- 第 4 片第一次（`92d7cbd`，43 个）：“不限页数”的替换串在列与找两处都出现，没套上；手机上筛选按钮的高度规则没有测试管。`4a3e53e` 加了“找也最多 20 页”的测试与触屏高度的测试，脚本把两处分开。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。T039 的审核排在 T006、T007、T046、T008、T027、T023 之后。

## 门禁

在第 5 片的头 `eb060e5` 上跑 `scripts/run_gates.py --established`（分离的检出，工作区干净，机器上没有跑别的测试与检查），2026-12-09 21:01–21:38 PST：

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（`npm run check` 退出码 0；页面测试 866 + 3 个通过） |
| G2 | PASS（1361） |
| G3 | PASS（387） |
| G4 | PASS（211） |
| G6 | PASS（2305） |

结果 `reports/runtime/20261210T050126-gates/gates.json`（SHA-256 `d950cd086dd10606680c6516f6985d5be8ce772e52e6693f578f5313c19d3f8a`）；副本与各门禁的日志在 `reports/runtime/t039-gates-eb060e5/`（不入库）。

和 T023 第 3 片的门禁比：G1 多 15 个页面测试（851 → 866，`links.test.tsx` 13 个、`home.test.tsx` 1 个、`touch.test.ts` 1 个）；G2 多 10（1351 → 1361，清洗读简介的单元测试）；G3 多 1；G4 多 3（`links.spec.ts` 三个引擎各一个）；G6 多 81（2224 → 2305，元数据任务、迁移 0003、`listResources`）。

本片之前在开发时单独跑 `tests/integration` 有一次 `test_worker.py` 的两个用例超时（一个失败、一个出错），`test_worker.py` 单独再跑 58 个都通过；门禁里的这次 G3 也通过。这两个用例与 T039 无关，看着是机器忙时的计时问题，记下备查。
