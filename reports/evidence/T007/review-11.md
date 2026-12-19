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
- **处理：** 这是 ADR-056 对替代文字的一般规则。ADR-064 的代价与验收改为写明：替代文字照网页的规则折叠空白，里面的公式也一样（第 5 轮 R5-F04 指出这里原先写成“第 1 条与代价”：第 1 条的那句没有改，已改正）。替代文字的用例加一种：`$\verb!a  b!$` 成为 `$\verb!a b!$`。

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

## 审核第 5 轮：1 高 2 中 1 低；都成立，已修（2026-12-19）

审核范围 `7945d9fd..ab014e80`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r5/r5-review.json`，启动脚本 `t007s11-r5/t007s11-r5.sh`）。审核环境是 Python 3.14.4 与 markdown-it-py 3.0.0；我在锁定的 Python 3.12 与 4.3.0 上逐条复现。高、中级意见五轮依次是 5、6、3、4、3 条：本轮比上一轮少，继续审。

**R5-F01｜表格规则抢在代码围栏、HTML 注释与行间公式之前（高）。**

- **核实：在锁定的 4.3.0 上复现。** `js-default` 预设里表格规则排在所有块规则的第一个（`table`、`code`、`display_math`、`fence`、`blockquote`、`hr`、`list`……`html_block`、`heading`）。第一行带 `|`、下一行是分隔行时：
  - `~~~md title="A|B"` 开头的围栏被读成表头，围栏里的 `a*b*c` 当 Markdown 读（星号成了强调），结束的 `~~~` 反而开了一个新围栏，把后文变成代码；
  - `<!-- A|B` 开头的注释被读成表格，里面的链接与粗体被解析；
  - `$$|x|` 开头的公式段被读成表格，公式没有了。
  - 用反引号的围栏没有这个问题（表格的分隔行不会以反引号开头，但表头可以是 `~~~` 那一行）。
- **修复（`9a1c56a4` 改 ADR-064 第 1 条，`1dbcb957` 改代码）：** 表头照 GFM 是段落的一行。预设的表格规则关掉，同一个 `_table` 以 `gfm_table` 的名字排在 `lheading` 之前，也就是在代码、公式段、围栏、引用、分隔线、列表、脚注、链接引用、HTML 块、标题之后：以这些块开头的行归那个块。表格照旧可以结束它前面的段落（它仍是段落的结束规则之一）；表体的行遇到以别的块开头的行就结束（上游的规则，没有改）。
- **随之改变的读法（写进 ADR-064 的代价）：** 标题、引用、列表的第一行带 `|`、下一行是分隔行时，以前是表格，现在照 GFM 是标题、引用、列表。

**R5-F02｜表格补齐的空格子在解析时就耗尽子进程的内存，等不到渲染时的计数（中）。**

- **核实：在锁定的版本上成立。** 上游的表格规则把每一行补齐到表头的格数（每张表最多补 65536 格）。50 列的表头下 500 行只写一个 `|`，一张表 1291 字：
  - 只解析：10 张（12910 字）761580 个记号，峰值 288 MB；40 张（51640 字）3046320 个记号，峰值 1050 MB；
  - 经子进程：40 张在 60 秒后回 `PARSER_CRASHED`，不是约定的拒绝。
- **修复（`9a1c56a4` 改 ADR-064 第 4 条，`1dbcb957` 改代码）：** `_table` 每做完一张表，把它的格子（表头的、补上的、一行比表头多出的）加进全篇的计数（`state.env`），超过 `CELLS_MAX` 就整篇拒绝，`AST_LIMIT_EXCEEDED`。`CELLS_MAX` 是一份回答装得下的格数：数据表格的每一格在回答里字符串以外至少占 `extract.CELL_SKELETON`（19）字节，回答字符串以外至多 `SKELETON_MAX`（4 MiB），4194304 // 19 = 220752。排版用的表格（有一格超过 1000 字）的格子不进回答，本来不受这个界，现在同样受（写进代价）。
- **修复以后经子进程实测（`1dbcb957`，探针不入库，每次一个 3 GiB 上限的作用域）：**
  - 界内：8 张稀疏的表（200400 格）6.4 秒、子进程峰值 332 MB；一张 10 列 22000 行、每格一个字的表（220010 格）8.7 秒、462 MB；都由清洗的回答界拒绝（`AST_LIMIT_EXCEEDED`）。
  - 界外：9 张、40 张稀疏的表，22075 行、22100 行的表，都在解析时拒绝，约 1 秒，259–276 MB。
  - 最重的组合：1500000 字（接口的上限）的 `*a* ` 不带表格 713 MB；22000 行的表加 1050000 字的 `*a* ` 894 MB；都回 `AST_LIMIT_EXCEEDED`，不是崩溃。
  - 同一批探针里，22000 行的表加 1050000 字的空列表项（`-`）在子进程里崩溃（`PARSER_CRASHED`，峰值 984 MB）：见下一节。

**R5-F03｜页面的界的用例测不出按字节计与每段清零（中）。**

- **核实：成立。** 四种文档都是 ASCII，每篇只有一个主要的块。
- **用例（`1dbcb957`）：** `test_markdown_whose_html_is_past_a_page_s_bound_is_refused` 加两种：基本平面以外的字（`中文𝄞` 40 次，HTML 128 字、408 字节），两段各在界内、合起来过界（各 100 字）。对应的变异体（按 UTF-8 字节计、每段清零）见下。

**R5-F04｜审核记录误述了 R4-F03 改的 ADR 位置（低）。**

- **核实：成立。** 比较 `f7402575` 与 `9fc5ba46`，第 1 条里替代文字那句没有改，改的是代价与验收。
- **修复：** 第 4 轮记录里那一行就地改正，注明是本轮改的。

**第 5 轮修复以后自测发现：记号太多的文档在解析时就用完子进程的内存（按中级处理，本轮一并修）。**

- **发现与复现：** 上面的探针（`t007s11-r6/postfix-1dbcb957/probe-empty-items-with-a-table.out`）：22000 行的表加 1050000 字的空列表项回 `PARSER_CRASHED`。在 `1dbcb957` 上分步测（`t007s11-r6b/steps.sh`、`probe-steps.py`：同一份文档在本进程里，不经子进程；`steps2-1dbcb957/`）：解析出 1974050 个记号（连子记号），峰值 701 MB，渲染以后 772 MB：内存主要花在解析器的记号上（每个三百多字节）。同类的还有每行 98 个 `>` 的空引用：150 万字是 2940000 个记号，只解析就 964 MB（ADR-064 写的 966 MB 是第一次手测的，没有留下输出），经子进程 `PARSER_CRASHED`（`t007s11-r6b/before/tokens-quotes.out`）；30 万字经子进程照常转换，空的引用不成为块，回答 0 块，子进程峰值 511 MB。这是第 5 轮 R5-F02 同一类问题（解析时就超过内存，等不到别的界），本片一开始就有，不是第 5 轮的修复带来的。
- **修复（`f9ce67e4` 改 ADR-064 第 4 条与代价、验收，`c77e7be6` 改代码）：** 解析器做出的记号（块的、行内的、图片说明里的）全篇合计不超过 `TOKENS_MAX`（1000000），边做边计：每个块开始以前（块的规则最前面加一条只计数的规则）；每次分块（文档、每个引用、每个列表项：空的列表项里一条块的规则也不试，所以在分块的入口也计）；行内的每一步以前；图片说明另外解析进它自己的列表，解析期间把它前面的文字的记号算进去，做完把它的记号加上；全部做完以后再核对一次（精确到最后一个）。超过就整篇拒绝，`AST_LIMIT_EXCEEDED`。本仓库的 Markdown 文档每 2（格子短的表格多）到 22 个字一个记号（`docs/24` 2.1、`docs/26` 12.2），150 万字至多七十几万个。代价写明：记号的界按解析器的内存定，极密的文档在字数上限以内也可能被拒绝。
- **修复以后经子进程实测（探针 `t007s11-r6b/probe-tokens.py`、`probe-near.py`）：** （`t007s11-r6b/postfix-c77e7be6/`，每次一个 3 GiB 上限的作用域）
  - 过界的（150 万字上下）都回 `AST_LIMIT_EXCEEDED`，2 到 3 秒，子进程峰值 352–452 MB：每行 98 个 `>` 的空引用 352 MB；22000 行的表加 1050000 字的空列表项 435 MB；只有空列表项 452 MB；单字强调 378 MB；表格加紧挨着的强调 362 MB，加说明里有强调的图片 371 MB。
  - 贴着界的（`probe-near.py`：表格以外的部分重复到解析器做出至多 1000000 个记号，探针在本进程里再数一遍）：表格加列表、链接、空列表项、紧挨的强调、图片，只有链接、列表、空列表项，八种都过得了记号的界，再由后面的界（块数、正文长度或回答的界）拒绝，`AST_LIMIT_EXCEEDED`，7 到 12 秒，子进程峰值 387–673 MB（最重的是 499999 个空列表项，1000000 个记号），都在子进程 1 GiB 的地址空间以内。
  - 第 5 轮的探针在这个提交上重跑（`r5-*.out`）：上面那篇崩溃的文档现在 435 MB 拒绝；其余与第 5 轮修复以后相同的拒绝，峰值都不超过 514 MB。

**新用例（`1dbcb957`）：**
- `test_a_line_that_starts_another_block_is_no_table_s_header`：围栏、HTML 注释、公式段、标题、引用、列表，各接一行分隔行，块照原样（围栏的字、注释、TeX 照写）。
- `test_tables_with_more_cells_in_all_than_an_answer_holds_are_refused_as_they_are_parsed`：`CELLS_MAX` 等于 `SKELETON_MAX // CELL_SKELETON`；两张表合计 12 格（3 加补上的 3，2 加 2 加多出的 2）：界为 12 时解析出 12 格、照常转换，界为 11 时解析就拒绝、转换也拒绝。
- `test_markdown_whose_tables_would_outgrow_the_child_as_they_are_parsed_is_refused_as_past_its_bounds`（子进程）：100 张 50 列、500 行只有一个 `|` 的表（129100 字）回 `AST_LIMIT_EXCEEDED`。
- 页面的界的两种（R5-F03）。

**记号的界的用例（`c77e7be6`）：**
- `test_the_tokens_the_parser_makes_are_counted_up_to_their_bound`：`TOKENS_MAX` 是 1000000；一篇有标题、强调、链接、图片说明里套图片、带空项的列表、引用里的引用、表格、最后一段的文档，逐个数解析出的全部记号（连子记号的子记号）共 82 个：界为 82 时照常转换（七个块），界为 81 时拒绝。
- `test_the_tokens_are_counted_as_they_are_made`（界设为 50，只跑解析器的分块或行内一步，记号收进用例自己的列表）：1000 个空标题、1000 个空列表项、100 行 98 个 `>`、1000 个单字强调，以及 40 来个记号的文字后面跟一张说明里有 20 个记号的图片（各自都不过界，图片在最后），都在过界几个记号以内拒绝（列表里至多 53 个），不是做完以后才拒绝。
- `test_markdown_of_more_tokens_than_the_child_holds_is_refused_as_past_its_bounds`（子进程）：每行 98 个 `>` 的 150 万字、接近格数界的表格加 525000 个空列表项，都回 `AST_LIMIT_EXCEEDED`。

