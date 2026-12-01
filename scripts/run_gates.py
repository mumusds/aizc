#!/usr/bin/env python3
"""门禁执行器（T032）：按 quality/gates.json 运行所选门禁，判定每个门禁是否真实通过。

    python scripts/run_gates.py --gates G0,G1          运行指定门禁
    python scripts/run_gates.py --milestone M0         运行 .ai/checkpoints.json 里 M0 的 gates
    python scripts/run_gates.py --established         运行入口已建立、不需要真实模型的门禁（合并前用）
    python scripts/run_gates.py --milestone M0 --record
                                                       全部通过且工作区干净时，写入里程碑的门禁证据
                                                       reports/evidence/milestone-M0.gates.json（入库，scripts/checkpoint.py 读取）

结果写到 reports/runtime/<run_id>/gates.json（不入库）：提交号、工作区是否干净、环境、每条命令的参数、退出码、
用例数、跳过数、日志路径与 SHA-256，以及 scripts/checkpoint.py --gates-result 能直接读的 {"commit", "results"}。

判定（没有无条件成功的分支）：
- 缺 required_paths 的门禁是 NOT_RUN。真实模型门禁以被测仓库的 quality/gates.json 为准（调试用的门禁文件漏写
  requires_live 也照样受约束，R3-01）。requires_live 的门禁（G5，真实模型、会产生费用）要同时有
  TECHVAULT_RUN_LIVE_TESTS=1 与 scripts/approvals.py 核验有效的 extra_billable_test_api_calls，否则不启动、记 NOT_RUN（R2-01）。
  启动前还要取 origin 上的 main，按 ADR-018 核验它的授权历史，那里的计费授权也必须有效：人撤回授权、合入 main 之后，
  没合入 main 的旧分支不能再启动（R7-02），撤回之后误合入的未签名回退也不算（C-02）；取不到或核验不了 main 就不启动。
  取 main 可能要等，所以先取 main，再核对本地授权仍有效，最后一步核对受测内容没变（R6-03、C-03、R1-03）。
  核验的是取到的那个提交；验签结束后再问一次远端（git ls-remote）：main 已经不是那个提交、或问不到，就不启动，
  另一台机器在核验期间推上去的撤权也能看到（R1-04、R2-03、R3-02）。
- pytest 命令必须退出码 0、至少一个用例、没有失败、错误与跳过。
- scripts/verify.py 命令必须退出码 0，且它的 result.json 状态是 PASS（PARTIAL、NOT_RUN 都不算）。
- npm test、npm run test:* 是测试：要有机器可读的 junit 用例报告，逐个用例计数，至少一个用例，没有跳过；没有报告就是
  FAIL（R2-03）。Node 测试运行器的 junit 由执行器经 NODE_OPTIONS 加上（终端输出照旧）；Playwright 写到
  PLAYWRIGHT_JUNIT_OUTPUT_NAME。没有注册任何用例的测试文件，Node 会把文件本身记成一个通过的用例，执行器把它认出来，
  判这条命令 FAIL（R7-03）。Node 的 junit 末尾还有它自己的汇总，也要至少一个用例、没有失败、取消、跳过与待办：
  空的 describe、父用例调用 t.skip() 在逐例计数里看不出来（C-01）。每个工作区单独一条命令，各自至少一个用例。
  npm run check 之类的检查只看退出码。
- junit 报告损坏（测试进程写到一半被终止）时这条命令记 FAIL，整次运行照样写出报告（R7-06）。
- 里程碑门禁证据只用被测仓库自己的 quality/gates.json，记下它的 SHA-256（R2-06）。执行的命令与记下的摘要出自同一次
  读取；先取受测内容的指纹再读配置，读完之后工作区再变，运行就不算通过（R7-04）。
- 门禁的全部命令都 PASS，门禁才 PASS。
退出码：所选门禁全部 PASS 为 0，否则为 1；用法错误为 2。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_FILE_SUFFIXES = ('.js', '.mjs', '.cjs', '.ts', '.mts', '.cts', '.jsx', '.tsx')
NODE_SUMMARY = re.compile(r'^\s*(tests|suites|pass|fail|cancelled|skipped|todo|duration_ms)\s+(\d+(?:\.\d+)?)\s*$')
MAIN_REF = 'refs/remotes/origin/main'


def now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else ''


def tree_fingerprint(root: Path) -> str:
    """受测内容的指纹：HEAD、相对 HEAD 的全部改动、未跟踪且未忽略的文件内容。工作区一开始就有改动也能比较（R6-05）。"""
    h = hashlib.sha256(git(root, 'rev-parse', 'HEAD').encode())
    h.update(subprocess.run(['git', 'diff', '--binary', 'HEAD'], cwd=root, capture_output=True).stdout)
    untracked = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard', '-z'], cwd=root, capture_output=True).stdout
    for rel in sorted(p for p in untracked.split(b'\0') if p):
        h.update(rel)
        f = root / rel.decode('utf-8', 'replace')
        h.update(hashlib.sha256(f.read_bytes()).digest() if f.is_file() else b'-')
    return h.hexdigest()


def kind_of(argv: list[str]) -> str:
    if 'pytest' in argv:
        return 'pytest'
    if any(a.endswith('scripts/verify.py') for a in argv):
        return 'verify'
    if argv[:2] == ['npm', 'test'] or (argv[:2] == ['npm', 'run'] and len(argv) > 2 and argv[2].startswith('test')):
        return 'node-test'
    return 'check'


def judge(kind: str, exit_code: int, counts: dict[str, int] | None, verify_status: str | None) -> tuple[str, str]:
    """一条命令的判定与理由。"""
    if exit_code != 0:
        return 'FAIL', f'退出码 {exit_code}'
    if kind == 'pytest':
        if not counts or counts.get('tests', 0) == 0:
            return 'FAIL', '没有用例'
        if counts.get('failures', 0) or counts.get('errors', 0):
            return 'FAIL', '有失败或错误'
        if counts.get('skipped', 0):
            return 'FAIL', f"{counts['skipped']} 个用例被跳过"
        return 'PASS', f"{counts['tests']} 个用例通过"
    if kind == 'verify':
        if verify_status != 'PASS':
            return 'FAIL', f'verify.py 的结果是 {verify_status or "缺失"}'
        return 'PASS', 'verify.py 结果 PASS'
    if kind == 'node-test':
        if counts is None:
            return 'FAIL', '没有机器可读的用例报告'
        if counts.get('failures', 0) or counts.get('errors', 0):
            return 'FAIL', '报告里有失败或错误'
        if counts.get('file_only', 0):
            return 'FAIL', f"{counts['file_only']} 个测试文件没有注册任何用例"
        summary = counts.get('summary')
        if summary is not None:  # Node 自己的汇总（C-01）
            missing = [k for k, v in summary.items() if v is None]
            if missing:
                return 'FAIL', f"Node 汇总不完整，缺 {'、'.join(missing)}"
            if summary.get('fail', 0) or summary.get('cancelled', 0):
                return 'FAIL', 'Node 汇总里有失败或取消的用例'
            if summary.get('skipped', 0) or summary.get('todo', 0):
                return 'FAIL', 'Node 汇总里有跳过或待办的用例'
            if summary.get('tests', 0) == 0:
                return 'FAIL', 'Node 汇总里没有用例'
        if counts.get('tests', 0) == 0:
            return 'FAIL', '没有用例'
        if counts.get('skipped', 0):
            return 'FAIL', '有跳过或待办的用例'
        return 'PASS', f"{summary['tests'] if summary is not None else counts['tests']} 个用例通过"
    return 'PASS', '退出码 0'


def junit_counts(path: Path) -> dict[str, int] | None:
    if not path.is_file():
        return None
    suite = ET.parse(path).getroot()
    suites = [suite] if suite.tag == 'testsuite' else list(suite.iter('testsuite'))
    return {k: sum(int(s.get(k, 0)) for s in suites) for k in ('tests', 'failures', 'errors', 'skipped')}


def case_counts(path: Path) -> dict[str, int] | None:
    """逐个用例计数（Node 的 junit 把顶层用例直接放在 testsuites 下）。

    没有注册任何用例的测试文件，Node 以文件路径为名记一个通过的用例：这样的用例记为 file_only，不算用例（R7-03）。
    Node 写在末尾注释里的汇总记为 summary（用例、失败、取消、跳过、待办；缺的计数是 None，判定时算不完整，R1-06、R2-06），
    没有这组注释（别的运行器）时为 None（C-01）。
    """
    if not path.is_file():
        return None
    root = ET.parse(path, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))).getroot()
    found = [NODE_SUMMARY.match(c.text or '') for c in root if c.tag is ET.Comment]
    # 只要有一条 Node 汇总注释就当作 Node 的报告，必查的计数缺了记 None（R2-06）
    summary = {m.group(1): int(float(m.group(2))) for m in found if m}
    counts = {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0, 'file_only': 0,
              'summary': {k: summary.get(k) for k in ('tests', 'fail', 'cancelled', 'skipped', 'todo')} if summary else None}
    for case in root.iter('testcase'):
        name = (case.get('name') or '').replace('\\', '/')
        file = (case.get('file') or '').replace('\\', '/')
        if file:  # 名字就是它所在文件的路径
            file_only = bool(name) and (file == name or file.endswith('/' + name))
        else:     # 报告里没有 file 属性时，看名字是不是测试文件
            file_only = name.endswith(TEST_FILE_SUFFIXES)
        if file_only:
            counts['file_only'] += 1
            continue
        counts['tests'] += 1
        for kind, key in (('failure', 'failures'), ('error', 'errors'), ('skipped', 'skipped')):
            counts[key] += case.find(kind) is not None
    return counts


def node_options(existing: str | None, junit: Path) -> str:
    """在原有 NODE_OPTIONS 之后加上 junit 报告：spec 照旧打印到终端，junit 写到 junit 文件（R7-03）。"""
    quoted = '"' + str(junit).replace('\\', '\\\\').replace('"', '\\"') + '"'
    added = f'--test-reporter=spec --test-reporter-destination=stdout --test-reporter=junit --test-reporter-destination={quoted}'
    return f'{existing} {added}' if existing else added


def run_command(root: Path, argv: list[str], out: Path, tag: str, run_id: str, timeout: int) -> dict:
    kind = kind_of(argv)
    actual = list(argv)
    junit = out / f'junit-{tag}.xml'
    verify_run = f'{run_id}-{tag}'
    if kind == 'pytest':
        actual += [f'--junitxml={junit}', '-p', 'no:cacheprovider']
    elif kind == 'verify':
        actual += ['--run-id', verify_run]
    log = out / f'{tag}.log'
    child_env = dict(os.environ)
    if kind == 'node-test':  # Node 测试运行器与 Playwright 都把 junit 写到这里
        child_env.update(ZC_JUNIT_FILE=str(junit), PLAYWRIGHT_JUNIT_OUTPUT_NAME=str(junit),
                         NODE_OPTIONS=node_options(child_env.get('NODE_OPTIONS'), junit))
    start = time.monotonic()
    try:
        proc = subprocess.run(actual, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout,
                              env=child_env)
        exit_code, output = proc.returncode, proc.stdout
    except FileNotFoundError as exc:
        exit_code, output = 127, f'找不到命令：{exc}'
    except subprocess.TimeoutExpired as exc:
        exit_code, output = 124, f'超时（{timeout} 秒）：{exc}'
    log.write_text(output, encoding='utf-8')
    counts, broken = None, None
    try:
        if kind == 'pytest':
            counts = junit_counts(junit)
        elif kind == 'node-test':
            counts = case_counts(junit)
    except (ET.ParseError, ValueError) as exc:  # 写到一半被终止的 junit（R7-06）
        broken = f'junit 报告无法解析：{exc}'
    verify_status = None
    if kind == 'verify':
        result = root / 'reports' / 'runtime' / verify_run / 'result.json'
        verify_status = json.loads(result.read_text(encoding='utf-8')).get('status') if result.is_file() else None
    status, reason = judge(kind, exit_code, counts, verify_status)
    if broken:
        status, reason = 'FAIL', f'退出码 {exit_code}；{broken}' if exit_code else broken
    return {'argv': actual, 'kind': kind, 'exit_code': exit_code, 'status': status, 'reason': reason, 'counts': counts,
            'verify_status': verify_status, 'duration_seconds': round(time.monotonic() - start, 3),
            'log': log.relative_to(root).as_posix(), 'log_sha256': sha256(log)}


def load_approvals(root: Path, rev: str | None = None):
    """scripts/approvals.py 的核验结果：默认是受测工作区，给了 rev 时是那个提交。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location('approvals', Path(__file__).resolve().parent / 'approvals.py')
    module = sys.modules.setdefault('approvals', importlib.util.module_from_spec(spec))
    spec.loader.exec_module(module)
    return module.check(root, rev=rev)


