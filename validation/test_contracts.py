"""合同、示例、需求、任务、文案目录之间的静态一致性检查。建表脚本在这里只做静态检查，真实执行见 test_database_live.py。"""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker

R = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('approvals', R / 'scripts/approvals.py')
APPROVALS = sys.modules.setdefault('approvals', importlib.util.module_from_spec(_spec))
_spec.loader.exec_module(APPROVALS)


def read(path):
    return (R / path).read_text(encoding='utf-8')


def load(path):
    return json.loads(read(path))


O = load('contracts/openapi.json')
E = load('contracts/enums.json')
C = load('contracts/commands.json')
SQL = read('database/001_initial.sql')
METHODS = {'get', 'post', 'put', 'patch', 'delete'}
OPS = {v['operationId']: v for p in O['paths'].values() for k, v in p.items() if k in METHODS}
PATH_OF = {v['operationId']: p for p, item in O['paths'].items() for k, v in item.items() if k in METHODS}
REQS = load('contracts/requirements.json')
TASKS = {t['id']: t for t in load('tasks/BACKLOG.json')}
TASK_STATUSES = {'planned', 'in_progress', 'done', 'blocked'}  # 任务状态的全部取值（ADR-014）
IDENTITY = {'schema_metadata', 'workspaces', 'users', 'memberships', 'invites', 'instance_settings', 'sessions', 'api_tokens'}
S = O['components']['schemas']


def api_validator(name):
    # components 不是 JSON Schema 的关键字，这里只把它当作本地指针的容器。
    return Draft202012Validator({'$ref': f'#/components/schemas/{name}', 'components': O['components']}, format_checker=FormatChecker())


# ---------------------------------------------------------------- OpenAPI
def test_openapi_is_valid_and_yaml_identical():
    assert yaml.safe_load(read('contracts/openapi.yaml')) == O
    assert O['openapi'].startswith('3.1') and O['info']['version'] == '2.1.0-spec' and O['info']['title'].startswith('知藏 — AI 智能知识收藏系统')
    spec = pytest.importorskip('openapi_spec_validator')
    spec.validate(O)


def test_all_openapi_refs_resolve():
    def walk(x):
        if isinstance(x, dict):
            if '$ref' in x:
                ref = x['$ref']
                assert ref.startswith('#/'), ref
                node = O
                for part in ref[2:].split('/'):
                    node = node[part.replace('~1', '/').replace('~0', '~')]
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(O)


def test_operation_count_ids_and_path_parameters():
    ids = []
    for path, item in O['paths'].items():
        for method, op in item.items():
            if method not in METHODS:
                continue
            ids.append(op['operationId'])
            params = op.get('parameters', []) + item.get('parameters', [])
            for name in re.findall(r'{([^}]+)}', path):
                assert any(x.get('name') == name and x.get('in') == 'path' and x.get('required') for x in params), (path, name)
            assert op.get('responses') and op.get('summary') and len(op.get('tags', [])) == 1, path
            assert 'x-required-scopes' in op, path
    assert len(ids) == len(set(ids)) == 112


def test_every_object_schema_is_closed():
    """请求与响应对象都不接受合同之外的字段（保险箱请求里多带一个明文字段会被拒）。条件分支里的片段不单独检查。"""
    def walk(node, where):
        if isinstance(node, dict):
            if node.get('type') == 'object' and 'properties' in node:
                assert node.get('additionalProperties') is False, where
            for k, v in node.items():
                if k not in ('allOf', 'anyOf', 'oneOf', 'if', 'then', 'else'):
                    walk(v, f'{where}.{k}')
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f'{where}[{i}]')
    for name, schema in S.items():
        walk(schema, name)
    assert list(api_validator('VaultItemWrite').iter_errors({'label': 'x', 'text': '明文'})), '保险箱请求不接受明文字段'


def test_scopes_are_known_and_security_is_consistent():
    scopes = set(E['scopes'])
    for oid, op in OPS.items():
        assert set(op['x-required-scopes']) <= scopes, oid
        sec, tag, path = op.get('security'), op['tags'][0], PATH_OF[oid]
        if tag == 'admin':
            assert path.startswith('/api/v1/admin/') and op['x-required-scopes'] == ['instance:admin'] and sec == [{'SessionCookie': []}], oid
        elif tag == 'connector-protocol':
            assert path.startswith('/api/v1/connector/') and sec == [{'ConnectorToken': []}] and op['x-required-scopes'] == [], oid
        else:
            assert 'instance:admin' not in op['x-required-scopes'], oid
            assert sec in (None, [], [{'SessionCookie': []}]), oid
        if sec == []:
            assert '401' not in op['responses'], oid
        else:
            assert {'401', '403'} <= set(op['responses']), oid
    token_scopes = S['TokenRequest']['properties']['scopes']['items']['enum']
    assert set(token_scopes) == scopes - {'instance:admin'}


