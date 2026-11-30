#!/usr/bin/env python3
"""人掌握的设置由谁改过：批准、授权、预算、检查点与锁定的决定（ADR-018）。

    python scripts/approvals.py           输出 JSON；有违规时退出码 1

check(root, rev=提交) 核验另一个提交（例如刚取到的 origin/main）与它的历史，不看工作区（PR #7 收口复核 C-02）；
rev 先解析成提交号，授权文件与历史都取自同一个提交（R1-04），解析不了就是违规（R2-05）。授权文件是合法 JSON
但结构不对时（含里程碑编号不是非空字符串）记为违规（R1-05、R2-04）。检查点的批准字段是 approved_at、approved_by
与 approved_commit（人验收的那份代码的提交号，ADR-021），三者同时为空或同时填写。

“授权内容”是这几样：.ai/approvals.json 与 .ai/budget.json 除 notes 以外的值，.ai/checkpoints.json 的全部里程碑
（检查点类型、gates、退出条件、批准字段），.ai/approvers 里的签名人，以及 contracts/decisions.json。

两种模式：

- 未配置签名人（.ai/approvers 没有签名人行）：沿用 2.1 的规则，除 merge_to_main 以外的授权都必须为否，
  检查点的批准字段都必须为空。这时谁也批准不了检查点，人要先配置签名人。
- 已配置：只认 main 第一父链（ADR-026）。main 取 origin/main，没有就取本地 main，都没有就取 HEAD。
  main 第一父链上只要有过签名人，就一直按已配置核验，清空或删掉签名人文件不会退回未配置（R01）。
  第一父链上第一个让签名人文件有签名人行的提交（根）必须由它自己列出的签名人签名，它证明当时的全部授权内容。
  此后第一父链上每个改动了授权内容的提交，不论是不是合并，都要由改动之前的签名人签名：人直接在 main 上签名提交，
  或者自己签名合并；网页上的合并不是人签的，带进授权改动就是违规。旁支上的提交不检查，只看它落到第一父链上的结果。
  不在 main 上的分支（代理的工作分支、PR 的合并预览）的授权内容必须与 main 相同，否则先合入 main。
  比较用保留 JSON 类型的规范写法，1 与 true 不相等（R5-02）；工作区里不能有未提交的授权改动。
  签名用 git 的 SSH 签名，签名人文件即 gpg.ssh.allowedSignersFile 的格式。
  推送不能改写第一父链：之前核验通过的 main 必须还在新 main 的第一父链上，否则判违规，旧密钥可以把签名人的轮换挤到
  旁支上（R2-01）。之前的 main 有三个来源：环境变量 ZC_PREVIOUS_MAIN（逗号分隔；CI 的 push 事件传入推送前的 main
  与上一次全绿的 main），以及本机 git 目录里的 zc-verified-main（每次干净的核验记下当时的 main，R4-01）。违规不会因为
  后来的普通提交或核验而消失，要人把 main 修好；人修好之后删掉开发机上的这个文件。

签名私钥只在人自己的机器上，不进开发虚拟机。环境变量 ZC_APPROVER_FINGERPRINTS（逗号分隔的 SHA256 指纹）可以把签名人
固定在仓库之外，CI 从代码托管的仓库变量传入：设了它，签名人文件里每把公钥都必须在其中，根提交与之后每个改动授权
内容的提交也都只认这些指纹的密钥签名（R02）。需要完整的 git 历史；浅克隆判违规，不是 git 仓库时按未配置处理。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPROVERS = '.ai/approvers'
FILES = ('.ai/approvals.json', '.ai/budget.json', '.ai/checkpoints.json', APPROVERS, 'contracts/decisions.json')
TIMESTAMP = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z$')
COMMIT = re.compile(r'^(?:[0-9a-f]{40}|[0-9a-f]{64})$')
UNPARSED = '\x00unparsed'  # 历史里解析不了的授权文件：按内容摘要比较（R3-04、R4-03）
UNDECODABLE = '\x00undecodable:'  # 历史里不是 UTF-8 的文件：不是 JSON、按字节摘要区分的占位（R4-04）
MAIN_REFS = ('refs/remotes/origin/main', 'refs/heads/main')  # 授权以 main 为准（ADR-026）


class Undecodable(str):
    """Git.show 读到的不是 UTF-8 的文件：严格读取时是违规，比较历史时按字节摘要区分（R4-04、R5-04）。"""


def canon(value) -> str:
    """保留 JSON 类型的规范写法：1 与 true、1 与 1.0 都不相等（R5-02）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def digest_of(auth: dict) -> str:
    return hashlib.sha256(canon(auth).encode('utf-8')).hexdigest()
