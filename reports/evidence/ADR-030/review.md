# ADR-030 审核记录（分支 agent/adr030-budget-host-retirement）

T018 第 2 片的两处合同空白：每日预算的取值，实例撤下的本机模型条目。改的是合同；人 2026-12-01 让代理按自己的建议执行、该合并的合并。规则见 `.claude/skills/codex-review/SKILL.md`，审核强度 xhigh。

## 第 1 轮

- 审核的提交：`ac051c1...520e555`
- 结论：changes_requested；高 1、中 3、低 1；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T162532Z-r1.ufUUcY/review.json`，SHA-256 `ac1310cdb25fe9318f9fac6a0f9942d4780248e397a3d82d29d7d32f081691ee`

| 编号 | 级别 | 问题 | 核实 | 处理（`90b9901`） |
|---|---|---|---|---|
| R1-01 | 高 | 设计原型的预算对话框只查 `>= 0`，存得下 `1000001` 与 `0.295`（显示时还四舍五入）；原型是界面的验收基准（D24） | 成立 | 原型只收 0 到 1,000,000、至多两位小数，否则提示错误、预算不变；重新生成原型文案表；补原型用例（旧写法下失败） |
| R1-02 | 中 | `1000000.00000000001` 按双精度读是 1000000（合法），按十进制精确校验超出上限 | 成立，只出现在合同之外的写法上 | 写明客户端只发不用指数、至多两位小数的字面量（这时两种读法结论相同）；服务端的范围与两位小数都按读出的双精度值判断，不另设按十进制精确解析的请求校验层 |
| R1-03 | 中 | “原样”没有按字段定义：只改名称时放行与核对两句同时适用；`api_key` 没说 | 成立 | 按 `AIProviderWrite` 的字段列出“原样”：同一 id，`name`、`location`、`role`、`provider_type`、`base_url`、`model_name`、`connector_id` 不变，`api_key` 为 null 或不写，`enabled` 为 false；只改名称或要启用都照第 5 条核对 |
| R1-04 | 中 | 撤下的条目仍占 20 条名额，满额时没有换新模型的路径 | 成立 | “代价”写明路径：把一条只被运行记录引用的撤下条目改成配置里的另一条本机模型（照第 5 条核对），旧运行记录跟着指向改后的条目、各自的 `model_version` 不变；被嵌入档案引用的不能改也不能删 |
| R1-05 | 低 | 引用的审核记录在 main 上只有第 1 片 | 成立 | 改为引用分支 `agent/t018-ai-settings` 的提交 `a218d69` 与收口复核原始结果的 SHA-256 |

另外按原型（第 3 级事实来源）把单位写明为美元。变异检验：去掉数据库的两位小数约束、去掉上限、去掉 OpenAPI 的 `maximum`、原型恢复旧校验，都被抓到。高、中级条数：4。

## 第 2 轮

- 审核的提交：`ac051c1...e10848d`，重点是 `520e555..e10848d`
- 结论：changes_requested；高 2、中 4、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T163948Z-r2.GIWdf7/review.json`，SHA-256 `96591cd70b8c5aa87def405641dc6d937df959a9c3d651367c8762e6f7b786ff`

| 编号 | 级别 | 问题 | 核实 | 处理（`17b273f`） |
|---|---|---|---|---|
| R2-01 | 高 | 被嵌入档案引用、仍启用的撤下条目，一句要求停用、一句说“不能改” | 成立：“不能改”写宽了，第 2 片只禁止改模型身份 | 写明被引用的条目不能改的是六项模型身份（409），名称与启停可以改；测试一节列出这组验收 |
| R2-02 | 高 | 工作区认不出哪一条被撤下 | 部分成立：第 2 片的 422 已用 `body.providers.<序号>` 指出那一条（现有用例覆盖），但 ADR 没写；设置页的提示不归本 ADR | ADR 写明 422 指出条目的路径；设置页怎么标出撤下的条目归 T029（ADR-024 让它认领模型设置界面），由它开工前补进原型 |
| R2-03 | 中 | 满额时把旧条目改成别的模型，旧运行记录对不上当时的模型 | 成立 | 不再给这条路：被运行记录或嵌入档案引用的条目都不能改模型身份，要换模型就新加；名额满的情形记进“代价”，腾出名额的办法归 T029 |
| R2-04 | 中 | 原型把未设置的预算显示成 $0.00，设过以后清不掉 | 成立 | 原型留空存为 null、显示“未设置”；用例覆盖清空后重新打开仍为空 |
| R2-05 | 中 | 数字输入框默认步长为 1，按回车保存 0.29 被浏览器拦下 | 成立 | 预算改用文本输入，格式全由校验函数判断；用例按回车保存 0.29（改回数字输入框的变异被抓到） |
| R2-06 | 中 | 记录里没有四档验证的证据 | 成立 | 见下 |