**修复以前（`t007s11-r6/before/`，脚本 `t007s11-r6/run-r6.sh`）：** 在 `ab014e80`（第 5 轮审到的代码）的分离检出里，换上本轮的两个用例文件（`t007s11-r6/*.r5.py`，取自 `1dbcb957`），8 个失败、270 个通过：
- 以别的块开头的行不成为表头的 6 种都以断言失败（R5-F01）；
- 经子进程的 100 张稀疏表格回 `PARSER_CRASHED`（断言失败，R5-F02）；
- 格数界的单元用例因为还没有 `CELLS_MAX` 而 `AttributeError`。
页面的界的两种新文档（R5-F03）在旧代码上照样通过：旧代码本来就按字数、按全篇计，它们补上用例，不是修复。跑完把两个文件改回，工作区干净。同一检出里的探针（`before/probe-*.out`）：只解析 10 张稀疏表格 761580 个记号、峰值 289 MB，40 张 3046320 个、1049 MB；40 张经子进程 60.0 秒后 `PARSER_CRASHED`（子进程峰值 985 MB）。

**记号的界，修复以前（`t007s11-r6b/before/`，脚本 `t007s11-r6b/run-r6b.sh`）：** 在 `1dbcb957`（第 5 轮的修复）的分离检出里换上记号的界的两个用例文件（`t007s11-r6b/*.r5b.py`，取自 `c77e7be6`），8 个失败、278 个通过：
- 两个单元用例（6 个参数）因为还没有 `TOKENS_MAX` 而 `AttributeError`；
- 经子进程的两篇（每行 98 个 `>` 的 150 万字，表格加 525000 个空列表项）以断言失败：回的是 `PARSER_CRASHED`，不是 `AST_LIMIT_EXCEEDED`。
跑完两个文件改回，工作区干净。同一检出里的探针：150 万字的空引用 9.0 秒后 `PARSER_CRASHED`（子进程峰值 986 MB），表格加空列表项 15.5 秒后 `PARSER_CRASHED`（984 MB）。

**修复以后（`t007s11-r6/postfix-1dbcb957/`，分离检出，每步一个有内存上限的作用域，2026-12-19 02:55–02:58 UTC）：**
- 两个用例文件 278 个通过；`tests/unit` 与 `tests/contract` 2098 个通过；
- `mypy`（不带路径，145 个源文件）、`ruff check`、`ruff format --check` 通过；
- manifest（288 个文件）、reference（413）、db（31）三档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净；上面的探针也在这个检出里跑（`postfix-1dbcb957/probe-*.out`）。

**记号的界，修复以后（`t007s11-r6b/postfix-c77e7be6/`，同样的分离检出与作用域，2026-12-19 04:03–04:05 UTC）：**
- 两个用例文件 286 个通过；`tests/unit` 与 `tests/contract` 2104 个通过；
- `mypy`（145 个源文件）、`ruff check`、`ruff format --check`（147 个文件）通过；
- manifest（288 个文件）、reference（413）、db（31）三档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有上面那个已知的失败；
- 跑完与探针跑完，工作区都干净。

**变异体（照所有者 2026-12-18 的判定：用例全部跑完、至少一个以断言失败才算杀死）：**
- **在 `1dbcb957` 上整套重判（`t007s11-r6/judged-1dbcb957/`，`mutants-judged-r6.py`）：** 本片、合并、第 1–4 轮、各轮的移植与本轮的 16 个（`mutants-t007s11-r5.py`）和 1 个移植（`mutants-t007s11-r5-ports.py`：第 2 轮“多出的格子丢掉”照本轮改写的注册移植），共 98 个。82 个以断言杀死，每次 278 个用例都跑完；15 个不适用（14 个与上一轮相同，另 1 个是第 2 轮那个，移植在本轮的列表里，杀死）；1 个无效。
- **无效的那个是变异体写错了：** “表格排在公式段之前”把表格的规则放到 `display_math` 之前，可 `display_math` 是后面才注册的，模块导入就失败，一个用例也没跑。改写成放到 `code` 之前（也就在公式段之前，`t007-mutants/mutants-t007s11-r5-ports2.py`），在下面的记号的界的那次运行里判。
- **记号的界（`t007s11-r6b/judged-c77e7be6/`，`t007s11-r6b/mutants-judged.py`）：** 第 5 轮的 15 个（“表格排在公式段之前”以改写的代替）、它的 1 个移植、改写的 1 个（`t007-mutants/mutants-t007s11-r5-ports2.py`）与记号的界的 10 个（`t007-mutants/mutants-t007s11-r5b.py`），共 27 个，每次跑两个用例文件（286 个）。26 个以断言杀死（改写的“表格排在公式段之前”也杀死），每次 286 个用例都跑完；1 个无效。
- **无效的那个又是变异体写错了：** “图片说明做完不计”删掉的是一个 `if` 下唯一的一行，模块编译失败，一个用例也没跑。改写成把那一行换成 `pass`（`t007-mutants/mutants-t007s11-r5b2.py`），单独判（`t007s11-r6b/mutants-judged-b2.py`，`judged-b2-c77e7be6/`）：以断言杀死（`test_the_tokens_the_parser_makes_are_counted_up_to_their_bound`），286 个用例都跑完。两次跑完工作区都干净。

