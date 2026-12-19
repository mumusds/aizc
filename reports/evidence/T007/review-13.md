# T007 第 13 片审核记录：生成文章的首个正文版本（ADR-066）

本片叠在 T007 第 12 片 `agent/T007-author-ai` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-066 第 1–5 条；
- 它引用的 ADR-039、ADR-058、ADR-062、ADR-064、ADR-065，docs/09 第 2、3 节。

本片的改动：
- 合同（提交 `733c42b`）：ADR-066；docs/29 第四十八批；`MANIFEST.json`。
- 实现（提交 `f05f3dc`，补测试以后 `df2278b`，门禁 G1 以后 `57609bf`）：
  - `backend/app/markdowning.py`（新）：`markdown` 任务。
    - 读文章与存入里的 Markdown；
    - 在事务之外交给解析子进程的 `markdown` 入口；
    - 把回答拼成文档后整份核对；
    - 在文章的锁下写 `ai` 的版本，设为当前版本，文章 `ready`；
    - 失败到底时，没有版本的文章记为 `failed`。
  - `backend/app/pipeline.py`：存入任务建好生成的文章时，在同一个事务里排这个任务。
  - `backend/app/cli.py`、`tests/e2e/backend.py`：worker 处理 `markdown` 任务。
  - `tests/security/test_markdown_job.py`（新）：23 个用例。`tests/unit/test_cli.py`、`tests/security/test_generated_content_api.py` 各改一行。
- 手写约 210 行代码与 360 行测试。

审核之前的检查：
- ruff、mypy：`df2278b` 上 ruff 报一行超长（见门禁），`57609bf` 修正以后 ruff 与 mypy 通过；
- `tests/security/test_markdown_job.py` 23 个通过（变异测试的未变异一轮，`-W error`）；
- 其余的测试与规格校验在门禁里（下文）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–12 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s13.py`（SHA-256 `852daf371cc5d1a422a22e08c943aa10b092386f4233539dfeae8258dbddc6ca`）有 30 个变异体，每个去掉或削弱一条规则：
- 排队：存入不排任务；去重键不含 Markdown 的哈希；任务挂在存入上；
- 读：不是文章、不是生成的、已有版本也转换；在锁下不再核对一次；存入里的 Markdown 不是字符串也读；读不到 Markdown 时重试而不是失败；
- 版本：作者记为解析器；文档的哈希当作来源的哈希；换解析器或管线版本；已有的版本不用回；
- 文章：不设为 `ready`；`revision` 不加；空的语言也写；
- 文档：没有作者；抓取时刻不是存入的时刻；存入的标题不传；标题只取回答的；取第一个块的全部文字；
- 回答：多了键也收；清洗记录不是对象也收；不整份核对；
- 失败：超时不重试；什么错误都重试；租约丢了照写；失败到底文章仍是 `partial`；已经有了版本的文章也记为 `failed`。

在分离的检出里，每个变异体各跑一次 `tests/security/test_markdown_job.py`（`-x -W error`）。

跑变异体以前，在 `df2278b` 补了两个用例：存入里的 Markdown 缺失或不是字符串时任务失败；转换失败时，期间已经有了版本的文章保持 `partial`。

- `df2278b`：日志 `t007s13-mutants-df2278b.log`（SHA-256 `fcc3e415c52c9bbfb891254ac2e8b45f2e3a7062926c3f382e204bb1712b1ab0`）。未变异 23 个通过；30 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`df2278b` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 03:42–04:16 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | FAIL：`npm run check:py` 的 ruff 报 `tests/unit/test_cli.py:96` 一行 123 字符（上限 120）；776 + 3 个用例通过 |
| G2 | PASS（1230） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2142） |

结果在 `reports/runtime/20261209T114238-gates/gates.json`（SHA-256 `28e1fbec20bb46be6558ea26e98cf37219734e9d7ec2e39750ab3eb947eea1aa`），副本在 `reports/runtime/t007s13-gates-df2278b/`（不入库）。

原因：`f05f3dc` 在 worker 启动行的测试里加了 `markdown`，那一行超过了上限，提交以前没有发现。`57609bf` 把那一行拆成两行（只改测试），之后重跑了改动波及的两个门禁，都在分离的检出、工作区干净：

| 门禁 | 结果 | 结果文件（不入库） |
| --- | --- | --- |
| G1 | PASS（776 + 3；ruff、mypy 通过），2026-12-09 04:18 PST | `reports/runtime/20261209T121807-gates/gates.json`（SHA-256 `1ddbfbd3854c283b2b92eccb90b436430bd94c32049711c24df560664927bb05`），副本 `reports/runtime/t007s13-gates-57609bf-G1/` |
| G2 | PASS（1230），2026-12-09 04:19 PST | `reports/runtime/20261209T121853-gates/gates.json`（SHA-256 `c3851a53b6a3de443d43a7ad4f73b8c2b9937867c2dee1b3dd013a659ba8dd47`），副本 `reports/runtime/t007s13-gates-57609bf-G2/` |

G0、G3、G4、G6 不读这个文件，沿用 `df2278b` 的结果。

## 合入第 12 片，变异体照所有者的规则重判（2026-12-18）

**合并。**
- `03265d6c` 合入第 12 片 `f7ee747c`（里面带着第 11 片第 1 轮修复以后的 `af5d6d2f`）。
- `28a2d9fa` 合入第 12 片审核结束时的 `c593eda0`：第 1 轮的修复 `3f189af7`（作者的验收用例只接住 `CheckViolation`），第 2 轮通过。
- 两次都只有 `MANIFEST.json` 冲突：取第 12 片的版本，再 `verify.py --write-manifest` 重新生成。本片自己的文件没有冲突。
- 第 11 片还在审核，它的最终版合入以后另做回归。

**变异体重判。** 所有者 2026-12-18 规定：选中的用例全部跑完、至少一个以断言失败，才算杀死；崩溃、别的异常、超时都记为无效。本片原来的 30 个变异体（`mutants-t007s13.py`，未改）只用 `-x` 看了退出码，所以用新的判定脚本 `t007s13-r1/mutants-judged.py` 重跑：整份 `tests/security/test_markdown_job.py`（`-W error -rf`），每次在 4 GiB 内存上限的作用域里，在分离的检出中跑。

- **在 `03265d6c` 上（`judged-before-03265d6c.log`）：29 个以断言杀死，1 个无效。** “标题只取回答的”让 `test_the_version_s_title` 的一个用例在解包时抛 `ValueError`（没有写出版本，取不到那一行），不是断言失败。
- **只改用例（`42b2772a`）：** 把读出的行作为一个值来比较（`assert made == [(title,)]`）。没有写出版本时，是这条断言失败。
- **在 `42b2772a` 上（`judged-42b2772a.log`）：30 个都以断言杀死，** 每次 23 个用例都跑完。

**合并以后的检查（`merge-check-28a2d9fa/`，在 `28a2d9fa` 的分离检出里，每步一个有内存上限的作用域）：**
- 本片的用例与库的验收文件（`tests/security/test_markdown_job.py`、`validation/test_database_live.py`，`-W error`）55 个通过；
- `mypy`（不带路径）、`ruff check`、`ruff format --check` 通过；
- manifest、db（32 个）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 30 个变异体在 `28a2d9fa` 上再判一次（`merge-check-28a2d9fa/mutants.log`）：30 个都以断言杀死，每次 23 个用例都跑完；
- 跑完工作区干净。

各文件的 SHA-256（`reports/runtime/` 下）：

```
9ea2052c20eae29a380e8304cb8ff6df314eee075532ac3dea68f54566f9c046  t007s13-r1/mutants-judged.py
852daf371cc5d1a422a22e08c943aa10b092386f4233539dfeae8258dbddc6ca  t007-mutants/mutants-t007s13.py
4b56ea9769d147539eee082fd126e2a9be75ce6e0bd2f271c91906f7e8a65495  t007s13-r1/judged-before-03265d6c.log
4239229390b533bac885ca394048656360f75fbdd2873bb0911b47a5f665aed6  t007s13-r1/judged-42b2772a.log
6ecc3bc5c49e8d61f62efb856986778e929b4d3f8a0cecbcc286704293af9d72  t007s13-r1/merge-check.sh
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r3/capped.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r1/merge-check-28a2d9fa/contract-adr.out
7a340da38ae65b1fde7d1e27b294de067e2bd0ac37ef92c9f1edbe0cafbed9ba  t007s13-r1/merge-check-28a2d9fa/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r1/merge-check-28a2d9fa/gen-docs.out
aa8cf090a76112b83949d8d9b2b8b39d09231f3483eb78bd6ddf8b55e2238c23  t007s13-r1/merge-check-28a2d9fa/job-and-db-tests.out
6cc51e6d734f69afc4b639a3379d25d6b00f3cd05159e86430b9b95bc9fb1745  t007s13-r1/merge-check-28a2d9fa/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r1/merge-check-28a2d9fa/ruff.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r1/merge-check-28a2d9fa/verify-db.out
256d6b1a82c1a3cec543436e7e1e8d7e7419a5bfcc624304baac73e1d5e04d80  t007s13-r1/merge-check-28a2d9fa/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r1/merge-check-28a2d9fa/verify-manifest.out
ca1393433c32d6b6f675dfa67a8d9747986b40b1e60b80cadb8b930a6b3d330f  t007s13-r1/merge-check-28a2d9fa/exits.txt
a56aa672d1f030c178c6194583fb7fcaf33c28a42e83367f91d4a544517d7f50  t007s13-r1/merge-check-28a2d9fa/head.txt
b6a8329dc083739be7602e3b8a071cd26883cbaa6c135a158d00b7df158fbb8a  t007s13-r1/merge-check-28a2d9fa/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r1/merge-check-28a2d9fa/status-after.txt
```


## 审核第 1 轮：2 高 10 中；12 条都成立并修复（2026-12-19）

审核范围 `c593eda0..f6697d74`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r1/r1-review.json`，启动脚本 `t007s13-r1/t007s13-r1.sh`）。修复照 main 上审过的抽取任务（`backend/app/extracting.py`，ADR-058）的做法：两个阶段做的是同一件事（读原件、起子进程、核对回答、在锁下写版本）。

**R1-F01｜心跳报告租约丢了，失败、提前结束与等锁的写回仍可能写下（高）。**
- **核实：成立。** 只在子进程正常回答以后看一次 `lost`：子进程失败或超时、存入里没有 Markdown、文章不必转换，都不看；写回等锁期间丢了也不看。
- **修复：** `run` 包住整次尝试：丢了就什么也不写（`Drop`），尝试抛出的异常也一样，数据库角色不安全的错误照样抛出；写回最后锁任务的行、再看一次（`extracting._held`），不必转换时也带这个写回。
- **用例：** 子进程失败（`AST_LIMIT_EXCEEDED`）与超时时丢了；读文章（不必转换）、读存入（没有 Markdown）、用已有的版本、核对回答时丢了；最后一次尝试抛出异常以前丢了（任务仍是 `running`，文章不失败）；角色不安全的错误照样抛出；写回等文章或任务的行锁期间丢了（版本或不写版本两种），写回回滚。

**R1-F02｜同一键的版本不论状态都设为当前版本，读它也不加锁（高）。**
- **核实：成立。** `SAME_VERSION` 只取 `id`；`candidate`、`rejected` 的版本也会被激活。
- **修复：** 同 ADR-058：尝试开始时找到的不是已核对的，任务失败（`version_not_validated`）；写回在它那一行的锁下（`FOR SHARE`，到提交）读状态，不是已核对的就抛出（这次尝试重试，下一次失败）。没有加“作者是 `ai`”的核对：这个键的解析器版本只有本阶段写。
- **用例：** 已有 `candidate`、`rejected` 的版本；子进程运行期间写下了不是已核对的（先 `handler_error`，再 `version_not_validated`）与已核对的（第一次就用，语言是它的）；另一个事务锁着版本、把它改为 `rejected`，写回等它提交，不激活。

**R1-F03｜已有可用的版本，仍要子进程转换成功才恢复（中）。**
- **核实：成立。**
- **修复：** 读到 Markdown 以后先按它的哈希找同一键的版本，已核对的不起子进程，在写回的锁下设为当前版本；语言取那个版本的。
- **用例：** 再跑的用例里把子进程换成一调用就失败的替身：任务照样成功，版本照旧一个，`revision` 加一。

**R1-F04｜失败到底时不看文章是否仍是生成的文章（中）。**
- **核实：成立。**
- **修复：** `FAIL_RESOURCE` 加上 `type = 'article' AND source_kind = 'ai_generated'`，先锁文章再改。
- **用例：** 转换期间文章有了版本、不再是生成的、不再是文章，失败以后仍是 `partial`；最后一次租约过期由回收任务的进程失败：原样的一种，以及不再是生成的、不再是文章两种（第 2 轮 R2-F06 指出这里原先写成“同样三种情况（加原样的一种）”，有了版本的一种当时回收的用例里并没有；第 2 轮补上，并加了处理状态不是 `partial` 的一种）。

**R1-F05｜回退标题在整份核对之前读块，类型不对时抛普通异常（中）。**
- **核实：成立。** 标题 `7` 被 `str()` 成 `"7"`；块没有 `text`、`text` 为 `null`、`blocks` 为 `null` 分别是 `KeyError`、`AttributeError`、`TypeError`，记成 `handler_error` 重试。
- **修复：** 回答的标题必须是字符串，否则 `PARSER_OUTPUT`；回退时 `blocks` 不是列表、块的字不是字符串的，`AST_INVALID`（与 `canonical.checked` 对它们的判定相同）。
- **用例：** 上面四种回答；从正文取的标题截到 500 字。

**R1-F06｜父进程不核对清洗记录、图片与 jsonb 存不下的字符（中）。**
- **核实：成立。**
- **修复：** 用抽取任务的三个核对（`extracting._storable`、`_reported`、`_unarchived`）：`markdown` 入口回答的就是 `extract.extract` 给的。
- **用例：** 块里有 U+0000；记录里的规则不是清洗记的、有 U+0000、“另外删了几处”为负、折叠的块没有标折叠、多了键；图片是 `archived`、`excluded`、`missing` 却指向原件（顶层与引文里）；真的折叠记录照样存下，子进程给的图片都是 `missing`。

**R1-F07｜成功与失败都用 `now()`，等锁以后可能把时间改回过去（中）。**
- **核实：成立。**
- **修复：** 两条路径都先锁文章，再用 `statement_timestamp()`。
- **用例：** 另一个事务锁着文章、在写回等待期间改了 `updated_at`；写版本与失败到底以后都不早于它。

**R1-F08｜并发用例测不出写回去掉了文章的行锁（中）。**
- **核实：成立。** 原用例在子进程开始以前就提交了用户的版本。
- **用例：** 另一个事务锁着文章、给它一个版本，写回等它提交：不写自己的版本，当前版本与 `revision` 照旧。

**R1-F09｜四个“不转换”的用例证明不了没有起子进程（中）。**
- **核实：成立。**
- **用例：** 记下起子进程的次数（0），逐个核对文章与版本照旧；有了当前版本以后真的重新排队再跑，什么也不做。

**R1-F10｜没有 `producer` 的用例先解包再断言，也没有真正省略这个字段（中）。**
- **核实：成立。**
- **用例：** 省略与 `null` 各一种，直接比较查出的行（作者是 JSON 的 `null`）与任务状态。

**R1-F11｜没有“Markdown 不是字符串”的输入（中）。**
- **核实：成立。** 审核记录第 34、43 行说覆盖了，实际只删了字段。
- **用例：** Markdown 是数字、对象、`null`：第一次尝试就失败（`original_unavailable`），不起子进程。没有 Markdown 的两种也核对不起子进程。

**R1-F12｜没有失败以后管理员重试、最后一次租约过期的用例（中）。**
- **核实：成立。**
- **用例：** 超时三次失败以后，`refreshResource` 回 409、不重新排；管理员重试以后文章 `ready`，版本一个，Markdown 与回执照旧。最后一次租约过期见 R1-F04。

**两条后续建议，在 ADR-066 里写明：** 无标题时取正文第一行就是 ADR-064 第 2 条说的“由写版本的那一片补上”；管理员取消了这个任务的，文章停在 `partial`，留给以后的任务（代价）。

**合同（`313979c2`）：** ADR-066 第 2 条（先找已有的版本、核对、写回的锁与时间、租约）、第 4 条（失败到底先锁文章、只失败仍是生成文章的）、代价与验收；docs/29 第四十八批同步；`MANIFEST.json`。

**代码与用例（`18586e74`）：** `backend/app/markdowning.py`（上面各条的修复）、`tests/security/test_markdown_job.py`（上面各条的用例，共 68 个）。

**修复以前（`t007s13-r2/before/`，脚本 `t007s13-r2/before.sh`）：** 在分离的检出里停在 `28a2d9fa`（`f6697d74` 审到的代码；记录没有改代码），换上本轮的用例文件（`t007s13-r2/test_markdown_job.r1.py`，取自 `18586e74`）跑：35 个失败，都是断言失败；33 个通过（原有的用例，以及固定已有读法的新用例）。跑完把文件改回，检出干净。

**修复以后的检查（`t007s13-r2/fix-check-18586e74/`，在 `18586e74` 的分离检出里，每步一个有内存上限的作用域，2026-12-19 02:02–02:48 UTC；这期间机器上没有跑别的测试批次）：**
- 本片的任务用例、生成内容接口的用例与库的验收文件（`tests/security/test_markdown_job.py`、`tests/security/test_generated_content_api.py`、`validation/test_database_live.py`，`-W error`）138 个通过；
- `tests/unit` 与 `tests/contract` 2051 个通过；
- `mypy`（不带路径，147 个源文件）、`ruff check`、`ruff format --check` 通过；
- manifest（288 个文件）、db（32 个）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净。

**变异体（判定脚本 `t007s13-r2/mutants-judged.py`，照所有者的规则：选中的用例全部跑完、至少一个以断言失败才算杀死）：** 本片原来的 30 个（`t007-mutants/mutants-t007s13.py`）与本轮的 39 个（`t007-mutants/mutants-t007s13-r1.py`，每条意见至少一个；本片原来那些行被本轮改写的，在这里照新代码移植），每次跑整份 `tests/security/test_markdown_job.py`（`-W error -rf`），4 GiB 内存上限，在 `18586e74` 的分离检出里。结果（`fix-check-18586e74/mutants.log`）：未变异 68 个通过；**58 个都以断言杀死**（本片的 19 个、本轮的 39 个），每次 68 个用例都跑完；本片的 11 个因为那几行本轮改写了，找不到原文（`NOT_APPLIED`），移植的版本在本轮的列表里，都杀死；没有存活、无效或超时的；跑完检出干净。

