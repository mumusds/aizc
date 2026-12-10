"""在真实 PostgreSQL 上执行建表脚本并检验隔离与约束。

连接来源（按顺序）：环境变量 TECHVAULT_TEST_DATABASE_URL（需有建库权限，且已安装 vector 与 pg_trgm）；
否则尝试内嵌的 pixeltable_pgserver。两者都没有时全部用例 SKIP，verify.py 会把 db 档记为 NOT_RUN，不算通过。

这里验证的是“脚本能执行、约束与行级隔离按设计生效”。它不验证应用代码，也不替代目标版本
PostgreSQL 17 上的 G3 集成测试。
"""
import os
import uuid
import warnings
from decimal import Decimal
from pathlib import Path

import pytest

psycopg = pytest.importorskip('psycopg')
R = Path(__file__).resolve().parents[1]
SQL = (R / 'database/001_initial.sql').read_text(encoding='utf-8')
IDENTITY = {'schema_metadata', 'workspaces', 'users', 'memberships', 'invites', 'instance_settings', 'sessions', 'api_tokens'}
ADMIN_READ = {'jobs', 'ai_runs', 'usage_counters', 'audit_events', 'model_connectors', 'connector_requests', 'import_sessions', 'ingestions'}
ADMIN_VIEWS = {f'admin_{t}' for t in ADMIN_READ}
# 管理员视图里不得出现的列：任何可能带用户内容或凭据的字段（ADR-011）。
CONTENT_COLUMNS = {'payload', 'raw_payload', 'request', 'result', 'input_hash', 'idempotency_key', 'payload_hash', 'token_hash',
                   'lease_token', 'root_label', 'report', 'dedupe_key', 'resource_id', 'user_revision'}


def _base_uri():
    uri = os.getenv('TECHVAULT_TEST_DATABASE_URL')
    if uri:
        return uri
    try:
        warnings.simplefilter('ignore')
        import pixeltable_pgserver as pgserver
    except Exception:
        return None
    import tempfile
    data = Path(tempfile.gettempdir()) / 'techvault-pgdata'
    return pgserver.get_server(data, cleanup_mode='stop').get_uri()


@pytest.fixture(scope='module')
def db():
    base = _base_uri()
    if not base:
        pytest.skip('没有可用的 PostgreSQL：设置 TECHVAULT_TEST_DATABASE_URL 后重跑')
    name = 'tv_' + uuid.uuid4().hex[:10]
    role = 'tvapp_' + uuid.uuid4().hex[:8]
    with psycopg.connect(base, autocommit=True) as admin:
        have = {r[0] for r in admin.execute("select name from pg_available_extensions where name in ('vector','pg_trgm')")}
        if have != {'vector', 'pg_trgm'}:
            pytest.skip(f'数据库缺少扩展：需要 vector 与 pg_trgm，现有 {sorted(have)}')
        admin.execute(f'CREATE DATABASE {name}')
    uri = base.replace('/postgres?', f'/{name}?') if '/postgres?' in base else base.rsplit('/', 1)[0] + '/' + name
    conn = psycopg.connect(uri, autocommit=True)
    conn.execute(SQL)
    conn.execute(f'CREATE ROLE {role} NOSUPERUSER NOBYPASSRLS NOLOGIN')
    conn.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
    conn.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}')
    conn.execute(f'GRANT EXECUTE ON FUNCTION admin_job_action(uuid, text) TO {role}')  # 与 database/roles.example.sql 一致
    ids = {}
    for key in ('a', 'b'):
        ws = conn.execute("INSERT INTO workspaces(name) VALUES (%s) RETURNING id", (f'ws-{key}',)).fetchone()[0]
        u1 = conn.execute("INSERT INTO users(username,password_hash) VALUES (%s,'x') RETURNING id", (f'{key}1-{name}',)).fetchone()[0]
        u2 = conn.execute("INSERT INTO users(username,password_hash) VALUES (%s,'x') RETURNING id", (f'{key}2-{name}',)).fetchone()[0]
        conn.execute("INSERT INTO memberships VALUES (%s,%s,'owner'),(%s,%s,'member')", (ws, u1, ws, u2))
        ids[key] = {'ws': ws, 'u1': u1, 'u2': u2}
    yield {'conn': conn, 'role': role, 'ids': ids, 'uri': uri}
    conn.close()
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
        admin.execute(f'DROP ROLE IF EXISTS {role}')


class As:
    """以应用角色在一个事务里执行；退出时回滚，避免用例互相影响。"""
    def __init__(self, db, ws=None, user=None, admin=False, commit=False):
        self.db, self.ws, self.user, self.admin, self.commit = db, ws, user, admin, commit

    def __enter__(self):
        c = self.db['conn']
        c.execute('BEGIN')
        c.execute(f"SET LOCAL ROLE {self.db['role']}")
        if self.ws:
            c.execute(f"SET LOCAL app.workspace_id = '{self.ws}'")
        if self.user:
            c.execute(f"SET LOCAL app.user_id = '{self.user}'")
        if self.admin:
            c.execute("SET LOCAL app.instance_admin = 'on'")
        return c

    def __exit__(self, *exc):
        self.db['conn'].execute('COMMIT' if self.commit and not exc[0] else 'ROLLBACK')
        return False


def new_resource(c, ws, type_='article', title='t', **extra):
    cols = ['workspace_id', 'type', 'title', 'source_kind'] + list(extra)
    vals = [ws, type_, title, 'manual'] + list(extra.values())
    return c.execute(f"INSERT INTO resources({','.join(cols)}) VALUES ({','.join(['%s'] * len(vals))}) RETURNING id", vals).fetchone()[0]