本轮手写的代码加 99 行、删 6 行，用例加 192 行、删 2 行（`git diff --numstat ab014e80..c77e7be6`，第 5 轮的修复连同记号的界，不含 ADR 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
62dad65ba58f529dd31d71d6f7fbf9c817e7f84e47653cf4ebcab2facbdc7335  t007-mutants/mutants-t007s11-r5-ports.py
e6e05975b6cfa7bccd766055305cf8da05b353b1331f3033b744d7f763e6f327  t007-mutants/mutants-t007s11-r5-ports2.py
f29fa0a2718e87e0103b640bccb2be9bc839b9f082aec8cf50c5777b107c691d  t007-mutants/mutants-t007s11-r5.py
d3b4f8f3d3a3f1d84b4a15e2d68a63bc891ff908dbe55ec13230efc267ce07d1  t007-mutants/mutants-t007s11-r5b.py
53f47f64114092acfee3eecaf8674a73f20189b464ae7a406f25507b9bc1d33b  t007-mutants/mutants-t007s11-r5b2.py
0aabcb7e366307cb19f3389d6e169ec0824dec1ec8b0cc6234b29b06cb190d3f  t007s11-r5/r5-review.json
541ab08c97162ace04d97ad73305949dc258b4dae13f90c7f54a8821d6b63bc4  t007s11-r5/t007s11-r5.sh
8db51942917781e79665f223665233237bb69a9f1aa671362f65a2c7f9249706  t007s11-r6/mutants-judged-r6.py
313594faf1967d8013f396f61847f1ee11fb0323292af5171351baa795fe897b  t007s11-r6/postfix.sh
b5b1112838be69c831c83cd4b72db271ff794f772c25ee3bb5f6293b534861ad  t007s11-r6/probe-r5.py
9c6bcfa967ff6e3d4ee79f1374b0b7e96de43f9ace6efee8465060f492aa6664  t007s11-r6/probes.sh
00feb774f00299d6645ceeab46e6dc98ca4952b0492024e50ffe1d237487e58b  t007s11-r6/run-r6.sh
29319ef106c0a4cb94aa51e26a587c80982a0fca4d0bbf508b28aa860d5c6bec  t007s11-r6/test_content_markdown.r5.py
fa3d61f0dc854cc0ef02bfbcc8b61e65b5d142bb205b2525ae8b2a473f48c274  t007s11-r6/test_content_sandbox.r5.py
3141eb79e0a3b886577a198c693f03f336a0c705dbeb0347199a3842da3b926e  t007s11-r6b/after-chain.sh
4a209c17c7d6643c03220aeab974bf60c1b77c7dfa29dfda07f681aaf18e6d44  t007s11-r6b/mutants-judged-b2.py
60452ff6b78a5b67a25829a10e53294f378660ffbe4f62526e9ce7b47614539c  t007s11-r6b/mutants-judged.py
39d53b46e41478a2265e5fd955dc9a44a7860cc96b75b0707292d108b731b4ce  t007s11-r6b/postfix.sh
faeb76db2860a9184114a1187d5fcdc37ab2e1dafc16ac7684851f541a998ce7  t007s11-r6b/probe-near.py
bd1b6ee1bcbbf069d32378c44a151503f848d66a497982fe637a52d2d00c87b8  t007s11-r6b/probe-steps.py
067d8a5a0ccdb03c05ac681c31f50572ba3388426157f048d90b46c48842a2ad  t007s11-r6b/probe-tokens.py
d04b278f3b3153955f15d37a8fde0c126a17dc4e887c8f8923163df7d8f75031  t007s11-r6b/probes.sh
ba0e101a3819979944802cb0d55ee6e2f8a66460712763f6634244d549ee5aa5  t007s11-r6b/run-r6b.sh
39e2b3d8b7b90e13e5a722036b7e50d193919df2053c272e4eabf216df06efa7  t007s11-r6b/steps.sh
db453240891c74afdd09939db636ada449780353121bc17beaeae64d77bc86fd  t007s11-r6b/test_content_markdown.r5b.py
391f3df92e24ce178584cc83611a9949d7543a34a62849e58fb921eed839c2a7  t007s11-r6b/test_content_sandbox.r5b.py
d1896fc1e187666289ba65440b7332089d44806956848009ba794d2ad77ebfed  t007s11-r6/before/exits.txt
f547ca97023fa4e9fd1f0bb0b6cf028b649bc884bddc18e2ab3b3ad3df71cef5  t007s11-r6/before/head.txt
abf34697a702ea07d6f20938c1950662e7109fbc7b1830a197bd1711d5386b0f  t007s11-r6/before/new-tests-old-code.out
d8aa36bd87bccdf60a1bd68499fc3af0b58e258241c139f8eff839e63c4172c2  t007s11-r6/before/probe-parse-10.out
419cba805df085502d5d127dce0654041ace5c5327e7a99c54d815c78e273e3a  t007s11-r6/before/probe-parse-40.out
97a8564000a2689a2d3297c8c1e7246338d08e6511fb431f986b591a13fa4564  t007s11-r6/before/probe-sparse-40.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6/before/status-after.txt
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s11-r6/judged-1dbcb957/exit.txt
6f16c78170eb124d2632e8ec6a0c143903748764e0927d3d3866eb247a9860b3  t007s11-r6/judged-1dbcb957/mutants.log
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r6/postfix-1dbcb957/contract-adr.out
ebbf0188ff41fca3b8bac343117ddc582e14dfd9877be602118b9d858036a9d4  t007s11-r6/postfix-1dbcb957/exits.txt
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r6/postfix-1dbcb957/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r6/postfix-1dbcb957/gen-docs.out
34d0c122bda3ef3cd6bc7e25c3a7b08c383fc80ba12f5f492ed41a9e7127c7ed  t007s11-r6/postfix-1dbcb957/head.txt
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r6/postfix-1dbcb957/mypy.out
bc69965713f90bc68012fc4682738b6178ada98ac5e8c04722833027acf38166  t007s11-r6/postfix-1dbcb957/probe-dense-22000.out
58de971b8dc2bc43cc7015af4ea8ae74983086564b52c62be7be217e91de8939  t007s11-r6/postfix-1dbcb957/probe-dense-22075.out
071437ae9f8ca443cf88f38e019aed7ec372814d1d4ee4b37451629e40a7133e  t007s11-r6/postfix-1dbcb957/probe-emphasis-alone.out
b8d402f771a52a5f958b58a9f05815c556188b05506da4517da807a545b8c772  t007s11-r6/postfix-1dbcb957/probe-emphasis-with-a-table.out
ff65ca6497e7ae0ef49133c46484f23756071d8252af62f8a826e4661b384cec  t007s11-r6/postfix-1dbcb957/probe-empty-items-alone.out
f31a1f38951d9b6521f11530bdb7ab25c8019d2c559c5f868c0cbc7f5f55bd8d  t007s11-r6/postfix-1dbcb957/probe-empty-items-with-a-table.out
b8f27939726803ed1ce609f90dd5928396dc54a83d9045017405b76c76383c56  t007s11-r6/postfix-1dbcb957/probe-link-alone.out
7642f7d9a7431b201c26f2f902aa2c4ca324fc71a667cc13f8ee02c829a2efee  t007s11-r6/postfix-1dbcb957/probe-link-with-a-table.out
b894521891e65024db7fed9cba986af50f3a925cbfee6523617bb380cf39b199  t007s11-r6/postfix-1dbcb957/probe-list-alone.out
d2d0b8494fd6e74b47d20d58f4f2a12157465858243a2b87b089fb566b98291c  t007s11-r6/postfix-1dbcb957/probe-list-with-a-table.out
6689ee3616adedf4bf66381fb0e375cc7edb4123a204de043eae83d63ff8b7a5  t007s11-r6/postfix-1dbcb957/probe-parse-40.out
e54e2c82f0e79793089a2ff616eed2f1bb346fb2b065fbe87ba3c83460d36327  t007s11-r6/postfix-1dbcb957/probe-sparse-40.out
7ef2ed682326afce957388b71e0148dcf994d248b544a43322bf36f14760a0f0  t007s11-r6/postfix-1dbcb957/probe-sparse-8.out
67e9298512613ebb68d4b66dd5e01f8e69daf4faee71be16211cd9c124190079  t007s11-r6/postfix-1dbcb957/probe-sparse-9.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r6/postfix-1dbcb957/ruff.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6/postfix-1dbcb957/status-after-probes.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6/postfix-1dbcb957/status-after.txt
b9545becbf09f99ccf8cfefaae05b58dc3acad0f29b4f7d501d809c72edbd0fa  t007s11-r6/postfix-1dbcb957/two-files.out
bff818fccbb80ac27cd5d600bf6829080d65050c200d5a06da4f6e1dc7e70685  t007s11-r6/postfix-1dbcb957/unit-contract.out
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r6/postfix-1dbcb957/verify-db.out
d1c90be81ca720282f44d4f7de1edb15a7d9f212a5810ed1cc6da16e75aa2a05  t007s11-r6/postfix-1dbcb957/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r6/postfix-1dbcb957/verify-manifest.out
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r6/postfix-1dbcb957/verify-reference.out
0aba9163c75353b6fd71a6fdab4224374d29d4bb10d295d1470bd25b2cfa1036  t007s11-r6b/before/exits.txt
a2425c6611f69e2a64cabff4c98d860a04cf6c1b29860c25f0f49d07277421cd  t007s11-r6b/before/head.txt
d2bc8ec756583f3592dac48674ef521023c9f53459db887a0ea45b9d8a828301  t007s11-r6b/before/new-tests-old-code.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6b/before/status-after.txt
ccc7106fb9fc03524b83f8d1a2b7e8d4967b9f98dc3b41aae09d45278bde0418  t007s11-r6b/before/tokens-empty-items-with-a-table.out
01343a9b89bfce7144efff58683ac9b5e5df200b94722f0c2403ca44adafa488  t007s11-r6b/before/tokens-quotes.out
c9deb1273d57d8cf936608496fe7c03d0b416f2b15b4015110047ba647472356  t007s11-r6b/judged-b2-c77e7be6/mutants.log
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s11-r6b/judged-c77e7be6/exit.txt
e02f37b811dda912ea3c4505a9ba46b209c8b4a1f989c2c44b46e617352a2907  t007s11-r6b/judged-c77e7be6/mutants.log
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r6b/postfix-c77e7be6/contract-adr.out
9466895fde3829851c02abb88d6c4ce69fd33630a8268624b66f8dbfb351c8bc  t007s11-r6b/postfix-c77e7be6/exits.txt
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r6b/postfix-c77e7be6/format.out
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r6b/postfix-c77e7be6/gen-docs.out
b2a19f00b249dbfcbd7217ea49100265221ae668a7a92bb416f082055541ed8d  t007s11-r6b/postfix-c77e7be6/head.txt
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r6b/postfix-c77e7be6/mypy.out
3e8ac02fdddfbb2ce8fdc7e042772caa04e57eedd24ae29013eca8e414a19302  t007s11-r6b/postfix-c77e7be6/near-empty-items-with-a-table.out
722b0b0018de681047e1815da33c9a0cdd4798e5d60e0f29db650ab18f8c5030  t007s11-r6b/postfix-c77e7be6/near-empty-items.out
4c84214455d8aec61e5ce50331ecfe3a02036e50d26fc2afbf451f15bfec3711  t007s11-r6b/postfix-c77e7be6/near-image-with-a-table.out
22574d604ea805d9274ad2aad4c0fcd23015689a0d91b10de72ff70bb52d465b  t007s11-r6b/postfix-c77e7be6/near-link-with-a-table.out
4f5e182eae801356b8c6ebf238c957c960997b0e151578a602498bfa306f94e0  t007s11-r6b/postfix-c77e7be6/near-link.out
0148f194192e38c8fbe9e89f3536bc0ec8775c24a18506a467ea98813b1e2b5b  t007s11-r6b/postfix-c77e7be6/near-list-with-a-table.out
e07f7b45acf50bbb82454ddcade854cbda77a139e9f13a1cdd6a47f0383753cb  t007s11-r6b/postfix-c77e7be6/near-list.out
86e5a8c8c17843f9fa6b84a26598a57334f2ca9d7f5d955c4f6b54a6b341a6ce  t007s11-r6b/postfix-c77e7be6/near-tight-emphasis-with-a-table.out
a5cc854b4ebfda96a8c9c757ccad6105ea1495afe696ff4b073056c527e4f2e4  t007s11-r6b/postfix-c77e7be6/r5-dense-22000.out
846768d3a3e2630d4743373a511aec85456efd6867d421473a963cc42bfc7010  t007s11-r6b/postfix-c77e7be6/r5-dense-22075.out
0bd1442f1f63a7422129ce6f7d26eb9b1da44394e2929e1b474f0c489426fe79  t007s11-r6b/postfix-c77e7be6/r5-emphasis-alone.out
34ed826ec596d3c69abe7388ca28b1f06a917b16cba4b0c152e57158fdb66d2b  t007s11-r6b/postfix-c77e7be6/r5-emphasis-with-a-table.out
c40dfaf96584fe616b238f2d151662a6b19d39fb4024eefcdefabb21101b1b7c  t007s11-r6b/postfix-c77e7be6/r5-empty-items-alone.out
823ce684dafa389cd10074baf3aa915b6766fb385be9dfd464a329ca3d48a1b9  t007s11-r6b/postfix-c77e7be6/r5-empty-items-with-a-table.out
4ef4e9ec340e3e542dddd99905c41e46a8de25a7a7fd020f05d4a1bac316365e  t007s11-r6b/postfix-c77e7be6/r5-link-alone.out
95997e43554a0642abb347f1c598222c07e4de44d854445a00d7804ec76e3aec  t007s11-r6b/postfix-c77e7be6/r5-link-with-a-table.out
c593f05ec3407027d257e514f42a61a2d6b2ba26348c78661b799610f19fb33c  t007s11-r6b/postfix-c77e7be6/r5-list-alone.out
146e4e524994a3289b66e090353b71e6e5b0cdabd2fa5efa5c2e6f570f683e32  t007s11-r6b/postfix-c77e7be6/r5-list-with-a-table.out
6689ee3616adedf4bf66381fb0e375cc7edb4123a204de043eae83d63ff8b7a5  t007s11-r6b/postfix-c77e7be6/r5-parse-40.out
631a86e5eefcdf960b1bf6db1ea7fcfc1c83747efd8833037ee8da3eebb98044  t007s11-r6b/postfix-c77e7be6/r5-sparse-40.out
7ef2ed682326afce957388b71e0148dcf994d248b544a43322bf36f14760a0f0  t007s11-r6b/postfix-c77e7be6/r5-sparse-8.out
6c2bdfefb44319137a6afccd985bcc833a17d5e9db2f9fb3a5eaf50974625b9d  t007s11-r6b/postfix-c77e7be6/r5-sparse-9.out
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r6b/postfix-c77e7be6/ruff.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6b/postfix-c77e7be6/status-after-probes.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6b/postfix-c77e7be6/status-after.txt
26d8f854f58959e069543dbd9e679dee1d74358536d3ede13e732b2a27f9788f  t007s11-r6b/postfix-c77e7be6/tokens-emphasis.out
14847aafb19e9527cbe508f37928459b40dde2bf482e7a3d72bb6dc3b954be77  t007s11-r6b/postfix-c77e7be6/tokens-empty-items-with-a-table.out
d52b7ab49c340ba3da5c10d965ff5ff691debee5d74c2315a6f72ea77004379e  t007s11-r6b/postfix-c77e7be6/tokens-empty-items.out
9bdc1ead271d289a7b8978a761f9e882f474fe1fc494039000ce8d88e56cf8f5  t007s11-r6b/postfix-c77e7be6/tokens-image-with-a-table.out
bd5ba64241f8442b423578d4489cec13fa0bf51baf0dfa904067b02ccbbe7d0e  t007s11-r6b/postfix-c77e7be6/tokens-quotes.out
3421f71d62d8c2bced691940f0a102f87ab6297fb8f2723ab99bae5c7965d6ec  t007s11-r6b/postfix-c77e7be6/tokens-tight-emphasis-with-a-table.out
ca3152de4c9849ded90320e79d143189976ff03123ab7a86dda2afc5ba464033  t007s11-r6b/postfix-c77e7be6/two-files.out
63896896b7c032ec10ff5185da2bb92d5ee2b3c2391a6b1c368f74b3da53a32a  t007s11-r6b/postfix-c77e7be6/unit-contract.out
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r6b/postfix-c77e7be6/verify-db.out
aa27e6fb12991792441d706b34c93622df96b7d5dd2ea6a50a0af3410822f380  t007s11-r6b/postfix-c77e7be6/verify-docs.out
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r6b/postfix-c77e7be6/verify-manifest.out
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r6b/postfix-c77e7be6/verify-reference.out
d47a0562d5e8ca8a60c5d1ea8c6ba706507102e8889f2e416441d7526d703252  t007s11-r6b/steps2-1dbcb957/child-quotes-300000.out
fb4d5bab25295c85ceb07112a26033f8b2db7277d56101bcfa3803e9b14849cb  t007s11-r6b/steps2-1dbcb957/exits.txt
7cebdffd8ef733892f3abe56276e716622058fc10bdf2576218a2fb938e59a7d  t007s11-r6b/steps2-1dbcb957/head.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r6b/steps2-1dbcb957/status-after.txt
b23bbad9e25778769ded1b3d72fc724c1d6a459c1fbb609ce810a791f17c9a77  t007s11-r6b/steps2-1dbcb957/steps-empty-items-with-a-table.out
c3975cd7375579d7907f1b6b28e8afe9b3652a950c29fd51d91b275ac1978dc6  t007s11-r6b/steps2-1dbcb957/steps-quotes.out
```

## 审核第 6 轮：1 高 3 中；都成立，已修（2026-12-19）

审核范围 `7945d9fd..ba25edc6`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r6/r6-review.json`，启动脚本 `t007s11-r6/t007s11-r6.sh`）。审核环境是 Python 3.14.4 与 markdown-it-py 3.0.0；我在锁定的 Python 3.12 与 4.3.0 上逐条复现。高、中级意见六轮依次是 5、6、3、4、3、4 条：本轮比上一轮多，但不是连续三轮不减（第 4 轮 4、第 5 轮 3、第 6 轮 4），照规则继续审第 7 轮。

