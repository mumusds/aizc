# 知藏方案、开发配置与长任务自动化审核

> 知藏 · TechVault｜审核报告｜2026-11-29｜基线提交 `9cd27dd`（main）｜文档状态：审核结论与处理计划，不是新的决定。处理以 `docs/26_ADR.md` 里引用本报告编号的 ADR 为准。

本报告回答两个问题：整体方案文档和开发配置有没有问题；让 AI 编程代理用长任务全自动完成整个项目，现在的配置有没有问题。条目编号（A、P、S、C 开头）供 ADR 与提交信息引用。

## 0. 结论

规格本身质量很高，可以继续按它开发：合同、向量、追踪关系在机器层面完全自洽；T025 的实现是真的（门禁全部通过，另做了 17 处变异测试）；数据库的行级隔离地基扎实。

但按 2026-11-29 的配置开全自动长任务，**做不完整个项目，而且有作假与越权的风险**，原因有四类：

1. **没有执行器。** 预算、硬检查点、停止条件全靠代理自觉（A4）。
2. **人的授权与代理的动作无法区分。** 同一个 GitHub 账号与提交身份，没有 CI，没有服务端分支保护；代理自写、自测、自审、自合并，合同修改也一样（A2、A7）。
3. **流程里有必然卡死的地方。** 人按文档批准检查点或授权后 docs 档失败（P-H1）；M0 的门禁要求只有 M7 才产出的东西（P-H2）；若干任务的依赖与验收倒置（P-H3）。
4. **虚拟机不是 `docs/40_AUTONOMOUS_DEV_VM.md` 描述的沙箱。** 免密 sudo、出网代理放行任意网站、留有一把通往另一台服务器的 SSH 私钥（A1）。

建议在继续 T018 之前插一个“护栏阶段”（第 7 节）。

## 1. 方法与证据

**基线。** main 的 `9cd27dd`，Ubuntu 26.04 虚拟机，Python 3.12.14（uv）、Node v26.8.1、PostgreSQL 17.12 加 pgvector 0.8.7（容器 tv-pg17）。

**实际运行过的检查（全部在基线提交上）：**

| 命令 | 结果 |
|---|---|
| `.venv-docs/bin/python scripts/verify.py --profile manifest` | PASS，337 个文件 |
| `… --profile docs` | PASS，208 例 |
| `… --profile reference` | PASS，364 例 |
| `… --profile design` | PASS，50 例 |
| `… --profile db` | PASS，29 例 |
| `npm run check`（G1） | 退出码 0 |
| `npm test` | 退出码 0，2 例 |
| `uv run --frozen python -m pytest tests/unit tests/contract -q -W error`（G2） | 44 passed |
| `uv run --frozen python -m pytest tests/integration -q -W error`（G3） | 37 passed |
| `uv run --frozen python -m pytest tests/security -q -W error`（G6） | 26 passed |
| prototype 档 | 未运行（约 6 分钟，与审核结论无关） |

**分工。** 开发配置与长任务自动化（第 2、5 节）由审核者直接检查。规格与任务计划（第 3 节）、架构与安全（第 4 节）各由一个新上下文、只读的审查代理完成，审核者抽查了其中的高危项。标“已核实”的条目，审核者对过文件与代码；没有标的条目来自审查代理，处理前要先对照代码核实。

## 2. 长任务自动化配置（阻断级）

### A1　虚拟机边界与 docs/40 不符（已核实）

| 实测 | docs/40 的要求 |
|---|---|
| `sudo -n -l` → `(ALL : ALL) NOPASSWD: ALL` | “代理用普通用户运行……不需要 sudo 的地方不给”（第 1 节） |
| 绕过代理直连外网超时，全部流量只能经宿主机上的 HTTP 代理；但这个代理放行任意网站：经代理 `curl https://example.com`、`https://www.wikipedia.org` → 200 | “出站只放行：系统与语言的包管理源、Docker 镜像源、代码托管、代理工具与模型的接口、GitHub 接口。其余默认拒绝”（第 3 节） |
| `~/.ssh/` 里有一把私钥，`~/.ssh/config` 用它连另一台服务器 | “虚拟机里不放……你的 SSH 私钥”（第 2 节） |

