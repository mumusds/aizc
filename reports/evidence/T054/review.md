# T054 中英文界面与国际化目录：审核记录

审核者 Codex（只读，xhigh），规则见 `.claude/skills/codex-review/SKILL.md`；停审以后的做法按人 2026-12-01 交给代理的决定（`reports/evidence/T018/review.md`「停审以后怎么办」）。

## 第 1 片：个人偏好接口

分支 `agent/t054-preferences`。交付 `getPreferences` 与 `setPreferences`（`backend/app/api/preferences.py`，只接受浏览器会话）：语言存在 `users.locale`，其余偏好按工作区与用户存在 `user_settings`；没有保存过时读表的默认值；写入至少给一个字段，给出的字段整体替换；时区必须是 IANA 名，`secret` 的覆盖只能是 `disabled`；写入方先对工作区行加 `FOR NO KEY UPDATE`（ADR-031 第 2 条，这是 T018 留给“最先实现偏好写入的任务”的后续待办）。前端的国际化库、语言切换与组件测试是第 2 片。

开审前的变异检验（测试解释器 Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17；命令 `uv run --frozen python -m pytest -q -p no:cacheprovider tests/security/test_preferences_api.py tests/contract/test_auth_contract.py`）：
- 受测提交 `7393b4f`：11 处抓到 10 处。日志 `reports/runtime/mutants-20261202T154231Z-t054a/mutants.log`，SHA-256 `c7b0acac7bd0ab6e56a6b75016c0162bde69f0a9e526095a91689c6ff2268db6`。没抓到的是“读取时不按用户连接 `user_settings`”：没有用例让同一工作区的另一个成员有偏好行。
- `e2e270d` 补用例：另一个成员在本工作区存过偏好，我没存过，读到的是默认值。重跑这一处抓到，日志 `reports/runtime/mutants-20261202T154329Z-t054a-b/mutants.log`，SHA-256 `11d62efbc0a488050a1fd303ba8bf40cee6ee55ca7d1af3c30433fcac91879ba`。
