# T018 隐私与外发策略：证据

- 验收（tasks/BACKLOG.json）：“每个资源有 ai_policy；默认值按类型取 contracts/enums.json；策略为 local_only 或 disabled 的内容在任何路径下都不会出现在发往第三方模型的请求里（用抓包式测试证明）。”
- 开工前的决定：ADR-028（日志、AI 设置的存储、模型条目的信任边界、出口判定与验收归属），ADR-030（每日预算的取值、实例撤下的本机模型），ADR-031（出口在并发与时限上的保证）。
- 审核记录：`reports/evidence/T018/review.md`（各片逐轮的意见、核实、处理、变异检验与原始结果的 SHA-256）。

## 分片与合并

| 片 | 内容 | PR | 合并提交 |
|---|---|---|---|
| 1 | 日志与对外错误不带 SQL 参数与数据库回显的值（ADR-028 第 1 条，S-M7） | #16 | `f4e5753` |
| 4 | 有效策略与外发判定（ADR-028 第 3、4 条） | #20 | `aada8c2` |
| 2 | 工作区 AI 设置的读写接口（ADR-028 第 2、5 条，ADR-030） | #19 | `cfde1ba` |
| 3 | 最后一跳：只连校验过的地址、不跟随重定向、回复有上限（ADR-028 第 6 条） | #22 | `7cb68c8` |
| 5 | 单一出口：两次判定、运行记录、绑定条目的请求（ADR-028 第 6、7 条，ADR-031） | #25 | `e2538ed` |
| 5b | ADR-028 第 7 条第 3、4 项经出口验收；本证据与任务状态 | 本 PR | 见 PR |

## 验收对照

| 要求 | 用例 |
|---|---|
| 每个资源有 ai_policy，默认值按类型取 enums.json | `tests/security/test_ai_policy.py::test_factory_defaults_apply_when_nobody_set_a_preference`；`FACTORY_DEFAULTS` 与 enums.json 由契约用例比对 |
| local_only、disabled 的内容不出现在发往第三方模型的请求里（记录端点，带阳性对照） | `tests/security/test_egress.py::test_content_reaches_only_the_models_its_policy_allows` 等 |
| ADR-028 第 7 条：同一条已入队请求只关一个开关、或只停用条目，新增零次 | `test_a_queued_call_is_decided_again_when_it_is_sent` |
| ADR-028 第 7 条：getAISettings 的默认值、setAISettings 读回 | `tests/security/test_ai_settings_api.py`（第 2 片） |
| ADR-028 第 7 条第 3 项（文章、文档、explicit_per_resource） | `test_the_workspace_mode_decides_which_inherited_content_may_go_remote`（第 5b 片） |
| ADR-028 第 7 条第 4 项（成员偏好、角色固定） | `test_an_inherited_policy_follows_the_strictest_member_whoever_sends`（第 5b 片） |
| ADR-028 第 7 条：host 条目不一致 422；重定向不跟随；名单名称指向本机范围以外零次；remote 落在私网零次 | 第 2 片用例；`test_a_redirect_is_not_followed_and_the_call_fails`、`test_a_remote_entry_at_a_private_address_gets_nothing`；第 3 片 `tests/security/test_outbound.py` |
| ADR-030 第 2 条：实例撤下的模型零次，同地址的另一个模型照样到达 | `test_a_model_the_instance_dropped_gets_nothing_while_another_at_its_address_still_answers` |
| ADR-028 第 1 条：日志与错误不带参数与回显的哨兵 | 第 1 片用例 |
| ADR-031 第 1–4 条 | ADR-031“测试”一节列出的用例，都在 `tests/security/test_egress.py` |

## 验证

每片合并前，都在最新提交上跑过 `merge-pr` 第 3、4 步：`verify.py` 六档、`gen_docs.py --check`、`check_contract_adr.py`、`run_gates.py --established`、`approvals.py`、`checkpoint.py`，退出码都是 0。环境：Ubuntu 26.04 虚拟机，Python 3.12.14（uv），PostgreSQL 17.12 容器 tv-pg17。各片 `run_gates.py` 的结果如下（原始结果在 `reports/runtime/`，不进版本库）：

