# T038 斜杠命令注册表与别名：证据

- 验收（tasks/BACKLOG.json）：“contracts/vectors/command_match.json 的全部用例在 TypeScript 与 Python 两份实现上通过；命令菜单由注册表生成，没有手写的命令清单；中文名、拼音首字母、全拼、英文名、单字母都能调出对应命令；中文输入法组词过程中不触发选择。”
- 依据：docs/31 第 2、7、8 节（命令、匹配规则、快捷键、command-core），决定 D05（命令的唯一来源是 `contracts/commands.json`），设计 `w02-command-menu`，ADR-033（菜单页脚的按键名）。
- 审核记录：第 1 片 `reports/evidence/T038/review.md`，第 2 片 `reports/evidence/T038/review-menu.md`；合同见 `reports/evidence/ADR-033/review.md`。

## 分片与合并

| 片 | 内容 | 分支 | PR | 合并 |
|---|---|---|---|---|
| 合同 | ADR-033：命令菜单页脚的按键名（`key.up`、`key.down`、`key.tab`、`key.escape`） | `agent/t038-key-names` | #40 | 人 |
| 1 | API 的规则与 `listCommands`；共享的 `command-core`（注册表按合同生成带字面量的类型；按固定的 Unicode 15.0 折叠命令词；同一显式空白集合；超长命令词提前判定） | `agent/t038-commands` | #41 | 代理 |
| 2 | 命令菜单（组件、键盘、组词、Esc、触屏与强制颜色），首页的命令栏；本证据与任务状态 | `agent/t038-menu` | 本 PR | 代理 |

## 验收对照

| 要求 | 用例 |
|---|---|
| 向量在 TypeScript 与 Python 两份实现上通过 | `frontend/packages/command-core/src/commands.test.ts`（28 条匹配、11 条解析，逐条）；`tests/unit/test_commands.py`（同一批向量，逐条参数化） |
| 命令菜单由注册表生成，没有手写的命令清单 | `registry.generated.ts` 由 `generate.ts` 从合同生成，网页构建前重新生成，用例核对与合同一致；`ui/commandMenu.test.tsx::/ alone lists every command in the registry order`；`listCommands` 返回注册表（`tests/security/test_commands_api.py`） |
| 中文名、拼音首字母、全拼、英文名、单字母都能调出对应命令 | `ui/commandMenu.test.tsx::the Chinese name, pinyin initials, full pinyin, English name and one letter each call up the command`；E2E `tests/e2e/commands.spec.ts::each kind of key calls up its command`（三种引擎） |
| 中文输入法组词过程中不触发选择 | `ui/commandMenu.test.tsx::while an input method composes, no key moves, chooses or closes anything`（isComposing 与 keyCode 229）；E2E `while an input method composes, Enter, Tab, Space and the arrows choose nothing`（compositionstart 到 compositionend，三种引擎）；真实输入法在 T099 由人核对 |
| 回车、空格、Tab 选中；Esc 关闭；上下键移动 | `ui/commandMenu.test.tsx`（选中、循环、恰好的键回车执行、Esc 两次、按住 Esc、离开输入框、只认主键）；E2E 同文件 |

## 验证

| 片 | 受测提交 | 门禁 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1（#41） | `6f3621c` | G0、G1（115+3）、G2（191）、G3（224）、G4（67）、G6（371）PASS；`reports/runtime/20261203T000440-gates` | `7059f740cab0c35c6c1f9bc3b5eb84979f699ee5bcf1ee1edb80e396f2b22540` |
| ADR-033（#40） | `63bab32` | 规格验证各档 PASS（见 `reports/evidence/ADR-033/review.md`） | |

第 2 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里。各片的 CI 都通过了。

浏览器核对（第 2 片，用 esbuild 打包真实的命令栏，Playwright 1.63.0）：强制颜色下选中行画出焦点环（Chromium）；鼠标点击只选中一次、焦点留在输入框，按钮上按住 Enter 只提交一次（Chromium、Firefox、WebKit）。脚本、输出与哈希在 `review-menu.md`。

变异检验：每轮修复都跑了，日志与 SHA-256 在两份审核记录对应的轮次里；没抓到的变异要么等价并说明，要么补了用例后重跑抓到。

## 审核

Codex（只读）。数字是每次的高、中级条数之和。

| 片 | 力度 | 各轮 | 收口复核 | 结果 |
|---|---|---|---|---|
| ADR-033 | xhigh | 2、0 | | 通过 |
| 1 | xhigh | 4、4、3、1、1、1 | 0 | 通过 |
| 2 | high | 6、4、3、2、2、1、3、2 | 2；再复核 0 | 通过（到 8 轮上限后的收口复核与一次再复核） |

## 已知限制与后续

- 步骤要求 `listCommands`“原样返回注册表”，而 OpenAPI 的 `Command` 不允许多余字段：接口按 OpenAPI 投影，不带 `empty_action`、`hints`、`options` 等；接口调用方要这些字段，先按 ADR 改合同。
- 从 sdist 构建 wheel 在 T025 起就不成（迁移 SQL 的链接在 sdist 里没有目标），命令注册表的链接同样如此；打包随构建镜像的任务做。
- `validation/reference_v2.py` 与 `design/command-core.js` 仍按各自语言的空白与 NFKC 规则解析（护栏与设计，本任务没有改）。
- 首页的命令栏目前只按所选命令显示模式；识别其他文字的模式、执行提交的内容在 T037。
- 第二次主键按下早于第一次松开安排的清理时，旧的清理会清掉第二次的按压记录；只有第一次不在组词中、第二次在组词中、两次间隔不到一个事件循环时才可能漏掉组词保护（`review-menu.md` 末节）。
