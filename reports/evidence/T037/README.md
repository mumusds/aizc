# T037 命令栏与模式自动识别：证据

- 验收（tasks/BACKLOG.json，R037）：模式与敏感检测的向量在两份实现上逐字段通过；边输边搜 250 毫秒后恰好一次带最终文字的 keyword 请求，不允许的输入不发；回车按当前模式执行（含“只提示”与“存为备忘”的设置）；加密模式回车不发请求、文字留着；回车前标签已显示动作，Tab 切换；`POST /search` 的 keyword 模式按标题与原始输入找到资源；切换语言文字仍在；首页没有第二个主输入框。首页与命令菜单的整页截图比对按 ADR-034 挪到了 T099。
- 依据：docs/31 第 1、3、4、7 节，docs/32 第 4 节，docs/13 第 3 节，决定 D04、D06、D13，ADR-023（T037 做 M1 的最小搜索），ADR-034（截图比对挪到 T099，PR #43，人合并）。
- 审核记录：第 1 片 `reports/evidence/T037/review.md`，第 2 片 `review-search.md`，第 3 片 `review-bar.md`。

## 分片与合并

| 片 | 内容 | 分支 | PR | 合并 |
|---|---|---|---|---|
| 合同 | ADR-034：首页与命令菜单的整页截图比对挪到 T099 | `agent/t037-screenshot-adr` | #43 | 人 |
| 合同 | ADR-035：附件移除按钮与搜索过长提示的文案键 | `agent/t037-copy-keys` | #45 | 人 |
| 1 | 检测规则：API 与 command-core 两份实现（`detect_secret`、`live_search_allowed`、`detect_mode`） | `agent/t037-detect` | #44 | 代理 |
| 2 | `POST /search` 的 keyword 模式（M1 的最小搜索） | `agent/t037-search` | #46 | 代理 |
| 3 | 首页的命令栏：模式标签、Tab、提示、边输边搜、回车按模式、快捷键；端到端测试；本证据与任务状态 | `agent/t037-bar` | 本 PR | 代理 |

## 验收对照

| 要求 | 用例 |
|---|---|
| `mode_detect.json` 全部用例（含 secret 模式与 `prompt_encrypt`）两份实现逐字段通过 | `tests/unit/test_detect.py::test_the_mode_is_the_vector_s`（28 条，逐条参数化）；`frontend/packages/command-core/src/detect.test.ts::the mode is each vector’s` |
| `secret_detect.json` 的 detect 与 live_search 两份实现通过 | `tests/unit/test_detect.py::test_the_secret_is_the_vector_s`（46 条，逐字段）、`test_live_search_is_allowed_as_the_vector_says`（12 条）；`detect.test.ts` 的对应用例；两端在 6 万条随机输入上逐字段一致（见第 1 片记录） |
| 连续输入、不回车，250 毫秒后恰好一次带最终文字的 keyword 请求，并显示预置资源的匹配结果 | `frontend/apps/web/src/home.test.tsx::live search asks once, with the final text, after it has rested 250 ms`（假时钟）；E2E `tests/e2e/search.spec.ts::search as you type asks once with the final text and finds by title alone or by raw input alone`（三种引擎） |
| live_search 不允许的输入等过防抖窗口都没有自动请求 | `home.test.tsx::what live search may not send is never sent, however long the text rests`；E2E `what live search may not send is never sent, and Enter in secret mode sends nothing and keeps the text` |
| “只提示”加短文本搜索：邮箱回车恰好一次 keyword 请求 | `home.test.tsx::with weak signals prompted and short text searched, Enter on an email searches it once`；E2E `weak signals only prompted, short text searched: …` |
| “只提示”加短文本备忘：标签显示备忘，没有搜索请求 | `home.test.tsx::with weak signals only prompted, an email is searched or kept as a memo, …`；E2E `weak signals only prompted, short text kept as memos: …` |
| 显式 /加密 与默认设置下的邮箱是加密模式，回车没有请求，文字留着 | `home.test.tsx::Enter searches at once in search mode, exactly once, and sends nothing in secret mode`；E2E 同上第 2 条 |
| 回车前模式标签已显示动作；Tab 在当前模式与搜索之间切换；短文本回车为备忘时标签显示备忘 | `home.test.tsx::the mode label says what Enter will do before it is pressed, …`、`Tab moves between …`、`Tab with short text kept as memos …`；E2E 第 4 条 |
| `POST /search` keyword 模式按标题与原始输入找到资源，只命中标题、只命中原始输入各有用例 | `tests/security/test_search_api.py::test_a_word_in_the_title_alone_or_in_the_raw_input_alone_finds_the_resource`；E2E 第 1 条（中文标题、原始输入，英文另有一条） |
| 输入未提交的文字后切换语言，文字仍在 | `home.test.tsx::text typed but not submitted stays in the bar when the language changes`；E2E `/ and Ctrl+K reach the bar; text not yet submitted stays through a language switch, and English is searched` |
| 首页没有第二个主输入框 | E2E 第 1 条（`getByRole('textbox')` 恰好一个） |