def test_server_is_the_target_postgresql_version(db):
    """G3 与 T000 要求在 PostgreSQL 17 上运行；在别的大版本上全部通过也不算数。"""
    num = int(db['conn'].execute('show server_version_num').fetchone()[0])
    assert num // 10000 == 17, f'需要 PostgreSQL 17，当前 server_version_num={num}'


def test_migration_creates_all_tables_with_forced_rls(db):
    rows = db['conn'].execute("""select c.relname, c.relrowsecurity, c.relforcerowsecurity from pg_class c
        join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'""").fetchall()
    assert len(rows) == 46
    for name, enabled, forced in rows:
        assert (enabled and forced) == (name not in IDENTITY), name


def test_no_context_means_no_rows_and_no_writes(db):
    a = db['ids']['a']
    with As(db, ws=a['ws'], commit=True) as c:
        new_resource(c, a['ws'], title='visible only to a')
    with As(db) as c:
        assert c.execute('select count(*) from resources').fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            new_resource(c, a['ws'])


def test_workspace_cannot_read_or_write_another(db):
    a, b = db['ids']['a'], db['ids']['b']
    with As(db, ws=b['ws']) as c:
        assert c.execute("select count(*) from resources where title='visible only to a'").fetchone()[0] == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            new_resource(c, a['ws'])
    with As(db, ws=b['ws']) as c:
        assert c.execute("update resources set title='hijack' where title='visible only to a'").rowcount == 0


def test_set_local_does_not_leak_after_transaction(db):
    a = db['ids']['a']
    with As(db, ws=a['ws']) as c:
        assert c.execute('select count(*) from resources').fetchone()[0] >= 1
    assert db['conn'].execute("select current_setting('app.workspace_id', true)").fetchone()[0] in (None, '')


def test_cross_workspace_relation_is_impossible(db):
    a, b = db['ids']['a'], db['ids']['b']
    c = db['conn']
    ra = new_resource(c, a['ws'], title='ra')
    rb = new_resource(c, b['ws'], title='rb')
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute("INSERT INTO relations(workspace_id,source_resource_id,target_resource_id,relation_type) VALUES (%s,%s,%s,'mentions')",
                  (a['ws'], ra, rb))


def test_current_version_must_belong_to_same_resource(db):
    a = db['ids']['a']
    c = db['conn']
    r1, r2 = new_resource(c, a['ws'], title='r1'), new_resource(c, a['ws'], title='r2')
    v2 = c.execute("""INSERT INTO content_versions(workspace_id,resource_id,canonical_ast,content_hash,source_hash,parser_version,pipeline_version,status,author_kind)
        VALUES (%s,%s,'{}',%s,%s,'p1','l1','validated','parser') RETURNING id""", (a['ws'], r2, 'a' * 64, 'b' * 64)).fetchone()[0]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute('BEGIN')
        try:
            c.execute('UPDATE resources SET current_version_id=%s WHERE id=%s', (v2, r1))
            c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        finally:
            c.execute('ROLLBACK')


def test_a_version_s_author_is_the_parser_a_user_or_ai(db):
    """ADR-065：ai 是正文由生成模型写成的版本（生成的文章，ADR-039）；别的值仍被拒。"""
    a = db['ids']['a']
    c = db['conn']
    r = new_resource(c, a['ws'], title='生成的文章')
    insert = """INSERT INTO content_versions(workspace_id,resource_id,canonical_ast,content_hash,source_hash,parser_version,pipeline_version,status,author_kind)
        VALUES (%s,%s,'{}',%s,%s,%s,'l1','validated',%s)"""
    for author in ('parser', 'user', 'ai'):
        c.execute(insert, (a['ws'], r, 'a' * 64, 'b' * 64, f'p-{author}', author))
    for author in ('model', 'AI', ''):
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(insert, (a['ws'], r, 'a' * 64, 'b' * 64, f'q-{author}', author))


def test_a_page_s_own_description_is_null_or_1_to_1000_characters(db):
    """ADR-081 第 2 条：网址的简介是页面自己写的，没有就是 null；空串与超过 1000 个字符的被拒。"""
    a = db['ids']['a']
    c = db['conn']
    for description in (None, '一', '简' * 1000):
        new_resource(c, a['ws'], 'website', subtype='bookmark', page_description=description)
    for description in ('', '简' * 1001):
        with pytest.raises(psycopg.errors.CheckViolation):
            new_resource(c, a['ws'], 'website', subtype='bookmark', page_description=description)


def test_type_subtype_and_secret_constraints(db):
    a = db['ids']['a']
    c = db['conn']
    new_resource(c, a['ws'], 'note', subtype='memo')
    new_resource(c, a['ws'], 'website', subtype='video')
    new_resource(c, a['ws'], 'secret', ai_policy='disabled')
    for bad in ({'type_': 'article', 'subtype': 'memo'}, {'type_': 'note', 'subtype': 'video'},
                {'type_': 'secret'}, {'type_': 'secret', 'ai_policy': 'remote_allowed'},
                {'type_': 'secret', 'ai_policy': 'disabled', 'ai_summary': 'x'}, {'type_': 'podcast'}):
        with pytest.raises(psycopg.errors.CheckViolation):
            new_resource(c, a['ws'], **bad)


def _vault_fixture(c, ids, user):
    c.execute("""INSERT INTO user_keys(workspace_id,owner_user_id,key_version,public_key,wrapped_private_key,recovery_wrapped_private_key,kdf)
        VALUES (%s,%s,1,%s,'\\x01','\\x02','{"alg":"argon2id","salt":"AA==","opslimit":3,"memlimit":268435456}') ON CONFLICT DO NOTHING""",
              (ids['ws'], user, b'\x00' * 32))
    res = new_resource(c, ids['ws'], 'secret', title='公司 VPN', ai_policy='disabled')
    c.execute("""INSERT INTO vault_items(workspace_id,resource_id,owner_user_id,key_version,ciphertext,nonce,sealed_dek)
        VALUES (%s,%s,%s,1,%s,%s,%s)""", (ids['ws'], res, user, b'c' * 40, b'n' * 12, b's' * 80))
    return res


