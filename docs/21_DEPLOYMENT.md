# 部署

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

本文描述 V1 的目标部署形态（决定 D18）。`ops/` 下的文件是模板。2026-11-29（ADR-012）在本机用真实容器启动过其中的 caddy 与 db，并用一个替身服务按 api 的配置验证了转发、内容安全策略、上传上限与“api 不能出网”；api、worker、ocr、egress 的镜像还不存在（embed 用现成的 Text Embeddings Inference 镜像，2026-12-07 按模板的限制在本机单独启动过，见第 6 节），**整套拓扑没有完整启动过**。真正的部署演练是任务 T036 的内容。

## 1. 形态

一台境外云主机，Docker Compose。

```
互联网 ──443──► caddy ──web──► api ──data──► db（PostgreSQL 17 + pgvector + pg_trgm）
                                │              ▲
                                └──models──► embed（本机嵌入与重排；检索时算查询向量）
                worker ──data──────────────────┘
                  ├──models──► embed、ocr（本机文字识别）
                  └──egress──► egress（抓取出口代理）──outbound──► 互联网
使用者内网的连接器 ──443──► caddy ──► api（出站长轮询，服务器不主动连内网）
```

线上的名字是 Compose 里的网络。只有 edge（caddy 所在，证书申请也走它）与 outbound（出口代理所在）不是 internal 网络。

