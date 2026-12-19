# T007 第 14 片审核记录：迁移 0002（ADR-067）

本片叠在 T007 第 13 片 `agent/T007-markdown-job` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-067 第 1–4 条；
- 它引用的 ADR-065、ADR-066，docs/06 第 7 节，docs/21。

本片的改动：
- 合同（提交 `dffbeb4`）：ADR-067；docs/29 第四十九批；`MANIFEST.json`。ADR-067 第 2 条改了 ADR-066 第 5 条：M1 存下的生成文章由迁移补排，不在 worker 启动时。
- 实现（提交 `ab88039`，改测试以后 `a79d52e`）：
  - `backend/app/migrations/versions/v0002_generated_versions.py`（新）：迁移 0002。
    - 把 `content_versions.author_kind` 的约束建回 ADR-065 的样子；
    - 逐个工作区给 M1 存下、还没有版本的生成文章排 `markdown` 任务，最后清空 `app.workspace_id`；
    - 不可回退。
  - `tests/security/test_migration_0002.py`（新）：6 个用例。`tests/integration/test_runtime_role.py`：版本到 `0002`。
  - `a79d52e` 把照 `techvault migrate` 升级以后的约束改为与 ADR-065 的字面比较。原先比的是测试库自己的约束，而测试库本身就是被测的迁移建的：迁移多收一个值时测不出来。ADR-067 的验收一句随之改了措辞（同一提交）。
- 手写约 70 行代码与 190 行测试。

审核之前的检查，都通过：
- `tests/security/test_migration_0002.py` 与 `tests/security/test_markdown_job.py` 一起 29 个（6 个加 23 个；`-W error`，两种顺序各一次。第 1 轮 R1-F06 指出这里原先写成“上面两个测试文件与 test_markdown_job.py”，与 29 对不上，已改）；
- `tests/integration/test_runtime_role.py` 8 个（单独一个进程）；
- `tests/unit` 与 `tests/contract` 1230 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

