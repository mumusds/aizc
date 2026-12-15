# ADR-045：M1 出关时留给人定的事

人在 2026-12-08 授权代理按自己的建议决定并执行 M1 报告“待人决定”里的各项（原话：“遗留的工作你深入思考，给出科学准确的建议，然后按你的建议执行，需要我授权的我授权，需要我做的你代替我做。”）。决定与理由见 `docs/26_ADR.md` 的 ADR-045。

## 补做的两次收口复核（2026-12-08）

M1 报告“审核回顾”记了两片停审以后的修复没有再审。2026-12-08 各补做一次收口复核，只审那段修复差异。审核在 main 上那两个提交的临时工作树里进行（`git worktree add --detach`），力度 xhigh。

| 受审的修复 | 结果 | 原始结果（`reports/runtime/adr045/`，未入库） | `review.json` 的 SHA-256 |
|---|---|---|---|
| T037 第 1 片：`fe1d09d..b0cb7eb`（`1a2df68`、`b0cb7eb`） | 高 1、中 1、跟进 1 | `codex-review-20261208T154152Z-rclosing.3NpA1z` | `ff3ee46c4688422be8175a3f9bd4acc1aa06aa467c4558d954968a9c180c9565` |
| T061 登录页与设置：`f0ec6e6..93b78b9`（`4d77e9d`、`93b78b9`） | 高 1、中 2、跟进 1 | `codex-review-20261208T154156Z-rclosing.B1UbKu` | `a7eb86762352765633e176d5d0de0fc38ef39c5df59ee195011d56efef07022e` |

### T037 第 1 片

| 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|
| 高 | 全角右方括号 `］`、中文右引号 `”` 与省略号 `……` 封住链接时，重复出现的密钥留在明文标签里 | 成立，按意见里的输入推演两份实现的标点表，都没有这三种 | （第 4 轮 R4-2 补充：这里说的是产品；原型 `design/web/app2.js`、`design/extension/app.js` 会把标签存进本机 localStorage，见 ADR-045 第 12 条）产品里现在标签只在内存里算出，不存也不发：`backend/app/detect.py` 的调用方（`api/ingestions.py:65`、`pipeline.py:789`、`detect.py:355`、`detect.py:373`）与网页（`App.tsx:232`、`App.tsx:327`）都只用 `strength`。标签要等 T045 接上保险箱、写进 `VaultItemWrite.label` 才落库。所以按 ADR-045 第 12 条，由 T045 的第一步写进向量正例，再改两份实现，不在这里补 |
| 中 | 只登记第一个截点的实现也能通过新增用例 | 成立：新增用例的输入只在第一个标点处截一次 | 同上，写进向量 |
| 跟进 | Markdown 强调符包住的短值（`__abc__`）留在标签里 | 记下 | 同上 |

误报 0 条。修复带进来的新问题：高级那条是这处修复没有覆盖到的标点，不是修复造成的，记 0。

### T061 登录页与设置

| 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|
| 高 | 写入被拒（`csrf_failed`）以后问谁登录着，这次复查超时或得到 401 以外的失败时，页面一直显示旧账号与已打开的改密表单 | 成立：`frontend/apps/web/src/session.tsx` 的 `recheck` 在 401 以外的失败时直接返回，不改会话状态 | 与 M1 已知的“跨标签页”问题同类。这块原先审了 9 次都没有收敛（各轮 8、8、8，收口复核 4，再复核 4、3、2、2、2，`reports/evidence/T061/review-signin.md`），补做的是第 10 次，按审核规则第 5 条换写法：由 T063 用跨标签页的通知重做，验收里写明“复查得到 401 回到登录页；超时或得到 401 以外的失败，显示连不上并可以重试”（ADR-045 第 4 条，R063） |
| 中 | 已被取代的复查仍占用跨标签页的回合，并在拿到回合以后发出 `/auth/me` | 成立（第 2 轮 R2-02 更正，原记为误报）：受审的 `93b78b9` 里 `session.tsx` 第 125 行先发请求、第 126 行才比较会话；发请求之前比较是后来 `048c741`（T035 第 2 片第 8 轮）加上的，当前 main 已经不发 | 不再改；T063 的验收照样写明“已被别的回合取代的复查不发请求” |
| 中 | 改写后的用例没有验证复查进行中的互斥与剩余时限 | 成立 | 写进 T063 的步骤：复查挂起期间别的标签页要等着，复查用的是这一回合剩下的时限 |

误报 0 条（原记 1 条，第 2 轮更正）。修复带进来的新问题：高级那条的路径在修复之前就有，记 0；被取代的复查仍发请求，是这处修复让复查排队带进来的，记 1；用例那条是这处修复改写用例带进来的，记 1；共 2。

## 本 PR 的审核

每次审核记三个数（审核规则第 11 条）：高、中级条数，误报条数，修复带进来的新问题条数。力度 xhigh（合同与护栏）。

### 第 1 轮

- 审核的提交：`origin/main...beddafc`
- 结论：changes_requested；高 2、中 6、低 0
- 原始结果：`reports/runtime/codex-review-20261208T155729Z-r1.UNhzX3/review.json`（未入库），SHA-256 `04b4315774fcb2fb8f1dcd1832ef2ef4300f06074c90ccc07310a04736927655`
- 三个数：高中级 8，误报 0，修复带进来的 0（第 1 轮）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 第 5 条让 `live_search_guard=false` 只关预判，正在输入的口令片段（向量里的 `password: x`）就会发出；“检索可能经远端嵌入”与 D15、`ai_settings.py` 只许 host 嵌入不符 | 成立 | 第 5 条改为防护不能关：字段保留、设为 false 不改变行为，设置页不提供开关；OpenAPI 两处说明随之改；删去远端嵌入的理由；T045 的第一步去掉给 `live_search_allowed` 加参数 |
| R1-02 | 高 | 只给 OpenAPI 的 `ContentBlock` 加了长度上限，`contracts/content.schema.json` 的 `Block` 没加，同一个块两份合同结论不同 | 成立 | `Block` 的 `id` 加 82、`content_hash` 加 64；第 11 条与受影响的文件写明 |
| R1-03 | 中 | R063 把复查得到 401 也写成“连不上”；401 表示已经退出（`session.tsx:150`） | 成立 | 验收改为：401 回登录页，超时或 401 以外的失败显示连不上并可以重试；T063 的步骤与本记录的引文一并改 |
| R1-04 | 中 | 文档写 `CURSOR_EXPIRED`，实现与测试是小写的 `cursor_expired`（`search.py:367`、`test_search_api.py:366`） | 成立；大写的说法在 docs/07 里原本就有 | ADR 与 docs/07 写成错误码 `invalid_request`、`cursor_expired`，都是 422 |
| R1-05 | 中 | T037 记的有意差异是七处（还有空白取并集），ADR 只认六处；“都拦得多”不成立（IP 只认 ASCII 数字更窄） | 成立 | 改为七处，理由改写为有宽有窄、本来就不一致 |
| R1-06 | 中 | T063 要求点开“最近存入”进入资源，阅读页归 T008，依赖里没有它 | 成立 | T063 依赖加 T008；验收写明进入阅读页（T008） |
| R1-07 | 中 | `goal.md` 与 `docs/27_RELEASE_CHECKLIST.md` 仍写 R001–R062，`validation/test_drift.py` 要求目标文档里出现旧范围 | 成立 | 三处改为 R001–R063 |
| R1-08 | 中 | 第 10 条说撤权“原因里写明”，`run_gates.py` 对非零退出只写退出码 | 成立 | 改为如实写：门禁结果只有“退出码 4”，撤权的理由在命令日志里 |

