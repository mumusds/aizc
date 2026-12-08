# T053 三处模型路由：证据

## 分片

| 片 | 内容 | 分支 | PR | 审核记录 |
|---|---|---|---|---|
| 1 | 按内容的路由槽位选条目，出口核对槽位 | `agent/t053-routing` | #97 | `review-1.md` |
| 2 | 任务里的一次生成，T018 出口测试用正式适配器复验 | `agent/t053-generate` | #99 | `review-2.md` |
| 3 | 本机嵌入服务（TEI，Qwen3-Embedding-0.6B，1024 维）与健康检查 | `agent/t053-embed` | #100 | `review-3.md` |
| 4 | 设置页路由表的端到端用例，本文件 | `agent/t053-routing-page` | 本 PR | `review-4.md` |

ADR-043（生成任务的运行也带 `job_id`，更正 ADR-041 的说法）改护栏，在 `agent/t053-adr-job-id` 单独开 PR，由人合并；它不改合同文件，不影响下面的验收。

## 验收对照

`tasks/BACKLOG.json` 里 T053 的验收逐条对应到用例。后端用例在 G6（`tests/security`）里跑，界面用例在 G1，端到端用例在 G4（三种引擎）。

门禁：全套门禁在本 PR 的最终候选提交上跑（`run_gates.py --established`，带 `TECHVAULT_TEST_DATABASE_URL`，PostgreSQL 17），提交号、命令、退出码、日志位置与 `gates.json` 的 SHA-256 写在 PR 的描述里，合并绑定那个提交；本文件不回填，以免改变验证过的提交。已有的运行：第 1、2 片在各自 PR（#97、#99）合并前、各自的最终候选提交上全套门禁通过；`tests/e2e/routing.spec.ts` 在 `4920202` 上单独跑过三种引擎：`npx playwright test -c tests/e2e/playwright.config.ts routing.spec.ts --reporter=line`，退出码 0，3 passed，日志在开发虚拟机的 `reports/runtime/t053-4-e2e-3.log`（不入库，SHA-256 `6cbb8909649d96e5d9f577700dea7a51842fec9fb05c3ce4acc3f214b631088e`）；这不代表完整的 G4。

