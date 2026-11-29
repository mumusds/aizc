# 部署模板的使用边界

| 文件 | 用途 |
|---|---|
| `compose.infra.yaml` | 只起一个开发用的数据库 |
| `compose.production.template.yaml` | 生产拓扑：caddy、api、worker、db、embed、ocr、egress |
| `Caddyfile` | 反向代理与自动 HTTPS |
| `.env.example` | 环境变量示例 |

这些是待实现产品的拓扑合同，不是成品安装器。它们通过了 YAML 语法与危险默认值的静态检查（数据库不映射到公网、镜像必须显式指定），**没有在开发包的制作环境里启动过**。`techvault serve`、`techvault worker`、`techvault migrate` 以及 embed、ocr、egress 三个镜像都要在开发中实现。

要点：

- 对外只有 caddy 的 80 与 443。db、embed、ocr 只在内部网络；worker 没有入站端口，出站只经 egress。
- 内部网络不等于抓取防护：egress 代理必须在域名解析之后校验目标地址，拒绝内网、回环、链路本地与云元数据地址，并且不信任环境变量里的代理设置。
- 应用用运行角色连接数据库（非所有者、非超级用户、无 BYPASSRLS），不能复用 `db_admin_password`。迁移是用迁移角色执行的一次性任务。见 `database/roles.example.sql`。
- 密钥文件放在 `ops/secrets/`，只在部署的机器上创建，不进版本库。开发包里没有任何真实密钥。
- 发布门禁没有全部通过之前，不要对公网开放。

完整步骤见 [部署](../docs/21_DEPLOYMENT.md) 与 [运维与备份](../docs/22_OPERATIONS_BACKUP.md)。
