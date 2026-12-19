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
- 上面两个测试文件与 `tests/security/test_markdown_job.py` 一起 29 个（`-W error`，两种顺序各一次）；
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
