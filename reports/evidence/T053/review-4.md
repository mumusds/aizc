# T053 第 4 片：设置页路由表的端到端用例与验收对照，审核记录

Codex（GPT-6.2-Astra，只读，effort high：只改测试与证据，不改产品代码）审核本片。分支 `agent/t053-routing-page`。第 1、2 轮审相对 `cb4847e`（第 1 片合并后的 main）的改动；第 3 轮之前合并了 main `156569a`（第 2 片 #99），之后审相对它的改动。审核合同在 `reports/runtime/t053-4/contract.txt`（各轮之前的版本存为 `contract-r1.txt` 至 `contract-r3.txt` 与 `contract-closing1.txt`）。原始结果复制在 `reports/runtime/t053-4/raw/`，变异脚本与日志在 `reports/runtime/t053-4/mutants/`，都在开发虚拟机上，不入库。

本片改动：
- `tests/e2e/routing.spec.ts`（新文件）：真实浏览器连真实接口。专属账号 `routing` 打开模型设置页：路由表标题、两个槽位的名称与选择框都可见；公开槽位的选项依次为“不使用”与云端替身条目，私有槽位只有“不使用”（云端模型不接收私有内容，docs/12 第 4 节）；选了云端条目，PUT 返回 200、回应里是这条条目，状态区“路由已更新”可见；重新载入后接口读回、页面仍选着它。
- `tests/e2e/accounts.ts`、`tests/e2e/backend.py`：多一个 `routing` 账号，归入 MODELED（AI 开启、允许远端、有一条远端替身条目）。
- `reports/evidence/T053/README.md`（新文件）：T053 的分片、验收对照与已知边界。

修复之前三种引擎都通过：`t053-4-e2e-1.log`（`5fb2910`，SHA-256 `850fda51053d1ef1cca70c764082477d0368aeb56f6c434225bff6c568195dfa`）。

## 第 1 轮

审核 `cb4847e..5fb2910`。结果 `raw/codex-review-20261207T221755Z-r1.kNNa6w.json`（SHA-256 `b66b8afcb9c27d741d61f36f8a4e47f8ec46ba1207b53c8f87faad90df996a75`）：1 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`6d2876d`） |
|---|---|---|---|---|
| F1 | 中 | 选择框被样式隐藏时测试仍通过 | 成立 | `shows()` 先断言选择框可见 |

修复后三种引擎 3 passed（`t053-4-e2e-2.log`，SHA-256 `ad35606452dd0769cc25bdfc16073ab3cb3d47ada0387fd36367d65ed5d3c8bc`）。变异（`mutants/run1.log`，`6d2876d`，Chromium，SHA-256 `4e87556958afb3356dfd37a1c47383e42e93cd21c39ca844abe05f5050f62fe4`）：私有槽位也列云端条目、选了不保存、保存后不显示选中、不按位置过滤条目、私有槽位的选择框隐藏，5 个全部被抓到。

## 第 2 轮

审核 `cb4847e..6d2876d`。结果 `raw/codex-review-20261207T224652Z-r2.3K8fNe.json`（SHA-256 `37e3b356bec7044c29ecedee28e92ef63bd7a8f34382dfd42adf5c6b352b9e31`）：2 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`4920202`） |
|---|---|---|---|---|
| F2 | 中 | 槽位名称被隐藏时测试仍通过 | 成立 | 由选择框的 id 找到它的 `label[for]`，断言可见、文字就是槽位名称 |
| F3 | 中 | 保存提示的文字被隐藏时状态区断言仍通过 | 成立 | 在状态区里按文字找到“路由已更新”，断言可见 |

修复后三种引擎 3 passed（`t053-4-e2e-3.log`，SHA-256 `6cbb8909649d96e5d9f577700dea7a51842fec9fb05c3ce4acc3f214b631088e`）。变异（`mutants/run2.log`，`4920202`，SHA-256 `3ce2ffc635d6f70c0cc80fbdb70494afc88b6237d7c278a748e4cb86c7513312`）：第 1 轮的 5 个加上槽位名称的 label 隐藏、toast 文字隐藏，7 个全部被抓到。

## 第 3 轮

合并 main `156569a` 并加上验收对照之后，审核 `156569a..552a7c0`。结果 `raw/codex-review-20261207T231636Z-r3.mmdzT6.json`（SHA-256 `a771776d64abeb5468708a3ab3e826381955942f61537f5229a4f86275f5616e`）：3 中，都在验收对照里。

| 编号 | 级别 | 问题 | 核实 | 处理（`2fb3d1e`） |
|---|---|---|---|---|
| R3-01 | 中 | 把还没跑的最终门禁写成已通过 | 成立 | 分开已有的运行与待跑的门禁（收口复核中再改，见下） |
| R3-02 | 中 | 重排的证据停在策略与槽位，没有真实模型执行 | 成立 | 嵌入与重排分两行：路由与出口；请求真的发到本机（`test_egress_settlement.py` 的 `/v1/rerank` 与 `/v1/embeddings`）。写明部署模板里没有重排服务、真实的重排模型没有执行过，列入已知边界 |
| R3-03 | 中 | 已知边界漏掉实例开关首次写入与权重放置失败 | 成立 | 补上第 1 片取舍 5b（`review-1.md` R1-02）与第 3 片的暂存目录 |

## 停审与收口复核

高、中级问题数依次为 1、2、3：第 3 轮不少于第 2 轮、第 2 轮不少于第 1 轮，按 codex-review 的停审规则不再开新一轮，对第 3 轮的修复差异做收口复核。

| 复核 | 范围 | 结果 | 问题与处理 |
|---|---|---|---|
| 收口复核 | `552a7c0..2fb3d1e` | `raw/codex-review-20261207T231937Z-rclosing.PRaTjQ.json`（SHA-256 `278ae28b435a99a459bcabe2618ff452a47cbded30d265007064c6a315dcda63`）：2 中 | C-01：把门禁结果回填进 README 会改变验证过的提交；C-02：引用的端到端日志没有 SHA-256。`cfada86`：门禁结果写在 PR 描述里、合并绑定那个提交，README 不回填；补上那次运行的命令、退出码与日志的 SHA-256 |
| 复核 1 | `2fb3d1e..cfada86` | `raw/codex-review-20261207T232130Z-rclosing.izXQYt.json`（SHA-256 `8970ea5cb0c1c7145ef12878dc9f2e18d81db7d4f4eebd330dfadfb5d872813b`）：通过 | 跟进意见：在包含四片与收尾记录的最终候选提交上跑全套门禁，结果写进 PR 描述，用 `--match-head-commit` 绑定，按此执行 |
| 复核 2 | `cfada86..d213570`，只看非合并提交 `bd482bd`（本记录）与 `d213570`（任务表 T053 改为 done、T002 改为 in_progress，state.json 同步） | `raw/codex-review-20261208T000255Z-rclosing.guebuX.json`（SHA-256 `1db9e6779c3f36dce53c6220e51f0d057c74fce74f6c146474ce5fe6c62c7cc1`）：通过 | 跟进意见同上，按此执行 |
