# 开发指南、工程规范与 AI 协作

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 启动顺序

先读 README、START_HERE、AGENTS、goal 和 00/01/04，再按当前阶段读专项文件。文档包不是已实现应用；第一步 M0 才建立可运行代码、lockfile、迁移 runner 和 CI。不要把验证探针复制成生产服务而不重做领域/权限/持久化设计。

环境：Node 24 LTS（生产镜像与 CI 的目标版本，见 `.nvmrc`；本机用更新的 Node 也可以，2026-11-29 在 Node 26 上实测无差异）、Python 3.12（由 uv 安装与管理，系统自带的 Python 版本不影响）、PostgreSQL 17 加 pgvector。2026-11-29 建表脚本已在 PostgreSQL 17.12 加 pgvector 0.8.7 上通过 db 档；这只说明建表脚本可用，不代表所有 npm/PyPI 组合已安装测试。M0 在真实 Ubuntu/Kubuntu 沙箱确认 compatibility，锁定 npm/pnpm lock、uv.lock、镜像 digest 和浏览器构建版本。不要用浮动 latest 部署。[S01](30_SOURCES.md#s01)、[S02](30_SOURCES.md#s02)

## 2. 建仓与安全

在独立空目录使用 Git。已有仓库先 `git status`，保留用户未提交内容；不开全局 destructive cleanup，不 `reset --hard`、不清除 home 文件、不自动切换系统 Python。需要时可以用 sudo 安装系统包（ADR-019），不修改磁盘、网络与系统代理设置；只推送工作分支（ADR-015），不公开发布。

所有依赖装入项目虚拟环境/沙箱。网络不可用时记录 BLOCKED，不伪造 lockfile/版本；真实模型测试默认关闭，开发先用可记录/可失败的 fake provider 验证控制流，生产门禁再要求真实 provider。

## 3. 单任务工程流程

需求 ID → 明确验收 → 设计变化/ADR → 先写失败用例 → 最小实现 → 单元/契约 → 相关集成 → review → 证据 → 原子提交。一个任务只解决一个可观察问题；不趁修小 bug 更换全栈或引入新编排器。

Python 静态检查采用 Ruff 与类型检查器；TypeScript strict；安全 lint 不可忽略。前后端必须通过 JSON契约生成或比对，时间/枚举/可空值统一。数据库 migration 有 upgrade 与可安全回退策略；生产数据回滚不能假设 down migration 总可逆。

## 4. 命令契约

本包已经有 `scripts/verify.py`，档位是 manifest、docs、reference、design、prototype、db、all、release，用法如 `python scripts/verify.py --profile docs`。规格验证是 docs、reference、design、db 四档，prototype 是要用浏览器的附加档，all 依次跑 release 以外的各档。release 在代码/测试缺失时故意失败。

门禁由 `scripts/run_gates.py` 按 quality/gates.json 执行与判定（T032）。各门禁的测试目录与入口由负责该能力的任务建立并接入 CI（ADR-020）：tests/unit、tests/contract、tests/integration、tests/security 已有；tests/e2e 与 `npm run test:e2e`（G4）归 T061，tests/evaluation（G5）归 T029，tests/performance 与 `npm run test:quality`（G7）归 T030，tests/operations（G8）归 T021，审计脚本（G9）归 T099。**先有真实用例再创建命令**，不能建返回 0 的占位脚本。入口建立之前对应门禁是 NOT_RUN，挡住列了它的里程碑出关，也不能通过最终门禁。

G5 调用真实模型，会产生费用（ADR-036 第 12 条）。只经 `scripts/run_gates.py`（`--gates G5`）运行：执行器要 `TECHVAULT_RUN_LIVE_TESTS=1` 与分支和 origin 上 main 都有效的人签名计费授权才启动它。`tests/conftest.py` 再挡一次，G5 的用例在调用之前也再查一次：要运行 tests/evaluation 里用例的运行必须运行它的全部（`tests/live_model.py` 的 REQUIRED 列出的用例各一次，其中每个文件都有用例），带 `--run-live` 的运行只运行它，用 `-k`、`-m`、`--deselect`、`--ignore`、`-o python_files`（包括经 `PYTEST_ADDOPTS` 传入的）、只给其中的文件或另加别的用例，都在第一个用例之前以用法错误结束（G5 只凭评测集通过，ADR-025）；缺下面任何一项也一样，提示里不出现所给的值：`--run-live`；不带 `--showlocals`（失败时的局部变量里可能有密钥）；不用 `python -O`（核对靠断言，-O 会去掉断言）；`TECHVAULT_RUN_LIVE_TESTS=1`；模型与金额，即 `TECHVAULT_LIVE_BASE_URL`（https，有主机，不带凭据、查询与片段）、`TECHVAULT_LIVE_MODEL`（这两项会明文保存与显示，都不能含密钥）、`TECHVAULT_LIVE_API_KEY`（单独的、有额度上限的测试密钥，docs/40）、`TECHVAULT_LIVE_INPUT_PRICE` 与 `TECHVAULT_LIVE_OUTPUT_PRICE`（服务商的价格，美元每百万词元）、`TECHVAULT_LIVE_DAILY_BUDGET`（美元，这次运行的工作区的每日预算），金额都大于零、能按原值作为 JSON 数发出，并且 setAISettings 收得下（价格不超过 10000、最多四位小数，预算不超过 1000000、最多两位小数）；最后是计费授权，与执行器一样取 origin 上的 main 核验，核验之后 main 不能又有新提交；核验时去掉会让 git 指向别的仓库的变量（`git rev-parse --local-env-vars` 列出的 GIT_DIR、GIT_INDEX_FILE 等，比如从别的仓库的钩子启动时）与 TECHVAULT_LIVE_*，只问本仓库自己配置的 origin：全局或系统配置用 `url.<base>.insteadOf` 把它改写成别的地址，或另加 `remote.origin.url`，都不批准（凭据助手照常用）；git、文件或验签出错也不批准。每次调用发送前按所填价格与词元上限预留，剩下的预算不够就不发；服务商实际收得更高时，实际费用会超出预留与预算（ADR-036 第 3 条）。每次运行用一个新工作区，预算不跨运行累计；总花费由测试密钥自己的额度上限兜底。G5 的用例经正式适配器调用模型，并核对没有用替身：请求由正式适配器经网络发出，没有走替身的最后一跳，服务商的回复写明了模型版本，`send` 交给调用方的回复与它的状态和版本一致，运行记下模型、用量与费用，不记密钥（`tests/live_model.py`）；这次调用的模型、服务商回复里写的模型版本、`send` 交给调用方的状态与版本、词元与费用写到 `reports/runtime/g5/`，已发出却失败的调用也写（连同服务商回复的状态与模型版本），不含密钥与文本（密钥按原样、JSON 转义与百分号编码后的样子都查）。保存设置或调用时抛出的异常只以类型传出（Blocked 带它的固定原因），不带消息与回溯，因为其中的参数可能含密钥。同样的步骤在 G6 里对本机的 https 记录端点验证，不连真实模型、不产生费用（`tests/security/test_live_model_entry.py`）。评测集由人提供并签名（ADR-025），在 T099 接入；在那之前 tests/evaluation 里核对评测集的用例失败，G5 不会只凭这一次调用通过。

## 5. AI 协作与上下文

主 agent 维护 `.ai/state.json`、tasks/BACKLOG.json 与 evidence ledger；每轮说明本轮目标、改动、执行测试、结果、下一项。上下文压缩后先读状态与最近真实日志，不重复从头重写计划。

使用一个 goal/loop supervisor。并行 worker 按模块使用独立 worktree，禁止同时写同一 migration/API契约；由主 agent 合并。审计 agent 使用新的上下文与只读权限，直接查代码和执行有界验证，不只阅读实现者的成功总结。独立 session 不是 OS 沙箱，要靠实际文件/网络权限约束。[S17](30_SOURCES.md#s17)

## 6. 变更与证据

提交格式可用 `feat(search): ... [R012]`；不要求为了形式把代码碎成无法回滚的几十个提交。每提交含功能与对应测试，不含 .env/私密夹具/生成缓存。变更 API/DDL 需同步 docs/contracts/fixtures，运行规格检查。

每轮保存命令、退出码、git SHA、环境和日志路径；失败用例不能删掉后说修复。第三方故障不重写需求为“无需连接成功”；报告环境阻塞。

<!-- 2.0 增补 -->

## 2.0 增补

**环境**：开发在专用虚拟机里进行，见 [自主开发与防走偏](40_AUTONOMOUS_DEV_VM.md)。

**目录**：见 [架构](04_ARCHITECTURE.md) 第 10 节。

**常用命令**：

```bash
python scripts/verify.py --profile docs|reference|design|prototype|db|manifest
python scripts/gen_docs.py            # 改了合同之后重新生成文档里的表格
python scripts/gen_docs.py --check    # 只检查，不写文件
node design/command-core.test.mjs     # 命令核心的 JavaScript 实现过向量
```

应用工程（T000 起）。Node 至少 24.11（`engines`，`.npmrc` 开启 engine-strict）；生产与 CI 用 `.nvmrc` 里的 24 LTS，`@types/node` 也固定在 24，代码用到 Node 24 没有的接口时类型检查会报错。Python 由 uv 按 `.python-version` 用 3.12。依赖锁在 `package-lock.json` 与 `uv.lock`：

```bash
npm ci && uv sync --frozen            # 按锁文件安装
npm run check                         # G1：lint、格式、类型、构建（含 Python 的 ruff 与 mypy）
npm test                              # 前端与扩展的单元测试
uv run python -m pytest tests/unit tests/contract -q   # G2
uv run python -m pytest tests/integration -q          # G3 的应用部分，要 TECHVAULT_TEST_DATABASE_URL
uv run python -m pytest tests/security -q             # G6，同上
uv run techvault migrate                              # TECHVAULT_CONFIG_FILE 指向迁移角色的配置
uv run techvault serve                # 本地起接口，TECHVAULT_CONFIG_FILE 指向应用配置（docs/21 第 4 节）
uv run techvault worker
npm run dev -w frontend/apps/web      # 网页开发服务器
```

**代码生成**：接口类型由 `contracts/openapi.yaml` 生成；命令菜单与枚举显示名由 `contracts/commands.json`、`contracts/enums.json` 生成；文案由 `contracts/i18n/` 提供。这些生成物不手改。

**提交**：一个任务一个或几个原子提交；提交信息带任务编号；改了合同的提交带决定记录编号。
