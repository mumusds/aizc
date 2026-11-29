import js from '@eslint/js';
import { defineConfig } from 'eslint/config';
import globals from 'globals';
import tseslint from 'typescript-eslint';

// 界面文案只来自 contracts/i18n（D19、docs/37）：JSX 里不许出现裸字符串，带文案的属性也不行。
const COPY = '界面文案来自 contracts/i18n，不能写在源码里（docs/37_I18N.md）';
const noCopyInJsx = [
  { selector: 'JSXText[value=/\\S/]', message: COPY },
  {
    selector:
      ':matches(JSXElement, JSXFragment) > JSXExpressionContainer > :matches(Literal[value=/\\S/], TemplateLiteral)',
    message: COPY,
  },
  {
    selector:
      'JSXAttribute[name.name=/^(aria-label|aria-description|aria-placeholder|title|alt|placeholder)$/] > :matches(Literal, JSXExpressionContainer > :matches(Literal, TemplateLiteral))',
    message: COPY,
  },
];

export default defineConfig(
  { ignores: ['**/dist/**', '**/node_modules/**'] },
  js.configs.recommended,
  tseslint.configs.strict,
  {
    files: ['frontend/**/*.{ts,tsx}'],
    languageOptions: { globals: globals.browser },
    rules: { 'no-restricted-syntax': ['error', ...noCopyInJsx] },
  },
  { files: ['extension/**/*.mjs', 'eslint.config.mjs'], languageOptions: { globals: globals.node } },
);