本轮手写的代码加 140 行、删 61 行，用例加 614 行、删 49 行（`git diff --numstat f6697d74..18586e74`，不含 ADR 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
da94ede3a2801e3f6a49723e91ae44f463bf0d749ca68cc5b6597d3b1311a75f  t007s13-r1/r1-review.json
a4becea150462766c9a2888cbf3e550094e506ecfeb1b5e7c19c78cfe52a71a0  t007s13-r1/t007s13-r1.sh
852daf371cc5d1a422a22e08c943aa10b092386f4233539dfeae8258dbddc6ca  t007-mutants/mutants-t007s13.py
ca688883d910370cbd60424cd0edc3a2787451f4b52ba7bf14f53fac46782184  t007-mutants/mutants-t007s13-r1.py
e2b16da83c4c2395e486ebcabb76d8f171e46a3ae1bd7f0fc2dc78d640628beb  t007s13-r2/mutants-judged.py
920127693a24e9305b39f3c35c86656692cd2289613c375e627341654ad3869f  t007s13-r2/before.sh
59c48c1bcf13b6aea09d5f8a3bcfef3ed1abf0c6dba4953356f99902c39bbf05  t007s13-r2/test_markdown_job.r1.py
cb389eed3be4ffbf8c4ba061887983a689b4dcb10a1ddf92d70043a52dffc1bd  t007s13-r2/before/new-tests-old-code.out
47dd4e07173dfe520a4ae525eb202ecd5cfbb0be364e93c52fb83fa14dc849a2  t007s13-r2/before/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r2/before/status-after.txt
3daaa6995e1b2c6c65e65ac43d824cca02527c27417f08910ec34459d24bc637  t007s13-r2/fix-check.sh
a39a93bf07aa571bb4030aca96ee277ed08ae0e9f5f385ed5c7e0bb4373898f6  t007s13-r2/run-fix-checks.sh
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r3/capped.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r2/fix-check-18586e74/contract-adr.out
7a340da38ae65b1fde7d1e27b294de067e2bd0ac37ef92c9f1edbe0cafbed9ba  t007s13-r2/fix-check-18586e74/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r2/fix-check-18586e74/gen-docs.out
63e89cdd5fed225431e316f57fec406da9b3cab8e7658347f78944b0cb27882b  t007s13-r2/fix-check-18586e74/job-api-db-tests.out
6cc51e6d734f69afc4b639a3379d25d6b00f3cd05159e86430b9b95bc9fb1745  t007s13-r2/fix-check-18586e74/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r2/fix-check-18586e74/ruff.out
e7951c2d4bc2a23d2880c4ad81def845f81277f80077a412048ff418cab55007  t007s13-r2/fix-check-18586e74/unit-contract.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r2/fix-check-18586e74/verify-db.out
fc5c59e34bdd42fefcf68d30843fe2934d518117860f438698955aeab869a3b6  t007s13-r2/fix-check-18586e74/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r2/fix-check-18586e74/verify-manifest.out
eba8d021c4ea38a260103fcba355bdaf1edc8d0c64048c4f4933493acf73e63c  t007s13-r2/fix-check-18586e74/exits.txt
8440dba173ee31d168fa44b2dfb139ec0af6b1da0682c6c92fc231a2ed1d9e07  t007s13-r2/fix-check-18586e74/head.txt
ccb605240b980afda79a9c024f08be369373c67538c838360be09151b18b0e76  t007s13-r2/fix-check-18586e74/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r2/fix-check-18586e74/status-after.txt
```


## 审核第 2 轮：1 高 6 中 1 低；8 条都成立并修复（2026-12-19）

审核范围 `c593eda0..12b4accc`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r2/r2-review.json`，启动脚本 `t007s13-r2/t007s13-r2.sh`）。高、中级合计 7 条，比第 1 轮的 12 条少，继续审。

**R2-F01｜写回等锁期间丢了租约，之后抛出的异常仍写下失败结果（高）。**
- **核实：成立。** `_kept` 的写回只在正常返回时才最后看租约；写回里抛出的（例如等到的版本已不是已核对的）越过了 `run` 的处理，worker 另开事务记 `handler_error`，最后一次尝试还会让文章失败。
- **修复：** 写回里抛出的，心跳已报告租约丢了的，一律当作租约丢了（`LeaseLost`）抛出，worker 什么也不写；角色不安全的错误照样抛出。ADR-066 写明：`jobs.fail` 开始以后只靠数据库的租约围栏（同 ADR-058 的代价）。
- **用例：** 用已有的版本、写回等那个版本的行锁，另一个事务把它改为 `rejected`；等待期间心跳报告租约丢了，写回随后抛出：最后一次尝试，任务仍是 `running`、没有 `handler_error`，文章仍是 `partial`、没有当前版本。

**R2-F02｜新的顶层导入让单独导入 `app.pipeline` 失败（中）。**
- **核实：成立。** `pipeline → markdowning → extracting → structuring → ai.suggest → from app.pipeline import tag_key` 成环；`tests/conftest.py` 与 worker 入口先导入 `extracting`，掩盖了它。
- **修复：** `pipeline` 在排 Markdown 任务的地方才导入 `markdowning`，注释写明原因。
- **用例：** 新的 `tests/unit/test_imports.py`：在一个子进程里，每个模块（迁移除外）先清掉已导入的 `app` 模块、再单独导入，全部成功。把导入移回顶层，这个用例以断言失败。

**R2-F03｜复用版本的用例测不出键的条件被删减，解析器版本只核对了前缀（中）。**
- **核实：成立。**
- **修复（用例）：** 文章已有一个只在 Markdown 哈希、解析器或管线一处不同的版本（`validated` 与 `rejected` 各一种，共 6 种）：不用它、也不被它挡住，子进程照样转换，写下并激活新的版本，那个版本照旧。解析器版本按锁定的库写成字面值 `markdown/1 markdown-it-py/4.3.0`。

**R2-F04｜没有用例核对建文章与排任务同一事务、转换在事务外（中）。**
- **核实：成立。**
- **用例：** 测试在本工作区装一个拒绝插入 `markdown` 任务的触发器（无论结果都删掉）：存入以后文章与任务都没有（`[(0, 0)]`）。起子进程时，另开的会话看 `pg_locks`：除它自己以外没有会话锁着尝试读过的三张表（`[0]`）。

**R2-F05｜时间与语言的断言放过了删掉更新或清空语言（中）。**
- **核实：成立。**
- **用例：** 时间改为严格晚于另一个事务写下的时间；文章原有语言 `fr`、版本的语言为空，转换以后文章仍是 `fr`。

**R2-F06｜回收任务的进程失败的情况比记录写的少，也没有核对只失败 `partial` 的（中）。**
- **核实：成立。** 记录第 140 行写“同样三种情况（加原样的一种）”，参数实际只有原样、不再是生成的、不再是文章三种；有了版本的一种只在普通失败里有。
- **用例：** 回收任务的进程失败加上“已有版本”“处理状态不是 `partial`”两种，变了的逐列比较整行；普通的失败到底也加上处理状态不是 `partial` 的一种。第 140 行改为如实的写法，注明本轮的更正。

**R2-F07｜标题回退的用例拿被测的上限当期望（中）。**
- **核实：成立。**
- **用例：** 期望写成字面的 500 个字；加一种第一个块没有字（分隔线、图片）、取后面第一个有字的块的。

**R2-F08｜取消以后文章一定停在 `partial` 的说法不准（低）。**
- **核实：成立。** 失败以后管理员重试、再取消的，文章仍是 `failed`。
- **修复：** ADR-066 代价改为：停在原来的状态（`partial`，或重试以后再取消的 `failed`）。

**两条后续建议：** ADR-064 第 2 条的交叉引用在第 11 片最终版合入时同步；`jobs.fail` 以后只靠数据库围栏已写进 ADR-066（R2-F01）。

**合同（`bb90c3bd`）：** ADR-066 的租约一条（写回抛出、租约已丢的当作丢了；`jobs.fail` 开始以后只靠数据库围栏）、代价（取消）与验收（本轮的用例）、影响到的文件加上 `tests/unit/test_imports.py`；docs/29 第四十八批同步；`MANIFEST.json`。

**代码与用例（`b73dff75`）：** `backend/app/markdowning.py`（R2-F01）、`backend/app/pipeline.py`（R2-F02）、`tests/security/test_markdown_job.py`（共 82 个）、`tests/unit/test_imports.py`（新）。

**修复以前（`t007s13-r3/before/`，脚本 `t007s13-r3/before.sh`）：** 在 `18586e74`（第 2 轮审到的代码，记录提交没有改代码）的分离检出里换上本轮的用例文件（`t007s13-r3/test_markdown_job.r2.py`、`test_imports.r2.py`，取自 `b73dff75`），2 个失败、81 个通过，两个都以断言失败：
- 写回抛出以前租约已丢的（R2-F01）：任务成了 `('failed', 3, 'handler_error')`，不是 `('running', 3, None)`；
- 每个模块单独导入（R2-F02）：`app.ai.suggest`（`AttributeError`）、`app.api.jobs`、`app.api.resources`、`app.pipeline`（`ImportError`）四个导入失败。
其余新加的用例（R2-F03 到 R2-F07）在旧代码上照样通过：它们补的是用例的空子，由下面的变异体判。跑完把两个文件改回（新的导入用例删掉），工作区干净。

**修复以后（`t007s13-r3/fix-check-b73dff75/`，分离检出，每步一个有内存上限的作用域，2026-12-19 04:37 UTC 起）：**
- `tests/security/test_markdown_job.py`、`tests/security/test_generated_content_api.py` 与数据库的验收文件 152 个通过（`-W error`）；`tests/unit` 与 `tests/contract` 2052 个通过（含新的 `test_imports.py`）；
- `mypy`（不带路径，148 个源文件）、`ruff check`、`ruff format --check`（150 个文件）通过；
- manifest（288 个文件）、db（32）两档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）。

**变异体（判定脚本 `t007s13-r3/mutants-judged.py`，照所有者的规则）：** 本片的 30 个、第 1 轮的 39 个、本轮的 15 个（`t007-mutants/mutants-t007s13-r2.py`）与 2 个移植（`t007-mutants/mutants-t007s13-r2-ports.py`：本轮改写了两处的行，照新的行移植本片的“丢了租约照样写”与第 1 轮的“写回不最后看租约”），共 86 个，每次跑 `tests/security/test_markdown_job.py` 与 `tests/unit/test_imports.py`（83 个，`-W error -rf`），4 GiB 内存上限。在 `b73dff75` 上（`fix-check-b73dff75/mutants.log`，到 05:47 UTC）：未变异 83 个通过；73 个以断言杀死，每次 83 个用例都跑完；13 个不适用：本片的 11 个与上一轮相同（行在第 1 轮改写，已移植），另 2 个是上面移植的那两个（本片那一行现在出现两次，第 1 轮那一行已改写），移植的都杀死。跑完工作区干净。

本轮手写的代码加 28 行、删 9 行，用例加 231 行、删 16 行（`git diff --numstat 12b4accc..b73dff75`，不含 ADR、docs/29 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
6623dee2a56da6cffd5f05e9c8ad6be60c80750d049d7edfeb0fdf164ff7330b  t007s13-r2/r2-review.json
1bfb9a4a348bc9e6b8c7a18d7bbfe8310634fbc8acca9600c1deb71b47943da5  t007s13-r2/t007s13-r2.sh
ff3f5dc4ea423c86c2019f584e488654a81945f11b836d3b86289e948241d7b6  t007-mutants/mutants-t007s13-r2.py
607169d8f259a8006945e9b4c638ba7d458ef67d22d879c196474960a85e35d1  t007-mutants/mutants-t007s13-r2-ports.py
d8c3322876ce625f55600c5ddc74d8af40f07d4bbc79648e7fc94aa2a22a12ff  t007s13-r3/mutants-judged.py
74bbaf8c547c7dcce9ba9bc0b7c276aab2ccc98b9fc0fab1d3fcacbc2f58438c  t007s13-r3/before.sh
48b655e0e213556f205ba564fa00af73d413f939cda4bbb3e331c28af1a72804  t007s13-r3/fix-check.sh
ddb8539a7e5a7829bc8f79ea65c1741fdd0687b3e314428a1d977103e2221989  t007s13-r3/run-r3.sh
9d77ee91f1bc2bd2fa1931e17e80a2c9553b59f5e54f34ac594b800c4dd93395  t007s13-r3/test_markdown_job.r2.py
b12de7375cb6e8f927832e938cbcafc20802cebea9769a58ab95d714bd36a995  t007s13-r3/test_imports.r2.py
3f45b708defeb3a253e72adc28b297547479b61351680bdd879fb0080875a674  t007s13-r3/before/new-tests-old-code.out
2c7aea9dd7addddae0773fdd24eba3b5b647fd4f3bbac03083fa486619d907f0  t007s13-r3/before/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r3/before/status-after.txt
e100f327be10d11dd9256dcd39d55c72c3069ca065542eb4f996b8f521e23981  t007s13-r3/fix-check-b73dff75/head.txt
fd539f0819f03f1dff761a7382f5c911d372a012fce955e4cd3acdc58c86e518  t007s13-r3/fix-check-b73dff75/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r3/fix-check-b73dff75/status-after.txt
e987113730fa4229ad97a4875cc863733ed68b4f0529358f13e1b623bc4ccf24  t007s13-r3/fix-check-b73dff75/mutants.log
e332468c96becfcd2b86bdcd823108c01a8a3af93a13a657a5d44655790a08da  t007s13-r3/fix-check-b73dff75/job-api-db-tests.out
bcaf65f6d6a7c626ed6cd9b4d992cf2f60808f698b716774d5a4f1d111d85655  t007s13-r3/fix-check-b73dff75/unit-contract.out
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r3/fix-check-b73dff75/mypy.out
5ff4096a9169403553528fff86ff2497313a1b7331edbcfbd107f04edcd2da90  t007s13-r3/fix-check-b73dff75/verify-docs.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r3/fix-check-b73dff75/verify-db.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r3/fix-check-b73dff75/verify-manifest.out
```

## 审核第 3 轮：1 高 5 中；6 条都成立并修复（2026-12-19）

审核范围 `c593eda0..05bee656`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r3/r3-review.json`，启动脚本 `t007s13-r3/t007s13-r3.sh`）。高、中级合计三轮依次是 12、7、6 条，一直在减少，继续审第 4 轮。

**R3-F01｜不必转换时的写回在租约丢了以后抛出，仍被记成 `handler_error`（高）。**
- **核实：成立。** 文章不必转换时，`_attempt` 直接回 `Done(write=held)`，绕过了第 2 轮加在 `_kept` 里的处理。`held` 在锁到任务的行以后才看租约；等锁期间心跳报告租约丢了，取锁的语句随后抛出（例如等锁被取消），worker 照样记 `handler_error`，最后一次尝试会让任务失败。worker 在进入写回以前设语句时限时抛出的，也是同样的缺口。
- **修复：**
  - `markdowning._guarded` 包住这一阶段的每个写回，不必转换的那个也包：租约丢了以后写回抛出的，一律当作租约丢失（`LeaseLost`）；角色不安全的错误照样抛出。`_kept` 改用它。
  - `worker._write_back` 把处理函数或写回抛出的异常记为 `handler_error` 以前，先看这次尝试的心跳（`lost`）：已经报告租约丢了的，什么也不写，留给回收。这一处对所有任务都生效，同 ADR-058 第 4 条。
- **用例：**
  - `test_a_lease_lost_while_the_write_back_waited_writes_nothing` 加参数 `then`：等锁的写回在租约丢了以后，或者等到锁（`let go`），或者等锁被取消（`cancelled`，`pg_cancel_backend`）。两种写回都以 `LeaseLost` 结束，什么也没写。
  - 新的 `test_a_last_attempt_whose_write_back_raised_once_the_lease_was_lost_is_left_running` 有两种：不必转换的写回等任务的行锁时租约丢了，随后等锁被取消；一个自己什么也不查的写回在租约丢了以后抛出。最后一次尝试里，任务都是 `('running', 3, None)`，文章整行不变。

**R3-F02｜复用版本的用例漏了“属于哪篇文章”这一项（中）。**
- **核实：成立。** 六种异键的用例都在同一篇文章上改哈希或版本号。从 `markdowning.SAME` 删掉 `resource_id = :resource`，用例照样通过。
- **用例：** 新的 `test_two_saves_of_the_same_markdown_each_get_a_version_of_their_own`。同一个工作区两次存入同一份 Markdown，标题（第一篇、第二篇）与 `producer` 都不同。两个任务都成功，两篇文章各有自己的当前版本，标题与作者是各自存入的，共两个版本。

**R3-F03｜排任务失败的用例证明不了文章与任务在同一个事务里（中）。**
- **核实：成立。** 拒绝插入任务的触发器让内外两个事务都回滚。改成在自己的事务里排任务、再把异常往外抛，断言照样通过。
- **用例：** 新的 `test_a_save_rolled_back_after_its_markdown_job_was_queued_leaves_neither`。排任务成功以后、存入的写回提交以前（`worker._before_commit`），注入一次故障。
  - 故障以前，另一个连接看不到文章和任务（`[(0, 0)]`）；回滚以后也一样都没有。
  - 存入任务照常进入 `retry_wait`，错误码 `handler_error`。

**R3-F04｜三张表的锁数证明不了转换时没有打开的事务（中）。**
- **核实：成立。** 另开一个事务包住转换、但不碰那三张表，锁数仍是 0；别的会话碰那几张表，正确的实现反而失败。
- **用例：** 重写 `test_the_markdown_is_converted_outside_any_transaction`。在 worker 的引擎上按线程记录事务事件（`begin`、`commit`、`rollback`），交给子进程时，执行这次尝试的线程没有进行中的事务（`held == [0]`）。

**R3-F05｜说是“整行照旧”，实际只比较了六列（中）。**
- **核实：成立。** `resource_row` 只读六列；普通失败的用例只看处理状态。
- **用例：** 改用 `whole()`，按 `to_jsonb` 读整行，去掉 `resource_row`。
  - 回收任务的进程失败：变了的文章逐列比较整行，失败的那篇只有 `processing_state` 改成 `failed`、`updated_at` 变了，其余各列不变。
  - 普通的失败到底：在 `meanwhile` 里取整行快照，失败以后整行照旧。
  - 不必转换、租约丢失时什么也不写的用例：也改成比较整行。

**R3-F06｜转换成功以后的复核只覆盖了“有了当前版本”（中）。**
- **核实：成立。** 转换期间文章不再是生成的、不再是文章的情况，只在第一次读或转换失败时有。
- **用例：**
  - 转换期间被改了的用例参数化成三种：有了版本、不再是生成的、不再是文章。任务都成功，文章整行照改了的样子。
  - 另一个事务锁着文章的用例：照同样三种参数化，SQL 是 `USER_VERSION`、`NO_LONGER_GENERATED`、`NO_LONGER_AN_ARTICLE`，在那个事务里读整行比较。

