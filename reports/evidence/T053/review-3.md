# T053 第 3 片：本机嵌入服务与健康检查，审核记录

Codex（GPT-6.2-Astra，只读，effort xhigh：部署与出口隔离）审核本片。分支 `agent/t053-embed`，叠在第 1 片的提交 `5504430` 之上（第 1 片已经合并进 main），只审相对它的改动。审核合同在 `reports/runtime/t053-3/contract.txt`（各轮之前的版本存为 `contract-r1.txt` 至 `contract-r3.txt` 与 `contract-closing1.txt` 至 `contract-closing5.txt`）：范围、T053 的步骤与验收、docs/12 与 docs/21 第 1、4、6 节的原文、本片的取舍与各轮的处理。原始结果复制在 `reports/runtime/t053-3/raw/`，演练脚本与日志在 `reports/runtime/t053-3/step1/`，这些都在开发虚拟机上，不入库。

本片改动：
- `ops/compose.production.template.yaml`：embed 服务用 Text Embeddings Inference 的 CPU 镜像（`EMBED_IMAGE`，固定到摘要）服务 Qwen3-Embedding-0.6B，按 docs/21 第 1 节加固（10001 用户、只读根文件系统、丢弃全部 capabilities、no-new-privileges、6 GB 内存、进程数上限），只在内部网络 models 上，权重是宿主机 ops 目录里 `state/models` 的只读挂载，离线（`HF_HUB_OFFLINE=1`），`--max-batch-tokens 2048`，健康检查请求容器内的 `/health`。
- `ops/models.sha256`（新文件）：固定版本 `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` 里 embed 读的 10 个文件的 SHA-256。
- `ops/.env.example`、`ops/README.md`：`EMBED_IMAGE` 与 2026-12-07 验证用的 `cpu-1.9` 的摘要；embed 镜像不再是待实现。
- `docs/21_DEPLOYMENT.md`：第 3 节第 5 步由部署用户建 `ops/state/models`；第 6 节嵌入服务的五步：首次放置权重（暂存、核对清单、改名）、启动参数、健康检查、首次启动的顺序与 `host_models`、`host_networks`，经 `setAISettings` 设嵌入槽位。
- `tests/manual/check_local_embedding.py`（新文件）：手动核对，不是门禁（CI 没有这个服务与权重，文件名不是 `test_*.py`）。经路由与出口、用正式适配器调真实服务：1024 维、已归一化、探测通过；用服务自己的 `te_request_count` 证明密文一次请求都没有；发出任何请求之前先读容器，地址、健康、端口与网络不对就停下。

## 第 1 轮

审核 `5504430..675f4f1`。结果 `raw/codex-review-20261207T195922Z-r1.vzAXhs.json`（SHA-256 `a23e972aa84b7543f57ab20bf69896da965df0526477865fd47b0ae59a3811f1`）：1 高 2 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`a84fe21`） |
|---|---|---|---|---|
| R1-01 | 高 | 设置页无法完成文档要求的嵌入槽位配置 | 成立（设置页只管两个生成槽位，ADR-042） | docs/21 第 5 步给出经 `setAISettings` 设 `routing.embedding` 的命令（带 `settings:admin` 的访问令牌、读出、改、原样写回、`If-Match`）；手动核对也经接口加条目、设槽位 |
| R1-02 | 中 | 修改模型清单和网段后缺少让配置生效的步骤 | 成立 | 写明首次启动的顺序（先起 embed 建好 models 网络、查网段、写 `app_config.json`，再起 api 与 worker），改配置后 `--force-recreate api worker` |
| R1-03 | 中 | 手动核对无法直接连接模板中的内部服务 | 成立 | 文档写出单独启动镜像的命令（第 2 轮改为接在 `--internal` 网络上） |

跟进意见（模板开头与 `ops/README.md` 仍说 embed 镜像待实现）一并改了。第 1 轮修复后手动核对 1 passed（`live-embed-r1fix.json`，SHA-256 `a154598781760aef1c7ad46e1d95f2fa5ac9f1f5905be483712f6778eb498f5c`）。

## 第 2 轮

审核 `5504430..a84fe21`。结果 `raw/codex-review-20261207T200617Z-r2.WibxNe.json`（SHA-256 `fb3c8cfefc775bb69a97c2d81f041cd89a111c679bf85c554083ddc581a2e785`）：3 中 1 低。

