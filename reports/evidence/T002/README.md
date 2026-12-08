# T002 混合文字意图：证据

## 分片

| 片 | 内容 | 分支 | PR | 审核记录 |
|---|---|---|---|---|
| 合同 | ADR-044：拆分规则与向量（`intent_split.json`），存入管线按规则存 #标签与备注，`IngestionItem.tags`，第 3 条 `intent` 任务的合同文字 | `agent/t002-split-contract` | #104（改合同，人合并） | `review-contract.md` |
| 3a | `generate.step` 读这次存入的原请求（`Request.ingestion_id`、`Saved`），出口把调用的运行交给调用方（`Reply.run`） | `agent/t002-generate-save` | #105 | `review-3a.md` |
| 3b | `intent` 任务：入队条件、提示词、输出校验、存 AI 标签、`ai_runs.result.output_valid` | `agent/t002-intent-job` | #107 | `review-3b.md` |
| 界面 | 回执在已存入的行上显示用户标签，同一资源的行随最新的读取同步 | `agent/t002-receipt-tags` | #106 | `review-ui.md` |
| 4 | 显式标签保存率的开发期评测、本文件、任务表与状态；3b 第 5 次复核的跟进意见（自动链接的目标在自己的边界内解码一次） | `agent/t002-done` | 本 PR | `review-4.md` |

合同 PR 接在 ADR-043（#102，人合并）之后。产品 PR 依次接在合同 PR 之后，合同 PR 合并进 main 以后再按 `merge-pr` 合并。

## 验收对照

`tasks/BACKLOG.json` 里 T002 的验收逐条对应到用例。后端用例在 G6（`tests/security`）与 G2（`tests/unit`）里跑，参考实现在 G0（`validation/`），界面用例在 G1，端到端用例在 G4（三种引擎）。

门禁：全套门禁在各 PR 的最终候选提交上跑（`run_gates.py --established`，带 `TECHVAULT_TEST_DATABASE_URL`，PostgreSQL 17），提交号、命令、退出码、日志位置与 `gates.json` 的 SHA-256 写在 PR 的描述里；本文件不回填，以免改变验证过的提交。