### 第 2 轮

- 审核的提交：`origin/main...9a44f2c`，重点 `beddafc..9a44f2c`
- 结论：changes_requested；高 1、中 7、低 1；跟进 2
- 原始结果：`reports/runtime/codex-review-20261208T160937Z-r2.ksgxQR/review.json`（未入库），SHA-256 `0046228c030689158a9b5989fda1f246ed9fe8fe77bc9f36763a1a7fd89df7ab`
- 三个数：高中级 8，误报 0，修复带进来的 0（R2-01 的三个 `maxLength` 在第一个提交 `a13b5a1` 里就有，不是第 1 轮的修复带进来的；原记为 1，第 3 轮更正）
- 修复提交：`bfc6b6f`（合同与文档）、`e554c34`（接口模型与用例）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | OpenAPI 给 `AISettings.revision`、`AIProvider.version`、`TestProviderRequest.provider_version` 加了 `maxLength`，`backend/app/api/schemas.py` 的模型没有，`tests/contract/test_auth_contract.py` 逐项比对会失败 | 成立：`uv run --frozen python -m pytest -q -x tests/contract/test_auth_contract.py` 在 `9a44f2c` 上失败（`AIProvider`）。第 1 轮只跑了规格校验，没跑产品的合同测试 | 三个字段加上 `max_length`（`e554c34`）；`tests/contract` 132 个通过 |
| R2-02 | 中 | T061 收口复核那条中级，按受审的 `93b78b9` 是成立的，记录用后来的代码判成误报；“审了 13 次”没有对应记录 | 成立：`git show 93b78b9:frontend/apps/web/src/session.tsx` 第 125–126 行；`review-signin.md` 列了 9 次 | 上面 T061 一节改为成立、误报 0、修复带进来的 2；次数改为 9 次加补做的 1 次，ADR 同改 |
| R2-03 | 中 | R063 要求“最近存入”每行点开进阅读页，保险箱条目（`secret`）没有正文，阅读器不处理它（docs/10 第 78 行） | 成立；`listResources` 只能按一种类型筛选，排除不掉 `secret`；原型的保险箱条目不在资源列表里 | R063 与 T063 的验收：这种行只显示标签与种类，不能点开，入口由 T044 接上；T044 的步骤与 ADR 第 4 条同改 |
| R2-04 | 中 | T041 的新步骤写“当天待办”的数字，原型 `design/web/app.js` 的 `dueCount` 数的是状态为 `sent` 的提醒，不按日期 | 成立 | 步骤改为已到点、还没处理的提醒数（状态为 sent，与原型相同） |
| R2-05 | 中 | 第 11 条说运行时会拒绝带换行的块 id，但还没有块的运行时模型；T007 只按 `content.schema.json` 校验 | 成立：`AISettings.revision` 的模型确实拒绝 `"12\n"`（pydantic-core 的 `$` 只认文本末尾，已试），块 id 没有模型 | 第 11 条分开写：`revision` 由接口模型拒绝；块 id 由 T007 整串匹配，写进 T007 的步骤 |
| R2-06 | 中 | 防护“不能关”没有用例：网页的用例只用 `live_search_guard: true` | 成立 | `home.test.tsx` 的“what live search may not send is never sent”对 true 与 false 各跑一遍，末尾再确认普通查询照常发出；变异检查：把 `App.tsx:170` 的 `liveSearchAllowed(typed)` 换成 `true`，两个用例都失败（已改回） |
| R2-07 | 中 | ADR 说 `test_contracts.py` 检查“T099 依赖全部任务”，实际没有这条断言 | 成立 | 加断言：T099 依赖除 T000 以外的全部任务；在内存里删掉 T099 对 T063 的依赖，断言不成立（已试） |
| R2-08 | 中 | 没有绑定受测提交的验证证据（命令、环境、退出码、日志） | 成立 | 本 PR 通过审核以后，在最终候选提交上跑全部验证，记进本文末尾的“验证” |
| R2-09 | 低 | `docs/01_PRD.md` 第 5 行仍写 62 条 | 成立 | 改为 63 条 |

跟进（本轮一并改）：
- `design/pages.json` 的 `w01-home` 与英文变体没有列 R063：补上，重新生成 `docs/39_DESIGN_SYSTEM.md`；`test_contracts.py` 加断言：需求引用的界面，界面清单里也列着这条需求（在内存里删掉 R063，断言不成立，已试）。
- `docs/02_FUNCTIONAL_SPEC.md` 第 60 行的重复存入文案改为“已存在，已合并备注与标签”。

### 第 3 轮

