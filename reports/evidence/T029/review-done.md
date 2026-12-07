# T029 收尾：验收对照、合并经过、任务表与状态，审核记录

Codex（GPT-6.2-Astra，只读，effort high：收尾只改证据、状态与任务表，不改产品代码）审核收尾分支 `agent/t029-done` 相对 `13f52c0`（T029 全部代码，与 #95 合并前的头 `b0f1a5d` 内容相同）的改动。合同每轮相同，原文在开发虚拟机的 `reports/runtime/t029-done/contract.txt`：README 的“验收对照”与“合并”、任务表 T029 改为 done、state.json 把当前任务改为 T053；本分支合进 T061 的跟进（#96）与最新 main（#95）；验收：对照里的每个用例存在并证明所对应的那条，证明不了的写成边界，合并经过与 Git 历史一致，state.json 与任务表一致。从第 2 轮起另附上一轮之后的修复提交范围。原始结果在开发虚拟机的 `reports/runtime/`（不入库），下面给出路径与 SHA-256。

高、中级问题数：5、3、3、2、3、2、1、0。第 8 轮通过（上限 8 轮），没有到停审条件。

## 第 1 轮：1 高 4 中

`reports/runtime/codex-review-20261207T184516Z-r1.D1Xt86/review.json`（SHA-256 `f53896796692d4d754e01c6d3a31bd634844fbf03a37f27563d1e3f34732cef4`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`bf78048`） |
|---|---|---|---|---|
| R1-01 | 高 | 缺少全部分片合并后 main 门禁通过的证据 | 成立 | 验收一节改引 `13f52c0`（T029 全部代码）上通过的门禁，附日志、gates.json 与 SHA-256，不再说 main 上跑过 |
| R1-02 | 中 | 合并清单遗漏 #48，最后几项无法追溯 | 成立 | 补上 #48（ADR-036） |
| R1-03 | 中 | 替身一行没覆盖“下游开发测试不调真实模型” | 成立 | 写明真实模型的测试只在 tests/evaluation、未授权时在第一个用例前停下，T053 的例外，没有网络层封锁记为边界 |
| R1-04 | 中 | G5 授权一行只引了授权判定函数的用例 | 成立 | 改引门禁执行器的用例（validation/test_approvals.py）与 pytest 入口的停止 |
| R1-05 | 中 | 费用未知一行把预留上限的断言当成实际费用的证据 | 成立 | 先列断言实际费用为 null 的用例，预留的用例只说明预留 |

## 第 2 轮：3 中

`reports/runtime/codex-review-20261207T185011Z-r2.vkWDJX/review.json`（SHA-256 `7cf4406ebb07f2367364aef8806383e9d4bd3aab6114461924de9475bd5adc5b`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`18a2f46`） |
|---|---|---|---|---|
| R2-01 | 中 | 状态把 5e-2 与 T061 跟进写成已合并 | 成立 | 改为二者排在 #95 之后、各自以最新 main 为基础合并 |
| R2-02 | 中 | “全部通过”没给 G0 的结果 | 成立 | 结果表加上 G0（docs、reference、design） |
| R2-03 | 中 | 直接跑 pytest 的用例没有触及计费授权判定 | 成立 | 写明直接入口是分步验证的，缺的端到端用例记为边界 |

## 第 3 轮：1 高 2 中

`reports/runtime/codex-review-20261207T185642Z-r3.xAQSfh/review.json`（SHA-256 `6f734fe5f0597a8c7ead9e834f3ab925513f924f410427f5022547188d1dea7a`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`9abdf67`） |
|---|---|---|---|---|
| R3-01 | 高 | 收尾提交还不满足合并顺序与最终验证 | 成立 | 合进 T061 跟进与 main（#94）；最终的全套检查写进收尾 PR |
| R3-02 | 中 | 门禁结果引了错误的 main 基线 | 成立 | 按实际写：`13f52c0` 与 #95 的头 `b0f1a5d` 内容相同 |
| R3-03 | 中 | 合并清单漏了 5e-2 的 PR 号 | 成立 | 5e-2 写为 #95；state.json 改指 README 的清单 |

## 第 4 轮：2 中 1 低

`reports/runtime/codex-review-20261207T185949Z-r4.fwQNiS/review.json`（SHA-256 `b32a1bd6e3cd67fb1364fdcc300f08b05bd357f675a0db85301a2720ce7ded9c`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`2d37e58`） |
|---|---|---|---|---|
| R4-01 | 中 | T061 跟进的 181 个 G4 用例没有运行记录 | 成立 | 引 `2d31fc6` 上的全套运行：日志、gates.json 路径与 SHA-256 |
| R4-02 | 中 | “每个 PR 先合并当时的 main”与 #48 的历史不符 | 成立 | 按组写各 PR 合并前跑过的检查：#48 没有包含 main；#83 头上只跑 manifest 与 docs、全套在 `02f4597`；#84 至 #95 跑在 X、与 Y 内容相同 |
| R4-03 | 低 | 基线任务表里 T029 的状态写错 | 成立 | 改正 |