| 编号 | 级别 | 问题 | 核实 | 处理（`9cf2a7f`） |
|---|---|---|---|---|
| R2-01 | 中 | 同名模型会让部署命令选错嵌入条目 | 成立 | 按完整身份（本机、嵌入、`local_tei`、`http://embed:8080/v1`、模型名）并要求启用、没撤下、刚测试通过选条目，恰好一条才往下做；写回后读回核对 |
| R2-02 | 中 | 手动启动命令没有复现生产模板的出站隔离 | 成立 | 核对的服务接在 `--internal` 网络上、不发布端口；核对开始前读容器：healthy、没有发布端口、只在 internal 网络上、地址就是给它的那个 |
| R2-03 | 中 | 探测核对绕过了设置页实际使用的接口 | 成立 | 先加一条同一模型、另一地址、停用的条目，再加服务的条目；经 `testAIProvider` 提交探测、跑 worker、核对任务 succeeded 与 healthy；然后从 docs/21 读出第 5 步的 jq 程序原样执行：选出的是服务的条目 |
| R2-04 | 低 | 手动核对声明支持其他回环地址，实际只放行 127.0.0.1 | 成立 | 保留默认的回环网段，只在给了 `TECHVAULT_EMBED_NETWORK` 时加上那个网段 |

跟进意见：`ops/README.md` 改为 techvault 的三个命令已有（`backend/app/cli.py`），还没打成镜像；`/health/ready` 没注册不在本片，见文末的已知边界。修复后在 internal 网络上手动核对 1 passed（`live-embed-9cf2a7f.json`，SHA-256 `b19f2556f15d2795c77da9012bf94ecfe5de57b0d8c17e50c55c1b43433285fa`）；同一容器里访问 huggingface.co 解析不了主机名、访问 1.1.1.1 连不上。

## 第 3 轮

审核 `5504430..9cf2a7f`。结果 `raw/codex-review-20261207T204340Z-r3.jk2Nv8.json`（SHA-256 `9b1f9a1f339760b5a39329b7c481ec171541b2e9b713dffe7f586b26516516a2`）：4 中。

| 编号 | 级别 | 问题 | 核实 | 处理（`9cc4fdd`） |
|---|---|---|---|---|
| R3-01 | 中 | 隔离检查发生在嵌入请求之后 | 成立 | 发出任何请求之前先读容器；用错的地址跑一次，在第一个断言处失败，服务的 `te_request_count` 前后都是 2（`wrong-address.log`，SHA-256 `67417a93258041a084e5db36e0fa975a62baf38dfbba2557b7f1884c883e4ca1`） |
| R3-02 | 中 | 重跑配置时，旧的探测成功记录也能通过筛选 | 成立 | 第 5 步要求等设置页提示这一次测试的结果“<名称>：可用”再执行命令，写明 `healthy` 可能是从前的结果；手动核对先跑这一次的探测、核对任务 succeeded |
| R3-03 | 中 | 首次部署没有指明权重应写入哪个 Docker 卷 | 成立 | 当时写成先 `create embed`、找出 Compose 建的卷、用一次性容器拷入；收口复核中改为宿主机目录（见下） |
| R3-04 | 中 | 部署命令把 `settings:admin` 令牌放入进程参数 | 成立 | 令牌经 `read -rs` 读入，由 shell 内建的 `printf` 经标准输入交给 curl（`-H @-`），不出现在任何命令行 |

## 停审与收口复核

高、中级问题数依次为 3、3、4：第 3 轮不少于第 2 轮、第 2 轮不少于第 1 轮，按 codex-review 的停审规则不再开新一轮，对第 3 轮的修复差异做收口复核。收口复核没过，按规则修复后只复核修复差异，一共复核了 5 次；高、中级问题数依次为 3、3、2、1、1、0。