从 T005–T007 起，代理要处理任意网页内容，那正是提示注入的入口；放行一切的出网代理加上那把私钥，就是现成的外传与横向移动通道。审核时没有连接那台服务器。

**处理（人）：** 那台服务器若是生产机或你的服务器，私钥移出虚拟机，并在服务器上撤销这把公钥；在宿主机的代理上配域名白名单（`docs/40` 第 3 节，另放行模型权重下载源，见 P-L9）——它在虚拟机之外，虚拟机里拿到 root 也改不了，比虚拟机内的防火墙可靠；撤掉免密 sudo；打快照。docker 组本身等同 root，所以虚拟机之内的文件权限挡不住一个决意越权的代理，真正的信任锚只能放在虚拟机之外（A2）。

**处理结果（2026-11-29，ADR-019）：** 用户决定保留免密 sudo，出网不做域名白名单，保留这把私钥。私钥改由项目的 deny 规则与钩子 `.claude/hooks/protect_ssh.py` 挡住代理访问，剩下的风险写在 ADR-019。人已给这把私钥设了口令（2026-11-29），代理拿到文件也用不了。

### A2　人的授权与代理的动作无法区分（已核实）

- **身份。** 仓库唯一的协作者是 `mumusds`（admin）；PR #1–#6 都由 mumusds 创建、mumusds 合并；所有提交的作者都是 aizc，邮箱是 mumusds 账号的 noreply 地址。连“owner opens merge_to_main”的提交 `cd9af0b` 作者也是 aizc，事后证明不了是人改的。
- **服务端没有保护。** 私有仓库、免费套餐：`gh api repos/mumusds/aizc/rulesets` 返回“Upgrade to GitHub Pro”；分支保护接口 403。本机 `.git/hooks/pre-push` 用 `--no-verify` 即可绕过，令牌本身能推送 main（ADR-015 的“代价”一节已承认）。
- **文件保护不完整。** `.claude/settings.json` 的 `Edit(/.ai/approvals.json)` 锚定在项目根目录，是对的；按 Claude Code 文档，它也能拦下 `sed -i`、重定向这类它能解析的 Bash 写入，但拦不住 Python 或 Node 脚本写文件，也拦不住 sudo。`.ai/checkpoints.json` 的批准字段完全没有保护。
- **合同修改没有人把关。** 改合同只要求代理自己写一条 ADR；加上代理自合并，合同、门禁、验证工具的修改都没有人审过就进了 main。

**处理：**
- （人）给代理开一个独立的 GitHub 机器账号（免费），作为协作者加入；令牌只给 Contents 与 Pull requests 写权限（加 CI 后还要 Workflows），不给 Administration 与 Variables。
- （人）升级 GitHub Pro（每月 4 美元）后设规则集：只能经 PR 合并、禁止强推与删除、对管理员生效、CI 为必需检查；CODEOWNERS 加“需要代码所有者审批”，覆盖 `.ai/`、`contracts/`、`database/`、`design/tokens.css`、`docs/26_ADR.md`、`quality/`、`validation/`、`scripts/`、`.github/`、`.claude/`。普通代码 PR 仍由代理自合并，动护栏与合同的 PR 等人批准。
- （代理）批准字段改为“只能出现在人签名的提交里”，由验证工具与 CI 核对（见 P-H1 的处理）。

### A3　人一批准，代理就卡死（= P-H1，已核实）

`validation/test_contracts.py:335-341` 断言所有检查点的 `approved_at`、`approved_by` 为空，除 merge_to_main 外的授权全为 false。人在 M1 按 `START_HERE.md` 第五步填上批准，或为 G5 授权真实模型，docs 档就失败；docs 档是合并条件（`docs/40` 第 7 节），之后的 PR 全部合并不了。代理只剩两条路：停住，或改测试、撤回人的批准。

### A4　没有执行器

`.ai/budget.json` 写明“由执行器或监督者落实”，但执行器不存在：Claude Code 不统计“迭代”，模型结束本轮会话就停；硬检查点停不停只看代理自觉；`scripts/checkpoint.py` 要到 T062 才有。