def test_auth_and_idempotency_contract():
    kept_in = {'createIngestion': ('ingestions', 1), 'createVaultItem': ('vault_items', 8),
               'createReminder': ('reminders', 8), 'createImport': ('import_sessions', 8)}
    for oid, (table, least) in kept_in.items():
        keys = [p for p in OPS[oid]['parameters'] if p['in'] == 'header' and p['name'] == 'Idempotency-Key']
        assert len(keys) == 1 and keys[0]['required'], oid
        body = re.search(rf'^CREATE TABLE {table} \((.*?)^\);', SQL, re.S | re.M)
        column = body and re.search(r'^idempotency_key varchar\((\d+)\)', body.group(1), re.M)
        assert column, (oid, table)  # the column is there, spelled as the schema spells it
        # no longer than the column that keeps it (ADR-045): a client is never told it may send a key the server refuses
        assert (keys[0]['schema']['minLength'], keys[0]['schema']['maxLength']) == (least, 128), oid
        assert int(column.group(1)) == 128, (oid, table)
    assert {'409', '422', '202'} <= set(OPS['createIngestion']['responses'])
    assert OPS['searchKnowledge']['x-required-scopes'] == ['search:read']
    assert 'stars' not in S['ResourcePatch']['properties']
    for name in ('Resource', 'ResourcePatch'):
        assert S[name]['properties']['ai_policy']['enum'] == E['ai_policies']
    assert S['IngestionOptions']['properties']['ai_policy']['default'] == 'inherit'


def test_enums_match_between_contracts():
    assert S['Resource']['properties']['type']['enum'] == E['resource_types']
    assert [x for x in S['Resource']['properties']['subtype']['enum'] if x] == E['resource_subtypes']
    assert S['IngestionRequest']['properties']['command']['enum'] == [c['id'] for c in C['commands']]
    assert 'secret' not in S['Hints']['properties']['type_hint']['enum']
    assert S['Reminder']['properties']['state']['enum'] == E['reminder_states']
    assert S['ImportSession']['properties']['state']['enum'] == E['import_states']
    assert S['ImportCreate']['properties']['source_type']['enum'] == E['import_source_types']
    assert S['UsageMetric']['properties']['metric']['enum'] == E['usage_metrics']
    assert S['Preferences']['properties']['locale']['enum'] == E['locales']
    assert S['AISettings']['properties']['embedding_dimension']['const'] == E['limits']['embedding_dimension'] == 1024
    # ADR-030：每日预算是金额，上限 1,000,000；读写两个模型用同一个定义，两位小数不用 multipleOf 表达
    for name in ('AISettings', 'AISettingsWrite'):
        budget = S[name]['properties']['daily_budget']
        assert (budget['minimum'], budget['maximum'], 'multipleOf' in budget) == (0, 1000000, False)
    # ADR-036：模型密钥至多 4096 个字符、只写；价格是 0 到 10,000 的数或 null；当日已花只读；探测要幂等键
    key = S['AIProviderWrite']['properties']['api_key']
    assert (key['type'], key['maxLength'], key['pattern'], key['writeOnly']) == (['string', 'null'], 4096, '^[!-~]*$', True)
    entry = {'name': 'n', 'location': 'remote', 'role': 'generation', 'provider_type': 'openai_compatible', 'model_name': 'm', 'enabled': True}
    v = api_validator('AIProviderWrite')
    for ok in (None, '', 'sk-proj_ABC.123~!'):
        assert not list(v.iter_errors(entry | {'api_key': ok})), ok
    for bad in ('demo\n', '\n', 'demo key', 'demo-雪', 'k' * 4097):  # a regex $ alone lets a final line feed through
        assert list(v.iter_errors(entry | {'api_key': bad})), bad
    assert 'api_key' not in S['AIProvider']['properties'] and S['AIProvider']['properties']['api_key_configured']['type'] == 'boolean'
    for name in ('AIProvider', 'AIProviderWrite'):
        for price in ('input_price', 'output_price'):
            field = S[name]['properties'][price]
            assert (field['type'], field['minimum'], field['maximum'], 'multipleOf' in field) == (['number', 'null'], 0, 10000, False)
    assert {'input_price', 'output_price'} <= set(S['AIProvider']['required'])
    spent = S['AISettings']['properties']
    assert (spent['daily_spent']['type'], spent['daily_spent']['minimum'], spent['daily_spent_unknown']['type']) == ('number', 0, 'boolean')
    assert {'daily_spent', 'daily_spent_unknown'} <= set(S['AISettings']['required'])
    assert not {'daily_spent', 'daily_spent_unknown'} & set(S['AISettingsWrite']['properties'])
    version = S['AIProvider']['properties']['version']
    assert (version['type'], version['pattern'], 'version' in S['AIProvider']['required']) == ('string', '^[0-9a-f]{64}$', True)
    assert 'version' not in S['AIProviderWrite']['properties']
    probe = O['paths']['/api/v1/settings/ai/test']['post']
    assert [(x['name'], x['in'], x['required']) for x in probe['parameters']] == [('Idempotency-Key', 'header', True)]
    assert S['VaultItemWrite']['properties']['detected_kinds']['items']['enum'] == E['secret_kinds']
    # ADR-011：回答状态、令牌权限、正文来源三处枚举与唯一来源一致
    assert S['SearchAnswer']['properties']['status']['enum'] == E['answer_statuses']
    assert S['TokenInfo']['properties']['scopes']['items']['enum'] == S['TokenRequest']['properties']['scopes']['items']['enum']
    assert S['ContentDocument']['properties']['source']['properties']['kind']['enum'] == E['source_kinds']
    assert load('contracts/content.schema.json')['properties']['source']['properties']['kind']['enum'] == E['source_kinds']
    # ADR-013：问答可以只用允许云端的内容；导入默认按类型；短文本回车可以设为备忘
    assert S['SearchRequest']['properties']['answer_sources'] == {**S['SearchRequest']['properties']['answer_sources'], 'enum': ['all', 'remote_allowed_only'], 'default': 'all'}
    assert S['ImportCreate']['properties']['options']['properties']['ai_policy']['default'] == 'local_only'
    assert 'set_ai_policy' in S['BatchPatch']['properties']['action']['enum'] and S['BatchPatch']['properties']['ai_policy']['enum'] == E['ai_policies']
    assert 'memo' in E['auto_modes'] and set(E['auto_modes']) <= set(E['input_modes'])
    assert S['Preferences']['properties']['short_text_enter']['enum'] == ['search', 'memo']
    assert set(E['default_ai_policy_by_type']) == set(E['resource_types']) and E['default_ai_policy_by_type']['secret'] == 'disabled'
    for target in E['ui_type_map'].values():
        t, _, sub = target.partition(':')
        assert t in E['resource_types'] and (not sub or sub in E['resource_subtypes'])


