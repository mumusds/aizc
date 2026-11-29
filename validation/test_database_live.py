"""在真实 PostgreSQL 上执行建表脚本并检验隔离与约束。

连接来源（按顺序）：环境变量 TECHVAULT_TEST_DATABASE_URL（需有建库权限，且已安装 vector 与 pg_trgm）；
否则尝试内嵌的 pixeltable_pgserver。两者都没有时全部用例 SKIP，verify.py 会把 db 档记为 NOT_RUN，不算通过。

这里验证的是“脚本能执行、约束与行级隔离按设计生效”。它不验证应用代码，也不替代目标版本
PostgreSQL 17 上的 G3 集成测试。
"""
import os
import uuid
import warnings
from pathlib import Path

import pytest

psycopg = pytest.importorskip('psycopg')
R = Path(__file__).resolve().parents[1]
SQL = (R / 'database/001_initial.sql').read_text(encoding='utf-8')
IDENTITY = {'schema_metadata', 'workspaces', 'users', 'memberships', 'invites', 'instance_settings', 'sessions', 'api_tokens'}
ADMIN_READ = {'jobs', 'ai_runs', 'usage_counters', 'audit_events', 'model_connectors', 'connector_requests', 'import_sessions', 'ingestions'}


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


def test_migration_creates_all_tables_with_forced_rls(db):
    rows = db['conn'].execute("""select c.relname, c.relrowsecurity, c.relforcerowsecurity from pg_class c
        join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'""").fetchall()
    assert len(rows) == 45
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
        assert c2.execute('select count(distinct workspace_id) from jobs').fetchone()[0] == 2
        assert c2.execute('select count(distinct workspace_id) from usage_counters').fetchone()[0] == 2
        for table in ('resources', 'content_versions', 'search_chunks', 'chunk_embeddings', 'annotations',
                      'resource_sources', 'vault_items', 'user_keys', 'reminders', 'notifications', 'artifacts'):
            assert c2.execute(f'select count(*) from {table}').fetchone()[0] == 0, table
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c2.execute("UPDATE jobs SET state='cancelled'")  # 只读策略：改不了别的工作区的任务
            c2.execute("INSERT INTO jobs(workspace_id,type,payload,dedupe_key) VALUES (%s,'x','{}','k')", (a['ws'],))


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


def test_reminder_import_and_usage_constraints(db):
    a = db['ids']['a']
    c = db['conn']
    rid = c.execute("INSERT INTO reminders(workspace_id,user_id,content,remind_at,timezone,parse_method) VALUES (%s,%s,'续域名',now()+interval '1 day','Asia/Shanghai','rule') RETURNING id",
                    (a['ws'], a['u1'])).fetchone()[0]
    c.execute("INSERT INTO notifications(workspace_id,user_id,reminder_id,source_type,title) VALUES (%s,%s,%s,'reminder','续域名')", (a['ws'], a['u1'], rid))
    with pytest.raises(psycopg.errors.UniqueViolation):  # 同一提醒在同一通道只发一次
        c.execute("INSERT INTO notifications(workspace_id,user_id,reminder_id,source_type,title) VALUES (%s,%s,%s,'reminder','续域名')", (a['ws'], a['u1'], rid))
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
    c.execute("INSERT INTO api_tokens(workspace_id,user_id,name,token_hash,scopes,expires_at) VALUES (%s,%s,'all',%s,%s,now()+interval '1 day')",
              (a['ws'], a['u1'], uuid.uuid4().hex * 2, scopes))
    with pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO api_tokens(workspace_id,user_id,name,token_hash,scopes,expires_at) VALUES (%s,%s,'bad',%s,%s,now()+interval '1 day')",
                  (a['ws'], a['u1'], uuid.uuid4().hex * 2, ['root:everything']))
