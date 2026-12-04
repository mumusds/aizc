# T001 命令栏存入：证据

- **验收**：`tasks/BACKLOG.json` 的 T001 与需求 R001，按 ADR-038 改过的文字。
- **依据**：
  - 文档：docs/02 第 2 节，docs/07 第 2、7 节，docs/09 第 1–5 节与“链接分类”，docs/31 第 5 节，docs/32 第 4、5 节。
  - 决定与 ADR：D06、D07、D09、D12；ADR-024（幂等层与存入收据分开验收）；ADR-037（回执每一项的标题与类型、回执的文案键）；ADR-038（回执区域的截图比对并入 T099）。
- **审核记录**：
  - 第 1 片 `reports/evidence/T001/review-api.md`，第 2 片 `review-receipts.md`，第 3 片 `review-e2e.md`；
  - ADR-037 `reports/evidence/ADR-037/review.md`，ADR-038 `reports/evidence/ADR-038/review.md`。

## 分片与合并

| 片 | 内容 | 分支 | PR | 合并 |
|---|---|---|---|---|
| 合同 | ADR-037：`getIngestion` 每一项的标题与类型，回执的文案键 | `agent/t001-receipt-adr` | #49 | 人 |
| 合同 | ADR-038：回执区域的截图比对并入 T099，T001 比回执行的四项内容 | `agent/t001-screenshot-adr` | #51 | 人 |
| 1 | `createIngestion`、`getIngestion`、`classify_url`、链接识别、worker 的首个任务、任务类型的失败记录与末次租约的回收 | `agent/t001-ingest` | #50 | 代理 |
| 2 | `getIngestion` 的标题与类型（ADR-037）；首页存入模式的回车、命令栏下的回执 | `agent/t001-receipts` | #52 | 代理 |
| 3 | 端到端测试（真实的接口与 worker，三种引擎）；端到端夹具的启停与测试库的清理（`tests/e2e/backend.py`、`tests/conftest.py`）；本证据与任务状态 | `agent/t001-e2e` | 本 PR | 代理 |

## 验收对照

| 要求 | 用例 |
|---|---|
| 输入 “ai 编程 https://github.com/xxx/xxx” 回车，不要求选分类 | E2E `tests/e2e/ingest.spec.ts::a link, text with a link and a long text become rows with their types, followed until the worker is done`（中文与英文，三种引擎）；`frontend/apps/web/src/receipts.test.tsx::Enter in save mode sends the text with a key of its own, …` |
| 服务器写入成功后才显示“已存入” | `receipts.test.tsx::Enter in save mode … says 已存入 only after the 202`、`a 200 with a receipt in it is no 202`、`a 202 whose body is no whole receipt is unknown, not saved`；E2E `已存入 only after the server answered, …`（拦住 202，正在存入时没有“已存入”） |
| 回执里能看到按 `url_kind.json` 识别出的类型 | `tests/unit/test_links.py::test_the_kind_is_the_vector_s`（14 条向量，逐条参数化）；`tests/security/test_ingestions_api.py::test_an_item_shows_before_the_worker_the_type_and_title_the_worker_gives_it`；E2E 第 1 条（项目、视频、网址、片段的类型标记） |
| 刷新后仍在，并能用命令栏搜索找到 | E2E `what was saved is still there after a refresh, and the command bar's search finds it`；`test_ingestions_api.py::test_a_link_with_words_is_accepted_at_once_and_becomes_a_project_the_search_finds` |
| 直接调用接口、短输入里的强信号明文：422 `secret_in_plaintext`，不落库、不入队、日志里没有正文 | `test_ingestions_api.py::test_a_short_input_with_a_plaintext_secret_is_refused_and_leaves_nothing`、`test_a_plaintext_secret_is_refused_as_such_whatever_else_comes_with_it` |
| 同一次普通链接存入，还没有取到网页标题时，回执行的类型标记、标题、说明与状态和原型相同（ADR-038） | E2E `the row says what the prototype's says for the same save (ADR-038)`（中文与英文，三种引擎） |
| 同键同载荷返回同一收据，同键不同载荷 409 | `test_ingestions_api.py::test_the_same_key_with_the_same_body_replays_and_with_another_conflicts` |
| 在真实 PostgreSQL 上的并发：同键同载荷两个都 202、同一收据、一份记录一个首个任务；同键不同载荷一个 202 一个 409，存下的原文与载荷哈希属于 202，首个任务只有一个，之后各重放一次结果不变；两个工作区同一个键各自得到收据 | `test_ingestions_api.py::test_concurrent_requests_with_one_key_make_one_ingestion_and_one_first_job`、`test_the_stored_payload_hash_is_the_winner_s_whole_body`、`test_two_workspaces_with_one_key_each_get_their_own_receipt` |
| 回执条目显示每一项的状态，并随任务推进更新（轮询） | `receipts.test.tsx` 的轮询用例（排队、处理中、完成；失败、取消；读不到、挂起、清空、十分钟上限、换页以后）；E2E 第 1 条（先扣住 worker，回执行显示排队；放开后跟到完成，再按 202 给的编号读回存入记录，状态 completed、各项 succeeded） |
| 断网时保留输入并提示未存入，不显示成功 | `receipts.test.tsx::offline, nothing is sent: …`；E2E `… offline nothing is sent and the input stays` |
| 合同测试：用 OpenAPI 校验 `createIngestion` 的真实请求与 202、409 回应 | `test_ingestions_api.py`：拿到 202 或 409 的请求由 `Saver.request_ok` 按合同的参数与请求体校验；经 `Saver.save` 返回的 202 回应都由 `contract.check` 校验，`test_the_same_key_with_the_same_body_replays_and_with_another_conflicts` 校验 409 回应；`tests/contract/test_auth_contract.py` 的模型与访问规则 |

