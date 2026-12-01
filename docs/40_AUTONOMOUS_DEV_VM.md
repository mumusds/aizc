# 自主开发与防走偏

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

知藏由 AI 编程代理在一台专用虚拟机里以全自动模式开发（决定 D25）。全自动的意思是代理执行命令、改文件、装依赖都不逐条请示。这样做的前提是：**虚拟机里没有任何值得保护的东西，代理做错了最多损失这台虚拟机。** 本文规定怎么搭这个环境，以及长任务怎么不跑偏。

## 1. 虚拟机

| 项目 | 要求 |
|---|---|
| 隔离 | 独立的虚拟机或云主机，不是你日常用的电脑，不挂载主机目录 |
| 规格 | 8 核、16 GB 内存、100 GB 磁盘起步（要跑 PostgreSQL、浏览器测试、本机嵌入模型） |
| 系统 | Ubuntu 24.04 LTS 或更新的 LTS（2026-11-29 在 26.04.1 上完成 T000，差别不影响开发） |
| 软件 | uv（自动安装并管理项目用的 Python 3.12，系统自带的 Python 版本不影响；装依赖、生成 `uv.lock`，G1 要用）、Node 24 LTS 或更新的版本、Docker 与 Compose、Git、Playwright 装的 Chromium、Firefox、WebKit（端到端测试三种都要跑） |
| 数据库 | 容器里的 PostgreSQL 17 加 pgvector 与 pg_trgm |
| 账户 | 代理用普通用户运行，可以用 Docker；不需要 sudo 的地方不给。本仓库的开发虚拟机按用户决定给代理免密 sudo，方便安装系统包（ADR-019）；docker 组本来就等同 root，sudo 不是隔离边界，真正的边界是虚拟机本身 |
| 快照 | 开工前打一个快照；每个里程碑通过后再打一个 |

## 2. 凭据：只给用得上的最小的

| 凭据 | 给什么 |
|---|---|
| Git | 能推送工作分支（如 `agent/*`）、开 PR、合并 PR 的令牌；主分支设保护：只能经 PR 合并，禁止直接推送、强推与删除，接上 CI 后要求检查通过（见第 7 节） |
| 模型接口（代理自己用） | 代理工具本身的密钥，在服务商那边设好消费上限 |
| 模型接口（产品评测用） | 默认不给。需要做 G5 评测时，给一个单独的、有额度上限的测试密钥，并在 `.ai/approvals.json` 里授权 |
| GitHub 接口（产品功能用） | 一个没有任何权限范围的只读令牌，只为提高频率限制 |
| 其他 | 不给。虚拟机里不放云账号凭据、不放生产数据库密码、不放你的 SSH 私钥、不登录你的浏览器账号。本仓库的开发虚拟机按用户决定保留一把连接用户自己服务器的 SSH 私钥，`.claude/settings.json` 的 deny 规则与钩子 `.claude/hooks/protect_ssh.py` 禁止代理读取它、发起 SSH 连接，`GIT_ALLOW_PROTOCOL=https:file` 让 git 不走 SSH 传输（ADR-019） |

**绝不放进虚拟机的东西：** 生产环境的任何凭据；你真实的笔记、书签、密码。测试数据只用 `fixtures/` 与代理自己生成的合成内容。

## 3. 网络

出站只放行：系统与语言的包管理源、Docker 镜像源、代码托管、代理工具与模型的接口、GitHub 接口。其余默认拒绝。要落实就配在虚拟机之外（例如宿主机上的出网代理）：虚拟机里的代理拿到 root 也改不了。入站只开你自己连接用的 SSH。

本仓库的开发虚拟机按用户决定不做域名白名单：直连外网不通，全部流量经宿主机上的代理，代理放行任意网站（ADR-019）。

被测的抓取功能需要访问网页：测试用本地起的受控站点，不让代理对着真实网站跑抓取测试。

## 4. 为什么长任务会走偏，以及对应的护栏

| 走偏的方式 | 护栏 |
|---|---|
| 忘了最初的决定，中途改主意 | 28 条决定锁在 `contracts/decisions.json`；`validation/test_drift.py` 检查文档里没有与之矛盾的旧说法 |
| 自己发明接口、表、命令 | 接口、表、命令、枚举都是机器合同；合同测试用它们校验实现的请求与响应 |
| 规则实现得“差不多” | `contracts/vectors/` 里有人工编写的向量；前后端两份实现都要逐条通过 |
| 界面越做越不像，或者把两个功能揉在一起 | `design/` 的三个可用原型与截图是基准；截图比对进测试；一个视图只管一件事（D08、D24） |
| 顺手加功能，范围膨胀 | 范围以 `contracts/requirements.json` 为准；新想法只能写进 `tasks/IDEAS.md` |
| 为了变绿改测试 | `goal.md` 明令禁止；独立审计核对原始证据；门禁规则不允许空测试与跳过 |
| 一直优化停不下来 | 预算（`.ai/budget.json`）、同根因重试上限、无进展轮数上限 |
| 上下文丢了从头再来 | 每轮更新 `.ai/state.json` 与证据目录；恢复提示词从状态继续 |
| 小偏差积累成大偏差 | 每轮六条偏航自检；里程碑检查点，其中 M1、M4、M7 必须停下等人 |
| 改了合同但文档没跟上 | 文档里的表格由 `scripts/gen_docs.py` 从合同生成；测试检查生成结果与文件一致 |