**R6-F01｜被拒绝的公式拆开同一段里的 HTML 注释，注释里的图片成了真图片（高）。**

- **核实：在锁定的 4.3.0 上复现。** `路径 $HOME。<!-- 标价为 US$，![示意图](https://e.org/p.png) -->`：`_math` 把注释里的 `$` 当作结束符，TeX 里有能结束 `<script>` 的字，公式不成立，可这一段（含 `<!--`）已经被当作文字吃掉，剩下的部分从注释中间重新按 Markdown 解析：子记号是文字、图片、文字，渲染出真的 `<img>`。
- **修复（`927c7351` 改 ADR-064 第 1 条，`0ba43147` 改代码）：** 不成立的公式，在它的开头与结束的 `$` 之间找原始 HTML（上游的 `html_inline` 规则，试读不出记号）：有一个从这中间开始、越过结束的 `$` 才结束的，文字只到它为止，它照原始 HTML 整个保留（同一段里完整的注释照旧是文字）；没有的，照旧到结束的 `$`。`f581c7bc` 补一种：注释前面有一个没结束的标签（`<b `），找原始 HTML 要越过它接着找。
- **用例：** `test_math_between_dollars_is_a_formula_its_tex_as_written` 加三种：上面那段；同样的注释在 `$$` 之间、后面还有 `$x$`（公式照常）；注释前面有没结束的标签。三种都是一段、照原样的文字（第二种的 `$x$` 是公式）。

**R6-F02｜一张很大的表，在计格数和记号以前就做完了全部记号（中）。**

- **核实：经子进程复现（`t007s11-r7/probe-c77e7be6/`，`probe-table.py`）。** 在 `c77e7be6` 上：一列、690000 行的表（1380008 字）60.0 秒后 `PARSER_CRASHED`，子进程峰值 983 MB；一行 700000 格的表 4.4 秒拒绝，546 MB。上游的表格规则一口气做完整张表的记号，原先做完整张表才计格数，记号要等下一个块开始时才计。
- **修复（`927c7351` 改 ADR-064 第 4 条，`0ba43147` 改代码）：** 记号改为解析器每做一个就先计一个（见 R6-F03 的修复），上游的表格规则做整张表时，每一行的记号也就在做的时候计，过界当场拒绝。表做完以后，先把它的格子加进全篇的格数、过界就拒绝；再逐行补多出表头的格子，补以前先计它们的格数和它们的记号（每格 3 个），过界就拒绝。
- **修复以后（`t007s11-r7/postfix-f581c7bc/`）：** 690000 行的表 2.1 秒拒绝（`AST_LIMIT_EXCEEDED`），子进程峰值 452 MB；700000 格的一行 0.3 秒拒绝，51 MB。

**R6-F03｜试读图片说明时把前面的记号又算一遍，界内的文档被拒绝（中）。**

- **核实：在锁定的版本上复现。** `"*a* " * 10 + "![图](x)"` 共 45 个记号，界设为 45、55 都被拒绝：`_image` 在试读说明以前把外面已做的记号加进 `env["made"]`，试读用的还是外面的 `state.tokens`，`_made_inline` 又把它们加了一遍。
- **修复（`927c7351`、`0ba43147`）：** 计数改成全篇一个 `env["made"]`，每个记号做出以前计一次，过界就拒绝：块的状态与行内的状态各换成一个子类（`_Block`、`_Inline`），它们的 `push`（行内的还有把待写文字变成记号的 `pushPending`）先计数；预设的块解析器与行内解析器换成用这两个状态的子类（`_Blocks`、`_Inlines`，规则表照旧是预设的）。图片说明解析进它自己的列表，用的是同一个计数，不另加外面的记号，试读也就不会重复计。原先的 `_made_blocks`、`_Blocks.tokenize`、`_made_inline`、`_image`、`_inline` 都去掉；每计一次都与界比较，做完的记号不会超过界，不另核对（ADR 的这句在 `c165c83a` 改正，见下）。
- **用例：** `test_the_tokens_the_parser_makes_are_counted_up_to_their_bound` 改成参数化：原来那篇 82 个记号的，加上 `"*a* " * 10 + "![图](x)"`（45 个，段落与图片）：界等于记号数时照常转换，少一个就拒绝，`env["made"]` 等于解析出的全部记号（连子记号的子记号）。

**R6-F04｜经子进程的记号界用例缺了 ADR 列出的单字强调与长说明图片（中）。**

- **核实：成立。** 验收列了四种，用例只有两种。
- **用例（`0ba43147`）：** `test_markdown_of_more_tokens_than_the_child_holds_is_refused_as_past_its_bounds` 加四种：一列 690000 行的表、一行 700000 格的表（R6-F02）、375000 个 `*a* `（150 万字）、498 张说明里有 1000 个 `*a*` 的图片（1497486 字），都回 `AST_LIMIT_EXCEEDED`。`test_the_tokens_are_counted_as_they_are_made`（界设为 50）加一张 1000 行的表、一行 1000 格的表，都在界以内几个记号就拒绝（列表里至多 50 个，原先写的是 53）。

**修复以前（`t007s11-r7/before/`，脚本 `t007s11-r7/run-r7.sh`）：** 在 `c77e7be6`（第 6 轮审到的代码，记录 `ba25edc6` 不改代码）的分离检出里，换上本轮的两个用例文件（`t007s11-r7/*.r6.py`，取自 `f581c7bc`），12 个失败、284 个通过，都以断言失败：
- 公式的三种（R6-F01）；
- 图片在文字后面的那篇在界上被拒绝（R6-F03）；
- 边做边计的六种：长表、多格的一行做完了也没拒绝，空标题、空列表项、引用里的引用、单字强调拒绝了但做出的记号多于 50 个（R6-F02、R6-F03）；
- 经子进程：690000 行的表回 `PARSER_CRASHED`（R6-F02）；长说明的图片照常转换了，没有拒绝（R6-F04 要的用例在旧代码上就不成立）。
一行 700000 格的表、单字强调经子进程在旧代码上已经拒绝。跑完两个文件改回，工作区干净。

**修复以后（`t007s11-r7/postfix-f581c7bc/`，分离检出，每步一个有内存上限的作用域，2026-12-19 06:25–06:28 UTC）：**
- 两个用例文件 296 个通过；`tests/unit` 与 `tests/contract` 2110 个通过；
- `mypy`（不带路径，145 个源文件）、`ruff check`、`ruff format --check`（147 个文件）通过；
- manifest（288 个文件）、reference（413）、db（31）三档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 探针（`probes.sh`，每次一个 3 GiB 上限的作用域）都回 `AST_LIMIT_EXCEEDED`：690000 行的表 2.1 秒、452 MB；700000 格的一行 0.3 秒、51 MB；150 万字的空引用 3.0 秒、352 MB；22000 行的表加 1050000 字的空列表项 2.1 秒、426 MB；150 万字的单字强调 2.3 秒、379 MB；表格加说明里有强调的图片 1.9 秒、357 MB；
- 跑完与探针跑完，工作区都干净。

**变异体（`t007s11-r7/judged-f581c7bc/`，`t007s11-r7/mutants-judged.py`）：** 照所有者 2026-12-18 的规则（只有断言失败算杀死），本片 13 个列表全部重判，共 129 个。未变异的一次 296 个全部通过；97 个以断言失败杀死，29 个改的是本轮替换掉的旧代码，套不上（NOT_APPLIED），3 个存活，都是第 6 轮列表里的：
- `HTML that ends within the TeX cut at too`（`_html_past` 的 `state.pos > close` 改成 `> start`）：拒掉的公式里开始、也在里面结束的 HTML，后面的 TeX 本该照写；变异后文字到这段 HTML 为止，后面的 TeX 被当 Markdown 读。用例里没有这种。
- `the table's cells not checked`（删掉整张表做完以后的格数检查）与 `the cell bound itself refused`（那里的 `>` 改成 `>=`）：补格子以前的检查对表体的每一行都做，不只是有多出格子的行，所以整张表的那次检查只在只有表头、没有表体行的表上轮得到。用例里过界的最后一格总是一行多出的格子。

补用例（`c165c83a` 改 ADR-064 的验收，`32e0e66f` 只改 Markdown 的用例文件，加 17 行、删 7 行，不改代码）：
- 公式用例加 `$<!-- 注 --> *强调*$ 后`：注释在里面结束，整段照原样是文字，星号不成为强调。
- 格数界的用例参数化成两种：原来那篇，过界的一格是一行多出的；先一张有多出格子的表、再一张六格只有表头的表，过界的一格是表头的，做完整张表才计。两种都是界设为 12 时照常转换，11 就拒绝。

提交以前，我在分离检出里把这三个变异体，连同逐行检查删掉、改成 `>=` 两个，在新用例上各跑一次，都以断言失败杀死。

**在 `32e0e66f` 上（`t007s11-r7/postfix-32e0e66f/`、`judged-32e0e66f/`，脚本 `run-r7b.sh`，2026-12-19 08:07–08:34 UTC）：**
- 两个用例文件 298 个通过；`tests/unit` 与 `tests/contract` 2112 个通过；
- `mypy`（145 个源文件）、`ruff check`、`ruff format --check`（147 个文件）通过；
- manifest（288 个文件）、reference（413）、db（31）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败；
- 第 6 轮的列表（22 个，`mutants-judged-r6.py`）重判：这个提交只改了 Markdown 的用例文件，别的列表靠来杀死变异体的用例都没变。未变异的一次 298 个全部通过，22 个都以断言失败杀死，原先存活的三个由新加的两种用例杀死；
- 跑完工作区干净。没有改代码，探针不重跑。

**ADR 的改正（`c165c83a`，只改 `docs/26_ADR.md` 与 MANIFEST）：**
- 第 4 条：`927c7351` 写的“全部做完以后再核对一次”与代码不符。新的计数每计一次都与界比较，做完的记号不会超过界，代码里也没有另一次核对。改成“每计一次都与界比较，所以做完的记号不会超过界，不另核对”。
- 验收：写进上面补的两种用例。
- 提交以前在工作区跑各档（`t007s11-r7/adrfix-checks/`，脚本 `adrfix-checks.sh`）：manifest（288 个文件）、reference（413）、design（50）、db（31）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败。

本轮手写的代码加 102 行、删 74 行，用例加 64 行、删 26 行（`git diff --numstat ba25edc6..f581c7bc`，不含 ADR 与 MANIFEST）；补用例的 `32e0e66f` 再加 17 行、删 7 行。

各文件的 SHA-256（`reports/runtime/` 下）：

