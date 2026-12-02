# T061 设计令牌与基础组件：证据

- 验收（tasks/BACKLOG.json）：“前端与扩展从 design/tokens.css 引入同一套令牌，不另写颜色与间距常量；截图比对的设施建好（Playwright，基准图取自 design/screenshots，阈值按 docs/39），各页面的比对由实现该页的任务加上；明暗两套主题都通过 AA 对比度；登录页（w19-auth 的登录部分）与 design/web 下对应页面做截图比对，差异在 docs/39 规定的阈值内，登录成功进入首页，失败的提示不透露账号是否存在；设置的“偏好”分区里能修改登录密码、退出登录（接口在 T025）。”
- 依据：docs/39（设计系统），docs/14（交互），docs/37 第 1 节（界面语言），docs/07 第 9.1 节（浏览器会话与 CSRF），ADR-020（G4 的入口），ADR-032（本任务的文案键），设计 `w19-auth`、`w18-settings`。
- 审核记录：第 1 片 `review.md`，基础组件第 2 片 `review-components.md`，G4 `review-e2e.md`，登录页与“偏好 → 账号” `review-signin.md`；文案键见 `reports/evidence/ADR-032/review.md`。

## 分片与合并

| 片 | 内容 | 分支 | PR | 合并 |
|---|---|---|---|---|
| 合同 | ADR-032：应用外壳、基础组件、登录页、“偏好 → 账号”的文案键（两份目录同步） | `agent/t061-i18n-keys` | #35 | 人 |
| 1 | 网页端与扩展引入 `design/tokens.css`；样式只用令牌、焦点可见、减少动效的检查；按样式求出的 AA 对比度检查；按钮、输入、标签、类型标记、模式标签、状态栏 | `agent/t061-ui-base` | #36 | 代理 |
| 2 | 命令栏、行式列表、对话框（整页一个模态栈）、提示条 | `agent/t061-ui-more` | #38 | 代理 |
| G4 | E2E 入口（Playwright 1.63.0，三种引擎）、截图比对设施（基准图只读）、双语外壳 E2E、CI 的 e2e 作业 | `agent/t061-e2e` | #37 | 人 |
| 3 | 登录页、会话（会话编号、登录与退出在各标签页之间一次一个、CSRF 拒绝后重新确认身份）、路由、“偏好 → 账号”（改密码、退出登录、界面语言按会话依次存为偏好），走真实后端的 E2E（每次运行自建的私有目录放测试账号与临时证书）与登录页截图比对；本证据与任务状态 | `agent/t061-settings` | 本 PR | 代理 |

## 验收对照

| 要求 | 用例 |
|---|---|
| 前端与扩展从 `design/tokens.css` 引入同一套令牌 | `frontend/apps/web/src/tokens.test.ts`（网页端自己引入这份文件；与 `contracts/design-tokens.json` 在两套主题、选定或跟随系统时一致）；`extension/test/build.test.mjs::the extension ships design/tokens.css itself` |
| 不另写颜色与间距常量 | `frontend/apps/web/src/css.test.ts`（颜色、字号、间距、圆角、时长只用令牌，自定义属性也查；令牌都存在）；`lint.test.ts`（源码不写 `style`、不写十六进制颜色） |
| 截图比对的设施（基准图取自 `design/screenshots`，阈值按 docs/39） | `tests/e2e/screenshots.spec.ts`（原型登录页与两套基准图一致；在基准图上涂 25,920 像素通过、25,921 不通过；没有基准图的页面不通过也不写出；运行不得写基准图：`--update-snapshots`、指向 `design/` 的输出目录与 junit 都在用例之前被拒绝） |
| 明暗两套主题都通过 AA | `frontend/apps/web/src/contrast.test.ts`（从样式求出文字所在的每对颜色，两套主题；焦点环与空输入框的边框 3:1） |
| 键盘焦点可见，尊重减少动效 | `css.test.ts::keyboard focus is visible everywhere, and motion stops when the system asks for less`；强制颜色下的命令栏、窄屏命令栏在 Chromium 里的核对见 `review-components.md` |
| 基础组件 | `frontend/apps/web/src/ui/ui.test.tsx`（按钮、输入、标签、类型标记、模式标签、状态栏）、`ui/more.test.tsx`（命令栏、行式列表、对话框、提示条） |
| 登录页与 w19-auth 截图比对，差异在阈值内 | `tests/e2e/signin.look.spec.ts`（两套主题；差异浅色 22,470 像素、深色 20,950 像素，上限 25,920，见 `review-signin.md` 的运行证据） |
| 登录成功进入首页 | `tests/e2e/signin.spec.ts::signing in goes to the home page, and the session lasts across a reload`（Chromium、Firefox、WebKit） |
| 失败的提示不透露账号是否存在 | `signin.spec.ts::a wrong password and an unknown account get the same answer, and nothing else is said`；`SignIn.test.tsx` |
| “偏好”里修改登录密码、退出登录 | `tests/e2e/account.spec.ts`（每种错误说明原因，改好后刷新仍登录、旧密码登录失败、新密码成功；退出登录）；`signin.spec.ts`（退出答复迟到时，同一标签页与另一个标签页的登录都排在它之后，刷新后仍登录）；`Settings.test.tsx`（拒绝、连不上、等待中不能关闭、按字符计长度、迟到的答复不影响新会话、CSRF 拒绝后换成服务器说的账号） |
| 中英文外壳，切换不刷新（从 T054 移来） | `tests/e2e/shell.spec.ts`（三种引擎） |