验证（提交 `17b273fbab24a73aeda5f32ae372e605c0ba9fc3`，工作区干净，开发虚拟机 Linux，PostgreSQL 17.12 容器 `tv-pg17`；日志在 `reports/runtime/adr030-verify-17b273f/`）：

| 命令 | 退出码 | 结果 | 日志 SHA-256 |
|---|---|---|---|
| `verify.py --profile docs` | 0 | PASS，537 通过，0 失败，0 跳过 | `53d9a4d7234c3390c2565613290823f9be311d4eb653865c4798b9d7e4722444` |
| `verify.py --profile reference` | 0 | PASS，364 通过，0 跳过 | `5a5d0cba6db6d9a1e30e565cd3dbf386f1b494c14317bdd1024ac86125efb14f` |
| `verify.py --profile design` | 0 | PASS，50 通过，0 跳过 | `ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `verify.py --profile db` | 0 | PASS，30 通过，0 跳过 | `6508a38d27c5e1de3e19c495f7630a2767bdfd35c092c6bf691bd9d7b3e436e0` |
| `verify.py --profile prototype` | 0 | PASS，38 通过，0 跳过 | `02b739ecd4dd93aacf4d3a285da572311ca7cb70fec1ccd4ddaf9bd6f9744b71` |
| `verify.py --profile manifest` | 0 | PASS，286 个文件 | `7b6a6e0a09e1f345c3a67ab301cae11daff8a5b84ccb0a38aeed547ad3957414` |
| `gen_docs.py --check` | 0 | 文档与合同一致 | |
| `check_contract_adr.py --base origin/main` | 0 | 合同改动都有 ADR | |

高、中级条数：4、6。

## 第 3 轮

- 审核的提交：`ac051c1...c134b32`，重点是 `e10848d..c134b32`
- 结论：changes_requested；高 0、中 3、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T165745Z-r3.UWBKqq/review.json`，SHA-256 `03522b1a24e4ee3ee29eba976c058ce2d30c40a7d91dbefbf992260f39a6c8e7`

| 编号 | 级别 | 问题 | 核实 | 处理（`93bc966`） |
|---|---|---|---|---|
| R3-01 | 中 | 被引用的撤下条目改成名单外的模型时，409 与 422 同时适用 | 成立 | 写明判定顺序：先按字段规则与第 5 条核对（422），都合规后再查被引用条目的模型身份（409），与第 2 片的实现一致；验收改为“改成名单里另一条本机模型返回 409”，只改名称或要启用返回 422 |
| R3-02 | 中 | 没说请求里不写 `connector_id` 是否等于 null | 成立（合同示例里的 host 条目就没写） | 请求里不写的可选字段按 null 比较；验收覆盖不写与写 null 两种 |
| R3-03 | 中 | 没有“实例撤下、工作区什么都没改”时出口的验收 | 成立 | 补一条归 T018 出口的验收：端点照样可达、条目仍启用、路由不变，再次调用时端点新增零次，多一条失败的 `ai_runs` |

验证（提交 `93bc96641385ba4307109650d1bff5ef9d3a763d`，同上环境，日志在 `reports/runtime/adr030-verify-93bc966/`）：docs 537、reference 364、design 50、db 30、prototype 38 个用例通过，manifest 286 个文件，退出码都是 0，没有跳过；`check_contract_adr.py` 通过。高、中级条数：4、6、3。

