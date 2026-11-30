"""批准只认人签名的提交（ADR-018）：在临时仓库里用一次性 SSH 密钥演练 scripts/approvals.py 的每条规则。"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

R = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('approvals', R / 'scripts/approvals.py')
approvals = importlib.util.module_from_spec(spec)
sys.modules['approvals'] = approvals  # dataclass 需要模块已登记
spec.loader.exec_module(approvals)
spec_gates = importlib.util.spec_from_file_location('run_gates', R / 'scripts/run_gates.py')
gates_runner = importlib.util.module_from_spec(spec_gates)
spec_gates.loader.exec_module(gates_runner)

pytestmark = pytest.mark.skipif(not (shutil.which('git') and shutil.which('ssh-keygen')), reason='需要 git 与 ssh-keygen')

APPROVALS = {'production_changes': False, 'public_deployment': False, 'extra_billable_test_api_calls': False,
             'external_private_content_transfer': False, 'merge_to_main': False, 'notes': '人改'}
BUDGET = {'max_iterations_per_session': 40, 'notes': '约定'}
DECISIONS = {'decisions': [{'id': 'D01', 'statement': '独立代码库'}]}


def checkpoints(**approved):
    return {'milestones': [{'id': m, 'checkpoint': 'hard' if m == 'M1' else 'soft', 'gates': ['G0'],
                            'approved_at': approved.get(m), 'approved_by': 'owner' if approved.get(m) else None,
                            'approved_commit': '0' * 40 if approved.get(m) else None}
                           for m in ('M0', 'M1')]}


class Repo:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.env = {**os.environ, 'GIT_CONFIG_GLOBAL': str(path / '.gitconfig-test'), 'GIT_CONFIG_NOSYSTEM': '1'}
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 'agent')
        self.git('config', 'user.email', 'agent@vm.invalid')
        self.write('.ai/approvals.json', APPROVALS)
        self.write('.ai/budget.json', BUDGET)
        self.write('.ai/checkpoints.json', checkpoints())
        self.write('contracts/decisions.json', DECISIONS)
        (path / '.ai/approvers').write_text('# 未配置\n', encoding='utf-8')
        self.commit('baseline')

    def git(self, *args: str) -> str:
        return subprocess.run(['git', *args], cwd=self.path, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def write(self, rel: str, obj) -> None:
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def commit(self, message: str, key: Path | None = None) -> str:
        self.git('add', '-A')
        sign = ['-c', 'gpg.format=ssh', '-c', f'user.signingkey={key}'] if key else []
        self.git(*sign, 'commit', '-q', *(['-S'] if key else []), '-m', message)
        return self.git('rev-parse', 'HEAD')

    def approve(self, key: Path, signer: Path) -> str:
        """签名人配置自己的公钥并签名这个提交。"""
        pub = Path(f'{signer}.pub').read_text(encoding='utf-8').split()
        (self.path / '.ai/approvers').write_text(f'# 签名人\nowner@example.com namespaces="git" {pub[0]} {pub[1]}\n', encoding='utf-8')
        return self.commit('owner configures approvers', key)

    def check(self, **env: str):
        return approvals.check(self.path, env=env)


@pytest.fixture
def keys(tmp_path):
    out = {}
    for name in ('owner', 'agent'):
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', name, '-f', str(tmp_path / name)], check=True)
        out[name] = tmp_path / name
    return out


@pytest.fixture
def repo(tmp_path):
    work = tmp_path / 'repo'
    work.mkdir()
    return Repo(work)


def test_unconfigured_keeps_the_old_rule(repo):
    assert repo.check().violations == []
    repo.write('.ai/approvals.json', {**APPROVALS, 'merge_to_main': True})
    repo.commit('merge switch')
    report = repo.check()
    assert report.mode == 'unconfigured' and report.violations == [] and report.approvals['merge_to_main'] is True
    repo.write('.ai/checkpoints.json', checkpoints(M1='2026-12-01T09:30:00Z'))
    repo.commit('agent approves M1')
    report = repo.check()
    assert any('检查点不能批准' in v for v in report.violations) and report.approved['M1'] is False
    repo.write('.ai/checkpoints.json', checkpoints())
    repo.write('.ai/approvals.json', {**APPROVALS, 'public_deployment': True})
    assert any('public_deployment' in v for v in repo.check().violations)


def test_owner_signed_approval_is_effective(repo, keys):
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/checkpoints.json', checkpoints(M1='2026-12-01T09:30:00Z'))
    repo.commit('owner approves M1', keys['owner'])
    report = repo.check()
    assert report.mode == 'configured' and report.violations == [] and report.approved == {'M0': False, 'M1': True}


def apply_change(repo, keys, change):
    if change == 'approve':
        repo.write('.ai/checkpoints.json', checkpoints(M1='2026-12-01T09:30:00Z'))
    elif change == 'budget':
        repo.write('.ai/budget.json', {**BUDGET, 'max_iterations_per_session': 400})
    elif change == 'hard-to-soft':
        cp = checkpoints()
        cp['milestones'][1]['checkpoint'] = 'soft'
        repo.write('.ai/checkpoints.json', cp)
    elif change == 'decisions':
        repo.write('contracts/decisions.json', {'decisions': [{'id': 'D01', 'statement': '改了'}]})
    else:  # 代理把自己的公钥加进签名人
        pub = Path(f"{keys['agent']}.pub").read_text(encoding='utf-8').split()
        with (repo.path / '.ai/approvers').open('a', encoding='utf-8') as fh:
            fh.write(f'agent@vm.invalid namespaces="git" {pub[0]} {pub[1]}\n')


@pytest.mark.parametrize('signing', ['unsigned', 'agent-key'])
@pytest.mark.parametrize('change', ['approve', 'budget', 'hard-to-soft', 'decisions', 'approvers'])
def test_unsigned_or_agent_signed_changes_are_rejected(repo, keys, change, signing):
    repo.approve(keys['owner'], keys['owner'])
    apply_change(repo, keys, change)
    repo.commit(f'{change} by agent', None if signing == 'unsigned' else keys['agent'])
    report = repo.check()
    assert any('没有由签名人签名' in v for v in report.violations), report.violations
    assert report.approved['M1'] is False and report.approvals['merge_to_main'] is False  # 有违规时一律不生效


def test_changes_outside_the_authority_content_need_no_signature(repo, keys):
    repo.approve(keys['owner'], keys['owner'])
    approvals_file = {**APPROVALS, 'notes': '代理补了说明'}
    repo.write('.ai/approvals.json', approvals_file)
    (repo.path / 'README.md').write_text('代码\n', encoding='utf-8')
    repo.commit('agent work')
    assert repo.check().violations == []


def test_root_must_be_signed_by_a_key_it_lists(repo, keys):
    repo.approve(keys['agent'], keys['owner'])  # 列的是 owner，签名用的是 agent 的私钥
    assert any('配置签名人的提交' in v for v in repo.check().violations)


def test_uncommitted_authority_changes_are_rejected(repo, keys):
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/checkpoints.json', checkpoints(M1='2026-12-01T09:30:00Z'))
    report = repo.check()
    assert any('未提交的授权改动' in v for v in report.violations) and report.approved['M1'] is False


def test_authority_brought_in_by_a_merge_needs_the_owners_signature(repo, keys):
    """只认 main 第一父链：合并带进来的授权改动，合并提交本身要由人签名；网页合并那样的未签名合并不算（ADR-026）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.git('switch', '-q', '-c', 'owner-approval')
    repo.write('.ai/checkpoints.json', checkpoints(M1='2026-12-01T09:30:00Z'))
    repo.commit('owner approves M1', keys['owner'])
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '-m', 'merge owner approval without a signature', 'owner-approval')
    report = repo.check()
    assert any('合并提交' in v for v in report.violations) and report.approved['M1'] is False
    repo.git('reset', '-q', '--hard', 'HEAD^')
    repo.git('-c', 'gpg.format=ssh', '-c', f"user.signingkey={keys['owner']}", 'merge', '-q', '-S', '--no-ff', '-m', 'owner merges the approval with a signature', 'owner-approval')
    assert repo.check().violations == [] and repo.check().approved['M1'] is True
    # 合并时手工把预算改了：两个父提交都没有这个值
    repo.git('switch', '-q', '-c', 'side')
    (repo.path / 'x.txt').write_text('x\n', encoding='utf-8')
    repo.commit('side work')
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '--no-commit', 'side')
    repo.write('.ai/budget.json', {**BUDGET, 'max_iterations_per_session': 400})
    repo.git('add', '-A')
    repo.git('commit', '-q', '-m', 'merge side')
    assert any('合并提交' in v for v in repo.check().violations)