- 审核的提交：`origin/main...05dada0`，重点 `9a44f2c..05dada0`
- 结论：changes_requested；高 0、中 4、低 2；跟进 2
- 原始结果：`reports/runtime/codex-review-20261208T162428Z-r3.V6g85j/review.json`（未入库），SHA-256 `e23b3cd7657329c225c200c84f14bac5819f65d167c43cbd62ff301607a77429`
- 三个数：高中级 4，误报 0，修复带进来的 2（R3-1 出自第 2 轮 R2-03 的修复；R3-3 出自第 2 轮 `e554c34` 的用例；R3-2 的“三份实现”在 `a13b5a1` 里就有；R3-4 是 R2-08 还没做完，不算）
- 各轮高、中级条数：8、8、4
- 修复提交：`f184e49`（合同与文档）、`9e65f28`（用例与注释）、`1730f8c`（清单）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-1 | 中 | R063 要“最近存入”显示密文的“种类”，`listResources` 的 `Resource` 只有 `type=secret`，检测到的种类在保险箱的 `detected_kinds` 里，T044 在 M4 | 成立 | 验收改为只显示标签（资源的标题）与保险箱的类型标记；种类与入口由 T044 接上，T044 的步骤与 ADR 第 4 条同改 |
| R3-2 | 中 | `design/command-core.test.mjs` 第 34–39 行也用 `secret_detect.json` 核对原型（G0 的 `validation/test_design.py`），原型在长文里认出私钥以后直接返回“没有”（`design/command-core.js` 第 88 行），T045 只改三份实现，加上长文私钥的正例 G0 就会失败 | 成立 | T045 第一步与 ADR 第 12 条改为四份实现，写明原型要一并改 |
| R3-3 | 中 | 防护用例都带 `auto_encrypt_weak: 'encrypt'`，邮箱先进加密模式；`false` 加 `prompt` 的组合没有覆盖 | 成立 | 用例按 `live_search_guard`（true、false）与 `auto_encrypt_weak`（encrypt、prompt）四种组合各跑一遍。变异检查：`App.tsx:170` 放过带 `@example.com` 的输入，只有两个 `prompt` 的组合失败（已改回），说明新组合补上了这处 |
| R3-4 | 中 | R2-08 仍没有可核对的验证记录（命令、环境、退出码、日志） | 成立 | 下面“第 3 轮修复的验证”写明受测提交、命令、退出码与日志的 SHA-256；合并前在最终候选提交上再跑一次全部检查 |
| R3-5 | 低 | 第 2 轮把 R2-01 记成第 1 轮的修复带进来的；三个 `maxLength` 在 `a13b5a1` 里就有 | 成立 | 第 2 轮的第三个数改为 0 |
| R3-6 | 低 | 第 4 条说令牌与原型差 1 到 2px，hero 圆角是 18px 对 `--r-bar` 的 14px | 成立（`design/app.css` 第 76 行，`design/tokens.css` 第 31 行） | 改为 1 到 4px，写明最大的一处 |

跟进（本轮一并改）：
- `tests/integration/test_idempotency.py` 的注释还说导入接口允许 200 个字符：改为 128（ADR-045）。
- `.ai/state.json` 的“待人决定”在合并时改为引用 ADR-045，M1 硬检查点的批准状态不动。

#### 第 3 轮修复的验证

- 受测提交：`1730f8c5c4c8509c7f642422c706ecb6bae624ef`，工作区干净；Linux 7.0.0-44-generic，数据库是容器 `tv-pg17`（PostgreSQL 17）
- 原始结果：`reports/runtime/adr045/verify-1730f8c/`（未入库），`run.txt` SHA-256 `87e62d18bb981cd1330f0cdcaa8b1a699a47572479ecdbbc30b73884e97ea780`，里面列着每份日志的 SHA-256

| 命令 | 退出码 | 结果 |
|---|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | 0 | PASS，288 个文件 |
| `.venv-docs/bin/python scripts/verify.py --profile docs` | 0 | PASS，552 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile reference` | 0 | PASS，413 通过 |
| `.venv-docs/bin/python scripts/verify.py --profile design` | 0 | PASS，50 通过 |
| `.venv-docs/bin/python scripts/gen_docs.py --check` | 0 | 文档与合同一致 |
| `.venv-docs/bin/python scripts/check_contract_adr.py --base origin/main` | 0 | 合同改动都有 ADR |
| `uv run --frozen python -m pytest -q tests/contract` | 0 | 132 通过 |
| `uv run --frozen python -m pytest -q tests/integration/test_idempotency.py`（带 `TECHVAULT_TEST_DATABASE_URL`） | 0 | 22 通过 |
| `cd frontend/apps/web && npm test` | 0 | 764 通过，0 失败 |

db、prototype 两档与已建立的门禁（`run_gates.py --established`，含三种浏览器引擎的端到端测试）在通过审核以后、最终候选提交上跑。

### 第 4 轮

- 审核的提交：`origin/main...8f6a2a9`，重点 `05dada0..8f6a2a9`
- 结论：changes_requested；高 1、中 3、低 0
- 原始结果：`reports/runtime/codex-review-20261208T163708Z-r4.8sBIt9/review.json`（未入库），SHA-256 `6fccd3f6040e9262baf980fc4d3e2a1acd441f5f9a6e336c0a43acfe20c7836b`
- 三个数：高中级 4，误报 0，修复带进来的 0（四条的说法都在 `a13b5a1` 里就有）
- 各轮高、中级条数：8、8、4、4
- 修复提交：`5c210c3`（合同与文档）、`98c13e4`（清单）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-1 | 高 | 把“IP 只认 ASCII 数字”写进参考实现，会撤掉参考实现已有的保护：`１０.０.０.１` 参考实现算 IP、边输边搜不发，产品两份实现放行 | 成立（参考实现 `_IP_RE` 用 `\d`；`backend/app/detect.py` 第 78 行 `_DIGIT = "[0-9]"`） | 第 12 条先定两处窄的方向：IP 的数字四份实现都认 ASCII 与全角 `０`–`９`、点也认全角 `．`；大小写四份都只按 ASCII（Python 的 `re.I` 让 `ſ` 匹配 `s`，JavaScript 不带 `u` 不匹配，已试），记为已知边界。T045 第一步同改 |
| R4-2 | 中 | “标签只在内存”漏了原型：`design/web/app2.js` 与 `design/extension/app.js` 把标签存进 localStorage（`design/core.js` 的 `store`）；产品也看 `short`（`ingestions.py` 第 65–67 行） | 成立 | 第 12 条分开写产品与原型；原型由 T045 一并改；本记录第 18 行补注 |
| R4-3 | 中 | 状态栏的同步状态、整理中的数量与三处模型没有任务接上（docs/39 第 5 条）；T029、T053 已完成 | 成立；而且普通使用者现在读不到这些：`getAISettings` 要 `settings:admin`，作业列表只有 `adminListJobs` | 第 4 条：内网模型归 T052（加了步骤）；其余四项归 T063，开工前按改合同流程定来源，定下之前不显示、不编造；R063 与 T063 的验收同改 |
| R4-4 | 中 | 只说三页基线，漏了首页与命令菜单的英文界面和手机页 `w20-mobile`；760px 以下界面用 `--s-2` 与 `--fs-lg`，原型没有这条 | 成立（`frontend/apps/web/src/ui/ui.css` 第 509–519 行。这里原记“`design/app.css` 第 308 行起的手机样式里没有 hero 命令栏”不对：第 426 行起的另一段 760px 样式里有，内边距 10px、字号 16px，第 5 轮 R5-4 更正） | 第 4 条写明原型照界面加上手机宽度的两项、要重新生成的六页；T099 加一步 |

#### 第 4 轮修复的验证

- 受测提交：`98c13e42636d2acbc7b5a6cb8362de8e0bbfbf8c`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-98c13e4/`（未入库），`run.txt` SHA-256 `9ef424dc960b88481783d3875ebb0d868194e13b926a37355053093e785fee0c`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 第 5 轮