def test_enums_match_the_database():
    def check(table, column, values):
        body = re.search(rf'CREATE TABLE {table} \((.*?)\n\);', SQL, re.S).group(1)
        m = re.search(rf"\b{column}\b[^,]*?CHECK\(\s*{column}\s+(?:IN|<@ ARRAY)\s*[\(\[]([^)\]]*)[\)\]]", body, re.S)
        assert m, (table, column)
        assert re.findall(r"'([^']+)'", m.group(1)) == list(values), (table, column)
    check('resources', 'type', E['resource_types'])
    check('resources', 'subtype', E['resource_subtypes'])
    check('resources', 'source_kind', E['source_kinds'])
    check('resources', 'library_state', E['library_states'])
    check('resources', 'processing_state', E['processing_states'])
    check('resources', 'ai_policy', E['ai_policies'])
    check('reminders', 'state', E['reminder_states'])
    check('notification_channels', 'kind', E['notification_channel_kinds'])
    check('connector_requests', 'state', E['connector_request_states'])
    check('import_sessions', 'source_type', E['import_source_types'])
    check('import_sessions', 'state', E['import_states'])
    check('import_files', 'state', E['import_file_states'])
    check('usage_counters', 'metric', E['usage_metrics'])
    check('users', 'locale', E['locales'])
    check('vault_items', 'detected_kinds', E['secret_kinds'])
    scope_check = re.search(r"scopes <@ ARRAY\[([^\]]*)\]", SQL).group(1)
    assert re.findall(r"'([^']+)'", scope_check) == E['scopes']
    jobs = SQL.split('CREATE TABLE jobs (')[1].split('\n);')[0]
    assert all(f"'{x}'" in jobs for x in E['job_states'])


