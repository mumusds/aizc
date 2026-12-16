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

## 第 2 轮

审核 `agent/T006-fetch-retry` 到 `a11c806`，重点是第 1 轮的修复 `9550972..a11c806`。`reports/runtime/codex-review-20261211T035956Z-r2.XoP5tQ/review.json`（SHA-256 `a452f53c3b57bf4104ef9505276791b9ac094ba6590ee4befc3947c1e14328cc`）：要修改，1 高 4 中 0 低，没有跟进。5 条都核实成立；R2-02、R2-04 是第 1 轮 R1-03 的修改引出的（只有受阻项的 `partial` 能被挤掉以后，挤掉的时机与条件不周全）。

- **R2-01（高）“重试”本身回 401、403，同一个使用者回来以后不再读存入。** 核实：`dropped()` 去掉这一项的 `refreshing`，上次读到的是 `partial`，`resume()` 当作已结束；第 2 条写的是“同一个使用者回来以后再读”。与第 1 轮 R1-01（202 以后的读回 401）是两条路。修改（`fb99603`）：401、403 时这一项照“已回答、还没读到”记下（`after` 取当时开始过的读数），同一个使用者回来时 `resume()` 接着读；403 以后核对会话没有回答、页面仍是这个会话的，立刻读（`be7c182` 补了这一条的用例：变异测试里收回它的变异体先存活）。原来两个 403 的用例写的是“不读存入”，与第 2 条不符，改为页面跟上同一个使用者的新会话以后读一次。ADR-053 第 2 条写明（`87edb14`）。用例：重试回 401，同一个使用者再登录，存入再读（别处已抓到，显示完成）；403 以后核对没有回答，立刻读，补救回来。
- **R2-02（中）核对会话期间新存一次，刚按的“重试”被丢掉。** 核实：受阻的回执排在第十二张时按“重试”，先等 `/auth/me`；这时再存一次，`unsettled()` 不看 `refreshing`，旧回执被挤掉，核对回来以后 `refresh()` 找不到回执，请求不发。修改（`fb99603`）：有一项“重试”问着、还没读到存入的回执等着使用者，不被挤掉。用例：第十二张上按“重试”、核对挂起时新存一次，核对回来以后照样发 `refreshResource`，读到以后这张回执才走。
- **R2-03（中）一次存入多于十二项，受阻的那一项看不到。** 核实：`shownRows()` 只先留 `failed` 的行，再按次序取十二行；十三个链接里第十三个受阻，它的说明与两个按钮都在第十二行以后。修改（`fb99603`）：一次存入里，受阻、没有只留链接的项先于它建成的项占这次存入能显示的行，各行仍按原来的次序显示；更新的存入的行照旧在前（第 5 条的“可以被更新的回执挤掉”不变）。第 5 条写明。用例：十二个建成的加一个受阻的，十二行里有受阻的那一行，排在最后，第十二个建成的让出位置。
- **R2-04（中）存新的时候还在处理、后来读到只有受阻项的回执，仍留在页面里。** 核实：回执留不留只在 `save()` 里算；那时它还在处理，算作等着，后来读到 `partial` 也不再算，直到再存一次或清空。修改（`fb99603`）：留下哪些回执抽成 `keep()`，存新的时候与每次读到存入以后都算。第 5 条写明两个时机。用例：旧回执处理中时存了十二张，读到只有受阻项以后，页面只留十二张。
- **R2-05（中）一小时的用例按实现导出的期限拨钟，期限改短看不出来。** 核实：用例在第十分钟看一次三十秒一次的读，然后拨过 `POLL_FOR_MS`；实现把期限改成三十分钟，用例照样通过（三十到六十分钟之间没有验证），三十秒的间隔也取实现的常量。修改（`fb99603`，只改用例）：时间按 ADR-053 写明（秒、分、时），第 59 分钟仍读、过了一小时不读；第 1 轮 R1-04 的用例同样改用写明的一小时。验收写明（`87edb14`）。

检查（`be7c182`，工作区干净）：
- 新用例与改过的两个 403 用例在修改以前的代码上 6 个失败，各在为它写的断言上（`reports/runtime/t006-mutants/s7-r2-before-fix.out`，SHA-256 `ffad7089f9839c5ac1afa2d080e6a95a7e490bac112f135d45abdf59bc6decbb`；一小时的用例在原代码上本来就通过，它的效果看下面的变异体），修改以后 `receipts.test.tsx` 148 个通过（`s7-r2-after-fix.out`，`f5794a1c536fe8c21ba3bc7bb1a1b75b3b8839f5acd0b85d09cb57adcde3861d`），补了 403 的用例以后 149 个。
- `npm test --workspace frontend/apps/web` 785 个通过（`s7-r2-web.out`，`3a46f5de85b60ad5f08837988e0fa22a259423b7677b0f208fd0dfdee346f83f`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r2-e2e-be7c1825.out`，`6715ed50c55edeeedec778889059108cba95fc711e58adc70c39c254c983f7d6`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r2.py`（SHA-256 `4d68c0e316f9f8232b97c77fecfda89fb39e05ba8876aca4946bae42d12b3cbc`），6 个变异体：401、403 时去掉这一项的问询（回来不读）；403 以后核对没有回答也不读；问着的回执可以被挤掉；一次存入的行按次序截断；只在存新的时候算留下哪些回执；跟随半小时。在 `fb99603` 上 5 个被杀、1 个存活（403 以后核对没有回答也不读：没有用例），补了用例（`be7c182`）以后在 `be7c182` 上 6 个都被杀死（日志 `s7-r2-mutants-fb99603e.log`，`d60511e36d42f53b1358af5a4fede104e10fd93a7e5dba69a06b1e16e598a751`；`s7-r2-mutants-b.log`，`2bee3c6d414070512acd5652b2cfee864dd1f1796b39d7c9dc6e1bea8dafc4dd`）。

第 2 轮：高、中级 5 条，误报 0，其中 2 条（R2-02、R2-04）是第 1 轮的修改带进来的。第 1、2 轮是 4、5 条，第 3 轮如果不少于 5 条，按 codex-review 第 5 条停审，做收口复核。

## 第 3 轮

审核 `agent/T006-fetch-retry` 到 `8c824c6`，重点是第 2 轮的修复 `a11c806..8c824c6`。`reports/runtime/codex-review-20261211T041631Z-r3.CCIQfI/review.json`（SHA-256 `64dacbb16daf2594e5f4c723e376e4303278d4331b0fb4abe48bf811578d06aa`）：要修改，1 高 3 中 0 低，没有跟进。4 条都核实成立，都在第 2 轮的修改里（R3-01 是 R2-04 带进来的，R3-02、R3-03 是 R2-01 没想全的，R3-04 是 R2-05 的用例仍有空子）。

