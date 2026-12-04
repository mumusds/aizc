# T029 第 4 片（第 1 子片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本子片新增一个带费用授权的接口）审核 `b2d1b05...HEAD`。`b2d1b05` 是合并了第 3 片第 2 小片的 main。审核合同在 `reports/runtime/t029-4a-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 6 条的原文与本子片的实现说明。

第 4 片（探测，ADR-036 第 6 条）分三个子片：
1. 本子片：`testAIProvider` 接口与 `ai_probe` 任务入队；
2. worker 执行探测（每次尝试前的判定、带 `job_id` 的运行与预留、结果与重试）；
3. 最后一跳锁任务行的核对、租约回收的收尾、`capabilities.probe` 写回。

本子片的改动：
- 新文件 `backend/app/api/ai_probe.py`：`POST /api/v1/settings/ai/test`。先按工作区与幂等键找探测任务，同一份请求重放原收据，另一份请求 409；没找到才查条目：404，422（停用、工作区 AI 关闭的生成条目、connector、实例撤下的 host、remote 价格未知、`max_cost` 不够一次尝试的上限），409 `provider_changed`；然后入队，202。
- 新文件 `backend/app/ai/probe.py`：任务类型 `ai_probe`（3 次尝试）、载荷（条目、确认的 version、美分、发起人）、去重键、每次尝试的请求、美分换算。
- `backend/app/jobs.py`：载荷字段类型 `hex64`（64 位小写十六进制）。
- `backend/app/errors.py`：`provider_changed`（409）。
- `backend/app/api/schemas.py`：`TestProviderRequest`。
- `tests/contract/test_auth_contract.py`：R029 记为已实现，`TestProviderRequest` 与合同核对。

审核之前：`tests/security/test_ai_probe_api.py` 22 个通过；`tests/unit`、`tests/contract`、`tests/integration/test_jobs.py`、`tests/security/test_ai_settings_api.py` 与它合跑 945 个通过（`e65dc60`，R029 记为已实现之后）。

变异（`reports/runtime/t029-4a-mutants/spec1.json`，14 个，在 `e65dc60` 上跑）抓到 13 个，没抓到的是“connector 条目放行”：设置接口不收 connector 条目的价格，它同时被“价格未知”拒绝。用例改为在接口之外写入价格（`40f0634`），再跑（`spec2.json`）被抓到。日志 `reports/runtime/t029-4a-mutants/batch1/mutants.log`（SHA-256 `fdfff35cc98c48fcb3de889d3c495df3fadcfe6dda0c4bf4461dda06bc4a7819`）、`batch2/mutants.log`（SHA-256 `4aa782050519985ffa926642dddc3edf09448e63f1f5d5ef63af2584175f67f5`）。