def test_commands_registry_is_well_formed():
    cmds = C['commands']
    assert len(cmds) == 15 and len({c['id'] for c in cmds}) == 15
    keys = [k for c in cmds for k in [c['name_zh']] + c['aliases']]
    assert len(keys) == len(set(keys)), '一个键只能属于一个命令'
    for c in cmds:
        assert c['mode'] in E['input_modes'] and c['direction'] in C['directions']
        assert c['description_zh'] and c['description_en'] and c['name_en']
        assert all(k == k.lower() and ' ' not in k for k in c['aliases'])
        assert c['name_en'] in c['aliases'], f"D05：英文名必须能调出命令：{c['id']}"
        if c['direction'] in ('save', 'both'):  # 不带内容时做什么必须写在注册表里，不能各端自己定（ADR-011）
            assert c.get('empty_action') in C['empty_actions'], c['id']
    assert {'网址', '提醒', '待看', '加密', '开源', '网页', '备忘'} <= {c['name_zh'] for c in cmds}


# ---------------------------------------------------------------- schema 与示例
@pytest.mark.parametrize('file', sorted(p.relative_to(R).as_posix() for p in (R / 'contracts').glob('*.schema.json')))
def test_schema_definitions(file):
    Draft202012Validator.check_schema(load(file))


@pytest.mark.parametrize('sample', load('contracts/examples.json'), ids=lambda s: s['name'])
def test_examples(sample):
    errors = list(api_validator(sample['schema']).iter_errors(sample['value']))
    assert (len(errors) == 0) == sample['valid'], '; '.join(e.message for e in errors)


def test_examples_cover_new_schemas():
    names = [s['name'] for s in load('contracts/examples.json')]
    assert len(names) == len(set(names)) >= 60
    used = {s['schema'] for s in load('contracts/examples.json')}
    assert {'VaultItemWrite', 'VaultKeysWrite', 'ReminderWrite', 'ConnectorResult', 'ImportFilesRegister', 'RuleWrite', 'AISettingsWrite',
            'PreferencesWrite', 'RegisterRequest', 'InstanceSettingsWrite'} <= used


def test_canonical_fixture_and_protected_blocks():
    import copy
    schema = load('contracts/content.schema.json')
    doc = load('fixtures/canonical_article.json')
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(doc)
    a = copy.deepcopy(doc)
    a['blocks'][1]['attrs'] = {}
    assert list(Draft202012Validator(schema).iter_errors(a)), '代码块必须有 raw_code'
    b = copy.deepcopy(doc)
    b['blocks'][2]['attrs']['image_state'] = 'archived'
    assert list(Draft202012Validator(schema).iter_errors(b)) and list(api_validator('ContentDocument').iter_errors(b))


def test_structure_ops_cannot_rewrite_text():
    schema = load('contracts/structure_ops.schema.json')
    ops = schema['properties']['operations']['items']['properties']['op']['enum']
    assert set(ops) == {'set_heading', 'merge_adjacent', 'fold', 'exclude_suggestion', 'set_code_language'}
    props = set(schema['properties']['operations']['items']['properties'])
    assert not props & {'text', 'replacement', 'content', 'new_text', 'code'}
    v = Draft202012Validator(schema)
    base = {'schema_version': '2.0', 'source_version_id': '11111111-1111-4111-8111-111111111111'}
    ok = {**base, 'operations': [{'op': 'set_code_language', 'block_ids': ['b_1'], 'language': 'python', 'reason': '围栏标注'}]}
    assert not list(v.iter_errors(ok))
    assert list(v.iter_errors({**base, 'operations': [{'op': 'set_code_language', 'block_ids': ['b_1'], 'reason': 'x'}]}))
    assert list(v.iter_errors({**base, 'operations': [{'op': 'rewrite', 'block_ids': ['b_1'], 'reason': 'x'}]}))
    assert list(v.iter_errors({**base, 'operations': [{'op': 'fold', 'block_ids': ['b_1'], 'reason': 'x', 'text': '改写'}]}))


def test_connector_config_schema_matches_reference_connector():
    schema = load('contracts/connector-config.schema.json')
    v = Draft202012Validator(schema)
    good = {'server_url': 'https://zhicang.example.com', 'connector_token': 't' * 40, 'model_url': 'http://127.0.0.1:11434/v1', 'model_name': 'm'}
    assert not list(v.iter_errors(good))
    assert list(v.iter_errors({**good, 'server_url': 'http://zhicang.example.com'}))
    assert list(v.iter_errors({**good, 'server_url': 'https://user:pw@zhicang.example.com'}))
    src = read('connector/zhicang_connector.py')
    for key in schema['properties']:
        assert f"'{key}'" in src, key


def test_mcp_tools_map_to_operations_and_never_expose_secrets():
    mcp = load('contracts/mcp-tools.json')
    assert mcp['protocol_baseline'] == '2026-07-28' and mcp['transport'] == 'stdio'
    names = [t['name'] for t in mcp['tools']]
    assert len(names) == len(set(names))
    for tool in mcp['tools']:
        op = OPS[tool['operation_id']]
        assert set(tool['scopes']) == set(op['x-required-scopes']), tool['name']
        assert op['tags'][0] not in mcp['never_exposed_tags'], tool['name']
        assert op.get('security') is None, tool['name']
    assert {'vault', 'admin', 'connector-protocol'} <= set(mcp['never_exposed_tags'])