- **R3-01（高）别的回执读到状态时，把原文放回过命令栏的旧回执也挤掉。** 核实：R2-04 的 `keep(store.receipts)` 在每次读到存入以后对所有回执算一遍；原文放回命令栏的回执（`back` 为真）不再等着使用者，在最近十二张以外就被挤掉；离开首页时 `App.tsx` 的 `reopen(id)` 找不到它，回到首页这张回执也不再提供原文，没存的输入丢了。修改（`dd37b4e`）：读到存入以后只让读到的那一张走（它这样结束、在最近十二张以外），别的回执不动；`keep()` 收回，存新的时候照原来算。ADR-053 第 5 条写明（`bf293ed`）。用例：失败的存入在十二张以外等着，放回原文，别的存入读了一次，离开首页再回来，它的回执仍提供原文、放回以后是原来的输入。这个用例第一次写成“回来以后命令栏里就是原文”（`s7-r3-before-fix.out` 里它的失败），不对：失败的存入回来以后由回执再提供，不自动放回（ADR-037）；改成按“放回命令栏”以后，在第 2 轮的 `keep()` 上失败（下面的变异体）。
- **R3-02（中）“重试”的 401、403 在同一个使用者回来以后才到，不读存入。** 核实：首页回来时 `resume()` 已经跑过，那时这一项的 `after` 还是空，不算“已回答没读到”；迟到的 401 只记下，403 也只在原来的会话里读。修改（`dd37b4e`）：401、403 记下以后，页面已在同一个使用者核对过的会话里（`store.verified` 是现在的会话、不是发出时的），立刻读。用例：重试问着，另一次存入回 401 结束会话，同一个使用者再登录，之后重试才回 401：立刻读到存入。
- **R3-03（中）过了一小时再重试，403 以后核对没有回答，不读。** 核实：`unread()` 不改期限，`follow()` 见期限已过直接返回。修改（`dd37b4e`）：401、403 记下时从回答起再跟随一小时。用例：过了一小时重试，403、核对没有回答，立刻读，补救回来。
- **R3-04（中）一小时的用例看不出十分钟的分界。** 核实：第 13 秒以后直接拨到第 613 秒，把十分钟改成三十秒，读的次数一样。修改（`dd37b4e`，只改用例）：十分钟前五秒仍每三秒一次，过了十分钟每三十秒一次。验收写明（`bf293ed`）。

检查（`dd37b4e`，工作区干净）：
- 新用例在修改以前的代码上 3 个失败（`reports/runtime/t006-mutants/s7-r3-before-fix.out`，SHA-256 `e2c4a931956dfb26c96dabbf8381b55eec697e11b88a64026a4a2f8f7ab8233d`；R3-01 的那个是改正以前的写法，见上），修改以后 `receipts.test.tsx` 152 个通过（`s7-r3-after-fix.out`，`98ac2b04010d44f2633bfb31acafcc12ccc67a25828771fc0faf95ae690ff049`）。
- `npm test --workspace frontend/apps/web` 788 个通过（`s7-r3-web.out`，`20feba23fcf534dfd440e08af9af21a0d688c9e53b14b09bf0a718c08c47c6e9`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r3-e2e-dd37b4e0.out`，`5feb0cf386bd77a9619e514691178ffafae87ebac1d3b8c4a50f14ff36a1891d`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r3.py`（SHA-256 `725018d3237145cc3aae33687b5897a6dcfb9ce0ee267cd71667f5631d780322`），6 个变异体：读到以后照第 2 轮对所有回执算；读到以后谁也不走；迟到的 401、403 不读；401、403 不改期限；三十秒就改成每三十秒；二十分钟才改。在 `dd37b4e`、工作区干净时 6 个都被杀死（日志 `s7-r3-mutants-dd37b4e0.log`，SHA-256 `7bd92fb4433d6f035d7a42d2677263eb22c88bcc509b0ff807ed61bcae1c2547`）。

第 3 轮：高、中级 4 条，误报 0，4 条都是第 2 轮的修改带进来的或没修全的。各轮 4、5、4，第 3 轮比第 2 轮少，接着做第 4 轮。

## 第 4 轮

审核 `agent/T006-fetch-retry` 到 `ad9a12e`，重点是第 3 轮的修复 `8c824c6..ad9a12e`。`reports/runtime/codex-review-20261211T043218Z-r4.gq5NUI/review.json`（SHA-256 `4118916897fdd9b48c23eddbb2ebe82cae329f696a09584e87b18fe561e61f16`）：要修改，1 高 2 中 0 低，1 条跟进。3 条都核实成立。

- **R4-01（高）一张回执既有失败项又有受阻项，受阻项重试、原文放回命令栏以后，读到它自己时把它挤掉。** 核实：第 3 轮去掉 `!read.back` 时说“没有路径会读到十二张以外、原文已放回的回执”，不对：受阻项“重试”问着时回执留着（`refreshing` 非空），这时从失败项把原文放回命令栏（`back` 为真），回答以后读到存入，`refreshing` 清空，`unsettled()` 因 `back` 为假，十二张以外就被挤掉；离开首页时 `reopen()` 找不到它，原文不再提供。修改（`16e0704`）：读到以后原文在命令栏里的不走。ADR-053 第 5 条写明（`826e463`）。用例：这样一张回执排在第十三张，受阻项重试、等回答，放回原文，回答 202、读到存入，回执还在；离开首页再回来，它仍提供原文。
- **R4-02（中）令牌被拒（`csrf_failed`）的 403，第一次核对没有回答时又核对一次才读。** 核实：`useApi()` 对 `csrf_failed` 已经核对一次，这里又排一次；第一次 `/auth/me` 回 503 时会话没变，第二次照样发出，读存入要等它结束（挂着时补救多消失至多 20 秒）。修改（`16e0704`）：令牌被拒的 403 不再核对，排在 `useApi()` 那次核对之后的一轮（`turn`）结束就读；别的 403 照旧自己核对。ADR-053 第 2 条写明，并照跟进事项把与 `retryJob` 共用的会话核对和这一项自己的再读分开写（`826e463`）。用例：重试回 `csrf_failed`，页面那一次核对回 503：立刻读到存入，`/auth/me` 只问了一次（加上按下以前的确认共两次）。
- **R4-03（中）“只留链接”的用例只数 `/auth/me`。** 核实：误发一次 `POST /ingestions` 用例也通过。修改（`16e0704`，只改用例）：测试替身数页面起来以后的所有请求，按下“只留链接”以后一个也不多。验收写明（`826e463`）。

检查（`16e0704`，工作区干净）：
- 新用例在修改以前的代码上 2 个失败（R4-01、R4-02；R4-03 的用例在对的代码上本来就通过，由下面的变异体证明它现在看得出误发的请求）：`reports/runtime/t006-mutants/s7-r4-before-fix.out`（SHA-256 `baffbc0825b760958fd42379559446c9c29ce4be8e3ca72583b2c8274ec7d662`）。修改以后 `receipts.test.tsx` 154 个通过。
- `npm test --workspace frontend/apps/web` 790 个通过（`s7-r4-web.out`，`4b6cc32f46af82404a271c78021774de3337ee42196799ecf9c9922060269455`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r4-e2e-16e07040.out`，`e9944acc5a39a6892d8877a63c97cb2248ae64ce26355e71d73f7f402ea38ffa`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r4.py`（SHA-256 `1df47541cbaa07dabb47b118edd4cb513e93981757af4a7c7f05f92389f4e7f9`），4 个变异体：读到以后原文在命令栏里的也走；令牌被拒的 403 再核对一次；令牌被拒的 403 不读；“只留链接”发一次存入。在 `16e0704`、工作区干净时 4 个都被杀死（日志 `s7-r4-mutants-16e07040.log`，SHA-256 `7b6f2588823f1d225b19f33038aacb97c8104ae07ef64c61ec2a1900dd4aabbb`）。