| 验收 | 用例 | 证明什么 |
|---|---|---|
| 输入里的 #标签全部按原样保存 | `contracts/vectors/intent_split.json`（49 条，人工写出期望）：`tests/unit/test_intent.py` 的 `test_the_input_splits_as_the_vector_says` 与 `validation/test_reference.py`；`tests/security/test_intent_tags_api.py`：`test_the_acceptance_input_keeps_its_tag_and_the_words_as_its_note`、`test_every_item_gets_the_text_s_tags_then_the_request_s_each_once_in_their_keys_order`、`test_a_text_without_a_link_keeps_its_tags_in_it_and_gets_them_too`；`tests/security/test_generated_content_api.py`：`test_an_ingest_write_token_saves_markdown_as_one_ai_generated_article`；`tests/security/test_intent_retention.py` | 服务端与参考实现逐条给出同样的标签、备注与链接；存入以后每条资源都有输入里写的每个标签，按写下的名称、来源是使用者；生成的内容随附的文字也一样。显式标签保存率见下一节 |
| 链接之外的文字作为备注完整保留 | 同一份向量的 `user_note`；`test_intent_tags_api.py` 的前两个用例；`test_intent_retention.py` | 链接与标签之外的文字照写下的样子存为每条链接资源的备注；没有链接的文字整段是它自己的内容，备注只是请求的 `hints.note` |
| 模型补充的标签单独存放并标注来源 | `tests/security/test_intent_job.py`：`test_the_acceptance_input_gets_the_model_s_tags_apart_from_the_user_s`、`test_of_suggested_tags_with_one_key_the_first_is_taken`、`test_a_reply_off_the_contract_then_one_on_it_has_its_tags_taken`、`test_a_reply_s_numbers_are_read_as_written`、`test_a_confidence_is_stored_as_the_model_wrote_it`、`test_a_user_s_tag_of_a_key_the_model_gave_takes_its_place`、`test_a_user_s_tag_written_while_the_job_stores_the_model_s_stands_alone`、`test_a_save_of_two_links_has_the_model_s_tags_on_each_but_a_key_one_s_user_gave_it`、`test_a_resource_saved_again_takes_the_model_s_new_confidence_unless_locked` | 建议标签存为 `assignment_source='ai'`，带模型给的 `confidence`（按写下的样子，精确小数），与使用者的标签同键的不存，使用者后来写了同键的标签就换成使用者的，两边同时写也一样；一次存入几条链接，每条资源都有建议标签；同一资源再存一次，换上模型新给的 `confidence`，锁定的不动；回执只显示使用者的标签；每次调用的 `ai_runs` 记下用途、提示词版本、任务与校验结果 |
| 模型不可用时前两项仍然成立 | `test_intent_job.py`：`test_a_save_with_no_model_to_ask_keeps_the_user_s_tag_and_note`、`test_content_no_remote_model_may_take_is_sent_nowhere`、`test_a_model_that_answers_no_has_the_job_tried_again_until_it_fails_the_user_s_tag_and_note_kept`、`test_a_model_that_gives_no_reply_to_read_has_the_job_tried_again`、`test_a_reply_off_the_contract_is_asked_for_once_more_then_dropped`（14 种不合格的输出）、`test_a_job_taken_up_again_asks_only_as_often_as_its_spent_replies_leave`、`test_an_earlier_attempt_s_reply_checked_late_ends_the_asking`、`test_an_earlier_attempt_s_call_that_ends_with_no_reply_gives_its_try_back`、`test_a_job_whose_last_lease_ran_out_after_its_replies_were_dropped_failed_for_them`、`test_a_job_s_end_rolled_back_warns_nothing_and_the_end_that_follows_warns_once`、`test_a_passing_reply_whose_write_back_raised_once_is_written_back_again`、`test_a_dropped_reply_s_record_refused_once_is_made_again_and_the_job_fails_for_its_replies`、`test_only_a_short_input_with_no_sensitive_signal_is_asked_about`、`test_a_link_carries_a_credential_by_its_user_information_fields_or_webhook_path` | 没有模型、模型不回应、输出被丢弃、输入不许交给模型时，使用者的标签与备注由存入任务先写好、不受影响（没有可问的模型、任务什么也没问就结束以后，模型不回应的用例跑完任务的每次尝试、任务以 `http_status` 失败以后，输出被丢弃的用例任务以 `invalid_output` 失败以后，都读回标签 `ai` 与备注“编程笔记”）；不合格的输出再请一次后丢弃（租约丢失后接着计次，迟到的回复也算），任务以 `invalid_output` 失败，提交以后才记一条 warning，里面只有任务号；写回结果时遇到可重试的数据库错误再写一次 |
| 输入“#ai 编程笔记 https://github.com/xxx/xxx”存入后，回执显示 #ai 标签，“编程笔记”存为备注 | `test_intent_tags_api.py`：`test_the_acceptance_input_keeps_its_tag_and_the_words_as_its_note`；`tests/e2e/ingest.spec.ts`：`tags on the receipt`；`frontend/apps/web/src/receipts.test.tsx`：`a stored item shows its tags as the user's, each written #name; one not stored yet shows none (ADR-044)` | 真实浏览器、真实接口：存入后回执这一行显示“#ai”，标为使用者的；同一链接再存一次，两行都显示合并后的标签；数据库里备注是“编程笔记” |

模型外发的边界（ADR-044 第 3 条）另有用例：`tests/security/test_generate_save.py` 的 11 个用例（请求点名的资源恰好是这次存入的全部资源、没有一项缺资源、有文字时才读原请求，核对在路由之前、只读出一个布尔值，否则 `save_changed`）；`test_intent_job.py` 的 `test_a_save_with_an_item_not_made_gets_no_suggested_tags`、`test_the_language_is_the_user_s_then_the_workspace_s_then_the_account_s`。变异测试的脚本与结果见各片的审核记录。

## 显式标签保存率