写测试时的两处发现：
- 测试库是整个会话共用的，里面已经有 `ai` 的版本。把约束改回 M1 的样子时要加 `NOT VALID`（只管以后写的行），否则改不回去。真正按 M1 建好的库里不会有 `ai` 的版本，迁移照常校验全部行。
- 测试里 worker 默认只处理本测试自己的工作区（`test_fetch_job.alone`）。两个工作区的用例把第二个工作区也加进去。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–13 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s14.py`（SHA-256 `a10dad3c94a939c44680a7f304be457dfbd493192119ef31341f1e28393ce120`）有 19 个变异体，每个去掉或削弱一条规则：
- 约束：没有 `ai`；多收一个 `model`；升级时不改约束；
- 补排的条件：升级时不排；任何处理状态、已有版本、不是生成的、不是文章、存入里没有 Markdown 也排；回收站里的不排；
- 任务：同一个键再排（不 `ON CONFLICT DO NOTHING`）；去重键的版本号不对；去重键不含 Markdown 的哈希；任务类型不对；载荷里没有存入；
- 工作区：不逐个设置；最后不清空；只排第一个工作区；报的个数只算最后一个工作区。

两个变异体是等价的，没有放进脚本：
- `set_config` 的第三个参数改成会话级：最后照样清空。
- 查询里去掉 `r.workspace_id = %s`：行级安全已经只给当前工作区的行。

在分离的检出里，每个变异体各跑一次 `tests/security/test_migration_0002.py`（`-x -W error`）。

- `a79d52e`：日志 `t007s14-mutants-a79d52e.log`（SHA-256 `46438114ce5cf97d3ebaeb55a28b8f5c97be4386bc006a6564650b49b50f0692`）。未变异 6 个通过；19 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`a79d52e` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 04:29–05:03 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1230） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2148） |

结果在 `reports/runtime/20261209T122919-gates/gates.json`（SHA-256 `6a7fd7c7ce7defa6092955746bf71f4800e93e54a5af49ea4587961006d276b1`），副本在 `reports/runtime/t007s14-gates-a79d52e/`（不入库）。

## 合入第 13 片，变异体照所有者的规则重判（2026-12-18）

**合并。** `e96fcaa8` 合入第 13 片的 `28a2d9fa`（第 13 片合入了审核结束的第 12 片 `c593eda0`，带第 11 片第 1 轮修复以后的 `af5d6d2f`）。只有 `MANIFEST.json` 冲突：取第 13 片的版本，再 `verify.py --write-manifest` 重新生成。本片自己的文件没有冲突。之前推送过的旧合并（2026-12-10 起，把第 5 片的 DNS 替身修复往上传）照留。第 11 片还在审核，它的最终版合入以后另做回归。

**合并以后的检查（`t007s14-r1/merge-check-e96fcaa8/`，在 `e96fcaa8` 的分离检出里，每步一个有内存上限的作用域）：**
- 本片的迁移用例、运行时角色的用例与库的验收文件（`tests/security/test_migration_0002.py`、`tests/integration/test_runtime_role.py`、`validation/test_database_live.py`，`-W error`）46 个通过；
- `mypy`（不带路径）、`ruff check`、`ruff format --check` 通过；
- manifest、db（32 个）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净。

**变异体重判。** 所有者 2026-12-18 规定：选中的用例全部跑完、至少一个以断言失败，才算杀死；崩溃、别的异常、超时都记为无效。本片原来的 19 个变异体（`mutants-t007s14.py`，未改）只用 `-x` 看了退出码，所以用新的判定脚本 `t007s14-r1/mutants-judged.py` 重跑：整份 `tests/security/test_migration_0002.py`（`-W error -rf`），每次在 4 GiB 内存上限的作用域里，在分离的检出中跑。

- **在 `e96fcaa8` 上（`merge-check-e96fcaa8/mutants.log`）：17 个以断言杀死，2 个无效。** “存入里没有 Markdown 也排”让第 2 步撞上去重键的非空约束（`NotNullViolation`），“同一个键再排”撞上唯一约束（`UniqueViolation`）：迁移被约束拒绝，异常穿过了用例，不是断言失败。
- **只改用例（`be5891a0`）：** 第 2 步的辅助函数 `queued()` 只接住 `psycopg.errors.IntegrityError`，把它的类型名作为值返回，由原来的断言比较（应是排了几个任务）；别的错误照样抛出，不成为断言（同第 12 片 R1-F01 的做法）。`ruff`、`mypy`（不带路径）通过。
- **在 `be5891a0` 上（`judged-be5891a0.log`）：19 个都以断言杀死，** 每次 6 个用例都跑完（那两个分别是 `'NotNullViolation' == 0`、`'UniqueViolation' == 0` 不成立）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
19bcb0a6f2250e462168bedf838f4f122382a159c3d04c4be8aa7d0edca7435e  t007s14-r1/mutants-judged.py
a10dad3c94a939c44680a7f304be457dfbd493192119ef31341f1e28393ce120  t007-mutants/mutants-t007s14.py
e68c533811423096f1c7ec9879c1031086a984f22a6fec106e02f581386e634b  t007s14-r1/merge-check.sh
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r3/capped.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s14-r1/merge-check-e96fcaa8/contract-adr.out
fd01fabb05879ed27bbbdffdeb49178b92cfb42fd301063c0e3d033ce5083431  t007s14-r1/merge-check-e96fcaa8/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s14-r1/merge-check-e96fcaa8/gen-docs.out
d699ecc61bdc054ee2a13ace17e4a59167b996ffac7405fa71356398a0ec7ff1  t007s14-r1/merge-check-e96fcaa8/migration-and-db-tests.out
e0882189711bb25ec70ba990a19f0fd4a9bc195cd7cd2484ec95ec37251d583c  t007s14-r1/merge-check-e96fcaa8/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s14-r1/merge-check-e96fcaa8/ruff.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s14-r1/merge-check-e96fcaa8/verify-db.out
58d82e14a71a7cda70bef6a1647e8304ea1b6c182cc8318b15948e477475f629  t007s14-r1/merge-check-e96fcaa8/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s14-r1/merge-check-e96fcaa8/verify-manifest.out
0f0e1e977cff4f5da18ca5b9d928e8a65bb5d46c290008072cd1ed7fa488237d  t007s14-r1/merge-check-e96fcaa8/exits.txt
a9a19bcda0eae1ee440882ce15929bee785cfbd0536df65e611869387ab38d8f  t007s14-r1/merge-check-e96fcaa8/head.txt
e46cd380dc5d4bde51801ce31945f093e96d0c702f6ea7ad66608359d6b1cf5a  t007s14-r1/merge-check-e96fcaa8/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r1/merge-check-e96fcaa8/status-after.txt
6d488fb5cd6d028ddf16271cf98f4e682da4e092cbf9939a6c352b4dbe03f2e1  t007s14-r1/judged-be5891a0.log
```


