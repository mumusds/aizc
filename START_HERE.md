# 从这里开始

这是知藏的开发包 2.1：规格、合同、任务、设计与验证工具。它不是已经做好的应用。把整个目录放进一个新的 Git 仓库的根目录；如果用已有仓库，先备份并检查状态，不要覆盖已有文件。

## 第一步：确认开发包完整

```bash
python3 -m venv .venv-docs && . .venv-docs/bin/activate
pip install -r validation/requirements.txt
python scripts/verify.py --profile manifest     # 逐个文件核对哈希
python scripts/verify.py --profile docs         # 合同、文档、任务之间的一致性
python scripts/verify.py --profile reference    # 规则参考实现过全部测试向量
python scripts/verify.py --profile design       # 界面清单、截图、令牌、对比度
python scripts/verify.py --profile prototype    # 在浏览器里操作三个原型，约 6 分钟
```

prototype 档需要 Playwright 与一个 Chromium 系浏览器（`pip install playwright && playwright install chromium`，或用环境变量 `ZC_CHROME` 指向已有的 Chrome）；没有时这一档的结果是 NOT_RUN，不是 PASS。

第六档需要一个带 pgvector 与 pg_trgm 的 PostgreSQL 17（下面的镜像标签是候选，没有在本包的制作环境里拉取过；制作时这一档是在 PostgreSQL 16.15 上通过的）：

```bash
docker run -d --name tv-pg -e POSTGRES_PASSWORD=dev -p 127.0.0.1:55432:5432 pgvector/pgvector:pg17
export TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:dev@127.0.0.1:55432/postgres
python scripts/verify.py --profile db
```

`--profile release` 现在一定是 BLOCKED，因为应用还没有实现。这是防止虚假“生产就绪”结论的门禁，属于正常现象。

## 第二步：看设计

用浏览器打开 `design/index.html`。里面是三个可以直接操作的原型，共 31 个界面：网页端 20、浏览器扩展 4、管理后台 7。不是效果图——命令栏能输入，按钮都接了动作，数据存在浏览器本机，可以切换明暗主题与中英文。`design/screenshots/` 有每一页的截图。实现时界面以这些页面为准。

## 第三步：准备虚拟机

按 `docs/40_AUTONOMOUS_DEV_VM.md` 准备一台专用虚拟机：里面没有生产凭据、没有你的私人资料；给代理的 Git 凭据只能推送工作分支；出网只放行包管理源、代码托管与你批准的模型接口（不这样做时，把决定与剩下的风险写成一条 ADR，例如 ADR-019）。

## 第四步：把目标交给代理

在虚拟机里、仓库根目录下，启动你使用的 AI 编程代理的全自动模式，把下面这段话作为目标：

```text
完整读取当前仓库的 AGENTS.md 与 goal.md，并严格按它们执行。把这个仓库当作待开发的项目，不是已完成的应用：
按 tasks/BACKLOG.json 的依赖顺序实现 M0–M7，写真实的测试，运行、修复、迭代，原始日志留在 reports/runtime，证据摘要写进 reports/evidence 并提交。
contracts/ 下的合同、database/001_initial.sql、design/ 下的设计是固定的，不得为了省事而修改；确需修改时走 goal.md 的改合同流程。
每一轮结束做 goal.md 的偏航自检；到达 .ai/checkpoints.json 的硬检查点时停下并写里程碑报告。
只有 goal.md “什么时候算完成”的十三条全部成立，才能声明发布候选完成；未运行、受阻的项目不得算作通过。
到达预算、缺少授权或同一根因反复失败时，保存断点并停止，不绕过安全边界。
```

不同的代理工具启动长任务的方式不同，以它自己的帮助为准。1.0 版开发包验证过的 Pi `/goal` 用法（见 [S17](docs/30_SOURCES.md#s17)）仍然适用：把上面这段话作为 `/goal "…"` 的参数传入。

一条命令不能保证跨越机器休眠、服务故障或平台限额做完整个产品。预算用完时代理会保存断点；恢复时用 `goal.md` 末尾的恢复提示词。

## 第五步：你需要做的三件事

1. **检查点。** M1（最小闭环）、M4（百宝箱）、M7（发布候选）结束时代理会停下。看里程碑报告，实际用一用，没问题就在 `.ai/checkpoints.json` 对应条目填上 `approved_at`、`approved_by` 与 `approved_commit`（代理停下时给出的受测提交号，ADR-021），用你自己的签名密钥提交。第一次批准之前先配置签名人，做法见 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节“人的签名”（ADR-018）。
2. **授权。** 需要真实模型接口做评测时，在 `.ai/approvals.json` 里授权（同样用你的签名密钥提交）并提供一个有额度上限的测试密钥。
3. **合并与部署。** 代理只推送工作分支。你在 `.ai/approvals.json` 打开 merge_to_main 之后，代理按 `docs/40_AUTONOMOUS_DEV_VM.md` 第 7 节的条件经 PR 合并自己的工作；开关关着时由你合并（ADR-015）。按 `docs/21_DEPLOYMENT.md` 部署到云服务器，由你来做。

## 目录

| 位置 | 内容 |
|---|---|
| `goal.md`、`AGENTS.md` | 给代理的目标与规则 |
| `contracts/` | 机器合同：接口、命令、枚举、决定、需求、测试向量、文案目录 |
| `database/` | 建表脚本（46 张表，含行级隔离）与角色示例 |
| `design/` | 设计令牌、三个可用原型（网页端、浏览器扩展、管理后台）与截图 |
| `docs/` | 41 份说明文档，从总纲到部署 |
| `tasks/` | 任务表（64 个任务）与想法停车场 |
| `quality/`、`.ai/` | 门禁、检查点、预算、授权、状态 |
| `validation/`、`scripts/` | 验证工具与参考实现 |
| `connector/` | 内网模型连接器的参考实现 |
| `fixtures/`、`prompts/`、`ops/` | 测试夹具、提示词、部署模板 |
