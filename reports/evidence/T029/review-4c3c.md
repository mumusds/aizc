# T029 第 4 片（第 3 子片第 3 部分最后一块，4c-3c）审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh）审核 `cfd1431...HEAD`（4c-3b 的最后一个提交）。审核合同 `reports/runtime/t029-4c3c-mutants/contract-<轮>.txt`，含拆分、本块的取舍、ADR-036 第 7 条与它的验收（名额）原文；每轮按实现更新本块的说明。从第 2 轮起，焦点只写“上一轮之后的修复提交是哪几个”。

本块的改动（ADR-036 第 7 条，运行不再锁住条目）：
- `backend/app/api/ai_settings.py`：
  - 改模型身份的 409 只看嵌入档案：被档案引用的条目不能改成别的模型，只被运行引用的可以。对要改身份的条目按 id 顺序 `FOR UPDATE` 的锁保留，等正在加档案的事务（它的外键检查持有 `FOR KEY SHARE`）。
  - 删除条目不再查 `ai_runs`、不再先锁条目：直接删除，被档案引用时外键拒绝，转成 409；只被运行引用的删掉，运行留着，`provider_config_id` 由外键（`ON DELETE SET NULL (provider_config_id)`）置为 null，运行靠 `result.model` 说明当时的模型。
  - 模块说明与 `provider_in_use` 的文案只说嵌入档案（`backend/app/errors.py` 的默认文案同改），错误码不变。
- `backend/app/ai/egress.py` 的模块说明：运行不再挡住条目；改身份或删除等正在记录的这条运行提交后照常进行。
- 测试：
  - `tests/security/test_ai_settings_api.py`：以前用一条运行挡住条目的用例改用嵌入档案；参数化的改身份用例：档案 409，运行 200 且条目变成请求里的模型；删除用例：只被运行引用的条目被删、运行留着且条目为 null。
  - `tests/security/test_egress_settlement.py`：ADR-036 验收的“名额”。注册了替身的应用里经 setAISettings 存 20 个 remote 替身条目，各经出口调用一次；再加一个 422（`body.providers`）；删掉一个、加一个新模型，保存成功，新条目经出口调用成功，它的运行记着新模型名；被删条目的运行留着、条目为 null、`result.model` 是它当时的身份；当日已花不变；只被运行引用的条目改模型名成功，读回是新名，它的运行仍指向它、记着旧名；被档案引用的条目删除或改模型都 409，设置不变。

取舍：删除不再先锁条目。删除本身要等出口记录运行时持有的 `FOR KEY SHARE`；删除提交之后才记录的运行，在出口锁条目那一步就找不到条目。

审核之前：变异 `spec1.json`（3 个，在 `52716e6` 上跑）全部被抓到（`batch1/mutants.log`，SHA-256 `0b4e1b534107c07a302e08f531e70ec3a7e80a4bdc9f71e2888043f4dbd15c84`）：
- 改身份时运行也挡住条目；
- 删除时运行也挡住条目；
- 档案什么也挡不住。

回归命令在 `52716e6` 上退出码 0，1795 个通过（`regress-r0.log`，SHA-256 `c3392805db7b853ab4454178829cbd79a8c0f8e05c1a2b0b54b0c8bd34baa32c`）。

## 第 1 轮（两遍）

审核 `cfd1431..52716e6`，合同 `contract-1.txt`。两遍都是 0 高 1 中，是同一个问题：
- `reports/runtime/codex-review-20261205T150435Z-r1.Fv8dik/review.json`（SHA-256 `6b45a8f36b09172d8a08b99f1e76f2ef90bf8163e1c7cfa782d6e3270923abe5`）
- `reports/runtime/codex-review-20261205T150501Z-r1.Mh3aKb/review.json`（SHA-256 `74c4c7e1ef31a391f282880e98f348913611fd78115616d76db3c2b9cf1462fb`）

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 中 | 名额验收只断言改名的 PUT 返回 200、旧运行仍记旧名：接口忽略改名时照样通过；新条目的调用也只核对了条目 id 与用途，看不出用的是哪个模型 | 成立 | 新条目的运行 `result.model.model_name` 为 `fake-new`；改名后经 getAISettings 读回该条目为 `fake-other`，旧运行的断言保留 |

两遍的跟进意见相同：`egress.py` 的模块说明仍说运行提交后改身份会 409。一并改为新语义。

修复在 `1201f13`。变异 `spec2.json`（2 个：保存时忽略改名、运行记下别的模型名）只跑名额用例，全部被抓到（`batch2/mutants.log`，SHA-256 `930f3733f7446d5acf6f1f02405b963025775ad82d41489f960b237e4353c0aa`）。

## 第 2 轮

审核 `cfd1431..1201f13`，合同 `contract-2.txt`。结果 `reports/runtime/codex-review-20261205T151345Z-r2.yxTwuA/review.json`（SHA-256 `3a78b7e639d3b9029406eae064b2e1125a19c6c7da39b6c7834ded03e5764560`）：通过，0 高 0 中 1 低。

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 低 | 两处测试的名字与说明仍把嵌入档案的引用写成运行的引用 | 成立 | 连接器用例改名为 `..._and_a_profile_is_kept_as_get_shows_it`，显示不出地址的用例说明改为嵌入档案（`915d9ac`） |

回归命令在 `915d9ac` 上退出码 0，1795 个通过（`regress-r1.log`，SHA-256 `f765bd7d0b54fbd08fbe516ade8991e097ced2aab0066c33d265bbe47d5b8ed6`）。

## 结论

第 2 轮通过（高、中级 1、0）。最后受审的提交是 `1201f13`，之后只有统一修改低级问题的 `915d9ac`（测试名与说明）与本记录、README、`.ai/state.json` 的提交。4c-3c 叠在 4c-3b 上，依次合并。