# ---------------------------------------------------------------- 需求、任务、门禁
PAGE_IDS = {p['id'] for p in load('design/pages.json')['pages'] if 'variant_of' not in p}


@pytest.mark.parametrize('req', REQS, ids=lambda x: x['id'])
def test_requirement_traceability(req):
    gates = {g['id'] for g in load('quality/gates.json')['gates']}
    decisions = {d['id'] for d in load('contracts/decisions.json')['decisions']}
    journeys = set(re.findall(r'\bJ\d\d\b', read('docs/03_USER_JOURNEYS.md')))
    assert (R / req['document']).is_file()
    task = TASKS[req['task_id']]
    assert task['requirements'] == [req['id']] and task['milestone'] == req['milestone'] and task['priority'] == req['priority']
    assert req['gate'] in gates and req['release'] == 'V1' and req['priority'] in ('P0', 'P1')
    assert all(x in OPS for x in req['operation_ids'])
    assert set(req['decisions']) <= decisions and set(req['journeys']) <= journeys
    for path in req['vectors']:
        assert (R / path).is_file(), path
    assert set(req['design']) <= PAGE_IDS, req['design']  # 设计引用是 design/pages.json 里的界面编号
    assert len(req['acceptance']) >= 20


def test_requirements_cover_every_operation_and_ids_are_dense():
    assert [r['id'] for r in REQS] == [f'R{i:03d}' for i in range(1, 64)]
    used = {o for r in REQS for o in r['operation_ids']}
    assert used == set(OPS), sorted(set(OPS) - used)


def test_every_journey_and_decision_is_claimed_by_a_requirement():
    journeys = set(re.findall(r'^## \d+\. (J\d\d) —', read('docs/03_USER_JOURNEYS.md'), re.M))
    assert journeys == {j for r in REQS for j in r['journeys']}
    assert PAGE_IDS == {d for r in REQS for d in r['design']}, '每个界面至少被一条需求引用'
    for page in load('design/pages.json')['pages']:  # 需求引用的界面，界面清单里也列着这条需求（ADR-045）
        base = page.get('variant_of', page['id'])
        assert {r['id'] for r in REQS if base in r['design']} <= set(page['requirements']), page['id']


def test_task_graph():
    order = {m: i for i, m in enumerate(['M0', 'M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7'])}
    visiting, done = set(), set()

    def visit(i):
        assert i in TASKS and i not in visiting, f'依赖有环：{i}'
        if i in done:
            return
        visiting.add(i)
        for d in TASKS[i]['depends_on']:
            assert order[TASKS[d]['milestone']] <= order[TASKS[i]['milestone']], (i, d)
            visit(d)
        visiting.remove(i)
        done.add(i)
    for i in TASKS:
        visit(i)
    assert len(done) == 65 and 'T000' in TASKS and 'T099' in TASKS
    for t in TASKS.values():
        assert t['status'] in TASK_STATUSES and t['steps'] and t['acceptance'], t['id']
        if t['status'] in {'in_progress', 'done'}:  # 只做依赖已全部完成的任务（ADR-014）
            assert all(TASKS[d]['status'] == 'done' for d in t['depends_on']), t['id']
        for path in t['reads'] + t['contracts'] + t['vectors']:
            assert (R / path).is_file(), (t['id'], path)
        assert set(t['design']) <= PAGE_IDS, (t['id'], t['design'])
    assert set(TASKS['T099']['requirements']) == {r['id'] for r in REQS}
    assert set(TASKS['T099']['depends_on']) == set(TASKS) - {'T000', 'T099'}  # 发布评测在其余全部任务之后（ADR-045）


def test_task_acceptance_is_the_requirement_acceptance():
    """需求与任务的验收逐字相同：代理拿到的完成标准就是机器合同里的那一份（ADR-020，PR #7 审核 R3-10）。"""
    for r in REQS:
        assert TASKS[r['task_id']]['acceptance'] == r['acceptance'], (r['id'], r['task_id'])


