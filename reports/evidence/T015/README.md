# T015 接口写入 AI 文章：证据

- **验收**：`tasks/BACKLOG.json` 的 T015 与需求 R015（门禁 G2）。
- **依据**：ADR-039（生成的文章在 M1 怎么存、引用资源的归属、关系与 AI 策略），docs/07 第 2 节，docs/32 第 5 节，ADR-037（回执的标题与类型）。
- **分片**：
  1. 接口与 worker（本片，分支 `agent/t015-api`，叠在 T011 的 `agent/t011-identity` 上，并入了 ADR-039 的 `agent/t015-adr`）；
  2. 设置页“访问令牌”分区（令牌与已登录设备），用 ADR-039 的 31 个文案键；
  3. 端到端。
- **审核记录**：`reports/evidence/T015/review-api.md`。

## 第 1 片做了什么

- **收下生成的内容**（`backend/app/api/ingestions.py`）：
  - 一次存入只有一项，没有链接；`input_text` 原样存为来源的原始输入，不拆链接项。
  - 会让它不是“一篇文章”的请求，在写入之前 422 `invalid_request`，逐个列出出错的字段：拆项的 `options.link_extract`、只收藏网址的 `options.fetch_content=false` 与 `options.archive_policy=link_only`、非 `article` 的 `hints.type_hint`、`hints.subtype`、不为空的 `asset_ids`。三个文本字段含 U+0000 时由模型按字段拒绝。
  - `generated_content.title` 与 `markdown` 各自按明文密钥的强信号规则检查，与 `input_text` 同一套（`detect.detect_secret`）。
- **归属**：引用的资源去重以后都须是本工作区的（回收站里的也算），且不是密文。
  - 检查放在占住幂等键的那次创建里：先写存入记录，再查，不合就连存入记录一起回滚，键可以再用。
  - 所以同键同载荷的重放不再检查，引用的资源后来被永久删除也得到原收据；同键不同载荷照旧 409。
  - 拒绝时不说是哪一个，也不说它在别处是否存在。
- **worker**（`backend/app/pipeline.py` 的 `_article`）：
  - 按 id 的顺序以 `FOR KEY SHARE` 锁住仍在的来源，再建文章、写 `derived_from` 关系；锁住以前已消失的来源不写关系，锁住以后的永久删除等这个事务提交。
  - 文章：`article`，无子类型，标题是生成的标题，`source_kind` 为 `ai_generated`，没有原始网址，`processing_state` 为 `partial`，备注是 `hints.note`；标签、待看照常。
  - AI 策略：引用了资源的一律显式 `disabled`（来源事后消失也一样）；没有引用的取请求的 `options.ai_policy`。
  - 生成的内容没有链接身份，不按 T011 合并：每次提交一个新资源。
- **回执**（`getIngestion`）：资源建好之前，这一项就是 `article`、无子类型；标题是生成的标题，只给浏览器会话（ADR-037）。
- **子类型的规则**：`hints.subtype` 与类型不配时，422 的字段从 `body.hints` 改为 `body.hints.subtype`，与 ADR-039 的反例一致。这条跨两个字段的规则从模型移到路由，排在明文密钥之后；`type_hint` 本身不合法时，解析就按 `body.hints.type_hint` 拒绝。
- **顺序**：先解析（字段的类型、长度、pattern），再查明文密钥，再查其他规则（见审核记录“已知边界”第 7 条）。
- **回执的读取**：还有未建成的项时才读存入记录的原始载荷（hints、options、生成的标题）；生成内容不取 `input_text`。

## 验收对照

