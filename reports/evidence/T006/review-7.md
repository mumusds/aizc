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

## 审核以前合并第 6 片

第 6 片审核通过以后（`28d3a7a`）合并进本片（`9550972`）：只有 `docs/26_ADR.md` 冲突，ADR-052 的“影响的文件”取第 6 片的写法，ADR-053 原样留着；合并以后的 ADR 与第 6 片的相比只多 ADR-053。

## 第 1 轮

审核 `agent/T006-fetch-retry`（`28d3a7a`）到 `9550972`。`reports/runtime/codex-review-20261211T031749Z-r1.WCKHIu/review.json`（SHA-256 `9414188a7d0b87f8aa689343c84f36f8a9486c7cc23411672c3ce50c91836122`）：要修改，1 高 3 中 0 低，没有跟进。4 条都核实成立。

- **R1-01（高）重试以后读存入时会话结束或一小时到了，这一项一直没有补救。** 核实：单项受阻的存入上次读到的是 `partial`；`refreshResource` 回 202 以后 `refreshing` 里这一项等着回答以后开始的读，这次读遇到 401（或页面睡过了一小时）就停了。同一个使用者回来、回到首页时 `resume()` 把 `partial` 当作结束，不再读，`refreshable` 与 `linkKeepable` 都因为 `refreshing` 里还有这一项而不给按钮，服务器早已抓到也看不见。修改（`3477c83`）：`resume()` 把“有一项重试已回答、回答以后还没读到存入”的回执当作还在处理，照第 6 条接着跟随。ADR-053 第 2 条写明（`78278a5`）。用例（先在原来的代码上失败）：重试回 202 以后读存入回 401，同一个使用者再登录，存入接着读、变成处理中再变成完成；重试以后页面睡过了一小时，回到首页时读到完成。
- **R1-02（中）“只留链接”以后服务器显示这一项处理中，这一行变回处理中。** 核实：`stateOf` 只在 `blocked(item)` 仍成立时看 `linkOnly`；别处重试了这一项、本页因为另一项的重试再读存入时，它显示“处理中”，与第 3 条的“从此显示为已存入与完成，以后再读存入也一样”不符。修改（`3477c83`）：`linkOnly` 先于别的状态判断。用例：两项受阻，A 只留链接，B 重试，再读时服务器给出 A 处理中、然后完成，A 一直是“已存入”“完成”。
- **R1-03（中）只有受阻项的 `partial` 存入看不见以后仍留在页面里。** 核实：`unsettled()` 把所有原文没放回的 `partial` 当作还等着使用者，`save()` 按它留下回执，所以这种回执虽然被挤出十二行，却一直留在 `store.receipts` 里，连同完整的输入。审核以前的变异测试里“只有受阻项的 `partial` 也等着使用者”存活，当时以为只是看不出效果，把 `unsettled` 改回了原样（见上面的“审核之前的变异测试”），这一判断错了：效果在页面的内存里，不在显示上。修改（`3477c83`）：`partial` 只在有 `failed` 的项时等着使用者（第 5 条的括号）。为了看见页面留着几张回执，`ingest.ts` 加了只给测试用的 `receiptsKept()`（与 `forgetReceipts()` 同类）。用例：原来的挤出用例加一句，十二张以后页面只留十二张。
- **R1-04（中）一小时以内回到首页，还在处理的存入没有从那时起再跟随一小时。** 核实：`resume()` 只在期限已过时延长，已有定时器时也不重新安排，第 59 分钟回到首页只剩一分钟、仍是三十秒一次；第 6 条要“从那时起再跟随一小时，间隔照上面从头算”。修改（`3477c83`）：还在处理的回执回到首页时期限一律改为一小时以后，没有正在读的就立刻读（替换还没到的定时器），以后的间隔从每秒一次算起；正在读的读完以后照新的期限安排。用例：第 59 分钟回到首页，立刻读，之后每秒一次，过了原来的期限仍在读。

检查（`3477c83`，工作区干净）：
- 新用例在修改以前的代码上 5 个失败，各在为它写的那一句断言上（`reports/runtime/t006-mutants/s7-r1-before-fix.out`，SHA-256 `e4817d4bda54566303bf1cbdafaac5798d298e5344c0c0d4beac9a35068431f2`），修改以后 `receipts.test.tsx` 144 个通过（`s7-r1-after-fix.out`，`ba7302cbc134a30afd4ceafa6404d90bc242655b8b01149d5584eb6cd23829bf`）。
- `npm test --workspace frontend/apps/web` 780 个通过（`s7-r1-web.out`，`e8a0518aee64b6b06b60291a27d9268bfc99b6a9ece3a6b5bc370e1cc7ce9087`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r1-e2e-3477c833.out`，`446b883de69de63feb4b55f5d60bba18d176fb8f424e04d44215d6d4eb189788`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r1.py`（SHA-256 `8ce3dd8b412b2034b34c48095516bb28a21cc59520d7450fb253207097911927`），每个变异体收回一处修改：重试以后没读到的不接着跟随；只留链接只在仍受阻时显示完成；只有受阻项的 `partial` 仍等着使用者；回到首页只在过了期限时延长；回到首页留着还没到的定时器。在 `3477c83`、工作区干净时 5 个都被杀死（日志 `s7-r1-mutants-3477c833.log`，SHA-256 `18634bdfa7b59ff53bbf9d4253c6790a6f58fa9be5a8b5654d628d893a96caef`）。

第 1 轮：高、中级 4 条，误报 0。