## 验证

| 片 | 受测提交 | 门禁 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1（#36） | `85b2bc2` | G0、G1（41+3）、G2（142）、G3（224）、G6（369）PASS；`reports/runtime/20261202T194920-gates` | `8631c9e50181c14414f90aadca23914a168f8c1930b317a0598ca38a752c2540` |
| 2（#38） | `dcb9697` | G0、G1（70+3）、G2（142）、G3（224）、G6（369）PASS；`reports/runtime/20261202T203605-gates` | `65000ecd677f531b12dc7ea2e917622ed6300ad12ebdcacb924a0d6ed05ca018` |
| G4（#37） | `e113ec7` | G0、G1（16+2）、G2（142）、G3（224）、G4（20）、G6（369）PASS；`reports/runtime/20261202T202027-gates`（第一次运行时 G3 有一个对时间敏感的用例在机器忙时失败，空闲时重跑通过，见该 PR） | `071dc5c026b9e66fa825cd847ee97005a6c4d010f48908a211e27a6430c92ff5` |

第 3 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里。三片的 CI 都通过了（G4 的 e2e 作业在 GitHub 上第一次运行即通过）。

变异检验：每轮修复都跑了，日志与 SHA-256 在各片审核记录对应的轮次里；没抓到的变异要么等价并说明，要么补了用例后重跑抓到。

## 审核

Codex（只读）。数字是每次的高、中级条数之和。

| 片 | 力度 | 各轮 | 收口复核及之后 | 结果 |
|---|---|---|---|---|
| 1 | high | 6、3、4、3、5、5 | 3；再复核 2、3、2、1、0 | 通过 |
| 2 | high | 8、5、4、4、4 | 2；再复核 1、0 | 通过 |
| G4 | xhigh | 4、4、4 | 5；再复核 3、1、3、0 | 通过 |
| 3 | high | 8、8、8 | 4；再复核 4、3、2、2、2 | 停审：第 5 次的两条已修、未再审，已知限制见 `review-signin.md` 末节 |

## 已知限制与后续

- 静态对比度检查的已知限制（只在光标下才出现的状态规则、带括号引号值的选择器组）：在 T030 用真实浏览器的计算样式核对。
- 列表页面接入行式列表时，行操作不要放进窄屏收起的元信息位（原型把操作移到正文下方）。
- 命令栏随宽度重算行数（ResizeObserver）的浏览器用例随 T037 的 E2E 加上；模式识别与命令菜单在 T037、T038。
- `tests/integration/test_jobs.py` 的心跳用例用 1 秒租期，机器忙时会失败一次（G4 的 PR 里记了），没有改。
- 会话的并发处理（会话编号、登录与退出在各标签页之间一轮一锁、每轮 20 秒）最后一次修改没有经过独立审核；没有 Web Locks 的浏览器只在本页内依次进行；测试账号的密码会出现在 CI 构件的 trace 里（只在本次运行的临时库里有效）。详见 `review-signin.md` 末节。