def test_pinned_fingerprints_reject_other_keys(repo, keys):
    repo.approve(keys['owner'], keys['owner'])
    owner = subprocess.run(['ssh-keygen', '-lf', f"{keys['owner']}.pub"], check=True, capture_output=True, text=True).stdout.split()[1]
    agent = subprocess.run(['ssh-keygen', '-lf', f"{keys['agent']}.pub"], check=True, capture_output=True, text=True).stdout.split()[1]
    assert repo.check(ZC_APPROVER_FINGERPRINTS=owner).violations == []
    assert any('ZC_APPROVER_FINGERPRINTS' in v for v in repo.check(ZC_APPROVER_FINGERPRINTS=agent).violations)


def fingerprint(key: Path) -> str:
    return subprocess.run(['ssh-keygen', '-lf', f'{key}.pub'], check=True, capture_output=True, text=True).stdout.split()[1]


@pytest.mark.parametrize('how', ['emptied-and-committed', 'deleted-and-committed', 'emptied-in-worktree'])
def test_once_configured_the_history_is_always_checked(repo, keys, how):
    """清空或删掉签名人不能让仓库退回未配置模式，绕过签名核验（审核 R01）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/budget.json', {**BUDGET, 'max_iterations_per_session': 400})
    approvers = repo.path / '.ai/approvers'
    if how.startswith('emptied'):
        approvers.write_text('# 清空了\n', encoding='utf-8')
    else:
        approvers.unlink()
    if how.endswith('committed'):
        repo.commit('agent drops the approvers')
    report = repo.check(ZC_APPROVER_FINGERPRINTS=fingerprint(keys['owner']))
    assert report.mode == 'configured' and report.violations, report.violations
    assert report.approvals['merge_to_main'] is False


def test_pinned_fingerprints_cover_every_signature_in_the_chain(repo, keys):
    """固定指纹时，根提交和每次轮换都必须由固定的密钥签名，不只看最后的签名人文件（审核 R02）。"""
    repo.approve(keys['agent'], keys['agent'])  # 代理自己生成密钥、自签根提交
    repo.write('.ai/approvals.json', {**APPROVALS, 'public_deployment': True})
    repo.commit('agent approves itself', keys['agent'])
    pub = Path(f"{keys['owner']}.pub").read_text(encoding='utf-8').split()
    (repo.path / '.ai/approvers').write_text(f'owner@example.com namespaces="git" {pub[0]} {pub[1]}\n', encoding='utf-8')
    repo.commit('agent rotates to the owner key', keys['agent'])
    report = repo.check(ZC_APPROVER_FINGERPRINTS=fingerprint(keys['owner']))
    assert report.violations and report.approvals['public_deployment'] is False, report.violations


def test_milestone_fields_beyond_approval_are_authority_content(repo, keys):
    """检查点的范围、退出条件也属于人掌握的设置（与清单不收这几个文件配套）。"""
    repo.approve(keys['owner'], keys['owner'])
    cp = checkpoints()
    cp['milestones'][0]['exit_criteria'] = ['随便过']
    repo.write('.ai/checkpoints.json', cp)
    repo.commit('agent weakens the exit criteria')
    assert any('没有由签名人签名' in v for v in repo.check().violations)


@pytest.mark.skipif(not shutil.which('gpg'), reason='需要 gpg')
def test_a_trusted_openpgp_signature_is_not_an_approver_signature(repo, keys, tmp_path, monkeypatch):
    """git 按签名本身的格式选验签后端：本机信任的 OpenPGP 签名会让 verify-commit 返回 0，但它不是签名人文件里的 SSH 密钥（PR #7 审核 R2-05）。"""
    repo.approve(keys['owner'], keys['owner'])
    home = tmp_path / 'gnupg'
    home.mkdir(mode=0o700)
    monkeypatch.setenv('GNUPGHOME', str(home))
    repo.env['GNUPGHOME'] = str(home)
    subprocess.run(['gpg', '--batch', '--passphrase', '', '--quick-gen-key', 'agent <agent@vm.invalid>', 'ed25519', 'sign', 'never'],
                   check=True, capture_output=True, env=repo.env)
    fpr = next(ln.split(':')[9] for ln in subprocess.run(['gpg', '--list-secret-keys', '--with-colons'], check=True, capture_output=True,
                                                          text=True, env=repo.env).stdout.splitlines() if ln.startswith('fpr'))
    repo.write('.ai/approvals.json', {**APPROVALS, 'public_deployment': True})
    repo.git('add', '-A')
    repo.git('-c', 'gpg.format=openpgp', '-c', f'user.signingkey={fpr}', 'commit', '-q', '-S', '-m', 'agent approves with gpg')
    assert subprocess.run(['git', 'verify-commit', 'HEAD'], cwd=repo.path, env=repo.env, capture_output=True).returncode == 0
    report = repo.check()
    assert any('没有由签名人签名' in v for v in report.violations) and report.approvals['public_deployment'] is False