**合同（`a23e0f95`）：**
- ADR-066 的租约一条：加上 R3-F01，不必转换的写回也一样；worker 记 `handler_error` 以前看心跳，对所有任务都生效。
- 验收：写进 R3-F01 到 R3-F06 的用例。影响到的文件加 `backend/app/worker.py`。
- docs/29 第四十八批同步，并更新 `MANIFEST.json`。
- 提交以前在工作区跑各档（`t007s13-r4/adr-checks/`，脚本 `adr-checks.sh`）：manifest（288 个文件）、reference（413）、design（50）、db（32）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败。本轮的用例文件连同 `tests/unit/test_imports.py` 在工作区 94 个通过。

**代码与用例（`8e16fac8`）：** `backend/app/markdowning.py`、`backend/app/worker.py`（R3-F01），以及 `tests/security/test_markdown_job.py`。

**修复以前**（`t007s13-r4/before/`，脚本 `before.sh`，由 `run-r4.sh` 调用）：在 `b73dff75`（`05bee656` 审到的代码，记录提交没改代码）上跑本轮的用例文件（`test_markdown_job.r3.py`，取自 `8e16fac8`）和 `tests/unit/test_imports.py`，3 个失败、91 个通过，退出码 1。失败的 3 个都是 R3-F01 代码修复的用例，都以断言失败：
- `test_a_lease_lost_while_the_write_back_waited_writes_nothing[no version-jobs-cancelled]`：`'OperationalError' == 'LeaseLost'`；
- `test_a_last_attempt_whose_write_back_raised_once_the_lease_was_lost_is_left_running` 的两种（`taking the job's row, nothing to write`、`a write-back of no check of its own`）：任务成了 `('failed', 3, …)`。

R3-F02 到 R3-F06 只改用例，在旧代码上通过；它们的作用由变异体说明。

**修复以后的检查**（`t007s13-r4/fix-check-8e16fac8/`，脚本 `fix-check.sh`；一次一项，每项在限内存的 systemd 作用域里，检出在 `8e16fac8`）：
- 本片的用例、生成内容接口的用例和数据库验收：163 个通过。
- 跑 worker 的各个用例文件（`worker.py` 改了）：1 个失败、1112 个通过。失败的是 `tests/integration/test_worker.py::test_a_worker_paused_inside_its_write_back_does_not_hold_the_job`：等 worker 日志里出现 “lease lost, result dropped” 超时。见下文“修复复核”。
- `tests/unit` 与 `tests/contract` 2052 个通过；mypy 148 个文件没有问题；ruff、format（150 个文件）通过。
- manifest（288）、reference（413）、design（50）、db（32）PASS；`gen_docs.py --check` 一致；`check_contract_adr.py` 通过。docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权内容与 origin/main 不同，要先合入 main）。
- 批次结束时检出仍然干净（`status-after.txt` 为空）。

**变异体**（同一目录的 `mutants.log`，`mutants-judged.py`，按所有者 2026-12-18 的规则判定）：本片、第 1 轮、第 2 轮、移植与第 3 轮的列表共 97 个；未变异时 94 个用例都通过。79 个以断言杀死，15 个不适用（所在的行被后来的轮次改写，已移植并杀死），1 个存活，2 个无法判定：
- 存活：第 1 轮的“租约丢了以后仍把错误抛出”（`markdowning.run` 里 `if lost.is_set()` 改成 `if False`）。R3-F01 以后，worker 自己也会丢弃这个错误；用例只看任务与文章，看不出差别。
- 无法判定：第 3 轮的“用了另一篇文章的版本”和“在自己的事务里排任务”。两个用例都先解包再断言，变异体下抛的是 `ValueError`，不算以断言杀死。

**修复复核发现的问题与再修复（`d8c53594`）。** 上面三处都是本轮修复带出来的，按同一条规则先复现、再改、再复核：
- **worker 的用例。** R3-F01 在 `worker._write_back` 加的分支，日志写的不是 worker 别处丢弃结果时的那句。修复：这句改成 “lease lost, result dropped (it raised <异常类型>)”，与别处一致，用例不改。
- **存活的变异体。** `test_an_attempt_that_raised_once_the_lease_was_lost_writes_nothing` 记下 `markdowning.run` 返回的类型，断言是 `Drop`：这次尝试自己就丢弃了，不靠 worker。
- **无法判定的两个。** 两个用例改成比较整个列表（`test_two_saves_of_the_same_markdown_each_get_a_version_of_their_own` 连同 `resource_id` 是否本篇一起读；`test_a_save_rolled_back_after_its_markdown_job_was_queued_leaves_neither` 比较所有任务的行）。
- 第 3 轮那个删掉 worker 这一分支的变异体，因为日志改了而不再适用，移植到 `mutants-t007s13-r3b.py`。

**再修复的证据（`t007s13-r4b/`，脚本 `run-r4b.sh`，2026-12-19 12:02–12:30 UTC，每步一个有内存上限的作用域）：**
- **以前（`before/`，`before.sh`）：** 在 `8e16fac8` 上换上 `d8c53594` 的用例文件（`test_markdown_job.r3b.py`），连同 `tests/unit/test_imports.py` 94 个通过。三处改的只是比较得更多，代码本来就对，它们的作用由变异体说明。
- **复现（`repro.sh`，`repro-<提交>/`）：** 失败的 worker 用例单独跑三次，每次用自己的 basetemp，留下 worker 的日志（`lines.txt`，只有任务 id 和异常类型）。
  - 在 `8e16fac8` 上三次都失败，等日志超时；worker 写的是 “lease lost, InternalError dropped”。第一个 worker 恢复以后，写回抛出 `InternalError`，这时心跳已经报告租约丢了，于是走了 R3-F01 新加的分支。
  - 在 `d8c53594` 上三次都通过，日志是 “lease lost, result dropped (it raised InternalError)”。
- **复核（`fix-check-d8c53594/`，`fix-check.sh`，与上面同样的各项）：**
  - 本片、生成内容接口与数据库验收 163 个通过；跑 worker 的各个用例文件 1113 个通过；`tests/unit` 与 `tests/contract` 2052 个通过；
  - mypy 148 个文件没有问题；ruff、format（150 个文件）通过；
  - manifest（288）、reference（413）、design（50）、db（32）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败；
  - 跑完检出干净。
- **变异体（同一目录的 `mutants.log`，`t007s13-r4b/mutants-judged.py`）：** 只跑这次修复关系到的 7 个，按名字列出；其余的在 `fix-check-8e16fac8` 的判定照旧有效（这次的用例只比较得更多，代码只改了一句日志）。未变异的一次 94 个通过。6 个以断言杀死，1 个套不上：
  - 原先存活的第 1 轮那个：由 `test_an_attempt_that_raised_once_the_lease_was_lost_writes_nothing` 杀死（`[] == ['Drop']`）；
  - 原先无法判定的两个：分别由 `test_two_saves_of_the_same_markdown_each_get_a_version_of_their_own`、`test_a_save_rolled_back_after_its_markdown_job_was_queued_leaves_neither` 以断言杀死；
  - 用例改过、原先也靠它们杀死的本片两个（`no author`、`the given title not passed`）：照样杀死；
  - 第 3 轮那个删掉 worker 分支的：日志改了，套不上；它的移植（`mutants-t007s13-r3b.py`）杀死。

本轮手写的代码加 40 行、删 21 行，用例加 233 行、删 53 行（`git diff --numstat 05bee656..8e16fac8`，不含 ADR、docs/29 与 MANIFEST）；再修复的代码加 1 行、删 1 行，用例加 15 行、删 10 行（`8e16fac8..d8c53594`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
1b2adde13ae8bae1052b9de0b0e2441236f214caa6fa044206ded8bb7ece68bc  t007s13-r3/r3-review.json
8084613adc3d237d953c1d05b9911a101c5503590071973fe3b3cf283d825d9a  t007s13-r3/t007s13-r3.sh
c9204e23d2473cfe4b208fc2cbfa04a5fe2a2c03b38127a9aa295c01d167e8e8  t007-mutants/mutants-t007s13-r3.py
22f4b25f65683ada14550468fbbb7377b7249c5270f97219dcd82b2f02e1f4b2  t007-mutants/mutants-t007s13-r3b.py
ab20fd794aaeee8ae0f4ddd1a0d682bd411b1d042a5ad093a156157db5dce2ee  t007s13-r4/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r4/adr-checks/contract-adr.out
422f6c9e4c8bddc3581726d23d07374ab5ec76c49efbdc1f4228e2757d3e6459  t007s13-r4/adr-checks/contract-adr.result
f8332b5bfc5ceafc61d83b7b6f2e5f111b8e70a64478e6d7279c6210e637ea88  t007s13-r4/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r4/adr-checks/gen-docs.out
47dcc2be65309da5253a007ab2cc160fd28c038500e72643e3f3c3b5dfb9b5c5  t007s13-r4/adr-checks/gen-docs.result
2d31dce92d7e0aa88960e1761347fdbf5a516b319d3d3a53273920c098dd2224  t007s13-r4/adr-checks/head.txt
86782517c71dcea3def89f11abcc9b04bfc461af8defcebb11961abcabf0efb1  t007s13-r4/adr-checks/job-tests.out
9f6ae968b2a9bfd2209bebd4a5a0203bfa9fc3368c9d8cfab343f5ee6da831a7  t007s13-r4/adr-checks/job-tests.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r4/adr-checks/verify-db.out
01313f183868fb405993fd9c5de6f8432fa28bc2f9b405d7e9c967ae20ea9b7a  t007s13-r4/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r4/adr-checks/verify-design.out
ef5926b3d9f09787d91738b1baa63fe1533b7a778a1563424238177a3e2f5015  t007s13-r4/adr-checks/verify-design.result
c788923f1eb38c8105f2900b5ad5cac150e4dc2f847fe8f5d3a0bdf2db2de2fb  t007s13-r4/adr-checks/verify-docs.out
b3add54523c2c1b508f36c4dc4b15ce1422233411634b78024abb9310d3bd1ca  t007s13-r4/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r4/adr-checks/verify-manifest.out
ec23992deffd4a12565193aea0e5fd4b4a0488e996f21711f972f483c873e40c  t007s13-r4/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r4/adr-checks/verify-reference.out
13f1df4db32a22af1eebbba7294edfa4c28070a4e2ba31c4812fc63e2899bb7e  t007s13-r4/adr-checks/verify-reference.result
1e27767bfb80310f301dba4856f21c3034dcaefc5b89dcdeeb95a98ec74f7544  t007s13-r4/before.sh
e9f90b2abe6c7467c6f59e84a84d2391c3bd9a535b936367c85307ef17eea80a  t007s13-r4/before/exits.txt
d40877cb5c48c4803fc7483515ad996624037db13708a2503bbc4bba1f7e3dc5  t007s13-r4/before/new-tests-old-code.out
cd2d14f7d9ee34c32cff8a0b0a3edd178ae512ae3d360bd688841c614e00a0c6  t007s13-r4/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r4/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r4/fix-check-8e16fac8/contract-adr.out
77d6b251a2f038bf7b3062e122678dbc44dde12e9f871603b95ef0cbb5fb6f51  t007s13-r4/fix-check-8e16fac8/contract-adr.result
eee0923ec6c40d743509544a12359e28f961d6c2149d734fe99711c6300f1367  t007s13-r4/fix-check-8e16fac8/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r4/fix-check-8e16fac8/format.out
b3df633147ce7ca5962210425340918db93f870223fcab51da568788f5d706f4  t007s13-r4/fix-check-8e16fac8/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r4/fix-check-8e16fac8/gen-docs.out
ec990fe17d309485c7396d628aa34146994dd554563a90dbe8de6c4892173d4d  t007s13-r4/fix-check-8e16fac8/gen-docs.result
474b3aa74894c67235eaec3c3f540cbdd725dd71828b2d8001fb538105eb625a  t007s13-r4/fix-check-8e16fac8/head.txt
9c16723d1382a39e2c48df510cae7e90e4150948fcfc9d161d3030b5ce164acf  t007s13-r4/fix-check-8e16fac8/job-api-db-tests.out
2124f11c5951acb52831be2d790d2fefb272bc13225cf3322db68849dd07e69b  t007s13-r4/fix-check-8e16fac8/job-api-db-tests.result
5e0c0a8f4a6eac6c61c496fd74d7dbdfe3aa75587a74ebcde990df635c1e0455  t007s13-r4/fix-check-8e16fac8/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r4/fix-check-8e16fac8/mypy.out
39db1313e0dedfeeda7e7ebe2a347f54787111580cab8b2a7955832fe10a0040  t007s13-r4/fix-check-8e16fac8/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r4/fix-check-8e16fac8/ruff.out
2b71bc99da2d6013ebae13b1b8226c114106724101381278081f41c569212bcf  t007s13-r4/fix-check-8e16fac8/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r4/fix-check-8e16fac8/status-after.txt
f5869b5fc1967c1af5340c18e528685969a3733d6ed945d5604f3b874b46929f  t007s13-r4/fix-check-8e16fac8/unit-contract.out
1a678ec5918bb5a50815fb250d7b0daad3cb66e42c742425309ef044e70af84c  t007s13-r4/fix-check-8e16fac8/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r4/fix-check-8e16fac8/verify-db.out
a82d37284b9f0aedeae27c02a4f903ceb5daa97500a3aa8059b200d53a1c1f8e  t007s13-r4/fix-check-8e16fac8/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r4/fix-check-8e16fac8/verify-design.out
abff3ec0b4c511d2d644cbb8c65e77dfc5ae752892f1044236dd6d78cb803af3  t007s13-r4/fix-check-8e16fac8/verify-design.result
c5682465e28bbfff2b5018f5fa05f2068fb7baedb402be31be89757cd687d938  t007s13-r4/fix-check-8e16fac8/verify-docs.out
471e17cbe80bda9dc638279d7ca004b9414c53008d3a5d52cea281bc3547cc1c  t007s13-r4/fix-check-8e16fac8/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r4/fix-check-8e16fac8/verify-manifest.out
71b6889cf325fb21afcd306b7d600152ff4933f25f488e072b01cfd9c7b58d8d  t007s13-r4/fix-check-8e16fac8/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r4/fix-check-8e16fac8/verify-reference.out
6c1f3165c6d7080caa325e40cf1a14a42273d811015b24f25acb26fabd6be564  t007s13-r4/fix-check-8e16fac8/verify-reference.result
51f73061ffd78b419b7f43d76b0a5e38b69120e2ef4ad06bef4ceb21d101100e  t007s13-r4/fix-check-8e16fac8/worker-users.out
e44bfa016d10b59f4201cbc9ae8dc49510d32f495d5b438db25075858f7a2d5b  t007s13-r4/fix-check-8e16fac8/worker-users.result
f27c78470b0859e7f8e6ce9222100fe05aa90523cbde726ee71306909f209ecf  t007s13-r4/fix-check.sh
79b1a47cdd632228e09f3e9dbc026bde4cb047f9b1b66026a2f54eb80f576897  t007s13-r4/mutants-judged.py
63b7ecedabb149196bfda3f1a3b65dc39782ec8e9f20a7063a744197ea3aac4f  t007s13-r4/run-r4.out
83e59755beca68be283b8fd4606c2a82e6ac4ce53037a0748f593e3ceae339f5  t007s13-r4/run-r4.sh
2b4cd412d6ded6f83bb70b334dd45cb8185a6d60587a55c78792f0d964847f09  t007s13-r4/test_markdown_job.r3.py
8c3a4d94d5cb87cff4b921d07bc37c549cf1df30d1f03fc86f517a77e095efda  t007s13-r4b/before.sh
f104fd7a5b4b80e8652d0be107105f8d5cff2108c4ecb4e4d0d6900e8cd3dc6a  t007s13-r4b/before/exits.txt
be8995ee77fe7b9b6a5f2241861b0120b7c54495dcac4d4b664754f5831a513a  t007s13-r4b/before/new-tests-old-code.out
1928f81f1b49fdc0748d77cf03bc808dec77efdfbb3ce1832a3c0a548222a8bb  t007s13-r4b/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r4b/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r4b/fix-check-d8c53594/contract-adr.out
e92fafd59b344b20895c6a0a0f80428108f3429213a3dacbc49eba5276d795fc  t007s13-r4b/fix-check-d8c53594/contract-adr.result
e45dc28f60a41e18e5d3e58e63c5fb6777569051a6a19717b9e4a0b81738fdb1  t007s13-r4b/fix-check-d8c53594/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r4b/fix-check-d8c53594/format.out
e5b0ded767fa0b3282aa7b13e5a03c910e4374953862080aed9052e0635c98c5  t007s13-r4b/fix-check-d8c53594/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r4b/fix-check-d8c53594/gen-docs.out
47dcc2be65309da5253a007ab2cc160fd28c038500e72643e3f3c3b5dfb9b5c5  t007s13-r4b/fix-check-d8c53594/gen-docs.result
bdf93ca733c5b2cc07da70daed3ef1095908274c6b497a92fe9749c906a2464c  t007s13-r4b/fix-check-d8c53594/head.txt
c23892e6e7820ac35391024482d08ed4fef433b373e0aaf1c3185a4d853ec690  t007s13-r4b/fix-check-d8c53594/job-api-db-tests.out
47a6ba95d32054395813e77c65687c5a37ce810e4004f182b309c3db4c7ecfd0  t007s13-r4b/fix-check-d8c53594/job-api-db-tests.result
f13ffe2cbd5ab44e5cf2bb8496f29c376693c5830f9b93e2cfba921fd4085b6e  t007s13-r4b/fix-check-d8c53594/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r4b/fix-check-d8c53594/mypy.out
878f88a1a61e74387dd731583ed240d419a5a7fd827168dedacf00ce211c06c0  t007s13-r4b/fix-check-d8c53594/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r4b/fix-check-d8c53594/ruff.out
b63e31d05557903b2d33c8c6134e1fe57b9bb4c3b8681da83a666e9af08c5124  t007s13-r4b/fix-check-d8c53594/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r4b/fix-check-d8c53594/status-after.txt
7e683963e34fcf1fcb56ad2e4b00f012c3ff0d8ed977b8cf4d94447c1af01ffe  t007s13-r4b/fix-check-d8c53594/unit-contract.out
4231b13664e8050046f9d48ab5b420524f9c747929975f11194f69a54fc5c005  t007s13-r4b/fix-check-d8c53594/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r4b/fix-check-d8c53594/verify-db.out
a4d5a7128fe479af639a127541b7c5fdf612ae8b4a27fc5d43ae16d6055607da  t007s13-r4b/fix-check-d8c53594/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r4b/fix-check-d8c53594/verify-design.out
5e457514aa4cbb5fad428ce949c44eb51e4c2741b8d72b6f73d78a419d47fe3a  t007s13-r4b/fix-check-d8c53594/verify-design.result
8473a7c0f83ba36ff6f7cf147f8b81f1f042d47d26e67c415a5c7e700f505257  t007s13-r4b/fix-check-d8c53594/verify-docs.out
c2314d94807c03409c1a9385286fc48cd81839a0b87c3231e856dcf5544d8e47  t007s13-r4b/fix-check-d8c53594/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r4b/fix-check-d8c53594/verify-manifest.out
65fbbc264c1d16d8b4f7f993b2264b75b1e80518b3d6f57b4da9561f642d9fbc  t007s13-r4b/fix-check-d8c53594/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r4b/fix-check-d8c53594/verify-reference.out
3b8d1600eaa6470d026f0931dc46c6fd2e668a3dc3cc51de2f40aa20aed57a0b  t007s13-r4b/fix-check-d8c53594/verify-reference.result
ef42489fdb5385377ef5321ecbfdec8bf06684afd09e0817e461dc1405377ca4  t007s13-r4b/fix-check-d8c53594/worker-users.out
d93d5d7f113db89fefc06901fa90a359ed831d03251dffb7943a907ff95c9b2e  t007s13-r4b/fix-check-d8c53594/worker-users.result
bbde26178a870900b7b1af4fe760a7f85901b59a3d1342bbcfb69680f56aa470  t007s13-r4b/fix-check.sh
1d823cc5d89a3ff57ffb0e5973f8e02494b9a65e7a5441387349061565fbf57a  t007s13-r4b/mutants-judged.py
d773d4eee76392230e3be1684787d0d9fd7ed2ac933862a7f0f763f47974b489  t007s13-r4b/repro-8e16fac8/exits.txt
c4b4e02178be6ad9b88d0464a98940d28fb5ab1ff01b6bb28679dc72578688aa  t007s13-r4b/repro-8e16fac8/lines.txt
66123410828beb3fb0e04113eeae8724f867a2b5ec5efb02cdf17d75e9c3cbd5  t007s13-r4b/repro-8e16fac8/run-1.out
ffbd564c2bc509c6105841ffa6e3d0ec2a63ce5e05cd5fa5e6d6f8e888e38f7e  t007s13-r4b/repro-8e16fac8/run-1.result
9205d4e2518cef4a5937d7be9fbbebd2231e59cead19e3fc2f980f5bfeb541aa  t007s13-r4b/repro-8e16fac8/run-2.out
5c658bcfe2bf771ed2cd33a3483c16bba5be4783a1fcab86b4238606780c73b3  t007s13-r4b/repro-8e16fac8/run-2.result
577c0253bf706c8b302860680b4638268a00bb732a222b96d354c49655790275  t007s13-r4b/repro-8e16fac8/run-3.out
688ff9659612e88cb3eb4afe58299ba505c86f0461a8ebac8bfd46984e0d17df  t007s13-r4b/repro-8e16fac8/run-3.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r4b/repro-8e16fac8/status-after.txt
80521fb55645bca97e94570df9aa4bcac192b0d8cb20638a1743da421ba4ea85  t007s13-r4b/repro-d8c53594/exits.txt
969cce7eb5e10efc38ed9f49bba99e562b79b6d14f6c5355a84ae885468890da  t007s13-r4b/repro-d8c53594/lines.txt
ef675f0f01b477cb385c37cea10682f026dd41fbff108f03fbf15d476016d560  t007s13-r4b/repro-d8c53594/run-1.out
c6df739cca2c419e1666e6c876272868f36329fcc02bed8b1a6be144269065a0  t007s13-r4b/repro-d8c53594/run-1.result
67c2ee87516f0cf69b6d30830da85dadc1b97eb98830cdbc87a35f13519fd3df  t007s13-r4b/repro-d8c53594/run-2.out
703fe8bc322d09f3dbaf2a598578d721f6f47b952a0270446d959848965037be  t007s13-r4b/repro-d8c53594/run-2.result
c1c5728b5c2060c85504367d729440c81e93b33906566835ee6bdad27e3a9ca9  t007s13-r4b/repro-d8c53594/run-3.out
ec9ef79d0741c6288322b2e42cbd1231090080f7e10c542840e9e666991a97e0  t007s13-r4b/repro-d8c53594/run-3.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r4b/repro-d8c53594/status-after.txt
18807be07a3c78c73c1d947a88e004cfbbe7fffe68366efe5c6d773ecd7789c8  t007s13-r4b/repro.sh
ec7e88bdc6b378589b30056c6429ee9b0cdb91c9839ac39914562e72de74b53f  t007s13-r4b/run-r4b.out
6faeb0a231ce1e64f88b1f5f8991c06d33c1be676993d0d4b9879268c17130a7  t007s13-r4b/run-r4b.sh
de8df8fe746ed85a99a7bb5fd1dce1275dd940f0ef020ab5a9c819229974142f  t007s13-r4b/test_markdown_job.r3b.py
```

## 审核第 4 轮：1 高 6 中；7 条都成立并修复（2026-12-19）

审核范围 `c593eda0..ad86beec`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r5/r4-review.json`，启动脚本 `t007s13-r5/t007s13-r4.sh`）。高、中级合计四轮依次是 12、7、6、7 条：第 4 轮没有减少，是第一次不减少。第 5 轮如果仍不少于 7 条，就按规则停审，只对修复差异做一次收口复核。