def main_billing(root: Path) -> tuple[str | None, str | None]:
    """origin 上 main 核验后的授权里，extra_billable_test_api_calls 也必须有效（R7-02、C-02）。

    返回（不启动的理由或 None，核验的 main 提交号）；调用方在启动前最后再比一次 origin/main 没有移动（R2-03）。

    人在自己的机器上签名撤回授权，直接推到 main 或签名合并（ADR-026）；受测分支没合入 main 时，它自己的授权仍是旧的。
    main 的授权按 ADR-026 只认第一父链上人签名的提交：撤回之后未签名的回退，把原值改回 true 也不算。
    """
    unreachable = '取不到 origin 上 main 的最新授权，不启动真实模型测试', None
    env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0'}
    try:
        fetched = subprocess.run(['git', 'fetch', '--quiet', '--no-tags', 'origin', f'+refs/heads/main:{MAIN_REF}'],
                                 cwd=root, capture_output=True, timeout=120, env=env)
    except subprocess.TimeoutExpired:
        fetched = None
    if fetched is None or fetched.returncode != 0:
        return unreachable
    fetched_sha = git(root, 'rev-parse', '--verify', '-q', f'{MAIN_REF}^{{commit}}')
    if not fetched_sha:
        return unreachable
    try:
        latest = load_approvals(root, rev=fetched_sha)
    except (RuntimeError, ValueError) as exc:  # git 失败
        return f'origin 上 main 的授权无法核验（{exc}），不启动真实模型测试', None
    if latest.violations or latest.approvals.get('extra_billable_test_api_calls') is not True:
        return 'origin 上 main 核验后的授权里没有有效的 extra_billable_test_api_calls（可能已撤回）：先合入 main', None
    return None, fetched_sha