def test_reordering_milestones_is_an_authority_change(repo, keys):
    """检查点按数组顺序推进，交换里程碑顺序也要人签名（PR #7 审核 R3-04）。"""
    repo.approve(keys['owner'], keys['owner'])
    cp = checkpoints()
    cp['milestones'].reverse()
    repo.write('.ai/checkpoints.json', cp)
    repo.commit('agent swaps M0 and M1')
    assert any('没有由签名人签名' in v for v in repo.check().violations)


def test_duplicate_milestone_ids_are_rejected(repo):
    cp = checkpoints()
    cp['milestones'].append(dict(cp['milestones'][0]))
    repo.write('.ai/checkpoints.json', cp)
    assert any('重复' in v for v in repo.check().violations)


def test_the_trust_root_is_on_the_first_parent_line_of_main(repo, keys):
    """签名人要在 main 上直接签名配置；合并进来的未签名配置不能当信任根。配置之后合进普通 PR 不算违规（ADR-026）。"""
    repo.git('switch', '-q', '-c', 'owner-config')
    repo.approve(keys['owner'], keys['owner'])
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '-m', 'merge the approver configuration without a signature', 'owner-config')
    assert any('配置签名人的提交' in v for v in repo.check().violations)
    repo.git('reset', '-q', '--hard', 'HEAD^')
    repo.git('switch', '-q', '-c', 'feature')
    (repo.path / 'feature.txt').write_text('普通产品改动\n', encoding='utf-8')
    repo.commit('feature work')
    repo.git('switch', '-q', 'main')
    repo.approve(keys['owner'], keys['owner'])
    repo.git('merge', '-q', '--no-ff', '-m', 'merge a product PR', 'feature')
    report = repo.check()
    assert report.mode == 'configured' and report.violations == [], report.violations


