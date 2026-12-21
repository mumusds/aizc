# T046 审核记录：抽取之前先还原代码块（ADR-068）

本任务叠在 T007 第 14 片 `agent/T007-markdown-backfill` 上（审核范围是相对它的三点差异），因为它改的是 T007 的抽取（BACKLOG：T046 依赖 T007）。

审核合同：
- ADR-068 第 1–7 条；
- 它引用的决定 D11，docs/36 第 2–5 节，`contracts/vectors/code_block.json`，`fixtures/code_blocks/`，ADR-054、ADR-056、ADR-057、ADR-061、ADR-064；
- 参考实现 `validation/reference_v2.py` 的 `normalize_code_blocks`（ADR-068 第 2–4 条写明了与它的差异）。

本任务的改动：
- 合同（提交 `e38ebe4`）：ADR-068；docs/29 第五十批；`MANIFEST.json`。
- 实现（提交 `836bb70`，补测试以后 `014d359`、`2692b97`、`2a24a90`）：
  - `backend/app/content/code.py`（新）：代码容器、装饰、行号列、语言、行的还原与首尾清理。
  - `backend/app/content/extract.py`：第 0 步 `code_first`，在清洗的其余各步之前；代码块读第 0 步的结果。
  - `tests/unit/test_content_code.py`（新）：68 个用例。
  - 已有的测试随 ADR-068 第 5 条改（末尾的换行、开头的空行不再算代码）：`tests/unit/test_content_extract.py`、`tests/unit/test_content_markdown.py`、`tests/security/test_content_sandbox.py`。
- 手写约 150 行代码与 230 行测试。

审核之前的检查，都通过：
- `tests/unit/test_content_code.py` 68 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1298 个；
- 与内容有关的安全测试（`test_content_sandbox`、`test_extract_job`、`test_markdown_job`、`test_structure_job`、`test_generated_content_api`、`test_migration_0002`）171 个（`836bb70` 上，`-W error`）；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

还没做的：阅读器里的显示（可复制、横向滚动、保留缩进，docs/36 第 5 节）归阅读器 T008，ADR-068 第 7 条。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本任务的审核排在 T006 第 4–7 片与 T007 第 1–14 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t046-mutants/mutants-t046.py`（SHA-256 `f12c9be3024c4c3b668123d8ac75b75ef8a4d9ff76f0783c8a1091d95a46ab34`）有 40 个变异体，每个去掉或削弱一条规则：
- 装饰：少了某个装饰词（`gutter`；`lineno` 与 `linenos`；`line-number` 与 `line-numbers-rows`；公众号的行号；highlight.js 的行号）；按钮、`copy` 类名不算装饰；
- 文字：不显示的内容、注释也算代码；`<br>` 不换行；
- 行号列：写着什么都算；不论文字、只要是装饰就算；只往上找一层、往上找九层；只看后面的元素；
- 容器：任何单元格都算；有 `<pre>` 的 `code` 单元格也算；
- 语言：不看属性；空属性也算；不看 `brush:`；不合格式也收；不转小写；不看容器里的元素、看 5 个；看 5 层、7 层祖先；
- 行：一个 `<code>` 也逐个成行；嵌套的行也算；不看 `<li>`；
- 清理：不间断空格、回车留着；开头的空行、末尾的空白留着；第一行的缩进去掉；
- 抽取：清洗之后才还原；里面的装饰、旁边的行号列留着；单元格原有的内容留着；不给语言；单元格的代码块位置记成新做的 `<pre>`。

两个变异体是等价的，没有放进脚本：
- 只去掉 `linenos`：`lineno` 包含它。
- 只去掉 `line-numbers-rows`：`line-number` 包含它。

在分离的检出里，每个变异体各跑一次 `tests/unit/test_content_code.py`、`tests/unit/test_content_extract.py` 与 `tests/unit/test_content_markdown.py`（`-x -W error`）。

- `2692b97`：日志 `t046-mutants-2692b97.log`（SHA-256 `7af08169171c49c7ad0e32f4e19e9798c135d4477a3dbfab3ed8ec9dcd13823e`）。未变异 217 个通过；40 个里 39 个被杀，“只往上找一层”活了下来。原因：Pygments 那个用例的正文根是代码自己的 `div`，旁边留下的行号单元格不在正文里，看不出来。
- `2a24a90` 把这个用例放进 `<article>`。日志 `t046-mutants-2a24a90.log`（SHA-256 `df14827b252e6d92aabeecf5a06cfbfef067a2c2fcccec0d268a5347655119d8`）：未变异 217 个通过；40 个变异体全部被杀。这两轮期间机器上没有跑别的测试。

## 门禁

`2a24a90` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 05:12–05:46 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1298） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2148） |

结果在 `reports/runtime/20261209T131209-gates/gates.json`（SHA-256 `2541e88de6f0035a22cbd0491513fa231b2aaeef848d38478959a556614964aa`），副本在 `reports/runtime/t046-gates-2a24a90/`（不入库）。

## 落地到 T007 第 3–14 片（2026-12-20，审核以前）

本任务原先叠在 T007 第 14 片的旧头 `agent/T007-markdown-backfill`（`0dc541b4`）上，一直没有审核。T007 第 6–14 片的交付分支 `agent/T007-s7-s14-land`（`3a365cd4`，PR #125）的抽取，已经由第 3、5 片的修复单元重写过。所以本任务落到那个分支上，新分支是 `agent/T046-code-blocks-land`。审核的基线是 `3a365cd4`；#125 合并以后，main 的文件树与它相同。

**合并（`37e0f53a`，只解决冲突）。** `extract.py` 以落地的清洗为准：
- 模块说明、导入、回答大小的计数（`BLOCK_SKELETON` 等）、表格的状态、代码块上外层的标记（`marks`）、清洗顺序（删除 → 公式 → 表格），都照落地的；
- 第 0 步放在最前；
- 语言改用 `code.py` 的，`CODE_LANGUAGE` 去掉；
- 模块说明第 2、4 步的代码部分改成第 0 步的写法。

`test_content_sandbox.py` 照落地的断言，只把代码末尾的换行去掉。ADR-068 接在 ADR-067 之后，docs/29 第五十批按批号排好。

**合并以后发现的两个缺陷**（落地的已有用例先失败，再补了新用例）：
1. **没有代码的 `<pre>` 连同位置一起去掉。** 前后的文字因此连成一片：`<div>前<pre></pre>后</div>` 成了一段“前后”，标题、列表项、单元格里也一样。只有空白或只有按钮的 `<pre>` 同样如此。落地的清洗把 `<pre>` 当块：单元格里是 `a<pre></pre>b` 得到 `a\nb`（`test_content_tables_math.py` 的已有用例因此失败）。
   - 改为：让位给一个空的 `<pre>`，它不成块，但照样分开前后的文字；没有代码的单元格留空。
2. **公式里的 `<pre>` 也被第 0 步改写。** MathML 的 `annotation-xml` 里的 `<pre>` 被换成第 0 步的代码，公式的 MathML 不再是页面写的样子，违反 ADR-057 第 6、7 条（`test_katex_in_a_formula_is_the_formula_s_mathml_as_written[in code]` 因此失败）。
   - 改为：公式里的不算代码容器。
   - 起初连 `svg` 也一并排除；但 `svg` 整个会被删掉，也没有用例能区分，所以收窄到公式（`36fded22`、`45209ba7`）。

修复以前，新用例与这两个已有用例在 `0fc2816e` 的代码上共 15 个以断言失败（`reports/runtime/t046-land/repro-before-fix.out`）。

**ADR-068 的补充**（`0fc2816e`、`36fded22`）：
- 第 1 条写进上面两处。
- 第 6 条的理由改成现在的情况：T007 的抽取已经合并进 main，但没有部署过。
- 新增第 8 条，写明第 0 步与已有决定的关系。ADR-056 已经在 main 上，只能追加，所以这些说明写在本 ADR 里，原文不改：
  - ADR-056 第 7 条 XHTML `pre` 开头的换行：在代码里是开头的空行，去掉；
  - 第 8 条“原样”：指第 0 步还原以后的代码；
  - 代价里 `pre` 中按钮的文字：按钮是装饰，去掉；
  - ADR-057 第 2、3 条单元格里代码的空白：指第 0 步以后的；
  - XHTML 的 CDATA：是文字，所以在代码里也是代码。

**随第 1 条改的已有用例**（`1dfbee38`）。每一处只改代码首尾的空白、换行符与按钮的预期，原来守护的规则不变：
- `test_content_extract.py`：R1-F04、R1-F10、R2-F11 的各例，XHTML 开头的换行，R7-F02 只有空白的代码（现在没有块，也不解析链接地址）；
- `test_content_markdown.py`；
- `test_content_tables_math.py`：单元格里的代码，只有空格的代码；
- `tests/security/test_markdown_job.py`：CRLF 的缩进代码、列表里的围栏代码。

**变异（新的判定）。** `reports/runtime/t046-land/mutants-t046land.py` 跑本任务原有的 40 个变异体，外加落地的 4 个：
- 原有的 40 个从 `t046-mutants/mutants-t046.py`（SHA-256 `f12c9be3…ab34`）原样读进来；“清洗之后才还原”“不给语言”两个按落地的 `extract.py` 改写了匹配的文字。
- 落地的 4 个：没有代码的 `<pre>` 照合并时的写法去掉；空 `<pre>` 成块；公式里的也算容器；代码块不带外层的标记（落地的规则）。
- 判定照 `t007-s7-s14-land/mutants-r1fix.py`：同样的用例全部跑完，以断言失败才算杀死。原来的脚本凡退出码非零都算杀死。

结果：
- `45209ba7` 上：杀死 41 个，3 个没有杀死：
  - “清洗之后才还原”存活：落地的删除本来就不进 `<pre>`，顺序只在没有 `<pre>` 的 `code` 单元格上看得出，没有用例；
  - “有 `<pre>` 的 `code` 单元格也算”“代码块的位置记成新做的 `<pre>`”是 INCONCLUSIVE：两个都让抽取抛异常（`ValueError`、`KeyError`），不是断言失败。
- `639a897a` 只改用例：
  - 每页都断言读得出来（抛异常就是这条断言失败，原来的错误接在后面）；
  - 清洗不进代码的用例加两个没有 `<pre>` 的 `code` 单元格（广告类名、`aria-hidden`）。
- 改完以后，44 个全部以断言失败杀死，同样跑完 843 个用例。

**检查。** `reports/runtime/t046-land/check.sh 639a897a`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净：
- ruff、ruff format、mypy 通过；
- `tests/unit`、`tests/contract` 与内容有关的安全测试（`test_content_sandbox`、`test_extract_job`、`test_markdown_job`、`test_structure_job`、`test_generated_content_api`、`test_migration_0002`、`test_content_api`）共 3024 个通过（`-W error`）；
- 变异体 44 个全部杀死。

原始结果的 SHA-256（`reports/runtime/t046-land/hashes.txt`）：

```
faf184ae88c488d207d08f132fee21380fc865bba7ea4d06160f4cecc83c9dec  broad-uncommitted.out
c5e41e3a6dcb58a550179b50b5bb3b1711abd2d058b3c05a3e9fc466c842fb9e  check-45209ba7/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-45209ba7/format.out
4b8ca40cdce0c8274ad6224e5dae622659d4a60a665b18aded3ff88c1c59526f  check-45209ba7/format.result
acd96a3e92fb37bc684b5783ea37c1242f76ea737156276a281975cfb623c28a  check-45209ba7/head.txt
f64e990b163a3c270f25241c734aa447f4ef2c51f36d92f91d10e093fd7b4dd4  check-45209ba7/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-45209ba7/mutants.out
907d69f85595c687a66aa0743694bec86797ba5527ebfa60b071df6167ebf4a8  check-45209ba7/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-45209ba7/mypy.out
1b543d4962749e35374155442d7141730a990b2f049be2881797076ad961b49f  check-45209ba7/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-45209ba7/ruff.out
2882eb3c560588193def112650c6b6db81f529fb2a205eb717c6903733420177  check-45209ba7/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-45209ba7/status-after.txt
12c3a7591fa7952580e2b24415ff7c4d736a5001db8f445b645ec6ed8ed08d91  check-45209ba7/tests.out
35e15963ceb462c9e7a190bbeba7194d4bbd744219830245b0905728ecf7d366  check-45209ba7/tests.result
9224a633a37704733c728fc5a1487e0bd85a42a21767548b45bdcc50540e054d  check-639a897a/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-639a897a/format.out
04336bf7e0a2a5f3abf2ad5998807c51b77e88c7d3b2e77cc874a7e17d475143  check-639a897a/format.result
dd96a3b9ccf018834071bc6ac3f1d6424e2ce586ed590b0f80a8da3fad072f1e  check-639a897a/head.txt
a15bfea27ad83b8f8263be21bf4f130b0e6abfa9516f3c5f6c042eb2e0b2a084  check-639a897a/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-639a897a/mutants.out
fc8ffc6497f2232ae9dcf8ee5a46f1aa8b9515f87413e38c9380cb98b0f00b6b  check-639a897a/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-639a897a/mypy.out
09abe70c36a695b7fb5b4f85aef6fe127f5813d3ded16c54dcb1bb5e0ec646d8  check-639a897a/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-639a897a/ruff.out
c8fe5ed0844f8123f73a9d0ca01a1d8b1e6667d967366a96faa221fc25260292  check-639a897a/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-639a897a/status-after.txt
1848991466e1f3ad36e73010eab0d49197ace88c513806343e59dee3277f2402  check-639a897a/tests.out
6a5461737224b06d1e1ccd9bbce323a4af717800b9e1b865fb9268f19166a9d2  check-639a897a/tests.result
e84e056951ee4add1780deb93dff00ed4df2d350d58b6310446766adfe511888  check.sh
2082691dd4c3b45bf147facf52710f13cc5f8573dbcbba27f4ea7b6f930069fa  mutants-t046land.py
5ccaebb2b936c6ae9f9ecb255eb237c829ba0dee9283d6f30f4e74efc42e3659  repro-before-fix.out
629881f5c3e5dd423f5d98a211a21f615c91266dd50be869e62e17ddfb6d810e  unit-uncommitted.out
```

## 审核第 1 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审 `3a365cd4..32bf89d9`：4 高 2 中 1 低，结论 changes_requested。七条都成立，先写会失败的用例再修，13 个用例在修复之前失败（`reports/runtime/t046-land/r1-repro-before.out`：13 failed, 84 passed）。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | 第 0 步做出的 `<pre>` 不带页面的属性，`aria-hidden`、`data-ad`、广告类名与 id 的 `<pre>` 不再被删除，报告里也没有 | 做出的 `<pre>` 带上页面那个的全部属性，删除规则照旧判断（ADR-056 第 3 条） |
| F02 | 高 | 没有 `<pre>` 的 `code` 单元格里插入的 `<pre>` 成了选正文的段落，两个这样的示例并列时正文停在第一个单元格，标题与第二个示例丢失 | 插进单元格的 `<pre>` 记在 `cells` 里，`_found` 给正文打分时不算它 |
| F03 | 高 | 已经作为行号列删掉的 `<pre>` 下一轮还被替换，`ValueError` 让整页读不出；行号 `<pre>` 在代码前面时先被当成代码 | 已经删掉的容器（行号列、装饰、在删掉的容器里）不再读；代码前面的行号 `<pre>` 带着属性让位，仍由代码那一轮当作行号列删掉 |
| F04 | 高 | 页面不显示的元素（`script`、`style`、`template` 等）仍决定行与列表项，`<pre>keep<script class="line">…` 丢掉了 `keep` | 行、列表项与判断语言的前 4 个元素只数页面显示的元素 |
| F05 | 中 | 语言名里含 `copy` 等装饰词（`language-copybook`）时整个代码被当装饰删掉，再归一化一次就没有代码 | 标语言的类名（`language-`、`lang-`）不算装饰 |
| F06 | 中 | 去掉首尾空白的正则在代码内部的长空白上是平方时间 | 改成 `lstrip("\n")` 与 `rstrip()`：与原正则的 `\s` 在全部码位上一致，2 万个随机串结果相同 |
| F07 | 低 | ADR-068 与模块说明说第 0 步在第 1 步之前，实际在 `_pre_newlines`、`_unnest`、`_bounded` 之后；入口说明说 XHTML 的首个换行保留 | ADR-068 第 1 条、模块与入口说明按代码的实际顺序改写 |

提交：`91ee7564`（ADR-068，F01–F05、F07）、`d741f0b9`（代码与用例）、`b90a2ebb`（ADR-068 的 F03 按简化后的写）、`10ef4238`（F03 简化）。

**F03 的简化。** `d741f0b9` 先在循环之前算出所有行号列（`beside`），又检查容器是否已经删掉。两个守卫的变异体都存活（`check-d741f0b9`：53 个里 51 个杀死）：第 0 步的 `<pre>` 带上页面的属性以后，行号 `<pre>` 无论在前在后都会被识别为行号列，预先算的列表不再挡住任何东西。`10ef4238` 去掉了它（第 2 轮订正：这个结论错了，见下一节 R2-F02），只留“已经删掉的不再读”；这条检查由新用例 `<pre>x<pre class="copy">y</pre></pre>` 证明必要：没有它，装饰 `<pre>` 删掉以后再被替换，整页读不出。

**F06 的计时**（`r1-f06-timing.out`，CPU 时间，只作记录；不写成用例里的时间断言）：

| 内部空格 | 原正则 | `lstrip`/`rstrip` |
|---|---|---|
| 10000 | 0.166 s | 0.000002 s |
| 50000 | 3.770 s | 0.000003 s |
| 100000 | 15.095 s | 0.000002 s |

用例 `test_spaces_within_code_are_kept_however_long` 断言 10 万个内部空格原样留下。

**新用例**（`tests/unit/test_content_code.py`）：
- `test_a_pre_s_own_attributes_are_still_cleaned_by`（4 个）；
- `test_highlighted_cells_with_no_pre_are_no_paragraphs_that_pick_the_body`（2 个，向量 `syntaxhighlighter_table_without_pre` 放两次，中间有无段落）；
- `test_a_pre_taken_out_is_not_read_again_nor_one_of_numbers_made_code`（4 个，含嵌套的装饰与行号 `<pre>`）；
- `test_what_no_page_shows_makes_no_line_and_takes_no_place`（3 个）；
- `test_a_language_that_names_a_decoration_word_is_no_decoration`（2 个，写回 HTML 再读一次）；
- `test_spaces_within_code_are_kept_however_long`。

**变异与检查。** `MUT=mutants-t046land-r1b.py check.sh 10ef4238`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净（2026-12-20T07:45–08:09Z）：
- ruff、ruff format、mypy 通过；
- 同样范围的用例 3040 个通过（`-W error`）；
- 变异体 52 个（原有 44 个加本轮 8 个，F03 的两个合成一个）全部以断言失败杀死，每个都跑完 859 个用例。

**后续（只记录）。** 审核提到 `validation/reference_v2.py` 与本实现去开头空行时都保留只有空格或制表符的开头行；docs/36 第 3.4 节的“空行”是否包含这种行，留给合同统一，不在本任务改。

**审核没有核对的。** Codex 的环境没有 Python 3.12 与依赖，没有运行用例与向量；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t046-land/r1-hashes.txt`；`check.sh` 加了 `MUT=` 选项，哈希与审核前不同）：

```
42e7187e9d11f8ff0a90f1b6193b2865221ed68dca3fc4df799522d41d75c1c5  check-10ef4238/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-10ef4238/format.out
2ee2ad19df37a47f67d675172da85aa3e6fcb8c6c98b134f5a326e5153da6100  check-10ef4238/format.result
c82d742fa11f146ad038f9bd9c7458890b3c280770779e751e21b2b5cd6c5483  check-10ef4238/head.txt
07790179a68eb17faae1410604db854c5055a8a66e6d5612cbaf42bb86b42e04  check-10ef4238/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-10ef4238/mutants.out
35be4f604c4bc08cda2fa82df476f2c6361c4d48e5cf5523fc585ba9d0a200d3  check-10ef4238/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-10ef4238/mypy.out
a9f2536f029bbef15093e474a2c8f7450d17c6095ce5a16be0d1e6a820a9281a  check-10ef4238/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-10ef4238/ruff.out
a32037e21d8e523966640837967adf9f7f66d7b05935ac9df85dd8b01c3d8fb1  check-10ef4238/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-10ef4238/status-after.txt
ae2e34410254db7a25a91ac4851b06935dea325993aaaf3b3b1182da84997f31  check-10ef4238/tests.out
2b3597afde426504104a64b964f54b195ebc4c6f1260f61da55b4f422c0a0d5d  check-10ef4238/tests.result
0a6c93af5d99a9995936179cfdc4cc80c29153c1376340324cfa5e6bad1c2eac  check-d741f0b9/exits.txt
ac1fc4dba15b909d7713d5e83da43c8463faf2f7a97c5362b4def6bae846d231  check-d741f0b9/mutants.log
dcd69baddce55262da169cd22e16810454398dbc7eb0c443523a6be9f1a16775  check-d741f0b9/tests.out
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
cd1803a6ee51fe6f2738f48cede907c394de1102db080474d48517fbc677c6d4  mutants-t046land-r1.py
7614124098e2a2dfb5af62cd9fcddf746eeac171150e93f2116f9a4fc65ddbe0  mutants-t046land-r1b.py
8c8c498a3a11012be98ee83417bca346c3f651aeb82b9a9154688e9e7979c6da  r1-f06-timing.out
544cdf0e57bd6029348bb737eee07ff73788905cc4c6a3d5e2f723b32d55f0b0  r1-repro-before.out
1b5ce006c99409e28526524a32e2f65cfed2de6e29669fadbfa4db6812a706f1  review-r1.out
e88d6bfcf0af6153cca61fd797ea43cb0496cbb50fa5f1fd3c9e116806d35241  review-r1.sh
ce52aafcef7533b00d823b418fc9e3fce3ad28b3fe84ec6348786338d62777cb  review-r1/codex.log
c09e79c1fc072112ffb6ec01ee0b3738fcb4cc860c5b6d2b2a201b05c20a6e92  review-r1/meta.txt
847ad802c909b1b521fc2a48438eb09516ceca45614f2ec63f6c987594032c58  review-r1/prompt.md
a05c504b02f73780059be5b9eb253315044cf65b2254809897eb2d3596b71a85  review-r1/review.json
```