- 审核的提交：`origin/main...f977675`，重点 `8f6a2a9..f977675`
- 结论：changes_requested；高 1、中 2、低 1
- 原始结果：`reports/runtime/codex-review-20261208T165209Z-r5.VhyNtA/review.json`（未入库），SHA-256 `6c50616b29dbdc58aa8c9df0b23666905df3aff9274ab3b17aa9cbdd56dd852e`
- 三个数：高中级 3，误报 0，修复带进来的 2（R5-1、R5-2 出自第 4 轮的修复；R5-3 是第 4 轮补页面没补全，算修复不完整，不计）
- 各轮高、中级条数：8、8、4、4、3
- 修复提交：`d7f674d`（合同与文档）、`209b134`（清单）；`c284284` 把 `.ai/state.json` 的“待人决定”改为引用 ADR-045（第 3 轮的跟进），也在这一轮之后送审

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R5-1 | 高 | 第 4 轮只补回全角数字，仍让四份实现放行其他文字的数字与 Unicode 大小写变体；参考实现现在拦 `١٠.٠.٠.١` 与 `toKen: x` | 成立（Python：`re.search(r'\d', '١')` 为真，`re.search('token', 'toKen', re.I)` 为真） | 第 12 条改为原则“参考实现已经拦的不放行”：产品向参考实现看齐，IP 的数字认 Unicode 十进制数字（JavaScript 用带 `u` 的 `\p{Nd}`），大小写按 Unicode 简单折叠（`re.I`、`iu`；`paſſword` 两边结果相同，已试。这里原写的 `toKen` 用的是普通的 K，不是开尔文符号，第 6 轮更正，大小写的做法也在第 6 轮重定）；全角点是放宽，参考实现加上。运行时 Unicode 版本不同的个别字符记为已知边界与代价。T045 第一步同改 |
| R5-2 | 中 | 第 4 轮说普通使用者读不到 `getAISettings`，可浏览器会话本来就有 `settings:admin` | 成立（`backend/app/auth.py` 的 `session_scopes` 与 `TOKEN_SCOPES`；设置页 `Models.tsx` 就这样读） | 本机嵌入与云端模型由 T063 读 `getAISettings`；只有同步状态与整理中的数量要改合同定来源。R063 与 T063 的验收、T063 的步骤同改 |
| R5-3 | 中 | T099 漏了扩展原型：`e02-overlay` 用 hero 命令栏，`e03-capture` 用回执行，都加载 `design/app.css` | 成立 | 第 4 条与 T099 的步骤加上这两页；写明回执行的数值只改回执的行，资料库等列表不变 |
| R5-4 | 低 | 原型 760px 以下已经有 hero 命令栏的写法（`design/app.css` 第 441–442 行：10px、16px） | 成立 | 第 4 条改为原型改用 `--s-2`、`--fs-lg`，差别只有内边距 2px；第 4 轮的核实记录同改 |

#### 第 5 轮修复的验证

- 受测提交：`209b134b35e608d24976e794b6b6ddb2eda32a71`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-209b134/`（未入库），`run.txt` SHA-256 `3d861300aba03771563dcd3d9ac1aca90502a93a61d8fbf9efd2159f03447b82`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 第 6 轮

- 审核的提交：`origin/main...e3565c2`，重点 `f977675..e3565c2`
- 结论：changes_requested；高 2、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261208T170256Z-r6.2zmqDi/review.json`（未入库），SHA-256 `f66696d9950930179d0223639ad5dc37158160ebc5aa55e89457ad04d39ef73d`
- 三个数：高中级 4，误报 0，修复带进来的 2（R6-1 出自第 5 轮写的大小写做法；R6-4 出自第 5 轮把 `getAISettings` 写进验收却没写进接口清单）
- 各轮高、中级条数：8、8、4、4、3、4。第 6 轮多于第 5 轮，第 5 轮少于第 4 轮，还没有触发收敛检查。
- 修复提交：`3ea992f`（合同与文档）、`777734b`（清单）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R6-1 | 高 | 第 5 轮定的 Unicode 简单折叠在 JavaScript 里认不出 `admın: x`（U+0131），参考实现的预判会拦；第 5 轮记录里的 `toKen` 用的是普通 K | 成立。在 Python 3.14 上逐个码位穷举：对 ASCII 字母，`re.I` 多认的恰好是 U+0130、U+0131、U+017F、U+212A 四个，字符类 `[a-z]` 也一样；Node 的 `iu` 只认后两个（都已试） | 第 12 条改为四份实现匹配前把这四个字符换成 i、i、s、k（一换一、只用于判断），其余只按 ASCII。表是固定的，不依赖运行时 |
| R6-2 | 高 | “空白取并集”用在连接串的值里反而更窄：密码里有 U+FEFF 时，参考实现的 `_CONN_RE`（Python 的 `\S`）认出整串，`backend/app/detect.py` 的 `_CONN_RE` 在它那里断开，放行 | 成立（两个 `_CONN_RE` 的写法对照） | 第 12 条：切分与修剪仍取并集；敏感值里的“非空白”只排除两种运行时都认的空白。原则写明七处约定都要逐条配正例确认不比参考实现窄，不再说“其余五处都拦得多” |
| R6-3 | 中 | docs/07 把搜索游标的不签名推广到所有列表，ADR 也说以后的列表照办；保险箱与管理列表就失去了服务端签发的期限 | 成立 | 第 3 条只管搜索游标；docs/07 第 7 节恢复“分页游标需签名”，搜索游标写成例外；别的列表要照办，在实现它的任务里另写 ADR |
| R6-4 | 中 | R063 的验收点名 `getAISettings`，接口清单没有它 | 成立 | R063 的 `operation_ids` 加上 `getAISettings`，重新生成追踪矩阵 |

#### 第 6 轮修复的验证

