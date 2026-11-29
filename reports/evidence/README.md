# 证据摘要

随提交入库的证据（ADR-017）。原始日志、junit 与 `scripts/verify.py` 的结果在 `reports/runtime/`，不进版本库；这里的摘要列出它们的 SHA-256，审计时对照原始日志核验。

| 位置 | 内容 |
|---|---|
| `<任务号>/README.md` | 任务的验收对照、每条命令的退出码与用例数、提交号、环境、偏航自检、遗留项 |
| `milestone-M?.md` | 里程碑报告：做了什么、`.ai/checkpoints.json` 里 gates 的结果、已知问题、与设计的差异、下一个里程碑的计划 |
| `independent-audit.json` | 发布候选的独立审计（T099，G9） |

敏感内容脱敏，不写密钥。缺失的证据写 NOT_RUN，不猜。