## 5. 四档验证

规格验证有四档：docs、reference、design、db。prototype 是附加的一档，要用浏览器。

```bash
python scripts/verify.py --profile docs        # 合同、文档、任务、决定之间的一致性
python scripts/verify.py --profile reference   # 规则参考实现过全部向量；连接器与保险箱参考实现
python scripts/verify.py --profile design      # 界面清单、截图、令牌一致、对比度、命令核心的 JavaScript 实现过向量
python scripts/verify.py --profile db          # 在真实 PostgreSQL 上执行建表脚本并检验隔离与约束
python scripts/verify.py --profile prototype   # 附加档：在浏览器里操作三个原型
```

什么时候跑哪几档：

- 每轮结束：docs、reference、design 三档（与 G0、`.ai/checkpoints.json` 的退出条件一致）。
- 改动合同之后：四档全跑。
- 改动了 `design/` 或命令注册表：再加跑 prototype。

这些档验证的是**规格本身**没有被改坏。产品的质量由 `quality/gates.json` 的 G0–G9 验证，那些测试要代理自己写。

## 6. 改合同的流程

合同不是不能改，是不能悄悄改：

1. 在 `docs/26_ADR.md` 追加一条决定记录：背景、决定、代价、影响到的文件。
2. 改合同文件（必要时同步改 `validation/` 下的参考实现与向量）。
3. 运行 `python scripts/gen_docs.py` 重新生成文档里的表格。
4. 四档验证全部通过。
5. 提交信息里写明决定记录的编号。
6. 然后才改实现。

`contracts/decisions.json` 里的 28 条只有人能改。代理认为某条决定有问题时，把理由写进当轮报告，继续按现有决定执行，等人裁定。

## 7. 检查点

任务状态只有四种：planned（未开始）、in_progress（进行中）、blocked（受阻，原因写进 `.ai/state.json` 的 blockers）、done（验收在当前提交上真实通过）。进行中与已完成的任务，依赖必须全部是 done；`.ai/state.json` 的 completed_tasks 与状态为 done 的任务一致，current_task 是一个依赖已满足、尚未完成的任务。`validation/test_contracts.py` 检查这些（ADR-014）。

`.ai/checkpoints.json` 给每个里程碑定了退出条件，`gates` 列出这个里程碑出关时必须在当前提交上真实通过的门禁：M0 是 G0、G1、G2、G3、G6，M1–M5 再加 G4，M6 再加 G7、G8，M7 是 G0–G9（ADR-017）。`contracts/requirements.json` 里每条需求的 gate 是发布时证明它的门禁，不决定里程碑何时出关。M0–M6 的任务全部完成后，代理在干净的工作区运行 `python scripts/run_gates.py --milestone M? --record`（T032）。M7 不重跑：复用同一冻结候选经 G9 核验、人已签收的三轮结果，登记的命令由 T099 的发布流程 ADR 定下（ADR-025）。M0–M6 的这条命令按 `quality/gates.json` 跑这个里程碑的 gates，全部真实通过才写入里程碑门禁证据 `reports/evidence/milestone-M?.gates.json`（提交号、每个门禁的结果、日志哈希）；没有用例、有跳过、缺测试目录、没有授权的真实模型测试，都不算通过。然后写 `reports/evidence/milestone-M?.md`：做了什么、门禁结果、已知问题、与设计的差异、下一个里程碑的计划；再运行 `python scripts/checkpoint.py`（T062）核对退出条件。它读入库的门禁证据，证据的提交号必须在当前历史里；退出码 2 表示停下等人：未批准的硬检查点、授权违规，或当前里程碑没有依赖已满足的任务（都受阻或互相等待）。

- **软检查点**：写完报告继续。
- **硬检查点**（默认 M1、M4、M7）：停下。人看报告、实际试用，没问题就在文件里填 `approved_at`、`approved_by` 与 `approved_commit`（检查点停下时在理由里给出的受测提交号，也就是你验收的那份代码），用自己的签名密钥提交。代理不得自己填（ADR-021）。

### 外部驱动与会话上下文（ADR-027）