```
e6428270e041e8caa5543332906a3ba1264b8a9aeed2ef717b93d0da2c53d0e7  t007-mutants/mutants-t007s11-r6.py
c8d936a3173b09ed3a7737c9506237cb81562e4f87dd1f0a57cff987d0e5df9d  t007s11-r6/r6-review.json
793af8d047b4f0fa3b9f16926007362941c6030f25346d042c52b3b7438bd7d9  t007s11-r6/t007s11-r6.sh
e4fea71af71a1d5cd9d71ae7fcb92b182e14f49e219592eb027d99c92651a2f0  t007s11-r7/adrfix-checks.sh
93ef0a148d4f1469af9d94e4ae929b3fef9df12bee71d59f555ccd0b4d5ceebb  t007s11-r7/mutants-judged-r6.py
ef1651608ef92aedbcf4ca8c0a6ecbb762a69e98457ff99a77c2cf408f189a6f  t007s11-r7/mutants-judged.py
8161d59082fba1f9d406bac0833ce80f149e5e2514d2ddbf54ee16f819ae6f72  t007s11-r7/postfix.sh
e112cdda55250f532e93a41c253d1a7f4eca154608dd2d01d73934c1ee6a6f83  t007s11-r7/probe-table.py
d000c7c682c47e8b2df72a6f4b08ac78252e9901214be8267d7cb9232ca7d19d  t007s11-r7/probes.sh
3865a75d38b12e787fe1ad43565c07a88317117251fba2a5e3c968c848f06d5f  t007s11-r7/run-r7.sh
01bb5112003f918ee254d397aad483827453dd5791940ea2174c4f6b0fb823e5  t007s11-r7/run-r7b.sh
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r7/run-r7.out
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r7/run-r7b.out
46b3873a8703880736f746d185f07fa7683780478b185006d5dc6dd6ded0722a  t007s11-r7/test_content_markdown.r6.py
dbaf69c9ebd3cd007387742ea4294d975424eff9a4da4435f3d28f9e23a52c45  t007s11-r7/test_content_sandbox.r6.py
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r7/adrfix-checks/contract-adr.out
b61c09a1c54045e9850ec9bef82baf9ba2e5700f1c1f89a6b03098414ffe319d  t007s11-r7/adrfix-checks/contract-adr.result
cd5bb22251c1a76ff98319eb2d544b197920fd127286df97ac7c59131017482b  t007s11-r7/adrfix-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r7/adrfix-checks/gen-docs.out
22509fafea7be813498ef48bcd517da89391ec6e4a94f7d058c5bedda7ba8fb8  t007s11-r7/adrfix-checks/gen-docs.result
8d26dc9827baf0f1030a3bc3475f18661bb1f7bb9b15190b00eb19bc0dfa5153  t007s11-r7/adrfix-checks/head.txt
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r7/adrfix-checks/verify-db.out
c708c94487bc19240a557d4598ad2eae907a03699ca1ebd9ca3ecc9d1636b040  t007s11-r7/adrfix-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s11-r7/adrfix-checks/verify-design.out
e88bbd45b7a03de7ccd9ff55b787d3ba18577e54f1f69244042e905635917c41  t007s11-r7/adrfix-checks/verify-design.result
8fa883371175fd58770ed374c0dc63aba53f35851f4064074e4bc491056054bf  t007s11-r7/adrfix-checks/verify-docs.out
dfdf240bc5a549526fab37deb719d205a30709ffc9cee73f81b22a07fecb3319  t007s11-r7/adrfix-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r7/adrfix-checks/verify-manifest.out
ec23992deffd4a12565193aea0e5fd4b4a0488e996f21711f972f483c873e40c  t007s11-r7/adrfix-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r7/adrfix-checks/verify-reference.out
4d441158faa0834f0b2bef438a4313ff7054439797e3eb2ddf6d53bee9d8a050  t007s11-r7/adrfix-checks/verify-reference.result
691f9fab64cdc8a9754c526763834bdd752c3594f174a2180c25e6e5b1ef3c3a  t007s11-r7/before/exits.txt
c6d2cd98bef68d8b22a86b1db79b4281145b6b858a24c1d4cabda5913288790c  t007s11-r7/before/head.txt
989c6a419baff52a9c0d779fa4610c757695991aab1e306f4fff826a4b2768fc  t007s11-r7/before/new-tests-old-code.out
cb4438b8d105692c93afbfa33570f181111dbfe597bf0a9625fb925d060779fe  t007s11-r7/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r7/before/status-after.txt
82a4a91ffc52b6dde2326fb9222559df6ddb1a69ba73dd569c3cef8b2d47883e  t007s11-r7/judged-32e0e66f/exit.txt
7159f4957d68247a545a086e5a0d991936d3dc558efd2b1a6d7047d16de411e6  t007s11-r7/judged-32e0e66f/mutants.log
f635beaa09e64ff7c5da0ea6fc78a8e0aa9d03d53b79b7f0dff79e28ca723eb5  t007s11-r7/judged-f581c7bc/exit.txt
0fead2818d787cf8aa277851ea05017346a3a21000394f38ae94b04094a01a06  t007s11-r7/judged-f581c7bc/mutants.log
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r7/postfix-32e0e66f/contract-adr.out
78b571c4444d605d1e9ceacb64a58743863b5373359d155e9f5d6742233f3204  t007s11-r7/postfix-32e0e66f/contract-adr.result
37ce125af0bd1858a7fd9e8310b2c9fe6845e30b48ea7e4f665bed7cee9aa607  t007s11-r7/postfix-32e0e66f/exits.txt
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r7/postfix-32e0e66f/format.out
d5a7297ca4e3b69336d2096a74fd0ab2dcd00b96c5a6558303e9065c0243e9b8  t007s11-r7/postfix-32e0e66f/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r7/postfix-32e0e66f/gen-docs.out
f83f34714cb193956893413b11976d92273f7f0c264073a4a454be8348f5df8b  t007s11-r7/postfix-32e0e66f/gen-docs.result
9001de9f17c48240d378864e14e100ba33ee79733c0e9a5c830dd37676623e85  t007s11-r7/postfix-32e0e66f/head.txt
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r7/postfix-32e0e66f/mypy.out
f47ad8988d8c9fb5936653cbb2e1c211dd6e5b82e0013bcc4fcc29b1d1f91716  t007s11-r7/postfix-32e0e66f/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r7/postfix-32e0e66f/ruff.out
9c575b4239bc3b72c2951566326407bc21df0375f1bf3ea59dccd135c8b2a05c  t007s11-r7/postfix-32e0e66f/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r7/postfix-32e0e66f/status-after.txt
8e9c5c1e28507944a5cf9435f84deae766dd4bee738fbb4b17982e4caae95b37  t007s11-r7/postfix-32e0e66f/two-files.out
bab4ca3a75b43b3ebb80266dfb197d761858e47e748ec216cc35fa6bfeb93482  t007s11-r7/postfix-32e0e66f/two-files.result
8e3e852c458faa0a0d48ed4c76eae436415193dcfde40ca5cc3d56b72240f258  t007s11-r7/postfix-32e0e66f/unit-contract.out
e6d84194f00bb09c040ba33387434e71f448514e559f89779e73bf932bd015a0  t007s11-r7/postfix-32e0e66f/unit-contract.result
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r7/postfix-32e0e66f/verify-db.out
c8f67a81c02782fda3b53f30745e1abd239303e01f0a242dd12e831bf693a196  t007s11-r7/postfix-32e0e66f/verify-db.result
afd7f01ce9ad85c1c297b3de6b0c8b0400b7eef208a10d1154ef09f232afc1a4  t007s11-r7/postfix-32e0e66f/verify-docs.out
e612c93aa01c2199aabb54db7940062e45c9af3ee2dd285fa4b40e73a3d36ea1  t007s11-r7/postfix-32e0e66f/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r7/postfix-32e0e66f/verify-manifest.out
c95b1d474fef9e74a030983ed0334aae3c4ea6aadd961f3ad3be90da802fc1ed  t007s11-r7/postfix-32e0e66f/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r7/postfix-32e0e66f/verify-reference.out
14c8868b86f29ec8e31e0c487f1789d8d33353b70fea545c9a025f719bd2a6f4  t007s11-r7/postfix-32e0e66f/verify-reference.result
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r7/postfix-f581c7bc/contract-adr.out
379b672951b92bb246e51d325d2fc61c0edbf377e1b56ca1b4897ad1c0cc5e9f  t007s11-r7/postfix-f581c7bc/contract-adr.result
707a299d27f3a709d2c27bbfff64180e5d805a2f8fb6e0846a3dd79189c3a63e  t007s11-r7/postfix-f581c7bc/exits.txt
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r7/postfix-f581c7bc/format.out
d04e3222fb6a6afd6c319aebd2ea670b24e3ad6d166307d991db6a170f19b24d  t007s11-r7/postfix-f581c7bc/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r7/postfix-f581c7bc/gen-docs.out
70c67d5b11cb4fb5c5056859ba85986a039263bd0e0dcda3062b9a9375beae2f  t007s11-r7/postfix-f581c7bc/gen-docs.result
7e663c693e98de1ef81c8d73c8c501b3f0edf87311f6169aa8f48bdb5c23918f  t007s11-r7/postfix-f581c7bc/head.txt
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r7/postfix-f581c7bc/mypy.out
f95d53036f2546189e62fef7521f0dc6ebe843ae1b3da648cb8269b092f3bf86  t007s11-r7/postfix-f581c7bc/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r7/postfix-f581c7bc/ruff.out
0eec07912525d687f28724b4842e4002da34fb4f3c64732a0eced51cc5e9d6b0  t007s11-r7/postfix-f581c7bc/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r7/postfix-f581c7bc/status-after-probes.txt
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r7/postfix-f581c7bc/status-after.txt
5889e68f075d3f4ab90d5c70a89b3fd6d8152ab18725deb836bc31b62bd5480a  t007s11-r7/postfix-f581c7bc/table-extra-700000.out
671798b31dbc5b1ddda850add77699f14b26ab600458b4c4fc889258fc4f3199  t007s11-r7/postfix-f581c7bc/table-extra-700000.result
82dc104578ee163d93c7373d3f5cb9adf0b5e6cb58e530b8038d8d1ca04dc89e  t007s11-r7/postfix-f581c7bc/table-rows-690000.out
68878f5741e89f3b913d0d7fa8866d82d06d451ca9ad54dd0ffcc86ad37424e1  t007s11-r7/postfix-f581c7bc/table-rows-690000.result
cc777b95509b0ec370e5a5a5e285d6d2adb7430d176a44863dd5be362bcd2596  t007s11-r7/postfix-f581c7bc/tokens-emphasis.out
e709539c34a863defb6934e75162553f2aa6c904143af6958bf66bf50e63af7b  t007s11-r7/postfix-f581c7bc/tokens-emphasis.result
579ed346c12ad3a7443f23df98dd5a94eb9bc302d93baac16a3525e8f563f27a  t007s11-r7/postfix-f581c7bc/tokens-empty-items-with-a-table.out
e1242e0bfee68ebca45d7d509fd26c2e643c7bad123ba6415463b9d150038e49  t007s11-r7/postfix-f581c7bc/tokens-empty-items-with-a-table.result
c6a2fc48b0825ef174e4237233f5627a024b9a196d30bbcb5fe42af430aaa100  t007s11-r7/postfix-f581c7bc/tokens-image-with-a-table.out
9387434219d9a3916e3025cdec9aa605bc1e738515aec29215a8130054f38966  t007s11-r7/postfix-f581c7bc/tokens-image-with-a-table.result
2e560222f50c4970d42a03d65fb6160cb95a0416e701e58d7d5a3649fa64d46a  t007s11-r7/postfix-f581c7bc/tokens-quotes.out
07a834bd165d38d728068959f8eb4aae1e955089b9a13e06f93d8f491e5cc6e1  t007s11-r7/postfix-f581c7bc/tokens-quotes.result
059b59ef2417056d632e1a3aa287de5965fac1df744368066c3e203a77ea9ad5  t007s11-r7/postfix-f581c7bc/two-files.out
32479c752251f9304e4427f64a22436349d01bf128e0cf765a074ccec94ce773  t007s11-r7/postfix-f581c7bc/two-files.result
bfaab16a34f80d6679c6fd570d547eed2f4e79144c885e1395334f019b001766  t007s11-r7/postfix-f581c7bc/unit-contract.out
a82516d5ca8867a1485d67a92126e42c88425b23da2f088248b5448917e8ed89  t007s11-r7/postfix-f581c7bc/unit-contract.result
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r7/postfix-f581c7bc/verify-db.out
cf27977237a3874af06e17dc5ec7e6c8f22b33fae630d38e46ac6ec126e51f57  t007s11-r7/postfix-f581c7bc/verify-db.result
fc3d17f72f0787eadf7b129b5f26dbc3fdd77c10545a5985da340a34647c903c  t007s11-r7/postfix-f581c7bc/verify-docs.out
5312174907d818d3d761e85b39aad619c2756ce9f1838a9435141666db6f12c0  t007s11-r7/postfix-f581c7bc/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r7/postfix-f581c7bc/verify-manifest.out
9aa0ba219e503d42320e307de93ac3249532e45986f82b07e4ed0e85eb808ce2  t007s11-r7/postfix-f581c7bc/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r7/postfix-f581c7bc/verify-reference.out
4e1e7073a863d8ff0345dc6350601b93439996c0f84c81918d677af3d1f961e1  t007s11-r7/postfix-f581c7bc/verify-reference.result
4159f96e850dec532f1f89ebe149a0b118e39e2d2b272d7bd9fbcd980a121998  t007s11-r7/probe-c77e7be6/exits.txt
7cc53e2d4ec2d8d8d0307b5cfa45c6d7c3d2bbd330d408a12ebbb90c6343a5a0  t007s11-r7/probe-c77e7be6/head.txt
73a65a97fe80ce5adc37420503ba2d26f5c5131c3e845514e9238ae4a02fa577  t007s11-r7/probe-c77e7be6/table-extra-700000.out
3fe14d6fd753ed9d1640218e5870eb07249990a94dc59aacfbedd8bc2d17042e  t007s11-r7/probe-c77e7be6/table-extra-700000.result
559f272101a609a6fe9ffcca0e228cbb94660bae1cdb3ac2c71c42fed2c189d0  t007s11-r7/probe-c77e7be6/table-rows-690000.out
d0e93add837c307646e27da3cada9076a8f1c8ab047aff03c43be221bce79f1e  t007s11-r7/probe-c77e7be6/table-rows-690000.result
```

