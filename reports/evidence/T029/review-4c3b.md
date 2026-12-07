# T029 第 4 片（第 3 子片第 3 部分后一块，4c-3b）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh）审核 `2c5264d...HEAD`（4c-3a 的最后一个提交）。审核合同 `reports/runtime/t029-4c3b-mutants/contract-<轮>.txt`，含拆分、本块的取舍、ADR-036 第 10 条与它的验收原文、ADR-030 第 2 条“原样”的定义原文；每轮按实现更新本块的说明。从第 2 轮起，焦点只写“上一轮之后的修复提交是哪几个”。

本块的改动（ADR-036 第 10 条，替身模型）：
- `backend/app/main.py`：`create_app` 多一个仅限关键字的参数 `fake`，存为 `app.state.fake`。生产入口（`techvault serve` 用 uvicorn 的 factory 无参调用、worker 的 `probe.handler(config)`）都不传，也没有打开它的配置键。
- `backend/app/api/ai_settings.py`：
  - 没注册替身时，新加的、启用的、改成替身的替身条目在 `provider_type` 报 422，新指向替身的路由槽位 422。已存的替身条目按 ADR-030 第 2 条对撤下 host 条目的规则原样带上并停用（名称与身份不变，`api_key` 为 null，`base_url` 要写出来），不挡保存，原来指向它的槽位可以不变。
  - 注册了替身时，remote 替身条目只能没有地址（`base_url` 为空），host 替身照常要在实例的 `host_models` 里。
  - 从别的适配器改成替身、地址发空串时，空串就是替身的地址，不换回 getAISettings 显示为空的已存地址。
  - 密钥只走 https：给 remote 替身的密钥在 `base_url` 422，先于没有 `secret_key` 的 503。保留已存密钥的条目地址不是 https 就 422。已存密钥按出口的判据算：有密文，或 `capabilities` 里有 `key_mac` 键，值为 JSON null 也算。
- `backend/app/ai/fake.py`：`address_taken`，已存地址合不合规的唯一规则：remote 替身只认空串，其余认 `plain_http_url`。setAISettings 与出口共用。
- `backend/app/ai/fingerprint.py`：保持 main 的编码，已有条目的版本不变；remote 替身带地址时另加一个固定标记。
- `backend/app/ai/egress.py`：带地址的 remote 替身由最后一跳以 `bad_url` 拒绝，替身什么也不收。带密钥的条目，http 地址、或 remote 条目的地址不是 https（remote 替身都算）时，在记录调用时与最后一跳解密之前判 `insecure_transport`。
- 测试：`tests/security/test_ai_settings_api.py`、`test_ai_probe_api.py`（整体验收改为经 setAISettings 保存替身条目，同一个 `Fake` 注册给应用与 worker）、`test_egress_settlement.py`、`test_egress_keys.py`。

审核之前：变异 `spec1.json`（11 个，在 `d6b7b03` 上跑）全部被抓到（`batch1/mutants.log`，SHA-256 `d62e1b29cdd1a8254fb67f706350a3687cd44f7cc2538748477d271266ee06bc`）：
- 不分是否注册、一律当作注册、一律当作没注册；
- 有 id 就豁免、按 remote 的规则豁免（可以改名）、豁免但不进 stale；
- 启用也豁免、改名也豁免；
- 替身任何地址都收、替身按 http(s) 地址规则；
- 应用不登记替身。

回归命令在 `d6b7b03` 上退出码 0，1785 个通过（`regress-r0.log`，SHA-256 `588c4f85a17972481ba4fc8500d41d889ccd6dea2ad3547ee4c6bbbb3efb7e56`）。

## 第 1 轮（两遍）

审核 `2c5264d..d6b7b03`，合同 `contract-1.txt`。第一遍 0 高 2 中，第二遍 0 高 1 中（与第一遍的 R1-02 相同）：
- `reports/runtime/codex-review-20261205T140329Z-r1.zgkou3/review.json`（SHA-256 `97ebf5df3388390badc79c761dbbbd5f836c74b9d143b7ae98b7568c69043b64`）
- `reports/runtime/codex-review-20261205T140355Z-r1.bV7JWX/review.json`（SHA-256 `e6cfe3c731a5977225884a5f5a924c5425e122c5c3b5e558686b85d617b9f5f8`）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | 指纹按 `plain_http_url` 记地址是否合规，remote 替身的空地址与绕过接口写入、显示也为空的 ftp 地址算出同一个版本，地址变了旧探测结果照样显示 | 成立 | 地址规则收成 `fake.address_taken`，setAISettings 与指纹共用；用例：空地址与 ftp 地址版本不同，改回空地址后结果再显示 |
| R1-02 | 中 | 已存地址不合规（显示为空）的普通 remote 条目按原 id 改成替身、地址发空串，`_as_stored` 把空串换回已存的 ftp 地址，于是 422 | 成立 | 从别的适配器改成替身且地址为空时不换回；用例：改成功、库内地址为空；已存的替身按显示的样子发回仍保留库内地址 |

