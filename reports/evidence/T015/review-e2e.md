# T015 第 3 片（端到端）审核记录

Codex（GPT-6.2-Astra，只读，effort high：本片只改测试）审核 `agent/t015-settings...HEAD`。审核合同在 `reports/runtime/contract-e2e.txt`（含 T015 验收与步骤的原文）。

本片的改动：新文件 `tests/e2e/tokens.spec.ts`；`tests/e2e/accounts.ts` 与 `tests/e2e/backend.py` 加两个账号名（`tokens`、`devices`）。产品代码不动。

验收里在端到端之外的部分：“来源标为 ai_generated”与引用资源的归属、并发同键，由第 1 片的接口测试覆盖（`getResource` 还没有实现，端到端读不到 `source_kind`）；撤销后的 401 在这里用真实令牌验证。

## 审核之前的变异

第 1 批（chromium，`tokens.spec.ts`）4 个，全部抓到：明文不显示、确认撤销不发请求、创建时发出全部权限范围、当前设备也有退出按钮。`reports/runtime/t015-e2e-mutants/batch1/mutants.log`，SHA-256 `b22c12ba38d327ae64fb554efc7faf60b82bbf6cc9c452502490a8b4a2e4236d`。

端到端（`750c6e8`，三个引擎）：`TECHVAULT_TEST_DATABASE_URL=…tv-pg17 node_modules/.bin/playwright test -c tests/e2e/playwright.config.ts tokens.spec.ts`，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-1.out`，SHA-256 `cbd0f9631b03a0bdc04bd70e625b9338900f1d954955fd5f77d035994d9d6278`。

## 第 1 轮

- 审核的提交：`f13f6f4...750c6e8`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T084057Z-r1.mvpsUg/review.json`，SHA-256 `ec9d48f5089064f5c5dd9824636340b6409673eab0a57b5bc6d2fb49ede992ba`

| 编号 | 级别 | 问题 | 核实 | 处理（`529f369`） |
|---|---|---|---|---|
| R1-01 | 中 | 两个令牌都在同一次页面加载里建好就检查表格：创建的回答已放进本地列表，`GET /tokens` 一直回空也能通过 | 成立 | 建好以后刷新页面，表里的两行与权限范围由服务器的列表给出；撤销以后再刷新，写入者仍是“已撤销”，只读者仍可撤销；设备退出以后刷新，仍只剩当前设备 |
| R1-02 | 中 | `resource_id` 为空时 `getIngestion` 按请求推算类型，生成内容就是 `article`：项标为成功却没有建成文章，断言照样通过 | 成立 | 断言这一项带着 `resource_id`（UUID） |

复核还指出合同里一句说错了：设备退出成功以后，分区是从本地列表移去那一行，只在结果不确定时才重新读列表。合同已改；用例的刷新检查与这一点无关。

第 1 轮的变异（chromium）：第 2 批 3 个，全部抓到：令牌列表回空、列表里不显示已撤销、成功项没有 `resource_id`。`batch2/mutants.log`，SHA-256 `31dd4114a5457e8a72a932e13794f90af705be4d741ff54b1dc97e30e7699564`。

端到端（`529f369`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-2.out`，SHA-256 `08a9b5bbcad85dc7441b2bd5c2754cd2c04b35400a326b3827601441f903c15d`。

高、中级条数：2。

## 第 2 轮

- 审核的提交：`f13f6f4...927575b`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T084426Z-r2.dyw1Pm/review.json`，SHA-256 `961e018afac2560546b7d4cdf69508f168ca2fb57418d81dc59011a8ad49e6b6`

| 编号 | 级别 | 问题 | 核实 | 处理（`0c9d869`） |
|---|---|---|---|---|
| R2-01 | 中 | 令牌明文会进入 Playwright 证据：`getByText(secret)` 失败时把明文写进日志与 junit；G4 的 `trace: 'on'` 记下显示明文时的页面与带 `Authorization` 的请求，CI 上传 `reports/runtime/` 保留 30 天；违反 docs/18 第 6 节“截图和日志不得带 API Key” | 成立 | 本文件 `trace: 'off'`、`screenshot: 'off'`（其余用例照旧保留）；凡是检查明文的断言只给“是否成立”与说明，不打印明文 |
| R2-02 | 中 | 刷新以后只核对权限范围，没有复查明文：重新打开分区时再次显示明文，用例照样通过 | 成立 | 刷新以后断言页面（含标记）里没有两个令牌的明文，也没有 `code.token` |

