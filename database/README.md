# 数据库

| 文件 | 内容 |
|---|---|
| `001_initial.sql` | 第一个迁移：45 张表、索引、行级安全策略。Alembic 把它原样作为初始版本 |
| `roles.example.sql` | 迁移角色与运行角色的示例 |

说明文档是 [docs/06_DATABASE.md](../docs/06_DATABASE.md)。

## 验证状态

这份脚本在 PostgreSQL 16.15 加 pgvector 0.8.7 与 pg_trgm 上实际执行通过，`validation/test_database_live.py` 的 20 个用例检验了：全部表建成且非实例级的表都强制行级安全；没有工作区上下文时读不到也写不进；跨工作区读写与关系被拒；保险箱按所有者隔离且管理员读不到；管理员只能读八张运行元数据表；类型、子类型、密文的约束；幂等键；任务租约与 SKIP LOCKED 并发领取；向量维度与唯一生效的嵌入配置；中文预分词的全文检索；连接器、提醒、导入、用量、令牌权限的约束。

**没有在目标版本 PostgreSQL 17 上执行过。** 在 17 上运行：

```bash
export TECHVAULT_TEST_DATABASE_URL=postgresql://postgres:密码@127.0.0.1:55432/postgres
python scripts/verify.py --profile db
```

这些用例验证的是表结构与策略，不验证应用代码。应用层的隔离、并发、迁移回滚测试属于门禁 G3。

## 修改

表结构是合同。修改按 `goal.md` 的改合同流程走，并且作为新的迁移文件追加，不改 `001_initial.sql`。