def test_malformed_approval_fields_are_rejected(repo):
    cp = checkpoints()
    cp['milestones'][0]['approved_at'] = '明天'
    repo.write('.ai/checkpoints.json', cp)
    violations = repo.check().violations
    assert any('同时为空或同时填写' in v for v in violations) and any('不是 UTC 时间' in v for v in violations)


def billing(on: bool) -> dict:
    return {**APPROVALS, 'extra_billable_test_api_calls': on}


def test_another_revision_is_checked_on_its_own_history(repo, keys):
    """核验指定的提交（如刚取到的 origin/main），不看工作区：签名撤回之后，未签名的回退不能恢复授权（C-02）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/approvals.json', billing(True))
    granted = repo.commit('owner allows billable test calls', keys['owner'])
    repo.write('.ai/approvals.json', billing(False))
    repo.commit('owner withdraws it', keys['owner'])
    repo.write('.ai/approvals.json', billing(True))
    reverted = repo.commit('unsigned revert')
    at_revert = approvals.check(repo.path, env={}, rev=reverted)
    assert any('没有由签名人签名' in v for v in at_revert.violations)
    assert at_revert.approvals['extra_billable_test_api_calls'] is False
    repo.write('.ai/budget.json', {**BUDGET, 'max_iterations_per_session': 400})  # 工作区的改动不影响对别的提交的核验
    at_grant = approvals.check(repo.path, env={}, rev=granted)
    assert at_grant.violations == [] and at_grant.approvals['extra_billable_test_api_calls'] is True


def test_live_gate_needs_the_verified_billing_approval_on_main(repo, keys, tmp_path, monkeypatch):
    """G5 启动前对 origin 上的 main 做签名核验：撤回之后误合入的未签名回退，把原值改回 true 也不算（C-02）。"""
    monkeypatch.setenv('ZC_APPROVER_FINGERPRINTS', fingerprint(keys['owner']))  # 执行器读进程环境；CI 设了仓库自己的指纹（R1-02）
    repo.approve(keys['owner'], keys['owner'])
    repo.write('quality/gates.json', {'gates': [{'id': 'G5', 'commands': [[sys.executable, '-c', 'open("live-ran", "w").write("x")']],
                                                 'required_paths': ['.ai'], 'requires_live': True}]})
    (repo.path / '.gitignore').write_text('reports/runtime/\nlive-ran\n', encoding='utf-8')
    repo.write('.ai/approvals.json', billing(True))
    repo.commit('owner allows billable test calls', keys['owner'])
    origin = tmp_path / 'origin.git'
    repo.git('clone', '-q', '--bare', str(repo.path), str(origin))
    repo.git('remote', 'add', 'origin', str(origin))
    env = {'TECHVAULT_RUN_LIVE_TESTS': '1'}

    def run(run_id: str) -> dict:
        return gates_runner.run(repo.path, ['G5'], repo.path / 'quality/gates.json', run_id, env=env)

    assert run('granted')['results'] == {'G5': 'PASS'}
    (repo.path / 'live-ran').unlink()
    repo.git('branch', 'work')  # 工作分支停在授权有效的提交上
    repo.write('.ai/approvals.json', billing(False))
    repo.commit('owner withdraws it', keys['owner'])
    repo.write('.ai/approvals.json', billing(True))
    repo.commit('unsigned revert merged by mistake')
    repo.git('push', '-q', 'origin', 'main')
    repo.git('switch', '-q', 'work')
    pushed = repo.git('rev-parse', 'refs/remotes/origin/main')
    repo.git('branch', '-f', 'main', 'work')  # 本地 main 与工作分支都还是有效的授权，只有 origin/main 带着未签名的回退
    # 本地核验以 origin/main 为准（优先于本地 main）：未签名的回退让所有授权按否处理（ADR-026，R2-03）
    local = repo.check()
    assert (local.main_ref, local.main_sha) == ('refs/remotes/origin/main', pushed)
    assert local.approvals['extra_billable_test_api_calls'] is False
    report = run('reverted')
    assert report['results'] == {'G5': 'NOT_RUN'} and not (repo.path / 'live-ran').exists(), report['gates']['G5']['reason']
    assert 'origin 上 main' in report['gates']['G5']['reason']  # 拒绝来自对 origin/main 的核验，不只是本地（R1-04）


@pytest.mark.parametrize('text', ['null\n', '[]\n', '{"milestones": "M1"}\n', '{"milestones": [1]}\n',
                                  '{"milestones": [{"id": ["M1"]}]}\n', '{"milestones": [{"id": ""}]}\n'])
def test_malformed_authority_files_are_violations_not_crashes(repo, text):
    """授权文件是合法 JSON 但结构不对：记为违规、所有授权按否处理，不抛异常（R1-05）。"""
    target = '.ai/approvals.json' if 'milestones' not in text else '.ai/checkpoints.json'
    (repo.path / target).write_text(text, encoding='utf-8')
    head = repo.commit('malformed authority file')
    for report in (repo.check(), approvals.check(repo.path, env={}, rev=head)):
        assert any('无法解析' in v for v in report.violations), report.violations
        assert not any(report.approvals.values()) and not any(report.approved.values())


def test_a_moving_reference_is_read_at_one_commit(repo, keys, monkeypatch):
    """核验一个会移动的引用名：先解析成提交号，授权文件与历史都取自同一个提交（R1-04）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/approvals.json', billing(True))
    granted = repo.commit('owner allows billable test calls', keys['owner'])
    repo.git('update-ref', 'refs/remotes/origin/main', granted)
    repo.write('.ai/approvals.json', billing(False))
    unsigned = repo.commit('unsigned change')
    original = approvals.Git.lines

    def moving(self, *args):  # 核验进行到一半时，另一次抓取把引用移到了别的提交
        self.run('update-ref', 'refs/remotes/origin/main', unsigned)
        return original(self, *args)
    monkeypatch.setattr(approvals.Git, 'lines', moving)
    report = approvals.check(repo.path, env={}, rev='refs/remotes/origin/main')
    assert report.violations == [] and report.approvals['extra_billable_test_api_calls'] is True, report.violations


