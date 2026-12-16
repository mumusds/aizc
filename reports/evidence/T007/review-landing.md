# T007 第 1–5 片的交付分支：合并与冲突解决的记录

T007 第 1–5 片（ADR-054 至 058）各自叠在前一片原来的头上，几片的修复分支各自从本片的头开出，所以要交付就得把它们合到一起。2026-12-16 所有者合并 #114 以后，我按建议执行：把第 1–5 片连同它们通过审核的修复分支合成一个交付分支，用一个 PR 交人合并，因为它改 `docs/26_ADR.md`。交付分支就是第 5 片的修复分支 `agent/T007-extract-job-fix`，没有新开分支。合并前它的头是 `a65fe12d`，即第 5 片修复第 2 轮通过时的记录。

## 合进来的分支与各自的审核结论

| 合并提交 | 合进来的 | 那一边的审核结论（记录） |
|---|---|---|
| `6fc15f4e` | `agent/T007-ast-fix`（`bb597467`） | 第 1 片收口复核没有通过。修复分支审了 4 轮（中级 2、1、1、2），收口复核通过（`review-1.md` 文末）。 |
| `3e1aca09` | `agent/T007-sandbox-fix2`（`a21f639e`，第一个修复单元在其中） | 第 2 片收口复核没有通过，第一个修复单元的收口复核也没有通过。第二个修复单元审了 3 轮，收口复核通过（`review-2.md` 文末）。 |
| `2a649da6` | `agent/T007-extract-fix`（`da014bc9`） | 第 3 片收口复核没有通过。修复分支审了 5 轮，收口复核通过（`review-3.md` 文末）。 |
| （已在分支里） | 第 4 片 `agent/T007-tables`（`450330a5`） | 8 轮以后收口复核通过（`review-4.md`）。 |
| （分支本身） | 第 5 片与它的修复（`a65fe12d`） | 第 5 片收口复核没有通过。修复分支第 2 轮通过（`review-5.md` 文末）。 |
| `4b3bd723` | `agent/T006-blocked-receipt`（`b4100425`，main `1e6a5c24` 在其中） | T006 第 5–7 片，PR #120，由人合并。 |
| `9457c252` | 本次补的用例 | 见下文。 |

## 冲突与解决

`MANIFEST.json` 每次都重新生成。另外四处冲突不是机械的：

- **`3e1aca09`，`backend/app/content/page.py`（第 2 片修复与第 5 片）。**
  - 第 5 片让 `_target` 先经过 `source_uri`（把单独的 `%` 当作 `%25`，ADR-058 第 4 条）。
  - 第 2 片修复（C-F02）又要求：方括号里只能是 IPv6 地址，端口要像 `request_uri` 写出来的那样，取 1 到 65535、不带前导 0。
  - 两边都保留：`absolute_uri(source_uri(uri))` 和修复里的 `absolute_uri(origin + rest，单独的 % 换成 %25)` 是同一个值。
- **`2a649da6`，`backend/app/content/extract.py`（第 3 片修复移植到第 4、5 片的代码上，8 处冲突）。**
  - 修复是在第 3 片原来的代码上写的。第 4 片（表格）和第 5 片（公式、代码不往里找）改写了同一段，所以把修复的规则写进新代码：
  - `blocks_of`：标题外，"块"是会把文字隔开的元素（`_parts`：块、容器、自定义元素，只有文字的也算，C-F01）。标题内照第 4 片的规则：不是容器的块才算，表格只在存数据时算。往里找仍用第 5 片的 `holds_block`，不进公式和代码。
  - `list_of`：用修复里的单个循环（C-F03、C-F04，以及第 2、3 轮的 `within`、`outer`）。项外包装里找列表项时，用第 5 片的 `_holds`。
  - 图注：不在图里的 `<pre>` 中（修复的规则），图注里没有 `_parts`（用第 5 片的 `_holds` 去找）。
  - `extract()`：先照第 4、5 片做准备（公式、表格、用存数据的表格定 `_root`、`bounded`），再接上修复里"页面称作正文的元素在列表或标题中"的处理。
  - 这一步补了一条规则：去往正文的路上遇到表格，只有存数据的表格才结束标题，和 `_Cleaner.of` 对第 4 片表格的读法一致。修复写的时候还没有第 4 片，原来是任何表格都结束标题。
  - 补的用例在 `9457c252`：标题里放一个存数据的表格和一个排版用的表格，正文分别在两个表格里。
- **`4b3bd723`，`backend/app/api/ingestions.py`（T006 第 4 片修复与 T007 第 5 片）。**
  - 已取消的存入，按取消时的结果显示它的项，不管它的任务之后做了什么（T006）；其余情况按最新阶段的任务显示（T007：有抽取任务看抽取任务，否则看抓取任务）。
  - `fetching_now` 的说明两边都保留。