清理：本片此前各次运行（含变异）都开着 trace 与截图，运行目录 `reports/runtime/e2e-20261204T08…` 里有明文（只对已删除的临时测试库有效）。这些目录都是本片自己生成的，已全部删除；之后对 `reports/runtime/` 与临时目录按令牌的前缀（`tvp_` 加至少 20 个字符）扫描，没有命中。新的运行目录只有 `junit.xml` 与 `.last-run.json`。

R2-02 要靠产品把明文存下来再显示才会出现，造不出不牵强的变异，没有做；断言在上表说明。

端到端（`0c9d869`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-3.out`，SHA-256 `831391c93eba44ea2c4e1596820561daa9a684beb1ca6326b0f2d0f4cfd6bf38`。

高、中级条数：2、2。

## 第 3 轮

- 审核的提交：`f13f6f4...38961cf`（effort high）
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T084904Z-r3.i39ndE/review.json`，SHA-256 `ced307229fa141f7a765e6489766440223397097d77a6b74028fc1cc569b9c6c`

| 编号 | 级别 | 问题 | 核实 | 处理（`7e3a6f6`） |
|---|---|---|---|---|
| R3-01 | 中 | 关掉 trace 与截图以后，失败的诊断仍可能带出明文：定位 `code.token` 的严格模式错误会列出元素；“已保存”失效时明文仍在页面上，失败上下文的页面快照会收进去；G4 失败后上传 `reports/runtime/` | 成立，并且比说的更直接：用两个失败的变体实测（对话框关不掉；显示两份明文），前一个的 `error-context.md` 里有明文。原因是失败的定位断言把当时的页面（`matcherResult.ariaSnapshot`）挂在错误上，Playwright 1.63 把它写进 `error-context.md` | 明文在页面里读，只按个数与可见性断言；第一个测试包在 `keepingNoSecret` 里：失败时先把页面换成空白，再只以消息与调用栈重新抛出（不带页面快照），其中每个已经读到的明文都换成 `[secret]` |

实测（chromium，两个失败的变体各跑一次，跑完还原）：两次都失败（退出码 1），运行目录与输出里按令牌前缀扫描没有命中，`error-context.md` 里没有页面快照。记录 `reports/runtime/t015-e2e-mutants/failpath2.log`，SHA-256 `9b6f274ac48ad4c1d7b6fa9af8682c10283ddf6c54b3b6e8ad288d799d3cb377`。修复之前那两次运行的目录（其中一个有明文）已删除。

端到端（`7e3a6f6`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-5.out`，SHA-256 `efeae8392c68243028e6397ec0889d284ccd2248aa4c6abd269cebe921b2601a`；之后对 `reports/runtime/` 与临时目录扫描，没有命中。

高、中级条数：2、2、1。

## 第 4 轮

- 审核的提交：`f13f6f4...3466829`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T085425Z-r4.4OpK2X/review.json`，SHA-256 `5ceb473206af159da06068b4f4c44178fda804797a927ddb7940cb52d05ae152`

| 编号 | 级别 | 问题 | 核实 | 处理（`1bf8b48`） |
|---|---|---|---|---|
| R4-01 | 中 | 整例超时可能绕过令牌脱敏：明文已显示而“已保存”按钮缺失或一直禁用时，`click()` 一直等；G4 没有单独的 actionTimeout，整例先超时进入清理，`keepingNoSecret` 只在 `steps()` 抛错时才清空页面 | 成立，实测：让“已保存”永远找不到（整例 30 秒超时），改前的 `error-context.md` 有页面快照，里面是明文。原因：超时以后测试体还在等，Playwright 在关闭上下文时给页面拍快照，这时 `keepingNoSecret` 还没轮到 | `test.afterEach` 每个用例结束都把页面换成空白：它在关闭上下文之前执行，超时也一样；`keepingNoSecret` 只管把错误换成去掉明文的消息与调用栈（超时以后、上下文关闭才到的错误也经过它） |
| R4-02 | 中 | `checkVisibility()` 默认不看 opacity：明文透明时元素仍有布局框，`innerText` 照样读到，用例通过，用户却看不到唯一一次显示的明文 | 成立，实测：给 `code.token` 加 `opacity: 0`，改前通过 | `checkVisibility` 同时检查 opacity 与 visibility（每个选项两个名字都给：三个引擎接受的名字先后不同） |

