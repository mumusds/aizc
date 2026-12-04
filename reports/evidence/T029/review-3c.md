# T029 第 3 片（第 3 小片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本小片在出口最后一跳解密模型密钥并发出）审核 `1200b46...HEAD`。`1200b46` 是第 2 小片的最后一个提交，第 2 小片单独审过，见 `review-3b.md`。审核合同在 `reports/runtime/t029-3c-mutants/contract-<轮>.txt`，含 T029 的验收与步骤，以及 ADR-036 第 1 条、第 2 条的原文。

本小片的改动：
- `backend/app/ai/egress.py`：
  - 最后一次判定在锁住条目时读密文与 `key_mac`；
  - http 地址带密钥 `insecure_transport`，在解密之前判；
  - 用锁住的条目当前的值作关联数据解密；
  - 解不开、解出的密钥为空或不合规、摘要与 `key_mac` 不符，一律 `key_unreadable`，零次发出，运行记为 failed；
  - 运行记下以后，另开事务、只在条目仍是那份密文时记下 `key_unreadable` 标记；
  - `send` 的 `tls` 参数：测试信任的证书，生产不传。
- `backend/app/ai/outbound.py`：`sending` 给出的请求头随请求发出，只走 https，否则 `insecure_transport`；不合规的头 `bad_header`。
- 新文件 `tests/security/test_egress_keys.py`。
- `tests/security/test_outbound.py`：记录端点多记请求头。

审核之前：`tests/security/test_egress_keys.py` 14 个通过；`tests/security`、`tests/integration`、`tests/unit` 合跑时 1844 个通过、1 个失败。失败的是 `tests/integration/test_database_isolation.py` 按实例计数的用例：它数到了同一会话里 security 测试留下的任务行。门禁 G3 单独跑 `tests/integration`，在 `5d64a30` 上单独跑 323 个全部通过。

变异（`reports/runtime/t029-3c-mutants/spec1.json`，12 个，在 `5d64a30` 上跑）抓到 11 个：
- 不在解密前查 https；
- outbound 让凭据走 http；
- outbound 不查头；
- 不比 `key_mac`；
- 不查字符规则；
- 放过空密钥；
- 关联数据不带条目；
- 不论密文都记标记；
- 不记标记；
- 凭据不发出；
- 按文本比摘要（遇到非十六进制的 `key_mac` 时出错，没有记成 `key_unreadable`）。

没抓到的“去掉没有主密钥时的显式判断”是等价变异：PyNaCl 拿到空密钥时抛的 `nacl.exceptions.TypeError` 是 `CryptoError` 的子类，`keys.unseal` 照样把它变成 `Unreadable`，结果相同。显式判断保留，不依赖 PyNaCl 的异常层次。

日志 `reports/runtime/t029-3c-mutants/batch1/mutants.log`，SHA-256 `cafaad7782597e41ad96ecbaa742a09e6ca22925c1fa85bbced54f0864f60d1e`。