def test_checkpoints_and_agent_state():
    cp = load('.ai/checkpoints.json')
    assert [m['id'] for m in cp['milestones']] == ['M0', 'M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7']
    # 人可以把 soft 改成 hard，默认的三个硬检查点不能少（改动要人签名，ADR-018）
    assert {'M1', 'M4', 'M7'} <= {m['id'] for m in cp['milestones'] if m['checkpoint'] == 'hard'}
    assert all(m['checkpoint'] in {'hard', 'soft'} for m in cp['milestones'])
    assert set(TASKS[t]['milestone'] for t in TASKS) == {m['id'] for m in cp['milestones']}
    approvals = load('.ai/approvals.json')
    assert set(approvals) == {'production_changes', 'public_deployment', 'extra_billable_test_api_calls',
                              'external_private_content_transfer', 'merge_to_main', 'notes'}
    # 批准与授权只认人签名的提交；未配置签名人时，除 merge_to_main（ADR-015）外都必须为否、检查点不能批准（ADR-018）
    report = APPROVALS.check(R)
    assert report.violations == [], report.violations
    # 代理状态必须与任务表一致，而不是停在开发包交付时的样子（ADR-014）
    state = load('.ai/state.json')
    done = sorted(t for t in TASKS if TASKS[t]['status'] == 'done')
    assert sorted(state['completed_tasks']) == done
    in_progress = [t for t in TASKS if TASKS[t]['status'] == 'in_progress']
    assert len(in_progress) <= load('.ai/budget.json')['max_parallel_writers']
    if len(done) == len(TASKS):
        assert state['current_task'] is None
    else:
        current = state['current_task']
        assert current in TASKS and current not in done, current
        assert all(TASKS[d]['status'] == 'done' for d in TASKS[current]['depends_on']), current


def test_each_milestone_names_the_gates_it_must_pass():
    """里程碑出关的门禁写在检查点里，不从需求的发布门禁推导；只有发布候选要求真实模型与独立审计（ADR-017）。"""
    milestones = load('.ai/checkpoints.json')['milestones']
    every = [f'G{i}' for i in range(10)]
    for m in milestones:
        assert m['gates'] == sorted(set(m['gates']), key=every.index) and set(m['gates']) <= set(every), m['id']
        assert {'G0', 'G1', 'G2', 'G3', 'G6'} <= set(m['gates']), m['id']
        assert '本里程碑 gates 列出的门禁在当前提交上真实通过' in m['exit_criteria'], m['id']
        assert f"里程碑报告写入 reports/evidence/milestone-{m['id']}.md" in m['exit_criteria'], m['id']
    for earlier, later in zip(milestones, milestones[1:]):
        assert set(earlier['gates']) <= set(later['gates']), later['id']
    assert milestones[-1]['gates'] == every
    assert all({'G5', 'G9'}.isdisjoint(m['gates']) for m in milestones[:-1])


def test_gate_commands_run_in_this_repository():
    """门禁命令用仓库约定的解释器（系统里不一定有 python），pytest 把警告当错误（ADR-017）。"""
    for gate in load('quality/gates.json')['gates']:
        assert gate['commands'], gate['id']
        for command in gate['commands']:
            assert command[0] in {'.venv-docs/bin/python', 'uv', 'npm'}, (gate['id'], command)
            if command[0] == 'uv':
                assert command[:4] == ['uv', 'run', '--frozen', 'python'], (gate['id'], command)
            if 'pytest' in command:
                assert command[-2:] == ['-W', 'error'], (gate['id'], command)
    g1 = next(g for g in load('quality/gates.json')['gates'] if g['id'] == 'G1')
    # 前端那一份向量实现的测试分工作区跑：合在一起时，一个工作区一个用例都没跑也看不出来（PR #7 审核 R4-03）
    workspaces = json.loads((R / 'package.json').read_text(encoding='utf-8'))['workspaces']
    for ws in workspaces:
        assert ['npm', 'test', '--workspace', ws] in g1['commands'], ws
    assert ['npm', 'test'] not in g1['commands']


def test_production_is_not_claimed():
    assert load('quality/release_readiness.json')['release_eligible'] is False
    gates = load('quality/gates.json')
    assert [g['id'] for g in gates['gates']] == [f'G{i}' for i in range(10)]
    assert gates['rules'] == {'all_required': True, 'allow_not_run': False, 'allow_empty_tests': False, 'full_pass_rounds': 3}