## 第 4 轮

- 审核的提交：`ac051c1...333987b`，重点是 `c134b32..333987b`
- 结论：changes_requested；高 0、中 3、低 1；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T170844Z-r4.5U34Q0/review.json`，SHA-256 `e219291821c8939babcd3b3e1c8189256b84472514c115faada8764da9032e77`

| 编号 | 级别 | 问题 | 核实 | 处理（`48a6074`） |
|---|---|---|---|---|
| R4-01 | 中 | 数据库约束看不到 float8 绑定时的舍入（`0.30000000000000004` 转 numeric 是 0.3），ADR 却说“不会被悄悄舍入” | 成立 | 写明约束只是兜底，服务端在绑定前按双精度判断、以十进制数绑定；给第 2 片补验收：`0.3` 读回 0.3，`0.30000000000000004` 返回 422、已有预算不变 |
| R4-02 | 中 | 第 3 轮记录说“422 先于 409 与第 2 片的实现一致”，其实第 2 片先查 409、后查路由的 422 | 成立：第 3 轮那句核实不准确，在此更正 | ADR 的判定顺序写明含路由槽位；第 2 片按 ADR 改实现；补“同时改模型身份与路由非法”的组合验收：先 422（路由），只修正路由后 409，两次都不改动已存设置 |
| R4-03 | 中 | 出口验收区分不了“撤下模型”与“撤下地址” | 成立 | 同一端点地址上配 A、B 两个模型，只撤下 A：A 新增零次并记失败，B 照样到达 |
| R4-04 | 低 | `93bc966` 的验证摘要缺日志哈希 | 成立 | 补在下面 |

`93bc966` 的验证日志（`reports/runtime/adr030-verify-93bc966/`）SHA-256：docs `53d9a4d7…2444`、reference `5a5d0cba…b14f`、design `ef78be03…aac7`、db `6508a38d…36e0`、prototype `02b739ec…4b71`、manifest `7b6a6e0a…7414`（与 `17b273f` 的相同：两次提交之间 validation 与合同没有变化，日志不带时间戳）。

验证（提交 `48a60747e0e71592bdd2f8fa547b6388a32381d8`，日志在 `reports/runtime/adr030-verify-48a6074/`）：

| 命令 | 退出码 | 结果 | 日志 SHA-256 |
|---|---|---|---|
| `verify.py --profile docs` | 0 | PASS，537 通过，0 跳过 | `53d9a4d7234c3390c2565613290823f9be311d4eb653865c4798b9d7e4722444` |
| `verify.py --profile reference` | 0 | PASS，364 通过，0 跳过 | `5a5d0cba6db6d9a1e30e565cd3dbf386f1b494c14317bdd1024ac86125efb14f` |
| `verify.py --profile design` | 0 | PASS，50 通过，0 跳过 | `ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7` |
| `verify.py --profile db` | 0 | PASS，30 通过，0 跳过 | `6508a38d27c5e1de3e19c495f7630a2767bdfd35c092c6bf691bd9d7b3e436e0` |
| `verify.py --profile prototype` | 0 | PASS，38 通过，0 跳过 | `02b739ecd4dd93aacf4d3a285da572311ca7cb70fec1ccd4ddaf9bd6f9744b71` |
| `verify.py --profile manifest` | 0 | PASS，286 个文件 | `7b6a6e0a09e1f345c3a67ab301cae11daff8a5b84ccb0a38aeed547ad3957414` |
| `check_contract_adr.py --base origin/main` | 0 | 通过 | `6cf895d7f125d15103445a016996b4a6fb0b2fc4bb1ab01ca2e47978f413135b` |

高、中级条数：4、6、3、3。

## 第 5 轮

- 审核的提交：`ac051c1...790341c`，重点是 `333987b..790341c`
- 结论：changes_requested；高 0、中 3、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261201T171926Z-r5.4UinOp/review.json`，SHA-256 `7bce2f508f3ff45a38125aeec4fef10e57ee1d7bd30bbd6830ccbf14417476f0`