## 审核第 2 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 1 轮的修复（`91ee7564`、`b90a2ebb`、`d741f0b9`、`10ef4238`、`73d421dc`）：2 高 2 中 1 低，高、中级合计 4（第 1 轮 6）。五条都成立，先写会失败的用例再修，12 个用例在修复之前失败（`reports/runtime/t046-land/r2-repro-before.out`：12 failed, 100 passed）。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R2-F01 | 高 | 第 0 步的 `<pre>` 带着页面的类名（`line-numbers`）以后，已经还原、只剩数字的代码会被下一段代码当成行号列删掉 | 每个容器在哪个行号列里、它的代码要去掉旁边哪些行号列，都在第 0 步改动页面以前照页面原样定下 |
| R2-F02 | 高 | 去掉预先认定的行号列（`10ef4238`）以后，行号 `<pre>` 轮到自己时把旁边一张写着数字的表格当成行号列删掉 | 被某段代码认作行号列的容器不当容器读；自己只写着数字的容器不去掉旁边的东西（两个这样的并排、旁边没有代码时，两个都读成代码） |
| R2-F03 | 中 | `<template>` 里的 `<pre>` 仍是容器，把模板外显示着的代码当成自己的行号列删掉 | 页面不显示的内容（`SILENT`）里没有容器；找旁边的行号列时也跳过它们 |
| R2-F04 | 中 | `brush: copybook` 的语言名含装饰词时代码被整段去掉（第 1 轮 F05 只排除了 `language-`、`lang-`） | `brush:x` 与 `brush:` 后面那个类名也算标语言，不算装饰 |
| R2-F05 | 低 | 模块说明与 ADR-068 仍说第 0 步在别的步骤读页面以前 | 写明：第 1 步建好树以后、清洗与读正文以前；在它以前只读了标题、语言、`base`、作者、发布时间，并记下元素的位置 |

**订正第 1 轮的结论。** 第 1 轮记录里说预先算的行号列列表“不再挡住任何东西”，所以 `10ef4238` 去掉了它。这个结论错了：两个守卫的变异体存活，只说明当时的用例看不出差别，不说明它多余。R2-F02 的反例就是它挡住的情形。本轮的写法不是加回原来的列表，而是把每个容器的角色都照页面原样先定下。

提交：`3ca2ba58`（ADR-068 第 1、2 条与 docs/29 第五十批）、`3b89e11c`（`code.py`、`extract.py`、`tests/unit/test_content_code.py`）。

**新用例**（`tests/unit/test_content_code.py`）：
- `test_code_made_already_is_no_column_of_the_code_after_it`（3 个）；
- `test_only_code_takes_the_columns_beside_it`（3 个；第 2 个在修复以前就通过：它挡的是“自己只写着数字的容器也去掉旁边的东西”，修复以前行号 `<pre>` 轮不到自己。第 3 轮订正（R3-F08）：第 2 个挡不住这一条，那个行号 `<pre>` 已被前面的代码认作行号列、本来就轮不到自己；挡住它的是第 3 个，第 3 轮另补了没有第三段代码的一个）；
- `test_code_no_page_shows_is_none_and_stands_beside_nothing`（4 个）；
- `test_a_language_that_names_a_decoration_word_is_no_decoration` 加 `brush: copybook`、`brush:copybook`、`brush: lineno; toolbar: false` 三个。

**变异与检查。** `MUT=mutants-t046land-r2.py check.sh 3b89e11c`：上一轮的 52 个（4 个改了匹配的文字：装饰与行号列一起去掉的那一行、跳过容器的条件、标语言的类名），加本轮 7 个：
- 行号列在轮到时才算；
- 被认作行号列的容器也当容器读；
- 只写着数字的容器也去掉旁边的东西；
- 不显示的内容里也算容器；
- 不显示的元素挡在代码与行号列之间；
- `brush:x` 算装饰；
- `brush:` 后面那个类名算装饰。

R2-F05 是说明文字，没有变异体。

结果（`check-3b89e11c`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净，2026-12-20T08:38–09:05Z）：
- ruff、ruff format、mypy 通过；
- 同样范围的用例 3053 个通过（`-W error`）；
- 变异体 59 个全部以断言失败杀死，每个都跑完 872 个用例。