## 审核第 1 轮：1 高 4 中 1 低；都成立，已修（2026-12-19）

审核范围 `28a2d9fa..bcc9aba6`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s14-r1/r1-review.json`，启动脚本 `t007s14-r1/t007s14-r1.sh`）。

**R1-F01｜滚动升级期间，旧 worker 在补排之后建的生成文章永远没有任务（高）。**
- **核实：成立。** docs/21 第 8 节的顺序是先 `migrate`、再重启 api 与 worker，旧代码跑到重启完成为止。生成文章是 worker 的存入任务建的，M1 的代码不排 `markdown` 任务；补排只扫一次。迁移提交以后、旧 worker 退出以前它建的文章，就一直是 `partial`。
- **修复（`264bfe29`，合同）：** ADR-067 加第 5 条，docs/21 第 8 节照此改写：升级时先停掉所有旧 worker、等它们退出，再执行 `migrate`，再启动新的 worker、重启 api。api 不必先停：它只收下存入、排存入任务，这些任务由新的 worker 运行，建文章时照 ADR-066 排任务。代价写明 worker 停的那一会儿存入排着队，以及不照这个顺序升级时要再执行一次补排。
- **没有改成 worker 启动时补排：** 那样每次启动都要逐个工作区扫一遍（ADR-067 第 2 条），而只有这一次升级需要。
- **用例（`41d2d901`）：** 迁移时还排着队的存入（worker 停着时 api 收下的），迁移没有它的文章可排，新的 worker 建文章、排任务，文章 `ready`。

**R1-F02｜每个工作区只有一篇该排的文章，测不出工作区里只排一篇（中）。**
- **核实：成立。**
- **用例：** 主用例的第一个工作区有两篇 Markdown 不同的文章，逐篇核对载荷与去重键，运行以后都 `ready`。

**R1-F03｜“已有任务不动”的用例丢掉了 `queued()` 的返回值，也只看了排着的任务（中）。**
- **核实：成立。**
- **用例：** 已有的任务分三种：排着的、等重试的（尝试过一次、错误码、一小时以后再跑）、正在跑的（租约在）。每种核对迁移前后任务的各列（id、状态、尝试次数、错误码、租约、下次运行时间、载荷、去重键）都不变；报的个数等于所有工作区新增的任务数（会话共用的库里别的工作区可能还有该排的文章，所以比差值；这个工作区一个也没有）。

**R1-F04｜没有第二步失败时整个迁移回滚的用例（中）。**
- **核实：成立。**
- **用例：** `test_techvault_migrate_refused_in_a_later_workspace_changes_nothing`。把测试库退回 `0001` 与 M1 的约束，用一个只在这个用例里存在的触发器让数据库拒绝后一个工作区的任务。照 `techvault migrate` 升级：
  - 失败（`RaiseException`）以后另开连接看：约束仍是 M1 的，版本仍是 `0001`，前一个工作区没有任务；
  - 去掉触发器再升级：版本到 `0002`，前一个工作区的文章排上任务；
  - 之后不论成败，触发器删掉，测试库复原。

**R1-F05｜没有 Markdown 存在、但不是字符串的反例（中）。**
- **核实：成立。**
- **用例：** 主用例加 Markdown 是数字、是对象的两篇，都不排。

**R1-F06｜记录里三个测试文件合计的个数写错（低）。**
- **核实：成立。** 29 是 `test_migration_0002.py`（6 个）与 `test_markdown_job.py`（23 个）一起跑的个数，`test_runtime_role.py` 的 8 个另跑。
- **修复：** 本记录上文那一行就地改正，注明是本轮改的。

**两条后续建议：** `a79d52e5` 也改了 ADR-067 的验收与 `MANIFEST.json`，记录第 17 行已写明；合入 main 以后再看已知的 `test_checkpoints_and_agent_state` 失败（交付前的最终验证要做）。

**修复以后的检查（`t007s14-r2/fix-check-41d2d901/`，在 `41d2d901` 的分离检出里，每步一个有内存上限的作用域，2026-12-19 01:58–02:02 UTC；这期间机器上没有跑别的测试）：**
- 本片的迁移用例、运行时角色的用例与库的验收文件（`tests/security/test_migration_0002.py`、`tests/integration/test_runtime_role.py`、`validation/test_database_live.py`，`-W error`）50 个通过；
- `mypy`（不带路径，149 个源文件）、`ruff check`、`ruff format --check` 通过；
- manifest（288 个文件）、db（32 个）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净。

**本轮的变异体（`t007-mutants/mutants-t007s14-r1.py`）6 个，每个对应一条意见：**
- 每个工作区只排一篇（R1-F02）；
- 已有的任务重新排队、已有的任务加尝试次数（R1-F03）；
- 第 1 步单独提交、每个工作区单独提交（R1-F04）；
- 不是字符串的 Markdown 也排（R1-F05）。

判定脚本 `t007s14-r2/mutants-judged.py` 带本片原来的 19 个与这 6 个，照所有者的规则判（选中的用例全部跑完、至少一个以断言失败才算杀死），每次跑整份 `tests/security/test_migration_0002.py`（`-W error -rf`），4 GiB 内存上限。在 `41d2d901` 上（`fix-check-41d2d901/mutants.log`）：未变异 10 个通过；**25 个都以断言杀死**，每次 10 个用例都跑完；跑完检出干净。

本轮没有改产品代码；`tests/security/test_migration_0002.py` 加 133 行、删 17 行，ADR、`docs/21`、`docs/29` 与 `MANIFEST.json` 共加 24 行、删 16 行（`git diff --numstat bcc9aba6..41d2d901`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
1cd83b3b798f7e2c6a1ab5bf748f4d3f1ee0e5f07dc8a7a380fe0aa6d418b48a  t007s14-r1/r1-review.json
9d3766a31bfafab7cd72c6f970c1dc9a0bf31d22eaa45460a1ffd51cc030a66b  t007s14-r1/t007s14-r1.sh
18366706110a21e02e3893959b4ef3db83b3adae053ff2b7f362e685ec3de72a  t007-mutants/mutants-t007s14-r1.py
d13203c4e53d6fc3cb09de207a4dd23ba39ea63038428ad98c5853a64f81ec95  t007s14-r2/mutants-judged.py
0a70f37175f08a29edd2372e0bfcce8658dde7c5d0ad20f3538af099b20b7190  t007s14-r2/fix-check.sh
a39a93bf07aa571bb4030aca96ee277ed08ae0e9f5f385ed5c7e0bb4373898f6  t007s13-r2/run-fix-checks.sh
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r3/capped.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s14-r2/fix-check-41d2d901/contract-adr.out
fd01fabb05879ed27bbbdffdeb49178b92cfb42fd301063c0e3d033ce5083431  t007s14-r2/fix-check-41d2d901/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s14-r2/fix-check-41d2d901/gen-docs.out
84075d8aa28d44db39aa7bf887b9ce446c539c0b3f7a9109c10a840629a9ace6  t007s14-r2/fix-check-41d2d901/migration-and-db-tests.out
e0882189711bb25ec70ba990a19f0fd4a9bc195cd7cd2484ec95ec37251d583c  t007s14-r2/fix-check-41d2d901/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s14-r2/fix-check-41d2d901/ruff.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s14-r2/fix-check-41d2d901/verify-db.out
8bf458dd128fe143d4cf4c27dfe62f885786587f3716b12bcc2a4d825735f868  t007s14-r2/fix-check-41d2d901/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s14-r2/fix-check-41d2d901/verify-manifest.out
2bf0486303f411e7c6d37e8e1a2e714c597d2502de09a8db5dbac5649212ec3e  t007s14-r2/fix-check-41d2d901/exits.txt
c244c6c0f283d89eb95f613c9c1e224016d8a7549fed2dfd9ccdcdd1ff7629ec  t007s14-r2/fix-check-41d2d901/head.txt
0d21f781a9eefd0ae2d0099b66bbbd7bfe37012e8eaf8127540ba6ee88c4b246  t007s14-r2/fix-check-41d2d901/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r2/fix-check-41d2d901/status-after.txt
```

