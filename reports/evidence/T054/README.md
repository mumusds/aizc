# T054 中英文界面与国际化目录：证据

- 验收（tasks/BACKLOG.json）：“界面所有文案来自 contracts/i18n/zh-CN.json 与 en.json，两份键完全一致；源码里没有硬编码的中文或英文界面文案（lint 规则证明）；切换语言不刷新页面（命令栏里未提交的文字不丢，由 T037 验收）；日期、数字按语言格式化。”
- 依据：docs/37（国际化），docs/07 第 9.1 节（个人偏好只接受浏览器会话），docs/14 第 6 节（触控目标至少 44px），ADR-031 第 2 条（偏好写入先锁工作区行），设计 `w18-settings`。没有新增合同。
- 审核记录：第 1 片 `reports/evidence/T054/review.md`，第 2 片 `reports/evidence/T054/review-web.md`。

## 分片与合并

| 片 | 内容 | 分支 | PR |
|---|---|---|---|
| 1 | 个人偏好接口 `getPreferences`、`setPreferences`（`backend/app/api/preferences.py`）：语言存在 `users.locale`，其余按工作区存在 `user_settings`；只写给出的字段；读库时按出口的口径容错。认证的加锁规则：同一用户的写入先拿用户行、再拿会话行，会话刷新是请求的最后一条语句，锁后用 `clock_timestamp()` 复核会话（登录、改密码、撤销设备、写偏好） | `agent/t054-preferences` | #33 |
| 2 | 网页端：react-intl 接入两份目录（`I18nProvider`，切换不重新挂载、不刷新，`lang` 与标题跟着变；`useText` 先按语言格式化数字再填占位符）；语言切换控件（每种语言用自己的名字，取自平台的 CLDR 数据）；lint 规则拒绝界面文案写进源码；组件测试在 jsdom 里跑；第 1 片合进本片；本证据与任务状态 | `agent/t054-web-i18n` | 本 PR |

## 验收对照

| 要求 | 用例 |
|---|---|
| 界面文案来自两份目录，两份键完全一致 | `frontend/apps/web/src/i18n.test.ts::the catalogs are the contract files`（构建用的就是合同文件）、`every message of both catalogs formats with the library, its placeholders filled`；键与占位符一致：`validation/test_contracts.py::test_i18n_catalogs_have_identical_keys_and_placeholders` |
| 源码里没有硬编码的中文或英文界面文案（lint 规则证明） | `frontend/apps/web/src/lint.test.ts`（8 个用例：用项目自己的 ESLint 配置检查 JSX 文字、文案属性、条件的每个分支、原生控件自己的文字、`defaultMessage`、JSX 之外赋给标题或正文与传给 `alert` 的文字、源码任何位置的中文（含转义）；日志与测试文件放行，样例必须能解析）；G1 的 `npm run check` 先跑 `eslint frontend extension`，检查全部前端源码 |
| 切换语言不刷新页面、状态保留 | `frontend/apps/web/src/I18nProvider.test.tsx`（来回切换两次：没有导航或刷新、组件没有重新挂载、输入框里的文字与计数都在，`lang`、标题、语言按钮的 `aria-pressed` 跟着变）；命令栏里未提交的文字由 T037 验收，真实浏览器的双语外壳 E2E 在 T061 |
| 日期、数字按语言格式化 | 同一组件用例：日期、数字、相对时间在切换前后按当前语言显示，经 `useText` 填入目录占位符的数字也按语言格式化（12345 与 42） |
| 个人偏好：语言、时区、回车行为、弱信号加密方式 | `tests/security/test_preferences_api.py`（25 个用例：默认值即表的默认值；部分写入只改给出的字段并在另一会话读回；语言跟着用户、其余留在工作区；同工作区另一成员的偏好不算我的；合同拒绝的写入 422 且不改数据；库里的异常行按出口的口径显示；`secret` 只能 `disabled`；只接受带 CSRF 令牌的浏览器会话；写入等工作区行；与改密码、登录、撤销设备同时发生的各种顺序）；`tests/contract/test_auth_contract.py`（R054 的响应结构） |
| 触控目标至少 44px（docs/14 第 6 节） | `frontend/apps/web/src/touch.test.ts` |

## 验证

| 片 | 受测提交 | 门禁 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1 | `3a20bbc` | G0、G1（4+2）、G2（142）、G3（224）、G6（369）PASS；`reports/runtime/20261202T165357-gates` | `d7f87c8ff3ad2c812d078610cb2b9ec302b8e826408ec84c21fafc7c506cd634` |

第 2 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里。

变异检验：每轮修复都跑了，日志与 SHA-256 在两份审核记录对应的轮次里。最后几次：第 1 片 31 处全部抓到（`19c7faf`），收口复核的修复另有 5 处、全部抓到（`fcb91b5`）；第 2 片 40 处全部抓到（`527ba8b`）。

## 审核

Codex（只读，xhigh）。数字是每次的高、中级条数之和。

| 片 | 各轮 | 收口复核及之后 | 结果 |
|---|---|---|---|
| 1 | 6、3、4、4（第 3、4 轮不少于前一轮，停审） | 收口复核 2，再复核 1、0 | 通过 |
| 2 | 6、4、3、2、2、2（第 5、6 轮不少于前一轮，停审） | 收口复核 2，再复核 0 | 通过 |

## 需要人知道的

- **CI 没有运行（BLOCKED）**：2026-12-02 15:38Z 之后，GitHub Actions 没有为本仓库创建任何运行。#33 的 `3a20bbc` 与空提交 `c623fc3` 都没有检查结果，main 要求的检查过不了，两片都合并不了。工作流的状态是 active，也没有排队中的运行；代理的令牌读不了 Actions 设置与检查套件（403），像是账号或仓库层面的额度或设置问题，要人看一下。（后来已解决：#34 于 2026-12-03 合并进 main，合并提交 `5537c79`，#33 的提交随它进入。）
- **docs/07 第 8 节与 OpenAPI 矛盾**：文档说阅读偏好 V1 只存在当前浏览器，OpenAPI 说 `appearance` 随账号同步到各个设备。按事实来源的顺序以 OpenAPI 为准实现，文档留待修订。

## 后续待办（各有归属）

- `verify_password` 在进程里第一次遇到未知账户时先生成诱饵哈希再校验，比已有账户的错误密码多一次 Argon2（基线已有，T025）：归认证的后续任务，启动时预先算好诱饵哈希。
- 真实浏览器的双语外壳 E2E：T061；命令栏里未提交的文字在切换语言后还在：T037。

## 偏航自检

1. 对应任务：T054。
2. 合同外新增：没有。语言名取自平台的 CLDR 数据，没有往目录里加键；偏好接口只用合同里的字段。
3. 绕开规则向量：本任务没有向量。
4. 界面令牌与文案：文案都来自目录；语言切换控件的尺寸、颜色用 `design/tokens.css` 的令牌，选中样式照原型的分段控件。
5. 为了通过改测试：没有。
6. 顺手做任务外的事：认证的加锁规则改在登录、改密码、撤销设备上，是偏好写入与改密码同时发生时不死锁、不漏撤销的前提（第 1 片审核）；lint 规则修正了 T000 里永远匹配不到的属性选择器（第 2 片审核）。没有做别的。