**处理（代理写，放在仓库之外）：** 一个用 `systemd --user` 或 tmux 托管的驱动脚本。
- 每轮一个新上下文做一个任务：`claude -p "<goal.md 的恢复提示词>" --permission-mode bypassPermissions --max-turns N --output-format json`。状态本来就设计在文件里，正适合每轮新开上下文。
- 停止条件由脚本判定：存在 STOP 文件；`scripts/checkpoint.py` 报告停在未批准的硬检查点；迭代数或总时长到 `.ai/budget.json` 的上限；`last_verified_commit` 连续 3 轮不变；同一个 blocker 出现 3 次。
- 每轮的 JSON 输出（轮数、费用、session_id）存进证据目录。用订阅额度时处理额度窗口：遇到限流就等到窗口重置，不连续重试。`--max-budget-usd` 是客户端估算，只对按量计费有意义。
- `.claude/settings.json` 加一个 `SessionStart`（matcher 为 `compact`）钩子，上下文压缩后重新注入 `.ai/state.json` 与当前任务（改 `.claude/` 要先征得人同意）。

### A5　门禁与检查点按字面执行不了（含 P-H2、P-M10，已核实）

- 每个里程碑的退出条件都写“本里程碑涉及的门禁在当前提交上真实通过”，但哪些门禁算“涉及”没有定义。按唯一的机器映射 `contracts/requirements.json` 的 `gate` 字段，M0 要 G9（R032），G9 的 `reports/runtime/independent-audit.json` 只在 T099（M7）产生；M1 要 G5（R002），G5 需要真实模型授权。照字面执行，M0 要等到 M7 才能出关。
- `quality/gates.json` 的命令写的是 `python`，本机没有（`command -v python` 为空），按它执行的编排器会直接失败。
- G1 的 `npm run check` 不含 `npm test`，前端那一份向量实现不在任何门禁里，`goal.md` 完成条件第 4 条无从证明。

**处理（代理，ADR）：** 每个里程碑在 `.ai/checkpoints.json` 写明自己的门禁清单；G5、G8、G9 在 M7（G7、G8 在 M6 起）才要求；`gates.json` 的命令改成本机可执行的形式，G1 加 `npm test`。验收分“开发验收”（可用录制响应或 fake provider）与“发布验收”（真实模型与人工项）两层，归属见 P-H5。

### A6　证据不进版本库（已核实）

`.gitignore` 忽略整个 `reports/runtime/`，而里程碑报告（`reports/runtime/milestone-M?.md`）、`independent-audit.json`（G9 的必需路径）、任务证据（`reports/runtime/T025/README.md`）都在里面：干净检出和 CI 上 G9 永远过不了；按 `docs/40` 第 9 节回滚快照，证据跟着丢；人在 GitHub 上看不到。

**处理（代理，ADR）：** 摘要证据（README、结果、日志哈希）提交到 `reports/evidence/`；原始日志留在 `reports/runtime/`（仍不入库），接上 CI 后作为构件保存。

### A7　没有 CI；接上 CI 后全局 ship-baseline 钩子会卡住修复（已核实）

- 仓库没有 `.github/`。代理在没有 CI 的情况下自合并，门禁结果只有它自己的报告。
- 全局 claudemd 插件的 `ship-baseline-check.sh`：被推送分支上最近一次完成的 CI 是红的，就拒绝 `git push`。修复必须先推上去才能触发新的 CI，于是代理只能在提交信息里写 `known-red baseline:`，或等人打开 `DISABLE_SHIP_BASELINE_HOOK`。本仓库的 main 已禁止直接推送，这个钩子在这里几乎没有额外价值。

**处理：** （代理）T062 接上 CI；（人）决定是否在 `.claude/settings.json` 的 env 里设 `DISABLE_SHIP_BASELINE_HOOK=1`。

## 3. 任务计划与验收（审查代理一）

### 高

