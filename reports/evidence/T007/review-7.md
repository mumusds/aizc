# T007 第 7 片审核记录：正文太少的网页存成链接（ADR-060）

本片叠在 T007 第 6 片 `agent/T007-title` 上（审核范围是相对它的三点差异），审核合同是 ADR-060 第 1–5 条，以及它引用的 docs/09 第 2 节、ADR-056、ADR-058 第 2、6 条、ADR-059。

本片的改动：
- 合同（提交 `4438494`）：ADR-060；docs/29 第四十二批；`MANIFEST.json`。
- 实现（提交 `fa99ca1`）：
  - `backend/app/extracting.py`：正文字数（全部块的文字，嵌套的也算）少于 `SHORT_CHARS`（500）、存入时没有点名“文章”（`hints.type_hint` 不是 `article`）的网页不写版本：资源改为 `website`／`bookmark`，`ready`，`revision` 加一，标题照 ADR-059 换成网页的；原件留着，项照样成功。
  - `tests/conftest.py`、`tests/security/test_fetch_job.py`：替身网页的正文加长到 500 字以上，原来的用例仍是文章。
  - `tests/security/test_extract_job.py`：文章的样本加长到 500 字以上；加 4 个测试、5 个用例（少一个字与正好够、嵌套的块也算、点名文章的不降级、存成链接以后再跑不变）。
  - 手写新增约 155 行（另删 50 行），其中测试约 95 行。