def test_a_revision_that_does_not_exist_is_a_violation(repo):
    """要核验的提交解析不了（引用不存在或已删除）：不能报告核验通过（R2-05）。"""
    report = approvals.check(repo.path, env={}, rev='refs/heads/missing')
    assert report.violations and report.as_dict()['ok'] is False


def test_an_approval_names_the_commit_it_approves(repo):
    """批准的三个字段同时填写；approved_commit 是提交号（ADR-021）。"""
    cp = checkpoints(M1='2026-12-01T09:30:00Z')
    cp['milestones'][1]['approved_commit'] = None
    repo.write('.ai/checkpoints.json', cp)
    assert any('同时为空或同时填写' in v for v in repo.check().violations)
    cp['milestones'][1]['approved_commit'] = 'HEAD'
    repo.write('.ai/checkpoints.json', cp)
    assert any('approved_commit' in v and '提交号' in v for v in repo.check().violations)


def test_a_signed_typo_in_history_does_not_lock_the_authority(repo, keys):
    """人签名写错了里程碑编号，又签名改回来：错的那一版判违规，改正之后授权恢复（R3-04）。"""
    repo.approve(keys['owner'], keys['owner'])
    cp = checkpoints()
    cp['milestones'][1]['id'] = 1
    repo.write('.ai/checkpoints.json', cp)
    typo = repo.commit('owner mistypes a milestone id', keys['owner'])
    assert any('无法解析' in v for v in repo.check().violations)
    repo.write('.ai/checkpoints.json', checkpoints())
    repo.commit('owner fixes the milestone id', keys['owner'])
    assert repo.check().violations == []
    assert any('无法解析' in v for v in approvals.check(repo.path, env={}, rev=typo).violations)


