# T054 中英文界面与国际化目录：第 2 片（网页端）审核记录

审核者 Codex（只读，xhigh），规则同第 1 片（`reports/evidence/T054/review.md`）。

分支 `agent/t054-web-i18n`，以 main 为基点，与第 1 片（偏好接口）互不依赖。交付：
- 国际化库 react-intl（`frontend/apps/web/src/I18nProvider.tsx`）：两份目录接入 `IntlProvider`；`I18nProvider` 持有界面语言，切换时不重新挂载任何组件（输入的文字与状态都在，不刷新页面），文档的 `lang` 与标题跟着变；`useText` 是文案进入页面的唯一途径；日期、数字、相对时间用库的格式化，按当前语言；
- 语言切换控件（`LanguageSwitcher.tsx`）：每种语言用它自己的名字（中文、English），取自平台的 CLDR 数据，不往目录里加文案（加键要改合同）；
- lint 规则：在 JSX 之外也拒绝前端源码里的中文字符串；修正 T000 规则里 `alt={'x'}` 这种写法永远匹配不到的选择器；测试文件不受限（docs/37 第 1 节）；`lint.test.ts` 用项目自己的 ESLint 配置证明这几条；
- 组件测试在 jsdom 里跑（node:test 加 tsx 加载器）。新增依赖：react-intl 12.1.8；测试用 jsdom 31.0.1、@types/jsdom 30.0.0、tsx 4.23.15（都在两周以前发布；esbuild 的安装脚本没有放行，tsx 照常工作）。

开审前的变异检验（受测提交 `f7010a2`；命令 `npm test --workspace frontend/apps/web`，Node 26.8.1）：11 处（切换时重新挂载、`lang` 不跟、标题不跟、格式化用默认语言、`aria-pressed` 反了、切换不生效、语言名用英文、三条 lint 选择器各去掉一条、测试不豁免），不改入变异时退出码 0，11 个用例通过；11 处都抓到。日志 `reports/runtime/mutants-20261202T160042Z-t054b/mutants.log`，SHA-256 `c2783216819df14ac4e4254a9df0b7624b9c6b25949f64234eec4de93bfb4cef`（日志头部的“测试解释器、数据库”是变异脚本的固定头，本次用的是上面的 npm 命令）。

## 第 2 片第 1 轮

- 审核的提交：`origin/main...` 本片记录提交
- 结论：changes_requested；高 1、中 5、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T160943Z-r1.xe2riA/review.json`，SHA-256 `52f255a413cb3a3efdec6e80074d835e7a492744946ce0c6ade603f5288d6dcb`

| 编号 | 级别 | 问题 | 核实 | 处理（`cceec29`） |
|---|---|---|---|---|
| R1-01 | 高 | 条件表达式里的英文（`aria-label={open ? 'Close' : 'Open'}`）与 `document.title = 'Settings'` 都能通过 lint | 成立 | 规则覆盖 JSX 与文案属性里条件、逻辑表达式的每个分支，以及赋给 `title`、`textContent`、`innerText`、`placeholder`、`ariaLabel` 和传给 `alert`、`confirm`、`prompt` 的文字；用例逐条核对拒绝的处数，并核对目录键、`className` 的分支照常放行 |
| R1-02 | 中 | jsdom 31.0.1 在 Node 24 系列要求 24.15 以上，项目声明支持 24.11 起且开了 engine-strict | 成立 | 换成 jsdom 29.0.0；逐个核对锁文件里 136 个声明了 Node 版本的包，都接受 24.11.0。没有在 24.11 上实际跑 `npm ci`：本机只有 Node 26，装旧版 Node 要下载，没做 |
| R1-03 | 中 | 目录的占位符是简单的 `{count}`，数字照原样显示（12345），没按语言格式化 | 成立 | `useText` 先按当前语言格式化数字再填入；组件用例经 `useText` 渲染 `search.count`（12345 与 42），切换前后的整句都核对 |
| R1-04 | 中 | 中文的 `console` 日志被当成界面文案拦下，而 docs/37 允许日志 | 成立 | `console` 调用的参数放行；用例：同一句中文用于 `console.info` 放行，用于 `document.title` 拒绝 |
| R1-05 | 中 | 组件测试只比较地址，切换后刷新当前页查不出来 | 成立 | jsdom 的虚拟控制台记录它做不了的事（刷新、导航），切换期间必须为空；在点击处理里加一次 `reload()` 的变异据此抓到 |
| R1-06 | 中 | 选中的语言只靠颜色区分，强制颜色模式下看不出 | 成立 | 照原型的分段控件（`design/app.css` 的 `.seg`）：选中项加粗、加底色与描边，保留 `aria-pressed` |

后续待办：装饰图片要写 `alt=""`，原来的属性规则也拒绝：顺手修了，空字符串放行、非空照旧拒绝，用例核对。

变异检验（受测提交 `cceec29`，命令 `npm test --workspace frontend/apps/web`）：19 处（lint 选择器逐条去掉或放宽、日志不豁免、`alt=""` 拒绝、数字不格式化、切换时刷新等），不改入变异时退出码 0、14 个用例通过；19 处都抓到。日志 `reports/runtime/mutants-20261202T162724Z-t054b-r1/mutants.log`，SHA-256 `c72a076b0afb033a569938e7ee765451101c0325faf2a51ebfb10f790eee8c8b`。

高、中级条数：6。