一次会话有上限（用量、终端关掉），会话结束工作就停了。`scripts/drive.py` 在虚拟机里一轮一轮启动无人值守的会话，按 goal.md 的恢复提示词续做。在 tmux 里运行：`tmux new -s drive 'python3 scripts/drive.py'`（只试一轮加 `--rounds 1`，只看检查点加 `--dry-run`）。

- 同一个工作树同时只能有一个驱动；要叫停就 `touch reports/runtime/drive/STOP` 或给驱动发 SIGTERM，驱动在一秒左右停下，正在运行的会话整组终止（再启动前删掉 STOP）。
- 每轮先跑 `scripts/checkpoint.py`：要求停下（未批准的硬检查点、授权违规、当前里程碑的任务全部受阻）、全部完成、出错，驱动都停，检查点的结论写进 `stop.json`。
- 会话用 `claude -p … --permission-mode bypassPermissions --max-turns <max_iterations_per_session × 25>`，与人在这台虚拟机上给代理的权限一致（人 2026-11-30 决定）。迭代是 goal.md 的一整轮开发循环，不是一次工具调用；步数只兜住失控的循环，单轮实际受时长上限约束（默认 120 分钟，ADR-029），会话在自己的进程组里运行，结束或超时时整组终止。
- `.ai/budget.json` 的上限只用检查点核验过的版本，每轮重读：总时长 `max_wall_clock_hours`、连续没有进展 `max_consecutive_no_progress_rounds` 轮（`.ai/state.json` 的 `last_verified_commit` 与 `completed_tasks` 都没变，本地分支上也没有改到状态文件以外的新提交，ADR-029）、同一根因连续失败或同一受阻项在没有进展时连续出现 `max_same_root_cause_attempts` 次（失败之间退避），到了就停。
- 每轮的记录与停下的原因在 `reports/runtime/drive/<运行编号>/`。驱动停下后，人看 `stop.json` 与 `.ai/state.json` 决定下一步。驱动启动的会话与检查点进程都带着工作树标记（驱动自己的只读 git 查询不带，它们在自己的进程组里运行、不派生子进程，ADR-029），驱动停下或被强行终止后再启动时，按标记回收遗留的会话进程；用 systemd 运行（KillMode=control-group）时，连清掉环境变量的进程也会一并结束。

`.claude/hooks/session_context.py`（SessionStart，会话启动、恢复、上下文压缩之后）把 `.ai/state.json` 的当前任务、下一步、受阻项与检查点的结论注入会话，压缩之后不靠记忆接着做。

### 人的签名（ADR-018、ADR-026）

`.ai/approvals.json` 与 `.ai/budget.json` 的值、`.ai/checkpoints.json` 的全部里程碑（检查点类型、gates、退出条件、批准字段）、`.ai/approvers`、`contracts/decisions.json`，合称授权内容，只认人签名的提交。`scripts/approvals.py` 核验，docs 档与 CI 都会运行它；它要完整的 git 历史。`.ai/` 下这四个文件不在文件清单里，人改它们不用重新生成清单。

- **未配置签名人**（`.ai/approvers` 没有签名人行，开发包交付时的状态）：除 merge_to_main 以外的授权都必须为否，检查点不能批准。所以第一次批准硬检查点之前，人要先配置签名人。
- **配置签名人**：在你自己的机器上（不是开发虚拟机）生成签名密钥 `ssh-keygen -t ed25519 -f ~/.ssh/zhicang_approver`，把一行 `你的邮箱 namespaces="git" <公钥文件的前两段>` 写进 `.ai/approvers`，用这把密钥签名提交：`git -c gpg.format=ssh -c user.signingkey=~/.ssh/zhicang_approver commit -S`。这个提交证明当时的全部授权内容（包括已经打开的 merge_to_main）。直接推到 main（ADR-026：只认 main 第一父链；经 PR 网页合并的合并提交不是你签的，不算）。
- **之后的批准与授权**：先 `git fetch` 并让本地 main 与 origin/main 一致，再在自己的机器上改文件、签名提交，直接推到 main（推送前的 main 必须还在新 main 的第一父链上，CI 会核对）；或者在本机的 main 上签名合并后推送：`git -c gpg.format=ssh -c user.signingkey=~/.ssh/zhicang_approver merge --no-ff -S <分支>`（一定要 `--no-ff`：能快进时不加它就不会生成合并提交，分支上未签名的提交会直接落到 main 上）。main 第一父链上改了授权内容却不是你签的提交（包括网页上的合并）、工作区里有未提交的授权改动，都判为违规，违规时所有授权按“否”处理。代理的分支不改授权文件，它的授权内容必须与 main 相同，落后时代理先合入 main。main 设了“必须走 PR”的规则集时，只把一个与代理令牌分开的、你自己的托管身份设为可绕过的人；人与代理共用一个账号时不要设绕过，改授权前临时停用规则集、改完再打开，否则代理的令牌也会绕过 PR 保护。main 上的授权核验报红（例如“推送前的 main 不在第一父链上”）时先处理它：这项检查只在那一次推送的 CI 里出现，之后的推送不会再报。轮换签名密钥时，在代码托管上同时撤掉旧密钥。配置过签名人以后，清空或删掉 `.ai/approvers` 不会退回未配置模式。
- **批准只覆盖 `approved_commit` 写明的代码**（ADR-021）：之后代码改了、重跑了门禁，检查点会停下，给出新的受测提交号，等你对新版再批准一次；批准从哪个分支合进来不影响这个判断。撤回计费授权以 main 为准：撤回合入 main 后，没有合入 main 的旧分支也不能再启动 G5。
- **把签名人固定在仓库之外**（建议）：把公钥的 SHA256 指纹（`ssh-keygen -lf ~/.ssh/zhicang_approver.pub`）设成代码托管上的仓库变量 `ZC_APPROVER_FINGERPRINTS`，CI 用它核对签名人文件，并要求根提交与之后每个改动授权内容的提交都由这些指纹的密钥签名，代理自己生成的密钥签的一律不认。前提是代理的令牌没有改仓库变量的权限。
- 用代码托管网页编辑提交不算人的签名：网页提交由平台的密钥签名，代理用令牌调接口也能得到同样的签名。