| 验收 | 用例 | 证明什么 |
|---|---|---|
| 嵌入与重排只在云主机本机完成：路由与出口 | `tests/security/test_ai_policy.py`：`test_embedding_and_rerank_stay_on_this_host_and_skip_secrets`、`test_embedding_and_rerank_on_this_host_go_on_while_generation_is_off`；`tests/security/test_ai_settings_api.py`：`test_routing_slots_take_only_entries_their_role_and_location_allow`；`tests/security/test_routing.py`：`test_each_call_is_routed_to_the_slot_of_its_content_with_the_switches_first` | 出口判定对嵌入与重排只放行 host 条目，remote、connector 都是 `location_not_allowed`；嵌入与重排槽位不接受 remote 条目；嵌入与重排的调用路由到各自槽位里的本机条目 |
| 嵌入与重排只在云主机本机完成：请求真的发到本机 | `tests/security/test_egress.py`：`test_local_embedding_does_not_wait_for_the_instance_remote_switch`；`tests/security/test_egress_settlement.py`：`test_a_2xx_reply_with_what_its_role_must_give_back_succeeds_whatever_digits_its_numbers_have` | 嵌入与重排的请求经出口发到本机条目的记录端点（`/v1/embeddings`、`/v1/rerank`），按各自的回应格式结算；本机嵌入不等实例的远端开关 |
| （本机嵌入服务） | `tests/manual/check_local_embedding.py`（手动核对，不是门禁） | 按模板的限制起 TEI，经路由与出口、用正式适配器：1024 维、已归一化、探测通过，密文的请求数为零。结果在开发虚拟机上，见 `review-3.md`。只核对嵌入：部署模板里没有重排服务，真实的重排模型没有执行过（见已知边界） |
| remote_allowed 的内容走云端模型 | `tests/security/test_routing.py`：`test_each_call_is_routed_to_the_slot_of_its_content_with_the_switches_first`；`tests/security/test_generate.py`：`test_each_job_sends_its_content_only_where_its_slot_allows` | 公开内容的槽位是 `generation_public`；任务经 worker 把公开文章发到云端条目的记录端点 |
| local_only 的内容只走连接器或本机模型 | `test_ai_settings_api.py`：`test_routing_slots_take_only_entries_their_role_and_location_allow`；`test_routing.py`：`test_a_call_carrying_content_reaches_only_the_entry_its_content_is_routed_to`；`test_generate.py`：`test_each_job_sends_its_content_only_where_its_slot_allows` | 私有槽位不接受 remote 条目；带私有内容的调用只到它的槽位里的条目；笔记、公开文章与笔记一起的任务只到本机条目 |
| 连接器离线时任务进入持久的等待状态，绝不改发云端 | `test_generate.py`：`test_private_content_routed_to_a_connector_waits_and_never_goes_out`、`test_an_entry_made_a_connector_s_after_it_was_routed_has_the_job_wait` | 私有槽位是离线的连接器条目：任务停在 `blocked`、`waiting_connector`，之后几轮 worker 仍是这样；云端与本机端点都没有新请求（各有阳性对照）；连接器标为在线时同样等待（M1 不处理连接器队列，T052）；路由后条目改成连接器的，出口拒绝、任务重新路由并等待 |
| 路由表在设置页可见 | `tests/e2e/routing.spec.ts`；`frontend/apps/web/src/models.test.tsx`：`the routing panel: AI generation, the two generation slots with the entries each may name, and secrets`、`choosing a slot's entry is one whole save of that slot, said as routing updated; none sends null` | 真实浏览器、真实接口：路由表标题、两个槽位的名称与选择框都可见；公开槽位列云端条目，私有槽位不列；选了保存、提示“路由已更新”、重新载入后仍选着 |
| 正式适配器连本地记录端点复验 T018：允许外发的请求到达（阳性对照），请求体没有 local_only 与 disabled 夹具的片段 | `test_generate.py`：`test_each_job_sends_its_content_only_where_its_slot_allows`、`test_the_body_is_made_of_the_routed_content_only_and_is_the_egress_s_own` | 条目用正式的 OpenAI 兼容适配器连本地记录端点；端点收到的请求按整个 JSON 比较，只有路由到它的那份内容；disabled 文章与密文的任务什么都不生成 |
| 关闭 remote_content_policy 或 allow_remote_providers 后，新增请求数为零 | `test_generate.py`：`test_with_either_switch_off_a_public_job_sends_nothing_out` | 同一篇公开文章，两个开关分别关掉时云端端点零请求；都打开后到达（阳性对照） |
| 入队后、发送前关任一开关或把资源收紧为 local_only、disabled，一个请求都不发 | `test_generate.py`：`test_a_job_queued_while_its_content_may_go_out_sends_nothing_once_that_changes_before_the_send` | 查模型名的时候做改动：出口重新判定、不写请求，任务重新路由；先入队的对照到达云端；收紧为 local_only 且私有槽位有本机条目时改发本机 |

## 已知边界

- 连接器条目的任务只停在 `blocked`、`waiting_connector`：连接器的请求队列、领取、恢复后的补处理，以及吊销之前已经在等的任务，都归 T052（ADR-024）。
- prompt 函数由调用方的工厂做：工厂交出同一个有状态的函数，之前为本机读的内容可能进到后来的请求体里，出口查不出（ADR-031 第 4 条，调用方的义务；产品里的生成任务由 T002 等任务注册）。
- 嵌入与重排的出口只锁条目，不复核槽位（ADR-031 第 2 条）。
- 实例开关 `allow_remote_providers` 还没有行时按关闭判定（ADR-031 第 2 条“锁不到的行按关闭处理”），首次插入不等正在写出的请求：这时可外发的内容归 `generation_private`，这次请求发往私有槽位的条目，不会外发（第 1 片取舍 5b，`review-1.md` R1-02）。
- 重排：路由、出口与本机记录端点上的请求路径与结算有用例；部署模板里没有重排服务，真实的重排模型没有执行过，部署重排服务时再核对。
- 普通生成任务的运行也写 `ai_runs.job_id`；ADR-041 写的是 M1 只有探测写，ADR-043 更正，已合并（#102，合并提交 `ad68e8d`，2026-12-08）。
- 本机嵌入服务：手动核对不是门禁（CI 没有服务与权重）；首次放置权重失败时留下暂存目录（`state/models/.stage-*`），看过原因后手动删掉（`review-3.md`）；换模型版本、部署目录里的清单核对、`/health/ready`（`backend/app/main.py` 还没注册）归部署演练 T036。
