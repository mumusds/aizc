import js from '@eslint/js';
import { defineConfig } from 'eslint/config';
import globals from 'globals';
import tseslint from 'typescript-eslint';

// 界面文案只来自 contracts/i18n（D19、docs/37）。下面列出界面上显示文字的去处；每个去处里，字面量本身，以及沿条件、
// 逻辑表达式往下（open ? 'Close' : 'Open'、empty && 'None'，嵌套到三层）决定显示什么的分支，都不能是文字。
// 只沿分支走，不进调用：text(locked ? 'vault.unlock' : 'vault.lock_now') 里是目录键，放行。
const COPY = '界面文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const TEXT = ':matches(Literal[value=/\\S/], TemplateLiteral)';
const BRANCH = ':matches(ConditionalExpression, LogicalExpression)';
// `field` limits the first step to one field of `place` (a property's value, not its key).
const shownBy = (place, field = '') =>
  [
    TEXT,
    `${BRANCH}${field} > ${TEXT}`,
    `${BRANCH}${field} > ${BRANCH} > ${TEXT}`,
    `${BRANCH}${field} > ${BRANCH} > ${BRANCH} > ${TEXT}`,
  ].map((path, level) => ({ selector: `${place} > ${level === 0 ? `${path}${field}` : path}`, message: COPY }));
const COPY_ATTRIBUTES =
  '/^(aria-label|aria-description|aria-placeholder|aria-valuetext|title|alt|placeholder|children|defaultMessage)$/';
// type 可能取到的值：表达式本身、条件表达式的两个结果、逻辑表达式的两边，嵌套到三层；条件表达式的条件不是取值
// （type={(on && 'submit') ? 'hidden' : 'text'} 不是按钮）。HTML 的类型不分大小写；无插值的模板（`submit`）也算。
const OUTCOME = ':matches(.consequent, .alternate)';
const valuePositions = (target, depth = 3) => {
  const paths = [];
  let frontier = [['JSXExpressionContainer', null]];
  for (let level = 0; level <= depth; level++) {
    const next = [];
    for (const [path, parent] of frontier) {
      const position = parent === 'ConditionalExpression' ? OUTCOME : '';
      paths.push(`${path} > ${target}${position}`);
      if (level < depth) {
        for (const kind of ['ConditionalExpression', 'LogicalExpression'])
          next.push([`${path} > ${kind}${position}`, kind]);
      }
    }
    frontier = next;
  }
  return paths;
};
const BUTTON_TYPES = '/^(submit|reset|button)$/i';
const BUTTON_TYPE = `:matches(Literal[value=${BUTTON_TYPES}], TemplateLiteral[expressions.length=0][quasis.0.value.cooked=${BUTTON_TYPES}])`;
const TYPE_IS_BUTTON = [`Literal[value=${BUTTON_TYPES}]`, ...valuePositions(BUTTON_TYPE)].map(
  (path) => `JSXAttribute[name.name='type'] > ${path}`,
);
const BUTTON_INPUT = `JSXOpeningElement[name.name='input']:has(${TYPE_IS_BUTTON.join(', ')})`;
const noCopyInJsx = [
  { selector: 'JSXText[value=/\\S/]', message: COPY },
  ...shownBy(':matches(JSXElement, JSXFragment) > JSXExpressionContainer'),
  // 写成 alt="x" 或 alt={'x'}：子选择器不能跨过 {} 那一层，所以各一条。alt="" 是装饰图片的写法，放行。
  { selector: `JSXAttribute[name.name=${COPY_ATTRIBUTES}] > Literal[value=/\\S/]`, message: COPY },
  ...shownBy(`JSXAttribute[name.name=${COPY_ATTRIBUTES}] > JSXExpressionContainer`),
  // 原生控件自己显示的文字：按钮式 input 的 value，option、optgroup 的 label。<option value="en"> 是数据，放行。
  { selector: `${BUTTON_INPUT} > JSXAttribute[name.name='value'] > Literal[value=/\\S/]`, message: COPY },
  ...shownBy(`${BUTTON_INPUT} > JSXAttribute[name.name='value'] > JSXExpressionContainer`),
  {
    selector:
      "JSXOpeningElement[name.name=/^(option|optgroup)$/] > JSXAttribute[name.name='label'] > Literal[value=/\\S/]",
    message: COPY,
  },
  ...shownBy(
    "JSXOpeningElement[name.name=/^(option|optgroup)$/] > JSXAttribute[name.name='label'] > JSXExpressionContainer",
  ),
];
// JSX 之外明摆着是给人看的去处：窗口标题、元素的文字与属性、浏览器的提示框。
const SHOWN = '/^(title|textContent|innerText|placeholder|ariaLabel)$/';
// 点号与方括号两种写法：el.title、el['title']，window.confirm、window['confirm']。
const PROMPTS = '/^(alert|confirm|prompt)$/';
const noCopyShown = [
  ...shownBy(`AssignmentExpression[left.property.name=${SHOWN}]`),
  ...shownBy(`AssignmentExpression[left.property.value=${SHOWN}]`),
  ...shownBy(`CallExpression[callee.name=${PROMPTS}]`),
  ...shownBy(`CallExpression[callee.property.name=${PROMPTS}]`),
  ...shownBy(`CallExpression[callee.property.value=${PROMPTS}]`),
  // react-intl 消息对象里的 defaultMessage：intl.formatMessage({ id, defaultMessage: 'Save' })。
  ...shownBy("Property[key.name='defaultMessage']", ':matches(.value)'),
  ...shownBy("Property[key.value='defaultMessage']", ':matches(.value)'),
];

