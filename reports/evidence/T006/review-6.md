# T006 第 6 片审核记录：抓取受阻以后重新抓取（ADR-052）

本片叠在第 5 片 `agent/T006-assets` 上（审核范围是相对它的三点差异），审核合同是 ADR-052 第 1–5 条，以及它引用的 ADR-040（`retryJob` 的界、`invalid_state`）、ADR-050 第 1、4、5 条、docs/07 第 2 节与第 73 行、docs/16 的 `retryJob`。

本片的改动：
- 新文件 `backend/app/api/resources.py`：`refreshResource`，只有 `content` 目标的一种情形。
- `backend/app/api/schemas.py`：`RefreshRequest`；`backend/app/main.py`：接上路由；`backend/app/fetching.py`：`_fetchable` 改名 `fetchable`（接口问的是同一个问题）。
- `tests/contract/test_auth_contract.py`：`RefreshRequest` 与合同的模式比对；`refreshResource` 先于 R017 只提供一部分（`SERVED_IN_PART`）。
- 新文件 `tests/security/test_refresh_api.py`。
- ADR-052、docs/29、`MANIFEST.json`。

审核之前：`tests/security/test_refresh_api.py` 35 个与 `tests/contract`、`tests/unit` 835 个通过（`-W error`）；ruff、mypy 通过。

审核：Codex 的用量在 2026-12-08 17:06（PST）到了上限，最早 2026-12-09 23:41 可以再用；第 4、5 片的审核排在前面，本片随后。审核开始以前先做了变异测试（下一节）。
