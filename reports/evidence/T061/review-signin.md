# T061 设计令牌与基础组件：登录页（审核记录）

审核者 Codex（只读）。本片只动界面与 E2E，按规则 7 用 high；规则与停审以后的做法同 `reports/evidence/T061/review.md`。

分支 `agent/t061-sign-in`，叠在基础组件第 2 片与 G4 入口之上，审核范围是合并这两者的提交 `2479fee` 之后的改动。交付见审核合同（登录页、会话、路由、API 客户端、走真实后端的 E2E、登录页的截图比对）。

本机验证：`npm test --workspace frontend/apps/web` 50 个用例通过；`npm run test:e2e`（带 `TECHVAULT_TEST_DATABASE_URL`）14 个用例通过，登录页与 w19-auth 的差异为浅色 20,950 像素（1.62%）、深色 22,470 像素（1.73%）。E2E 后端收到 SIGTERM 时删库（每次运行前后 `tvtest_` 库的数目不变）；修这一点之前留下的 10 个测试库与它们的角色已删掉。