**审核没有核对的。** Codex 的环境没有 Python 3.12 与 BeautifulSoup，它用抽出来的第 0 步函数与简化的节点树对照了 R2-F01、F02、F03；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t046-land/r2-hashes.txt`）：

```
9f9b808cfe9142536be0b72a8f9b985d89a66fc894833a8e8cabcb38f79378f3  check-3b89e11c/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-3b89e11c/format.out
ecae2006286232b27b4689606ca5e709940c8e5bc55390660a6abe2ad044e653  check-3b89e11c/format.result
5902865f45510594cbc2e8dcbd0d55207cce80875cb54f4682edac04cdd084ca  check-3b89e11c/head.txt
b63db9b90cabd5d9daf3d8f8ec33bebc76e4cdd7bf5be594e0e744de859a22dc  check-3b89e11c/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-3b89e11c/mutants.out
d0d7770aa3056ac4fce3d7f8d769c394d7f370fd0ede5e91b5b6f92755d22fba  check-3b89e11c/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-3b89e11c/mypy.out
2455fffd62fddb4171ef0b7c46bec827149f3afb5a4fb3cf7a62feb3c8500ec3  check-3b89e11c/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-3b89e11c/ruff.out
007e2a6bd8fd1fcce2198f07e294ab7b139f1d2d385d854813a201309ea93fcd  check-3b89e11c/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-3b89e11c/status-after.txt
9d2279129f581656927e4f49211c338a13540f25c7dd4d83506057b1f59ed1ca  check-3b89e11c/tests.out
280b63603a6e7184aaaa3e6a2b8ab387b92a938761d70ea42ab3fd03c9a2e994  check-3b89e11c/tests.result
31a2b14b3f96c99394ecf1ba8a371cecbdbf72b826928668fe690888378c5ced  mutants-t046land-r2.py
ba08c9a9d263b64e7367bc978288eb91e8a3cfdeb1bd5412464ffdcadb5238bd  r2-repro-before.out
a661269f04b6c9cbe36d6fac591ad4e4578d69d2b1e07bb114085431b07aa883  review-r2.out
5f1bf2cd883af6d32ce2208a003b1cef250adc999d8eb9027325c09099de1863  review-r2.sh
0e3bc1ccaf079758d93b67752c065024a4421bbf45e7cd5b70754ed4ac9df4b6  review-r2/codex.log
bf1a7ad40c93c3ec8ac6606eeff872099089a810d99178074e2edfc93826cd7a  review-r2/meta.txt
7344455ebc8852bc0ffc7824d899f95ca3a05c1c4af68b64ad0a162ad9e4d592  review-r2/prompt.md
530a09c57c0c30d21624e0ec57530c23036dc16c3024b2bfc8dc04c72b9acc5e  review-r2/review.json
```

## 审核第 3 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 2 轮的修复（`3ca2ba58`、`3b89e11c`、`eb2fb64a`）：2 高 5 中 1 低，高、中级合计 7（第 1、2 轮 6、4）。按收敛检查（第 k 轮 ≥ 第 k−1 轮 ≥ 第 k−2 轮才停）还不停：7 ≥ 4，但 4 < 6。八条都成立，先写会失败的用例再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R3-F01 | 高 | 行号列里的容器（gutter 里的 `<pre>`）也认领旁边的东西：它把 gutter 旁边的数字代码（`<pre class="line-numbers">42</pre>`）认作行号列，自己却只去掉所在的列，那段代码既没读也没去掉，抽取在读块时 `KeyError`，整页失败；`td.code.line-numbers` 时代码读成段落 | 只有照代码读的容器认领：在行号列里的、自己是行号列的都不认领（`code.plan`） |
| R3-F02 | 高 | 带 `line-numbers` 类、只写着数字的代码（`code` 单元格里的 JSON `42`）一律当行号列，旁边真正的 gutter 不再去掉，读成表格 `1\t42` | 说自己是代码的元素不是行号列：它或它所在的单元格类名为 `code`，或它与它前 4 个显示的元素标了语言（`_coded`） |
| R3-F03 | 中 | 广告、隐藏元素里的代码越过 `style` 把外面显示着的数字代码认作行号列去掉，随后广告本身也被删，那段代码丢了 | 认领不越过第 2 步要删的元素：容器自己要删就不找，哪一层祖先要删就不找它与更上层的前后（`dropped`，用 `_why_dropped`） |
| R3-F04 | 中 | `td.code` 里 `<template>` 中的 `<pre>` 让单元格不算容器，模板里的又不算，代码读成带行号的表格 | 单元格里没有“算数的”`<pre>`（`_eligible`：不在公式、不在 `SILENT` 里）就是容器 |
| R3-F05 | 中 | 找前后元素时跳过所有 `script`，写成 TeX 脚本的公式（清洗后是原处的公式）被越过，公式前的数字代码被公式后的代码去掉 | `formula`（`_tex_script`）不跳过 |
| R3-F06 | 中 | 装饰排除只认以 `brush:` 开头的类名，`toolbar:false;brush:copybook`、`toolbar:false;brush: copybook` 的代码被当成 `copy` 装饰整段去掉，而语言识别认得它 | 类名用空格连起来，语言标记（`LANGUAGE_CLASS`、`BRUSH`，与 `language()` 同一组）落在哪些类名上，那些就不算装饰 |
| R3-F07 | 中 | 预判时每个容器都重读旁边那一整列，N 个容器挨着 N 行的列是平方级 | 每个元素是不是行号列，在一次 `plan` 里只判断一次 |
| R3-F08 | 低 | 第 2 轮记录说 `test_only_code_takes_the_columns_beside_it` 第 2 个用例挡住“只写着数字的容器也去掉旁边的东西”，其实那个行号 `<pre>` 已被前面的代码认领、轮不到自己；`claimed` 的说明漏了“类名含装饰词”这一条件 | 第 2 轮那一行就地注明订正；补上“独立行号 `<pre>` 挨着数字数据表、没有第三段代码”的用例；`_numbers` 与 ADR-068 写明装饰类名的条件 |

提交：`6c7ed651`（ADR-068 第 1、2 条与 docs/29 第五十批）、`2cf970d5`（`code.py`、`extract.py`、`tests/unit/test_content_code.py`）、`6fc36137`（补两组用例）。

**复现。** 新用例对受审代码（`eb2fb64a` 的 `backend/app/content`）跑：
- `reports/runtime/t046-land/r3-repro/before.out`：22 failed, 118 passed（`2cf970d5` 的用例，修复暂存在 stash）；
- `reports/runtime/t046-land/r3-repro2/before.out`：28 failed, 121 passed（`6fc36137` 的用例，受审代码检出覆盖修复，跑完从 HEAD 还原）。

`r3-repro/mistaken/` 是一次误跑：修复已提交，stash 没东西可暂存，用例跑在修复后的代码上（149 passed），不是复现，留着备查（见其中 `NOTE.txt`）。

**新用例**（`tests/unit/test_content_code.py`）：
- `test_code_in_a_column_takes_nothing_beside_it`（3 个，F01）；
- `test_code_and_columns_in_any_order_are_read`（8 个，每个 64 页：8 种片段任取三个的所有排列，每页都要读得出来，显示着的 `<pre>x</pre>` 一个不少；F01）；
- `test_code_that_says_it_is_code_takes_its_gutter_whatever_it_says`（2 个）与 `test_code_that_gives_its_language_is_no_column_of_code_beside_it`（6 个，F02）；
- `test_code_cleaning_drops_takes_no_column_outside_what_it_drops`（3 个，F03，连清洗记录一起核对）与 `test_code_the_page_shows_takes_a_gutter_cleaning_drops`（1 个：只限认领的一方，修复以前也通过）；
- `test_a_pre_no_page_shows_leaves_a_cell_classed_code_its_code`（2 个，F04；没有模板的那个修复以前也通过，作对照）；
- `test_math_a_page_writes_as_a_script_stands_between_code_and_a_column`（3 个，F05；普通脚本的那个修复以前也通过）；
- `test_a_language_that_names_a_decoration_word_is_no_decoration` 加两个、`test_decoration_beside_a_language_label_is_still_decoration`（2 个，修复以前也通过：真正的复制按钮与行号仍去掉；F06）；
- `test_whether_an_element_is_a_column_is_read_once`（F07：200 个容器挨着 200 行的列，每个元素只判断一次）；
- `test_only_code_takes_the_columns_beside_it` 加一个（F08）；`test_code_made_already_is_no_column_of_the_code_after_it` 加上不标语言的 3 个（标了语言的代码按 F02 不再是行号列，第 2 轮 F01 的预判只有不标语言时才看得出来）。

**变异与检查。** `MUT=mutants-t046land-r3.py check.sh 6fc36137`：上一轮的 59 个（12 个按修复后的写法改了匹配的文字，去掉的规则不变；第 2 轮 F01 的那个改为轮到时用 `code.plan` 在已改动的页面上重算），加本轮 13 个：
- 在行号列里的容器也认领（F01）；
- 说自己是代码的也算行号列；`code` 单元格里的不算说了；标了语言的不算说了；只看它自己、不看里面的元素（F02，4 个）；
- 越过要删的元素认领；不把 `_why_dropped` 交给 `plan`（F03，2 个）；
- 模板里的 `<pre>` 也让单元格不算容器（F04）；
- TeX 脚本也跳过；不把 `_tex_script` 交给 `plan`（F05，2 个）；
- 语言标记只认类名开头的；类名整个落在标记里才算（F06，2 个）；
- 每次都重新判断（F07）。

R3-F08 是记录与说明文字，没有变异体。

结果（`check-6fc36137`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净，2026-12-20T09:26–09:57Z）：
- ruff、ruff format、mypy 通过；
- 同样范围的用例 3090 个通过（`-W error`）；
- 变异体 72 个全部以断言失败杀死，每个都跑完 909 个用例。

**审核没有核对的。** Codex 的环境没有 Python 3.12、BeautifulSoup 与 Pydantic，它用标准库的 HTMLParser 与简化的节点树加载第 0 步与抽取的函数做对照（10 条向量、教程页与第 2 轮新断言都符合预期）；`reports/runtime` 在它的读取范围之外。上面的检查在本机跑过。

原始结果的 SHA-256（`reports/runtime/t046-land/r3-hashes.txt`）：

```
869bbe3e441f418a87b7b87777731204925314b6d9b6068b7ee795fd1fd0aaf4  check-6fc36137/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-6fc36137/format.out
3eca343989f4e9fc9f4c3a322f157cefb4eace42d835f32f7d57262efae4da59  check-6fc36137/format.result
782b53764620dbfdc09d7e998de2c144129e62090b159de9f828aa92d44420c1  check-6fc36137/head.txt
882bd4e87e25a8d98e4d1b6f225f750ad082a776747fef84f8ca53a0fd1f7170  check-6fc36137/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-6fc36137/mutants.out
f8e11dc634731d2ab162d81d3923f3e5140d19f71abeb9fe677e8d07d08c666f  check-6fc36137/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-6fc36137/mypy.out
fffcbf2b0a59782d19888dcf9ff29bdc38dd18e9b873264e68797182aca6fad4  check-6fc36137/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-6fc36137/ruff.out
a2998740ce70d781b07840853047b63df5225e3a4258c7d21bfd13cf3ac27045  check-6fc36137/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-6fc36137/status-after.txt
eefbcf8e2b67cade4b542dec02d938a9a031c033c35b80a06ba659b8bca3ec5e  check-6fc36137/tests.out
0c391e11247a271b6ded91b35d819b56a4e2bb084af74dc59754543b1afbff14  check-6fc36137/tests.result
e8c482356a1f9f42eed9c41ddc954dda4cac42735afb74ac84dfceaed810cc5a  mutants-t046land-r3.py
95127f11c5ec562b6b22a71cad9a0548a45ef112022bcd3ec3d6cc17e25feef2  r3-repro.sh
918ac13189f9b1c75a9955cacc5c1f5b4118e39468b5551d720576d1db67f4a5  r3-repro2.sh
0a5fa4be0f3c929fa71540a2318651ff346224ca122889dae8ab377fdc351f33  r3-repro/before.out
efb0f29bf9fb32f8f2fb7d70a014b2d0ba217cc7656d08a9b00ef619c579ece3  r3-repro/before.result
7927b02c3dcea02b6002a99562a6fb5dc7fe4f8783de18906ff585db338ca47d  r3-repro/exits.txt
ec4734dc01ad097e7304c3caaa8c4e74c7ebfc111859be0fbaf9aceb9456e240  r3-repro/tree.txt
20e8ac9625e993921ff6e80c0b91d24a4be0502d6aa108328ded63c9511cf120  r3-repro/mistaken/NOTE.txt
3b3f73e52bc55f095ed4f6b0966e605eebb152c9068b03a8b7e3aded31423b7f  r3-repro/mistaken/before2.out
bab1d4b85967df6f8f036770d3d58b31f8fac7c2a9d604fcfe954cc6deb56071  r3-repro/mistaken/before2.result
ff751baa9daa47af27bea099ab2ecb035a0f3eda0e5d86e9784f85fe2946e683  r3-repro/mistaken/tree-before2.txt
01974ac44d61aa6ee1694c6d789f62a95f6af0a98074017d16da4a1360c01f88  r3-repro2/before.out
aa3dba5f94fd9b35585f3cb0fe36554e04264941d9dfec9dd29777cc42a14236  r3-repro2/before.result
765a1f3f11bf4172342e1a2b43b49abfce1059fd8f0a277a91a42c9ca9675d0c  r3-repro2/exits.txt
bbab76389e1481f48ec75492680900b8f8789a5131cccbb9c9f45ecba5fd1884  r3-repro2/tree-before.txt
914965d8ca10f1a75ac7803ad7ec9efa0b9f8db53817d7888497ccbddfbcd871  review-r3.out
70e757634eefd88c75ac05409d6ebab18195052fc7c455778ff64967294e5ead  review-r3.sh
1d7e8ab210b3913394a1911e88c8e1b8fe4dcad4be2579ce9824f2f190e026c8  review-r3/codex.log
1319f741e40a421f4c90ec2e576b231555a19841eb69be00da1103fbee44f257  review-r3/meta.txt
607c93ed43cab6cb0c15c4dbce4079ec9b758fd7015e130846c8fc777ed083e9  review-r3/prompt.md
4f4866286acdb18cad425d905e5ea891b6568e88a58dfd3b9f384d24cff0be74  review-r3/review.json
```

## 审核第 4 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 3 轮的修复（`6c7ed651`、`2cf970d5`、`6fc36137`、`626e013f`）：4 高 2 中，没有低级，高、中级合计 6（第 1–3 轮 6、4、7）。按收敛检查不停：6 < 7。六条都成立，先写会失败的用例再修。

**审核合同的一处偏差。** 第 2、3 轮给 Codex 的“本轮重点”里概括了上一轮的意见（`review-r2.sh`、`review-r3.sh`），不合 codex-review 第 8 条（第 2 轮起只告诉它上一轮之后的修复提交是哪几个）。本轮起只列修复提交（`review-r4.sh`）。那两轮的意见照样逐条核实过，记录如上。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R4-F01 | 高 | `_coded` 只看直接父元素是不是 `td.code`：单元格里多包一层（`div.highlight`）的数字代码又被当成行号列，或旁边的 gutter 没去掉、读成表格 | `<pre>` 看它最近的单元格（不越过外层表格） |
| R4-F02 | 高 | 找容器所在的行号列时没有清洗边界：隐藏的 `<pre>`、广告里的 `<pre>` 把外面只写着数字的 `no-gutters` 连同正文一起去掉 | 要删的容器不在行号列里；往上找到要删的祖先为止 |
| R4-F03 | 高 | TeX 脚本不再被跳过以后，类名标着行号的公式本身会被当成行号列；包着公式的装饰元素也会（`_strings` 跳过脚本，只剩空白） | 公式（TeX 脚本、MathML）与里面有公式的元素不是行号列 |
| R4-F04 | 高 | 第 3 轮的标记区间只认语言正则匹配得上的值：`language-{.line-numbers}`（markdown-it 照围栏信息串写出）的代码被当成装饰整段去掉 | 语言标记不论值（`LABELLED`），装饰与“说自己是代码”都用它 |
| R4-F05 | 中 | `_named` 为每个类名把全部标记区间查一遍，平方级 | 类名与标记都按先后，一次走完；`r4-f05-timing.out`：16000 个类名从 1.94 秒降到 0.004 秒 |
| R4-F06 | 中 | 用例没有守住“同一元素上只有标记落在的类名免于装饰判断” | 语言标记与复制按钮、行号同在一个元素上的 4 个用例 |

后续待办（Codex 的 `follow_ups`）：页面元数据（title、meta）的查找也会读到 `<pre>` 里的同名元素。这是落地以前就有的行为（ADR-056 第 11 条），与 ADR-068 第 1 条“在它以前读页面的……都不进代码”的说法要另行核对，不在本轮改。

提交：`ff4ba287`（ADR-068 第 1、2 条与 docs/29 第五十批）、`228e4b23`（`code.py`、`tests/unit/test_content_code.py`、`tests/unit/test_content_markdown.py`）、`2a0eebc8`（最近单元格的用例）。

**复现。** 新用例（那时还没提交）对受审代码（`626e013f` 的 `backend/`，修复暂存在 stash，跑完还原；`r4-repro.sh`）：`reports/runtime/t046-land/r4-repro/before.out`，13 failed, 270 passed。11 个以断言失败；Markdown 的两个围栏以 `ValueError` 失败：代码块整个被当成装饰去掉，用例取唯一的代码块时解包落空，缺陷本身照样复现，但不是断言，F04 由下面的变异体再证一次。没有失败的：R4-F06 的 4 个（受审代码也对，它们守的是变异体“有标记的元素整个免于装饰判断”）。嵌套表格的那个用例（`2a0eebc8`）是复现以后加的，不在其中。

**新用例**：
- `test_code_wrapped_in_a_cell_classed_code_is_code`（3 个；第 3 个是嵌套表格，守“最近的单元格”，即下面的变异体“越过嵌套表格找 `code` 单元格”）；
- `test_code_cleaning_drops_is_in_no_column_outside_what_it_drops`（2 个，连清洗记录一起核对）；
- `test_a_formula_is_no_column_nor_what_holds_one`（4 个：行间 TeX、包着 TeX 的 `no-gutters`、MathML、包着行内 MathML 的元素）；
- `test_a_label_no_language_reads_is_still_no_decoration`（3 个）与 Markdown 的两个围栏（`{.line-numbers}`、`{.python,linenos=true}`）；
- `test_a_label_keeps_only_its_own_classes_from_decoration`（4 个）。

**变异与检查。** `MUT=mutants-t046land-r4.py check.sh 2a0eebc8`：上一轮的 72 个（8 个按修复后的写法改了匹配的文字），加本轮 10 个：
- 单元格只看直接父元素；越过嵌套表格找 `code` 单元格（F01，2 个）；
- 要删的容器也找所在的行号列；越过要删的祖先找（F02，2 个）；
- 公式也算行号列；里面的 TeX 脚本不算；MathML 不算；里面的 MathML 不算（F03，4 个）；
- 语言标记只认语言正则匹配得上的值（F04）；
- 有标记的元素整个免于装饰判断（F06）。

R4-F05 是时间上的事，没有用例断言时间，也就没有变异体；计时见上。

检查（`reports/runtime/t046-land/check-2a0eebc8/`，2026-12-20 10:41–11:16Z）：ruff、格式、mypy 通过；单元、合同与内容安全用例 3108 个通过；变异体 82 个全部以断言失败杀死，每个都跑满未变异时的 927 个用例（`ran=927/927`）；跑完树仍干净。

**审核没有核对的。** Codex 的环境没有 Python 3.12、BeautifulSoup 与 Pydantic，markdown-it-py 是 3.0.0（锁定的是 4.3.0），它用简化的节点树对照；Markdown 路径的结论是它推断的，本机用锁定的 4.3.0 跑了上面的两个围栏用例。`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/r4-hashes.txt`）：

```
7b94160d2e421cdeda89b8f2a02ab2379c020a1b83e83e09fe1d70d74506901c  check-2a0eebc8/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-2a0eebc8/format.out
58e40d37aed3d5df277f5a0c0676b880ebdfb03384d4e35f8b6826e2172f4e80  check-2a0eebc8/format.result
b03a086e2e1e079a833a409cc62418f9a4d6b7df7aaa553dbc4ddf6699075782  check-2a0eebc8/head.txt
b415a341e887a07c82adb2de0cd2691cf0127d7c23d79016c6a63a7db9fd164c  check-2a0eebc8/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2a0eebc8/mutants.out
5b8fc6f5d487419c84622f9d0e5142d6e687378c7fd15eb58c790803a79348c3  check-2a0eebc8/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-2a0eebc8/mypy.out
9fb99ba9ac10a3824a600083880d71aa2158f42d26d2b2fd794ada0aeb69fa9d  check-2a0eebc8/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-2a0eebc8/ruff.out
eba72d8cdefb462dd089849791664f847d12f39e6d64e31f71f1b9bec024ea1b  check-2a0eebc8/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2a0eebc8/status-after.txt
335302a00aabe701c4d9c98d3127bcea5be84172981917fe144c5c8fcaf0efee  check-2a0eebc8/tests.out
c9aa4593fa37ba0f4365622729664b98b0b09127ffbd3b688a1e26c1957fa82d  check-2a0eebc8/tests.result
24e8698af09ee3e6ccb31d2ec0564743798e7a61204105731576b7aefd027fdc  mutants-t046land-r4.py
0b8e2b04aa6e197a3fb7fc87e19ba718b216e5c9a480073e50936a6956f1f82d  r4-repro.sh
182e0f18a59ac3fb1c237398005d7beac66872f1e19d8fea3b0d7a5294d3fb98  r4-repro/before.out
4d25007f46d4147a844d1289736f512f48b7bdb4d34e1e229a75993c123eb901  r4-repro/before.result
4bf688674c9198d899a2d8c4e50926f8ea3c5a1b587ab3f9992ae18c24a7e4fb  r4-repro/exits.txt
3de901392f23f6dd77c56c3b8b513966bce8e78bac65306cda669b3c5e9d141f  r4-repro/tree.txt
34c4ac938c29ea073caecaa9933fed2f7789905dcf96b2283666544d461cd2d3  r4-f05-timing.py
9bf844cc7753381990c7371739d8fca57f23e1b29d76f715645c47426264c19f  r4-f05-timing.out
4cb16aede06108f702cc080d64a01dc4869b3477d7fb8d1b8b1eaf8c0608131a  review-r4.out
b824156753c052eed4390249cafea4f55d676c4d33d9374b1e336fcccfd1e391  review-r4.sh
02438d4afdabd174e2d358c8f411d3547ea9607ff932404185d1c8f66b74c7bb  review-r4/codex.log
c13f4e25af299981c767cd85366c8b12668a2450d5cb77cee6bc97c7a09a52f6  review-r4/meta.txt
00522aea32474d40e94d813c3aa69413ef2e03acbe971cc59192f9bdf3696419  review-r4/prompt.md
ca749c30df360f478c5c5609a4e170697532b322607309b9e4f66a0170f2daf7  review-r4/review.json
```

## 审核第 5 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 4 轮的修复（`ff4ba287`、`228e4b23`、`2a0eebc8`、`9a10f961`），本轮重点只列这几个提交（`review-r5.sh`）：4 高 3 中，没有低级，高、中级合计 7（第 1–4 轮 6、4、7、6）。按收敛检查不停：7 ≥ 6，但 6 < 7。七条都成立：每条先用产品的抽取（BeautifulSoup，锁定的依赖）对照了受审代码、`626e013f` 与落地基线 `3a365cd4`（`reports/runtime/t046-land/r5-verify/`），再写会失败的用例、再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R5-F01 | 高 | 第 4 轮把“单元格类名 `code`”只用于 `<pre>`：`td.code` 里包着代码、类名含 `no-gutters` 的 `div` 被当成行号列，连同代码 `42` 去掉（`626e013f` 看直接父单元格，保留着它）。第 4 轮的回归 | 任何元素所在的最近单元格类名为 `code`，它都是代码（`in_code_cell`） |
| R5-F02 | 高 | 高亮表格（`td.gutter` + `td.code > div.highlight > pre`）去掉 gutter 以后成了布局表，原有的 `<pre>` 仍算段落；没有 `article` 的页面里第一个示例被选成正文，标题、正文与第二个示例都丢了。不只是第 4 轮的：普通的 `<pre>a = 1</pre>` 在 `626e013f` 也一样（`3a365cd4` 把两张表都读成表格） | `code` 单元格里原有的 `<pre>` 还原以后也登记为“不算段落”（同第 1 轮 F02 给没有 `<pre>` 的单元格的） |
| R5-F03 | 高 | `<pre>` 里的 TeX 脚本被算成公式：那个 `<pre>`（类名标着行号、别的什么也没写）不再是行号列，转而把旁边的数字代码当成自己的行号列去掉。第 4 轮的回归 | 找公式时不进 `<pre>` 与页面不显示的元素（模板里的 MathML 也不算） |
| R5-F04 | 高 | 只有图片的布局行 `div.row.no-gutters` 没有字，被当成空的行号列，图片与替代文字在图片抽取以前就去掉了。T046 原有的，`626e013f` 也一样 | 是、或含页面显示的图片或分隔线（`img`、`hr`）的元素不是行号列；公众号空 `<li>` 的行号列照旧 |
| R5-F05 | 中 | 合成一条正则以后，`language-js;brush: copybook` 的第一个匹配吞掉了 `brush:`，后面的 `copybook` 被当成装饰词，代码整段去掉。第 4 轮的回归 | 类名开头的语言标记与任何位置的 `brush:` 各找各的，按起点排序（重叠不必合并：一个类名落在“没在它以前结束、在它结束以前开始”的标记里就算） |
| R5-F06 | 中 | 最近单元格的查找越过了内层表格：外层 `td.code` 里一张表格的标题（`caption`）里的 `<pre class="lineno">1</pre>` 算成了代码，标题从 `x` 变成 `1x` | 往上先遇到 `table` 就不在任何单元格里 |
| R5-F07 | 中 | 空的 `data-lang`、`data-language` 不算标语言，类名标着行号的数字代码照样被当成行号列；用例没有守住“语言标记不论值都说明是代码”这条（把 `_labelled` 退回 `626e013f` 的写法，用例全过） | 属性在就算，不论值；用例：空的两种属性、`language-{.line-numbers}`、`lang-{x}` 的数字代码与旁边的代码都保留 |

后续待办（Codex 的 `follow_ups`，与第 4 轮的同一件事）：页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素，ADR-068 第 1 条与 `extract.py` 模块说明里“读页面的范围”要另行核对，不在本轮改。

提交：`eceb9861`（ADR-068 第 1、2 条，docs/29 第五十批，MANIFEST）、`471bb094`（`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`）。

**复现。** 新用例写好、修复还没写进代码时（受审的代码 `9a10f961`，修复暂存起来），新用例 15 个失败，都是断言失败（`reports/runtime/t046-land/r5-repro2/before.out`：15 failed，167 passed）。第一次复现（`r5-repro/`，14 个失败）里 F03 模板的用例用的页面在修复以前也读对了，分不出修没修，换了页面（模板里的 MathML 挨着行号与 `<pre>`）重跑，就是 `r5-repro2`。

**新用例**（`tests/unit/test_content_code.py`）：
- `test_what_wraps_code_in_a_cell_classed_code_is_no_column`（2 个，F01：有没有旁边的 gutter）；
- `test_highlighted_tables_with_a_pre_are_no_paragraphs_that_pick_the_body`（2 个，F02：`pre.line-numbers` 与普通的 `<pre>`，没有 `article`，核对全部块与顺序）；
- `test_a_formula_in_code_or_in_what_no_page_shows_is_none`（2 个，F03：`<pre>` 里的 TeX 脚本、模板里的 MathML）；
- `test_an_image_or_a_rule_is_in_no_column`（4 个，F04：布局行里的图片、gutter 单元格里的图片、`hr.gutter`、`img.gutter`）；
- `test_a_brush_label_in_a_language_s_class_is_still_a_label`（2 个，F05）；
- `test_a_cell_is_none_across_a_table_of_its_own`（F06）；
- `test_a_label_no_language_reads_still_says_numbers_are_code`（4 个，F07）。

**变异与检查。** `MUT=mutants-t046land-r5.py check.sh <head>`：上一轮的 82 个（14 个按修复后的写法改了匹配的文字，去掉的规则不变），加本轮 11 个：
- 包着代码的元素不看单元格（F01）；高亮程序的 `<pre>` 算段落（F02）；
- `<pre>` 里的公式算、不显示的元素里的公式算（F03）；
- 图片与分隔线都不管、分隔线不管、元素自己是图片不管（F04）；
- 语言标记合成一条正则（F05）；单元格越过表格（F06）；
- 空属性不算标语言、标记只认 `set_code_language` 读得出的（F07）。

检查 `check-471bb094/`（2026-12-20T12:11–12:50Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作区都干净：
- ruff、ruff format、mypy 通过；
- `tests/unit`、`tests/contract` 与内容有关的安全测试共 3125 个通过（`-W error`）；
- 变异体 93 个全部以断言失败杀死，每个都跑完 944 个用例。

**审核没有核对的。** Codex 的环境只有 Python 3.14，没有 BeautifulSoup 与 Pydantic，markdown-it-py 是 3.0.0；它用标准库 `HTMLParser` 搭的简化节点树对照，输出只在它那次会话里。上面的七条都在本机用锁定的依赖复核过。`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/r5-hashes.txt`）：

```
f09dd9c4e4f24d4ec992f4cefb60fc5276b7922baa102a06500ba92e9da8e19e  check-471bb094/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-471bb094/format.out
550b35c635b8ddbdd360ccb306c04ebce3d0490f9571d30c85d091ddf0893496  check-471bb094/format.result
bf91964e79636a96a93cc19fbcfa124922e8fa8a945bc825ba6ce811bdef7c1c  check-471bb094/head.txt
b7976ec4f4226aaee76f4f2b3caa0d17321859da06da308f487d7cef97b3a277  check-471bb094/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-471bb094/mutants.out
5839e4cdb9e2e09f2e09ac254738a8c4fa3a0e0206b0b0e34bcdc41c511bbcbe  check-471bb094/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-471bb094/mypy.out
3596e1daa41ff123d55b7a56fe20c0657644f9bf543a156be761ec1c4f38be7f  check-471bb094/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-471bb094/ruff.out
292d458878c04e43a4cfa011370d7325be9caf31f3e94eaf8f4bec9b1f53bf44  check-471bb094/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-471bb094/status-after.txt
a678140469abd024b31a2aa5e87b4976befcdb525fe60dac2865a72b9a7849ae  check-471bb094/tests.out
36d9b6ec6452f5b76d9900dc570ead3a5f63bcebff8faac35cccf2999a176a89  check-471bb094/tests.result
630998a26e6181e57bcddf71bdfb36c9a837d7bfd084f7a7e9be9438c5f327d2  mutants-t046land-r5.py
b1902c4f62b286dc12dc65f4b91bd11777bccf6ae983c33fc45c6365798ee0ae  r5-repro/before.out
0ac41d3797a53053cf9b0fec83b5de9fe7e5f1b6a2dde5773fa8ca33b8118e77  r5-repro/before.result
40d6cb01fda889f43e332d6e3be9babcb98b290f9fbe04644c2482a9fc6586ce  r5-repro/exits.txt
7aa516849359c7bcd2aa4d90669f098baa3cc6f9301a3da86ad8fe58ed2313c6  r5-repro/tree.txt
407a323e97c98caed1b51476373bd862fdafe8858b70c8f7d25e06b55d28d349  r5-repro.sh
995570a3aa12e9c9e884fe7021c1b2f2cdcfc1127632f019fb42697f6a2784ac  r5-repro2/before.out
f4809430dc8bb9cf5ca2eb2e92dc2a67ced75e2d2e2eb3910ba6db7c9b9328ad  r5-repro2/before.result
9fbbeffa450456e6af3337da91e7ca8d8254c6e54cb076d3a4f8a1bd3c2f0911  r5-repro2/exits.txt
7aa516849359c7bcd2aa4d90669f098baa3cc6f9301a3da86ad8fe58ed2313c6  r5-repro2/tree.txt
33c3cc7f4740d3e1c34671d32ffbaa808d5ebc86fad267414de5f468a8edb499  r5-repro2.sh
72efa9f733c672a8e6e6db7faf86af76a64a2375184b1164781b6d270bd6afdb  r5-verify/3a365cd4.out
878f33246335d352cb7e347a442d1c789f79f7eb7a87cf86b8437ebaf03fffc5  r5-verify/626e013f.out
2225c3e9fb513265f747217ffa15b82e573d26114771f5d559cb9d0ad42aa642  r5-verify/9a10f961.out
45b0bc555fb0804734c67916e285d76200f01def4fd957a0d901f23b52281ad7  r5-verify/WORK.out
815b4162b6a4f2edc036166e2736bbc3595324d999292bca0d0f48d948c237de  r5-verify/check.py
debb8ea7b492c1974d9fb00cd5af2dd59c39f95eff479c24690c759d4e12b48b  r5-verify/check2.py
0d6b5b83c18af7145f702a1b756a7275e825e4aece2ec45579c3b3a5b7bacfff  r5-verify/check3.py
bb7a06684790284e3baf661b3fa80389c382c141a134b81e9fca2bfe0b6dd326  r5-verify/run.sh
d9a4559deac08047a228ae1b6c1cedda8a76ded5457e0f5e06bebd5c2ad07071  review-r5.out
a79e6af755e3411657d09cc48c44127ad52fb58a6cb6a7f250736dfd0bc006ec  review-r5.sh
0b7cd6c1f253fb0ea1a29dca0b6185e9e59992353c5c72f2a28d6e0b4067fd94  review-r5/codex.log
2a49d61fbae64940093cb63520d1ca04f1ab24782861b4a3d85ab8e5ed9cd524  review-r5/meta.txt
38bbff7f3415ba0a4429ef60630ca7592162dfdebb0a6cf5f25ed87d2d0cfbe5  review-r5/prompt.md
d9f73163aefd22b30397b1dee11281df2db2e98c60d3b52db73ae14d91c169b0  review-r5/review.json
```


## 审核第 6 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 5 轮的修复（`eceb9861`、`471bb094`、`f2204565`），本轮重点只列这几个提交（`review-r6.sh`）：4 高 2 中，没有低级，高、中级合计 6（第 1–5 轮 6、4、7、6、7）。按收敛检查不停：6 < 7。六条都成立：每条先用产品的抽取（BeautifulSoup，锁定的依赖）对照了受审代码、`9a10f961` 与落地基线 `3a365cd4`（`reports/runtime/t046-land/r6-verify/`），再写会失败的用例、再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R6-F01 | 高 | 第 5 轮把 `code` 单元格里原有的 `<pre>` 一律登记为“不算段落”，没分高亮表格与数据表：`<td class="code"><pre>404</pre></td><td>Not Found</td>` 的数据表旁边有 `aside` 时，唯一的段落被排除，正文选成了 `aside`，标题与整张表都丢了。第 5 轮的回归 | 还原的 `<pre>` 所在的表格是数据表时照样算正文选择的段落（`_found` 收到数据表的清单） |
| R6-F02 | 高 | 类名含 `no-gutters` 的数据行（`<td class="code">404</td><td>2</td>`）只有数字，整行被当成行号列去掉，`code` 单元格也跟着去掉。T046 原有的，`9a10f961` 也一样 | 里面有说自己是代码的 `<pre>`、单元格（`_coded`）的元素不是行号列 |
| R6-F03 | 高 | 空的 `data-lang` 让一个去掉装饰以后什么也没有的 `<pre>` 也去掉旁边的 `pre.line-numbers`（`42`），结果什么都不剩。第 5 轮 F07 的回归 | 容器去掉装饰以后还有字（`_says`），才去掉旁边的行号列 |
| R6-F04 | 高 | 第 5 轮的“含图片的元素不是行号列”也数了 `<pre>` 里的图片与清洗要删的图片（宽 1 的追踪像素）：`pre.line-numbers` 里一张追踪像素让它去掉旁边的 `42`；`td.gutter` 里的像素让高亮表格成了数据表。第 5 轮的回归 | 找图片、分隔线时不进 `<pre>`，跳过清洗要删的元素 |
| R6-F05 | 中 | 第 5 轮 F01 把“在 `code` 单元格里”用到了单元格里的任何元素，公众号的行号 `ul` 包在单格 `td.code` 里也成了代码，多出一个列表与三个空列表项。第 5 轮的回归 | 单元格里只有原有的 `<pre>` 与包着代码的元素算代码，代码旁边的行号列照样去掉 |
| R6-F06 | 中 | `brush:js;brush: copybook`：一个 `brush:` 匹配到 `;` 以后的 `brush:`，第二个标记的 `copybook` 被当成装饰词，代码整段去掉。T046 原有的 | 一个 `brush:` 标记到 `;` 为止 |

后续待办（Codex 的 `follow_ups`，与第 4、5 轮的同一件事）：页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素，ADR-068 第 1 条与 `extract.py` 模块说明里“读页面的范围”要另行核对，不在本轮改。

提交：`5541883a`（ADR-068 第 1、2 条，docs/29 第五十批，MANIFEST）、`b05138bb`（`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`）。

**复现。** 新用例写好、修复还没写进代码时（受审的代码 `f2204565`），新用例 11 个失败，都是断言失败（`reports/runtime/t046-land/r6-repro/before.out`：11 failed，184 passed）；F06 的两个对照（`brush: js;brush:copybook`、`brush:js; brush:copybook`）修复以前也通过。

**新用例**（`tests/unit/test_content_code.py`，按块的种类核对的 `kinds` 助手）：
- `test_code_in_a_table_of_data_counts_for_the_body`（2 个，F01：单元格里有没有 `<pre>`）；
- `test_a_row_of_numbers_with_code_in_it_is_no_column`（2 个，F02：单元格里有没有 `<pre>`）；
- `test_a_container_with_no_code_takes_no_column`（2 个，F03：标着行号与空 `data-lang` 的、只有复制按钮的）；
- `test_an_image_in_code_or_one_cleaning_drops_is_no_content_of_a_column`（2 个，F04：`<pre>` 里的追踪像素、gutter 单元格里的追踪像素）；
- `test_line_numbers_in_a_cell_classed_code_are_still_a_column`（2 个，F05：公众号的行号 `ul`，空的与写着数字的）；
- `test_each_brush_label_in_the_classes_is_one`（3 个，F06 与两个对照）。

**变异与检查。** `MUT=mutants-t046land-r6.py check.sh b05138bb`：上一轮的 93 个（15 个按修复后的写法改了匹配的文字，去掉的规则不变），加本轮 10 个：
- 数据表的 `<pre>` 不算段落（F01）；
- 只看单元格不看 `<pre>`、不管里面有没有代码（F02）；
- 没有代码的容器也去掉行号列、装饰算代码（F03）；
- `<pre>` 里的图片算、清洗要删的图片算（F04）；
- 单元格里一切都算代码、单元格里的 `<pre>` 不算代码（F05）；
- `brush:` 越过 `;`（F06）。

**第一次检查**（`reports/runtime/t046-land/check-b05138bb/`，2026-12-20 20:09–20:51Z），每项都在有内存上限的作用域里，没有 OOM，开始与结束时树干净：ruff、格式、mypy 通过；单元、合同与内容安全用例 3138 个通过（`-W error`）。变异体 103 个中 101 个以断言失败杀死，每个都跑完内容的单元用例 957 个；两个存活：
- “第 5 轮 F03：`<pre>` 里的公式”（找公式时不在 `<pre>` 停下）；
- “第 6 轮 F04：`<pre>` 里的图片算”（找图片时不在 `<pre>` 停下）。
两个规则都没有错。本轮 F03（没有代码的容器不取行号列）与 F04（清洗要删的图片不算）以后，原来的用例分不出它们：第 5 轮 F03 的用例里那个 `<pre>` 只有脚本、没有数字，变异以后它不算行号列，可它也没有代码，照样不取旁边的；第 6 轮 F04 的用例里 `<pre>` 中是追踪像素，先被“清洗要删”挡掉。补用例、不改产品代码（`5cf0d934`）：两个用例各加两个参数，`<pre>` 里有数字，带一个清洗留下的 TeX 脚本或图片，一个排在另一个行号 `<pre>` 旁边（两个都读成代码），一个排在代码后面（是它的行号列，去掉）。提交以前在本机用探针核对过：未变异时 8 个参数都通过；每个变异体只让它对应的两个新参数以断言失败。

**第二次检查**（`check-survivors.sh 5cf0d934`，`reports/runtime/t046-land/check-5cf0d934/`，2026-12-20 23:26–23:28Z，只改了用例，所以只跑这些项）：ruff、格式、mypy 通过；内容的单元用例 961 个通过（`-W error`，比第一次多出新加的 4 个参数）；两个存活的变异体（`mutants-t046land-r6s.py`：第 6 轮的脚本只留这两个，判定不变）都以断言失败杀死，每个都跑完 961 个用例：“第 5 轮 F03：`<pre>` 里的公式”让两个新参数都错：两个行号 `<pre>` 并排时 `42` 不见了，只剩 `[('code', '43')]`；排在代码后面的那个行号 `<pre>` 没有去掉，多出 `('code', '1')`。“第 6 轮 F04：`<pre>` 里的图片算”让两个新参数读出的段落与代码都和预期不同。开始与结束时树干净。其余 101 个在第一次检查里已经以断言失败杀死；这次改的两个用例只加了参数，没有去掉原来的断言。

**审核没有核对的。** Codex 的环境只有 Python 3.14，没有 BeautifulSoup 与 Pydantic；它用标准库 `HTMLParser` 搭的简化节点树对照，输出只在它那次会话里。上面的六条都在本机用锁定的依赖复核过。`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/r6-hashes.txt`）：

```
79a3d62cb1a380ae9f2fa7f884130ae8fb85a500fc99baa1c4dca38f2d6936e5  check-b05138bb/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-b05138bb/format.out
6ee0c1339b311e74cee742bca1bf75f19a832af12e2a2620fb6372ea18690b7d  check-b05138bb/format.result
9fa0d6d00f484b3e39cef2c4cf03a39207231ca634fbf9f473e1d569bfd3a643  check-b05138bb/head.txt
0d524f73ea85e767bada7fff16179c36e893974678f2f1cc4b40d5b55dd23adf  check-b05138bb/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b05138bb/mutants.out
5bcf815fe9af9ea906ddba0fc0f71111d80e330c67d4f1bc1f2b4e47c0ba442c  check-b05138bb/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-b05138bb/mypy.out
3c72f8c546930db177530df00307ee0f9416f09ac83396a35b60f17937521a8f  check-b05138bb/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-b05138bb/ruff.out
fae714a78d2a6db246a514b9d71520f26aeaef88892927a7643acebf555729d4  check-b05138bb/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b05138bb/status-after.txt
1bf0672799e4adf5aab59d37bb5693d4bc48ca59456e62dc9995bcc7e1df7af6  check-b05138bb/tests.out
d7ac9725be068830af89c1885bc7fb896556fe9d08cc9a637b43c00836da811d  check-b05138bb/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-b05138bb.log
2e37ed35b0019d9e51bffb109fefab96e4da1f347122ca72a8e9638c2ed4d880  check-5cf0d934/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-5cf0d934/format.out
0a063cbbcd836a4037aa7727c47b97af25b6df111018f319eab10834616dbcbd  check-5cf0d934/format.result
c04c6a78bb2e0738fd8925f7ffcc035d7cd56e8506a1614ccd31b793b9337210  check-5cf0d934/head.txt
da253dd550f73f6b35b0fa0d713440d9e91d67b6f30f7b699a76c09cb4861ce9  check-5cf0d934/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5cf0d934/mutants.out
944845496e181eef12157156992c1e4069b06a93a9fd610312fdfa3b0b8c7d8e  check-5cf0d934/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-5cf0d934/mypy.out
3596e1daa41ff123d55b7a56fe20c0657644f9bf543a156be761ec1c4f38be7f  check-5cf0d934/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-5cf0d934/ruff.out
d0cf7f2954361ada7840831926db51ea584ec85c37c6509e8dabe497c5c078f1  check-5cf0d934/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5cf0d934/status-after.txt
e7a07f7ebee742f2e9956df4eeea14eff04042453c65965d63c423195fdf1e21  check-5cf0d934/tests.out
f85d6cca521816ec53498377ff7a85cd809013d74aee119726774034638aaa55  check-5cf0d934/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-5cf0d934.log
d822f843eb10b33b73e9927261dc98bdcae118cd8db1382f25b3817e0f47a6e4  mutants-t046land-r6.py
928c019a1b88c5d94d68edb857e6119117aeb9dc046cbcc66f048d82ecdea9af  mutants-t046land-r6s.py
92a35255fb3abded01068a2445caaaed7d1b09268585110adebddfd6113ea398  r6-repro/before.out
a649916b173223730c9416e003e0e48a0efbdaea3093b9c476ae5037e38f155c  r6-repro/before.result
7f0cb3dcb41d913647413a8e6a9c41321198ae5e42f527ae77ecd62fb879178e  r6-repro/exits.txt
f088f476d73cfe423fa4263a3f960de7283ddb6377b907e58522a44a5050d6b5  r6-repro/tree.txt
9aa70e8781a6246a0543c3e78c4b00c87891e9293c2621177711c608c8862226  r6-repro.sh
406d0e353c05064e9c65c6c73c898e399af7a75ae006ad4acd2b8d2facbd9606  r6-verify/3a365cd4.out
6e71489d9cc2ab2670854a39fdc246ed4beb99664e8116e754f3a0d7f3b9ee2d  r6-verify/9a10f961.out
c0de08c70cfa7495c7419f2e7404c59df512fd7ef4ff395dcb297fc95f481eee  r6-verify/WORK.out
5799a88e9b17c5f295ada733491635ca48437f52f69d7fa3d9301f0fdb29ec78  r6-verify/check.py
762c8a96b3a6417307e66bf9f233d8b66b5202403ecef898480fe0951a776806  r6-verify/f2204565.out
6381fdad0610510c683eab57270264deac58f088667f1d7e2fa72fedb7ea5ca2  r6-verify/run.sh
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
906f6249ffb9e2fcbae382fc3c8076603ee3360e2c06270858da8e1fc525bda0  check-survivors.sh
c40cd1cf5d06e52aa21d27f5d2066e61e1f3ceb16288d73c3c911e3080ebf92b  review-r6.out
ac2515f0f1eb329786ec7c7e870bde8d6ec77425a7b5d6fc6134eea2b2ad9f9d  review-r6.sh
c1613605939836c10b4819faccdd0f264df6681da5ca782ba3f9939870d4f8cf  review-r6/codex.log
289ebf8f7d15a43fe5f7f6cd2376eeb9475bdc9bba6912ed9ab61dff260817f6  review-r6/meta.txt
119b8b46fe868c7400ef5bda862d75a24447e53217a59724da52a37a186601e3  review-r6/prompt.md
d89aaad7b7b8be95558e95f22a458285eb457a108f81a0cdf93691b654254546  review-r6/review.json
```

## 审核第 7 轮（2026-12-20）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 6 轮的修复（`5541883a`、`b05138bb`、`5cf0d934`、`6efc0688`），本轮重点只列这几个提交（`review-r7.sh`）：4 高 2 中 1 低，高、中级合计 6（第 1–6 轮 6、4、7、6、7、6）。按收敛检查不停：要第 5、6、7 轮依次不减（7 ≤ 6 ≤ 6 不成立）。七条都成立：每条先用产品的抽取（BeautifulSoup，锁定的依赖）对照了受审代码 `6efc0688`、`f2204565` 与落地基线 `3a365cd4`（`reports/runtime/t046-land/r7-verify/`），再写会失败的用例、再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R7-F01 | 高 | `containers()` 没有排除别的容器里的 `<pre>`：空 `<pre>` 里装饰用的 `<pre class="copy">` 成了容器，认领了旁边的 `pre.line-numbers`（`42`），外层那个没有代码、不认领；里层作为装饰删掉，认领没有兑现，`42` 留在树里却没有登记，整页抽取 `KeyError`。T046 原有的 | 只取最外层的容器：别的容器里的 `<pre>` 是那个容器的代码或装饰（ADR-068 第 1 条本来这样写） |
| R7-F02 | 高 | 第 6 轮的“里面有说自己是代码的 `<pre>`、单元格的元素不是行号列”找遍了所有后代，模板里标着语言的 `<pre>` 也算：`pre.line-numbers` 的 `43` 带一个模板，就不再是行号列，反过来把旁边的 `42` 当成自己的行号列去掉；放在 `td.gutter` 里时高亮表格又成了数据表。第 6 轮的回归 | 只看页面显示的（`_shown`，不进 `SILENT`） |
| R7-F03 | 高 | 第 6 轮让数据表里还原的 `<pre>` 一律算段落，`code` 单元格里没有 `<pre>`、代码是单元格的文字时也算：`<div>` 里一张数据表的 `404` 得的分胜过页面原有的段落，正文只剩那张表格，标题、注释与代码 `x` 都丢了。第 6 轮的回归 | 第 0 步不改变计分：让位的 `<pre>` 照它取代的页面原有的 `<pre>` 算，取代页面的 `<pre>` 的（`self.pres`）在数据表里算段落，为单元格的文字做的不算，那些文字原本也不算 |
| R7-F04 | 高 | 第 6 轮的 `_says` 看去装饰以后的全部文字，`text()` 却有逐行的元素、`<li>` 时只读它们：标语言的 `<span>JS</span>` 旁边只有一个空行的 `<pre>`，`_says` 说有代码、读出来却是空的，它先去掉了旁边的 `42`，整页没有代码块。第 6 轮的回归 | `_says` 与 `text()` 选同样的部分：几个直接的 `<code>`、逐行的元素、`<li>`（装饰里的不算）、否则全部；`<li>` 只看它自己的文字 |
| R7-F05 | 中 | 第 6 轮给找图片加了“跳过清洗要删的”，找公式没有：gutter 里一个隐藏的 TeX 脚本让它不算行号列，它里面的 `<pre>1</pre>` 反过来把旁边的 `42` 当成自己的行号列去掉，脚本最后由清洗删掉。T046 原有的 | 清洗要删的公式不算：清洗留着的 TeX 脚本才是公式（`extract.py` 给的判断加上 `_why_hidden`），找公式时跳过清洗要删的元素（隐藏的 MathML 也是） |
| R7-F06 | 中 | `<li>` 逐行还原时每个 `<li>` 读它全部的文字，里面的 `<li>` 又各读一遍：100 层、2001 个字符读成 200199 个字符；推算 400 层、300 万字符在输入与 DOM 深度的界内，拼出来却超过解析子进程 1 GiB 的地址空间，等不到块的 20 万字符检查给出 `AST_LIMIT_EXCEEDED`。T046 原有的（参考实现也这样读） | 每个 `<li>` 一行，是它自己的文字，里面的 `<li>` 各成一行、不再算进它（`_item`，`_strings` 跳过 `li`），线性；ADR-068 写明这是与参考实现的差异 |
| R7-F07 | 低 | `extract.py` 模块说明第 0 步与 `self.cells` 的注释仍写着第 6 轮以前的规则（单元格里的 `<pre>` 一律不算段落） | 改写模块说明、`self.cells` 与新的 `self.pres` 的注释 |

**订正第 6 轮。** 第 6 轮 F01 的第二组用例（`<td class="code">404</td>`，单元格里没有 `<pre>`）期望标题与表格是正文，与本轮 F03 的原则相反：那张表格里的代码是单元格的文字，照单元格是普通文字时读，那一页没有 `article`，正文是旁边的注释，与落地基线 `3a365cd4` 一样（`r7-verify/3a365cd4.out`）。这组用例去掉，由本轮的 `test_a_cell_of_code_text_weighs_for_the_body_what_its_text_did` 断言两种写法读得一样；ADR-068 代价里写明。

**本机另看到的边界（不是本轮的问题，不改）。** gutter 里有清洗要删的、写着字母的元素（`<span aria-hidden="true">z</span>`）时，它不算行号列，里面的 `<pre>1</pre>` 仍会把旁边的数字代码当成行号列去掉：行号列的文字照页面写的读，清洗要删的文字也算，与参考实现（`get_text()`）一样（`r7-verify/check4.py`）。

后续待办（Codex 的 `follow_ups`，与第 4–6 轮的同一件事）：页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素，另行核对，不在本轮改。

提交：`ac334d83`（ADR-068 第 1、2 条与代价、验收，docs/29 第五十批，MANIFEST）、`003a4d55`（`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`）。

**复现。** `reports/runtime/t046-land/r7-repro.sh`（串行队列任务 `11-se-t046-r7`）：在 `003a4d55` 上把 `backend/app/content/code.py` 与 `extract.py` 换回被审的 `6efc0688`，跑 `tests/unit/test_content_code.py`，跑完换回，工作树干净：`10 failed, 202 passed`，退出码 1，十个都是断言（F01 那个是 `extracted` 把抽取抛出的 `KeyError` 改成的断言，见它的说明）：F01 里层是复制按钮的那个（`KeyError`）；F02 两个；F03 一个（只读出了表格）；F04 空行、空 `<li>` 两个；F05 三个；F06 一个（`'ab\nb\nc'`，`a\nb\nc` 才对）。新用例里修复以前就通过的四个：F01 里层是代码的那个，F04 有代码的行、装饰里的行、装饰里的 `<li>`：它们是这几条规则的另一边，修复不能改变它们。

**新用例**（`tests/unit/test_content_code.py`）：
- `test_a_container_in_another_is_none`（2 个，F01：里层是复制按钮、里层是代码）；
- `test_code_in_a_template_does_not_make_a_column_hold_code`（2 个，F02：行号 `<pre>` 里的模板、gutter 单元格里的模板）；
- `test_a_cell_of_code_text_weighs_for_the_body_what_its_text_did`（F03：`<div>` 里的数据表四块都读；`code` 单元格与普通单元格读得一样）；`test_code_in_a_table_of_data_counts_for_the_body` 只留单元格里有 `<pre>` 的一组；
- `test_a_container_takes_a_column_only_with_code_in_what_is_read_of_it`（5 个，F04：空行、空 `<li>`、有代码的行，以及装饰里的行、装饰里的 `<li>`）；
- `test_a_formula_cleaning_drops_keeps_nothing_from_being_a_column`（3 个，F05：隐藏的、广告的 TeX 脚本，隐藏的 MathML）；
- `test_each_item_of_code_is_a_line_of_its_own_read_once`（F06：嵌套的三项读成三行；200 层、2001 个字符读成 2001 个字符）。

**变异与检查。** `MUT=mutants-t046land-r7.py check.sh 003a4d55`：上一轮的 103 个（14 个按修复后的写法改了匹配的文字，去掉的规则不变），去掉 1 个，加本轮 12 个，共 114 个：
- 去掉“第 5 轮 F03：找公式时进入页面不显示的元素”：本轮在进入元素以前先看清洗要不要删，页面不显示的（`SILENT`）都在清洗要删的标签里（`extract.DROPPED`），清洗留着的 TeX 脚本又先认作公式，这个变异体不改变抽取的任何结果（等价），原来的模板参数照样通过；
- 容器里的容器（F01）；
- 模板里的代码算（F02）；
- 为单元格的文字做的 `<pre>` 在数据表里算段落、取代页面 `<pre>` 的不登记（F03）；
- `_says` 看全部文字、装饰里的行算、装饰里的 `<li>` 算（F04）；
- 隐藏的 TeX 脚本算公式、找公式时不跳过清洗要删的、先看要不要删再看是不是公式（F05：TeX 脚本本来就在清洗要删的标签里）；
- `<li>` 连同里面的读、`_strings` 不跳过（F06）。
提交以前在本机用探针（`test_content_code.py` 一个文件）核对过新加与改了匹配文字的 26 个：25 个以断言失败，第 5 轮 F03 那个全部通过，按上面的理由去掉。

**检查结果。** `reports/runtime/t046-land/check-003a4d55/`（2026-12-21T05:08Z–05:54Z，每一步在限内存的作用域里跑，全部 `oom_kill=0`）：`ruff check`、`ruff format --check`、`mypy` 都是退出码 0；单元、合同与内容相关的用例 `3155 passed`，退出码 0；变异体 114 个，未变异时 974 个通过，113 个由断言杀死（各自跑满 974 个），1 个存活：
- `R1-F03 one taken out read again`（去掉 `code_first` 里“已经取出的不再读”的 `_in(container, self.soup)`）：本轮 F01 以后它是等价的，记下理由，不算杀死，也不改代码。原来杀死它的 `test_a_pre_taken_out_is_not_read_again_nor_one_of_numbers_made_code` 有两个参数是 `<pre>` 里的 `<pre>`，F01 以后里层的不再是容器。容器不再嵌套，一个容器已经取出，只能是它在别的代码取出的列里，而且离那一列隔了 NEAR 层以上（在 NEAR 层以内的，计划把那一列记作它所在的列，它只把那一列再取出一次，那一列已经不在页面里，没有效果）。它要取出的列也都在那一列里面，所以处理它只改那棵已经离开页面的子树：`self.kept` 只为留住对象，`codes`、`cells`、`pres` 只在遍历页面时查。探针（`reports/runtime/t046-land/r7-survivor/`）在修复后的代码与施加了这个变异的副本上跑同样的页面：列在代码之后、列里隔 0 到 5 层的 `<pre>`，带装饰的、自己旁边还有列的、有语言的，`code_blocks.plan` 的划分也打印出来；两边的结果逐行相同。
- 用例 `test_a_pre_taken_out_is_not_read_again_nor_one_of_numbers_made_code` 照样断言这四种页面的结果，不改。

**审核没有核对的。** Codex 的环境只有 Python 3.14，没有 BeautifulSoup 与 Pydantic；它用标准库 `HTMLParser` 搭的简化节点树对照，输出只在它那次会话里；F06 的 400 层样本是它推算的，没有运行。上面的七条都在本机用锁定的依赖复核过（F06 用 100 层、200 层）。`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/r7-hashes.txt`）：

```
1f14237c11f7450a9f3c0924191c0e7dd3f7337edd9b3d3a08090979a0027e9d  check-003a4d55/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-003a4d55/format.out
1dd6787b7de402b4dd41c8914d1deabcb8718035e5e33a116eddccdad99b0468  check-003a4d55/format.result
a327f7001b6d79147738cf7f6680db790d7d9ed8bfdae5d5fd3ef50f454c2363  check-003a4d55/head.txt
1f37be0628f5551a7d0161eefd013ed75599b663380f6a0364343d8b033a72f7  check-003a4d55/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-003a4d55/mutants.out
e53eb2e20dacf5ada7bb65e26a912268b18b6ef205d2afc5325bed62236586f5  check-003a4d55/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-003a4d55/mypy.out
f53cac0bd9da5312c6d7f91d2189747de72e1f6f5b02a31a94344c858c168863  check-003a4d55/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-003a4d55/ruff.out
1c99eb2655191b36e63cb17fcf8fecdf1fd374ef28cbf88daaca297b9e27ee24  check-003a4d55/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-003a4d55/status-after.txt
0c047d2a47e7dbeca36ee258f8fc461b23081a41a2e8dda7dd2ecb4cd039c0ad  check-003a4d55/tests.out
fec7e0627d27177dc15678b6cd3887730383d0fb22ac5ec26342470c27448b8f  check-003a4d55/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-003a4d55.log
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
9a19c8c43f2ae2d436167e41f2300c6af0389a5bb38323a49b2810b2d473c8d3  mutants-t046land-r7.py
acb9cb48eab789f1e3b53a416826e487a98faf3f3655f9b56b40360be9589296  r7-repro/before.out
a441d6b2b3db7515f64502a15ea2d46681faa17d61930b4dcb4c8cc4d5855e7f  r7-repro/before.result
1bb3b0aa3c6e6cbc64a801057869b115e21adeb89e5985b68f883de35d50401f  r7-repro/exits.txt
aaf336849aeb7c30e08fbf3222cc2f83876f81cd765ac972157bb29ee31dfffc  r7-repro/tree.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r7-repro.log
8733f9d8cbe5538adec527fdefc7c25ca2ecfbd4279360b3ba415cbef9d4636f  r7-repro.sh
848a7eaccbc59a5b676a59d7a280577fbb2d8904649479c2e7c06618cfe45294  r7-verify/3a365cd4.out
0a2d1f77cbeacd5e54e37e7c8b3d9075a13019eb66ab6d64b5d866ac1c3dcc0e  r7-verify/6efc0688.out
20e4a15d07d8826317a19c700d8a0ba08a0a7ef661bc8ae24d1562abb7f3ca7c  r7-verify/WORK-fixed-uncommitted.out
f3fe9c21c1b9c3eed47f0630b20bda4cddb25db29012313503d9c72df402ed10  r7-verify/WORK.out
afac7c28ff28ac3a2065327878c6694d6b739cdd08b9f076967d62740145c442  r7-verify/check.py
0c9c5f734ac45a66ceeee95fe68b62505a33f1cef497eaf50b117c50d884acc8  r7-verify/check2.py
ca64f10b5c985ba91263970ecd9151b32bffe928b9dba44b7224b226dbfa24b6  r7-verify/check3.py
33db45080dc832ecbd2bdaca47c285084cdb722e7ebb7dceb973d7e409f05b63  r7-verify/check4.py
db0c6f11598161965eda36e0e5ac721180e2657afebe5ce60659dcfeb1a2eef7  r7-verify/f2204565.out
f720abfde3136f522325678aee98591e5d0721e081068728735ee26bcb04de91  r7-verify/run.sh
c73f37a65a57856ba1c6d48cf15df5ac0d3c4f6a68e564d48247e6749e8ea720  r7-survivor/README.txt
5f39e091d18011d0827f597a74bfa35888bdd5bda7b8c3855e7a6b8aaa8c1597  r7-survivor/probe.out
0c7c57e3eb94590a5dc5271888f57262c80e605ebd0d23feaaf1188af8ae30d9  r7-survivor/probe3.out
d969a953f8edf0c40420262c3684c9f25c468bd8ac05d4691d8cb2a9c14b4522  r7-survivor/probe4.out
4b71722ded866dc36d23aff3fa4dbe621f0211b4549296e4cd16c61ed7ef418b  r7-survivor/probe5.out
7686e1449e0aeec38d70d7b3df6578d752d2d6d683057c72a8dd8f9898e808d4  r7-survivor/t046r7probe.py
edd8292a774223cfaaa8fc78ef8b4e97abe48666f0b650edfbacf6d8b0f68ad9  r7-survivor/t046r7probe3.py
f1d7d5b2bab723f5e4d67fc5d83220265de094cc356f0d55daabda06e9cc0b9e  r7-survivor/t046r7probe4.py
3c66537986d0fb5a3fa8d8a53d83983d873b1bbb966c143e6cbf353edc772528  r7-survivor/t046r7probe5.py
9c95d62ac9febee785283373582c88bf13034bbba52c0036f89e16c85a2f86fe  review-r7/codex.log
159a1d79b9d245eeb92315ad72a3a56104ffa318ce3752cb01e0d73a30bf88ee  review-r7/meta.txt
cc75fc1f020c281cd8c095f1ec09763567c7eb1fbb1b29956dfbcb89f3fc8475  review-r7/prompt.md
ffa8b81b7cd39e825401c9177fe087c2c30b5acd27f3117ae4f3df2985c71024  review-r7/review.json
c736d56171ff590e2796e0ed24d226d688959b3a122ef140def7e50cc1a925a2  review-r7.sh
58963437102f480d2bede6437f44d64267b9792a68383741c61745f76f906f7a  review-r7.out
118fae5ac75c168400fe71ed0e3bd0b757f31184b9820d73ade57915ee1d4c86  queue-s9/11-se-t046-r7.sh.done
b2471f73137507985d75e8022080642febeb988a2f8f1d2a802811c2cb778a75  queue-s9/11-se-t046-r7.log
```

## 审核第 8 轮（2026-12-21）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审第 7 轮的修复（`ac334d83`、`003a4d55` 与记录 `206c7eb9`），本轮重点只列这几个提交（`review-r8.sh`）。结果 3 高 3 中，高、中合计 6；第 1–7 轮依次是 6、4、7、6、7、6、6。这一轮是第 8 轮，到了上限；按收敛检查（第 6、7、8 轮依次是 6、6、6，没有减少）也该停。停审以后先修这六条，再对修复的差异做一次收口复核（不算一轮）。

六条都成立。每条都先用产品的抽取（BeautifulSoup，锁定的依赖）在受审代码 `206c7eb9` 上复核：探针是 `t046r8probe*.py`，在 `206c7eb9` 的副本上跑；然后写会失败的用例，再修。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| R8-F01 | 高 | 第 7 轮让单元格的代码文字不算段落，`code` 单元格里原有的 `<p>`、`<li>` 也跟着不算了：`<td class="code"><p>404</p></td>` 的数据表，没有 `article` 的页面里正文只剩旁边的注释，标题与表格丢了。第 7 轮的回归 | 第 0 步以前先看单元格里有没有段落（`_holds_paragraph`：`<p>`、`<li>`，清洗要删的与公式里的不算）；有，就照那个段落原来一样算段落（登记到 `self.pres`） |
| R8-F02 | 高 | 第 6 轮以后，高亮程序的 `<pre>` 只有所在单元格类名是 `code` 才不算段落；普通 `td`、`td.highlight` 里的，去掉 gutter 以后表格成了布局表，第一个示例被选成正文，标题、中间的段落与第二个示例丢了 | 容器的代码去掉了旁边的单元格（gutter，`td` 或 `th`）时，让位的 `<pre>` 也不算段落，不论它所在单元格的类名 |
| R8-F03 | 高 | 第 0 步把代码写成一串文字，`<pre>` 里链接的结构没了，计分把原本在 `<a href>` 里的文字也算进去：`aside` 里一段全是链接的代码胜过了 `article`，正文只剩那段代码 | 让位的 `<pre>` 计页面原来那个容器去掉装饰以后计的字数（`_code_score`，`self.written`；`_score` 遇到它就用这个数）：链接里的不算，页面不显示的不算；`<pre>` 里隐藏的元素照算，第 2 步不删 `<pre>` 里的它们；单元格里第 2 步要删的不算。装饰（复制按钮）不算，与 `206c7eb9` 一样：它不是正文，T046 以前算进 `<pre>` 的复制按钮文字不再算，ADR-068 写明 |
| R8-F04 | 中 | 第 7 轮在找公式时跳过清洗要删的公式，判断行号列的文字时却照页面写的读：gutter 里隐藏的 MathML 写着字母（`<mi>z</mi>`），或者一个隐藏的 `span` 写着字母，gutter 就不算行号列，它里面的 `1` 反过来把旁边的代码 `42` 去掉 | 行号列的文字只看清洗以后的（`_numbers` 拿到清洗的判断，`_strings` 跳过清洗要删的元素） |
| R8-F05 | 中 | `_says` 先对整个容器找最外层的逐行元素（`_top_lines`），对每一行再读一遍它上面各层的类名，最后才去掉装饰里的。带许多类名的装饰里有许多行时，用时是两者之积：本机测得 6400 行、6400 个类名，`206c7eb9` 用 1.21 秒 CPU，调用 `classes()` 12819 次；修复以后 0.09 秒，18 次 | 逐行元素与 `<li>` 一次走完（`_lines_and_items`）：一路带着“已在某一行里”往下传，每个元素的类名只读一次；`_says` 走的时候跳过装饰 |
| R8-F06 | 中 | 第 7 轮给 `_says` 加的“有几个直接的 `<code>` 时只看它们”没有用例：去掉这个分支，用例全部通过 | 加用例：标语言的文字旁边只有空的 `<code>`，旁边的行号留着；`<code>` 有代码、旁边是空行或空 `<li>` 的，照样去掉行号 |

**订正第 7 轮记录。** 第 7 轮“本机另看到的边界”判断错了。那里说 gutter 里有清洗要删、写着字母的元素时，它不算行号列，“与参考实现一样”，不改。R8-F04 说明这正是第 7 轮 F05 要解决的问题：清洗要删的东西不该挡住行号列。第 7 轮只处理了公式这一处，判断行号列的文字时没有处理。本轮改了：清洗要删的元素里的文字，判断行号列时都不算。第 7 轮的文字保持原样，以这里为准。

**修复里另外去掉的两处多余代码。**
- `_score` 原先在开头先看 `tag` 自己是不是第 0 步做的 `<pre>`。这一步多余：循环的第一个节点就是 `tag`，循环里同样会看。去掉它的变异体与原代码等价（预查时所有用例都通过），所以删掉这几行。
- `_holds_paragraph` 原先也跳过页面不显示的元素（`SILENT`），也多余：它们都在第 2 步要删的标签里（`DROPPED`），已经被跳过。

**跟进项**（Codex 的 `follow_ups`，与第 4–7 轮的同一件事）：页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素，另行核对，不在本轮改。

提交：`c30bf72f`（ADR-068 第 1、2 条与验收，docs/29 第五十批，MANIFEST），`aa2c796a`（`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`）；变异检查以后补的用例 `3ac40456`（`tests/unit/test_content_code.py`，见下面“变异与检查”）。

**新用例与改写的用例**（`tests/unit/test_content_code.py`）：
- `test_a_cell_of_code_with_a_paragraph_weighs_for_the_body_as_its_paragraph_did`（3 个，F01）：
  - `<p>`、`<ol><li>`、`<div><p>` 的 `code` 单元格：标题、表格、注释都读到。
  - 单元格只有文字，或者段落是隐藏的、在模板里、在公式里：照单元格是普通文字读，正文是注释。
- `test_code_whose_gutter_cell_is_taken_out_weighs_as_the_highlighter_s`（4 个，F02）：代码单元格与 gutter 分别是 `td`、`td.highlight`、`th`。标题、两个示例与中间的段落都读到。
- `test_link_text_in_code_weighs_nothing_for_the_body`（F03）：`aside` 里链接的代码不胜过 `article`；没有 `href` 的锚点照样算；没有 `article`、分在两个 `div` 里时也一样。
- `test_code_weighs_for_the_page_what_the_page_s_container_did`（5 个，F03）：`article` 是不是占全页一半，按页面原来的容器计。逐个参数：
  - 链接的：不算。
  - `<pre>` 里隐藏元素的：算，`aside` 胜出。
  - 复制按钮的：不算。
  - 模板的：不算。
  - 单元格里隐藏元素的：不算。
- `test_a_formula_cleaning_drops_keeps_nothing_from_being_a_column`（F04）：加 3 个参数：隐藏的、广告的 MathML 写着字母，隐藏的 `span` 写着字母。说明写明第 7 轮只试过数字。
- `test_the_classes_around_lines_are_read_once_however_many_lines`（2 个，F05）：外层是装饰和不是装饰，各一个。每个元素的类名，200 行时读的次数与 1 行时一样。
- `test_a_container_of_codes_takes_a_column_only_with_code_in_them`（4 个，F06）。
- `test_whether_an_element_is_a_column_is_read_once` 的替身随 `_numbers` 的新参数改写，断言不变。

**复现。** `reports/runtime/t046-land/r8-repro.sh`（串行队列 11-sd6）：`backend/app/content/code.py` 与 `extract.py` 取 `206c7eb9` 的（修复以前），跑 `tests/unit/test_content_code.py`：16 个失败，218 个通过（`r8-repro/before.out`）；跑完还原，工作树干净。16 个失败：
- 15 个是断言失败，对得上本轮的问题：F01 3 个、F02 4 个、F03 3 个（链接 1 个；按页面原来的容器计的 2 个：链接的、单元格里隐藏元素的）、F04 3 个、F05 2 个（类名读的次数 210 比 11、411 比 13）；
- 1 个是用例改写：`test_whether_an_element_is_a_column_is_read_once` 的替身按新的 `_numbers(tag, dropped)` 写，旧代码只传一个参数，替身里 `TypeError`，经断言报出来。它不算复现；
- 没有失败、照预期的：F03 的另外 3 个参数（`<pre>` 里隐藏元素、复制按钮、模板），修复以前已经这样计；F06 的 4 个参数，是用例缺口，不是代码的错。

**变异与检查。** `MUT=mutants-t046land-r8.py check.sh aa2c796a`（串行队列 11-sd6，2026-12-21T07:09Z–07:59Z，`check-aa2c796a/`）：ruff、ruff format、mypy 通过；单元、合同与内容相关的安全用例 3177 个通过；变异体 130 个，127 个被断言杀死，3 个存活，跑完工作树干净：
- `R1-F03 one taken out read again`：与第 7 轮一样是等价变异体，理由见第 7 轮记录。本轮加的 `self.written` 也只按让位的 `<pre>` 记，只在遍历页面时查，那棵已经离开页面的子树遍历不到。第 7 轮的四个探针在 `aa2c796a` 与施加了这个变异的副本上重跑，两边的输出逐行相同（`reports/runtime/t046-land/r8-survivor/`）。
- `R1-F04 lines in what no page shows`：本轮改写的变异体有错。第 7 轮的变异体（`container.find_all(True)` 代替 `_shown(container)`）把页面不显示的元素本身也算作行；本轮改写成一次遍历时，只取了它里面的元素，漏了它本身。杀死它的用例正是 `<script class="line">`，所以没有被杀死。按第 7 轮的意思改正（取元素本身和它里面的），放进 `mutants-t046land-r8s.py`；预查时被原有用例的断言杀死。
- `R5-F02 a highlighter's pre in its cell a paragraph for the body`：用例缺口。本轮 F02 加了“gutter 单元格被取出”这一条，原有用例都带 gutter 单元格，去掉“在 `code` 单元格里”那一条也照样通过。`test_highlighted_tables_with_a_pre_are_no_paragraphs_that_pick_the_body` 加没有 gutter 单元格（关了行号）的两个参数（`3ac40456`）；预查时这个变异体下 2 个失败，都是断言。