def test_vault_is_isolated_per_user_and_hidden_from_admin(db):
    a = db['ids']['a']
    with As(db, ws=a['ws'], user=a['u1'], commit=True) as c:
        _vault_fixture(c, a, a['u1'])
    with As(db, ws=a['ws'], user=a['u1']) as c:
        assert c.execute('select count(*) from vault_items').fetchone()[0] == 1
    with As(db, ws=a['ws'], user=a['u2']) as c:  # 同一工作区的另一个成员
        assert c.execute('select count(*) from vault_items').fetchone()[0] == 0
        assert c.execute('select count(*) from user_keys').fetchone()[0] == 0
    with As(db, ws=a['ws']) as c:  # 没有用户上下文
        assert c.execute('select count(*) from vault_items').fetchone()[0] == 0
    with As(db, admin=True) as c:  # 实例管理员
        assert c.execute('select count(*) from vault_items').fetchone()[0] == 0


def test_vault_envelope_sizes_enforced(db):
    a = db['ids']['a']
    c = db['conn']
    c.execute("""INSERT INTO user_keys(workspace_id,owner_user_id,key_version,public_key,wrapped_private_key,recovery_wrapped_private_key,kdf)
        VALUES (%s,%s,1,%s,'\\x01','\\x02','{"alg":"argon2id","salt":"AA==","opslimit":3,"memlimit":268435456}') ON CONFLICT DO NOTHING""",
              (a['ws'], a['u2'], b'\x00' * 32))
    res = new_resource(c, a['ws'], 'secret', ai_policy='disabled')
    for ct, nonce, dek in ((b'c' * 40, b'n' * 11, b's' * 80), (b'c' * 40, b'n' * 12, b's' * 79), (b'c' * 16, b'n' * 12, b's' * 80)):
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO vault_items(workspace_id,resource_id,owner_user_id,key_version,ciphertext,nonce,sealed_dek) VALUES (%s,%s,%s,1,%s,%s,%s)",
                      (a['ws'], res, a['u2'], ct, nonce, dek))


def test_admin_reads_operational_metadata_but_never_content(db):
    a, b = db['ids']['a'], db['ids']['b']
    c = db['conn']
    for ids in (a, b):
        c.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key) VALUES (%s,'fetch','{}',%s)", (ids['ws'], uuid.uuid4().hex))
        c.execute("INSERT INTO usage_counters VALUES (%s,'2026-11-01','resources_saved',3) ON CONFLICT DO NOTHING", (ids['ws'],))
    with As(db, admin=True) as c2:
        # 管理员只能经由 admin_* 视图看到运行元数据
        assert c2.execute('select count(distinct workspace_id) from admin_jobs').fetchone()[0] == 2
        assert c2.execute('select count(distinct workspace_id) from admin_usage_counters').fetchone()[0] == 2
        # 应用角色直接查这八张表是零行：八条管理员策略只对表的 owner 生效（ADR-011）
        for table in sorted(ADMIN_READ):
            assert c2.execute(f'select count(*) from {table}').fetchone()[0] == 0, table
        for table in ('resources', 'content_versions', 'search_chunks', 'chunk_embeddings', 'annotations',
                      'resource_sources', 'vault_items', 'user_keys', 'reminders', 'notifications', 'artifacts'):
            assert c2.execute(f'select count(*) from {table}').fetchone()[0] == 0, table
        assert c2.execute("UPDATE jobs SET state='cancelled'").rowcount == 0  # 直接改表：一行也碰不到
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c2.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key) VALUES (%s,'x','{}','k')", (a['ws'],))
    with As(db, ws=a['ws']) as c2:  # 普通会话看不到管理员视图里的任何行
        assert c2.execute('select count(*) from admin_jobs').fetchone()[0] == 0


def test_admin_views_expose_only_metadata_columns(db):
    c = db['conn']
    views = {r[0] for r in c.execute("select table_name from information_schema.views where table_schema='public'")}
    assert views == ADMIN_VIEWS
    for view in sorted(ADMIN_VIEWS):
        cols = {r[0] for r in c.execute("select column_name from information_schema.columns where table_name=%s", (view,))}
        assert cols and not cols & CONTENT_COLUMNS, (view, cols & CONTENT_COLUMNS)


def test_admin_views_are_read_only(db):
    a = db['ids']['a']
    with As(db, admin=True) as c:  # 视图里要有行，UPDATE 与 DELETE 才会走到行级触发器
        assert c.execute('select count(*) from admin_jobs').fetchone()[0] > 0
    for stmt, args in (("UPDATE admin_jobs SET state='cancelled'", ()), ("DELETE FROM admin_jobs", ()),
                       ("INSERT INTO admin_ingestions(id,workspace_id,state) VALUES (gen_random_uuid(),%s,'accepted')", (a['ws'],))):
        with As(db, admin=True) as c:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(stmt, args)


