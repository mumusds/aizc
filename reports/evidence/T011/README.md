# T011 身份去重与合并：证据

- **验收**：`tasks/BACKLOG.json` 的 T011 与需求 R011（门禁 G3）。
- **依据**：
  - docs/06 第 3、8 节：别名唯一、并发靠唯一约束兜底、哈希冲突报错而不是合并、软删除后再收藏恢复同一资源；
  - docs/11 A02、A03：保守的链接规范化，GitHub 仓库按 owner/name；
  - docs/02 第 2.3 节：重复存入合并备注与标签；
  - D14 与 ADR-028：AI 策略。
- **审核记录**：`reports/evidence/T011/review.md`。
- **分支**：`agent/t011-identity`，叠在 T001 第 3 片（PR #53）上。

## 做了什么

- **链接的身份**：首个任务给每个链接条目算一个身份网址（`pipeline.identity`），存进 `resource_aliases`。
  - GitHub 仓库是 `https://github.com/<owner>/<name>`，小写，不带 `.git`；
  - 其他 http(s) 链接是它自己，保守地规范化；
  - 算不出身份的链接没有身份，每次存成一个新资源。
- **并发**：靠唯一别名决定。
  - 资源与别名在同一个保存点里插入；遇到冲突就回滚，改读已有的别名。
  - 一次存入的各条目，按别名哈希的顺序认领别名，再按资源 id 的顺序合并已有资源，最后写标签。这样任意两次存入都不会互相等待成死锁，与模型出口取资源的顺序一致。
- **重复存入**：已有资源会得到：
  - 这次存入的来源；
  - 新备注，接在原备注后面，已经有的同一段不重复；
  - 请求的标签，算作用户的标签；
  - 回到库里（`saved`）；
  - 需要时放进待看；
  - 两边都不放宽的 AI 策略；
  - 修订号加一。
  条目记为 `duplicate`，回执显示“已存在，已合并备注”。
- **哈希冲突**：哈希被别的规范网址占着时，这个条目失败，不合并。
- **标签**：`hints.tags` 在第一次存入时也保存。规范名经过 NFKC、大小写折叠、去首尾空白；显示名保留首次写法。

## 验收对照

| 要求 | 用例（`tests/integration/test_identity.py`） |
|---|---|
| 同一规范化链接并发存入只产生一个资源 | `test_twenty_saves_of_one_link_at_the_same_time_make_one_resource`（20 个事务同时写，只有一个资源、一个别名、20 条来源，19 个 `duplicate`，20 段备注各出现一次）；`test_saves_of_the_same_links_in_opposite_orders_do_not_wait_on_each_other`（多链接批次反序并发，新建与已有两种，回执逐项对得上） |
| 重复存入时把新的备注与标签合并到已有资源，不覆盖 | `test_a_second_save_merges_its_note_and_tags_and_overwrites_nothing`（原备注与原标签都在，同一备注不重复，标签各一个，按首次写法显示） |
| 按 docs/11 的保守规则规范化链接 | `test_the_same_link_written_another_way_is_the_same_resource`、`test_links_that_may_be_different_pages_stay_different_resources`、`test_pages_a_repository_or_a_signature_cannot_vouch_for_stay_apart`、`test_a_link_s_identity`（逐条列出身份） |
| 软删除后再收藏恢复同一资源 | `test_a_resource_out_of_the_library_saved_again_is_back_in_it`（`deleted`、`archived`、`discovered` 三种） |
| 哈希冲突报错而不是合并 | `test_a_hash_that_belongs_to_another_link_fails_its_item_and_merges_nothing` |
| 合并不放宽 AI 策略 | `test_a_merge_keeps_the_stricter_ai_policy`、`test_an_explicit_private_choice_stays_when_preferences_loosen`、`test_content_saved_without_a_choice_gets_no_explicit_grant_from_another_save`、`test_a_note_of_another_type_on_inherit_keeps_the_merged_resource_private`、`test_a_save_whose_type_is_kept_stricter_makes_the_resource_so` |

## 验证

各项最后一次的运行（环境：本机 PostgreSQL 17 容器）：

| 范围 | 命令 | 提交 | 结果 |
|---|---|---|---|
| T011 的用例 | `uv run --frozen python -m pytest tests/integration/test_identity.py -q -W error` | `e923663` | 90 通过，连跑三次 |
| 后端全部 | `uv run --frozen python -m pytest tests --ignore=tests/e2e` | `6a3b339` | 1501 通过；ruff、format、mypy 通过 |
| 变异 | `reports/runtime/t011-mutants/` 的 12 批 | 各批的提交 | 64 个，处理后都抓到（见审核记录） |
| 端到端（存入） | `playwright test ... tests/e2e/ingest.spec.ts --project=chromium` | `e4a4466` | 10 通过 |

门禁（G0 至 G6）与规格校验在开 PR 前对最终提交再跑一次，结果写在 PR 里。

## 已知边界与后续

- **GitHub 页面的判定是保守的**：没列出的页面，用自己的整条链接作身份；最坏是没能并入它的仓库，不会并到别处去。同一仓库的各种链接按 repository_id 合到一起，是 T004 的事。
- **T001 之前的数据**：T001 与 T011 都没有发布过，测试之外没有不带别名的资源，不需要回填。前提是 T011 在 T001 之后、任何发布之前合并。
- **回执文案**：合同是“已存在，已合并备注”，原型是“已存在，已合并备注与标签”。产品显示合同的文案；要统一，需要人合并一个 ADR。
- **原型**：`design/web/app.js` 的重复检测排除了 `deleted` 的条目，与 docs/06 第 3 节不一致；本任务按 docs 恢复同一资源，原型要等它的负责人同步。
- **T004**：引入历史别名以后，要重新核对跨资源的取锁顺序。
