# T029 第 3 片（第 1 小片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本小片加密模型密钥、加后端依赖）审核 `origin/main...HEAD`。审核合同 `reports/runtime/t029-3-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 1 条与第 2 条的原文。

第 3 片（模型密钥，ADR-036 第 1、2 条）按每个 PR 手写代码不超过 400 行分成三小片：

1. 主密钥的配置与密钥的加密、摘要（本小片）；
2. `setAISettings` 接受 `api_key`（四种写法、重发对应、HTTPS 与 503）；
3. 出口最后一跳解密并以 `Authorization` 发出（`key_unreadable`、`insecure_transport`、`key_mac` 比对、标记与修复）。

本小片的改动：`backend/app/config.py`（可选的 `secret_key`）；新文件 `backend/app/ai/keys.py`；新文件 `tests/unit/test_provider_keys.py`；后端依赖 PyNaCl 1.6.2（`backend/pyproject.toml`、`uv.lock`）。

审核之前：`tests/unit/test_provider_keys.py` 与 `tests/unit/test_cli.py` 53 个通过（`5612e11`）。变异（`reports/runtime/t029-3-mutants/spec1.json`，11 个）全部被抓到：关联数据的长度改成小端、字段只用冒号连接、不绑定地址、子密钥编号改为 0、盐与个性化参数对调、固定 nonce、不查格式字节、解不开时返回空串、长度上限 4097、用 `$` 代替整串匹配、主密钥不要求规范的 Base64。日志 `reports/runtime/t029-3-mutants/batch1/mutants.log`，SHA-256 `f70d3da80e13be3b87c59ee2a099be3a5ea200e786b6549b1549ce9ac666b4b2`。