`3ac40456` 的检查（`MUT=mutants-t046land-r8s.py check.sh 3ac40456`，串行队列 11-sd9）：ruff、ruff format、mypy 通过；单元、合同与内容相关的安全用例 3179 个通过；两个变异体都被断言杀死（改正后的 `R1-F04 lines` 由 `<pre>keep<script class="line">ignore</script></pre>` 那个参数，`R5-F02` 由没有 gutter 单元格的参数），每个都跑满 998 个用例，跑完工作树干净（`check-3ac40456/`，2026-12-21T08:47Z–08:55Z）。本轮 130 个变异体：129 个被断言杀死（127 个在 `aa2c796a` 上，2 个在 `3ac40456` 上，它只加用例，那 127 个的结论不变），1 个等价（`R1-F03`）。

**审核没有核对的。** Codex 的环境没有 BeautifulSoup；它用标准库 `HTMLParser` 搭了简化的节点树来对照，输出只留在它那次会话里。F05 的计数也是在那棵树上得的。上面六条都在本机用锁定的依赖复核过。`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/r8-hashes.txt`）：

```
27a8d2b0126594b185878aac7cbc972cb2119c3ff039ac25bbf032508e01526d  review-r8/codex.log
b5d2f7bef0c72e1d8dfc46b4dbfd40da707b56ff06b3134cd3c4d3609ff819a4  review-r8/meta.txt
cb8528eb5a4f9cc387ebb93b399078cbc4e6b5f9593a2065a05a69c60b832806  review-r8/prompt.md
7077370de8d1d244b7d6744487b16920f83b99d0661fb2e03325f44ff4af9748  review-r8/review.json
b8b7fd6a99e1a05772feec8e9e871989f6b50b6d46d7dae21357c5c087445ed5  review-r8.out
1598e43c7d0d77709891b6903cf9e5f7ffa6fb5746ba37066837806656bebc83  review-r8.sh
787f3055cb803d26f448e8383bb72c1001864fac40f875d2c96516afb6ee63cb  r8-repro.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  r8-repro.log
9f0aee25cf7094e3498da455a8aacc5fe772097aad6c5b93ed2c19dd1251d426  r8-repro/before.out
dc5b99b92859f6f78f0be514939ed88e1cc19d07ac0efbce1930b0ce65d3a94b  r8-repro/before.result
20bcafb85d1ed714710d49e9fb18b13d080351eb0268d54e773c66ba9b949657  r8-repro/exits.txt
a493f41fe9352b86f9bcaca01bab06c9aee7b15947f7c7eca99e78fc544cce6a  r8-repro/tree.txt
3ccc4ae6671ff9a9c99e3de670eca73ecddde548fb5660f954fdecd9bb9ca1d8  mutants-t046land-r8.py
ccd7f06ff4940a52d0ee4ce949ac883a561fe089fb9f15d8ff33c090dec8cd5f  mutants-t046land-r8s.py
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-aa2c796a.log
7829ecbdcc81d60b6562fdc4c646c4d02ad7df5a2f79d10c15fce1b6cea32ee3  check-aa2c796a/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-aa2c796a/format.out
96b01b33b910d80eabd973fa3114d5788a24b9bb6aa6b6589c6fd4568de9fbd6  check-aa2c796a/format.result
185e0396eef3ed04702a08593063ca0764b8eabf8fb792a0d82c3427adc280fe  check-aa2c796a/head.txt
898dcd12673dd760a7a8a83a332486e3c68336762f819f0cdeea6adc8c8a12f7  check-aa2c796a/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-aa2c796a/mutants.out
0dbbc03740f0fad0c253150f46c45abb2f0f138c8b336668cf30a9afc9bc69ea  check-aa2c796a/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-aa2c796a/mypy.out
a7e793aeee96c001d24563854058d3e68e1c6af6a2b01bcf0d85ab1e1787a667  check-aa2c796a/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-aa2c796a/ruff.out
36f1e147f6ea4adc229131cefcbba046a94eb96492071c4e9aae1bbefdc8bdaf  check-aa2c796a/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-aa2c796a/status-after.txt
8c0714f5a4e222703c0d372720463ad76f95c54b5bae87a374fecbfbdc896a29  check-aa2c796a/tests.out
6eb07436a97cc15fff80a37f65a7accc9476eb5964ee0b9bdd0f77683c1d59fa  check-aa2c796a/tests.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-3ac40456.log
86b4e695f1d41e3b8dad91e9ea64a113c8fce4db9857729f1f8e251f5f2edff6  check-3ac40456/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-3ac40456/format.out
bcd69628424a90feba0b1ac76d92997fcffe60fdf22a37170c8ab614a7272f8f  check-3ac40456/format.result
04c0d2ea0d92f52aee5e9e3dd33b2c5d42e4895e2257e3124902e1a372b5c8c9  check-3ac40456/head.txt
9fbf5c82f9df7f21cd7a24916f2d5dd479ec4faf3ab50506eb3e6be02641558f  check-3ac40456/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-3ac40456/mutants.out
94db96386275d4f3b02c9c149125cf24db47b7eaea2770ed8016641db9f2e560  check-3ac40456/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-3ac40456/mypy.out
3c72f8c546930db177530df00307ee0f9416f09ac83396a35b60f17937521a8f  check-3ac40456/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-3ac40456/ruff.out
0eec07912525d687f28724b4842e4002da34fb4f3c64732a0eced51cc5e9d6b0  check-3ac40456/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-3ac40456/status-after.txt
e51ddbac7657f5df9717ecc354138d61c95eab4f663e730982701ad8f822aaec  check-3ac40456/tests.out
c06adb77032550e1e870cd0f987920b281310d050deb2c5cb8a8c44be995e72e  check-3ac40456/tests.result
6f528923df986029e1dedc4c0409e85e4c87fc2d4830adac200ac10a7a490e5e  r8-survivor/README.txt
5f39e091d18011d0827f597a74bfa35888bdd5bda7b8c3855e7a6b8aaa8c1597  r8-survivor/t046r7probe.out
cc504f9049f9254863b1ab543cff5e1a1ef063d7b7352b553029699fe362348a  r8-survivor/t046r7probe3.out
d969a953f8edf0c40420262c3684c9f25c468bd8ac05d4691d8cb2a9c14b4522  r8-survivor/t046r7probe4.out
4b71722ded866dc36d23aff3fa4dbe621f0211b4549296e4cd16c61ed7ef418b  r8-survivor/t046r7probe5.out
99af2a5468d9a86379e16969ca45a291a935d9e89e1861c7bb127a36f873b450  ../queue-s9/11-sd6-t046-r8.sh.done
3088ad67d0e8e519cff92919852db02955c325363eb6b8c5cb60a048bf342fe5  ../queue-s9/11-sd6-t046-r8.log
b7ae5b30573f5bb8c074b12244118be9f77941023c3174c7186d1a97b7145c0d  ../queue-s9/11-sd9-t046-r8s.sh.done
279151820ca5ec583adb6cde407c2f713aeb0d8de35f60f1a5092614764bdc3b  ../queue-s9/11-sd9-t046-r8s.log
```

