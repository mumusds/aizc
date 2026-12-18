# T007 第 11 片审核记录：Markdown 原件转成块（ADR-064）

本片叠在 T007 第 10 片 `agent/T007-extract-retry` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-064 第 1–5 条；
- 它引用的 ADR-039、ADR-055 到 ADR-057、docs/10 第 6 节。

本片的改动：
- 合同（提交 `bb61631`）：ADR-064；docs/29 第四十六批；`MANIFEST.json`。
- 实现（提交 `2c41e1d`，补测试以后 `7667b8d`）：
  - `backend/pyproject.toml`、`uv.lock`：后端新增生产依赖 `markdown-it-py` 4.3.0（MIT），它只依赖 `mdurl` 0.1.2。锁文件照仓库的 `exclude-newer` 解析。
  - `backend/app/content/markdown.py`（新）：
    - 读输入并核对形状；
    - 用 `js-default` 预设把 Markdown 渲染成只有一个 `<article>` 的页面；
    - 嵌套到解析器的上限以前整篇拒绝；
    - 交给 `extract.extract`，地址为空。
  - `backend/app/content/child.py`：子进程的 `markdown` 入口。
  - `tests/unit/test_content_markdown.py`（新）：36 个用例。`tests/security/test_content_sandbox.py`：经子进程的 2 个。
- 手写约 70 行代码与 290 行测试。

审核之前的检查，都通过：
- 上面两个测试文件 81 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1230 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS。

写测试时核实了 `markdown-it-py` 4.3.0 的源码（`parser_block.py`）：块的层级到了 `maxNesting` 时，余下的行被略去，不报错。实测 100 层引用里的字全部没有了，只剩空的引用，转出的块为空列表。所以本片在记号的层级到上限减一时整篇拒绝。行内到了上限时（`parser_inline.py`），余下的字照文字读，不丢字。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–7 片与 T007 第 1–10 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s11.py`（SHA-256 `baa34775e1e5d3f76ca1f3302ad7c41531a37e66cd84bfac6dc4ceead17aa221`）有 15 个变异体，每个去掉或削弱一条规则：
- 解析器：换成 `commonmark` 预设、打开原始 HTML、打开排版替换；
- 界：不查嵌套、到上限本身才拒绝；
- 页面：标题不转义、页面有地址；
- 输入：收多余的字段、不是对象也读、标题或 Markdown 不是字符串也收、收落单的代理码点、收别的编码、嵌套深的 JSON 让子进程崩溃；
- 子进程没有 `markdown` 入口。

有两个变异体是等价的，没有放进脚本：
- “渲染与解析不共用 `env`”：引用式链接在解析时已经解出，渲染不读 `env`。
- “正文不放进 `<article>`”：页面只有这一段正文，清洗取到的是同一段。（第 1 轮 R1-F05 更正：不等价。`extract.py` 记的来源位置（`origin.locator`）会因此改变，当时的用例看不到；第 1 轮补了用例，它已被杀死。）

在分离的检出里，每个变异体各跑一次上面两个测试文件（`-x -W error`）。

“排版替换”这条，`2c41e1d` 时没有用例会失败。跑变异体以前，在 `7667b8d` 补了文字照写的用例（引号、`--`、`(c)`、`...` 与裸地址）。

- `7667b8d`：日志 `t007s11-mutants-7667b8d.log`（SHA-256 `701c58208f10343faadbe547dcde90fa43f314207a0a47c71f87b23598714d98`）。未变异 81 个通过；15 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`7667b8d` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 02:24–02:58 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1230） |
| G3 | PASS（385） |
| G4 | PASS（190） |
| G6 | PASS（2119） |

结果在 `reports/runtime/20261209T102442-gates/gates.json`（SHA-256 `8c2b4312309bd3bc81349e0cce6bbefda691d12e1a1960cb3443b0db6a1a4d4e`），副本在 `reports/runtime/t007s11-gates-7667b8d/`（不入库）。

## 合入第 10 片审核以后的终版（审核之前）

第 10 片的收口复核通过（`reports/evidence/T007/review-10.md` 文末），它的终版 `7945d9fd` 由 `5548f764` 合入本片（合并说明 `reports/runtime/t007s11-merge/merge-msg.txt`，SHA-256 `8bd582e609e972d19b630746ca003ba9b5e3ac9876f710dcab83d9185b94370d`）。此前 `a0deaa97` 合入过第 10 片审核以前的一版。

第 10 片带来它下面各片审核以后的改动，其中子进程的入口改成了加载函数（第 2、3 片的审核，ADR-055 第 4 条）：
- 入口在子进程封住以前导入它运行的模块、查好要用的编解码器，封住以后不打开文件；
- 整份回答对照子进程能写的与工作进程读的核对，过界整篇拒绝；
- `child.ERRORS` 列出每个入口能回答的错误码，`sandbox.run` 只认这些。

冲突三处：
- `backend/app/content/child.py`：本片的 `markdown` 入口照加载函数改写。它导入 `markdown.py` 与 `canonical`，查好 `punycode` 编解码器（见下），回答按 `OUTPUT_MAX` 与 `SKELETON_MAX` 整篇拒绝（ADR-056 第 12 条）；`ERRORS["markdown"]` 是 `MARKDOWN_INPUT` 与 `AST_LIMIT_EXCEEDED`。
- `tests/security/test_content_sandbox.py`：模块的说明取第 10 片的，再写明两个入口。
- `MANIFEST.json`：重新生成。

合并时发现、先写用例再修：markdown-it-py 把链接里不是 ASCII 的主机名写成 punycode（地址），把自动链接里 punycode 的主机名写回 Unicode（文字）。两样都经 `codecs`，失败由 `suppress(Exception)` 吞掉。`codecs` 的 punycode 模块在第一次查找时才导入，封住的子进程导入不了，于是链接悄悄丢掉、自动链接的文字留成 punycode，不报错。
- 修复以前，新用例 `test_markdown_with_a_host_not_in_ascii_is_made_blocks_in_the_child` 失败：只剩自动链接一个标记，文字是 `https://xn--fsqu00a.xn--0zwm56d/`（`reports/runtime/t007s11-merge/punycode-before.out`，SHA-256 `158c32704b011d320f6d5996a1ede760d2050634488a600e219f54d2c6bc06b2`）。
- 加载函数查好编解码器以后通过（`punycode-after.out`，SHA-256 `102bcd7e8ebaa43f25f18f4b27e1a99f9507d5b7c4f642cae8eadc6ee54e7fad`）。