| 编号 | 级别 | 问题 | 核实 | 处理（`b8b5a32`） |
|---|---|---|---|---|
| R5-01 | 中 | 同一个 id 从 host 改成 remote 时，没说按请求里的位置还是已存的位置选校验规则 | 成立 | 按请求里的 `location` 选规则；“写入 host 条目”指请求里是 host、又不是原样带上已存条目的那些；补验收：撤下的 host 条目改成合法的 remote，有运行记录引用的 409，没有引用的成功 |
| R5-02 | 中 | 预算接口的验收值区分不出错误的精度判断（乘 100 判整、按十进制字面量判断） | 成立 | 补验收：经接口存 0.29 读回 0.29；原样发送字面量 `1000000.00000000001` 读回 1000000 |
| R5-03 | 中 | 验证表的哈希是 `verify.py` 打印的摘要，追不到原始日志 | 成立 | 下表改记每档的 `result.json` 与 pytest 日志 |

后续待办（已一并处理）：请求里不带 id 的条目，第 2 片会按“各写入字段都相同”认领已存条目（为重发设计）；ADR 的“原样”写明这种对应关系。

高、中级条数：4、6、3、3、3。第 4、5 轮连续两轮没有减少，按规则不再加轮，对第 5 轮之后的修复做收口复核。

验证（提交 `b8b5a3289fbd8c8fb60999094a00956d06f6d0ca`，工作区干净，开发虚拟机 Linux，Python 3.12.14，PostgreSQL 17.12 容器 `tv-pg17`；各档退出码都是 0、状态 PASS、没有跳过）：

| 档 | 用例 | `result.json` 的 SHA-256 | pytest 日志 |
|---|---|---|---|
| docs | 537 | `reports/runtime/20261201T172518-docs/result.json` `a87240da8cf87d26e4189f21c4ef365403cffb6f78a66920d55ac00a462c239a` | `pytest-docs.log` `30310c0a33a73be007f0e30b72da15f86a6d41873fe8015cfb479bdef48100f4` |
| reference | 364 | `reports/runtime/20261201T172548-reference/result.json` `0e24ab4956418eff81081213f95b78b8ace6066ba310aa33ef368baad2cfd59b` | `pytest-reference.log` `fd21c304b54007735f553713febfcd004852be5c2f7d084a3ed0bc75e5623982` |
| design | 50 | `reports/runtime/20261201T172557-design/result.json` `5b36db4f5eba14bcfa9b9aea21580c7c4c15ce4b8f2c5a70daca30aa6bceecf9` | `pytest-design.log` `46e40c4aa685aabf039937bae986ba0f4f4e33b06dcc97ea9ab1610192572116` |
| db | 30 | `reports/runtime/20261201T172557-db/result.json` `5f085c89bf96b8edf49739388df009c32d5a93d7f6383e7febc97c232f3320c5` | `pytest-db.log` `7fc77236eae61a2742e27939d5db67cfb5d917a3e256108fcb2fe22ef3947cba` |
| prototype | 38 | `reports/runtime/20261201T172559-prototype/result.json` `1d9d2f166f7cbb54f251b6091fdc488f754d2c7bd08b3645b5ec04f48e49cd7e` | `pytest-prototype.log` `a996aee2d351c9bb8e7196c1101ee12daed009625f94b22487bc7c7a7c09909d` |
| manifest | 286 个文件 | `reports/runtime/20261201T173031-manifest/result.json` `e5fdc6d96f5fd3e24a9368ea2e4d05a9ba98329bc200bdbc29f49a55afdb1493` | （不跑 pytest） |

`check_contract_adr.py --base origin/main` 退出码 0。之前几轮表里的哈希是 `verify.py` 打印的摘要，不是原始日志；那几轮的原始目录还在 `reports/runtime/` 下（按时间戳），以这一版为准。

## 收口复核