## 第 5 轮：3 中

`reports/runtime/codex-review-20261207T190354Z-r5.VNKiQF/review.json`（SHA-256 `a4430edb0b0f3ad2e00e7a08018b75557351b561048ae20096e7603807ad5956`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`3c67178`） |
|---|---|---|---|---|
| R5-01 | 中 | 第 5 片两处记录的门禁运行顺序相反 | 成立 | 第 5 片的概述改指“合并”一节 |
| R5-02 | 中 | #48 的条目漏了合并前跑过的检查 | 成立 | 写明描述里记的 `02095ef` 上的全套运行，头 `332729d` 没有本地运行记录 |
| R5-03 | 中 | max_cost 一行漏了按配置价格估算的前提 | 成立 | 写明用例证明的（每次发送前按条目价格核对）与证明不了的（实际收费超过确认的数额，ADR-036 第 3 条） |

之后合进 main（#95，`0f3a59d`），`c6dccc0` 记下 #95 已合并、T061 的跟进是 #96。

## 第 6 轮：2 中

`reports/runtime/codex-review-20261207T191911Z-r6.MuUC61/review.json`（SHA-256 `14edc65ef454a36dfe64e438ba6ca6d082a96fcae34fa32851266578abe67432`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`6c42b65`） |
|---|---|---|---|---|
| R6-01 | 中 | 待合并的 #96 与已合并的 #84–#95 写在一起 | 成立 | 分开写：#96 同样检查过（X `2d31fc6`、Y `f7157b5`），GitHub Actions 故障、CI 没有触发，还没合并 |
| R6-02 | 中 | #83 的 CI 写成了“全部门禁” | 成立 | 写明 CI 跑 G0 至 G4 与 G6，G5 要人签名的计费授权 |

## 第 7 轮：1 中

`reports/runtime/codex-review-20261207T195509Z-r7.QOcMb2/review.json`（SHA-256 `53bae29d432c2d8b658e8335e97c2a78713482056aacc826f9daf44c15cbd60b`）。

| 编号 | 级别 | 问题 | 核实 | 处理（`9060cd2`） |
|---|---|---|---|---|
| R7-01 | 中 | 恢复指引允许收尾 PR 先于 #96 合并 | 成立 | state.json 写明：#96 的 CI 通过并合进 main 之后，把最新 main 合进收尾、在合并后的提交上重跑全套检查，命令、退出码与提交号写进收尾 PR 的描述 |

## 第 8 轮：通过（1 低）

`reports/runtime/codex-review-20261207T195900Z-r8.HhHfaP/review.json`（SHA-256 `db3c6579e7af7aa1f1646e087195ee1d38c5b87afc5873d1c472d5b03610d41b`）。

| 编号 | 级别 | 问题 | 核实 | 处理（本记录所在的提交） |
|---|---|---|---|---|
| R8-01 | 低 | G5 一行把“地址格式错误”写成“缺地址” | 成立 | 改为地址格式错误；缺地址由 `refusal` 的 `test_refusal_says_what_is_missing_and_never_quotes_a_value` 在函数层验证 |

## 第 8 轮之后的收口复核

第 8 轮通过以后，本分支又有两个据实更新的提交：`ed182eb`（#96 合并之后，README 的“合并”一节与 state.json）与 `dc4b2ed`（#98 合并、T053 第 2、3 片审核通过之后的 state.json）。它们不在 merge-pr 第 2 步允许的三种提交里，所以对 `9060cd2` 之后的非合并提交做了收口复核（合同在开发虚拟机的 `reports/runtime/t029-done/contract-closing.txt`，合并 main 带进来的改动不在范围内）。

| 复核 | 结果 | 问题与处理 |
|---|---|---|
| 收口复核（`9060cd2..dc4b2ed`，只看非合并提交） | `reports/runtime/codex-review-20261207T224604Z-rclosing.YtMWZ9/review.json`（SHA-256 `d8832a4438248caaa0b1b5146086de67ce62c68c0d89ea816baccdfeafd4b8c1`）：1 中 | C-01：state.json 把 T053 标为 in_progress，任务表还是 planned。`628a0ca` 把任务表里的 T053 改为 in_progress（ADR-014 的取值，进行中的任务 1 个，不超过并行上限 2），`validation/test_contracts.py` 183 passed |
| 复核 1（`dc4b2ed..628a0ca`） | `reports/runtime/codex-review-20261207T224810Z-rclosing.keFyaE/review.json`（SHA-256 `b33286644d30772f29db13ed7f2973369e231979e750477c0172cc66921bd383`）：通过 | 没有问题 |
