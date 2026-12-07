# T037 跟进：边输入边搜索的端到端用例改用页面时钟（审核记录）

审核者 Codex（GPT-6.2-Astra，只读），effort high：只改端到端测试。规则见 `.claude/skills/codex-review/SKILL.md`。分支 `agent/t037-search-clock`，基点 `cb4847e`（main）。审核合同在 `reports/runtime/search-clock/contract.txt`，原始结果复制在 `reports/runtime/search-clock/raw/`。

起因：`tests/e2e/search.spec.ts` 的“search as you type”在 CI 的 Firefox 里偶发失败。用例按真实时间逐字输入，再断言防抖（250 ms）期间一个请求都不发；机器忙时两个按键之间就超过了防抖，页面提前发了请求（实测间隔 223 ms 到 250 ms 以上不等）。

改动（只有 `tests/e2e/search.spec.ts`）：页面的计时器装在 Playwright 的时钟上（`page.clock.install()`，登录之前），输入期间停钟，每个字之后让页面时间走防抖减 1 ms，所以按键到达得多慢都不影响结果；最后一个字之后再走 1 ms，等到唯一一次搜索的应答，再恢复时钟。产品代码没改。

## 审核之前的变异

`reports/runtime/search-clock-mutants/run.log`（`4ba1703`，SHA-256 `a22e215e122e4e4460ca26e4ed8dba404b3bbf97ff4d18e930cee655a21bcf84`），只跑 Chromium 的这个用例：M1（节流代替防抖：只在第一个字后定时）、M2（防抖短 1 ms）、M3（不等就发）全部被抓到。

## 第 1 轮

审核到 `4ba1703`。结果 `raw/codex-review-20261207T210840Z-r1.E1cVYQ.json`（SHA-256 `dbe0d9d8dc534f1614eb7c0e584b26cb6c3674b459f879756b5a79fac329146f`）：1 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`3133b44`） |
|---|---|---|---|---|
| R1-01 | 中 | 读取页面时间与停钟是两次调用，停钟点只领先 1 秒，中间调度慢了就落在过去 | 成立 | 停钟点领先整个用例的超时（`test.info().timeout + 1`），来得多晚都还在前面 |

## 第 2 轮

审核 `cb4847e..3133b44`。结果 `raw/codex-review-20261207T211413Z-r2.L1Im89.json`（SHA-256 `e04fca31182d79934e1d8d2208537775b898ca3150f1ec5768c016667cf992fa`）：1 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`cbecb0d`） |
|---|---|---|---|---|
| R2-01 | 中 | 用 `--timeout=0` 调试时超时为 0，停钟点又只领先 1 ms | 成立 | 没有超时的用例按一天算（`UNTIMED_MS`）；`--timeout=0` 复跑这个用例通过（`reports/runtime/search-clock-3.log`，SHA-256 `4c709b917f62e5303453d18d72fa1a30a7a6f93aa909bca71f0a23e22f05647c`，同一日志里整个 spec 三种浏览器 21 个通过） |

## 第 3 轮

审核 `cb4847e..cbecb0d`。结果 `raw/codex-review-20261207T211732Z-r3.nbQo8q.json`（SHA-256 `d0326ed7bcf1c69618b7debe12b76c7fb78b39e32e562c4f55cd56b5c299e606`）：1 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`6c66405`） |
|---|---|---|---|---|
| R3-01 | 中 | 防抖比 250 ms 长时，停着的时钟让应答永远不来；没有超时时用例一直等 | 成立 | 等应答有自己的上限（`ANSWER_MS`，10 秒）；变异 M4（防抖 251 ms）配 `--timeout=0`，17 秒后在这次等待上明确失败（`reports/runtime/search-clock-mutants/run-r3.log`，SHA-256 `1355096f4c67137e9ccca6c00d156e7cdabb1738c1b169c36ad57e4e764822a3`）；整个 spec 三种浏览器 21 个通过（`reports/runtime/search-clock-4.log`，SHA-256 `857b432c8a06c388e0b1b338a8ff6bd39f8ea3da406a9b6fb8cd44d57d360b72`） |

## 停审与收口复核

三轮的高、中级问题数都是 1，没有减少，按规则停审，对第 3 轮之后的修复（`cbecb0d..6c66405`）做收口复核：结果 `raw/codex-review-20261207T212525Z-rclosing.rvW6FC.json`（SHA-256 `f3610fd871248440da168f1f549a29bb21c6c2cda05aa9902837d50a1f828a82`），通过，没有问题。

另外，`3133b44` 的内容（提交之前跑的）上，整个 spec 每种浏览器各跑两遍（`--repeat-each 2`），42 个通过（`reports/runtime/search-clock-2.log`，SHA-256 `5c8b2dfd83f4a32fae3a50e5a5733c5174b059fef53740aa224c2dc734707016`）。