另外新增或改写的用例：
- markdown 入口的回答对照 `OUTPUT_MAX`（恰好到界通过、多 1 拒绝）与 `SKELETON_MAX`（字符串以外的部分，同样两边）各一个；
- `test_the_page_entry_answers_its_two_codes` 改为 `test_each_entry_answers_its_own_codes`，加上 markdown 入口。

ADR-064 第 2 条与验收随之写明（只在本分支上的 ADR，可以改）。

合并提交以前，在工作树里未提交的合并上（`premerge.sh`，SHA-256 `2f37c2404a067f9e27c29c46ec51c99fbdac616a3909df7a6b25356977455575`；输出 `premerge.out`，SHA-256 `aa25a429d33ad920e015700132770384a5bebfc44b0be28e2cacec707adbe1f4`）：
- 合并的 5 个变异都被杀（`reports/runtime/t007-mutants/mutants-t007s11-merge.py`，SHA-256 `d4c37a321e3fefb89799ad18a20446baf05f0c654a720f67878d84fee6889a56`；日志 `quick-s11-merge.log`，SHA-256 `48396e19d90dc89f436d640d667fabffc50d5f8f62b0c6e20e118a51e81674f1`）：不查 punycode、不对照 `OUTPUT_MAX`、不查字符串以外的部分、markdown 入口没有错误码、`MARKDOWN_INPUT` 不在它的错误码里。
- 本片的 15 个变异也都被杀（`quick-s11.log`，SHA-256 `1a88d60d7a9860c73e61b122ea7b95e1dd7859e1152cd49d4311023b53d3cd6e`）。
- `tests/unit` 与 `tests/contract` 2036 个、沙箱用例 168 个、`test_refresh_api.py` 64 个通过（`-W error`）。
- mypy、ruff、格式、manifest 通过，`gen_docs.py --check` 一致，docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`），`check_contract_adr.py --base origin/main` 通过。

### 审核之前的检查（被重启打断）

`5548f764` 上的批次（脚本 `reports/runtime/t007s11-merge/run-s11-premut.sh`，SHA-256 `acf79b6d37eac62730f484c2a0d86de7fb38137370db3d8cdfc27e01e5dd4c87`）先核对集群上没有留下的 pytest 与客户端会话，两样都是 0。本片只加子进程的 markdown 入口与它的用例，没有网页与端到端，不跑门禁 G1、G4（G2 是整套检查里的 `tests/unit` 与 `tests/contract`）。
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 2036 个通过，沙箱用例 168 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`merge-check.out`，SHA-256 `bf514263f7b5f8d2288b0dba0ab40613836de55378be89771102f1251fd92ed0`）。
- `tests/security` 2556 个通过（`merge-security.out`，SHA-256 `5ebd7c5bb1d33075fd3d6abe6b0912c9b532b5ac5392fbc7dff3638f1f0ae195`），`-W error`。
- `tests/integration` 跑到 17% 时虚拟机重启（2026-12-14 上午），批次中断（`merge-integration.out` 只有前一段，SHA-256 `ec9321bc3809f2ee4d9493c0c2e2054daa51a763a412998fb9b49f1c04cefde6`）；分离检出上的变异也没有跑。批次自己的输出在会话的临时目录里，随重启丢失，上面三份写在 `reports/runtime` 的留下了。合并的 5 个与本片的 15 个变异在提交以前已在同样内容的工作树里跑过（上一段）；`tests/integration` 与全部变异在第 1 轮修复以后的提交上重跑（它包含 `5548f764`），见下一节。

第 1 轮审核的启动脚本 `reports/runtime/t007s11-merge/t007s11-r1.sh`，SHA-256 `d153b1b24444ad05c477d0ff80f95ce69f646f7c9c9f10fa59e8b8ab3c936d83`（重启以后照会话记录重写，与审核目录里的 `prompt.md` 一致）。审核与这个批次同时进行（审核在只含入库文件的临时工作树里读，不跑测试）。

## 审核第 1 轮：2 高 3 中；全部成立，全部修复（2026-12-14 审核，2026-12-18 补记）

审核范围 `7945d9fd..5548f764`（第 10 片终版以后本片的全部改动，含合并提交），模型 gpt-6.3-astra，推理强度 xhigh。审核结果的副本 `reports/runtime/t007-review/t007s11-r1.json`（SHA-256 `6307af25dbc02df7ac24daa8fc4bc850a559f11a8b1715415c39b9711cee2b48`）。审核在只读环境里用 markdown-it-py 3.0.0 做探针；锁定的是 4.3.0，我在 4.3.0 上逐条复现。修复提交 `0696e631` 以后，所有者 2026-12-14 的“先交付”指示让本片暂停，本节与上一节在 2026-12-18 恢复时补记。

**R1-F01｜脚注的定义被当作链接引用的定义吞掉（高）。**

- **核实：成立。** `正文[^1]。\n\n[^1]: 只支持本地。` 照 CommonMark 读，`[^1]: …` 是链接引用的定义：“只支持本地。”成为相对地址，清洗时作为地址丢掉，正文只剩引用标号。ADR-064 要求脚注照文字保留。
- **修复（`0696e631`）：** 块规则 `footnote_text` 排在 `reference` 之前：一行以 `[^` 开头，并且 `reference` 规则（只试读，不改状态）会把它读成定义时，照段落读；别的链接引用照旧解析。ADR-064 第 1 条与验收写明，并写明脚注定义与紧接它的行同属一段（链接引用的定义不能打断段落）。
- **新用例：** `test_a_footnote_s_definition_is_its_text_a_link_reference_still_a_link`（中文不带空格、带空格、在列表项里、与链接引用相邻），以 `[^` 开头但不是定义的行照旧（setext 标题）。

**R1-F02｜HTML 注释与标签属性里的 Markdown 成为真的图片（高）。**

- **核实：成立。** 原始 HTML 关闭时，解析器不认出 HTML，`<!-- ![示意图](https://e.org/p.png) -->` 的首尾被转义，中间的图片语法照常解析，成为图片块；写在 `span` 的 `title` 属性里也一样。ADR-064 第 1 条要求写在 Markdown 里的标签、注释照文字显示。
- **修复（`0696e631`）：** 解析器打开原始 HTML，好让它认出每个 HTML 块、行内标签与注释是一整段，渲染时照文字转义（行内的在原处，HTML 块成为一段文字）：里面的 Markdown 不再解析，标签里的实体照写。HTML 块照 CommonMark 划界（注释、`<script>` 到结束标记，可跨空行；`<div>` 这类到空行）。ADR-064 第 1 条改写，验收加上这些。
- **新用例：** `test_html_written_in_markdown_is_its_text`（注释里的图片、属性里的图片、标签里的实体）、`test_an_html_block_is_text_to_where_commonmark_ends_it`。

**R1-F03｜同一字段写两次，能藏住不合法的值（中）。**

- **核实：成立。** `json.loads` 默认取同名字段的后一个值，前一个不检查：`{"title":"T","markdown":NaN,"markdown":"x"}` 读成 `('T', 'x')`，前一个是落单代理码点时也一样。ADR-064 第 2 条要求不是这个形状的输入回 `MARKDOWN_INPUT`。
- **修复（`0696e631`）：** `object_pairs_hook` 拒绝写了两次的字段。`NaN`、`Infinity` 只能出现在值里，值必须是字符串，已经被拒绝，不另设规则。
- **新用例：** 不合形状的输入从十四种增加到十八种：字段写两次分别藏住 `NaN`、落单的代理码点、同样的值，以及 JSON 字符串里不是 UTF-8 的字节。

**R1-F04｜UTF-8 的用例查不出错误的解码器（中）。**

- **核实：成立。** 用例的输入都用 `json.dumps` 默认的 `ensure_ascii=True`，中文在编码以前已经转义成 ASCII；非法字节的反例 `b'\xff{}'` 按 Latin-1 解码也因 JSON 语法错误被拒绝。复现（`reports/runtime/t007s11-r1/before-gaps.log`，在 `5548f764` 上）：“按 Latin-1 解码”“按 ASCII 解码”两个变异体都存活（204 个用例全部通过）。
- **修复（`0696e631`，只改用例）：** 输入照 UTF-8 写（不转义），含基本平面以外的字，核对其后标记的位置；非法字节放进语法完整的 JSON 字符串里。

**R1-F05｜逐块断言把树摊平，嵌套被拆成并列也能通过；“去掉 `<article>`”判为等价不对（中）。**

- **核实：成立。** `every` 只留先序遍历的结果，丢了层级。复现（同上）：把内层引用移到外层引用之后、把列表项里的列表移到它的列表之后、去掉 `<article>`，三个变异体都存活。`extract.py` 的来源位置（`origin.locator`）会因去掉 `<article>` 而改变，所以审核以前一节说它等价是错的（那一节已原地更正）。
- **修复（`0696e631`，只改用例）：** 嵌套的引用与列表直接断言子块的树；每块的来源位置在页面唯一的 `<article>` 里。

**审核给的后续建议（不阻塞）：** 新增的生产依赖 `markdown-it-py` 要所有者批准，按已有的待决事项处理；写正文版本、`author_kind` 的 `ai` 等属于后面的片。

**修复以前（`reports/runtime/t007s11-r1/before.sh`，输出 `before.out`）：**

- 在 `5548f764` 的分离检出里，把 R1-F04、R1-F05 的缺口写成变异体，5 个都存活（`before-gaps.log`）。
- 在工作树里先写本轮的用例（`tests.py`），代码不变：R1-F01 至 R1-F03 的 10 个用例失败（`before.out`）。

**提交以前（`precommit.sh`，输出 `precommit.out`，在工作树里未提交的修复上）：**

- 本轮的 18 个变异体全部被杀（`quick-s11-r1.log`）：
  - R1-F01：不排脚注规则、所有链接引用都照文字、以 `[^` 开头的行一律照段落；
  - R1-F02：不认出原始 HTML、行内 HTML 照 HTML 渲染、HTML 块照 HTML 渲染、不转义、HTML 块不成段；
  - R1-F03：字段写两次取后一个；
  - R1-F04、R1-F05 的 5 个缺口；
  - 本片原有 4 个变异体的改写（它们改的行本轮改了）。
- 合并的 5 个变异体全部被杀；本片原有的 15 个里 11 个被杀，另 4 个不适用，由上面的改写代替。
- `tests/unit` 与 `tests/contract` 2051 个、沙箱用例 168 个通过（`-W error`）；mypy、格式、manifest、`gen_docs.py --check`、`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`）。
- ruff 报 2 处行过长，提交以前已折行，内容不变。
- 这些变异体是旧的跑法：`-x`，只看退出码。所有者 2026-12-18 规定只有断言失败、而且选中的用例都跑完才算杀死，所以在提交上按新规则重跑，见下一节。

各文件的 SHA-256（`reports/runtime/` 下）：

```
d9c010b6ce4284f7c8c45f8411d0e1fb929edc8628c96447b375e6d15ae9869d  t007s11-r1/fix.py
c5be4678c5bd83aae7449c288cdccb8000bed42834ddc3b428aa1d2c0281fdd5  t007s11-r1/tests.py
b57c002dc358f7a37dfa6d4b0d62d92c125961506c3a233758ab0c009d906da3  t007s11-r1/adr.py
121f574c06bb368193e4ab4726780b2986e0424caed5928de87ebd9f03445f03  t007s11-r1/before.sh
8580e1c87a1675b6ef44b93db2571967cc8cd7ed42afcf00a83faa74b1981029  t007s11-r1/before.out
28ad07d2be22a7f1acd7150b6d224d8d6e6d3b046ebf3432a561ecf049ed3fdf  t007s11-r1/before-gaps.log
4df3ceb1b3555c2c6c9222e236d707c02c03c5c0453857d86578fdd950ed701f  t007s11-r1/precommit.sh
b84107d3bb7d491573b8f5807d67a4101abf5d37bcf544ec540c40589155bb8c  t007s11-r1/precommit.out
0d24530048cb0114eef48a8e96bd44452f386435f7daa22e7d006b1772fe6420  t007s11-r1/quick-s11-r1.log
77ca5db343a3157fb0c4c7224af3b54e6ac6fc9fcfb8840fe6dc5c03b6a4f230  t007s11-r1/quick-s11-merge.log
e60733254ff60243708a8ca6a7003b83b0fbccdf14eb5181b80850e50b3844f3  t007s11-r1/quick-s11.log
3967f34cf3076cfd648bc6ec7b14418a993036153600db7755920291a445b727  t007-mutants/mutants-t007s11-r1.py
6307af25dbc02df7ac24daa8fc4bc850a559f11a8b1715415c39b9711cee2b48  t007-review/t007s11-r1.json
```

### 第 1 轮修复以后的整批检查（`0696e631`，2026-12-18）

批次 `reports/runtime/t007s11-r2/run-postfix.sh` 在 `0696e631` 的分离检出里一项一项地跑。每项都在有内存上限的作用域里（`capped.sh`：不用交换区、超时即停），开始以前集群上没有留下的 pytest。这个批次补上两样：被重启打断的 `tests/integration`，以及按所有者规则判定的全部变异体。输出在 `postfix-0696e631/`。

| 检查 | 结果 | 内存峰值 |
|---|---|---|
| `tests/unit` 与 `tests/contract`（`-W error`） | 2051 个通过 | 249 MiB |
| `tests/security`（`-W error`） | 2556 个通过 | 521 MiB |
| `tests/integration`（`-W error`） | 424 个通过 | 236 MiB |
| `mypy`（不带路径，同 G1） | 145 个文件，没有问题 | 540 MiB |
| `ruff check`、`ruff format --check` | 通过；147 个文件已格式化 | |
| `verify.py --profile manifest` | PASS，288 个文件 | |
| `verify.py --profile docs` | 550 个通过，只有已知的 1 个失败（`test_checkpoints_and_agent_state`） | |
| `gen_docs.py --check` | 文档与合同一致 | |
| `check_contract_adr.py --base origin/main` | 通过 | |

变异体共 38 个，来自 `mutants-t007s11.py`（本片 15 个）、`-merge.py`（合并 5 个）与 `-r1.py`（第 1 轮 18 个）。按所有者 2026-12-18 的规则判定：选中的用例全部跑完、至少一个以断言失败，才算杀死（`mutants-judged.py`）。
- 21 个被杀死；4 个不适用：本片原有的 4 行在第 1 轮改了，由第 1 轮的改写版代替。
- 没有存活的。
- 13 个无效：用例确实失败了，但不是以断言失败。
  - 7 个是 `pytest.raises` 报 `DID NOT RAISE`。这是 pytest 的 `Failed`，不是 `AssertionError`。
  - 6 个是被测代码抛出的别的异常直接穿过用例：`AttributeError`、`UnicodeEncodeError`、`RecursionError`，以及期望成功的用例里出现的 `Invalid`。

**只改用例（`2accee53`）。** 改成把转换的回答当作一个值来比较：
- `test_content_markdown.py` 的 `answer(data)` 给出三样之一：结果、`refused: <代码>`，或者别的异常的类型与消息。`refused()` 比较它；UTF-8 的用例先断言得到的是结果。
- `test_content_sandbox.py` 的两个 markdown 入口界限用例比较 `refusal(call)`。

异常没有被吞掉：它成为被比较的值，哪里不对，那条断言就失败，消息里带着异常的类型与消息。产品代码不改。

提交以前，在工作树里跑了这两个文件：219 个通过（`-W error`）；`mypy` 不带路径通过；`ruff check` 与 `ruff format --check` 通过（`precommit-judged/`）。

**在 `2accee53` 上重跑全部 38 个变异体（`judged-2accee53/mutants.log`）：** 未变异的一轮 219 个通过；适用的 34 个全部被杀死，个个以断言失败，选中的用例全部跑完；4 个不适用（同上）；跑完以后检出仍干净。原来无效的 13 个现在都是断言失败，例如：
- “不是对象也读”：`assert "AttributeError: …" == 'refused: MARKDOWN_INPUT'`；
- “按 ASCII 解码”：UTF-8 的用例 `AssertionError: refused: MARKDOWN_INPUT`。

各文件的 SHA-256（`reports/runtime/t007s11-r2/` 下）：

```
695f5c62a95681c8a8a41bb8ab7fb30fd2d5b27d4e9df682eae3faf7f6a5e25c  run-postfix.sh
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  capped.sh
b4c22b1ceefe31fc917c7969f936276b0e35d99c993b5a0e2da26b4760c2a629  mutants-judged.py
d92dec173cfea54936d506b6f0362e3076365c712d029dcccb61c225b409850c  postfix-0696e631/head.txt
3335ed053e6997377f0ba0a09260b2505136eea76afddfd9115ff49f6d89dd52  postfix-0696e631/exits.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  postfix-0696e631/status-after.txt
63a3233d0907beb138728680310caec4980d0e9ed718fba03d13636830e3a9d6  postfix-0696e631/unit-contract.out
7f0af955596d1884b86eaa799dee5b3bc38ce3492d7f395d2a081c2409566663  postfix-0696e631/security.out
7f69a943cefd42071b4e36378064366aef8afce840485a70a30542c798bfb717  postfix-0696e631/integration.out
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  postfix-0696e631/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  postfix-0696e631/ruff.out
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  postfix-0696e631/format.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  postfix-0696e631/verify-manifest.out
6cb0473698155dbe438071257e0d2be057426ec8eb3074c3345b16604b44e499  postfix-0696e631/verify-docs.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  postfix-0696e631/gen-docs.out
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  postfix-0696e631/contract-adr.out
d6ff96e9518dd1adca2f7cd8dfd41fa321a4c16b6d6faa1218c79e46dff5b45f  postfix-0696e631/mutants.log
de756a3343dfabbb09fbb012a6495d2d938fb2190868c9ff0e3eb8f931dc3ff4  precommit-judged/tests.diff
8938fdafc660cc89e2769b663a56d7192cdc544fb6ac1d705b17dd42fc1d7e5f  precommit-judged/exits.txt
377a3fc9b4c9d552d2fcdaa6d047bd82b9197c42719a0d72b08d251a0c8f8a9e  precommit-judged/two-files.out
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  precommit-judged/mypy.out
fad54215b7220f6e9736258a6587b3ca9cb09da2cbce5cbab57a3f9de61a2608  judged-2accee53/mutants.log
```
