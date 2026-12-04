# T029 第 3 片（第 1 小片）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：本小片加密模型密钥、加后端依赖）审核 `origin/main...HEAD`。审核合同 `reports/runtime/t029-3-mutants/contract-<轮>.txt`，含 T029 的验收与步骤、ADR-036 第 1 条与第 2 条的原文。

第 3 片（模型密钥，ADR-036 第 1、2 条）按每个 PR 手写代码不超过 400 行分成三小片：

1. 主密钥的配置与密钥的加密、摘要（本小片）；
2. `setAISettings` 接受 `api_key`（四种写法、重发对应、HTTPS 与 503）；
3. 出口最后一跳解密并以 `Authorization` 发出（`key_unreadable`、`insecure_transport`、`key_mac` 比对、标记与修复）。

本小片的改动：`backend/app/config.py`（可选的 `secret_key`）；新文件 `backend/app/ai/keys.py`；新文件 `tests/unit/test_provider_keys.py`；后端依赖 PyNaCl 1.6.2（`backend/pyproject.toml`、`uv.lock`）。

审核之前：`tests/unit/test_provider_keys.py` 与 `tests/unit/test_cli.py` 53 个通过（`5612e11`）。变异（`reports/runtime/t029-3-mutants/spec1.json`，11 个）全部被抓到：关联数据的长度改成小端、字段只用冒号连接、不绑定地址、子密钥编号改为 0、盐与个性化参数对调、固定 nonce、不查格式字节、解不开时返回空串、长度上限 4097、用 `$` 代替整串匹配、主密钥不要求规范的 Base64。日志 `reports/runtime/t029-3-mutants/batch1/mutants.log`，SHA-256 `f70d3da80e13be3b87c59ee2a099be3a5ea200e786b6549b1549ce9ac666b4b2`。

## 第 1 轮

第 1 轮同时跑两次互相独立的审核（审核技能的剩余缺陷估计）。两次都报了 R1-01、R1-02，第一次另报 R1-03（低）。按捕获—再捕获估计，问题总数约 3（3 × 2 ÷ 2），两次都没发现的约为 0。

- 审核的提交：`origin/main...d3a3bb4`（effort xhigh）
- 结论（两次相同）：changes_requested；第一次高 1、中 1、低 1，第二次高 1、中 1、低 0；都没有跟进意见
- 原始结果：`reports/runtime/codex-review-20261204T195603Z-r1.iJJcx3/review.json`，SHA-256 `3f5c45e85b5d4dcc2947c0ad84c6607496574d28e579abf0d24baf0d2ee45594`；`reports/runtime/codex-review-20261204T195624Z-r1.OWOmbb/review.json`，SHA-256 `04f4e78647ac0d1b1ed58a46315a2f039ca703df54bd683ec103b8a78eb9b081`

| 编号 | 级别 | 问题 | 核实 | 处理（`295bb97`） |
|---|---|---|---|---|
| R1-01 | 高 | 配置文件显式写 `"secret_key": null` 时照常启动，主密钥为空 | 成立：校验器对 `None` 直接放行；ADR-036 第 1 条“格式不对，程序拒绝启动”，可省略不等于可写成 null | 不写这个键仍是没有主密钥；写了，哪怕是 null，也必须是合规的密钥，否则拒绝启动（`secret_key: value_error`，不带值）。用例：经 `load_app_config()` 省略时启动、主密钥为空；null 与其他不合规的写法一样被拒 |
| R1-02 | 中 | `unseal` 只查最短长度，超长的存储值也会被复制并交给解密 | 成立：至多 4096 字符的密钥封好后至多 4137 字节，表列 `bytea` 不限长度 | 长度不在任何密钥封好后可能的范围（41 到 4137 字节）里的，切片与解密之前就是 `Unreadable`。上限由同一个常量 `LONGEST`（4096）算出，密钥的字符规则也用它。用例：4096 字符的密钥封好是 4137 字节、能解开；多 1 字节或多 1 MiB 都是 `Unreadable`，解密函数没有被调用（替换 PyNaCl 的解密绑定计数） |
| R1-03 | 低 | 审核记录里“53 个通过”没有对应的原始日志 | 成立：那次运行的输出没有存下 | 本轮起单元测试的输出存成文件：`reports/runtime/t029-3-mutants/unit-1.out`（`295bb97`，命令、环境、退出码都在文件里） |

测试（`295bb97`，Python 3.12.14，PyNaCl 1.6.2）：`uv run --frozen python -m pytest -q -p no:cacheprovider -W error tests/unit/test_provider_keys.py tests/unit/test_cli.py` 退出码 0，55 个通过；`reports/runtime/t029-3-mutants/unit-1.out` SHA-256 `6d6c90e867b1a34bb22d7787ee6e0f31d3664f2966cdded1b97c7d3a07f015ed`。

变异（`spec2.json`，4 个，在 `295bb97` 上跑）：4 个全部被抓到。null 的主密钥放行，以及去掉长度上限、上限少 1 字节，都被对应的新用例抓到；密钥长度上限改为 4097（第 1 批同一个变异，按新写法重跑）被 4097 字符的用例抓到。日志 `reports/runtime/t029-3-mutants/batch2/mutants.log`，SHA-256 `b5c6765c8d86b26852d18994f9f6ccc0c8f3a0ba901138cc8f7841fc787e2404`。

高、中级条数：2。

## 第 2 轮：通过

- 审核的提交：`origin/main...a941c73`（重点 `d3a3bb4..a941c73`，effort xhigh）
- 结论：pass；高 0、中 0、低 0；跟进意见 1
- 原始结果：`reports/runtime/codex-review-20261204T200108Z-r2.mSzHa4/review.json`，SHA-256 `9a6e8e13cf7825d9be1401956c72bf1ccad8614c677cfaea7fb7dd2809adfb3a`
- 审核没有核对的：只读环境没有重跑 pytest 与变异（结果见上一节）；`setAISettings` 与出口属于后两小片。审核独立复算了三组子密钥与 `key_mac` 的已知答案，结果吻合。
- 跟进意见（第 3 小片处理）：出口解密以后，除了比对 `key_mac`，还要检查解出的密钥非空且合规（`well_formed`）；`unseal` 的 ASCII 解码可能得到空格或控制字符，而 `well_formed` 接受表示删除的空串。这类情况按 `key_unreadable` 处理、零次发出，并有用例。

高、中级条数：各轮 2、0。

第 3 片第 1 小片审核结束：第 2 轮通过。受审的最后提交是 `a941c73`；之后只有这份记录、证据说明 `README.md` 与 `.ai/state.json`。
