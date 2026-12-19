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
- “第一步什么也不做”在 `6df7a690` 上让 2 个用例失败（`[2 failed, 8 passed]`）：经 Alembic 升级的 `test_techvault_migrate_takes_a_database_m1_made_to_0002` 以断言失败（约束仍是 M1 的）；直接调用 `mend_authors()` 的 `test_0002_lets_a_database_m1_made_take_versions_written_by_ai` 不是以断言失败（写 `ai` 的版本被约束拒绝，`CheckViolation`），判定脚本当时只记以断言失败的，没有记下它的名字；另一个经 Alembic 的用例（回滚）通过，它不核对约束。经 Alembic 的两个用例排在文件最后，后面没有用例；在 `06af0b41` 上把它们挪到最前面再跑，后面的用例除直接调用 `mend_authors()` 的那个以外都通过：测试库由测试自己的语句复原（R2-F05）。（第 3 轮 R3-F05 更正：原来写的是“只让两个经 Alembic 的用例失败，排在它们后面的用例照常通过”；证据 `t007s14-r4/old-file-6df7a690/`、`t007s14-r4/restore-order-06af0b41/`。）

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


## 审核第 3 轮：1 高 4 中 1 低；都成立，已修；第 1–3 轮高、中级 5、5、5，停审（2026-12-19）