- 审核的差异：`790341c..b7c5241`（第 5 轮的修复与记录）
- 结论：changes_requested；高 0、中 2；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T173059Z-rclosing.rU37vV/review.json`，SHA-256 `d1798e954e7f46eed545ae8706a77f003078f152ececd0dfc4629618889088c5`

| 编号 | 级别 | 问题 | 核实 | 处理（`5fcb6c1`，未经复核） |
|---|---|---|---|---|
| C-01 | 中 | 不带 id 的重发可能对应到几条字段完全相同的已存条目，没说选哪条 | 成立 | 写明第 2 片的对应顺序：带 id 的先占住各自的条目，不带 id 的按请求先后对应到还没被占用、写入字段相同的已存条目中 `(created_at, id)` 最早的一条，每条至多对应一次；补 A、B 两条相同撤下条目的验收 |
| C-02 | 中 | 同一个 id 改成启用的 remote 可以成功，“代价”与 docs/12 却说下次保存必须先停用撤下的条目 | 成立 | “必须停用”限定为这次保存还要留着这条撤下的 host 条目；“代价”、docs/12、docs/29 同步；转换验收写明 remote 条目 `enabled=true` |

验证（提交 `5fcb6c11a0bc39d958f5563d9b62f216113cdf5a`，同上环境；各档退出码 0、PASS、没有跳过）：

| 档 | 用例 | `result.json` 的 SHA-256 | pytest 日志 |
|---|---|---|---|
| docs | 537 | `reports/runtime/20261201T173644-docs/result.json` `2e37a8238edf83deedcde073557331c2a69e1d8a0e4bbddc71ba0bf2e18be398` | `pytest-docs.log` `dfedcd0dd58a715f903bb0b70494f27c4a50b007c26065f23320379f73e7e025` |
| reference | 364 | `reports/runtime/20261201T173715-reference/result.json` `e308e4061c3491c2bf9a5f67f977231ea057907d90fc8aa214b8c888c129befe` | `pytest-reference.log` `02b413b8a1ffb226b3166658dc251a3af04664e82168bf4f08487ca77aeaacc0` |
| design | 50 | `reports/runtime/20261201T173723-design/result.json` `8200d71af98c8a8e8e3d39acee267f1df4fcbb5031165d2fb0e5304be7ad3ab3` | `pytest-design.log` `64620d6323e9ad05d54c9d9dfdbd8b63b13f26422bba5803058c5bdca0d76b8c` |
| db | 30 | `reports/runtime/20261201T173724-db/result.json` `53d8caf9edbb1e534109b45782707bff9bc19d39e1c936f6a75b59dbc2b54c7b` | `pytest-db.log` `51a6585d74352765f63b195ebaeab26fc623ca9ac0055632ab993ff3740d254f` |
| prototype | 38 | `reports/runtime/20261201T173726-prototype/result.json` `b1d6d81413cf625ace80f761068744dc11caec962457fa385883cdce1319ce8a` | `pytest-prototype.log` `5a617d39d896636fc0d78212102bd2734c476abd0922febf87e213a6d2a6ad4e` |
| manifest | 286 个文件 | `reports/runtime/20261201T174156-manifest/result.json` `6474f43594cdb72c57767f3bb588da9282a9e7d7952905eae39c0f89b704879a` | （不跑 pytest） |

**结论：收口复核未通过（中 2），按规则这个 PR 不合并，记为 BLOCKED，等人决定：授权再做一次收口复核（只审 `b7c5241..` 的修复），或者直接合并。** 两条意见都落在第 5 轮新补的文字上，已按建议修好，判定规则本身没有再变。高、中级条数：第 1–5 轮 4、6、3、3、3，收口复核 2。

## 收口复核的再复核：通过（人 2026-12-01 授权）

人选择“授权再做一次收口复核，通过后由代理合并”。

- 审核的差异：`b7c5241..6f0d199`（C-01、C-02 的修复与记录；之后合入 main 的 `be30d58` 不在审核范围内）
- 结论：pass；高 0、中 0、低 0；没有后续待办
- 原始结果：`reports/runtime/codex-review-20261201T184144Z-rclosing.hmdLPf/review.json`，SHA-256 `d0442915ac088d2b523d5b6ea28d00ab784fa2f281d26bf495fe674808dc2588`

**收口复核通过，受审的提交是 `6f0d199`。** 之后只有合入 main（`be30d58`）与这份记录。合并前的完整验证结果写进 PR。
