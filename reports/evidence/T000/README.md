# T000 建立仓库、锁定依赖、接入规格基线：证据

- 分支 `agent/t000-scaffold`（基于 `agent/adr-011-contract-erratum`），父提交 `22c8eba`（ADR-014）。
- 验收：“仓库里有真实的依赖锁文件与可运行的空壳应用；docs、reference、design 三档通过，db 档在 PostgreSQL 17 上通过；没有空的成功测试命令。”

## 环境（步骤 1）

| 项 | 实际版本 | 规格（docs/40 §1、docs/20 §1） |
|---|---|---|
| 系统 | Ubuntu 26.04.1 LTS，内核 7.0.0-44 | 24.04 LTS 或更新的 LTS（用户确认后文档已改） |
| Python | 3.12.14（uv 管理的 `.venv`，`.python-version` 为 3.12） | 3.12 |
| uv | 0.12.19 | 有 |
| Node | 项目用 v24.22.3（Krypton LTS，nodejs.org 官方包，SHA256 校验通过，解压在 `~/.local/opt/`）；系统自带 v26.8.1 不是 LTS 构建，未改动 | Node 24 LTS |
| npm | 11.19.1 | — |
| Docker / Compose | 29.1.3 / 2.40.3 | 有 |
| PostgreSQL | 17.12，pgvector 0.8.7，pg_trgm 1.6（容器 tv-pg17，镜像 `pgvector/pgvector:pg17@sha256:b513c485…`） | 17 + pgvector + pg_trgm |

## 依赖与锁文件（步骤 2）

- Python：`uv.lock`（工作区根是虚拟项目，成员 `backend`）。运行依赖 fastapi 0.163.0、uvicorn 0.54.0；开发依赖 pytest、httpx2、jsonschema、types-jsonschema、ruff、mypy。`exclude-newer = 2026-11-15`：只取发布满两周的版本。
- Node：`package-lock.json`（npm 工作区 `frontend/apps/web`、`extension`），安装时 `--before=2026-11-15`。react 19.3.1、vite 8.3.8、typescript 6.0.3、eslint 10.15.0、typescript-eslint 8.72.2、prettier 3.10.1。`npm audit`：0 个漏洞（minimatch 的 GHSA-g3hv-75wg-m249 用 overrides 升到 ^11.0.1，typescript-eslint 8.73.0 起自带同样的升级，届时删掉 override）。
- `.nvmrc` 24.22.3，`.npmrc` engine-strict，`engines.node` 为 `>=24.11.0 <25`。

## 空壳应用

- `techvault serve`：FastAPI，只提供合同里的 `GET /health/live`（返回 `{"status":"ok","schema_version":"0001"}`，不带 Server 头）；框架自带的 /docs、/redoc、/openapi.json 关闭。
- `techvault worker`：启动后等待，收到 SIGTERM 或 SIGINT 干净退出（退出码 0）；领取任务属于 T019。
- 网页 `frontend/apps/web`：React + Vite，文案取自 `contracts/i18n`，样式只用 `design/tokens.css` 的令牌，语言按 docs/37（偏好优先，否则浏览器语言，非中文用英文）。
- 扩展 `extension`：MV3 清单，名称与说明经 `_locales` 由 `contracts/i18n` 生成。

## 验证

| 命令 | 结果 |
|---|---|
| `npm run check`（G1：eslint、prettier、tsc、vite build、扩展构建、ruff、ruff format、mypy strict） | 退出码 0 |
| `npm test`（网页 4 条、扩展 2 条，node:test） | 退出码 0 |
| `uv run python -m pytest tests/unit tests/contract -q -W error`（G2） | 9 通过 |
| `scripts/verify.py`：manifest 310 个文件、docs 208、reference 364、design 50、db 29（PostgreSQL 17.12）、prototype 37 | 全部 PASS，退出码 0，结果在 `reports/runtime/t000-final-*` |
| 生产 CSP 下用 Chromium 打开构建产物（zh-CN、en-US、fr-FR） | 中文环境显示中文全名与口号，其余显示英文；背景为 --bg 令牌；控制台无错误、无 CSP 违规 |

**防护确实会拦（变异测试，做完已还原）：**
- JSX 裸文字、`{"文字"}`、带文案的 title 属性：eslint 报 3 处。
- 不存在的文案键：tsc 报错。
- 合同外的路由：`test_every_served_operation_is_in_the_contract` 失败。
- schema 版本与建表脚本不符：`test_expected_schema_version_matches_the_ddl` 失败。
- ADR-014 的状态检查：completed_tasks 与任务表不符、依赖未完成就标 done、current_task 依赖未完成，三种都失败。

**过程中发现并修正：** 根目录 package.json 一开始带 `"type": "module"`，使 `design/command-core.js`（UMD 脚本）被当成 ES 模块而崩溃，design 档因此失败。改为根目录不声明 type、ESLint 配置用 `.mjs`，两个工作区自己声明 module。

## 偏航自检
1. 对应任务：T000。
2. 合同外新增：没有。只实现了合同里的 `/health/live`，测试保证应用不提供合同外的操作。
3. 绕开规则向量：没有，本任务不涉及规则。
4. 界面令牌与文案：网页只用令牌、文案全部来自 contracts/i18n，并由 lint 规则强制。
5. 为了通过改测试：没有改 validation/ 下的测试（ADR-014 是上一个独立提交，理由见 docs/26）。
6. 顺手做任务外的事：没有。readiness、迁移命令、错误信封、命令栏都留给各自的任务；tests/ 下只建了有真实用例的 unit、contract 两个目录。

## 补充（同日，用户确认环境版本之后）
- Node：在默认的 Node 26.8.1 上，`npm ci`（关闭 engine-strict）、`npm run check`、`npm test`、命令核心 145 条结果与 Node 24 相同，锁文件不变。唯一的阻碍是 engines 的上限 `<25`，已改为 `>=24.11.0`；生产与 CI 仍按 `.nvmrc` 用 24 LTS，`@types/node` 固定在 24。
- main 保护：私有仓库在免费套餐下用不了分支保护与规则集（API 返回 403）。已在本机 `.git/hooks/pre-push` 拒绝推送或删除 main，演练结果：推 main 退出码 1、删 main 退出码 1、推工作分支放行。
