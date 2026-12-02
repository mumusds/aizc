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

## 第 2 片第 2 轮

- 审核的提交：`origin/main...` 第 1 轮记录之后的 HEAD
- 结论：changes_requested；高 2、中 2、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T162831Z-r2.rKOR44/review.json`，SHA-256 `268aac5dffba1e0e21464c872003739828ee39aacea7d557078dc62bb45d772b`

| 编号 | 级别 | 问题 | 核实 | 处理（`a5294b9`） |
|---|---|---|---|---|
| R2-01 | 高 | 原生控件自己显示的文字不在规则里：`<input type="submit" value="Save">`、`<optgroup label="Settings">` | 成立 | 按钮式 `input`（submit、reset、button）的 `value`、`option` 与 `optgroup` 的 `label` 算文案；`<option value="en">`、隐藏字段的 `value` 是数据，放行 |
| R2-02 | 高 | 分支规则一头漏一头误：`alert(failed ? 'Save failed' : 'Saved')` 放过，`text(locked ? 'vault.unlock' : 'vault.lock_now')` 里的目录键被拦 | 成立 | 所有显示文字的去处用同一个生成函数：字面量本身，以及沿条件、逻辑表达式往下三层的分支；只沿分支走、不进调用，所以 `text(...)` 里的键放行 |
| R2-03 | 中 | 日志豁免只认直接参数，对象字段与条件分支里的中文日志被拦 | 成立 | `console` 调用里任意深度的中文都算日志；同时赋给界面文字的（`console.info(el.textContent = '完成')`）仍被显示规则拦下 |
| R2-04 | 中 | 组件测试只从中文切到英文，切换控件退化成只能选英文也能通过 | 成立 | 同一次挂载里再切回中文，核对文档语言、标题、两个按钮的状态、草稿、计数与原节点 |

后续待办：`pickLocale` 用前缀判断中文，`zha`（壮语）会被当成中文：顺手修了，按主语言子标签比较，用例加上 `zha`。

变异检验（受测提交 `a5294b9`，命令 `npm test --workspace frontend/apps/web`）：23 处（去掉分支检查、只查一层、分支检查越过调用、按钮 value 不查或所有 input 都查、日志只豁免直接参数、按前缀判断中文等），不改入变异时退出码 0、15 个用例通过；23 处都抓到。日志 `reports/runtime/mutants-20261202T163812Z-t054b-r2/mutants.log`，SHA-256 `df1d7037c9026e853b4d0e6047615e28095a0aea906eb4133f8a69a9473c9d99`。

高、中级条数：6、4。

## 第 2 片第 3 轮

- 审核的提交：`origin/main...` 第 2 轮记录之后的 HEAD
- 结论：changes_requested；高 0、中 3、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T163922Z-r3.RKQQGG/review.json`，SHA-256 `b395ad80d3bc22b78bc9cdad0a67d0bd47678d439756c46ec9a2d4ef53068178`

| 编号 | 级别 | 问题 | 核实 | 处理（`4b05020`） |
|---|---|---|---|---|
| R3-01 | 中 | `<input type={'submit'} value="Save">` 的按钮类型写在花括号里，认不出是按钮 | 成立 | 两种写法都认（`:has` 给出两条完整的选择器，子选择器不能跨过 `{}`）；用例加 `type={'submit'}` 拒绝、`type={'hidden'}` 放行 |
| R3-02 | 中 | `document['title'] = 'Settings'`、`window['confirm']('Delete?')` 用方括号访问，规则只看点号 | 成立 | 同时认静态字符串下标；用例加这两种拒绝，`document['title'] = text(...)` 放行 |
| R3-03 | 中 | 语言按钮约 24 像素高，不到 docs/14 第 6 节的 44 像素 | 成立 | 触屏（`pointer: coarse`）上每个按钮至少 `--s-7`（48 像素）；用例核对样式表与令牌的取值 |