第 4 轮：高、中级 3 条，误报 0。各轮 4、5、4、3，比第 3 轮少，接着做第 5 轮。

## 第 5 轮

审核 `agent/T006-fetch-retry` 到 `ecc2358`，重点是第 4 轮的修复 `ad9a12e..ecc2358`。`reports/runtime/codex-review-20261211T044640Z-r5.ImQ4D0/review.json`（SHA-256 `b51de37b79224f8259012c349572a8a37fcbb12500443f8718c39e73f12d4e5a`）：要修改，0 高 2 中 0 低，1 条跟进。2 条都核实成立。

- **R5-01（中）403 以后核对会话还没结束，回执的轮询就把补救还了回来。** 核实：同一张回执 A 受阻、B 还在处理，回执本来就在轮询；A 重试回 403，`unread()` 立刻把 `after` 记成当时的读取号，核对 `/auth/me` 挂着时下一次轮询就清掉 A 的等待，“重试”“只留链接”回来；读到 `partial` 以后同一使用者的新会话核对完成，`resume()` 把它当已结束，不再读。修改（`17fd9dc`）：403 的回答等核对结束才记下（照 401 的样子），在那以前这一项照样等着；核对没有回答、页面仍是这个会话的，这时就读。ADR-053 第 2 条与验收写明（`ffa6cd9`）。用例：A 受阻、B 处理中，A 重试回 403、核对挂着，轮询读了一次，A 仍没有补救；核对回 503，再读一次，补救回来。
- **R5-02（中）第十二张回执重试时核对会话没有回答、其间又存了一条，它留在第十三张不走。** 核实：核对放弃（`CHECK_AGAIN_MS`）只去掉等待的这一项，没有读取来触发挤掉，回执与完整的原文一直留在页面的内存里。修改（`17fd9dc`）：读到以后与“重试”没有发出去时用同一个判断（`letGo`）：在最近十二张以外、不再等着、原文不在命令栏的，这时就走。ADR-053 第 5 条与验收写明（`ffa6cd9`）。用例：第十二张回执重试、核对挂着时存一条新的，核对放弃：没有发 `refreshResource`，只剩十二张。

跟进（不在这一轮的修复里，照旧记下）：`retryJob` 的 403 `csrf_failed` 也会在 `useApi()` 核对以后再核对一次（ADR-040 的既有路径，R4-02 只改了 `refreshResource`），第一次核对没有回答时多问一次 `/auth/me`；不影响读存入（`retryJob` 的 403 不读存入），留给 ADR-040 的那一片。

检查（`17fd9dc`，工作区干净）：
- 新用例在修改以前的代码上 2 个失败（`reports/runtime/t006-mutants/s7-r5-before-fix.out`，SHA-256 `b5fbb8aff4b3b810361cf19621084e5d959edab7d9442ff486b0e0c43c0afc67`）；第一次写的用例在失败时没有放开挂着的核对，挡住了后面用例的会话（页面一直没有首页），改为测试结束时总放开（`t.after`）。修改以后 `receipts.test.tsx` 156 个通过。
- `npm test --workspace frontend/apps/web` 792 个通过（`s7-r5-web.out`，`34a19876b448c1e82a1c9c8d03a13bb231cb28df750e2d3801e0c73fbb5689a1`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r5-e2e-17fd9dc8.out`，`23c7be0d7706a32251ff28300f8364fbaceb06e0730da3c8212a2b9e85dee492`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r5.py`（SHA-256 `b7f7595443b8fde1cff7a9e82911ee5362e2987fe51b20fbe6b9188c33581f53`），4 个变异体：403 的回答在核对以前就记下；核对以后不记下；“重试”没发出去时谁也不走；走的判断不看原文是否在命令栏。在 `17fd9dc`、工作区干净时 4 个都被杀死（日志 `s7-r5-mutants-17fd9dc8.log`，SHA-256 `d9be6c60de32d80cdbd7f3874f9f9455f35d9d561c64d88fe7643b1a6d829d69`）。

第 5 轮：高、中级 2 条，误报 0。各轮 4、5、4、3、2，比第 4 轮少，接着做第 6 轮。

## 第 6 轮

审核 `agent/T006-fetch-retry` 到 `4986c1e`，重点是第 5 轮的修复 `ecc2358..4986c1e`。`reports/runtime/codex-review-20261211T045849Z-r6.o7dP8H/review.json`（SHA-256 `a28ffc64ba024a422ec816f29b65c65d49320c9454fe57fcf9940349f316396b`）：要修改，0 高 3 中 0 低，1 条跟进（与第 5 轮记下的 `retryJob` 那条相同）。3 条都核实成立。

- **R6-01（中）核对会话期间读到这一项已在抓取，核对以后仍发 `refreshResource`。** 核实：按下“重试”以后的核对只看等待的记号，不看这一项现在的样子；别处重试了、轮询先读到它 `processing`，核对以后照发，真实的服务器回 409（ADR-052：任务在跑），`answered(true)` 把它记作服务器拒绝，以后再受阻也没有“重试”。修改（`05e188e`）：核对以后先看这一项：不再是同一资源的受阻项的，不发请求，去掉等待的记号，存入照旧跟随。ADR-053 第 2 条与验收写明（`9e81b98`）。用例：A 受阻、B 处理中，A 重试、核对挂着时读到 A 在处理，核对以后没有发请求；再读到 A 又受阻，“重试”回来。
- **R6-02（中）任务读不到时一小时里一直每三秒问一次。** 核实：期限改为一小时以后，`readJob()` 失败的再问固定用 `POLL_LATER_MS`，`getJob` 一直 503 时一小时问约 1200 次（后五十分钟 1000 次）。修改（`05e188e`）：存入的读与任务的再问用同一个间隔（`pollWait`）：任务每三秒、过了十分钟每三十秒、过了一小时不再问。ADR-053 第 6 条与验收写明（`9e81b98`）。用例：失败的存入、任务一直 503：十分钟前五秒仍每三秒，过了十分钟每三十秒，过了一小时不再问。
- **R6-03（中）浏览器从往返缓存恢复首页时不接着跟随。** 核实：`resume()` 只在首页挂上时由 `show()` 调用；往返缓存恢复的页面组件没有重新挂，计时器在缓存里停着，恢复时期限已过就不再读。修改（`05e188e`）：`pageshow` 且 `persisted` 时照另一次来首页：核对会话（已在核对的不再问），再 `show()`、`resume()`（同 `Models.tsx` 的做法）。ADR-053 第 6 条与验收写明（`9e81b98`）。用例：存入处理中，页面停在缓存里过了一小时，恢复（`persisted` 为假的 `pageshow` 什么都不做）：核对一次会话，立刻读，之后每秒一次。