审核范围 `28a2d9fa..42263974`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s14-r3/r3-review.json`，启动脚本 `t007s14-r3/t007s14-r3.sh`）。高、中级意见第 1–3 轮都是 5 条，连续两轮没有减少，按收敛检查停审：本轮的修复不再开第 4 轮，只做一次收口复核（只审 `42263974` 以后的修复差异）。

**R3-F01｜照新的升级顺序停下 M1 的试用服务，备份以前库就删了（高，规格争议）。**
- **核实：成立。** docs/29 第四十九批写“本机按 M1 建好的试用库不必再手动执行那一句”，可 M1 报告的试用方式（`tests/e2e/backend.py`，报告第 48、57 行）每次启动新建一个库、停下时删掉；照第 5 条先停服务，库在备份以前就没有了。其实不论按什么顺序，停下试用服务都会删库：试用库从来带不到新代码。
- **修复（`60f8e3b0`，合同）：** ADR-067 第 4 条下写明适用的库：0002 与第 5 条的升级顺序针对由 `techvault migrate` 建好、服务停下以后仍在的库（docs/21 的部署）；M1 报告那种试用库停下即删，新代码的试用新建的库直接到 `0002`，没有要迁移的；ADR-065 第 2 条说的试用库也是这样。代价加一条：试用库里的内容升级时保不住。docs/29 第四十九批随之改写。

**R3-F02｜回滚的用例测不出补排以后、Alembic 记版本以前的提前提交（中）。**
- **核实：成立。** 唯一的故障在后一个工作区插入任务时，`upgrade()` 在 `queue_markdown` 以后提交，用例看不出来。
- **用例（`06af0b41`）：** 回滚的用例加一种故障：Alembic 记版本（`UPDATE alembic.alembic_version`）时数据库拒绝。另开连接看到约束仍是 M1 的、版本 `0001`、两个工作区都没有任务；去掉故障再升级，约束与 ADR-065 的相同，两个工作区的文章都排上。经 SQLAlchemy 抛出的拒绝按包着的数据库错误判（`refused`）。用例改名为 `test_techvault_migrate_refused_before_it_ends_changes_nothing`。

**R3-F03｜同一个工作区里已有任务与没有任务的文章并存，测不出漏排（中）。**
- **核实：成立。**
- **用例：** “已有的任务不动”的三种情况里，同一个工作区另有一篇 M1 那样没有任务的文章：它照样排上，报的个数为 1，已有的任务整行照旧。

**R3-F04｜补排的任务没有核对可运行的状态与尝试次数（中）。**
- **核实：成立。** 回收站的用例只比较去重键；补排的用例不比较 `attempt`、`max_attempts`。
- **用例：** 补排的任务除了编号与时间，整行与 ADR-066 存入时排的相同（`as_queued`：排着、尝试 0 次、上限 3 次、优先级 0、没有租约与错误、不挂在存入或项上），并且立即可运行（`next_run_at` 不晚于读的时刻）；补排的、回收站的、并存的三处都这样比较。

**R3-F05｜记录里“第一步什么也不做”的失败用例与提交不符（中）。**
- **核实：成立。** 两个经 Alembic 的用例是文件里最后两个，没有“排在它们后面的用例”；直接调用 `mend_authors()` 的用例也会失败（不是断言）；判定脚本只留了断言失败的原因，另一个失败的名字没有记下。
- **修复：** 第 2 轮记录那一行改为如实的写法（见上，注明本轮的更正）。在 `6df7a690` 上重放（`t007s14-r4/old-file.sh`，`old-file-6df7a690/`，照文件的顺序，`-v -rA`）：失败的是 `test_techvault_migrate_takes_a_database_m1_made_to_0002`（断言）与直接调用 `mend_authors()` 的 `test_0002_lets_a_database_m1_made_take_versions_written_by_ai`（`CheckViolation`，不是断言），其余 8 个通过。在 `06af0b41` 上，照文件的顺序（`fix-check-06af0b41/mutants.log`）与经 Alembic 的用例先跑（`t007s14-r4/restore-order.sh`，`restore-order-06af0b41/`）都是同样 4 个失败：经 Alembic 的两个用例（回滚的两种故障各一次）以断言失败，直接调用的那个是 `CheckViolation`，其余 7 个通过。 判定脚本改为每个结果写出全部失败的用例：以断言失败的带原因，其余的写名字（`t007s14-r4/mutants-judged.py`）。回滚的用例在重试成功以后也核对约束。

**R3-F06｜升级说明漏了最后一次尝试的任务被强行停下时会失败（低）。**
- **核实：成立。** 停止信号让正在跑的任务在步长时间内做完；被强行停下的，租约过期以后最后一次尝试的失败（`lease_expired`），存入任务失败时存入与没做完的项也记为失败。
- **修复：** ADR-067 第 5 条与 docs/21 第 8 节第 1 步照此写明；代价加上。

**两条后续建议：** 第 11、13 片最终版合入以后重跑本片与 Markdown 任务的联合回归，已在计划里；两篇 Markdown 相同的生成文章、停用的工作区，记在后续。

**修复以前（`t007s14-r4/before/`，脚本 `t007s14-r4/before.sh`）：** 在 `6df7a690`（第 3 轮审到的代码与用例，记录提交没有改它们）的分离检出里，用本轮的变异体（`t007-mutants/mutants-t007s14-r3.py`，8 个）按修复以后同样的规则判：未变异时 10 个用例通过；只有“补排的任务推迟一天才可运行”“补排的任务挂在存入上”两个以断言杀死，其余 6 个（两步都提交以后才记版本、漏掉一个已有任务的工作区、尝试上限 1 次、优先级 1、已尝试 1 次、回收站里的文章的任务取消）都活下来：R3-F02、R3-F03、R3-F04 说的空子都在。跑完工作区干净。

**修复以后（`t007s14-r4/fix-check-06af0b41/`，分离检出，每步一个有内存上限的作用域，2026-12-19 04:29–04:36 UTC，连同下面的变异体）：**
- `tests/security/test_migration_0002.py`、`tests/integration/test_runtime_role.py`、`validation/test_database_live.py` 51 个通过（`-W error`）；
- `mypy`（不带路径，149 个源文件）、`ruff check`、`ruff format --check`（151 个文件）通过；
- manifest（288 个文件）、db（32）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）。

**变异体（判定脚本 `t007s14-r4/mutants-judged.py`，照所有者的规则；每个结果写出全部失败的用例：以断言失败的带原因，其余的写名字）：** 本片的 19 个、第 1 轮的 6 个、第 2 轮的 4 个与改写的 1 个（“还没有文章的存入也排”只判改写的 `mutants-t007s14-r2b.py`），加本轮的 8 个（`t007-mutants/mutants-t007s14-r3.py`：两步都提交以后才记版本、漏掉一个已有任务的工作区、补排的任务尝试上限 1 次、优先级 1、推迟一天、挂在存入上、已尝试 1 次、回收站里的文章的任务取消），共 38 个，每次跑整份 `tests/security/test_migration_0002.py`（`-W error -rf`），4 GiB 内存上限。在 `06af0b41` 上（`fix-check-06af0b41/mutants.log`）：未变异 11 个通过；38 个都以断言杀死，每次 11 个用例都跑完；跑完工作区干净。

本轮没有改产品代码；`tests/security/test_migration_0002.py` 加 101 行、删 39 行，ADR、`docs/21`、`docs/29` 与 `MANIFEST.json` 共加 17 行、删 14 行（`git diff --numstat 42263974..06af0b41`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
e820412ef56709df2df6d8cc14ca6c9dd151b96d61647ab9285c5b53d2a1daf8  t007s14-r3/r3-review.json
d14b476870ed952077e99130e6e1224cdd5adf3ece13efb09823a092f7439324  t007s14-r3/t007s14-r3.sh
4b756c4504363042a5dfb2eebed984366a286a7dfd29742d4b8ce76481c14ccc  t007-mutants/mutants-t007s14-r3.py
a14bf828088eac65589b9f7066c67b4c06bb5c9c3ab1301d969a3ba9b6509c7f  t007s14-r4/mutants-judged.py
186a39f15813ac47439d41cc1a5b4ebdd2e7e1e8a434d67990f4679746298205  t007s14-r4/mutants-judged-before.py
99e86912db91b424fa8e0b9621af834dece0e1f601e33dcb5d0265111cd4fbf1  t007s14-r4/before.sh
630cb76b37bd3cb34d0e5f638c456f8f0314c19907b7220a37e2b90ce23e3361  t007s14-r4/fix-check.sh
2694ddfd5c6c563c53f7495f55ccc946fe142b8aa74ec89f81133380220dde1d  t007s14-r4/restore-order.sh
4d9fd62bfa14bdb97158be8c50e21d3bd6bd4a1cf000667a141b66978746dda7  t007s14-r4/old-file.sh
6108de75effaf07d6eab2678abbdd57f3b7ca5d106d75b7b80d9944e096b3f1f  t007s14-r4/run-r4.sh
5703d4a3e94bbfda5cd539607b44619cfa23db709e19c29c186a7675f803099a  t007s14-r4/run-chain.sh
99e28715c9a4041988372bd416101d7b81f97bf4ba93d3921565b3fe0e906956  t007s14-r4/before/mutants.log
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s14-r4/before/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r4/before/status-after.txt
e128c9fb9e7f2eda18586ba9067102c38770fad9b51615545120ce9209a9a1f0  t007s14-r4/fix-check-06af0b41/head.txt
63348fe911346a44239677bf72bd26824faa2b419352801abcc31543728c6d11  t007s14-r4/fix-check-06af0b41/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r4/fix-check-06af0b41/status-after.txt
e4281ee1a6de23304f61ed5c2893066eda576442dc114a5ce6f1173e20653897  t007s14-r4/fix-check-06af0b41/mutants.log
97d904359127dca0ae2501bbf72667f9171ce5a16ce11174ca7270adca93713d  t007s14-r4/fix-check-06af0b41/migration-and-db-tests.out
e0882189711bb25ec70ba990a19f0fd4a9bc195cd7cd2484ec95ec37251d583c  t007s14-r4/fix-check-06af0b41/mypy.out
2b378f4201042abdd96b13657019ee040575b3292ceb5e28590829960bc35f13  t007s14-r4/fix-check-06af0b41/verify-docs.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s14-r4/fix-check-06af0b41/verify-db.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s14-r4/fix-check-06af0b41/verify-manifest.out
f5c4485c0dd88dae5a6fff5f070f3b3809bd28f1ee3dd24e41425d630a5cbddf  t007s14-r4/restore-order-06af0b41/order.txt
a2870b633240b213d566d82eb487ed9a2ec3eba7334df4763d4a051fc98cd09a  t007s14-r4/restore-order-06af0b41/mutant.diff
360fa38e08553dbdb2c8829438763e678def70573bff79d325bdc5ad42ca3705  t007s14-r4/restore-order-06af0b41/alembic-first.out
b78b4bab3b5f863aa47a64adf9a8133f6b0086475e23d0ec493fb98583ecd7cc  t007s14-r4/restore-order-06af0b41/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r4/restore-order-06af0b41/status-after.txt
dd37b4c772aeebc971f3bd702a386c96e3a88679a54579c88226716454b257fb  t007s14-r4/old-file-6df7a690/head.txt
a2870b633240b213d566d82eb487ed9a2ec3eba7334df4763d4a051fc98cd09a  t007s14-r4/old-file-6df7a690/mutant.diff
e065b9173f36d2b3675078b83e5f533c43eb6fa8016d7fcea6d373a21cd06c87  t007s14-r4/old-file-6df7a690/file-order.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-r4/old-file-6df7a690/status-after.txt
```

