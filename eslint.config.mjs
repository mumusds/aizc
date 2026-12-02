import js from '@eslint/js';
import { defineConfig } from 'eslint/config';
import globals from 'globals';
import tseslint from 'typescript-eslint';

// 界面文案只来自 contracts/i18n（D19、docs/37）：JSX 里不许出现裸字符串，带文案的属性也不行。
const COPY_ATTRIBUTES = '/^(aria-label|aria-description|aria-placeholder|title|alt|placeholder)$/';
const COPY = '界面文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const noCopyInJsx = [
  { selector: 'JSXText[value=/\\S/]', message: COPY },
  {
    selector:
      ':matches(JSXElement, JSXFragment) > JSXExpressionContainer > :matches(Literal[value=/\\S/], TemplateLiteral)',
    message: COPY,
  },
  // 写成 alt="x" 或 alt={'x'}、alt={`x`}：两种写法各一条，子选择器不能跨过 {} 那一层。
  { selector: `JSXAttribute[name.name=${COPY_ATTRIBUTES}] > Literal`, message: COPY },
  {
    selector: `JSXAttribute[name.name=${COPY_ATTRIBUTES}] > JSXExpressionContainer > :matches(Literal, TemplateLiteral)`,
    message: COPY,
  },
];

// 中文文案在 JSX 之外也不许写进源码（窗口标题、确认框、拼出来的字符串）。英文没法这样逐字认出，靠上面的 JSX 规则。
const CHINESE = '中文文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const noChineseInSource = [
  { selector: 'Literal[value=/[\\u3400-\\u9fff\\uf900-\\ufaff]/]', message: CHINESE },
  { selector: 'TemplateElement[value.raw=/[\\u3400-\\u9fff\\uf900-\\ufaff]/]', message: CHINESE },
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
    rules: { 'no-restricted-syntax': ['error', ...noCopyInJsx, ...noChineseInSource] },
  },
  { files: TESTS, languageOptions: { globals: { ...globals.browser, ...globals.node } } },
  { files: ['extension/**/*.mjs', 'eslint.config.mjs'], languageOptions: { globals: globals.node } },
);