def test_admin_job_action_only_moves_state(db):
    a = db['ids']['a']
    c = db['conn']
    queued = c.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key) VALUES (%s,'fetch',%s,%s) RETURNING id",
                       (a['ws'], '{"stage":"fetch","url":"https://private.example/a"}', uuid.uuid4().hex)).fetchone()[0]
    failed = c.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key,state,attempt,error_code) VALUES (%s,'fetch','{}',%s,'failed',3,'FETCH_TIMEOUT') RETURNING id",
                       (a['ws'], uuid.uuid4().hex)).fetchone()[0]
    with As(db, admin=True) as c2:
        assert c2.execute("select id, state, stage from admin_job_action(%s,'cancel')", (queued,)).fetchone() == (queued, 'cancelled', 'fetch')
        assert c2.execute("select state, attempt, error_code from admin_job_action(%s,'retry')", (failed,)).fetchone() == ('queued', 0, None)
        assert c2.execute("select current_setting('app.workspace_id', true)").fetchone()[0] in (None, ''), '函数结束后工作区上下文必须复原'
        assert c2.execute("select count(*) from admin_job_action(gen_random_uuid(),'cancel')").fetchone()[0] == 0
        c2.execute('RESET ROLE')
        assert c2.execute('select payload from jobs where id=%s', (queued,)).fetchone()[0] == {'stage': 'fetch', 'url': 'https://private.example/a'}
    for action, ids, kwargs, error in (('retry', queued, {'admin': True}, psycopg.errors.ObjectNotInPrerequisiteState),   # 排队中的任务不能“重试”
                                       ('delete', queued, {'admin': True}, psycopg.errors.InvalidParameterValue),
                                       ('cancel', queued, {'ws': a['ws']}, psycopg.errors.InsufficientPrivilege)):        # 普通会话
        with As(db, **kwargs) as c2:
            with pytest.raises(error):
                c2.execute('select * from admin_job_action(%s,%s)', (ids, action))
    acl = c.execute("select coalesce(array_to_string(proacl, ','), '') from pg_proc where proname='admin_job_action'").fetchone()[0]
    assert not any(entry.startswith('=') for entry in acl.split(',') if entry), f'PUBLIC 不应有执行权限：{acl}'


def test_admin_update_of_foreign_job_affects_zero_rows(db):
    with As(db, admin=True) as c:
        assert c.execute("UPDATE jobs SET priority=9").rowcount == 0


def test_admin_policy_tables_match_design(db):
    rows = db['conn'].execute("select tablename from pg_policies where policyname='instance_admin_read'").fetchall()
    assert {r[0] for r in rows} == ADMIN_READ


def test_instance_level_audit_event(db):
    with As(db, admin=True) as c:
        c.execute("INSERT INTO audit_events(workspace_id,action,target_type) VALUES (NULL,'invite.create','invite')")
    with As(db, ws=db['ids']['a']['ws']) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO audit_events(workspace_id,action,target_type) VALUES (NULL,'x','y')")


def test_idempotency_key_unique_per_workspace(db):
    a, b = db['ids']['a'], db['ids']['b']
    c = db['conn']
    q = "INSERT INTO ingestions(workspace_id,idempotency_key,payload_hash,raw_payload,created_by) VALUES (%s,'same-key',%s,'{}',%s)"
    c.execute(q, (a['ws'], 'a' * 64, a['u1']))
    c.execute(q, (b['ws'], 'a' * 64, b['u1']))  # 不同工作区可以用同一个键
    with pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(q, (a['ws'], 'b' * 64, a['u1']))


def test_job_lease_constraint_and_skip_locked_claim(db):
    a = db['ids']['a']
    c = db['conn']
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key,state) VALUES (%s,'x','{}',%s,'running')", (a['ws'], uuid.uuid4().hex))
    ws = c.execute("INSERT INTO workspaces(name) VALUES ('queue') RETURNING id").fetchone()[0]
    for i in range(2):
        c.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key) VALUES (%s,'fetch','{}',%s)", (ws, f'job-{i}'))
    claim = """WITH candidate AS (
        SELECT id FROM jobs WHERE workspace_id=%s AND state IN ('queued','retry_wait') AND next_run_at<=now() AND attempt<max_attempts
        ORDER BY priority DESC, created_at ASC, id ASC FOR UPDATE SKIP LOCKED LIMIT 1)
      UPDATE jobs j SET state='running', attempt=attempt+1, lease_token=gen_random_uuid(),
        lease_expires_at=now()+interval '90 seconds', updated_at=now()
      FROM candidate c WHERE j.id=c.id RETURNING j.id"""
    with psycopg.connect(db['uri']) as w1, psycopg.connect(db['uri']) as w2:
        j1 = w1.execute(claim, (ws,)).fetchone()[0]      # w1 的事务未提交，行仍被锁
        j2 = w2.execute(claim, (ws,)).fetchone()[0]      # w2 必须跳过被锁的行，拿到另一个任务
        assert j1 != j2
        assert w2.execute(claim, (ws,)).fetchone() is None
        w1.rollback(); w2.rollback()


def test_a_run_keeps_its_record_when_its_entry_is_deleted_but_an_embedding_profile_pins_its_entry(db):
    # ADR-036 第 7 条：运行记下自己的模型身份，删除只被运行引用的条目时运行留着、provider_config_id 置空；
    # 嵌入档案照旧锁住它引用的条目。
    a = db['ids']['a']
    c = db['conn']
    used = c.execute("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,model_name) VALUES (%s,'云端','openai_compatible','https://api.example.org/v1','m') RETURNING id", (a['ws'],)).fetchone()[0]
    run = c.execute("""INSERT INTO ai_runs(workspace_id,provider_config_id,purpose,input_hash,prompt_version,model_version,state,reserved_cost,actual_cost)
                       VALUES (%s,%s,'probe',repeat('0',64),'p1','m','succeeded',0.01,0.002) RETURNING id""", (a['ws'], used)).fetchone()[0]
    c.execute('DELETE FROM provider_configs WHERE id=%s', (used,))
    assert c.execute('SELECT workspace_id, provider_config_id, actual_cost FROM ai_runs WHERE id=%s', (run,)).fetchone() == (a['ws'], None, Decimal('0.002'))
    pinned = c.execute("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role) VALUES (%s,'本机','local','http://embed:8080','host','embedding') RETURNING id", (a['ws'],)).fetchone()[0]
    c.execute("INSERT INTO embedding_profiles(workspace_id,provider_config_id,model_name,model_version,normalization,status) VALUES (%s,%s,'m','pin','l2','retired')", (a['ws'], pinned))
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with c.transaction():
            c.execute('DELETE FROM provider_configs WHERE id=%s', (pinned,))