## 收口复核：没有通过（0 高 2 中；2026-12-19）

审核范围 `42263974..b22daa8d`（第 3 轮的修复与记录），模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s14-closing/closing-review.json`，启动脚本 `t007s14-r4/t007s14-closing.sh`）。按 codex-review 第 6 条，本片记为 BLOCKED（`.ai/state.json` 的 blockers），不由代理合并。

**C-F01｜并存的用例把全库新增的任务数写死为 1，受别的用例留下的文章影响（中）。**
- **核实：成立，已复现。** 测试库是会话共用的，`queue_markdown` 扫全部工作区；直接调用 `mend_authors()` 的用例经 `m1_save` 留下一篇没有任务的 `partial` 文章（它回滚的只是约束与版本）。让它先跑、再跑“已有的任务不动”的三种（`t007s14-closing/repro.sh`，`repro-06af0b41/leftover-first.out`）：第一种 `[queued]` 以断言失败，`(2, 2, …) == (1, 1, …)`，迁移把那篇也排上了；后两种通过（那篇已经排过）。整份文件倒序跑（`reversed-06af0b41/`）11 个都通过：中间别的用例先把那篇排掉了。`repro-06af0b41/reversed.out` 是脚本第一版的无效运行：带空格的用例编号被拆开，一个用例也没收集到，退出码 4。
- **要做的修改（只改用例）：** 0002 报的个数等于全库新增的个数，本工作区恰好多出等着的那篇的任务，已有的任务整行照旧；不再把全库的个数写死。

**C-F02｜升级说明说最后一次尝试被强行停下的存入要重新存入，不对（中）。**
- **核实：成立。** 存入任务这样失败以后是 `failed`；`retryJob`（ADR-040，`backend/app/api/jobs.py` 的 `retry_job`）接受本工作区失败的存入任务，`attempt` 不到 12 就重新排上，`pipeline._make` 把存入与因任务失败的项改回处理中；照原来的幂等键再存只回原来的回执，换一个键则另建一次存入。ADR-067 第 5 条与 docs/21 第 8 节第 1 步的“要重新存入”与 ADR-040、docs/16 的补救规则矛盾。
- **要做的修改（合同）：** 改为存入与没做完的项也记为失败，使用者可以重试这个任务（`retryJob`，一个任务一共至多做 12 次），管理员也可以重试；任务行按保留期清理以后才只能重新存一次。

按所有者的 D4，这两条在独立的修复单元里修（`agent/T007-markdown-backfill-fix`，从本记录的提交开出）：先写失败的复现，再修，独立审核；本片原来的意见、记录与修复历史都保留。

## 修复单元：收口复核的两条中级（`agent/T007-markdown-backfill-fix`，2026-12-19）

照所有者的 D4：从记为 BLOCKED 的提交 `2714072d` 开出，只修收口复核核实成立的两条，先有失败的复现，再修，独立审核；上面的意见、记录与修复历史不动。

**C-F02（合同，`725e2f6a`）：** ADR-067 第 5 条改为：最后一次尝试被强行停下而失败的存入任务照 ADR-040 补救，使用者可以重试它（`retryJob`，一个任务一共至多做 12 次），管理员也可以重试；任务行按保留期清理以后才只能重新存一次（照原来的幂等键再存只回原来的回执）；不是要重新存入。docs/21 第 8 节第 1 步、docs/29 第四十九批照此改；`MANIFEST.json` 重新生成。manifest（288 个文件）、reference（413）、design（50）、db（32）四档 PASS，docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`），`gen_docs.py --check` 一致，`check_contract_adr.py` 通过。