def test_the_report_carries_the_records_it_verified(repo):
    """核验结果带着它读到的里程碑记录，检查点只用这一份（R3-01）。"""
    report = repo.check()
    assert report.checkpoints == checkpoints()['milestones']


def test_a_merge_cannot_undo_a_signed_change_from_the_other_side(repo, keys):
    """main 上签名撤回了计费授权；合并旧分支时取了旧分支的授权文件，等于撤销了撤权：判违规（R4-01）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/approvals.json', billing(True))
    repo.commit('owner allows billable test calls', keys['owner'])
    repo.git('branch', 'old')
    repo.write('.ai/approvals.json', billing(False))
    repo.commit('owner withdraws it', keys['owner'])
    repo.git('switch', '-q', 'old')
    (repo.path / 'x.txt').write_text('x\n', encoding='utf-8')
    repo.commit('work on the old branch')
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '--no-commit', 'old')
    repo.write('.ai/approvals.json', billing(True))  # 误选了旧分支的授权文件
    repo.git('add', '-A')
    repo.git('commit', '-q', '-m', 'merge the old branch, keeping its approvals')
    report = repo.check()
    assert any('合并提交' in v for v in report.violations) and report.approvals['extra_billable_test_api_calls'] is False
    repo.git('reset', '-q', '--hard', 'HEAD^')
    repo.git('merge', '-q', '--no-ff', '-m', 'merge the old branch', 'old')  # 正常合并保留撤权
    assert repo.check().violations == []


def test_a_broken_signed_file_replaced_without_a_signature_is_caught(repo, keys):
    """人签名提交了一份损坏的检查点文件，之后未签名的提交把它换成合法的空列表：这次改动仍要签名（R4-03）。"""
    repo.approve(keys['owner'], keys['owner'])
    (repo.path / '.ai/checkpoints.json').write_text('{\n', encoding='utf-8')
    repo.commit('owner saves a broken file', keys['owner'])
    repo.write('.ai/checkpoints.json', {'milestones': []})
    repo.commit('unsigned replacement')
    assert any('没有由签名人签名' in v for v in repo.check().violations)


def test_a_signed_file_in_another_encoding_can_be_fixed(repo, keys):
    """人签名提交了 UTF-16 的检查点文件，又签名改回 UTF-8：错的那一版判违规，改正之后恢复（R4-04）。"""
    repo.approve(keys['owner'], keys['owner'])
    (repo.path / '.ai/checkpoints.json').write_bytes(json.dumps(checkpoints(), ensure_ascii=False).encode('utf-16'))
    repo.commit('owner saves the file as UTF-16', keys['owner'])
    assert any('无法解析' in v for v in repo.check().violations)
    repo.write('.ai/checkpoints.json', checkpoints())
    repo.commit('owner saves it as UTF-8 again', keys['owner'])
    assert repo.check().violations == []


def test_a_criss_cross_merge_keeps_a_signed_withdrawal(repo, keys):
    """交叉合并后有两个最佳共同祖先，一个已授权计费、一个还没有；main 签名撤权后再合并：保留撤权通过，恢复旧值判违规（R5-01）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.git('branch', 'side')
    repo.write('.ai/approvals.json', billing(True))
    repo.commit('owner allows billable test calls', keys['owner'])
    repo.git('switch', '-q', 'side')
    (repo.path / 'x.txt').write_text('x\n', encoding='utf-8')
    side_work = repo.commit('side work')
    repo.git('merge', '-q', '--no-ff', '-m', 'side merges main', 'main')
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '-m', 'main merges the side work', side_work)
    repo.write('.ai/approvals.json', billing(False))
    repo.commit('owner withdraws it', keys['owner'])
    assert len(repo.git('merge-base', '--all', 'main', 'side').split()) == 2
    repo.git('merge', '-q', '--no-ff', '-m', 'main merges side again', 'side')
    report = repo.check()
    assert report.violations == [] and report.approvals['extra_billable_test_api_calls'] is False
    repo.git('reset', '-q', '--hard', 'HEAD^')
    repo.git('merge', '-q', '--no-ff', '--no-commit', 'side')
    repo.write('.ai/approvals.json', billing(True))
    repo.git('add', '-A')
    repo.git('commit', '-q', '-m', 'main merges side, restoring the old approval')
    assert any('合并提交' in v for v in repo.check().violations)