审核之前：`test_extract_job.py` 39 个通过（`-W error`）；ruff、mypy 通过；规格校验 docs、reference、design、manifest、db 五档 PASS。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；排在 T006 第 4–7 片与 T007 第 1–6 片之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t007-mutants/mutants-t007s7.py`（SHA-256 `f647c3229d65edc709f8492774eba5a6c0540e6439368f4c992911015504d76c`）：10 个变异体，每个去掉或削弱一条规则：
- 门槛多一或少一；只数顶层块；点名文章的也降级；读错存入的类型字段；
- 从不降级；降级了也写版本；降级成别的子类型；降级了类型不变；读完不是 `ready`。

在分离的检出里各跑一次 `test_extract_job.py`（`-x -W error`）。

- `fa99ca1`：日志 `t007s7-mutants-fa99ca1.log`（SHA-256 `0612ecfacdab5007346022812fc592a563b8f6719b7f04f8f25ea0bf7100db23`）。未变异 39 个通过；10 个全部被杀；这一轮期间机器上没有跑别的测试。

## 门禁

`fa99ca1` 上 `scripts/run_gates.py --established`（分离的检出，工作区干净，2026-12-08 23:42–2026-12-09 00:11 PST）：G0、G1（776 + 3）、G2（1113）、G3（385）、G4（190）、G6（2081）全部 PASS。结果 `reports/runtime/20261209T074238-gates/gates.json`（SHA-256 `f926564b6e9a2f9809599edd043b38badc1221c471a44b843db19af1a5f36a5a`），副本在 `reports/runtime/t007s7-gates-fa99ca1/`（不入库）。

## 合入第 6 片审核以后的终版（审核之前）

第 6 片收口复核没有通过、记为 BLOCKED（`51934f2a`，见 `review-6.md` 文末）。它的终版由 `777e0fcd` 合入本片，审核以前一起推送的还有第 5 片那次 DNS 用例修复的合并（`b8c77bd8`、`cf77489e`）。

合入时 `backend/app/extracting.py`、`tests/security/test_extract_job.py`、`docs/26_ADR.md`、`MANIFEST.json` 冲突。第 6 片把写回改成了另一套写法：
- 先找同一原件、解析器、流水线的已核对版本，找到就直接设为当前，不再清洗；
- `MAKE_CURRENT` 从版本取语言和标题，标题用 `page_titled` 判断；
- 失去租约时什么也不写。

所以本片的规则是移植过去的，不是逐块合并：
- `_kept` 把“给资源正文”交给 `keep`：
  - `_current` 写下或找到版本，设为当前；
  - `_as_link` 不写版本，用 `AS_LINK` 把资源改成网址（`website`、`bookmark`），`ready`，`revision` 加一；语言、标题、`updated_at` 照 `MAKE_CURRENT` 的规则写，标题经 `_paged`（即 `page_titled`）判断，`saved` 经 `_saved`。
- 存入请求指明的类型（`hints.type_hint`）在读资源的那个事务里读。
- 已核对的版本已经在时照样设为当前、仍是文章，不数正文。这一点写进 ADR-060 第 2 条（本分支的 ADR，可以修改）：本阶段只为正文够长或指明文章的网页写版本，已在的版本写下时已按这一条判断过。验收随之加了两条。

用例：
- 第 6 片里样本网页正文太短的用例改用文章的正文（`FILLER`）：长地址的标题、原来就有语言、图片、折叠的推广。否则合入以后它们存成网址，测不到原来的规则。
- 新加：存成网址时取网页的语言、网页没写时保留原有的、标题只在仍是链接且网页有自己的标题时换（被改过的不换，网页只能用地址代替的不换，地址经过跳转所以与链接不同）、`updated_at` 往后走；已在的版本正文再短也设为当前。
- 提交以前：`test_extract_job.py` 157 个通过；`tests/unit` 与 `tests/contract` 1821 个通过；ruff、格式、mypy 通过；manifest 通过，`gen_docs.py --check` 一致。

快速变异（提交以前，在工作树里逐个改了跑 `test_extract_job.py`，跑完还原；`reports/runtime/t007s7-merge/quick-merge.py`，SHA-256 `6898a955a4513bea5b7a88371ce3937d559301ad67bb8c818823d963ede08780`）：本片原来的 10 个改写到新写法上，再加合入带来的 7 个（存成网址时 `revision` 不加、语言不写、没有语言也写、标题不看是不是网页的、标题被改过也换、从不换标题、`updated_at` 不写），17 个都被杀（`quick-merge.out`，SHA-256 `8bc44ca354d637b9015b750e3e2aa715117181daeeff6753f3689c4c038dc140`）。写成脚本 `reports/runtime/t007-mutants/mutants-t007s7-merge.py`（SHA-256 `9ee85ac4b01196c6f91af4fe61cdbf6ff58d5a6e5410dab6fed333e073c61d37`）。

### 审核之前的检查与变异测试

`777e0fcd` 上（脚本 `reports/runtime/t007s7-merge/run-s7-premut.sh`，SHA-256 `203b4341ede4dd6b8878b73dfead73c506d88fd31e23b90ea05ca8e79f41a03f`；输出 `run-s7-premut.out`，SHA-256 `528a696d1329d5df056f039588c69bd690eb2ed3bec38f2016715ec8891dc661`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过（`-W error`）；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`test_checkpoints_and_agent_state`）（`merge-check.out`，SHA-256 `98cb3063dd8c5946e6ce9e28c6bff8a56529951260757bc9a07f3a351e70fd42`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 788 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `d406db51b2db28c0d146bbfd4ab1a883f56a8742f8b63fdff9596e6095b9ce5f`；`reports/runtime/t007s7-merge-g14-777e0fcd/gates.json`，SHA-256 `3710b403cc36cbce0a90804efa6b6d0c88278b708530996bb366a1789efb5d3a`）。
- `tests/security`：2359 个通过（`merge-security.out`，SHA-256 `49fd2bcc4bde7b8688ccccf9c231b76a4b187398f10d9a3eca5b60198405a3b0`）；`tests/integration`（另一个进程）：387 个通过（`merge-integration.out`，SHA-256 `14b6984a848ef7044ed7d3c70369eb5d9c0f56f7ae527e8ecfc4cb289d50a4a5`）。
- 分离检出上的变异：
  - 合入的 17 个（`mutants-t007s7-merge.py`）：都被杀（`t007s7-merge-mutants-777e0fcd.log`，SHA-256 `b8914bc3a7c0bbc9e56ddd3fc308e7eb9db9adcff9e1b0092cef17695957535e`）。
  - 本片原来的 10 个：7 个被杀，3 个套不上（“从不按网址保存”“网址也写版本”“网址不是 ready”：对着合入以前的写法，合入时已改写进合入的 17 个）（`t007s7-mutants-777e0fcd.log`，SHA-256 `f1f6b3021692f6889b5e25d7b93a886910ea7a28fabd7be40c698b810cb466a5`）。

## 第 1 轮

审核 `agent/T007-title...777e0fcd`（三点差异；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261213T050318Z-r1.5y4hE8` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s7-merge/t007s7-r1.sh`，SHA-256 `cce76e4bc04cdfb2a5be22e839c9e9d60e4980ed727a9f6df794580560cc227d`）。`reports/runtime/t007-review/t007s7-r1.json`（`review.json` 的副本，SHA-256 `67255d5e6436ba9d4dd08121f5106ca14b804acd3ece90c42cf02d2beae54633`）：要修改，3 高 4 中 1 低。高、中 7 条都先写用例在 `777e0fcd` 上核实（R1-F05 到 F07 只缺用例，用快速变异核对缺口）：

- **R1-F01（高）按网址保存可能让内容比之前更容易发给模型。** `AS_LINK` 改了类型，`ai_policy` 仍是 `inherit`，有效策略按新类型的偏好算（`policy.py`）。文章的偏好较严、网址的较宽时，按网址保存以后，存入时排入、还没跑的意图任务会按网址的策略发出原输入与备注；网址的偏好较严时，意图任务可能在类型确定以前按文章的策略先发。另：普通存入抽取期间又用 `/网页` 存入同一链接，合并进来的存入指明了文章，抽取任务只看自己那一项的存入，仍按网址保存。实测（用例）：网址偏好较严时，抽取结束以前文章的有效策略是 `remote_allowed`；文章偏好较严时，按网址保存以后有效策略从 `local_only` 变成 `remote_allowed`；抽取期间用 `/网页` 合并进来的短页成了网址。修改（ADR-060 第 7 条）：
  - 文章还可能按网址保存时（有项在 `processing` 或 `needs_action`，并且没有存入指明文章：`policy.SETTLING`），`inherit` 取文章与网址两种偏好中较严的；`READ_POLICIES` 多读这一列，路由、外发的第一次与最后一次判断、合并存入时的 `merged_policy` 都用它；
  - 按网址保存时在资源锁下，按文章算（两种中较严的）比按网址算严，就把它写成资源自己的 `ai_policy`（`_pinned`，`AS_LINK` 的 `pin`）；
  - 指明文章看这个资源所有项所属的存入（`policy.NAMED_ARTICLE`），在锁下读（`LINKABLE`）。
- **R1-F02（高）存入结束以后，管理员重试抽取会把文章改成网址。** 抽取失败到底时 `_failed` 已结束这一项、存入随之结束；管理员重试只重新排任务（ADR-058 第 3 条），重试读到短页仍按网址保存。实测：失败到底、重试以后资源成了网址。修改：锁下再查这一项仍在 `processing`（`LINKABLE`），不在就照文章写版本。
- **R1-F03（高）按网址保存绕过了抽取期间写下的版本。** `SAME_VERSION` 只在清洗以前查；抽取期间别的事务写下同一原件、解析器、流水线的版本，短页的写回不看它。实测：两组“写回期间写下的版本”的用例换成短页，已验证的没有设为当前，未验证的没有重试。修改：按网址保存以前在锁下再查 `SAME_VERSION`，有就交给 `_current`（照 ADR-058 第 6 条用它或重试）。
- **R1-F04（中）先结束的重复回执一直显示文章的标记。** 抽取期间同一链接又存入，第二张回执以 `duplicate`、文章结束、不再读；第一张后来读到网址，前端的 `share` 只共享标签与标题。实测（前端用例）：两行标题相同，标记一个是网址、一个是文章。修改：`share` 照共享标题的规则共享资源的类型与子类型（开始得较晚的那次读为准，重叠的两次读到不同时再读一次）；ADR-060 第 4 条原来写“前端不用改”，改写。
- **R1-F05（中）边界用例跟着实现的常量走。** 499、500 与嵌套的两段 250 都由 `SHORT_CHARS` 算出，阈值改成 498 时用例跟着变；没有补充平面字符的样本。修改（只改用例）：直接写 499、500、250；另加补充平面的字符、代码、表格（含分隔符）、公式、引用自己的文字各自恰好 499 与 500 个字符的样本。
- **R1-F06（中）再跑一次的用例看不出任务成功、资源整行未变。** 修改（只改用例）：断言第二次执行后任务 `succeeded`、第 2 次、没有错误码，资源整行（`to_jsonb`）、项与存入都与之前相同。
- **R1-F07（中）原有 500 字标题的用例改走了网址那条路。** 正文只有一个 `x`，合入本片以后只经过 `AS_LINK`。修改（只改用例）：正文够长与过短各一个参数，分别断言文章有一个版本、网址没有版本，两者都完整保留 500 个字符的标题。
- **R1-F08（低）ADR 说引用容器自己的 `text` 为空。** 实际引用开头直接写的字在引用自己的 `text` 里。修改：ADR-060 第 1 条与 `body_length` 的说明改为容器只存自己的文字、不重复存子块的。

另补（修复时加的用例）：
- 路由（`test_routing.py`）：网址偏好较严时，项在处理、抓取受阻的文章走私有槽；项已结束、存入失败、指明文章的、开源项目走公共槽；别的资源的项与存入不算。
- 外发：第一次判断在查模型名字以前就拒绝（`not_routed`），查名字期间项变成处理中，最后一次判断也拒绝，并有阳性对照。
- 抽取期间合并进来另一类型（文档）的存入，按较严的写成显式策略，按网址保存以后不变。
- 前端：重叠的两次读到不同类型、只是子类型不同时，都以开始得较晚的为准，并再读一次；R1-F04 的两个用例直接断言标记。
- `FILLER` 写死 500。

修复以前的用例输出：`reports/runtime/t007s7-r1/before-fix.out`（SHA-256 `b9c7dd71bf52d774e4a963f27bd31e2c868e495d11ccc36e1d2d9b6d79a5c831`；脚本 `before.py`，SHA-256 `6397717cf67b5df2a22a76e677d0960a2523c5d2e694f3a5cf293ff7756cfc6f`；写进用例的 `tests.py`，SHA-256 `6b06154bbb8ccef4a008115a0d4d13c3da0ad75a55d7a99edb46088c0b5b8ffd`；`777e0fcd` 加本轮的用例，输出开头有提交与工作区状态）：
- R1-F05 到 F07 的 8 个缺口变异，原来的用例都放过（退出码 0）。
- 写进用例以后：R1-F01 的 5 个失败、3 个通过（通过的是修复前后结果相同的参数：“抽取期间取较严的”里指明文章的那一个，“不比之前更容易外发”里偏好一样与网址较严的两个）；R1-F02 的 1 个失败；R1-F03 的 3 个（短页的参数）失败；R1-F05 到 F07 的新用例在修复以前就通过（只缺用例）；前端 R1-F04 的 2 个失败（第一张回执的标记仍是文章）。
- 同样的 8 个缺口变异，新用例都抓到（退出码 1）。

修复：`18663f29`（`policy.py`、`routing.py`、`egress.py`、`pipeline.py`、`extracting.py`、`ingest.ts`；用例；ADR-060 第 1–4、7 条，代价与验收；docs/29；MANIFEST）。写进工作树的脚本：`fix.py`（SHA-256 `ef7e4c14e2bb46c213c925d30c25230dd84069aadaccc5a822c779b27234584a`）、`tests2.py`（SHA-256 `6416b4302f56c3ef6c03e2693246917fd030eff24c8f8041f1582a6bfa90384d`）、`adr.py`（SHA-256 `40efc343223f4364ce32ac01a8fc36033d3c1cb227d7c2ccec07aed95bf8f0fe`），之后 ruff 与 prettier 排版，mypy 指出的一处类型标注另改。提交以前：抽取任务的用例 181 个；路由、策略、外发、入库的 220 个；外发的其余四组、意图、抓取、取消与重试的 723 个；`tests/unit` 与 `tests/contract` 1821 个；`tests/integration/test_identity.py` 90 个，都通过；前端单元测试 792 个、扩展 3 个通过，回执的 156 个通过；`npm run check`、ruff、格式、mypy 通过；manifest 通过，`gen_docs.py --check` 一致，`check_contract_adr.py --base agent/T007-title` 通过。

本轮的变异写成脚本 `mutants-t007s7-r1.py`（43 个，SHA-256 `f6ce1109125a6cf15bc63a26a1299ee14f2c85f34b0f71d8d78211f4dafaf500`）：较严策略的各个条件与各处读法、写上较严的策略、锁下的三项再查、F05 到 F07 的缺口、前端共享类型；合入的变异里代码被本轮改写的 4 个，以及第 6 片前端变异里行被改写的 4 个，移植进来。不写变异的两处，修改后都与原样等价：`_pinned` 里按文章算时传不传 `settling`（两种中较严的比网址的严，当且仅当文章的比网址的严，且这时较严的就是文章的）；合并时这次存入的 `settling`（资源一侧已按较严的算）。

### 第 1 轮以后的检查与变异测试

`18663f29` 上（脚本 `reports/runtime/t007s7-r1/run-s7r1.sh`，SHA-256 `841a0812888ed8b0c3c5a03593597b4231d3a1d86b7124c577cf4f8d11533de7`；输出 `run-s7r1.out`，SHA-256 `918a212be62c7e52ef951b9a9dfd75d97fcac14675c72617ba275ea7b5a85d0f`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r1-check.out`，SHA-256 `4d45ee6fb926a17478f45f7e08cba76f979cb25dfa6c01e1f8e20a1752736a8d`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `7825f7e39e90c7c169156975c3960460d2f750ad22604c8860acee418426934d`；`reports/runtime/t007s7-r1-g14-18663f29/gates.json`，SHA-256 `c93e3e4571130fa741e521bd00c7cd373e8fd6c6a7b40494474a66fc0f01e1b1`）。
- `tests/security`：2390 个通过（`r1-security.out`，SHA-256 `670420c1d027868ff64f49174151c5c5cce0bb75d3cefa146f805a38c30a8311`）；`tests/integration`：387 个通过（`r1-integration.out`，SHA-256 `8c257b2dba2bc10491e10855d8ad4f0eca5d0833135b5ff6902d8a0dfdf40660`）。
- 分离检出上的变异：
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-18663f29.log`，SHA-256 `bde83878ccc935932cd053490dafd935a44e4dc0ea36660bad44ec3ed5e81621`）。
  - 合入的 17 个：13 个被杀，4 个套不上（代码被第 1 轮改写，已移植进第 1 轮的脚本，在那里被杀）（`t007s7-merge-mutants-18663f29.log`，SHA-256 `afebe075ea4c26dc8eafa7c7e8ad8dbc0f93661a95c3270041193ea1d75e03a0`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（合入时与第 1 轮改写过的写法）（`t007s7-mutants-18663f29.log`，SHA-256 `7b803465a1f1921bd5cb05abab58c9b8258e3457088e737966cbbaf72a70871b`）。

## 第 2 轮

审核 `agent/T007-title...18663f29`（三点差异，重点是第 1 轮的修复；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261213T060228Z-r2.ypil76` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s7-r1/t007s7-r2.sh`，SHA-256 `23ea2a689443c73b6e8e1af472be37c045aaade8d33456fbe1991aafeb76fe77`）。`reports/runtime/t007-review/t007s7-r2.json`（`review.json` 的副本，SHA-256 `c81b9ae8d740460a0ff9c9fe4a38a41b0f43f3da32f8521ae20db1b4cfc5c46b`）：要修改，2 高 3 中 0 低（第 1 轮 7 条高、中，少了），没有跟进。5 条都先写用例在 `18663f29` 上核实（R2-F03 到 F05 只缺用例，用快速变异核对缺口）：

- **R2-F01（高）写回按网址保存时，并发收紧的偏好可能失效。** `_pinned` 只在资源锁下读偏好，偏好的写入者（`setPreferences`）先以 FOR NO KEY UPDATE 锁工作区行，两者不互斥：写回读到偏好以后、提交以前，文章的偏好被收紧并提交，写回仍按旧偏好不写较严的策略；转换以前有效策略已是 `local_only`，转换以后回到 `remote_allowed`。修改：写回在锁资源以前先以 FOR SHARE 锁工作区行（`policy.HOLD_PREFERENCES`，与出口的最后一次判断同一顺序），再读偏好；合并存入（`_merge`）同样。整个后端只有偏好的写入者锁工作区行（FOR NO KEY UPDATE），出口以 FOR SHARE 锁它，所以不会互相等成环。
- **R2-F02（高）合并时这次存入自己的内容漏算网址的偏好。** `_merge` 对资源传 `row.settling`，对这次存入固定传 False。文章的偏好允许外发、网址的为 `disabled` 时，先自带 `local_only` 存入、再继承地存入同一链接，合并得 `local_only`，第二次的备注可以发给本机模型；两次顺序对调则得 `disabled`。修改：这次存入的内容是没有指明类型的文章、资源还可能按网址保存时，也按两种中较严的算（`settles`）；指明文章的、别的类型的按它自己的类型。
- **R2-F03（中）指明文章的合并用例没有覆盖抽取开始以后的合并。** 夹具先跑完存入任务再跑抽取，第二次存入在抽取第一次读资源以前就已合并；把“指明文章”的检查挪回抽取开头、不在锁下复查，那个用例照样通过。修改（只加用例）：子进程读网页期间合并 `/网页` 存入；写回等资源锁期间另一事务记下指明文章的存入；两个都要求仍是文章、有一个版本。
- **R2-F04（中）出口两次判断的用例没有覆盖抓取受阻的文章与远程条目。** 修改（只改用例）：出口的用例按项的状态（处理中、抓取受阻）与条目的位置（本机、远程）参数化，在调用以前与查名字期间收紧网址的偏好，断言拒绝原因、查名字的次数与端点收到的请求数。
- **R2-F05（中）再跑一次的用例只比较了项与存入的部分字段。** 修改（只改用例）：项与存入也比整行（`to_jsonb`，按主键排序），回执仍指向这个资源、显示网址。

修复以前的核对（`reports/runtime/t007s7-r2/`：`before.py` SHA-256 `332a0e5c23d380d25182c134d42218fb8a1812cb983f54d5264b786d86743914`，写入用例的 `tests.py` `35e65a734f0fc62b8b09b0225ce0f908bcc51cc3787ef225c4c426e7da08f085`，输出 `before-fix.out` `4157134ceff151be29cd2e1e372d6f12e6f1c93b76eecc16fb195d8cd3da5e90`；工作树在 `18663f29`、干净）：

1. 原来的用例对 R2-F03 到 F05 的 7 个缺口变异全部退出码 0（放过）：读子进程以前查一次指明文章、出口第一次判断漏掉抓取受阻、两次判断漏掉远程条目的较严、再跑一次改项的 `warnings`、拿掉项的 `resource_id`、改存入的 `updated_at`。
2. 写入新用例以后在 `18663f29` 上：R2-F01 的 3 个用例全部失败（写回先读偏好、写回先锁住、合并先读偏好）；R2-F02 的 4 个参数里“自带 `local_only` 的先存”失败（得 `local_only`，应为 `disabled`），另 3 个通过；R2-F03 到 F05 的新用例都通过（只缺用例）。
3. 新用例对同样 7 个缺口变异全部退出码 1（抓到）。

修复 `1d9073c9`（`18663f29..1d9073c9`，写入脚本 `reports/runtime/t007s7-r2/fix.py` SHA-256 `591dac1f8c4ebfb31e620a675344af4672aecd63c603392e1f3c1e98fa93f1dc`；另把 `_pinned` 的文档字符串重新折行，测试的 `OWN` 补上类型标注让 mypy 通过）：

- `policy.HOLD_PREFERENCES`：`SELECT 1 FROM workspaces WHERE id = :ws FOR SHARE`。抽取任务的写回（`_kept`）在存入行锁之后、资源行锁以前执行它；合并存入（`_merge`）在资源行 FOR UPDATE 以前执行它。
- `_merge` 多一个参数 `named`（这次存入的 `hints.type_hint` 是 `article`），`settles = row.settling and made["type"] == "article" and not named` 用作这次存入那一行的 settling。
- ADR-060 第 7 条第 2、3 小点（锁的顺序；合并时这次存入的内容）、代价一条（多锁一次工作区行）、验收四条（偏好与写回的两种先后、两次存入、`/网页` 合并的两个时点、出口两次判断），再跑一次那条改为比整行与回执。

提交以前的检查（工作树，`1d9073c9` 的内容，只差测试里 `OWN` 的类型标注：它在用例跑完、mypy 报错以后才加上，之后重跑了 mypy 与 ruff；完整的用例在下面的批次里于 `1d9073c9` 上重跑；脚本与输出 `reports/runtime/t007s7-r2/precommit.sh` SHA-256 `a94040b3aba270011571d4d6307a40e81667a31dda7fcabbd9b33272a0d031bf`、`precommit.out` `4b4ad58b59b982591b7afb5ae543bc4e465f7993ca6287d5eed9a8e876172d42`，后者的 mypy、ruff 两段是加标注以前的结果）：`tests/security/test_extract_job.py` 190 通过；`test_routing.py`、`test_ai_policy.py`、`test_ingestions_api.py` 169 通过；`test_egress.py`、`test_egress_budget.py`、`test_egress_keys.py`、`test_egress_settlement.py`、`test_intent_job.py`、`test_fetch_job.py`、`test_cancel_retry_api.py` 649 通过；`ruff check backend tests`、`ruff format --check backend tests`、`mypy` 通过（全仓 `ruff check` 另有 `.claude/hooks/` 的 7 处，本片以前就有、不在范围）；`verify.py --profile manifest`、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s7-r2.py`（SHA-256 `14fc5c23dd7b15d396f5fa9c355bd1659a5fb19ef187ca78d0d4783e859dc640`，14 个）：R2-F01 写回不锁偏好、写回在资源行之后才锁（挪进 `_pinned`）、合并不锁偏好；R2-F02 合并的这次存入从不算较严、指明文章也算、别的类型也算、`named` 不传；R2-F03 到 F05 的 7 个缺口变异。