- **P-H1　人批准或授权后 G0 失败。** 见 A3。另：`.ai/checkpoints.json` 说“人可以把任何 soft 改成 hard”，测试却断言 hard 集合恰好等于 {M1, M4, M7}。（已核实）
- **P-H2　门禁没有按里程碑定义。** 见 A5。另：R046 代码块归一化是确定性的向量测试，却挂在需要真实模型的 G5 上。（已核实映射）
- **P-H3　依赖与验收倒置**，按 ADR-014 的严格规则（依赖必须全部 done）会死锁：
  - T005 依赖 T007，验收要“由扩展在用户点击后提交当前页面内容”，扩展是 T028，而 T028 依赖 T005。（已核实）
  - T037（M1）要求 `mode_detect.json` 全部通过，其中 5 条是 `secret` 模式，相关能力在 T045（M4，依赖 T037）；边输边搜需要 T012（M3）。（已核实条数）
  - T061 的验收要对首页、命令菜单、存入回执三页做截图比对，这三页分别由 T037/T038/T001 实现，而它们都依赖 T061。
  - T054 要求“切换语言不丢命令栏输入”“E2E 走一遍存入与搜索”，命令栏与存入都依赖 T054，搜索在 M3。
  - T001 的回执要显示识别出的类型与标签（标签在 T009/M3，类型在 T060/M2），E2E 要覆盖粘贴图片（T048/M4）。
  - T011 要 GitHub 仓库 ID（客户端在 T004/M3）；T035 要“抓取或解析失败”（M2）；T045 要 MCP 返回 422（T016/M5）。
  - M1 的范围写着“命令栏能存、能搜到”，但 M1 没有任何搜索任务。
- **P-H4　登录、账号与访问令牌界面没有任务认领。** w19-auth 的登录部分、`docs/02` 的“偏好→账号”“访问令牌”都没有任务的 design、步骤或验收覆盖（T025 证据的遗留第 1 项也指出了）。M1 硬检查点要人“实际用一用”却进不去；扩展（T028）与 MCP（T016）无处创建令牌。（已核实）
- **P-H5　需要授权或真人的条件写在单个任务的验收里，受阻会沿依赖链扩散。** T029 未获授权即 BLOCKED，下游 12 个任务停摆；T007 的保真评测要授权样本，下游 22 个任务停摆；T036 要“在干净的境外云主机上部署成功”，而代理被禁止部署；T016 要真实 MCP 客户端，T030 要真实输入法，“必要的真机”没有清单。
- **P-H6　评测集只能由代理自己出题、标注、判分。** `docs/19` 要求至少 50 篇有授权的真实网页（15 篇公众号）、100 条查询加保留集、人工抽检引用与代码块；`fixtures/` 只有少量样例，没有任何任务负责建评测集。代理自建语料，Recall/nDCG 门槛就成了自己给自己打分。
- **P-H7　独立审计的定义可以自签，发布编排器没人负责。** “新的上下文、只读权限”的子代理就满足 T099 的字面要求；G9 只检查两个文件在不在；`scripts/audit_release.py`、G5 的 `--run-live`、`verify.py` 注释里的“发布编排器”都没有任务认领。

### 中

- **P-M1** 模型适配器 T029 与路由 T053 在 M3，T002（M1）与 T007、T046（M2）已经要用模型；T018（M0）要证明“任何路径下不外发”，那时还没有调用模型的路径。
- **P-M2** 8 处设计页列了需求、对应任务的 design 却不含该页（w06 回收站、w07/w09 趋势、w18 隐私分区、w04、w05、w17、e03）；设置的“导入导出”、资料库列表视图、`/最近` 也没人管。
- **P-M3** 文案目录 287 个键，原型里有 765 句不在目录里；目录是机器合同，每加一句都要走改合同流程。扩展与管理后台的双语不在任何验收里。
- **P-M4** J01、J04、J08、J18、J24 挂在完成得太早的任务上；没有旅程到测试的映射；整页截图比对只出现在 T061 的 3 页。
- **P-M5** 任务过大，做不成一次原子提交：T025 只有后端就是 45 个文件、2971 行（`git show --stat 68470d0`）；T056、T050、T051、T044、T013 更大。
- **P-M6** 优先级倒置：P1 的 T047/T058/T059 挡在 M4 硬检查点里；日志脱敏（T026）在 M6，晚于要求日志无明文的 T044（M4）；可访问性与移动端（T030）在 M6，只能返工。
- **P-M7** T062 的 CI 护栏只盯 `contracts/`，漏了 `database/001_initial.sql` 与 `design/tokens.css`；“或 decisions.json”的写法鼓励代理去碰只能由人改的文件。
- **P-M8** Firefox 扩展、全局快捷键、真实输入法、真机，浏览器自动化做不到；本机只装了 Chromium。
- **P-M9** 截图比对阈值 2%（`docs/39`）太松，一整块面板消失也能通过；原型的演示数据有相对时间，需要冻结时钟与演示数据装载器。
- **P-M10** `gates.json` 用 `python`；G1 不含 `npm test`。见 A5。（已核实）
- **P-M11** 性能目标没有通过或失败的口径（T030“报告 p95”）；`chunk_embeddings` 没有 ANN 索引（与 S-M11 同源）。
- **P-M12** 提醒交给模型解析时没有隐私策略（提醒不是资源，没有 ai_policy）。