**R4-F01｜心跳报告租约丢了以后，worker 仍可能开始记失败（高）。**
- **核实：异常这条路成立。** 第 3 轮在 `worker._write_back` 加的检查，排在记异常的日志（`log.warning`）和最后的检查（`last()`）前面。日志可能阻塞，这期间心跳报告租约丢了，worker 照样开始 `jobs.fail`；数据库仍承认这份租约时，最后一次尝试会把文章记成失败。
- **处理函数返回的 Fail、Retry：不改。** `markdowning.run` 最后一步看过 `lost`。此后到开始 `jobs.fail`，worker 只看 `_Fatal`、判断类型、算时限，不记日志、不连数据库，没有会等待的事。开始以后由数据库的围栏把关，这是 ADR-058 写明的代价。这一点写进了 ADR-066。
- **修复：** `lost` 改到最后看：记下异常的日志、做完 `last()` 以后，紧接着才开始 `jobs.fail`，中间没有会等待的操作。
- **用例：** 新的 `test_a_lease_lost_while_the_worker_logs_the_attempt_s_error_writes_nothing`。worker 记 “handler raised” 那条日志时，设上它自己的 `lost`。断言：记下的异常是 `['OSError']`；任务是 `('running', 3, None)`；文章整行不变。

**R4-F02｜取消锁等待的用例，在取消根本没生效时也能通过（中）。**
- **核实：成立。** 两组用例都没看 `pg_cancel_backend` 的结果，也没在持锁的事务里确认后台调用已经结束。取消落空时，事务结束会放开行锁，写回随后照样看到租约丢了，断言仍然成立。
- **用例：**
  - 两组用例都改成在持锁的事务里取消：断言取消的结果是 `[(True,)]`，后台线程已经结束。
  - 新的 `sqlstate_behind` 读出写回背后的数据库错误：等到锁的一种是 `None`，被取消的一种是 `57014`。最后一次尝试的用例同样记下写回抛出的异常与 SQLSTATE（`[("LeaseLost", "57014"), …]`）。

**R4-F03｜转换成功的用例没守住文章的隐私策略和回收站状态（中）。**
- **核实：成立。** 成功的用例只看 `article_of` 返回的几列。如果把版本设为当前版本时，顺带重置了 `ai_policy` 或把文章移出回收站，断言照样通过。
- **用例：** 新的 `test_the_conversion_changes_only_the_article_s_body`，分四种：原样存入、引用资源（`disabled`）、只在本地（`local_only`）、在回收站里。用 `whole()` 比较转换前后的整行：变了的列只能是 `current_version_id`、`processing_state`、`revision`、`updated_at`，处理状态是 `ready`。

**R4-F04｜原件哈希和转换输入的断言，分不出空白被归一化（中）。**
- **核实：成立。** 核对去重键和 `source_hash` 的用例，都用同一份首尾没有空白的 `MARKDOWN`。哈希改成对 `strip()` 以后的文本算，期望值不变。
- **用例：** 新的 `test_the_markdown_is_taken_as_it_was_written`，原件是 `AS_WRITTEN`：带缩进的代码、行尾空格、CRLF、末尾换行。按原样字符串另算 SHA-256，核对以下几项：
  - 去重键与 `source_hash`；
  - 交给子进程的 Markdown（包一层 `sandbox.run` 记下）；
  - 留下的原件；
  - 版本的块：`[("code", "缩进的代码\n"), ("paragraph", "正文行尾有空格\n第二行")]`。

**R4-F05｜抓取时刻的用例分不清存入时刻和处理时刻（中）。**
- **核实：成立。** 存入、排队、转换连着跑，常落在同一秒。如果查询误用 `updated_at`，或转换时取当前时刻，断言多半照样通过。
- **用例：** 主用例在运行以前，把这次存入的 `created_at` 改成 `2001-02-03 04:05:06.789+00`，按字面值断言 `captured_at` 是 `2001-02-03T04:05:06Z`。ADR-066 写明，来源的抓取时刻取存入记录的 `created_at`。

**R4-F06｜子进程错误的重试分类没有逐项覆盖（中）。**
- **核实：成立。** 直接走 `sandbox.Failed` 的用例只有超时和 `AST_LIMIT_EXCEEDED`。把 `PARSER_CRASHED`、`PARSER_OUTPUT` 或 `MARKDOWN_INPUT` 加进 `RETRIED`，没有用例能发现。
- **用例：** 新的 `test_a_child_s_failure_other_than_its_time_fails_the_job_at_once`，分四种（`PARSER_CRASHED`、`PARSER_OUTPUT`、`MARKDOWN_INPUT`、`AST_LIMIT_EXCEEDED`）。每种注入一次 `sandbox.Failed`，经真实的 worker 和 PostgreSQL 写回。断言：第一次尝试就 `failed_for_good`，错误码原样，原件还在。

**R4-F07｜模块导入的验收没给每个模块一个新的解释器（中）。**
- **核实：成立。** 用例只起一个 Python，逐次删掉 `sys.modules` 里的 `app.*`，别的模块加载过的第三方库仍在。
- **用例：** 重写 `tests/unit/test_imports.py`。每个模块一个子进程（时限 120 秒，最多 4 个并行），收集失败的模块和错误。断言模块数多于 50，失败的清单为空。

**跟进（不在本片的修复范围）：**
- 第 11 片 ADR-064 第 2 条的标题说法（“补上资源的标题”）：ADR-066 已经说明取正文的第一行。第 11 片已经审完（终版 `1703922f`），不为这一句再改它。合入以后如果要统一说法，另走合同流程。
- `keeps_outcome` 的再写一次，排在 `lost` 检查前面：markdown 任务不用这条路。用这条路的任务，第二次写回仍在锁下做最后的检查，也仍有数据库的围栏。要不要也先看 `lost`，留给用它的那一片复核时定。
- 第 5 片的 `test_an_attempt_that_raised_once_the_lease_was_lost_writes_nothing` 只看数据库的结果：留给第 5 片复核时补上直接的断言（第 13 片的同名用例已经断言返回 `Drop`）。

**合同（`045e1c25`）：**
- ADR-066 的租约一条：写进 R4-F01 的检查位置，以及 Fail、Retry 那半边的说法（见上）。
- 来源一条：`captured_at` 取存入记录的 `created_at`。
- 验收：写进 R4-F01 到 R4-F07 的用例。
- docs/29 同一行同步，并更新 `MANIFEST.json`。
- 提交以前在工作区跑各档（`t007s13-r5/adr-checks/`，脚本 `adr-checks.sh`）：manifest（288 个文件）、reference（413）、design（50）、db（32）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败。本片的用例文件连同导入用例在工作区 104 个通过。

**代码与用例（`f0182666`）：** `backend/app/worker.py`（R4-F01），`tests/security/test_markdown_job.py`、`tests/unit/test_imports.py`。

**修复以前**（`t007s13-r5/before/`，脚本 `before.sh`，由 `run-r5.sh` 调用，2026-12-19 UTC）：
- **新用例跑旧代码：** 在 `ad86beec`（第 4 轮审到的代码）上换上 `f0182666` 的两个用例文件（`test_markdown_job.r4.py`、`test_imports.r4.py`）。结果 1 个失败、103 个通过，退出码 1。失败的正是 R4-F01 代码修复的那个用例，以断言失败：任务成了 `('failed', 3, 'handler_error')`，应为 `('running', 3, None)`。其余 6 条只改用例，在旧代码上通过，它们的作用由下面的变异体说明。
- **本轮变异体跑旧用例**（`mutants.log`，`mutants-judged-before.py`，只跑本轮的列表 `mutants-t007s13-r4.py`，14 个）：未变异时 94 个通过。
  - 11 个存活，就是本轮几条用例缺口：隐私策略、回收站、哈希裁剪、子进程收到裁剪或换成 LF 的文本、取 `updated_at`、三种错误码被重试、取消从没发出、模块借用别的模块加载的库。
  - 1 个以断言杀死：“取转换时的当前时刻”。这次存入和转换碰巧不在同一秒；落在同一秒时旧用例分不出来，这正是 R4-F05 的理由。
  - 2 个不适用：两个 worker 的变异体套的是修复以后的代码行。

**修复以后的检查**（`t007s13-r5/fix-check-f0182666/`，脚本 `fix-check.sh`；一次一项，每项在限内存的 systemd 作用域里，检出在 `f0182666`，2026-12-19 13:12–14:08 UTC）：
- 本片的用例、生成内容接口的用例和数据库验收：173 个通过。
- 跑 worker 的各个用例文件（`worker.py` 改了）：1113 个通过。
- `tests/unit` 与 `tests/contract`：2052 个通过。
- **mypy 失败：** `tests/security/test_markdown_job.py` 两处报 `func-returns-value`。R4-F02 的两组用例把 `Thread.join(10)` 的返回值放进元组比较，而它只会返回 `None`。这是提交以前漏跑 mypy。见下文“修复复核”。
- ruff、format（150 个文件）通过。
- manifest（288）、reference（413）、design（50）、db（32）PASS；`gen_docs.py --check` 一致；`check_contract_adr.py` 通过。docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权内容与 origin/main 不同，要先合入 main）。
- 批次结束时检出仍然干净。

**变异体**（同一目录的 `mutants.log`，`mutants-judged.py`，按所有者 2026-12-18 的规则判定）：
- 范围：本轮的列表 14 个整份跑，以前各列表里被本轮改过的用例杀死过的 20 个按名字跑，共 34 个。其余的在 `fix-check-8e16fac8` 和 `t007s13-r4b` 的判定照旧有效：本轮代码只挪了 worker 里一处检查的位置。
- 未变异时 104 个用例都通过。
- 结果：32 个以断言杀死，2 个不适用。不适用的是第 3 轮删掉 worker 这一分支的变异体和它的移植：R4-F01 把那几行挪了位置，套不上。本轮列表里的再移植已杀死。
- 旧用例上存活的 11 个，现在都由对应的新用例以断言杀死。

**修复复核发现的问题与再修复（`c49dc391`）。** mypy 的两处是本轮修复带出来的，只动用例：
- `join(10)` 单独一行，不再比较它的返回值。
- 取消的结果和线程是否结束照旧比较：在持锁的事务里断言 `([(True,)], False)`；最后一次尝试的用例断言 `[("LeaseLost", "57014"), ([(True,)], False)]`。
- 断言的内容没有变：去掉的那一项恒为 `None`。

**再修复的证据（`t007s13-r5b/`，脚本 `check.sh`，每步一个有内存上限的作用域，检出在 `c49dc391`）：**
2026-12-19 14:10–14:20 UTC。
- 本片的用例、生成内容接口的用例和数据库验收：173 个通过。
- mypy 148 个文件没有问题；ruff、format（150 个文件）通过。
- **变异体**（`check-c49dc391/mutants.log`，`t007s13-r5b/mutants-judged.py`）：只跑在 `fix-check-f0182666` 里由改过的这两个用例杀死的 6 个，按名字列出；其余的判定照旧有效，因为这次只改了这两个用例里恒为 `None` 的一项。未变异时 104 个用例通过，6 个都以断言杀死。其中“取消从没发出”的失败是 `([(False,)], True) == ([(True,)], False)`：取消落空，线程也没结束。
- `fix-check-f0182666` 的其余各项（跑 worker 的各用例文件、`tests/unit` 与 `tests/contract`、各档规格、`gen_docs.py --check`、`check_contract_adr.py`）照旧有效：`c49dc391` 只改了 `tests/security/test_markdown_job.py`，这个文件不在那几项里。
- 跑完检出干净。