**C-F01（用例，`3bcd185a`）：** “已有的任务不动”的用例不再把 0002 报的个数与全库新增的个数写死为 1：0002 报的个数等于全库新增的个数，本工作区的新任务恰好是等着的那篇的（去重键），已有的任务整行照旧；说明里写明会话共用的库可能有别的用例留下的、M1 那样没有任务的文章。

**修复以前（`t007s14-closing/repro-06af0b41/`，脚本 `t007s14-closing/repro.sh`）：** 直接调用 `mend_authors()` 的用例先跑，“已有的任务不动”的第一种 `[queued]` 以断言失败（`(2, 2, …) == (1, 1, …)`），后两种通过；整份文件倒序（`reversed-06af0b41/`）11 个都通过。

**修复以后（`3bcd185a`，2026-12-19 05:58–06:05 UTC，脚本 `t007s14-fix/run-fix.sh`）：**
- 同样的顺序（`t007s14-closing/repro-3bcd185a/`）：直接调用的用例先跑，“已有的任务不动”的三种都通过；整份文件倒序 11 个通过。
- `t007s14-fix/fix-check-3bcd185a/`（`t007s14-fix/fix-check.sh`，与第 3 轮以后的检查相同）：迁移、运行时角色与数据库验收的用例 51 个通过；`mypy`（149 个源文件）、`ruff check`、`ruff format --check` 通过；manifest、db 两档 PASS，docs 档只有已知的那个失败，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；变异体（`t007s14-r4/mutants-judged.py`，与上一节相同的 38 个）未变异 11 个通过，38 个都以断言杀死，每次 11 个用例都跑完；跑完工作区干净。