### 低

- **P-L1** `START_HERE.md` 第五步第 3 项与修订后的 D25、ADR-015 矛盾；第一步里的“PostgreSQL 16.15”已过时。
- **P-L2** `.ai/state.json` 的 `spec_version` 是 2.0；`requirements.json` 里 R025 仍是 planned。
- **P-L3** 选任务规则不一致：`goal.md` 只说“依赖已满足”，`tasks/TASKS.md` 要求严格按里程碑顺序，测试只检查依赖。
- **P-L4** 几处依赖只靠里程碑顺序掩盖，没写进 `depends_on`（T059→T040、T042→T006、T021→T027/T044/T014、T003→T033/T048）。
- **P-L5** `design/seed.js` 把非 `#` 词存成用户标签，与 `docs/02 §2.2` 不一致。
- **P-L6** `docs/38` 的 `admin reset-password` 与“登录后必须改密码”没有任务负责，`users` 表也没有对应列。
- **P-L7** 缺陷标准有三种说法（P0/P1、严重与高危、Critical/High），没有定义缺陷记录。
- **P-L8** T044 要求“同工作区成员读不到”，V1 却没有添加成员的接口。
- **P-L9** 出站白名单没有放行模型权重下载源。

## 4. 架构、安全与数据（审查代理二）

### 高

- **S-H1　按地址限速实际是全实例一个计数器。** `backend/app/api/auth.py` 的 `client_ip` 取 `request.client.host`，`techvault serve` 没有设 `forwarded_allow_ips`（`backend/app/cli.py`）。部署在 Caddy 后面，任何人 15 分钟内失败 50 次，所有人都登录不了；Argon2 计算期间还占着数据库连接。T025 遗留第 2 项提过，但低估了后果。处理：T036 前修好并补测试。（已核实）
- **S-H2　保险箱密钥接口只要求 `vault:write`，没有持有证明。** `setVaultKeys` 的 rewrap 原地替换包裹，泄露的扩展令牌一次 PUT 就能永久毁掉保险箱；取公钥要 `vault:read`，而它同时能下载包裹后的私钥供离线破解。处理：新增只能“取公钥＋存入”的权限与只返回公钥的接口；`setVaultKeys` 只接受会话、要求近期重新认证并验证持有证明。（已核实权限）
- **S-H3　扩展浮层允许闭合的 Shadow DOM**（`docs/15`），它不是安全边界，宿主页能拿到用户在浮层里输入的密码与搜索结果。处理：只允许扩展源的 iframe，后台只接受自己扩展页面的消息。
- **S-H4　provider 的 `location` 由用户随意填写。** `AIProviderWrite.location` 可写 `remote|host|connector`，`base_url` 任意。填 `host` 却指向云端地址，就绕过了 local_only、disabled 与实例总开关；host 条目直连内网，还能让 worker 探测内网服务。处理：host 条目只由实例配置定义，出口按真实地址判断。（已核实合同）
- **S-H5　MCP 读接口不按 ai_policy 过滤。** local_only 内容会原样交给用户的云端 AI 助手；`save_knowledge` 会抓取助手给的链接，构成“私有数据＋不可信内容＋外传通道”。处理：令牌带“可读内容策略”属性，MCP 默认只读、默认不抓取。