## 收口复核（2026-12-21）：不通过，BLOCKED

`reports/runtime/t046-land/review-closing.sh 816b69dc`，只审第 8 轮之后的修复差异 `206c7eb9..816b69dc`（`c30bf72f`、`aa2c796a`、`3ac40456` 与第 8 轮记录），模型 gpt-6.3-astra（推理 xhigh，取自 codex.log）。原始结果在 `reports/runtime/t046-land/review-closing/`。结论 changes_requested：3 高 1 中 1 低，1 条跟进。按审核规则第 6 条，收口复核仍有高、中级问题：不合并，T046 记为 BLOCKED（`.ai/state.json` 的 blockers），转做别的任务。

五条都成立。前四条是第 8 轮修复带来的回归，都用锁定依赖里真实的 BeautifulSoup 在修复以前（`206c7eb9`）与以后（`816b69dc`）的代码上复现过（`reports/runtime/t046-land/closing-verify/`）：

| 编号 | 级别 | 问题 | 本机复现（修复以前 → 以后） |
|---|---|---|---|
| C-F01 | 高 | `_numbers` 把清洗要删的判断传给 `_strings`，没有区分是不是已经在 `<pre>` 里。`<pre>` 里隐藏的文字（ADR-056 第 3 条在 `<pre>` 里照留）不算以后，只剩数字的 `<pre>` 被当成行号列，由下一个代码块取出 | `<pre class="line-numbers"><span aria-hidden="true">x = </span>42</pre><pre>next</pre>`：代码 `x = 42`、`next` → 只剩 `next` |
| C-F02 | 高 | 单元格里只要有段落，第 0 步做的 `<pre>` 就按整个单元格的字数计（`written`），不是按原来那些段落计 | `<div><p>正文</p></div><aside><table><tr><td class="code">404<p>注</p></td><td>没有</td></tr></table></aside>`：正文 → 只剩侧栏的表格 |
| C-F03 | 高 | `_code_score` 在知道有没有代码以前就计整个容器，归一化以后没有代码的空 `<pre>` 也登记了字数 | `<article><p>正文</p></article><aside><pre>SQL<code></code><code></code></pre></aside>`：正文 → 什么也没有 |
| C-F04 | 中 | 没有 `<pre>` 的单元格里，`_code_score` 把 MathML 的全部字符串都计上，没有照清洗读公式的规则（ADR-057 第 4 条），显示的文字与 TeX 注释各计一次 | 正文 `<div><p>正文很长</p></div>`，侧栏数据表两格，一格 `td.code` 里只有那个公式：正文 → 只剩侧栏的表格（Codex 的原例只有一格，那是布局表，两边都读到正文；改成两格的数据表才复现） |
| C-F05 | 低 | ADR-068 第 1 条新加了“没有 `<pre>`、有段落的数据单元格也计”，代价里仍说没有 `<pre>` 的 `code` 单元格不帮表格成为正文；`extract.py` 的模块说明也只列了原有 `<pre>` 的例外 | 文档前后矛盾 |

**跟进项**（与第 4–8 轮的同一件事）：页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素。

**判断与建议。** 第 1–8 轮的高、中级意见依次是 6、4、7、6、7、6、6、6，收口复核又有 4 条，几乎都出在同一处：第 0 步改写代码容器以后，正文的计分要让第 0 步做的 `<pre>` 照页面原来的容器那样计（`written`、`cells`、`pres`），每补一种情形就带出相邻的情形。按审核规则第 5 条，这说明写法本身有问题。建议换一种写法重做一次（换后从第 1 轮开始）：先在第 0 步改写以前的页面上按落地抽取器的规则选出正文，再在选出的部分里做第 0 步；这样第 0 步不再影响选正文，`written`、`cells`、`pres` 这一套都可以去掉。另一个办法是对上面四条开修复单元（至多 3 轮加收口复核），但照以往的收敛情况，很可能又带出相邻的情形。

**审核没有核对的。** Codex 的环境没有 BeautifulSoup，用标准库 `HTMLParser` 搭了简化的节点树对照；上面四条都已在本机用真实的依赖复核。`reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/closing-hashes.txt`）：

```
b7c58ce47ad50e509bbc95f88c28c7f5fea0ddb07d139d26c6063f7f57208374  review-closing/codex.log
36c01b8b9d56127d503946c7011389c8aee8fe507af39caa3da3e916a48b6615  review-closing/meta.txt
69bacc3c48ab317a425ce0338f6f8ae0d61896a030a0a156c3cd6c35762d5da0  review-closing/prompt.md
f145adb3fca18fe19ec329ce46f7417b6bcceaedacdc3466c57ec483a6db8dc6  review-closing/review.json
1b0864637af191e0c6b4493345fe94f339b20980f675e106ffd74f82f3942d93  review-closing.out
b258c1771ba6ece593700e53f15e11fa280bb4eac2f807a12856699bc459d389  review-closing.sh
6a09d84bd05252af10b1fecd9098b9e503d91520d1e3a036b52e7adbf4b4f1e9  closing-verify/probe.out
a419f3973e571766d08a599a8ff525641e9a5fc53e4b2fee75f7e0857563b585  closing-verify/probe.py
9aa862c3898be417a5ff40e78a95e4be0679cbde6b1c6da7745980f4445608ce  closing-verify/probe2.out
10b6a7903464ad11b28b4e5be97389c8676cb8944a61e66707f38a2b61f9caf0  closing-verify/probe2.py
```

## 收口复核修复单元（2026-12-21）

所有者 2026-12-19 的指示：核实过的直接回归走限定范围的修复单元（至多 3 轮正式审核加 1 次收口复核，不改名重来，停下就记 BLOCKED）。收口复核的 C-F01 到 C-F04 都是第 8 轮修复带来的回归（上一节的复现表：修复以前对、以后错），所以开修复单元，没有换写法重做。分支 `agent/T046-code-blocks-fix`，从收口记录 `02137a71` 开出；审核以 `02137a71` 为基线。

| 编号 | 修复 |
|---|---|
| C-F01 | `code.py` 的 `_strings` 只在 `<pre>` 以外按清洗要删的判断跳过元素：`<pre>` 里（它自己是 `<pre>` 也一样）清洗什么也不删，隐藏的文字是代码，照算。`<pre class="line-numbers">` 里隐藏的 `x = ` 让这段 `x = 42` 不是行号列；gutter 里 `<pre>` 隐藏的字母让 gutter 不是行号列；gutter 里 `<pre>` 以外隐藏的字母仍不算（第 8 轮 F04）。 |
| C-F02 | 单元格里的段落在数据表里照页面原来那样计：`_code_score` 在一次遍历里算出每个 `<p>`、`<li>` 的字数（链接里的、清洗要删的、公式里的、页面不显示的不算），各自算给父元素、一半算给父元素的父元素；单元格里的元素由第 0 步取出，由单元格代替（选中它时从单元格往外读，同普通单元格选中里面的元素一样读整张表格）。这些权重记在第 0 步为这一格做的 `<pre>` 上，`_found` 按文档顺序在那里加上（打平时先出现的胜出，同页面原来一样）。这一格做的 `<pre>` 不再算段落。 |
| C-F03 | 让位的 `<pre>` 只计第 0 步当作代码读的部分：`code.py` 新增 `read()`（几个直接的 `<code>`、逐行的元素、`<li>`，没有它们时整个容器），`text()`、`_says` 与 `_code_score` 都用它。 |
| C-F04 | 单元格里的公式照第 3 步读公式的规则计一次（`_formula`：有 TeX 时是 TeX），只在第 0 步读的部分里才计。 |
| C-F05 | ADR-068 第 1 条、第 2 条、代价与验收，docs/29，`extract.py` 的模块说明照上面改写，代价里写明单元格的段落照页面计、第 0 步不读的文字不计。 |