### 第 2 轮以后的检查与变异测试

`1d9073c9` 上（脚本 `reports/runtime/t007s7-r2/run-s7r2.sh`，SHA-256 `645057577c003d57d32ec3f6489977b239bd57161d63def01308449ffaa8d5ab`；输出 `run-s7r2.out`，SHA-256 `22213460980ee12cc3b185e7a6fee9fe4cebc6df0ceaec042ffe66de2b677452`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r2-check.out`，SHA-256 `26d07085b3c42557c66e2ea5e764782cbafa205b739bc5b9a4455ad3c92f4802`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `7e4e20ef45c7c384ccb10d269c3495158b9510302b0a3791c0c7b1d50c342ecc`；`reports/runtime/t007s7-r2-g14-1d9073c9/gates.json`，SHA-256 `c1a55957e2c5db0ce4ec87e2cb357a0a926446398716f9faf0ed5286fd958c2e`）。
- `tests/security`：2402 个通过（`r2-security.out`，SHA-256 `bd69c9954c644b2c8dae2c5761e249e9e981978aee4c198141c54d5abd40669d`）；`tests/integration`：387 个通过（`r2-integration.out`，SHA-256 `93a249acec8bdbd323e2835a7b33ab7fc3675d92156593276a69a1e08721ebe0`）。
- 分离检出上的变异：
  - 第 2 轮的 14 个：都被杀（`t007s7-r2-mutants-1d9073c9.log`，SHA-256 `fd6b56e1719b8c432c484f1fd401c8068521165f67eed66571cd1f4feb314efc`）。
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-1d9073c9.log`，SHA-256 `d72e3003206fcfc746ceaa1f883f9cb4e5d52602a203b5711448fbbe9af81902`）。
  - 合入的 17 个：13 个被杀，4 个套不上（同第 1 轮以后，已移植）（`t007s7-merge-mutants-1d9073c9.log`，SHA-256 `2243c648e914322bc56c09a8e48029d7f0e73884dfc7bfc18418e24cba5b6202`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（同第 1 轮以后）（`t007s7-mutants-1d9073c9.log`，SHA-256 `38e3c8b13448afdd1da5d4ec757ac71a0b164c4e52ead0209691ee31d575c7bf`）。

## 第 3 轮

审核 `agent/T007-title...1d9073c9`（三点差异，重点是第 1、2 轮的修复；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261213T071716Z-r3.WiqFWP` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s7-r2/t007s7-r3.sh`，SHA-256 `f07d772c2e18596a09e00e94f57a212b1cedaa9130c38653402cfa916cd19a87`）。`reports/runtime/t007-review/t007s7-r3.json`（`review.json` 的副本，SHA-256 `f45f6be7db4b54bfcf74f659884a9bc80bf3530f7154d942bbfab0655336bb4b`）：要修改，1 高 3 中 0 低（第 1、2 轮 7、5 条高、中，又少了），没有跟进。4 条都先写用例在 `1d9073c9` 上核实（R3-F03、F04 只缺用例，用快速变异核对缺口）：

- **R3-F01（高）合并指明文章的存入可能让原有内容更容易外发。** 文章的偏好允许外发、网址的为 `disabled`，第一次继承地存入，项还在处理，资源的有效策略是 `disabled`。第二次存入同一链接、指明文章（继承，或自带 `remote_allowed`）：`merged_policy` 两边同类型、都继承（或这次自带 `remote_allowed`）时返回 `inherit`；随后这次存入的项连到资源上，`policy.NAMED_ARTICLE` 成立，资源只按文章继承，有效策略变成 `remote_allowed`。第一次存入的内容（排着的意图任务）就可能发往远程。docs/12 第 3 节：自动规则不能让内容比规则执行前更容易外发；`merged_policy` 自己的约定也是合并不让任何一方的内容变松。这与代价里“抽取结束成为文章时按文章的偏好”不同：那是抽取的结果，这里是合并。修改：`_merge` 算出合并后的值以后，按合并以后的情形（这次指明文章就不再 settling）再算一次资源继承到的策略；比合并以前的有效策略松，就把合并以前的写成资源自己的 `ai_policy`。ADR-060 第 7 条第 3 小点、代价、验收相应补上。
- **R3-F02（中）出口等资源行锁期间，项的状态读的是语句开始时的。** 最后一次判断用一条语句锁资源行（FOR SHARE OF r）并用子查询读 settling。READ COMMITTED 下，语句等锁以后锁到的是资源行的新版本，子查询读的仍是语句开始时的快照：等锁期间抽取写回提交、项从 `processing` 变成 `succeeded`，出口仍按“还可能按网址保存”的较严策略路由，违反 ADR-031 第 2 条“等到锁以后的读取看得到锁释放之前提交的内容”。例中网址的偏好 `local_only`、私有槽指向本机条目、公开槽为空，本应不生成，却发给了私有槽的模型。修改：最后一次判断先按 id 顺序锁资源行（`RESOURCES_FOR_SHARE`），再用另一条语句读 `READ_CALLABLE`。
- **R3-F03（中）合并的并发用例没有约束锁的先后。** 偏好的写入者先锁住工作区行的那个用例里，资源行没人争；把 `_merge` 的 `HOLD_PREFERENCES` 挪到资源行的 FOR UPDATE 之后，用例照样通过。修改（只加用例）：另一个事务先锁住资源行，合并等它；这时偏好的写入者必须等合并提交。
- **R3-F04（中）按网址保存的用例没有自带策略与偏好的组合。** 四个样本都是继承的；`_pinned` 不看资源自己的 `ai_policy`、只比两种偏好，用例照样通过，而自带 `disabled`、文章 `local_only`、网址 `remote_allowed` 的短页会被改写成 `local_only`。修改（只改用例）：加“自带 `disabled`”的样本，按网址保存前后都是 `disabled`。