KEY_TYPES = ('ssh-', 'ecdsa-', 'sk-')

Reader = Callable[[str], 'str | None']


@dataclass
class Report:
    mode: str  # unconfigured | configured
    violations: list[str] = field(default_factory=list)
    approvals: dict[str, bool] = field(default_factory=dict)
    approved: dict[str, bool] = field(default_factory=dict)  # 里程碑 → 批准是否有效
    checkpoints: list[dict] = field(default_factory=list)  # 核验时读到的里程碑记录；检查点只用这一份（R3-01）
    digest: str = ''  # 核验时读到的全部授权内容的摘要；检查点返回之前再比一次（R5-03）
    main_ref: str | None = None  # 核验时选定的 main 引用与提交号；检查点返回之前再比一次（ADR-026）
    main_sha: str | None = None

    def as_dict(self) -> dict:
        return {'mode': self.mode, 'ok': not self.violations, 'violations': self.violations, 'approvals': self.approvals,
                'approved': self.approved}


def signer_lines(text: str | None) -> list[str]:
    return [ln.strip() for ln in (text or '').splitlines() if ln.strip() and not ln.lstrip().startswith('#')]


def authority(read: Reader, strict: bool = True) -> dict:
    """授权内容。

    strict（当前生效的内容）：文件不是合法 JSON、顶层不是对象、milestones 不是对象数组、里程碑编号不是非空字符串，
    都抛 ValueError（R1-05、R2-04）。历史提交用 strict=False：结构不对的版本照原样保留，只求能与前后版本比较，
    人签名改正之后不会一直判违规（R3-04）。
    """
    def unparsed(text: str) -> dict:
        return {UNPARSED: hashlib.sha256(text.encode('utf-8', 'surrogatepass')).hexdigest()}

    def text_of(path: str) -> str | None:
        text = read(path)
        if strict and isinstance(text, Undecodable):
            raise ValueError(f'{path} 不是 UTF-8 文本')
        return text

    def js(path: str) -> dict:
        text = text_of(path)
        try:
            data = json.loads(text) if text is not None else {}
        except ValueError:
            if strict:
                raise
            return unparsed(text)
        if not isinstance(data, dict):
            if strict:
                raise ValueError(f'{path} 的顶层不是 JSON 对象')
            return unparsed(text)
        return data

    checkpoints_file = js('.ai/checkpoints.json')
    milestones = [checkpoints_file] if UNPARSED in checkpoints_file else checkpoints_file.get('milestones', [])
    if not isinstance(milestones, list) or not all(isinstance(m, dict) for m in milestones):
        if strict:
            raise ValueError('.ai/checkpoints.json 的 milestones 不是对象数组')
        milestones = [{UNPARSED: json.dumps(milestones, sort_keys=True, ensure_ascii=False)}]
    if strict and not all(isinstance(m.get('id'), str) and m['id'] for m in milestones):
        raise ValueError('.ai/checkpoints.json 的里程碑编号必须是非空字符串')
    decisions = text_of('contracts/decisions.json')
    if decisions is not None and not strict:
        try:
            json.loads(decisions)
        except ValueError:
            decisions = json.dumps(unparsed(decisions))
    return {
        'approvals': {k: v for k, v in js('.ai/approvals.json').items() if k != 'notes'},
        'budget': {k: v for k, v in js('.ai/budget.json').items() if k != 'notes'},
        # 保留数组顺序：检查点按顺序推进，交换顺序也是授权改动（R3-04）
        'checkpoints': list(milestones),
        'approvers': signer_lines(text_of(APPROVERS)),
        'decisions': hashlib.sha256(json.dumps(json.loads(decisions), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if decisions is not None else None,
    }


def structural_violations(auth: dict) -> list[str]:
    out = []
    for k, v in auth['approvals'].items():
        if not isinstance(v, bool):
            out.append(f'.ai/approvals.json 的 {k} 不是布尔值')
    ids = [m.get('id') for m in auth['checkpoints']]
    if len(ids) != len(set(ids)):
        out.append(f'.ai/checkpoints.json 的里程碑编号重复：{ids}')
    for m in auth['checkpoints']:
        mid = m.get('id')
        at, by, commit = m.get('approved_at'), m.get('approved_by'), m.get('approved_commit')
        if len({at is None, by is None, commit is None}) > 1:
            out.append(f'{mid} 的 approved_at、approved_by 与 approved_commit 必须同时为空或同时填写')
        if commit is not None and not (isinstance(commit, str) and COMMIT.match(commit)):
            out.append(f'{mid} 的 approved_commit 不是完整的提交号（40 或 64 位小写十六进制）')
        if at is not None and not (isinstance(at, str) and TIMESTAMP.match(at)):
            out.append(f'{mid} 的 approved_at 不是 UTC 时间（如 2026-12-01T09:30:00Z）')
        if by is not None and not (isinstance(by, str) and by.strip()):
            out.append(f'{mid} 的 approved_by 为空字符串')
    return out


class Git:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._show: dict[tuple[str, str], str | None] = {}

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(['git', *args], cwd=self.root, capture_output=True, text=True)
        if check and proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} 失败：{proc.stderr.strip()}")
        return proc

    def lines(self, *args: str) -> list[str]:
        return [ln for ln in self.run(*args).stdout.splitlines() if ln]

    def show(self, sha: str, path: str) -> str | None:
        key = (sha, path)
        if key not in self._show:
            proc = subprocess.run(['git', 'show', f'{sha}:{path}'], cwd=self.root, capture_output=True)
            if proc.returncode != 0:
                self._show[key] = None
            else:
                try:
                    self._show[key] = proc.stdout.decode('utf-8')
                except UnicodeDecodeError:  # 存成了别的编码（R4-04）
                    self._show[key] = Undecodable(UNDECODABLE + hashlib.sha256(proc.stdout).hexdigest())
        return self._show[key]

    def resolve(self, rev: str) -> str | None:
        proc = self.run('rev-parse', '--verify', '-q', f'{rev}^{{commit}}', check=False)
        return proc.stdout.strip() if proc.returncode == 0 else None

    def main_line(self) -> tuple[str, str] | None:
        """授权以哪条线为准：origin/main，没有就本地 main，都没有就 HEAD（引用名，提交号）。"""
        for ref in (*MAIN_REFS, 'HEAD'):
            sha = self.resolve(ref)
            if sha:
                return ref, sha
        return None

    def reader(self, sha: str) -> Reader:
        return lambda path: self.show(sha, path)

    def parents(self, sha: str) -> list[str]:
        return self.lines('rev-list', '--parents', '-n', '1', sha)[0].split()[1:]

    def state(self, tip: str = 'HEAD') -> str:
        """none：不是 git 仓库、还没有提交或没有 tip 这个提交；shallow：浅克隆；ok：完整历史。"""
        if self.run('rev-parse', '--verify', '-q', f'{tip}^{{commit}}', check=False).returncode != 0:
            return 'none'
        return 'shallow' if self.run('rev-parse', '--is-shallow-repository').stdout.strip() == 'true' else 'ok'

    def trust_root(self, tip: str = 'HEAD') -> str | None:
        """tip 的第一父链上第一个让签名人文件有签名人行的提交（ADR-026）。"""
        line = self.lines('rev-list', '--first-parent', '--reverse', tip)
        return next((sha for sha in line if signer_lines(self.show(sha, APPROVERS))), None)

    def verified(self, sha: str, approvers_text: str | None) -> bool:
        """提交带 SSH 签名，签名有效，且签名密钥的指纹在签名人名单里。

        只看 verify-commit 的退出码不够：git 按签名本身的格式选择验签后端，本机信任的 OpenPGP 签名也会通过（审核 R2-05）。
        """
        allowed_lines = signer_lines(approvers_text)
        if not allowed_lines:
            return False
        raw = self.run('cat-file', 'commit', sha, check=False).stdout
        header = raw.split('\n\n', 1)[0]
        if '\ngpgsig -----BEGIN SSH SIGNATURE-----' not in '\n' + header:
            return False
        with tempfile.NamedTemporaryFile('w', suffix='.allowed_signers', delete=False, encoding='utf-8') as fh:
            fh.write('\n'.join(allowed_lines) + '\n')
            allowed = fh.name
        try:
            config = ['-c', 'gpg.format=ssh', '-c', f'gpg.ssh.allowedSignersFile={allowed}']
            if self.run(*config, 'verify-commit', sha, check=False).returncode != 0:
                return False
            status, _, signer = self.run(*config, 'log', '-1', '--format=%G?%x00%GF', sha, check=False).stdout.strip().partition('\0')
            return status == 'G' and signer in fingerprints('\n'.join(allowed_lines))
        finally:
            os.unlink(allowed)


def line_fingerprint(line: str) -> str | None:
    parts = line.split()
    i = next((n for n, p in enumerate(parts) if p.startswith(KEY_TYPES)), None)
    if i is None or i + 1 >= len(parts):
        return None
    with tempfile.NamedTemporaryFile('w', suffix='.pub', delete=False, encoding='utf-8') as fh:
        fh.write(f'{parts[i]} {parts[i + 1]}\n')
        pub = fh.name
    try:
        proc = subprocess.run(['ssh-keygen', '-lf', pub], capture_output=True, text=True)
        return proc.stdout.split()[1] if proc.returncode == 0 else None
    finally:
        os.unlink(pub)


def fingerprints(approvers_text: str | None) -> set[str]:
    return {line_fingerprint(line) or f'无法解析：{line[:40]}' for line in signer_lines(approvers_text)}


def restrict(approvers_text: str | None, pinned: set[str]) -> str:
    """设了固定指纹时，只保留指纹在其中的签名人行。"""
    lines = signer_lines(approvers_text)
    return '\n'.join(ln for ln in lines if not pinned or line_fingerprint(ln) in pinned)


def disk_reader(root: Path) -> Reader:
    def disk(path: str) -> str | None:
        p = root / path
        return p.read_text(encoding='utf-8') if p.is_file() else None
    return disk


def authority_digest(root: Path) -> str | None:
    """工作区此刻的授权内容摘要；读不了时为 None（R5-03）。"""
    try:
        return digest_of(authority(disk_reader(root)))
    except ValueError:
        return None


def check(root: Path = ROOT, env: dict[str, str] | None = None, rev: str | None = None) -> Report:
    """核验工作区：main 的第一父链，加上当前分支与 main 一致；给了 rev 时只核验 rev 自己的第一父链，工作区不参与（ADR-026）。"""
    env = dict(os.environ if env is None else env)
    disk = disk_reader(root)
    git = Git(root)
    if rev is not None:  # 先解析成提交号：引用在核验期间移动，文件与历史也取自同一个提交（R1-04）
        tip = git.resolve(rev)
        if tip is None:
            return Report(mode='unconfigured', violations=[f'找不到要核验的提交：{rev}'])
        line = (rev, tip)
    else:
        line = git.main_line()
    history = git.state(line[1]) if line else 'none'
    root_commit = git.trust_root(line[1]) if history == 'ok' else None
    try:
        current = authority(disk if rev is None else git.reader(line[1]))
    except ValueError as exc:
        return Report(mode='configured' if root_commit else 'unconfigured', violations=[f'授权内容无法解析：{exc}'])
    configured = bool(current['approvers']) or root_commit is not None
    report = Report(mode='configured' if configured else 'unconfigured', violations=structural_violations(current))

    if history == 'shallow':
        report.violations.append('仓库历史是浅克隆，无法判断与核验签名（CI 用 fetch-depth: 0）')
    elif not configured:
        report.violations += [f'未配置签名人时只有 merge_to_main 可以为 true：{k}' for k, v in current['approvals'].items()
                              if k != 'merge_to_main' and v is not False]
        report.violations += [f"未配置签名人时检查点不能批准：{m.get('id')}" for m in current['checkpoints']
                              if m.get('approved_at') is not None or m.get('approved_by') is not None]
    elif history == 'none':
        report.violations.append('已配置签名人，但这里没有 git 历史，无法核验')
    else:
        try:
            report.violations += _check_history(git, current, env, root_commit, line)
        except ValueError as exc:  # 历史里某个提交的授权文件结构不对
            report.violations.append(f'授权内容无法解析：{exc}')
    if history == 'ok':  # 两种模式都要：推送前的 main 还在第一父链上（R2-01、R3-01）
        report.violations += _check_previous_main(git, env, line)
    if rev is None and history == 'ok':  # 两种模式都要：工作区等于 HEAD，HEAD 等于 main（ADR-026，R1-01）
        report.violations += _check_worktree(git, current, line)
        report.main_ref, report.main_sha = line

    ok = not report.violations
    if ok and rev is None and history == 'ok' and line[0] in MAIN_REFS:  # 记下这次核验通过的 main，作为以后的基准（R4-01）
        stored = baseline_file(git)
        if stored is not None:
            stored.write_text(line[1] + '\n', encoding='utf-8')
    report.approvals = {k: bool(ok and v is True) for k, v in current['approvals'].items()}
    report.approved = {m.get('id'): bool(ok and m.get('approved_at')) for m in current['checkpoints']}
    report.checkpoints = current['checkpoints']
    report.digest = digest_of(current)
    return report


def baseline_file(git: Git) -> Path | None:
    """本机记下的最近一次核验通过的 main（不入库，在 git 的公共目录里）。"""
    proc = git.run('rev-parse', '--git-common-dir', check=False)
    if proc.returncode != 0:
        return None
    common = Path(proc.stdout.strip())
    return (common if common.is_absolute() else git.root / common) / 'zc-verified-main'


def _check_previous_main(git: Git, env: dict[str, str], line: tuple[str, str]) -> list[str]:
    candidates = [p.strip() for p in env.get('ZC_PREVIOUS_MAIN', '').split(',')]
    stored = baseline_file(git)
    if stored is not None and stored.is_file():
        candidates.append(stored.read_text(encoding='utf-8').strip())
    ref, tip = line
    on_line = None
    out = []
    for previous in dict.fromkeys(c for c in candidates if c and set(c) != {'0'}):  # 去重；全零是新建分支
        if on_line is None:
            on_line = set(git.lines('rev-list', '--first-parent', tip))
        if git.resolve(previous) not in on_line:
            out.append(f'之前核验通过的 main（{previous[:12]}）不在 {ref} 的第一父链上：第一父链被改写，要人从最新的 main 重新签名提交或合并')
    return out


def _check_worktree(git: Git, current: dict, line: tuple[str, str]) -> list[str]:
    head = authority(git.reader('HEAD'), strict=False)
    if canon(current) != canon(head):
        return ['工作区里有未提交的授权改动；授权内容只认人签名的提交']
    ref, tip = line
    if canon(head) != canon(authority(git.reader(tip), strict=False)):
        return [f'当前分支的授权内容与 {ref}（{tip[:12]}）不同：代理不改授权文件；先合入 main（必要时先 git fetch）']
    return []


def _check_history(git: Git, current: dict, env: dict[str, str], root: str | None, line: tuple[str, str]) -> list[str]:
    out: list[str] = []
    pinned = {f.strip() for f in env.get('ZC_APPROVER_FINGERPRINTS', '').split(',') if f.strip()}
    if pinned:
        unknown = fingerprints('\n'.join(current['approvers'])) - pinned
        if unknown:
            out.append(f'签名人文件里有不在 ZC_APPROVER_FINGERPRINTS 里的公钥：{sorted(unknown)}')
    if root is None:
        return out + ['工作区配置了签名人，但 main 上还没有：配置签名人的提交要在 main 上由人签名']
    if not git.verified(root, restrict(git.show(root, APPROVERS), pinned)):
        out.append(f'配置签名人的提交 {root[:12]} 没有由它列出的（且在固定指纹内的）签名人签名')

    auth_of: dict[str, dict] = {}

    def auth(sha: str) -> dict:
        if sha not in auth_of:
            auth_of[sha] = authority(git.reader(sha), strict=False)
        return auth_of[sha]

    ref, tip = line
    # 只认 main 第一父链：改动授权内容的每个提交（合并也一样）都要由改动之前的签名人签名；旁支不检查（ADR-026）
    for sha in git.lines('rev-list', '--first-parent', '--reverse', f'{root}..{tip}'):
        parents = git.parents(sha)
        if canon(auth(sha)) != canon(auth(parents[0])) and not git.verified(sha, restrict(git.show(parents[0], APPROVERS), pinned)):
            kind = '合并提交' if len(parents) > 1 else '提交'
            out.append(f'{ref} 第一父链上的{kind} {sha[:12]} 改了授权内容，但没有由签名人签名（人直接在 main 上签名提交，或自己签名合并）')
    return out


def main() -> int:
    report = check()
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    return 0 if not report.violations else 1


if __name__ == '__main__':
    sys.exit(main())