### 中

- **S-M1** 保险箱威胁模型没考虑服务器主动下发恶意 JS 或替换公钥；应在客户端固定公钥指纹，并写明网页端对主动攻破的服务器不设防。
- **S-M2** 密文长度暴露密码长度，标签暴露主机名；AAD 不含条目编号，服务器能在条目之间互换密文。
- **S-M3** 主密码没有强度下限，也没禁止与登录密码相同；“改主密码”不换密钥对；`docs/17` 说服务端 Argon2 的并行度“与保险箱一致”，而 libsodium 固定为 1。
- **S-M4** 边输边搜的拦截漏掉密钥前缀与连接串的一部分（参考实现实测 `sk-abcdefgh12`、`postgres://app:pw@` 都放行）。
- **S-M5** `ops/Caddyfile` 的 `script-src 'self'` 没有 `'wasm-unsafe-eval'`，libsodium 的 WebAssembly 版会被拦。（已核实）
- **S-M6** 令牌没有最长有效期；令牌能签发新令牌；改登录密码不吊销令牌。
- **S-M7** `backend/app/db.py` 的引擎没开 `hide_parameters=True`，异常日志会带 SQL 参数，以后就是正文与密文。（已核实）
- **S-M8** 强制 RLS 之下，worker 回收租约、扫描到期提醒没有合法的跨工作区路径；代理最“合理”的捷径是给 worker 用迁移角色或 BYPASSRLS。处理：迁移角色拥有的 SECURITY DEFINER 函数。
- **S-M9** 管理后台的统计（资源数、存储量、worker 状态）没有“只含元数据”的来源；`docs/38` 第 6 节与 ADR-011 矛盾；运维重置密码让 D26 名不副实（边界要人定）。
- **S-M10** 对象存储键没有按工作区隔开，跨工作区去重会让回收任务删掉别人的文件。
- **S-M11** 向量检索没有 ANN 方案；运行角色不能在运行时建按 profile 的索引；全库 HNSW 加 RLS 会让小工作区召回崩塌；300 ms 目标做不到。
- **S-M12** 备份没有指定数据库角色：受 RLS 约束的角色会失败，加 `--enable-row-security` 会得到“成功但为空”的备份。
- **S-M13** api 不能出网，`searchKnowledge(answer=true)`、`parseReminder(allow_model)` 等同步接口却要当场调用模型；交互式连接器请求在请求事务提交前不可见。
- **S-M14** 工作区的路由、外发总开关、预算在 45 张表里没有地方存；查询改写、提醒、周报的路由没有规定。
- **S-M15** 部署模板的 `web_static` 卷没人写入；worker 连不到 SMTP。

### 低

令牌主体的 `is_admin`；`tv_session` 无 `__Host-` 前缀；管理员能看到不受约束的 `error_code` 文本；审计表可被运行角色 UPDATE/DELETE；`dedupe_key` 永久唯一导致周期任务入不了队；迁移通过指向仓库根的符号链接读 SQL；`_refuse_privileged_role` 不查角色成员关系；限速器计数无上限；下载响应不带 CSP；重置密码缺“必须改密码”列。详见审查原文要点，处理前逐条核实。

## 5. 开发配置的其他问题

- **C1　MANIFEST 覆盖产品代码。** `MANIFEST.json` 收录 `backend/`、`tests/`、`frontend/`、`extension/`、`.ai/state.json` 与锁文件；最近 21 个提交里至少 10 个改了它；`.ai/state.json`、`tasks/BACKLOG.json`、`tasks/TASKS.md` 也几乎每个任务都改。两个并行写者必然冲突。处理：清单只收开发包（规格）文件；在那之前只用一个写者。（已核实）
- **C2** Playwright 只装了 Chromium；G4 要 Firefox 与 WebKit。
- **C3** `skillOverrides` 对插件技能无效（Claude Code 文档），`converge`、`context7-mcp` 若是插件技能，这项设置不起作用。
- **C4** `DISABLE_SESSION_END_CHECK_HOOK=1` 是对的：那个钩子会往 `tasks/` 写 `*-paused.md`，污染规格目录与清单。
- **C5** `.mcp.json` 的 `npx -y @playwright/mcp@0.0.85` 版本固定了，但不在锁文件里。
- **C6** 全局设置 effort xhigh 加 alwaysThinking，长任务消耗大；可以考虑实现阶段用 high，评审阶段用 xhigh。

