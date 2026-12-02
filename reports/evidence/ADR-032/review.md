# ADR-032 审核记录（分支 agent/t061-i18n-keys）

给 T061 的界面在两份文案目录里加键。改的是合同，由人合并。规则见 `.claude/skills/codex-review/SKILL.md`；只动文案，按规则 7 用 high。分支从 main 拉出，不依赖 T054 的两个未合并 PR；T061 的实现分支把它合进去用。

## 第 1 轮

- 审核的提交：`origin/main...331adad`
- 结论：changes_requested；高 0、中 4、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T175757Z-r1.hR6opu/review.json`（主工作区也存了一份），SHA-256 `85a18b1cf1348dbad04faa09d249d9f059dfbc7070f577ce5bc42d744301cf52`

| 编号 | 级别 | 问题 | 核实 | 处理（本提交） |
|---|---|---|---|---|
| R1-01 | 中 | 登录页的英文口号在原型里是两行（Save anything. / Find it anytime.），与首页单行的 `app.tagline` 不同 | 成立 | 加 `auth.tagline`，中文与首页相同，英文保留换行 |
| R1-02 | 中 | 命令栏在 760 像素及以下用短提示（写点什么，或输入 /），目录里没有 | 成立 | 加 `command.placeholder.short` |
| R1-03 | 中 | 登录页的语言按钮要显示语言的自称（中文、English），目录里没有 | 不改 | T054 第 2 片（PR #34，已审核通过）用平台的 CLDR 数据（`Intl.DisplayNames`）给出每种语言的自称，不进目录；本分支从 main 拉出，看不到它。ADR 写明这一点 |
| R1-04 | 中 | ADR 说 `i18n.test.ts` 格式化两份目录的每一条，main 上的测试没有这么做 | 成立 | 改写：那是 T054 第 2 片的测试，合并之前 main 上只核对 `app.full_name`；Python 的目录检查按实际写全 |

另外，T061 第 1 片的审核（T061-06）指出标签要说明是谁加的（原型 `design/core.js` 的 `title`：AI 加的、你加的），一并加 `tag.by_ai`、`tag.by_user`。共 33 个键，目录 320 个键。

后续待办：现有的 `command.hint.weak` 与原型 `design/core.js` 第 212 行的弱信号提示措辞不同（原型告诉使用者可以用 /加密），接入这个交互的任务（T037）按 docs/37 对齐。

高、中级条数：4。

## 第 2 轮

- 审核的提交：`origin/main...34373a9`，重点是 `331adad..34373a9`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261202T180227Z-r2.zlMMPH/review.json`（主工作区也存了一份），SHA-256 `4c7fcae6ee4dd1fec57896cf5c87fabdcf2add930a1d6be775d63e738e8b04c9`

| 编号 | 级别 | 问题 | 核实 | 处理（本提交） |
|---|---|---|---|---|
| R2-01 | 中 | 对话框右上角关闭按钮的无障碍名称（关闭、Close）目录里没有；`command.menu.close` 是命令菜单的按键说明，英文小写 | 成立 | 加 `common.close` |
| R2-02 | 中 | 状态栏三个 `{state}` 模板没有可填的状态词（在线、离线、未接入；已启用、已关闭；已上锁、已解锁） | 成立 | 按原型 `design/web/app.js` 的状态栏加七个键，放在各自的模板旁 |

后续待办（归接入这些交互的任务）：T037 接入命令栏时，`command.hint.secret` 的英文也与原型 `design/core.js` 第 212 行有出入，与 `command.hint.weak` 一起对齐；阅读页的可移除标签要补“移除标签”（`design/core.js` 第 46 行）。

共 41 个键，目录 328 个键。

高、中级条数：4、2。

## 第 3 轮

- 审核的提交：`origin/main...95c4e58`，重点是 `34373a9..95c4e58`
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T180541Z-r3.DE0t3N/review.json`（主工作区也存了一份），SHA-256 `c007cc2bf0331856ce011dee03de9e7e12fc58778f8073633a7b0e83a62bbb14`

| 编号 | 级别 | 问题 | 核实 | 处理（本提交） |
|---|---|---|---|---|
| R3-01 | 中 | 登录后的应用外壳要用的三个无障碍名称（主导航、知藏首页、只有图标的通知按钮）目录里没有 | 成立 | 加 `nav.main`、`nav.brand`、`nav.notifications` |
| R3-02 | 中 | 对话框不另给按钮时的默认确认按钮（好、OK）目录里没有 | 成立 | 加 `common.ok` |

后续待办：`statusbar.processing` 的英文是 `{count} processing`，原型同一处是 `Processing 3`。同一处措辞不同，按 docs/37 以原型为准，本提交一并改为 `Processing {count}`（中文不变），不再留作后续。

为了不再一轮轮补，本提交之前逐行核对了 T061 用到的原型部分：`design/web/app.js` 的 `shell()`、`design/core.js` 的 `dialog()` 与 `toast()`、登录页（`design/web/app2.js` 第 232–236 行）、设置“偏好”分区里本任务做的“界面语言”一行与“账号”面板。其余句子目录里都已有键，或不归本任务：“原型：数据只存在这台浏览器”与登录页的“演示环境：……”是原型自己的说明；“— AI 智能知识收藏系统”由 `app.subtitle` 加上样式里的破折号拼成；“至少 12 位。”“注册”是 T055 的注册页；偏好分区的主题与阅读字号归 T023，短文本按回车归 T037，时区归 T041，弱信号加密归 T045，各自接入时加键。共 45 个键、改一个键的英文，目录 332 个键。

高、中级条数：4、2、2。

## 第 4 轮：通过

- 审核的提交：`origin/main...bc4ae9e`，重点是 `95c4e58..bc4ae9e`
- 结论：pass；高 0、中 0、低 0；后续待办 1 条。审核意见：两份目录各新增 45 个键，键序、命名与占位符一致；39 个取自原型的键中英文都与对应位置相符，登录口号保留了换行；唯一改动的旧值 `statusbar.processing` 已对齐原型；六句新写的提示与接口情形相符，`auth.failed` 对账号不存在与密码错误用同一句；ADR 的数量与改动一致，没有发现 T061 范围内的遗漏
- 原始结果：`reports/runtime/codex-review-20261202T180908Z-r4.RavaP4/review.json`（主工作区也存了一份），SHA-256 `2ed595f66288a3b6da5f4651a398d0162b67537bb9ea6cc67eefa18eeb220818`

后续待办：T037 接入命令栏的附件时，要补移除按钮的无障碍名称（原型 `design/core.js` 第 215 行的“移除 / Remove”；现有 `later.remove` 的中文是“移出”，不是同一处）。

高、中级条数：4、2、2、0。

**结论：第 4 轮通过（受审提交 `bc4ae9e`）。** 之后只有本记录的提交。