| 复核 | 范围 | 结果 | 问题与处理 |
|---|---|---|---|
| 收口复核 | `9cf2a7f..9cc4fdd` | `raw/codex-review-20261207T210527Z-rclosing.lWPv4R.json`（SHA-256 `179e3fe582009a634a4b47043daf57e323fe4dd53ca5c3a00a3199c626c47e19`）：3 中 | 往卷里拷的步骤重试会多一层目录、快照里的链接在卷里失效、一次性容器没有加固。`cea87c1` 逐条修了，跟进意见（运行时绑定的宿主端口）也补进核对 |
| 复核 1 | `9cc4fdd..cea87c1` | `raw/codex-review-20261207T213131Z-rclosing.ayhjxl.json`（SHA-256 `1b8b3f78b41fdbd088d2a42be8b6dfde4ae40d0064e864171169b5118a1c6995`）：3 中 | 三条都出在“往命名卷里拷”这个做法上。`8c49e23` 改掉做法本身：权重改为宿主机目录的只读挂载，不再需要一次性容器与 root 步骤；在新的暂存目录里准备，按 `ops/models.sha256` 逐个核对，全部通过才换上 |
| 复核 2 | `cea87c1..8c49e23` | `raw/codex-review-20261207T214021Z-rclosing.nERbm5.json`（SHA-256 `15d3eeb7927501619b674645badf049a9fd3cf6b8226453bd4d19ce4abda0ae7`）：1 高 1 中 | 部署用户没有建权重目录的权限（高）；换版本中断会丢掉能回退的版本（中）。`42a6846`：第 3 节第 5 步由部署用户以 `install -d -m 755` 建目录；第 1 步收窄为只写首次放置，换版本归部署演练 T036（docs/21 第 8 节） |
| 复核 3 | `8c49e23..42a6846` | `raw/codex-review-20261207T221309Z-rclosing.mbDpbT.json`（SHA-256 `96b6c04b1001c6452751ce02d388e01085f2bea9d3e14debfe51e50fd608ae3c`）：1 中 | 两次首次放置同时进行时，后改名的那次把暂存目录移进已放好的目录并返回成功。`3fba22f`：改名用 `mv -nT`，再核对暂存目录已不在（coreutils 9.7 的 `mv -n` 跳过时返回 0，本机核对过） |
| 复核 4 | `42a6846..3fba22f` | `raw/codex-review-20261207T221712Z-rclosing.ib3Xg8.json`（SHA-256 `ba78c8c467326f40ddd7c6b1d4e3131b321c907dc28f39f582187c8c13a05008`）：1 中 | 改了 docs/21 之后没有重写 `MANIFEST.json`。`faa09d1` 重写，manifest 与 docs 两档 PASS |
| 复核 5 | `3fba22f..faa09d1` | `raw/codex-review-20261207T221856Z-rclosing.AjzC2h.json`（SHA-256 `fbc3a23bc6a5886cb637b34920e5833ea2eda2283cee94919cac70ae6c80ec75`）：通过 | 没有问题 |

## 演练

第 1 步的命令都从文档里原样取出执行，不另写一份：

- `step1/run.log`（`cea87c1`，SHA-256 `632e0f6e6e34087a6d4310876a5aa71c82b836af5aaa5bdd5a62887cad93bce5`）：当时往命名卷里拷的做法，拷两次（第二次先把卷里的拷贝弄坏）目录清单相同；embed 在卷上 healthy。
- `step1/run2.log`（`8c49e23`，SHA-256 `2dcfe4f35e020b13ee73dedab8699f904594409a9b6748502d9147c1c2c061c8`）：宿主机目录与暂存改名的做法；坏快照都停下、现用目录不变；embed healthy、挂载 rw=false。
- `step1/run3.log`（`42a6846`，SHA-256 `c3c4d029e83bd0169608b2e25453fc2ed4f0eb34225a913311d9f8deaee9191c`）：部署用户 umask 077，先执行第 3 节第 5 步部署用户的那一行。Hugging Face 式快照（10 个文件都是指向 blobs 的相对链接）首次放置：目录 755、文件 644，清单核对通过；再放一次在第一行停下，什么都不变；embed 在这个目录上 healthy（10001、只读根文件系统、挂载 rw=false）；新的检出上，指向缺失 blob 的快照与一个文件内容不同的快照都停下，什么都没放上，留下暂存目录。
- `step1/run4.log`（`3fba22f`，SHA-256 `b7fea174a8b5c104111bd8fa5d93be1b63f30ffa7648982f0904c98944bdd793`）：run3 的全部情形，另加新的检出上两次放置同时开始：退出码 0 与 1，放好的目录里没有 `.stage-*`、清单核对通过，旁边留下停下那次的暂存目录 1 个（它过了第一行的检查，停在改名处）。`faa09d1` 只改了 `MANIFEST.json`，第 1 步的命令与 `3fba22f` 相同。

手动核对在 `cea87c1` 上通过（`live-embed-cea87c1.json`，SHA-256 `8a50bb6ef920e1c40c814196eb275286c6ff772bff65072e9837a9c8e00604b0`）：1024 维、已归一化、探测通过、密文的请求数为零，容器 healthy、没有发布端口、只在 internal 网络上。之后的提交改了 docs/21、模板的挂载与 `ops/models.sha256`，核对脚本只改了文档字符串里的一句（权重放在哪）；挂载改动后的 embed 由 run2 至 run4 按模板启动过。

## 已知边界

- 换模型版本（新版本另放、保留上一个能用的版本、切换、起不来时退回）不在第 1 步，与整套拓扑的升级与回滚一起归部署演练 T036（docs/21 第 8 节）。
- 第 1 步失败时留下暂存目录（`state/models/.stage-*`），文档要求看过原因后删掉，不自动删。
- 部署目录里放了权重以后，`scripts/verify.py` 的清单核对会把 `ops/state/` 下的文件列为多出的（`ops/state/` 在 `.gitignore` 里，Caddy 的证书目录已是同样的情形）；部署目录里的清单核对归 T036 的打包演练。
- `/health/ready` 在 `backend/app/main.py` 里还没注册，docs/21 第 5 节沿用它；整套部署演练时补验。
- 手动核对不是门禁：CI 没有这个服务与权重。它的结果只在开发虚拟机上（见上）。