# ---------------------------------------------------------------- 建表脚本（静态）
def test_sql_static_invariants():
    tables = set(re.findall(r'CREATE TABLE\s+(\w+)', SQL))
    refs = set(re.findall(r'REFERENCES\s+(\w+)', SQL))
    assert len(tables) == 46 and refs <= tables, refs - tables
    assert re.search(r'vector\(1024\)', SQL) and 'app.workspace_id' in SQL and 'app.user_id' in SQL and 'app.instance_admin' in SQL
    assert re.search(r'FOREIGN KEY\s*\(workspace_id,\s*id,\s*current_version_id\)', SQL, re.I)
    assert 'FOREIGN KEY(workspace_id,ingestion_id,item_id) REFERENCES ingestion_items(workspace_id,ingestion_id,id)' in SQL
    assert 'lease_token' in SQL and 'lease_expires_at' in SQL and 'BEGIN;' in SQL and 'COMMIT;' in SQL
    for table in tables - IDENTITY:
        assert f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;' in SQL, table
        assert f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY;' in SQL, table
    for table in IDENTITY:
        assert f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;' not in SQL, table
    admin = set(re.findall(r'CREATE POLICY instance_admin_read ON (\w+)', SQL))
    content = {'resources', 'content_versions', 'search_chunks', 'chunk_embeddings', 'annotations', 'vault_items', 'user_keys', 'artifacts',
               'reminders', 'notifications', 'resource_sources'}
    assert len(admin) == 8 and not admin & content, admin & content
    # ADR-011：八条管理员策略只对 owner 生效，应用经 admin_* 视图读；任务写操作只经由函数；令牌不能带 instance:admin
    assert len(re.findall(r'CREATE POLICY instance_admin_read ON \w+ FOR SELECT TO CURRENT_USER\n', SQL)) == 8
    assert set(re.findall(r'CREATE VIEW (admin_\w+)', SQL)) == {f'admin_{t}' for t in admin}
    assert len(re.findall(r'CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_\w+', SQL)) == 8
    assert 'SECURITY DEFINER' in SQL and 'REVOKE ALL ON FUNCTION admin_job_action(uuid, text) FROM PUBLIC;' in SQL
    assert "CHECK(NOT ('instance:admin' = ANY(scopes)))" in SQL
    assert 'GRANT EXECUTE ON FUNCTION admin_job_action(uuid, text) TO techvault_app;' in read('database/roles.example.sql')
    roles = read('database/roles.example.sql')
    assert 'NOBYPASSRLS' in roles and 'NOSUPERUSER' in roles


def test_ops_templates_parse_and_expose_only_the_proxy():
    for p in (R / 'ops').glob('*.yaml'):
        data = yaml.safe_load(p.read_text(encoding='utf-8'))
        db = data['services']['db']
        for mapping in db.get('ports', []):
            assert mapping.startswith('127.0.0.1:')
        assert '${POSTGRES_IMAGE:?' in db['image']
    prod = yaml.safe_load(read('ops/compose.production.template.yaml'))
    public = [n for n, s in prod['services'].items() if s.get('ports')]
    assert public == ['caddy'], public
    assert set(prod['services']) == {'caddy', 'db', 'migrate', 'api', 'worker', 'embed', 'ocr', 'egress'}
    for name, svc in prod['services'].items():  # 全部容器：非 root、只读根文件系统、丢弃全部 capabilities（docs/21 第 1 节，ADR-012）
        assert svc['read_only'] is True and svc['cap_drop'] == ['ALL'] and svc['security_opt'] == ['no-new-privileges:true'], name
        assert svc['user'] not in (None, 'root', '0', '0:0') and 'cap_add' not in svc and 'privileged' not in svc, name
        assert all(entry.startswith('/') for entry in svc.get('tmpfs', [])), (name, svc.get('tmpfs'))  # 未加引号的 tmpfs 会在逗号处被拆开
    for name in ('api', 'worker', 'embed', 'ocr', 'egress', 'migrate'):
        assert prod['services'][name]['user'] == '10001:10001', name
    online = {'edge', 'outbound'}  # 只有这两个网络不是 internal
    assert {n for n, cfg in prod['networks'].items() if cfg != {'internal': True}} == online
    assert set(prod['services']['caddy']['networks']) == {'edge', 'web'}
    assert set(prod['services']['egress']['networks']) == {'egress', 'outbound'}
    for name in ('api', 'worker', 'db', 'embed', 'ocr', 'migrate'):
        assert not set(prod['services'][name]['networks']) & online, name  # api 与 worker 都不能直接访问互联网
    assert prod['services']['migrate']['profiles'] == ['ops'] and prod['services']['migrate']['secrets'] == ['migrator_config']
    assert 'app_config' not in prod['services']['migrate']['secrets'] and 'migrator_config' not in prod['services']['api']['secrets']
    caddy = read('ops/Caddyfile')
    assert 'handle /api/* {' in caddy and 'max_size 26MiB' in caddy, '不能让 try_files 把接口请求改写成 index.html'
    static = caddy[caddy.index('\thandle {'):]
    assert "Content-Security-Policy \"default-src 'self'; script-src 'self';" in static and "frame-ancestors 'none'" in static