本轮手写的代码加 6 行、删 5 行，用例加 166 行、删 31 行（`git diff --numstat ad86beec..c49dc391 -- backend tests`，不含 ADR、docs/29 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
b56ff25de74d2ce87dc255593bfce12232206c6a8c8fdc33e36713b151f8dce7  t007s13-r5/r4-review.json
07a4a6e2c3b657fda8d1d02fcdc74cb679ad6209cacba5c154afc3294c7b55f0  t007s13-r5/t007s13-r4.sh
5bdcf77f2a7e3279f3de34ef31373807c018638af686f99e2993c671442417cf  t007-mutants/mutants-t007s13-r4.py
c6814549990a7ca26050e62fdd32f0bb51de4bd21bf817f913862315a8c63f57  t007s13-r5/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r5/adr-checks/contract-adr.out
923a97ef34ddd6baeddcac56d20267396a6ab4a35c85cfd4b5fbac721d268acb  t007s13-r5/adr-checks/contract-adr.result
df935d1e05306029645fccca43eb413d1cfd9fe155a81d2fa560fea80bc1d924  t007s13-r5/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r5/adr-checks/gen-docs.out
9826ad57e8fab213d82e845f5a7464902f4c4fc2e9d1d6cddcb9a58dfb95116c  t007s13-r5/adr-checks/gen-docs.result
267a4d67302c328dc57bdd2324462699b2b8c9c6202672b75a2aaa3e46b2b460  t007s13-r5/adr-checks/head.txt
7653496c0899882e9c8741ed9cc8f43160930b17fd89730086fd042379c8c46d  t007s13-r5/adr-checks/job-tests.out
517df3f255fdbb98068a62bcc06e4182bf6ebb8682308df9c630f65ae992e32b  t007s13-r5/adr-checks/job-tests.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r5/adr-checks/verify-db.out
a3b16368b6bcd9402d0972f9333e541d9a9ed1db90d7acf5589a4efed8bacc88  t007s13-r5/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r5/adr-checks/verify-design.out
dd3359bee422a8278aac8248b76fbaa361af989f0e114eb07df4bcf6e1af7da2  t007s13-r5/adr-checks/verify-design.result
284566c0feb293252aa89b62e64e48bfda60f92428e6369afb479f5c0eb63cba  t007s13-r5/adr-checks/verify-docs.out
07555563f6b1f79873960e9be3ca7c2120049e0a361325b29f5ebbad2c2ed8f4  t007s13-r5/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r5/adr-checks/verify-manifest.out
7c259a4b50c44a8efcea8a5fbeff04ba896a0af52b347fc182c5012600c760c8  t007s13-r5/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r5/adr-checks/verify-reference.out
9463bcc856abc32f53c0bb73f3499d6600071c9ce327bb91dd343792f9175500  t007s13-r5/adr-checks/verify-reference.result
71b4475b083a555bb12b2179b8a2f06ad536227e85aae662e028c1e601f4ffc7  t007s13-r5/before.sh
3f1ff37b5f3e5c2a04d46851e0a608e4bda9e7df80589e12a035498599211345  t007s13-r5/before/exits.txt
d7eba02bb83919e1e7ce471998f7d8b9f4cafa9442305fd86013bb9cb64c2dc2  t007s13-r5/before/mutants.log
37d6b48b503eb1cb039ddca92aeecf6edfec93c98a40ae11dc975fe35e81c1eb  t007s13-r5/before/new-tests-old-code.out
e6167b7bf8f22e374fe703ac6d5b7ca7ecbbbf05e13cd4fb71b20c9b16ffc239  t007s13-r5/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r5/before/status-after-mutants.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r5/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r5/fix-check-f0182666/contract-adr.out
3d18a7e0689ae3cade237b113f6c9a31d83384060704537d612ac57659327f62  t007s13-r5/fix-check-f0182666/contract-adr.result
ff7a4b6434ebe8611c088c372a365d0a9d96d484824bfe6e9376b99b617be5ed  t007s13-r5/fix-check-f0182666/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r5/fix-check-f0182666/format.out
e7916dc88335c05aab86b6fe7522d3c7dfffd1dbcb6130b0495c69b99e9e0bbd  t007s13-r5/fix-check-f0182666/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r5/fix-check-f0182666/gen-docs.out
675c337a1d2101b17b140eb253080932074e7a8177fdf52029e63951d1f990a5  t007s13-r5/fix-check-f0182666/gen-docs.result
bb27cf8a8a72f9b1aa3e62c63b43329c5bf7265c9d0f1a1d1c74d413475eaa20  t007s13-r5/fix-check-f0182666/head.txt
a513ad22d802aa7d7606ae089257382a314220496768e60ca3c7ef4d105c330e  t007s13-r5/fix-check-f0182666/job-api-db-tests.out
9a53c0d291f55ec8cb800cf337812a06f5d31ff759c73bfe6d6012f05d072771  t007s13-r5/fix-check-f0182666/job-api-db-tests.result
956338c6db2fe9742dd728bfaa67d14b94b29e798ee2d68227b5b921ef221a3c  t007s13-r5/fix-check-f0182666/mutants.log
23a076e4892b38e9b858ef6d7bfc8a367c71ec329edb9095ec926c6554a4625d  t007s13-r5/fix-check-f0182666/mypy.out
37980ba18fa245c9aab4f075611ed32249562383b9a3e7736aa2dd08765cb651  t007s13-r5/fix-check-f0182666/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r5/fix-check-f0182666/ruff.out
38c9e2ac40693b78807d0348b27f8709999ef3c6319291bcad4c11d4c1e3faa3  t007s13-r5/fix-check-f0182666/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r5/fix-check-f0182666/status-after.txt
c06aa130b57e27a3c49c96743a85176a1df7a13feb45c03bcd967993ed486264  t007s13-r5/fix-check-f0182666/unit-contract.out
b3701d508a9e0278dff3b90c1e3d640ef167b878fe7729c5ebdd88dc6b7b6a57  t007s13-r5/fix-check-f0182666/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r5/fix-check-f0182666/verify-db.out
ededacefb9c659c28bc2a11b3c3d31d962c81901977a9de2dc113e9c18b6766e  t007s13-r5/fix-check-f0182666/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r5/fix-check-f0182666/verify-design.out
7aea29a46ea869a0f8c1b7b334a75d67854b467080a4d79b893501a5d8e70ce7  t007s13-r5/fix-check-f0182666/verify-design.result
16d56928b2f69befcece0fb36c9c964148dacef2c8cd7f8d30c8ae41fc07a0be  t007s13-r5/fix-check-f0182666/verify-docs.out
e73c7058ce7d752e51f551f7c1f8d3d50c8a5e7a03bfde327794b9182ef8361e  t007s13-r5/fix-check-f0182666/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r5/fix-check-f0182666/verify-manifest.out
98ba364db4232201069cf9dd5dca28a70636b7a9fcc44ab0a1562e037e41a0a3  t007s13-r5/fix-check-f0182666/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r5/fix-check-f0182666/verify-reference.out
4e1e7073a863d8ff0345dc6350601b93439996c0f84c81918d677af3d1f961e1  t007s13-r5/fix-check-f0182666/verify-reference.result
4a0b5b331902ed0d10fa8bc7b802012fe937fce31cfaf0e1ac2eb05459b54c9e  t007s13-r5/fix-check-f0182666/worker-users.out
63800518c1ceae594f78b3f1605ee2eeb08ccfc6c6f8ee433fc0223d4ba3d885  t007s13-r5/fix-check-f0182666/worker-users.result
cb4c90ac39761cbe2b08e09a1b04289abc57fbd33796711bc28df1272ce64952  t007s13-r5/fix-check.sh
48cc7b028ea0ba395ac0b289531440b8d8400a2574a15b4fa1962d56d4287979  t007s13-r5/mutants-judged-before.py
3ff22ad0c96716ba77e2fd71b6a9664d06dbb325b8ddd3ebc4496cd9aa0c2a7c  t007s13-r5/mutants-judged.py
63b7ecedabb149196bfda3f1a3b65dc39782ec8e9f20a7063a744197ea3aac4f  t007s13-r5/run-r5.out
25638410d586139fa3c70f2cb518dc707652951ff3ee4eeeab8abbee7dc37093  t007s13-r5/run-r5.sh
9c2bde0e2234ca03876a6168ce6397eb97b8923f758858a46def7f1f58fb7a9f  t007s13-r5/test_imports.r4.py
2780eb1a0ead7b41d1262fade0d9e7e122f85814cc1043f3ca42dfc279779b2d  t007s13-r5/test_markdown_job.r4.py
10c999d2cec44ab419074f7bbc20e450bee31cb669ce0895f1dad1306f0a3f6f  t007s13-r5b/check-c49dc391/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r5b/check-c49dc391/format.out
10f9826957cf78dd5e5205fb18d44830320bda6d72d45fef36f40d3059979be9  t007s13-r5b/check-c49dc391/format.result
608e40939d8ef632b88a9328b8baa70474a9a7d4783f41f988ff62196e40ba61  t007s13-r5b/check-c49dc391/head.txt
2e1f27c29fdc2c04eb9d682c9017950a2b0e100232d06df73aba4600c01afcf5  t007s13-r5b/check-c49dc391/job-api-db-tests.out
a66fc4d7e88ca34abc17f963e15548f7b26ba3e25c1ec4182f28e8e42bdc897e  t007s13-r5b/check-c49dc391/job-api-db-tests.result
51d73da813b36a0e9d2507394a7d48a00f38f81413733e0aefcc98150a7bea82  t007s13-r5b/check-c49dc391/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r5b/check-c49dc391/mypy.out
557ac3a0574650b69d35345f994150f086c2327e4c47fb801e93e915524d90b1  t007s13-r5b/check-c49dc391/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r5b/check-c49dc391/ruff.out
7e589283e2f7851993c01ad90b01d0f6b9388d19c1c7c856c0dc908bd38ecfca  t007s13-r5b/check-c49dc391/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r5b/check-c49dc391/status-after.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r5b/check.out
3557d3c7ba02655d9729edfc0ded025c329b46760c3f2588cbae03b395a6765f  t007s13-r5b/check.sh
602a24200b8b6ff07c4bda3e55013055991999368dd8b26ad34ff4e1bbff880e  t007s13-r5b/mutants-judged.py
```

## 审核第 5 轮：0 高 5 中；5 条都成立并修复，都是用例缺口（2026-12-19）

审核范围 `c593eda0..193b13c6`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r6/r5-review.json`，启动脚本 `t007s13-r6/t007s13-r5.sh`）。高、中级合计五轮依次是 12、7、6、7、5 条：第 5 轮比第 4 轮少，继续审第 6 轮。审核没有发现新的产品缺陷；本轮不改代码，只改用例和 ADR-066 的验收。

**R5-F01｜三个读阶段的租约丢失用例，事件都在第一次查询以前设（中）。**
- **核实：成立。** 读文章、读存入、用已有版本这三种，都在 `_scope` 里设 `lost`，早于 `READ`、`SAVE`、`SAME_VERSION`。一种只在设好工作区以后看一次租约、随后把读到的结果直接返回的写法，这个用例也能通过。现在的代码在 `markdowning.run` 的最后一步看租约，读完以后丢的也能看到，所以不是产品缺陷。
- **用例：** `test_a_lease_lost_anywhere_in_the_attempt_writes_nothing` 改用引擎的 `after_cursor_execute` 事件：按语句里的一段 SQL（`READS`）认出这一种要读的语句，它执行完以后才设 `lost`。断言这条语句确实执行了（`seen == [where]`），尝试返回 `Drop`，版本与文章整行照旧。核对回答那一种不变（在 `document` 里设）。

**R5-F02｜代码保真的用例没核对入库的 `raw_code`（中）。**
- **核实：成立。** 用例只比较块的类型和文字；原件里四个前导空格正好全是缩进代码块的标记，代码自己没有要保留的缩进。写版本时单独裁剪或丢掉 `raw_code`，断言看不出来。另外，没有写出版本时，用例先解包，抛的是 `ValueError`，不算以断言杀死。
- **用例：** `AS_WRITTEN` 改成代码自己带缩进、行尾两个空格、中间一个空行（另有 CRLF、末尾换行与正文的行尾空格）。`test_the_markdown_is_taken_as_it_was_written` 先断言只有一个版本，来源哈希是原样的 SHA-256。再逐字比较入库各块的类型、文字与 `attrs`：代码块的文字与 `raw_code` 都是 `CODE`（`"def 函数():  \n    return 1\n\n# 空行以后\n"`）。最后断言读回的文档通过 `canonical.checked`，`canonical.document_hash` 与版本的 `content_hash` 相同。

**R5-F03｜管理员重试的用例，在转换失败以后才取回执的基线（中）。**
- **核实：成立。** 失败到底以后才读回执。`_failed` 如果把原本成功的项改成失败，基线里已经是错的，重试成功以后比较照样相等。
- **用例：** `test_an_administrator_s_retry_of_a_failed_conversion_makes_the_article_ready` 先跑完存入（`run(converts_run=0)`），取回执，断言它是 `completed`、项 `succeeded`。随后在三个时点与它比较：失败到底以后（连同 `refreshResource` 的 409）、管理员重试排上以后（任务 `queued`）、重试成功以后。

**R5-F04｜标题的用例分不出存入的标题和文章的标题，也没有嵌套块的回退（中）。**
- **核实：成立。** 用例里文章的标题始终与存入的相同，回退的文字都在顶层的块里。转换改用文章当前的标题，或 `_title` 只看顶层的块，期望值都不变。
- **用例：**
  - `test_the_version_s_title` 加两种：没有标题、第一个有字的块在引用里，或是列表的一项，后面另有顶层的段落。版本的标题取引用、列表里的那一行。
  - 新的 `test_the_version_takes_the_save_s_title_not_the_article_s_as_edited`：存入以后、转换以前把文章的标题改掉。版本的标题仍是存入的，文章 `ready`，留着改过的标题。

**R5-F05｜超时重试的用例没核对退避时间和重试期间的文章（中）。**
- **核实：成立。** 用例只看第一次的任务状态和最后的结果，每次重试以前直接把 `next_run_at` 改到现在。处理函数如果返回带一小时 `after` 的 `Retry`，用例照样通过。
- **用例：** `test_a_child_out_of_time_is_tried_again_then_fails` 每次只跑一次转换。第一次、第二次以后各断言任务是 `retry_wait`、尝试次数、`PARSER_TIMEOUT`、`next_run_at - updated_at` 四舍五入是 30 秒、60 秒（`jobs.backoff`）、文章仍是 `partial`、没有版本。第三次以后失败到底。

**跟进（不在本片的修复范围）：**
- 第 11 片 ADR-064 第 2 条的标题说法，与第 4 轮的跟进相同：ADR-066 已经说明取正文的第一行。合入以后如果要统一说法，另走合同流程。
- 第 14 片 ADR-067 已改为由迁移 0002 补排旧文章的任务。第 13 片合入第 14 片时，ADR-066 第 5 条的旧说法由 ADR-067 第 2 条改写（第 14 片已写明），合并时照它处理。