修复以前的核对（`reports/runtime/t007s7-r3/`：`before.py` SHA-256 `8be00ce59f6a280066224f344b6347b08df062ee363ef7bba1adec8917115d8e`，写入用例的 `tests.py` `5910962d2a3850efe64d72a1d99d1491f09b0fa94dd1ada2f105d45ff1cad636`，输出 `before-fix.out` `1dce78f481e2713912e9eec12782a2ad221ba24390a6e4e4efa158e61b972dc3`；工作树在 `1d9073c9`、干净）：

1. 原来的整个 `test_extract_job.py`（190 个）对 R3-F03、F04 的两个缺口变异都退出码 0（放过）：合并在资源行之后才锁工作区行；按网址保存时 `_pinned` 不看资源自己的策略。
2. 写入新用例以后在 `1d9073c9` 上：R3-F01 的 5 个参数里，网址 `local_only`、网址 `disabled`、第二次自带 `remote_allowed` 三个失败（合并后是 `inherit`、有效 `remote_allowed`），“一样严”与“没有指明类型”两个通过；R3-F02 的用例失败；R3-F03、F04 的新用例通过（只缺用例）。
3. 新用例对两个缺口变异都退出码 1：前者 `test_a_preference_written_while_a_save_is_merged_waits_for_it` 失败，后者 `[its own disabled]` 失败（同一次运行里 R3-F01 的 3 个失败是修复还没写入）。

修复 `9ae7efbf`（`1d9073c9..9ae7efbf`，写入脚本 `fix.py` SHA-256 `fd9c180ebf6b6212bdd2102c5cfad7d5e64459802cc83eb08f660a685562db1e`）：

- `pipeline._merge`：`merged_policy` 算出结果以后，按合并以后的情形（这次指明文章就不再 settling：`row.settling and not named`）再算一次资源继承到的策略；比合并以前的有效策略松，就把合并以前的有效策略写成资源自己的 `ai_policy`。
- `egress`：最后一次判断先按 id 顺序锁资源行（`RESOURCES_FOR_SHARE`），再用另一条语句读 `policy.READ_CALLABLE`（回收站里的资源仍读不到）。
- ADR-060 第 7 条第 1、3 小点，代价一条（合并进指明文章的存入时写成资源自己的策略），验收四处。

写入以后的第一次检查（`precommit.out`，SHA-256 `d90d7ab4c7e6463f5be8d42e01e9e958067e2d0062facb1d9e5a6d80390cefd6`）有 4 个失败，用 `adjust.py`（SHA-256 `d1ff8ea11015753817f458b8feb368f32080528af58f23a2b4b55be59669e623`）调整两处：

- `test_egress.py` 里 3 个用例（关开关、收紧资源、收紧偏好要等请求写完）按语句文字 `FROM resources r` 找最后一次判断的最后一次读，新的锁语句也带这几个字，钩子触发两次。锁语句改为不用别名（`SELECT id FROM resources … ORDER BY id FOR SHARE`），这 3 个用例不改。
- R3-F02 的用例原来在调用以前就用 FOR UPDATE 锁资源行：运行记录的外键检查要 FOR KEY SHARE，出口先等在写运行记录那一步（ADR-031 第 3 条），走不到最后一次判断。改为查名字时（第一次判断已过、运行记录已写）才锁资源行、结束项，与抽取写回的时机一样；等待的语句按 `FROM resources` 认。调整以后的用例重新在修复以前的出口上核对：`before-f02.sh`（SHA-256 `62d33fd82a0f69e107ffe28b17a408e614c18ab48bfe0bfd9e355f8cf427ace0`）把 `1d9073c9` 的 `egress.py` 临时放回，用例失败（`DID NOT RAISE Blocked`：请求按旧的项状态发给了私有槽的模型），放回修复后的通过（`before-f02.out`，SHA-256 `c0e728915661841e8d5978ef5960cd2b5f0055e2547b0870c4d106799de47764`）。
- 另外 R3-F04 用例里的 `**({…} if own else {})` 改成带类型标注的变量，让 mypy 通过。

调整以后的检查（`precommit2.out`，SHA-256 `326348f29a7829b8e188a1e7bce9c97e10f5fbd63be579f6e3adb7c5bbe5ab04`；脚本 `precommit.sh` `46a7d299527dffe8a793328fd6d6810583ee72d2eec349383145d38d38d271d3`）：抽取任务 197 个；路由、策略、入库 170 个；外发各组、意图、抓取、取消与重试 649 个，都通过；mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s7-r3.py`（SHA-256 `c1e18106bec6aaf20cf21004dd6976562671dcb6571e6ee104f022369043ba76`，10 个）：R3-F01 不写合并以前的策略、合并以后按仍 settling 算、按不 settling 算（不论谁指明）、一样严也写、写这次存入的；R3-F02 仍在一条语句里锁与读、不锁资源行、读完再锁；R3-F03、F04 的两个缺口变异。

### 第 3 轮以后的检查与变异测试

`9ae7efbf` 上（脚本 `reports/runtime/t007s7-r3/run-s7r3.sh`，SHA-256 `c95513330ec7971ef0c045ebcc2062b4c89bccae56486431095e096e76a42a0c`；输出 `run-s7r3.out`，SHA-256 `b0b47277dd6d0b950a85f375bb32f220e9e924faf3d67e2b32e7210417d05210`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r3-check.out`，SHA-256 `9d11ca9b49a1ce6e8f9cfaa92210c78a631e0f6da601825837e3ceb9bb160c24`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `08840546b0784d7c5e540e581fdce0e1f058bd4a6728e0a29e0a2aa164480f9e`；`reports/runtime/t007s7-r3-g14-9ae7efbf/gates.json`，SHA-256 `79e12df604030cb270e1f41546436e5a95577bf8efebe21f15d1df25adfa421e`）。
- `tests/security`：2410 个通过（`r3-security.out`，SHA-256 `3dd61a8d96ac81fcfbb4a17dc046d9798c0f8ae2163c15adf1ad45d59c9088bf`）；`tests/integration`：387 个通过（`r3-integration.out`，SHA-256 `40dcb96a96b721bc9a023b998cc79542d21c54ff053e2a6804206daa98953889`）。
- 分离检出上的变异：
  - 第 3 轮的 10 个：都被杀（`t007s7-r3-mutants-9ae7efbf.log`，SHA-256 `3415df25161676e0b94f1e8b4c63d6733c37d2ce52b9d7a6b89053b8feda06db`）。
  - 第 2 轮的 14 个：都被杀（`t007s7-r2-mutants-9ae7efbf.log`，SHA-256 `b5cfe9842d6a1a22e83568f0dc62c43e9468ad290b8466e8fbd6fa691785e3ca`）。
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-9ae7efbf.log`，SHA-256 `bc6890d7c2f4dedc0464be440e3dade60d1fde012a2d72313527dde42ea7a460`）。
  - 合入的 17 个：13 个被杀，4 个套不上（同第 1 轮以后，已移植）（`t007s7-merge-mutants-9ae7efbf.log`，SHA-256 `372dfd647b6513ba535bbfef912889042b5a8c02d761376d0c63e2ff18a326c0`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（同第 1 轮以后）（`t007s7-mutants-9ae7efbf.log`，SHA-256 `b12e6802f48742bd0faff1ba6a4af0e732d533a63d2618654f69146c20b416a4`）。

## 第 4 轮

审核 `agent/T007-title...9ae7efbf`（三点差异，重点是第 1–3 轮的修复；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261213T085911Z-r4.TEN9Rd` 里 `codex.log` 的 `model:` 行；启动脚本 `reports/runtime/t007s7-r3/t007s7-r4.sh`，SHA-256 `9a2c15f88a13dec234202f59e7007702f3776df3380b2ce68c71784a2ef0adcc`）。`reports/runtime/t007-review/t007s7-r4.json`（`review.json` 的副本，SHA-256 `2ff190971807a016d1826b581d160fca58f81279621a85a70818599320aa6877`）：要修改，1 高 2 中 0 低（第 1–3 轮 7、5、4 条高、中，又少了），没有跟进。3 条都先写用例在 `9ae7efbf` 上核实（R4-F02、F03 只缺用例，用快速变异核对缺口）：

- **R4-F01（高）先用 `/网页` 存入、再普通存入时，第二次存入的内容只按文章的偏好算。** 第 2 轮的 `settles` 取资源的 `row.settling`：第一次存入已指明文章，资源不再 settling，第二次没有指明类型的存入也就只按文章算。文章的偏好允许外发、网址的为 `disabled`，两次都继承时，合并后仍是 `inherit`，第二次的备注可以发往远程；先普通、后 `/网页` 则因 R3-F01 得 `disabled`。ADR-060 第 7 条：这次存入自己的内容按它单独存入时的算。修改：`settles` 改看网页是否还在读（`policy.BEING_READ`：资源有项在 `processing` 或 `needs_action`；`SETTLING` 也改为用它），不论资源别的存入是否指明文章；网页读完以后合并的按它的类型。
- **R4-F02（中）自带 `disabled` 的样本没有核对按网址保存以前的策略。** 保存以前只参与“以后不比以前松”的比较；预期结果已是最严的 `disabled`，以前错成 `local_only` 也能通过。修改（只改用例）：每个样本加保存以前的存储值与有效策略，逐个精确断言。
- **R4-F03（中）出口缺少网址偏好较严时仍应放行的对照。** 出口的用例只有项在处理、抓取受阻的文章；出口第一次判断若把所有文章都当作 settling，这些用例照样通过，项已结束、指明文章的文章却会被拒。修改（只加用例）：同一工作区另有在读的文章（对照：被拒），项已结束、存入指明文章的文章，本机与远程条目，网址的偏好在调用前与查名字期间收紧，实际 `send` 都放行。

修复以前在 `9ae7efbf` 上核实（脚本 `reports/runtime/t007s7-r4/before.py`，SHA-256 `4295e63d33db7db2096413c93906ff5ee296cc64369920665646874433b06038`；写入用例的 `tests.py`，SHA-256 `69cf180c70330320cfe65603ccf83ad6e5ee29f32c15f59d4df770857575caf5`；输出 `before-fix.out`，SHA-256 `e3da7bf2f0b31dd2244de9aac348c0fd50fb98a4f3ad205790aebade73cf991c`）：

