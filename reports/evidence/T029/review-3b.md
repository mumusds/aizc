# T029 第 3 片（第 2 小片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本小片改设置接口里模型密钥的保存）审核 `cfeedb7...HEAD`（`cfeedb7` 是第 1 小片的最后一个提交，第 1 小片单独审过，见 `review-3.md`）。审核合同 `reports/runtime/t029-3b-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 1 条与第 2 条的原文。

本小片的改动：`backend/app/api/ai_settings.py`（`api_key` 的四种写法、密钥跟着地址走、只走 HTTPS、重发的对应、修复损坏的密文、没有主密钥时 503）、`backend/app/errors.py`（错误码 `encryption_unavailable`，503，不可重试）；新文件 `tests/security/test_ai_settings_keys.py`；`tests/security/test_ai_settings_api.py` 去掉“remote 条目带密钥一律 422”的旧参数（没有主密钥时它现在是 503，由新文件的用例验收），并改了一处说明。

审核之前：`tests/security/test_ai_settings_keys.py` 14 个、`tests/security/test_ai_settings_api.py` 与 `tests/contract` 共 239 个通过（`bd86fc0`）。变异（`reports/runtime/t029-3b-mutants/spec1.json`，13 个）全部被抓到：密钥跟着条目去新地址、http 带密钥放行、保留原样的条目不豁免、没有 503、同一密钥重新加密、不理损坏、带密钥的重发不比 `key_mac`、不带密钥的先对应、空串不删除、host 收密钥、摘要不符不算损坏、标记不清除、按空地址加密。日志 `reports/runtime/t029-3b-mutants/batch1/mutants.log`，SHA-256 `0254e292f9d34f34840e679346b30aa75bbe6263c572d0fa062939c4e6aa7859`。