检查（`05e188e`，工作区干净）：
- 新用例在修改以前的代码上 3 个失败（`reports/runtime/t006-mutants/s7-r6-before-fix.out`，SHA-256 `9c013587586462b51c396dc94faa559aa0196ae2842196c90667052cee030476`；修改以前的 `ingest.ts` 取自 `4986c1e`，跑完放回修改以后的）。修改以后 `receipts.test.tsx` 159 个通过。
- `npm test --workspace frontend/apps/web` 795 个通过（`s7-r6-web.out`，`16edd01549434f2224b94300223d6dc0d1ee5dbb45a9083f2ad0292b03be4253`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r6-e2e-05e188ec.out`，`b6a1193cf57aafb7158e2b56a4d9688712aaa2a92fb08c7feaf47797b79fdd7b`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r6.py`（SHA-256 `e2cebebaf61184fb8021bdb0cb0912bcbbbc236243bc28ebffbd71b963f82fbf`），5 个变异体：读到不再受阻仍发请求；任务一小时里一直每三秒再问；恢复页面时什么都不做；不看 `persisted`；恢复时不核对会话就接着跟随。在 `05e188e`、工作区干净时 5 个都被杀死（日志 `s7-r6-mutants-05e188ec.log`，SHA-256 `fd4bc02b31499aea2c2e92226f6bec785b8f122dceed0314d9dd62195334395b`）。

第 6 轮：高、中级 3 条，误报 0。各轮 4、5、4、3、2、3：第 6 轮比第 5 轮多，第 5 轮比第 4 轮少，还没有连续两轮不降，接着做第 7 轮（上限 8 轮）。

## 第 7 轮

审核 `agent/T006-fetch-retry` 到 `5ed0c24`，重点是第 6 轮的修复 `4986c1e..5ed0c24`。`reports/runtime/codex-review-20261211T054830Z-r7.Rl0UaI/review.json`（SHA-256 `d2cf9e660efccb701a44c8fb701a3a584d7ef6927eefef11b60c02e37a626db8`）：要修改，1 高 1 中 0 低，1 条跟进（`retryJob` 的那条，同第 5 轮）。2 条都核实成立，都在第 6 轮的修改里。

- **R7-01（高）从往返缓存恢复时，核对会话以前仍显示原来的回执。** 核实：R6-03 只在恢复时核对；页面进缓存时回执照旧显示，`checked` 仍为真，缓存期间浏览器换了账号或工作区的，`/auth/me` 回答以前（核对一直没有回答时一直）当前使用者看得到前一个账号的标题、链接与标签，命令栏里放回的原文也在。修改（`59590ab`，用例 `ad9640e`）：`pagehide` 且留在缓存里时，回执先藏起来（`flushSync`，在页面留进缓存以前画好）、读取停下，命令栏照离开首页那样清空（放回的原文由它的回执再提供）；恢复以后核对会话，同一个会话才再显示、接着跟随，是别的工作区的照第 2 条丢掉；藏着的时候草稿也不放进命令栏。ADR-053 第 6 条与验收写明（`0da4809`）。用例：进缓存，回执与命令栏马上不见；回来时 `/auth/me` 挂着、回答是别的工作区：等着的时候与回答以后都什么不显示、不读；同一个会话的：核对以后回执显示，放回过的原文由回执再提供；缓存期间回答的存入（422），核对以后才放回命令栏。
- **R7-02（中）核对会话期间这一项先在抓取、又受阻，原来那次按下仍发请求。** 核实：R6-01 只在核对结束时看这一项最后的样子；两次读取先读到 `processing`、再读到受阻，旧的按下照发 `refreshResource`，可能多用一次有上限的抓取。修改（`59590ab`，用例 `ad9640e`）：每次按下有自己的号（`asking`），核对期间读到这一项不再受阻就作废，核对以后只认自己的号；作废以后又受阻的，“重试”回来，由使用者再按。ADR-053 第 2 条与验收写明（`0da4809`）。用例：核对挂着时读到 A 在处理、又读到 A 受阻，“重试”回来；再按一次（它的核对排在前一次之后），放开以后只发一次请求。

检查（`ad9640e`，工作区干净）：
- 新用例在修改以前的代码上 3 个失败（`reports/runtime/t006-mutants/s7-r7-before-fix.out`，SHA-256 `cee5abcd20f324818fddbd67191066070fcde0b390104700db683a895828cad0`）。修改以后 `receipts.test.tsx` 163 个通过。
- `npm test --workspace frontend/apps/web` 799 个通过（`s7-r7-web.out`，`84b6a4e65e0d1d3c36acac47dd343817d836f5ced107bdf72105b301628673e4`）；lint、prettier、typecheck 通过（`59590ab` 上 prettier 有一处用例的换行，`f19e6ca` 改好）。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r7-e2e-ad9640e3.out`，`9aac4dccf2e333894e40c8fb3804452a0467e72026bbddd45b56662cdc534e25`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r7.py`（SHA-256 `689be6a600e22efbf6403a10ab1e346bf8f175004e51f502ddd1b73b62911c68`），7 个变异体：读取不让等着的按下作废；按下不认自己的号；进缓存时回执不藏；命令栏不清；核对以后回执不再显示；进缓存时读取不停；藏着时草稿照放回。第一次在 `f19e6ca` 上有 2 个存活（不认号、藏着时放回：`s7-r7-mutants-f19e6caf-first.log`，SHA-256 `275e906a26f2f62d5fc5a2ee8f598701a575c2275396f3ffaeb516b0cacf58f6`），补了上面最后两个用例的写法（`ad9640e`），在 `ad9640e`、工作区干净时 7 个都被杀死（`s7-r7-mutants-ad9640e3.log`，SHA-256 `97581edda15223d6d73ae360b57237b71dc8aa0890800828e7e0b70257bd23a1`）。

第 7 轮：高、中级 2 条，误报 0。各轮 4、5、4、3、2、3、2：第 7 轮比第 6 轮少，接着做第 8 轮（上限），之后收口复核。

## 第 8 轮

审核 `agent/T006-fetch-retry` 到 `f7dec2a`，重点是第 7 轮的修复 `5ed0c24..f7dec2a`。`reports/runtime/codex-review-20261211T060234Z-r8.a6ufOK/review.json`（SHA-256 `c382550fc5c5f48a64e51bca0a1bf33344ec4bde30c9e47e8e6b4ae0a7632a84`）：要修改，1 高 2 中 0 低，1 条跟进（`retryJob` 的那条，同第 5 轮）。3 条都核实成立，都在第 7 轮加的往返缓存的处理里。