变异检验（受测提交 `4b05020`）：28 处，不改入变异时退出码 0、16 个用例通过；28 处都抓到。日志 `reports/runtime/mutants-20261202T165030Z-t054b-r3/mutants.log`，SHA-256 `6eb21ddfe42dfabff58997a42a58e76f36a28c581aa9c0607ec6d996ac69720a`。

高、中级条数：6、4、3。

## 第 2 片第 4 轮

- 审核的提交：`origin/main...` 第 3 轮记录之后的 HEAD
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T165147Z-r4.l8Ojel/review.json`，SHA-256 `2ad58efc7c3a127aef387c75179e311d2d3fa2ab45a808938682a76e4aa405b6`

| 编号 | 级别 | 问题 | 核实 | 处理（`4dc2118`） |
|---|---|---|---|---|
| R4-01 | 中 | `type={editing ? 'submit' : 'button'}` 由条件选出按钮类型时，`value` 里的英文漏检 | 成立 | `type` 的花括号里任一处可能是按钮类型，就按按钮处理；用例：条件里有按钮类型的拒绝，两个分支都是数据类型的放行 |
| R4-02 | 中 | `(pointer: coarse)` 只看主指针，主指针是鼠标的触屏设备拿不到 44 像素 | 成立 | 改为 `(any-pointer: coarse)`；用例改为要求这个写法 |

后续待办：`children` 与 `aria-valuetext` 两个属性也会显示或读出文字：顺手加进文案属性，用例核对。

变异检验（受测提交 `4dc2118`）：32 处，不改入变异时退出码 0、16 个用例通过；32 处都抓到。日志 `reports/runtime/mutants-20261202T170023Z-t054b-r4/mutants.log`，SHA-256 `00234728f7bf4b6f710179d7bb5690d670e8f7a3f24f86ed953433502f248ade`。

高、中级条数：6、4、3、2。

## 第 2 片第 5 轮

- 审核的提交：`origin/main...` 第 4 轮记录之后的 HEAD
- 结论：changes_requested；高 0、中 2、低 1；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T170133Z-r5.AfBOcT/review.json`，SHA-256 `8d8ded0434a35e86edab26d38c716cb7b51769bafed5628f8384b3c3e21faa8c`

| 编号 | 级别 | 问题 | 核实 | 处理（`2d839da`） |
|---|---|---|---|---|
| R5-01 | 中 | react-intl 的 `defaultMessage` 属性能把英文写进源码，目录里没有这个键时中文界面显示它 | 成立 | `defaultMessage` 算文案属性；用例：带 `defaultMessage` 拒绝、只用目录键放行 |
| R5-02 | 中 | 按钮类型的判断会在条件的比较里找到 `'submit'`（误拦数据值），又漏掉大写的 `type="SUBMIT"` | 成立 | 类型不分大小写；只沿 `type` 可能取到的值的分支看，不看条件本身；用例覆盖这两种 |
| R5-03 | 低 | 模板里用 `保存` 转义写的中文漏检 | 成立 | 按解码后的值再查一次（原文里已有中文的不重复计数）；用例覆盖 |

变异检验（受测提交 `2d839da`）：36 处，不改入变异时退出码 0、16 个用例通过；36 处都抓到。日志 `reports/runtime/mutants-20261202T171545Z-t054b-r5/mutants.log`，SHA-256 `27c4509191c08bb31a9a40912f15b687d5d66523dcb3ede374a838e9c065247d`。

高、中级条数：6、4、3、2、2。

## 第 2 片第 6 轮