// 中文文案在任何地方都不许写进源码（拼出来的字符串、传给组件的参数）；英文没法逐字认出，靠上面两组规则。
// 日志不受此限（docs/37 §1）：console 调用里的中文都放行，不论在参数的哪一层；同时写入界面的（console.info(el.textContent
// = '完成')）仍由上面的规则拦下。
const CHINESE = '中文文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const HAN = '/[\\u3400-\\u9fff\\uf900-\\ufaff]/';
// console.x(...), window.console.x(...), globalThis.console.x(...); not some other object's `console` property.
const LOGGED =
  ":matches(CallExpression[callee.object.name='console'], CallExpression[callee.object.object.name=/^(window|globalThis)$/][callee.object.property.name='console'])";
const noChineseInSource = [
  { selector: `Literal[value=${HAN}]:not(${LOGGED} Literal)`, message: CHINESE },
  { selector: `TemplateElement[value.raw=${HAN}]:not(${LOGGED} TemplateElement)`, message: CHINESE },
  // 转义写成的中文（\\u4fdd\\u5b58）：按解码后的值看。
  {
    selector: `TemplateElement[value.cooked=${HAN}]:not([value.raw=${HAN}]):not(${LOGGED} TemplateElement)`,
    message: CHINESE,
  },
];
// 样式写在 CSS 里，只用 design/tokens.css 的令牌（docs/39 第 4 节）：源码里不写 style 属性、不改元素的 style，
// 也不写十六进制色值。
const STYLE = '样式写在 CSS 里，只用 design/tokens.css 的令牌（docs/39_DESIGN_SYSTEM.md 第 4 节）';
const HEX = '/^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i';
const noStyleInSource = [
  { selector: "JSXAttribute[name.name='style']", message: STYLE },
  { selector: "AssignmentExpression[left.property.name='style']", message: STYLE },
  { selector: "AssignmentExpression[left.object.property.name='style']", message: STYLE },
  { selector: "CallExpression[callee.object.property.name='style']", message: STYLE },
  { selector: `Literal[value=${HEX}]`, message: STYLE },
  { selector: `TemplateElement[value.cooked=${HEX}]`, message: STYLE },
];
// docs/37 §1：测试与日志不受此限。
const TESTS = ['frontend/**/*.test.{ts,tsx}', 'frontend/**/*.testing.ts'];
// 由合同逐字生成、并有用例核对与合同一致的数据（command-core 的 registry.generated.ts，来自 contracts/commands.json）
// 与 contracts/i18n 一样是合同，不是写在源码里的文案；只查样式规则。只认这一个文件：别的 *.generated.ts 照常查文案。
const GENERATED = ['frontend/packages/command-core/src/registry.generated.ts'];

export default defineConfig(
  { ignores: ['**/dist/**', '**/node_modules/**'] },
  js.configs.recommended,
  tseslint.configs.strict,
  {
    files: ['frontend/**/*.{ts,tsx}'],
    ignores: [...TESTS, ...GENERATED],
    languageOptions: { globals: globals.browser },
    rules: {
      'no-restricted-syntax': ['error', ...noCopyInJsx, ...noCopyShown, ...noChineseInSource, ...noStyleInSource],
    },
  },
  { files: GENERATED, rules: { 'no-restricted-syntax': ['error', ...noStyleInSource] } },
  { files: TESTS, languageOptions: { globals: { ...globals.browser, ...globals.node } } },
  {
    files: ['extension/**/*.mjs', 'eslint.config.mjs', 'tests/e2e/**/*.{ts,mjs}'],
    languageOptions: { globals: globals.node },
  },
);