M1 设硬检查点的原因：最小闭环做出来时方向对不对一眼就能看出来，这时纠偏最便宜。

### 合并到主分支（ADR-015）

总开关是 `.ai/approvals.json` 的 merge_to_main，只由人打开或关上。开关关着时，代理开好 PR 就停在那里，由人合并。开关打开后，代理自己合并，条件是下面几条同时满足：

1. 只经 PR 合并，用合并提交（`gh pr merge --merge`），保留任务的原子提交与提交号。不直接推送主分支，不强推，不删除或改写主分支历史。
2. 合并前，在 PR 当前的最新提交上本轮实际跑过：manifest、docs、reference、design 四档；环境具备时加 db 与 prototype；`quality/gates.json` 里已经建起来的门禁。接上 CI（T062）以后，CI 也要通过。命令、退出码与提交号写进 PR 描述。合并时用 `--match-head-commit` 绑定验证过的那个提交。
3. PR 以最新的主分支为基础，没有冲突。主分支在验证之后前进了，先更新再重新验证。
4. 没有停在未批准的硬检查点上。硬检查点的里程碑报告写完后，`scripts/approvals.py` 认定批准有效之前，不合并后续里程碑的工作。
5. PR 不改授权内容（`.ai/approvals.json`、`.ai/budget.json`、`.ai/checkpoints.json`、`.ai/approvers`、`contracts/decisions.json`）：人改授权在 main 上直接签名提交或签名合并（ADR-026）。改 `contracts/decisions.json` 的 PR 要有用户对这次修改的明确批准，并写在对应的 ADR 里。

合并不等于部署。部署仍由人完成。

主分支保护：GitHub 免费套餐的私有仓库没有服务端分支保护。升级之后，给主分支设规则：必须经 PR 合并（不要求人工审批，因为由代理合并）、禁止强推与删除、对管理员同样生效；接上 CI 后再把 CI 设为必需的检查。在那之前，虚拟机里的 `.git/hooks/pre-push` 拦住推送主分支与删除主分支。

## 8. 人要做的事

| 时机 | 做什么 |
|---|---|
| 开工前 | 搭虚拟机、配凭据与网络、把开发包放进仓库、打快照 |
| 每天（可选） | 看一眼 `.ai/state.json` 与最新的证据目录 |
| 硬检查点 | 读里程碑报告，在虚拟机里实际用一下，决定批准还是指出问题 |
| 需要授权时 | 代理会把受阻项标为 BLOCKED 并说明需要什么；决定给不给 |
| 发布前（T099） | 按发布流程 ADR：提供语料与评测集并签名；签名计费授权；G5 运行后抽检实际输出；按清单核对真机、输入法、桌面 MCP 客户端；亲自在干净的临时境外云主机上按 docs/21 部署、升级与回滚并记录结果 |
| 三轮证据收齐后、G9 之前 | 审阅 Codex 的独立审计报告，签名确认绑定候选提交、报告与证据摘要的声明（ADR-025） |
| 发布候选完成后 | 决定是否部署；按部署文档部署到真正的服务器 |

## 9. 出了问题怎么办

- 代理陷入循环或反复失败：它应当按预算规则自己停下。没停就手动停，读最近几轮的证据，把问题写进 `.ai/state.json` 的 `blockers`，再恢复。
- 代理改坏了合同或原型：这几档验证会失败。用 Git 把 `contracts/`、`database/`、`design/` 恢复到规格基线提交。
- 虚拟机状态乱了：回滚到最近的快照，从仓库的最新提交恢复。
