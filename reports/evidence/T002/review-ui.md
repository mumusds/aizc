# T002 回执界面分片的审核记录

Codex（GPT-6.2-Astra，只读，effort high：只动界面与它的用例）审核分支 `agent/t002-receipt-tags` 相对 `agent/t002-split-contract`（合同分支，本分支接在它之后）的改动：回执在已存入的行上显示这一项的资源的用户标签（ADR-044 第 2 条）。原始结果复制在 `reports/runtime/t002-ui/raw/`（开发虚拟机上，不入库）。

## 第 1 轮

受审 `37d9c02`。`raw/codex-review-20261208T014550Z-r1.lHzQ15/review.json`，SHA-256 `8d939d3961006856506893d91d31b247c986596d8a91f323565caab2d7f3bd85`。高 1、中 1、低 0。

| 编号 | 级别 | 意见 | 核实 | 处理 |
|---|---|---|---|---|
| T002-UI-R1-01 | 高 | 同一资源再次存入后，旧回执仍显示合并前的标签 | 成立：已结束的回执不再读，新回执的读取只更新它自己 | 一次读取得到的资源标签同步到页面里其他回执中同一资源的行（服务端给 null 的行不动）；单元用例与端到端用例：同一链接存两次，两行都是合并后的标签（`7854885`） |
| T002-UI-R1-02 | 中 | 有标签的正例没有资源编号，端到端用例可能遇到合并 | 成立：正例的 `resource_id` 为 null（合同要求这时 `tags` 为 null），端到端用例与前面的用例共用账号、也接受“已合并” | 单元用例的已存入行都带资源编号，未存入的行改用合同允许的数据（`needs_action` 带资源）；端到端用例用自己的账号，第一次存入断言“已存入”与 #ai，第二次断言“已合并”与两个标签（`7854885`） |

修复后：`frontend/apps/web/src/receipts.test.tsx` 123 passed（去掉同步的调用时 1 个失败）；`npm run lint`、`npm run typecheck` 通过；`tests/e2e/ingest.spec.ts` 在 `7854885` 上三种引擎 33 passed，退出码 0，日志 `reports/runtime/t002-ui/e2e-1.log`（开发虚拟机上，不入库，SHA-256 `6d16cc00cfa7511d4405cea98b5ec56cda890d0baab0eaea904bda49dfd05b3a`）。