- 受测提交：`777734b7692c97993973e33122dd1f8a801514eb`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-777734b/`（未入库），`run.txt` SHA-256 `c6c4c2dfc2546a98f1b3eca3a1b5eefb16ff2afad7554ad5716d92304b94b245`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 第 7 轮

- 审核的提交：`origin/main...38b5f6f`，重点 `e3565c2..38b5f6f`
- 结论：changes_requested；高 3、中 0、低 0
- 原始结果：`reports/runtime/codex-review-20261208T171639Z-r7.qeO0Va/review.json`（未入库），SHA-256 `a19acb9dbc572283187f5ca88adb30c8b5d29f3c0b94ab60e328284786846795`
- 三个数：高中级 3，误报 0，修复带进来的 3（三条都出自第 6 轮 `3ea992f` 写的大小写与空白做法）
- 各轮高、中级条数：8、8、4、4、3、4、3。第 7 轮少于第 6 轮，没有触发收敛检查；下一轮是第 8 轮（上限）。
- 核实方法：在 Python 3.14.4 上用参考实现与 `backend/app/detect.py` 逐条跑了十个输入（码位用转义核对过）：U+0131 紧接 `password: x` 后端拦、参考实现不拦；`adm`、U+0131、`n: x` 参考实现拦、后端不拦；U+212A 写的 `token`、U+017F 写的 `password` 参考实现认出、后端不认；连接串与 `password: hunter22` 之间隔着 U+FEFF，参考实现的标签留下 `hunter22`，后端标签为空；连接串的密码里有 U+FEFF，参考实现认出、后端不认。Python 与 Node 26 的空白逐个码位比过：只有 Python 认的是 U+001C–U+001F、U+0085，只有 JavaScript 认的是 U+FEFF。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R7-1 | 高 | T045 与第 12 条的映射表里第四个字符是普通的 K（U+004B），不是 U+212A；照字面实现会把 `AKIA` 改成 `AkIA`，现有向量失效，真正的 U+212A 仍认不出 | 成立（逐码位读过两处）。第 6 轮记录里指出过第 5 轮的同一个错，第 6 轮自己又犯了：字面字符靠不住 | 两处都改用码位写（U+0130、U+0131、U+017F、U+212A），不写字面字符；向量里也用转义写；现有 `AKIA` 向量保留 |
| R7-2 | 高 | 匹配前把整串换成 ASCII，会抹掉关键词前后的 ASCII 词边界：U+0131 紧接 `password: x`，后端现在拦，换过以后放行 | 成立（后端现在拦，参考实现在 `re.I` 下把这四个码位算词内字符、不拦） | 不改写原文：参考实现以 `re.I` 编译的规则里，认 i、s、k 的位置另外认对应码位（固定字符类）；关键词两边的词边界只认 ASCII、在原文上判断，保留后端的做法，参考实现随之收严；区分大小写的规则不变。加向量：U+0131 紧接 `password: x`，四份实现都不发 |
| R7-3 | 高 | 值的“非空白”改成交集以后，连接串会把后面隔着 U+FEFF 的 `password:` 吞进去，先清除连接串再找凭据，口令留在标签里 | 成立；参考实现现在就这样（标签留下 `hunter22`） | 文本里有只有一种运行时当作空白的字符（上面六个码位）又发现了敏感内容时，标签为空，由 `fallback_kind` 命名（四份实现，参考实现也收严）；强弱与边输边搜不变。加向量：U+FEFF 在连接串的密码里、在连接串与下一项之间，断言标签不含口令 |

#### 第 7 轮修复的验证

- 受测提交：`96b7e01cf2fbee2fe42ea7f10e76f221085d26c2`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-96b7e01/`（未入库），`run.txt` SHA-256 `cff78bf89665d2959bf0d28a5676f8bce0dc3efcb0b6bc9bab85a76260d2c188`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 第 8 轮（上限）

- 审核的提交：`origin/main...96b7e01`，重点 `38b5f6f..96b7e01`
- 结论：changes_requested；高 2、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261208T173232Z-r8.B0tjSU/review.json`（未入库），SHA-256 `6c5a3359ec571eaa4ec00b75b6a6f32de4d6d1d7b86774dbb125565d1a931a4e`
- 三个数：高中级 3，误报 0，修复带进来的 3（R8-1、R8-2 出自第 7 轮给值的字符类加码位；R8-3 出自第 4 轮写的 IP 依据）
- 各轮高、中级条数：8、8、4、4、3、4、3、3。到上限 8 轮，按审核规则第 4、6 条，对第 8 轮之后的修复做一次收口复核；不通过就记 BLOCKED。
- 判断：第 6–8 轮落在第 12 条的有 7 条高级（R6-1、R6-2、R7-1–R7-3、R8-1、R8-2）与 1 条中级（R8-3），都在同一处：在 ADR 里规定检测的做法（换码位、扩大字符类、改空白集合），每种做法都让两个实现之一已经拦下的输入漏掉。所以本轮不再规定做法，改为规定结果：不比两个对照（`68d4c89` 的参考实现与产品检测）窄，标签不含任何一边认出的敏感片段；做法只作建议，由向量与插入码位的差分测试保证。
- 核实方法：在 Python 3.14.4 上用参考实现与 `backend/app/detect.py` 逐条跑过：`root Abc123` 紧接 U+017F，后端强信号、回车走加密，参考实现不认、回车是搜索；`token=Example12`、U+017F、`password: Demo1234` 连写，后端认出两项，参考实现的标签留下 `Demo1234`；参考实现认出全角 `１０.０.０.１`、阿拉伯-印度数字的 `١٠.٠.٠.١`，认不出全角 `１９２.１６８.０.１`、`２５５.２５５.２５５.０`，后端都认不出。`frontend/apps/web/src/App.tsx` 在搜索模式按回车就发出查询。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R8-1 | 高 | 第 7 轮让值的字符类多认码位以后，`root Abc123` 紧接 U+017F 被整个读成值，再交给只认 ASCII 的口令判断，强信号丢了，回车会当搜索发出去 | 成立（后端现在认出，参考实现本来就不认） | 第 12 条改为结果约束：对照之一判为强信号、回车走加密的，四份实现也这样；本例写进 `mode_detect.json` 与 `secret_detect.json` |
| R8-2 | 高 | 扩大的密钥值吞掉后面的 `password:`，先清除密钥再找凭据，口令留在标签里；U+017F 不在清空标签的六个码位里 | 成立；参考实现现在就这样 | 标签不含任何一边认出的敏感片段：先合并两边的片段再清除，确定不了时标签为空；本例写进向量，断言标签不含口令 |
| R8-3 | 中 | 第 12 条说参考实现认任何文字的数字，其实三位数的地址段（含字面 `1`、`2`、`25` 与 `[0-5]`、`[0-4]`）只认 ASCII，全角 `１９２.１６８.０.１` 认不出 | 成立 | 依据改正；IP 地址段按数值认任何文字的十进制数字，点另认全角 `．`；全角 192、255 与越界的 256 写进向量 |

#### 第 8 轮修复的验证

- 受测提交：`60b79a703f846d5f2b7b4bc810489985c0178293`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-60b79a7/`（未入库），`run.txt` SHA-256 `2d93676064484560f73fdc6e7a8a7dd127e11868132cc53a163d0b82cca91841`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 收口复核（第 8 轮之后的修复，不算一轮）：没有通过