**合同（`280a1311`）：** ADR-066 的验收写进 R5-F01 到 R5-F05 的用例，并更新 `MANIFEST.json`。决定与代价没有改，docs/29 不变。提交以前在工作区跑各档（`t007s13-r6/adr-checks/`，脚本 `adr-checks.sh`）：
- manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；
- `gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败；
- 本片的用例文件连同导入用例 107 个通过。

**用例（`5efd11a4`）：** 只有 `tests/security/test_markdown_job.py`。

**变异体清单（`t007-mutants/mutants-t007s13-r5.py`，7 个）。** 每个去掉或削弱一条本轮用例要守住的规则。其中两个要同时改两处：R5-F01 的“只在开始读时看一次租约、读到的结果不再看”，R5-F04 的“交给子进程的是文章现在的标题”。判定脚本（`t007s13-r6/mutants-judged.py`）因此改为：每一处都恰好出现一次才整个套上，否则算不适用。失败原因从截到 600 字改为截到 4000 字。以前的截断会丢掉一部分失败用例的名字。

**修复以前**（`t007s13-r6/before/`，脚本 `before.sh`，由 `run-r6.sh` 调用）：
- 修复以前的用例连同导入用例 104 个，未变异时全过。
- 7 个变异体里 6 个存活：R5-F02 两个（行尾空格裁掉、`raw_code` 没写成 `raw_code`）、R5-F03 一个（失败到底时把存入的项也改成失败）、R5-F04 两个（文章现在的标题、只在顶层的块里找）、R5-F05 一个（超时一小时以后才重试）。旧用例确实护不住这些规则。
- R5-F01 的变异体在旧用例上被断言杀死，杀死它的是 `test_a_lease_lost_while_the_child_failed_writes_nothing` 的两种：`AST_LIMIT_EXCEEDED` 得到 `Fail`，`PARSER_TIMEOUT` 得到 `Retry`，都期望 `Drop`。原因是这个变异体去掉了 `run` 最后一步的检查，却只在开始读时和转换成功以后补看，子进程失败以后的结果也一起漏看了。旧用例是从子进程失败那里杀死它的，证明不了读阶段的缺口。
- 所以补了一个只漏读阶段的变异体（`t007-mutants/mutants-t007s13-r5b.py`，改四处）：去掉 `run` 最后一步的检查；设好工作区以后看一次租约；子进程失败、回答不可信、转换成功这三处返回以前都看租约。这样只有三次读提前返回的结果（文章不要正文、存入没有 Markdown、已有版本）不再看租约。它在 `t007s13-r6b/` 里判定，脚本 `r5b.sh`，判定脚本 `mutants-judged-r5b.py`，判定规则与 `mutants-judged.py` 相同：
  - 修复以前（`before/`，检出在 `193b13c6`）：未变异时 104 个全过，变异以后 104 个全过，**存活**；
  - 修复以后（`after/`，检出在 `5efd11a4`）：未变异时 107 个全过；变异以后只有 `test_a_lease_lost_anywhere_in_the_attempt_writes_nothing` 的三种以断言失败（读文章、用已有版本得到 `Done`，读存入得到 `Fail`，都期望 `Drop`），**杀死**。
- 两次检出前后都干净。

**修复以后的检查**（`t007s13-r6/fix-check-5efd11a4/`，脚本 `fix-check.sh`；一次一项，每项在限内存的 systemd 作用域里，检出在 `5efd11a4`）：
- 本片用例连同生成内容接口、数据库实测与导入用例：176 个通过（`job-api-db-tests`，上一轮 173 个，本轮加了标题的两种与存入标题的一个）。
- 单元与合同用例 2052 个通过。
- `mypy` 148 个源文件没有问题；`ruff check backend tests` 通过；`ruff format --check backend tests` 150 个文件不用改。
- 规格校验：manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；`gen_docs.py --check` 一致；`check_contract_adr.py` 通过。
- docs 档 550 个通过、1 个失败。失败的是已知的 `test_checkpoints_and_agent_state`：分支上的授权内容与 `origin/main`（`429d7e3e`）不同，要合入 main 才过，与本轮无关。
- 变异体 45 个全部以断言杀死（`mutants.log`，未变异时 107 个全过）：本轮 7 个，加以前清单的 38 个。38 个里有 15 个以前是被本轮改过的用例杀死的；另外 23 个以前的失败原因被截到 600 字，看不全是哪些用例杀死的，这次按 4000 字重跑。R5-F01 的变异体在这里被五个用例杀死：子进程失败时丢租约的两种，以及读阶段的三种。
- 每项的退出码与内存峰值记在 `exits.txt`，没有一项被 OOM 杀掉；检查以后检出干净。
- worker 的其他用例文件（1113 个）没有重跑：本轮没改代码，这些文件也没改，沿用 `t007s13-r5/fix-check-f0182666` 的结果。

本轮手写的用例加 98 行、删 24 行，代码不变（`git diff --numstat 193b13c6..5efd11a4`，不含 ADR 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
bb09c3807e548328a9fc7e89c201d5200d512a237440aa58d7a956440bd8791b  t007-mutants/mutants-t007s13-r5.py
d5d10034e7159c8f7d52de30ecb1d9872843eac2137a72c526ca58721a0b2b7e  t007-mutants/mutants-t007s13-r5b.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r6/adr-checks.out
a083d0e1d758661d1d19934f7e598cf97980fd3b3b75382b1fa146ae74038575  t007s13-r6/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r6/adr-checks/contract-adr.out
56b9717525a6a2a29525894e944316e4ac53b88674b66f15f4e26266305fe9a4  t007s13-r6/adr-checks/contract-adr.result
1db17130319f0e707ceec77e08434803b562784966310082ff1985a3476c4f70  t007s13-r6/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r6/adr-checks/gen-docs.out
6210151eba8eaafa0788c9bdad5157e9c8dcf61b78e02796a6ae5b5051d1a58f  t007s13-r6/adr-checks/gen-docs.result
9236ff6e3b2f123279d94140ed7f9a2400d086837067e3e210d3519989352a5d  t007s13-r6/adr-checks/head.txt
a62dd16dfafed8f4cd6fcd0a6162d093d2f323d36d0c33d8723309122f0c9658  t007s13-r6/adr-checks/job-tests.out
1e292621a1d97a8639d94b43e2f99d1f784da95d89171519694fd065f82fe406  t007s13-r6/adr-checks/job-tests.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r6/adr-checks/verify-db.out
6da9e1bd413d44efcb3ef3ac15732878196f7fe794cfcc80609859f2a610a910  t007s13-r6/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r6/adr-checks/verify-design.out
f26e1aa040334539559ea2387a9322a0218a2b0e2bff953bb40e8ad645c1f7bc  t007s13-r6/adr-checks/verify-design.result
fc3d17f72f0787eadf7b129b5f26dbc3fdd77c10545a5985da340a34647c903c  t007s13-r6/adr-checks/verify-docs.out
5e01d9bee39966bf766a6aae62d39b28c081b24c2bcdc38fcdc357719a89c4c8  t007s13-r6/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r6/adr-checks/verify-manifest.out
806ef671fa873553830dd05177a816ab4866a03be994e75ada83dbda7def3a2d  t007s13-r6/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r6/adr-checks/verify-reference.out
8e9bc26b173cf3a34b680d67b6a293128445e570b7b47601ef7e4d8651cf5ed8  t007s13-r6/adr-checks/verify-reference.result
06b7a2713e0cb3889fbc5239ce45500adc19fe05b4dd805bb745a72870b7152b  t007s13-r6/before.sh
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s13-r6/before/exits.txt
44a4efb96d2c8b4d2603d73d7cca390fbdab032959a263c25c93715d056767ee  t007s13-r6/before/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r6/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r6/fix-check-5efd11a4/contract-adr.out
1bb32eae781c8e7fe3cc1fcba65df5b642ae734e8d4e1d85c2b6ad36707972f9  t007s13-r6/fix-check-5efd11a4/contract-adr.result
3b8594e488b3cd7d5dc1a79573f20edbbaca48a55edbdf672e8487295ae67ac4  t007s13-r6/fix-check-5efd11a4/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r6/fix-check-5efd11a4/format.out
e842cb116c3840231b527fdb3c569af27467123706109488e37db4f68f4f57ea  t007s13-r6/fix-check-5efd11a4/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r6/fix-check-5efd11a4/gen-docs.out
ec990fe17d309485c7396d628aa34146994dd554563a90dbe8de6c4892173d4d  t007s13-r6/fix-check-5efd11a4/gen-docs.result
0afd4463564295fc1f42e478d107a2b5874e7e274be0b60434280caa53995cf9  t007s13-r6/fix-check-5efd11a4/head.txt
f7d7b6c0f5e55ae525f981d76813c7f4a0c05019c91f917554f807b8e58d3936  t007s13-r6/fix-check-5efd11a4/job-api-db-tests.out
2e03a2db76eeccf1b81d4391d09b50b26861e57aaf9f9f8d6b7dfdba7e352394  t007s13-r6/fix-check-5efd11a4/job-api-db-tests.result
77f6f4b8cf4ff2c8ba355e6282dcbfa87217845634ebe06757f7bf19105fcecc  t007s13-r6/fix-check-5efd11a4/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r6/fix-check-5efd11a4/mypy.out
d0b8f615d00fc436f2af8b530c1008cdaf941492ca496047ea87bfb12e9890e5  t007s13-r6/fix-check-5efd11a4/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r6/fix-check-5efd11a4/ruff.out
d465ea990b441ebfe6b82ee5bbba1a951e2b46117904fc9e087f9d988fca8efc  t007s13-r6/fix-check-5efd11a4/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r6/fix-check-5efd11a4/status-after.txt
650fde8660b4dce12487f3891d627be79e99c933e9bfd03b7d5e5f99c37aed9e  t007s13-r6/fix-check-5efd11a4/unit-contract.out
f3faaad2fd4d16764738dc7294223fb658501f17bdf5aa06436dca8b5e4097c5  t007s13-r6/fix-check-5efd11a4/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r6/fix-check-5efd11a4/verify-db.out
aa852b5424b089b229764f4dbe016101c049b684827762ea49d472dd90e50bee  t007s13-r6/fix-check-5efd11a4/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r6/fix-check-5efd11a4/verify-design.out
a97b122ae94b4e1b150a57e67c7c31a6f129d42c55316070e7991a1c42cfc966  t007s13-r6/fix-check-5efd11a4/verify-design.result
c5682465e28bbfff2b5018f5fa05f2068fb7baedb402be31be89757cd687d938  t007s13-r6/fix-check-5efd11a4/verify-docs.out
5e4bc9bcb84f21811c65487bec14870c1df6a22b93c421d9cf589aa42ae311c8  t007s13-r6/fix-check-5efd11a4/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r6/fix-check-5efd11a4/verify-manifest.out
04ed92e8b40e6ace96a42eda74a38a781ce0a98ddce4272ba522cb61d55d4255  t007s13-r6/fix-check-5efd11a4/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r6/fix-check-5efd11a4/verify-reference.out
92ab0676159153ef7f6a590a3a04703c2c7942c95aaa1931f761cd185991f0b4  t007s13-r6/fix-check-5efd11a4/verify-reference.result
d63656f398e8fac1236b71701660ed4c8c081a4d64ade56d29c7868ae408fb0a  t007s13-r6/fix-check.sh
270e198db3aecba6e10ae8e04ff11a3e489e9bcebaef395542ee153542d217b8  t007s13-r6/mutants-judged-before.py
acf7a7e3d32cfac6359b259a4eced4e57f14abac1afc18b8a2c444b3065d1c0c  t007s13-r6/mutants-judged.py
22c1e4fb10c6b4bbd3320b7defb2b09afac97cffb832e08b263947f8f990604e  t007s13-r6/r5-review.json
63b7ecedabb149196bfda3f1a3b65dc39782ec8e9f20a7063a744197ea3aac4f  t007s13-r6/run-r6.out
751a684662ca0e99b05d279689e3f24ee5b2f0c00abd4843e7203511ac906e27  t007s13-r6/run-r6.sh
882c7da0372545e846bd99ed9834ae64d3ce677417afefa3b34d2e0ed5a3077a  t007s13-r6/t007s13-r5.sh
86a6cbd295337bb926f43c22b6900ce52323e49011353164fcb547ce377cafb5  t007s13-r6b/after/exits.txt
6001fb2bd092524cf08c2be90b0644917883bebab1c241c89aa2f699bb0e905b  t007s13-r6b/after/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r6b/after/status-after.txt
78a218831f887746627ba0eff87e35d75e73a78534b3dd2449c68b4e452993f2  t007s13-r6b/before/exits.txt
749f4dbcdfcdca119d634961ea3200b3ecc3e093dfd866292dede96868cb8551  t007s13-r6b/before/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r6b/before/status-after.txt
5cc538d5352d051032be3c75bf3bb441f1983a894a0688b5e9ac44db9d1f073f  t007s13-r6b/mutants-judged-r5b.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r6b/r5b.out
9cdde36399de1e1f1d7bae60ac5e7a6c30fec1e37cad3e8a3ad95f40be2c21f9  t007s13-r6b/r5b.sh
```

## 审核第 6 轮：1 高 3 中 1 低；5 条都成立并修复（2026-12-19）

审核范围 `c593eda0..28cb960e`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r7/r6-review.json`，启动脚本 `t007s13-r7/t007s13-r6.sh`）。高、中级合计六轮依次是 12、7、6、7、5、4 条：第 6 轮比第 5 轮少，继续审第 7 轮（上限 8 轮）。本轮有一条产品缺陷（R6-F01，改 worker），其余是用例缺口与记录里的一个数字。

**R6-F01｜成功的写回在最后一次看心跳以后，心跳报告租约丢了仍会提交（高，产品缺陷）。**
- **核实：成立。** 写回自己最后的检查（`extracting._held`：锁任务行，看 `lost`）做完以后，`jobs._write_then` 还要再读一次事务号、再锁一次任务行，`jobs.complete` 再执行 `SUCCEED`；worker 给的 `before_commit` 只看数据库角色与步长时限。心跳的 `watch` 按本地时钟判断，可以在这几条语句执行期间设 `lost`，这时数据库可能还认这份租约，`SUCCEED` 照样成功，事务提交。ADR-066 第 2 条说心跳报告租约丢了，这次尝试什么也不写，不论它得到什么；只有任务开始失败（`jobs.fail`）以后才只靠数据库的围栏。成功的写回没有这样的例外，所以是缺陷。
- **复现：** 新用例 `test_a_lease_lost_once_the_write_back_s_last_check_is_done_writes_nothing`，四种：再读事务号以后、任务记为 `succeeded` 以后，各配有版本与不必转换两种。用例用 worker 自己的事件，按引擎的 `after_cursor_execute` 认出那条语句，它执行完以后才设 `lost`，断言任务仍是 `running`、尝试 1 次、没有错误码，版本与文章整行照旧。修复以前在原代码上 4 种都以断言失败：任务成了 `succeeded`（`t007s13-r7/repro-before/tests.out`，同时跑的 R6-F02、R6-F03 新用例 5 个通过）。修复以后 9 个都通过（`repro-after/tests.out`）。
- **修复：** `worker._write` 给 `jobs.complete` 的最后检查换成 `_unless_lost(last, lost)`：先做原来的检查（不安全的角色照样先抛），再看这次尝试的心跳，丢了就抛 `LeaseLost`，整个回滚。它在 `SUCCEED` 以后、提交以前，在任务行的锁下。对所有任务的成功写回都生效；失败与重试的写回不变（ADR-058 第 4 条：开始 `jobs.fail` 以后只靠数据库的围栏）。提交语句本身执行期间心跳报告的，仍只靠 `SUCCEED` 在行锁下按数据库时间核对过的租约。
- **合同：** ADR-066 第 2 条“租约”与验收照此补写，`docs/29` 同步。

**R6-F02｜写回阶段同一键的版本只用 `rejected` 测，`candidate` 被激活看不出来（中）。**
- **核实：成立。** 尝试开始时的预查有 `candidate`、`rejected` 两种；转换期间别的运行写下的、写回等锁期间被改状态的两个用例只用 `rejected`。`_validated` 改成只拒绝 `rejected`，这些用例照样通过。
- **用例：** `test_a_version_not_validated_written_meanwhile_is_not_made_current` 与 `test_a_version_used_is_read_under_its_row_s_lock` 都按 `candidate`、`rejected` 参数化：第一次写回 `retry_wait`、`handler_error`，文章仍是 `partial`、没有版本；下一次不起子进程就失败（`version_not_validated`），文章 `failed`，那个版本的状态照旧。

**R6-F03｜引用与列表的用例只核对标题，嵌套的正文丢了看不出来（中）。**
- **核实：成立。** 标题的两种新用例只读回 `canonical_ast` 的标题；成功写回的正文断言只覆盖平铺的块。写版本以前清空顶层块的 `children` 再算哈希，标题已经取好，`canonical.block_hash` 也不含 `children`，现有断言都通过。
- **用例：** 新的 `test_quotes_and_lists_are_written_whole`：引用里有段落和列表，列表项里有两段，另一项里有段落和带语言的代码，后面有顶层的段落。断言只有一个版本；它的标题取引用里的第一段；整棵块树（类型、文字、`attrs`、子块）与写下的字面值相同，也与子进程回答的块的深拷贝逐项相同；读回的文档通过 `canonical.checked`，哈希与 `content_hash` 相同。

**R6-F04｜命令行的用例只看任务名，markdown 任务接错处理函数看不出来（中）。**
- **核实：成立。** `test_worker_stops_cleanly_on_signal` 只核对启动日志里的处理函数名；数据库用例与 `tests/e2e/backend.py` 各自构造处理函数。`cli.py` 把 `markdown` 接成 `extracting.handler(config)`，这些用例都不受影响。
- **用例：** `tests/unit/test_cli.py` 新的 `test_the_worker_hands_a_markdown_job_to_the_markdown_stage`：在单独的进程里，把 worker 的主循环和四个阶段模块（extracting、fetching、markdowning、structuring）的 `run` 都换成记录调用的替身，跑 `cli.main(["worker"])`，取出它交给 worker 的 `markdown` 处理函数并调用一次。断言命令返回 0，调用的是 `markdowning.run`，参数是 worker 自己的引擎、任务与这次尝试租约的事件，`keeps_outcome` 为假。

**R6-F05｜第 5 轮记录里 176 个用例的范围写错了（低）。**
- **核实：成立。** `job-api-db-tests` 跑的是 `test_markdown_job.py`（106 个）、`test_generated_content_api.py`（38 个）与 `validation/test_database_live.py`（32 个），合计 176 个，不含导入用例。
- **更正：** 第 5 轮记录“修复以后的检查”第一条应为“本片用例连同生成内容接口与数据库实测：176 个通过”；导入用例在单元与合同用例的 2052 个里。第 4 轮记录的 173 个也是这三组，不含导入用例。原文不改，以这里为准。

**跟进（不在本片的修复范围）：** ADR-064 第 2 条的标题说法，与第 4、5 轮的跟进相同。

**合同（`23edadbb`）：** ADR-066 第 2 条“租约”补上成功写回提交以前再看一次心跳（R6-F01），验收补上 R6-F01 到 R6-F04 的用例；`docs/29` 同步；更新 `MANIFEST.json`。提交以前在工作区跑各档（`t007s13-r7/adr-checks/`，脚本 `adr-checks.sh`）：
- manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；
- `gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败。

**代码与用例（`d447821c`）：** `backend/app/worker.py`、`tests/security/test_markdown_job.py`、`tests/unit/test_cli.py`。提交以前在工作区跑 mypy、ruff、format，以及本片用例、worker 用例与命令行用例（`t007s13-r7/precommit/`：187 个通过）。

**变异体清单（`t007-mutants/mutants-t007s13-r6.py`，4 个）：** 成功提交以前不看心跳（撤掉 R6-F01 的修复）；写回只拒绝 `rejected`；顶层块写入时丢掉子块；`markdown` 任务交给抽取阶段的处理函数。判定脚本 `t007s13-r7/mutants-judged.py`：用例加上 `tests/unit/test_cli.py`；以前清单里另取 7 个：5 个以前被本轮改过的两个用例杀死，2 个是第 4 轮的 worker 变异体（本轮改了 worker；第 3 轮的两个早已移植到第 4 轮，原句不在）。其余变异体的代码与用例都没变，沿用 `t007s13-r6/fix-check-5efd11a4` 与更早的结果。本轮的改动没有让以前清单里任何一个变异体的适用情况改变（逐个比对 `28cb960e` 与 `d447821c` 上每一处原文出现的次数）。

**修复以前**（`t007s13-r7/before/`，脚本 `before.sh`，由 `run-r7.sh` 调用，检出在 `28cb960e`）：
- 修复以前的用例连同导入用例与命令行用例 120 个，未变异时全过。
- 本轮清单除第一个以外的 3 个变异体都**存活**：写回只拒绝 `rejected`、顶层块写入时丢掉子块、`markdown` 任务交给抽取阶段的处理函数。旧用例确实护不住这三处。
- 第一个变异体撤掉的是本轮的修复，修复以前它要改的那句不存在，不在这里跑；修复以前的缺陷由 `repro-before/` 的复现表明（新用例 4 种都以断言失败）。
- 检出前后都干净。

**修复以后的检查**（`t007s13-r7/fix-check-d447821c/`，脚本 `fix-check.sh`；一次一项，每项在限内存的 systemd 作用域里，检出在 `d447821c`）：
- 本片用例连同生成内容接口与数据库实测：183 个通过（`job-api-db-tests`：`test_markdown_job.py` 113 个、`test_generated_content_api.py` 38 个、`validation/test_database_live.py` 32 个，不含导入用例）。
- worker 的其他用例文件 1113 个通过（`worker-users`：worker、身份、探测、取消与重试、抽取、抓取、生成、存入、意图、结构等 14 个文件，与 `t007s13-r5/fix-check-f0182666` 相同）。本轮改了 worker，所以重跑。
- 单元与合同用例 2053 个通过（含导入用例与命令行的新用例）。
- `mypy` 148 个源文件没有问题；`ruff check backend tests` 通过；`ruff format --check backend tests` 150 个文件不用改。
- 规格校验：manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；`gen_docs.py --check` 一致；`check_contract_adr.py` 通过。
- docs 档 550 个通过、1 个失败，失败的是已知的 `test_checkpoints_and_agent_state`：分支上的授权内容与 `origin/main`（`429d7e3e`）不同，要合入 main 才过，与本轮无关。
- 变异体 11 个全部以断言杀死（`mutants.log`，未变异时 128 个全过）：
  - 本轮 4 个：成功提交以前不看心跳的，被新的租约用例 4 种杀死；只拒绝 `rejected` 的，被两个用例的 `candidate` 一种杀死；丢掉子块的，被嵌套块的新用例杀死；接错处理函数的，被命令行的新用例杀死。
  - 以前的 7 个：第 1 轮的 5 个，杀死它们的用例里都有本轮参数化了的用例；第 4 轮的 2 个 worker 变异体。
- 每项的退出码与内存峰值记在 `exits.txt`，没有一项被 OOM 杀掉；检查以后检出干净。