- **R8-01（高）进缓存以前发出的会话核对，回来以后仍能让原来的回执显示。** 核实：`pagehide` 停了回执的读取，没有作废还在路上的 `/auth/me`；第一次恢复的核对在第二次进缓存以后才回答，照旧调用 `show()`，回执与放回的原文在第二次恢复的核对回答以前就显示了，缓存期间换了工作区的，看得到前一个工作区的内容。另外 `restored()` 见到有核对在路上就不再问，旧的核对占着会话的轮次（`turn`），新的问不出去。修改（`fc99c94`，用例同一个提交）：`pagehide` 时放弃还在路上的核对与它的重试定时器（`asking.abort()`、`clearTimeout(again)`），核对按进缓存的次数计轮次，被放弃的不再重问；每次恢复都重新核对，只有它回答以后才显示。ADR-053 第 6 条与验收写明（`823628a`）。用例：两次进缓存，第一次恢复的核对一直挂着：第二次进缓存以后缓存里不再问；第二次恢复马上问（旧的核对不挡着）；第一次的核对这时才放开，回执与原文都不显示；第二次的核对回答以后才显示。
- **R8-02（中）恢复期间才到的回答，在核对以前就开始读。** 核实：`pagehide` 只停当时已有的读取；以前发出的 `refreshResource` 在恢复以后、核对回答以前回 202，`answered()` 只比较页面的会话编号（跨缓存不变），随即 `follow()`，用还没核对过的会话读存入；`retryJob` 的 409 走 `readJob()`，同样。修改：`store.held` 从进缓存到核对回答为真，`follow()` 与 `readJob()` 这时什么都不读，回答只记下，核对以后 `resume()` 接着跟随。用例：“重试”的 202 在恢复以后、核对以前才到：核对以前不读存入，核对以后立刻读；`retryJob` 的 409 同样：核对以前不读任务，核对以后读。
- **R8-03（中）没有回执时从缓存恢复不核对会话。** 核实：`restored()` 在没有回执时直接 `show()`，`/auth/me` 一次都不问，与 ADR-053 第 6 条“恢复首页时同样算回到首页：先核对会话”不符；别处换了账号的，下一次存入带着旧的令牌被拒。修改：每次恢复都核对，没有回执时也一样；核对回答以前按的回车等着（App 等偏好时那样：命令栏的文字照旧，核对以后文字没改的照常存入或搜索；是别的账号的，换到那个账号的首页，什么都不发）；核对以前离开首页、再回来的，首页同样先核对（新的首页从藏着开始）。用例：清空回执以后进缓存、别处换了账号再回来：问一次谁在登录，回车不发请求、文字留着，回答以后是那个账号的首页、什么都没发；没有回执、同一个会话：回车等核对，回答以后存入；核对挂着时去设置再回首页：再问一次，回车同样等着。

检查（`fc99c94`，工作区干净）：
- 新用例在修改以前的代码上 6 个都失败（`reports/runtime/t006-mutants/s7-r8-before-fix.out`，SHA-256 `63a6e93d4229fd884410554467f22c6d4347688992c98bca5dbc510bffb83b93`）。修改以后 `receipts.test.tsx` 169 个通过。
- `npm test --workspace frontend/apps/web` 805 个通过（`s7-r8-web.out`，`373a82cf9d22ba0ea458dc1ee083e09ac4757e318b065faecb3ec9c7219fe6be`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-r8-e2e-fc99c948.out`，`5c6b27996e8a7c0bca672e75bdb8ddac9a6961e6849b4da1b83f2df95fe0dcce`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-r8.py`（SHA-256 `343c1b2a05bcd112f02bff822c44e04df59516af3c333733e776389f3fa320bb`），12 个变异体：进缓存时不放弃在路上的核对；被放弃的核对在缓存里马上重问；进缓存时不计轮次；藏着时照旧跟随存入；藏着时照旧读任务；进缓存时不藏；核对以后仍藏着；没有回执时恢复不核对；核对以前离开首页、再回来时没有回执就不核对；新的首页不从藏着开始；回车不等核对；等着的回车在核对以前就做了。在 `fc99c94`、工作区干净时 12 个都被杀死（`s7-r8-mutants-fc99c948.log`，SHA-256 `4a03bb37ab03555030f74cb650ce31b543941819d8c3fa5fdb9d52d687cb122c`）。写修改时去掉了一处多余的保护：核对回答时再比一次轮次。被放弃的核对的请求已经中止，回答不会再来，这样的变异体与原来的代码等价，所以只在没有回答（重问）的那条路上比轮次。

第 8 轮：高、中级 3 条，误报 0。各轮 4、5、4、3、2、3、2、3：到 8 轮上限，接着做收口复核（只看第 8 轮的修复）。

## 收口复核

只审第 8 轮的修复 `f7dec2a..4b23c90`（`823628a` ADR-053、`fc99c94` 界面与用例、第 8 轮的记录）。`reports/runtime/codex-review-20261211T065720Z-rclosing.96M3lR/review.json`（SHA-256 `4bacf8560124520460250ebb05bfeaad9c3936369ed352914958a5c613823400`）：要修改，1 高 3 中 0 低，1 条跟进（`retryJob` 的那条，同第 5 轮）。审核认为 R8-02 已拦住核对以前的存入与任务读取；4 条都核实成立，都在 R8-01、R8-03 的修改旁边。

- **C-01（高）核对会话期间，实时搜索仍发出命令栏的文字。** 核实：`held` 只挡住回车（`submit`），实时搜索的 effect 不看它，恢复以后输入的短文字 250 毫秒后照发 `POST /search`；浏览器已换了账号的，查询带着新账号的 Cookie 发出，违反第 6 条“核对以前什么都不读”。第 8 轮的跨账号用例只数存入、没有推进防抖的时钟，所以没有发现。修改（`87caa4b`）：`held` 时实时搜索也不发，等着的取消；核对以后照常搜（等着的回车与实时搜索只搜一次）。用例：跨账号的用例推进一秒、数搜索，核对以前与以后都没有搜索；同一个会话：核对以前不搜，按回车也等着，核对以后只搜一次。
- **C-02（中）放弃的核对已经收到 401 的响应头时，仍能把恢复的页面送回登录页。** 核实：`api()` 读正文被中止时 `.catch(() => null)`，照样抛出 401；核对的 `/auth/me` 没有传 `stale`，`useApi` 先 `ended(from)`，之后才轮到比较轮次。修改：核对传 `stale: () => !live || mine !== round`（`useApi` 本来为这种情况留的选项）。用例：`/auth/me` 立刻回 401 的响应头、正文等到请求放弃才中止；第二次进缓存放弃它，不回登录页，再恢复时照常核对、显示。
- **C-03（中）换账号以后再问谁在登录没有回答，回车一直等着。** 核实：核对发现换了账号、工作区或会话时 `recheck(from)` 再问一次 `/auth/me`，那次超时或 503 时 session.tsx 直接返回，不换会话也不通知；`store.held` 一直为真，回车一直等。修改：`recheck` 以后页面的会话没有换过去（仍是 `from`）、轮次没变的，隔 `CHECK_AGAIN_MS` 再核对，直到换过去。用例（别的账号、同一个用户的另一个会话各一个）：恢复以后第二次问没有回答，回车等着；隔一会儿再核对、换到那个会话的首页，什么都没发。
- **C-04（中）再进缓存以后，上一次等着的回车仍可能存入。** 核实：`held` 时按的回车记在 `waiting`；核对回答以前再进缓存，命令栏清空、`waiting` 留着，回来以后输入同样的文字，核对以后照存。修改：进缓存清空命令栏时一起清掉 `waiting`。用例：恢复以后按回车、再进缓存、回来输入同样的文字不按回车，核对以后什么都不发。

