# ADR-026 审核记录（分支 agent/authority-main-chain，基于 ADR-025 的分支，PR #10）

规则见 `.claude/skills/codex-review/SKILL.md`。改的是护栏，由人合并。

## 第 1 轮

- 审核的提交：`f8ba41a...44ea0d7`
- 结论：changes_requested；高 1、中 3、低 0；后续待办 1 条（docs/40 第 7 节第 5 条仍允许经 PR 合并人改的授权字段，已一并改正）
- 原始结果：`reports/runtime/codex-review-20261130T075619Z-r1.0Qf9h3/review.json`，SHA-256 `6fc80db8a534080ee54fb21f0d751d25f5424bd803801621ba9c451e4a03ca2b`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | 未配置签名人时不比较分支与 main，main 关掉 merge_to_main 后旧分支仍报告有效 | 成立（当前仓库正是未配置模式） | 工作区、HEAD 与 main 的比较移到两种模式共用的路径 |
| R1-02 | 中 | 核验期间 origin/main 被更新（撤回批准），检查点返回前的复核发现不了 | 成立 | 核验结果带上 main 引用与提交号，检查点返回前再比一次 |
| R1-03 | 中 | 手册里的 `git merge -S` 能快进时不生成合并提交 | 成立 | 写全命令：`--no-ff -S` 与 SSH 签名配置 |
| R1-04 | 中 | G5 回归测试分不出远端核验与本地核验的拒绝 | 成立 | 断言拒绝理由来自 origin/main 的核验 |

没有误报。高、中级条数：4。

## 第 2 轮

- 审核的提交：`f8ba41a...3e0250a`，重点是 `44ea0d7..3e0250a`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 0 条
- 原始结果：`reports/runtime/codex-review-20261130T080314Z-r2.qvxHZ8/review.json`，SHA-256 `b9fcf668b36ef9ccd693cace442180395585f436e45600003fcc7415d5b1be4c`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | 推送可以把原 main 移到第二父链，已撤销的签名密钥借此再获准 | 成立（快进推送只要求旧提交可达） | CI 的 push 事件传入推送前的 main（ZC_PREVIOUS_MAIN），它必须在新 main 的第一父链上；人推送前先 fetch |
| R2-02 | 中 | 检查点只重读原先选中的引用，漏掉运行期间新出现的 origin/main | 成立 | 返回前重新选一次 main，比较引用名与提交号 |
| R2-03 | 中 | 测试分不出 origin/main 与本地 main 的优先级 | 成立 | 本地 main 保留有效授权、只有 origin/main 失效；颠倒优先级的变异被测试抓到 |

没有误报。修复带进来的新问题：R2-02 来自 R1-02。高、中级条数：4、3。

## 第 3 轮

- 审核的提交：`f8ba41a...858feab`，重点是 `3e0250a..858feab`
- 结论：changes_requested；高 2、中 1、低 0；后续待办 1 条（run_gates.py 的说明同步到 ADR-026，已一并改正）
- 原始结果：`reports/runtime/codex-review-20261130T081401Z-r3.eZEKth/review.json`，SHA-256 `f98a5b03d11357045a528783da43e62cae99f5155755902e57cb3451e3c9b531`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | 未配置签名人时跳过推送前 main 的检查，签名人配置被挤到第二父链就退回未配置模式 | 成立（Codex 在 858feab 上复现） | 检查移到两种模式共用的路径；新用例在旧代码上断言失败 |
| R3-02 | 高 | main 的推送共用并发组且会取消，后一次推送取消前一次的授权核验 | 成立（ci.yml 的 concurrency） | main 的每次推送单独跑完，只有 PR 的旧运行可以取消 |
| R3-03 | 中 | 推送核验的正例 previous 等于当前 tip，覆盖不到正常前进 | 成立 | 正例改用严格的第一父祖先 |

没有误报。修复带进来的新问题：R3-01、R3-02 来自 R2-01，R3-03 来自 R2-01 的测试。高、中级条数：4、3、3。

## 第 4 轮

- 审核的提交：`f8ba41a...54cbacd`，重点是 `858feab..54cbacd`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 0 条
- 原始结果：`reports/runtime/codex-review-20261130T081959Z-r4.Uq2HcW/review.json`，SHA-256 `ea530f157916dafe28fda4ec05795142e65b05fe0fdc7189442d7c489c18fa20`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 高 | 推送核验只在那一次 CI 里发现改写；之后的普通核验与再一次推送都接受这段历史 | 成立 | 基准：CI 再取上一次全绿的 main 推送，开发机记下最近一次核验通过的 main；违规不会被后来的提交清除 |
| R4-02 | 中 | 检查点测试没覆盖已有 origin/main 只前进提交号的情况 | 成立 | 加用例 |
| R4-03 | 中 | 让人设为规则集可绕过者，共用账号时代理也会绕过 | 成立（ADR-018 记录共用账号） | 只把与代理分开的身份设为可绕过；共用账号时改授权前临时停用规则集 |