1. 原来的用例（整个文件）对缺口变异：R4-F02 的变异（`settling` 时不读自带的 `disabled`）在 `test_extract_job.py`、`test_routing.py`、`test_ai_policy.py` 上退出码 0（270 个通过，放过）；R4-F03 第一次判断把所有文章当作 settling，在 `test_routing.py`、`test_egress.py` 上退出码 0（74 个通过，放过）；最后一次判断同样改，退出码 1：第 3 轮 R3-F02 的用例 `test_an_article_read_while_the_last_decision_waits_for_it_is_sent_as_its_type` 已经抓到（项在等锁期间结束的情形）。所以 R4-F03 的缺口只在第一次判断上，最后一次判断原来已有一个用例护着。
2. 写入新用例以后：R4-F01 的 7 个里“先指明文章”（`[named an article first]`）失败，其余 6 个通过（“后指明文章”本来就是较严的，网页读完以后合并的本来就按它的类型）；R4-F02 的 5 个、R4-F03 的 4 个都通过（只缺用例）。
3. 新用例对 3 个缺口变异都退出码 1：R4-F02 的 `[its own disabled]` 失败（保存以前的有效策略成了 `local_only`）；R4-F03 两个变异都让新用例的 4 个参数失败。

修复 `8a3bc9d1`（`9ae7efbf..8a3bc9d1`，写入脚本 `fix.py`，SHA-256 `d4c00b0b7ac8ffcf38fae2a19a8c1b30c184f3f6a0252c901d4a633e2f1e5ab2`）：

- `policy.BEING_READ`：资源的网页是否还在读（有项在 `processing` 或 `needs_action`）；`SETTLING` 改为文章且 `BEING_READ` 且没有存入指明文章，语义不变。
- `pipeline._merge`：在资源行锁下另读一次 `BEING_READ`（`reading`），`settles = reading and made["type"] == "article" and not named`：这次存入的内容是没有指明类型的文章、网页还在读，就按两种偏好中较严的算，不论资源别的存入是否指明文章。这次存入自己的项要到 `_source` 才挂到资源上，`reading` 看不到它。
- ADR-060 第 7 条第 3 小点，代价一条（两次存入、一次用 `/网页`，不论先后），验收三处。

提交以前的检查（`precommit.out`，SHA-256 `5259f9a398248b90fc2958a29b585f2e94b514c7689d1858794c811d18b7bc92`；脚本 `precommit.sh`，SHA-256 `260920c2bdfd1f5c1c6f7aff201b4f4f7092778ec6131a0ff6b7f5b9329c9ae7`）：抽取任务 200 个；路由、策略、入库 174 个；外发各组、意图、抓取、取消与重试 649 个，都通过；mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s7-r4.py`（SHA-256 `7524b468ab832279bc82bca16dafec395106e869bcefe20d28c78ec51695dd22`，8 个）：R4-F01 仍看资源的 settling（修复以前）、网页读完以后也按较严的算；第 2 轮 `settles` 的 3 个变异（那一行被 R4-F01 改写，移植过来：从此第 2 轮的脚本里这 3 个套不上）；R4-F02、F03 的 3 个缺口变异。

第 4 轮以后的批次：`reports/runtime/t007s7-r4/run-s7r4.sh`（SHA-256 `86bf73652e105847a1e1bece7f7a1fec14beeb1de8da23890c93ed5d25969d36`）在 `8a3bc9d1` 上；第 5 轮审核的启动脚本 `reports/runtime/t007s7-r4/t007s7-r5.sh`（SHA-256 `4141d31a001882975fe7cee40d7508e73f699bb5fe6351d37145e771988b7185`）。

### 第 4 轮以后的检查与变异测试

`8a3bc9d1` 上（脚本 `reports/runtime/t007s7-r4/run-s7r4.sh`，SHA-256 `86bf73652e105847a1e1bece7f7a1fec14beeb1de8da23890c93ed5d25969d36`；输出 `run-s7r4.out`，SHA-256 `e3b3529de2533695600ff228b6016ab21f3973abc6ca219aeaa59ac6a650453e`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r4-check.out`，SHA-256 `3562da88ab3f05fff1c36e4c532b7af1f069b23311fc84d7ea664a9260c17929`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `42d57fc1f3787e8e3fac2e05a8bc5ac4433b0bfc5a79de7ec87c983bbc4230e2`；`reports/runtime/t007s7-r4-g14-8a3bc9d1/gates.json`，SHA-256 `93603f49693942aa7fea871dff4d9da2c82f4d7c979b2ead2f3758c48e38395c`）。
- `tests/security`：2417 个通过（`r4-security.out`，SHA-256 `bf1d59fc683d094a07b9b7d087fea5439959a580d71c112f60a54beb3bef31a6`）；`tests/integration`：387 个通过（`r4-integration.out`，SHA-256 `725713e52b29dc9e2aaf5848b173e658b7cc97c9c7a4f596f55a573e1408fdd4`）。
- 分离检出上的变异：
  - 第 4 轮的 8 个：都被杀（`t007s7-r4-mutants-8a3bc9d1.log`，SHA-256 `e190559931a31c489ce1010d6744d682344edace71a81aebc339d136481bce0f`）。
  - 第 3 轮的 10 个：都被杀（`t007s7-r3-mutants-8a3bc9d1.log`，SHA-256 `53648495caa175086d7e0d163a2765bd2366e809c4f91a96d560fb52c632d845`）。
  - 第 2 轮的 14 个：11 个被杀，3 个套不上（`settles` 那一行被 R4-F01 改写，已移植进第 4 轮的脚本并被杀）（`t007s7-r2-mutants-8a3bc9d1.log`，SHA-256 `1a57615a2bb360e81045f46d525b30c4ea0b982891b097fe638cfe896d7a0b0c`）。
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-8a3bc9d1.log`，SHA-256 `4b0214304a83042f5c05b68497c2359ad3cdf1847ef154727bfc15e091d257fe`）。
  - 合入的 17 个：13 个被杀，4 个套不上（同第 1 轮以后，已移植）（`t007s7-merge-mutants-8a3bc9d1.log`，SHA-256 `847ea6b9ca2720f340bb2ccebdd61edcfaf8b1dcf0989d81e3691794ed916c4a`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（同第 1 轮以后）（`t007s7-mutants-8a3bc9d1.log`，SHA-256 `52733a8627fbfc50f244f04ebf9bfa32af53dfb964a697f7c0bf6b24ca279599`）。

## 第 5 轮

审核 `agent/T007-title...8a3bc9d1`（三点差异，重点是第 1–4 轮的修复；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261213T103451Z-r5.Y4sJye` 里 `codex.log` 的 `model:` 行与 `meta.txt`；启动脚本 `reports/runtime/t007s7-r4/t007s7-r5.sh`，SHA-256 `4141d31a001882975fe7cee40d7508e73f699bb5fe6351d37145e771988b7185`）。`reports/runtime/t007-review/t007s7-r5.json`（`review.json` 的副本，SHA-256 `6d5fefa4e08ce52c81647d2f8e50ee5d7b80a06ebb0971f7d2ace90e638beb76`）：要修改，1 高 0 中 0 低（第 1–4 轮 7、5、4、3 条高、中，又少了），没有跟进。先写用例在 `8a3bc9d1` 上核实：

- **R5-F01（高）先用 `/网页` 并自带 `remote_allowed` 存入、网页还在读时再普通存入，第二次存入的较严策略丢失。** 第 4 轮以后，第二次存入自己的有效策略按两种中较严的算（`settles`），没错；但 `merged_policy` 在同一类型、资源自带 `remote_allowed`、这次继承时让资源继承（前者的显式放行不替后者放行），资源已指明文章，合并以后只按文章继承；第 3 轮加的比较只看合并以前资源的有效策略（`remote_allowed`），不看这次存入的，于是资源成了 `inherit`、有效 `remote_allowed`，第二次存入的备注可以发往远程。网址的偏好为 `local_only` 时同样。修改：合并以后资源继承到的，与合并以前资源的有效策略、这次存入单独存入时的有效策略中较严的比较，更松就把较严的写成资源自己的 `ai_policy`。审核在内存里枚举两次存入的 576 种组合，修改以前 3 种放宽、修改以后没有；这条由下面的用例在真实 PostgreSQL 上核对。

修复以前在 `8a3bc9d1` 上核实（脚本 `reports/runtime/t007s7-r5/before.py`，SHA-256 `60582462056ba4dd28cc039b1659a6ec621311f87bc35710a72c73d8fd29218e`；写入用例的 `tests.py`，SHA-256 `8602add7f97cdedd309dee482ef98ac94d740de7ed3b1718299e332c4efb9361`；输出 `before-fix.out`，SHA-256 `8a397df87fcb10d9316a191981a587d96e454ad562f608af0d85261b9efccdf6`）：新用例 `test_a_save_naming_none_merged_with_one_naming_an_article_with_its_own_remote_allowed_keeps_the_stricter` 的 8 个参数（两种先后 × 网页在读、抓取受阻 × 网址的偏好 `local_only`、`disabled`；抓取受阻用 `http://[2001:db8::1]/a`，先核对项是 `needs_action`）里，“先指明”的 4 个失败，“后指明”的 4 个通过（第 3 轮的修复已护着）；整个 `test_extract_job.py` 只有这 4 个失败（204 个通过）。4 个都停在合并以后的断言：`('inherit', 'remote_allowed')`，应为网址的偏好（`before-assert.out`，SHA-256 `87bac85bf68be282ddcfd33853e3f613988cfb50707cf083d5b59c465e866d23`）。

修复（写入脚本 `fix.py`，SHA-256 `9f4c3818e70f72986265d63ab0e1d298fc0ee601f2ce6c11a5ac8431de3674fb`）：

- `pipeline._merge`：`floor` 取合并以前资源的有效策略与这次存入单独存入时的有效策略中较严的；合并以后资源继承到的（`after`）比它松，就把它写成资源自己的 `ai_policy`（第 3 轮只取前者）。
- ADR-060 第 7 条第 3 小点，验收一处。

审核建议的“意图任务的实际出口”没有另写用例：用例核对的有效策略取自 `policy.effective_policies`（资源行与偏好经 `policy.effective_from_rows` 算出），路由与出口的判断也由 `policy.effective_from_rows` 从资源当下的存储值算（第 1、3、4 轮的出口用例护着出口按它判断），放宽出在合并写下的存储值上。

