# T015 第 3 片（端到端）审核记录

Codex（GPT-6.2-Astra，只读，effort high：本片只改测试）审核 `agent/t015-settings...HEAD`。审核合同在 `reports/runtime/contract-e2e.txt`（含 T015 验收与步骤的原文）。

本片的改动：新文件 `tests/e2e/tokens.spec.ts`；`tests/e2e/accounts.ts` 与 `tests/e2e/backend.py` 加两个账号名（`tokens`、`devices`）。产品代码不动。

验收里在端到端之外的部分：“来源标为 ai_generated”与引用资源的归属、并发同键，由第 1 片的接口测试覆盖（`getResource` 还没有实现，端到端读不到 `source_kind`）；撤销后的 401 在这里用真实令牌验证。

## 审核之前的变异

第 1 批（chromium，`tokens.spec.ts`）4 个，全部抓到：明文不显示、确认撤销不发请求、创建时发出全部权限范围、当前设备也有退出按钮。`reports/runtime/t015-e2e-mutants/batch1/mutants.log`，SHA-256 `b22c12ba38d327ae64fb554efc7faf60b82bbf6cc9c452502490a8b4a2e4236d`。

端到端（`750c6e8`，三个引擎）：`TECHVAULT_TEST_DATABASE_URL=…tv-pg17 node_modules/.bin/playwright test -c tests/e2e/playwright.config.ts tokens.spec.ts`，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-1.out`，SHA-256 `cbd0f9631b03a0bdc04bd70e625b9338900f1d954955fd5f77d035994d9d6278`。

## 第 1 轮

- 审核的提交：`f13f6f4...750c6e8`（effort high）
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261204T084057Z-r1.mvpsUg/review.json`，SHA-256 `ec9d48f5089064f5c5dd9824636340b6409673eab0a57b5bc6d2fb49ede992ba`

| 编号 | 级别 | 问题 | 核实 | 处理（`529f369`） |
|---|---|---|---|---|
| R1-01 | 中 | 两个令牌都在同一次页面加载里建好就检查表格：创建的回答已放进本地列表，`GET /tokens` 一直回空也能通过 | 成立 | 建好以后刷新页面，表里的两行与权限范围由服务器的列表给出；撤销以后再刷新，写入者仍是“已撤销”，只读者仍可撤销；设备退出以后刷新，仍只剩当前设备 |
| R1-02 | 中 | `resource_id` 为空时 `getIngestion` 按请求推算类型，生成内容就是 `article`：项标为成功却没有建成文章，断言照样通过 | 成立 | 断言这一项带着 `resource_id`（UUID） |

复核还指出合同里一句说错了：设备退出成功以后，分区是从本地列表移去那一行，只在结果不确定时才重新读列表。合同已改；用例的刷新检查与这一点无关。

第 1 轮的变异（chromium）：第 2 批 3 个，全部抓到：令牌列表回空、列表里不显示已撤销、成功项没有 `resource_id`。`batch2/mutants.log`，SHA-256 `31dd4114a5457e8a72a932e13794f90af705be4d741ff54b1dc97e30e7699564`。

端到端（`529f369`，三个引擎）：同一命令，退出码 0，6 通过；日志 `reports/runtime/t015-e2e-mutants/e2e-2.out`，SHA-256 `08a9b5bbcad85dc7441b2bd5c2754cd2c04b35400a326b3827601441f903c15d`。

高、中级条数：2。
