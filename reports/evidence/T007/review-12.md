# T007 第 12 片审核记录：正文版本的作者加 `ai`（ADR-065）

本片叠在 T007 第 11 片 `agent/T007-markdown` 上（审核范围是相对它的三点差异）。它改合同（`database/001_initial.sql`），照 CLAUDE.md「合并分级」由人合并。

审核合同：
- ADR-065 第 1–3 条；
- 它引用的 ADR-011、ADR-016、ADR-039，`database/README.md`。

本片的改动（提交 `42b13ea`，合同与验收测试在一个提交里）：
- ADR-065；docs/29 第四十七批；`MANIFEST.json`。
- `database/001_initial.sql`：`content_versions.author_kind` 的 CHECK 加 `ai`。
- `validation/test_database_live.py`：`parser`、`user`、`ai` 都写得进，`model`、`AI`、空串被拒绝（规格校验的 db 档）。
- 手写 1 行结构与 14 行测试。

审核之前的检查，都通过：规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

后续：ADR-065 第 2 条给照 M1 建好的试用库留了一句手动的 `ALTER TABLE`。第 14 片（ADR-067，迁移 0002）把这一句放进 `techvault migrate`，人不必再手动执行。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–11 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s12.py`（SHA-256 `228641227c53ce7f5ed72445055695bc26fa68901e6f834c6ef6b5fe8e72f747`）有 3 个变异体，都改 `database/001_initial.sql` 里的这一条 CHECK：
- 没有 `ai`（ADR-065 以前的样子）；
- 不查作者；
- 多收一个 `model`。

在分离的检出里，每个变异体各跑一次规格校验的 db 档（`scripts/verify.py --profile db`，PostgreSQL 17 实机）。

- `42b13ea`：日志 `t007s12-mutants-42b13ea.log`（SHA-256 `d43ededf19b3615c3c2850a4acf09fdafc160ab5c5de26c4bc13c8f5a38e50de`）。未变异 32 个通过；3 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`42b13ea` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 03:08–03:42 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1230） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2119） |

结果在 `reports/runtime/20261209T110843-gates/gates.json`（SHA-256 `1b0f6fe6282fd61399359a34b681067c69f502ee718e2c2dab99042ca80f0907`），副本在 `reports/runtime/t007s12-gates-42b13ea/`（不入库）。

## 恢复以后：合入第 11 片第 1 轮以后的版本，变异体按所有者的规则重判（2026-12-18）

所有者 2026-12-14 的“先交付”指示让本片暂停在审核以前。2026-12-18 恢复时，本地分支上还有 2026-12-10 没有推送的合并：`15aecbec` 合入当时的第 11 片（`a0deaa97`，第 5 片用例不再撤掉 DNS 替身）。

**合入（`743958b6`）。** 第 11 片在 `af5d6d2f`：合入了第 10 片终版，做完第 1 轮修复，拒绝的检查也改成了断言。合入时只有 `MANIFEST.json` 冲突，重新生成。ADR-065 排在 ADR-064 之后，docs/29 第四十七批排在第四十六批之前，都没有冲突。合入以后在工作树里跑了这些检查（`reports/runtime/t007s12-r1/merge-check-743958b6/`），每项都有内存上限：
- 规格校验 manifest（288 个文件）、reference（413）、design（50）、db（32）四档 PASS；
- docs 档 550 个通过，只有已知的 1 个失败（`test_checkpoints_and_agent_state`）；
- `gen_docs.py --check` 一致，`check_contract_adr.py --base origin/main` 通过。

**变异体重判。** 所有者 2026-12-18 规定：选中的用例全部跑完、至少一个以断言失败，才算杀死；崩溃、别的异常、超时都记为无效。审核以前的 3 个变异体只看了退出码，所以用新的判定脚本 `t007s12-r1/mutants-judged.py` 重跑。变异体照旧取自 `mutants-t007s12.py`；用例照 db 档的跑法（`-W ignore`），加上 `-rf`；每次在有内存上限的作用域里，在分离的检出中跑。

- **在 `743958b6` 上（`judged-before-743958b6.log`）：3 个都无效。** 用例失败了，但不是以断言失败：
  - “没有 `ai`”：写入 `ai` 时 `CheckViolation` 直接穿过用例；
  - “不查作者”“多收一个 `model`”：`pytest.raises` 报 `DID NOT RAISE`，这是 pytest 的 `Failed`，不是 `AssertionError`。
- **只改用例（`4bb6f8f1`）：** 每个作者的写入结果（`written`，或拒绝它的错误类型）作为一个值，由一条断言比较。哪个作者不对，都是这条断言失败。`MANIFEST.json` 重新生成；manifest、db 两档 PASS；`check_contract_adr.py` 通过。
- **在 `4bb6f8f1` 上（`judged-4bb6f8f1.log`）：3 个都以断言失败被杀死。** 未变异的一轮 32 个通过，每次 32 个都跑完。

各文件的 SHA-256（`reports/runtime/t007s12-r1/` 下）：

```
c2820f75a0d9903efb5457252dbee1831439d5bf023ab82266df59a8fadf72b6  mutants-judged.py
994caec619b468cf9aaf57380b38c86208310fa427fe965d17476682976f2d35  judged-before-743958b6.log
88c7f3177d497134a21b3c463b0e003e228284185666ce61fff0da1324bf1450  judged-4bb6f8f1.log
155d79234dc0eb5d28c1cdac8c587ef50fbc73f77a325859dcf610e0c7e63c36  merge-check-743958b6/exits.txt
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  merge-check-743958b6/verify-manifest.out
28947232748649d4b0814982dba815dac83acf340379fdda0e2d2aa50bf029b8  merge-check-743958b6/verify-docs.out
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  merge-check-743958b6/verify-reference.out
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  merge-check-743958b6/verify-design.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  merge-check-743958b6/verify-db.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  merge-check-743958b6/gen-docs.out
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  merge-check-743958b6/contract-adr.out
```

## 审核第 1 轮：0 高 1 中；成立，已修复（2026-12-18）

审核范围 `af5d6d2f..f7ee747c`（第 11 片 `af5d6d2f` 以后本片的全部改动，合入第 11 片的两个合并不在范围内），模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s12-r1/r1-review.json`，启动脚本 `t007s12-r1.sh`）。

