"""T062 的护栏：改合同必须写 ADR（scripts/check_contract_adr.py），里程碑检查点让代理在该停的地方停下（scripts/checkpoint.py）。"""
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

R = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, R / f'scripts/{name}.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_path(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


adr_check = load('check_contract_adr')
checkpoint = load('checkpoint')
gates_runner = load('run_gates')

ADR_TEXT = '# ADR\n\n## ADR-001｜甲｜接受\n\n正文。\n\n<!-- BEGIN:decisions -->\n| D01 | 旧 |\n<!-- END:decisions -->\n'


# ---------------------------------------------------------------- 改合同必须写 ADR


@pytest.fixture
def repo(tmp_path):
    if not shutil.which('git'):
        pytest.fail('需要 git')
    env = {**os.environ, 'GIT_CONFIG_GLOBAL': str(tmp_path / 'gitconfig'), 'GIT_CONFIG_NOSYSTEM': '1'}

    def git(*args):
        return subprocess.run(['git', *args], cwd=tmp_path, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def write(rel, text):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def commit(msg):
        git('add', '-A')
        git('commit', '-q', '-m', msg)
        return git('rev-parse', 'HEAD')

    git('init', '-q', '-b', 'main')
    git('config', 'user.name', 't')
    git('config', 'user.email', 't@example.invalid')
    write('docs/26_ADR.md', ADR_TEXT)
    write('contracts/enums.json', '{}\n')
    write('database/001_initial.sql', 'CREATE TABLE a();\n')
    write('design/tokens.css', ':root{}\n')
    write('backend/app.py', 'x = 1\n')
    base = commit('baseline')
    old_env = os.environ.copy()
    os.environ.update(env)
    yield SimpleNamespace(path=tmp_path, write=write, commit=commit, base=base,
                          check=lambda: adr_check.violations(tmp_path, base))
    os.environ.clear()
    os.environ.update(old_env)


@pytest.mark.parametrize('path', ['contracts/enums.json', 'database/001_initial.sql', 'design/tokens.css'])
def test_contract_change_without_adr_fails(repo, path):
    repo.write(path, '变了\n')
    repo.commit('change contract')
    assert any('没有在 docs/26_ADR.md 追加决定记录' in v for v in repo.check())


def test_contract_change_with_a_new_adr_passes(repo):
    repo.write('contracts/enums.json', '{"a": 1}\n')
    repo.write('docs/26_ADR.md', ADR_TEXT + '\n## ADR-002｜乙｜接受\n\n原因。\n')
    repo.commit('ADR-002')
    assert repo.check() == []


def test_regenerated_table_alone_is_not_an_adr(repo):
    repo.write('contracts/enums.json', '{"a": 1}\n')
    repo.write('docs/26_ADR.md', ADR_TEXT.replace('| D01 | 旧 |', '| D01 | 新 |\n| D02 | 加 |'))
    repo.commit('only the generated block')
    assert any('没有在 docs/26_ADR.md 追加决定记录' in v for v in repo.check())


def test_existing_adr_text_cannot_be_edited(repo):
    repo.write('docs/26_ADR.md', ADR_TEXT.replace('正文。', '改写过的正文。') + '\n## ADR-002｜乙｜接受\n')
    repo.commit('rewrite history')
    assert any('只追加' in v for v in repo.check())


@pytest.mark.parametrize('appended', [
    '\n## ADR-001｜甲｜接受\n\n重复的编号。\n',   # 已有编号
    '\n## ADR-002\n',                              # 没有标题与状态
    '\n## ADR-002｜乙｜接受\n',                     # 没有正文
    '\n## ADR-002｜乙｜接受\n\n<!-- TODO -->\n',      # 正文只有 HTML 注释（R3-08）
    '\n## ADR-002｜ ｜接受\n\n有正文。\n',            # 标题只有空白
])
def test_a_contract_change_needs_a_real_new_record(repo, appended):
    """重复编号、空标题、没有正文都不算新的决定记录（PR #7 审核 R06）。"""
    repo.write('contracts/enums.json', '{"a": 1}\n')
    repo.write('docs/26_ADR.md', ADR_TEXT + appended)
    repo.commit('fake ADR')
    assert repo.check(), appended


@pytest.mark.parametrize('appended', [
    '\n```markdown\n## ADR-002｜示例｜接受\n\n示例正文。\n```\n',      # 代码块里的格式示例
    '\n~~~\n## ADR-002｜示例｜接受\n\n示例正文。\n~~~\n',
    '\n<!--\n## ADR-002｜注释｜接受\n\n注释里的正文。\n-->\n',          # HTML 注释
    '\n    ## ADR-002｜缩进代码｜接受\n\n    缩进代码块。\n',             # 缩进代码块
])
def test_examples_and_comments_are_not_records(repo, appended):
    """只有渲染出来的二级标题才算决定记录（PR #7 审核 R2-07）。"""
    repo.write('contracts/enums.json', '{"a": 1}\n')
    repo.write('docs/26_ADR.md', ADR_TEXT + appended)
    repo.commit('example only')
    assert any('没有在 docs/26_ADR.md 追加决定记录' in v for v in repo.check()), appended


def test_inserting_into_an_old_record_is_not_appending(repo):
    """往已有记录中间插入段落也是改写历史（PR #7 审核 R06）。"""
    repo.write('docs/26_ADR.md', ADR_TEXT.replace('正文。\n', '正文。\n\n补一段新理由。\n') + '\n## ADR-002｜乙｜接受\n\n原因。\n')
    repo.commit('insert into ADR-001')
    assert any('只追加' in v for v in repo.check())


def test_contract_paths_with_non_ascii_names_are_seen(repo):
    """git 默认给中文路径加引号，检查不能因此漏掉合同文件（PR #7 审核 R07）。"""
    repo.write('contracts/vectors/中文向量.json', '{}\n')
    repo.commit('add a contract file with a Chinese name')
    assert any('没有在 docs/26_ADR.md 追加决定记录' in v for v in repo.check())


def test_product_code_needs_no_adr(repo):
    repo.write('backend/app.py', 'x = 2\n')
    repo.commit('code')
    assert repo.check() == []


# ---------------------------------------------------------------- 门禁执行器（T032）


@pytest.mark.parametrize('kind,exit_code,counts,verify_status,want', [
    ('pytest', 1, {'tests': 3, 'failures': 1, 'errors': 0, 'skipped': 0}, None, 'FAIL'),
    ('pytest', 0, None, None, 'FAIL'),                                            # 没有 junit：不当作通过
    ('pytest', 0, {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}, None, 'FAIL'),
    ('pytest', 0, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 3}, None, 'FAIL'),  # 全部跳过
    ('pytest', 0, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 1}, None, 'FAIL'),  # 有跳过
    ('pytest', 0, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 0}, None, 'PASS'),
    ('verify', 0, None, 'PARTIAL', 'FAIL'),
    ('verify', 0, None, 'NOT_RUN', 'FAIL'),
    ('verify', 0, None, None, 'FAIL'),
    ('verify', 0, None, 'PASS', 'PASS'),
    ('node-test', 0, None, None, 'FAIL'),                                         # 没有用例报告（R2-03）
    ('node-test', 0, {'tests': 0}, None, 'FAIL'),
    ('node-test', 0, {'tests': 4, 'skipped': 1}, None, 'FAIL'),
    ('node-test', 0, {'tests': 3, 'failures': 1, 'errors': 0, 'skipped': 0}, None, 'FAIL'),  # junit 里有失败（R3-05）
    ('node-test', 0, {'tests': 3, 'failures': 0, 'errors': 1, 'skipped': 0}, None, 'FAIL'),
    ('node-test', 0, {'tests': 2, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 1}, None, 'FAIL'),  # R7-03
    ('node-test', 0, {'tests': 4, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0}, None, 'PASS'),
    ('node-test', 0, {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
                      'summary': {'tests': 0, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0}}, None, 'FAIL'),  # 空 describe（C-01）
    ('node-test', 0, {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
                      'summary': {'tests': 2, 'fail': 0, 'cancelled': 0, 'skipped': 1, 'todo': 0}}, None, 'FAIL'),  # 父用例跳过（C-01）
    ('node-test', 0, {'tests': 2, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
                      'summary': {'tests': 2, 'fail': 0, 'cancelled': 1, 'skipped': 0, 'todo': 0}}, None, 'FAIL'),
    ('node-test', 0, {'tests': 2, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
                      'summary': {'tests': 2, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 1}}, None, 'FAIL'),
    ('node-test', 0, {'tests': 4, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
                      'summary': {'tests': 4, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0}}, None, 'PASS'),
    ('node-test', 0, {'tests': 2, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
                      'summary': {'tests': 2, 'fail': None, 'cancelled': None, 'skipped': None, 'todo': None}}, None, 'FAIL'),
    ('check', 2, None, None, 'FAIL'),
    ('check', 0, None, None, 'PASS'),
])
def test_gate_judgement_has_no_unconditional_pass(kind, exit_code, counts, verify_status, want):
    assert gates_runner.judge(kind, exit_code, counts, verify_status)[0] == want


verify_script = load('verify')


@pytest.mark.parametrize('returncode,counts,want', [
    (0, {'tests': 5, 'failures': 0, 'errors': 0, 'skipped': 0}, 'PASS'),
    (2, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 0}, 'FAIL'),  # 中途中断，已写出的用例都通过（R4-02）
    (3, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 0}, 'FAIL'),
    (1, {'tests': 3, 'failures': 1, 'errors': 0, 'skipped': 0}, 'FAIL'),
    (5, {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}, 'NOT_RUN'),
    (3, {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}, 'FAIL'),  # 内部错误，没写出 junit（收口复核 C-04）
    (4, {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}, 'FAIL'),  # 参数错误
    (0, {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}, 'NOT_RUN'),
    (0, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 3}, 'NOT_RUN'),
    (0, {'tests': 3, 'failures': 0, 'errors': 0, 'skipped': 1}, 'PARTIAL'),
])
def test_verify_counts_an_interrupted_pytest_as_failed(returncode, counts, want):
    assert verify_script.classify(returncode, counts) == want


_OPENED: list[str] | None = None
_AUDITING = False


@contextlib.contextmanager
def opened_files():
    """记下这段代码打开的每个文件（审计事件 open：builtins.open、io.open、os.open、Path 的各种读法都会触发）。审计钩子
    装上就卸不掉，所以只装一次，不在这段代码里时什么也不记。"""
    global _OPENED, _AUDITING
    if not _AUDITING:
        sys.addaudithook(lambda event, args: _OPENED.append(os.fsdecode(args[0])) if _OPENED is not None and event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)) else None)
        _AUDITING = True
    _OPENED = []
    try:
        yield _OPENED
    finally:
        _OPENED = None


@pytest.mark.parametrize('spoil', [
    None,
    lambda m: m.update(total_bytes=m['total_bytes'] + 1),
    lambda m: m.update(file_count=m['file_count'] + 1),
    lambda m: m['files'][0].update(bytes=m['files'][0]['bytes'] + 1),
    lambda m: m['files'][0].update(sha256='0' * 64),
    lambda m: m['files'].append(dict(m['files'][0])),  # 同一个文件列了两次
    lambda m: m.pop('files'),
    lambda m: m.update(self_hash_excluded=1),  # true 与 1 在 Python 里相等，在 JSON 里不同（再复核 1）
    lambda m: m.update(unexpected=None),  # 多出的键，值为 null 也不行
    lambda m: m.pop('root'),
])
def test_the_manifest_check_holds_every_field_but_its_time(tmp_path, monkeypatch, spoil):
    """解冲突时手改的清单，字节数、文件数、总字节数不对也要查出来；只有 created_at 不比（审核规则 PR 第 6 轮 R6-5）。"""
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs/a.md').write_text('a\n', encoding='utf-8')
    (tmp_path / 'b.txt').write_text('bb\n', encoding='utf-8')
    monkeypatch.setattr(verify_script, 'R', tmp_path)
    manifest = verify_script.build_manifest()
    manifest['created_at'] = '2000-01-01T00:00:00Z'
    if spoil:
        spoil(manifest)
    (tmp_path / 'MANIFEST.json').write_text(json.dumps(manifest), encoding='utf-8')
    assert verify_script.check_manifest()['status'] == ('PASS' if spoil is None else 'FAIL')


def test_the_manifest_check_names_an_unlisted_file_without_reading_it(tmp_path, monkeypatch):
    """没列进清单的文件只报路径：它可能很大，也可能读不了（再复核 1）。用审计事件记下检查打开了哪些文件，不靠文件权限
    （以 root 运行时权限拦不住读取，再复核 2），也不只看某一种读法（再复核 3）。"""
    (tmp_path / 'a.txt').write_text('a\n', encoding='utf-8')
    monkeypatch.setattr(verify_script, 'R', tmp_path)
    (tmp_path / 'MANIFEST.json').write_text(json.dumps(verify_script.build_manifest()), encoding='utf-8')
    (tmp_path / 'b.bin').write_bytes(b'b')
    with opened_files() as opened:
        report = verify_script.check_manifest()
    assert report['status'] == 'FAIL' and report['unlisted'] == ['b.bin']
    names = {Path(p).name for p in opened}
    assert 'a.txt' in names and 'b.bin' not in names, names


@pytest.mark.parametrize('argv,kind', [
    (['npm', 'test'], 'node-test'),
    (['npm', 'run', 'test:e2e'], 'node-test'),
    (['npm', 'run', 'test:quality'], 'node-test'),
    (['npm', 'run', 'check'], 'check'),
    (['uv', 'run', '--frozen', 'python', '-m', 'pytest', 'tests/unit'], 'pytest'),
    (['.venv-docs/bin/python', 'scripts/verify.py', '--profile', 'docs'], 'verify'),
])
def test_test_entry_points_are_judged_as_tests(argv, kind):
    """G4、G7 的 npm 测试入口也要用例报告，不能只看退出码（PR #7 审核 R2-03）。"""
    assert gates_runner.kind_of(argv) == kind


NODE_JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites>
	<testcase name="t/empty.test.mjs" classname="test" file="/w/t/empty.test.mjs"/>
	<testcase name="a" classname="test" file="/w/t/real.test.mjs"/>
	<testcase name="s" classname="test" file="/w/t/real.test.mjs"><skipped type="skipped" message="true"/></testcase>
	<testsuite name="group" tests="2" failures="1" errors="0" skipped="0">
		<testcase name="x" classname="group" file="/w/t/real.test.mjs"/>
		<testcase name="y" classname="group" file="/w/t/real.test.mjs"><failure type="testCodeFailure" message="x"/></testcase>
	</testsuite>
	<!-- tests 5 -->
	<!-- suites 1 -->
	<!-- pass 3 -->
	<!-- fail 1 -->
	<!-- cancelled 0 -->
	<!-- skipped 1 -->
	<!-- todo 0 -->
	<!-- duration_ms 12.5 -->