def test_vector_and_single_active_profile(db):
    a = db['ids']['a']
    c = db['conn']
    pc = c.execute("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role) VALUES (%s,'host','local','http://embed:8080','host','embedding') RETURNING id", (a['ws'],)).fetchone()[0]
    p1 = c.execute("INSERT INTO embedding_profiles(workspace_id,provider_config_id,model_name,model_version,normalization,status) VALUES (%s,%s,'m','1','l2','active') RETURNING id", (a['ws'], pc)).fetchone()[0]
    with pytest.raises(psycopg.errors.UniqueViolation):
        c.execute("INSERT INTO embedding_profiles(workspace_id,provider_config_id,model_name,model_version,normalization,status) VALUES (%s,%s,'m','2','l2','active')", (a['ws'], pc))
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO embedding_profiles(workspace_id,provider_config_id,model_name,model_version,dimension,normalization,status) VALUES (%s,%s,'m','3',768,'l2','building')", (a['ws'], pc))
    res = new_resource(c, a['ws'], title='vec')
    near, far = '[' + ','.join(['0.1'] * 1024) + ']', '[' + ','.join(['-0.1'] * 1024) + ']'
    for key, text, vec in (('k1', '向量 数据库 pgvector 安装', near), ('k2', '无关 内容', far)):
        ch = c.execute("INSERT INTO search_chunks(workspace_id,resource_id,chunk_key,text_content,lexical_text,chunker_version) VALUES (%s,%s,%s,%s,%s,'c1') RETURNING id",
                       (a['ws'], res, key, text, text)).fetchone()[0]
        c.execute('INSERT INTO chunk_embeddings(workspace_id,chunk_id,profile_id,embedding) VALUES (%s,%s,%s,%s::vector)', (a['ws'], ch, p1, vec))
    top = c.execute("""select s.chunk_key from chunk_embeddings e join search_chunks s on s.id=e.chunk_id
        where e.workspace_id=%s and e.profile_id=%s order by e.embedding <=> %s::vector limit 1""", (a['ws'], p1, near)).fetchone()[0]
    assert top == 'k1'
    with pytest.raises(psycopg.errors.DataException):
        c.execute("INSERT INTO chunk_embeddings(workspace_id,chunk_id,profile_id,embedding) VALUES (%s,gen_random_uuid(),%s,'[1,2,3]'::vector)", (a['ws'], p1))


def test_pretokenized_chinese_full_text_search(db):
    a = db['ids']['a']
    c = db['conn']
    hit = c.execute("""select chunk_key from search_chunks where workspace_id=%s
        and search_vector @@ to_tsquery('simple', '向量 & 数据库')""", (a['ws'],)).fetchall()
    assert [r[0] for r in hit] == ['k1']
    assert c.execute("select count(*) from search_chunks where workspace_id=%s and lexical_text %% 'pgvecter'", (a['ws'],)).fetchone()[0] >= 0


def test_connector_and_provider_constraints(db):
    a = db['ids']['a']
    c = db['conn']
    conn_id = c.execute("INSERT INTO model_connectors(workspace_id,name,token_hash,created_by) VALUES (%s,'home',%s,%s) RETURNING id",
                        (a['ws'], uuid.uuid4().hex * 2, a['u1'])).fetchone()[0]
    c.execute("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role,connector_id) VALUES (%s,'intranet','connector','connector://home','connector','generation',%s)", (a['ws'], conn_id))
    for stmt, args in (
        ("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role) VALUES (%s,'x','connector','c','connector','generation')", (a['ws'],)),
        ("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role,connector_id) VALUES (%s,'x','connector','c','connector','embedding',%s)", (a['ws'], conn_id)),
        ("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role,remote_policy) VALUES (%s,'x','local','h','host','embedding','public_only')", (a['ws'],)),
        ("INSERT INTO connector_requests(workspace_id,capability,request,state,expires_at) VALUES (%s,'chat','{}','leased',now())", (a['ws'],)),
        ("INSERT INTO connector_requests(workspace_id,capability,request,state,expires_at) VALUES (%s,'embed','{}','queued',now())", (a['ws'],)),
        ("INSERT INTO connector_requests(workspace_id,capability,request,state,expires_at) VALUES (%s,'chat','{}','succeeded',now())", (a['ws'],)),
    ):
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(stmt, args)