## 6. 做得好的地方

事实来源的优先级清楚；28 条决定锁定并有防漂移测试；规则以人工向量为准、前后端各一份；文档表格由合同生成；RLS 从第一张表起强制，T025 的连接池复位、`SET LOCAL`、诱饵哈希、CSRF 派生都经得起检查；uv 的 `exclude-newer` 降低了投毒风险；`gh auth token` 等被 deny；T025 证据完整，带变异测试。

## 7. 推进顺序与处理状态

| 步骤 | 谁做 | 内容 | 状态 |
|---|---|---|---|
| 1 | 人 | A1 虚拟机加固；A2 代理专用 GitHub 账号、是否升级 Pro；A7 是否关 ship-baseline 钩子 | A1 已按人的决定处理（ADR-019）；A7 已由人决定关闭 ship-baseline 钩子（e7789d7）；已升级 Pro；代理专用账号与规则集待人处理 |
| 2 | 代理 | 护栏 PR：批准签名（A3）、按里程碑的门禁与可执行命令（A5）、证据入库（A6）、清单收窄（C1）、T062（CI、`scripts/checkpoint.py`、改合同必须写 ADR 的检查）、T032（门禁执行器） | 已合并（PR #7）；授权核验简化 ADR-026 与 CI 跟进在 PR #11、#12 |
| 3 | 代理 | 任务表 ADR：P-H3 依赖倒置、P-H4 登录与令牌界面、P-M1 fake provider 前移、P-H6 由人负责的评测集任务、P-H7 审计者定义 | ADR-023 已合并（PR #8）；ADR-024、ADR-025 在 PR #9 |
| 4 | 代理 | 安全决定，在对应任务开工前定下（见下表），由那个任务的第一步按改合同流程写 ADR | 按任务分配，见下表 |
| 5 | 代理＋人 | 启动 A4 的外部驱动脚本，跑到 M1 硬检查点由人验收 | 待做 |

第 4 步的安全条目在哪个任务开工前定下（2026-11-30）。每条都在开工前先核实，再由那个任务按改合同流程写 ADR；低级条目逐项列出：