- 审核的差异：`96b7e01..60b79a7`（`review.sh 96b7e01 closing`）
- 结论：changes_requested；高 2、中 2、低 1，后续待办 1
- 原始结果：`reports/runtime/codex-review-20261208T174156Z-rclosing.05LTor/review.json`（未入库），SHA-256 `a553c7349aafc600a86aac4dd2fef1285f9ded4360c651f61403dcecfca3c06e`
- 三个数：高中级 4，误报 0，修复带进来的 4（四条都出自第 8 轮把第 12 条改成“不比两个对照窄”的写法）
- 核实方法：在 Python 3.14.4 上跑参考实现与 `backend/app/detect.py`，在 Node 26.8.1 上跑原型 `design/command-core.js`：`redis://app:De`、U+001F、`mo@db/0` 两个对照都放行、回车是搜索，原型认出连接串、不发、回车走加密；`service_to`、U+212A、`en=x` 两个对照都放行，值写满 8 个字符时参考实现认出密钥；`/s`、U+FEFF、`8.8.8.8` 产品认出 `/s` 命令、回车搜索，参考实现把 U+FEFF 留在命令词里、回车走加密；`tests/unit/test_detect.py` 与 `frontend/packages/command-core/src/detect.test.ts` 要求标签留下 `xylophone`、清除独立的 `xy`。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 高 | 两个对照都漏掉原型已经拦下的连接串（口令里有 U+001F），按新判据四份实现都放行也能过差分测试 | 成立 | 不再在本 PR 里修（见结论） |
| C-02 | 高 | 合并以后新认出的密钥字段（U+212A 写的 `service_token`），在值写满 8 个字符之前两个对照都放行，停顿就会把前几个字符发去搜索；ASCII 的拼写现有测试要求从值的第一个字符起就不发 | 成立 | 同上 |
| C-03 | 中 | “回车的模式取较严的”会把已经认出的显式命令（`/s`）改成加密，与 D06 只对没有命令的输入自动识别冲突 | 成立 | 同上 |
| C-04 | 中 | “标签不含任何认出的值”按子串断言，与现有“清除独立的 `xy`、留下 `xylophone`”的用例冲突，没有写匹配边界 | 成立 | 同上 |
| C-05 | 低 | 第 8 轮的判断把第 12 条涉及的意见写成 9 条高级，逐轮记录是 7 条高级与 1 条中级 | 成立 | 已改 |

后续待办（交给 T045）：冻结的对照里有解析异常，例如产品认得 `https://[notes]/p 1.2.3.4` 里的 IP，旧参考实现在 `urlsplit` 抛出 `ValueError`；差分工具要保留另一方的有效判定。

**结论：这个分支按 `codex-review` 第 6 条记为 BLOCKED，不合并。**

**判断与建议。** 第 6 轮到收口复核，第 12 条以外只有第 6 轮的 R6-3、R6-4 两条（都已修好），其余 12 条高、中级意见（9 条高级、3 条中级）都在第 12 条（敏感检测与参考实现的七处差异）。每改一种写法（换码位、扩大字符类、改空白集合、改成“不比对照窄”），审核就找出一类新的漏拦输入：对照不全（原型）、前缀、显式命令、值的匹配边界。这是要靠代码与差分测试逐步定下的检测语义，不适合在一份合同 ADR 里用文字一次写定。建议（审核规则第 5 条的“拆 PR”）：

1. 把第 12 条从 ADR-045 拆出去，交给实现它的 T045：T045 开工前按改合同流程另写 ADR，与实现、向量、差分测试同一个 PR 审；第 6–8 轮与收口复核查出的分歧与要求（本记录）是它的输入。
2. ADR-045 其余各条（第 1–11、13 条）另开 PR，从第 1 轮审起；第 12 条只留“交给 T045”与这份记录的出处。
3. 这个分支 `agent/m1-decisions` 留作记录。

## 拆分后的 PR（分支 `agent/m1-decisions-split`，从第 1 轮审起）

原分支 `agent/m1-decisions`（`3588f3f`）记为 BLOCKED、不合并，留作记录。人 2026-12-08 在代理会话里说：“遗留的工作你深入思考，给出科学准确的建议，然后按你的建议执行，需要我授权的我授权”（会话记录，没有入库的签名）。代理按上面的建议，在原分支之上做了拆分（审核规则第 5 条）：

- 第 12 条不再定做法，改为交给 T045 开工前另写 ADR，与实现、向量、差分测试同一个 PR 审；第 6–8 轮与收口复核查出的分歧与要求，作为那份 ADR 要回答的事列在第 12 条里。T045 的第一步、ADR 的“代价”“测试”、`docs/29` 同步改。
- 其余各条不变。拆分后的 PR 审的是它相对 `origin/main` 的全部改动，从第 1 轮审起，轮次与三个数另记在下面。
- 合并仍要等 M1 的签名批准（检查点退出码为 0）。人不同意这样拆，这个 PR 就不合并。

### 拆分后第 1 轮

- 审核的提交：`origin/main...069945d`（拆分后的全部改动，力度 xhigh）
- 结论：changes_requested；高 2、中 2、低 1
- 原始结果：`reports/runtime/codex-review-20261208T175113Z-r1.hZOzgF/review.json`（未入库），SHA-256 `7adb09079d9f73758154405c4ef8d2028547c1b4e449e2be5da9b83161fd6df3`
- 三个数：高中级 4，误报 0，修复带进来的 2（R1-01、R1-02 出自拆分时写的第 12 条交接）
- 拆分前的验证：受测提交 `069945d3704702642edf9885ac67fda9b6eb6525`，九项命令同第 3 轮，退出码都是 0（docs 552、reference 413、design 50，`tests/contract` 132，`test_idempotency.py` 22，网页单元测试 764）；原始结果 `reports/runtime/adr045/verify-069945d/`（未入库），`run.txt` SHA-256 `3c039cfd7025b4efee12cb3e7f05d2f0e1d4e5bf85c55178fdb4d94026068f18`
- 核实方法：`frontend/apps/web/src/App.tsx` 第 264–265 行，搜索模式按回车就发出查询；`backend/app/api/ingestions.py` 只在 `short` 与 `strong` 同时成立时回 422；151 个补充平面字符加一个私钥块，后端判为短输入、强信号，原型（Node 26.8.1）判为不是短输入；`AccessTokens.tsx`、`Models.tsx` 已有 `pageshow` 的处理；把 `contracts/openapi.json` 里 `createReminder` 的上限改回 200，旧的合同测试仍通过。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 第 12 条交接里“显式命令保留回车动作”与“任何一个对照拦下的不放行”冲突：`/s`、U+FEFF、`8.8.8.8` 产品回车发出搜索，参考实现走加密 | 成立 | 下限改为看结果：不让明文出去（边输边搜、回车以后实际发出的请求、存入接口）；命令怎么认交给那份 ADR，不论认成什么下限照样成立，两者分开验收 |
| R1-02 | 高 | 下限漏了存入接口实际用的 `short`：后端按码位、原型按 UTF-16，T045 若把后端改成原型的算法，原来回 422 的存入会放行 | 成立 | 下限加上存入接口：`68d4c89` 回 422 的照样回 422、不落库、不入队；长度的分歧写进已查出的分歧；T045 的第一步写明要有这些测试 |
| R1-03 | 中 | T063 的跨标签页验收漏了从往返缓存恢复的页面：冻结期间错过通知，恢复时可能显示旧账号的内容 | 成立 | R063 与 T063 的验收（逐字相同）与步骤加上 pageshow 的 persisted 恢复：先按当前会话核对，不等旧账号的请求返回才清；组件测试覆盖 |
| R1-04 | 中 | 三个接口的幂等键上限退回 200，现有测试都发现不了（集成测试的 422 来自列宽，合同测试只看必填） | 成立（把 `createReminder` 改回 200 试过，旧测试通过） | `validation/test_contracts.py` 逐个断言四个创建接口的上下限，上限等于库列宽 128；同样的改动下新断言失败（试过） |
| R1-05 | 低 | 审核记录写第 12 条有 11 条高、中级意见，逐轮记录是 12 条（9 高 3 中） | 成立 | 已改 |