- **`4b3bd723`，`backend/app/fetching.py`。** 模块说明第 3 步用 T006 修过的写法（每次请求前重新核对租约、`_leased`、指向视频站页面的重定向），第 4 步用 T007 第 5 片的写法（排抽取任务、由它结束这一项）。导入两边都要。
- **`4b3bd723`，`tests/security/test_fetch_job.py`。** 导入两边都要。
- **`4b3bd723`，`.ai/state.json`。**
  - 第 1、2、3、5 片的 blockers 已由合进来的修复分支解决，删去；只留第 6 片的。
  - `next_action` 改写，原有的待人决定事项照抄。

## 检查与变异测试

先在 `9d36cb75` 上跑（`reports/runtime/t007-landing/checks-9d36cb75/run.out`）：

- 通过：ruff、format、mypy（140 个源文件）、manifest、7 个安全测试文件（685 个通过）。
- 单元与契约测试 1 个失败，是本次补的"存数据的表格"那条用例写错了：页面称作正文的元素只有全页文字的一半不到，于是没被选作正文。
- 改长那条用例的文字以后，提交改为 `9457c252`（尚未推送）。

`9457c252` 上的重跑：`reports/runtime/t007-landing/checks-9457c252/run.out`（SHA-256 `84ae188990264553da36114dcc8b94cbe7697a0ea0b564410e23e2ec4a623ef1`，脚本 `rerun.sh` `be5a59211ba6e32ce68ab20dce939d7f26f13eb2842dac54bada02eff91b6b26`）。与 `9d36cb75` 相比只改了这一个测试文件，所以只重跑它涉及的部分：ruff 与 format 通过，单元与契约测试 1919 个通过；mypy、manifest 和 7 个安全测试文件沿用 `9d36cb75` 的结果（`checks-9d36cb75/run.out` `e02a4ba092a394ea30517b2b5d01cfee52d326d8b19eaf3788a83faa04f0eb02`）。

变异体：脚本 `checks-9457c252/mutants.py`（SHA-256 `7e95d036e110920ef0acfd4d50aa850a24f810aa71049553e3393a9024a246ac`），日志 `mutants.log`（`990aab9c3862ae67909e27055724a19a592fc5cd7505373a44e379d176d11be9`）。

共 13 个变异体，每个撤掉合并时必须带过来的一条规则，用它所在那一边的测试来杀：

- 第 3 片修复：C-F01、C-F02、C-F04，图注里的自定义元素。
- 本次补的规则：标题里的表格只在存数据时结束标题。
- 第 2 片修复：C-F02 的端口与方括号，共两个。
- 第 5 片：`source_uri`。
- T006 第 4 片修复：已取消的存入。
- T007 第 5 片：项按抽取任务显示。

结果：10 个被杀，3 个存活。存活的三个先只用 `tests/unit/test_content_extract.py` 跑过；加上第 4、5 片自己的单元测试 `tests/unit/test_content_tables_math.py` 再跑一次（脚本 `mutants-survivors.py` `5fd082e7c80bc7b060e5011b7ce9623416418d2777ac980795b011ea35ff9041`，日志 `mutants-survivors.log` `850696878aca40f85a90824591bf5e1736ae4afb8acb8cde0ee234a2ef88ed4a`）：

- “列表的包装里往代码与公式里找项”（第 5 片）被杀。
- “标题里排版用的表格也算自己的块”（第 4 片）被杀。
- “图注在图里的 `<pre>` 中也算”存活，它是等价的：第 5 片的 `own` 只收 `reached` 的元素，而 `reached` 已经排除在 `pre` 或 `math` 里的元素，所以修复在 `find_parent` 里加的 `"pre"` 在第 4、5 片的代码上不再起作用。这里照原样保留修复的写法。

## 审核

这些冲突解决与补的用例交 Codex 单独审核，只审交付时新做的部分，不重审已经通过的各分支。审核目标是 `a65fe12d..HEAD`，轮数从 1 开始，规则与别的审核相同：最多 8 轮，按收敛停审。

### 第 1 轮：2 高 2 中 1 低，全部修复

审到 `4c4db141`。审核参数：xhigh，gpt-6.3-astra（`codex.log` 的 `model:` 行，副本 `reports/runtime/t007-landing/r1-codex.log`，SHA-256 `9e6d473645fc849ed34adb3202c0b2a56d270e9f9452555f2862c3c10611d795`）。启动脚本 `reports/runtime/t007-landing/review-r1.sh`（`0c790cd6d0199198a31d04508e213f507cbb1abf0cceadca5c085e4305e6b705`）。结果的副本 `reports/runtime/t007-review/t007landing-r1.json`（`13bee9db4ef6cbba5d990924b3a413ce43bce95d1325e744329f2225d17195fa`）。