修复提交 `f97ebcda`（`8a3bc9d1..f97ebcda`）。提交以前的检查（`precommit.out`，SHA-256 `34be149a5ce955cabe553107345103824801cd5e0ee22779727b3c3ff16b9c5e`；脚本 `precommit.sh`，SHA-256 `463bfb02f1d67539eabe7d023ae7eaca920de260859839f7cbd777bae7420836`）：抽取任务 208 个；路由、策略、入库 174 个；外发各组、意图、抓取、取消与重试 649 个，都通过；mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s7-r5.py`（SHA-256 `bc1cfbad51d224601b264b578f694797b3a596d035e7b3e701dc991b3b3f85c2`，4 个）：R5-F01 只取资源的（修复以前）、只取这次存入的（移植第 3 轮“写这次存入的”）、取两者中较松的；第 3 轮“不写合并以前的策略”（那两行被改写，移植过来：从此第 3 轮的脚本里这 2 个套不上）。

第 5 轮以后的批次：`reports/runtime/t007s7-r5/run-s7r5.sh`（SHA-256 `4252bdd73b96a958afda02ce3279f4791e485b9b0059aa9f4ca78ae015cb70a5`）在 `f97ebcda` 上；第 6 轮审核的启动脚本 `reports/runtime/t007s7-r5/t007s7-r6.sh`（SHA-256 `b763ce4411f63de928daba926ed01f5148e304abbcc7e1e959a1e76524fda92c`）。

### 第 5 轮以后的检查与变异测试

`f97ebcda` 上（脚本 `reports/runtime/t007s7-r5/run-s7r5.sh`，SHA-256 `4252bdd73b96a958afda02ce3279f4791e485b9b0059aa9f4ca78ae015cb70a5`；输出 `run-s7r5.out`，SHA-256 `cb09c4725727d8b86927bd0c1bdabe680c4e533db2e687de70d21df39c3620ed`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r5-check.out`，SHA-256 `bdb2f85b22090f717249e964f0f8754b78aaeb0528ac2caa1545b1d695b9a3a4`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `ef742c33d45a0c1fb721616464823df7155a3c21314afaa85f3aa16adb12a9b9`；`reports/runtime/t007s7-r5-g14-f97ebcda/gates.json`，SHA-256 `c97dea34f121b8132fc8c5ba285685f1a4b401d835bd89277cbd2ee354c9a225`）。
- `tests/security`：2425 个通过（`r5-security.out`，SHA-256 `fb0cd8cc55cf96259d21f64829fb2481a31422f725e8953d15575bba2555a6a5`）；`tests/integration`：387 个通过（`r5-integration.out`，SHA-256 `03d0135729538c700cfb1902715f029d8b4c67a5d72e08b48dfe4f61ff134f10`）。
- 分离检出上的变异：
  - 第 5 轮的 4 个：都被杀（`t007s7-r5-mutants-f97ebcda.log`，SHA-256 `89d5399b900e2dec93df1481dcdb0a85d79c0913cd1803d55f886eff8e2a09be`）。
  - 第 4 轮的 8 个：都被杀（`t007s7-r4-mutants-f97ebcda.log`，SHA-256 `0a2fc5597a7d388ac39375f4b13446475563175bcfaca8e4555f5a33423650f2`）。
  - 第 3 轮的 10 个：8 个被杀，2 个套不上（F01 “不写合并以前的策略”“写这次存入的”，那两行被 R5-F01 改写，已移植进第 5 轮的脚本并被杀）（`t007s7-r3-mutants-f97ebcda.log`，SHA-256 `bc05eb8873fcf64854c4781e5f82e59c4b0e507adcddc89f7695e5d4c70f58fb`）。
  - 第 2 轮的 14 个：11 个被杀，3 个套不上（同第 4 轮以后，已移植）（`t007s7-r2-mutants-f97ebcda.log`，SHA-256 `d3b09f4cf26753278895605d458195abade849bb87e4a5f807e38029d99ac60d`）。
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-f97ebcda.log`，SHA-256 `d688558a1f2c2832c2147329d06eae6f253fd1881379102f9dc0d363b43dda20`）。
  - 合入的 17 个：13 个被杀，4 个套不上（同第 1 轮以后，已移植）（`t007s7-merge-mutants-f97ebcda.log`，SHA-256 `94b0b26220e882e88671c745931a645e49e763d360bf3714aebf47fb6ce124df`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（同第 1 轮以后）（`t007s7-mutants-f97ebcda.log`，SHA-256 `5ce0ef962598384ae956110510cf7c8b345c9b6dece8736e83f6fc457cc69dae`）。

## 第 6 轮

审核 `agent/T007-title...f97ebcda`（三点差异，重点是第 1–5 轮的修复；xhigh，gpt-6.3-astra：审核目录 `codex-review-20261213T121841Z-r6.kGojmM` 里 `codex.log` 的 `model:` 行与 `meta.txt`；启动脚本 `reports/runtime/t007s7-r5/t007s7-r6.sh`，SHA-256 `b763ce4411f63de928daba926ed01f5148e304abbcc7e1e959a1e76524fda92c`）。`reports/runtime/t007-review/t007s7-r6.json`（`review.json` 的副本，SHA-256 `e99a984ccb793d7f7fc0418fa1c290998f76aefa6963b10066e4a237a899eb66`）：要修改，0 高 3 中 0 低（第 1–5 轮 7、5、4、3、1 条高、中；这轮比上轮多，是第一轮不减少；第 7 轮再不少于 3 条就停审），没有跟进。3 条都先写用例在 `f97ebcda` 上核实（R6-F02、F03 只缺用例，用探针与快速变异核对缺口）：

- **R6-F01（中）结束项的写入不锁资源行，出口的最后一次判断管不住它。** 第 3 轮以后，最后一次判断先锁资源行（FOR SHARE）、再读项，锁一直持有到请求写完；抽取的写回结束项以前锁资源行（FOR UPDATE），排在请求之后。但 `pipeline.end_fetch` 只锁存入行：抓取收到视频（只留链接，D09）、抽取没写版本就结束（`extracting._ended`）时，项从 `processing` 变 `succeeded` 不等资源行；只能保存的调用方取消存入（`cancelIngestion`）也只改项。项结束以后文章不再“还可能按网址保存”，策略变成文章的；请求写出期间它们照样提交，请求用的是之前较严的路由（例如私有槽的本机模型，而公开槽为空、本不该生成）。没有内容因此更容易发到第三方，但与 ADR-031 第 2 条“最后一次判定以后的修改等请求写完”不一致。修改：`end_fetch` 在锁存入行以后、改项以前锁资源行（`pipeline.HOLD_RESOURCE`，FOR NO KEY UPDATE，与 FOR SHARE 互斥，不挡外键检查的 FOR KEY SHARE），抓取与抽取的各条结束路径都经过它；只能保存的调用方取消存入时，在改存入与项以前按 id 顺序锁住要结束的项（`processing`、`needs_action`）的资源（`api.ingestions.ENDING`）；能删除的照旧由 `MADE` 锁住存入造的资源，在提交以前，已经排在请求之后。
- **R6-F02（中）第 5 轮“抓取受阻”的用例没有读到网页。** 用的是始终受阻的地址，第二次存入只合并，不重新抓取；最后的 `run()` 什么也没读，只核对了已经断言过的类型与策略。非受阻分支也没核对抽取成功。修改（只改用例）：受阻时先找不到网页（404），合并以后放上网页、`refreshResource` 重新抓取；两个分支都核对第一次存入的项 `succeeded`、第二次的 `duplicate`，抽取任务成功，资源是 `ready` 的文章、当前版本是写下的那个，再核对策略。
- **R6-F03（中）“合并先持锁”的并发用例分不出合并提交与回滚。** 资源原来就自带 `local_only`，用例最后只核对 `local_only`；合并在锁到以后出错，项回滚到保存点、记失败，存入任务照样结束，用例照样通过。修改（只改用例）：保留第二次存入，核对它 `completed`、项 `duplicate` 并指向原资源、资源的 `revision` 与 `user_revision` 各加一、偏好已写成 `disabled`，再核对策略。

修复以前在 `f97ebcda` 上核实（脚本 `reports/runtime/t007s7-r6/before.py`，SHA-256 `51a87123409de87b4f0bcfe4d10c0425c5abf2c75036444be659d4fceb4f55f2`；写入用例的 `tests.py`，SHA-256 `75f770c28a19bcc7a4c0d04a61753185cb12010119974087cfc0c003076dd96f`；输出 `before-fix.out`，SHA-256 `d28f3d805ac10f719333ca474b3d297247a79a8cf05e72b9dc457cb643a6b5db`）：

1. 原来的用例：
   - R6-F02 探针：在第 5 轮用例的末尾加一句“网页已读”（资源 `ready`）。“抓取受阻”的 4 个参数失败，资源仍是 `needs_action`，说明网页始终没读。
   - 两个缺口变异都骗过了原来的用例：
     - R6-F02 的变异：重新抓取的写回把资源的策略改回 `inherit`。整个 `test_extract_job.py` 与 `test_refresh_api.py` 244 个通过。
     - R6-F03 的变异：合并拿到锁以后、写资源以前抛错并回滚。该用例照样通过。
2. 写入新用例以后：
   - R6-F01 的 `test_an_item_ended_while_a_request_carrying_its_resource_is_written_waits_for_it`：两个参数（抓取回复是视频、只能保存的调用方取消）都失败，项结束时没有等资源行（“the item's end never waited”）。
   - R6-F02、F03 改写后的用例通过：只缺用例，产品代码的行为本来对。
3. 新用例对两个缺口变异都失败（都被杀）：
   - R6-F02 的变异：受阻的 4 个参数停在 `('inherit', 'remote_allowed')`。
   - R6-F03 的变异：第二次存入是 `failed`，不是 `completed`。

修复（写入脚本 `fix.py`，SHA-256 `f1afbd16c68b89fae064e6d38f399cfad5225e7cd45198c6ca97b685600464ec`）：

- `pipeline.HOLD_RESOURCE`：`end_fetch` 先锁存入行，再锁资源行（FOR NO KEY UPDATE），然后才改项。抓取与抽取结束项都经过这里。
- `api.ingestions.ENDING`：只能保存的调用方取消存入时，在改存入与项以前，按 id 顺序锁住要结束的项（`processing`、`needs_action`）的资源。能删除的调用方不变：`MADE` 照旧在提交以前锁住存入造的资源。
- 锁的先后：
  - 抓取与抽取的写回：存入 → （工作区）→ 资源 → 项；
  - 取消：存入 → 任务 → 资源 → 项；
  - 合并：工作区 → 资源。
  三者先后一致。
- ADR-060：第 7 条第 1 小点补上“结束项的写入先锁资源行”；代价多一条，即多锁一次资源行，最长等到那次调用的截止时间；验收改了三处。

修复提交 `1c4eb45e`（`f97ebcda..1c4eb45e`）。提交以前的检查（`precommit.out`，SHA-256 `d407ffa3ab8cbff7783412064b025a94ddaf707c42bcf55559f30b3f12967d16`；脚本 `precommit.sh`，SHA-256 `0bf1292f51d22eba9d2922be393c3930ce20a32b666d0e95f222dba609a424a3`）：抽取任务 208 个；路由、策略、入库 174 个；外发各组、意图、抓取、取消与重试、重新抓取 687 个，都通过；mypy、`ruff check backend tests`、`ruff format --check backend tests` 通过；manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main` 通过。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s7-r6.py`（SHA-256 `dd7b650817aceb0b2fe974d1eb42b944d479c9c582e6190b57335467a613d85b`，6 个）：
- R6-F01：抓取不锁资源行、抓取按 FOR KEY SHARE 锁；只能保存的取消不锁资源行、按 FOR KEY SHARE 锁；
- R6-F02、F03：上面两个缺口变异。

第 6 轮以后的批次：`reports/runtime/t007s7-r6/run-s7r6.sh`（SHA-256 `a03931213a6ea83275f71d3a891c2e86e697355a19623e186543d6076ae2e5b0`）在 `1c4eb45e` 上；第 7 轮审核的启动脚本 `reports/runtime/t007s7-r6/t007s7-r7.sh`（SHA-256 `d2c2507276f99b0534673c2530b91bb4cd7ad15844cfc9338faf7528179afe79`）。

### 第 6 轮以后的检查与变异测试

`1c4eb45e` 上（脚本 `reports/runtime/t007s7-r6/run-s7r6.sh`，SHA-256 `a03931213a6ea83275f71d3a891c2e86e697355a19623e186543d6076ae2e5b0`；输出 `run-s7r6.out`，SHA-256 `8aa4e54e6052950ee1bff9d6ccb1988772773c75234579034e731e94e5157851`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r6-check.out`，SHA-256 `17ea0204703f9366af689349be680682d84c650bde9f64e2440de0c44f36141f`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `033aac48eb3a5968614fe2feb71a513bc0d290c27dc51ada8b9c82155e1befe0`；`reports/runtime/t007s7-r6-g14-1c4eb45e/gates.json`，SHA-256 `fbd6b10624b1a3fc21d7953f5f5343a74f0646c843a083d94e77ec256e32e804`）。
- `tests/security`：2427 个通过（`r6-security.out`，SHA-256 `c1d34a9c475c93d6ebc1492918c3d53f34168ba020350fd1253a6da6203d5bfb`）；`tests/integration`：387 个通过（`r6-integration.out`，SHA-256 `08c39df97bb94ef4179aec88dd0f00b01b9a7143bf0a68efff93bbf345fc3923`）。
- 分离检出上的变异：
  - 第 6 轮的 6 个：都被杀（`t007s7-r6-mutants-1c4eb45e.log`，SHA-256 `0dec5f3b36e74842bffc35982a148a339e3f00b0e71a1e54431b9428f1f96989`）。其中“只能保存的取消先改项、后锁资源”只删了 `ENDING` 那一行，留下一个空的 `if`，是收集用例时的缩进错误杀掉的（退出码 4），不是用例杀的；第 7 轮的脚本改成把整块挪到 `CANCEL_ITEMS` 之后，见 R7-F02。
  - 第 5 轮的 4 个：都被杀（`t007s7-r5-mutants-1c4eb45e.log`，SHA-256 `175a26760850088d075f30473233dced11a67d2b888ee296802f0deff5fdff35`）。
  - 第 4 轮的 8 个：都被杀（`t007s7-r4-mutants-1c4eb45e.log`，SHA-256 `cf4a81be14d3d5ebd029a1f1dd536c48c904849d89f844ad3fb32b69e58201b1`）。
  - 第 3 轮的 10 个：8 个被杀，2 个套不上（同第 5 轮以后，已移植）（`t007s7-r3-mutants-1c4eb45e.log`，SHA-256 `a069626b413e4f6d7495b23d2d067bde64f114ef4a976b6d25aefb7e32478654`）。
  - 第 2 轮的 14 个：11 个被杀，3 个套不上（同第 4 轮以后，已移植）（`t007s7-r2-mutants-1c4eb45e.log`，SHA-256 `67bcefa7282ffd6989c0322a0545e5860dbd9e725baf111b5741cf980a9d6c10`）。
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-1c4eb45e.log`，SHA-256 `9be81d6241b46caa70a6fae673efce17d4b4a2f50045fe81bfd88271da5edf6c`）。
  - 合入的 17 个：13 个被杀，4 个套不上（同第 1 轮以后，已移植）（`t007s7-merge-mutants-1c4eb45e.log`，SHA-256 `78806ead4c43d1a47c67e6cc1136be8d385910aa60d98109418ef5861d7ea35c`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（同第 1 轮以后）（`t007s7-mutants-1c4eb45e.log`，SHA-256 `2bc46fc437af3521da80c445e2efe5f291b6631edb640cc4a99e043fc862af2b`）。

## 第 7 轮

审核 `agent/T007-title...1c4eb45e`，用三点差异，重点是第 1–6 轮的修复。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T141031Z-r7.h7GpMq` 里 `codex.log` 的 `model:` 行与 `meta.txt`。启动脚本 `reports/runtime/t007s7-r6/t007s7-r7.sh`，SHA-256 `d2c2507276f99b0534673c2530b91bb4cd7ad15844cfc9338faf7528179afe79`。`review.json` 的副本是 `reports/runtime/t007-review/t007s7-r7.json`，SHA-256 `38536ca835818c3f6f3a5e3d94784d1c71385d7b3b94ec0819f8a81efda96440`。