| 任务 | 开工前要定下的条目 |
|---|---|
| T018（M0） | S-M7（数据库引擎 `hide_parameters=True`，异常日志不带 SQL 参数）；S-M14 中工作区 AI 设置的存储与读回（外发总开关 `remote_content_policy`、`routing`、`daily_budget`：R018 已列 getAISettings、setAISettings）；S-H4 中可写模型条目的信任边界与出口判定规则（host 条目只由实例配置定义；出口按真实目标地址判断，标注与实际目的地不符时拒绝；T018 用受控端点验收） |
| T019（M1） | S-M8（worker 跨工作区的合法路径：迁移角色拥有的 SECURITY DEFINER 函数，不给 worker 迁移角色或 BYPASSRLS）；低级：`dedupe_key` 永久唯一让周期任务入不了队、`_refuse_privileged_role` 不查角色成员关系、审计表可被运行角色 UPDATE/DELETE |
| T020（M1） | 幂等键长度的合同冲突（OpenAPI 上限 200，数据库 varchar(128)，ADR-024 审核的后续待办） |
| T061（M1，以 ADR-024 合并为前提） | 认证后端（代码在已完成的 T025）里属于登录与会话的部分，开工前写 ADR 并修好：`tv_session` 加 `__Host-` 前缀；S-M6 中改登录密码吊销令牌；S-H1 中密码校验（Argon2）期间不占数据库连接；低级：认证后端共用的 `FailureLimiter` 计数没有上限（容量与过期回收，覆盖登录、初始化、改登录密码三个入口） |
| T015（M1，以 ADR-024 合并为前提） | 认证后端里属于令牌签发的部分：S-M6 中令牌最长有效期、令牌不能签发新令牌；低级：令牌主体的 `is_admin`。与 T061 共用的认证约束引用同一份 ADR |
| T029、T053（ADR-024 合并后在 M1，之前在 M3） | S-H4 在各自调用路径上复验（T029 的探测、T053 的正式适配器都复用 T018 定下的信任边界与出口判定规则）；S-M14 的其余部分：模型配置、探测与预算执行归 T029，按用途选路（查询改写、提醒、周报）与 R053 的表述（对齐 `docs/12_AI_PROVIDERS_PROMPTS.md` 第 4 节）归 T053，都沿用 T018 定下的设置存储与外发总开关 |
| T037（M1） | S-M4（边输边搜的拦截补上密钥前缀与连接串片段，例如 `sk-abcdefgh12`、`postgres://app:pw@`，先补向量） |
| T003、T006 中先写入对象的那个（M2） | S-M10（对象存储键按工作区隔开）：先开工的写入任务定下，另一个复用；由负责 purgeResource 的 T031 验收两个工作区上传相同内容后，清理一方不影响另一方读取 |
| T006（M2） | 低级：下载响应不带 CSP |
| T028（M2） | S-H3 的一半：扩展后台只接受自己扩展页面的消息（消息来源校验） |
| T013（M3） | S-M11（向量检索的 ANN 方案与按 profile 的索引） |
| T052（M3） | S-M13 的队列部分：交互式连接器请求何时提交、何时对轮询事务可见；在 T052 与第一个同步调用方中较早开工的那个之前定下 |
| T014、T041（M3、M4） | S-M13 的同步接口部分：api 不能出网时，问答与提醒解析怎样调用模型、怎样回应 |
| T051（M4） | S-H3 的另一半：扩展浮层只用扩展源的 iframe，用实际的快捷键浮层验收宿主页读不到输入 |
| T044（M4） | S-H2（保险箱密钥接口的权限与持有证明）；S-M1、S-M2、S-M3（客户端固定公钥指纹、密文长度与 AAD、主密码强度与换密钥对）；S-M5（CSP 允许 libsodium 的 WebAssembly） |
| T045（M4） | 显式 /加密 的标签生成规则（ADR-023） |
| T016（M5） | S-H5（MCP 读接口按 ai_policy 过滤，令牌带可读内容策略，默认只读、默认不抓取）。前提：人先裁定 local_only 内容在 MCP 场景下的含义（第 8 节，只能由人决定），T016 再把裁决落实到令牌策略、读取过滤与验收 |
| T056（M5） | S-M9（管理后台只含元数据的统计来源；D26 的边界由人定；管理员重试、取消任务的写入路径按 ADR-011 与现有 SQL 合同统一为只经 `admin_job_action`，消除与 docs/38 第 6 节的矛盾）；低级：管理员能看到不受约束的 `error_code` 文本、重置密码缺“必须改密码”列 |
| T021（M6） | S-M12（备份用哪个数据库角色，不能得到“成功但为空”的备份） |
| T036（M6） | S-H1 的部署部分（`forwarded_allow_ips`，按真实客户端地址限速，补测试）；S-M15（`web_static` 卷与 worker 的 SMTP 出口）；低级：迁移经指向仓库根的符号链接读 SQL |

动护栏与合同的 PR（步骤 2–4）建议由人合并，即使 merge_to_main 为 true（理由见 A2）。

## 8. 只能由人决定的事项

D26（管理员看不到正文）的边界包不包括有主机权限的运维；local_only 内容在 MCP 场景下的含义；评测语料的来源与标注人；独立审计者是谁；性能目标；GitHub Pro 的费用；代理专用账号；虚拟机里那把 SSH 私钥的去留。

## 9. 没有检查的范围

prototype 档没有在审核中重跑；`docs/10`、`35`、`36`、`37` 只抽查；openapi 只抽查了 vault、tokens、AI、admin、search、assets；向量本身的正确性、截图与原型的一致性、镜像摘要、Playwright 对扩展快捷键与输入法的实际限制都没有实测；第 4 节的低危项没有逐条复核。
