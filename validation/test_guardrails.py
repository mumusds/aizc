"""T062 的护栏：改合同必须写 ADR（scripts/check_contract_adr.py），里程碑检查点让代理在该停的地方停下（scripts/checkpoint.py）。"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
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


adr_check = load('check_contract_adr')
checkpoint = load('checkpoint')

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


def test_product_code_needs_no_adr(repo):
    repo.write('backend/app.py', 'x = 2\n')
    repo.commit('code')
    assert repo.check() == []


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
    for m in reports:
        (tmp_path / f'reports/evidence/milestone-{m}.md').write_text('报告\n', encoding='utf-8')
    return tmp_path


def approvals(approved=(), violations=()):
    return SimpleNamespace(mode='configured', violations=list(violations), approved={m: m in approved for m in ('M0', 'M1', 'M2')})


def passed(root):
    """把 root 变成有一个提交的仓库，返回这个提交上全部 PASS 的门禁结果。"""
    if checkpoint.head_commit(root) is None:
        env = {**os.environ, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        for args in (['init', '-q'], ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'x']):
            subprocess.run(['git', *args], cwd=root, env=env, check=True, capture_output=True)
    return {'commit': checkpoint.head_commit(root), 'results': {'G0': 'PASS', 'G2': 'PASS'}}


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


def test_hard_checkpoint_stops_until_a_valid_approval(tmp_path):
    root = world(tmp_path, [task('T1', 'M0', 'done'), task('T4', 'M1', 'done'), task('T5', 'M2', deps=['T4'])], reports=['M0', 'M1'])
    out = checkpoint.evaluate(root, passed(root), approvals())
    assert (out['decision'], out['current_milestone'], out['allowed_tasks']) == ('stop', 'M1', [])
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
    out = checkpoint.evaluate(root, passed(root), approvals(approved=['M1']))
    assert out['decision'] == 'done'


def test_exit_codes_tell_a_driver_what_to_do():
    assert (checkpoint.CONTINUE, checkpoint.STOP, checkpoint.DONE, checkpoint.ERROR) == (0, 2, 3, 1)