## 审核第 7 轮：1 高 1 中 1 低；都成立，已修（2026-12-19）

审核范围 `7945d9fd..a05c4517`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r7/r7-review.json`，启动脚本 `t007s11-r7/t007s11-r7.sh`）。审核环境是 Python 3.14.4 与 markdown-it-py 3.0.0；我在锁定的 Python 3.12 与 4.3.0 上逐条复现。高、中级意见七轮依次是 5、6、3、4、3、4、2 条，本轮减少，继续审第 8 轮。第 8 轮是规则的上限，之后不论结果如何，都只对修复差异做一次收口复核。

**R7-F01｜公式仍能拆开同一段里的 HTML 标签，属性里的图片语法成了真图片（高）。**
- **核实：在锁定的 4.3.0 上复现（`t007s11-r8/repro-r7.py`，`repro-r7-a05c4517.out`）。** `路径 $HOME。<span title="US$，![图](https://e.org/p.png)">正文</span>`：属性里的 `$` 是合法的结束符，TeX 里没有 `</script` 或 `<!--`，`_math` 直接把它当作公式，不找原始 HTML（第 6 轮的 `_html_past` 只用在不成立的公式上）。标签的后半截被当 Markdown 读，渲染出真的 `<img>`，块是段落、图片、段落。`$$` 的写法同样如此，还多出一个数学块。
- **修复（`54f2779a` 改 ADR-064 第 1 条，`45e7000c` 改代码）：** 每个候选的公式都先找原始 HTML：有一段从两个 `$`（或 `$$`）之间开始、越过结尾的 `$` 才结束的，这里没有公式，不论 TeX 是什么。文字到那段 HTML 开始的地方为止，HTML 照（1）整段是文字，结尾的 `$` 在它里面。在 TeX 里面结束的标签照旧是 TeX。
- **修复以后（`repro-r7-45e7000c.out`）：** 两种写法都是一段照原样的文字，没有 `<img>`。
- **用例：** `test_math_between_dollars_is_a_formula_its_tex_as_written` 加三种：
  - 上面那段；
  - 同样的标签在 `$$` 之间、后面还有 `$x$`（公式照常）；
  - `$x <b>$ 后`：标签在结尾的 `$` 前面正好结束，仍是公式，TeX 是 `x <b>`。

**R7-F02｜表体多出的格子，记号少计也能通过现有的界用例（中）。**
- **核实：在锁定的版本上复现（同一脚本）。** `|a|\n|-|\n|x|x` 做出 22 个记号，`env["made"]` 也是 22。把多出格子的记号在内存里改成每格只计 1 个，只计到 20，界设为 21 时照样放行。现有精确计数的两篇都没有多出的格子，1000 格的用例只看过了 50 就拒绝，700000 格的那篇先碰到格数界。
- **用例（`45e7000c`）：** `test_the_tokens_the_parser_makes_are_counted_up_to_their_bound` 加上这篇（22 个记号，一张表）：界等于 22 时照常转换，21 就拒绝，`env["made"]` 等于解析出的全部记号。

**R7-F03｜接近格数界的表格，注释里的字数多写了一个（低）。**
- **核实：成立。** 按表达式求值是 440041 字。
- **修复（`45e7000c`）：** `tests/security/test_content_sandbox.py` 的注释改成 440,041，样本与断言不变。

**解析的代价：** 现在每个公式都要找一次原始 HTML。`t007s11-r8/probe-formulas.py` 在进程里测了三种很多公式的段落（`probe-formulas-45e7000c.out`），都是线性的：
- 50000 个像标签的 `$x<i title="a$ `，750008 字，0.22 秒；
- 100000 个 `$a<b$ `，600008 字，0.43 秒；
- 50000 个被拒的 `$a<!--b$ `，第一个注释到结尾的 `-->` 整段是文字，450008 字，0.04 秒。

**修复以前（`t007s11-r8/before/`，脚本 `t007s11-r8/run-r8.sh`）：** 在 `a05c4517`（第 7 轮审到的代码，那个记录提交不改代码）的分离检出里，换上本轮的两个用例文件（`t007s11-r8/*.r7.py`，取自 `45e7000c`），2 个失败、300 个通过，都以断言失败，都是 R7-F01 的：
- `a tag begun in a formula, ended past its closing dollar`；
- `the tag between double dollars`。

`$x <b>$ 后` 与 R7-F02 的 22 个记号在旧代码上就成立（用例的缺口），它们的作用由变异体说明。跑完两个文件改回，工作区干净。

**修复以后（`t007s11-r8/postfix-45e7000c/`，分离检出，每步一个有内存上限的作用域，2026-12-19 10:24–10:26 UTC）：**
- 两个用例文件 302 个通过；`tests/unit` 与 `tests/contract` 2116 个通过；
- `mypy`（不带路径，145 个源文件）、`ruff check`、`ruff format --check`（147 个文件）通过；
- manifest（288 个文件）、reference（413）、db（31）三档 PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；
- docs 档只有已知的 1 个失败（`test_checkpoints_and_agent_state`：分支的授权文件与现在的 main 不同，要先合入 main；与本片无关）；
- 跑完工作区干净。

**变异体（`t007s11-r8/judged-45e7000c/`，`t007s11-r8/mutants-judged.py`，2026-12-19 10:26–12:02 UTC）：** 照所有者 2026-12-18 的规则（只有断言失败算杀死），本片 14 个列表全部重判，共 136 个。未变异的一次 302 个全部通过；103 个以断言失败杀死，33 个改的是后来替换掉的旧代码，套不上（NOT_APPLIED），没有存活、出错或无法判定的。
- 本轮列表（`mutants-t007s11-r7.py`）的 7 个都杀死：
  - 不为公式找越过结尾 `$` 的 HTML：由 `a tag begun in a formula, ended past its closing dollar` 杀死；
  - 在结尾 `$` 处结束的 HTML 也当作越过：由 `a tag ended at the closing dollar: TeX` 杀死；
  - 多出的格子每格计 1 个、计 4 个：都由 `a row's cell past its header's` 杀死；
  - 第 6 轮三个的移植（空白 TeX、结束脚本的字样、不找 HTML）：都杀死。
- 比第 6 轮多出 4 个套不上的，都在本轮改写的那一行上。第 6 轮的三个已由本轮列表移植。第 4 轮的 `a formula not taken: its dollars open again` 以前没有移植，补在 `mutants-t007s11-r7-ports.py`（`judged-r7p-45e7000c/`，`mutants-judged-r7p.py`）：未变异的一次 302 个全部通过，它由 `a formula not read: its closing dollars open nothing` 以断言杀死。

**合同（`54f2779a`）：**
- ADR-064 第 1 条（3）：越过结尾 `$` 的原始 HTML 让任何公式都不成立，在 TeX 里面结束的标签是 TeX。
- 验收：写进本轮的用例。
- docs/29 第四十六批同步，并更新 MANIFEST。
- 提交以前在工作区跑各档（`t007s11-r8/adr-checks/`，脚本 `adr-checks.sh`）：manifest（288 个文件）、reference（413）、design（50）、db（31）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败。

本轮手写的代码加 12 行、删 10 行，用例加 15 行、删 4 行（`git diff --numstat a05c4517..45e7000c`，不含 ADR、docs/29 与 MANIFEST）。

各文件的 SHA-256（`reports/runtime/` 下）：