审核认为：这一处合同改动有必要，与枚举、内容 schema、接口、决定都一致；ADR-065 对已建好的库的说法成立；提交关系与变更文件的哈希一致。

**R1-F01｜无关的数据库错误会被当作杀死变异体的断言（中）。**

- **核实：成立。** `4bb6f8f1` 的 `written()` 接住任何 `psycopg.Error`，把它的类型交给断言比较。语句超时、锁等待超时这类与作者约束无关的错误，也会成为断言失败，变异体就会因此被算作杀死，与所有者的规则（别的异常、超时都是无效）相反。
- 已记录的三次结果（`judged-4bb6f8f1.log`）都是 `CheckViolation` 与 `written` 的比较，没有别的错误类型，所以没有误判。规则本身的漏洞成立。
- **修复（`3f189af7`，只改用例）：** 只接住 `CheckViolation`，别的数据库错误照样抛出，不成为断言。`MANIFEST.json` 重新生成。
- **修复以后（`fix-r1-3f189af7/`，`judged-3f189af7.log`）：**
  - manifest、db（32 个）两档 PASS，`check_contract_adr.py` 通过；
  - docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`；审核也把它列为后续待办，它与本片无关，在第 11 片以前就有）；
  - 3 个变异体都以断言失败被杀死，每次 32 个用例都跑完。

第 11 片 `2accee53` 的两个辅助函数有同样的问题（接住任何异常）。我照这条意见查到以后，在第 11 片第 2 轮的修复里一起改了（`b77647e8`）。

**后续待办：** `test_checkpoints_and_agent_state` 的失败单独跟踪，不在本片范围内。

各文件的 SHA-256（`reports/runtime/` 下）：

```
340813bdbefd2ea8a387280d30401c2d2ae4c319ef2288b25dba26091a696b83  t007s12-r1/t007s12-r1.sh
09c388f2cf1dac841e559f3264e8f14b1fd20883067aeb581053e16ad53b652e  t007s12-r1/review-r1.out
280187361c3e83b695649aacf8346aea7f11f7e7e2916a9b3e04989f62652ad8  t007s12-r1/r1-review.json
3639159feb659c1faba16f8278a8729a2b58d98e2451b628d78a61eccc15dfc8  t007s12-r1/r1-codex.log
7f706386fe737582fdc0e2ce9f8ac090784215e13e0b9a0f677cf0dab7f50813  t007s12-r1/r1-prompt.md
8a4331793c9e1d49ab550536677380a835ef1a96ffe6349ae7c5265049a3a9a5  t007s12-r1/r1-meta.txt
a776b965cd6c46e9e858daf2f81deb91b4f88c25c39a30220f8f076148257a82  t007s12-r1/judged-3f189af7.log
854f91943b737b61744ffa2673f2a89ffa0067aeaff2d4f780a719e5d57e76b1  t007s12-r1/fix-r1-3f189af7/exits.txt
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s12-r1/fix-r1-3f189af7/verify-manifest.out
613efa2800b631d9fd70310235192fc805d2f05a922f9c66afcc3acc1ac9d30a  t007s12-r1/fix-r1-3f189af7/verify-docs.out
dba3389b63372bdea9134b06daa01c13a4c8077d0121fee6374390d8ef502cee  t007s12-r1/fix-r1-3f189af7/verify-db.out
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s12-r1/fix-r1-3f189af7/contract-adr.out
```

## 审核第 2 轮：通过（0 高 0 中 0 低，2026-12-18）

审核范围 `af5d6d2f..e0ff2658`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s12-r1/r2-review.json`，启动脚本 `t007s12-r2.sh`）。启动参数点名上一轮以后的提交（修复 `3f189af7`，记录 `15b85b4f`、`e0ff2658`），没有转述上一轮的意见。