def test_ai_settings_default_closed_and_routing_stays_in_the_workspace(db):
    """ADR-028：每个工作区至多一行，外发开关默认关闭；路由槽位不能指向别的工作区的模型条目；别的工作区看不到这一行。"""
    a, b = db['ids']['a'], db['ids']['b']
    c = db['conn']
    other = c.execute("INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role) VALUES (%s,'b-cloud','openai_compatible','https://b.example','remote','generation') RETURNING id",
                      (b['ws'],)).fetchone()[0]
    assert c.execute('INSERT INTO ai_settings(workspace_id) VALUES (%s) RETURNING enabled, remote_content_policy, routing_generation_public',
                     (a['ws'],)).fetchone() == (False, 'disabled', None)
    with pytest.raises(psycopg.errors.UniqueViolation):
        c.execute('INSERT INTO ai_settings(workspace_id) VALUES (%s)', (a['ws'],))
    # 四个路由槽位各自只能指向本工作区的条目：同工作区的能写入，别的工作区的触发外键违规
    # 每个槽位都用合同允许的条目：公开生成用云端，私有生成、嵌入、重排用本机（docs/12 第 4 节）
    insert = "INSERT INTO provider_configs(workspace_id,name,provider_type,base_url,location,role) VALUES (%s,%s,'local','http://m:8080',%s,%s) RETURNING id"
    own = {}
    for key, role, location in (('public', 'generation', 'remote'), ('private', 'generation', 'host'),
                                ('embedding', 'embedding', 'host'), ('rerank', 'rerank', 'host')):
        own[key] = c.execute(insert, (a['ws'], f'a-{key}', location, role)).fetchone()[0]
        own[f'other-{key}'] = other if key == 'public' else c.execute(insert, (b['ws'], f'b-{key}', location, role)).fetchone()[0]
    for slot, role in (('routing_generation_public', 'public'), ('routing_generation_private', 'private'),
                       ('routing_embedding', 'embedding'), ('routing_rerank', 'rerank')):
        c.execute(f'UPDATE ai_settings SET {slot}=%s WHERE workspace_id=%s', (own[role], a['ws']))
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(f'UPDATE ai_settings SET {slot}=%s WHERE workspace_id=%s', (own[f'other-{role}'], a['ws']))
    c.execute('UPDATE ai_settings SET routing_generation_public=NULL, routing_generation_private=NULL, routing_embedding=NULL, routing_rerank=NULL WHERE workspace_id=%s', (a['ws'],))
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE ai_settings SET remote_content_policy='everything' WHERE workspace_id=%s", (a['ws'],))
    # ADR-030：每日预算是金额，0 到 1,000,000、至多两位小数；不合规的值被拒绝，不悄悄舍入
    budget = 'UPDATE ai_settings SET daily_budget=%s WHERE workspace_id=%s RETURNING daily_budget::text'
    for ok in ('0', '0.29', '1000000'):
        assert c.execute(budget.replace('%s WHERE', '%s::numeric WHERE', 1), (ok, a['ws'])).fetchone()[0] == ok
    assert c.execute(budget, (0.29, a['ws'])).fetchone()[0] == '0.29'  # 按 float8 绑定的 0.29 也存成 0.29
    for bad in ('0.295', '1000000.01', '-0.01'):
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(budget.replace('%s WHERE', '%s::numeric WHERE', 1), (bad, a['ws']))
    c.execute('DELETE FROM ai_settings WHERE workspace_id=%s', (a['ws'],))
    # 阳性对照：应用角色在自己的工作区里能写能读（漏了访问策略时，强制行级安全会把自己的行也挡掉）
    with As(db, ws=a['ws'], commit=True) as ca:
        ca.execute("INSERT INTO ai_settings(workspace_id, enabled, remote_content_policy) VALUES (%s, true, 'public_only')", (a['ws'],))
    with As(db, ws=a['ws']) as ca:
        assert ca.execute('select enabled, remote_content_policy from ai_settings').fetchall() == [(True, 'public_only')]
    with As(db, ws=b['ws']) as cb:
        assert cb.execute('select count(*) from ai_settings').fetchone()[0] == 0
        assert cb.execute("update ai_settings set remote_content_policy='disabled'").rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cb.execute('INSERT INTO ai_settings(workspace_id) VALUES (%s)', (a['ws'],))
    c.execute('DELETE FROM ai_settings WHERE workspace_id=%s', (a['ws'],))

def test_reminder_import_and_usage_constraints(db):
    a = db['ids']['a']
    c = db['conn']
    rid = c.execute("INSERT INTO reminders(workspace_id,user_id,content,remind_at,timezone,parse_method) VALUES (%s,%s,'续域名',now()+interval '1 day','Asia/Shanghai','rule') RETURNING id",
                    (a['ws'], a['u1'])).fetchone()[0]
    note = "INSERT INTO notifications(workspace_id,user_id,reminder_id,reminder_revision,source_type,title) VALUES (%s,%s,%s,%s,'reminder','续域名')"
    c.execute(note, (a['ws'], a['u1'], rid, 1))
    with pytest.raises(psycopg.errors.UniqueViolation):  # 同一提醒的同一轮在同一通道只发一次
        c.execute(note, (a['ws'], a['u1'], rid, 1))
    c.execute(note, (a['ws'], a['u1'], rid, 2))  # 稍后提醒：revision 加一，新的一轮可以再发
    with pytest.raises(psycopg.errors.CheckViolation):  # 提醒通知必须带 revision
        c.execute("INSERT INTO notifications(workspace_id,user_id,reminder_id,source_type,title) VALUES (%s,%s,%s,'reminder','续域名')", (a['ws'], a['u1'], rid))
    for _ in range(2):  # 导入与系统通知不受提醒去重约束，同一工作区可以有很多条
        c.execute("INSERT INTO notifications(workspace_id,user_id,source_type,title) VALUES (%s,%s,'import','导入完成')", (a['ws'], a['u1']))
    with pytest.raises(psycopg.errors.NotNullViolation):  # 提醒必须有内容
        c.execute("INSERT INTO reminders(workspace_id,user_id,remind_at,timezone,parse_method) VALUES (%s,%s,now(),'UTC','explicit')", (a['ws'], a['u1']))
    with pytest.raises(psycopg.errors.CheckViolation):  # 只有空白也不行
        c.execute("INSERT INTO reminders(workspace_id,user_id,content,remind_at,timezone,parse_method) VALUES (%s,%s,'   ',now(),'UTC','explicit')", (a['ws'], a['u1']))
    cols = {r[0] for r in c.execute("select column_name from information_schema.columns where table_name='reminders'")}
    assert 'resource_id' not in cols, '提醒是独立的记录，不挂在内容上（决定 D08）'
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO usage_counters VALUES (%s,'2026-11-15','resources_saved',1)", (a['ws'],))
    sess = c.execute("INSERT INTO import_sessions(workspace_id,source_type,created_by) VALUES (%s,'obsidian',%s) RETURNING id", (a['ws'], a['u1'])).fetchone()[0]
    c.execute("INSERT INTO import_files(workspace_id,import_session_id,rel_path,sha256,size_bytes) VALUES (%s,%s,'notes/a.md',%s,10)", (a['ws'], sess, 'a' * 64))
    for bad in ('../etc/passwd', 'notes/../../x', '/abs/path.md'):
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO import_files(workspace_id,import_session_id,rel_path,sha256,size_bytes) VALUES (%s,%s,%s,%s,1)", (a['ws'], sess, bad, 'a' * 64))


