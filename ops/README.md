# 部署模板的使用边界

| 文件 | 用途 |
|---|---|
| `compose.infra.yaml` | 只起一个开发用的数据库 |
| `compose.production.template.yaml` | 生产拓扑：caddy、api、worker、db、embed、ocr、egress，另有一次性的 migrate 任务 |
| `Caddyfile` | 反向代理与自动 HTTPS |
| `.env.example` | 环境变量示例 |
| `models.sha256` | 本机嵌入模型（Qwen3-Embedding-0.6B，固定版本）每个文件的 SHA-256，放权重时逐个核对，见部署文档第 6 节 |

这些是待实现产品的拓扑合同，不是成品安装器。它们通过了静态检查（`validation/test_contracts.py`：只有 caddy 对外、全部容器非 root 与只读、api 与 worker 不在能出网的网络上）。2026-11-29 在本机用真实容器启动过 caddy 与 db，并用替身服务按 api 的配置验证了转发、内容安全策略、上传上限与 api 不能出网（ADR-012）；**整套拓扑没有完整启动过**。`techvault serve`、`techvault worker`、`techvault migrate` 三个命令已有（`backend/app/cli.py`），但还没有打成镜像、在这套拓扑里启动过；ocr、egress 两个镜像要在开发中实现；embed 用现成的 Text Embeddings Inference 镜像（T053，2026-12-07 按模板的限制单独启动过，见 `docs/21_DEPLOYMENT.md` 第 6 节）。

要点：

- 对外只有 caddy 的 80 与 443。能出网的只有 caddy（申请证书）与 egress；api、worker、db、embed、ocr 只在 internal 网络上，worker 的出站只经 egress。
- 内部网络不等于抓取防护：egress 代理必须在域名解析之后校验目标地址，拒绝内网、回环、链路本地与云元数据地址，并且不信任环境变量里的代理设置。
- 应用用运行角色连接数据库（非所有者、非超级用户、无 BYPASSRLS），不能复用 `db_admin_password`。迁移是用迁移角色执行的一次性任务（migrate，属于 ops profile）。见 `database/roles.example.sql`。
- 全部容器不以 root 运行，所以密钥文件与 Caddy 的证书目录要交给容器里的用户，步骤见部署文档第 3、4 节。
- 密钥文件放在 `ops/secrets/`，只在部署的机器上创建，不进版本库。开发包里没有任何真实密钥。
- 发布门禁没有全部通过之前，不要对公网开放。

完整步骤见 [部署](../docs/21_DEPLOYMENT.md) 与 [运维与备份](../docs/22_OPERATIONS_BACKUP.md)。