ADR-053 第 6 条与验收写明（`51d4b28`），并补了一句：核对以前按的回车，遇上同一个用户的另一个会话，同样换到新会话的首页、什么都不发。

检查（`87caa4b`，工作区干净）：
- 新改的与新加的用例在修改以前的代码上 6 个失败（`reports/runtime/t006-mutants/s7-closing-before-fix.out`，SHA-256 `dedc875ed4e357e4f844959d526407b2cfa16c99f406766436654da2af198b1b`）。修改以后 `receipts.test.tsx` 174 个通过。
- `npm test --workspace frontend/apps/web` 810 个通过（`s7-closing-web.out`，`f917c979619fd19a13d3894404ee4fa6318e0721314ab729e3758d7e628ad41f`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-closing-e2e-87caa4b2.out`，`e1d23d9e68b3eff5a1017f537a2ee422667b801e0935f19b3107f112e74898d2`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-closing.py`（SHA-256 `80e1ffc61f8a416154fd5c00fa69bf131b3cda934af50337676301e210d9338c`），5 个变异体：实时搜索不看 `held`；核对不传 `stale`；别的账号、同一个用户的另一个会话两条路上 `recheck` 以后不再核对；进缓存时不清 `waiting`。在 `87caa4b` 上 5 个都被杀死（`s7-closing-mutants-87caa4b2.log`，SHA-256 `a0d1731f30f58dbc5cefb350eaf3c605cea48f61613daa116524bcfadf05fb8b`）；第 8 轮的 12 个在 `87caa4b` 上也都被杀死（`s7-r8-mutants-87caa4b2.log`，`46e729558f81d278714ea35dc198fe6e61e001a6501165a937e5949c373af59e`）。另有一个没放进脚本：再核对时不看会话是否已经换过去。会话换过去时首页按会话重新挂载，卸下时清掉那个定时器，所以它与原来的代码等价；单独跑它，174 个照样通过（`equivalent-s7-closing.py` `d8159e9087502b7bea6732b084a3f5d4b165404c2dd29c432f4e8be1e1da8db5`，`s7-closing-equivalent-87caa4b2.log` `8dc88c67ce86c439983c997c659245a3986cc1c953e6437c69e6a29aa94ee186`）。

收口复核：高、中级 4 条，误报 0，没有通过。照规则修好以后，对这些修复做收口再复核（只看修复差异，最多 5 次）。

## 收口再复核第 1 次

只审收口复核的修复 `4b23c90..1e40864`（`51d4b28` ADR-053、`87caa4b` 界面与用例、收口复核的记录）。`reports/runtime/codex-review-20261211T074143Z-rclosing.TPdKBI/review.json`（SHA-256 `8c0901e1cab1e5ed9e4eb3c297cbd996474bc6524250ae2ddcc115a2615328ca`）：要修改，0 高 3 中 0 低，2 条跟进。审核认为 C-01 已挡住核对以前的实时搜索、C-04 已清掉等着的回车。3 条都核实成立：

- **RC1-01（中）再进缓存时，换会话以后的第二次核对仍能把页面送回登录页。** 核实：核对发现换了账号、工作区或会话以后，两条路都 `recheck(from)`，没有传这次核对的取消信号；第二次 `/auth/me` 已收到 401 的响应头、正文还在路上时进缓存，`asking.abort()` 取消不了它，`session.tsx` 照 401 结束会话，轮次的比较在那以后才轮到。修改（`1ce63cb`）：两条路都 `recheck(from, given.signal)`。用例（别的账号、同一个用户的另一个会话各一个）：第二次 `/auth/me` 立刻回 401 的响应头、正文等到请求放弃才中止；那时再进缓存、过了核对的时限，命令栏仍在（没有回登录页）；再恢复时由新的核对换到那个会话的首页，命令栏是空的，接着的存入带那个会话的令牌。两个用例在修改以前的代码上都失败，失败在“没有回登录页”那一句（`reports/runtime/t006-mutants/s7-recheck1-before-fix.out`，SHA-256 `03c09b6a36219d2eb49715277b9907df4b424e6e149ffb72575ec7fe0a9a46b5`；177 个里 2 个失败，就是这两个）。
- **RC1-02（中）C-01 的用例验不出“不按回车时实时搜索照常恢复”。** 核实：用例在放行核对以前按了回车，漏掉 `held` 这个依赖时，等着的回车照样搜一次，断言照样成立。修改：加一个只输入、不按回车的用例：核对以前没有请求，放行核对、推进防抖的时钟以后恰好一次 `/search`，带着原来的查询。只改用例。
- **RC1-03（中）C-03 的用例会把回登录页当成换到那个会话。** 核实：“旧命令栏已卸下”在回登录页时也成立。修改：断言再问过谁在登录（`asked` 至少 4 次）、新首页的命令栏在且是空的（不是“没有命令栏”）、旧的回车什么都没发，接着在新首页存一次，请求带那个会话的 CSRF 令牌。只改用例。

ADR-053 第 6 条与验收写明（`dfaa0e0`）：换会话以后再问的谁在登录，与核对一起放弃；验收补上这种情况，以及“换到那个会话的首页（命令栏在、是空的），以后的存入带那个会话的令牌”“核对以前只输入、不按回车的文字，核对以后实时搜索一次”。

检查（`1ce63cb`，工作区干净）：
- `receipts.test.tsx` 177 个通过；`npm test --workspace frontend/apps/web` 813 个通过（`s7-recheck1-web.out`，`61e1dbe66409c521c00c7dc11018723ba142dec1a7a5c9efd75bc327f0682928`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-recheck1-e2e-1ce63cb5.out`，`bc04839b3ce547803ab3290eb14e63faafb79f95169b726bde942c1ec5536fb4`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-recheck1.py`（SHA-256 `4610e52ea64706fa7367006bc24938806435fd243f50ef3f30f00f69b52e942f`），8 个变异体：实时搜索不看 `held`；`held` 不是实时搜索的依赖（核对以后不再搜）；核对不传 `stale`；别的账号、同一个用户的另一个会话两条路上 `recheck` 以后不再核对；两条路上第二次核对不随这次核对放弃（RC1-01，各一个）；进缓存时不清 `waiting`。在 `1ce63cb` 上 8 个都被杀死（`s7-recheck1-mutants-1ce63cb5.log`，SHA-256 `cd0d306abe64b84a40afdf29d06991e285e0aad03a996644eb824c52c7fd2bf4`）。