```
071d8138b587c7f3b2dd242f141920bdc23de55c91f13f6edb617679fbeba423  t007s11-r7/r7-review.json
04898502100b615aba3d184194eee7ebf79399f59d34ee573c5be0f2f1047856  t007s11-r7/t007s11-r7.sh
05d866d765f0ff3e8b524517767b07eda62dbc8e85837aa54949a6e4d831a97b  t007-mutants/mutants-t007s11-r7.py
275d9e83d306b866757d568bfd7d6baee726ac96a226d7a82cfe96aa024ddd2d  t007-mutants/mutants-t007s11-r7-ports.py
de5b62fb548a788d9320e1105654d102b13d7ebe408e2ee8ccad412bd8e416b4  t007s11-r8/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r8/adr-checks/contract-adr.out
057f69c05c4399ae8939472923b02cb5664b9965c252789f3f3070a5022c0fcd  t007s11-r8/adr-checks/contract-adr.result
504665eb87d21888925d2c351dda3e2d11ec3fb779e75eb0000c49b8b3482390  t007s11-r8/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r8/adr-checks/gen-docs.out
040563224eedfad2d7038fbb8d258e7ca299cc7e248058ec1331e4b454709bdf  t007s11-r8/adr-checks/gen-docs.result
fe429fae659a5cc5b25112ddbe26b2f9f5ddf8f67e9ec750b630a61851e8ff2b  t007s11-r8/adr-checks/head.txt
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r8/adr-checks/verify-db.out
0b84bb1e3178947e406d8cf488b9975f79c776c0e53dedc44c2dd2359c13f02b  t007s11-r8/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s11-r8/adr-checks/verify-design.out
c26781af9b73cb3da1dffeded9641ffa2f0101c78aed4b5d319514df4448b2dd  t007s11-r8/adr-checks/verify-design.result
820bbfe1eaaa03764ca3a5c654bdbb0c5bc921c83dbb12abade43977b3ec4439  t007s11-r8/adr-checks/verify-docs.out
4d4425701570bfc671bdb91a4250eadfa4c677d3c33246daba73689df3aaa799  t007s11-r8/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r8/adr-checks/verify-manifest.out
84c390de37472b39616c077ad17b0cedaf2df3b3478cce252cb41fc52c998d05  t007s11-r8/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r8/adr-checks/verify-reference.out
f27b886ef59154db149bad08c86404e44634b47ba3a928ee7d0bdccf999cb12f  t007s11-r8/adr-checks/verify-reference.result
d11c0975dbc09a3c730201f801013363d8b0bec123d4d74c65893869a8c1f5cb  t007s11-r8/before/exits.txt
d8868c930642573c97250a62e26964e654307580ed6fad9ea9f0fcc70f96374e  t007s11-r8/before/head.txt
364d123eea57c2c7dcdf59305dc23df481534fe13b5781d6101ebb982d52c82f  t007s11-r8/before/new-tests-old-code.out
079723499b052ada6af3697d18f56ad383295a3a0bcc4d53a4a59f98c62f995f  t007s11-r8/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r8/before/status-after.txt
82a4a91ffc52b6dde2326fb9222559df6ddb1a69ba73dd569c3cef8b2d47883e  t007s11-r8/judged-45e7000c/exit.txt
5ce9f8cf3c76a55a557693edfeeebb01fbbf6449764df59a279b88750dce7307  t007s11-r8/judged-45e7000c/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r8/judged-45e7000c/status-after.txt
5191c2c5012d24f4ea872010bdaed03d5dc9359066bed931bf14c105ed93c37d  t007s11-r8/judged-r7p-45e7000c/mutants.log
2831ffddc9a24f047228af3c71ff5e146d55143569e1cd9571650f4f32a10f99  t007s11-r8/mutants-judged-r7p.py
20f53a90839e0a122684a7d671962aa17bb933e7e40e22953d304d3a99de7c92  t007s11-r8/mutants-judged.py
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r8/postfix-45e7000c/contract-adr.out
38ba73d2b1279add51c2a13954dfc693c9c9c8809f0e5299b9334ddc89d3aa78  t007s11-r8/postfix-45e7000c/contract-adr.result
d904a1cefd495f6812e0e10db6f46f671d7e840473d274b8f02aef4824492953  t007s11-r8/postfix-45e7000c/exits.txt
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r8/postfix-45e7000c/format.out
7611022371fe02dd75ed92cc9c1993ae1317b0bd2cf566e919412bccadd41e5a  t007s11-r8/postfix-45e7000c/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r8/postfix-45e7000c/gen-docs.out
481a1ee8dd234e1e0fad1ae6a56915abd6e564a0a91e952d248b8e391a759ea7  t007s11-r8/postfix-45e7000c/gen-docs.result
f7ef5a88b231b79269136e09face3d9495b471883f672d08e21cf6d0a6c27e1d  t007s11-r8/postfix-45e7000c/head.txt
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r8/postfix-45e7000c/mypy.out
feb1c168ed919a3ff7e93ec01c175f0681cc7bff55d2b82f16657be65e6ff11b  t007s11-r8/postfix-45e7000c/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r8/postfix-45e7000c/ruff.out
83ce1c2c0de1b782e2a95b8eb4d62ad520a71b3ce9de81e782407b9a213c6fc8  t007s11-r8/postfix-45e7000c/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r8/postfix-45e7000c/status-after.txt
ca9386d42d5a36c62a09e968aa5ad602d88c64970ac11ab21b093561f577b64a  t007s11-r8/postfix-45e7000c/two-files.out
6d5773e12ec697c1310166041aeb5d6fb8da302e207b368599667ef7fcccdfe2  t007s11-r8/postfix-45e7000c/two-files.result
2252a429b9754d9ba8f96208a2ad3554265ec6747dee7f6853bded81fc3d4c45  t007s11-r8/postfix-45e7000c/unit-contract.out
c6ee70b6d5b6c1c65b6ae4fa314b8d293d54fa8f17e4cc3a254a3e38b8e70b5c  t007s11-r8/postfix-45e7000c/unit-contract.result
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r8/postfix-45e7000c/verify-db.out
c8f67a81c02782fda3b53f30745e1abd239303e01f0a242dd12e831bf693a196  t007s11-r8/postfix-45e7000c/verify-db.result
bdbb9e20b10af92babab0dfe64a4bae406284dd194ff35b48a0c66d2eaac76d5  t007s11-r8/postfix-45e7000c/verify-docs.out
5e3ef5dfd00b941ca3f83f46994c9564603f67e80711b4b15b8ae578db5e6d10  t007s11-r8/postfix-45e7000c/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r8/postfix-45e7000c/verify-manifest.out
7f0fbe79d9349b652f6e279a36bb4c1f43361cf078561b75550cd782b1158d3a  t007s11-r8/postfix-45e7000c/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r8/postfix-45e7000c/verify-reference.out
2608b4b792643b0d42e9454771b5d8fad5ae692fa9119dc3d4543d957bacfd97  t007s11-r8/postfix-45e7000c/verify-reference.result
8b17fdb7471b02b66fcd48a4f5773deac991d41c9ae7324ca3e287ac60f64a43  t007s11-r8/postfix.sh
a2e528bc463283267aa2deab96891da057be310fccdb06e9006ca776d7879209  t007s11-r8/probe-formulas-45e7000c.out
9b7453f81549f2449df52b5543257f121062ed01c615c691caba61664a4e40b7  t007s11-r8/probe-formulas.py
2630741a642552524c03bf1cf22fcfe22011a90f4c4b6fad32fc9889beeef3ae  t007s11-r8/repro-r7-45e7000c.out
7de6fe28bfb0fb54bf682c3a37db860547a63917621d65fc1a40d5ecad15bf00  t007s11-r8/repro-r7-a05c4517.out
e825977add13e37b9f52ac33af873097ac283f2b9e2c5ea2df30e9c644ebb5d6  t007s11-r8/repro-r7.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r8/run-r8.out
1525f98adbd05401d4544c5fcfdcd0fe8f5a77254f91c02cb742d43d5153752b  t007s11-r8/run-r8.sh
1c30f201c0a261fde7e7090d275f9c61d23a3d549a1733321bda30772153d003  t007s11-r8/test_content_markdown.r7.py
71ee1f10016cd471667f763499fe8e7216e2e55bb5aed5f79e5ceb68cab02969  t007s11-r8/test_content_sandbox.r7.py
```

## 审核第 8 轮：0 高 2 中；都成立，已修（2026-12-19）