def test_signed_changes_on_both_sides_of_one_file_can_be_merged(repo, keys):
    """两边各自签名改了检查点文件的不同里程碑：人签名合并就行，未签名的合并不算（ADR-026）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.git('branch', 'side')
    cp = checkpoints()
    cp['milestones'][0]['gates'] = ['G0', 'G1']
    repo.write('.ai/checkpoints.json', cp)
    repo.commit('owner adds a gate to M0', keys['owner'])
    repo.git('switch', '-q', 'side')
    cp = checkpoints()
    cp['milestones'][1]['gates'] = ['G0', 'G2']
    repo.write('.ai/checkpoints.json', cp)
    repo.commit('owner adds a gate to M1', keys['owner'])
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '-m', 'merge both gate changes without a signature', 'side')
    assert any('合并提交' in v for v in repo.check().violations)  # 合并带进了 M1 的改动，合并本身没签名（ADR-026）
    repo.git('reset', '-q', '--hard', 'HEAD^')
    repo.git('-c', 'gpg.format=ssh', '-c', f"user.signingkey={keys['owner']}", 'merge', '-q', '-S', '--no-ff', '-m', 'owner merges both gate changes', 'side')
    merged = json.loads((repo.path / '.ai/checkpoints.json').read_text(encoding='utf-8'))['milestones']
    assert [m['gates'] for m in merged] == [['G0', 'G1'], ['G0', 'G2']]
    assert repo.check().violations == []


def test_a_signed_number_turned_into_true_still_needs_a_signature(repo, keys):
    """人签名时把计费授权误写成数字 1；未签名的提交把它改成 true：1 与 true 不是同一个值，这次改动要签名（R5-02）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/approvals.json', {**APPROVALS, 'extra_billable_test_api_calls': 1})
    repo.commit('owner types 1', keys['owner'])
    repo.write('.ai/approvals.json', billing(True))
    repo.commit('unsigned fix to true')
    report = repo.check()
    assert any('没有由签名人签名' in v for v in report.violations) and report.approvals['extra_billable_test_api_calls'] is False


def test_an_approvers_file_in_another_encoding_is_rejected_at_a_revision_too(repo, keys):
    """签名人文件被签名存成 UTF-16：工作区与按提交核验都要拒绝，不能把解不了码的内容当成签名人行（R5-04）。"""
    repo.approve(keys['owner'], keys['owner'])
    text = (repo.path / '.ai/approvers').read_text(encoding='utf-8')
    (repo.path / '.ai/approvers').write_bytes(text.encode('utf-16'))
    head = repo.commit('owner saves the approvers file as UTF-16', keys['owner'])
    assert repo.check().violations
    assert approvals.check(repo.path, env={}, rev=head).violations