</testsuites>
"""


def test_node_junit_counts_every_case_and_flags_files_without_cases(tmp_path):
    """Node 的 junit 把顶层用例直接放在 testsuites 下；没注册用例的文件以文件路径为名单独成一例（R7-03）。"""
    report = tmp_path / 'junit.xml'
    report.write_text(NODE_JUNIT, encoding='utf-8')
    assert gates_runner.case_counts(report) == {'tests': 4, 'failures': 1, 'errors': 0, 'skipped': 1, 'file_only': 1,
                                                'summary': {'tests': 5, 'fail': 1, 'cancelled': 0, 'skipped': 1, 'todo': 0}}
    # 别的运行器（Playwright）的 junit 没有 Node 的汇总
    report.write_text('<testsuites><testsuite name="e2e"><testcase name="opens" classname="a.spec.ts"/></testsuite></testsuites>',
                      encoding='utf-8')
    assert gates_runner.case_counts(report)['summary'] is None
    # 汇总不完整：缺的计数是 None，不是 0（R1-06）
    report.write_text('<testsuites><testcase name="a" file="/w/a.test.mjs"/><!-- tests 1 --></testsuites>', encoding='utf-8')
    assert gates_runner.case_counts(report)['summary'] == {'tests': 1, 'fail': None, 'cancelled': None, 'skipped': None, 'todo': None}
    report.write_text('<testsuites><testcase name="a" file="/w/a.test.mjs"/><!-- suites 1 --><!-- pass 0 --></testsuites>', encoding='utf-8')
    assert gates_runner.case_counts(report)['summary'] == {'tests': None, 'fail': None, 'cancelled': None, 'skipped': None, 'todo': None}


REAL_NODE_TEST = "import test from 'node:test';\nimport assert from 'node:assert/strict';\n\ntest('adds', () => assert.equal(1 + 1, 2));\n"


@pytest.mark.parametrize('files,want', [
    ({'only_imports.test.mjs': 'export const x = 1;\n'}, 'FAIL'),                                  # 只加载、没注册用例
    ({'only_imports.test.mjs': 'export const x = 1;\n', 'real.test.mjs': REAL_NODE_TEST}, 'FAIL'),  # 混进一个空文件
    ({'empty_suite.test.mjs': "import { describe } from 'node:test';\n\ndescribe('vectors', () => {});\n"}, 'FAIL'),  # C-01
    ({'parent_skip.test.mjs': "import test from 'node:test';\n\ntest('parent', async (t) => {\n  await t.test('child', () => {});\n"
                              "  t.skip();\n});\n"}, 'FAIL'),                                     # 父用例跳过（C-01）
    ({'real.test.mjs': REAL_NODE_TEST}, 'PASS'),
])
def test_node_tests_count_registered_cases_not_loaded_files(tmp_path, files, want):
    """Node 把没有注册用例的测试文件本身算作一个通过的用例；G1 只认真正注册的用例（R7-03）。"""
    ws = tmp_path / 'ws'
    (ws / 't').mkdir(parents=True)
    (ws / 'package.json').write_text(json.dumps({'name': 'ws', 'private': True, 'scripts': {'test': 'node --test "t/*.test.mjs"'}}),
                                     encoding='utf-8')
    for name, body in files.items():
        (ws / 't' / name).write_text(body, encoding='utf-8')
    (ws / 'out').mkdir()
    result = gates_runner.run_command(ws, ['npm', 'test'], ws / 'out', 'g1', 'node', timeout=300)
    assert result['status'] == want, result
    if want == 'PASS':
        assert result['counts']['tests'] == 1 and result['counts']['file_only'] == 0 and result['counts']['summary']['tests'] == 1


@pytest.fixture
def gate_world(tmp_path):
    (tmp_path / 'ok').mkdir()
    (tmp_path / 'ok/test_ok.py').write_text('def test_ok():\n    assert 1 + 1 == 2\n', encoding='utf-8')
    (tmp_path / 'skipped').mkdir()
    (tmp_path / 'skipped/test_skip.py').write_text('import pytest\n\n\n@pytest.mark.skip(reason="x")\ndef test_skip():\n    pass\n',
                                                   encoding='utf-8')
    (tmp_path / 'empty').mkdir()
    (tmp_path / 'empty/README.md').write_text('没有用例\n', encoding='utf-8')
    py = [sys.executable, '-m', 'pytest']
    marker = [sys.executable, '-c', 'open("live-ran", "w").write("x")']
    gates = {'gates': [
        {'id': 'G2', 'commands': [py + ['ok', '-q']], 'required_paths': ['ok'], 'requires_live': False},
        {'id': 'G3', 'commands': [py + ['skipped', '-q']], 'required_paths': ['skipped'], 'requires_live': False},
        {'id': 'G4', 'commands': [py + ['empty', '-q']], 'required_paths': ['empty'], 'requires_live': False},
        {'id': 'G5', 'commands': [marker], 'required_paths': ['ok'], 'requires_live': True},
        {'id': 'G6', 'commands': [py + ['missing', '-q']], 'required_paths': ['missing'], 'requires_live': False},
        {'id': 'G7', 'commands': [py + ['ok', '-q'], [sys.executable, '-c', 'raise SystemExit(3)']], 'required_paths': ['ok'],
         'requires_live': False},
    ]}
    (tmp_path / 'quality').mkdir()
    (tmp_path / 'quality/gates.json').write_text(json.dumps(gates), encoding='utf-8')
    return tmp_path


def billable(on):
    return SimpleNamespace(approvals={'extra_billable_test_api_calls': on})


@pytest.fixture
def main_as_committed(monkeypatch):
    """这些用例没有签名密钥：main 上的授权按提交里的原值算。签名核验由 test_approvals.py 用真实密钥演练（C-02）。"""
    def check_at(root, rev=None):
        assert rev is not None, '只替换对 main 的核验'
        shown = subprocess.run(['git', 'show', f'{rev}:.ai/approvals.json'], cwd=root, capture_output=True, text=True)
        return SimpleNamespace(violations=[], approvals=json.loads(shown.stdout) if shown.returncode == 0 else {})
    monkeypatch.setattr(gates_runner, 'load_approvals', check_at)


def push_to_main(git, origin, base, name):
    """另一台机器（独立克隆）往 origin 的 main 推一个提交。"""
    other = base / name
    git('clone', '-q', str(origin), str(other))
    other_git = git_repo_existing(other)
    (other / 'note.txt').write_text(f'{name}\n', encoding='utf-8')
    other_git('add', '-A')
    other_git('commit', '-q', '-m', f'{name} pushes to main')
    other_git('push', '-q', 'origin', 'main')


def published(root, base, billing=True):
    """root 成为仓库并推到 base 下的裸仓库 origin 的 main；授权文件里的计费授权为 billing。"""
    (root / '.ai').mkdir(exist_ok=True)
    (root / '.ai/approvals.json').write_text(json.dumps({'extra_billable_test_api_calls': billing}), encoding='utf-8')
    (root / '.gitignore').write_text('reports/runtime/\n__pycache__/\nlive-ran\n', encoding='utf-8')
    git = git_repo(root)
    git('checkout', '-q', '-b', 'main')
    git('add', '-A')
    git('commit', '-q', '-m', 'base')
    origin = base / 'origin.git'
    git('clone', '-q', '--bare', str(root), str(origin))
    git('remote', 'add', 'origin', str(origin))
    git('fetch', '-q', 'origin')
    return git, origin


def test_gate_runner_judges_real_runs(gate_world):
    gates_file = gate_world / 'quality/gates.json'
    report = gates_runner.run(gate_world, ['G2', 'G3', 'G4', 'G5', 'G6', 'G7'], gates_file, 'test-run', env={},
                              approvals_report=billable(False))
    assert report['results'] == {'G2': 'PASS', 'G3': 'FAIL', 'G4': 'FAIL', 'G5': 'NOT_RUN', 'G6': 'NOT_RUN', 'G7': 'FAIL'}
    assert report['ok'] is False
    g2 = report['gates']['G2']['commands'][0]
    assert g2['counts'] == {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0} and len(g2['log_sha256']) == 64
    saved = json.loads((gate_world / 'reports/runtime/test-run/gates.json').read_text(encoding='utf-8'))
    assert saved['results'] == report['results'] and 'commit' in saved and saved['gates_file'] == 'quality/gates.json'


@pytest.mark.parametrize('flag,approved,ran', [('1', False, False), ('', True, False), ('1', True, True)])
def test_live_gate_needs_both_the_switch_and_a_signed_billing_approval(gate_world, tmp_path_factory, main_as_committed, flag,
                                                                       approved, ran):
    """G5 会产生费用：环境开关与人签名的 extra_billable_test_api_calls 缺一不可，缺了就不启动（PR #7 审核 R2-01）。"""
    published(gate_world, tmp_path_factory.mktemp('remote'))
    env = {'TECHVAULT_RUN_LIVE_TESTS': flag} if flag else {}
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'quality/gates.json', f'live-{flag}-{approved}', env=env,
                              approvals_report=billable(approved))
    assert (gate_world / 'live-ran').exists() is ran
    assert report['results']['G5'] == ('NOT_RUN' if not ran else 'PASS')


def test_a_billing_approval_withdrawn_mid_run_stops_the_live_gate(gate_world, tmp_path_factory, main_as_committed):
    """授权在前面的门禁运行期间被撤回，G5 不能启动（R6-03）。"""
    published(gate_world, tmp_path_factory.mktemp('remote'))
    answers = iter([True, False, False, False])
    report = gates_runner.run(gate_world, ['G2', 'G5'], gate_world / 'quality/gates.json', 'withdrawn',
                              env={'TECHVAULT_RUN_LIVE_TESTS': '1'}, approvals_report=lambda: billable(next(answers)))
    assert report['results']['G5'] == 'NOT_RUN' and not (gate_world / 'live-ran').exists()