审核结论：本片可以合并。放开 `ai` 有明确的验收依据，与别的合同和锁定的决定一致；ADR-065 对已建好的库的说法成立；R1-F01 已修复；提交关系、可复算的数字与 SHA-256 都吻合。没有新的意见。

审核没有核对的（照录）：`reports/runtime/` 不在树里，原始日志、变异体结果、门禁的实际输出与它们的哈希无法独立核对；只读，没有实际建库、执行 `ALTER TABLE`、数据库验收用例或变异体；第 13、14 片只把 ADR-066、ADR-067 当背景读，没有审核它们的实现。

**后续待办（审核提出，不在本片范围内，不改代码）：**
- 继续单独跟踪第 11 片以前就有的 `test_checkpoints_and_agent_state` 失败。
- 以后可以在验收用例里核对 `CheckViolation` 的 `diag.constraint_name`，免得将来新加的别的 CHECK 被误当作作者约束的拒绝。

本片审核到此结束：第 1 轮 1 条中级意见已修复，第 2 轮通过。本片改了库的约束（ADR-065），属于合同类改动，随 T007 第 7–14 片的交付 PR 由所有者合并。

各文件的 SHA-256（`reports/runtime/t007s12-r1/` 下）：

```
cfec943f0813a169191d189f04663e2ef59b1523d8f9d190747718db5b469517  t007s12-r2.sh
0270080cb68da204d87d75f84b5dbebdd035182ca1dbcc03b6a1570e60315a5a  review-r2.out
a53145e8f66166348125f24d94843b5151989ab7844d6c974471c3cdd51e11c9  r2-review.json
1f2aacfe48cc47ab201d6f29904993a8e50e1bfb329dd930afb327d5e23ace0c  r2-codex.log
0cdd2d348679e67e187dc973768d495ad02267168c5dc9337b7ce2acbbffbea5  r2-prompt.md
34b0202c1a0db53c589b2e8b9d3782b1aee5dea3a4115d2ba069fbbd57943212  r2-meta.txt
```
