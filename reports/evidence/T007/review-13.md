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
