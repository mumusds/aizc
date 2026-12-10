"""防走偏检查：锁定的决定、不得再出现的旧说法、由合同生成的文档、文档里写到的数量。

长任务里最常见的偏离是“文档悄悄和合同对不上”。这些检查每一轮都要跑。
"""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

R = Path(__file__).resolve().parents[1]
DECISIONS = json.loads((R / 'contracts/decisions.json').read_text(encoding='utf-8'))['decisions']
TEXT_SUFFIXES = {'.md', '.json', '.yaml', '.yml', '.html', '.css', '.js', '.mjs', '.py', '.sql', '.txt', '.example'}
HISTORY = {'contracts/decisions.json', 'docs/29_REVIEW_CHANGELOG.md', 'validation/test_drift.py'}


def tracked_text_files():
    for p in R.rglob('*'):
        rel = p.relative_to(R).as_posix()
        if not p.is_file() or p.suffix not in TEXT_SUFFIXES or rel in HISTORY:
            continue
        if rel.startswith(('reports/', '.git/', '.venv', 'node_modules/')) or '__pycache__' in rel:
            continue
        yield rel, p.read_text(encoding='utf-8')


def read(rel):
    return (R / rel).read_text(encoding='utf-8')


def test_decisions_are_complete_and_locked():
    assert [d['id'] for d in DECISIONS] == [f'D{i:02d}' for i in range(1, 29)]
    for d in DECISIONS:
        assert d['statement'] and d['rationale'] and d['documents'], d['id']
        assert d['locked_in'] == '2.0', d['id']
    assert {d['id'] for d in DECISIONS if d.get('revised_in')} == {'D06', 'D08', 'D24', 'D25'}  # 2.1 应用户要求修订的四条，见变更记录、ADR-013 与 ADR-015


@pytest.mark.parametrize('decision', DECISIONS, ids=lambda d: d['id'])
def test_each_decision_is_cited_by_one_of_its_documents(decision):
    """每条决定至少在它依据的一份文档里被点名引用，改文档的人能看到自己动的是一条锁定的决定。"""
    for path in decision['documents']:
        assert (R / path).is_file(), path
    cited = [p for p in decision['documents'] if re.search(rf"\b{decision['id']}\b", read(p))]
    assert cited, f"{decision['id']} 没有在 {decision['documents']} 中被引用"


def test_no_stale_phrases_anywhere():
    phrases = [(d['id'], p) for d in DECISIONS for p in d.get('stale_phrases', [])]
    assert len(phrases) >= 6
    hits = [(rel, did, phrase) for rel, text in tracked_text_files() for did, phrase in phrases if phrase in text]
    assert not hits, hits


def test_docs_all_carry_the_current_spec_version():
    docs = sorted((R / 'docs').glob('*.md'))
    assert [p.name[:2] for p in docs] == [f'{i:02d}' for i in range(41)]
    for p in docs:
        text = p.read_text(encoding='utf-8')
        assert '开发规格 2.1｜2026-11-24' in text, p.name
        assert '开发规格 2.0｜' not in text, p.name
        if p.name != '29_REVIEW_CHANGELOG.md':
            assert '开发规格 1.0' not in text, p.name


def test_generated_docs_match_contracts():
    spec = importlib.util.spec_from_file_location('gen_docs', R / 'scripts/gen_docs.py')
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    stale = [path for path, want in gen.render().items() if read(path) != want]
    assert not stale, f'运行 python scripts/gen_docs.py：{stale}'


