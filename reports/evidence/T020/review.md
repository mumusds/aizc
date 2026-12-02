# T020 幂等与错误合同：审核记录

审核者 Codex（只读，xhigh），规则见 `.claude/skills/codex-review/SKILL.md`；停审以后的做法按人 2026-12-01 交给代理的决定（`reports/evidence/T018/review.md`「停审以后怎么办」）。

## 第 1 片：错误码表、If-Match 前置条件与错误结构

分支 `agent/t020-idempotency`。交付：
- `backend/app/errors.py` 的错误码表 `CODES`：每个码一个状态码、一个 retryable、一条默认提示；
- `backend/app/precondition.py`：If-Match 与当前 revision 比较，不符 412；
- 只在测试里挂载的路由做的验收：每个码与每种内部失败都以 Error 结构返回、不带埋进去的哨兵；在真实的 `reminders` 表上，If-Match 不符 412 且不改数据，同一 revision 的两次并发写只有一次通过。

开审前的变异检验（受测提交 `106d748`，测试解释器 Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17）：
- 命令：`uv run --frozen python -m pytest -q -p no:cacheprovider tests/unit/test_precondition.py tests/contract/test_error_contract.py tests/integration/test_preconditions.py`
- 不改入变异：退出码 0。14 处变异都抓到，每处退出码 1。
- 原始日志：`reports/runtime/mutants-20261202T140431Z-t020a/mutants.log`，SHA-256 `d497f45bec472946c8e7f1d165349c178d433cc5849368ef5cf2d29c2c67b252`。

合同之间的矛盾（报告，不在本任务改）：`createVaultItem`、`createReminder`、`createImport` 的 Idempotency-Key 在 OpenAPI 里是 8–200 个字符，数据库三张表的 `idempotency_key` 是 `varchar(128)`；129–200 个字符的键合同允许、库里存不下。三个接口在 M4，改合同要走 ADR，由人决定。
