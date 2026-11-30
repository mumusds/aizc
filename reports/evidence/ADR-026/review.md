# ADR-026 审核记录（分支 agent/authority-main-chain，基于 ADR-025 的分支，PR #10）

规则见 `.claude/skills/codex-review/SKILL.md`。改的是护栏，由人合并。

## 第 1 轮

- 审核的提交：`f8ba41a...44ea0d7`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 1 条（docs/40 第 7 节第 5 条仍允许经 PR 合并人改的授权字段，已一并改正）
- 原始结果：`reports/runtime/codex-review-20261130T075619Z-r1.0Qf9h3/review.json`，SHA-256 `6fc80db8a534080ee54fb21f0d751d25f5424bd803801621ba9c451e4a03ca2b`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 未配置签名人时不比较分支与 main，main 关掉 merge_to_main 后旧分支仍报告有效 | 成立（当前仓库正是未配置模式） | 工作区、HEAD 与 main 的比较移到两种模式共用的路径 |
| R1-02 | 中 | 核验期间 origin/main 被更新（撤回批准），检查点返回前的复核发现不了 | 成立 | 核验结果带上 main 引用与提交号，检查点返回前再比一次 |
| R1-03 | 中 | 手册里的 `git merge -S` 能快进时不生成合并提交 | 成立 | 写全命令：`--no-ff -S` 与 SSH 签名配置 |
| R1-04 | 中 | G5 回归测试分不出远端核验与本地核验的拒绝 | 成立 | 断言拒绝理由来自 origin/main 的核验 |

没有误报。高、中级条数：4。

## 第 2 轮

- 审核的提交：`f8ba41a...3e0250a`，重点是 `44ea0d7..3e0250a`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 0 条
- 原始结果：`reports/runtime/codex-review-20261130T080314Z-r2.qvxHZ8/review.json`，SHA-256 `b9fcf668b36ef9ccd693cace442180395585f436e45600003fcc7415d5b1be4c`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | 推送可以把原 main 移到第二父链，已撤销的签名密钥借此再获准 | 成立（快进推送只要求旧提交可达） | CI 的 push 事件传入推送前的 main（ZC_PREVIOUS_MAIN），它必须在新 main 的第一父链上；人推送前先 fetch |
| R2-02 | 中 | 检查点只重读原先选中的引用，漏掉运行期间新出现的 origin/main | 成立 | 返回前重新选一次 main，比较引用名与提交号 |
| R2-03 | 中 | 测试分不出 origin/main 与本地 main 的优先级 | 成立 | 本地 main 保留有效授权、只有 origin/main 失效；颠倒优先级的变异被测试抓到 |

没有误报。修复带进来的新问题：R2-02 来自 R1-02。高、中级条数：4、3。