def remote_main(root: Path) -> str | None:
    """远端此刻 main 的提交号，不更新本地引用；问不到时为 None（R3-02）。"""
    try:
        proc = subprocess.run(['git', 'ls-remote', 'origin', 'refs/heads/main'], cwd=root, capture_output=True, text=True, timeout=60,
                              env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
    except subprocess.TimeoutExpired:
        return None
    fields = proc.stdout.split() if proc.returncode == 0 else []
    return fields[0] if fields else None


def run_gate(root: Path, gate: dict, out: Path, run_id: str, env: dict[str, str], timeout: int,
             live_check: Callable[[], str | None]) -> dict:
    missing = [p for p in gate['required_paths'] if not (root / p).exists()]
    if missing:
        return {'status': 'NOT_RUN', 'reason': f'缺少 {missing}', 'commands': []}
    if gate.get('requires_live'):
        if env.get('TECHVAULT_RUN_LIVE_TESTS') != '1':
            return {'status': 'NOT_RUN', 'reason': '没有打开真实模型测试（TECHVAULT_RUN_LIVE_TESTS）', 'commands': []}
        blocked = live_check()
        if blocked:
            return {'status': 'NOT_RUN', 'reason': blocked, 'commands': []}
    commands = [run_command(root, argv, out, f"{gate['id']}-{n}", run_id, timeout) for n, argv in enumerate(gate['commands'], 1)]
    status = 'PASS' if commands and all(c['status'] == 'PASS' for c in commands) else 'FAIL'
    return {'status': status, 'reason': '；'.join(f"{c['argv'][0]}…：{c['reason']}" for c in commands), 'commands': commands}


def live_ids(root: Path, config: dict) -> set[str]:
    """真实模型门禁：被测仓库的 quality/gates.json 与所给门禁文件里标了 requires_live 的都算（R3-01）。"""
    ids = {g['id'] for g in config['gates'] if g.get('requires_live')}
    canonical = root / 'quality/gates.json'
    if canonical.is_file():
        ids |= {g['id'] for g in json.loads(canonical.read_text(encoding='utf-8'))['gates'] if g.get('requires_live')}
    return ids


def established(root: Path, gates_file: Path) -> list[str]:
    """入口已经建立（required_paths 都在）、又不需要真实模型的门禁，按编号顺序。"""
    config = json.loads(gates_file.read_text(encoding='utf-8'))
    live = live_ids(root, config)
    return [g['id'] for g in config['gates'] if g['id'] not in live and all((root / p).exists() for p in g['required_paths'])]


def run(root: Path, gate_ids: list[str], gates_file: Path, run_id: str, env: dict[str, str], timeout: int = 2400,
        approvals_report=None) -> dict:
    # 先取指纹、再读配置，命令与摘要出自同一份字节：读完之后工作区再变，执行后的复核能发现（R7-04）
    start = tree_fingerprint(root)
    config_bytes = gates_file.read_bytes()
    config = json.loads(config_bytes)
    by_id = {g['id']: g for g in config['gates']}
    if not gate_ids:
        raise ValueError('一个门禁都没有选中，不能当作通过（R4-06）')
    unknown = [g for g in gate_ids if g not in by_id]
    if unknown:
        raise ValueError(f'没有这些门禁：{unknown}')
    live = live_ids(root, config)
    out = root / 'reports' / 'runtime' / run_id
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        out.mkdir()  # 运行编号只用一次：重复使用会读到上次留下的报告（R3-06）
    except FileExistsError:
        raise ValueError(f'运行编号 {run_id} 已经用过，换一个') from None
    report = {
        'run_id': run_id, 'started_at': now(), 'commit': git(root, 'rev-parse', 'HEAD') or None,
        'clean': git(root, 'status', '--porcelain') == '', 'python': platform.python_version(), 'platform': platform.platform(),
        'gates_file': gates_file.resolve().relative_to(root).as_posix() if gates_file.resolve().is_relative_to(root) else str(gates_file),
        'gates_sha256': hashlib.sha256(config_bytes).hexdigest(), 'gates': {},
    }
    def billing_approved() -> bool:
        """现在这一刻、签名核验后的计费授权；测试可以传入一个每次返回新结果的函数。"""
        source = approvals_report() if callable(approvals_report) else approvals_report
        source = source if source is not None else load_approvals(root)
        return source.approvals.get('extra_billable_test_api_calls') is True

    def live_check() -> str | None:
        """真实模型会产生费用：先取 main 并核验它的授权（R7-02、C-02），可能要等；再核对本地签名授权仍有效（R6-03、C-03）；
        再问远端 main 没有新提交（R3-02）；最后一步、紧贴启动核对受测内容没变（R1-03）。"""
        blocked, main_sha = main_billing(root)
        if blocked:
            return blocked
        try:
            local = billing_approved()
        except (RuntimeError, ValueError) as exc:
            return f'本地授权无法核验（{exc}），不启动真实模型测试'
        if not local:
            return '没有人签名的 extra_billable_test_api_calls 授权（ADR-018）'
        if remote_main(root) != main_sha:  # 验签期间远端 main 又有新提交，或问不到（R1-04、R2-03、R3-02）
            return 'origin 上的 main 在核验之后又有新提交（或查询失败），不启动真实模型测试；重跑一次'
        if report['changed_during_run'] or tree_fingerprint(root) != start:
            return '受测内容在运行期间变了，不启动真实模型测试'
        return None

    report['billable_at_start'] = billing_approved() if live & set(gate_ids) else False
    report['changed_during_run'] = False
    for gid in gate_ids:
        gate = {**by_id[gid], 'requires_live': gid in live}
        report['gates'][gid] = run_gate(root, gate, out, run_id, env, timeout, live_check)
        # 每个门禁结束都复核受测内容：变了，这次的结果就不是某一个代码状态的结果（R4-04、R6-05）
        if tree_fingerprint(root) != start:
            report['changed_during_run'] = True
    report['finished_at'] = now()
    report['results'] = {gid: g['status'] for gid, g in report['gates'].items()}
    # 运行期间提交号或工作区变了，整次运行就不是某一个代码状态的结果，不算通过（收口复核 C-02）
    report['ok'] = all(s == 'PASS' for s in report['results'].values()) and not report['changed_during_run']
    (out / 'gates.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def record_milestone(root: Path, milestone: str, report: dict) -> Path:
    """里程碑的门禁证据：只在全部通过、工作区干净时写，绑定到运行时的提交。"""
    if not report['ok']:
        raise ValueError(f'{milestone} 的门禁没有全部通过：{report["results"]}')
    if not report['clean'] or not report['commit'] or report.get('changed_during_run', True):
        raise ValueError('工作区不干净、没有提交号，或运行期间提交号与工作区变了，门禁结果不能作为里程碑证据')
    if git(root, 'rev-parse', 'HEAD') != report['commit'] or git(root, 'status', '--porcelain') != '':
        raise ValueError('写证据时的提交号或工作区与运行时不同')
    committed = subprocess.run(['git', 'show', f"{report['commit']}:quality/gates.json"], cwd=root, capture_output=True)
    if report['gates_file'] != 'quality/gates.json' or committed.returncode != 0 or \
            hashlib.sha256(committed.stdout).hexdigest() != report['gates_sha256']:
        raise ValueError('里程碑证据只认被测提交里的 quality/gates.json，自定义的门禁文件只用于调试')
    evidence = {
        'milestone': milestone, 'commit': report['commit'], 'run_id': report['run_id'], 'recorded_at': now(),
        'gates_sha256': report['gates_sha256'], 'results': report['results'],
        'logs': {c['log']: c['log_sha256'] for g in report['gates'].values() for c in g['commands']},
    }
    path = root / 'reports' / 'evidence' / f'milestone-{milestone}.gates.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pick = parser.add_mutually_exclusive_group(required=True)
    pick.add_argument('--gates', help='逗号分隔的门禁编号，如 G0,G1')
    pick.add_argument('--milestone', help='运行这个里程碑在 .ai/checkpoints.json 里的 gates')
    pick.add_argument('--established', action='store_true', help='运行入口已建立、不需要真实模型的门禁')
    parser.add_argument('--record', action='store_true', help='与 --milestone 一起用：通过后写里程碑的门禁证据')
    parser.add_argument('--run-id')
    parser.add_argument('--gates-file', type=Path, help='默认是被测仓库的 quality/gates.json；自定义文件的结果不能 --record')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if args.record and not args.milestone:
        parser.error('--record 要和 --milestone 一起用')
    root = args.root.resolve()
    gates_file = args.gates_file or root / 'quality/gates.json'
    if args.milestone:
        milestones = {m['id']: m for m in json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))['milestones']}
        if args.milestone not in milestones:
            parser.error(f'没有里程碑 {args.milestone}')
        gate_ids = milestones[args.milestone]['gates']
    elif args.established:
        gate_ids = established(root, gates_file)
    else:
        gate_ids = [g.strip() for g in args.gates.split(',') if g.strip()]
    run_id = args.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-gates'
    if not all(c.isalnum() or c in '-_.' for c in run_id) or run_id.startswith('.') or '..' in run_id:
        parser.error('run-id 只能包含字母、数字、连字符、下划线与点，不能以点开头')
    try:
        report = run(root, gate_ids, gates_file, run_id, dict(os.environ))
    except ValueError as exc:
        parser.error(str(exc))
    for gid, gate in report['gates'].items():
        print(f"{gid:<4} {gate['status']:<8} {gate['reason']}")
    if report['changed_during_run']:
        print('运行期间提交号或工作区变了：这次结果不算通过，在干净、不变的工作区重跑', file=sys.stderr)
    print(f"结果：reports/runtime/{run_id}/gates.json（提交 {report['commit']}，工作区{'干净' if report['clean'] else '有改动'}）")
    if args.record:
        try:
            print(f'里程碑门禁证据：{record_milestone(root, args.milestone, report).relative_to(root)}')
        except ValueError as exc:
            print(f'没有写里程碑门禁证据：{exc}', file=sys.stderr)
            return 1
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