没有误报。修复带进来的新问题：R4-01 来自 R2-01、R3-01，R4-02 来自 R2-02，R4-03 来自第 0 轮的手册改动。高、中级条数：4、3、3、3。第 3、4 轮连续两轮没有减少，按第 5 条停审，对第 4 轮的修复做收口复核。

## 收口复核（停审之后）

- 审核的差异：`54cbacd..d0c6022`（第 4 轮的修复）
- 结论：changes_requested；高 2、中 3、低 0
- 原始结果：`reports/runtime/codex-review-20261130T083021Z-rclosing.McgDX0/review.json`，SHA-256 `6dbb0058ca89984e5c1bba08cd3e7d7236ff1481157f9aa35a82b01cfa212a97`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| C-01 | 高 | CI 只取整条全绿的推送当基准，撤权那次推送因无关门禁失败就不记，之后改写再推普通提交能转绿 | 成立（代码与时序核对） | 未修复，待人决定 |
| C-02 | 高 | 本地基准只在整份报告无违规时写；分支落后时漏记已核验的撤权，之后的改写能让旧分支重新通过 | 成立（代码核对） | 未修复，待人决定 |
| C-03 | 中 | 共享基准文件没有条件更新，并发核验能写回旧值，截断时读到空内容 | 成立 | 未修复，待人决定 |
| C-04 | 中 | `check(rev=...)` 也读本地基准，核验历史提交会被误判为改写 | 成立（Codex 在 d0c6022 上复现） | 未修复，待人决定 |
| C-05 | 中 | 测试里的本地基准掩盖了 CI 参数的回归 | 成立 | 未修复，待人决定 |

**结论**：收口复核没有通过，按第 6 条不合并，记为受阻，等人决定。五条都落在第 4 轮为“第一父链被改写”加的基准上（R2-01 → R3-01 → R4-01 → C-01 至 C-05 一条链）。这个威胁需要有人持有旧签名密钥、又能推送 main；服务端保护（只有人能推送 main、代码托管上撤掉旧密钥）比本机基准更可靠。

## 人的决定（2026-11-30）与收尾

人选择：收回第 4 轮的基准（本机的 `zc-verified-main`、CI 里“上一次全绿的 main”），保留每次推送核对“推送前的 main 在第一父链上”；“之后的推送会掩盖这项违规”记为已知限制，由服务端保护兜底（只有人能推送 main，轮换密钥时在代码托管上同时撤掉旧密钥，main 上授权核验报红时人先处理）；按提交核验不做这项检查（C-04）。R4-02 的测试与 R4-03 的规则集说明保留。再请 Codex 只复核这一处差异一次（超出每个 PR 九次审核的上限，由人授权）。

## 收口复核（人授权的额外一次）

- 审核的差异：`08b7391..823cc83`（收回第 4 轮的基准）
- 结论：pass；高 0、中 0、低 0；后续待办 1 条：CI 里授权核验排在 G0、文件清单与合同检查之后，前面任一步失败就跳过当次推送的第一父链核验；改成前面失败也照样运行（下一个护栏 PR）
- 原始结果：`reports/runtime/codex-review-20261130T130720Z-rclosing.WO25G3/review.json`，SHA-256 `70ad16b77586fff2f58faaa966f6eb2b3502284ab9a1985d5e624b0933a19458`

**结论：收口复核通过。** 受审提交之后只有这份记录与状态文件的提交。

在 `823cc83`、干净工作区上的验证（原始结果不入库）：docs、reference、design 三档与 manifest 全部 PASS；`validation/test_approvals.py`、`test_guardrails.py`、`test_contracts.py` 共 404 个用例通过。

```
12af0326d6bfcf00903fb6bdf0d16788ed42613ac3df1320a5823353e2bcb079  chainn-docs/result.json
fda43f88de3afaecfd74e80329c74d19e17bcdc6697f7f19292625472cbf8b4c  chainn-reference/result.json
7dc543c834fe8c0112479a84ef961ffeb2cd4a450a0863d541df4a85295b3221  chainn-design/result.json
8a5368b135077300dc42a01ea3529854d72c46bc3b8192ac06baa960875c83c9  chainn-manifest/result.json
```

**回顾**：四轮加两次收口复核，高、中级 4、3、3、3、收口 5、再复核 0。和 ADR-023、ADR-025 一样，最后靠收回到不变式、把剩下的一层交给服务端保护才收敛。