- 审核的提交：`origin/main...7168c6a`
- 结论：changes_requested；高 0、中 2、低 1；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261202T171720Z-r6.EwYYoK/review.json`，SHA-256 `f5a33b4e484366a7b99998675ef772bba6bf12d3980e7269b867a2ddb0068eb1`

| 编号 | 级别 | 问题 | 核实 | 处理（`038fabf`） |
|---|---|---|---|---|
| R6-01 | 中 | 消息对象里的 `defaultMessage`（`intl.formatMessage({ id, defaultMessage: 'Save draft' })`）漏检 | 成立 | 对象属性 `defaultMessage` 与 JSX 属性同样检查；用例：带默认文案拒绝、只给目录键放行 |
| R6-02 | 中 | 无插值的模板 `type={`submit`}` 漏检；条件里的 `'submit'`（`(on && 'submit') ? 'hidden' : 'text'`）被误认成取值 | 成立 | 生成 `type` 可能取值的位置：表达式本身、条件表达式的两个结果、逻辑表达式的两边，嵌套三层，不含条件本身；无插值模板按它的字符串算。用例覆盖这两种与嵌套的结果 |
| R6-03 | 低 | `window.console.warn('切换失败')` 的中文日志被拦 | 成立 | `window.console`、`globalThis.console` 的调用也算日志 |

变异检验（受测提交 `038fabf`）：38 处，不改入变异时退出码 0、16 个用例通过；38 处都抓到。日志 `reports/runtime/mutants-20261202T172456Z-t054b-r6/mutants.log`，SHA-256 `cba4708527de0d6b678d5655746d38c6802d989a3dcbcd21222ece34d06c7c61`。

高、中级条数：6、4、3、2、2、2。第 5、6 轮都是 2 条（连续两轮不减少），按规则停审；对本轮的修复做收口复核。这几轮的意见都是静态规则的覆盖面：lint 认得出写在源码里的文案，认不出经变量、函数或运行时拼出来的文案，这是 lint 的固有边界（合同里已写明）；收口复核再出同类意见时按停审以后的做法写成已知边界。

## 第 2 片收口复核：没有通过

- 审核的差异：第 5 轮记录之后到 `1f3d344`（第 6 轮的修复与记录）
- 结论：changes_requested；高 0、中 2、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T172618Z-rclosing.61uWBC/review.json`，SHA-256 `08cbc2c7a33e0fc65a052477d90e2dcf08deaca0a05b6a56d4c0ca0fd1092ebd`

| 编号 | 级别 | 问题 | 核实 | 处理（`527ba8b`） |
|---|---|---|---|---|
| T054-C01 | 中 | 带引号的键 `'defaultMessage'` 本身是字符串字面量，被当成文案（值来自目录也报错） | 成立（第 6 轮修复引入） | 这两条规则从属性的值开始查；用例：带引号的键配目录调用放行、配硬编码值恰好报一次 |
| T054-C02 | 中 | 日志豁免放过任何对象上名为 `console` 的属性，`panes.console.append('就绪')` 把中文显示到页面上也放行 | 成立（第 6 轮修复引入） | 成员形式只认 `window.console`、`globalThis.console`；用例：普通对象的 `console` 属性里的中文仍拒绝 |

后续待办：测试辅助函数 `refusals` 只数规则命中，样例解析失败时“零命中”也会通过：顺手修了，先断言样例解析成功。

变异检验（受测提交 `527ba8b`）：40 处，不改入变异时退出码 0、16 个用例通过；40 处都抓到。日志 `reports/runtime/mutants-20261202T173032Z-t054b-c/mutants.log`，SHA-256 `83ecc83d5c45f394a86d24058fee21cff976b366f39f950abf3ba7431613752a`。

按停审以后的做法，修复后只复核修复差异。

## 第 2 片收口复核之后的复核，第 1 次：通过

- 审核的差异：收口复核记录之后到 `780ebc1`
- 结论：pass；高 0、中 0、低 0；没有后续待办。审核意见：C01 的修复保留了对 `defaultMessage` 值的检查、消除了带引号键名的误报；C02 的修复让普通对象的 `console` 属性命中规则、保留了约定的日志豁免；新用例覆盖了这两处，解析失败也会触发断言
- 原始结果：`reports/runtime/codex-review-20261202T173149Z-rclosing.GEJVwF/review.json`，SHA-256 `ae4b106ea0cfcd68ec2e3c4954a2c08775f465b65c52babc5b1f930c1be20a11`

高、中级条数：各轮 6、4、3、2、2、2；收口复核 2，再复核 0。

**结论：第 2 片在收口复核之后的第 1 次复核通过（受审提交 `780ebc1`）。** 之后只有本记录、把第 1 片合进来、T054 的证据摘要与任务状态。