def test_token_scopes_limited_to_contract(db):
    import json
    scopes = json.loads((R / 'contracts/enums.json').read_text(encoding='utf-8'))['scopes']
    a = db['ids']['a']
    c = db['conn']
    token_scopes = [s for s in scopes if s != 'instance:admin']
    c.execute("INSERT INTO api_tokens(workspace_id,user_id,name,token_hash,scopes,expires_at) VALUES (%s,%s,'all',%s,%s,now()+interval '1 day')",
              (a['ws'], a['u1'], uuid.uuid4().hex * 2, token_scopes))
    with pytest.raises(psycopg.errors.CheckViolation):  # instance:admin 不能授予令牌（ADR-011）
        c.execute("INSERT INTO api_tokens(workspace_id,user_id,name,token_hash,scopes,expires_at) VALUES (%s,%s,'admin',%s,%s,now()+interval '1 day')",
                  (a['ws'], a['u1'], uuid.uuid4().hex * 2, ['resource:read', 'instance:admin']))
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO api_tokens(workspace_id,user_id,name,token_hash,scopes,expires_at) VALUES (%s,%s,'bad',%s,%s,now()+interval '1 day')",
                  (a['ws'], a['u1'], uuid.uuid4().hex * 2, ['root:everything']))


def test_connector_token_lookup_without_workspace_context(db):
    """连接器请求只带令牌：只凭令牌哈希能查到自己那一个连接器，查不到别的（ADR-011）。"""
    a, b = db['ids']['a'], db['ids']['b']
    c = db['conn']
    hashes = {}
    for key, ids in (('a', a), ('b', b)):
        hashes[key] = uuid.uuid4().hex * 2
        c.execute("INSERT INTO model_connectors(workspace_id,name,token_hash,created_by) VALUES (%s,%s,%s,%s)",
                  (ids['ws'], f'lookup-{key}', hashes[key], ids['u1']))
    lookup = "select workspace_id, name from model_connectors"
    with As(db) as c2:
        c2.execute("select set_config('app.connector_token_hash', %s, true)", (hashes['a'],))
        assert c2.execute(lookup).fetchall() == [(a['ws'], 'lookup-a')]
        assert c2.execute("UPDATE model_connectors SET last_seen_at=now()").rowcount == 0  # 查找只读；写回要先设工作区上下文
    with As(db) as c2:
        c2.execute("select set_config('app.connector_token_hash', %s, true)", ('f' * 64,))
        assert c2.execute(lookup).fetchall() == []
    with As(db) as c2:
        assert c2.execute(lookup).fetchall() == []


def test_create_operations_store_idempotency_keys(db):
    a = db['ids']['a']
    c = db['conn']
    reminder = "INSERT INTO reminders(workspace_id,user_id,content,remind_at,timezone,parse_method,idempotency_key,payload_hash) VALUES (%s,%s,'x',now(),'UTC','explicit',%s,%s)"
    session = "INSERT INTO import_sessions(workspace_id,source_type,created_by,idempotency_key,payload_hash) VALUES (%s,'folder',%s,%s,%s)"
    for stmt in (reminder, session):
        c.execute(stmt, (a['ws'], a['u1'], 'idem-1', 'a' * 64))
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(stmt, (a['ws'], a['u1'], 'idem-1', 'b' * 64))
        with pytest.raises(psycopg.errors.CheckViolation):  # 键与请求体哈希必须同时存在
            c.execute(stmt, (a['ws'], a['u1'], 'idem-2', None))
    vault = "INSERT INTO vault_items(workspace_id,resource_id,owner_user_id,key_version,ciphertext,nonce,sealed_dek,idempotency_key,payload_hash) VALUES (%s,%s,%s,1,%s,%s,%s,'vk',%s)"
    for user in (a['u1'], a['u2']):
        c.execute("""INSERT INTO user_keys(workspace_id,owner_user_id,key_version,public_key,wrapped_private_key,recovery_wrapped_private_key,kdf)
            VALUES (%s,%s,1,%s,'\\x01','\\x02','{"alg":"argon2id","salt":"AA==","opslimit":3,"memlimit":268435456}') ON CONFLICT DO NOTHING""",
                  (a['ws'], user, b'\x00' * 32))
        c.execute(vault, (a['ws'], new_resource(c, a['ws'], 'secret', ai_policy='disabled'), user, b'c' * 40, b'n' * 12, b's' * 80, 'a' * 64))  # 键按所有者唯一
    with pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(vault, (a['ws'], new_resource(c, a['ws'], 'secret', ai_policy='disabled'), a['u1'], b'c' * 40, b'n' * 12, b's' * 80, 'a' * 64))


