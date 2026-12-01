# T018 审核记录

T018（隐私与外发策略）分片实现，叠在 ADR-028（PR #15）之上，ADR-028 合并之前不合并。规则见 `.claude/skills/codex-review/SKILL.md`，T018 属于隐私路由，审核强度 xhigh。

## 第 1 片：日志与错误不带 SQL 参数与数据库回显的值（ADR-028 第 1 条，S-M7）

分支 `agent/t018-log-redaction`。

### 第 1 轮

- 审核的提交：`d4d2dd4...e277e71`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 2 条
- 原始结果：`reports/runtime/codex-review-20261201T050044Z-r1.jmHrd6/review.json`，SHA-256 `b0fe21b59bf26ddb348c9a7f01a7a9f5dfe5a5e859704844332bc0956e2716c6`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R1-01 | 高 | Starlette 发完 500 后重新抛出，Uvicorn 的错误日志连同 traceback 记下回显的值 | 成立 | 进程级的日志记录工厂：任何记录带的异常与作为参数的异常都换成摘要（`backend/app/logsafe.py`），API、worker、迁移命令启动时都装上；用真实的 `techvault serve`（Uvicorn）检查整个进程输出 |
| R1-02 | 中 | 连接池复位失败的日志绕过应用的处理器 | 成立 | 同上，记录工厂覆盖所有记录器；用例按连接池、Uvicorn、worker 三个记录器各发一条带真实数据库异常的日志 |
| R1-03 | 中 | 只留最内侧五帧会丢掉业务调用位置 | 成立 | 先留本项目代码的最内侧三帧，再留依赖库的两帧；用例断言摘要带发起查询的函数与行号 |

后续待办：
- `RuntimeRoleError` 的处理器记下异常文字（数据库角色名与固定提示，不含请求内容）；记录工厂现在把作为参数的异常换成摘要，这里也只剩类型。
- PostgreSQL 服务端自己的错误日志是另一个出口；部署验收（T036、T021）时核对数据库容器的日志策略。

变异检验：6 处变异（去掉 exc_info 的替换、去掉参数的替换、两处安装都去掉、不留本项目帧、去掉 `hide_parameters`、处理器改回记异常文字）全部被抓到。

### 第 2 轮

- 审核的提交：`d4d2dd4...708e756`，重点是 `e277e71..708e756`
- 结论：changes_requested；高 2、中 2、低 0；后续待办 1 条（PostgreSQL 服务端日志，第 1 轮已记）
- 原始结果：`reports/runtime/codex-review-20261201T050733Z-r2.GHqXnD/review.json`，SHA-256 `5e8de7934d813a1c468bd3877d2f997a30e4c143d068e109cb4a1ec7bbd25743`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R2-01 | 高 | `techvault migrate` 失败时，Python 自己把诊断打到 stderr | 成立 | 安装时一并换掉 `sys.excepthook` 与 `threading.excepthook`，只打摘要；用不存在的哨兵库名真跑一次迁移 |
| R2-02 | 高 | asyncio 把异常的 repr 写进消息正文，工厂沿用正文 | 成立 | 带异常的记录改用固定消息（记录器、代码位置、摘要），不沿用正文；用例经过 asyncio 的默认异常处理器 |
| R2-03 | 中 | wheel 安装后业务帧落在 site-packages，被当成依赖帧 | 成立 | 按 app 包的实际根目录认业务帧；用例模拟 wheel 布局 |
| R2-04 | 中 | 连接池用例没触发真实的复位失败 | 成立 | 在测试引擎的 reset 监听器里执行会回显哨兵的转换，由 SQLAlchemy 自己处理失败 |

变异检验：共 9 处变异全部被抓到。高、中级条数：3、4。

R2-01 的修复（摘要化的 excepthook）一开始把配置错误的提示也藏掉了，已有的 `tests/unit/test_cli.py` 抓到了这个回归。改法：自己写、不含使用者内容的异常标为 `SafeMessage`（`ConfigError`），摘要保留它们的文字；pydantic 的校验错误改包成只列字段路径与提示的 `ConfigError`，不带输入值（配置里有数据库密码），并补了“只报字段、不回显值”的用例。

### 第 3 轮

- 审核的提交：`d4d2dd4...d0a5c3f`，重点是 `708e756..d0a5c3f`
- 结论：changes_requested；高 1、中 2、低 0；后续待办 1 条（PostgreSQL 服务端日志，已记）
- 原始结果：`reports/runtime/codex-review-20261201T051725Z-r3.FEmtZD/review.json`，SHA-256 `3cb4c18ed8215fb3acf6fc49ea9935c27e8c494f71e3d5666b000f379dce1b3b`

| 编号 | 级别 | 问题 | 核实 | 处理 |
|---|---|---|---|---|
| R3-01 | 高 | 配置校验错误沿用 pydantic 的 msg，URL 解析错误会带出整个 netloc（含密码） | 成立 | 只列字段路径与错误类型；用端口分隔符写错、带哨兵密码的 `database_url` 真跑 `techvault migrate` |
| R3-02 | 中 | 异常组里的数据库错误丢了 SQLSTATE 与查询位置 | 成立 | 摘要有界、去重地遍历原因、上下文与异常组成员 |
| R3-03 | 中 | 没有用例能抓住线程钩子被去掉 | 成立 | 在独立子进程里让真实线程抛出带哨兵的异常 |

变异检验：共 12 处变异全部被抓到。高、中级条数：3、4、3。