第一遍的跟进意见（出口的替身最后一跳不复核 remote 替身的空地址）一并做了：带地址的 remote 替身以 `bad_url` 拒绝。

修复在 `9e4a1c5`。撤销这些修复的变异（`spec2.json`，5 个）全部被抓到（`batch2/mutants.log`，SHA-256 `d1465957d69b0ce203f62edb75bd4c8a01124b1d5bdb6cce470d1bdf8e54cc48`）。回归命令在 `9e4a1c5` 上 3 个失败、1785 个通过（`regress-r1.log`，SHA-256 `70db3d6fde8a9c51e3b3d8ccda1ac656168729686307f41bb482b597e9b9ed7c`）：`test_egress_probe.py` 钉住了 main 给出的版本（升级之前的确认仍然有效），R1-01 的改法改了空地址替身的版本。第 2 轮的修复改回 main 的编码（见 R2-02）。

## 第 2 轮

审核 `2c5264d..9e4a1c5`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261205T141432Z-r2.kubbiM/review.json`（SHA-256 `4b59e99d11af708a9010989cb6746fd0c6caf53063f182cfb700578e44de212d`）：0 高 4 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 请求模型把不写的 `base_url` 补成空串，没注册替身时，不写地址的已存替身条目也算原样带上；ADR-030 第 2 条要求不写的可选字段按 null 比较 | 成立 | 记下哪些条目没写 `base_url`，它们不算原样带上；用例：不写地址在 `provider_type` 422 |
| R2-02 | 中 | 基点（main 的编码）下空地址替身的版本，等于本提交下 ftp 地址替身的版本 | 成立（与回归的 3 个失败同源） | 指纹改回 main 的编码，空地址替身的版本不变；remote 替身带地址时另加固定标记，与空地址的、与此前算出的任何版本都不同 |
| R2-03 | 中 | 空地址的 remote 替身带着已存密钥可以启用：保留密钥的 https 校验只认 `http` 前缀 | 成立 | 保留密钥的条目正向要求 https 地址；用例：带密钥的替身启用或停用都 422，删掉密钥后保存成功，没注册时原样停用仍放行 |
| R2-04 | 中 | 带密钥标记、http 地址的 remote 替身，出口先判 `insecure_transport`，到不了 `bad_url` | 成立 | 出口只对 `address_taken` 认可的地址判 `insecure_transport`；用例：带密钥标记的 http 替身是 `bad_url`，替身没被调用 |

修复在 `29f6b9e`。变异 `spec3.json`（5 个）全部被抓到（`batch3/mutants.log`，SHA-256 `485b54cd60454d78beebe39468e95ef2f3e951826c2aab0cf7b9a5c07e6e27dc`）。回归命令在 `29f6b9e` 上退出码 0，1789 个通过（`regress-r2.log`，SHA-256 `89ffb093cc277abbf66334638d01a9255e158b17432917f72bf61f321a5565c5`）。

## 第 3 轮

审核 `2c5264d..29f6b9e`，合同 `contract-3.txt`。结果 `reports/runtime/codex-review-20261205T142654Z-r3.j7s06L/review.json`（SHA-256 `085813c37eaa8a5bf6d8873683e93cc4bf82083d115c1a01cb1b9f1dd0f7412f`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 中 | 带密钥的空地址 remote 替身仍走到解密：记录调用时与 `_credentials` 都只拦 http | 成立 | 两处都改为：http 地址，或 remote 条目的地址不是 https，判 `insecure_transport`、不解密；用例：密钥在记录调用前就在、或在最后一跳之前才写进去，都是 `insecure_transport`，不解密，替身没被调用 |
| R3-02 | 中 | 没有 `secret_key` 时，带 https 地址与密钥的 remote 替身得到 503，到不了地址的 422 | 成立 | `_key_problems` 用 `address_taken` 加 https 判；用例：替身的密钥（https 或空地址）在 `base_url` 422，普通 remote 条目的密钥仍是 503 |

跟进意见：基点把显示为空的 ftp 地址与空地址算成同一指纹，升级前对 ftp 替身入队的探测，条目改为空地址后仍可能匹配。见第 4 轮 R4-02。

修复在 `737d249`。变异 `spec4.json`（4 个）全部被抓到（`batch4/mutants.log`，SHA-256 `aa49e7426243bee3e7e91816d8577c69ae3ab31128f971dc06d523ac51498c02`）。回归命令在 `737d249` 上退出码 0，1792 个通过（`regress-r3.log`，SHA-256 `07f500c91534b65eabb1249a7c128692106e85809557b20029ebdbafff06e42d`）。

## 第 4 轮

审核 `2c5264d..737d249`，合同 `contract-4.txt`。结果 `reports/runtime/codex-review-20261205T143934Z-r4.qnNTf0/review.json`（SHA-256 `339d931a2e89236895b4b01b973221f92fabc1460ac40489bb849db1e08d8345`）：0 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | 只剩 `key_mac`（没有密文）的空地址 remote 替身可以启用：保存只看密文，出口却把 `key_mac` 算作密钥材料，每次调用都 `insecure_transport` | 成立 | 保存按出口的判据算已存密钥（`capabilities->'key_mac' IS NOT NULL`，JSON null 也算），保留与作废密钥都用它；用例：密文、只剩 `key_mac`、`key_mac` 为 JSON null 三种都 422，删掉密钥后库里不再有密钥材料；JSON null 的 `key_mac` 随地址改变作废 |
| R4-02 | 中 | 基点下 ftp 替身的指纹等于本提交下空地址替身的指纹：升级前对 ftp 替身的确认，条目改为空地址后会被接受，旧结果也会显示 | 不成立 | 生产不注册替身（ADR-036 第 10 条），替身条目的探测在生产里总是以 `fake_unavailable` 失败，入队的旧确认也不会成功，记下的只能是“不可用”，与改正后的空地址替身在生产里的实际状态一致。替身只在测试里应答，测试库每次重建，不跨版本。基点里空地址与 ftp 的版本本来相同，两者在升级后已无法区分：要让这个方向失效，就得改掉空地址替身的版本，违反 `test_egress_probe.py` 钉住 main 版本的约定（升级之前的确认仍然有效） |

修复在 `d179628`。变异 `spec5.json`（3 个）抓到 2 个；“作废时不认 JSON null 的 `key_mac`”没被抓到，补用例 `ec64fd4` 后被抓到（`batch5/mutants.log`，SHA-256 `900a3c87d73efceecbeb25efdb5405940dc642a0faf6c4e8ff456a1c82cd7a3d`；`batch5b/mutants.log`，SHA-256 `eff319ff017c401ed6487e025eeb41b8ddc7417b716df85cece73ce21cd17e0b`）。`ec64fd4` 只加用例，算统一修改的低级问题（测试缺口）。

## 第 5 轮

审核 `2c5264d..d179628`，合同 `contract-5.txt`。结果 `reports/runtime/codex-review-20261205T145136Z-r5.bvkND3/review.json`（SHA-256 `1e6d1dd04c4218b094ccc237473d82cf834777fbd4d40fe0a44ebb76a1f54ca4`）：通过，没有问题。

跟进意见：指纹的 `fingerprint.stored` 按 `capabilities->>'key_mac'` 读，缺这个键与 JSON null 得到同一个指纹；条目只因残留的 null 标记探测失败，再以 `api_key` 空串清掉标记，getAISettings 仍显示清除前的失败结果。记入 README 的已知边界。

回归命令在 `ec64fd4` 上退出码 0，1795 个通过（`regress-r4.log`，SHA-256 `8cd9c6f32d21c5551f01ef0ccf3f666a9a26f7c410ad8fc0144a7e6756492107`）。

## 结论

第 5 轮通过（高、中级 2、4、2、2、0）。最后受审的提交是 `d179628`，之后只有补用例的 `ec64fd4`（低级问题）与本记录、README、`.ai/state.json` 的提交。4c-3b 叠在 4c-3a 上，依次合并。