def test_numbers_quoted_in_docs_match_reality():
    """文档里写到的数量必须等于实际数量。1.0 与 2.0 的对比表在变更记录里，不在检查范围内。"""
    o = json.loads(read('contracts/openapi.json'))
    actual = {
        'operations': sum(1 for item in o['paths'].values() for k in item if k in {'get', 'post', 'put', 'patch', 'delete'}),
        'tables': len(re.findall(r'CREATE TABLE\s+\w+', read('database/001_initial.sql'))),
        'requirements': len(json.loads(read('contracts/requirements.json'))),
        'tasks': len(json.loads(read('tasks/BACKLOG.json'))),
        'pages': sum(1 for p in json.loads(read('design/pages.json'))['pages'] if 'variant_of' not in p),
        'docs': len(list((R / 'docs').glob('*.md'))),
        'decisions': len(DECISIONS),
        'commands': len(json.loads(read('contracts/commands.json'))['commands']),
        'journeys': len(set(re.findall(r'\bJ(\d\d) —', read('docs/03_USER_JOURNEYS.md')))),
        'vector_files': len(list((R / 'contracts/vectors').glob('*.json'))),
    }
    assert actual == {'operations': 113, 'tables': 46, 'requirements': 62, 'tasks': 64, 'pages': 31, 'docs': 41, 'decisions': 28,
                      'commands': 15, 'journeys': 26, 'vector_files': 10}, actual
    patterns = {
        'operations': r'(\d+) 个(?:接口)?操作', 'tables': r'(\d+) 张表', 'requirements': r'(\d+) 条需求', 'tasks': r'(\d+) 个任务',
        'pages': r'共 (\d+) 个(?:界面|页面)', 'docs': r'(\d+) 份说明文档', 'decisions': r'(\d+) 条(?:已)?(?:锁定的)?决定', 'commands': r'(\d+) 个(?:斜杠)?命令',
        'vector_files': r'(\d+) 个规则测试向量文件',
    }
    files = ['README.md', 'START_HERE.md', 'goal.md', 'AGENTS.md', 'design/README.md', 'database/README.md', 'docs/00_PRODUCT_CHARTER.md', 'docs/01_PRD.md',
             'docs/31_COMMAND_BAR.md', 'docs/39_DESIGN_SYSTEM.md', 'docs/40_AUTONOMOUS_DEV_VM.md']
    wrong = []
    for rel in files:
        text = read(rel)
        for key, pattern in patterns.items():
            for found in re.findall(pattern, text):
                if int(found) != actual[key]:
                    wrong.append((rel, key, int(found), actual[key]))
    assert not wrong, wrong


def test_prd_milestone_table_matches_requirements():
    reqs = json.loads(read('contracts/requirements.json'))
    want = {}
    for r in reqs:
        want.setdefault(r['milestone'], set()).add(r['id'])
    got = {}
    for milestone, cell in re.findall(r'^\| (M\d) [^|]*\|[^|]*\| ([^|]+) \|$', read('docs/01_PRD.md'), re.M):
        ids = set()
        for part in re.split(r'[、,]\s*', cell.strip()):
            m = re.fullmatch(r'R(\d{3})(?:–R(\d{3}))?', part.strip())
            assert m, (milestone, part)
            ids |= {f'R{i:03d}' for i in range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)}
        got[milestone] = ids
    assert got == want
    p1 = {r['id'] for r in reqs if r['priority'] == 'P1'}
    line = next(ln for ln in read('docs/01_PRD.md').splitlines() if ln.startswith('P1 的需求有'))
    assert set(re.findall(r'R\d{3}', line)) == p1


def test_journeys_are_defined_once_each():
    ids = re.findall(r'^## \d+\. (J\d\d) —', read('docs/03_USER_JOURNEYS.md'), re.M)
    assert ids == [f'J{i:02d}' for i in range(1, 27)]


def test_goal_and_agent_rules_keep_their_anchors():
    goal, agents = read('goal.md'), read('AGENTS.md')
    for anchor in ('R001–R062', 'J01–J26', 'G0–G9', 'contracts/decisions.json', 'tasks/IDEAS.md', '.ai/checkpoints.json', 'contracts/vectors/',
                   'design/tokens.css', '偏航自检', 'docs/26_ADR.md', 'scripts/gen_docs.py', 'BLOCKED'):
        assert anchor in goal, anchor
    for anchor in ('contracts/decisions.json', 'tasks/IDEAS.md', 'contracts/vectors/', 'design/', 'BLOCKED', '不换技术栈'):
        assert anchor in agents, anchor
    assert len(re.findall(r'^\d+\. ', goal.split('## 什么时候算完成')[1].split('## 证据')[0], re.M)) == 13
    assert 'goal.md “什么时候算完成”的十三条' in read('START_HERE.md')


def test_no_forbidden_infrastructure():
    """D03：不引入 Redis、独立向量库、消息队列。"""
    banned = re.compile(r'redis|rabbitmq|kafka|qdrant|milvus|weaviate|elasticsearch|celery', re.I)
    for p in (R / 'ops').glob('*.yaml'):
        data = yaml.safe_load(p.read_text(encoding='utf-8'))
        for name, svc in data['services'].items():
            assert not banned.search(name) and not banned.search(str(svc.get('image', ''))), (p.name, name)
    assert not banned.search(read('validation/requirements.txt'))


def test_vectors_are_hand_written_specifications():
    for p in (R / 'contracts/vectors').glob('*.json'):
        note = json.loads(p.read_text(encoding='utf-8')).get('note', '')
        assert note, p.name
        if p.name == 'vault_envelope.json':
            assert '密码学向量无法手写' in note
        else:
            assert '人工编写' in note, p.name


def test_scope_freeze_file_exists_and_lists_deferred_work():
    ideas = read('tasks/IDEAS.md')
    for item in ('开放注册', '单点登录', '远程 MCP', '原生手机应用', '视频转写'):
        assert item in ideas, item
