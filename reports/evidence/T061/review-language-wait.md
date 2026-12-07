# T061 的跟进：界面语言用例等保存有了回应再刷新，审核记录

## 起因

2026-12-07 合并 T029 界面分支时，CI 的 G4 有两次（PR #85、#87）在 chromium 的 `tests/e2e/account.spec.ts` 界面语言用例上失败。现象是切换到英文之后刷新页面，标题又回到“设置”。

语言切换（`frontend/apps/web/src/LanguageSwitcher.tsx`）先在页面上换语言，再在后台调用 setPreferences 保存。用例换完语言马上刷新，没有等保存。#87 那次的追踪文件里，`PUT /api/v1/settings/preferences` 发出 11 毫秒后，刷新页面的 `GET /settings` 就开始了，PUT 没有得到回应。产品按文档工作，问题出在用例与自己的保存赛跑。

## 改动

只改 `tests/e2e/account.spec.ts`：在点击英文之前开始等 PUT 的回应。看到英文标题以后，先断言这个回应是 200，再刷新。原有断言都保留，没有改产品代码。

## 第 1 轮

Codex（GPT-6.2-Astra，只读）审 `origin/main..f873f4d`，effort 用 high（只改测试）。结果：通过，0 高 0 中 0 低，没有跟进意见。

- 原始结果：`reports/runtime/codex-review-20261207T173014Z-r1.EsnCKj/review.json`
- SHA-256：`18c6d4bbe17620712092579dc7bb77080c6533079f9f58cb4a7e889b9cf4073f`

审核者写明没有运行端到端用例（只读、禁网），结论来自对差异和相关前后端代码的静态审查。

## 结论

第 1 轮通过，受审的最后一个提交是 `f873f4d`，之后只有本记录。合并之前，按 merge-pr 在最新提交上跑全套检查（包括 G4 的三个引擎）。