**提交**：`1c6e769a`（ADR-068 第 1、2 条，代价与验收，docs/29，MANIFEST），`7c7918b0`（`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`）。

**新用例**（`tests/unit/test_content_code.py`）：
- `test_a_hidden_element_s_text_in_a_pre_is_code_whether_it_is_a_column`（3 个，C-F01：`<pre>` 自己、gutter 里的 `<pre>`，以及 `<pre>` 以外的对照）；
- `test_a_cell_of_code_s_paragraphs_weigh_for_the_body_what_they_did_on_the_page`（4 个，C-F02：收口复核的原例；两个 `<div>` 各三个字不再都算给单元格；单元格里的元素胜过正文时读整张表格；五个 `<div>` 各两个字时单元格得到父元素的父元素那一半，胜过正文；每个都与普通单元格读出的块类型相同）；
- `test_a_cell_of_code_s_paragraphs_weigh_where_they_were_on_the_page`（4 个，C-F02：打平时文档里先出现的胜出，`code` 单元格与普通单元格一样）；
- `test_a_cell_of_code_s_paragraphs_weigh_nothing_in_a_table_that_lays_out_the_page`（C-F02：布局表里不算，第 1 轮 F02；普通单元格的对照）；
- `test_what_step_0_leaves_out_of_code_weighs_nothing_for_the_body`（4 个，C-F03：直接的 `<code>`、逐行元素、`<li>` 以外的文字，单元格里 `<code>` 以外的段落与公式；第 0 步读的仍计）；
- `test_a_formula_in_a_cell_of_code_weighs_once_as_step_3_reads_it`（2 个，C-F04：作为数据表的段落，与整页是否过半）。

**复现**（`reports/runtime/t046-land/fix-r1-repro.sh 7c7918b0`：新用例照 `7c7918b0`，`code.py` 与 `extract.py` 换回 `02137a71` 的，跑完复原；`fix-r1-repro/`）：18 个用例，10 个失败、8 个通过（`before.out`，`-rA` 列出每一个；工作树复原以后是干净的）：
- C-F01：`<pre class="line-numbers">` 里隐藏的 `x = ` 被当成行号列，`assert ['next'] == ['x = 42', 'next']`；gutter 里 `<pre>` 隐藏的字母，`assert ['42'] == ['x1', '42']`。`<pre>` 以外隐藏的字母（对照）通过。
- C-F02（“为正文计”）：收口复核的原例读成表格，`assert [('table', '404注\t没有')] == [('paragraph', '正文')]`；两个 `<div>` 各三个字的也读成表格。单元格里的元素胜过正文、五个 `<div>` 各两个字两例通过：修复以前在这两处也对，留作新写法的对照。
- C-F02（“在页面里的位置”）4 个都通过：修复以前单元格的段落在页面里原地计，先后本来就对；新写法改记在第 0 步的 `<pre>` 上，先后要由 `_found` 按文档顺序加，这组用例管的是新写法（变异体“C-F02 weights after all paragraphs”被它以断言杀死，见下）。布局表的用例（对照）通过。
- C-F03：直接的 `<code>`、逐行元素、`<li>` 以外的文字算进了让位的 `<pre>`，三例都是 `assert [] == [('paragraph', '正文')]`；单元格里 `<code>` 以外的段落与公式，`assert [('table', 'a\nb\tx')] == [('paragraph', '正文')]`。
- C-F04：单元格里的公式按全部文字计，两例都读成表格（如 `assert [('table', 'abcabc\tx')] == [('paragraph', '正文很长')]`）。

十个失败都是断言失败。

**变异**（`reports/runtime/t046-land/mutants-t046fix-r1.py`，61 个）：第 8 轮脚本 130 个里碰到本单元改动的 49 个（第 8 轮更正过的“R1-F04 lines in what no page shows”照 `mutants-t046land-r8s.py`；17 个按新写法改了匹配的文字，去掉的规则不变：“R8-F01 a cell's paragraph no paragraph”改为不给权重，R8-F06 的三个先后改在 `read()` 上、`text()` 也受影响），其余 81 个的代码没有改、用例只增不减，判定照第 8 轮。加本单元 12 个：`<pre>` 自己、`<pre>` 里面隐藏的文字照删（C-F01）；整个容器都计、`<code>` 以外的公式也计（C-F03）；单元格里的公式按字符串计、按全部文字计（C-F04）；权重都给单元格、单元格里的元素代表它自己、父元素的父元素不给、给全部、布局表里也给、在全部段落以后才加（C-F02）。判定同前（只有断言失败算杀死）。提交以前在本机只用 `tests/unit/test_content_code.py` 试过新增与改了匹配文字的 29 个，都以断言失败（不作为记录，判定以下面的检查为准）。

**检查**（串行队列任务 `11-sj-t046-fix-r1`：`MUT=mutants-t046fix-r1.py check.sh 7c7918b0`）：
- ruff、ruff format、mypy 通过；全部用例 3197 个通过（`check-7c7918b0/`，2026-12-21T11:33Z–12:01Z）。
- 变异体 61 个：60 个被断言杀死（每个都跑了全部 1016 个用例），跑完工作树干净。1 个存活：`R1-F03 one taken out read again`，第 7、8 轮已记为等价变异体（理由见第 7 轮记录）。本单元加的 `self.held` 与 `self.written` 一样，只按第 0 步做的 `<pre>` 记、只在遍历页面时查，那棵已经离开页面的子树遍历不到。第 7 轮的四个探针，加一个针对本单元的探针（`t046fixprobe6.py`：带段落与公式的代码单元格，在别的代码取出的列里隔 3、4 层，旁边有正文；打印代码与全部块），在 `7c7918b0` 与施加了这个变异的副本上跑，两边的输出逐行相同（`reports/runtime/t046-land/fix-r1-survivor/`）。记下理由，不算杀死，也不改代码。

原始结果的 SHA-256（`reports/runtime/t046-land/fix-r1-hashes.txt`）：

```
0247e3639499afcd940f6b46ef7671182b38713d222278ccff7cba4512637947  fix-r1-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  fix-r1-repro.log
f766d108245efe3db5ef282404bce5f7da56f0e040095436e4fa30e279d87143  fix-r1-repro/before.out
7ec2dc393606571918edc27aa4f96ef44dfcf616fd6ebee530e06d462e72d818  fix-r1-repro/before.result
e33fd3951c9b2d09d214b42509cd0908c6aa04d7bfa5dad44bad3c259117e910  fix-r1-repro/exits.txt
642d9192d9e9fa3ee11227af1a2ab85d046f90d0edde28c4b3c57cd5f54f3526  fix-r1-repro/tree.txt
a20e7a1d92d3873f8ed3d6ab882d17c3bd646c0d659fd62c9af6fc55185b20fe  mutants-t046fix-r1.py
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7c7918b0.log
e83b992629cca2a386ae0c8148f0147df50fedb62792879a5e47f034232917a9  check-7c7918b0/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-7c7918b0/format.out
77c33739ca37c82feacfd478511dcbb56a0d667f166fac9fe7b23301d14b49ec  check-7c7918b0/format.result
c9cfaaeb60df50bf255d2385e3353b4e7c9b55a5c625d5f9baa67b91f9ba6e88  check-7c7918b0/head.txt
c9bd82c2b5918275ce83e8d5e930b052b7038d2e4fb492413f80d516acc971fa  check-7c7918b0/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7c7918b0/mutants.out
8f2f6eb69feff71636f23118cbcde672641b410b619d34d839c7b90771f8e0cd  check-7c7918b0/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-7c7918b0/mypy.out
40b26d858ef375a98ba4f3b81164c4d5a2e933328019276ed0fb99a402b4358c  check-7c7918b0/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-7c7918b0/ruff.out
1264fedb41e4cfd3d001e753fa0780871a0e1ea6c7579e03730b03df2b40b64b  check-7c7918b0/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-7c7918b0/status-after.txt
ac73106284931f11eba16d42ccc8fcb33274d439ec197492addc5eb4003342fa  check-7c7918b0/tests.out
f23b4247f4a838a0d7769a6b9fd7b7009e44f09b01dbee71ea84bf561751a0a5  check-7c7918b0/tests.result
43ed6f6563a362be3a1f90c42dd1fe9ba6e50aa5b14fb8a6d6dde1da125862ab  fix-r1-survivor/README.txt
1a08c81c446152268a357f3bcea0f46271fbb91b3add997be4737c3eadc72304  fix-r1-survivor/t046fixprobe6.out
c7ab76f5c25e3a62f0bcd170b8688d16bf6d9537460bd9aaa4e362d5266e0011  fix-r1-survivor/t046fixprobe6.py
5f39e091d18011d0827f597a74bfa35888bdd5bda7b8c3855e7a6b8aaa8c1597  fix-r1-survivor/t046r7probe.out
cc504f9049f9254863b1ab543cff5e1a1ef063d7b7352b553029699fe362348a  fix-r1-survivor/t046r7probe3.out
d969a953f8edf0c40420262c3684c9f25c468bd8ac05d4691d8cb2a9c14b4522  fix-r1-survivor/t046r7probe4.out
4b71722ded866dc36d23aff3fa4dbe621f0211b4549296e4cd16c61ed7ef418b  fix-r1-survivor/t046r7probe5.out
9fc29583ff54fd2bf97b97f4b84ce660d65f98d6f28af34850c9f7d7550499f7  ../queue-s9/11-sj-t046-fix-r1.sh.done
016799e33069a9e2b3fd7293bf906b07c869ebd79ec6b211b3af71acb1420bf6  ../queue-s9/11-sj-t046-fix-r1.log
```

## 修复单元审核第 1 轮（2026-12-21）

Codex（`gpt-6.3-astra`，xhigh，读自 `codex.log`）审本单元第 1 轮的修复：基线 `02137a71`，受审 `e6eaf271`，即修复 `1c6e769a`、`7c7918b0` 与记录 `e6eaf271`（`fix-review-r1.sh`）。结果 3 高 4 中 2 低，高、中合计 7。这是本单元的第 1 轮正式审核，上限 3 轮加 1 次收口复核，所以继续修。

九条都成立：
- F01–F05 先用产品的抽取（BeautifulSoup，锁定的依赖）在 `02137a71` 与 `e6eaf271` 的副本上复核（`reports/runtime/t046-land/fix-r1-verify/probe.py` 与 `probe.out`）。五条都是修复以前对、修复以后错，是第 1 轮修复带来的回归。
- F06、F07 是用例缺口：被管的行为在 `e6eaf271` 上是对的，用例没有管住。
- F08 是 ADR 的文字，F09 是记录的文字。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | `_code_score` 只跳过单元格里面的链接，`_found` 又直接加上记在 `<pre>` 上的权重，绕过了 `_score` 对全部祖先的链接检查。侧栏整张表格在 `<a href>` 里时，`code` 单元格的 `<p>abcdef</p>` 仍给权重，正文 `正文` 丢了，只剩表格 | `_found` 加权重以前看这个 `<pre>` 的祖先：在链接里的不加，同 `_score` |
| F02 | 高 | 第 1 轮让 `<pre>` 里的文字都算，第 0 步当作装饰去掉的复制按钮也算进行号列的判断：`<div class="gutter"><pre><button>复制</button>1</pre></div>` 不再算行号列，按钮去掉以后剩下的 `1` 反过来把旁边的 `42` 当成行号列去掉 | `code.py` 新增 `_decoration()`（按钮、装饰类名、`copy` 类名，`decorations()` 也用它）；`_strings` 在 `<pre>` 里不跳过清洗要删的，改跳过装饰 |
| F03 | 高 | 单元格里的公式交给 `_formula` 时还没清洗，公式里隐藏的元素、隐藏的 TeX 照算：`<mi aria-hidden="true">abc</mi>` 让一格的分数从 1 变成 4，正文成了表格 | `_formula` 加 `cleaned`：为真时跳过第 2 步要删的元素；`_code_score` 用它 |
| F04 | 中 | 遇到 `<math>` 就不再往里走，第 0 步在公式里读的逐行元素计 0：`<p><math><mi class="line">abc</mi></math></p>` 读出 `abc`，原来计 3，修复以后计 0，表格不再胜出 | 第 0 步整个读的公式（它自己或外面在读的范围里）照第 3 步计一次；只读其中一部分的，照常往里走，读到的文字照算。公式里的段落仍不给权重（见下面“修复中补的一处”） |
| F05 | 中 | `_strings` 从候选列的子元素开始，不看候选列自己会不会被删：隐藏的 gutter 单元格里 `<pre>` 有隐藏的字母时，gutter 不算行号列，清洗把它换成空格，表格留下两格，代码 `abc` 成了表格 `\tabc` | 清洗删掉候选列自己时（`whole`），它的 `<pre>` 里清洗要删的照样不算 |
| F06 | 中 | C-F04 的两例显示的文字与 TeX 相同，期望都是公式那边落选：公式计 0 时也全部通过，管不住“计一次”与“TeX 优先” | 新用例：显示 `x`、TeX `abc`，表格胜过两个字的正文；整页里 TeX 的十个字让 `article` 不过半。代码单元格与普通单元格各跑一次 |
| F07 | 中 | C-F01 第三例（`<pre>` 以外隐藏的字母）只看代码列表，行号 `1` 残留成段落也看不出来 | 改用 `kinds()` 对整页的块断言：没有残留的行号段落 |
| F08 | 低 | ADR-068 代价里“正文与普通单元格一样”写得过宽：第 0 步只读一部分时（几个直接的 `<code>`），其余段落不计，普通单元格里照计 | 代价那一条只在第 0 步读整个单元格时成立；只读一部分时写明两者可能不同 |
| F09 | 低 | 第 1 轮记录写 C-F04 两例“都读成表格”，第二例不是 | 见下面的订正 |

**订正第 1 轮记录（F09）。** 上一节“复现”的 C-F04 一条写“两例都读成表格”，不对。第一例读成表格：`assert [('table', 'abcabc\tx')] == [('paragraph', '正文很长')]`。第二例的公式不在段落里，表格没有段落权重；公式算了两遍，`article` 不过全页一半，胜出的是六个字的旁注：`assert [('paragraph', '旁注旁注旁注')] == [('paragraph', '正文一二'), ('paragraph', '正文三四')]`（`fix-r1-repro/before.out` 第 299 行）。两例都是断言失败，失败的个数不变。上一节的文字保持原样，以这里为准。

**修复中补的一处。** F04 让第 0 步只读一部分的公式照常往里走以后，公式里的 `<p>` 也走到了，会给单元格以外的元素权重。ADR-068 第 1 条写的是公式里的段落不给权重。提交以前在本机用探针看到：`<math><mtext class="line"><p>abcdef</p></mtext></math>` 让表格胜过了正文。所以给段落权重时跳过在公式里的，并加了用例。

**跟进项**（Codex 的 `follow_ups`，与前几轮的同一件事）：页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素，另行核对，不在本单元改。

提交：
- `8b89947b`：ADR-068 原地修改（第 1 条单元格的计分、第 2 条行号列、代价、验收），docs/29“修复单元第 1 轮补”，MANIFEST。
- `4ebfc35d`：`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`。

**新用例与改写的用例**（`tests/unit/test_content_code.py`）：
- `test_a_cell_of_code_s_paragraphs_in_a_link_weigh_nothing`（F01）：表格在 `<a href>` 里，正文仍是 `正文`；没有 `href` 的 `<a>` 作对照，表格胜出。
- `test_a_gutter_s_copy_button_does_not_keep_it_from_being_a_column`（F02）：代码是 `42`。
- `test_what_step_2_drops_in_a_formula_in_a_cell_of_code_weighs_nothing`（2 个，F03）：隐藏的 `<mi>`，隐藏的 TeX 注释。
- `test_a_line_step_0_reads_in_a_formula_weighs_its_text`（3 个，F04）：公式里的逐行元素计它的文字，表格胜过正文；公式外的逐行元素作对照；第 0 步一点不读的公式（单元格读的是两个直接的 `<code>`）不计，正文胜出。
- `test_a_paragraph_in_a_formula_step_0_reads_in_part_weighs_nothing`（2 个，修复中补的一处）。
- `test_code_the_page_shows_takes_a_gutter_cleaning_drops` 改为 2 个（F05）：原来的 `1`，加上 `<pre>` 里有隐藏字母的。
- `test_a_formula_in_a_cell_of_code_weighs_its_tex`（2 个，F06）。
- `test_a_hidden_element_s_text_in_a_pre_is_code_whether_it_is_a_column` 改为对整页的块断言（F07）。

**复现**（`reports/runtime/t046-land/fix-r2-repro.sh 4ebfc35d`：这些用例照 `4ebfc35d`，`code.py` 与 `extract.py` 换回 `e6eaf271` 的，跑完复原；结果在 `fix-r2-repro/`）：17 个用例，6 个失败，都是断言失败（`fix-r2-repro/before.out`）：
- F01：链接里的表格 `assert [('table', 'abcdef\tx')] == [('paragraph', '正文')]`；
- F02：带复制按钮的行号列，代码读成了 `1`，不是 `42`；
- F03 两个：隐藏的 `<mi>` 与隐藏的 TeX，都是 `('table', …) == [('paragraph', '正文')]` 失败；
- F04：公式里逐行的 `<mi class="line">`，`assert [('paragraph', '正文')] == [('table', 'abc\ty')]`；
- F05：`<pre>` 里有隐藏字母的 gutter，`assert [('table', '\tx')] == [('code', 'x')]`。

通过的 11 个分三类：
- 对照：没有 `href` 的 `<a>`；公式外的逐行元素；第 0 步一点不读的公式；原来的 gutter `1`。
- 用例缺口：F06 两个、F07 三个。被管的行为在 `e6eaf271` 上本来就对，由下面的 `U1-F06` 与第 1 轮的 `R8-F04` 变异体证明。
- 公式里的段落两个：`e6eaf271` 不往公式里走，本来就不给权重；这一处是 F04 修复以后才需要的。

**变异**（`reports/runtime/t046-land/mutants-t046fix-r2.py`，69 个）：
- 第 1 轮的 61 个照原样都跑，全在本单元改过的代码里。
- 其中 9 个按新写法改了匹配的文字，去掉的规则不变：
  - `T046 what no page shows read`、`R7-F06 no element skipped`（`_strings` 的遍历改用 `kept()`）；
  - `C-F01` 两个（`<pre>` 在清洗删掉整列时也清洗）；
  - `R8-F01 a paragraph in a formula counts`：含段落的公式照常往里走，并让公式里的段落给权重；
  - `C-F03 a formula beside the code weighs`：第 0 步一点不读的公式照公式的字数计；
  - `C-F04` 两个（公式按 `cleaned=True` 读）；
  - `C-F02 weights after all paragraphs`（挪动的权重连同新加的链接检查）。
- 加本轮 8 个：
  - 链接里的段落照给权重（F01）；
  - `<pre>` 里的装饰照算，`copy` 类名不算装饰（F02）；
  - 公式不清洗就计（F03）；
  - 只读一部分的公式计 0，公式里的段落给权重（F04）；
  - 清洗删掉的整列里 `<pre>` 照不清洗读（F05）；
  - 单元格里的公式计 0（F06 的缺口）。
- F07 的缺口由 61 个里的 `R8-F04 a column's dropped text read` 管。
- 判定同前：只有断言失败算杀死。
- 提交以前在本机只用两个用例文件试过新加的 8 个，都以断言失败。这只作预查，判定以下面的检查为准。

**检查**（串行队列任务 `11-sn-t046-fix-r2`：`MUT=mutants-t046fix-r2.py check.sh 4ebfc35d`）：
- ruff、ruff format、mypy 通过；全部用例 3210 个通过（`check-4ebfc35d/`，2026-12-21T15:09Z–15:41Z）。
- 变异体 69 个，每个都跑了全部 1029 个用例，跑完工作树干净：
  - 68 个被断言杀死，其中本轮 8 个，各被自己那条的用例杀死。
  - 1 个存活：`R1-F03 one taken out read again`。第 7、8 轮与本单元第 1 轮已记为等价变异体，理由见第 7 轮记录。本轮改的是单元格的计分（公式清洗以后计、公式里的段落不给权重、链接里的段落不给权重），没有碰第 0 步遍历页面的那一段。
- 为这个存活的变异体在 `4ebfc35d` 与施加了它的副本上各跑了 6 个探针，两边输出逐行相同（`reports/runtime/t046-land/fix-r2-survivor/`，副本确认是被导入的那一份）：
  - 第 7 轮的 4 个；
  - 第 1 轮的 `t046fixprobe6.py`；
  - 本轮新加的 `t046fixprobe7.py`。它放的是三种代码单元格：含段落且有第 2 步要删的文字与 TeX 的公式；链接里的段落；公式里的逐行元素。每种都放在别的代码取出的列里，隔 3、4 层，旁边有正文。
- 记下理由，不算杀死，也不改代码。

原始结果的 SHA-256（`reports/runtime/t046-land/fix-r2-hashes.txt`）：