结论：要修改，1 高 2 中 1 低。第 5、6、7 轮的高、中级条数是 1、3、3，连续两轮没有减少，按收敛检查停审（SKILL 第 5 条）。第 7 轮的意见核实以后照常修复，再对 `1c4eb45e..HEAD` 的修复差异做一次收口复核；收口复核不通过就记 BLOCKED，不再追加复核。另有 1 条跟进，见 R7-F01。

4 条都先在 `1c4eb45e` 上核实。R7-F01 写会失败的用例；R7-F02、F03 只缺用例，用缺口变异核对：

- **R7-F01（高）取消等资源行以后，没有再核对调用方。**
  - 第 6 轮加的 `ENDING` 在 `still_signed_in` 之后才执行。带着资源的请求正在写出时，`ENDING` 会等，最长到那次调用的截止时间。等到以后，代码直接写存入、任务与项。
  - 等待期间凭据可能到期，用户或工作区也可能被停用。凭据行的锁只挡得住撤销，挡不住这两种。这与 `auth.still_signed_in` 的约定不符：等过锁的写入者，写以前要再核对。
  - 跟进事项：能删除的调用方在 `MADE`（锁住存入造的资源，第 6 轮以前就有）之后也会等，再移进回收站、提交。这是同一类问题，一并修改。
  - 修改：两处等锁以后都再调用 `still_signed_in`。只能保存的调用方放在 `ENDING` 之后、第一次写入以前；能删除的调用方放在 `MADE` 之后、移进回收站以前。
- **R7-F02（中）第 6 轮的并发用例不能证明先锁资源、再改项。**
  - 另一个连接只读已提交的 `processing`。把 `HOLD_RESOURCE` 挪到 `END_FETCH` 之后（或把 `ENDING` 挪到 `CANCEL_ITEMS` 之后），写入方照样等资源行，最终状态也一样，用例照样通过。
  - 取消那一组只覆盖 `processing`，去掉 `ENDING` 里的 `needs_action` 也不会失败。这种项确实会出现：抓取受阻以后 `refreshResource` 重新排队，worker 还没接手时，取消会经 `again` 结束它。
  - 修改（只改用例）：
    - 写入方等资源行时，持锁的事务用 `FOR NO KEY UPDATE SKIP LOCKED` 核对项还没被它锁住；
    - 在 `test_refresh_api.py` 另加上述“受阻、重新排队、还没接手”的取消用例。
- **R7-F03（中）合并以后策略不变的用例，在合并失败时照样通过。**
  - `pipeline._item` 把合并的失败回滚到保存点、项记失败，存入任务照样结束。网页读完以后合并的样本、没有指明类型的合并样本，只核对类型与有效策略，这两样与合并以前一样。
  - 修改（只改用例）：用 `merged_into` 核对第二次存入 `completed`、项 `duplicate` 且指向原资源、资源的两个修订号各加一。同一参数化用例的其余合并样本也核对。
- **R7-F04（低）变更记录写宽了较严偏好的适用范围。**
  - 修改：`docs/29` 按 ADR-060 第 7 条补上三个条件：`inherit`、还可能按网址保存、只在按网址继承会放宽时才写成显式策略。

已知没有改的：
- `pipeline.reopen_fetch` 在 worker 接手重新排队的抓取时，先把项从 `needs_action` 改回 `processing`，再写资源。重新排队来自管理员重试或 `refreshResource`。
- 两种状态都算网页还在读，策略不变。随后写资源（`UNBLOCK_RESOURCE`）时，同样等带着这个资源的请求写完。

修复以前在 `1c4eb45e` 上核实。脚本 `reports/runtime/t007s7-r7/before.py`，SHA-256 `aeccc0c031630059708d1320e958941a619d6203c5f9e49e9ccc32990e0c25af`；输出 `before-fix.out`，SHA-256 `91669f5625ceacab1bb77a14e3688dfb629b6da151a1db540984d89fb111e926`。补充核对 `before-extra.py`，SHA-256 `17249af05735ccd5467a0810aa3eca7d5b26cad7b938e840307a2800a45e8320`；输出 `before-extra.out`，SHA-256 `fa294edbd15c3dcb689b60d0bf012884b1c3fb0992605a47e36bda6a6da70a7c`。写入用例的 `tests.py` 是补充核对用的终版，SHA-256 `187ffb2b1097000e823e3e8d9e5faec3af7652b21092d89d50fca57722d6bffd`。