# 后续 PR：CI 的授权核验在前面失败时照样运行（分支 agent/ci-authority-always）

## 第 1 轮

- 审核的提交：`a76c470...1719e11`
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261130T131234Z-r1.fAXRnt/review.json`，SHA-256 `80a61b51a4cddbb46816249e3c3d1dbc4ec1a717d65cb7100fa4d974c89c523b`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | 测试只查 ZC_PREVIOUS_MAIN 键在不在，换成 github.sha 也通过 | 成立（变异复现） | 断言精确的值；变异被抓到 |
| R1-02 | 中 | 标准库检查只扫行首的 import，漏掉函数内的导入 | 成立（变异复现） | 用 ast.walk 查各层级；变异被抓到 |

没有误报。高、中级条数：2。

## 第 2 轮

- 审核的提交：`a76c470...778e2bc`，重点是 `1719e11..778e2bc`
- 结论：changes_requested；高 0、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261130T131548Z-r2.qwSlNJ/review.json`，SHA-256 `fcccc9fc40fe9550d6cd4113b09983058e84915b70b0ca68be55260644f56190`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 中 | 授权步骤与 G0 共用作业时限，G0 超时会终止整个作业，`!cancelled()` 拦不住 | 成立 | 授权核验改为独立作业（自己检出完整历史、自己的时限、不依赖规格作业），app 与 db 同时依赖两者 |

没有误报。高、中级条数：2、1。

## 第 3 轮

- 审核的提交：`a76c470...cf16ad6`，重点是 `778e2bc..cf16ad6`
- 结论：changes_requested；高 1、中 1、低 0
- 原始结果：`reports/runtime/codex-review-20261130T131912Z-r3.pMBvJI/review.json`，SHA-256 `ecf91d191318b3099e032e3ed24559a475e67ff55eb30e87738ba35efee3bf98`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | 授权作业没有前置依赖，可以先于 G0 运行，违反 R062 | 成立 | `needs: spec` 加作业级 `if: ${{ always() }}`：G0 先跑，规格作业成败、超时都会运行 |
| R3-02 | 中 | 测试发现不了授权核验只在 PR 运行 | 成立（变异复现） | 断言作业级条件与依赖，步骤不得加条件；三处变异都被抓到 |

没有误报。修复带进来的新问题：R3-01 来自 R2-01。高、中级条数：2、1、2。

## 第 4 轮

- 审核的提交：`a76c470...5b03172`，重点是 `cf16ad6..5b03172`
- 结论：changes_requested；高 0、中 2、低 0
- 原始结果：`reports/runtime/codex-review-20261130T132312Z-r4.qtYfIN/review.json`，SHA-256 `71970491d3db6ebc7fbe7d150eba564d115ede639af1a8f4e1f243122dc7366b`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R4-01 | 中 | `always()` 让被新提交取代的 PR 运行取消不掉，挡住新运行 | 成立 | 条件改为 `github.event_name == 'push' \|\| !cancelled()` |
| R4-02 | 中 | 触发器断言漏了 main 分支与路径过滤 | 成立（变异复现） | 断言 push 的完整配置是 `{'branches': ['main']}`；分支改名、加路径过滤、作业条件改回的三处变异都被抓到 |

没有误报。修复带进来的新问题：R4-01 来自 R3-01。高、中级条数：2、1、2、2。第 3、4 轮连续两轮没有减少，按第 5 条停审，对第 4 轮的修复做收口复核。

## 收口复核（停审之后）

- 审核的差异：`5b03172..2d68fc5`（第 4 轮的修复）
- 结论：pass；高 0、中 0、低 0；后续待办 1 条：给工作流顶层的 concurrency 配置补一条断言，防止误关 PR 的 cancel-in-progress
- 原始结果：`reports/runtime/codex-review-20261130T132647Z-rclosing.aqZHqS/review.json`，SHA-256 `dabd09ec04bb3cb73d7ffabf66302a09a64019c09a2e6f4adda866bd01c1fb52`

**结论：收口复核通过。** 受审提交之后只有这份记录的提交。在 `2d68fc5` 上：405 个用例通过；docs、reference、design 三档与 manifest 全部 PASS。

```
14e749b0d090688b290236a7f2430e301851f677ee6648dabc5143e8185f27fd  ciaa4-docs/result.json
0899ef52ee5fde1cf2e8674d8836fa92b7c5a8c469851b4178f71bba7788cfa9  ciaa4-reference/result.json
c124aaf3a26c21d10658f2bbfddba6927ddb8ae0e0136964ef2b0c78af05a305  ciaa4-design/result.json
6b2b5b1adca1184d6dedaa80c92b1e13395fc2e05d50a5ce61bd9287989985f2  ciaa4-manifest/result.json
```