| 要求 | 用例 |
|---|---|
| 带 `ingest:write` 的令牌提交 Markdown 得到 202，来源标为 `ai_generated` | `tests/security/test_generated_content_api.py::test_an_ingest_write_token_saves_markdown_as_one_ai_generated_article`（令牌请求按 OpenAPI 校验；建文前后的回执、资源的各列、来源记录、两条关系、显式 `disabled`、原件原样、标签、待看、按原始输入搜到） |
| 只读令牌得到 403 | `test_a_read_only_token_is_refused_and_leaves_nothing` |
| 引用的资源不属于本工作区时拒绝 | `test_a_cited_resource_that_is_not_the_workspace_s_own_refuses_the_whole_request`（别的工作区、本工作区的密文、不存在的 id；整体回滚、键可再用、不点名）；`test_a_resource_in_the_trash_may_be_cited` |
| 只在首次提交时检查 | `test_the_check_comes_after_the_idempotency_decision`（来源删除后同键同载荷重放原收据，同键不同载荷 409） |
| 并发：两个同键同载荷的请求都还没找到键，第一个 202 以后来源被永久删除，第二个仍得到同一收据，只有一个初始任务 | `test_the_request_that_waited_for_the_key_replays_the_winner_s_receipt_after_the_source_is_gone`（两个请求都在库里等着写；败者第二次找键要等删除提交之后；核对两次查找的结果、收据相同、计数与任务） |
| 胜者回滚后，等着的请求自己按首次提交处理 | `test_when_the_winner_rolls_back_the_request_that_waited_checks_for_itself` |
| ADR-039 的 worker 一例：两个来源，建文时另一个事务永久删除其中一个 | `test_a_source_deleted_while_the_worker_waits_for_it_gets_no_relation`、`test_a_deletion_while_the_worker_holds_the_sources_waits_for_it`（两种先后，各按 `pg_blocking_pids` 核对谁等谁）、`test_the_worker_takes_the_sources_in_their_ids_order`、`test_an_article_whose_sources_are_gone_before_the_worker_is_still_made_and_disabled` |
| AI 策略 | `test_an_article_that_cites_resources_is_disabled_whatever_was_asked`、`test_an_article_that_cites_nothing_takes_the_policy_asked_for` |
| 明文密钥（正文只有多行 PEM 块的拒、块外文字超过范围的存） | `test_a_short_title_or_markdown_with_a_private_key_is_refused_and_leaves_nothing`、`test_a_markdown_past_the_short_input_rule_is_saved_with_its_key_block`；`tests/unit/test_generated_request.py` 的同类用例 |
| 回执与 worker 不读生成内容用不到的部分 | `test_neither_the_status_nor_the_worker_reads_the_text_of_generated_content`（直接执行回执的查询：建成前不取 `input_text`，建成后不取载荷；worker 不解析链接）、`test_a_status_read_once_the_article_is_made_reads_no_part_of_its_payload`（按 `EXPLAIN (ANALYZE, BUFFERS, SERIALIZE)` 数缓冲区） |
| 省略与显式写出默认值是同一份载荷（ADR-039） | `test_omitted_options_and_their_defaults_written_out_are_one_body_for_a_key` |
| 合同测试覆盖 examples.json 的相关样例 | `tests/unit/test_generated_request.py`（每个带 `generated_content` 的样例按它说的收下或拒绝，拒绝时字段逐一核对；G2）；`test_each_refused_generated_example_is_refused_and_leaves_nothing`、`test_a_generated_example_with_every_allowed_field_is_saved`（G6） |
| R015 的接口都已提供 | `tests/contract/test_auth_contract.py` 的 `SERVED` 加上 R015 |

## 验证

各项最后一次的运行见 `review-api.md`；门禁（G0 至 G6）与规格校验在开 PR 前对最终提交再跑一次，结果写在 PR 里。

## 已知边界与后续

- **正文版本**：M1 的生成文章只有标题与原件（存入记录的原始载荷），没有正文版本，搜索只按标题与原始输入找到它；补建归 T007、T033（ADR-039）。
- **永久删除时清原件**：归 T031（ADR-039）。
- **工作区条件**：资源与关系表都有强制的行级安全；代码里显式的 `workspace_id` 条件是第二道。去掉它的两个变异因此等价（见审核记录）。
- **capture_method**：沿用 T001 的映射，ADR-039 没有为生成内容另定，只用于统计。
- **没有不认识生成内容的已发布 worker**：T001 与 T015 都没有发布过，第一个发布同时带两者；前提是 T015 在任何发布之前合并（与 T011 相同）。
- **排队期间轮询要解出载荷**：PostgreSQL 取 jsonb 的任何一部分都要整份解出；全部建成以后不再读。不读需要另存一列，属于合同改动。
