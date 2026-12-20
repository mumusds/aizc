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
- `test_only_code_takes_the_columns_beside_it`（3 个；第 2 个在修复以前就通过：它挡的是“自己只写着数字的容器也去掉旁边的东西”，修复以前行号 `<pre>` 轮不到自己）；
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