ADR-044 第 4 条：开发期用合成用例在真实的存入管线上计算。`tests/security/test_intent_retention.py` 把 `intent_split.json` 的每条输入经接口存入（每条一个新账号，免得同一链接合并、同一标签沿用先写的名称），跑存入任务，再按向量核对回执的每一项（不合并重复的项）：每条链接一项、一个资源，按写下的顺序，规范化以后的地址是向量的 `resource_urls`；没有链接的文字只有一项，是一个自己的内容的资源，类型是 `note`、子类型 `snippet`（D07）；竖线紧跟的链接向量不列（主机里有竖线，不是 URI），用例单列它存下的地址。然后逐个资源核对标签与备注。

结果：49 条输入、按资源计 57 个显式标签，全部按写下的名称存为使用者的标签，保存率 100%（57/57）；每条链接资源的备注、没有链接的文字的内容都与向量一致。命令 `uv run --frozen python -m pytest -s tests/security/test_intent_retention.py`，提交 `6834d46`（工作区干净），开发虚拟机，PostgreSQL 17（`tv-pg17`），2026-12-08，退出码 0，1 passed，输出“explicit tags kept: 57/57 over 49 inputs”；日志在主仓库的运行目录 `reports/runtime/t002-done/retention-6834d46.log`（不入库），SHA-256 `0ab14b181e547531108216b9a457a52c5611bd1da976130b5ed8545c2daf17c8`。G6 门禁在最终候选提交上也跑这条用例。把使用者的标签存成 AI 的、新资源不存备注、只存第一条链接、链接都存成文字，这四个变异都让它失败（后两个见 `review-4.md`）。这是合成向量上的开发期结果，不是发布评测：误识别率、遗漏原备注率等要真实模型的指标归 G5（要人签名的计费授权，没有就记 NOT_RUN），发布评测集按 ADR-025 由人提供（T099）。

## 发现的矛盾

按 AGENTS.md 的顺序处理，写进 ADR-044 的背景：

1. 备注是什么三处说法不同：docs/11 A01 与 `prompts/intent.md` 说 #标签留在备注里；`validation/reference.py` 的备注是整段原输入；T002 的验收与 docs/31 第 3.1 节把链接、#标签、其余文字分开。按验收（任务表排在 docs 之前），docs/11、提示词与参考实现已改。
2. 原型的回执（`design/web/app.js`）不显示标签，docs/31 第 5 节与 ADR-023 要显示：T002 的验收在机器合同一层，排在设计之前，回执按验收显示。
3. `contracts/intent.schema.json` 要模型照抄由确定性解析填写的 `command`，OpenAPI 的 `IngestionRequest.command` 却说只用于审计与统计：按 OpenAPI 对调用方的承诺，发给模型的 `command` 总是 null。

## 已知边界

- 路径里带凭据的链接只认 docs/33 列的那几家机器人回调地址；网盘的分享链接等别的写法认不出，与 `detect_secret` 认不出的密钥一样会随原文交给模型（ADR-044 代价）。
- 带 HTML 标记或字符引用的输入不排 `intent` 任务，没有建议标签：标签（`<` 加字母，不管名称里有什么）、`<!`、`<?`、数字引用 `&#…`、HTML5 命名引用表里的名称（包括不带分号的旧名称，如 `&copy`，`?lang=zh&region=cn` 里的 `&reg`）；Markdown 自动链接 `<https://…>` 不算。命令栏看不出浏览器会把这些文字读成什么，按 ADR-044 第 3 条“只有命令栏能完整检查的输入才排”宁可不问（3b 收口复核）。使用者的标签与备注照常保存。
- 已有标签的列表不给模型（工作区的标签名可能来自私有资源，按路由给哪些要另定）。
- `scope` 与 `needs_confirmation` 在 M1 不改变什么：批量存入时问备注属于哪一条归 T003。
- 连接器条目的 `intent` 任务停在 `waiting_connector`，归 T052。
- T049 接入 `link_extract` 时要保留 `contracts/vectors/link_file.json` 的逐行备注，两种输入模式在文档里分开写（合同审核第 5 轮的跟进意见）。
