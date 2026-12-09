# T006 第 7 片审核记录：回执上抓取受阻的一项（ADR-053）

本片叠在第 6 片 `agent/T006-fetch-retry` 上（审核范围是相对它的三点差异），审核合同是 ADR-053 第 1–7 条，以及它引用的 ADR-037（回执、会话）、ADR-040（失败回执的补救、`retryJob` 的回答）、ADR-050 第 6 条、ADR-052（`refreshResource`）、docs/09 第 6 节、docs/14 第 67 行。

本片的改动：
- 合同（提交 `37ddf1f`）：ADR-053；文案目录 `contracts/i18n/zh-CN.json`、`en.json` 加 `receipt.fetch_blocked`；docs/29 第三十五批；`MANIFEST.json`。
- 界面（提交 `fd90b78`，变异测试以后 `2bd0b8a`）：`frontend/apps/web/src/ingest.ts`（受阻的项、`refresh`、`keepLink`、跟随一小时）、`frontend/apps/web/src/Receipts.tsx`（文案与两个按钮）、`frontend/apps/web/src/receipts.test.tsx`（15 个新测试，已有的两个随一小时的跟随改写）。
- 端到端（提交 `12fbf47`）：`tests/e2e/backend.py`（`blocked` 账号的抓取在放行以前一律受阻）、`tests/e2e/blocked.spec.ts`（新）、`tests/e2e/accounts.ts`、`tests/e2e/worker.ts`。

审核之前：`frontend/apps/web` 的 `npm test` 776 个通过（`2bd0b8a`）；eslint、prettier、tsc 通过；ruff、mypy 通过。端到端 `tests/e2e/blocked.spec.ts` 在 `12fbf47` 上三个浏览器都通过（`reports/runtime/t006-mutants/e2e-blocked-12fbf47.out`，SHA-256 `a8d208aabef2fecfd71783356f0e95183c4a18e78b1ded0eed0b92ef28cef7b9`）。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；第 4、5、6 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-s7.py`：每个变异体去掉或削弱一条规则（受阻的文案、只留链接以后显示完成、两个按钮、只在提交它的会话里重试、409 与 404 以后不再重试、问着的时候没有按钮、只留链接以后不能重试也不能再留、401 与 403 照 `retryJob`、403 以后确认会话、服务器错误以后仍能重试、五秒没有回答就放弃、回答以后立刻读、回答以后重新跟随一小时、目标是 `content`、先确认会话、回答以前开始的读不算、跟随一小时、三十秒与三秒两段间隔），在分离的检出里各跑一次 `frontend/apps/web/src/receipts.test.tsx`。

- `12fbf47`：日志 `s7-mutants-12fbf47.log`（SHA-256 `3cf70c7d39ee5a1fce37bad7efde29efa9a94bd831bb45d16df29579aed65baf`）。未变异 139 个通过；27 个里 24 个被杀，3 个存活：
  - “403 以后不确认会话”：测试的 403 带 `csrf_failed`，`useApi` 自己先确认了会话，这一处的确认不再发请求，所以去掉它测试照样通过。
  - “只有受阻项的 `partial` 也等着使用者”（`unsettled`）与“只有受阻项的 `partial` 也能放回命令栏”（`undone`）：回执的显示只让 `failed` 的项等着使用者，补救也只放在第一个 `failed` 的项上（`Receipts.tsx` 的 `shownRows` 与 `first`），只有受阻项的存入本来就不等着、不显示“放回命令栏”。这两处改动看不出效果。
- 修复 `2bd0b8a`：新增测试“重新抓取回 403、回复不是完整的 JSON：照样确认会话”；`unsettled` 与 `undone` 改回原样（ADR-053 第 5 条由显示规则保证，原有的两个测试照旧验收）。脚本随之去掉那两个变异体，其余不变。
- `2bd0b8a`：日志 `s7-mutants-2bd0b8a.log`（SHA-256 `7eb36674e91c6f0f73cf9cd869df983a9871fa8e19cd3590c685a7b2e388588c`），脚本 SHA-256 `fdf677d36c5234fdd0880b010a16f5db4130a567a708a0bdc83f4bb9e143d242`。未变异 140 个通过；25 个全部被杀。

## 门禁（审核之前）

`e43e677`：`run_gates.py --established` 全部 PASS（G1 776 + 3，G2 835，G3 385，G4 190，G6 1992），工作区干净。结果 `reports/runtime/t006-slice7-gates-e43e677/20261209T034719-gates/gates.json`（SHA-256 `6ac6cc455b1a1e1e0acef96cafe6be8d60cf22e3fd56a1cfda62dd0079782583`）。