| 片 | 受测提交 | 门禁 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1 | `5ef88bf` | G0、G1（4+2）、G2（49）、G3（38）、G6（42）PASS | `7eb654091f57cca351f818725b9c4ee3fd0012393b883534234b959879b5411a` |
| 4 | `5b84f37` | G0、G1（4+2）、G2（50）、G3（38）、G6（84）PASS；`20261201T171422-gates` | `bd04cd39a9cdd0e4e9225d9fdb0cebe96d3d8f766fdd8087e7d2105a4101aa28` |
| 2 | `6c17c62` | G0、G1（4+2）、G2（61）、G3（38）、G6（183）PASS；`20261201T205311-gates` | `6894c4ca49c49784f98b8e6683c3a21fad57f2cdd924262f6b141fdf6331ac76` |
| 3 | `86d7e75` | G0、G1（4+2）、G2（61）、G3（38）、G6（271）PASS；`20261201T210526-gates` | `1f0096adb8755bb81a38c1d74d39e9c35e204bca4b2cb473b355899e09527f07` |
| 5 | `b786f51` | G0、G1（4+2）、G2（62）、G3（38）、G6（321）PASS；`20261202T064038-gates` | `a247a3c264e36877e4318fdf2afbfdf1eecd66ee61a388c34ffa033d01f00575` |

第 5b 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里；T018 完成后 main 上的整套门禁写进 M0 里程碑报告（`reports/evidence/milestone-M0.md`）。

变异检验：每片的每一处修复都有变异检验，日志路径与 SHA-256 在 `review.md` 对应的轮次里。最后几次：第 5 片 18 处全部抓到（受测提交 `1cc5f02`，`reports/runtime/mutants-20261202T013132Z-egress/mutants.log`，SHA-256 `5a09546aa0aff3abc81591ebfc9756118926f0978f0fcf1d6b450b46e3ff8055`）；第 5b 片 5 处全部抓到（受测提交 `324356b`，`reports/runtime/mutants-20261202T002133Z-5b/mutants.log`，SHA-256 `20993f7ee07a0b7044ce0d35c34de1216674797e633b8784cdabe2e418d2bcd5`）。

## 审核

Codex（只读，xhigh），记录在 `review.md`。各片的高、中级条数：

| 片 | 各轮 | 收口复核及之后 | 结果 |
|---|---|---|---|
| 1 | 3、4、3、4、3、3、3 | 收口复核 2，再复核 0 | 通过 |
| 4 | 5、2、2、1、1、1 | 收口复核 0 | 通过 |
| 2 | 9、5、5、3、3、2、2、2；收口复核 2 未过，人定 ADR-030 后重审 5、4、3、3、2、2、3 | 重审的收口复核 2；人授权再复核 2、1、0 | 通过 |
| 3 | 6、4、4、3、2、3、2、2 | 收口复核 1；人授权再复核 1、0 | 通过 |
| 5 | 5、4、5、5 | 收口复核 4；人选 (c) 先定 ADR-031；按 ADR-031 收口复核 4、3、1、0 | 通过 |
| 5b | 1、2、2 | 收口复核 1，再复核 0 | 通过 |

数字是每次的高、中级条数之和。

## 后续待办（各有归属）

- T053：请求正文与 `Call.resource_ids` 同源；调用交给出口以后、`send` 返回之前不再改；在持锁的最后一次判定里核对 `generation_private` 槽位；接入 worker 时核对生产出口路径（Compose 里 worker 只在内部网络）。
- T052：连接器那一跳（ADR-028 第 6 条）。
- 资源策略、成员偏好与成员变动的写入方：写之前先对工作区行加 `FOR NO KEY UPDATE`（ADR-031 第 2 条），归最先实现它们的任务。
- T019：领取任务之前屏蔽停止信号（PR #24 的后续）。

## 偏航自检

1. 对应任务：T018。
2. 合同外新增：没有。新表 `ai_settings` 由 ADR-028 定下，不新增接口、命令、类型、枚举值。
3. 绕开规则向量：没有，有效策略按 contracts/enums.json 与 docs/12 第 3 节计算。
4. 界面令牌与文案：本任务没有界面。
5. 为了通过改测试：没有。
6. 顺手做任务外的事：没有；ADR-031 写下的边界之外的事都列进后续待办。