# ---------------------------------------------------------------- 文案目录
def test_i18n_catalogs_have_identical_keys_and_placeholders():
    zh, en = load('contracts/i18n/zh-CN.json'), load('contracts/i18n/en.json')
    assert list(zh) == list(en) and len(zh) >= 250
    ph = lambda s: sorted(re.findall(r'{(\w+)}', s))
    for key in zh:
        assert re.fullmatch(r'[a-z][a-z0-9_]*(\.[a-z0-9_]+)+', key), key
        assert zh[key].strip() and en[key].strip(), key
        assert ph(zh[key]) == ph(en[key]), key
        assert not re.search(r'[一-鿿]', en[key]), f'英文文案里有中文：{key}'
    for mode in E['input_modes']:
        assert f'command.mode.{mode}' in zh and f'command.action.{mode}' in zh
    for kind in E['secret_kinds']:
        assert f'vault.kind.{kind}' in zh
    for state in E['processing_states']:
        assert f'state.processing.{state}' in zh
    assert zh['command.mode.save'] == '存入' and zh['receipt.saved'] == '已存入', '同一个动作全程用同一个词'


# ---------------------------------------------------------------- 文档
def test_markdown_local_links():
    missing = []
    for p in R.rglob('*.md'):
        if any(x in p.parts for x in ('reports', 'node_modules', '.venv', '.venv-docs', 'fixtures')):
            continue
        text = re.sub(r'```.*?```', '', p.read_text(encoding='utf-8'), flags=re.S)
        text = re.sub(r'`[^`\n]*`', '', text)          # 行内代码里的示例语法不是链接
        for url in re.findall(r'\[[^\]]*\]\(([^)]+)\)', text):
            url = url.split('#', 1)[0]
            if not url or '://' in url or url.startswith(('mailto:', 'data:')):
                continue
            if not (p.parent / url).exists():
                missing.append((p.relative_to(R).as_posix(), url))
    assert not missing, missing


def test_paths_mentioned_in_docs_exist():
    """文档与规则文件里用反引号写出的仓库内路径都必须存在。"""
    roots = ('contracts/', 'database/', 'design/', 'docs/', 'fixtures/', 'validation/', 'connector/', 'prompts/', 'ops/', 'tasks/', 'quality/', 'scripts/', '.ai/')
    future = {'scripts/checkpoint.py', 'scripts/audit_release.py', 'ops/secrets/', 'ops/.env', 'reports/evidence/independent-audit.json'}
    missing = []
    for p in list((R / 'docs').glob('*.md')) + [R / n for n in ('README.md', 'START_HERE.md', 'goal.md', 'AGENTS.md')] + list(R.glob('*/README.md')):
        for name in re.findall(r'`([A-Za-z0-9_./\-一-鿿 ]+)`', p.read_text(encoding='utf-8')):
            if not name.startswith(roots) or name in future or '<' in name or '*' in name or '…' in name:
                continue
            if not (R / name).exists():
                missing.append((p.relative_to(R).as_posix(), name))
    assert not missing, missing


def test_source_anchor_targets_exist():
    source = read('docs/30_SOURCES.md')
    ids = re.findall(r'<a id="(s\d+)"></a>', source)
    assert len(ids) == len(set(ids)) >= 25
    for p in list((R / 'docs').glob('*.md')) + [R / 'START_HERE.md']:
        for sid in re.findall(r'30_SOURCES\.md#(s\d+)', p.read_text(encoding='utf-8')):
            assert sid in ids, (p.name, sid)


def test_a_probe_request_carries_a_billing_approval_and_a_cap_of_at_most_one_dollar():
    # ADR-036：探测要显式批准计费，上限是 0 到 1 美元的数；两位小数由接口层按 ADR-030 的办法判断
    v = api_validator('TestProviderRequest')
    ok = {'allow_billable': True, 'max_cost': 0.29, 'provider_id': '00000000-0000-4000-8000-000000000001',
          'provider_version': 'a' * 64}
    assert not list(v.iter_errors(ok))
    assert not list(v.iter_errors(ok | {'max_cost': 0})) and not list(v.iter_errors(ok | {'max_cost': 1}))
    refused = [
        {k: x for k, x in ok.items() if k != 'max_cost'},
        ok | {'max_cost': '0.29'},
        ok | {'max_cost': 1.01},
        ok | {'max_cost': -0.01},
        {k: x for k, x in ok.items() if k != 'allow_billable'},
        ok | {'allow_billable': False},
        {k: x for k, x in ok.items() if k != 'provider_version'},
        ok | {'provider_version': 'A' * 64},
        ok | {'provider_version': 'a' * 63},
        ok | {'extra': 1},
    ]
    for body in refused:
        assert list(v.iter_errors(body)), body