## 审核第 2 轮：1 高 4 中；都成立，已修（2026-12-19）

审核范围 `28a2d9fa..b9cd1ed8`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s14-r2/r2-review.json`，启动脚本 `t007s14-r2/t007s14-r2.sh`）。高、中级意见两轮都是 5 条：本轮没有减少，是第一次；下一轮再不减少就停审，做收口复核。

**R2-F01｜从迁移以前的备份回退，丢掉升级期间已经确认的存入（高，规格争议）。**
- **核实：成立。** 第 1 轮改的 docs/21 第 8 节先备份，再停 worker、迁移，api 照常收下存入（M1 的 `ingestions.py` 写下原件、存入记录与任务，回 202）。0002 不可回退，回滚只能恢复迁移以前的备份；新版本起不来、照文档恢复时，备份以后确认的存入就没有了，包括 ADR-039 的唯一 Markdown 原件（docs/22 第 4 节：正文原件不可丢）。
- **修复（`0d1d42bc`，合同）：** ADR-067 第 5 条与 docs/21 第 8 节改为：先停掉 api 与所有 worker、等 worker 退出，这以后没有写入；再照 docs/22 第 3 节备份（服务已经停着，最后一步不恢复服务）；再 `migrate`；再启动新的 worker 与 api。旧代码在迁移以前已经停下，不在新结构上运行（docs/21 第 8 节第 4 条改写）。代价写明升级期间存入与阅读都不可用，以及新版本运行以后再回滚同样丢掉其间的写入（不可回退的迁移都是这样）。

**R2-F02｜旧 api 与新 worker 同时运行，撤销存入留下没人管的资源（中）。**
- **核实：成立。** 新 worker 先建网页资源、把项置为 `processing`、再排抓取；旧 api 撤销存入时取消任务，只改还没有资源的项，不把资源移进回收站（ADR-050 第 5 条）。
- **修复：** 同上，升级时 api 与 worker 一起停下，旧 api 不与新 worker 同时运行。

**R2-F03｜还排着队的存入的用例丢掉了 `queued()` 的返回值（中）。**
- **核实：成立。** 补排若误把还没有文章的存入也排进去，撞上非空约束（`NotNullViolation`），事务回滚，用例看到的任务仍是空的，新 worker 照样建文章，用例照样通过。
- **用例（`6df7a690`）：** 报的个数与所有工作区新增的任务数相同（拒绝时是错误的类型名，不相等）；回收站的用例同样比较。

**R2-F04｜已有任务的快照漏了列（中）。**
- **核实：成立。** 快照没有 `max_attempts`、`priority`、`ingestion_id`、`item_id`、`created_at`、`updated_at`。
- **用例：** 快照取整行（`to_jsonb(j)`），每一列都比较。

**R2-F05｜测试库的复原靠被测的 `mend_authors()`（中）。**
- **核实：成立。** 两个经 Alembic 的用例在 `finally` 里用 `v0002.mend_authors()` 写回约束；它被改成什么也不做时，会话共用的测试库留下 M1 的约束、版本却回到 `0002`，污染后面的用例与变异结果；它抛错时，同一个事务里删触发器的语句也一起回滚。
- **用例：** 复原改用测试自己的语句（`put_right`）：删掉故障的触发器与函数，用固定的语句写回 ADR-065 的约束，版本回到 `0002`，每一步单独提交。用例开头先确认库是 ADR-065 的约束、版本 `0002`（复原写回的就是它）。

**两条后续建议：** 第 11、13 片最终版合入以后重跑本片的回归，已在计划里；同一工作区两篇 Markdown 相同的生成文章分别补排，记在后续。

**修复以后的检查（`t007s14-r3/fix-check-6df7a690/`，在 `6df7a690` 的分离检出里，每步一个有内存上限的作用域，2026-12-19 02:48–02:53 UTC）：**
- 本片的迁移用例、运行时角色的用例与库的验收文件（`-W error`）50 个通过；
- `mypy`（不带路径，149 个源文件）、`ruff check`、`ruff format --check` 通过；
- manifest（288 个文件）、db（32 个）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净。

**变异体（判定脚本 `t007s14-r3/mutants-judged.py`，照所有者的规则）：** 本片的 19 个、第 1 轮的 6 个，加本轮的 5 个（`t007-mutants/mutants-t007s14-r2.py`：还没有文章的存入也排、已有的任务改尝试上限、改优先级、挂回存入、第一步什么也不做），每次跑整份 `tests/security/test_migration_0002.py`（`-W error -rf`），4 GiB 内存上限。在 `6df7a690` 上（`fix-check-6df7a690/mutants.log`）：未变异 10 个通过；29 个以断言杀死，1 个无效。
- **无效的那个是变异体写错了：** “还没有文章的存入也排”把任务写在文章的工作区里，没有文章时它为空，行级安全先拒绝（`InsufficientPrivilege`），轮不到约束。照审核说的情形改写（`t007-mutants/mutants-t007s14-r2b.py`：任务在存入的工作区，文章的 id 为空，去重键为空，撞非空约束），单独判（`t007s14-r3/mutants-judged-r2b.py`，日志 `fix-check-6df7a690-r2b.log`）：以断言杀死，杀死它的正是本轮改的用例（`('NotNullViolation', []) == (0, [])`）。
- “第一步什么也不做”只让两个经 Alembic 的用例失败，排在它们后面的用例照常通过：测试库由测试自己的语句复原（R2-F05）。

本轮没有改产品代码；`tests/security/test_migration_0002.py` 加 52 行、删 22 行，ADR、`docs/21`、`docs/29` 与 `MANIFEST.json` 共加 28 行、删 21 行（`git diff --numstat b9cd1ed8..6df7a690`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
ed854f02f284984a028d3f9ad95c38b0267ed77359e71a7572aad92c0be47169  t007s14-r2/r2-review.json
2e34f2b8ddf860e975b1ca81d679b04e551acfcb3166bc36316766805f753d46  t007s14-r2/t007s14-r2.sh
1c2408a474230aa6980a86b92447f6503c5527d764b970511627c58dfb693c81  t007-mutants/mutants-t007s14-r2.py
4939b6fb98a21b88ca9ae9fef4d0fed71aa0504d2d67710e296e43af9d22ac97  t007-mutants/mutants-t007s14-r2b.py
aa7ef6d67f3af529157dd941dcd23e70d66114151652ff20ac3e31293fcf7393  t007s14-r3/mutants-judged.py
968c4cdf1e0c707a0cd76cb72f9cf409ede22e862a1e43bf3d11ee139cee18a9  t007s14-r3/mutants-judged-r2b.py
e74a2720117164e2d13f9191933d9e626d73d83692575d6d50abf6f0392ab2e9  t007s14-r3/fix-check.sh
fb64dc519441bf786ed0fe59bdca951fedc7bfc17271e9ef31aa7efe8e16c31d  t007s14-r3/run-next.sh
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r3/capped.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s14-r3/fix-check-6df7a690/contract-adr.out
fd01fabb05879ed27bbbdffdeb49178b92cfb42fd301063c0e3d033ce5083431  t007s14-r3/fix-check-6df7a690/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s14-r3/fix-check-6df7a690/gen-docs.out
e0af688633fd8ea885ae820bfb137eff21a7e6cb34c05c6d99f300b9af2b9a98  t007s14-r3/fix-check-6df7a690/migration-and-db-tests.out
e0882189711bb25ec70ba990a19f0fd4a9bc195cd7cd2484ec95ec37251d583c  t007s14-r3/fix-check-6df7a690/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s14-r3/fix-check-6df7a690/ruff.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s14-r3/fix-check-6df7a690/verify-db.out
f4b835d6d5597c87cba0c730d14424b3d769cca75797729ce337d47c4cfc784f  t007s14-r3/fix-check-6df7a690/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s14-r3/fix-check-6df7a690/verify-manifest.out
76ed26e90545e7c5460cb1eb2340c93b08c960b7fc898019bc10c9f1a1863923  t007s14-r3/fix-check-6df7a690/exits.txt
9dcf87adbf89d6b802cae03e324c5edc42570c764a8ae6c2834779ad014b5d5f  t007s14-r3/fix-check-6df7a690/head.txt
5ecb112d4e710ea8dc336031ee94ad3aaced6788e67c8f7bde35cf3af4834daf  t007s14-r3/fix-check-6df7a690/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r3/fix-check-6df7a690/status-after.txt
5f60844c71408ecc4a789b8e95ec9c5f41d27ab109f837b6c2d079f508429813  t007s14-r3/fix-check-6df7a690-r2b.log
```