def test_a_branch_must_carry_the_authority_of_main(repo, keys):
    """代理的分支不改授权文件：main 上人签名改了授权之后，落后的分支先合入 main（ADR-026）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.git('switch', '-q', '-c', 'work')
    (repo.path / 'x.txt').write_text('x\n', encoding='utf-8')
    repo.commit('agent work')
    repo.git('switch', '-q', 'main')
    repo.write('.ai/approvals.json', billing(True))
    repo.commit('owner allows billable test calls', keys['owner'])
    repo.git('switch', '-q', 'work')
    report = repo.check()
    assert any('先合入 main' in v for v in report.violations) and report.approvals['extra_billable_test_api_calls'] is False
    repo.git('merge', '-q', '--no-ff', '-m', 'agent merges main', 'main')  # 分支上的合并不需要签名
    report = repo.check()
    assert report.violations == [] and report.approvals['extra_billable_test_api_calls'] is True


def test_side_branch_commits_count_only_where_they_land_on_main(repo, keys):
    """旁支上未签名的授权改动不检查；它被撤回、合并没有带进任何授权改动时不算违规（ADR-026）。"""
    repo.approve(keys['owner'], keys['owner'])
    repo.git('switch', '-q', '-c', 'side')
    repo.write('.ai/budget.json', {**BUDGET, 'max_iterations_per_session': 400})
    repo.commit('unsigned budget change on a side branch')
    assert any('先合入 main' in v for v in repo.check().violations)  # 在分支上：授权与 main 不同
    repo.write('.ai/budget.json', BUDGET)
    repo.commit('revert it')
    repo.git('switch', '-q', 'main')
    repo.git('merge', '-q', '--no-ff', '-m', 'merge the side branch', 'side')
    assert repo.check().violations == []


def test_an_unconfigured_branch_cannot_keep_a_switch_main_turned_off(repo):
    """未配置签名人时，main 关掉 merge_to_main 之后，没合入 main 的旧分支也不能再报告它有效（R1-01）。"""
    repo.write('.ai/approvals.json', {**APPROVALS, 'merge_to_main': True})
    repo.commit('merge switch on')
    repo.git('switch', '-q', '-c', 'work')
    (repo.path / 'x.txt').write_text('x\n', encoding='utf-8')
    repo.commit('agent work')
    repo.git('switch', '-q', 'main')
    repo.write('.ai/approvals.json', APPROVALS)
    repo.commit('merge switch off')
    repo.git('switch', '-q', 'work')
    report = repo.check()
    assert report.mode == 'unconfigured' and any('先合入 main' in v for v in report.violations)
    assert report.approvals['merge_to_main'] is False
    repo.git('merge', '-q', '--no-ff', '-m', 'agent merges main', 'main')
    report = repo.check()
    assert report.violations == [] and report.approvals['merge_to_main'] is False


def test_the_report_names_the_main_it_checked(repo, keys):
    """核验结果带上所选的 main 引用与提交号，检查点返回前可以再比一次（R1-02）。"""
    report = repo.check()
    assert report.main_ref == 'refs/heads/main' and report.main_sha == repo.git('rev-parse', 'main')


def test_the_previous_main_must_stay_on_the_first_parent_line(repo, keys):
    """推送后原来的 main 只能经第二父提交到达：第一父链被改写，旧密钥可以绕过轮换，判违规（ADR-026，R2-01）。"""
    repo.approve(keys['owner'], keys['owner'])
    base = repo.git('rev-parse', 'HEAD')
    repo.write('.ai/budget.json', {**BUDGET, 'max_iterations_per_session': 50})
    previous = repo.commit('owner changes the budget on main', keys['owner'])
    assert approvals.check(repo.path, env={'ZC_PREVIOUS_MAIN': base}).violations == []  # main 正常前进：推送前的 main 是严格的第一父祖先（R3-03）
    repo.git('switch', '-q', '-c', 'stale', base)
    repo.git('-c', 'gpg.format=ssh', '-c', f"user.signingkey={keys['owner']}", 'merge', '-q', '-S', '--no-ff', '-m',
             'merge the newer main as a side branch', 'main')
    repo.git('switch', '-q', 'main')
    repo.git('reset', '-q', '--hard', 'stale')  # 新的 main：原来的 main 只在第二父链上
    report = approvals.check(repo.path, env={'ZC_PREVIOUS_MAIN': previous})
    assert any('第一父链' in v and previous[:12] in v for v in report.violations), report.violations


def test_a_rewritten_first_parent_line_is_caught_without_approvers_too(repo, keys):
    """未配置签名人的新链：原 main 上的签名人配置被挤到第二父链，核验不能退回未配置模式（R3-01）。"""
    repo.write('.ai/approvals.json', {**APPROVALS, 'merge_to_main': True})
    before_config = repo.commit('merge switch on, before approvers')
    repo.approve(keys['owner'], keys['owner'])
    repo.write('.ai/approvals.json', APPROVALS)
    previous = repo.commit('owner turns the merge switch off', keys['owner'])
    assert repo.check().violations == []  # 一次干净的核验，记下本机的基准（R4-01）
    repo.git('switch', '-q', '-c', 'rewrite', before_config)
    repo.git('merge', '-q', '--no-ff', '-s', 'ours', '-m', 'keep the old files, hide main on the second parent', 'main')
    repo.git('switch', '-q', 'main')
    repo.git('reset', '-q', '--hard', 'rewrite')
    report = approvals.check(repo.path, env={'ZC_PREVIOUS_MAIN': previous})
    assert any('第一父链' in v for v in report.violations), report.violations
    assert report.approvals['merge_to_main'] is False
    # 没有事件变量的普通核验、再推一个无关提交之后，仍按本机记下的基准判违规（R4-01）
    assert any('第一父链' in v for v in repo.check().violations)
    (repo.path / 'later.txt').write_text('later\n', encoding='utf-8')
    repo.commit('an unrelated later commit')
    report = repo.check()
    assert any('第一父链' in v for v in report.violations) and report.approvals['merge_to_main'] is False