审核范围 `7945d9fd..7bdc8a43`，模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r9/r8-review.json`，启动脚本 `t007s11-r8/t007s11-r8.sh`）。审核环境是 Python 3.14.4 与 markdown-it-py 3.0.0；我在锁定的 Python 3.12.14 与 4.3.0 上逐条复现（`t007s11-r9/repro-r8.py`，`repro-r8-7bdc8a43.out`）。高、中级意见八轮依次是 5、6、3、4、3、4、2、2 条。第 8 轮是规则的上限：这两条修好以后，只对修复差异做一次收口复核。

**R8-F01｜公式里先有一个完整的标签，后面越过结尾 `$` 的标签就没有用例护着（中）。**
- **核实：在锁定的 4.3.0 上复现。** `_html_past` 找到一个在 TeX 里结束的完整标签以后，要从它后面接着找。把这一步改成直接返回 -1（找到第一个完整标签就停），现有公式用例都还通过；`路径 $HOME。<b>标题</b><span title="US$，![图](https://e.org/p.png)">后` 却成了公式加一张真的 `<img>`。不改时这一段照原样是文字。
- **用例（`7d152df6`）：** `test_math_between_dollars_is_a_formula_its_tex_as_written` 加上这一段：一段照原样的文字，没有标记。

**R8-F02｜格数界的用例只看错误码，看不出多出的格子是在拒绝以前还是以后加上的（中）。**
- **核实：在锁定的版本上复现。** 把逐行的格数检查挪到加上多出的格子以后，两种过界的文档仍然以 `AST_LIMIT_EXCEEDED` 拒绝；“过界的一格是一行多出的”那篇，拒绝时已经做出 12 格、56 个记号，不改时是 10 格、50 个记号。记号界的那个用例限的是 `TOKENS_MAX`，也分不出来。
- **用例（`7d152df6`）：** `test_tables_with_more_cells_in_all_than_an_answer_holds_are_refused_as_they_are_parsed` 另把块的一步单独跑进用例自己的列表，数拒绝时列表里的格子：一行多出的那篇是 10 格（那一行多出的 2 格还没有加上），只有表头的那篇是 12 格（表格规则做完整张表以后才计）。

**附带的建议（复杂度）：** 审核在 3.0.0 上量到 `$` 之间重复的 `a<?` 随次数平方增长。在锁定的 4.3.0 上同一个探针是线性的：重复 1000、2000、4000、8000、16000 次，分别用 0.000、0.001、0.001、0.002、0.004 秒（`repro-r8-7bdc8a43.out`）。锁定的版本没有这个退化。

**合同（`32fb2f77`，只改 `docs/26_ADR.md` 与 MANIFEST）：** ADR-064 的验收写进这两种用例。提交以前在工作区跑各档（`t007s11-r9/adr-checks/`，脚本 `adr-checks.sh`）：manifest（288 个文件）、reference（413）、design（50）、db（31）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败。

**修复以前（`t007s11-r9/before/`，脚本 `run-r9.sh`）：** 在 `7bdc8a43` 的分离检出里换上本轮的 Markdown 用例文件（`test_content_markdown.r8.py`，取自 `7d152df6`），117 个都通过：本轮只补用例，代码本来就对，用例的作用由变异体说明。跑完改回，工作区干净。

**修复以后（`t007s11-r9/postfix-7d152df6/`，分离检出，每步一个有内存上限的作用域，2026-12-19 12:45–12:48 UTC）：**
- 两个用例文件 303 个通过；`tests/unit` 与 `tests/contract` 2117 个通过；
- `mypy`（145 个源文件）、`ruff check`、`ruff format --check`（147 个文件）通过；
- manifest（288 个文件）、reference（413）、db（31）PASS，`gen_docs.py --check` 一致，`check_contract_adr.py` 通过；docs 档只有已知的 1 个失败；
- 跑完工作区干净。

**变异体（`t007s11-r9/judged-7d152df6/`，`t007s11-r9/mutants-judged.py`）：** 本轮的列表（`mutants-t007s11-r8.py`，就是审核说的两个）照所有者 2026-12-18 的规则判定；这一轮没有改代码，别的列表照 `t007s11-r8/judged-45e7000c` 的判定。未变异的一次 303 个全部通过，两个都以断言失败杀死：
- 找到第一个完整标签就停：由 `a whole tag in the TeX, then one ended past its closing dollar` 杀死；
- 加上多出的格子以后才检查：由 `the last cell one past its row's header's` 杀死。

提交用例以前，我在分离检出里把这两个变异体在新用例上各跑一次，都以断言失败杀死。

本轮手写的用例加 21 行、删 6 行（`git diff --numstat 7bdc8a43..7d152df6`，不含 ADR 与 MANIFEST），没有改代码。

各文件的 SHA-256（`reports/runtime/` 下）：

```
7bd76995fe8fcaf7ac2b304f7a6e45fbb0eb27b5407d9b568e8a1769bf015121  t007s11-r9/r8-review.json
71c28f75e12e567275047c52a32b1eed91cb1ff637bd8d126bddd02374c7c354  t007s11-r8/t007s11-r8.sh
2e2e03e63bb339864e1998306acf69bb61ee6f5241c3aa43debfb0efa1d4c051  t007-mutants/mutants-t007s11-r8.py
9a84c158bd0509ef2767a26124080c5831784cf3cf46428d2a44db874e61870a  t007s11-r9/adr-checks.sh
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r9/adr-checks/contract-adr.out
59aab36591db4d5f3895389866418921250a357ba0dd4c32c6ea357f70516b8e  t007s11-r9/adr-checks/contract-adr.result
ee4650938cf56b28321cb53a847b2feb02921b66fd53ae5fe34fa141a82455e3  t007s11-r9/adr-checks/exits.txt
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r9/adr-checks/gen-docs.out
8dee04c9959afd6bbddc300af1fbd3d3977aa8aad0b5cef2c478094ebbab7e59  t007s11-r9/adr-checks/gen-docs.result
c8de0ec33d3d09b6c9d77deecc725edb8886f53c5f685515dff35ca4df5705d4  t007s11-r9/adr-checks/head.txt
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r9/adr-checks/verify-db.out
623b1bf546146774ee9972cd7d7a2bc9d327e38b3999a19909da6c2e8d488fd5  t007s11-r9/adr-checks/verify-db.result
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  t007s11-r9/adr-checks/verify-design.out
a32052ed48cf3b7e9cb33cc0c610c380c7c0f44572d1d46e845a67c09ddd2113  t007s11-r9/adr-checks/verify-design.result
f666ba43deed4fd0c792762471844a34673aade3957a0996cf4b5baa7c111c2d  t007s11-r9/adr-checks/verify-docs.out
32656af7d3f0f1cbdda46b7a4418697155569ff2be653407d9a4a32f1a0fcc81  t007s11-r9/adr-checks/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r9/adr-checks/verify-manifest.out
f07e7a0f13f806514b2deb141e8a4c242ae89baaad6169fb8cb67f1bf94a5531  t007s11-r9/adr-checks/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r9/adr-checks/verify-reference.out
fe6dd8744dc84282e01d891fe34b316015eef82e5a8a3578b6cc9566b3e2692a  t007s11-r9/adr-checks/verify-reference.result
4fe6b52c8cb124ae1553d6471ad46af82e3687a1e033acbf90bfe68654c05e33  t007s11-r9/before/exits.txt
12b412adefe225ebea3e170c1ee29d8513c7e612f1be90bd3aac870157708f53  t007s11-r9/before/head.txt
993cb5e6f31c6c63ec67c8efe60b9511df04f5d921a87e117f8d66465ba271bf  t007s11-r9/before/new-tests-old-code.out
f98100e7a9b8083d30d2e46b948547d07a90829a2c8da839a5a3b6c02ddf7a8b  t007s11-r9/before/new-tests-old-code.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r9/before/status-after.txt
82a4a91ffc52b6dde2326fb9222559df6ddb1a69ba73dd569c3cef8b2d47883e  t007s11-r9/judged-7d152df6/exit.txt
4e08ef5a15cfafac9dd0279e78c701c7ebd2a206fc56dcd2005c58ae782e9f12  t007s11-r9/judged-7d152df6/mutants.log
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r9/judged-7d152df6/status-after.txt
9774416378fe5577261fe23072383208d0660ed22a600417d30a1ed119ed65c1  t007s11-r9/mutants-judged.py
6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b  t007s11-r9/postfix-7d152df6/contract-adr.out
a5782d5d4aaaeb362d2d1081ab027f8d6c9a156599641ab30b1a7eb4d0e508f6  t007s11-r9/postfix-7d152df6/contract-adr.result
e8241f732a9b4192a7157e0930523e7cfa6a991da10beffcfc65dc199766cabb  t007s11-r9/postfix-7d152df6/exits.txt
e65898e2baba2c4f040a1dd77e92e960c83c8dd19b461f5ee55dcb165bf49ab8  t007s11-r9/postfix-7d152df6/format.out
2921d97328582bf5a56d7301e6e4383c55a030fa3487f343eea672806d06de68  t007s11-r9/postfix-7d152df6/format.result
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  t007s11-r9/postfix-7d152df6/gen-docs.out
9826ad57e8fab213d82e845f5a7464902f4c4fc2e9d1d6cddcb9a58dfb95116c  t007s11-r9/postfix-7d152df6/gen-docs.result
c2382af5cbe59d4be5b61877ee1e2bc0cb6ca948ebb213645103d09aa2c07981  t007s11-r9/postfix-7d152df6/head.txt
44c87c1dbb99f09198aa9ef2494752b85e61794ec703cc093bfc70f38a4858ad  t007s11-r9/postfix-7d152df6/mypy.out
cf423f7e4bd18715099aef702930323918124c55d764cfb57264c1cdb46b77c4  t007s11-r9/postfix-7d152df6/mypy.result
82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18  t007s11-r9/postfix-7d152df6/ruff.out
43f9fb45ff7cd2874d1b4a742d42f00b42145cba20b2e0f4312e97e709e74df0  t007s11-r9/postfix-7d152df6/ruff.result
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r9/postfix-7d152df6/status-after.txt
a360bf3d283c376a78376128367f000080c73329ebd1993d4e0fe88647e07616  t007s11-r9/postfix-7d152df6/two-files.out
970dd7defb06e4ef1ff2f6a1a74a932da7718510aceadf6525dd9cf9f72cb656  t007s11-r9/postfix-7d152df6/two-files.result
e18394e23abf8f6818d940bd7061dc499a4285fd1600ee5cdb6856f4c289e9f5  t007s11-r9/postfix-7d152df6/unit-contract.out
c0cd3e8e7e68475e193256f2a3e93e88a4177ba225cc0b852afa4393df59a3f6  t007s11-r9/postfix-7d152df6/unit-contract.result
68cd24b7cfa586070d43cdf0f89e34b287886247c3b65ea17b444473c1d83d92  t007s11-r9/postfix-7d152df6/verify-db.out
f3c877df452b4f047198d5209a3e8c3b4c12414507d97490f4f79543e0aa9055  t007s11-r9/postfix-7d152df6/verify-db.result
354611fcd8c07c6a2bde8738a328538b16daa79bdac96c3461aaca3961e17b69  t007s11-r9/postfix-7d152df6/verify-docs.out
fdd0b1f4e06b2f34ebefeb2b6912fe5117a76fb2fc461378fb863879c519b0bf  t007s11-r9/postfix-7d152df6/verify-docs.result
8604b60860d08f72ecd591c79c2f5a6ec7c041be9a77f196bfbf9148cc13598c  t007s11-r9/postfix-7d152df6/verify-manifest.out
337f2af4f01b18031396ecb9a24c01fee0c7e35ef4478cb8fe7655118bce7e60  t007s11-r9/postfix-7d152df6/verify-manifest.result
2ddc7694a6696e2f2ca25956dde77a1c4c2df8751218190aaef5ebe321087730  t007s11-r9/postfix-7d152df6/verify-reference.out
0dfd7a36ca007933f5685143b4e307922a28c369c53bcd0dd1a97f60fee517c9  t007s11-r9/postfix-7d152df6/verify-reference.result
8d7fed9e2e073ce882d2adc1cd5f7fc1512c0083dbf54cecb464ddf0127ff14c  t007s11-r9/postfix.sh
2c74cb3945ce5e2625d7c9a6ea8553b722c0583e7e88ed5b120a76938a09ddb8  t007s11-r9/r8-codex.log
1b1d6f431c89bc13ad8362f47274a5e0df0ba2712574d615a10c79680d857c95  t007s11-r9/r8-meta.txt
3b25d12998258c2b615c9765c4bce5c98657fc67ea835b9144d9eb86abb48340  t007s11-r9/r8-prompt.md
7bd76995fe8fcaf7ac2b304f7a6e45fbb0eb27b5407d9b568e8a1769bf015121  t007s11-r9/r8-review.json
98513a35bf21afa2fbc28217cd7f34be10e5af39524f5ffd20c8c5fdf6bec548  t007s11-r9/repro-r8-7bdc8a43.out
9f84197751806706a98fc65da1b5725e1a13e483401a0e47afc241f770d64cc4  t007s11-r9/repro-r8.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  t007s11-r9/run-r9.out
f9ba1bbee6c6e9bcf84b47df873566a00239a4603ad719867d38ca5ce78c4dba  t007s11-r9/run-r9.sh
b1bbd07789a9597114c3809fcd504ae96df33908cc3e0e684496fa8c395b2c6c  t007s11-r9/test_content_markdown.r8.py
```

## 收口复核：通过（2026-12-19）

第 8 轮是规则的上限，只对它的修复差异做一次收口复核：范围 `7bdc8a43..4e36c1fa`（合同 `32fb2f77`、用例 `7d152df6`、审核记录 `4e36c1fa`），模型 gpt-6.3-astra，推理强度 xhigh（`reports/runtime/t007s11-r9/closing-review.json`，启动脚本 `t007s11-r9/t007s11-closing.sh`）。结论 `pass`：0 高 0 中 0 低，没有附带建议。复核说 R8-F01、R8-F02 新加的断言都能识别审核点名的回归，ADR-064 的验收与用例一致，MANIFEST 的摘要相符，修复范围内没有新的高、中级缺陷；没有核验的是 `reports/runtime` 下的原始证据、锁定环境里的复跑与这段差异以外的代码。

第 11 片的审核到此结束。它与第 7–10、12–14 片一起，等第 6 片的结论以后合进交付分支，最终版合入第 12–14 片以后再做回归。

各文件的 SHA-256（`reports/runtime/` 下）：

```
40cf3e417856e901d1728e2971b5fdb1500bf3bbb25a3d6c82f26a70fc7aa668  t007s11-r9/closing-review.json
ef7da8d16d1d93f305d9182851d6a84c28636d59e5a9b8a49e579cda000030f5  t007s11-r9/closing-prompt.md
3205a5293a6bd48d135a4e5f91780a771b78948b6184b1f37d2827eac0f80e7a  t007s11-r9/closing-codex.log
36d9784059ca9391e70e4821fdd31d9f916ce1b5f7232229f082d5d64cbe9f28  t007s11-r9/closing-meta.txt
29ee8ea7624774debe63e7efe4fc68875d7379dec3e7a1d54cba103e2d1b0307  t007s11-r9/t007s11-closing.sh
83461db30017bf485d00860ddf8f0be1feb995f5a893cbd80a52ce35d8ce4b60  t007s11-r9/review-closing.out
```