审核说明了三件没做的事：

- 只读环境里 `git show --remerge-diff` 建不了临时对象，改用 `git merge-tree`、`git show --cc` 和对两个父提交的差异核对。
- 没跑测试，也没核对运行日志。
- 环境里没有 bs4，公式与表格的两条是按控制流推出来的。

五条我都按代码核实成立，而且都是"两边各自审过、合到一起才出现"的问题：

- **F01（高）抓取任务写成带引号的 charset，读原件时读不回。**
  - T006 第 4 片的修复把不是 token 的 charset（如 `ISO_8859-2:1987`）写成带引号的字符串（`fetching.warc_record`）。
  - T007 第 2 片的 `read_record` 只收 token，于是这种网页的原件是 `WARC_INVALID`，抽取失败，资源变成 `failed`。
  - 修复 `728d91c4`：`read_record` 只收 `warc_record` 写得出的带引号写法，即可见 ASCII 与空格、只转义 `"` 与 `\`、非空、不是 token，并去掉转义读回。ADR-055 第 2 条与验收写明了这一点（`7a0afc66`）。
  - 新用例：`tests/unit/test_content_page.py` 里 3 个带引号 charset 的往返用例、1 个解码用例、6 个不是它写得出的写法的反例；`tests/security/test_extract_job.py` 里一个端到端用例，带引号的 ISO-8859-2 网页抽取出正文、版本就绪。
- **F02（高）被标为正文的行内公式，被当成普通元素单独读。**
  - 第 3 片修复的"行内元素被标为正文时就是正文"（C-F02）也套到了 `<math>` 上，MathML 的注释与 HTML 被读成正文文字。
  - 修复 `69966e13`：不对公式提前返回，公式照第 5 片的规则从它所在的块整个读。
  - 新用例：被标为正文的行内公式，只留选中的 TeX 与完整的 MathML 标记，`annotation-xml` 里的 HTML 不成正文。
- **F03（中）单元格里的自定义元素没有分行。**
  - 第 3 片修复把自定义元素当容器读（C-F01），第 4 片的单元格还按 `_is_block` 判断。
  - 修复 `69966e13`：单元格也用 `_parts`。
  - 新用例：自定义元素在单元格里的读法与 `<div>` 相同，三种写法；排版判断的 1000 字符边界，两个各 500 字的自定义元素算排版用。
- **F04（中）R3-F02 的用例测不出处理器自己放弃尝试。**
  - T006 第 4 片的修复在 worker 写回以前先看心跳，所以即使 `extracting.run` 不再把租约丢失以后抛出的错误变成 `worker.Drop`，那条用例也照样通过。我在旧用例上跑了这个变异体，确实存活（`r1-fix/f04-old-test-with-mutant.out`）。
  - 修复 `20d2cb46`：用例另外断言处理器返回的是 `worker.Drop`。
- **F05（低）ADR-058 对失败写回的说法已经不对。**
  - 修复 `7a0afc66`：改成失败写回与别的写回一样看心跳（`worker._before_commit`，ADR-050 第 2 条）。
- **跟进一条。** `cancel_ingestion` 的说明漏了等待抽取的阶段，在 `7a0afc66` 里一并改了。

证明在 `reports/runtime/t007-landing/r1-fix/`：

| 文件 | SHA-256 |
|---|---|
| `run.sh` | `fa4e856aba8b3977bffc2b3c28b3d47e745db900ffa6ce4a9ec5a06a2280aeb4` |
| `run.out` | `22085bce4229da1102205aac88e9f28a7c0f66638f72f4c8a939fe22845dffdd` |
| `mutants.py` | `c9b4104ee273543f1b7c647cce4864f678d8487376e53ed1ff7c50dd2e63fd1b` |
| `mutants.log` | `024d3376e104bb82ce8ab653a6a31b5a49c18f67a0fdb481b855cdd87eb97ddd` |

在 `7a0afc66` 上的结果：

- ruff、format、mypy、manifest、docs（551）通过。
- 单元与契约测试 1935 个通过；4 个安全测试文件 513 个通过。
- 把读取器换回 `4c4db141` 的写法，端到端用例失败。
- 单元测试里新加的用例在修复前的代码上都失败：读取器 4 个，表格与公式 5 个。我先单独跑过，记在这里，没有另存日志。
- 变异体 7 个，每个撤掉一条修复，全部被杀。

### 第 2 轮：1 中 1 低，全部修复

审到 `d2f7b5ac`，xhigh，gpt-6.3-astra（`r2-codex.log` `9ad011be643ef9bb1b98563aad13ff7550917715811d6df1cab80965228936a3`；启动脚本 `review-r2.sh` `d4addb49883ade59ca8af701009870fa3aa01ebe30cac74ffea5a71eea8e9c2d`；`reports/runtime/t007-review/t007landing-r2.json` `1302ff12322c9810cb280b7d65bad2a0082c9da86941224f7c0013cfee4bc9b5`）。审核确认第 1 轮的修复已经落实。它的内存探针核对了 9120 种 charset 的往返与 5 个 URI 反例，没有跑测试。

- **R2-F01（中）失败写回在等锁期间丢了租约，这条规则没有用例护住。**
  - 第 1 轮在 ADR-058 里写明失败写回也看心跳，但现有用例要么在尝试结束以前就丢了租约（处理器直接放弃），要么只覆盖写回成功、直接调用 `jobs.complete`。
  - 修复 `3dd0b03f`：新用例走真实的 `worker.cycle`。原件不是网页，处理器返回 `worker.Fail("NOT_HTML")`，用例断言了这一点；写回卡在另一个事务持有的资源行锁上时，worker 的心跳事件置位；放锁以后任务仍是 `running`、资源 `partial`、存入 `processing`。
  - 把 worker 失败写回的 `before_commit=last` 去掉，这个用例失败：任务变成 `failed`、`NOT_HTML`（`r2-fix/mutant.out` `3bfefd1e2ee3f524565ea3d692275ebac759602ff6842339123d90bcc8eed570`）。
  - 未变异时连跑 3 次都通过；`test_extract_job.py` 116 个通过（`extract-job.out` `7ca46b71ea972a7a48b05c576ecdc7dd8203a91c264aa891931ec8cad97639fd`）；ruff、format、mypy 通过（`run.out` `05de79af91bdedabfaaec68552603edc77bd1c1ce16c77218a17dcd89868323b`，`run.sh` `cd9693e1b3865e7b519cf317c2a90be0c9bf08e34d0cbebc96b1c3c1f02cf8f2`）。
  - 跑检查时改动还没提交。它的差异哈希 `e53eac20…` 与提交进去的差异相同。
- **R2-F02（低）第 1 轮改的 `cancel_ingestion` 说明，把管理员重试抽取也算成存入重新进行。**
  - 修复 `3dd0b03f`：改成只有抓取任务被重新排队时才算。失败到底的抽取已经结束了它的项，重试不改回（ADR-058 第 3 条）。`fetching_now` 的说明也写明了：等第一次抽取的项是处理中，管理员取消那个任务就显示已取消。

第 1、2 轮的高、中级条数是 4、1。

### 第 3 轮通过：没有意见

- 审到 `a26b0a03`（第 2 轮修复 `3dd0b03f` 与它的记录），xhigh，gpt-6.3-astra。
  - `codex.log` 的副本：`reports/runtime/t007-landing/r3-codex.log`，`86fee8650d29bbe25781fe6830152f9201441491fe13eb69bda9f2985e9eff1c`。
  - 启动脚本：`review-r3.sh`，`d8387dd6a65994c091f060dfd9fd25aa4a868186eb13424d481f1570bf3b0018`。
  - 结果：`reports/runtime/t007-review/t007landing-r3.json`，`41247d25d896eecfd2951894807791c1bbd6c22d80f88a59d4cb2fb06cdacbaa`。
- 高、中、低级都是 0 条，前两轮的修复确认已落实。三轮的高、中级条数是 4、1、0。
- 审核没做的事与第 1 轮相同：
  - `git show --remerge-diff` 在只读环境里用不了，改用 `git merge-tree` 与 `git show --cc` 核对；
  - 没跑测试，只跑了 charset 往返与 URI 边界的内存探针；
  - 没重审各分支自己的实现。
- 受审提交以后只有这份记录。最终验证的结果写在 PR 描述里，不再为它提交记录（所有者 D1–D6 的要求）。

## 后续待办

审核提的三条后续意见都不是这次交付做出来的，所以不在这里改：

1. **`backend/app/fetching.py` 开头第 3 至 7 行的说明**
   - 现状：泛称每篇从链接来的文章都会排抓取任务，存入被取消的项会成功结束，没写出几个例外：只存链接、视频页面、取消以后保持原状态。
   - 出处：这段与 main 上的相同，来自 T006 第 4 片，归 T006 的说明修订。
2. **`tests/security/test_extract_job.py` 里管理员重试抽取任务的用例**
   - 现状：只看最后资源就绪。
   - 建议补查：重新排队以后、worker 领取以前，回执仍是 completed 与 succeeded，撤销返回 409。
   - 归 T007 第 5 片的后续测试。
3. **`git diff --check` 报 `reports/evidence/T007/review-3.md` 文件末尾多一个空行**
   - 那是第 3 片审核的原始记录，这里不改它。