本轮手写的代码加 20 行、删 4 行，用例加 161 行、删 8 行（`git diff --numstat 28cb960e..d447821c -- backend tests`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
3a2a602598a4f6d353ce83972a62d7bd265c528547247358e939dbed703c99be  t007-mutants/mutants-t007s13-r6.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r7/adr-checks.out
008bd8463573c779fc62b328ef554849208b0e505d29dec8327d1c331e5a4dce  t007s13-r7/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r7/adr-checks/contract-adr.out
1bb32eae781c8e7fe3cc1fcba65df5b642ae734e8d4e1d85c2b6ad36707972f9  t007s13-r7/adr-checks/contract-adr.result
13fda6ec0faa935178742965b75b994c8699ce34bebd77f5768e5b2d3e45dc9e  t007s13-r7/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r7/adr-checks/gen-docs.out
7888c6f8b28d0fa791477da4b02924f7db0619b09b66053b45ff9ccf348f71c4  t007s13-r7/adr-checks/gen-docs.result
61a5bcc50ab734aca1f1bb42de66b53e283bd612165eb646c4a7b4a4b724eba5  t007s13-r7/adr-checks/head.txt
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r7/adr-checks/verify-db.out
7e928f44c988aa92760c7c7a3320be6d6231601007443fe03f2ca3b853e9cfee  t007s13-r7/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r7/adr-checks/verify-design.out
15691779aa2203e6aca619246ffdfd0f93c2963dcf0910609bfd04b0c34ec5c0  t007s13-r7/adr-checks/verify-design.result
aa27e6fb12991792441d706b34c93622df96b7d5dd2ea6a50a0af3410822f380  t007s13-r7/adr-checks/verify-docs.out
80712c306eac5fcb5b48531d52514c7630ca65530856eac3cc922f83a71ed53f  t007s13-r7/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r7/adr-checks/verify-manifest.out
e1c7c68a4dcd65ba0fcc0b75b98a8e35c102cd2920187e3fc7d1797b86d47157  t007s13-r7/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r7/adr-checks/verify-reference.out
6946e3cdbad23dae4280fad05902291dc2494a0332da4922911a64717757de63  t007s13-r7/adr-checks/verify-reference.result
1a23f96fa18f5ec70b207e0fdc96c8a1d519dda63b639d37fabf310cd2cad6af  t007s13-r7/before.sh
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s13-r7/before/exits.txt
ac61aca6155153b31b76edfd264d52691722c9e564e083b47018a08535091e47  t007s13-r7/before/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r7/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r7/fix-check-d447821c/contract-adr.out
77d6b251a2f038bf7b3062e122678dbc44dde12e9f871603b95ef0cbb5fb6f51  t007s13-r7/fix-check-d447821c/contract-adr.result
a7de05625ee4e10101b1138a9a140496d65c83fb17a038d55ff333133bdc084d  t007s13-r7/fix-check-d447821c/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r7/fix-check-d447821c/format.out
99b8436dc279064f6a86b9c5ba49e9dbff233c1b39eb75a4b0297be45578901a  t007s13-r7/fix-check-d447821c/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r7/fix-check-d447821c/gen-docs.out
675c337a1d2101b17b140eb253080932074e7a8177fdf52029e63951d1f990a5  t007s13-r7/fix-check-d447821c/gen-docs.result
6408bccbde8ead0048bd10c446663c3205b4cc6b7b4b29551a3e3214f8cf1ad8  t007s13-r7/fix-check-d447821c/head.txt
1f1449f1cb8147eed41730b388a2fc2153a0fc5dbdf19ddd804f465d2fc359c0  t007s13-r7/fix-check-d447821c/job-api-db-tests.out
50592a7e27682659e05abe35657337b7181f01215d055c9ee675adbd3ab3dcdc  t007s13-r7/fix-check-d447821c/job-api-db-tests.result
0360712775dfae533032ce8e02fe0e35752c6616e8d2f1d8f9f99fb0fc83038e  t007s13-r7/fix-check-d447821c/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r7/fix-check-d447821c/mypy.out
64bd8ed7d3851967c9d856ecba3b7b3db6be76cbdd122e5a1f6360612fdfd5df  t007s13-r7/fix-check-d447821c/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r7/fix-check-d447821c/ruff.out
bbfea6d0c0ab02f788f9a1eedc547e2a78b1c41d02d642fb446ee889a3f9d6e2  t007s13-r7/fix-check-d447821c/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r7/fix-check-d447821c/status-after.txt
7ae65892c2585876735ff48b6a773deaf089ca8c18dfa07659ab24c12c371ea5  t007s13-r7/fix-check-d447821c/unit-contract.out
5f11991f1bd6e3320ac004372825e039e14074c6ee84f4d1f6158c3e1825041c  t007s13-r7/fix-check-d447821c/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r7/fix-check-d447821c/verify-db.out
bc5b99f95b9f225837ddb088085e38bfa220c104170912365a9fc66dff946cba  t007s13-r7/fix-check-d447821c/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r7/fix-check-d447821c/verify-design.out
b0b985c66f2a13a987cfd0c8098bfb4f53b2a33c5355354107644ed0475825b4  t007s13-r7/fix-check-d447821c/verify-design.result
2b378f4201042abdd96b13657019ee040575b3292ceb5e28590829960bc35f13  t007s13-r7/fix-check-d447821c/verify-docs.out
9eeaa73c56c0eabcf098c9bfeb2e8d94753c3922d9263f6a9ff270cb8cd1e029  t007s13-r7/fix-check-d447821c/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r7/fix-check-d447821c/verify-manifest.out
2d5198d5be49faf6867df181eb2b5acf5e941a447b0cd4c3d8e71d7e01be9986  t007s13-r7/fix-check-d447821c/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r7/fix-check-d447821c/verify-reference.out
2c5a5b8740e4c265e390f5fdf27701e7ade00cc49c721ff8a5c89418093ba8af  t007s13-r7/fix-check-d447821c/verify-reference.result
e642156595c8d1cf49943a0b5bb8e08b18f16987712a5216e016dec71d1ed413  t007s13-r7/fix-check-d447821c/worker-users.out
2ebcd7eaa911b8baedfc1839049b4541ae4175fa3fc69920c300747f9a66b614  t007s13-r7/fix-check-d447821c/worker-users.result
f36300c39e92ff1bff69c5a616100d47e3c738f12782828aa07dde2f87a04b70  t007s13-r7/fix-check.sh
ff175d601931bb49977615fa75f8762964fd5bc66c7c15702c6f0df5e73eef38  t007s13-r7/mutants-judged.py
7528a19de6c19df95bda986c4b3b9af4470142b341be325470333dc73883c069  t007s13-r7/precommit/exits.txt
432495b7a9d4ae9f8b92220a78928ff9ba743f4b5edc99961f04636dd8c31f64  t007s13-r7/precommit/job-worker.out
73f0d643d51d2b965bf0c5315779a449e36acbb988f1d4cfac99f7988ba7008a  t007s13-r7/precommit/job-worker.result
09503f470efd7ff7bcf2ac7bc169ed4df9688b740e2ec7d1c267657b782c2fb2  t007s13-r7/r6-review.json
ebc51f01afe3040f9fabd1476be9d1c8cf96bb0772cc52c7b5cdb67698a5ac1d  t007s13-r7/repro-after/tests.out
9534d92fdfcc30f9c43da311c90f18ad106b498c2d043af3652090a49a95fc98  t007s13-r7/repro-before/tests.out
63b7ecedabb149196bfda3f1a3b65dc39782ec8e9f20a7063a744197ea3aac4f  t007s13-r7/run-r7.out
c0bba2e98b4a211442a59139eade096708096ddaa73a5a9334976e2c68b3fa94  t007s13-r7/run-r7.sh
8da569eaa5bdcc71f851ed753d90db194b61add8f97e49c9ee17f4fae23bd7b0  t007s13-r7/t007s13-r6.sh
```

## 审核第 7 轮：0 高 5 中；5 条都成立并修复，都是用例缺口（2026-12-19）

审核范围 `c593eda0..fa41c6ac`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r8/r7-review.json`，启动脚本 `t007s13-r8/t007s13-r7.sh`）。高、中级合计七轮依次是 12、7、6、7、5、4、5 条。第 7 轮比第 6 轮多，但第 6 轮比第 5 轮少，不是连续两轮不减少（审核技能第 5 条：第 k 轮 ≥ 第 k−1 轮 ≥ 第 k−2 轮），所以继续审第 8 轮，也就是上限。第 8 轮仍有高、中级问题时，对第 8 轮以后的修复做一次收口复核。本轮不改代码，只改用例与 ADR-066 的验收。

**R7-F01｜成功提交以前看心跳，没覆盖没有自己写回的成功（中）。**
- **核实：成立。** 第 6 轮的新用例两种结果都带写回（不必转换的也返回 `Done(write=_guarded(held, lost))`）。`worker._write` 只对带写回的成功用 `_unless_lost`，那四种照样通过；探测任务会返回 `Done()`，`jobs.complete` 照样记成功、写类型的结束记录。
- **用例：** 新的 `test_a_success_with_nothing_to_write_is_rolled_back_with_its_record_once_the_lease_is_lost`。在用例模块里登记一个测试用的任务类型 `test_ends_marked`：它的结束记录（`ended`，在结束任务的事务里）是数据库里一行同类型的任务，按结束的任务取键。处理函数返回 `worker.Done()`；任务记为 `succeeded` 的语句执行完以后，设 worker 自己的事件。断言那条语句执行了一次，任务仍是 `running`、尝试 1 次、没有错误码，没有结束记录。

**R7-F02｜命令行的用例只看引擎的类名（中）。**
- **核实：成立。** 用例只记 `type(engine).__name__`。`markdowning.handler` 的默认分支改用 `create_db_engine(config.database_url)`，类名照样是 `Engine`，却没有 worker 引擎的连接时限和按租约限定的事务时限。数据库用例与端到端辅助程序都注入引擎，走不到这个分支。
- **用例：** `test_the_worker_hands_a_markdown_job_to_the_markdown_stage` 在子进程里包住 `worker.worker_engine`，记下每次建引擎的数据库地址、租约与建出的对象。`markdowning.run` 收到的引擎要按对象核对，必须是那个按配置的数据库与 `jobs.LEASE` 建的。只输出判断结果，不输出地址。

**R7-F03｜语言的用例分不出文章旧的语言覆盖了版本的语言（中）。**
- **核实：成立。** 转换期间写下的版本语言是 `en`，文章原来没有语言；另一个用例是文章 `fr`、版本没有语言。`MAKE_CURRENT` 里的 `COALESCE` 两项对调，两个用例照样通过。
- **用例：** `test_a_version_written_meanwhile_is_used` 先把文章的语言设成 `fr`（读回核对），版本是 `en`，激活以后文章的语言是 `en`。

**R7-F04｜嵌套块缺了字段时，新用例以 `KeyError` 结束（中）。**
- **核实：成立。** `tree()` 直接取 `children` 等字段，又在与子进程的回答比较、整份核对以前求值。写版本时删掉容器的 `children` 键，用例抛 `KeyError`，按所有者的规则不算杀死。
- **用例：** 写入整棵块树的用例先单独断言读回的块与子进程回答的深拷贝相同（`document.get("blocks")`，不会抛），再断言整份核对返回，最后才比较哈希、标题与 `tree()` 的字面值。

**R7-F05｜首个正文版本没有表格保真的验收（中）。**
- **核实：成立。** 任务写回的样本里没有数据表格；第 11 片的 `test_content_markdown.py` 只核对转换，覆盖不到写版本这一步。写版本以前滤掉 `table` 块，其余的块仍是有效的文档，现有用例看不出来。
- **用例：** 写入整棵块树的用例改名 `test_the_blocks_are_written_whole`，按样本参数化：引用与列表（第 6 轮 R6-F03 的那份）；两段之间的表格，有表头、有空的单元格。表格的类型、文字与 `attrs.cells` 照字面核对。

**跟进（不在本片的修复范围）：**
- ADR-064 第 2 条的标题说法，与前几轮的跟进相同。
- ADR-066 第 5 条仍说 worker 启动时补排，ADR-067 已改为迁移 0002 补排（第 14 片）。第 13 片合入第 14 片时，照第 14 片已写明的处理，补上交叉引用。

**合同（`09d1b7f3`）：** ADR-066 的验收写进 R7-F01 到 R7-F05 的用例，并更新 `MANIFEST.json`。决定与代价没有改，docs/29 不变。提交以前在工作区跑各档（`t007s13-r8/adr-checks/`，脚本 `adr-checks.sh`）：
- manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；
- `gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败。

**用例（`58915335`）：** `tests/security/test_markdown_job.py`、`tests/unit/test_cli.py`。提交以前在工作区跑 mypy、ruff、format，以及本轮改过的用例（`t007s13-r8/precommit/targeted.out`：5 个通过）。

**变异体清单（`t007-mutants/mutants-t007s13-r7.py`，5 个）：** 没有自己写回的成功提交以前不看心跳；markdown 的处理函数自己建引擎；文章原有的语言留着、不换成版本的；容器的 `children` 键不写进版本；表格不写进版本。判定脚本 `t007s13-r8/mutants-judged.py`：以前清单里另取 6 个，它们以前被本轮改过的用例杀死。其余的代码与用例都没变，沿用 `t007s13-r7/fix-check-d447821c` 与更早的结果。

**修复以前**（`t007s13-r8/before/`，脚本 `before.sh`，由 `run-r8.sh` 调用，检出在 `fa41c6ac`）：
- 修复以前的用例连同导入用例与命令行用例 128 个，未变异时全过。
- 本轮 5 个变异体都没有被杀死：4 个**存活**（没有自己写回的成功不看心跳、处理函数自己建引擎、文章原有的语言留着、表格不写进版本）；容器的 `children` 键不写进版本那个是 **INCONCLUSIVE**：唯一失败的是 `test_quotes_and_lists_are_written_whole`，原因是 `KeyError: 'children'`，不是断言，按所有者的规则不算杀死。旧用例确实护不住这五处。
- 检出前后都干净。

**修复以后的检查**（`t007s13-r8/fix-check-58915335/`，脚本 `fix-check.sh`；一次一项，每项在限内存的 systemd 作用域里，检出在 `58915335`）：
- 本片用例连同生成内容接口与数据库实测：185 个通过（`job-api-db-tests`：`test_markdown_job.py` 115 个、`test_generated_content_api.py` 38 个、`validation/test_database_live.py` 32 个）。
- 单元与合同用例 2053 个通过（含导入用例与命令行用例）。
- `mypy` 148 个源文件没有问题；`ruff check backend tests` 通过；`ruff format --check backend tests` 150 个文件不用改。
- 规格校验：manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；`gen_docs.py --check` 一致；`check_contract_adr.py` 通过。
- docs 档 550 个通过、1 个失败，失败的是已知的 `test_checkpoints_and_agent_state`（分支上的授权内容与 `origin/main` 的 `429d7e3e` 不同，要合入 main 才过）。
- 变异体 11 个全部以断言杀死（`mutants.log`，未变异时 130 个全过）：
  - 本轮 5 个：没有自己写回的成功那个，被结束记录的新用例杀死；自己建引擎那个，被命令行用例杀死；语言那个，被转换期间写下版本的用例杀死（`fr` 对 `en`）；`children` 键与表格两个，被写入整棵块树用例的两种杀死，都是在读回的块与子进程的回答整体比较时以断言失败。
  - 以前的 6 个：杀死它们的用例里都有本轮改过的用例。
- worker 的其他用例文件没有重跑：本轮没改代码，沿用 `t007s13-r7/fix-check-d447821c` 的 1113 个。
- 每项的退出码与内存峰值记在 `exits.txt`，没有一项被 OOM 杀掉；检查以后检出干净。

本轮手写的用例加 111 行、删 20 行，代码不变（`git diff --numstat fa41c6ac..58915335 -- backend tests`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
c0428669f8bf655497ee6d64b1d36e0eb00819ff4b1935420412c2426b22399d  t007-mutants/mutants-t007s13-r7.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r8/adr-checks.out
59b6af5f8dd298c6a0ca455fb72ce295aff64eb270dd5e979b24bfe4e08a4b3c  t007s13-r8/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r8/adr-checks/contract-adr.out
c2de1ef70d4acd6d99eb197f94352c0f09e7bc91f9f689154283b1243970a5f8  t007s13-r8/adr-checks/contract-adr.result
cd81a19f791146382aaf960d07b784492cfaf66008e98ad7892a5bd5a13ee9ef  t007s13-r8/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r8/adr-checks/gen-docs.out
47dcc2be65309da5253a007ab2cc160fd28c038500e72643e3f3c3b5dfb9b5c5  t007s13-r8/adr-checks/gen-docs.result
83cee2fbe966c55b6029eebd2f2010c19f2f4a2e06e9dd43e243eb532f776a9e  t007s13-r8/adr-checks/head.txt
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r8/adr-checks/verify-db.out
bc5b99f95b9f225837ddb088085e38bfa220c104170912365a9fc66dff946cba  t007s13-r8/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r8/adr-checks/verify-design.out
e88bbd45b7a03de7ccd9ff55b787d3ba18577e54f1f69244042e905635917c41  t007s13-r8/adr-checks/verify-design.result
cacc2b3340fd539b65465f3b912357369f85a928111f90d1361867c3a41e2e8a  t007s13-r8/adr-checks/verify-docs.out
c71c8db32055ed02953ed87b56a5ef44b31496ca562b115b3fcb2b140d24025a  t007s13-r8/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r8/adr-checks/verify-manifest.out
753f1c96b7923f7500916569dbdb9a5e6e652c8c7093da6d86278f15e19673a0  t007s13-r8/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r8/adr-checks/verify-reference.out
d003d7e045d265d848396d7da667c0a84318f7e28af2390ac92ae75fcb8fae6a  t007s13-r8/adr-checks/verify-reference.result
231db647ff0d296b10125b50c9e9136b39727e18fb25fe63ea684c0701a33d8e  t007s13-r8/before.sh
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s13-r8/before/exits.txt
4819d46292d6ca7f850093644e092914a9f0060c90da5b4d594113c5e1c4ec15  t007s13-r8/before/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r8/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r8/fix-check-58915335/contract-adr.out
ee1f7ba097d7a5f32abb1f66210e118c2ba1b1cd10c44d8e859ad59f36481bab  t007s13-r8/fix-check-58915335/contract-adr.result
62b2d6acb317cdc13bf2ace354931c2b49b237ae3638589220bdaa0d30010112  t007s13-r8/fix-check-58915335/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r8/fix-check-58915335/format.out
0eec07912525d687f28724b4842e4002da34fb4f3c64732a0eced51cc5e9d6b0  t007s13-r8/fix-check-58915335/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r8/fix-check-58915335/gen-docs.out
916a93b94ef6236fedfb03dfabc18fddde4344236241c8983fef0462aff013cf  t007s13-r8/fix-check-58915335/gen-docs.result
b4981416f6a9304a0d14acf058397ebc8b2e86c465fcd717ad51e37a3e6d1235  t007s13-r8/fix-check-58915335/head.txt
a798cd4e495ccef841e38c03ed18b0334805f14d091b4c08ae341d6ca1729cea  t007s13-r8/fix-check-58915335/job-api-db-tests.out
87ac0cc229e99627f8072478df7e44b0ff62c0f7e0b31221aba3332f954908bb  t007s13-r8/fix-check-58915335/job-api-db-tests.result
cf03ff6c7a035eae359a3a6337b5e552f431b8df2a362c652cb90c82d6b9809f  t007s13-r8/fix-check-58915335/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r8/fix-check-58915335/mypy.out
683a51ce6bf9d4d305062a160344671c61ad5c5dd8ae3cde6ad379bbebd1ae21  t007s13-r8/fix-check-58915335/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r8/fix-check-58915335/ruff.out
48e46df7bfa3d067db0ca7e9e87de78580539916a7a469f2885f47ef55507df7  t007s13-r8/fix-check-58915335/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r8/fix-check-58915335/status-after.txt
5f0f53ce786de860c7e220af651f646a7e7f1537279e7809d06fa1e563c106f7  t007s13-r8/fix-check-58915335/unit-contract.out
fa395f188e8856c55ef7cdcf520735a08ddf0b2801e5a08a8aa35ed931a34987  t007s13-r8/fix-check-58915335/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r8/fix-check-58915335/verify-db.out
623b1bf546146774ee9972cd7d7a2bc9d327e38b3999a19909da6c2e8d488fd5  t007s13-r8/fix-check-58915335/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r8/fix-check-58915335/verify-design.out
f43a8b4ec6706b8e5acf057a20092a08293dbf3e7614fda767823f703a8c20dc  t007s13-r8/fix-check-58915335/verify-design.result
fbe467c21200f9820307ad7d847dbdd34bfe9327d6b2ea9307059be0bbb7e7ba  t007s13-r8/fix-check-58915335/verify-docs.out
d00026c592c34a5e9e05679fab28367bfc011698dcbba80ee1e4170eef12bb10  t007s13-r8/fix-check-58915335/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r8/fix-check-58915335/verify-manifest.out
04ed92e8b40e6ace96a42eda74a38a781ce0a98ddce4272ba522cb61d55d4255  t007s13-r8/fix-check-58915335/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r8/fix-check-58915335/verify-reference.out
40df1fe1950bc04b10a57bf2297c66b0c7fd1e94d164e1b0495d84edd1d54a54  t007s13-r8/fix-check-58915335/verify-reference.result
5af8c2c29082cc814526316c53d3dfcd7a283ee5bb0762a3aba4bc6f34234b5c  t007s13-r8/fix-check.sh
59884f6f8fabaea7dc30e4c22f8ed0cd12b835dbea8d5c2b2817f2c6c8d52dae  t007s13-r8/mutants-judged.py
5bd994b28e6293a285f5fc140bff7d0bc5490176bbb2036155736156356b900c  t007s13-r8/precommit/targeted.out
d2066a69738fec1ce11b2e006dc97c8ca23aaab45b3ec94fa9c874e890678784  t007s13-r8/r7-review.json
63b7ecedabb149196bfda3f1a3b65dc39782ec8e9f20a7063a744197ea3aac4f  t007s13-r8/run-r8.out
dc0cc5279d7c3963bc60238980fb11946d7eaca1829bb2f04925d4677006b7b5  t007s13-r8/run-r8.sh
fd356c41d5fb4af73531efc16625efee937d7fe091cdd124a3b0584f163aa960  t007s13-r8/t007s13-r7.sh
```