跟进（审核的 follow_ups，不在本片）：`search.ts` 的搜索丢弃过期的结果，但发出的搜索没有给 `useApi` 传 `stale`，进缓存以前发出、迟到的 401 仍可能结束会话；`retryJob` 的那条同第 5 轮。两条照旧记在这里，留给做会话与搜索的那一片（`retryJob` 的归 ADR-040 的那一片）。

收口再复核第 1 次：高、中级 3 条（收口复核 4 条），在减少。照规则修好以后做第 2 次（只看这次的修复差异）。

## 收口再复核第 2 次

只审第 1 次的修复 `1e40864..679c7b3`（`dfaa0e0` ADR-053、`1ce63cb` 界面与用例、第 1 次的记录）。`reports/runtime/codex-review-20261211T082808Z-rclosing.tJwNX2/review.json`（SHA-256 `d361a3b8fc7e1b49db17ad4ba1e0c2bdbb76654c15417ee75927c27c1071be40`）：要修改，0 高 1 中 0 低，2 条跟进（同第 1 次）。审核认为 RC1-02、RC1-03 的断言已补足，RC1-01 修好了再进缓存的情况；1 条核实成立：

- **RC2-01（中）进入设置页会取消已经发现的会话切换，设置页仍是旧账号。** 核实：恢复以后的核对发现浏览器已换成别的账号（或同一个用户的另一个会话），第二次 `/auth/me` 还没有回答时点“设置”，首页卸载时 `asking.abort()`，传给 `recheck` 的 `given.signal` 跟着取消；`caughtUp` 因为首页已卸下不再核对。设置页从会话读用户名，仍是旧账号的，它的写请求带旧的 CSRF 令牌。修改（`903e49f`）：页面追上会话的那一问用自己的取消器 `catching`，只在进缓存（`pagehide`）时放弃，首页卸下时不放弃：会话是整个应用的。用例（别的账号、同一个用户的另一个会话各一个）：核对发现换了会话，第二次 `/auth/me` 挂着时进入设置页，放行以后设置页显示那个会话的用户名，在设置页切换语言，`PUT /settings/preferences` 带那个会话的令牌；回到首页存一次，也带它的令牌。测试工具记下偏好写请求带的令牌。两个用例在修改以前的代码上都失败：别的账号的失败在用户名，同一个用户的另一个会话失败在设置页写请求的令牌（`reports/runtime/t006-mutants/s7-recheck2-before-fix.out`，SHA-256 `be1954c699b3f7faf985618faebe23ea87017361e2840f53b870d7888423e04a`）。

ADR-053 第 6 条与验收写明（`0e02606`）：那一问只在进缓存时放弃，离开首页、到应用的别的页面时不放弃；验收补上进入设置页的情况。

检查（`903e49f`，工作区干净）：
- `receipts.test.tsx` 179 个通过；`npm test --workspace frontend/apps/web` 815 个通过（`s7-recheck2-web.out`，`d7504be5bacceae987b8f55c91566035cc3255d9aece5a9c58e5a15a1fa2405f`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-recheck2-e2e-903e49f4.out`，`76640405f8df5e2606b328bde9a28b9e2cd85b4c020eb6a9c90558566bc70263`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-recheck2.py`（SHA-256 `424d6bdb24d2dd5f1ee12479118fe10ddae83bc696855de3d86a4257273d857b`），12 个变异体：第 1 次的 8 个（RC1-01 的两个改成去掉 `caught`），加上 RC2-01 的三个（首页卸下时也放弃那一问；两条路上那一问仍随核对的 `given.signal` 放弃）和 RC1-01 的一个（进缓存时不放弃那一问）。在 `903e49f` 上 12 个都被杀死（`s7-recheck2-mutants-903e49f4.log`，SHA-256 `e6712cba282f1b71ee88325c3eee5d0a66b42fe1445caae849a66fa6cbefc5a7`）。

收口再复核第 2 次：高、中级 1 条（第 1 次 3 条），在减少。照规则修好以后做第 3 次（只看这次的修复差异）。

## 收口再复核第 3 次

只审第 2 次的修复 `679c7b3..0ef501b`（`0e02606` ADR-053、`903e49f` 界面与用例、第 2 次的记录）。`reports/runtime/codex-review-20261211T084002Z-rclosing.lbK5jL/review.json`（SHA-256 `dc175af53f9ec82228a48f113b938357d98d5a38de0170ecc239af8c5b4238b3`）：要修改，0 高 1 中 0 低，1 条跟进（`search.ts` 与 `retryJob` 的两条，同前）。审核认为进入设置页以后第二次 `/auth/me` 能更新用户名与写请求的令牌；1 条核实成立：

- **RC3-01（中）首页卸下以后，设置页进缓存时取消不了还在路上的那一问。** 核实：第 2 次的修改让那一问用自己的取消器，但取消它的仍只有首页的 `pagehide` 监听器；进入设置页时首页卸下、监听器摘掉。那一问已收到 401 的响应头、正文还在路上时设置页进缓存，它不会被放弃，读完或到了时限以后 `recheck` 照这个 401 结束会话。修改（`da4a57b`）：那一问自己挂 `pagehide` 监听器（`intoCache`，`persisted` 时取消），跨应用的页面保留，问完时（`caughtUp`）摘掉；首页的 `pagehide` 不再管它。用例（别的账号、同一个用户的另一个会话各一个）：第二次 `/auth/me` 回 401 的响应头、正文未到时进入设置页，设置页接着进缓存、过了核对的时限，仍是设置页（没有回登录页）；再恢复、回到首页，由新的核对换到那个会话的首页，命令栏是空的，存入带那个会话的令牌。两个用例在修改以前的代码上都失败，失败在“没有回登录页”那一句（`reports/runtime/t006-mutants/s7-recheck3-before-fix.out`，SHA-256 `8c384e89217533ef1ebdea5ba3f994960edf73a16820a10890ad51930136e8bd`）。

ADR-053 第 6 条与验收写明（`1f117cb`）：那一问在文档进缓存时放弃，不论那时显示的是应用的哪一页；验收补上设置页进缓存的情况。

检查（`da4a57b`，工作区干净）：
- `receipts.test.tsx` 181 个通过；`npm test --workspace frontend/apps/web` 817 个通过（`s7-recheck3-web.out`，`c4b103d9a8680927a44a9aad6136dfa865abbe97d0cac8e7650a19c3c47a346c`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-recheck3-e2e-da4a57b0.out`，`b2e56d47acb4b441b717f2ec346652a7e9bb3152a6ea0cc209a57525a0ea1080`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-recheck3.py`（SHA-256 `597382f36284840f7cb2fdf5a553bc7e1905fe47cf7c02444b7214f75593c051`），14 个变异体：第 2 次的 12 个照新的写法改过（首页卸下时也放弃那一问，改成那一问的信号同时跟着核对的 `given.signal`；进缓存时不放弃，改成监听器什么都不做），加上 RC3-01 的两个：那一问不挂自己的监听器；监听器只在首页还在时放弃（`&& live`）。在 `da4a57b` 上 14 个都被杀死（`s7-recheck3-mutants-da4a57b0.log`，SHA-256 `94f131ccf75eb07ec26e7ca58e98de1eaca640ad1f541ec724bb6700dabd7848`）。

