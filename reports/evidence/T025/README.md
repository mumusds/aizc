# T025 认证、会话与工作区隔离 — 证据

- 日期：2026-11-29；分支 agent/t025-auth-isolation，基于 main f24d07e
- 环境：Ubuntu 26.04 虚拟机，Python 3.12.14（uv），Node v26.8.1，PostgreSQL 17.12 + pgvector 0.8.7（容器 tv-pg17）
- 数据库：TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:dev@127.0.0.1:55432/postgres（本机开发容器，合成数据）
- 新增生产依赖：sqlalchemy 2.1.8、alembic 1.20.1、psycopg[binary] 3.3.9、argon2-cffi 25.1.0（发布满两周，uv exclude-newer）

## 验收对照

| 验收条件 | 证据 |
|---|---|
| 应用用非 owner、无 BYPASSRLS 的角色连接 | tests/integration/test_runtime_role.py：运行角色属性；以超级用户或迁移角色连接时引擎拒绝（RuntimeRoleError） |
| 每个请求在事务内 SET LOCAL 工作区与用户 | app/auth.py authenticated_transaction；test_context_lasts_only_for_its_transaction；test_vault_flag_comes_from_the_callers_own_key_through_row_level_security |
| 连接池归还前清理会话级设置 | app/db.py reset 监听；test_pool_resets_session_level_state_before_reuse |
| 跨工作区读写、关系、搜索、对象下载被拒 | 数据库层：validation/test_database_live.py 全部 29 例在迁移出的库上重跑（tests/integration/test_database_isolation.py）；接口层：会话与令牌的跨工作区用例（tests/security）。资源、关系、搜索、对象下载的接口还不存在，由各自任务补接口层用例 |
| validation/test_database_live.py 在 PostgreSQL 17 上通过 | verify db 档 29/29；tests/integration 37/37 |

## 门禁（工作区状态，提交前）

见 logs/。每条命令的退出码：

```
verify manifest/docs/reference/design/db/prototype  exit=0（336 文件 / 208 / 364 / 50 / 29 / 37）
npm run check (G1)                                  exit=0
npm test                                            exit=0
pytest tests/unit tests/contract (G2)               exit=0  44 passed
pytest tests/integration (G3)                       exit=0  37 passed
pytest tests/security (G6)                          exit=0  26 passed
gen_docs.py --check                                 exit=0
uv lock --check                                     exit=0
```

pytest 均带 -W error。

## 变异测试

17 处故意改坏，全部被测试抓到，源文件 md5 还原一致：去掉 SET LOCAL、CSRF、Origin、scope 检查；令牌、会话撤销不按工作区与用户过滤；
接受已撤销的会话或令牌；去掉初始化的咨询锁；去掉连接池复位；去掉运行角色检查；未知用户跳过 Argon2；去掉登录限速；Cookie 去掉 HttpOnly；
令牌授予超出自己的权限；改密码不让其他设备下线；校验错误回显输入。

## 命令行全流程

logs/cli-e2e.log：techvault migrate（迁移角色）→ 授权 → techvault serve（运行角色）→ bootstrap 201 → me 200 → createToken 201 →
令牌调用 me 200、listTokens 403 → logout 200 → me 401 → 再次 bootstrap 409；服务日志里没有初始化密钥与数据库密码。

## 打包

uv build 出的 wheel 含 app/migrations/sql/0001_initial.sql，内容与 database/001_initial.sql 逐字节一致（仓库里是符号链接）。

## 决定与取值

- ADR-016：sessions 加 client、last_seen_at（用户同意改表）；数据库归迁移角色所有；Alembic 版本表在 alembic 模式。
- Argon2id：argon2-cffi 默认（RFC 9106 低内存档 t=3、m=64 MiB、p=4），密码先 NFKC。
- 会话 30 天；last_seen_at 最多每 5 分钟写一次。
- 限速：用户名 5 次/15 分钟，地址 50 次/15 分钟，初始化 10 次/15 分钟，改密码 5 次/15 分钟；进程内存，重启清零。
- CSRF 令牌 = HMAC-SHA256(会话密钥, 固定上下文)，不存库；带 Cookie 的写请求还要 Origin 等于 public_origin。
- 用令牌登出会撤销该令牌；令牌只能创建不超出自身权限的令牌。

## 遗留

1. 登录页：T025 列了设计 w19-auth，但步骤与验收只有后端；T055（M5）只管邀请注册。M1 的网页任务需要登录，建议在第一个网页任务前补一个登录页任务或并入 T037。错误提示需要 contracts/i18n 新增文案键（合同修改）。
2. 地址限速依赖真实客户端地址。部署在 Caddy 后面时要让 uvicorn 信任 Caddy 的 X-Forwarded-For（T036），否则地址维度的限速会作用于整个代理。
3. 资源、关系、搜索、对象下载的接口层跨工作区用例随这些接口的任务补上。

## 原始日志

原始日志在 `reports/runtime/T025/logs/`，不进版本库（ADR-017）。各文件的 SHA-256：

```
fcb88272584b640d130e59254f701e7410e8548482254bd6548cee3ac3d56269  G1-npm-check.log
c53b4e74bb7f0f8a56887fe1d0838798357875d1342dc28e0f767d86206b45f4  G2-unit-contract.log
28b28e6c0fda2242b47580abe7d92051def770e3144af6b62ecaf909df425731  G3-integration.log
c0e0916417badedd48c145f98fc1484352cb4ff14dbb676e9a00b5c9f8d39959  G6-security.log
41b28b5efd7b487c8e0771370c253896b0a1cb5155e01acab2efb454e410fb52  cli-e2e.log
0e5b7e4bf090d3151a1bf32abbf57a99214d0ae47241567021cd7b293440a877  gen-docs-check.log
8df3517221f0c7b892f52f4cc08914b2b75cb9916013263104be39fc3e79867b  npm-test.log
4129e86a835b794e5a14b89abafb83ad555944fb7db5dc64a422ffcd91800da3  uv-lock-check.log
2c236d8d5cd71feb96cdfaa5d3f3dca0923c3a9f5280345089db553de0837957  verify-db.log
ef78be03ad47931711d228f42884c5bf64c94c5327f8a24256067b133b3aa2c7  verify-design.log
259ac26a0350ac23003651ce39985d5ab7bfc80ca004eb079d4a59958d2a2d9c  verify-docs.log
990644938ed5612a3c491b435360710d4804fa540e5db430afa10be2f5f34df0  verify-manifest.log
eb284dfdedd0fc787314d6cf305ea70b9335682c0feeacd6adb222e079ffac6d  verify-prototype.log
5a5d0cba6db6d9a1e30e565cd3dbf386f1b494c14317bdd1024ac86125efb14f  verify-reference.log
```
