# T006 第 10 片审核记录：使用者重试取不到的图片（ADR-071）

本片叠在第 9 片 `agent/T006-images` 上（审核范围是相对它的三点差异）。

审核合同：
- ADR-071 第 1–5 条；
- 它引用的 ADR-052（`refreshResource` 的 `content` 目标、锁与会话的顺序）、ADR-063、ADR-070，docs/09 第 2 节（`partial` 与 `PARTIAL_MEDIA`）。

本片的改动：
- 合同（提交 `ed82aec`）：ADR-071；docs/29 第五十三批；`MANIFEST.json`。
- 实现（提交 `b5a89cd`）：
  - `backend/app/api/resources.py`：`refreshResource` 的第三种情形（`images_left`、`_images`）。
  - `tests/security/test_images_retry.py`（新）：7 个用例。
  - `tests/security/test_refresh_api.py`：“有了版本”的用例原先写入 `{}` 当作文档。重试图片要读当前版本的块，这个替身让接口出错（`KeyError`）。任何版本写入时都整份核对过，所以改为合格的空文档，不在代码里迁就不合格的文档。
- 手写约 35 行代码与 135 行测试。

审核之前的检查，都通过：
- `tests/security/test_images_retry.py` 7 个，`tests/security/test_refresh_api.py` 与 `tests/security/test_images_job.py` 85 个（`-W error`）；
- `tests/unit` 与 `tests/contract` 1299 个；
- ruff、mypy；
- 规格校验 docs、reference、design、manifest、db 五档 PASS；`gen_docs.py --check` 退出码 0。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用。本片的审核排在 T006 第 4–9 片、T007 第 1–14 片与 T046 之后。审核开始以前先做了变异测试与门禁（下两节）。

## 审核之前的变异测试

脚本 `reports/runtime/t006-mutants/mutants-t006s10.py`（SHA-256 `9537f73263d1e6d727deef10000a997a9bdf30d7cbd67159b3cf04ee0ee239f8`）有 12 个变异体，每个去掉或削弱一条规则：
- 情形：从不排；没有当前版本时出错；回收站里的也排；没有可重试的图片也排；
- 还在进行的任务：不看；只看 `queued`；不看 `running`；不看 `retry_wait`；
- 排什么：每次请求一个自己的键（两个会话同时重试排两个）；键不接在最新任务后面；载荷的版本不对；回执不是这个任务。

下面两处改动测试看不出差别，不在脚本里：
- 找最新图片任务的语句不加锁：同时来的两次请求本来就算出同一个键，只排一个任务（锁是与抓取、读取两种情形共用的语句）。
- 回收站的两个条件（`deleted_at`、`library_state`）只去掉一个：放进回收站时两个一起改。

在分离的检出里，每个变异体各跑一次 `tests/security/test_images_retry.py`（`-x -W error`）。

- `b5a89cd`：日志 `t006s10-mutants-b5a89cd.log`（SHA-256 `0f87b11fc1dabb9ffa987adb0f4548518340e1e64d26e226d25ae94293235e41`）。未变异 7 个通过；12 个变异体全部被杀。这一轮期间机器上没有跑别的测试。

## 门禁

`b5a89cd` 上跑了 `scripts/run_gates.py --established`：分离的检出，工作区干净，2026-12-09 07:26–08:01 PST。

| 门禁 | 结果 |
| --- | --- |
| G0 | PASS |
| G1 | PASS（776 + 3） |
| G2 | PASS（1299） |
| G3 | PASS（386） |
| G4 | PASS（190） |
| G6 | PASS（2197） |

结果在 `reports/runtime/20261209T152640-gates/gates.json`（SHA-256 `89e704167afd3062a8f89409b1a5d962ea2d493676a6c0543e29c96bdb4aa89d`），副本在 `reports/runtime/t006s10-gates-b5a89cd/`（不入库）。
