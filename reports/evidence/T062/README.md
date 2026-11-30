# T062 自主开发防走偏护栏 — 证据

- 日期：2026-11-30；分支 `agent/t062-guardrails`（PR #7，含拆出的后续分支 `agent/t062-closing-fixes`）
- 受测提交：`f42ef66`（实现截至 `0467e77`，之后只有审核记录与状态文件的提交）
- 环境：本地为 Ubuntu 26.04 虚拟机，Python 3.12.14（uv），Node 26.8.1，PostgreSQL 17.12 + pgvector 0.8.7（容器 tv-pg17）；CI 为 GitHub Actions ubuntu-24.04，Node 24.22.3（`.nvmrc`）

## 验收对照

| 验收条件 | 证据 |
|---|---|
| CI 的第一步运行 `scripts/verify.py` 的 docs、reference、design 三档并全部通过 | `.github/workflows/ci.yml` 的 spec 作业第一步是 `run_gates.py --gates G0`（三档），app 与 db 作业依赖它。GitHub Actions 运行 46334989966（提交 `f42ef66`）：三个作业全部 success |
| 对 contracts/ 的修改必须同时追加 ADR，否则 CI 失败 | spec 作业的 `scripts/check_contract_adr.py --base <PR 基点>`；`validation/test_guardrails.py` 覆盖不写 ADR、只改生成的表、改旧 ADR、示例与注释里的假标题、中文路径。措辞按 goal.md 是“追加 ADR”；R062/T062 原文的“decisions.json 或 ADR”留给第 3 步的任务表 ADR 统一 |
| `.ai/checkpoints.json` 规定的硬检查点会让代理停下等待人确认 | `scripts/checkpoint.py`（退出码 2 = 停下）；批准只认人签名的提交（ADR-018），写明 `approved_commit`（ADR-021）；`validation/test_guardrails.py` 与 `validation/test_approvals.py` 覆盖 |

## 运行

CI：https://github.com/mumusds/aizc/actions/runs/46334989966 ，提交 `f42ef661b8d2a97377879d9f1bd7f4cb6aea3c4f`，2026-11-30T01:27:23Z 至 01:29:23Z，作业“G0 规格、合同与授权”“G1 构建与前端测试，G2 单元与契约”“G3 PostgreSQL 17 与 G6 安全”全部 success；原始结果在该运行的构件里（保存 30 天）。

本地（提交 `0467e77`，工作区干净）：docs 435、reference 364、design 50 个用例，manifest 285 个文件，全部 PASS；`run_gates.py --established` 的 G0、G1、G2、G3、G6 全部 PASS。原始结果的 SHA-256 记在 `review.md` 的“后续 PR 收口复核”一节。

## 审核

见 `review.md`：PR #7 七轮加收口复核，后续 PR 五轮加收口复核，都按收敛规则停审，收口复核未通过；人 2026-11-30 决定按现状合并，遗留问题另立护栏任务，在 M1 第一次批准之前完成。
