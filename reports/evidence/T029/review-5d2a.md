# T029 第 5 片 5d-2a：测试入队以后的跟进，审核记录

Codex（GPT-6.2-Astra，只读，effort high：本小片只动界面与它的测试，按 CLAUDE.md 可用 high）审核本小片相对 5d-1 的改动。本分支叠在 5d-1（`agent/t029-models-probe`）上，每轮的基点是 5d-1 的最后一个提交 `24ae75f`（审核记录），5d-1 及以下不在本次范围。审核合同在 `reports/runtime/t029-5d2a-mutants/contract-<轮>.txt`：本小片的范围、改动与取舍，ADR-042 第 5 条“202 之后”的原文，原型的对应代码；从第 2 轮起另附上一轮的处理。

本小片的改动（`frontend/apps/web/src/`）：
- `probes.ts`：
  - `jobOf`：202 收据的 `status_url` 必须是 `/api/v1/jobs/{uuid}`（路径按原样，只有 UUID 可以大写），取出 getJob 的路径与任务 id。
  - `followed`：从入队起前十秒每秒读一次 getJob，之后每五秒一次，直到读到收据那个任务的 `succeeded`、`failed` 或 `cancelled`（`error_code` 是字符串或 null）。
    - 403、404、422 是读不到这个任务了（`lost`）。
    - 页面离开、分区关闭时停下。
    - 其余回应下次再读。
  - `endingSaid`：按结局与 `error_code` 给出提示；`cancelled` 不提示。
- `Models.tsx`：
  - `ask` 得到 202（页面、分区、会话、确认框都还在）时跟进（`follow`）：getJob 只认 200，30 秒时限。
  - 结束时按结局提示（可用为普通提示，其余为 danger），再用 5d-1 的 `reread()` 重读设置。
  - `lost` 不提示、不重读。
- 测试：`models.test.tsx`。

5d-2b 再做：结果未知过的请求在确认框关掉以后仍记着（按条目版本、会话的使用者与工作区），host 条目下次原样重发。

## 审核之前的变异

`spec1.json` 30 个（`cbf9168`），25 个被抓到（`not-closed` 以 900 秒超时算抓到），日志 SHA-256 `530081db8e1f6d64436e20f6757f7112beb2bf6b75767b08097ed98361be935b`。没抓到五个：
- `abort-not-null`、`session-not-null`：`followed` 在读取失败后查 `over` 中止与 `SessionEnded`，这两处多余（这两种情形 `over` 已中止，下一次等待就返回 null），已去掉。
- `follow-when-gone`、`not-left`、`any-yes`：补了用例（`d221261`）：
  - 确认框在等回应时取消，202 到了也不跟进；
  - 离开页面时任务还在运行，离开后不再读；
  - 合同之外的 203 带着已结束的任务，下次再读。

`spec2` 这三个都被抓到，日志 SHA-256 `e03cdfc1fd8f0030e712c604da4f836268daa0f17a15202b3c6891d636a96a88`。全套前端测试 673 个全部通过（`web-d221261.log`）。

## 第 1 轮（两遍）

审核 `24ae75f..d221261`。两遍结论相同，都是 1 高 1 中 1 低：
- `reports/runtime/codex-review-20261206T011405Z-r1.nVQi9H/review.json`（SHA-256 `88797f86a1d56eb0653d60ef5aad80f352ab3e3d90081f1b1daa8e59f9b8087d`）
- `reports/runtime/codex-review-20261206T011605Z-r1.mDiLsx/review.json`（SHA-256 `b912b803f104697136a76ae4bc752c335882bd94a821318c57e63815cf82e77a`）

| 编号 | 级别 | 问题 | 核实 | 处理（`3d8570e`、`b6c1ae5`） |
|---|---|---|---|---|
| R1-01 | 高 | 另一标签页登录别的工作区以后，getJob 按新会话得到 404，结束后的重读把别的工作区的设置显示在旧页面 | 成立 | 403、404、422 停止跟进，不提示，也不重读设置。能读到终态，说明浏览器的会话仍看得到这个任务，即仍是这个工作区，所以终态之后照常重读 |
| R1-02 | 中 | 终态没核对是不是收据的那个任务（并发用例里第二个任务读到的是第一个的 id） | 成立 | 只认 id 与收据相同（不分大小写）的终态；缺 id 或别的任务的终态下次再读。并发用例各回各的 id；另加 UUID 大写的收据照常跟进（getJob 回小写或大写的 id） |
| R1-03 | 低 | `status_url` 的正则整体不分大小写 | 成立 | 固定路径按原样匹配，只有 UUID 允许大写；加“路径大写”“jobs 大写”不轮询的用例 |

第二遍的跟进意见：原型 `said()` 没有 `max_cost_exhausted` 的分支。本小片按 ADR-042 第 5 条与文案合同用专门的句子，不改。

第 1 轮修复的变异 `spec3`（5 个）四个被抓到。没抓到的“id 区分大小写”补了 getJob 回大写 id 的用例（`b6c1ae5`），`spec4` 抓到。日志 SHA-256：
- `spec3`：`93800089b563944369cfa74ea459fcdee4a63f90ace575916165e61b3786ef62`
- `spec4`：`677f63febb9c3663b62fc6ba5facf2e6bdc73c4333167183ee7369372863e8b4`