```
196249fb4d4fb5bec6a7fe0690eb6052cb7dd69b9f3f785906443f5ad417f10f  fix-r2-repro.sh
7b88ece7501ce10a326074682b0e2e85bcec4a10f052428b9fea5f8e4706b017  fix-r2-repro.log
4cf50ea37dd3e71a35e0fd379f8d8b8f645974f97b0cca8e0a3d0d12a118952d  fix-r2-repro/before.out
f05085e852160dd1adc299c1258164daf06b996cf0edcf00aadf12a785a16cb6  fix-r2-repro/before.result
a3febe950af383116f0e2747786eb0bae9345ef23224c175c175e02aea4afa4f  fix-r2-repro/exits.txt
d8270960d65727c35e53bc3fe67a49d7049256d881c7fb4114f10fb07842c9ee  fix-r2-repro/tree.txt
fa93e94ee9eeb668c5a0dfd74383af860bed430422ccd07d4f99a0b832c82dfa  mutants-t046fix-r2.py
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ebfc35d.log
aa8df96ad524e037ae259e1db5031a761c701f73184f658a80fadccc7e2e272f  check-4ebfc35d/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-4ebfc35d/format.out
6fe67988061f546f24705d7e26e7fb3c3e89613ee5a32d53bab305c0a704bfe1  check-4ebfc35d/format.result
9d08bca78905999ca797658f51d072e393851c9561688033e0308cf460dce2e8  check-4ebfc35d/head.txt
4a8b4e7943b7c5b55229d86d5e92f58d01d9754f4ab02f8896eb0c0c8888bf04  check-4ebfc35d/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ebfc35d/mutants.out
710d7823556d050709380e0ac1da4e9bacd9072a5f98fa03405dd0719ffd5333  check-4ebfc35d/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-4ebfc35d/mypy.out
5c34f97857e510b3673f86aff6bebf74e6db292337f0a072358bf3c3cca024a0  check-4ebfc35d/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-4ebfc35d/ruff.out
38c9e2ac40693b78807d0348b27f8709999ef3c6319291bcad4c11d4c1e3faa3  check-4ebfc35d/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-4ebfc35d/status-after.txt
02aaafcbab66b32cb513622e171e7ea962c5928838a35056758ac54889f7b760  check-4ebfc35d/tests.out
6a53494c7bc28fa830bbfc628949989610b6c39d542a42b7424d8008ac1509f1  check-4ebfc35d/tests.result
c04816c7df835ee80c646fad1dd9d0e0313e18f31cd3dfe40ea9e18c465ef563  fix-r2-survivor/README.txt
1a08c81c446152268a357f3bcea0f46271fbb91b3add997be4737c3eadc72304  fix-r2-survivor/t046fixprobe6.out
c7ab76f5c25e3a62f0bcd170b8688d16bf6d9537460bd9aaa4e362d5266e0011  fix-r2-survivor/t046fixprobe6.py
d039328ab6f12cfb505213b758093b7e57a7e8ba00ef942011a30928020d0601  fix-r2-survivor/t046fixprobe7.out
829a33e4b345b76f5f4ae2c0ebcb112cc414eabf6d17a07bb26988779fc1c14e  fix-r2-survivor/t046fixprobe7.py
5f39e091d18011d0827f597a74bfa35888bdd5bda7b8c3855e7a6b8aaa8c1597  fix-r2-survivor/t046r7probe.out
7686e1449e0aeec38d70d7b3df6578d752d2d6d683057c72a8dd8f9898e808d4  fix-r2-survivor/t046r7probe.py
cc504f9049f9254863b1ab543cff5e1a1ef063d7b7352b553029699fe362348a  fix-r2-survivor/t046r7probe3.out
edd8292a774223cfaaa8fc78ef8b4e97abe48666f0b650edfbacf6d8b0f68ad9  fix-r2-survivor/t046r7probe3.py
d969a953f8edf0c40420262c3684c9f25c468bd8ac05d4691d8cb2a9c14b4522  fix-r2-survivor/t046r7probe4.out
f1d7d5b2bab723f5e4d67fc5d83220265de094cc356f0d55daabda06e9cc0b9e  fix-r2-survivor/t046r7probe4.py
4b71722ded866dc36d23aff3fa4dbe621f0211b4549296e4cd16c61ed7ef418b  fix-r2-survivor/t046r7probe5.out
3c66537986d0fb5a3fa8d8a53d83983d873b1bbb966c143e6cbf353edc772528  fix-r2-survivor/t046r7probe5.py
ed4f19a0cbfece7a66c3a53c42611bf4785050e5e4c416a1eef427076102fccf  ../queue-s9/11-sn-t046-fix-r2.sh.done
dabdff6aa9b2eb1ced73fbdc4ddcccc0a4fefa5b52d17e145e7dfb34b867728b  ../queue-s9/11-sn-t046-fix-r2.log
```

## 修复单元审核第 2 轮（2026-12-21）

`reports/runtime/t046-land/fix-review-r2.sh 1d3f2c40`：
- 基线 `02137a71`，受审的是第 1 轮的修复 `8b89947b`、`4ebfc35d` 与记录 `1d3f2c40`；
- 模型 `gpt-6.3-astra`，推理 xhigh，读自 `codex.log`；
- 原始结果在 `reports/runtime/t046-land/fix-review-r2/`，从工作树里的 `codex-review-20261221T154436Z-r2.hmxYOH/` 原样复制。

结果 2 高 3 中 1 低。高、中合计 5，第 1 轮是 7。本单元上限 3 轮加 1 次收口复核，下一轮（第 3 轮）是最后一轮。

六条都成立：
- F01、F02 先用产品的抽取（BeautifulSoup，锁定的依赖）复核：脚本 `reports/runtime/t046-land/fix-r2-verify/probe.py`，结果在 `probe.out`，跑在 `02137a71`、`e6eaf271` 与 `1d3f2c40` 上。两条都是基线对、修复以后错：
  - F01 来自本单元第 1 轮的修复：公式按清洗以后计，却没管到 TeX 注释里面；
  - F02 来自收口复核 C-F01 的修复：`<pre>` 里的文字都算。
- F03 是遍历的开销：段落数乘以深度，基线没有。
- F04、F05 是用例缺口：被管的行为在 `1d3f2c40` 上是对的，用例没有管住。
- F06 是 ADR 的文字：同一个探针上，代码单元格的正文是注释，普通单元格的是表格。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | `_formula(cleaned=True)` 只看 `annotation` 自己会不会被清洗删掉，接着读注释的 `_note_text` 不管注释里面。`<annotation encoding="application/x-tex"><span aria-hidden="true">abc</span></annotation>` 让单元格计 3 个字，侧栏表格胜过了正文 `正文`；基线与普通单元格都是 `正文`。注释里的 `<script>` 也一样 | `_note_text` 加 `cleaned`：为真时跳过第 2 步要删的元素。`_formula` 把自己的 `cleaned` 传给它。注释因此是空的时，公式照显示的文字计，即 `x` |
| F02 | 高 | `_strings` 进了 `<pre>` 只跳过装饰，仍读第 0 步不会读的隐藏文字。gutter 的 `<pre>` 里逐行元素旁边有隐藏的 `x` 时，gutter 不算行号列；第 0 步只读逐行元素，剩下的 `1` 把旁边的代码 `42` 当成行号列去掉。几个直接的 `<code>`、`<li>` 也一样 | 判断行号列时，`<pre>` 里只走第 0 步当作代码读的部分：`code_blocks.read` 的结果，去掉装饰；有直接的 `<code>`、逐行元素或 `<li>` 时只走它们，没有时照原样走整个 `<pre>` |
| F03 | 中 | `_code_score` 已经在遍历整个单元格，每个 `<p>`、`<li>` 出栈时还 `find_parent("math")`，没有公式时一直查到根。段落多、嵌得深时，查找次数是两者的乘积 | 在不在公式里随遍历往下传（`formulas` 与栈上的 `in_formula`），不再查祖先 |
| F04 | 中 | F04 的用例里公式只有一个逐行元素，读这一行与读整条公式都是 `abc`。改成“公式里有第 0 步读的元素就整条计”，用例照样通过 | 加一例：公式 `abcde` 里只有 `a` 是逐行元素，计 1 个字，正文 `正文` 胜出。变异体 `U2-F04` |
| F05 | 中 | F02 的用例只放了 `<button>`。让 `_strings` 只跳过按钮，用例照样通过 | 用例按装饰参数化：按钮、`<span class="copy">`、`<span class="line-number">`、没有装饰。变异体 `U2-F05` |
| F06 | 低 | ADR-068 代价里说，第 0 步读整个单元格时，正文与普通单元格一样。这也过宽：单元格里有 `<div role="main">` 时，普通单元格的表格成了正文，代码单元格的正文仍是注释 | 代价那一条加限定：单元格里也没有页面标成正文的元素（`article`、`main`、`role="main"`）。单元格成了代码以后，它们不再是正文的候选 |

**跟进项**（Codex 的 `follow_ups`，不在本单元改）：
- 整列隐藏时（`whole`），`<pre>` 里的装饰仍算进行号列的判断：`<td class="gutter" aria-hidden="true"><pre><span class="copy">复制</span>1</pre></td>` 留下一格空的单元格，旁边的代码成了表格。探针确认基线 `02137a71` 也是这样（`probe.out` 的 `follow hidden gutter copy`），是已有的行为。
- 页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素（前几轮同一件事）。

提交：
- `bbcaca66`：ADR-068 原地修改，含第 1 条单元格公式的 TeX、段落的公式随遍历往下传，第 2 条 `<pre>` 里只按第 0 步读的部分判断，以及代价与验收；docs/29“修复单元第 2 轮补”；MANIFEST。
- `08959228`：`backend/app/content/code.py`、`backend/app/content/extract.py`、`tests/unit/test_content_code.py`。

修复以后，同一个探针在 `08959228` 上的结果与基线相同（`fix-r2-verify/probe-08959228.out`）：
- F01 四例都是 `正文`；
- F02 三例的代码都是 `42`；
- F04 是 `正文`，F05 两例都是 `42`；
- F06 照 ADR 新写的那样，代码单元格是 `正文`，普通单元格是表格。

**新用例与改写的用例**（`tests/unit/test_content_code.py`）：
- `test_what_step_2_drops_in_a_formula_in_a_cell_of_code_weighs_nothing` 加 2 个（F01）：TeX 注释里隐藏的 `<span>`、注释里的 `<script>`。
- 新增 `test_what_step_0_does_not_read_of_a_gutter_s_pre_does_not_keep_it_from_being_a_column`（3 个，F02）：隐藏的 `x` 旁边分别是逐行元素、两个直接的 `<code>`、`<li>`。代码都是 `42`。
- 新增 `test_a_cell_of_code_s_paragraphs_look_up_no_ancestors_for_a_formula`（F03）：
  - 把 `PageElement.parents` 换成计数的版本；
  - 页面是 100 层 `<div>` 里一张表格，`code` 单元格里分别放 200 个、50 个段落，旁边一段正文；
  - 断言两次抽取走过的祖先一样多。修复以前是 21332 对 5732。
- `test_a_line_step_0_reads_in_a_formula_weighs_its_text` 加 1 个（F04）。
- `test_a_gutter_s_copy_button_does_not_keep_it_from_being_a_column` 改为按装饰参数化，4 个（F05）。

**复现与对照**（`reports/runtime/t046-land/fix-r3-repro.sh 08959228`，只跑单元用例；结果在 `fix-r3-repro/`）：

本轮的新用例与改写的用例，跑在 `08959228` 上，`code.py` 与 `extract.py` 换回 `1d3f2c40` 的，跑完复原。16 个里 6 个失败，都是断言失败（`before.out`）：
- F01 两个：`[('table', 'xabc\ty')]`、`[('table', 'x\ty')]` 不等于 `[('paragraph', '正文')]`；
- F02 三个：代码分别是 `1`、`1\n2`、`1`，不是 `42`；
- F03 一个：`assert 21332 == 5732`。

通过的 10 个分两类：
- 本来就对的参数（7 个）：F01 原有的两个、F04 原有的三个、F05 的按钮与没有装饰两个；
- 两条用例缺口（3 个）：F04 的新参数、F05 的 `copy` 与 `line-number` 两种装饰。缺口由下面的对照证明。

对照：在修复以后的代码上放进各自要杀死的变异体，分别跑 `1d3f2c40` 的用例与本轮的用例。
- `U2-F04`（公式里有第 0 步读的元素就整条计）：
  - 旧用例 3 个都通过；
  - 新用例里新加的参数失败，`assert [('table', 'a\ty')] == [('paragraph', '正文')]`。
- `U2-F05`（`<pre>` 里只把按钮当装饰）：
  - 旧用例 1 个通过；
  - 新用例里 `copy` 与 `line-number` 两个参数失败，代码是 `1`，不是 `42`。

跑完复原，工作树干净。

**变异**（`reports/runtime/t046-land/mutants-t046fix-r3.py`，76 个）：
- 第 2 轮的 69 个照原样都跑。
- 其中 4 个按新写法改了匹配的文字，去掉的规则不变：
  - `R8-F01 a paragraph in a formula counts`、`U1-F04 a paragraph in a formula walked gives`：段落在不在公式里，现在随遍历往下传（`in_formula`）；
  - `C-F01` 两个：`_strings` 现在走 `inner()` 给的节点。“dropped for it”让列自己的 `<pre>` 的子节点按清洗算，“in a column”让列里的 `<pre>` 按清洗算。
- 加本轮 7 个：
  - TeX 注释不清洗就读，两处，`_formula` 不传、`_note_text` 不跳（F01）；
  - 列里的 `<pre>` 整个读（F02）；
  - 段落再查祖先、`in_formula` 不往下传（F03）；
  - 公式里有第 0 步读的元素就整条计（F04 的缺口）；
  - `<pre>` 里只把按钮当装饰（F05 的缺口）。
- 没有加的：`<pre>` 的 `read()` 不去掉装饰。`kept()` 仍把装饰留在外面；装饰包着逐行元素时，`read()` 取别的逐行元素或整个 `<pre>`；没有用例能区分。
- 提交以前在本机用两个用例文件预查了新加的 7 个与改过匹配的 4 个，都以断言失败。判定以下面的检查为准。

**检查**（串行队列任务 `11-sq-t046-fix-r3`：`MUT=mutants-t046fix-r3.py check.sh 08959228`）：
- ruff、ruff format、mypy 通过；单元、合同与内容相关的安全用例（`check.sh` 跑的范围）3220 个通过（7 分 17 秒）。第 2 轮记录说“全部用例 3210 个”，跑的是同一个范围，应为“单元、合同与内容相关的安全用例 3210 个”。
- 变异体 76 个：75 个被断言杀死，每个都跑满 1039 个用例；跑完工作树干净（`check-08959228/`，2026-12-21）。本轮加的 7 个与改过匹配的 4 个都在被杀死的里面。
- 1 个存活：`R1-F03 one taken out read again`。第 7、8 轮与本单元第 1、2 轮已记为等价变异体，理由见第 7 轮记录，第 2 轮的 6 个探针在 `fix-r2-survivor/`。本轮改的是单元格公式的 TeX（`_note_text`、`_formula`）、段落在不在公式里（`_code_score`）与行号列的判断（`code.py` 的 `_strings`），没有碰第 0 步遍历页面、查容器还在不在页面里的那一行。

原始结果的 SHA-256（`reports/runtime/t046-land/fix-r3-hashes.txt`）：

```
2f398a6827868a66c6d4c4dc175f74702aad7bd13d59d3d66eb9d3ad2c7093aa  fix-review-r2/codex.log
f51fc659b7908fec035370ea5d543a1970f57f240e314d9fcc8360b28db2efe1  fix-review-r2/meta.txt
76cd6325b53b2bcba24b05ab7fbd6da24a377f86ae9c779d85d6b9eca12f34ae  fix-review-r2/prompt.md
494962ddeaa0b81b752cb540e3d92376957ecf633b164f4c9d3c3736c5db5d0c  fix-review-r2/review.json
af03b17f6abf48c8806933d8a13d1dd6aa3d3df0f479601d813d4572bd4ea497  fix-review-r2.out
462a34e3c20dc7f8f6d97dd2c38f6ddbeb3dc93076a0b2bada90a98d71e0e2ec  fix-review-r2.sh
31bb310af80a2f27e8cede9c8c9106ef00dbdcc4c1edf22e10f16259059a614f  fix-r2-verify/probe-08959228.out
fbf4ffdb8f868962be21001ba3b2a01342f24f0fcb71bae12eafe26fdf8bfd06  fix-r2-verify/probe.out
ba1a9672f658fd19327c006f4378de3ea51d3f0dd299bceb2b4b8fdc17e3f2db  fix-r2-verify/probe.py
637e03296dfaec73f1710ca225b6713d78485ede5a5b6a49f21bc189843a605e  fix-r3-repro.sh
775b2d1b1d058818a8c49537b5590f998abf2173afcc9b8ff21ef95a7581e598  fix-r3-repro.log
a8af154b2e8ec5ff88b40e6750ce905484dbb984c5a9195e82f53042f2416eba  fix-r3-repro/before.out
8c5e151c60794b07b1d46ca051e4ea0dadc4850ead2572bfe238d613678e4109  fix-r3-repro/before.result
cd5c4327edb03d91e0692129538948cc07f79a28c641522665c5dd5df6748a77  fix-r3-repro/contrast-f04-r2test.out
8fb7b0359a22cb0f3f2e67c65c22155ab66271bbf6ceecced8aae90ee9b6f2e4  fix-r3-repro/contrast-f04-r2test.result
ec03f646ae769ca1bcfa621ae92b6716e78a3d93228dd14349024a8f55374029  fix-r3-repro/contrast-f04-r3test.out
fd8c26ec31445a854a97edaab02a11f9ff3dc96f98cb4ed7ece0559e697323b2  fix-r3-repro/contrast-f04-r3test.result
125c8dd2d4cf6d133fb1878da4b59883496fc17e08aae33dbb0ad5276b5d9277  fix-r3-repro/contrast-f05-r2test.out
2f115f08e10e9764caa210cf3e402731323c273f6ad5fcb42c08bcf0f4a6a3d0  fix-r3-repro/contrast-f05-r2test.result
6e181a691eecc12e4f317fe0bd837b53f2df57f303ac3f4faf1b0d28de65b3a2  fix-r3-repro/contrast-f05-r3test.out
b34337ff9c1b528d1a2f1e71bd46894a3730e1c2525603aa53c35e12f0acadc1  fix-r3-repro/contrast-f05-r3test.result
6091e4f6091312a0c1b3c0dc0d8be1d67810a12ab194bfdbf8b979cb8244235f  fix-r3-repro/exits.txt
1df2d9e653e5bbf5573eae9107720000720697f15f7711bd22d47966afdec79f  fix-r3-repro/tree.txt
2a23685f84cbe8444c334a7e7da7106c30eb48b4cdce352b9b3f23b9676ff389  mutants-t046fix-r3.py
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-08959228.log
8557e9760ae6260cb8a9b6825e9d27dda64595d654a2c996c64df00070282afd  check-08959228/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-08959228/format.out
1319c5dafd5ad57a403b266a49eb5aef5c78feb16291e72fe8f0bcce32c00f4d  check-08959228/format.result
1bfcc345accbe1c9f92d2b5c2f97cc8f0537214b43e19467c1bad02f3c59dbb1  check-08959228/head.txt
cfb88debc7dadeffb7e13ad77f6f5f19eec3719e5fc398c9687e89a2198f1fb0  check-08959228/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-08959228/mutants.out
ec9644b5299f23b497cb08af6794bbfb8faacf9823ed41dc6472166c64a19048  check-08959228/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-08959228/mypy.out
bb5dc7e0c723e8ae6df0ff7be67de78a968216839739e2210decf1cd677562c7  check-08959228/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-08959228/ruff.out
b9cdf7b92dc8471dd2d54d6a43c98bf8c59656a14adc4cf73bf73eb5c66e09c3  check-08959228/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-08959228/status-after.txt
80ff6fca7b707fa6257c948d4a824f9015e4007d5d3f19552c3f52be02eab159  check-08959228/tests.out
eb2f1ac55bdbaff60bed28e179aed0ec6d226a3e9dbfafba3defca54837be00f  check-08959228/tests.result
c520fda9ff55f09ad8a42a45ee7d2f8a9392f49c5e755b8d0878b78c95afea9d  fix-review-r3.sh
caa97499f5992e5026f0b849de8fecfbeec76f48acf6c663512d5af6670e6017  ../queue-s9/11-sq-t046-fix-r3.sh.done
e828376e81c13b42c01a97af07d552459a304e5df2440b5e0014c9b07d2aa9c7  ../queue-s9/11-sq-t046-fix-r3.log
```

## 修复单元审核第 3 轮（2026-12-21，最后一轮）

`reports/runtime/t046-land/fix-review-r3.sh 05781b56`：
- 基线 `02137a71`，受审的是第 2 轮的修复 `bbcaca66`、`08959228` 与记录 `05781b56`；
- 模型 `gpt-6.3-astra`，推理 xhigh，读自 `codex.log`；
- 原始结果在 `reports/runtime/t046-land/fix-review-r3/`，从工作树里的 `codex-review-20261221T181231Z-r3.yoOeqe/` 原样复制。

结果 2 高 3 中 1 低。高、中合计 5，前两轮是 7、5。本轮是本单元三轮里的最后一轮：修复以后只对修复的差异做一次收口复核（不算一轮），不通过就记 BLOCKED。

六条都成立，先用产品的抽取（BeautifulSoup，锁定的依赖）复核：
- 脚本 `reports/runtime/t046-land/fix-r3-verify/probe.py`，结果在 `probe.out`；
- 跑在 `02137a71`（单元开始以前）、`1d3f2c40`（第 1 轮修复以后）与 `05781b56`（第 2 轮修复以后）上。

逐条的性质：
- F01、F02、F03 是第 2 轮修复带来的回退，两个基线都对：
  - F01、F02 来自第 2 轮 F02 的修复（`_strings` 里进 `<pre>` 就按 `read()` 选读的部分）；
  - F03 来自第 2 轮 F01 的修复（TeX 注释按清洗以后计）。
- F04、F05 是用例缺口：被管的行为在 `05781b56` 上是对的，用例没有管住。由下面的对照证明。
- F06 是 ADR 的文字：同一个探针在三个版本上都是代码单元格选正文、普通单元格选表格。

| 编号 | 级别 | 问题 | 修复 |
|---|---|---|---|
| F01 | 高 | `inner()` 遇到任何 `<pre>` 都按 `read()` 重选，包括已经是外层代码的内层 `<pre>`。`<article><pre class="line-numbers"><pre>x<code>1</code><code>2</code></pre></pre><pre>next</pre></article>`：第 0 步读外层是 `x12`，行号判断只看到内层两个直接 `<code>` 的 `12`，外层成了行号列，被下一段代码去掉。探针：两个基线是 `x12`、`next`，`05781b56` 只剩 `next` | 只在最外层的 `<pre>`（第 0 步的容器；`plan` 问到的元素都不在 `<pre>` 里，容器是最外层的）里按 `read()` 选，里面的 `<pre>` 照外层的读法走，不再自己选。遍历带上“在不在 `<pre>` 里” |
| F02 | 高 | `read()` 给的全部 `<li>` 各自入栈，丢了“按项读”的标志：每项连同里面的项再走一遍，项里还有 `<pre>` 时每层再选一次。gutter 里嵌套 4、8、12 层 `<pre><ol><li>`，最里层的 `1` 分别产出 8、128、2048 次，两个基线都是 1 次 | 按项读时每项只读自己的文字（同 `_item`、`_says`）：遍历带上“在第 0 步读的项里”，其中的 `<li>` 不再走；连同 F01，里面的 `<pre>` 不再选。探针在修复以后三种深度都是 1 次 |
| F03 | 中 | `_note_text(cleaned=True)` 照 `_why_dropped()` 跳过，漏了清洗的例外：`<pre>` 里只删页面不显示的（`_Cleaner.drop`）。TeX 注释 `x<pre><span aria-hidden="true">def</span></pre>`：普通单元格计 `xdef`（4 个字），代码单元格只计 `x`，正文成了旁边的 `正文`；两个基线都选表格 | 新的 `_drops(tag, in_pre)` 照清洗：`_why_dropped` 说要删的，在 `<pre>` 里只删 `SILENT`。`_formula`、`_note_text` 与 `_code_score` 的遍历都用它，并往下传“在不在 `<pre>` 里”。`_code_score` 也改，是因为它同样跳过：公式里第 0 步读的逐行元素中有 `<pre>` 时，里面隐藏的字原先不计，普通单元格计 |
| F04 | 中 | 第 2 轮 F01 的两个新参数里，公式显示的是 `x`，正文 `正文` 两个字。注释清洗以后是空的时，正确的回退计 1 个字，错误地计 0 个字，结果一样：把回退改成空串，四个参数照样通过 | 新用例 `test_a_formula_in_a_cell_of_code_weighs_what_step_2_keeps_of_it` 里加两个反向参数：TeX 被清空、显示 `abc`（3 个字，表格胜出）；第一条 TeX 被清空、下一条是 `defg`、显示 `x`（照下一条 TeX 计，表格胜出）。变异体 `U3-F04` 两个 |
| F05 | 中 | 第 2 轮记录说 `read()` 不去掉装饰时“没有用例能区分”，不对：`<span class="copy"><span class="line">x</span></span>1` 的 gutter，不去掉装饰时 `read()` 直接选中装饰里的逐行元素。另外 F02 三个参数选中的都只有数字，干脆不读选中的部分也能通过 | F02 的用例加两个参数：装饰包着唯一的逐行元素（代码 `42`）；逐行元素写着字母 `1a`（gutter 是代码，旁边那段只写数字的 `<pre class="line-numbers">` 成了它的行号列）。变异体 `U3-F05` 两个。第 2 轮记录的更正见下 |
| F06 | 低 | ADR-068 代价说代码单元格与普通单元格选正文一样，加了第 2 轮的限定仍然过宽：`<td class="code"><p>x<script type="math/tex">abc</script></p></td>`，代码单元格只计 `x`，正文是旁边的段落；普通单元格里清洗把脚本变成公式、计 `xabc`，正文是表格。下一条代价又说脚本不计，两条相抵 | 代价那一条再加限定：单元格里也没有写成 TeX 脚本的公式与装饰，并写明两边各怎么计 |