#### 拆分后第 1 轮修复的验证

- 受测提交：`370f2761318adaf99a873d3fe7f73b70d4cd2794`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-370f276/`（未入库），`run.txt` SHA-256 `a1b97d7fdef69379c0aaf1392d8de2ede8bc572eef80713a4d12781659d0b017`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 拆分后第 2 轮

- 审核的提交：`origin/main...370f276`，重点 `069945d..370f276`（力度 xhigh）
- 结论：changes_requested；高 1、中 3、低 0
- 原始结果：`reports/runtime/codex-review-20261208T180339Z-r2.xdG5g3/review.json`（未入库），SHA-256 `f755f953efacc503d8788caceeeed66b98ccee99bf5acf72bd53e3f718a98454`
- 三个数：高中级 4，误报 0，修复带进来的 3（R2-01 出自第 1 轮改写的下限；R2-02 出自第 1 轮加的往返缓存验收；R2-04 出自第 1 轮加的列宽断言）
- 各轮高、中级条数（拆分后）：4、4。第 2 轮没有少于第 1 轮；第 3 轮若不少于 4，按审核规则第 5 条停审、做收口复核。
- 核实方法：`https://example.org/doc?service_%74oken=x` 在后端 `detect_secret` 没有信号、回车模式是存入，`pipeline._credentialed` 为真（不排 `intent`），`service_mode=x` 为假；`session.tsx` 的会话号只在内存里，会话 Cookie 是 `HttpOnly`；`getAISettings`（`backend/app/api/ai_settings.py`）的回答里没有实例的 `allow_remote_providers`，`backend/app/ai/policy.py` 会以它拒绝外发；只把 `reminders` 的列写成 `character varying(64)` 或 `varchar(64)`，新断言都失败（两种都试过）；第 1 轮的断言漏掉前一种（正则匹配不到，宽度集合仍是 `{128}`），后一种它也会失败（宽度集合成了 `{64, 128}`）——这一句第 2 轮的记录原先写成两种都漏，拆分后第 3 轮 R3-04 指出，已改正。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | 第 12 条的下限漏了交给模型这条出口：ADR-044 第 3 条靠 `detect_secret` 与带凭据链接的判断决定排不排 `intent`，T045 改窄这些判断，三项下限都不变，含凭据的原文却可能发给模型 | 成立 | 下限加上：`68d4c89` 上不排 `intent` 的输入改完照样不排，断言没有 `intent` 任务、没有模型请求，配无凭据的阳性对照；T045 的第一步同步 |
| R2-02 | 中 | 冻结的页面错过广播以后，本地没有可比对的会话状态；现有的 `pageshow` 处理会先发请求，恢复时可能先显示旧内容 | 成立 | T063 的步骤：退出、登录、换号时在 localStorage 记一个不含身份的会话变更号，恢复时先同步比对，比对之前子组件不读私人数据；R063 与 T063 的验收（逐字相同）改为“先在本地、不发请求地核对”，组件测试含实际的设置页、网络挂起 |
| R2-03 | 中 | 状态栏的云端模型只凭 `getAISettings`，读不到实例是否允许外发，实例关掉外发以后仍会显示可用 | 成立 | 第 4 条：本机嵌入照旧读 `getAISettings`、显示上次检查的结果；云端模型与同步状态一样，开工前按改合同流程定下来源，定下之前不显示，工作区允许、实例禁止时不显示为可用；R063、T063 同步 |
| R2-04 | 中 | 列宽断言只看匹配到的宽度集合，某张表的列换个写法就被跳过 | 成立 | 按接口逐张表（`ingestions`、`vault_items`、`reminders`、`import_sessions`）找那一列，缺了或宽度不是 128 都失败 |

#### 拆分后第 2 轮修复的验证

