# T054 中英文界面与国际化目录：审核记录

审核者 Codex（只读，xhigh），规则见 `.claude/skills/codex-review/SKILL.md`；停审以后的做法按人 2026-12-01 交给代理的决定（`reports/evidence/T018/review.md`「停审以后怎么办」）。

## 第 1 片：个人偏好接口

分支 `agent/t054-preferences`。交付 `getPreferences` 与 `setPreferences`（`backend/app/api/preferences.py`，只接受浏览器会话）：语言存在 `users.locale`，其余偏好按工作区与用户存在 `user_settings`；没有保存过时读表的默认值；写入至少给一个字段，给出的字段整体替换；时区必须是 IANA 名，`secret` 的覆盖只能是 `disabled`；写入方先对工作区行加 `FOR NO KEY UPDATE`（ADR-031 第 2 条，这是 T018 留给“最先实现偏好写入的任务”的后续待办）。前端的国际化库、语言切换与组件测试是第 2 片。

开审前的变异检验（测试解释器 Python 3.12.14（uv），PostgreSQL 17 容器 tv-pg17；命令 `uv run --frozen python -m pytest -q -p no:cacheprovider tests/security/test_preferences_api.py tests/contract/test_auth_contract.py`）：
- 受测提交 `7393b4f`：11 处抓到 10 处。日志 `reports/runtime/mutants-20261202T154231Z-t054a/mutants.log`，SHA-256 `c7b0acac7bd0ab6e56a6b75016c0162bde69f0a9e526095a91689c6ff2268db6`。没抓到的是“读取时不按用户连接 `user_settings`”：没有用例让同一工作区的另一个成员有偏好行。
- `e2e270d` 补用例：另一个成员在本工作区存过偏好，我没存过，读到的是默认值。重跑这一处抓到，日志 `reports/runtime/mutants-20261202T154329Z-t054a-b/mutants.log`，SHA-256 `11d62efbc0a488050a1fd303ba8bf40cee6ee55ca7d1af3c30433fcac91879ba`。

### 第 1 片第 1 轮

- 审核的提交：`origin/main...` T054 开工记录的提交
- 结论：changes_requested；高 1、中 5、低 0；后续待办 1 条
- 原始结果：`reports/runtime/codex-review-20261202T154356Z-r1.5kM5Zo/review.json`，SHA-256 `5a4c5c16be20c037570c5ed5b93f3ee81d8702d25888b4fd95800ad577e360e0`

| 编号 | 级别 | 问题 | 核实 | 处理（`e6f4265`、`82ae255`） |
|---|---|---|---|---|
| T054-01 | 中 | 库里只要求 `default_ai_policy` 是对象；已有的 `{"article": null}` 这类值（出口按 disabled 处理）会让读取 500，只改语言的写入也因此回滚 | 成立 | 读取按出口的解释（`app.ai.policy`）：不是三种策略之一的值与任何 `secret` 覆盖显示为 disabled，不是资源类型的键不返回；`appearance` 里合同不允许的项也不返回。用例：库里写入这样的行，读取成功、显示如上，只改语言的写入成功 |
| T054-02 | 中 | 认证会先更新并锁住过时的会话行，改语言再等用户行；另一设备改密码先锁用户行、再撤销其他会话（含前一个会话），两者可能死锁 | 成立 | 改密码先撤销其他会话、再写用户行，与认证、改语言的顺序一致（先会话行、后用户行）。用例：同一账户两个会话，一个改语言停在写用户行之前，另一个改密码等它的会话行，放行后两者都 200；恢复旧顺序的变异会死锁 |
| T054-03 | 中 | `ZoneInfo(name)` 会接受 `posix/Europe/Berlin` 这类依赖服务器目录布局的名字 | 成立 | 只认 `available_timezones()` 列出的 IANA 名与别名，并去掉某些系统也列出的 `localtime`、`posixrules`；用例：这四种都 422 |
| T054-04 | 高 | OpenAPI 3.1 的 integer 按数值判断，`18.0`、`1.8e1` 合法，`StrictInt` 却拒绝 | 成立 | 接受数值为整数的 JSON 数字并存为整数，仍拒绝字符串、布尔值与带小数部分的数；用例用原始 JSON 覆盖 `18`、`18.0`、`1.8e1`、`18.5`、`"18"`、`true` |
| T054-05 | 中 | 并发用例看不出锁的先后与强度：另一连接看不到未提交的写入，锁加强成 `FOR UPDATE` 也能通过 | 成立 | 等锁时核对写入方还没有在 `users`、`user_settings` 上取得行排他锁（锁在写之前）；另加对照：持有 `FOR KEY SHARE`（外键检查用的锁）时写入照常完成 |
| T054-06 | 中 | 合同比对跳过字典的键枚举与值模式，删掉 `local_only` 也测不出 | 成立 | 比对加上 `propertyNames` 的枚举与 `additionalProperties` 的模式；用例：三种策略都能写入并读回，普通类型写非法值 422 |

后续待办（报告，不改）：docs/07 第 8 节说阅读偏好 V1 只存在当前浏览器，与 OpenAPI 对 `appearance`“随账号同步到各个设备”的说明矛盾；按事实来源的顺序以 OpenAPI 为准，文档留待修订。

变异检验（受测提交 `82ae255`）：19 处（加了 10 处：恢复旧加锁顺序、读取不做容错三处、按文件判断时区、允许本地链接、字号严格整数、字号接受字符串、锁加强为 FOR UPDATE、锁挪到写入之后），不改入变异时退出码 0；19 处都抓到。日志 `reports/runtime/mutants-20261202T155442Z-t054a-r1/mutants.log`，SHA-256 `5f4b43b726bce0a945ed9d2393bc7375057d4c34fa217870cc4f4d50d6b7412a`。

高、中级条数：6。