本单元没有改产品代码；用例加 6 行、删 5 行，ADR、docs/21、docs/29 各改 1 行，`MANIFEST.json` 8 行（`git diff --numstat 2714072d..3bcd185a`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
efa323c09d86eff52053ea08dbcad0577476f15beb50188ce0af13cd0e6b2ba6  t007s14-closing/closing-review.json
cb5ce9aa3a6e7ed62f78ef1f77f8702fae8a3d26718139373e4213d95b0057d0  t007s14-closing/closing-codex.log
94f27dbe6d50e5822e7e214df4d6ac58c70bdba24f6d70c228c89b28967cb356  t007s14-r4/t007s14-closing.sh
415a4dd3e4255b68b44599fa17275cdfddb4c69c0ddfbe99c9ea27ebaa3b2a65  t007s14-closing/repro.sh
fdbaf07260744fb9ce310decdcc403a9cf695d6e221134f344527ea39295fc98  t007s14-closing/repro-06af0b41/head.txt
a42ed8d4e6f16c7d3fee89fe47ac1c2da414cdf752e7adf9c5b24ee78e52178e  t007s14-closing/repro-06af0b41/leftover-first.out
7ceb45e11711b9d30c6badc6288fecdff10988f2360fc9add1e2e0efbedf0266  t007s14-closing/repro-06af0b41/reversed.out
dbd3c8ed30c530ea15c0525a04f6c202fdcb1d38e04bfa1042fd6b33d5308169  t007s14-closing/repro-06af0b41/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-closing/repro-06af0b41/status-after.txt
0c83e9a832bae05f0fc939501843be0b29ef12a6b78d34a873f2d56dfe6d1554  t007s14-closing/reversed-06af0b41/head.txt
96f7aa767dc6427f7cb4d68b33e62514f8a541aacfda49496467889098b0171c  t007s14-closing/reversed-06af0b41/reversed.txt
1fd04400d68ea6f9d72f9c90a04fc9f78e8662e6aabe1c7ad243fde6cefbf598  t007s14-closing/reversed-06af0b41/reversed.out
7054f3400466346832a2f6dbf9144ce0d38a2220896e01292b9baa00cb53d7ad  t007s14-closing/reversed-06af0b41/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-closing/reversed-06af0b41/status-after.txt
4e22f5c9511bf83e6678363d4cf8076bc0f786d79e69fb0400cf869ccd85817a  t007s14-closing/repro-3bcd185a/head.txt
a5f36e557b9adf2bc070fd95c952cb091e1945ff1fee5406dad2408b0ac92a2d  t007s14-closing/repro-3bcd185a/leftover-first.out
96f7aa767dc6427f7cb4d68b33e62514f8a541aacfda49496467889098b0171c  t007s14-closing/repro-3bcd185a/reversed.txt
d0066ecf20cd09d074b80afb9eba807a6a34c929436589ee34b0b878889083a8  t007s14-closing/repro-3bcd185a/reversed.out
f083212c9e65ec1de1238c6a8aca3d7608a39b43a2086824b13ef22c589f8e32  t007s14-closing/repro-3bcd185a/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-closing/repro-3bcd185a/status-after.txt
504b282803d9632f0a09991c9d1b8b090eda7b7ee100ef15b5cb866112540cd6  t007s14-fix/run-fix.sh
1651b033042b4e4de11f74d88fe3df35c910dcf2c01939a12102b0d1b11d6ad2  t007s14-fix/fix-check.sh
a14bf828088eac65589b9f7066c67b4c06bb5c9c3ab1301d969a3ba9b6509c7f  t007s14-r4/mutants-judged.py
d4e15eba9748d72cc7e5b8b211e028d47361483a1cb3556a4a5166bfe6606636  t007s14-fix/fix-check-3bcd185a/head.txt
431ea822f02c314cc20b04ab5fb2464b1fa7d3ea5cc55be6aef32fc35360b70e  t007s14-fix/fix-check-3bcd185a/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-fix/fix-check-3bcd185a/status-after.txt
16d64c7dfe68cedbc92a43a9f72e966db9088b7c18279733716d4745a02d7fd6  t007s14-fix/fix-check-3bcd185a/mutants.log
b53e4a774574873de8c7c0175e452e50a148ebc3a601698c4b1d3a7e9a0a296b  t007s14-fix/fix-check-3bcd185a/migration-and-db-tests.out
e0882189711bb25ec70ba990a19f0fd4a9bc195cd7cd2484ec95ec37251d583c  t007s14-fix/fix-check-3bcd185a/mypy.out
5ff4096a9169403553528fff86ff2497313a1b7331edbcfbd107f04edcd2da90  t007s14-fix/fix-check-3bcd185a/verify-docs.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s14-fix/fix-check-3bcd185a/verify-db.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s14-fix/fix-check-3bcd185a/verify-manifest.out
```

### 修复单元第 1 轮：通过（0 高 0 中 1 低，2026-12-19）

审核范围 `2714072d..90343db9`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s14-fix/r1-review.json`，启动脚本 `t007s14-fix/review-r1.sh`）。没有高、中级意见，本修复单元通过；本片的 BLOCKED 由它解决。

