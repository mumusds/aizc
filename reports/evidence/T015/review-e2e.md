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