实测（chromium，只跑第一个测试，各变体跑完还原）：改前超时 → 失败，运行目录有明文（1 个文件，就是 `error-context.md` 的页面快照）；改后超时 → 失败，没有命中，没有页面快照；改前透明 → 通过；改后透明 → 失败（“one secret, shown”），没有命中。另加一个：把写入者的提交发到不可达的地址，整例超时以后请求上下文关闭，迟到的错误带着请求的调用日志，其中 `Authorization: Bearer [secret]` 已换掉，没有命中。记录 `reports/runtime/t015-e2e-mutants/failpath4.log`，SHA-256 `f42b673f2d9cf7254175bfc4923fceada49bd1d6a398b567fc7b930a455b70a0`。改前超时那次运行的目录（有明文）已删除，之后对 `reports/runtime/` 与临时目录扫描，没有命中。

端到端（`1bf8b48`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-6.out`，SHA-256 `ee57cae4fb4ac2ff6a91ff27bbc84e71259709b94016100c79a1214c39247da8`；之后扫描没有命中。

高、中级条数：2、2、1、2。没有连续三轮不减（第 4 轮比第 3 轮多），继续第 5 轮。

## 第 5 轮

- 审核的提交：`f13f6f4...21868af`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T090437Z-r5.PjZ4en/review.json`，SHA-256 `e649cfe2c8feaefb9390598574bb49543592be3b9f6ec0cae1e0731c05edaab6`

| 编号 | 级别 | 问题 | 核实 | 处理（`21d2452`） |
|---|---|---|---|---|
| R5-01 | 中 | 令牌拆成多个文本节点显示时，明文消失检查会误通过：`shows()` 只在 `page.content()` 序列化的 HTML 里找完整令牌，前缀与其余字符放进相邻的行内元素就找不到，用户却能看到、复制完整令牌 | 成立，实测：刷新以后把写入者的明文拆成两个 `span` 放到页面上，改前通过 | `shows()` 同时查标记、页面文字（`textContent` 与 `innerText`，跨元素连在一起）与输入框的值，仍只给“是否成立” |
| R5-02 | 中 | 权限范围被隐藏时列表检查仍会通过：`toHaveText()` 能匹配隐藏元素 | 成立，实测：刷新以后给 `.scope` 加 `visibility: hidden`，改前通过 | 两行的权限范围都只取看得见的（`filter({ visible: true })`），要正好是所勾的那些 |

实测（chromium，只跑第一个测试，各变体跑完还原）：两个变体改前都通过，改后都失败（明文那条是“listed again, the writer’s secret is not shown again”，权限范围那条是 `toHaveText`），四次运行都没有命中。记录 `reports/runtime/t015-e2e-mutants/failpath5.log`，SHA-256 `bc1d447e223f03620b21faeab6ef6ad37ad22567deb164944dd607f9af2ed45b`。

端到端（`21d2452`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-7.out`，SHA-256 `dd72ab33356afbf9ef3d856f9ce16795b642ee6a0d525ebd4d203617eec5bda4`；之后对 `reports/runtime/` 与临时目录扫描，没有命中。

高、中级条数：2、2、1、2、2。第 4、5 两轮都没有比前一轮少，按收敛检查停审，对修复差异（`21868af...21d2452`）做收口复核。

## 收口复核

- 复核的差异：`21868af...5002160`（第 5 轮的修复，effort high）
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T091021Z-rclosing.ZVxSny/review.json`，SHA-256 `614ccdc12592d5ab8964dea9407f7bd1c45e4d679e8e15e1cafbb1eed4e95242`