## 验证

| 片 | 受测提交 | 结果 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1（#44） | `d25bc4e` | 规格验证六档 PASS；G0、G1（172+3）、G2（422）、G3（224）、G4（82）、G6（371）PASS；`reports/runtime/20261203T034146-gates` | `328400d4c09d0f9ff8a345eaab88982f852dceda6f7cf0bbbf2ba7747b5b1d3d` |
| 2（#46） | `5887596` | 规格验证六档 PASS；G0、G1（172+3）、G2（452）、G3（224）、G4（82）、G6（469）PASS；`reports/runtime/20261203T050220-gates` | `08a766823a6f8335531d7a64533f104fed4b81924989638e23c944ea1de6bf60` |
| ADR-034（#43）、ADR-035（#45） | `5b254af`、`2b14127` | 规格验证各档 PASS（见 `reports/evidence/ADR-034/review.md`、`ADR-035/review.md`） | |

第 3 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里。各片推送后的 CI 都通过了。

端到端测试（第 3 片，Playwright 1.63.0，对真实的 API 与 PostgreSQL 17）：`tests/e2e/search.spec.ts` 7 条用例在 Chromium、Firefox、WebKit 里各跑一遍，每轮修复后都跑，最后一次 21 条全部通过。

变异检验：三片的每轮修复都跑了，日志与 SHA-256 在三份审核记录里；没抓到的变异要么补了用例重跑抓到，要么说明等价。

## 审核

Codex（只读）。数字是每次的高、中级条数之和。

| 片 | 力度 | 各轮 | 收口复核 | 结果 |
|---|---|---|---|---|
| ADR-034 | xhigh | 4、1、0 | | 通过 |
| ADR-035 | xhigh | 1、0 | | 通过 |
| 1 | xhigh | 7、4、5、4、3、3、2、2 | 1；再复核 1、1 | 到 8 轮上限，收口复核后两次再复核不降，停审；最后一处问题停审后修掉，由用例、变异与两端差分比对核对 |
| 2 | xhigh | 8、7、5、4、4、3、4、3 | 0 | 通过（到 8 轮上限后的收口复核） |
| 3 | high | 8、7、5、3、3、2、2、2 | 0 | 通过（到 8 轮上限后的收口复核） |

## 已知限制与后续

- 合并顺序：本分支已合入 ADR-034、ADR-035 两个合同分支，T037 在这里按改过的验收记为完成。所以第 3 片要等人合并 #43、#45 以后才能合并。
- 首页外壳与大标题的令牌归谁，由人在 T099 之前定（ADR-034）。
- 标签的敏感值清除是逐类补出来的（第 1 片记录的已知限制）；T045 开工前的安全 ADR 要定下更保守的标签生成方式。
- 两份实现与 `validation/reference_v2.py` 的有意差异（ASCII 词边界、ASCII 忽略大小写、ASCII 数字的 IP、长文里的私钥、标签全文清除、更保守的预触发），参考实现是护栏，本任务没有改；建议按改合同流程把约定写进向量与参考实现。
- 偏好 `live_search_guard`：首页始终按防护开着处理（D13）；设置为关闭的含义（是否在敏感输入时仍边输边搜）合同没有写清，留给设置页的任务。
- 搜索游标没有签名（配置里没有密钥），docs/07 第 7 节要求签名：要么加配置项，要么改文档，需要人定。
- 回车后的存入、提问、提醒、导入在 T001、T014、T043、T045 等任务；本任务这些模式回车不做任何事，文字留着。附件只在命令栏里排着，发送归 T001。
- 上下键选中的搜索结果，回车仍是按文字提交：打开资源是资源页的任务，T037 不做。
