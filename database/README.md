# 数据库

| 文件 | 内容 |
|---|---|
| `001_initial.sql` | 第一个迁移：45 张表、索引、行级安全策略。Alembic 把它原样作为初始版本 |
| `roles.example.sql` | 迁移角色与运行角色的示例；数据库归迁移角色所有（ADR-016） |

说明文档是 [docs/06_DATABASE.md](../docs/06_DATABASE.md)。

## 验证状态

这份脚本在 2.0 时于 PostgreSQL 16.15 加 pgvector 0.8.7 与 pg_trgm 上执行通过；2.1 勘误（ADR-011）后于 PostgreSQL 17.12 加 pgvector 0.8.7 上执行通过。`validation/test_database_live.py` 的 28 个用例检验了：服务器是 PostgreSQL 17（其他大版本直接判失败）；全部表建成且非实例级的表都强制行级安全；没有工作区上下文时读不到也写不进；跨工作区读写与关系被拒；保险箱按所有者隔离且管理员读不到；管理员只能经由 `admin_*` 视图读八张运行元数据表的元数据列，任务的重试与取消只经由 `admin_job_action`，并且按生产的角色关系（owner 没有 BYPASSRLS）另建库重跑；连接器凭令牌哈希只能查到自己；提醒通知按轮去重；三个创建接口与收藏写入的幂等键；类型、子类型、密文的约束；任务租约与 SKIP LOCKED 并发领取；向量维度与唯一生效的嵌入配置；中文预分词的全文检索；连接器、提醒、导入、用量、令牌权限的约束。

在目标版本 PostgreSQL 17 上运行：

```bash
export TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:密码@127.0.0.1:55432/postgres
python scripts/verify.py --profile db
```

这些用例验证的是表结构与策略，不验证应用代码。应用层的隔离、并发、迁移回滚测试属于门禁 G3。

## 修改

表结构是合同。修改按 `goal.md` 的改合同流程走。第一次部署之后，修改一律作为新的迁移文件追加，不改 `001_initial.sql`；在此之前（还没有任何部署过的库）的勘误直接改 `001_initial.sql`，并在 `docs/26_ADR.md` 记录，2.1、ADR-011 与 ADR-016 都是这样做的。