## 审核第 8 轮（上限）：0 高 3 中；3 条都成立并修复，都是用例缺口（2026-12-19）

审核范围 `c593eda0..9a5697a3`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s13-r9/r8-review.json`，启动脚本 `t007s13-r9/t007s13-r8.sh`）。高、中级合计八轮依次是 12、7、6、7、5、4、5、3 条。第 8 轮是上限，仍有中级问题，所以修完以后对第 8 轮以后的修复差异（`9a5697a3..HEAD`）做一次收口复核（启动脚本 `t007s13-closing/t007s13-closing.sh`）。本轮不改代码，只改用例与 ADR-066 的验收。

**R8-F01｜结束记录回滚的用例，证明不了最后一次看心跳在记录写下以后（中）。**
- **核实：成立。** 第 7 轮的用例在任务记为 `succeeded` 的语句执行完以后就设 `lost`，那时类型的结束记录还没写。把 `jobs.complete` 的最后检查挪到 `_ended` 以前，用例照样通过，因为记录根本没写下。探测任务的结束记录还可能等资源的锁，那期间丢了租约的回归看不出来。
- **用例：** 那个用例按两个时点参数化：任务记为 `succeeded` 以后；结束记录写下以后，即测试类型的记录函数插入返回以后，由它设 worker 自己的事件。断言那个时点确实到了，任务仍是 `running`、尝试 1 次、没有错误码，结束记录随任务一起回滚。

**R8-F02｜成功写版本的用例没核对图片与行内链接（中）。**
- **核实：成立。** 写入整棵块树用例的两个样本没有图片，也没有标记（`attrs.marks`）。`PICTURED` 只用于改过图片、拒绝回答的用例，相对地址图片的样本只核对标题。写版本时滤掉图片块，或去掉链接标记、重算哈希，现有断言都通过。
- **用例：** 写入整棵块树的用例加第三个样本：段落里有绝对地址的链接与行内代码，顶层一张图，引用里一张图。先整体与子进程回答的深拷贝比较、整份核对，再照字面核对：图片的地址、替代文字、状态（`missing`）、没有原件；标记的类型、链接地址与起止位置。

**R8-F03｜缩进代码保真的用例，缺了字段仍会先抛 `KeyError`（中）。**
- **核实：成立。** 这个用例在整份核对以前就取各块的 `type`、`text`、`attrs`。写版本时漏了顶层代码块的 `text`，用例抛 `KeyError`，不算杀死。第 7 轮只改了写入整棵块树的用例。
- **用例：** `test_the_markdown_is_taken_as_it_was_written` 也保存子进程回答的块的深拷贝。先断言读回的块与它整体相同，再断言整份核对返回，最后才比较哈希与各块的字段。

**跟进（不在本片的修复范围）：** 与第 7 轮相同：ADR-064 第 2 条的标题说法；ADR-066 第 5 条与 ADR-067 第 2 条的补排说法，第 13 片合入第 14 片时补交叉引用。

**合同（`efd2ed84`）：** ADR-066 的验收写进 R8-F01 到 R8-F03 的用例，并更新 `MANIFEST.json`。决定与代价没有改，docs/29 不变。提交以前在工作区跑各档（`t007s13-r9/adr-checks/`，脚本 `adr-checks.sh`）：
- manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；
- `gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败。

**用例（`82526113`）：** 只有 `tests/security/test_markdown_job.py`。提交以前在工作区跑 mypy、ruff、format，以及本轮改过的用例（`t007s13-r9/precommit/targeted.out`：6 个通过）。

**变异体清单（`t007-mutants/mutants-t007s13-r8.py`，4 个）：**
- `jobs.complete` 的最后检查挪到结束记录以前；
- 图片不写进版本；
- 段落的标记不写进版本；
- 顶层代码块的文字不写进版本（哈希照原来的文档算）。

判定脚本 `t007s13-r9/mutants-judged.py`：以前清单里另取 12 个，它们以前被本轮改过的用例杀死。其余的代码与用例都没变，沿用 `t007s13-r8/fix-check-58915335` 与更早的结果。

**修复以前**（`t007s13-r9/before/`，脚本 `before.sh`，由 `run-r9.sh` 调用，检出在 `9a5697a3`）：
- 修复以前的用例连同导入用例与命令行用例 130 个，未变异时全过。
- 本轮 4 个变异体都没有被杀死：3 个**存活**（最后检查挪到结束记录以前、图片不写进版本、段落的标记不写进版本）；顶层代码块的文字不写进版本那个是 **INCONCLUSIVE**：唯一失败的是 `test_the_markdown_is_taken_as_it_was_written`，原因是 `KeyError: 'text'`，不是断言，按所有者的规则不算杀死。旧用例确实护不住这四处。
- 检出前后都干净。

**修复以后的检查**（`t007s13-r9/fix-check-82526113/`，脚本 `fix-check.sh`；一次一项，每项在限内存的 systemd 作用域里，检出在 `82526113`）：
- 本片用例连同生成内容接口与数据库实测：187 个通过（`job-api-db-tests`：`test_markdown_job.py` 117 个、`test_generated_content_api.py` 38 个、`validation/test_database_live.py` 32 个）。
- 单元与合同用例 2053 个通过（含导入用例与命令行用例）。
- `mypy` 148 个源文件没有问题；`ruff check backend tests` 通过；`ruff format --check backend tests` 150 个文件不用改。
- 规格校验：manifest（288 个文件）、reference（413）、design（50）、db（32）PASS；`gen_docs.py --check` 一致；`check_contract_adr.py` 通过。
- docs 档 550 个通过、1 个失败，失败的是已知的 `test_checkpoints_and_agent_state`（分支上的授权内容与 `origin/main` 的 `429d7e3e` 不同，要合入 main 才过）。
- 变异体 16 个全部以断言杀死（`mutants.log`，未变异时 132 个全过）：
  - 本轮 4 个：最后检查挪到结束记录以前那个，被结束记录写下以后丢租约的那一种杀死；图片与标记两个，被写入整棵块树用例的第三种杀死；代码块文字那个，被缩进代码的用例在整体比较时以断言杀死。
  - 以前的 12 个：杀死它们的用例里都有本轮改过的用例。
- worker 的其他用例文件没有重跑：本轮没改代码，沿用 `t007s13-r7/fix-check-d447821c` 的 1113 个。
- 每项的退出码与内存峰值记在 `exits.txt`，没有一项被 OOM 杀掉；检查以后检出干净。

本轮手写的用例加 56 行、删 15 行，代码不变（`git diff --numstat 9a5697a3..82526113 -- backend tests`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
13e32717ac15373d6d26002bd781ac8cb06fac6a045e3137f0ed5c2310e48fcf  t007-mutants/mutants-t007s13-r8.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r9/adr-checks.out
3b88c7366c603d126351645021b9f9cf7746ca45fa5519f6d1b8d603147e80aa  t007s13-r9/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r9/adr-checks/contract-adr.out
b06e6349ce3c2abbbeae6acfa20d66ba7ce8ada2a5707d570d835b4d83da70ee  t007s13-r9/adr-checks/contract-adr.result
d22580092c711acacb6d588af18ea2769313747b737d6d623b5c347c701beaa4  t007s13-r9/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r9/adr-checks/gen-docs.out
7888c6f8b28d0fa791477da4b02924f7db0619b09b66053b45ff9ccf348f71c4  t007s13-r9/adr-checks/gen-docs.result
93b12b8d6254493caca70270930a6d5bd1b5647a95997b9e6f0e71dba009297b  t007s13-r9/adr-checks/head.txt
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r9/adr-checks/verify-db.out
623b1bf546146774ee9972cd7d7a2bc9d327e38b3999a19909da6c2e8d488fd5  t007s13-r9/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r9/adr-checks/verify-design.out
c3c82e63b4ac59dfebdf9b55eb5074f813bdc243ca8614acb083a48c058d98e5  t007s13-r9/adr-checks/verify-design.result
a7a926b3611e7b1c1cba2ed25ff0b751e0b699e3062a63bfd3325c5b3196a5f1  t007s13-r9/adr-checks/verify-docs.out
24fe2b30781a10d3828051665763e3e6ea1868f19e521b2755e66ff09f0b6372  t007s13-r9/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r9/adr-checks/verify-manifest.out
001b192151ef14e1757944467c6b42714b5a5d671c580e709e68ad8b344def0e  t007s13-r9/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r9/adr-checks/verify-reference.out
3fee4055349eb99f98d8e0c0e0d224edf7cfe7dcf8d6d4d99b1ff86d4b7065de  t007s13-r9/adr-checks/verify-reference.result
277f1aadcfaca2a22394daf5df5429c2b6c1c9e50ddefb49099883c8afe12236  t007s13-r9/before.sh
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s13-r9/before/exits.txt
89935768d17e3cba15b3a0bba01070c41eea67bbf98d060b3c621ac8918b9769  t007s13-r9/before/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r9/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s13-r9/fix-check-82526113/contract-adr.out
8f508075560d985c92e4a0bbd875c11520cc6ef15ea8066af1ae759b2dc22163  t007s13-r9/fix-check-82526113/contract-adr.result
91b03e8f952fd4180fe857fb4eac61625b4410f290e5ead6decc6590a8e456ac  t007s13-r9/fix-check-82526113/exits.txt
16006ccc54d042d314cab75dd45b99fd6bc649a8eef755d9c74562102b097290  t007s13-r9/fix-check-82526113/format.out
aeaffa06f73829e3de92014eef3bed9af9d0f72f97bda69016440b36f8ac0bc3  t007s13-r9/fix-check-82526113/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s13-r9/fix-check-82526113/gen-docs.out
9826ad57e8fab213d82e845f5a7464902f4c4fc2e9d1d6cddcb9a58dfb95116c  t007s13-r9/fix-check-82526113/gen-docs.result
69464e974222f9487f38330ed51f42f6794b299bf9dab4da15cbf5bbd11d34b8  t007s13-r9/fix-check-82526113/head.txt
69470bb136ecf8fe682f486550114292a8d39ee65ad09fedfb9fa421a0e180df  t007s13-r9/fix-check-82526113/job-api-db-tests.out
34dafa6d83a44ac3ee36fdfbe2c15e1813079aa4929580e3c5379046bad8f559  t007s13-r9/fix-check-82526113/job-api-db-tests.result
53a09809ec8a020fbc4cfd2b23bdf76b77c3174d08d0beb5dd10da51aabce37d  t007s13-r9/fix-check-82526113/mutants.log
1a34d57e130f0972e66df1e34a837955fc0928b625aa07e745b55cd43c587b4e  t007s13-r9/fix-check-82526113/mypy.out
c610c4332c62f7f86034d1150c4a20a930c464c794c7c17d6ec2971ce1774b96  t007s13-r9/fix-check-82526113/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s13-r9/fix-check-82526113/ruff.out
c6a628011f821fe4f71c2f6ba7e6b2213daa6026894a833a096d5a96b5263e41  t007s13-r9/fix-check-82526113/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s13-r9/fix-check-82526113/status-after.txt
1847deabe34535accbc737ea63031559285102a2892eb4889dcf2618786879fb  t007s13-r9/fix-check-82526113/unit-contract.out
74d611fefb7280e97ff986ef26d316d355a94e4773bf907120d59cd24495610b  t007s13-r9/fix-check-82526113/unit-contract.result
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s13-r9/fix-check-82526113/verify-db.out
160c6f7a1cd8a6514f91c902440101996e2ade51226947567fb50166d39de78a  t007s13-r9/fix-check-82526113/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s13-r9/fix-check-82526113/verify-design.out
ecd852b538204ecb47ce97e798e134a116fa23c1da8b368d153af0560d0c86ad  t007s13-r9/fix-check-82526113/verify-design.result
af1505677219d47147f425e19bda96ae648784ba992d1bae70e4d583dea14469  t007s13-r9/fix-check-82526113/verify-docs.out
9e81af040da610e9c5e86a7b6706fe3dd68355dd194bc46cdffc69dae6b12d64  t007s13-r9/fix-check-82526113/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s13-r9/fix-check-82526113/verify-manifest.out
744443896dcd1cdeb2101b7ed08ee829b73f42f6371e5aee4fded9387cf0088d  t007s13-r9/fix-check-82526113/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s13-r9/fix-check-82526113/verify-reference.out
471eb7e7c0bc11880311818c538a56f421822d8fb1b3da532e2453fabb386e58  t007s13-r9/fix-check-82526113/verify-reference.result
e9bccae8aca27a1e25b017bbc65580b969aef827c4ac3f50a77ba59c7ea7e590  t007s13-r9/fix-check.sh
be892777d92d17a6685216526156c712ddb32e7360a5391883c83c272a0589c8  t007s13-r9/mutants-judged.py
d8f9925af037b81e6725fe61c1be577fca3a8a20f67e77385369078de927ae01  t007s13-r9/precommit/targeted.out
b35ed58abe54527d49b1825750e5f5d380d71121263e39c024c89a8759fbc0b0  t007s13-r9/r8-review.json
63b7ecedabb149196bfda3f1a3b65dc39782ec8e9f20a7063a744197ea3aac4f  t007s13-r9/run-r9.out
576c2138bf4ac3834bf18e422a8e5c5735c728ff247ed41625e241e4882f6926  t007s13-r9/run-r9.sh
dd0cb7502c7d0855e246fc678256ff7b5fc054820a480614228b3329078a1a3c  t007s13-r9/t007s13-r8.sh
```

## 收口复核通过（2026-12-19）

第 8 轮是上限，第 8 轮以后的修复差异 `9a5697a3..ae918938` 做了一次收口复核（不算一轮）：合同 `efd2ed84`、用例 `82526113`、审核记录 `ae918938`。模型 gpt-6.3-astra，推理强度 xhigh；启动脚本 `reports/runtime/t007s13-closing/t007s13-closing.sh`，结果 `t007s13-closing/closing-review.json`。

**结论：通过。** 0 高、0 中、0 低，没有要改的低级问题，所以没有低级问题的提交。第 13 片完成，终版是这份记录的提交；受审的 `ae918938` 之后只有这份记录。

**最终验证**沿用 `82526113` 上的检查（`t007s13-r9/fix-check-82526113/`，第 8 轮记录有各文件的 SHA-256）。这次提交以后只加了这份记录，没有改代码与用例：
- 本片用例 187 个、单元与合同用例 2053 个通过；
- mypy、ruff、format 通过；
- manifest、reference、design、db 四档 PASS，docs 档只有已知的 `test_checkpoints_and_agent_state`（要合入 main）；
- 16 个变异体全部以断言杀死。

worker 的其他用例 1113 个在 `d447821c` 上通过（`t007s13-r7/fix-check-d447821c/`）；那以后 worker 与其余代码都没改。

**复核的跟进**（不在本片的修复范围，与第 7、8 轮相同）：ADR-064 第 2 条与 ADR-066 第 2 条的标题回退说法不同；ADR-066 第 5 条的补排时机已由 ADR-067 第 2 条改为迁移时执行。第 13 片合入第 14 片、第 11 片终版合入时统一。

**复核没有核验的**（`not_checked`）：
- `reports/runtime/` 不在树里，原始日志与 SHA-256 没有核验；
- 只读，没有重跑测试与门禁；
- 其他片的既有问题不在范围内。

**交付：** 本片随第 7–14 片的落地分支交付（合同类 PR，由人合并），等第 6 片定下来以后一起做合并以后的最终验证。

各文件的 SHA-256（`reports/runtime/` 下）：

```
9091960ae7bbceb3a51bee6339ad7619dfd7183d17f26a8620eb378db5f6318b  t007s13-closing/closing-review.json
be9646c5787b57b0626b6f511b4e6d51d47a4e1359f7edcaa97ed3f47f117a05  t007s13-closing/t007s13-closing.sh
```
