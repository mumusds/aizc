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

（第 2 轮更正：这 13 个里有 4 个——“不是对象也读”“标题任何类型”“Markdown 任何类型”“深 JSON 崩溃”——只是因为 `answer()` 把被测代码的崩溃转成了一个值才失败，第一个例子就是这样。被测代码崩溃，不能证明用例的断言抓住了它，所以这 4 个不算杀死的证据。第 2 轮把两个辅助函数收窄为只接住 `Invalid`，并让子进程的用例覆盖九种输入：这 4 个改由子进程的回答（`PARSER_CRASHED`，不是 `MARKDOWN_INPUT`）以断言杀死。见下一节。）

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

## 审核第 2 轮：2 高 4 中；4 条成立并修复，2 条不成立（2026-12-18）

审核范围 `7945d9fd..af5d6d2f`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r2/r2-review.json`，启动脚本 `t007s11-r2.sh`）。审核环境里只有 markdown-it-py 3.0.0，它的探针都在 3.0.0 上；锁定的是 4.3.0。我在 4.3.0 上逐条复现（`fix-r2/probe-r2.py`，输出 `probe-r2-af5d6d2f.out`）。高、中级意见两轮依次是 5、6 条。

**R2-F01｜`$…$` 里的公式被当作 Markdown 改写（高）。**

- **核实：成立。** 在 4.3.0 上，`公式 $a*b*c$ 和 $\{1,2\}$` 成为 `公式 $abc$ 和 ${1,2}$`：星号成了强调，反斜杠成了转义。`$$` 的公式段里，`\\` 也少一个反斜杠，以 `-` 开头的行还会成为列表。ADR-064 的代价写的是公式照文字保留。
- **修复（`c816fbf2` 改 ADR-064 第 1 条，`b77647e8` 改代码）：**
  - 行内规则照 pandoc 的规则读 `$…$`：开头的 `$` 后面不是空白；结尾的 `$` 前面不是空白、也不是反斜杠，后面不是数字。`$$…$$` 到下一个 `$$` 为止。两种都照写下的文字保留，不再当 Markdown 读。
  - 块规则：以 `$$` 开头的一行，到之后第一行有 `$$` 的为止、中间没有空行，是一段。它像代码围栏一样结束前面的段落。
- **新用例：** `test_math_between_dollars_is_kept_as_written`，共 12 种：
  - 照文字保留的：行内、`$$` 之间、`$$` 的段落、引用里的、链接文字里的、公式里转义的 `$`；
  - 不是公式的：美元符号后面是数字、结尾的 `$` 后面是数字、开头的 `$` 后面是空白、结尾的 `$` 前面是空白、转义的开头、跨空行。

  三个“不是公式”的用例（结尾的 `$` 后面是数字、开头后面是空白、结尾前面是空白）在 `0c2e9788` 才补上。原因是本轮自己的这三个变异体在 `b77647e8` 上存活：那时的用例先碰到了别的条件，见下文。

**R2-F02｜跨块的 `<!--` 让图片成为图片（高）。**

- **核实：不成立。** 在 4.3.0 上，`段落 <!--\n> ![图](https://e.org/i)\n--> 后` 确实得到段落、引用和真的图片。但这正是 CommonMark 的读法：块的结构先于行内（规范第 3.2 节）。`<!--` 在它的段落里没有结束，所以它不是注释，只是文字；下一行的 `>` 开始引用，引用里的图片是 Markdown 的图片。任何 CommonMark 渲染器都给出同样的图片。
- ADR-064 第 1 条说解析器认出原始 HTML、照 CommonMark 划界。第 1 轮 R1-F02 修的是解析器认出的注释。
- **处理（`c816fbf2`）：** ADR-064 第 1 条写明，行内的标签与注释只在一段之内认出，在本段里没有结束的 `<!--` 是文字。代码不改。

**R2-F03｜图片替代文字里的代码与 HTML 被删掉（中）。**

- **核实：在锁定的 4.3.0 上不成立。**
  - `![`id` 不可为空](ref.png)` 的替代文字是 `id 不可为空`；
  - `![<!-- 唯一信息 -->](ref.png)` 的是 `<!-- 唯一信息 -->`；
  - 标签照文字保留。

  审核的探针跑在 3.0.0 上。
- **处理（`b77647e8`）：** 新用例 `test_an_image_s_alternative_text_keeps_code_and_html_as_text` 把这三种钉住。以后换了解析器的版本，行为一变就会有用例失败。

**R2-F04｜表格一行比表头多出的格子在清洗以前就没了（中，规格争议）。**

- **核实：成立。** 4.3.0 照 GFM 丢掉多出的格子：`温度|20|单位是华氏度` 只剩两格，“单位是华氏度”没了。ADR-064 第 3 条要求 Markdown 里的每段文字都成为块。
- **修复（`c816fbf2` 改 ADR-064 第 1 条第 4 点，`b77647e8` 改代码）：** 表格规则外面包一层。表格规则做完以后，按它切格子的同样办法再切一次表体的每一行，把多出的格子接在这一行后面，各是一格。表格照旧可以结束它前面的段落：替换规则时带上原来的 `alt`。
- **新用例：** `test_a_table_row_keeps_the_cells_past_its_header_s`，含多出两格、格子里有强调、表格紧接在段落之后三种情况。

**R2-F05｜行内嵌套的用例丢了大量原文也能通过（中）。**

- **核实：成立（只是用例的问题）。** `fix-r2/f05-check.py` 给出一个丢了字的结果：100 个 `[`、`x`、100 个 `]`，没有链接标记。第 1 轮的两条断言在它上面都成立，新的断言不成立（`before/f05-check.out`）。
- **修复（`b77647e8`）：** 整段逐字比较，链接作为标记，也逐字比较。

**R2-F06｜错误码的用例没有经过 `sandbox.run` 本身（中）。**

- **核实：成立（只是用例的问题）。** 把 `sandbox.run` 里的 `parser.ERRORS[entry]` 改成两个入口错误码的并集，在 `af5d6d2f` 的用例上存活：219 个全部通过（`before/f06-old-tests.log`）。
- **修复（`b77647e8`）：** 新用例 `test_run_takes_from_each_entry_only_its_own_codes`。它替换 `spawn`，给出子进程的回答，让每个入口遇到每一个错误码：自己的照收，别的入口的回 `PARSER_OUTPUT`。

**自己发现的同类问题（第 12 片第 1 轮 R1-F01 指出了同样的问题）。**

- `2accee53` 的两个辅助函数接住任何异常，把它转成被比较的值。这样被测代码崩溃也会成为断言失败，变异体就会因为崩溃而被算作杀死，与所有者的规则相反。
- 修复（`b77647e8`）：
  - 两个函数只接住 `Invalid`，别的异常照样抛出；
  - 子进程的用例从一种输入扩到九种不合形状的输入，每种都要回 `MARKDOWN_INPUT`，而不是 `PARSER_CRASHED`。
- 这样，让读入崩溃的变异体，由子进程的回答以断言杀死。被观察的是产品经子进程给出的错误码，不是被转换的异常。

**修复以前（`fix-r2/before.sh`，在 `af5d6d2f` 的代码上，输出 `before/`）：**
- 本轮的两份用例文件（`test_content_*.r2.py`）在旧代码上：6 个失败（公式 5 个、表格 1 个），236 个通过；
- R2-F06 的变异体在旧用例上存活；
- R2-F05 的检查如上。

**提交以前（`fix-r2/precommit/`，在工作树里未提交的修复上）：**
- 两份用例文件 242 个通过，`tests/unit` 与 `tests/contract` 2065 个通过（`-W error`）；
- `mypy`（不带路径）、`ruff check`、`ruff format --check` 通过；
- manifest 通过，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败。

**提交以后的变异体（所有者的规则）：**
- 在 `b77647e8` 上跑全部 50 个（本片 15、合并 5、第 1 轮 18、本轮 12：`t007-mutants/mutants-t007s11-r2.py`；判定脚本 `mutants-judged-r2.py`，日志 `fix-r2/judged-b77647e8/mutants.log`）：
  - 43 个杀死、4 个不适用（同上一节）；
  - 3 个存活，都是本轮写的公式边界：结尾的 `$` 后面是数字、开头的 `$` 后面是空白、结尾的 `$` 前面是空白。
- 那 4 个原来靠崩溃转成的值失败的变异体，现在都由子进程的用例以断言杀死（`'PARSER_CRASHED' == 'MARKDOWN_INPUT'` 不成立）；“落单的代理码点”由单元用例以断言杀死。
- `0c2e9788` 只补上三个边界的用例。在它上面重跑本轮的 12 个（`mutants-judged-r2only.py`，日志 `fix-r2/judged-r2only-0c2e9788/mutants.log`）：12 个全部以断言杀死，每次 244 个用例都跑完。
- 其余 38 个只重跑在 `b77647e8` 上，没有在 `0c2e9788` 上重跑。`0c2e9788` 删改了原来的用例：把 `$ a*b*c $ 不是`（开头后面、结尾前面都是空白）换成各只碰一个条件的两个用例，再加一个结尾的 `$` 后面是数字的用例，改了对应的用例名；别的用例没有动。（更正：这里原来写的是“`0c2e9788` 只加用例，没有删改原来的用例”，不对，第 3 轮 R3-F04 指出。第 3 轮在新的修复上重跑了全部变异体，见下一节。）

修复后与修复前探针输出的对比（`probe-r2-b77647e8.out`、`probe-r2b-b77647e8.out`）：
- 公式与多出的格子都照写下的保留；
- 跨块的注释照 CommonMark 不变；
- 替代文字不变。

本轮手写的代码加 106 行、删 3 行，用例加 101 行、删 15 行（`git diff --numstat af5d6d2f..0c2e9788`）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
3a3d4cf9c18914e2ffb3706d84faecba21c292d49e5b3200efbc0fbafbb2354b  t007s11-r2/t007s11-r2.sh
66512a39439d3f2ba1a0e320a902bf6ca045890b880053e71bd42ed3f4c84faa  t007s11-r2/review-r2.out
c6f81daae6bac8eb3cd6b10bc9825dfd17dd66bd904a2fe81c3a2460237561e2  t007s11-r2/r2-review.json
2566666a2c8fab841ac9c9628aeab8116c5844b01544f2a08431522407dd4a98  t007s11-r2/r2-codex.log
2b0f534b9b4e8b1b29869f84d57cc2357fdc3213034d216ab03311f178a9837b  t007s11-r2/r2-prompt.md
6271eafda305be84a8b61ee3585f2fac34d795597d3b10a3bdbc1ec4935c990b  t007s11-r2/r2-meta.txt
f47e1ddfb38029f7b3122ff26c0b0c9b9912ab9b1a5e8a63a4b4ad6da8a7f53f  t007s11-r2/fix-r2/probe-r2.py
355f71b8dd17eeecbcfcee7a4a24b655438911d8803ac13db2135dcbfadc06c2  t007s11-r2/fix-r2/probe-r2b.py
d1b18784eaaaf3929cd0ecb243d2206aad66766e441d40f2c183cb16721ce2ae  t007s11-r2/fix-r2/probe-r2-af5d6d2f.out
4238fb43cc71d4dac7f9fcd9a534735d75b9f3ee06dfc96a24f54a52d0472174  t007s11-r2/fix-r2/probe-r2-b77647e8.out
d63d6b9099a8511a2b32c68ca343725da289cde02c4bb3e944856cbaf498d6a1  t007s11-r2/fix-r2/probe-r2b-b77647e8.out
3631f91064cd8338536665913eea507a39f9d9c113db7f67d3e82483acdd34e6  t007s11-r2/fix-r2/f05-check.py
a1bab358310f2b0282ad44c47aa9214b6967ddaf4d78a06114717410107c21c9  t007s11-r2/fix-r2/before.sh
801d80e792cea34eb4eb42b23ebfcf8938a2110aa30c834f0d5118088330d83e  t007s11-r2/fix-r2/test_content_markdown.r2.py
0f8a955218cef0606808c7e016a42dc8bf9ced41ad2f8d1e8be51143f65aa2ec  t007s11-r2/fix-r2/test_content_sandbox.r2.py
69241040ab8808af1ab0f12c8e9166c7c7688656e2d0f0da1ca0071f32d0ff72  t007s11-r2/fix-r2/before/exits.txt
1e775c97e4dae67ab410c1932e452acfcbd118ac2bff2264b12ab8a2c18a59c3  t007s11-r2/fix-r2/before/new-tests-old-code.out
1d0cd66b9261ccaeb340ff111f58ccb3b2c98e17d5de9bfe79dc44a80c8c5a3b  t007s11-r2/fix-r2/before/f06-old-tests.log
b85e2ea36e4646d771175b1f0740c1155e4a27cafe6052c5436a3563407f0aa5  t007s11-r2/fix-r2/before/f05-check.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r2/fix-r2/before/status-after.txt
9da86dd6765e4ce02c9372fb51a2457396991481fc49d1edfee05c1f47096ad6  t007s11-r2/fix-r2/precommit/fix.diff
3847bd0c8ccb49eebafbce6762361707442f29d45c78d34ebb4a7f964e572740  t007s11-r2/fix-r2/precommit/exits.txt
4228a23d660d3020e8b8cd186c7156c1b0d97940294e54a81e5eaa24298cb8c0  t007s11-r2/fix-r2/precommit/two-files.out
30959c7c7e70bf09698b9c09f99de878ad246358fa394adf8e9439d91e197d91  t007s11-r2/fix-r2/precommit/unit-contract.out
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r2/fix-r2/precommit/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r2/fix-r2/precommit/ruff.out
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r2/fix-r2/precommit/format.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r2/fix-r2/precommit/verify-manifest.out
8bf458dd128fe143d4cf4c27dfe62f885786587f3716b12bcc2a4d825735f868  t007s11-r2/fix-r2/precommit/verify-docs.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r2/fix-r2/precommit/gen-docs.out
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r2/fix-r2/precommit/contract-adr.out
009625493cb4cf4a2bd8e54e5599f98f45836eadd2adcaf7fcf262f5cbcacd5d  t007-mutants/mutants-t007s11-r2.py
3511eb93d252ea22b62649d6c75e4e808772638c6e9bd44367c5e1055b73fe7b  t007s11-r2/mutants-judged-r2.py
652e2c4bca1de91edfc384850346c64025c6fdf605d226fd748c10426c96f386  t007s11-r2/mutants-judged-r2only.py
2c346ea9cdf8dbe952155dd7a0fe40392e8575b9dd8762064d9d87521c00b149  t007s11-r2/fix-r2/judged-b77647e8/mutants.log
3c43ac10cd28ab19bc571dd7e99c788a4fa2e560476b619789c599f0428342ec  t007s11-r2/fix-r2/judged-r2only-0c2e9788/mutants.log
```

## 审核第 3 轮：2 高 1 中 1 低；全部成立并修复（2026-12-18）

审核范围 `7945d9fd..f745cbaa`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r3/r3-review.json`，启动脚本 `t007s11-r2/t007s11-r3.sh`）。审核环境里没有锁定的 Python 3.12 与 markdown-it-py 4.3.0，它的探针跑在 Python 3.14.4 上。我在锁定的环境里逐条复现（`t007s11-r3/probe-r3.py`，旧代码的输出 `probe-r3-0c2e9788.out`）。高、中级意见三轮依次是 5、6、3 条，在减少，所以继续第 4 轮。

**R3-F01｜价格符号越过正文与后面的公式配对，链接丢了（高）。**

- **核实：成立。** 旧规则在开头的 `$` 之后逐个找结尾的 `$`，不合法的结尾就跳过、接着往后找。
  - `价格 $5 与 $10，见 [说明](https://e.org/)，再看 $x$。`：`$10` 一直配到 `看 $x` 前面，中间的链接成了公式里的文字，链接标记没了。
  - `价格 $5 与 $10，公式是$a*b*c$`：`$10，公式是$` 成了公式，后面的 `a*b*c$` 当 Markdown 读，星号成了强调（`公式是$abc$`）。pandoc 也会这样配：它只看结尾的 `$` 后面是不是数字。
- **修复（`f5c1758e` 改 ADR-064 第 1 条，`db58d163` 改代码）：**
  - 开头的 `$` 后面是空白或数字，不开公式（`$5` 是价格）；
  - 它后面第一个没有转义的 `$`（前面的反斜杠是奇数个才算转义）决定：前面不是空白、后面不是数字，公式到它为止；不是，这里就没有公式，不越过它往后找。
- **代价（写进 ADR-064）：** 以数字开头的行内公式（`$2x$`）照文字。价格与公式冲突时，价格优先。

**R3-F02｜公式照文字进入清洗，连续的空格被折叠（高）。**

- **核实：成立。** 第 2 轮让 `$…$` 照文字保留，但文字要经过网页清洗，连续空白折叠成一个：`$\verb!a  b!$` 成了 `$\verb!a b!$`，`$$x  +  y$$` 成了 `$$x + y$$`。R007（`contracts/requirements.json`，正文清洗与保真；docs/01：公式、表格不被改写）与 docs/10 要求 TeX 照写。
- **修复（`db58d163`）：** 公式不再是文字。`$…$` 与 `$$…$$` 渲染成清洗本来就认作数学的 TeX 脚本（ADR-057：`<script type="math/tex">`，`$$` 的加 `mode=display`）：
  - 行内的成为段落、标题、列表项、单元格、链接文字里的数学标记，标记里的 TeX 照写；块的文字照网页的规则折叠，与网页里的公式相同；
  - `$$` 的成为数学块，TeX 照写（换行、连续空格都在）；写在段落中间时，把段落分成前后两段。
  - 脚本里的文字不解码实体，遇到 `</script` 就结束（Python 3.12 的 `html.parser`），所以 TeX 原样写进脚本。TeX 是空白的，或含 `</script`、`<!--`（不分大小写）的，不是公式，照文字。
  - 图片的替代文字是纯文字，公式在里面照 Markdown 原样（连 `$`）：渲染器的 `renderInlineAsText` 不认识公式的记号，会把它丢掉，所以换了一个只改这一处的渲染器。
- 旧代码还有一处同类的问题，一并修好：`$a\\$`（结尾的 `$` 前面是两个反斜杠，即一个转义了的反斜杠）旧规则不认作结尾，照 Markdown 读，少了一个反斜杠。

**R3-F03｜没有合法结尾的 `$` 被反复扫描（中）。**

- **核实：成立。** 在锁定的环境里，旧代码渲染 1024、2048、4096、8192 个 `$1 ` 分别用 0.049、0.193、0.759、3.033 秒 CPU，`$a ` 相同，翻一倍约四倍，是平方级。65536 个 `$1 `（196608 个字，在一块的字数界内）经子进程，回的是 `PARSER_CRASHED`（见下面修复以前的结果；照上面的增长推算，超过子进程 60 秒的 CPU 上限）。
- **修复（`db58d163`）：** 不越过第一个没有转义的 `$` 往后找（R3-F01 的修复），每次扫描到下一个 `$` 为止，整段是线性的。同样的输入新代码用 0.001–0.011 秒（`probe-r3-db58d163.out`）。
- **自己发现的同类问题：** 公式成了 TeX 脚本以后，清洗把脚本换成 `<math>` 时要找它在父元素里的位置（bs4 的 `replace_with` 从头数兄弟），同一段里公式一多就是平方的代价。经子进程，8192、16384、32768 个 `$a$ ` 分别用 1.55、4.73、16.28 秒，65536 个超出 CPU 上限。所以每个公式包在自己的 `<span>` 里，它的父元素只有它一个：同样的数量用 0.89、1.62、3.29 秒，50000 个（一块的字数界内）4.95 秒。
  - 网页里同一个父元素下有大量 TeX 脚本时，清洗有同样的平方代价。这是第 3–5 片清洗里已有的，不在本片范围，记为后续待办。

**R3-F04｜记录说 `0c2e9788` 没有删改原来的用例，不对（低）。**

- **核实：成立。** `0c2e9788` 把 `$ a*b*c $ 不是` 换成了两个各只碰一个条件的用例，改了用例名。
- **修复：** 上一节那句话就地更正，写明换了什么，并注明是第 3 轮指出的。

**新用例与改过的用例（`db58d163`）：**
- `test_math_between_dollars_is_kept_as_written` 改名为 `test_math_between_dollars_is_a_formula_its_tex_as_written`，共 23 种。原来的 12 种里，是公式的 6 种改成公式的形状（标记或数学块，TeX 照写），不是公式的 6 种不变。新加：标题与列表项里、表格的格子里、中文字之间、TeX 里连续的空格、本轮的两个例子、第一个 `$` 决定、开头的 `$` 后面是数字、偶数个反斜杠后的结尾、TeX 是空白、会结束脚本的（`</script`、`<!--`、大写的 `</SCRIPT`）。
- `test_each_formula_is_a_tex_script_in_a_span_of_its_own`：渲染出的 HTML 逐字比对。
- 替代文字的用例加一种：公式照原样。
- `test_a_paragraph_of_many_dollars_is_made_blocks_in_the_child`：一段 65536 个 `$1 `、65536 个 `$a `、50000 个 `$a$ `，经子进程转成块；子进程回的错误码作为值比较。

**修复以前（`before.sh`，在 `0c2e9788` 的代码上；`f745cbaa` 只改了记录，输出 `before/`）：** 本轮的两份用例文件（`test_content_*.r3.py`）在旧代码上 17 个失败、241 个通过，都是断言失败：公式 15 个、渲染的比对 1 个，经子进程的那一个得到 `PARSER_CRASHED`（价格那一段超出 CPU 上限）。工作区跑完是干净的。

**修复以后（`postfix.sh`，在 `db58d163` 的分离检出里，每步一个有内存上限的作用域，输出 `postfix-db58d163/`）：**
- 两份用例文件 258 个通过，`tests/unit` 与 `tests/contract` 2080 个通过（`-W error`）；
- `mypy`（不带路径）、`ruff check`、`ruff format --check` 通过；
- manifest 通过，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；第 11 片以前就有，与本片无关）。
- 跑完工作区干净。

**变异体（所有者的规则；在 `db58d163` 上）：**
- 全部 67 个（本片 15、合并 5、第 1 轮 18、第 2 轮 12、本轮 17：`t007-mutants/mutants-t007s11-r3.py`；判定脚本 `mutants-judged-r3.py`，日志 `judged-db58d163/mutants.log`）：56 个以断言杀死，11 个不适用，没有存活或无效的；每次 258 个用例都跑完。
  - 本轮的 17 个都以断言杀死：越过不合法的结尾往后找、数字或空白开公式、转义的 `$` 结尾、任何反斜杠都算转义、结尾前面是空白或后面是数字、空白的 TeX、会结束脚本的（三种）、没有 `$$` 公式、`$$` 当行内、不包 `<span>`、公式又成了文字、替代文字里去掉 `$`、`$$` 的开头只算一个 `$`。
  - 不适用的 11 个：本片的 4 个（第 1 轮已改写）；第 2 轮针对旧 `_math` 代码行的 4 个，它们的规则由本轮的“空白开公式”“结尾前面是空白”“转义的 `$` 结尾”“结尾后面是数字”照新代码改写；第 1 轮针对解析器那一行的 3 个，那一行加了渲染器以后对不上了，照现在的写法改写（`mutants-t007s11-r3-ports.py`，判定脚本 `mutants-judged-r3ports.py`，日志 `judged-ports-db58d163/mutants.log`）：3 个都以断言杀死，每次 258 个用例都跑完。

本轮手写的代码加 62 行、删 23 行，用例加 86 行、删 15 行（`git diff --numstat f745cbaa..db58d163`，不含 ADR 与 MANIFEST）。

**后续待办：** 网页里同一父元素下大量 TeX 脚本的平方代价（清洗，第 3–5 片的代码）单独跟踪。

各文件的 SHA-256（`reports/runtime/` 下）：

```
580f8552edc1ccbceeb51cdb6ba70a4eeb7f3ab88f068499ddfbfd1b7ea6767a  t007s11-r2/t007s11-r3.sh
e88d6c58203accdcca472e41253e3f008bf19a273e36dd1930e2b19f11b9ded9  t007s11-r2/review-r3.out
2497dad346d5249a2430df6e5e237f08f48dc47661234edadf90ad285310246b  t007s11-r3/r3-review.json
140bfc760e8a097587902d83075da9b20f8f5e60ab501fbcb09edd06578f5f86  t007s11-r3/r3-codex.log
119fe76e956d7955335aa9dbe8bafa2ddcf28dcda8523e2faaa47973ad02a077  t007s11-r3/r3-prompt.md
4c5f45345847a9e0efdd9aafb01be8f3891b306ae9f061b6f735c17a16255e1e  t007s11-r3/r3-meta.txt
345163ddbcba912d1d53ea679fccc18ebb7f2b30a7cd8410bb2417539e6f7e48  t007s11-r3/probe-r3.py
7e9360575a091ad0c596a8dca0abd55f38e2193bfbbc4733a9b14b27391fa9d0  t007s11-r3/probe-r3-0c2e9788.out
9c99e8ad266b131ce706a6fa6534ebe5ed54aff15daa7075b3d748598f16847e  t007s11-r3/probe-r3-db58d163.out
988488cfa84ddd4a0cd21173be1fa07b991ce14fbdc2918a1a779db64793e596  t007s11-r3/before.sh
90aeb20581a5ebdea51c9b5e06a27c02ff554e5a4756d6f056e9edfdfe2b86e0  t007s11-r3/test_content_markdown.r3.py
ca01ee28f59b17c0b4980f3fa1d1a6e5b63d12371676103bd644df4e47712918  t007s11-r3/test_content_sandbox.r3.py
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r3/capped.sh
9008f64d628cca226bfedd46790a0f544b8f6c422e29dd9c0f3f4d729292606a  t007s11-r3/before/exits.txt
758ffc7091e85c1893b1474e27cb3e3446e0a070bb0b030d7810537ca5e1d7bc  t007s11-r3/before/new-tests-old-code.out
e91614b4fbc55e4b6208b1037d39b36e0b085c4b5eba496b97cc507d1eaa2f71  t007s11-r3/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r3/before/status-after.txt
23745fad7e9b7a5f6787a1e82add7ff9aa94fb362db6591c8deb52e4a906360d  t007s11-r3/postfix.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r3/postfix-db58d163/contract-adr.out
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r3/postfix-db58d163/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r3/postfix-db58d163/gen-docs.out
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r3/postfix-db58d163/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r3/postfix-db58d163/ruff.out
02b289e46fe1203ffbc9a2c3c59597fdd6a53bf627b58abebfa51374bee161e4  t007s11-r3/postfix-db58d163/two-files.out
ddc30186a346492fc76d3b4bec069974fe32e6ac6a82452bbf0d10d05d2adb16  t007s11-r3/postfix-db58d163/unit-contract.out
50932d496931671730da590fc3aa6838166ee6a4bd54647073914239e6cad9e3  t007s11-r3/postfix-db58d163/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r3/postfix-db58d163/verify-manifest.out
23bf6a7f4e99657f20fbbac4aac940cea52e6bc44abe31667b8cbc9392a95b04  t007s11-r3/postfix-db58d163/exits.txt
37f3259e572c0caf14aa14528d364c05e954b8becb9d9e57ab17d633161348b0  t007s11-r3/postfix-db58d163/head.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r3/postfix-db58d163/status-after.txt
081d1a02c4bf4d4ef3df9ea583fe2489214b9c3fb5fbd2630184b6ede76c731e  t007-mutants/mutants-t007s11-r3.py
07460eae27d86c4306344ae731cf69734b4ca23c5d878ea56e6047c44eda0e76  t007-mutants/mutants-t007s11-r3-ports.py
024be7fc7b43b252bed921624e951572a6d050c43bab05925e46d49d20b0804f  t007s11-r3/mutants-judged-r3.py
ea31c234ebaab1562aa2dc8f4d348875e3edba755315a33bd9a44d4f33260fb0  t007s11-r3/mutants-judged-r3ports.py
25b002acf7a409d52f313d4988faae2bb80c3c0fd1faaddb2b02022697dd6716  t007s11-r3/judged-db58d163/mutants.log
85bcc4156f623e34d9bee79e38e9f54c0d13511a4265aaf60b81d560bd2bdeeb  t007s11-r3/judged-ports-db58d163/mutants.log
```

## 审核第 4 轮：2 高 2 中；2 条成立并修复，2 条写进代价并用用例固定（2026-12-19）

审核范围 `7945d9fd..f7402575`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r4/r4-review.json`，启动脚本 `t007s11-r3/t007s11-r4.sh`）。审核环境是 Python 3.14.4 与 markdown-it-py 3.0.0；我在锁定的 Python 3.12 与 4.3.0 上逐条复现。高、中级意见四轮依次是 5、6、3、4 条：本轮比上一轮多，是第一次没有减少。

**R4-F01｜没有当成公式的那一对 `$`，结尾的又去开公式，吞掉后面的链接与公式（高）。**

- **核实：成立。**
  - `$$ $$ 后是 [说明](https://e.org/) 和 $$a*b*c$$`：第一对 `$$` 之间是空白，不是公式，但第二个 `$$` 又当开头，配到最后一个公式的开头，中间的正文与链接成了数学块，`a*b*c` 当 Markdown 读，星号成了强调。
  - `$2x$，见[说明](https://e.org/)和$a*b*c$`：`$2x$` 以数字开头，不开公式；它结尾的 `$` 开了 `$，见[说明](https://e.org/)和$`。
- **修复（`9fc5ba46` 改 ADR-064 第 1 条，`793f2dbb` 改代码）：**
  - 找到了一对定界符、但不当公式的（TeX 是空白，或含 `</script`、`<!--`），连同两头的定界符整段照原样是文字，它结尾的 `$` 不再开公式。
  - 结尾的 `$` 后面紧挨着 ASCII 字母或数字的，不算结尾（以前只看数字）。第二个例子里 `$，见…和$` 的结尾后面是 `a`，所以不是公式，链接照旧，`$a*b*c$` 照旧是公式。
- **仍然分不开的（写进 ADR-064 的代价）：** 数字开头没有读成公式的 `$2x$`，后面隔着正文、紧挨着一个以非字母数字开头的公式（`$2x$，见[说明](u)。$\beta$`），中间的正文会成为那个公式的 TeX（照写，不丢字，链接成为公式里的文字）。它与价格后面跟着公式（`$5，见[说明](u)。$\alpha$`）字面上一样，取价格的读法。数字开头的公式可以写成 `${2}x$`。

**R4-F02｜表格切格子时改了 TeX 里的反斜杠（高）。**

- **核实：在锁定的 4.3.0 上复现，但这是 GFM 规定的读法，判为不成立。** 表格的格子里，`$\|v\|_2$` 的 TeX 成了 `|v|_2`，行内代码 `` `a\|b` `` 也成了 `a|b`。GFM 先把一行切成格子，再读格子里的内容；格子里的 `\|` 是转义的竖线，代码里也一样（GFM 规范的表格一节）。所以在 GFM 里，这一格的原文就是 `$|v|_2$`，没有改写 TeX。
- **处理：**
  - ADR-064 的代价写明：格子里的 `\|` 是竖线，代码与公式里也是；格子里的公式要写范数，用 `\Vert`。
  - 新用例 `test_a_pipe_escaped_in_a_table_s_cell_is_a_pipe_in_code_and_formulas_too` 固定这个读法，同时证明表格以外的 `\|` 照写。

**R4-F03｜图片替代文字里的公式，连续空白被折叠（中，规格争议）。**

- **核实：成立。** ADR-064 写的是替代文字里的公式“照 Markdown 原样”，但替代文字整段照 ADR-056 折叠空白。图片没有公式的标记，没有地方存照写的 TeX。
- **处理：** 这是 ADR-056 对替代文字的一般规则。ADR-064 第 1 条与代价改为写明：替代文字照网页的规则折叠空白，里面的公式也一样。替代文字的用例加一种：`$\verb!a  b!$` 成为 `$\verb!a b!$`。

**R4-F04｜重复引用一个长地址，渲染出的 HTML 在回答的界之前就超出子进程的内存（中）。**

- **核实：成立。** 引用式链接每用一次都把地址再写一遍。审核按比例推算：七万次引用一个 4096 字的地址，带一个基本平面以外的字，渲染出的字符串就超过 1 GiB，子进程只能崩溃，回不了约定的 `AST_LIMIT_EXCEEDED`。下面修复以前的结果证实了这一点。
- **修复（`9fc5ba46` 改 ADR-064 第 4 条，`793f2dbb` 改代码）：** 渲染器边渲染边计字数（块与行内每个记号的 HTML），超过抓取的网页解码以后的上限（`fetch.MAX_BODY`，10 MiB，按字数计）就整篇拒绝，`AST_LIMIT_EXCEEDED`。一篇正常的文档，HTML 与 Markdown 的字数在同一个量级（1500000 字的上限里，每个字都要转义的引号约 900 万字）。超出这个界的，是引用式链接反复写长地址、表格的行按表头补出大量空格子（50 列的表头下每行只写一个 `|`，2 个字渲染成 500 多个字）这类写法；写得足够多时，以前会让子进程崩溃（表格的这一种未在子进程里实测）。

**新用例（`793f2dbb`）：**
- 公式的用例加 3 种：本轮的两个例子，以及结尾的 `$` 后面是字母。
- 替代文字的用例加 1 种（空白折叠）。
- 表格格子里转义的竖线（代码、公式），以及表格以外照写。
- `test_markdown_whose_html_is_past_a_page_s_bound_is_refused`：界与 `fetch.MAX_BODY` 相等；HTML 正好在界上，照常转换；多一个字，拒绝。
- `test_markdown_whose_html_would_outgrow_the_child_is_refused_as_past_its_bounds`：七万次引用一个 4090 字的地址，带基本平面以外的字，经子进程回 `AST_LIMIT_EXCEEDED`。
- `22fba176`（只改用例，见下面的变异体）：上限的用例改为四种文档，HTML 的大部分分别出自引用式链接、代码围栏、缩进代码、HTML 块，每种在界上照常转换、多一个字拒绝。

**修复以前（`t007s11-r4/before/`）：** 在 `db58d163`（`f7402575` 审到的代码；记录不改代码）的分离检出里，换上本轮的两个用例文件（取自 `793f2dbb`），5 个失败、260 个通过：
- 公式的 3 种新用例以断言失败；
- HTML 上限的用例因为还没有 `PAGE_MAX` 而 `AttributeError`；
- 七万次引用经子进程回 `PARSER_CRASHED`（断言失败）。
替代文字的空白折叠与表格格子里的竖线两个用例在旧代码上照样通过：它们固定已有的读法（R4-F02、R4-F03），不是修复。`22fba176` 加的三种文档不在这次运行里（在旧代码上它们同样没有 `PAGE_MAX`）。跑完把两个文件改回，工作区干净。

**修复以后（`postfix-793f2dbb/`，加了用例以后再在 `postfix-22fba176/`；分离检出，每步一个有内存上限的作用域）：**
- 两个用例文件 265 个通过（`22fba176` 上 268 个）；`tests/unit` 与 `tests/contract` 2086 个通过（2089 个）；
- `mypy`（不带路径）、`ruff check`、`ruff format --check` 通过；
- manifest PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净。

**变异体（照所有者 2026-12-18 的判定：用例全部跑完、至少一个以断言失败才算杀死）：**
- **在 `793f2dbb` 上整套重判（`judged-793f2dbb/`，`mutants-judged-r4.py`）：** 本片、合并、第 1–3 轮、第 3 轮的移植与本轮的 8 个（`mutants-t007s11-r4.py`），共 78 个。63 个以断言杀死，14 个不适用（11 个与上一轮相同；另 3 个是第 3 轮的，本轮改了它们那几行），1 个存活。
- **存活的是“块级记号不计数”。** 原用例的文档只有链接与段落；代码围栏、缩进代码、HTML 块由各自的渲染规则输出，这一路不计数时测不出来。
- **只改用例（`22fba176`）：** 见上面的新用例。先在工作目录里把这个变异体放进去跑过：三种新文档以断言失败。
- **在 `22fba176` 上（`judged-22fba176/`，`mutants-judged-r4b.py`）：** 本轮的 8 个，与第 3 轮那 3 个照新代码的移植（`mutants-t007s11-r4-ports.py`），11 个都以断言杀死，每次 268 个用例都跑完。其余列表没有再跑：它们在 `793f2dbb` 上已整套判过，`22fba176` 只加用例，杀死它们的断言仍在。

本轮手写的代码加 47 行、删 13 行，用例加 72 行、删 4 行（`git diff --numstat f7402575..22fba176`，不含 ADR、docs/29 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
160e81ccc041ec3ca9681890f39f0122fd2499b39185483e0393b6180d24a9fe  t007s11-r3/t007s11-r4.sh
b67fa2d7cb3c0857a619fcfa499448a954d191105839fc0aecdf0cb212c82c81  t007s11-r4/r4-review.json
3213334fc447fc078cdf24a9f507f8b4f30869b56aead984ed4b7ffcf1398a95  t007s11-r4/capped.sh
f67762deefc366e06952200a2ac94cbe97e4d539787b2bf1ef0315d188972085  t007s11-r4/run-r4.sh
67c35a5a646062b253ede6f8fcdef697570ad35c03399975e3a340f78c9559b6  t007s11-r4/run-r4b.sh
00eb052acde6ca2c24340da7f49c5fb939f3540424bb3e36641d5cded7d3e7f5  t007s11-r4/postfix.sh
b55ccf1c062fe18f62814f7a7de7f11d2a9b0db9796e7b14988707c23d439d5c  t007s11-r4/mutants-judged-r4.py
3c75361f2aaf595e39e7af0caf633bffa1a4ee2115ae2c6cbc2dbf67ded4d24f  t007s11-r4/mutants-judged-r4b.py
f120a83b55a1edf235a19cfaddce488bc83a7b1591527b6f8d66aede5379e828  t007-mutants/mutants-t007s11-r4.py
f793414562f128769ce26fab5e13913cd93d77f68ab87a36d2c6ca2b39cf1a36  t007-mutants/mutants-t007s11-r4-ports.py
7730ff1902290e696fc8ed501f724a5d0f98b980c3ec32e053f592b34242fdc8  t007s11-r4/test_content_markdown.r4.py
9579c9a45ee4263630f26fb75ebabb790fec84a3cad76bdb5d1251cf60a530ca  t007s11-r4/test_content_sandbox.r4.py
9b50deb0551f82ca3fe358aebef2012912832626eaef114cd6bd9cd042d446a7  t007s11-r4/before/exits.txt
f049bf5cf179b91b8a0a88b0ec3606bb213056736d33b64f62d9e1d4176da411  t007s11-r4/before/new-tests-old-code.out
6ed2d3a29ccdab6126d689cad99719889f9bf3a0dae8af8d01abc6d8bf5b0849  t007s11-r4/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r4/before/status-after.txt
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r4/postfix-793f2dbb/contract-adr.out
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r4/postfix-793f2dbb/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r4/postfix-793f2dbb/gen-docs.out
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r4/postfix-793f2dbb/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r4/postfix-793f2dbb/ruff.out
9db8419e5a0826d30e6e28d640d84acfd54f68639b694d4866e5721486cbb14f  t007s11-r4/postfix-793f2dbb/two-files.out
3b6d44ac22b344fe8fededa5c8ab09aeed1dc85f8f499a5d19b9b3ef44b84df7  t007s11-r4/postfix-793f2dbb/unit-contract.out
83dc23aba449efd36a4ce21144a6ebee34383d47e601657ba25204dab363e469  t007s11-r4/postfix-793f2dbb/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r4/postfix-793f2dbb/verify-manifest.out
da5ac3e5f39cf4f58cbf61670fed0b0725ac3fda66ec1a86fd68010513b97305  t007s11-r4/postfix-793f2dbb/exits.txt
c876a568a21f9e9a3d1a831445df5d4cc665d3c11232146462b97ebc983e9f4e  t007s11-r4/postfix-793f2dbb/head.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r4/postfix-793f2dbb/status-after.txt
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s11-r4/judged-793f2dbb/exit.txt
c4f8e508a3c76f400666f48f8580427f697b619ae8910a8b81e38db6f3d8ecc7  t007s11-r4/judged-793f2dbb/mutants.log
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r4/postfix-22fba176/contract-adr.out
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r4/postfix-22fba176/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r4/postfix-22fba176/gen-docs.out
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r4/postfix-22fba176/mypy.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r4/postfix-22fba176/ruff.out
57ccca7f87ff4e8e5a171452527c72151b0db3303d0c9e529239c58709b6c584  t007s11-r4/postfix-22fba176/two-files.out
5db63bc5fdb3ed063d205ba37c9ae90ce65097897ad1b3942fc8dbcefcaf3188  t007s11-r4/postfix-22fba176/unit-contract.out
9f3ca54dc1b949e5936e0d4b5a53e54ac44213b56cec438b15317eef38b03706  t007s11-r4/postfix-22fba176/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r4/postfix-22fba176/verify-manifest.out
1e58b30c386d79878c827a10eab703b596afe442bb61a573cc1809b3c9b11bb8  t007s11-r4/postfix-22fba176/exits.txt
3457e26b2338e70938ba1c8013f65332a1fe36b6951e74be2c33e50495586039  t007s11-r4/postfix-22fba176/head.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r4/postfix-22fba176/status-after.txt
82a4a91ffc52b6dde2326fb9222559df6ddb1a69ba73dd569c3cef8b2d47883e  t007s11-r4/judged-22fba176/exit.txt
55768b7385d1f9ea80863342bbb5deeabef55cffed3e43ef537f97bddeb970d0  t007s11-r4/judged-22fba176/mutants.log
```