- 受测提交：`9695499c406b5d79df417a3e6ce73ed60190aa5b`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-9695499/`（未入库），`run.txt` SHA-256 `313398842a88570d87f9a614850107d246bf04d378c640b90d6ddb2f8782d354`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 拆分后第 3 轮

- 审核的提交：`origin/main...9695499`，重点 `370f276..9695499`（力度 xhigh）
- 结论：changes_requested；高 1、中 3、低 0，后续待办 1
- 原始结果：`reports/runtime/codex-review-20261208T181543Z-r3.lDMScd/review.json`（未入库），SHA-256 `6de838aa646880527712d89e09c46d5cdc1db450fd6184d6794cf73188dde83d`
- 三个数：高中级 4，误报 0，修复带进来的 4（R3-01、R3-02 出自第 2 轮改写的 T063 跨标签页步骤；R3-03 出自第 2 轮加的模型出口下限；R3-04 出自第 2 轮的记录）
- 各轮高、中级条数（拆分后）：4、4、4。连续两轮没有减少，按审核规则第 5 条不再加轮：对第 3 轮之后的修复做一次收口复核，通过就合并（仍要等 M1 的签名批准），不通过就记 BLOCKED。
- 核实方法：`frontend/apps/web/src/receipts.test.tsx` 的 “the same user signed in again in another tab is another session: nothing resent, the draft can come back” 与 ADR-037（第一次提交得到 401 的输入留在页面内存里，同一账号回到同一工作区可取回）；`frontend/apps/web/src/Settings.test.tsx` 的 “a sign-out answered yes whose body never comes is still a sign-out”；`backend/app/pipeline.py` 的 `_askable` 也因原文超过 300 个字符而不排 `intent`；用 Python 在内存里换掉 `reminders` 的列，旧正则的宽度集合分别是 `{128}` 与 `{64, 128}`。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | T063 的步骤“收到通知就清掉内存里的私人内容”会删掉 ADR-037 留在内存里、同一账号重新登录可取回的草稿 | 成立 | 步骤改为立即移除页面上的私人内容与对话框、停掉旧会话的请求，草稿不显示、不重发，核对使用者与工作区以后再取回或丢弃；R063 与 T063 的验收（逐字相同）加上草稿这一条与同账号可取回、换账号取不回的组件测试 |
| R3-02 | 中 | 会话变更号没有规定写在请求之前：退出的回答正文挂起时发起页被关，就既没写也没广播 | 成立 | 步骤：发出退出、登录、换号的请求之前就写，结果不知道时按已经变了处理；验收加上这种情形 |
| R3-03 | 中 | 第 2 轮写的“没有模型请求”太宽：普通长文因为超过 300 个字符不排 `intent`，却可以照隐私策略做本机嵌入 | 成立 | 第 12 条与 T045 的步骤限定为：因为敏感信号或带凭据的链接而不排的输入，没有 `intent` 任务、也不为意图分析发出原文；嵌入等别的用途照 docs/12 第 4 节 |
| R3-04 | 中 | 第 2 轮记录写“两种写法旧断言都通过”，其实 `varchar(64)` 旧断言也会失败，只有 `character varying(64)` 漏掉 | 成立（在内存里重算过） | 第 2 轮的核实方法改正，注明来由 |

后续待办（交给 T045）：强信号内容撤销加密、按普通内容重新存入时会得到 `422 secret_in_plaintext`；T045 开工前的 ADR 要定下撤销失败时使用者看到什么，并验证原密文仍可取回（`reports/evidence/ADR-023/review.md` 第 56 行已登记）。

#### 拆分后第 3 轮修复的验证

- 受测提交：`62dabb38c8ca04f95195ac6286743561bda91e99`，工作区干净；环境同上
- 原始结果：`reports/runtime/adr045/verify-62dabb3/`（未入库），`run.txt` SHA-256 `21b6dad56c40dfa2f4d388ada696bd2a65611b7bc590bffb6448eb6e3eccbce2`
- 九项命令同第 3 轮，退出码都是 0：manifest 288 个文件，docs 552、reference 413、design 50 通过，`gen_docs.py --check` 与 `check_contract_adr.py` 通过，`tests/contract` 132、`test_idempotency.py` 22 通过，网页单元测试 764 通过

### 拆分后的收口复核（第 3 轮之后的修复，不算一轮）：没有通过

- 审核的差异：`9695499..62dabb3`（`review.sh 9695499 closing`）
- 结论：changes_requested；高 1、中 2、低 1
- 原始结果：`reports/runtime/codex-review-20261208T182354Z-rclosing.h2NyQt/review.json`（未入库），SHA-256 `414d704e61191cdc3beb8730aa3837e26bb84155131f43d4a9b818c97849ca1a`
- 三个数：高中级 3，误报 0，修复带进来的 3（C-01 出自第 3 轮把模型出口下限收窄；C-02 出自第 3 轮的会话变更号步骤；C-03 出自第 3 轮记下的后续待办）
- 核实方法：用 U+0085 隔开的六个短链接（29 个字符），后端 `detect_secret` 的 `short` 为假，`pipeline._askable` 按 `short` 不排 `intent`；`tests/unit/test_detect.py` 的 `test_a_private_key_in_a_long_text_still_counts_with_no_label`（长文里的私钥是强信号、`short` 为假，`createIngestion` 不回 422）。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 高 | 第 3 轮把模型出口的下限收窄成“因为敏感信号或带凭据的链接而不排”，漏了因为不是短输入（`short` 为假）而不排的输入，例如用 U+0085 分成六行的短文本 | 成立 | 不再在本 PR 里修；交给 T045（见下） |
| C-02 | 中 | 会话变更号只在请求之前写进 localStorage，活动页仍只等广播；广播若在请求返回以后才发，发起页被关时活动页收不到 | 成立 | 不再在本 PR 里修；交给 T063（见下） |
| C-03 | 中 | 第 3 轮的后续待办把 422 写成对所有强信号都成立；其实只对短输入的强信号，长文里的私钥能正常存入 | 成立 | 记录改正见下面的后续待办 |
| C-04 | 低 | R3-01 不是第 2 轮修复带进来的：“收到后清掉内存里的私人内容与对话框”在拆分以前就有 | 成立 | 拆分后第 3 轮的三个数应为：高中级 4，误报 0，修复带进来的 3（R3-02、R3-03、R3-04）；R3-01 是本轮发现的既有问题 |

后续待办（改正第 3 轮的那一条，并加上本次的两条）：

- T045：撤销加密时，短输入的强信号按普通内容重新存入会得到 `422 secret_in_plaintext`；长文里的私钥（`short` 为假、强信号）能正常存入。T045 开工前的 ADR 分别定下两种情形使用者看到什么、怎么验收，失败时原密文仍可取回（`reports/evidence/ADR-023/review.md` 第 56 行已登记前一种）。
- T045：第 12 条的模型出口下限应覆盖 `68d4c89` 上不排 `intent` 的全部情形（含 `short` 为假），只把断言限定为意图分析的请求；加上 U+0085 分成六行、总长不到 300 个字符的边界用例。
- T063：退出、登录与换号在发出请求之前就通知活动页（广播，或活动页始终监听会话变更号的 `storage` 事件）；验收让另一页保持活动、开着令牌明文对话框，挂起退出回答的正文后关掉发起页，断言另一页不导航、不发请求就移除明文。

**结论：拆分后的分支 `agent/m1-decisions-split` 按 `codex-review` 第 6 条记为 BLOCKED，不由代理合并。** 拆分已经是第 5 条允许的那一次换写法，代理不再拆第二次。

**判断与给人的建议。** 拆分后三轮与收口复核的 15 条高、中级意见，除幂等键的两条测试缺口（R1-04、R2-04）与两处审核记录的错误（R3-04、C-03）以外，其余 11 条都落在给以后的任务写的细则上：第 12 条交给 T045 的下限，以及第 4 条给 T063 的状态栏与跨标签页步骤。这些细则本来就要在 T045、T063 开工时按改合同流程连同实现一起审；现在在一份没有代码的 ADR 里一条条补，审核每次都能再找出一个时序或边界。ADR-045 其余的决定（十二处矛盾的结论、幂等键上限、搜索游标、`receipt.exists`、`live_search_guard`、trace 等），自拆分前第 7 轮起只在幂等键的测试上被报过两次（R1-04、R2-04，都已补上断言，并用改坏的合同与库表核对过新断言会失败）。建议人在 M1 批准时选一种：

1. （推荐）人自己合并 `agent/m1-decisions-split` 的 PR，接受上面三条后续待办留给 T045、T063；合并以后代理另开一个小 PR，把这三条写进 T045、T063 的步骤，照常审核。依据：未解决的只涉及还没开工的任务的细则，那两个任务开工前都要另写 ADR 并与实现一起审；不合并，M1 报告里的十二处矛盾在 main 上一直没有结论。
2. 两个 ADR-045 分支都不合并，M2 照 main 现状开工；ADR-045 的各条在用到它的任务里各自改合同。代价：T063 不存在，首页外壳没有任务负责；十二处矛盾逐个在后续任务里再定一次。