**第 2 轮记录的更正**（F05）：第 2 轮记录“变异”里“没有加的：`<pre>` 的 `read()` 不去掉装饰……没有用例能区分”不对。装饰包着唯一的逐行元素时，不去掉装饰的 `read()` 会选中它，gutter 读出 `x`，不算行号列，旁边的代码剩 `1`。本轮加了这一例与对应的变异体。原文保持原样，以这里为准。

**跟进项**（Codex 的 `follow_ups`，与前两轮同样两件，不在本单元改）：
- 整列隐藏时（`whole`），`<pre>` 里的装饰与逐行元素以外的文字仍算进行号列的判断。探针确认基线已经这样。
- 页面的标题、`meta`、`base` 的查找也会读到代码容器里的同名元素。

**修复的提交**：
- `9f80001e`：ADR-068 原地修改，docs/29“修复单元第 3 轮补”，MANIFEST。
  - 第 1 条：公式里 `<pre>` 中的元素照清洗的例外计；TeX 注释清洗以后是空的，照下一条 TeX，没有再照显示的文字。
  - 第 2 条：行号列只在最外层的 `<pre>` 里、先去掉装饰再选第 0 步读的部分，里面的 `<pre>` 照外层读，`<li>` 各读自己的文字一次。
  - 代价：同上 F06。
  - 验收：加“收口复核修复单元第 3 轮”一项。
- `2fe1d835`：`backend/app/content/code.py`（`_strings`）、`backend/app/content/extract.py`（`_drops`、`_formula`、`_note_text`、`_code_score`）、`tests/unit/test_content_code.py`。

修复以后，同一个探针在 `2fe1d835` 上：
- F01 是 `x12`、`next`；
- F02 三种深度都是 1 次；
- F03 选表格；
- F04、F05 与修复以前相同（行为本来就对）；
- F06 照 ADR 新写的那样，代码单元格选正文，普通单元格选表格。

**新用例与改写的用例**（`tests/unit/test_content_code.py`）：
- 新增 `test_a_pre_in_a_line_number_pre_is_its_code_for_the_column`（F01）。
- 新增 `test_a_gutter_s_nested_items_and_pres_are_each_read_once`（F02）：数 `_strings` 在判断行号列时（给了 `dropped`）产出的 `1`，嵌套 12 层与 4 层一样多。修复以前是 2048 对 8。
- 新增 `test_a_formula_in_a_cell_of_code_weighs_what_step_2_keeps_of_it`（7 个，代码单元格与普通单元格各核对一次）：
  - F03 五个：TeX 注释里 `<pre>` 中隐藏的 `def`（表格）、`<pre>` 中的脚本（正文）、显示部分 `<pre>` 中隐藏的 `bcd`（表格）、`<pre>` 里的 TeX 注释中隐藏的 `bcd`（表格）、公式里逐行元素中 `<pre>` 里隐藏的 `abc`（表格）；
  - F04 两个，见上。
- `test_what_step_0_does_not_read_of_a_gutter_s_pre_does_not_keep_it_from_being_a_column` 改为按 `(gutter, code)` 参数化，加两个（F05）。

**复现与对照**（`reports/runtime/t046-land/fix-closing-repro.sh 2fe1d835`，只跑单元用例；结果在 `fix-closing-repro/`，跑完复原，工作树干净）：

本轮的新用例与改写的用例，跑在 `2fe1d835` 上，`code.py` 与 `extract.py` 换回 `05781b56` 的。14 个里 6 个失败，都是断言失败（`before.out`）：
- F01：`[('code', 'next')]` 不等于 `x12`、`next` 两段；
- F02：`assert 2048 == 8`；
- F03 四个：TeX 注释里 `<pre>` 中隐藏的 `def`、显示部分 `<pre>` 中的 `bcd`、`<pre>` 里的 TeX 注释、逐行元素中的 `<pre>`，都选了正文，应为表格。

通过的 8 个分两类：
- 本来就对的参数：F03 的脚本一例、F05 原有的三个；
- 用例缺口：F04 两个、F05 新加两个。缺口由下面的对照证明。

对照：在修复以后的代码上放进各自要杀死的变异体，分别跑 `05781b56` 的 `test_content_code.py` 与本轮的。四个变异体用旧用例都是 277 个全过；用本轮的用例：
- `U3-F04 a TeX cleaning blanks weighs nothing`：清空后显示 `abc` 的与接着有 `defg` 的两个参数失败，都选了正文；
- `U3-F04 a TeX cleaning blanks ends the look for TeX`：接着有 `defg` 的参数失败；
- `U3-F05 a <pre>'s roots chosen with its decoration in`：装饰包着逐行元素的参数失败，代码剩 `1`；
- `U3-F05 the roots chosen read nothing`：逐行元素写着 `1a` 的参数失败，代码成了 `42`。

**变异**（`reports/runtime/t046-land/mutants-t046fix-closing.py`，87 个）：
- 第 3 轮的 76 个照原样都跑。其中 15 个按新写法改了匹配的文字，去掉的规则不变：
  - `_strings` 的遍历多带两个标志：`T046 what no page shows read`、`R7-F06 no element skipped`、`C-F01` 两个、`U2-F02`。
  - 清洗的判断改由 `_drops`：`R8-F01 a paragraph cleaning drops counts`、`R8-F03` 四个、`C-F04 a formula in a cell all its text`、`U1-F03`、`U1-F06`、`U2-F01` 两个。
  - 其中 `R8-F03 a pre counts no hidden code` 改成 `<pre>` 容器也按 `_why_dropped` 跳过：`<pre>` 容器自己的子元素已经在 `<pre>` 里，照搬原来的改法就与原代码等价。
- 加本轮 11 个：
  - F01 一个：里面的 `<pre>` 再选一次；
  - F02 一个：项连同里面的项一起读；
  - F03 五个：`_drops` 不看 `<pre>`；TeX 注释不告诉它在 `<pre>` 里；公式、注释、单元格的遍历各不往下传 `<pre>`；
  - F04 两个：清洗清空的 TeX 计 0 个字；清洗清空的 TeX 就不再找下一条；
  - F05 两个：选根时不去掉装饰；选中的根一个字也不读。
- 第 3 轮记录说“没有加的”那一个（选根时不去掉装饰）这次加了，F05 证明用例能区分。
- 没有加的：`_code_score` 告诉 `_formula` 公式在不在 `<pre>` 里。要有一个在 `<pre>` 里、又在第 0 步只读一部分的公式里的公式，没有用例这样写。
- 提交以前在本机只用 `test_content_code.py` 预查了新加的 11 个，都以断言失败。判定以下面的检查为准。

**检查**（串行队列任务 `11-st-t046-fix-closing`：`MUT=mutants-t046fix-closing.py check.sh 2fe1d835`）：2026-12-21 19:00Z–19:39Z，输出在 `check-2fe1d835/`，每项都在有内存上限的作用域里，没有 OOM，开始与结束时工作树干净：
- ruff、ruff format、mypy 通过；单元、合同与内容相关的安全用例 3231 个通过（`-W error`，7 分 20 秒）。
- 变异体 87 个：86 个被断言杀死，每个都跑满 1050 个用例；本轮加的 11 个都在内，`U3-F05 the roots chosen read nothing` 由逐行元素写着 `1a` 的参数杀死。
- 1 个存活：`R1-F03 one taken out read again`。第 7、8 轮与本单元前两轮已记为等价变异体，理由见第 7 轮记录。本轮改的是行号列选读的部分（`code.py` 的 `_strings`）与清洗的判断（`extract.py` 的 `_drops`），没有碰第 0 步遍历页面、查容器还在不在页面里的那一行。

原始结果的 SHA-256（`reports/runtime/t046-land/fix-closing-hashes.txt`）：

```
45fced9f8ca38769d4bb659e57429120f008e19aaf307a69624d308e2e451823  fix-review-r3/codex.log
09dd92402992eeb0801237b478ab684ce7628f4180dd939664eff0689ce459f0  fix-review-r3/meta.txt
16e071835a25da51818f89a9880371f8dd6f281a424e20a4ae8870d677f3546c  fix-review-r3/prompt.md
126e8e989d81ad481cb8d69cac745425f8c09a9fd5b0443ee4ec7d836e37baa1  fix-review-r3/review.json
15ac4ec1391c19ac747d1d297ba88b7b9b92b015987c94a40cde6f421f114c63  fix-review-r3.out
c520fda9ff55f09ad8a42a45ee7d2f8a9392f49c5e755b8d0878b78c95afea9d  fix-review-r3.sh
691cee5fded0b11d8cb10873706e936ac552754925bc7589e538ce10337dea3e  fix-r3-verify/probe.py
6086c64529bcfa0036c917d0d6fa7e6684292b592144964a464e5a924e579453  fix-r3-verify/probe.out
63818334643ed23d7291e6f370faaa3c48785f36c3399546f1c5f10318c28c6e  fix-closing-repro.sh
2a1a8de20c4ff87cb535c2f21af96ddae88eb6368829b90c088707f216953723  fix-closing-repro.log
a48bbb12c064b6409c2df6500c7fc038f5c7ecd3d97089a32aac9d2786b5e925  fix-closing-repro/before.out
6da4b88df2dadf7f143228069ff013873d083f09a3a0adfca800c29826bee8f1  fix-closing-repro/before.result
b2d410b5817adcfe221595e9b218b090d336886576d0c6caa1fd06255d7baffa  fix-closing-repro/contrast-1-r2test.name
8b2aa51aeca602f4a6b910017887f8c642cfc5725f6647550a04d1f465b8c100  fix-closing-repro/contrast-1-r2test.out
0e710203fe84b64a19ce057ca48a64f1678bc1e2d0e38555eafdaed6957aa4c3  fix-closing-repro/contrast-1-r2test.result
b2d410b5817adcfe221595e9b218b090d336886576d0c6caa1fd06255d7baffa  fix-closing-repro/contrast-1-r3test.name
ebb317d0a7ce294bb3db5871f65eb62ffb0368425923102bddeb4cf9e1f542d8  fix-closing-repro/contrast-1-r3test.out
2d5b18f4dfbab905806a2784f3f1aa20cabcc0d70762bcdcd8ec380930be9e0c  fix-closing-repro/contrast-1-r3test.result
0f26d6a20411a9bbb33beed7203289b2cd5ed85b40b0954881b77bff5c5cd091  fix-closing-repro/contrast-2-r2test.name
8b2aa51aeca602f4a6b910017887f8c642cfc5725f6647550a04d1f465b8c100  fix-closing-repro/contrast-2-r2test.out
6df67c04c8f7b7b27738055cf189ab46dd8f77f0c87a99926206830346e21ee1  fix-closing-repro/contrast-2-r2test.result
0f26d6a20411a9bbb33beed7203289b2cd5ed85b40b0954881b77bff5c5cd091  fix-closing-repro/contrast-2-r3test.name
c13eb5bdcb06d4ba24031805bfd83b7ac3da115cc46c2b2b53c4f7a0cbf9c634  fix-closing-repro/contrast-2-r3test.out
e930a5501caf8e34bc1032ffb9e576440e917e8a6adba905477227342956eaa3  fix-closing-repro/contrast-2-r3test.result
ac003757b4889fac708701568d5f8091d245ce7060785538376456f6f0c95407  fix-closing-repro/contrast-3-r2test.name
4f5028e51c0c02dd2777d3edb7f3510f08b5265f707d2b7e3ab89c7f964e431a  fix-closing-repro/contrast-3-r2test.out
73063ecfe10c48df16e55cad1f4c220e366dbd9cc20ce8c0392e8d76fce778b6  fix-closing-repro/contrast-3-r2test.result
ac003757b4889fac708701568d5f8091d245ce7060785538376456f6f0c95407  fix-closing-repro/contrast-3-r3test.name
ce85cda58d76cffc7a774acc041cada8aff38df06103c5e8b612de2d466f2a02  fix-closing-repro/contrast-3-r3test.out
4862208e0209607718229b07e7658ba0a157d3071c7e67fcb4bc140e2640ed2a  fix-closing-repro/contrast-3-r3test.result
45f111a86650f5c220d0330766ca1fd08d7fe849c1f97af2215aceefaf98ab66  fix-closing-repro/contrast-4-r2test.name
638ae797b1cbf37c77ef223f45f660268f74a3e5d517fc8c0ac75074f431d87b  fix-closing-repro/contrast-4-r2test.out
ea7fe75c067700aac1767b61daca23c19f84d4e62bc5f7d4134df267d08c14fe  fix-closing-repro/contrast-4-r2test.result
45f111a86650f5c220d0330766ca1fd08d7fe849c1f97af2215aceefaf98ab66  fix-closing-repro/contrast-4-r3test.name
ca7b85139fff542d01ca35689b658a61879614854d9b63e24738d279d56c1ce1  fix-closing-repro/contrast-4-r3test.out
a4e6c334a2f091ce0d2e95e1fc452ccdaa8771493663d5bf17e81a0874347d24  fix-closing-repro/contrast-4-r3test.result
de22b629584020a8d43438536e7cac29c1d8393a84f076f1f70079f0e12ca192  fix-closing-repro/exits.txt
f48e1c7bd20036220419cfb5ac6d0847817608e52c9b37df2f31e107008c41b2  fix-closing-repro/tree.txt
c38d6393dee599363bb4b2d7b78c6eee0dcdc5e499b6506b2470bd4c5486f2bb  mutants-t046fix-closing.py
240a9da806762169b2ee74f4575743f74a760446cc4ed7a5f8125b182dc9a96a  check.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2fe1d835.log
f3eddf316d4c1d8eeae4b323fcb2058b4deab156d3869386b935656d433041d0  check-2fe1d835/exits.txt
02eae0eec614f7dd9e5ec647c9e728a9b5668c203cb5bb4f7227070524c44795  check-2fe1d835/format.out
a0211c93a3c9ac21038ea5f3d2218f5fe79bfd4cbf059357e15bc854fd6e83b8  check-2fe1d835/format.result
013a128e89b3a72b6ca30aff478f24e0d00dc5448931b29955ce85706913a9a6  check-2fe1d835/head.txt
e48629bf6212d20f9b83e3c96e1b5ffc562b9779fafa659b53d143a0b370ebdd  check-2fe1d835/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2fe1d835/mutants.out
b24b13f08304b326491f90559534060c6f442284f2f02307ce71e0545a6e8f7e  check-2fe1d835/mutants.result
aa3f3fffc890fbcbb1d545ae3b1643de0f1d19181264830ef57f9f7f6e5a2ce4  check-2fe1d835/mypy.out
ff5bd75208144b53a48d1984387084bd4bb1d048ddb1cf02c604b896b2f70ff9  check-2fe1d835/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  check-2fe1d835/ruff.out
945eb136ee113b023728714f2b4220f3ae71784ae63d599d68271e4a70fd3e83  check-2fe1d835/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  check-2fe1d835/status-after.txt
17880007696a4c6dfb279d003eeb1a735aa8839edbc694246f2d178d4cd2426b  check-2fe1d835/tests.out
32d04e6c5171adf918aa6e46e734ff1e1b0778eb6c3c811a3a75d2a500a4e7f4  check-2fe1d835/tests.result
76c4add7cb26be311bc65c67634809933c6a8fbed15c88e9bfbb652ecac51481  fix-review-closing.sh
f69f16e5f74a3854acd7b80831a5cf2e3de7e99394b9c4e8b4cbcc0ae2f3b632  ../queue-s9/11-st-t046-fix-closing.sh.done
1e06e06d284e4553b41114bc10b6966ece9307c22d973e9d5f4580137036df24  ../queue-s9/11-st-t046-fix-closing.log
```

## 修复单元的收口复核（2026-12-21）：不通过，BLOCKED

`reports/runtime/t046-land/fix-review-closing.sh dbc22f13`：
- 只审第 3 轮的修复差异 `05781b56..dbc22f13`（`9f80001e`、`2fe1d835` 与第 3 轮记录）；
- 模型 gpt-6.3-astra，推理 xhigh，取自 codex.log；
- 原始结果在 `reports/runtime/t046-land/fix-review-closing/`，从工作树里的 `codex-review-20261221T194104Z-rclosing.p2V1ue/` 原样复制。

结论 changes_requested：0 高 2 中 1 低，3 条跟进。修复单元三轮的高、中级意见依次是 7、5、5，收口复核又有 2 条中级。按所有者 2026-12-19 的指示与审核规则第 6 条，修复单元到此停下：不合并，不再修补，不改名重开。T046 记为 BLOCKED（`.ai/state.json` 的 blockers），转做别的任务。

三条都成立。前两条用锁定依赖里真实的 BeautifulSoup，在第 2 轮修复以后（`05781b56`）与第 3 轮修复以后（`dbc22f13`）的副本上复核过：
- 探针是 `reports/runtime/t046-land/fix-closing-verify/probe.py`，输出在 `probe.out`；
- 副本由 `git archive` 取出。

| 编号 | 级别 | 问题 | 本机复核 |
|---|---|---|---|
| F01 | 中 | 第 3 轮 F03 的修复带来的回归。公式里第 0 步读的一行 `<pre class="line">` 中又有公式，内层公式的 TeX 注释 `aria-hidden`：`_code_score` 把 `in_pre=True` 传给 `_formula`，`<pre>` 里的隐藏注释照留，成了这条公式唯一计分的文字（1 个字），代码单元格不再让表格成为正文。按 ADR-057 第 4 条，`<pre>` 里的公式按代码原文计 | 代码单元格：`05781b56` 读出表格 `abcx\ty`；`dbc22f13` 只剩旁边的段落 `正文`。普通单元格两边都是表格 `abc\ty` |
| F02 | 中 | 第 3 轮 F02 的新用例 `test_a_gutter_s_nested_items_and_pres_are_each_read_once` 只断言 `cost(12) == cost(4)`。把 `_strings` 里的 `for root in roots` 改成 `roots[:1]`，两边都是 0，断言照样通过；最内层换成字母时，这个变异让含字母的 gutter 代码块被当成行号列删掉 | `dbc22f13` 原样：深 4、深 12 都只说一次 `1`，最内层是 `a` 时代码块 `a` 保留。施加变异以后：两个深度都是 0 次，最内层是 `a` 时只剩 `42`（`a` 丢了）。`05781b56` 原样是 8 次与 2048 次，即第 3 轮 F02 |
| F03 | 低 | ADR-068 代价里“普通单元格里……装饰照文字计”太宽：清洗要删的装饰（`button` 在 `extract.DROPPED` 里）在普通单元格里也不计，普通单元格里隐藏的 TeX 脚本也不变成公式 | 对照 `extract.py` 第 91 行的 `DROPPED`：成立 |

**跟进项**（Codex 原话照录在 review.json）：
- `containers()`、`_eligible()`、`_holds_code()` 对嵌套的 `<pre>` 仍会反复查找祖先，深度增加时祖先的访问次数可能成平方增长；本单元只去掉了 `_strings` 的重复读取。
- 整列隐藏时，`whole` 分支仍把 `<pre>` 里的装饰与没选读的文字计入行号列的判断。基线已有。
- 页面的标题、`meta`、`base` 的查找仍可能读到代码容器里的同名元素。基线已有，第 4 轮起每轮都记着。

**判断与建议（交所有者决定）。**
- T046 的审核：
  - 落地分支八轮的高、中级意见依次是 6、4、7、6、7、6、6、6；
  - 落地分支的收口复核 4 条；
  - 修复单元三轮依次 7、5、5，收口复核 2 条。
- 几乎都出在同一处：第 0 步改写代码容器以后，选正文的计分要让第 0 步做的 `<pre>` 照页面原来的容器那样计；每补一种情形，就带出相邻的情形。本单元的三轮在单元格、公式、行号列三处来回。
- 建议仍是落地收口复核那一节说的：换一种写法重做一次，从第 1 轮开始审。先在第 0 步改写以前的页面上，按落地抽取器的规则选出正文，再在选出的部分里做第 0 步。这样第 0 步不再影响选正文，`written`、`cells`、`pres` 这一套与本单元加的 `_drops` 的 `<pre>` 例外都可以去掉。
- 这属于“已经达到停止条件的同一问题”，按指示不自动重开，等所有者决定：重做、改 ADR-068 的范围，或者放下。
- 在那以前，`agent/T046-code-blocks-land` 与本分支都不开 PR。

**审核没有核对的。**
- Codex 的环境只有 Python 3.14.4，没有 BeautifulSoup 与 Pydantic；对照用的是只读的内存探针与替代的节点树，输出只在它的工具记录里。上面两条已在本机用真实的依赖复核。
- `reports/runtime` 在它的读取范围之外。

原始结果的 SHA-256（`reports/runtime/t046-land/fix-closing-check-hashes.txt`）：

```
ecd44c41bd99f7bce069440d0de641ed890ea8438805158acd65ac5ffb61d5d9  fix-review-closing/codex.log
2d57fe53e1d94e12f9b8f477ae1dcea364fe4496df5ceb3c0a820d86cee4e2f6  fix-review-closing/meta.txt
be0d65478d881cd6b319ea82b98f7a5d27b761a8069b3aa12b5a827c17241411  fix-review-closing/prompt.md
6e89a21ba16d34cf22e1678a5b7c76aaacf2ecc45876bac2caa2a2678ece6dc4  fix-review-closing/review.json
a4fae9ac0aab8869b24adf9bca5386a99e53f90365e6ee237562d415b943c067  fix-review-closing.out
76c4add7cb26be311bc65c67634809933c6a8fbed15c88e9bfbb652ecac51481  fix-review-closing.sh
1fa9f34fb3264316050b714f0f830e96f44eaf49284bdcbcb48bab92bc78404e  fix-closing-verify/probe.py
29e1d523dd7b9d4b8db3d4a2398d529034be16896a6c693346cf7788cd5030b0  fix-closing-verify/probe.out
```