def test_search_chunk_locator_columns(db):
    a = db['ids']['a']
    c = db['conn']
    res = new_resource(c, a['ws'], title='locator')
    row = c.execute("""INSERT INTO search_chunks(workspace_id,resource_id,chunk_key,text_content,lexical_text,chunker_version,heading_path,parent_block_id,spans)
        VALUES (%s,%s,'k-loc','x','x','c1',%s,'b_7',%s) RETURNING heading_path, spans""",
                    (a['ws'], res, ['二、建表', '索引'], '[{"block_id":"b_7","start":0,"end":120,"line_start":1,"line_end":9}]')).fetchone()
    assert row[0] == ['二、建表', '索引'] and row[1][0]['line_end'] == 9
    assert c.execute("INSERT INTO search_chunks(workspace_id,resource_id,chunk_key,text_content,lexical_text,chunker_version) VALUES (%s,%s,'k-def','x','x','c1') RETURNING heading_path, spans",
                     (a['ws'], res)).fetchone() == ([], [])
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO search_chunks(workspace_id,resource_id,chunk_key,text_content,lexical_text,chunker_version,spans) VALUES (%s,%s,'k-bad','x','x','c1','{}')",
                  (a['ws'], res))


def test_admin_path_with_non_superuser_owner(db):
    """生产里表的 owner 是没有 BYPASSRLS 的迁移角色，管理员视图与任务函数靠 owner 自己的策略工作。
    上面的用例用超级用户建表，超级用户绕过行级隔离，测不到这条路径，所以这里另建一个库按生产的角色关系重跑（ADR-011）。"""
    base = _base_uri()
    name = 'tvown_' + uuid.uuid4().hex[:8]
    owner, app = name + '_mig', name + '_app'
    with psycopg.connect(base, autocommit=True) as su:
        su.execute(f'CREATE ROLE {owner} NOSUPERUSER NOBYPASSRLS NOLOGIN')
        su.execute(f'CREATE ROLE {app} NOSUPERUSER NOBYPASSRLS NOLOGIN')
        su.execute(f'CREATE DATABASE {name} OWNER {owner}')
    uri = base.replace('/postgres?', f'/{name}?') if '/postgres?' in base else base.rsplit('/', 1)[0] + '/' + name
    try:
        with psycopg.connect(uri, autocommit=True) as c:
            c.execute('CREATE EXTENSION vector; CREATE EXTENSION pg_trgm;')  # 扩展由数据库管理员预先建好
            c.execute(f'GRANT CREATE, USAGE ON SCHEMA public TO {owner}')
            c.execute(f'SET ROLE {owner}')
            c.execute(SQL)
            c.execute(f'GRANT USAGE ON SCHEMA public TO {app}')
            c.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {app}')
            c.execute(f'GRANT EXECUTE ON FUNCTION admin_job_action(uuid, text) TO {app}')
            c.execute('RESET ROLE')
            assert {r[0] for r in c.execute("select distinct pg_get_userbyid(relowner) from pg_class where relname in ('jobs','admin_jobs')")} == {owner}
            ws = [c.execute('INSERT INTO workspaces(name) VALUES (%s) RETURNING id', (f'w{i}',)).fetchone()[0] for i in range(2)]
            jobs = [c.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key,state,attempt) VALUES (%s,'fetch',%s,%s,'failed',3) RETURNING id",
                              (w, '{"stage":"fetch","url":"https://private.example/x"}', uuid.uuid4().hex)).fetchone()[0] for w in ws]

            def session(admin=False, workspace=None):
                c.execute('BEGIN')
                c.execute(f'SET LOCAL ROLE {app}')
                if admin:
                    c.execute("SET LOCAL app.instance_admin = 'on'")
                if workspace:
                    c.execute(f"SET LOCAL app.workspace_id = '{workspace}'")

            session(admin=True)
            assert c.execute('select count(distinct workspace_id) from admin_jobs').fetchone()[0] == 2
            assert c.execute('select count(*) from jobs').fetchone()[0] == 0
            assert c.execute("select state, attempt, stage from admin_job_action(%s,'retry')", (jobs[0],)).fetchone() == ('queued', 0, 'fetch')
            assert c.execute("select current_setting('app.workspace_id', true)").fetchone()[0] == ''
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute('UPDATE admin_jobs SET priority=9')
            c.execute('ROLLBACK')
            session(workspace=ws[0])
            assert c.execute('select count(*) from admin_jobs').fetchone()[0] == 0
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute("select * from admin_job_action(%s,'cancel')", (jobs[0],))
            c.execute('ROLLBACK')
    finally:
        with psycopg.connect(base, autocommit=True) as su:
            su.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            su.execute(f'DROP ROLE IF EXISTS {app}')
            su.execute(f'DROP ROLE IF EXISTS {owner}')


def test_import_session_keeps_create_options(db):
    """ImportCreate 的 options 与 hints 在创建时保存，提交（另一次调用）时生效（ADR-013）。"""
    a = db['ids']['a']
    c = db['conn']
    row = c.execute("""INSERT INTO import_sessions(workspace_id,source_type,created_by,options,hints) VALUES (%s,'bookmarks_html',%s,%s,%s)
        RETURNING options, hints""", (a['ws'], a['u1'], '{"ai_policy":"local_only","skip_duplicates":true}', '{"tags":["旧书签"]}')).fetchone()
    assert row == ({'ai_policy': 'local_only', 'skip_duplicates': True}, {'tags': ['旧书签']})
    assert c.execute("INSERT INTO import_sessions(workspace_id,source_type,created_by) VALUES (%s,'folder',%s) RETURNING options, hints",
                     (a['ws'], a['u1'])).fetchone() == ({}, {})
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO import_sessions(workspace_id,source_type,created_by,options) VALUES (%s,'folder',%s,'[]')", (a['ws'], a['u1']))
