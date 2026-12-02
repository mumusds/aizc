import js from '@eslint/js';
import { defineConfig } from 'eslint/config';
import globals from 'globals';
import tseslint from 'typescript-eslint';

// 界面文案只来自 contracts/i18n（D19、docs/37）：JSX 里不许出现裸字符串，带文案的属性也不行，
// 条件与逻辑表达式里决定显示什么的分支也算（open ? 'Close' : 'Open'、empty && 'None'）。
const COPY_ATTRIBUTES = '/^(aria-label|aria-description|aria-placeholder|title|alt|placeholder)$/';
const COPY = '界面文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const TEXT = ':matches(Literal[value=/\\S/], TemplateLiteral)';
const BRANCH = ':matches(ConditionalExpression, LogicalExpression)';
const noCopyInJsx = [
  { selector: 'JSXText[value=/\\S/]', message: COPY },
  { selector: `:matches(JSXElement, JSXFragment) > JSXExpressionContainer > ${TEXT}`, message: COPY },
  { selector: `:matches(JSXElement, JSXFragment) > JSXExpressionContainer ${BRANCH} > ${TEXT}`, message: COPY },
  // 写成 alt="x" 或 alt={'x'}、alt={`x`}：子选择器不能跨过 {} 那一层，所以各一条。alt="" 是装饰图片的写法，放行。
  { selector: `JSXAttribute[name.name=${COPY_ATTRIBUTES}] > Literal[value=/\\S/]`, message: COPY },
  { selector: `JSXAttribute[name.name=${COPY_ATTRIBUTES}] > JSXExpressionContainer > ${TEXT}`, message: COPY },
  {
    selector: `JSXAttribute[name.name=${COPY_ATTRIBUTES}] > JSXExpressionContainer ${BRANCH} > ${TEXT}`,
    message: COPY,
  },
];
// JSX 之外明摆着是给人看的去处：窗口标题、元素的文字与属性、浏览器的提示框。
const SHOWN = '/^(title|textContent|innerText|placeholder|ariaLabel)$/';
const noCopyShown = [
  { selector: `AssignmentExpression[left.property.name=${SHOWN}] > ${TEXT}`, message: COPY },
  { selector: `AssignmentExpression[left.property.name=${SHOWN}] > ${BRANCH} > ${TEXT}`, message: COPY },
  { selector: `CallExpression[callee.name=/^(alert|confirm|prompt)$/] > ${TEXT}`, message: COPY },
  { selector: `CallExpression[callee.property.name=/^(alert|confirm|prompt)$/] > ${TEXT}`, message: COPY },
];

// 中文文案在任何地方都不许写进源码（拼出来的字符串、传给组件的参数）；英文没法逐字认出，靠上面两组规则。
// 日志不受此限（docs/37 §1），所以 console 的参数放行。
const CHINESE = '中文文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const HAN = '/[\\u3400-\\u9fff\\uf900-\\ufaff]/';
const LOGGED = "CallExpression[callee.object.name='console']";
const noChineseInSource = [
  { selector: `Literal[value=${HAN}]:not(${LOGGED} > Literal)`, message: CHINESE },
  {
    selector: `TemplateElement[value.raw=${HAN}]:not(${LOGGED} > TemplateLiteral > TemplateElement)`,
    message: CHINESE,
  },
];
// docs/37 §1：测试与日志不受此限。
const TESTS = ['frontend/**/*.test.{ts,tsx}', 'frontend/**/*.testing.ts'];

export default defineConfig(
  { ignores: ['**/dist/**', '**/node_modules/**'] },
  js.configs.recommended,
  tseslint.configs.strict,
  {
    files: ['frontend/**/*.{ts,tsx}'],
    ignores: TESTS,
    languageOptions: { globals: globals.browser },
    rules: { 'no-restricted-syntax': ['error', ...noCopyInJsx, ...noCopyShown, ...noChineseInSource] },
  },
  { files: TESTS, languageOptions: { globals: { ...globals.browser, ...globals.node } } },
  { files: ['extension/**/*.mjs', 'eslint.config.mjs'], languageOptions: { globals: globals.node } },
);
