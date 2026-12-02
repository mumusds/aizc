# T020 幂等与错误合同：证据

- 验收（tasks/BACKLOG.json）：“幂等层在每个操作及其数据库唯一约束的范围内比较键与载荷：同一幂等键加同一规范化载荷只创建一次、返回同一记录的标识，同键不同载荷返回 409（存入的“同一收据”由 T001 验收）；不同操作用同一个键、保险箱不同所有者用同一个键互不影响（用测试专用的路由验收，不依赖具体接口）；If-Match 不符返回 412；所有错误符合 Error 结构且不泄露内部信息。”
- 依据：docs/07 第 1、2、4 节，docs/06 的幂等列，ADR-024（用只在测试里挂载的路由验收；`createIngestion` 的收据归 T001，真实 `updateResource` 的 412 归 T009），参考实现 `validation/reference.py` 的 `IdempotencyStore`（载荷哈希的规范化）。没有新增合同。
- 审核记录：`reports/evidence/T020/review.md`。

## 分片与合并

| 片 | 内容 | PR | 合并提交 |
|---|---|---|---|
| 1 | `backend/app/errors.py` 的错误码表 `CODES`（每个码一个状态码、一个 retryable、一条默认提示；调用处只能换提示）；`backend/app/precondition.py`（If-Match 只认 `"N"` 与 `N`，列表、`*`、弱标签不匹配，412）；框架异常与内部失败一律以 Error 结构返回 | #31 | `c26b8da` |
| 2 | `backend/app/idempotency.py`：按操作的唯一约束（保险箱按所有者）查键、比较载荷哈希、同体重放、异体 409、在保存点里创建、输掉竞争后再查；`key_header`；所有引擎固定 READ COMMITTED（`app/db.py`）；本证据与任务状态 | 本 PR | 见 PR |

## 验收对照

| 要求 | 用例 |
|---|---|
| 同一键加同一规范化载荷只创建一次、返回同一记录的标识 | `tests/integration/test_idempotency.py::test_the_same_key_and_body_create_once_and_return_the_same_record`（字段换序、省略取默认值都算同一载荷）、`test_dates_and_ids_in_the_body_replay_and_conflict_like_any_field`；规范化：`tests/unit/test_idempotency_hash.py` |
| 同键不同载荷 409，不写入 | `test_the_same_key_with_another_body_is_409_and_writes_nothing`（Error 结构、`idempotency_conflict`、不可重试） |
| 在每个操作及其唯一约束的范围内：不同操作同一个键互不影响 | `test_one_key_used_by_two_operations_creates_a_record_in_each`（各自重放、各自 409）、`test_each_operations_constraint_is_the_unique_key_in_the_schema`、`test_two_keys_with_one_body_create_two_records`、`test_two_workspaces_use_one_key_independently` |
| 保险箱不同所有者同一个键互不影响 | `test_vault_keys_are_per_owner`（写两行的创建：重放与冲突都不多留 resource） |
| 并发 | `test_concurrent_requests_with_one_key`（两次创建都查空之后才插入；服务器默认 REPEATABLE READ；同体一新建一重放、异体一 200 一 409，只留一条记录与一个 resource）；`tests/unit/test_idempotency_races.py`（每次输掉竞争之后都再查） |
| 记录删除后键可以再用 | `test_a_deleted_record_frees_its_key` |
| If-Match 不符 412 | `tests/integration/test_preconditions.py`（在真实 `reminders` 表上：不符 412 且不改数据；同一 revision 的两次并发写只有一次通过；同名头两行、空头、缺头）；`tests/unit/test_precondition.py` |
| 所有错误符合 Error 结构且不泄露内部信息 | `tests/contract/test_error_contract.py`（每个码、未处理的异常、数据库不可用、不安全的角色、框架状态码、被拒的值：Error 结构、没有埋进去的哨兵、日志带同一个 trace_id） |

## 验证

| 片 | 受测提交 | 门禁 | gates.json 的 SHA-256 |
|---|---|---|---|
| 1 | `091b733` | G0、G1（4+2）、G2（135）、G3（202）、G6（323）PASS；`20261202T145525-gates` | `665f9fbe9caab79578204ac094ce86031ee4a6dee1df48c8256389ee2d80552a` |

第 2 片与本证据在同一个 PR 里，它的验证结果写在 PR 描述里。固定 READ COMMITTED 之后的全部测试：`reports/runtime/fullrun-20261202T144612Z-t020b/pytest.log`（受测提交 `3350a1e`，674 个通过，退出码 0），SHA-256 `f20b97177713c481eae31358bdc1a247fd3d8aec41368016bab8d3093fdfa43b`。

变异检验：每轮修复都跑了，日志与 SHA-256 在 `review.md` 对应的轮次里。最后几次：第 1 片 29 处全部抓到（`1b7b7c7`），另有框架异常的 3 处（`f1f17d0`）；第 2 片 18 处抓到 17 处（`9aefc35`），剩下一处近似等价（查键时不带所有者条件，保险箱的行级安全本来只让所有者看到自己的行）。

## 审核

Codex（只读，xhigh）。数字是每次的高、中级条数之和。

| 片 | 各轮 | 收口复核及之后 | 结果 |
|---|---|---|---|
| 1 | 3、2、1、1、1（连续两轮不减少，停审） | 收口复核 1，再复核 0 | 通过 |
| 2 | 4、3、2、1、0 | 不需要 | 第 5 轮通过 |

## 合同之间的矛盾（需要人决定）

`createVaultItem`、`createReminder`、`createImport` 的 Idempotency-Key 在 OpenAPI 里最长 200 个字符，数据库三张表的 `idempotency_key` 是 `varchar(128)`。幂等层对 129–200 个字符的键返回 422。统一要走 ADR（改 OpenAPI 的上限或改列宽），三个接口都在 M4，M1 不受影响。

## 后续待办（各有归属）

- 请求校验对 `extra_forbidden` 的未知属性名原样放进 `details.fields`（基线已有）：属性名由客户端给出，含敏感文字时会被带回；归下一个改请求校验的任务。
- “存入幂等记录至少保留 30 天”：键随业务记录保存，记录在键就在；保留与清理策略归 T001 与记录生命周期的任务。
- docs/07 第 7 节的 `CURSOR_EXPIRED`：合同没写状态码，由实现分页的任务登记进码表。
- 各创建接口（T001 与 M4 的三个）用 `idempotency.create_once`，并把校验后的请求模型交给它。

## 偏航自检

1. 对应任务：T020。
2. 合同外新增：没有。错误码表是实现细节，不是合同枚举；新码都是 docs/07 列出的状态或合同点名的码。
3. 绕开规则向量：本任务没有向量；载荷哈希的规范化与参考实现一致。
4. 界面令牌与文案：本任务没有界面。
5. 为了通过改测试：没有。
6. 顺手做任务外的事：所有引擎固定 READ COMMITTED 是幂等层正确性的前提（审核 R1-01），没有做别的。