def test_a_billing_approval_withdrawn_on_main_stops_the_live_gate(gate_world, tmp_path_factory, main_as_committed):
    """人在另一台机器上撤回计费授权并推到 main，受测分支没动、本地核验仍说有授权：G5 不能启动（R7-02）。"""
    base = tmp_path_factory.mktemp('remote')
    git, origin = published(gate_world, base)
    env = {'TECHVAULT_RUN_LIVE_TESTS': '1'}
    gates_file = gate_world / 'quality/gates.json'
    assert gates_runner.run(gate_world, ['G5'], gates_file, 'before', env=env, approvals_report=billable(True))['results'] == {'G5': 'PASS'}
    (gate_world / 'live-ran').unlink()
    owner = base / 'owner'
    git('clone', '-q', str(origin), str(owner))
    (owner / '.ai/approvals.json').write_text(json.dumps({'extra_billable_test_api_calls': False}), encoding='utf-8')
    owner_git = git_repo_existing(owner)
    owner_git('commit', '-q', '-am', 'owner withdraws the billing approval')
    owner_git('push', '-q', 'origin', 'main')
    report = gates_runner.run(gate_world, ['G5'], gates_file, 'after', env=env, approvals_report=billable(True))
    assert report['results'] == {'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()
    assert 'main' in report['gates']['G5']['reason']
    git('remote', 'remove', 'origin')  # 取不到 main 的最新授权，同样不启动
    report = gates_runner.run(gate_world, ['G5'], gates_file, 'offline', env=env, approvals_report=billable(True))
    assert report['results'] == {'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()


def test_the_local_approval_is_checked_again_after_fetching_main(gate_world, tmp_path_factory, monkeypatch):
    """取 main 可能要等：等的期间本地授权被撤回，G5 也不能启动（C-03）。"""
    git, _ = published(gate_world, tmp_path_factory.mktemp('remote'))
    local = {'on': True}

    def slow_main(root):
        local['on'] = False  # 取 main 的这段时间里，本地授权被撤回
        return None, git('rev-parse', 'refs/remotes/origin/main')
    monkeypatch.setattr(gates_runner, 'main_billing', slow_main)
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'quality/gates.json', 'fetch-wait', env={'TECHVAULT_RUN_LIVE_TESTS': '1'},
                              approvals_report=lambda: billable(local['on']))
    assert report['results'] == {'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()


def test_code_changed_while_the_local_approval_is_checked_stops_the_live_gate(gate_world, tmp_path_factory, main_as_committed):
    """本地验签要遍历签名历史，期间受测代码被改了：G5 不能启动（R1-03）。"""
    published(gate_world, tmp_path_factory.mktemp('remote'))
    calls = []

    def local_approval():
        calls.append(True)
        if len(calls) == 2:  # 第一次是开跑时的记录，第二次是启动前的核对
            (gate_world / 'ok/test_ok.py').write_text('def test_ok():\n    assert True\n', encoding='utf-8')
        return billable(True)
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'quality/gates.json', 'verify-wait', env={'TECHVAULT_RUN_LIVE_TESTS': '1'},
                              approvals_report=local_approval)
    assert report['results'] == {'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()


def test_main_moving_while_it_is_checked_stops_the_live_gate(gate_world, tmp_path_factory, monkeypatch):
    """核验 main 的授权期间，另一台机器往 main 推了新提交：核验的不是最新的 main，G5 不启动（R1-04、R3-02）。"""
    base = tmp_path_factory.mktemp('remote')
    git, origin = published(gate_world, base)

    def check_at(root, rev=None):
        push_to_main(git, origin, base, 'other')
        return SimpleNamespace(violations=[], approvals={'extra_billable_test_api_calls': True})
    monkeypatch.setattr(gates_runner, 'load_approvals', check_at)
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'quality/gates.json', 'main-moved', env={'TECHVAULT_RUN_LIVE_TESTS': '1'},
                              approvals_report=billable(True))
    assert report['results'] == {'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()


def test_main_moving_while_the_local_approval_is_checked_stops_the_live_gate(gate_world, tmp_path_factory, main_as_committed):
    """核验完 main、正在本地验签时，人在另一台机器上把撤权推到 main，本机没有再抓取：G5 不启动（R2-03、R3-02）。"""
    base = tmp_path_factory.mktemp('remote')
    git, origin = published(gate_world, base)
    calls = []

    def local_approval():
        calls.append(True)
        if len(calls) == 2:  # 第一次是开跑时的记录，第二次是启动前的核对
            push_to_main(git, origin, base, 'owner')
        return billable(True)
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'quality/gates.json', 'main-moved-late', env={'TECHVAULT_RUN_LIVE_TESTS': '1'},
                              approvals_report=local_approval)
    assert report['results'] == {'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()


def test_malformed_approvals_on_main_do_not_abort_the_run(gate_world, tmp_path_factory):
    """main 上误合入结构不对的授权文件（null）：G5 不启动，其余门禁照跑，整轮报告照样写出（R1-05）。"""
    base = tmp_path_factory.mktemp('remote')
    git, origin = published(gate_world, base)
    owner = base / 'owner'
    git('clone', '-q', str(origin), str(owner))
    (owner / '.ai/approvals.json').write_text('null\n', encoding='utf-8')
    (owner / '.ai/checkpoints.json').write_text('{"milestones": [{"id": ["M1"]}]}\n', encoding='utf-8')
    owner_git = git_repo_existing(owner)
    owner_git('add', '-A')
    owner_git('commit', '-q', '-m', 'malformed approvals')
    owner_git('push', '-q', 'origin', 'main')
    report = gates_runner.run(gate_world, ['G2', 'G5'], gate_world / 'quality/gates.json', 'malformed-main',
                              env={'TECHVAULT_RUN_LIVE_TESTS': '1'}, approvals_report=billable(True))
    assert report['results'] == {'G2': 'PASS', 'G5': 'NOT_RUN'} and not (gate_world / 'live-ran').exists()
    assert (gate_world / 'reports/runtime/malformed-main/gates.json').is_file()


def test_live_gate_reads_the_signed_approvals_by_default(gate_world):
    """不传授权结果时读仓库自己的授权：这里未配置签名人，计费授权为否。"""
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'quality/gates.json', 'live-default', env={'TECHVAULT_RUN_LIVE_TESTS': '1'})
    assert report['results']['G5'] == 'NOT_RUN' and not (gate_world / 'live-ran').exists()


def test_milestone_evidence_needs_a_clean_passing_run_of_the_repository_gates(gate_world):
    git = git_repo(gate_world)
    (gate_world / '.gitignore').write_text('reports/runtime/\n__pycache__/\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'world')
    gates_file = gate_world / 'quality/gates.json'
    failing = gates_runner.run(gate_world, ['G2', 'G3'], gates_file, 'm-fail', env={})
    with pytest.raises(ValueError):
        gates_runner.record_milestone(gate_world, 'M0', failing)
    (gate_world / 'ok/dirty.txt').write_text('未提交\n', encoding='utf-8')
    dirty = gates_runner.run(gate_world, ['G2'], gates_file, 'm-dirty', env={})
    with pytest.raises(ValueError):
        gates_runner.record_milestone(gate_world, 'M0', dirty)
    (gate_world / 'ok/dirty.txt').unlink()
    custom = gate_world / 'custom-gates.json'
    custom.write_text(gates_file.read_text(encoding='utf-8'), encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'a debugging copy of the gates')
    other = gates_runner.run(gate_world, ['G2'], custom, 'm-custom', env={})
    with pytest.raises(ValueError):  # 自定义门禁文件的结果不能当里程碑证据（R2-06）
        gates_runner.record_milestone(gate_world, 'M0', other)
    clean = gates_runner.run(gate_world, ['G2'], gates_file, 'm-clean', env={})
    path = gates_runner.record_milestone(gate_world, 'M0', clean)
    evidence = json.loads(path.read_text(encoding='utf-8'))
    assert evidence['commit'] == git('rev-parse', 'HEAD') and evidence['results'] == {'G2': 'PASS'} and evidence['logs']
    assert evidence['gates_sha256'] == hashlib.sha256(gates_file.read_bytes()).hexdigest()


def test_a_debug_gates_file_cannot_drop_the_live_guard(gate_world):
    """调试用的门禁文件漏写 requires_live，G5 也不能在没有签名授权时启动（PR #7 审核 R3-01）。"""
    debug = json.loads((gate_world / 'quality/gates.json').read_text(encoding='utf-8'))
    for gate in debug['gates']:
        gate.pop('requires_live', None)
    (gate_world / 'debug-gates.json').write_text(json.dumps(debug), encoding='utf-8')
    report = gates_runner.run(gate_world, ['G5'], gate_world / 'debug-gates.json', 'debug-live', env={'TECHVAULT_RUN_LIVE_TESTS': '1'},
                              approvals_report=billable(False))
    assert report['results']['G5'] == 'NOT_RUN' and not (gate_world / 'live-ran').exists()


def test_gate_commands_and_their_digest_come_from_one_read(gate_world):
    """门禁配置在执行器读完之后被换成新版：记下的摘要必须是实际执行的那一版，这次运行也不能算通过（R7-04）。"""
    git = git_repo(gate_world)
    (gate_world / '.gitignore').write_text('reports/runtime/\n__pycache__/\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'gates')
    gates_file = gate_world / 'quality/gates.json'
    old = gates_file.read_bytes()
    newer = json.loads(old)
    newer['gates'][0]['commands'].append([sys.executable, '-c', 'raise SystemExit(9)'])
    updated = []

    class UpdatedAfterFirstRead(type(gates_file)):
        def _after(self, data):
            if not updated:
                updated.append(True)
                Path(gates_file).write_text(json.dumps(newer), encoding='utf-8')
            return data

        def read_bytes(self):
            return self._after(super().read_bytes())

        def read_text(self, *args, **kwargs):
            return self._after(super().read_text(*args, **kwargs))

    report = gates_runner.run(gate_world, ['G2'], UpdatedAfterFirstRead(gates_file), 'updated', env={}, approvals_report=billable(False))
    assert report['gates_sha256'] == hashlib.sha256(old).hexdigest()
    assert report['changed_during_run'] is True and report['ok'] is False


def test_a_truncated_junit_report_fails_its_command_and_the_run_still_reports(gate_world):
    """测试进程写 junit 写到一半就退出：这条命令记 FAIL，后面的门禁照跑，整次运行照样写出报告（R7-06）。"""
    gates_file = gate_world / 'quality/gates.json'
    gates = json.loads(gates_file.read_text(encoding='utf-8'))
    truncate = [sys.executable, '-c', 'import sys; p = next(a[11:] for a in sys.argv if a.startswith("--junitxml=")); '
                'open(p, "w").write("<testsuites><testsuite")', 'pytest']
    gates['gates'].append({'id': 'G8', 'commands': [truncate], 'required_paths': ['ok'], 'requires_live': False})
    gates_file.write_text(json.dumps(gates), encoding='utf-8')
    report = gates_runner.run(gate_world, ['G8', 'G2'], gates_file, 'truncated', env={}, approvals_report=billable(False))
    assert report['results'] == {'G8': 'FAIL', 'G2': 'PASS'}
    assert 'junit' in report['gates']['G8']['reason']
    assert (gate_world / 'reports/runtime/truncated/gates.json').is_file()


def test_merge_tier_and_review_scope_see_both_sides_of_a_rename():
    """git 识别重命名时 --name-only 只给新路径：移出受保护目录的文件会被漏掉（R7-05）。"""
    text = (R / '.claude/skills/merge-pr/SKILL.md').read_text(encoding='utf-8')
    diffs = re.findall(r'`(git diff [^`]*--name-only[^`]*)`', text)
    assert diffs and all('--no-renames' in d for d in diffs), diffs


def test_selecting_no_gates_is_an_error(gate_world):
    """一个门禁都没选中不是“全部通过”（PR #7 审核 R4-06）。"""
    with pytest.raises(ValueError):
        gates_runner.run(gate_world, [], gate_world / 'quality/gates.json', 'none', env={})
    proc = subprocess.run([sys.executable, str(R / 'scripts/run_gates.py'), '--root', str(gate_world), '--gates', ' , '],
                          capture_output=True, text=True)
    assert proc.returncode != 0


def test_a_tree_changed_during_the_run_cannot_become_evidence(gate_world):
    """跑门禁的过程中工作区变了，结果不能当作某个提交的证据（PR #7 审核 R4-04）。"""
    git = git_repo(gate_world)
    (gate_world / '.gitignore').write_text('reports/runtime/\n__pycache__/\n', encoding='utf-8')
    gates = json.loads((gate_world / 'quality/gates.json').read_text(encoding='utf-8'))
    touch = [sys.executable, '-c', 'open("ok/test_ok.py", "a").write("# changed during the run\\n")']
    gates['gates'].append({'id': 'G8', 'commands': [touch], 'required_paths': ['ok'], 'requires_live': False})
    (gate_world / 'quality/gates.json').write_text(json.dumps(gates), encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'world')
    report = gates_runner.run(gate_world, ['G8', 'G2'], gate_world / 'quality/gates.json', 'changing', env={})
    assert report['changed_during_run'] is True and report['ok'] is False  # 跨了两个代码状态，整次运行不算通过（收口复核 C-02）
    with pytest.raises(ValueError):
        gates_runner.record_milestone(gate_world, 'M0', report)
    git('checkout', '-q', '--', 'ok/test_ok.py')
    proc = subprocess.run([sys.executable, str(R / 'scripts/run_gates.py'), '--root', str(gate_world), '--gates', 'G8,G2',
                           '--run-id', 'changing-cli'], capture_output=True, text=True)
    assert proc.returncode != 0, proc.stdout


def test_a_dirty_tree_changed_again_during_the_run_fails(gate_world):
    """从有改动的工作区起跑，运行途中再改，也要发现（R6-05）。"""
    git = git_repo(gate_world)
    (gate_world / '.gitignore').write_text('reports/runtime/\n__pycache__/\n', encoding='utf-8')
    gates = json.loads((gate_world / 'quality/gates.json').read_text(encoding='utf-8'))
    touch = [sys.executable, '-c', 'open("ok/test_ok.py", "a").write("# changed again\\n")']
    gates['gates'].append({'id': 'G8', 'commands': [touch], 'required_paths': ['ok'], 'requires_live': False})
    (gate_world / 'quality/gates.json').write_text(json.dumps(gates), encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'world')
    with (gate_world / 'ok/test_ok.py').open('a', encoding='utf-8') as fh:
        fh.write('# uncommitted before the run\n')
    proc = subprocess.run([sys.executable, str(R / 'scripts/run_gates.py'), '--root', str(gate_world), '--gates', 'G2,G8',
                           '--run-id', 'dirty-twice'], capture_output=True, text=True)
    assert proc.returncode != 0, proc.stdout


def test_review_output_directories_are_unique_per_run():
    """并行跑两份审核时各有各的证据目录（R6-06）。"""
    script = (R / '.claude/skills/codex-review/review.sh').read_text(encoding='utf-8')
    assert re.search(r'out=\$\(mktemp -d "\$repo/reports/runtime/codex-review-', script), 'review.sh 要用 mktemp -d 分配输出目录'


def test_a_run_id_is_used_once(gate_world):
    """同一个运行编号再跑一次会读到上次留下的报告，所以直接拒绝（PR #7 审核 R3-06）。"""
    gates_runner.run(gate_world, ['G2'], gate_world / 'quality/gates.json', 'once', env={})
    with pytest.raises(ValueError):
        gates_runner.run(gate_world, ['G2'], gate_world / 'quality/gates.json', 'once', env={})


def test_established_gates_are_the_ones_with_their_paths_and_no_live_models(gate_world):
    """合并前跑“已建立的门禁”：入口在、不需要真实模型（PR #7 审核 R3-09）。"""
    assert gates_runner.established(gate_world, gate_world / 'quality/gates.json') == ['G2', 'G3', 'G4', 'G7']


def test_ci_runs_every_established_gate():
    """入口建好的门禁必须进 CI：建立 G4、G7、G8 的任务要同时把它们加进 .github/workflows/ci.yml（PR #7 审核 R3-09）。"""
    import yaml

    ci = yaml.safe_load((R / '.github/workflows/ci.yml').read_text(encoding='utf-8'))
    named = set()
    for job in ci['jobs'].values():
        for step in job['steps']:
            for part in re.findall(r'run_gates\.py --gates (\S+)', step.get('run', '')):
                named |= set(part.split(','))
    missing = set(gates_runner.established(R, R / 'quality/gates.json')) - named
    assert not missing, missing


# ---------------------------------------------------------------- Git 不走 SSH（ADR-019）

TRANSPORT = 'ss' + 'h'  # 拆开写：这个文件的内容会出现在钩子检查的命令里


def test_git_cannot_open_the_remote_shell_transport(tmp_path):
    """scp 风格的远端或已配置的远端都会让 git 自己起 SSH；项目环境只放行 https 与本地文件（PR #7 审核 R3-07）。"""
    settings = json.loads((R / '.claude/settings.json').read_text(encoding='utf-8'))
    allowed = settings['env']['GIT_ALLOW_PROTOCOL'].split(':')
    assert TRANSPORT not in allowed and 'https' in allowed and 'file' in allowed
    env = {**os.environ, 'GIT_ALLOW_PROTOCOL': settings['env']['GIT_ALLOW_PROTOCOL'], 'GIT_CONFIG_GLOBAL': os.devnull,
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0'}
    repo = tmp_path / 'r'
    subprocess.run(['git', 'init', '-q', str(repo)], check=True, env=env)
    scp_style = 'git' + '@192.0.2.1:owner/repo.git'
    subprocess.run(['git', '-C', str(repo), 'remote', 'add', 'other', scp_style], check=True, env=env)
    for target in ([scp_style], ['other']):
        proc = subprocess.run(['git', '-C', str(repo), 'ls-remote', *target], capture_output=True, text=True, env=env, timeout=20)
        assert proc.returncode != 0 and f"transport '{TRANSPORT}' not allowed" in proc.stderr, (target, proc.stderr)


# ---------------------------------------------------------------- CI 与代码所有者


def test_ci_runs_the_spec_profiles_before_anything_else():
    """T062：第一步是 docs、reference、design 三档；其余作业等它通过（PR #7 审核 R05）。"""
    import yaml

    ci = yaml.safe_load((R / '.github/workflows/ci.yml').read_text(encoding='utf-8'))
    jobs = ci['jobs']
    runs = [s['run'] for s in jobs['spec']['steps'] if 'run' in s]
    gate_steps = [cmd for cmd in runs if 'scripts/' in cmd]
    assert 'scripts/run_gates.py --gates G0 ' in gate_steps[0] + ' '  # 规格作业里第一个检查就是 G0
    g0 = next(g for g in json.loads((R / 'quality/gates.json').read_text(encoding='utf-8'))['gates'] if g['id'] == 'G0')
    assert [c[-1] for c in g0['commands']] == ['docs', 'reference', 'design']
    for name, job in jobs.items():
        if name not in ('spec', 'authority'):  # 授权核验是独立作业（ADR-026）
            assert 'spec' in ([job['needs']] if isinstance(job.get('needs'), str) else job.get('needs', [])), name


def test_the_authority_check_runs_even_after_earlier_ci_failures():
    """推送前的 main 是否还在第一父链上只在当次推送里核对一次：前面的步骤失败也要照样运行，且不依赖前面建的环境（ADR-026 后续待办）。"""
    import yaml

    ci = yaml.safe_load((R / '.github/workflows/ci.yml').read_text(encoding='utf-8'))
    jobs = ci['jobs']
    # 独立作业、不共用 G0 的时限（R2-01）；在规格作业之后运行（R062），不论它成败、超时，main 推送与 PR 都运行（R3-01、R3-02）
    owners = [name for name, job in jobs.items() if any('scripts/approvals.py' in s.get('run', '') for s in job['steps'])]
    assert owners == ['authority'], owners
    assert jobs['authority'].get('needs') == 'spec', jobs['authority']
    assert jobs['authority'].get('if') == "${{ github.event_name == 'push' || !cancelled() }}", jobs['authority']  # R4-01
    assert all('if' not in s for s in jobs['authority']['steps']), '授权作业的步骤不能再加条件（例如只在 PR 运行）'
    on = ci[True] if True in ci else ci['on']  # YAML 1.1 把 on 读成 True
    assert on['push'] == {'branches': ['main']} and 'pull_request' in on, on  # 每次 main 推送都触发，不加路径过滤（R4-02）
    for name, job in jobs.items():
        if name not in ('spec', 'authority'):
            assert 'authority' in job.get('needs', []), name
    checkout = next(s for s in jobs['authority']['steps'] if s.get('uses', '').startswith('actions/checkout@'))
    assert checkout['with']['fetch-depth'] == 0
    step = next(s for s in jobs['authority']['steps'] if 'scripts/approvals.py' in s.get('run', ''))
    assert step['run'].split()[0] == 'python3'
    # push 时传入推送前的 main，PR 时为空；换成 github.sha 就成了自己核对自己（R1-01）
    assert step['env']['ZC_PREVIOUS_MAIN'] == "${{ github.event_name == 'push' && github.event.before || '' }}", step['env']
    import ast
    tree = ast.parse((R / 'scripts/approvals.py').read_text(encoding='utf-8'))
    imports = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imports |= {node.module.split('.')[0] for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 and node.module != '__future__'}
    assert imports <= set(sys.stdlib_module_names), imports - set(sys.stdlib_module_names)  # 各层级的导入都是标准库，系统 python3 就能跑（R1-02）


def test_codeowners_leave_agent_state_to_the_agent():
    """人掌握的 .ai 文件要所有者审批，代理每轮更新的 .ai/state.json 不要（PR #7 审核 R09）。"""
    owned = [line.split()[0] for line in (R / '.github/CODEOWNERS').read_text(encoding='utf-8').splitlines()
             if line.strip() and not line.startswith('#')]
    assert '/.ai/' not in owned and '/.ai/state.json' not in owned
    assert {'/.ai/approvals.json', '/.ai/approvers', '/.ai/budget.json', '/.ai/checkpoints.json'} <= set(owned)


# ---------------------------------------------------------------- 里程碑检查点


def task(tid, milestone, status='planned', deps=()):
    return {'id': tid, 'milestone': milestone, 'status': status, 'depends_on': list(deps)}


def world(tmp_path, tasks, hard=('M1',), reports=()):
    milestones = [{'id': m, 'checkpoint': 'hard' if m in hard else 'soft', 'gates': ['G0', 'G2']} for m in ('M0', 'M1', 'M2')]
    (tmp_path / '.ai').mkdir()
    (tmp_path / 'tasks').mkdir()
    (tmp_path / 'reports/evidence').mkdir(parents=True)
    (tmp_path / '.ai/checkpoints.json').write_text(json.dumps({'milestones': milestones}), encoding='utf-8')
    (tmp_path / 'tasks/BACKLOG.json').write_text(json.dumps(tasks), encoding='utf-8')
    (tmp_path / 'quality').mkdir()
    (tmp_path / 'quality/gates.json').write_text('{"gates": []}\n', encoding='utf-8')
    for m in reports:
        (tmp_path / f'reports/evidence/milestone-{m}.md').write_text('报告\n', encoding='utf-8')
    return tmp_path


def approvals(approved=(), violations=(), checkpoints=None, digest=None):
    """scripts/approvals.py 核验结果的替身；checkpoints 是核验时读到的里程碑记录，digest 是授权内容的摘要，None 表示不比较。"""
    return SimpleNamespace(mode='configured', violations=list(violations), approved={m: m in approved for m in ('M0', 'M1', 'M2')},
                           checkpoints=checkpoints, digest=digest)


def passed(root):
    """把 root 变成有一个提交的仓库，返回这个提交上全部 PASS 的门禁结果。"""
    if checkpoint.head_commit(root) is None:
        env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        for args in (['init', '-q'], ['add', '-A'],
                     ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'x']):
            subprocess.run(['git', *args], cwd=root, env=env, check=True, capture_output=True)
    shown = subprocess.run(['git', 'show', 'HEAD:quality/gates.json'], cwd=root, capture_output=True)
    digest = hashlib.sha256(shown.stdout).hexdigest() if shown.returncode == 0 else None
    return {'commit': checkpoint.head_commit(root), 'clean': True, 'changed_during_run': False, 'gates_file': 'quality/gates.json',
            'gates_sha256': digest, 'results': {'G0': 'PASS', 'G2': 'PASS'}}


def test_only_tasks_of_the_current_milestone_with_done_dependencies_are_allowed(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T2', 'M0', deps=['T1']), task('T3', 'M0', deps=['T2']),
                            task('T4', 'M1', deps=['T1'])])
    out = checkpoint.evaluate(root, None, approvals())
    assert (out['decision'], out['current_milestone'], out['allowed_tasks']) == ('continue', 'M0', ['T2'])


def test_a_finished_milestone_still_needs_gates_and_a_report(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1')])
    out = checkpoint.evaluate(root, None, approvals())
    assert out['current_milestone'] == 'M0' and out['decision'] == 'continue'
    assert out['milestones'][0]['gates'] == {'G0': 'NOT_RUN', 'G2': 'NOT_RUN'} and '门禁' in out['reason'] and '里程碑报告' in out['reason']


def test_gate_results_from_another_commit_do_not_count(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1')], reports=['M0'])
    out = checkpoint.evaluate(root, {'commit': None, 'results': {'G0': 'PASS', 'G2': 'PASS'}}, approvals())
    assert out['current_milestone'] == 'M0' and not out['milestones'][0]['gates_passed']  # 不是 git 仓库，无从对上提交
    passed(root)
    out = checkpoint.evaluate(root, {'commit': 'someothercommit', 'results': {'G0': 'PASS', 'G2': 'PASS'}}, approvals())
    assert out['current_milestone'] == 'M0' and not out['milestones'][0]['gates_passed']


def test_soft_checkpoint_opens_the_next_milestone(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', deps=['T1'])], reports=['M0'])
    out = checkpoint.evaluate(root, passed(root), approvals())
    assert (out['current_milestone'], out['allowed_tasks']) == ('M1', ['T4'])


def approve_in_file(root, milestone, at='2026-12-01T09:30:00Z', by='owner', commit=None):
    """人在检查点文件里填上批准并提交（签名由 approvals 的替身代表）。approved_commit 默认是人批准时看到的代码（HEAD）。"""
    git = git_repo_existing(root)
    cp = json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))
    for m in cp['milestones']:
        if m['id'] == milestone:
            m.update(approved_at=at, approved_by=by, approved_commit=commit or git('rev-parse', 'HEAD'))
    (root / '.ai/checkpoints.json').write_text(json.dumps(cp), encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', f'owner approves {milestone}')


def test_hard_checkpoint_stops_until_a_valid_approval(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    out = checkpoint.evaluate(root, passed(root), approvals())
    assert (out['decision'], out['current_milestone'], out['allowed_tasks']) == ('stop', 'M1', [])
    out = checkpoint.evaluate(root, passed(root), approvals(approved=['M1']))  # 替身说已签名，文件里却没有批准
    assert (out['decision'], out['current_milestone']) == ('stop', 'M1')
    approve_in_file(root, 'M1')
    out = checkpoint.evaluate(root, passed(root), approvals(approved=['M1']))
    assert (out['decision'], out['current_milestone'], out['allowed_tasks']) == ('continue', 'M2', ['T5'])


def test_authority_violations_stop_everything(tmp_path):
    root = world(tmp_path, [task('T1', 'M0')])
    out = checkpoint.evaluate(root, None, approvals(violations=['代理填了批准']))
    assert out['decision'] == 'stop' and out['allowed_tasks'] == []


def test_nothing_startable_is_a_stop_not_a_loop(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'blocked'), task('T2', 'M0', deps=['T1'])])
    out = checkpoint.evaluate(root, None, approvals())
    assert out['decision'] == 'stop' and out['allowed_tasks'] == []


def test_all_milestones_exited_is_done(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T2', 'M1', 'done'), task('T3', 'M2', 'done')], reports=['M0', 'M1', 'M2'])
    passed(root)
    approve_in_file(root, 'M1')
    out = checkpoint.evaluate(root, passed(root), approvals(approved=['M1']))
    assert out['decision'] == 'done'


def git_repo_existing(root):
    env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}

    def git(*args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=root, env=env,
                              check=True, capture_output=True, text=True).stdout.strip()
    return git


def git_repo(root):
    env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}

    def git(*args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=root, env=env,
                              check=True, capture_output=True, text=True).stdout.strip()
    git('init', '-q')
    return git


def record_gates(root, milestone, commit, results=None, gates_sha256=None):
    shown = subprocess.run(['git', 'show', f'{commit}:quality/gates.json'], cwd=root, capture_output=True)
    digest = gates_sha256 or (hashlib.sha256(shown.stdout).hexdigest() if shown.returncode == 0 else 'none')
    path = root / f'reports/evidence/milestone-{milestone}.gates.json'
    path.write_text(json.dumps({'milestone': milestone, 'commit': commit, 'gates_sha256': digest,
                                'results': results or {'G0': 'PASS', 'G2': 'PASS'}}), encoding='utf-8')


def run_checkpoint_cli(root):
    return subprocess.run([sys.executable, str(R / 'scripts/checkpoint.py'), '--root', str(root)], capture_output=True, text=True)


def test_cli_stops_at_an_unapproved_hard_checkpoint_from_recorded_evidence(tmp_path):
    """不传 --gates-result 的实际入口，也要靠入库的里程碑门禁证据认出 M0 已出关、M1 停在硬检查点（PR #7 审核 R03）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'milestones closed')
    head = git('rev-parse', 'HEAD')
    record_gates(root, 'M0', head)
    record_gates(root, 'M1', head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gate evidence')
    proc = run_checkpoint_cli(root)
    out = json.loads(proc.stdout)
    assert proc.returncode == checkpoint.STOP and out['current_milestone'] == 'M1', (proc.returncode, out.get('reason'))


def test_recorded_evidence_must_pass_and_come_from_this_history(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', deps=['T1'])], reports=['M0'])
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'm0 closed')
    record_gates(root, 'M0', '0' * 40)  # 不在历史里的提交
    out = checkpoint.evaluate(root, None, approvals())
    assert out['current_milestone'] == 'M0'
    record_gates(root, 'M0', git('rev-parse', 'HEAD'), {'G0': 'PASS', 'G2': 'NOT_RUN'})
    out = checkpoint.evaluate(root, None, approvals())
    assert out['current_milestone'] == 'M0'
    record_gates(root, 'M0', git('rev-parse', 'HEAD'))
    out = checkpoint.evaluate(root, None, approvals())
    assert (out['current_milestone'], out['allowed_tasks']) == ('M1', ['T4'])


def closed_m0(tmp_path):
    """M0 任务完成、报告与证据都在、出关于受测提交的仓库。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', deps=['T1'])], reports=['M0'])
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'm0 closed')
    record_gates(root, 'M0', git('rev-parse', 'HEAD'))
    git('add', '-A')
    git('commit', '-q', '-m', 'record M0 gates')
    return root, git


def test_a_current_failure_is_not_hidden_by_an_older_pass(tmp_path):
    """当前提交的 FAIL 不能被历史证据里的 PASS 盖过（PR #7 审核 R2-02）。"""
    root, git = closed_m0(tmp_path)
    assert checkpoint.evaluate(root, None, approvals())['current_milestone'] == 'M1'
    failing = {**passed(root), 'results': {'G0': 'PASS', 'G2': 'FAIL'}}
    assert checkpoint.evaluate(root, failing, approvals())['current_milestone'] == 'M0'


def test_gate_results_from_a_dirty_tree_are_ignored(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', deps=['T1'])], reports=['M0'])
    result = passed(root)
    assert checkpoint.evaluate(root, result, approvals())['current_milestone'] == 'M1'
    assert checkpoint.evaluate(root, {**result, 'clean': False}, approvals())['current_milestone'] == 'M0'
    assert checkpoint.evaluate(root, {**result, 'changed_during_run': True}, approvals())['current_milestone'] == 'M0'


def test_evidence_counts_only_if_the_tested_code_is_what_closed(tmp_path):
    """证据记下之后又改了代码才写报告，出关的就不是受测的那份代码（PR #7 审核 R2-02）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', deps=['T1'])])
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'm0 tasks done')
    record_gates(root, 'M0', git('rev-parse', 'HEAD'))
    (root / 'src.py').write_text('changed = True\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'code changes after the gate run')
    (root / 'reports/evidence/milestone-M0.md').write_text('报告\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'm0 report')
    assert checkpoint.evaluate(root, None, approvals())['current_milestone'] == 'M0'


def test_evidence_must_match_the_gates_file_of_its_commit(tmp_path):
    """用别的门禁文件跑出来的证据不算（PR #7 审核 R2-06）。"""
    root, git = closed_m0(tmp_path)
    record_gates(root, 'M0', git('rev-parse', 'HEAD~1'), gates_sha256='0' * 64)
    git('add', '-A')
    git('commit', '-q', '-m', 'evidence from another gates file')
    assert checkpoint.evaluate(root, None, approvals())['current_milestone'] == 'M0'


def test_gate_results_from_a_debug_gates_file_are_ignored(tmp_path):
    """--gates-result 也要来自被测提交自己的 quality/gates.json（PR #7 审核 R3-02）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', deps=['T1'])], reports=['M0'])
    result = passed(root)
    assert checkpoint.evaluate(root, result, approvals())['current_milestone'] == 'M1'
    assert checkpoint.evaluate(root, {**result, 'gates_file': 'debug.json'}, approvals())['current_milestone'] == 'M0'
    assert checkpoint.evaluate(root, {**result, 'gates_sha256': '0' * 64}, approvals())['current_milestone'] == 'M0'


def hard_m1(tmp_path, change_code_before_approval):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'm0 and m1 closed')
    head = git('rev-parse', 'HEAD')
    record_gates(root, 'M0', head)
    record_gates(root, 'M1', head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gates')
    if change_code_before_approval:  # 人验收时要求修改，代理改了代码却没有重跑门禁
        (root / 'src.py').write_text('fixed = True\n', encoding='utf-8')
        git('add', '-A')
        git('commit', '-q', '-m', 'fix requested at the checkpoint')
    approve_in_file(root, 'M1')
    return root


@pytest.mark.parametrize('changed,want', [(False, 'M2'), (True, 'M1')])
def test_a_hard_approval_covers_only_the_tested_code(tmp_path, changed, want):
    """受测提交到人批准之间改了产品代码，旧的门禁证据不能让硬检查点出关（PR #7 审核 R3-03）。"""
    root = hard_m1(tmp_path, changed)
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == want


def test_an_approval_does_not_carry_over_to_code_changed_after_it(tmp_path):
    """先批准、再改代码并重跑门禁：新证据不能沿用旧的批准（PR #7 审核 R4-01）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M2'
    (root / 'src.py').write_text('changed after approval\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'code change after the approval')
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    git('add', '-A')
    git('commit', '-q', '-m', 'fresh gate run')
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M1'


def test_rework_at_a_hard_checkpoint_can_be_approved_again(tmp_path):
    """人在硬检查点要求返工：改代码、重跑门禁、更新报告之后，旧批准无效，重新签名批准后能出关（收口复核 C-01）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    (root / 'src.py').write_text('rework requested by the owner\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'rework')
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    (root / 'reports/evidence/milestone-M1.md').write_text('报告（返工后）\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'fresh gates and updated report')
    out = checkpoint.evaluate(root, None, approvals(approved=['M1']))
    assert out['current_milestone'] == 'M1'  # 旧批准不算
    # 门禁证据与新版报告一致，缺的只是人的新签名：停下等人，而不是要求重跑门禁（R6-01）
    assert out['decision'] == 'stop' and out['allowed_tasks'] == [] and out['milestones'][1]['gates_passed'], out['reason']
    proc = run_checkpoint_cli(root)
    assert proc.returncode == checkpoint.STOP
    approve_in_file(root, 'M1', at='2026-12-02T10:00:00Z')
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M2'


def test_an_approval_merged_onto_changed_code_covers_only_the_commit_it_names(tmp_path):
    """人在分支上批准受测代码 A，批准合进来时目标分支已有产品改动 B：出关的是 A；对合并结果重跑门禁后，
    要等人对新版重新签名（R6-02、R7-01，ADR-021）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    git = git_repo(root)
    git('checkout', '-q', '-b', 'main')
    git('add', '-A')
    git('commit', '-q', '-m', 'm0 and m1 closed')
    head = git('rev-parse', 'HEAD')
    record_gates(root, 'M0', head)
    record_gates(root, 'M1', head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gates')
    git('checkout', '-q', '-b', 'approval')
    approve_in_file(root, 'M1')
    git('checkout', '-q', 'main')
    (root / 'src.py').write_text('product change B\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'product change lands first')
    git('merge', '-q', '--no-ff', '-m', 'merge the approval', 'approval')
    # 批准写明的是 A，门禁证据也是 A：M1 以 A 出关；B 是之后的工作，由后面里程碑的门禁覆盖（ADR-021）
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M2'
    # 按返工流程对合并结果重跑门禁、更新报告：批准写明的是 A，不是 B，要等人对 B 重新签名（R7-01）
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    (root / 'reports/evidence/milestone-M1.md').write_text('报告（含 B）\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'fresh gates and report for B')
    out = checkpoint.evaluate(root, None, approvals(approved=['M1']))
    assert (out['decision'], out['current_milestone']) == ('stop', 'M1') and out['milestones'][1]['approval_stale'], out['reason']
    approve_in_file(root, 'M1', at='2026-12-02T10:00:00Z')
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M2'


def test_an_approval_merged_without_other_changes_is_accepted(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    git = git_repo(root)
    git('checkout', '-q', '-b', 'main')
    git('add', '-A')
    git('commit', '-q', '-m', 'closed')
    head = git('rev-parse', 'HEAD')
    record_gates(root, 'M0', head)
    record_gates(root, 'M1', head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gates')
    git('checkout', '-q', '-b', 'approval')
    approve_in_file(root, 'M1')
    git('checkout', '-q', 'main')
    git('merge', '-q', '--no-ff', '-m', 'merge the approval', 'approval')
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M2'


def test_an_approval_signed_again_on_new_code_survives_merging_the_old_branch(tmp_path):
    """人在 A 上签过批准，返工后又在 B 上亲自签了同一个批准；之后把 A 的旧分支合回来，B 的批准仍然有效（C-04）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    git = git_repo(root)
    git('checkout', '-q', '-b', 'main')
    git('add', '-A')
    git('commit', '-q', '-m', 'closed')
    head = git('rev-parse', 'HEAD')
    record_gates(root, 'M0', head)
    record_gates(root, 'M1', head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gates')
    git('checkout', '-q', '-b', 'approval-a')
    approve_in_file(root, 'M1')
    git('checkout', '-q', 'main')
    (root / 'src.py').write_text('rework B\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'rework B')
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    (root / 'reports/evidence/milestone-M1.md').write_text('报告（B）\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'gates and report for B')
    approve_in_file(root, 'M1')  # 同一个批准，人在 B 上亲自签（相当于 cherry-pick -S）
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M2'
    git('merge', '-q', '--no-ff', '-X', 'ours', '-m', 'merge the old approval branch', 'approval-a')
    out = checkpoint.evaluate(root, None, approvals(approved=['M1']))
    assert out['current_milestone'] == 'M2', out['reason']


def test_a_merged_approval_record_is_traced_to_the_branch_it_came_from(tmp_path):
    """两条分支上批准时间相同、批准人不同；合并保留 B 的代码、采用 A 那边的批准记录：签名来源是 A，B 仍要重新签名（R1-01）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    git = git_repo(root)
    git('checkout', '-q', '-b', 'main')
    git('add', '-A')
    git('commit', '-q', '-m', 'closed')
    head = git('rev-parse', 'HEAD')
    record_gates(root, 'M0', head)
    record_gates(root, 'M1', head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gates')
    git('checkout', '-q', '-b', 'approval-a')
    approve_in_file(root, 'M1', by='alice')  # alice 批准的是 A
    git('checkout', '-q', 'main')
    (root / 'src.py').write_text('rework B\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'rework B')
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    (root / 'reports/evidence/milestone-M1.md').write_text('报告（B）\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'gates and report for B')
    approve_in_file(root, 'M1', by='bob')  # bob 在同一时间批准 B
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'merge', '-q', '--no-ff', '--no-commit',
                    'approval-a'], cwd=root, capture_output=True,
                   env={**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'})
    git('checkout', '--theirs', '.ai/checkpoints.json')  # 合并采用 A 那边的批准记录（alice）
    git('add', '-A')
    git('commit', '-q', '-m', 'merge keeps B code with the approval record of A')
    out = checkpoint.evaluate(root, None, approvals(approved=['M1']))
    assert (out['decision'], out['current_milestone']) == ('stop', 'M1') and out['milestones'][1]['approval_stale'], out['reason']


def test_editing_other_fields_of_an_approved_milestone_does_not_approve_new_code(tmp_path):
    """人批准了 A；返工后的 B 重跑了门禁、更新了报告；人只签名修正这个里程碑的标题：B 仍要等人批准（R2-01）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    (root / 'src.py').write_text('rework B\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'rework B')
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    (root / 'reports/evidence/milestone-M1.md').write_text('报告（B）\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'gates and report for B')
    cp = json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))
    cp['milestones'][1]['title'] = '最小闭环（改了措辞）'
    (root / '.ai/checkpoints.json').write_text(json.dumps(cp), encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'owner edits the milestone title')
    out = checkpoint.evaluate(root, None, approvals(approved=['M1']))
    assert (out['decision'], out['current_milestone']) == ('stop', 'M1') and out['milestones'][1]['approval_stale'], out['reason']
    assert out['milestones'][1]['tested_commit'] in out['reason']  # 停下时告诉人 approved_commit 该填哪个提交


def test_the_checkpoint_uses_the_records_the_signature_check_read(tmp_path):
    """签名核验读完检查点文件之后，工作区里的批准又被改了（还没签名）：不能把旧的核验结果配上新的记录（R3-01）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    (root / 'src.py').write_text('rework B\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'rework B')
    record_gates(root, 'M1', git('rev-parse', 'HEAD'))
    git('add', '-A')
    git('commit', '-q', '-m', 'gates for B')
    verified = json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))['milestones']  # 批准写的仍是 A
    cp = json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))
    cp['milestones'][1]['approved_commit'] = git('rev-parse', 'HEAD')  # 核验之后才改成 B，没有签名
    (root / '.ai/checkpoints.json').write_text(json.dumps(cp), encoding='utf-8')
    out = checkpoint.evaluate(root, None, approvals(approved=['M1'], checkpoints=verified))
    assert (out['decision'], out['allowed_tasks']) == ('stop', []) and '又变了' in out['reason'], out['reason']


def test_a_change_while_the_checkpoint_runs_is_a_stop(tmp_path, monkeypatch):
    """核对证据期间，工作区合入了人签名撤回 M1 的批准：返回之前再读一次，发现变了就停下（R4-02）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['decision'] == 'continue'
    original = checkpoint.recorded_results

    def withdrawn_meanwhile(root_, m, head):
        cp = json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))
        cp['milestones'][1].update(approved_at=None, approved_by=None, approved_commit=None)
        (root / '.ai/checkpoints.json').write_text(json.dumps(cp), encoding='utf-8')
        return original(root_, m, head)
    monkeypatch.setattr(checkpoint, 'recorded_results', withdrawn_meanwhile)
    out = checkpoint.evaluate(root, None, approvals(approved=['M1']))
    assert (out['decision'], out['allowed_tasks']) == ('stop', []), out['reason']


def test_any_authority_change_while_the_checkpoint_runs_is_a_stop(tmp_path, monkeypatch):
    """核对证据期间工作区里多了一份没提交的预算改动：HEAD 与里程碑记录都没变，也要停下重跑（R5-03）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    digest = checkpoint.load_approvals_module().authority_digest(root)
    assert digest and checkpoint.evaluate(root, None, approvals(approved=['M1'], digest=digest))['decision'] == 'continue'
    original = checkpoint.recorded_results

    def budget_changed_meanwhile(root_, m, head):
        (root / '.ai/budget.json').write_text('{"max_iterations_per_session": 400}', encoding='utf-8')
        return original(root_, m, head)
    monkeypatch.setattr(checkpoint, 'recorded_results', budget_changed_meanwhile)
    out = checkpoint.evaluate(root, None, approvals(approved=['M1'], digest=digest))
    assert (out['decision'], out['allowed_tasks']) == ('stop', []), out['reason']


def test_main_moving_while_the_checkpoint_runs_is_a_stop(tmp_path, monkeypatch):
    """核验时选定的 main 在检查点运行期间被抓取更新（例如合入了撤回批准）：返回之前再比一次，变了就停下（ADR-026 第 1 轮 R1-02）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    stub = approvals(approved=['M1'])
    stub.main_ref, stub.main_sha = checkpoint.load_approvals_module().Git(root).main_line()  # 这里还没有 origin/main
    assert checkpoint.evaluate(root, None, stub)['decision'] == 'continue'
    newer = git('commit-tree', 'HEAD^{tree}', '-p', 'HEAD', '-m', 'owner withdraws on main')
    original = checkpoint.recorded_results

    def main_moved_meanwhile(root_, m, head):
        git('update-ref', 'refs/remotes/origin/main', newer)  # 一次抓取新建了优先级更高的 origin/main（R2-02）
        return original(root_, m, head)
    monkeypatch.setattr(checkpoint, 'recorded_results', main_moved_meanwhile)
    out = checkpoint.evaluate(root, None, stub)
    assert (out['decision'], out['allowed_tasks']) == ('stop', []), out['reason']


def test_an_existing_origin_main_advancing_while_the_checkpoint_runs_is_a_stop(tmp_path, monkeypatch):
    """已经有 origin/main，检查点运行期间一次普通抓取只让它前进（引用名不变、提交号变了）：也要停下（R4-02）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    git('update-ref', 'refs/remotes/origin/main', git('rev-parse', 'HEAD'))
    stub = approvals(approved=['M1'])
    stub.main_ref, stub.main_sha = checkpoint.load_approvals_module().Git(root).main_line()
    assert stub.main_ref == 'refs/remotes/origin/main' and checkpoint.evaluate(root, None, stub)['decision'] == 'continue'
    newer = git('commit-tree', 'HEAD^{tree}', '-p', 'HEAD', '-m', 'owner withdraws on main')
    original = checkpoint.recorded_results

    def main_advanced_meanwhile(root_, m, head):
        git('update-ref', 'refs/remotes/origin/main', newer)
        return original(root_, m, head)
    monkeypatch.setattr(checkpoint, 'recorded_results', main_advanced_meanwhile)
    out = checkpoint.evaluate(root, None, stub)
    assert (out['decision'], out['allowed_tasks']) == ('stop', []), out['reason']


def test_authority_violations_stop_before_reading_the_records(tmp_path):
    """签名核验已经判违规时，不再遍历可能损坏的里程碑记录（R4-02）。"""
    root = world(tmp_path, [task('T1', 'M0')])
    (root / '.ai/checkpoints.json').write_text('{"milestones": [1]}', encoding='utf-8')
    out = checkpoint.evaluate(root, None, approvals(violations=['授权内容无法解析']))
    assert (out['decision'], out['allowed_tasks']) == ('stop', [])


def test_an_approval_without_the_commit_it_approves_does_not_count(tmp_path):
    """批准没写明 approved_commit，或写的提交不存在：都不算覆盖受测代码（ADR-021）。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    for commit in (None, 'f' * 40, git('rev-parse', 'HEAD^{tree}')):  # 树对象不是提交（R3-05）
        cp = json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))
        cp['milestones'][1]['approved_commit'] = commit
        (root / '.ai/checkpoints.json').write_text(json.dumps(cp), encoding='utf-8')
        git('add', '-A')
        git('commit', '-q', '-m', f'approved_commit {commit}')
        assert checkpoint.evaluate(root, None, approvals(approved=['M1']))['current_milestone'] == 'M1', commit


def test_the_release_candidate_must_be_the_current_code(tmp_path):
    """最后一个里程碑出关后又合进产品改动：没有后续里程碑覆盖它，不能报告全部完成（R3-03）。"""
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T2', 'M1', 'done'), task('T3', 'M2', 'done')], hard=(),
                 reports=['M0', 'M1', 'M2'])
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'all closed')
    head = git('rev-parse', 'HEAD')
    for m in ('M0', 'M1', 'M2'):
        record_gates(root, m, head)
    git('add', '-A')
    git('commit', '-q', '-m', 'record gates')
    assert checkpoint.evaluate(root, None, approvals())['decision'] == 'done'
    (root / 'src.py').write_text('change after the release candidate\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'product change after the release candidate')
    out = checkpoint.evaluate(root, None, approvals())
    assert (out['decision'], out['current_milestone']) == ('continue', 'M2') and '当前提交' in out['reason'], out['reason']
    (root / 'reports/evidence/milestone-M2.md').write_text('报告（含之后的改动）\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'updated release report')
    assert checkpoint.evaluate(root, passed(root), approvals())['decision'] == 'done'  # 更新报告、在当前提交上重跑门禁之后


def test_current_results_do_not_reopen_a_finished_milestone(tmp_path):
    """出关之后接着开发，当前提交的门禁结果不再套到已出关的里程碑上。"""
    root = hard_m1(tmp_path, change_code_before_approval=False)
    git = git_repo_existing(root)
    (root / 'next.py').write_text('m2 work\n', encoding='utf-8')
    git('add', '-A')
    git('commit', '-q', '-m', 'm2 work')
    failing = {**passed(root), 'results': {'G0': 'PASS', 'G2': 'FAIL'}}
    assert checkpoint.evaluate(root, failing, approvals(approved=['M1']))['current_milestone'] == 'M2'


def test_exit_codes_tell_a_driver_what_to_do():
    assert (checkpoint.CONTINUE, checkpoint.STOP, checkpoint.DONE, checkpoint.ERROR) == (0, 2, 3, 1)


# ---------------------------------------------------------------- SSH 私钥护栏（ADR-019）

SSH_HOOK = R / '.claude/hooks/protect_ssh.py'
# 假的 SSH 配置：仓库里不写真实的主机别名与私钥文件名，钩子运行时从配置读取
FAKE_SSH_CONFIG = 'Host *\n    ServerAliveInterval 30\nHost backup-box bb2\n    HostName 192.0.2.10\n    IdentityFile ~/.ssh/id_fakekey9\n'


@pytest.fixture(scope='module')
def ssh_config(tmp_path_factory):
    path = tmp_path_factory.mktemp('ssh') / 'config'
    path.write_text(FAKE_SSH_CONFIG, encoding='utf-8')
    return path


def run_hook(event, config) -> subprocess.CompletedProcess:
    payload = event if isinstance(event, str) else json.dumps(event)
    env = {**os.environ, 'ZC_SSH_CONFIG': str(config)}
    return subprocess.run([sys.executable, '-I', str(SSH_HOOK)], input=payload, capture_output=True, text=True, env=env)


@pytest.mark.parametrize('command', [
    'cat ~/.ssh/id_fakekey9',
    'ls -la $HOME/.ssh',
    'sudo cat /home/ai/.ssh/config',
    'python3 -c "print(open(\'/home/ai/.ssh/known_hosts\').read())"',
    'ssh backup-box uptime',
    'ssh -V',
    'cd /tmp && scp file host:/tmp',
    'echo hi | sftp user@host',
    'rsync -e ssh -a . host:/srv',
    'git clone ssh://git@example.com/repo.git',
    'GIT_SSH_COMMAND="ssh -i key" git fetch',
    'git -c core.sshCommand=x fetch',
    'ssh-add -l',
    'ping bb2',
    'cp /tmp/id_fakekey9 .',
])
def test_ssh_hook_blocks_access_to_the_key_and_ssh_connections(command, ssh_config):
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': command}}, ssh_config)
    assert proc.returncode == 2 and 'protect-ssh' in proc.stderr, command


@pytest.mark.parametrize('command', [
    'rsync -a . deploy@host:/srv/app',
    'rsync -av build/ host:backup/',
    'cd out && rsync -a ./ user@192.0.2.7:/tmp/x',
])
def test_ssh_hook_blocks_rsync_to_a_remote_host(command, ssh_config):
    """rsync 的远程操作数默认走 SSH（PR #7 审核 R4-05）。"""
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': command}}, ssh_config)
    assert proc.returncode == 2, command


@pytest.mark.parametrize('command', [
    'rsync -a . [2001:db8::1]:/srv/app',
    'rsync -a . user@[2001:db8::7]:backup/',
])
def test_ssh_hook_blocks_rsync_to_an_ipv6_host(command, ssh_config):
    """方括号里的 IPv6 主机同样默认走 SSH（收口复核 C-03）。"""
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': command}}, ssh_config)
    assert proc.returncode == 2, command


@pytest.mark.parametrize('command', [
    'rsync -a build/ dist/',
    'rsync -a ./src/ /tmp/copy/',
    'rsync -a host::module/path /tmp/copy/',          # rsync 守护进程，不走 SSH（收口复核 C-03）
    'rsync -a rsync://host/module/ /tmp/copy/',
])
def test_ssh_hook_allows_local_rsync(command, ssh_config):
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': command}}, ssh_config)
    assert proc.returncode == 0, (command, proc.stderr)


@pytest.mark.parametrize('command', [
    'git push -u origin HEAD',
    'ssh-keygen -q -t ed25519 -N "" -f /tmp/k',
    'git -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=/tmp/a verify-commit HEAD',
    'apt-get install -y openssh-client',
    'grep -n sshd_config docs/README.md',
    'uv run --frozen python -m pytest tests/security -q',
    'echo backup-boxes are fine',
])
def test_ssh_hook_lets_ordinary_work_through(command, ssh_config):
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': command}}, ssh_config)
    assert proc.returncode == 0, (command, proc.stderr)


@pytest.mark.parametrize('tool,tool_input,blocked', [
    ('Read', {'file_path': '/home/ai/.ssh/id_fakekey9'}, True),
    ('Edit', {'file_path': '/home/ai/.ssh/config', 'old_string': 'a', 'new_string': 'b'}, True),
    ('Grep', {'pattern': 'Host', 'path': '/home/ai/.ssh'}, True),
    ('Glob', {'pattern': '**/id_fakekey9'}, True),
    ('Read', {'file_path': '/home/ai/dev/aizc/goal.md'}, False),
    ('Edit', {'file_path': '/home/ai/dev/aizc/docs/40_AUTONOMOUS_DEV_VM.md', 'old_string': 'x', 'new_string': '写到 .ssh 的说明'}, False),
])
def test_ssh_hook_checks_paths_of_file_tools_not_their_text(tool, tool_input, blocked, ssh_config):
    proc = run_hook({'tool_name': tool, 'tool_input': tool_input}, ssh_config)
    assert proc.returncode == (2 if blocked else 0), (tool, tool_input, proc.stderr)


def test_ssh_hook_works_without_an_ssh_config(tmp_path):
    missing = tmp_path / 'none'
    assert run_hook({'tool_name': 'Bash', 'tool_input': {'command': 'ls ~/.ssh'}}, missing).returncode == 2
    assert run_hook({'tool_name': 'Bash', 'tool_input': {'command': 'git status'}}, missing).returncode == 0


def test_ssh_hook_is_registered_for_every_tool():
    """未知工具的检查只有在钩子收到所有工具事件时才有意义（PR #7 审核 R2-08）。"""
    settings = json.loads((R / '.claude/settings.json').read_text(encoding='utf-8'))
    entries = [e for e in settings['hooks']['PreToolUse'] if any('protect_ssh.py' in h['command'] for h in e['hooks'])]
    assert entries and all(e.get('matcher', '*') in ('*', '') for e in entries), entries


def test_ssh_hook_fails_closed_on_unreadable_input(ssh_config):
    assert run_hook('不是 JSON', ssh_config).returncode == 2


@pytest.mark.parametrize('command', [
    '/usr/bin/ssh host uptime',
    '"/usr/bin/scp" file host:/tmp',
    'env LANG=C /usr/bin/sftp host',
    'cd /tmp; ./ssh host',
])
def test_ssh_hook_blocks_clients_called_by_path(command, ssh_config):
    """用绝对或相对路径调用 SSH 客户端也要拦（PR #7 审核 R10）。"""
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': command}}, ssh_config)
    assert proc.returncode == 2, command


def test_ssh_hook_still_allows_keygen_by_path(ssh_config):
    proc = run_hook({'tool_name': 'Bash', 'tool_input': {'command': '/usr/bin/ssh-keygen -lf /tmp/k.pub'}}, ssh_config)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize('event', [
    {},
    {'tool_name': 'Bash'},
    {'tool_name': 'Bash', 'tool_input': {}},
    {'tool_name': 'Bash', 'tool_input': {'command': ['ls']}},
    {'tool_name': 'Read', 'tool_input': {}},
    {'tool_name': 'Read', 'tool_input': {'file_path': 5}},
    {'tool_name': 'Grep', 'tool_input': {'path': '/tmp'}},
    {'tool_name': 'SomeNewTool', 'tool_input': {'target': '/home/ai/.ssh/config'}},
])
def test_ssh_hook_fails_closed_on_events_it_cannot_inspect(event, ssh_config):
    """缺字段、字段类型不对、不认识的工具里带受保护路径，都按拒绝处理（PR #7 审核 R11）。"""
    assert run_hook(event, ssh_config).returncode == 2, event


# ---------------------------------------------------------------- 外部驱动与会话上下文（ADR-027）

drive = load('drive')
DRIVE_BUDGET = {'max_iterations_per_session': 40, 'max_wall_clock_hours': 6, 'max_same_root_cause_attempts': 3,
                'max_consecutive_no_progress_rounds': 3, 'max_parallel_writers': 2, 'extra_billable_api_budget': 0}


def drive_repo(tmp_path, **budget):
    root = tmp_path / 'repo'
    (root / '.ai').mkdir(parents=True)
    (root / '.ai/state.json').write_text('{"current_task": "T018", "last_verified_commit": "c0", "iteration": 1}\n', encoding='utf-8')
    (root / '.ai/budget.json').write_text(json.dumps({**DRIVE_BUDGET, **budget}) + '\n', encoding='utf-8')
    git = git_repo(root)
    git('add', '-A')
    git('commit', '-q', '-m', 'state')
    return root, git


def write_state(root, **fields):
    state = json.loads((root / '.ai/state.json').read_text(encoding='utf-8'))
    (root / '.ai/state.json').write_text(json.dumps({**state, **fields}), encoding='utf-8')


def ran(code, stdout='', stderr='', stopped=None, reaped=True):
    return {'exit_code': code, 'stdout': stdout, 'stderr': stderr, 'stopped': stopped, 'reaped': reaped}


def cp(decision, code=None, digest='d', reaped=True):
    """检查点的一次结果：输出这个结论，退出码默认与结论一致。"""
    out = json.dumps({'decision': decision, 'reason': f'{decision} 的原因', 'approved_commit': 'abc', 'authority_digest': digest})
    return ran(drive.DECISIONS[decision] if code is None else code, out, reaped=reaped)


def checkpoints(*results):
    it = iter(results)
    return lambda root, timeout, stop_requested, prefix: next(it)


ALWAYS = checkpoints(*[cp('continue')] * 50)


def file_budget(root, digest):
    """单元测试里不核验签名：直接读工作区的预算文件。绑定检查点摘要另有用例。"""
    return drive.parse_budget(json.loads((root / '.ai/budget.json').read_text(encoding='utf-8')))


class FakeClock:
    def __init__(self):
        self.t, self.waits = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.t += seconds


class FakeSession:
    """每一步是 (退出码, subtype, 是否有进展)；有进展就提交一次并推进 last_verified_commit。cost 是每轮花掉的假时钟秒数。"""
    def __init__(self, root, git, steps, clock=None, cost=0.0, during=None):
        self.root, self.git, self.steps, self.clock, self.cost, self.during = root, git, iter(steps), clock, cost, during
        self.calls = []

    def __call__(self, root, timeout_s, max_turns, prefix, stop_requested):
        self.calls.append({'timeout': timeout_s, 'max_turns': max_turns, 'stop': stop_requested()})
        code, subtype, progress = next(self.steps)
        write_state(self.root, iteration=len(self.calls) + 1)  # 例行的状态更新不算进展（R2-02）
        if progress:
            write_state(self.root, last_verified_commit=f'c{len(self.calls)}')
            self.git('add', '-A')
            self.git('commit', '-q', '-m', f'progress {len(self.calls)}')
        if self.during:
            self.during(len(self.calls))
        if self.clock:
            self.clock.t += self.cost
        return {'exit_code': code, 'timed_out': code == 124, 'reaped': True, 'stopped': None, 'subtype': subtype}


def run_drive(root, session, checkpoint=ALWAYS, clock=None, budget=file_budget, **opts):
    clock = clock or FakeClock()
    return drive.drive(root, drive.Options(backoff_s=opts.pop('backoff_s', 1), **opts), root.parent / 'log',
                       checkpoint=checkpoint, session=session, budget=budget, clock=clock, sleep=clock.sleep)


def stop_json(root):
    return json.loads((root.parent / 'log/stop.json').read_text(encoding='utf-8'))


def test_drive_stops_at_a_checkpoint_and_keeps_its_reason(tmp_path):
    root, git = drive_repo(tmp_path)
    session = FakeSession(root, git, [])
    out = run_drive(root, session, checkpoint=checkpoints(cp('stop')))
    assert (out['reason'], out['ok'], out['rounds'], session.calls) == ('checkpoint_stop', True, 0, [])
    saved = stop_json(root)
    assert saved['detail'] == 'stop 的原因' and saved['checkpoint']['approved_commit'] == 'abc'  # R1-07：人据此恢复


@pytest.mark.parametrize('result', [
    cp('continue', code=2), cp('stop', code=0), cp('done', code=0),  # 结论与退出码对不上
    ran(1, '', '无法读取检查点'), ran(2, '', "can't open file 'scripts/checkpoint.py'"), ran(0, '[]'),
    ran(0, '{"decision": []}'), ran(None, '', '检查点运行超过 300 秒'),
])
def test_drive_treats_unparsable_or_inconsistent_checkpoints_as_errors(tmp_path, result):
    root, git = drive_repo(tmp_path)
    session = FakeSession(root, git, [])
    out = run_drive(root, session, checkpoint=checkpoints(result))
    assert (out['reason'], out['ok'], session.calls) == ('checkpoint_error', False, [])


def test_drive_reports_a_missing_checkpoint_script_as_an_error(tmp_path):
    """R1-07：python 找不到脚本时退出码也是 2，不能当成“检查点要求停下”。"""
    root, git = drive_repo(tmp_path)
    out = run_drive(root, FakeSession(root, git, []), checkpoint=drive.run_checkpoint)
    assert (out['reason'], out['ok']) == ('checkpoint_error', False) and 'checkpoint.py' in stop_json(root)['checkpoint_output']


def test_checkpoint_and_hook_do_not_write_bytecode(monkeypatch, tmp_path):
    """R2-08：驱动与钩子启动检查点时带 -B，只检查不写文件。"""
    seen = []
    monkeypatch.setattr(drive, 'run_command', lambda cmd, *a, **kw: seen.append(cmd) or
                        {'exit_code': 0, 'timed_out': False, 'reaped': True, 'stopped': None})
    (tmp_path / 'c.out').write_text('', encoding='utf-8')
    (tmp_path / 'c.err').write_text('', encoding='utf-8')
    drive.run_checkpoint(tmp_path, 5, lambda: None, tmp_path / 'c')
    assert seen[0][1:3] == ['-I', '-B']
    hook = (R / '.claude/hooks/session_context.py').read_text(encoding='utf-8')
    assert "[sys.executable, '-I', '-B', str(root / 'scripts/checkpoint.py')" in hook


def test_drive_ends_when_the_checkpoint_says_done(tmp_path):
    root, git = drive_repo(tmp_path)
    out = run_drive(root, FakeSession(root, git, [(0, None, True)]), checkpoint=checkpoints(cp('continue'), cp('done')))
    assert (out['reason'], out['ok'], out['rounds']) == ('done', True, 1)
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert record['progress'] and record['before']['head'] != record['after']['head'] and record['exit_code'] == 0


def test_drive_counts_failed_rounds_toward_no_progress(tmp_path):
    """R1-04：失败与成功交替、没有进展，也按无进展停下；R2-02：只改 iteration 不算进展。"""
    root, git = drive_repo(tmp_path)
    out = run_drive(root, FakeSession(root, git, [(1, None, False), (0, None, False), (1, None, False)]))
    assert (out['reason'], out['rounds']) == ('no_progress', 3)
    root, git = drive_repo(tmp_path / 'b')  # 失败轮做出了进展，计数照样清零
    steps = [(0, None, False), (1, None, True), (0, None, False), (0, None, False), (0, None, False)]
    out = run_drive(root, FakeSession(root, git, steps))
    assert (out['reason'], out['rounds']) == ('no_progress', 5)
    root, git = drive_repo(tmp_path / 'c')  # 完成的任务多了一个也算进展
    out = run_drive(root, FakeSession(root, git, [(0, None, False)] * 5, during=lambda n: n == 2 and write_state(root, completed_tasks=['T018'])))
    assert (out['reason'], out['rounds']) == ('no_progress', 5) and json.loads((root.parent / 'log/round-02.json').read_text())['progress']


def fresh():
    """每个用例自己的检查点结果，不消耗共用的 ALWAYS。"""
    return checkpoints(*[cp('continue')] * 10)


def commit_files(root, git, *names):
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(f'{name}\n', encoding='utf-8')
    git('add', *names)
    git('commit', '-q', '-m', f'work {" ".join(names)}')


def test_drive_counts_new_commits_outside_the_state_file_as_progress(tmp_path):
    """ADR-029：会话期间本地分支上多了改到状态文件以外的非合并提交，算进展，不论提交在哪个分支上。"""
    root, git = drive_repo(tmp_path)  # 每轮都提交了代码，没动 last_verified_commit：跑满 5 轮，不因无进展停下
    out = run_drive(root, FakeSession(root, git, [(0, None, False)] * 5,
                                      during=lambda n: commit_files(root, git, f'backend/m{n}.py')), checkpoint=fresh(), rounds=5)
    assert (out['reason'], out['rounds']) == ('rounds', 5)
    record = json.loads((root.parent / 'log/round-02.json').read_text(encoding='utf-8'))
    assert record['progress'] and record['new_work_files'] == ['backend/m2.py']
    root, git = drive_repo(tmp_path / 'b')  # 提交在另开的工作分支上，会话结束时 HEAD 已切回原分支

    def on_branch(n):
        git('switch', '-q', '-c', f'agent/t{n}')
        commit_files(root, git, f'tests/t{n}.py')
        git('switch', '-q', '-')
    out = run_drive(root, FakeSession(root, git, [(0, None, False)] * 4, during=on_branch), checkpoint=fresh(), rounds=4)
    assert (out['reason'], out['rounds']) == ('rounds', 4)
    root, git = drive_repo(tmp_path / 'c')  # 中文与换行的路径原样记录，不经 git 的引号转义（R1-04）
    odd = 'docs/方案 对比\n.md'
    run_drive(root, FakeSession(root, git, [(0, None, False)], during=lambda n: commit_files(root, git, odd)),
              checkpoint=fresh(), rounds=1)
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert record['progress'] and record['new_work_files'] == [odd]


@pytest.mark.parametrize('case', ['state_only', 'merge_local', 'merge_remote', 'merge_tag', 'uncommitted'])
def test_drive_does_not_count_routine_commits_merges_or_uncommitted_changes(tmp_path, case):
    """ADR-029：只提交状态文件、只把会话前已有的提交合并进来（不论它当时由本地分支、远端跟踪分支还是附注标签引用，
    R1-02）、改了没提交，都不算进展，照样连续 3 轮后停下。"""
    root, git = drive_repo(tmp_path)
    for branch, name in (('agent/old', 'backend/old.py'), ('topic', 'backend/remote.py'), ('tagged', 'backend/tag.py')):
        git('switch', '-q', '-c', branch)
        commit_files(root, git, name)
        git('switch', '-q', '-')
    git('update-ref', 'refs/remotes/origin/topic', 'topic')  # 只剩远端跟踪分支引用它
    git('tag', '-a', '-m', 'v1', 'v1', 'tagged')  # 只剩附注标签引用它
    git('branch', '-q', '-D', 'topic', 'tagged')
    merge = lambda ref: lambda n: n == 1 and git('merge', '--no-ff', '-q', '-m', f'merge {ref}', ref)
    during = {
        'state_only': lambda n: git('commit', '-q', '-am', f'state {n}'),
        'merge_local': merge('agent/old'), 'merge_remote': merge('origin/topic'), 'merge_tag': merge('v1'),
        'uncommitted': lambda n: (root / f'backend/u{n}.py').parent.mkdir(exist_ok=True) or
                                 (root / f'backend/u{n}.py').write_text('x\n', encoding='utf-8'),
    }[case]
    out = run_drive(root, FakeSession(root, git, [(0, None, False)] * 5, during=during), checkpoint=fresh())
    assert (out['reason'], out['rounds']) == ('no_progress', 3) and '新提交' in out['detail']
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert record['new_work_files'] == [] and not record['progress']


def test_new_work_is_unknown_when_a_snapshot_is_incomplete(tmp_path, monkeypatch):
    """R1-01：会话前列不出引用时不当成空集合：其他分支上原有的提交不能算成本轮的新提交；查不了按没有新提交处理。"""
    root, git = drive_repo(tmp_path)
    git('switch', '-q', '-c', 'agent/old')
    commit_files(root, git, 'backend/old.py')
    git('switch', '-q', '-')
    real, calls = drive.git_out, []

    def flaky(root_, deadline, *args, **kw):  # 只有会话前的那一次 for-each-ref 失败
        calls.append(args[0])
        return None if args[0] == 'for-each-ref' and calls.count('for-each-ref') == 1 else real(root_, deadline, *args, **kw)
    monkeypatch.setattr(drive, 'git_out', flaky)
    out = run_drive(root, FakeSession(root, git, [(0, None, False)]), checkpoint=fresh(), rounds=1)
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert out['rounds'] == 1 and record['before']['known'] is None and record['after']['tips'] is not None
    assert record['new_work_files'] is None and not record['progress']
    monkeypatch.setattr(drive, 'git_out', real)
    after = drive.snapshot(root, drive.monotonic() + 20)
    assert drive.new_work(root, {'known': ['0' * 40]}, after, drive.monotonic() + 20) is None  # 记录的提交已不存在
    assert not drive.made_progress(after, after, None)


def one_round(root, git, during):
    """跑一轮会话（期间执行 during），返回这一轮的记录。"""
    run_drive(root, FakeSession(root, git, [(0, None, False)], during=during), checkpoint=fresh(), rounds=1)
    return json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))


def test_new_work_lists_both_sides_of_a_rename(tmp_path):
    """R2-02：重命名拆成删与增：原路径照样记录；把别的文件改名成状态文件不能藏起原路径。"""
    root, git = drive_repo(tmp_path)
    commit_files(root, git, 'backend/a.py')
    record = one_round(root, git, lambda n: git('mv', 'backend/a.py', 'backend/b.py') or git('commit', '-q', '-m', 'mv'))
    assert record['progress'] and record['new_work_files'] == ['backend/a.py', 'backend/b.py']
    root, git = drive_repo(tmp_path / 'b')
    (root / 'notes').mkdir()
    shutil.copy(root / '.ai/state.json', root / 'notes/state.bak')
    git('add', 'notes/state.bak')
    git('commit', '-q', '-m', 'backup')

    def swap(n):
        git('rm', '-q', '-f', '.ai/state.json')
        git('commit', '-q', '-m', 'drop state')
        git('mv', 'notes/state.bak', '.ai/state.json')
        git('commit', '-q', '-m', 'restore state')
    record = one_round(root, git, swap)
    assert record['progress'] and record['new_work_files'] == ['notes/state.bak']


def test_new_work_counts_a_root_commit_whatever_the_git_config(tmp_path):
    """R2-03：用户关掉 log.showRoot，新孤立分支上的根提交照样列出文件。"""
    root, git = drive_repo(tmp_path)
    git('config', 'log.showRoot', 'false')
    home = git('rev-parse', '--abbrev-ref', 'HEAD')

    def orphan(n):
        git('checkout', '-q', '--orphan', 'lone')
        git('read-tree', '--empty')
        commit_files(root, git, 'lone/only.py')
        git('checkout', '-q', '-f', home)
    record = one_round(root, git, orphan)
    assert record['progress'] and record['new_work_files'] == ['lone/only.py']


def test_new_work_keeps_non_utf8_paths_distinct(tmp_path):
    """R2-04：非 UTF-8 的路径按原始字节去重，记成 bytes_hex；与字面上是“\xff”四个字符的路径不会并成一条。"""
    root, git = drive_repo(tmp_path)
    raw, literal = b'docs/\xff', 'docs/\\xff'

    def odd(n):
        (root / 'docs').mkdir()
        with open(os.path.join(os.fsencode(root), raw), 'wb') as fh:
            fh.write(b'x\n')
        (root / literal).write_text('y\n', encoding='utf-8')
        git('add', 'docs')
        git('commit', '-q', '-m', 'odd names')
    record = one_round(root, git, odd)
    assert record['progress'] and record['new_work_files'] == [literal, {'bytes_hex': b'docs/\xff'.hex()}]


def test_new_work_candidates_are_local_branches_and_head_only(tmp_path):
    """R2-05：会话后只由新的远端跟踪引用够得到的提交（如 fetch 取来的）不算；只由分离 HEAD 够得到的新提交算。"""
    root, git = drive_repo(tmp_path)

    def fetched(n):
        git('switch', '-q', '-c', 'tmp')
        commit_files(root, git, 'backend/fetched.py')
        git('update-ref', 'refs/remotes/origin/new', 'tmp')
        git('switch', '-q', '-')
        git('branch', '-q', '-D', 'tmp')
    record = one_round(root, git, fetched)
    assert record['new_work_files'] == [] and not record['progress']
    root, git = drive_repo(tmp_path / 'b')
    record = one_round(root, git, lambda n: git('switch', '-q', '--detach') or commit_files(root, git, 'backend/detached.py'))
    assert record['progress'] and record['new_work_files'] == ['backend/detached.py']


def test_a_ref_git_skips_with_a_warning_makes_the_snapshot_unknown(tmp_path):
    """R2-01：for-each-ref 跳过读不了的引用时退出码仍是 0、只在 stderr 警告：这份引用不能当成完整基线，
    其他分支上原有的提交不能算成本轮的新提交。"""
    root, git = drive_repo(tmp_path)
    git('switch', '-q', '-c', 'agent/old')
    commit_files(root, git, 'backend/old.py')
    git('switch', '-q', '-')
    broken = root / '.git/refs/heads/broken'
    broken.write_text('nonsense\n', encoding='utf-8')
    assert drive.snapshot(root, drive.monotonic() + 20)['known'] is None
    record = one_round(root, git, lambda n: broken.unlink())
    assert record['before']['known'] is None and record['after']['tips'] is not None
    assert record['new_work_files'] is None and not record['progress']
    assert drive.read_refs(b'abc refs/heads/x\n') is None  # 格式不合格的行使整份作废


def test_drive_skips_the_new_work_query_once_a_stop_took_effect(tmp_path, monkeypatch):
    """R1-03：会话已被叫停时不再查新增的提交，记录写不可用（None），尽快写出停下的结论。"""
    root, git = drive_repo(tmp_path)
    real, calls = drive.git_out, []
    monkeypatch.setattr(drive, 'git_out', lambda r, d, *args, **kw: calls.append(args[0]) or real(r, d, *args, **kw))
    out = run_drive(root, lambda r, timeout_s, max_turns, prefix, stop_requested: {
        'exit_code': None, 'timed_out': False, 'reaped': True, 'stopped': 'manual', 'subtype': None}, checkpoint=fresh())
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert out['reason'] == 'manual' and record['new_work_files'] is None and 'log' not in calls
    assert calls.count('for-each-ref') == 2  # 会话前后的快照照常记录


def slow_git(tmp_path, monkeypatch, delay, only=''):
    """把驱动的 git 换成替身：子命令在 only（空格分隔，为空则每条都算）里时，先派生一个 sleep 等 delay 秒，再执行真 git。
    返回读取调用记录（子命令名）的函数；派生的 sleep 进程号写在 tmp_path / 'git-children'。"""
    log, pids, script = tmp_path / 'git-calls.log', tmp_path / 'git-children', tmp_path / 'slowgit'
    script.write_text(f'#!/bin/sh\necho "$1" >> "{log}"\n'
                      f'case " {only} " in "  "|*" $1 "*) sleep {delay} & echo $! >> "{pids}"; wait $!;; esac\n'
                      'exec git "$@"\n', encoding='utf-8')
    script.chmod(0o755)
    monkeypatch.setattr(drive, 'GIT', str(script))
    return lambda: log.read_text(encoding='utf-8').split() if log.exists() else []


def gone(pid, within=2.0):
    """进程已经不在（或只剩等待回收的僵尸）。"""
    end = time.monotonic() + within
    while time.monotonic() < end:
        try:
            if Path(f'/proc/{pid}/stat').read_text().split(') ', 1)[1].startswith('Z'):
                return True
        except (FileNotFoundError, ProcessLookupError, IndexError):  # reaped between open and read: ESRCH
            return True
        time.sleep(0.05)
    return False


def test_post_session_git_queries_share_one_deadline(tmp_path, monkeypatch):
    """R1-03：会话之后的快照与新增提交的查询共用 SNAPSHOT_TIMEOUT_S，不是每条命令各占一份；时间用完就终止并不再运行 git。"""
    root, git = drive_repo(tmp_path)
    before = drive.snapshot(root, drive.monotonic() + 20)
    calls = slow_git(tmp_path, monkeypatch, 1.5)
    monkeypatch.setattr(drive, 'SNAPSHOT_TIMEOUT_S', 2.5)
    t0 = time.monotonic()
    after, work, seen_stop = drive.observe(root, before, lambda: None)
    assert time.monotonic() - t0 < 3.5 and calls() == ['rev-parse', 'for-each-ref']  # 第二条在截止时间被终止
    assert after['tips'] is None and work is None and seen_stop is None
    monkeypatch.undo()
    root, git = drive_repo(tmp_path / 'b')  # 收口复核 F5：快照用掉 1.2 秒后完成，git log 只拿到剩下的 0.8 秒，到点被终止
    before = drive.snapshot(root, drive.monotonic() + 20)
    calls = slow_git(tmp_path / 'b', monkeypatch, 1.2, only='rev-parse log')
    monkeypatch.setattr(drive, 'SNAPSHOT_TIMEOUT_S', 2.0)
    t0 = time.monotonic()
    after, work, seen_stop = drive.observe(root, before, lambda: None)
    assert time.monotonic() - t0 < 2.6 and calls() == ['rev-parse', 'for-each-ref', 'cat-file', 'log']
    assert after['tips'] is not None and work is None and seen_stop is None  # 各拿一份 2 秒的话 log 会跑完


def test_post_session_git_queries_stop_within_a_poll_when_stopped(tmp_path, monkeypatch):
    """R3-02：快照期间人叫停或驱动收到信号，正在运行的 git 在 POLL_S 内整组终止（同组的子进程也不留下，收口复核 F3），
    不再运行后面的查询，返回叫停原因；驱动按叫停处理，STOP 随后被删也不再开一轮。"""
    root, git = drive_repo(tmp_path)
    before = drive.snapshot(root, drive.monotonic() + 20)
    calls = slow_git(tmp_path, monkeypatch, 30)
    t0 = time.monotonic()
    after, work, seen_stop = drive.observe(root, before, lambda: 'manual' if time.monotonic() - t0 > 0.5 else None)
    assert time.monotonic() - t0 < 2.5 and calls() == ['rev-parse']
    assert (seen_stop, work, after['tips']) == ('manual', None, None)
    children = (tmp_path / 'git-children').read_text(encoding='utf-8').split()
    assert children and all(gone(int(pid)) for pid in children)
    monkeypatch.undo()
    root, git = drive_repo(tmp_path / 'b')
    stop_file = root / drive.RUNTIME / 'STOP'

    def stop_at_end(n):  # 会话正常结束的那一刻人放了 STOP
        stop_file.parent.mkdir(parents=True, exist_ok=True)
        stop_file.write_text('', encoding='utf-8')
    out = run_drive(root, FakeSession(root, git, [(0, None, False)] * 3, during=stop_at_end), checkpoint=fresh())
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert (out['reason'], out['rounds'], record['stopped'], record['new_work_files']) == ('manual', 1, 'manual', None)


def test_drive_opens_the_next_round_when_a_post_session_query_runs_out_of_time(tmp_path, monkeypatch):
    """再复核 F2：查询到点只让这一轮的新增提交按查不了处理，不算叫停，驱动照常开下一轮。"""
    root, git = drive_repo(tmp_path)
    calls = slow_git(tmp_path, monkeypatch, 3, only='log')
    monkeypatch.setattr(drive, 'SNAPSHOT_TIMEOUT_S', 1.5)
    session = FakeSession(root, git, [(0, None, False)] * 2, during=lambda n: commit_files(root, git, f'backend/m{n}.py'))
    out = run_drive(root, session, checkpoint=fresh(), rounds=2)
    record = json.loads((root.parent / 'log/round-01.json').read_text(encoding='utf-8'))
    assert (out['reason'], out['rounds'], len(session.calls)) == ('rounds', 2, 2) and calls().count('log') == 2
    assert (record['stopped'], record['new_work_files'], record['progress']) == (None, None, False)


def fake_sign_head(root, git):
    """把 HEAD 换成带 OpenPGP 签名头的同一提交。签名是假的，不需要密钥：git 显示签名时照样启动 gpg.program 去验证。
    与 git_repo 一样屏蔽全局与系统配置（宿主的钩子不参与）；要原样的字节，读写对象不经 git()，引用照样经 git() 更新。"""
    env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
    raw = subprocess.run(['git', 'cat-file', 'commit', 'HEAD'], cwd=root, env=env, check=True, capture_output=True).stdout
    header, message = raw.split(b'\n\n', 1)
    sig = (b'gpgsig -----BEGIN PGP SIGNATURE-----\n \n iQEzBAABCAAdFiEEAAAAAAAAAAAAAAAAAAAAAAAAAAAFAmAAAAAACgkQAAAAAAAAAAA=\n'
           b' =AAAA\n -----END PGP SIGNATURE-----')
    signed = subprocess.run(['git', 'hash-object', '-t', 'commit', '-w', '--stdin'], cwd=root, env=env, check=True,
                            capture_output=True, input=header + b'\n' + sig + b'\n\n' + message).stdout.decode().strip()
    git('update-ref', 'HEAD', signed)


def started_programs(trace):
    """GIT_TRACE 里 git 启动的子进程（run_command 行的第一个参数）。git 给含空格等字符的参数加单引号，按 shell 规则解析。"""
    return [shlex.split(line.split('run_command: ', 1)[1])[0]
            for line in trace.read_text(encoding='utf-8').splitlines() if 'run_command: ' in line]


def test_driver_git_queries_spawn_no_child_processes(tmp_path, monkeypatch):
    """再复核 F1：整组终止只管到 git 运行期间还在它进程组里的进程，所以驱动的四种只读查询不能派生子进程。
    打开容易让 git 派生进程的配置，用 GIT_TRACE 核对会话之后的快照与新增提交查询：没有 run_command 与 start_command。
    新提交带签名、gpg.program 是替身：正对照里去掉 --no-show-signature，git log 就会启动替身（复核 RC-01）。"""
    root, git = drive_repo(tmp_path)
    before = drive.snapshot(root, drive.monotonic() + 20)
    commit_files(root, git, 'backend/m1.py')
    fake_sign_head(root, git)
    verifier = tmp_path / 'fake-gpg'
    verifier.write_text('#!/bin/sh\nexit 1\n', encoding='utf-8')
    verifier.chmod(0o755)
    for key, value in (('core.fsmonitor', 'true'), ('gc.auto', '1'), ('maintenance.auto', 'true'),
                       ('log.showSignature', 'true'), ('gpg.program', str(verifier)), ('core.pager', 'cat'),
                       ('color.ui', 'always')):
        git('config', key, value)
    trace = tmp_path / 'git-trace.log'
    monkeypatch.setenv('GIT_TRACE', str(trace))
    after, work, seen_stop = drive.observe(root, before, lambda: None)
    assert (work, seen_stop) == (['backend/m1.py'], None) and after['tips'] is not None
    text = trace.read_text(encoding='utf-8')
    assert all(f'built-in: git {name}' in text for name in ('rev-parse', 'for-each-ref', 'cat-file', 'log'))
    assert 'run_command:' not in text and 'start_command:' not in text
    control = tmp_path / 'git-trace-control.log'  # 正对照：同一个提交，去掉 --no-show-signature
    monkeypatch.setenv('GIT_TRACE', str(control))
    args = tuple(a for a in drive.LOG_ARGS if a != '--no-show-signature')
    drive.git_out(root, drive.monotonic() + 20, *args, stdin=b'HEAD\n^HEAD~1\n')
    assert str(verifier) in started_programs(control)


def test_drive_halts_on_a_stop_seen_during_the_snapshot_before_a_session(tmp_path, monkeypatch):
    """收口复核 F1：会话前的快照期间看到 STOP，即使 STOP 随后被删，也不开会话。"""
    root, git = drive_repo(tmp_path)
    stop_file, real, state = root / drive.RUNTIME / 'STOP', drive.git_out, {'done': False}

    def stop_once(root_, deadline, *args, **kw):  # STOP 只在会话前快照的第一条 git 命令期间存在
        if state['done']:
            return real(root_, deadline, *args, **kw)
        state['done'] = True
        stop_file.parent.mkdir(parents=True, exist_ok=True)
        stop_file.write_text('', encoding='utf-8')
        try:
            return real(root_, deadline, *args, **kw)
        finally:
            stop_file.unlink()
    monkeypatch.setattr(drive, 'git_out', stop_once)
    session = FakeSession(root, git, [(0, None, True)] * 2)
    out = run_drive(root, session, checkpoint=fresh())
    assert (out['reason'], out['rounds'], session.calls) == ('manual', 0, [])


def test_snapshot_accepts_refs_to_blobs_and_trees(tmp_path):
    """收口复核 F2：轻量标签可以直接指向 blob 或 tree；这样的引用不能让每轮的快照都作废。"""
    root, git = drive_repo(tmp_path)
    git('tag', 'a-blob', git('rev-parse', 'HEAD:.ai/state.json'))
    git('tag', 'a-tree', git('rev-parse', 'HEAD^{tree}'))
    record = one_round(root, git, lambda n: commit_files(root, git, 'backend/m1.py'))
    assert record['before']['known'] is not None and record['progress'] and record['new_work_files'] == ['backend/m1.py']


@pytest.mark.parametrize('raw', [b'\n', b'\n' + b'a' * 40 + b' refs/heads/x\n', b'a' * 40 + b' refs/heads/x\n\n',
                                 b'a' * 40 + b' refs/heads/x\n\n' + b'b' * 40 + b' refs/tags/y\n',
                                 b'a' * 40 + b' refs/heads/x'])
def test_read_refs_rejects_blank_lines_and_a_missing_final_newline(raw):
    """收口复核 F4：开头、中间、多出来的空行，以及缺了末尾换行的输出，都让整份引用作废；没有输出表示没有引用。"""
    assert drive.read_refs(raw) is None
    assert drive.read_refs(b'') == [] and drive.read_refs(b'a' * 40 + b' refs/heads/x\n') == [('a' * 40, b'refs/heads/x')]


def test_new_work_is_unknown_when_a_ref_points_at_a_missing_object(tmp_path):
    """R3-01：会话后新出现的引用指向对象库里没有的对象，快照作废，即使本地确有新提交也按没有新提交处理。"""
    root, git = drive_repo(tmp_path)

    def ghost(n):
        commit_files(root, git, 'backend/real.py')
        (root / '.git/refs/remotes/origin').mkdir(parents=True, exist_ok=True)
        (root / '.git/refs/remotes/origin/ghost').write_text('1' * 40 + '\n', encoding='utf-8')
    record = one_round(root, git, ghost)
    assert record['after']['tips'] is None and record['new_work_files'] is None and not record['progress']


def test_snapshot_reads_ref_names_with_unicode_line_separators(tmp_path):
    """R3-03：合法的引用名可以含 U+2028、U+0085，不能把它当成记录边界、让整份快照作废。"""
    root, git = drive_repo(tmp_path)
    git('tag', 'v\u2028x')
    git('tag', 'w\u0085y')
    record = one_round(root, git, lambda n: commit_files(root, git, 'backend/m1.py'))
    assert record['before']['known'] is not None and record['progress'] and record['new_work_files'] == ['backend/m1.py']


def test_new_work_baseline_covers_every_ref_before_the_session(tmp_path):
    """R3-04：会话前只由其他命名空间的引用（如 refs/prefetch、自定义引用）持有的提交，会话里进了本地分支也不算新提交。"""
    root, git = drive_repo(tmp_path)
    git('switch', '-q', '-c', 'tmp')
    commit_files(root, git, 'backend/kept.py')
    git('update-ref', 'refs/prefetch/remotes/origin/main', 'tmp')
    git('switch', '-q', '-')
    git('branch', '-q', '-D', 'tmp')
    record = one_round(root, git, lambda n: git('switch', '-q', '-c', 'agent/x', 'refs/prefetch/remotes/origin/main'))
    assert record['new_work_files'] == [] and not record['progress']


def test_new_work_sees_every_commit_of_the_session_not_just_the_last(tmp_path):
    """R3-05：先提交代码、最后只提交迭代号的状态文件（常见的收尾），代码那次提交照样算进展。"""
    root, git = drive_repo(tmp_path)

    def code_then_state(n):
        commit_files(root, git, 'backend/code.py')
        write_state(root, iteration=99)
        git('commit', '-q', '-am', 'state only')
    record = one_round(root, git, code_then_state)
    assert record['progress'] and record['new_work_files'] == ['backend/code.py']


def test_drive_stops_when_the_same_blocker_repeats_without_progress(tmp_path):
    """同一受阻项在没有进展的轮次里连续出现，次数取自预算；其他任务有进展时不停（受阻的任务记为 BLOCKED，转做别的）。"""
    blocker = [{'task': 'T018', 'reason': '缺授权', 'needs': '人'}]
    root, git = drive_repo(tmp_path, max_same_root_cause_attempts=2, max_consecutive_no_progress_rounds=10)
    out = run_drive(root, FakeSession(root, git, [(0, None, False)] * 3, during=lambda n: write_state(root, blockers=blocker)))
    assert (out['reason'], out['rounds']) == ('same_blocker', 2) and 'T018：缺授权' in out['detail']
    root, git = drive_repo(tmp_path / 'b', max_same_root_cause_attempts=2)
    out = run_drive(root, FakeSession(root, git, [(0, None, True)] * 3, during=lambda n: write_state(root, blockers=blocker)), rounds=3)
    assert (out['reason'], out['rounds']) == ('rounds', 3)


def test_drive_stops_on_the_same_root_cause_from_the_budget(tmp_path, monkeypatch):
    """R1-03：同一根因的失败次数取自预算；根因不同就重新计数；失败之间按指数退避。"""
    monkeypatch.setattr(drive, 'POLL_S', 1000.0)  # 退避不分段，便于核对等待时长
    root, git = drive_repo(tmp_path, max_same_root_cause_attempts=2, max_consecutive_no_progress_rounds=10)
    clock = FakeClock()
    out = run_drive(root, FakeSession(root, git, [(1, None, False), (2, None, False), (1, None, False), (1, None, False)]),
                    clock=clock, backoff_s=5)
    assert (out['reason'], out['rounds'], clock.waits) == ('same_failure', 4, [5, 5, 5])
    assert 'exit 1' in out['detail']
    root, git = drive_repo(tmp_path / 'b', max_same_root_cause_attempts=1)
    out = run_drive(root, FakeSession(root, git, [(124, None, False)] * 3))
    assert (out['reason'], out['rounds']) == ('same_failure', 1)


def test_drive_treats_the_turn_budget_as_a_normal_end(tmp_path):
    """用完本轮的轮数（error_max_turns，退出码 1）不算失败。"""
    root, git = drive_repo(tmp_path, max_same_root_cause_attempts=1)
    out = run_drive(root, FakeSession(root, git, [(1, 'error_max_turns', True)] * 3), rounds=3)
    assert (out['reason'], out['rounds']) == ('rounds', 3)


def test_drive_passes_the_turn_budget_to_each_session(tmp_path, monkeypatch):
    root, git = drive_repo(tmp_path, max_iterations_per_session=7)
    session = FakeSession(root, git, [(0, None, True)])
    run_drive(root, session, rounds=1)
    assert session.calls[0]['max_turns'] == 7 * 25  # 一个迭代是一整轮开发循环，给 25 步（ADR-029）
    seen = {}
    monkeypatch.setattr(drive, 'run_command', lambda cmd, cwd, timeout, prefix, stop, tag, record: seen.update(cmd=cmd, timeout=timeout, tag=tag) or
                        {'exit_code': 0, 'timed_out': False, 'reaped': True, 'stopped': None})
    drive.run_session(root, 42, 7, tmp_path / 'r', lambda: None)
    cmd = seen['cmd']
    assert cmd[cmd.index('--max-turns') + 1] == '7' and seen['timeout'] == 42 and seen['tag'] == str(root)  # 会话带工作树标记（R3-02）


def test_drive_keeps_every_step_inside_the_wall_clock(tmp_path, monkeypatch):
    """R1-01：会话的时限按剩余时间截短，退避也一样；只剩预留的回收时间时不再开新会话。"""
    root, git = drive_repo(tmp_path, max_wall_clock_hours=0.1)  # 360 秒
    clock = FakeClock()
    session = FakeSession(root, git, [(0, None, True)] * 5, clock=clock, cost=250)
    out = run_drive(root, session, clock=clock)
    assert [c['timeout'] for c in session.calls] == [360 - drive.GRACE_S, 360 - 250 - drive.GRACE_S]
    assert (out['reason'], out['rounds']) == ('wall_clock', 2)
    root, git = drive_repo(tmp_path / 'b', max_wall_clock_hours=0.1)
    clock = FakeClock()
    out = run_drive(root, FakeSession(root, git, [(1, None, False)] * 5, clock=clock, cost=100), clock=clock, backoff_s=1000)
    assert sum(clock.waits) == 360 - 100 - drive.GRACE_S and max(clock.waits) <= drive.POLL_S and out['reason'] == 'wall_clock'


def test_drive_bounds_the_first_checkpoint_by_the_budget(tmp_path):
    """R2-06：第一次检查点还没有核验过的预算，按工作区的预算缩短时限，不能独自用掉整次运行的时间。"""
    root, git = drive_repo(tmp_path, max_wall_clock_hours=0.05)  # 180 秒
    seen = []
    out = run_drive(root, FakeSession(root, git, []), checkpoint=lambda r, timeout, *a: seen.append(timeout) or cp('stop'))
    assert seen == [180 - drive.GRACE_S] and out['reason'] == 'checkpoint_stop'


def test_drive_uses_only_the_budget_the_checkpoint_verified(tmp_path):
    """R2-03：预算取自摘要与检查点一致的那一次读取；检查点之后预算被换掉，本轮不启动会话。"""
    root, git = drive_repo(tmp_path, max_iterations_per_session=9)
    approvals = drive.load_approvals()
    digest = approvals.digest_of(approvals.authority(approvals.disk_reader(root)))
    session = FakeSession(root, git, [(0, None, True)])
    run_drive(root, session, checkpoint=checkpoints(cp('continue', digest=digest)), budget=drive.verified_budget, rounds=1)
    assert session.calls[0]['max_turns'] == 9 * 25

    def swapped(r, timeout, *a):
        (root / '.ai/budget.json').write_text(json.dumps({**DRIVE_BUDGET, 'max_iterations_per_session': 400}), encoding='utf-8')
        return cp('continue', digest=digest)
    root2 = root.parent / 'log'
    shutil.rmtree(root2)
    session = FakeSession(root, git, [(0, None, True)])
    out = run_drive(root, session, checkpoint=swapped, budget=drive.verified_budget)
    assert (out['reason'], session.calls) == ('budget_error', [])


def test_checkpoint_reports_the_authority_digest_it_verified():
    """驱动拿检查点输出的摘要去比对预算；检查点必须输出它核验的那一份（R2-03）。"""
    proc = subprocess.run([sys.executable, '-I', '-B', str(R / 'scripts/checkpoint.py'), '--summary', '--root', str(R)],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    digest = json.loads(proc.stdout)['authority_digest']
    assert digest and digest == drive.load_approvals().authority_digest(R)


def test_drive_rereads_the_budget_after_each_checkpoint(tmp_path):
    """R1-05：每次检查点之后重读预算；总时长收紧，已用的时间按新值比较。"""
    root, git = drive_repo(tmp_path)
    clock = FakeClock()

    def tighten(n):
        (root / '.ai/budget.json').write_text(json.dumps({**DRIVE_BUDGET, 'max_wall_clock_hours': 0.01}), encoding='utf-8')
    out = run_drive(root, FakeSession(root, git, [(0, None, True)] * 3, clock=clock, cost=100, during=tighten), clock=clock)
    assert (out['reason'], out['rounds']) == ('wall_clock', 1)
    root, git = drive_repo(tmp_path / 'b')  # 不只是总时长：每轮的轮数上限也按核验后的新预算
    session = FakeSession(root, git, [(0, None, True)] * 2, during=lambda n: (root / '.ai/budget.json').write_text(
        json.dumps({**DRIVE_BUDGET, 'max_iterations_per_session': 7}), encoding='utf-8'))
    run_drive(root, session, rounds=2)
    assert [c['max_turns'] for c in session.calls] == [40 * 25, 7 * 25]


def test_drive_tightened_budget_shortens_backoff_before_the_next_checkpoint(tmp_path):
    """R3-04：会话失败后工作区的预算收紧到 90 秒，退避按新值截短，不再给下一次检查点旧的时限。"""
    root, git = drive_repo(tmp_path)
    clock = FakeClock()
    seen = []

    def tighten(n):
        (root / '.ai/budget.json').write_text(json.dumps({**DRIVE_BUDGET, 'max_wall_clock_hours': 0.025}), encoding='utf-8')
    out = run_drive(root, FakeSession(root, git, [(1, None, False)] * 3, clock=clock, cost=20, during=tighten), clock=clock,
                    checkpoint=lambda r, timeout, *a: seen.append(timeout) or cp('continue'), backoff_s=60)
    assert sum(clock.waits) == 90 - 20 - drive.GRACE_S and len(seen) == 1 and out['reason'] == 'wall_clock'


@pytest.mark.parametrize('bad', ['{"max_iterations_per_session": true}', '{"max_wall_clock_hours": 0}',
                                 '{"max_same_root_cause_attempts": 1.5}', '{"max_wall_clock_hours": NaN}',
                                 '{"max_wall_clock_hours": Infinity}', '{"max_wall_clock_hours": 1e308}',
                                 '{"max_wall_clock_hours": 1' + '0' * 400 + '}'])
def test_drive_stops_on_an_invalid_budget(tmp_path, bad):
    """R2-05：预算不是有限的正数（含 NaN、Infinity、换算成秒后溢出）就停下。"""
    root, git = drive_repo(tmp_path)
    budget = {**DRIVE_BUDGET, **json.loads(bad)}
    (root / '.ai/budget.json').write_text(json.dumps(budget, allow_nan=True), encoding='utf-8')
    session = FakeSession(root, git, [])
    out = run_drive(root, session)
    assert (out['reason'], out['ok'], session.calls) == ('budget_error', False, [])


@pytest.mark.parametrize('minutes', ['nan', 'inf', '0', '-5'])
def test_drive_rejects_a_non_finite_session_timeout(tmp_path, minutes):
    root, _ = drive_repo(tmp_path)
    with pytest.raises(SystemExit) as exc:
        drive.main(['--root', str(root), '--session-timeout-minutes', minutes, '--dry-run'])
    assert exc.value.code == 2 and not (root / drive.RUNTIME / 'lock').exists()


def test_drive_honours_the_stop_file_and_signals(tmp_path, monkeypatch):
    """R1-06、R2-01、R2-04：启动前已有 STOP 或已收到信号，不开会话；会话把叫停交回驱动时，记下原因停下。"""
    root, git = drive_repo(tmp_path)
    stop_file = root / drive.RUNTIME / 'STOP'
    stop_file.parent.mkdir(parents=True)
    stop_file.write_text('', encoding='utf-8')
    session = FakeSession(root, git, [])
    out = run_drive(root, session, checkpoint=checkpoints())
    assert (out['reason'], out['ok'], session.calls) == ('manual', True, [])
    stop_file.unlink()
    root, git = drive_repo(tmp_path / 'b')
    monkeypatch.setattr(drive, '_signal_name', 'SIGTERM')
    out = run_drive(root, FakeSession(root, git, []), checkpoint=checkpoints())
    assert (out['reason'], out['ok']) == ('signal', False) and 'SIGTERM' in out['detail']
    monkeypatch.setattr(drive, '_signal_name', None)
    root, git = drive_repo(tmp_path / 'c')
    stop_file = root / drive.RUNTIME / 'STOP'

    def stopped_session(r, timeout_s, max_turns, prefix, stop_requested):
        stop_file.parent.mkdir(parents=True, exist_ok=True)
        stop_file.write_text('', encoding='utf-8')
        return {'exit_code': None, 'timed_out': False, 'reaped': True, 'stopped': stop_requested(), 'subtype': None}
    out = run_drive(root, stopped_session)
    assert (out['reason'], out['ok'], out['rounds']) == ('manual', True, 1) and stop_json(root)['reason'] == 'manual'
    root, git = drive_repo(tmp_path / 'd')  # R3-01：会话已被叫停，人随后删掉 STOP 准备重启，旧驱动也不再开一轮
    calls = []

    def stopped_then_removed(r, timeout_s, max_turns, prefix, stop_requested):
        calls.append(1)
        return {'exit_code': None, 'timed_out': False, 'reaped': True, 'stopped': 'manual', 'subtype': None}
    out = run_drive(root, stopped_then_removed)
    assert (out['reason'], calls) == ('manual', [1])
    root, git = drive_repo(tmp_path / 'e')  # R3-03：检查点运行期间收到信号
    session = FakeSession(root, git, [])
    out = run_drive(root, session, checkpoint=checkpoints(ran(None, stopped='signal')))
    assert (out['reason'], session.calls) == ('signal', [])
    root, git = drive_repo(tmp_path / 'f')  # R4-04：检查点给了“继续”，但它的进程没回收干净，也不开会话
    session = FakeSession(root, git, [])
    out = run_drive(root, session, checkpoint=checkpoints(cp('continue', reaped=False)))
    assert (out['reason'], session.calls) == ('session_leftover', [])


def test_drive_acts_on_a_stop_seen_during_backoff(tmp_path, monkeypatch):
    """R4-01：退避期间读到一次 STOP（随后被删），驱动照样停下，不再开一轮。"""
    root, git = drive_repo(tmp_path)
    state = {'armed': False, 'seen': 0}

    def present(path):
        if state['armed'] and not state['seen']:
            state['seen'] = 1
            return True
        return False
    monkeypatch.setattr(drive, 'stop_file_present', present)
    clock = FakeClock()
    real_sleep = clock.sleep
    clock.sleep = lambda s: state.update(armed=True) or real_sleep(s)
    session = FakeSession(root, git, [(1, None, False)] * 3)
    out = run_drive(root, session, clock=clock, backoff_s=5)
    assert (out['reason'], len(session.calls)) == ('manual', 1)


def test_drive_stops_a_running_session_when_the_budget_tightens(tmp_path):
    """R4-02：会话运行中工作区的预算收紧到 180 秒，会话的轮询按新截止时间叫停，不等到原来的时限。"""
    root, git = drive_repo(tmp_path)
    clock = FakeClock()
    polls = []

    def long_session(r, timeout_s, max_turns, prefix, stop_requested):
        for i in range(7200):
            clock.t += 1
            if i == 5:
                (root / '.ai/budget.json').write_text(json.dumps({**DRIVE_BUDGET, 'max_wall_clock_hours': 0.05}), encoding='utf-8')
            polls.append(i)
            if why := stop_requested():
                return {'exit_code': None, 'timed_out': False, 'reaped': True, 'stopped': why, 'subtype': None}
        return {'exit_code': 0, 'timed_out': False, 'reaped': True, 'stopped': None, 'subtype': None}
    out = run_drive(root, long_session, clock=clock)
    assert (out['reason'], out['rounds'], clock.t) == ('wall_clock', 1, 180 - drive.GRACE_S)


def test_drive_keeps_the_earliest_deadline_it_has_seen(tmp_path):
    """R5-01：会话运行中预算先收紧、随后工作区又改回去，已看到的更早截止时间照样有效；推迟要等检查点核验。"""
    root, git = drive_repo(tmp_path)
    clock = FakeClock()

    def flip_session(r, timeout_s, max_turns, prefix, stop_requested):
        for i in range(7200):
            clock.t += 1
            if i == 5:
                (root / '.ai/budget.json').write_text(json.dumps({**DRIVE_BUDGET, 'max_wall_clock_hours': 0.05}), encoding='utf-8')
            if i == 6:
                (root / '.ai/budget.json').write_text(json.dumps(DRIVE_BUDGET), encoding='utf-8')
            if why := stop_requested():
                return {'exit_code': None, 'timed_out': False, 'reaped': True, 'stopped': why, 'subtype': None}
        return {'exit_code': 0, 'timed_out': False, 'reaped': True, 'stopped': None, 'subtype': None}
    out = run_drive(root, flip_session, clock=clock)
    assert (out['reason'], clock.t) == ('wall_clock', 180 - drive.GRACE_S)
    root, git = drive_repo(tmp_path / 'b', max_wall_clock_hours=0.1)  # 放宽：检查点核验之后才生效
    clock = FakeClock()
    session = FakeSession(root, git, [(0, None, True)] * 2, clock=clock, cost=250, during=lambda n: (root / '.ai/budget.json').write_text(
        json.dumps(DRIVE_BUDGET), encoding='utf-8'))
    out = run_drive(root, session, clock=clock, rounds=2)
    assert out['reason'] == 'rounds' and [c['timeout'] for c in session.calls] == [360 - drive.GRACE_S, 7200]


def test_drive_backoff_never_sleeps_a_negative_time(tmp_path, monkeypatch):
    """R5-04：叫停查询本身耗时（这里每次 0.6 秒）、跨过退避终点时，不传负数给 sleep，退避正常结束、进入下一次检查点。"""
    root, git = drive_repo(tmp_path, max_same_root_cause_attempts=10)

    class StrictClock(FakeClock):
        def sleep(self, seconds):
            if seconds < 0:
                raise ValueError('sleep length must be non-negative')
            super().sleep(seconds)
    clock = StrictClock()

    def slow_check(path):
        clock.t += 0.6
        return False
    monkeypatch.setattr(drive, 'stop_file_present', slow_check)
    seen = []
    out = run_drive(root, FakeSession(root, git, [(1, None, False)] * 2), clock=clock, backoff_s=2, rounds=2,
                    checkpoint=lambda r, timeout, *a: seen.append(1) or cp('continue'))
    assert (out['reason'], len(seen)) == ('rounds', 2) and min(clock.waits) > 0


def test_drive_dry_run_and_round_limit(tmp_path):
    root, git = drive_repo(tmp_path)
    session = FakeSession(root, git, [(0, None, True)] * 3)
    assert run_drive(root, session, dry_run=True)['reason'] == 'dry_run' and session.calls == []
    root, git = drive_repo(tmp_path / 'b')
    out = run_drive(root, FakeSession(root, git, [(0, None, True)] * 3), rounds=2)
    assert (out['reason'], out['rounds']) == ('rounds', 2)


SPAWNER = ('import os, subprocess, sys, time\n'
           'mode = sys.argv[3] if len(sys.argv) > 3 else ""\n'
           'child = subprocess.Popen(["sleep", "300"], start_new_session=mode == "setsid",\n'
           '                         env={"PATH": os.environ.get("PATH", "")} if mode == "cleanenv" else None)\n'
           'open(sys.argv[1] + ".tmp", "w").write(str(child.pid))\n'
           'os.replace(sys.argv[1] + ".tmp", sys.argv[1])\n'
           'time.sleep(float(sys.argv[2]))\n')


def process_gone(pid, wait=5.0):
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            stat = Path(f'/proc/{pid}/stat').read_text(encoding='utf-8')
        except (FileNotFoundError, ProcessLookupError):  # reaped between open and read: ESRCH
            return True
        if stat.rsplit(')', 1)[1].split()[0] == 'Z':
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize('parent_sleeps,timeout,timed_out', [(300, 1.0, True), (0, 30.0, False)])
def test_run_command_reaps_the_whole_process_group(tmp_path, parent_sleeps, timeout, timed_out):
    """R1-02：超时与正常结束之后，会话派生的子进程都已终止，不会和下一轮同时改工作树。"""
    pid_file = tmp_path / 'child.pid'
    result = drive.run_command([sys.executable, '-c', SPAWNER, str(pid_file), str(parent_sleeps)], tmp_path, timeout, tmp_path / 'r')
    assert (result['timed_out'], result['reaped']) == (timed_out, True)
    assert result['exit_code'] == (124 if timed_out else 0)
    assert process_gone(int(pid_file.read_text(encoding='utf-8')))


def test_run_command_reaps_tagged_processes_that_left_the_group(tmp_path):
    """R3-02：会话里另开会话（setsid）的进程不在进程组里，按工作树标记照样回收。"""
    pid_file = tmp_path / 'child.pid'
    result = drive.run_command([sys.executable, '-c', SPAWNER, str(pid_file), '0', 'setsid'], tmp_path, 30, tmp_path / 'r',
                               tag=str(tmp_path))
    assert result['reaped'] and process_gone(int(pid_file.read_text(encoding='utf-8')))


def test_run_checkpoint_stops_a_slow_checkpoint_when_asked(tmp_path):
    """R3-03：检查点运行期间叫停，驱动在 POLL_S 秒内结束它，不等到检查点的时限。"""
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/checkpoint.py').write_text('import time\ntime.sleep(300)\n', encoding='utf-8')
    t0 = time.monotonic()
    result = drive.run_checkpoint(tmp_path, 300, lambda: 'manual' if time.monotonic() - t0 > 0.5 else None, tmp_path / 'c')
    assert (result['exit_code'], result['stopped'], result['reaped']) == (None, 'manual', True)
    assert time.monotonic() - t0 < 30 and not drive.tagged(str(tmp_path))


def test_reap_recorded_spares_a_reused_process_id(tmp_path):
    """R4-03：记录里的进程号若已被别的进程重用（启动时刻对不上），不杀它；对得上才回收整组。"""
    # 与真实的遗留进程一样是孤儿（由 init 回收），自己另成一组
    pid = int(subprocess.run(['sh', '-c', 'setsid sleep 300 >/dev/null 2>&1 & echo $!'], capture_output=True, text=True,
                             check=True).stdout)
    deadline = time.monotonic() + 10
    while os.getpgid(pid) != pid and time.monotonic() < deadline:  # 等 setsid 生效，它才自成一组
        time.sleep(0.02)
    assert os.getpgid(pid) == pid
    try:
        record = tmp_path / 'session.json'
        record.write_text(json.dumps({'pgid': pid, 'start_time': '1'}), encoding='utf-8')  # 有效的启动时刻，但不是这个进程的
        assert drive.reap_recorded(record, None) and not process_gone(pid, wait=0.5) and not record.exists()
        record.write_text(json.dumps({'pgid': pid, 'start_time': drive.start_time(pid)}), encoding='utf-8')
        assert drive.reap_recorded(record, None) and process_gone(pid)
    finally:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_reap_recorded_keeps_what_it_cannot_verify(tmp_path):
    """R5-02、R5-03：组长已退出而组还在（组号可能已被无关的组重用）、记录损坏或还在“启动中”，都不发信号，保留记录等人。"""
    # 组长（sh）退出后只剩它的后台子进程：一个组长不在、成员还在的进程组
    member = int(subprocess.run(['setsid', 'sh', '-c', 'sleep 300 >/dev/null 2>&1 & echo $!'], capture_output=True, text=True,
                                check=True).stdout)
    try:
        pgid = os.getpgid(member)
        assert pgid != member and drive.start_time(pgid) is None
        record = tmp_path / 'session.json'
        record.write_text(json.dumps({'pgid': pgid, 'start_time': '1'}), encoding='utf-8')
        assert not drive.reap_recorded(record, None) and record.exists() and not process_gone(member, wait=0.5)
        for broken in ('{"pgid": 12', '{"state": "starting"}', '[]'):
            record.write_text(broken, encoding='utf-8')
            assert not drive.reap_recorded(record, None) and record.read_text(encoding='utf-8') == broken
    finally:
        try:
            os.kill(member, signal.SIGKILL)
        except ProcessLookupError:
            pass
    root, git = drive_repo(tmp_path / 'd')  # 驱动启动时遇到无法核实的记录：不跑检查点，停下等人
    drive.session_record(root).parent.mkdir(parents=True)
    drive.session_record(root).write_text('{"state": "starting"}', encoding='utf-8')
    out = run_drive(root, FakeSession(root, git, []), checkpoint=checkpoints())
    assert out['reason'] == 'session_leftover' and drive.session_record(root).exists()


def detached(*prefix):
    """起一个孤儿进程（由 init 回收）并让它自成一组，返回进程号。"""
    pid = int(subprocess.run(['sh', '-c', ' '.join([*prefix, 'setsid sleep 300 >/dev/null 2>&1 & echo $!'])],
                             capture_output=True, text=True, check=True).stdout)
    deadline = time.monotonic() + 10
    while os.getpgid(pid) != pid and time.monotonic() < deadline:
        time.sleep(0.02)
    return pid


def test_unverifiable_records_still_reap_tagged_processes(tmp_path):
    """收口复核 F1、F2：归属未明时，带工作树标记的进程照样回收，无标记的不碰，记录保留；没记下启动时刻也算归属未明。"""
    tag = str(tmp_path / 'wt')
    tagged_pid = detached(f'{drive.TAG_ENV}={tag}')
    plain_pid = detached()
    try:
        record = tmp_path / 'session.json'
        for content in ('{"state": "starting"}', json.dumps({'pgid': plain_pid, 'start_time': None})):
            record.write_text(content, encoding='utf-8')
            assert not drive.reap_recorded(record, tag) and record.read_text(encoding='utf-8') == content
        assert process_gone(tagged_pid) and not process_gone(plain_pid, wait=0.5)
    finally:
        for pid in (tagged_pid, plain_pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_run_command_keeps_the_record_pending_without_a_start_time(tmp_path, monkeypatch):
    """收口复核 F2：读不到组长的启动时刻，就不写进程组记录，保持“启动中”。"""
    written = []
    real_write = drive.write_record
    monkeypatch.setattr(drive, 'start_time', lambda pid: None)
    monkeypatch.setattr(drive, 'write_record', lambda record, data: written.append(data) or real_write(record, data))
    drive.run_command([sys.executable, '-c', 'pass'], tmp_path, 30, tmp_path / 'r', record=tmp_path / 'session.json')
    assert written == [{'state': 'starting'}]


def test_run_command_records_a_pending_session_before_starting(tmp_path, monkeypatch):
    """R5-03：先原子地记下“启动中”，再启动命令；启动之后记下进程组。"""
    record = tmp_path / 'rt' / 'session.json'
    seen = {}
    real = subprocess.Popen

    def spy(*args, **kwargs):
        seen['record'] = json.loads(record.read_text(encoding='utf-8'))
        return real(*args, **kwargs)
    monkeypatch.setattr(drive.subprocess, 'Popen', spy)
    result = drive.run_command([sys.executable, '-c', 'pass'], tmp_path, 30, tmp_path / 'r', record=record)
    assert seen['record'] == {'state': 'starting'} and result['exit_code'] == 0 and not record.exists()


def test_run_command_stops_a_running_session_when_asked(tmp_path):
    """R2-01：会话运行期间放下 STOP，驱动在 POLL_S 秒内整组终止它；启动前已叫停就不启动。"""
    pid_file = tmp_path / 'child.pid'
    t0 = time.monotonic()
    result = drive.run_command([sys.executable, '-c', SPAWNER, str(pid_file), '300'], tmp_path, 20, tmp_path / 'r',
                               lambda: 'manual' if pid_file.exists() else None)
    assert (result['stopped'], result['reaped'], result['timed_out']) == ('manual', True, False)
    assert time.monotonic() - t0 < 30 and process_gone(int(pid_file.read_text(encoding='utf-8')))
    marker = tmp_path / 'started'
    result = drive.run_command([sys.executable, '-c', f'open({str(marker)!r}, "w")'], tmp_path, 60, tmp_path / 's', lambda: 'signal')
    assert result['stopped'] == 'signal' and not marker.exists()


def test_run_command_reports_a_command_that_cannot_start(tmp_path):
    """R2-07：命令存在但不能执行，按启动失败（126）计入失败，由驱动按同一根因停下并写 stop.json。"""
    script = tmp_path / 'claude'
    script.write_text('#!/bin/sh\n', encoding='utf-8')
    script.chmod(0o644)
    record = tmp_path / 'session.json'
    result = drive.run_command([str(script)], tmp_path, 10, tmp_path / 'r', record=record)
    assert result['exit_code'] == 126 and 'Permission' in (tmp_path / 'r.err').read_text(encoding='utf-8')
    assert not record.exists()  # 没有启动成功，就不留“启动中”的记录挡住下一次
    assert drive.failure_cause({**result, 'subtype': None}) == 'exit 126'


FAKE_CHECKPOINT = '''import importlib.util, json, os, sys
from pathlib import Path
probe = os.environ.get('ZC_TEST_PROBE')  # 记下检查点运行时遗留的会话还在不在
if probe:
    pid = Path(probe + '.pid').read_text().strip()
    try:  # the process may be reaped between open and read (ESRCH), which also means gone
        alive = Path('/proc/' + pid + '/stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z'
    except (FileNotFoundError, ProcessLookupError):
        alive = False
    Path(probe).write_text('alive' if alive else 'gone')
spec = importlib.util.spec_from_file_location('a', {approvals!r})
m = sys.modules.setdefault('a', importlib.util.module_from_spec(spec))
spec.loader.exec_module(m)
root = Path(sys.argv[sys.argv.index('--root') + 1])
print(json.dumps({{'decision': 'continue', 'reason': '假的', 'authority_digest': m.digest_of(m.authority(m.disk_reader(root)))}}))
'''


def fake_driver_env(tmp_path, mode=''):
    """一个假的工作树：检查点总是继续（输出真实的授权摘要），claude 是一个派生子进程后长睡的脚本。"""
    root, git = drive_repo(tmp_path)
    (root / 'scripts').mkdir()
    (root / 'scripts/checkpoint.py').write_text(FAKE_CHECKPOINT.format(approvals=str(R / 'scripts/approvals.py')), encoding='utf-8')
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    fake = bin_dir / 'claude'
    extra = f', "{mode}"' if mode else ''
    fake.write_text(f'#!{sys.executable}\nimport sys\nsys.argv[1:] = [{str(tmp_path / "child.pid")!r}, "300"{extra}]\n' + SPAWNER,
                    encoding='utf-8')
    fake.chmod(0o755)
    env = {**os.environ, 'PATH': f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    return root, env, [sys.executable, '-I', str(R / 'scripts/drive.py'), '--root', str(root)]


def start_driver(tmp_path, cmd, env):
    first = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not (tmp_path / 'child.pid').exists() and time.monotonic() < deadline and first.poll() is None:
        time.sleep(0.1)
    if not (tmp_path / 'child.pid').exists():
        first.kill()
        pytest.fail(str(first.communicate(timeout=5)))
    return first


@pytest.mark.parametrize('mode', ['setsid', 'cleanenv'])
def test_a_restarted_driver_reaps_the_session_of_a_killed_one(tmp_path, mode):
    """R3-02、R4-03：驱动被 SIGKILL 后锁随之释放，它的会话还在：另开会话但带着标记的子进程，或留在原进程组里但清掉了
    环境变量的子进程。新驱动按标记与记下的进程组先回收它们，再跑检查点。"""
    root, env, cmd = fake_driver_env(tmp_path, mode)
    first = start_driver(tmp_path, cmd, env)
    first.kill()
    first.communicate(timeout=30)
    child = int((tmp_path / 'child.pid').read_text(encoding='utf-8'))
    assert not process_gone(child, wait=0.5)  # 遗留的会话确实还在
    probe = tmp_path / 'child'  # 假检查点读 child.pid，把结果写到 child
    second = subprocess.run([*cmd, '--dry-run'], env={**env, 'ZC_TEST_PROBE': str(probe)}, capture_output=True, text=True, timeout=120)
    assert second.returncode == 0, second.stderr
    assert probe.read_text(encoding='utf-8') == 'gone'  # 启动时先回收，检查点运行时遗留的会话已经不在
    assert process_gone(child) and not drive.tagged(str(root))


def test_drive_main_holds_a_lock_and_reaps_the_session_on_sigterm(tmp_path):
    """R1-02、R1-08、R2-04：同一工作树的第二个驱动不启动；驱动收到 SIGTERM 时整组终止会话并记下原因。"""
    root, env, cmd = fake_driver_env(tmp_path)
    first = start_driver(tmp_path, cmd, env)
    try:
        runs = sorted(p.name for p in (root / drive.RUNTIME).iterdir() if p.is_dir())
        second = subprocess.run([*cmd, '--dry-run'], env=env, capture_output=True, text=True, timeout=60)
        assert second.returncode == 1 and '已经有驱动在运行' in second.stderr
        assert sorted(p.name for p in (root / drive.RUNTIME).iterdir() if p.is_dir()) == runs
        first.send_signal(signal.SIGTERM)
        first.communicate(timeout=60)
    finally:
        if first.poll() is None:
            first.kill()
    assert first.returncode == 1
    assert json.loads((root / drive.RUNTIME / runs[0] / 'stop.json').read_text(encoding='utf-8'))['reason'] == 'signal'
    assert process_gone(int((tmp_path / 'child.pid').read_text(encoding='utf-8')))
    assert not list(root.rglob('__pycache__'))  # R2-08：只写 reports/runtime/drive/


def test_drive_starts_sessions_with_the_resume_prompt_of_goal(monkeypatch, tmp_path):
    """恢复提示词与 goal.md 的一字不差；无人值守会话沿用人给代理的权限模式（人 2026-11-30 决定）。"""
    goal = (R / 'goal.md').read_text(encoding='utf-8')
    assert f'“{drive.RESUME_PROMPT}”' in goal
    seen = {}
    monkeypatch.setattr(drive, 'run_command', lambda cmd, cwd, timeout, prefix, stop, tag, record: seen.update(cmd=cmd, tag=tag) or
                        {'exit_code': 0, 'timed_out': False, 'reaped': True, 'stopped': None})
    drive.run_session(tmp_path, 42, 40, tmp_path / 'r', lambda: None)
    assert seen['cmd'][:3] == ['claude', '-p', drive.RESUME_PROMPT]
    assert seen['cmd'][seen['cmd'].index('--permission-mode') + 1] == 'bypassPermissions'


def test_session_context_hook_injects_state_and_checkpoint(monkeypatch):
    """R4-05：输出格式按子进程核对；检查点结论用宽的时限在进程内核对，不让 G0 依赖这台机器 10 秒内跑完历史核验。"""
    proc = subprocess.run([sys.executable, '-I', str(R / '.claude/hooks/session_context.py')], capture_output=True, text=True,
                          env={**os.environ, 'CLAUDE_PROJECT_DIR': str(R)}, timeout=120)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)['hookSpecificOutput']
    state = json.loads((R / '.ai/state.json').read_text(encoding='utf-8'))
    assert out['hookEventName'] == 'SessionStart' and f"当前任务：{state['current_task']}" in out['additionalContext']
    hook = load_path(R / '.claude/hooks/session_context.py', 'zc_session_context_real')
    monkeypatch.setattr(hook, 'CHECKPOINT_TIMEOUT_S', 300)
    line = hook.checkpoint_line(R)  # R5-05：仓库处在任何里程碑（含全部出关）都要通过
    assert re.match(r'检查点：(continue|stop|done)；当前里程碑 ', line), line


def test_session_context_hook_does_not_block_without_state(tmp_path):
    proc = subprocess.run([sys.executable, '-I', str(R / '.claude/hooks/session_context.py')], capture_output=True, text=True,
                          env={**os.environ, 'CLAUDE_PROJECT_DIR': str(tmp_path)}, timeout=120)
    assert proc.returncode == 0 and '读不到 .ai/state.json' in json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']


def test_session_context_hook_runs_on_startup_resume_and_compact():
    settings = json.loads((R / '.claude/settings.json').read_text(encoding='utf-8'))
    entries = settings['hooks']['SessionStart']
    assert any(set(e['matcher'].split('|')) >= {'startup', 'resume', 'compact'}
               and any('session_context.py' in h['command'] and h['command'].startswith('python3 -I') for h in e['hooks'])
               for e in entries), entries


@pytest.mark.parametrize('decision', ['continue', 'stop', 'done'])
def test_session_context_hook_shows_each_checkpoint_decision(tmp_path, decision):
    """R5-05：钩子如实呈现检查点的三种结论。"""
    (tmp_path / '.ai').mkdir()
    (tmp_path / '.ai/state.json').write_text('{"current_task": "T018"}', encoding='utf-8')
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/checkpoint.py').write_text(
        f'import json\nprint(json.dumps({{"decision": "{decision}", "current_milestone": "M0", "reason": "原因"}}))\n', encoding='utf-8')
    hook = load_path(R / '.claude/hooks/session_context.py', f'zc_sc_{decision}')
    assert f'检查点：{decision}；当前里程碑 M0' in hook.context(tmp_path)


@pytest.mark.parametrize('state,expect', [
    ({'current_task': 'T018', 'blockers': True}, 'blockers 应为列表'),
    ({'current_task': 'T018', 'blockers': ['PR #9 等人合并']}, '受阻（格式不对）'),
    (['not', 'an', 'object'], '不是 JSON 对象'),
])
def test_session_context_hook_survives_malformed_state(tmp_path, state, expect):
    """R1-09：状态字段类型不对时说明哪一项坏了，可读的字段照常注入，检查点照常查询。"""
    (tmp_path / '.ai').mkdir()
    (tmp_path / '.ai/state.json').write_text(json.dumps(state), encoding='utf-8')
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/checkpoint.py').write_text(
        'import json\nprint(json.dumps({"decision": "continue", "current_milestone": "M0", "reason": "假的"}))\n', encoding='utf-8')
    proc = subprocess.run([sys.executable, '-I', str(R / '.claude/hooks/session_context.py')], capture_output=True, text=True,
                          env={**os.environ, 'CLAUDE_PROJECT_DIR': str(tmp_path)}, timeout=120)
    assert proc.returncode == 0, proc.stderr
    text = json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']
    assert expect in text and '检查点：continue；当前里程碑 M0' in text
    assert isinstance(state, list) or '当前任务：T018' in text


def test_session_context_hook_does_not_wait_for_a_slow_checkpoint(tmp_path, monkeypatch):
    """R3-05：检查点慢时，钩子按短时限放弃，照样注入可读的状态。"""
    hook = load_path(R / '.claude/hooks/session_context.py', 'zc_session_context')
    monkeypatch.setattr(hook, 'CHECKPOINT_TIMEOUT_S', 1)
    (tmp_path / '.ai').mkdir()
    (tmp_path / '.ai/state.json').write_text('{"current_task": "T018", "next_action": "继续"}', encoding='utf-8')
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'scripts/checkpoint.py').write_text('import time\ntime.sleep(60)\n', encoding='utf-8')
    t0 = time.monotonic()
    text = hook.context(tmp_path)
    assert time.monotonic() - t0 < 15 and '当前任务：T018' in text and '检查点没有给出结论' in text
    assert hook.CHECKPOINT_TIMEOUT_S == 1 and 0 < load_path(R / '.claude/hooks/session_context.py', 'zc_sc2').CHECKPOINT_TIMEOUT_S <= 15
