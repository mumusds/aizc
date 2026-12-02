# T054 中英文界面与国际化目录：第 2 片（网页端）审核记录

审核者 Codex（只读，xhigh），规则同第 1 片（`reports/evidence/T054/review.md`）。

分支 `agent/t054-web-i18n`，以 main 为基点，与第 1 片（偏好接口）互不依赖。交付：
- 国际化库 react-intl（`frontend/apps/web/src/I18nProvider.tsx`）：两份目录接入 `IntlProvider`；`I18nProvider` 持有界面语言，切换时不重新挂载任何组件（输入的文字与状态都在，不刷新页面），文档的 `lang` 与标题跟着变；`useText` 是文案进入页面的唯一途径；日期、数字、相对时间用库的格式化，按当前语言；
- 语言切换控件（`LanguageSwitcher.tsx`）：每种语言用它自己的名字（中文、English），取自平台的 CLDR 数据，不往目录里加文案（加键要改合同）；
- lint 规则：在 JSX 之外也拒绝前端源码里的中文字符串；修正 T000 规则里 `alt={'x'}` 这种写法永远匹配不到的选择器；测试文件不受限（docs/37 第 1 节）；`lint.test.ts` 用项目自己的 ESLint 配置证明这几条；
- 组件测试在 jsdom 里跑（node:test 加 tsx 加载器）。新增依赖：react-intl 12.1.8；测试用 jsdom 31.0.1、@types/jsdom 30.0.0、tsx 4.23.15（都在两周以前发布；esbuild 的安装脚本没有放行，tsx 照常工作）。

开审前的变异检验（受测提交 `f7010a2`；命令 `npm test --workspace frontend/apps/web`，Node 26.8.1）：11 处（切换时重新挂载、`lang` 不跟、标题不跟、格式化用默认语言、`aria-pressed` 反了、切换不生效、语言名用英文、三条 lint 选择器各去掉一条、测试不豁免），不改入变异时退出码 0，11 个用例通过；11 处都抓到。日志 `reports/runtime/mutants-20261202T160042Z-t054b/mutants.log`，SHA-256 `c2783216819df14ac4e4254a9df0b7624b9c6b25949f64234eec4de93bfb4cef`（日志头部的“测试解释器、数据库”是变异脚本的固定头，本次用的是上面的 npm 命令）。
