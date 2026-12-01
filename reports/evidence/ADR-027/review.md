# ADR-027 审核记录（分支 agent/drive-and-session-hook，叠在 agent/ci-authority-always 上）

外部驱动 `scripts/drive.py` 与 SessionStart 钩子 `.claude/hooks/session_context.py`。改的是护栏与 `.claude/`，由人合并。规则见 `.claude/skills/codex-review/SKILL.md`，审核强度 xhigh。

## 第 1 轮

- 审核的提交：`d10fc2e...0869420`
- 结论：changes_requested；高 5、中 4、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261201T021825Z-r1.zqIsuK/review.json`，SHA-256 `ebc8e2d525e68c6d2fbe44c658c53d8ccd658288d6108ac256ccdc55820e2d53`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 最后一轮可以越过总时长预算 | 成立 | 同一个截止时间；检查点、会话、退避按剩余时间限时，回收与快照用预留的 `GRACE_S` |
| R1-02 | 高 | 会话超时后，它启动的命令仍在写工作树 | 成立 | 会话在自己的进程组里运行，超时、结束、收到终止信号时整组终止并回收；回收期间挡住终止信号 |
| R1-03 | 高 | 单轮迭代与同一根因的重试没用预算值 | 成立（`claude -p --max-turns` 可用，用完时退出码 1、subtype 为 `error_max_turns`） | `--max-turns` 取 `max_iterations_per_session`；同一根因取 `max_same_root_cause_attempts`；`error_max_turns` 算正常结束 |
| R1-04 | 高 | 失败轮跳过了无进展计数 | 成立 | 每轮都按快照更新无进展计数，失败另计 |
| R1-05 | 中 | 运行中收紧的预算不生效 | 成立 | 每次检查点通过后重读预算 |
| R1-06 | 高 | 不响应人工 STOP 文件 | 成立 | `reports/runtime/drive/STOP`，每次检查都看 |
| R1-07 | 中 | 检查点脚本缺失被报告为正常停机 | 成立 | 解析 JSON，结论与退出码一致才算数；`stop.json` 保留检查点的结论 |
| R1-08 | 中 | 同一工作树可以同时跑两个驱动 | 成立 | 运行目录里的进程锁 |
| R1-09 | 中 | 状态字段类型不对时钩子丢掉全部上下文 | 成立 | 逐项校验，损坏的字段说明后跳过，检查点照常查询 |

没有误报。后续待办（`docs/40_AUTONOMOUS_DEV_VM.md` 漏写退出码 2 的“全部受阻”含义）一并改了。

变异检验：对 `scripts/drive.py` 与钩子做 18 处变异（去掉整组回收、失败轮不计无进展、去掉 STOP、不核对退出码、不重读预算、不截短时限与退避、`error_max_turns` 算失败、去掉锁、不装信号处理、根因计数等），都被测试抓到。