1. 原来的用例对缺口变异：
   - R7-F02，抓取先改项、后锁资源（`HOLD_RESOURCE` 挪到 `END_FETCH` 之后）：用例照样通过（2 个）。
   - R7-F02，只能保存的取消先锁存入的项行、再锁资源行：用例照样通过（2 个）。这是补充核对，在变异检出的干净 `1c4eb45e` 上跑。
     - before.py 原来用的变异是把 `ENDING` 挪到 `CANCEL_ITEMS` 之后，不准确：那时项已是 `cancelled`，`ENDING` 一个资源也锁不到，所以原来的用例因为“没有等”就抓到了它。
     - 审核里“挪到 `CANCEL_ITEMS` 之后照样通过”的说法字面上不成立，但所指的缺口（先锁项、后锁资源，用例分不出）成立。
   - R7-F02，`ENDING` 去掉 `needs_action`：`test_fetch_job.py` 与 `test_refresh_api.py` 116 个照样通过。
   - R7-F03，合并拿到锁以后回滚：两个样本照样通过。
2. 写入新用例以后，修复以前：
   - R7-F01 的 `test_a_cancel_whose_caller_ended_while_it_waited_for_a_resource_s_row_changes_nothing`：6 个参数都失败，取消返回 200 `{"ok":true}`，不是 401。
     - before.py 第一次跑时，用例用 `test_cancel_retry_api.code` 读错误码，遇到 200 的正文抛出 `KeyError: 'error'`。
     - 用例改成先断言状态码、带上正文，补充核对重跑才得到上面的失败。
   - R7-F02、F03 的新用例通过：只缺用例，产品代码的行为本来对。
3. 新用例对缺口变异都失败（都被杀）：
   - 抓取先改项、取消先锁项：等资源行时，持锁事务用 `SKIP LOCKED` 已拿不到项（“the item was taken before its resource”）。
   - 去掉 `needs_action`：重新抓取以后的取消没有等（“the requests never waited”）。
   - 合并回滚：第二次存入是 `failed`，不是 `completed`。

修复（写入脚本 `fix.py`，SHA-256 `438036f500245506c70b41457b217a7a33a8af6893b32e88f450fb937662afea`）：
- `cancelIngestion`：只能保存的调用方在 `ENDING` 之后、第一次写入以前，能删除的调用方在 `MADE` 之后、移进回收站与提交以前，各再调用一次 `still_signed_in`。
- `docs/29`：变更记录按 ADR-060 第 7 条收窄（R7-F04）。
- ADR-060：
  - 第 7 条第 1 小点补上取消等到资源行以后再核对调用方；
  - 合并样本写明核对合并已提交；
  - 验收补上三项：等的时候还没锁住项；重新抓取以后的取消；调用方失效时返回 401。

变异测试脚本 `reports/runtime/t007-mutants/mutants-t007s7-r7.py`（SHA-256 `44a5afecdabf9b9bb5f2bcec1c4ba3858a87fea411e38d7de29851620687e472`，6 个）：
- R7-F01：去掉两处再核对；
- R7-F02：抓取先改项；只能保存的取消先锁项（准确的那个）；`ENDING` 去掉 `needs_action`；
- R7-F03：合并拿到锁以后回滚。

修复提交 `475f0bd4`（`1c4eb45e..475f0bd4`）。提交以前的检查全部通过（`precommit.out`，SHA-256 `d01b17b48a4e146c245ea9228717d19215e2e38b2dfa513bc4cc01a6717a5c9d`；脚本 `precommit.sh`，SHA-256 `4ab44940ec836addd6c4f3c4cd79703f210f9e5d3178de2619c3974a3b111e38`）：
- 抽取任务 208 个；路由、策略、入库 174 个；
- 外发各组、意图、抓取、取消与重试、重新抓取 694 个（多出的 7 个是本轮新加的）；
- mypy、`ruff check backend tests`、`ruff format --check backend tests`；
- manifest、`gen_docs.py --check`、`check_contract_adr.py --base origin/main`。

第 7 轮以后的批次：`reports/runtime/t007s7-r7/run-s7r7.sh`（SHA-256 `ec94d25f9a38f39035eed1a543a1d641e7f12b4ba105f9eb217c2afed4ed1f5e`）在 `475f0bd4` 上。收口复核的启动脚本 `reports/runtime/t007s7-r7/t007s7-closing.sh`（SHA-256 `9a97e5386a0b4701352523c587ce0560a158d8dd9efe4c0912b194433a056c15`），只审修复差异 `1c4eb45e..475f0bd4`。

### 第 7 轮以后的检查与变异测试

`475f0bd4` 上（脚本 `reports/runtime/t007s7-r7/run-s7r7.sh`，SHA-256 `ec94d25f9a38f39035eed1a543a1d641e7f12b4ba105f9eb217c2afed4ed1f5e`；输出 `run-s7r7.out`，SHA-256 `1c534814d2f68af01a62ddd11128f0888af3b9c43615d80526541dc832f8e789`）：
- 工作树里的整套检查：`tests/unit` 与 `tests/contract` 1821 个通过，沙箱用例 163 个通过；ruff、格式、mypy 通过；manifest、reference、design 三档通过，`gen_docs.py --check` 一致，docs 档只有已知的那 1 个失败（`r7-check.out`，SHA-256 `6f7db8fe878796c253ff5246b60ad2b904d1a28b201dad4731349fdb95e31224`）。
- 门禁 G1、G4：G1 通过（`npm run check` 退出码 0，前端单元测试 792 个、扩展 3 个通过），G4 通过（端到端 190 个）（`gates-g14.out`，SHA-256 `3d4e431729c54084a364d7c2cea68c18c942d85a30b12e9c56a807e9d9198414`；`reports/runtime/t007s7-r7-g14-475f0bd4/gates.json`，SHA-256 `4dfbb88a27aa9a6dd738caf8b0fe9dc5a02474f29c3362775d70ea165f122746`）。
- `tests/security`：2434 个通过（`r7-security.out`，SHA-256 `af038f017d3ac87139dc55545a1a84487a6a2ab33429968b921e5f56bc65d66d`）；`tests/integration`：387 个通过（`r7-integration.out`，SHA-256 `67349d768e14bf63ca359a8f91f4639006ab13c87d1828e2534973ff7c5f4b34`）。
- 分离检出上的变异：
  - 第 7 轮的 6 个：都被杀，都是用例失败（退出码 1）（`t007s7-r7-mutants-475f0bd4.log`，SHA-256 `4d174288a5ff2e2f57aeedecca450268a6ea213f5933b9e94dd0959eb03c9fe5`）。合并回滚那个只跑两个样本，输出里没有“passed”，所以日志的末尾是空的。
  - 第 6 轮的 6 个：都被杀（`t007s7-r6-mutants-475f0bd4.log`，SHA-256 `e233d06d43f6bad736a0a0913f13a5ecb6ad869b55b446512aef4c6cba77de93`）。修复以后，只删 `ENDING` 一行的变异不再留下空的 `if`（同一块里还有 `still_signed_in`），是用例杀的。
  - 第 5 轮的 4 个：都被杀（`t007s7-r5-mutants-475f0bd4.log`，SHA-256 `b6856beb83a850d12c257365159eb2cd09981f67f0084c46063978e41526d455`）。
  - 第 4 轮的 8 个：都被杀（`t007s7-r4-mutants-475f0bd4.log`，SHA-256 `98e8dea84260f6ad53de0bd76ae1e6bd43334a5efef428b31d07f2466f6c0844`）。
  - 第 3 轮的 10 个：8 个被杀，2 个套不上（同第 5 轮以后，已移植）（`t007s7-r3-mutants-475f0bd4.log`，SHA-256 `9d7e435d49dff09098e1a6baa85af96a3116d3e4887a9140b3e9e18ab992cbdc`）。
  - 第 2 轮的 14 个：11 个被杀，3 个套不上（同第 4 轮以后，已移植）（`t007s7-r2-mutants-475f0bd4.log`，SHA-256 `4e726c3055d5168f1612640751b9b79cbcf347cf7dd9aa67edc1b8595857a9b1`）。
  - 第 1 轮的 43 个：都被杀（`t007s7-r1-mutants-475f0bd4.log`，SHA-256 `21451de4bb0e2cdc6819b4c52132014e1e46cec1c61d4fb878b7edf535cc19f6`）。
  - 合入的 17 个：13 个被杀，4 个套不上（同第 1 轮以后，已移植）（`t007s7-merge-mutants-475f0bd4.log`，SHA-256 `f47a9677f04c2a843dd5c4bb9add515b158f2c8b86456f23f58395621c228b45`）。
  - 本片原来的 10 个：5 个被杀，5 个套不上（同第 1 轮以后）（`t007s7-mutants-475f0bd4.log`，SHA-256 `ad00a4c848106848c005d40aca9fbd1f5384c3b5a4cae74420b8bf2cd02d8fb2`）。

## 收口复核

只审第 7 轮的修复差异 `1c4eb45e..475f0bd4`。模型 xhigh，gpt-6.3-astra，依据是审核目录 `codex-review-20261213T161055Z-rclosing.j0mLgi` 里 `codex.log` 的 `model:` 行与 `meta.txt`。启动脚本 `reports/runtime/t007s7-r7/t007s7-closing.sh`，SHA-256 `9a97e5386a0b4701352523c587ce0560a158d8dd9efe4c0912b194433a056c15`。`review.json` 的副本是 `reports/runtime/t007-review/t007s7-closing.json`，SHA-256 `7301cd9722da2b0c8ee778ddaf4ba8726d18d91a3e94f36501386d2c85880635`。

结论：**通过**，0 高 0 中 0 低。原话：“可合并。R7-F01 至 R7-F04 的修复符合预期，未发现新增高、中级缺陷。”

没有核查的（审核自己写明）：
- 按只读要求没有跑会写数据库与临时文件的 pytest，PostgreSQL 的并发先后只做了静态核查；这些用例在提交以前的检查与第 7 轮以后的批次里跑过。
- 没有重新审查修复范围以外的 T007 实现。

跟进 1 条，在收口复核以后统一修改（只改文档）：ADR-060 末尾“影响的文件”补上 `backend/app/api/ingestions.py` 与 `tests/security/test_refresh_api.py`。

第 7 片的审核到此结束：第 1–7 轮的高、中级是 7、5、4、3、1、3、3，第 7 轮停审，收口复核通过。本片叠在第 6 片（`agent/T007-title`，收口复核不通过，BLOCKED）上，第 6 片以下的 T007 第 1–3、5 片与 T006 第 4 片也是 BLOCKED，所以本片的 PR 要等它们处理完；ADR-060 改了 `docs/26_ADR.md`，按合并分级由人合并。
