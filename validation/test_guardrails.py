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


@pytest.mark.parametrize('appended', [
    '\n## ADR-001｜甲｜接受\n\n重复的编号。\n',   # 已有编号
    '\n## ADR-002\n',                              # 没有标题与状态
    '\n## ADR-002｜乙｜接受\n',                     # 没有正文
])
def test_a_contract_change_needs_a_real_new_record(repo, appended):
    """重复编号、空标题、没有正文都不算新的决定记录（PR #7 审核 R06）。"""
    repo.write('contracts/enums.json', '{"a": 1}\n')
    repo.write('docs/26_ADR.md', ADR_TEXT + appended)
    repo.commit('fake ADR')
    assert repo.check(), appended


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


# ---------------------------------------------------------------- CI 与代码所有者


def test_ci_runs_the_spec_profiles_before_anything_else():
    """T062：第一步是 docs、reference、design 三档；其余作业等它通过（PR #7 审核 R05）。"""
    import yaml

    ci = yaml.safe_load((R / '.github/workflows/ci.yml').read_text(encoding='utf-8'))
    jobs = ci['jobs']
    first = [s.get('run', '') for s in jobs['spec']['steps'] if 'run' in s]
    profiles = [cmd for cmd in first if 'scripts/verify.py --profile' in cmd]
    assert [p.split()[-1] for p in profiles[:3]] == ['docs', 'reference', 'design']
    for name, job in jobs.items():
        if name != 'spec':
            assert 'spec' in ([job['needs']] if isinstance(job.get('needs'), str) else job.get('needs', [])), name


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