收口再复核第 3 次：高、中级 1 条（第 2 次也是 1 条），第一次没有减少。照规则修好以后做第 4 次；第 4 次若仍不少于 1 条，就是连续两次没有减少，把争议写进 ADR-053 的已知边界，再对它复核。

## 收口再复核第 4 次

只审第 3 次的修复 `0ef501b..220e464`（`1f117cb` ADR-053、`da4a57b` 界面与用例、第 3 次的记录）。`reports/runtime/codex-review-20261211T085519Z-rclosing.3puDvu/review.json`（SHA-256 `3ab8b3756668f9c96e002a40b4e44bff33891b280150e34de2487e0a042b0881`）：要修改，0 高 1 中 0 低，1 条跟进（`search.ts` 与 `retryJob` 的两条，同前）。审核认为 RC3-01 的误登出已经修好；1 条核实成立：

- **RC4-01（中）同一个会话的核对每次留下一个 `pagehide` 监听器。** 核实：`check` 在比较账号、工作区与令牌以前就给 `window` 加上 `intoCache`；三样都相同时直接 `show()`，跳过了唯一摘掉它的 `caughtUp`。带着回执每从缓存或别的页面回到首页一次，就多留一个监听器与它的取消器，首页卸下也不摘。换了会话的那条路，追上会话以后再核对一次（同一个会话），同样留下一个。修改（`0ee1eef`）：先比较，同一个会话的立刻 `show()` 并返回；只有真要再问一次时才建取消器、挂监听器，问完（`caughtUp`）摘掉。用例（同一个会话、同一个用户的另一个会话各一个）：带着回执三次从缓存回来、一次从设置页回来，每次都核对了，核对以后 `window` 上的 `pagehide` 监听器与开始时一样多。两个用例在修改以前的代码上都失败（第一次从缓存回来以后多一个，4 对 3：`reports/runtime/t006-mutants/s7-recheck4-before-fix.out`，SHA-256 `6eb11a0413bb58faf6f858e04bca415a6bf10b120ff1028946f8e660b8cdbed0`）。

照规则（第 3 次与第 4 次都是 1 条，连续两次没有减少），把争议写进 ADR-053（`5a435b3`）：第 6 条写明那一问的监听只在真的再问时加上、问完就去掉，核对是同一个会话的不加；验收补上多次回到首页不留下监听；“代价”里写明已知边界：随进缓存放弃的只有首页自己的核对与它发现换了会话以后的再问，命令栏的实时搜索（`search.ts`）进缓存以前发出、以后才回来的 401 仍照 401 处理（归做搜索的 T012），`retryJob` 收到 `csrf_failed` 的 403、页面那一次核对没有回答时多问一次 `/auth/me`（多一个请求，结果不变，归 ADR-040 的那一片）。这两条就是第 5 轮起每次审核的跟进，不在本片的修复差异里。

检查（`0ee1eef`，工作区干净）：
- `receipts.test.tsx` 183 个通过（变异日志里未变异的那一次）；`npm test --workspace frontend/apps/web` 819 个通过（`s7-recheck4-web.out`，`34387a5809eaa1e851785c2ff8fa371a9cb9d133d75181c5062e56b02676d91b`）；lint、prettier、typecheck 通过。
- 端到端 `tests/e2e/blocked.spec.ts` 与 `tests/e2e/ingest.spec.ts` 在三个浏览器里 36 个通过（`s7-recheck4-e2e-0ee1eefb.out`，`57163a3c0513a1b4520862fc993cb6d234b1b5b83d3a2aa6c05c6c7dc14eccdf`）。
- `verify.py --write-manifest`，`gen_docs.py --check`，docs、reference、design、manifest PASS。

变异测试：脚本 `reports/runtime/t006-mutants/mutants-s7-recheck4.py`（SHA-256 `cee3a67e9aaf3c3a2e7fa2d4d28ba385a8d0c903d1bee93857be83e2c9451ed4`），16 个变异体：第 3 次的 14 个照新的写法改过（两条路共用一行 `recheck`，按 `someoneElse` 只改其中一条；C-03 的两个改成 `caughtUp` 在那一条路上不再核对，监听照样摘掉），加上 RC4-01 的两个：把第 3 次的写法整段换回来（先挂监听、同一个会话直接 `show()`）；`caughtUp` 不摘监听。在 `0ee1eef` 上 16 个都被杀死（`s7-recheck4-mutants-0ee1eefb.log`，SHA-256 `e53f56e1a59330aa602dac3c3dc9e26453062ab42b4f086a747011d5960f67d6`）。

收口再复核第 4 次：高、中级 1 条（第 3 次也是 1 条），连续两次没有减少；争议已写进 ADR-053 的已知边界。对它做第 5 次（最后一次）再复核，只看这次的修复差异。

## 收口再复核第 5 次：通过

只审第 4 次的修复 `220e464..16698a0`（`5a435b3` ADR-053、`0ee1eef` 界面与用例、第 4 次的记录）。`reports/runtime/codex-review-20261211T090802Z-rclosing.VL8LL3/review.json`（SHA-256 `2a5c3cdea15b303b6c6a8bde6e9a518696a0e0261ba38f94f62c3431c9668799`）：通过，0 高 0 中 0 低，2 条跟进。审核认为 RC4-01 已修好：三样都相同时直接显示，只有要再问时才挂监听、问完摘掉，没有引入新的高、中级问题。

跟进（不在本片）：两条都是 ADR-053“代价”里写明的已知边界，与第 5 轮起每次的跟进相同：命令栏的实时搜索进缓存以前发出、以后才回来的 401（归 T012）；`retryJob` 收到 `csrf_failed` 的 403、页面那一次核对没有回答时多问一次 `/auth/me`（归 ADR-040 的那一片）。

收口再复核通过，受审的提交是 `16698a0`。最终验证就是第 4 次记下的检查（代码在 `0ee1eef` 以后没有再改，之后只有审核记录）：`npm test --workspace frontend/apps/web` 819 个通过（`reports/runtime/t006-mutants/s7-recheck4-web.out`，SHA-256 `34387a5809eaa1e851785c2ff8fa371a9cb9d133d75181c5062e56b02676d91b`）；端到端 36 个通过（`reports/runtime/t006-mutants/s7-recheck4-e2e-0ee1eefb.out`，SHA-256 `57163a3c0513a1b4520862fc993cb6d234b1b5b83d3a2aa6c05c6c7dc14eccdf`）；变异 16 个都被杀死（`reports/runtime/t006-mutants/s7-recheck4-mutants-0ee1eefb.log`，SHA-256 `e53f56e1a59330aa602dac3c3dc9e26453062ab42b4f086a747011d5960f67d6`）。

本片收口复核与再复核的高、中级条数：4、3、1、1、1、0。第 3、4 次连续两次没有减少，照规则把争议写进 ADR-053 的已知边界（`5a435b3`）以后，第 5 次通过。合并等 M1 批准以后照 `merge-pr` 按叠放的顺序进行。