| 编号 | 级别 | 问题 | 核实 | 处理（`a02bf43`） |
|---|---|---|---|---|
| R5-C01 | 中 | 完全透明的权限标签仍能通过可见性断言：Playwright 的 `filter({ visible: true })` 保留有布局框、`opacity: 0` 的元素，`toHaveText()` 照样读出文字；第 5 轮的 `visibility: hidden` 变体覆盖不到 | 成立，实测：刷新以后把权限标签的容器设为 `opacity: 0`，改前通过 | 权限范围与明文用同一个可见性（`SEEN`：`checkVisibility` 同时看 opacity（祖先的也算）与 visibility），在页面里取看得见的权限标签的文字，要正好是所勾的那些 |

实测（chromium，只跑第一个测试，各变体跑完还原）：权限标签透明改前通过、改后失败；改后再跑第 5 轮的“权限标签隐藏”与第 4 轮的“明文透明”，都失败；四次运行都没有命中。记录 `reports/runtime/t015-e2e-mutants/failpath6.log`，SHA-256 `12b2780737c91a38ae7b049663b9159d7dd451f0a02abfabf7cb9b8694057a5e`。

端到端（`a02bf43`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-8.out`，SHA-256 `c85153e86da7f8782c2824a19171c87fe0d6095a11d25c9c333764216d554e5d`；之后扫描没有命中。

收口复核没有通过，按约定只复核修复差异（`5002160...a02bf43`），至多 5 次，连续两次不减就停。

## 复核 1

- 复核的差异：`5002160...5c9512f`（收口复核的修复，effort high）
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261204T091320Z-rclosing.KRF3ZW/review.json`，SHA-256 `33d1fdf4178179e6dabb074eb6455cb314e7b2d563c9b48212487580e1a1b6e9`

| 编号 | 级别 | 问题 | 核实 | 处理（`1a63795`） |
|---|---|---|---|---|
| R5-C02 | 中 | 权限标签缩放到零时，列表断言仍会通过：只用 `checkVisibility(SEEN)` 筛选，`transform: scale(0)` 的标签仍有布局框、opacity 与 visibility 正常，`innerText` 照样读出；原来的 `filter({ visible: true })` 会排除包围盒宽高为零的标签 | 成立，实测：刷新以后给 `.scope` 加 `transform: scale(0)`，改前通过；明文同样（`code.token` 缩放到零，改前通过） | 明文与权限标签共用一个判断 `looks`：包围盒要有面积（Playwright 的可见性），同时满足 `SEEN`（不隐藏、不透明） |

实测（chromium，只跑第一个测试，各变体跑完还原）：权限标签、明文缩放到零，改前都通过、改后都失败；改后再跑“权限标签的容器透明”“权限标签隐藏”“明文透明”，都失败；七次运行都没有命中。记录 `reports/runtime/t015-e2e-mutants/failpath7.log`，SHA-256 `59f325756631ff22a627475361c618da521036d3ee77fa1c051dc0ce072c88f1`。

端到端（`1a63795`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-9.out`，SHA-256 `07577ff828e5dda261ebcd11ed897b3d042d06aae58cd868f608bca43e62f0e4`；之后扫描没有命中。

高、中级条数：收口 1、复核 1 为 1，没有减少（第一次）。做复核 2（`5c9512f...` 以后的修复差异）。

## 复核 2

- 复核的差异：`5c9512f...be515c4`（复核 1 的修复，effort high）
- 结论：**pass**；高 0、中 0、低 0
- 原始结果：`reports/runtime/codex-review-20261204T091658Z-rclosing.vORO8C/review.json`，SHA-256 `7e364dc6c3bbacd77a19fc79d6b6ae5f9cce3ebfeeb937cd11f69bccb6803b53`
- 复核 2 的第一次运行（`reports/runtime/codex-review-20261204T091631Z-rclosing.zo9nCX`）开跑以后被我停下，不算一次：给它的审核合同里有一句没核实的话（“颜色、裁剪等外观由截图比对管（T099）”；T099 是 M7 的发布候选，`design/screenshots` 里也没有访问令牌分区的基线）。改成本片不做截图比对及其原因（分区会显示明文，docs/18 第 6 节）以后重跑，就是上面这次。

## 结论

五轮审核（高、中级 2、2、1、2、2，按收敛检查停在第 5 轮）、收口复核（1）与两次复核（1、0），复核 2 通过。没有低级问题待统一修改。