全套前端测试 679 个全部通过（`web-b6c1ae5.log`）。

## 第 2 轮

审核 `24ae75f..b6c1ae5`，焦点 `d221261..b6c1ae5`。结果 `reports/runtime/codex-review-20261206T012155Z-r2.XAtiot/review.json`（SHA-256 `2928613e9c4d5e159694f52e02cd859c83ca802ecb37f2bc9368f19bab3f42ca`）：1 高 1 中，与第 1 轮持平。

| 编号 | 级别 | 问题 | 核实 | 处理（`8ae4f62`） |
|---|---|---|---|---|
| R2-01 | 高 | 任务结束时有保存在途，重读等保存结束才发；其间另一标签页登录别的工作区，这次读取用新 cookie，把别的工作区的设置显示在旧页面 | 现象成立，不改 | 理由见下 |
| R2-02 | 中 | 没有用例单独锁住终态的 `error_code` 校验 | 成立 | “下次再读”加两条：id 正确的 `succeeded` 缺 `error_code`；id 正确的 `failed` 的 `error_code` 是数字。去掉这项校验的变异 `spec5` 被这两条抓到，日志 SHA-256 `f821d3c294764a1c0a6bb1249bc3f245327781e2bfe99bc2dc9c0eb508b04d15` |

R2-01 不改，理由：与 5d-1 第 3 轮 R3-01、5b-1 第 5 轮 R5-01 的结论相同。
- ADR-042 第 5 条要求任务结束后重读设置。这次重读不是换账号引起的；换账号引起的 404 已在第 1 轮改为不重读。
- 它与换日刷新、页面回来时的读取、412 后的重读、5d-1 里测试被拒后的重读一样，是页面在某个时刻发出的普通读取；任何读取恰好发生在另一标签页换账号之后，都会带上新账号的 cookie。
- ADR-042 第 7 条只要求等着判定的保存核对身份。写入都带本页会话的 CSRF 令牌，得到 403 `csrf_failed` 后 `useApi` 取浏览器现在的会话。
- 读取的跨标签页会话同步在会话层统一做，已记在 `tasks/IDEAS.md`（2026-12-05 那条）。只给测试结束后的重读加 `readAs` 那样的前后两次 `/auth/me` 核对，解决不了同一页面其他读取的同一问题。

## 第 3 轮（按收敛检查停审）

审核 `24ae75f..8ae4f62`，焦点 `b6c1ae5..8ae4f62`。结果 `reports/runtime/codex-review-20261206T012457Z-r3.MX4JKv/review.json`（SHA-256 `2e395d6c8d42796735aa36a2f9758db97fe3760bd3f9ea148e60321fa5d739d2`）：1 高 1 中。第 1、2、3 轮都是 2 条高、中级，连续两轮没有减少，按 `codex-review` 第 5 条不再加轮，修复后做收口复核。

| 编号 | 级别 | 问题 | 核实 | 处理（`c0084f3`） |
|---|---|---|---|---|
| R3-01 | 高 | 同 R2-01，没有保存在途时也会发生：getJob 读到终态以后、重读之前另一标签页换了账号 | 现象成立，不改 | 理由同 R2-01。审核的跟进意见也把它归到会话层 |
| R3-02 | 中 | 两条同时结束的用例看不出“等在途的读取”与“立即再读”的区别 | 成立 | 用例改为第一次读取挂起：第二个终态到达时不再发读取；放开以后再读一次，表格显示这次的结果。另加“任务在保存在途时结束，保存结束后才读”的用例 |

把 `follow` 里的 `reread()` 换成直接 `read()` 的变异 `spec6` 被这两条用例抓到，日志 SHA-256 `f294b82fb4031a2808236e1d3c29d39f655e30f19b6b501d18dc25bee4c7ea4e`。

## 收口复核

只审第 3 轮之后的修复（`8ae4f62..c0084f3`），合同 `contract-closing.txt`。结果 `reports/runtime/codex-review-20261206T012856Z-rclosing.GsGLOa/review.json`（SHA-256 `21f27cb55e7e89f23358cc1923fa39bc2dbf0e2124988363a111567d8c35a5c4`）：**通过**，0 高 0 中 0 低。跟进意见：R3-01 涉及的跨标签页工作区切换仍由会话层后续处理，已记在 `tasks/IDEAS.md`。

## 结论

收口复核通过，受审的最后一个提交是 `c0084f3`。没有低级问题要统一修改。

最终验证（`c0084f3`，本机，Node v26.8.1，`NODE_OPTIONS=--max-old-space-size=4096`）：
- `npm test`（`frontend/apps/web`）退出码 0，682 个用例全部通过。日志 `reports/runtime/t029-5d2a-mutants/web-c0084f3.log`，SHA-256 `f41828dffd9d75ffead9a2befd89d71df79d23bdca6b7d8dd24ee80525a1618b`。
- `tsc --noEmit`、`eslint`、`prettier --check` 通过。
- 合并前按 `merge-pr` 在最新提交上再跑全套检查。

遗留：
- 跨标签页换账号以后读取显示新账号的数据（R1-01 已去掉由它引起的重读；R2-01、R3-01 的普通读取）：在会话层统一处理，见 `tasks/IDEAS.md`。
- 5d-2b：结果未知过的请求页面记着。