## 验证

各项最后一次的运行（环境：本机 PostgreSQL 17 容器，Node 24，Playwright 1.63）：

| 范围 | 命令 | 提交 | 结果 |
|---|---|---|---|
| 后端全部 | `uv run --frozen python -m pytest tests --ignore=tests/e2e` | `64d3c22`（第 2 片） | 1407 通过；ruff、format、mypy 通过 |
| 网页全部 | `node --import tsx --test 'src/**/*.test.ts' 'src/**/*.test.tsx'` | `64d3c22`（第 2 片） | 245 通过；eslint、prettier、tsc 通过 |
| 门禁与规格校验 | `scripts/run_gates.py --established`、`scripts/verify.py` 六档 | `a0dae44`（第 2 片） | G0 至 G6、六档都是 PASS；`gates.json` SHA-256 `6b02e036…7c523` |
| 端到端（存入） | `playwright test -c tests/e2e/playwright.config.ts tests/e2e/ingest.spec.ts` | `88d9a6a`（第 3 片；此后只改了下一行的测试） | 三种引擎 30 通过 |
| 测试库与夹具 | `pytest tests/integration/test_test_database.py tests/unit/test_e2e_holds.py` | `3bcac15`（第 3 片） | 7 + 2 通过，测试库的用例连跑三次 |
| 集成测试（G3 的命令） | `uv run --frozen python -m pytest tests/integration -q -W error` | `2c53f46`（第 3 片） | 232 通过 |

第 3 片最终提交的门禁与规格校验写在它的 PR 里。

## 审核

Codex（只读）。数字是每次的高、中级条数之和。

| 部分 | 强度 | 各轮 | 收口复核；之后的复核 | 变异 | 记录 |
|---|---|---|---|---|---|
| ADR-037 | xhigh | 4、7、3、2、2、2 | 1；0 | — | `reports/evidence/ADR-037/review.md` |
| ADR-038 | xhigh | 4、1、2、2 | 0 | — | `reports/evidence/ADR-038/review.md` |
| 第 1 片 | xhigh | 11、9、10、7、5、3、5、5 | 4；3、2、1、0 | 136 | `review-api.md` |
| 第 2 片 | xhigh | 13、9、8、4、4、4 | 5；4、1、1、0 | 101 | `review-receipts.md` |
| 第 3 片 | high | 7、5、3、5、5 | 4；3、2、2、2、0 | 34 | `review-e2e.md` |

第 3 片的复核 3、4 都是 2，连续两次没有减少。按规则，把剩下有争议的范围写成已知边界（测试库的清理测试防不住别的运行故意在 `template1` 或同一把 advisory lock 上加锁），再按它复核一次，通过。

## 已知限制与后续

- **合并顺序**：本分支合入了 ADR-037、ADR-038 两个合同分支，T001 按改过的验收记为完成，所以第 2、3 片要等人合并 #49 与 #51 以后才能合并。
- **待人决定的数值**：回执行的标题字号 15px、说明行间距 2px、状态胶囊的内边距与圆角，是补进令牌表还是改原型（ADR-038），与 ADR-034 的首页外壳一起定。
- **附件**：要等 T048（M4）的上传才能存。现在带附件时回车不发送，命令栏说明原因。
- **主机映射**：用 idna 3.20 的 UTS #46 表，与浏览器所用的 Unicode 版本可能有出入。正文里主机中的中文句号，只有后面还有路径、查询、片段或端口时才算作点。
- **回执的范围**：回执只在这个页面的内存里，按账号与工作区分开。刷新或关闭页面以后就没有了；保存过的内容在搜索里。
- **命令栏不跨页保留**：离开首页，命令栏里的文字与附件都不留。放回过命令栏的草稿，除非原样重新存入，以其他方式离开命令栏后，它的回执都会再次提供它。
- **任务清理**：还没有任务的保留期清理。以后写清理时，要先把被取消的首个任务的结局写到存入记录上，再删任务。
