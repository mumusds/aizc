# T061 设计令牌与基础组件：G4 的 E2E 入口与截图比对（审核记录）

审核者 Codex（只读）。本片改了 CI（`.github/workflows/ci.yml`），是护栏改动，由人合并，审核强度 xhigh；规则与停审以后的做法同 `reports/evidence/T061/review.md`。

分支 `agent/t061-e2e`，从 T054 第 2 片（PR #34）拉出，审核范围是 `f9cd3ab` 之后的改动。交付：
- G4 的入口（ADR-020）：根 `package.json` 加 `@playwright/test` 1.63.0 与 `npm run test:e2e`，用例在 `tests/e2e`；门禁执行器从 `PLAYWRIGHT_JUNIT_OUTPUT_NAME` 读 junit；
- 截图比对：基准图是 `design/screenshots/<主题>/<页面>.png`，差异像素不超过 2%（docs/39 第 9 节），运行时不写基准图；它自己的用例：原型的登录页与两套基准图一致，改动 1% 像素通过、3% 不通过，没有基准图的页面不通过且不写出基准图；
- 第一个 E2E（从 T054 移来）：中文与英文浏览器各走一遍应用外壳，来回切换语言，页面没有刷新；
- CI：新增 e2e 作业，装基准图用的字体（Noto CJK 含各字重、Inter、JetBrains Mono）与锁文件那一版 Playwright 的 Chromium；为同一任务后续的登录页 E2E 带上 PostgreSQL 与 uv。

字体：开发虚拟机原来只有文泉驿正黑，原型自身与基准图差 1.5% 以上（每像素差超过 10% 计）；装上 fonts-noto-cjk、fonts-noto-cjk-extra、fonts-inter、fonts-jetbrains-mono 以后，按 Playwright 的比较只差 2675 像素（约 0.2%）。

开审前的变异检验（受测提交 `c31925e`；命令 `npm run test:e2e`，Node 26.8.1，Chromium 1243）：7 处（基准图放到别处、阈值放宽到 5%、收紧到 1%、允许写入缺的基准图、切换语言时刷新页面、`lang` 不跟、不按浏览器语言），不改入变异时退出码 0；7 处都抓到。“允许写入缺的基准图”那一处确实在 `design/screenshots/light/` 写出了 `no-such-page.png`，用例因此失败；变异结束后已删掉这个文件。日志 `reports/runtime/mutants-20261202T182755Z-t061e/mutants.log`，SHA-256 `6761a210f90a8e68f9ef7cc4952e3dfbdcd00c1124093eb5a1da7bbcb167e3a4`（日志头部的“测试解释器、数据库”是变异脚本的固定头）。