- **R1-F01（低）：** 记录写了 C-F02 的合同改动经 reference、design 两档 PASS，可那两档的输出没有留在 `reports/runtime`、没有 SHA-256（当时输出写在会话的临时目录）。**修改：** 在受审提交以后的 `0dc62af2` 上重跑迁移的用例与五档（`t007s14-fix/verify.sh`，`verify-0dc62af2/`，2026-12-19 06:10–06:12 UTC）：用例 11 个通过；manifest（288 个文件）、reference（413）、design（50）、db（32）PASS，docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`），`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；跑完工作区干净。上一节说的四档 PASS 以这次留下的输出为准。
- **后续建议（采纳）：** ADR-067 验收里“报的个数为 1”是 C-F01 改掉的那个期望，`0dc62af2` 改为：等着的那篇的任务是这个工作区唯一新增的任务，报的个数与全库新增的任务数相同（`MANIFEST.json` 随之重新生成）。只改验收的文字，与 `3bcd185a` 的用例一致。

各文件的 SHA-256（`reports/runtime/` 下）：

```
17b8e79772145b4141213a4149a7962d11876306380e526311e0f7b959be871c  t007s14-fix/review-r1.sh
eb78615a051703780f30da5c026eb4816cad0c6d4698c6024ef9a7aad9f3c363  t007s14-fix/r1-review.json
3acec7a80c7c2db176553c6c36058190dfdc79b88cb02142f4ae4031c9735c35  t007s14-fix/r1-codex.log
a8b7c9dbeabc00ec7f5df2e7d25a32cb4efa3815f5d2a938ef84f207a63b3100  t007s14-fix/verify.sh
aa3d17b2172640bbb29e78e32556f414fee57bd17d11ac6e168251c6ba908883  t007s14-fix/verify-0dc62af2/head.txt
54741506e9cc80b18888756925a73dc5052568157e883a13f614a7a4a481cf63  t007s14-fix/verify-0dc62af2/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s14-fix/verify-0dc62af2/status-after.txt
66093ac250fbfe65092b7992d7ebf14ecbdaa8668d7f66d1fba89e1ef23e10f3  t007s14-fix/verify-0dc62af2/migration-tests.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s14-fix/verify-0dc62af2/verify-manifest.out
354611fcd8c07c6a2bde8738a328538b16daa79bdac96c3461aaca3961e17b69  t007s14-fix/verify-0dc62af2/verify-docs.out
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s14-fix/verify-0dc62af2/verify-reference.out
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s14-fix/verify-0dc62af2/verify-design.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s14-fix/verify-0dc62af2/verify-db.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s14-fix/verify-0dc62af2/gen-docs.out
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s14-fix/verify-0dc62af2/contract-adr.out
```
