-- 角色示例：迁移角色与应用运行角色分离。密码用部署时生成的随机值替换，本文件不含真实凭据。
-- 由数据库管理员在建库后执行一次；001_initial.sql 由 techvault_migrator 执行。
-- 关键点：techvault_app 不是表的 owner，不是 superuser，没有 BYPASSRLS，因此行级隔离对它生效。

CREATE ROLE techvault_migrator LOGIN NOSUPERUSER NOBYPASSRLS CREATEROLE PASSWORD :'migrator_password';
CREATE ROLE techvault_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'app_password';

-- 迁移角色拥有数据库：PostgreSQL 15 起 public 模式只对数据库 owner 开放建表，迁移工具的版本表也要在自己的模式里（ADR-016）。
ALTER DATABASE techvault OWNER TO techvault_migrator;
GRANT CONNECT ON DATABASE techvault TO techvault_app;
GRANT USAGE ON SCHEMA public TO techvault_app;

-- vector 不是受信任扩展，迁移角色不是 superuser：由数据库管理员在建库后先建好两个扩展，001_initial.sql 里的
-- CREATE EXTENSION IF NOT EXISTS 随后不再需要额外权限。
--   CREATE EXTENSION IF NOT EXISTS vector;
--   CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 以下授权在 001_initial.sql 执行之后运行。
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO techvault_app;
REVOKE DELETE ON users, workspaces, memberships, schema_metadata FROM techvault_app;
REVOKE INSERT, UPDATE, DELETE ON schema_metadata FROM techvault_app;
-- admin_* 视图包含在上面的 ON ALL TABLES 里：应用角色只能读，写入由视图上的触发器拒绝（ADR-011）。
-- 管理员的任务操作只能经由这个函数；函数默认不对 PUBLIC 开放。
GRANT EXECUTE ON FUNCTION admin_job_action(uuid, text) TO techvault_app;
ALTER DEFAULT PRIVILEGES FOR ROLE techvault_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO techvault_app;

-- 每个事务开始时由认证中间件设置（SET LOCAL，事务结束自动失效）：
--   SET LOCAL app.workspace_id = '<当前工作区>';
--   SET LOCAL app.user_id      = '<当前用户>';          -- 保险箱两张表按用户再隔离一层
--   SET LOCAL app.instance_admin = 'on';                -- 仅限已验证的管理员会话访问 /api/v1/admin/ 时；只经由 admin_* 视图读
--   SET LOCAL app.connector_token_hash = '<sha256>';   -- 仅限 /api/v1/connector/ 路由：先凭令牌哈希查到连接器，再设 app.workspace_id
-- 这三个值绝不能取自客户端提交的 JSON。连接池归还连接前必须确认没有残留的会话级设置。