| 规定 | 说明 |
|---|---|
| 唯一对外端口是 443 | Caddy 自动申请与续期证书（[S24](30_SOURCES.md#s24)）；80 只用于跳转 |
| 数据库不对外 | 只在内部网络，不映射端口 |
| worker 没有入站端口 | 只主动连数据库、本机模型、出口代理 |
| api 不直接访问互联网 | api 只在 internal 网络上：经 web 与 caddy 相连，经 data 连数据库，经 models 调本机的嵌入与重排（检索时要算查询向量）。抓取与生成类的模型调用都在 worker |
| 抓取只经出口代理 | 代理在解析之后校验地址，拒绝内网、回环、链路本地、云元数据地址 |
| 容器 | 全部非 root 用户、只读根文件系统、丢弃全部 capabilities、禁止提权（no-new-privileges）、限制内存与进程数。caddy 以 10001 用户运行，用容器内的 sysctl 放开低端口，不需要 NET_BIND_SERVICE；db 直接以镜像里的 postgres 用户启动 |
| 迁移 | 一次性的 migrate 任务（Compose 的 ops profile），用迁移角色连接；运行中的 api 与 worker 拿不到迁移角色的凭据 |
| 镜像 | 固定到摘要（digest），不用浮动标签 |

## 2. 主机规格

| 规模 | 建议 | 说明 |
|---|---|---|
| 一个人到十来个人 | 4 核、16 GB 内存、100 GB SSD | 本机嵌入模型（约 0.6B 参数）在 CPU 上运行要占 2 到 4 GB 内存 |
| 几十个人 | 8 核、32 GB、数据盘单独挂载 | worker 开多个副本 |
| 更多 | 嵌入服务挪到带显卡的主机；数据库独立 | 见 [架构](04_ARCHITECTURE.md) 第 9 节 |

这些是起点，不是保证。实际容量以 T030 的基准测试为准。

## 3. 准备

1. 一个域名，A 记录指向云主机。
2. 云主机安全组只放行 80、443 与你自己用的 SSH。
3. 安装 Docker 与 Compose 插件。
4. 时间同步开启（提醒依赖准确的时钟）。
5. 以部署用户建好 `state` 与放本机模型权重的 `state/models`（在 ops 目录里，第 6 节），权限写明，不随 umask；再建 Caddy 存证书与 ACME 账号的目录，交给容器里的 10001 用户（Caddy 不以 root 运行，写不了 root 的目录）。先用 sudo 建过 Caddy 目录的主机，`state` 已属 root，就用 `sudo install -d -m 755 -o "$USER" ops/state/models` 补建：

   ```bash
   install -d -m 755 ops/state ops/state/models
   sudo install -d -m 700 -o 10001 -g 10001 ops/state/caddy
   ```

6. 部署机的 Docker 客户端不要配置代理（`~/.docker/config.json` 里的 proxies）。它会把 HTTP_PROXY 注入每个容器，Caddy 的反向代理会跟随它，把发往 api 的请求送到代理去。2026-11-29 的验证就踩到过。

## 4. 配置

复制 `ops/.env.example` 为 `ops/.env`，填写域名与镜像摘要。在 `ops/secrets/` 下创建下面三个文件，不进版本库。Compose（非 swarm 模式）把密钥文件原样挂进容器，不支持改属主与权限，所以文件要交给容器里的用户、权限 0400：

| 文件 | 内容 |
|---|---|
| `db_admin_password` | 数据库引导超级用户 techvault_bootstrap 的密码，只用于建角色、扩展与授权。属主是数据库镜像里的 postgres 用户 |
| `app_config.json` | 应用配置：运行角色的数据库连接串、服务端加密主密钥、初始化密钥、SMTP（可选）、对象存储路径。属主 10001 |
| `migrator_config.json` | 迁移角色 techvault_migrator 的数据库连接串，只给 migrate 任务。属主 10001 |

```bash
docker run --rm "$POSTGRES_IMAGE" id -u postgres          # pgvector/pgvector:pg17 是 999
sudo install -m 0400 -o 999 -g 999 db_admin_password ops/secrets/
sudo install -m 0400 -o 10001 -g 10001 app_config.json migrator_config.json ops/secrets/
```

要点：

- 应用用运行角色连接数据库（`database/roles.example.sql`）：不是表的所有者、不是超级用户、没有 BYPASSRLS。迁移用另一个角色，作为一次性任务执行。
- 服务端加密主密钥用于加密模型密钥、webhook 地址等配置，与数据库备份分开保管。它**不是**保险箱的密钥——保险箱的密钥只在使用者手里。
- 初始化密钥是一次性的：用它创建第一个管理员之后即作废。
- 两个配置文件都是 JSON，写错或多出的键会让程序拒绝启动。T025 起用到的键：`app_config.json` 有 `database_url`（运行角色的 `postgresql://` 连接串）、`public_origin`（浏览器里的地址，如 `https://你的域名`，带 Cookie 的写请求必须来自它）、`bootstrap_secret`（至少 32 个字符，可用 `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` 生成；建好管理员后可以删掉）；`migrator_config.json` 只有 `database_url`。其余几项（加密主密钥、SMTP、对象存储路径）由实现它们的任务加入。T018 起 `app_config.json` 还有三个可选的键（[ADR-028](26_ADR.md)）：`host_models`，本机部署的模型清单，每条写 `base_url`、`provider_type`、`role`、`model_name`，工作区只能从中选用 location=host 的条目，不能自己加或改；`host_networks`，连接本机模型时对端地址必须落在的网段，默认只有回环（`127.0.0.0/8`、`::1/128`），本机模型容器在 Compose 的内部网络里时把那个网段加进来（链路本地地址不支持，模型不能部署在 `169.254.0.0/16` 或 `fe80::/10` 上）；`egress_test_allow`，远程模型条目可以连接的非公网记录端点，每条写 `ip` 与 `port`（精确到那一个端点，同一地址上的其他服务不放行），只给开发与测试用，生产环境保持为空（默认）。T006 起还有一个可选的键（[ADR-047](26_ADR.md)）：`fetch_test_allow`，抓取网页与图片时可以连接的非公网测试站点，写法与 `egress_test_allow` 相同、两者互不放行，只给开发与测试用，生产环境保持为空（默认）；`object_store_path`（[ADR-048](26_ADR.md)），存原件、网页与图片的目录，绝对路径，部署时建好、属主 10001、权限 0700，模板里是 `objects` 卷挂载的 `/var/lib/techvault/objects`，没有它时什么都存不了。`egress_proxy`（[ADR-049](26_ADR.md)），抓取出站经过的出口代理，写 `host`（主机名或 IP 地址）与 `port`，模板里是 `egress` 的 3128 端口；设了它，每一跳都向代理发 CONNECT 到抓取器核验过的地址；不设时直连，只给开发与测试用，生产的 worker 只能经它出站（模板里 worker 的环境变量 `TECHVAULT_EGRESS_PROXY` 程序不读，地址写进这里）。
- 第三方模型的密钥由各使用者在界面里填写，不放在环境变量里。T029 起 `app_config.json` 还有一个可选的键（[ADR-036](26_ADR.md)）：`secret_key`，服务端加密主密钥，32 个随机字节的标准 Base64（44 个字符，可用 `python3 -c "import secrets, base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"` 生成），用来加密使用者填写的模型密钥；没有它时不能保存模型密钥，换了它以后已存的密钥都要重新填写。带密钥的模型条目只能用 HTTPS 地址。替身模型没有配置键，只能由测试代码注册。

## 5. 启动

```bash
cd ops
docker compose -f compose.production.template.yaml --env-file .env config --quiet   # 先检查展开后的配置
docker compose -f compose.production.template.yaml --env-file .env up -d db
# 以 techvault_bootstrap 执行 database/roles.example.sql 的前半部分：建两个角色、把数据库交给迁移角色、建两个扩展
docker compose -f compose.production.template.yaml --env-file .env --profile ops run --rm migrate   # 迁移角色执行迁移
# 再执行 roles.example.sql 的授权部分（必须在建表之后）
# 用本机嵌入模型时，先按第 6 节第 4 步起 embed、把 models 网段与模型写进 app_config.json，再执行下一行
docker compose -f compose.production.template.yaml --env-file .env up -d    # migrate 属于 ops profile，不会随之启动
curl -fsS https://你的域名/health/ready
```

然后用初始化密钥创建管理员（`bootstrap`），登录后台创建邀请。

## 6. 本机模型

`embed` 与 `ocr` 是两个只在内部网络的服务。首次启动需要下载模型权重：在构建镜像时打包进去，或启动前放进挂载卷，**不在运行时从外网下载**（worker 的出口代理不放行模型仓库）。建议的嵌入模型见 [模型与提示词](12_AI_PROVIDERS_PROMPTS.md)。

嵌入服务（T053）用 Text Embeddings Inference 的 CPU 镜像（`EMBED_IMAGE`，固定到摘要），服务 Qwen3-Embedding-0.6B，接口与 OpenAI 的 `/v1/embeddings` 兼容，返回 1024 维、已归一化的向量。2026-12-07 用 `cpu-1.9`（摘要记在 `ops/.env.example`）按模板的限制在本机启动过：10001 用户、只读根文件系统、丢弃全部 capabilities、6 GB 内存上限、权重只读挂载、离线。步骤：

1. 权重放在宿主机上 ops 目录里的 `state/models/Qwen3-Embedding-0.6B/`（部署时才建，不在版本库里；`state/models` 在第 3 节第 5 步建好）。模板把 ops 目录里的 `state/models` 只读挂到 embed 的 `/models`，embed 以 10001 用户读它，所以目录与文件对任何用户可读就行，不用交给 10001，也不用另起容器往卷里拷。权重固定到模型仓库的一个版本：2026-12-07 验证用的版本是 `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`，embed 读的每个文件的 SHA-256 都记在 `ops/models.sha256`（其中 `model.safetensors` 是 `0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd`）。

   这里只写首次放置。`SNAPSHOT` 是下载好的快照目录，写绝对路径；Hugging Face 缓存里的快照也可以，那里的文件是指向同级 `blobs` 的链接，拷的时候换成链接指向的文件。先在一个新的空目录里准备，清单里的文件全部在、全部对，才改名成 embed 读的目录；任何一步失败就停下，embed 读的目录不会被改动，失败留下的暂存目录（`state/models/.stage-*`）看过原因后删掉：

   ```bash
   cd ops
   ( set -euo pipefail
     test ! -e state/models/Qwen3-Embedding-0.6B   # 首次放置：已经有了就停下
     SUMS=$PWD/models.sha256
     STAGE=$(mktemp -d "$PWD/state/models/.stage-XXXXXX")
     cp -RL "$SNAPSHOT"/. "$STAGE"/                # 拷快照里的内容（不多一层目录）；-L：拷链接指向的文件
     test -z "$(find "$STAGE" -type l)"            # 没有留下链接
     (cd "$STAGE" && sha256sum --strict --quiet -c "$SUMS")   # 清单里的每个文件都在、都对
     chmod -R a+rX "$STAGE"                        # mktemp 建的目录只有自己能读
     mv -nT -- "$STAGE" state/models/Qwen3-Embedding-0.6B   # 目标已在（另一次放置刚放好）就不动它
     test ! -e "$STAGE" )                          # 没改成名（mv -n 跳过时也返回 0）就是失败
   ```

   换模型版本（新版本另放、保留上一个能用的版本、切换、新版本起不来时退回）不在这一步：它和整套拓扑的升级与回滚一起，归部署演练（T036，第 8 节）。
2. 模板的启动参数里有 `--max-batch-tokens 2048`：用默认值时，服务在 6 GB 内存上限里预热就被杀掉（2026-12-07 实测）。
3. 健康检查用镜像里的 curl 请求 `/health`，模型载入、预热完才通过，首次启动要一两分钟。
4. api 与 worker 只在启动时读一次 `app_config.json`，所以首次启动时先起 embed、再写配置、最后起 api 与 worker：第 5 节启动 db、执行迁移与授权之后，先 `docker compose -f compose.production.template.yaml --env-file .env up -d embed`，这一步同时建好 models 网络；用 `docker network inspect` 查出它的网段（Compose 的网络名带项目名前缀，如 `ops_models`）。然后在 `app_config.json` 的 `host_models` 里加一条：`base_url` 为 `http://embed:8080/v1`，`provider_type` 为 `local_tei`，`role` 为 `embedding`，`model_name` 为 `qwen3-embedding-0.6b`；把这个网段加进 `host_networks`。最后再执行第 5 节的 `up -d`。已经在运行的实例改了 `app_config.json`（加模型、换网段，或者网络重建后网段变了）以后，要重建 api 与 worker，它们才会读到：`docker compose -f compose.production.template.yaml --env-file .env up -d --force-recreate api worker`。
5. 在设置页添加这个本机模型并测试连接，等页面提示这一次测试的结果“<名称>：可用”再往下做。`getAISettings` 的 `healthy` 是这个条目最近一次写回的结果：这一次还没测完、或没测成时，它可能还是从前的 `true`。设置页只管两个生成槽位（ADR-042），嵌入槽位要经接口 `setAISettings` 设置：在设置页的访问令牌里新建一个带 `settings:admin` 的令牌，读出设置，按完整身份选出这个条目（本机、嵌入、`local_tei`、地址 `http://embed:8080/v1`、模型名都相符，启用、没撤下、刚才测试通过），恰好一条才往下做；把 `routing.embedding` 设为它的 id，连同其余设置与全部条目原样写回，`If-Match` 写读到的 `revision`；写完读回，核对 `routing.embedding` 就是选出的 id，再撤销令牌。令牌只从标准输入交给 curl（`read -rs` 读进来，`printf` 是 shell 内建的命令，`-H @-` 从标准输入读请求头），不出现在任何进程的命令行里。同名的模型可以有别的地址（比如换过地址后撤下的旧条目），只按模型名选会选错。

   ```bash
   API=https://你的域名/api/v1/settings/ai
   read -rs TOKEN                          # 粘贴令牌后回车，不回显
   auth() { printf 'Authorization: Bearer %s\n' "$TOKEN"; }
   auth | curl -fsS -H @- "$API" > ai.json
   ID=$(jq -er '[.providers[] | select(.location == "host" and .role == "embedding" and .provider_type == "local_tei"
                                       and .base_url == "http://embed:8080/v1" and .model_name == "qwen3-embedding-0.6b"
                                       and .enabled and (.retired | not) and .healthy == true)]
                | if length == 1 then .[0].id else error("匹配的条目有 \(length) 条，要恰好一条") end' ai.json) &&
   jq --arg id "$ID" '{enabled, remote_content_policy, daily_budget, embedding_dimension, output_locale,
        routing: (.routing + {embedding: $id}),
        providers: [.providers[] | {id, name, location, role, provider_type, base_url, model_name, connector_id,
                                    enabled, input_price, output_price}]}' ai.json > ai-write.json &&
   auth | curl -fsS -o /dev/null -X PUT -H @- -H "Content-Type: application/json" \
        -H "If-Match: \"$(jq -r .revision ai.json)\"" --data @ai-write.json "$API" &&
   auth | curl -fsS -H @- "$API" | jq -e --arg id "$ID" '.routing.embedding == $id'
   ```

   最后一行输出 `true` 才算设好。第一个 jq 报错说明没有或不止一条相符的条目：先在设置页看清再做。PUT 得到 412 说明这期间设置被别处改过：从头重新读出再写。`tests/manual/check_local_embedding.py` 按这几步核对过（2026-12-07，在与模板一样的 internal 网络上，用的就是这里的三个 jq 程序）。

## 7. 内网模型连接器

连接器不部署在云主机上，由使用者在自己内网的机器上运行，见 [内网模型连接器](34_MODEL_CONNECTOR.md)。云主机这边不需要为它开任何端口：它走 443 连进来。

Caddy 对长轮询路径（`/api/v1/connector/poll`）的读超时要大于 30 秒，模板里已设置。

## 8. 升级与回滚

1. 停掉 api 与所有 worker，等 worker 退出；这以后没有写入。停止信号让正在跑的任务在它的步长时间内做完；没做完就被强行停下的，租约过期以后，还有尝试次数的交给新的 worker 重做，已是最后一次的失败（存入任务这样失败的，存入也记为失败；使用者可以重试这个任务，管理员也可以重试，任务行按保留期清理以后才只能重新存一次，见 ADR-040）。
2. 备份（见 [运维与备份](22_OPERATIONS_BACKUP.md) 第 3 节；服务已经停着，最后一步不恢复服务）。
3. 拉取新镜像（按摘要）；运行 migrate 任务；启动新的 worker 与 api。先全部停下（ADR-067 第 5 条）：迁移里的回填只扫一次（如 0002 给生成文章补排任务），旧代码在迁移以后写下的行不会再被扫到；备份以后没有写入，从备份恢复不丢已经确认的存入；旧 api 不与新 worker 同时运行。
4. 迁移必须向前兼容一个版本：新代码能读旧结构。旧代码在迁移以前已经停下，不在新结构上运行。
5. 回滚：换回旧镜像摘要并重启；涉及不可逆迁移的版本在发布说明里标明，回滚需要从第 2 步的备份恢复（新版本运行以后的写入随之丢掉）。

升级与回滚各演练一次并留下记录，是 R036 的完成标准。

### 8.1 部署演练

部署由人完成（D25）。演练分两种（ADR-025）：

- **本机演练（T036，开发期）**：在开发虚拟机里一个隔离的全新虚拟机或容器环境中，按本文用 Docker Compose 部署，入口只能从演练环境访问（用容器演练时把 Caddy 的 80、443 只绑定到回环地址，启动后核对实际监听地址），用自签证书或本地 CA 验证 HTTPS，验证数据库不对外、worker 没有入站端口，升级与回滚各演练一次。不需要域名、安全组，也不需要 `public_deployment` 授权。
- **云主机部署（T099，发布验收）**：由人在一台干净的临时境外云主机上按本文部署、升级与回滚，安全组只放行部署者自己的 IP，不放真实数据。演练要限时授权、结束后收回（ADR-013 第 5 项）；授权怎样记录才不改变冻结候选的受测内容、演练记录的格式，由 T099 开工前的发布流程 ADR 定下。演练记录作为发布验收的证据提交。

代理不部署到真实云主机，也不改 `.ai/approvals.json`。

## 9. 上线前检查

- [ ] `https://域名` 证书有效；HTTP 自动跳转。
- [ ] 从公网扫描，只有 80 与 443 开放。
- [ ] 数据库端口从公网与宿主机外部都连不上。
- [ ] 响应头有内容安全策略、HSTS；Cookie 带 Secure、HttpOnly、SameSite。
- [ ] 抓取一个指向内网地址的链接被拒绝。
- [ ] 备份任务已配置并做过一次恢复演练。
- [ ] 初始化密钥已作废；没有默认账号与默认密码。
- [ ] 发布门禁 G0–G9 在这个版本上全部通过。

最后一条没有满足之前，不要对公网开放。
