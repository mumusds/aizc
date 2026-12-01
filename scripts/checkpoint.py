#!/usr/bin/env python3
"""里程碑检查点：现在该做哪个里程碑、哪些任务可以开工、是否必须停下等人（T062，docs/40 第 7 节）。

    python scripts/checkpoint.py                       输出 JSON；退出码见下
    python scripts/checkpoint.py --gates-result <文件>  用门禁执行器在当前提交上的结果核对里程碑的 gates
    python scripts/checkpoint.py --summary             只输出，不以退出码表达停下（CI 用）
    python scripts/checkpoint.py --root <目录>         核对另一个仓库（测试用）

里程碑按 .ai/checkpoints.json 的顺序推进。一个里程碑出关要同时满足：任务全部 done；`gates` 列出的门禁真实通过；
里程碑报告在 reports/evidence/milestone-M?.md；硬检查点还要人的批准有效（scripts/approvals.py，ADR-018）。
当前里程碑是第一个没有出关的里程碑，可以开工的任务是它（及之前）里依赖全部 done、自己还没 done 的任务。

门禁通过的证明：
- 入库的里程碑门禁证据 reports/evidence/milestone-M?.gates.json（`scripts/run_gates.py --milestone M? --record`
  在干净的工作区写出）。它算数要同时满足：提交号 E 在当前历史里；记录的 quality/gates.json 摘要等于 E 里的那份；
  从 E 到写入里程碑报告的那个提交之间只改了证据与任务状态（reports/evidence/、.ai/state.json、.ai/checkpoints.json、
  任务表与由它生成的文档、MANIFEST.json），也就是出关的正是受测的那份代码（R2-02）。出关之后不必每次重跑。
- --gates-result 指向的门禁执行器结果（reports/runtime/<run_id>/gates.json）：提交号必须正好是当前 HEAD，运行时工作区
  干净，用的是 HEAD 里的 quality/gates.json（路径与摘要都对上，R3-02）。它列出的门禁以它为准，当前的 FAIL、NOT_RUN
  不会被历史证据里的 PASS 盖过。
- 硬检查点的批准另算（ADR-021）：人在批准记录里写明 approved_commit，也就是他验收的那份代码；它与受测提交只能差
  证据与任务状态的改动，不论哪个在前。检查点停下时把受测提交号写在理由里，人照着填。批准只覆盖它写明的代码：
  验收时或批准之后改了产品代码、重跑了门禁，受测提交就变了，要人对新版再批准一次（R3-03、R4-01、R7-01）；
  只改这个里程碑的其他字段不会让旧批准覆盖新代码（R2-01）。批准从哪个分支、经过怎样的合并进来都不影响这个判断
  （R6-02、C-04、R1-01）；批准之后才合进来的产品改动属于后面的工作，由后面里程碑的门禁与检查点覆盖。
  门禁证据有效、只差新签名时，检查点返回“停下等人”，不要求重跑门禁（R6-01）。批准记录只取签名核验时读到的那一份：
  核验之后检查点文件又变了，就停下要求重跑（R3-01）；签名核验已判违规时不再读里程碑记录；返回继续或完成之前再读一次
  HEAD、检查点文件与全部授权内容的摘要，运行期间变了也停下（R4-02、R5-03）。approved_commit 必须是提交，不能是树（R3-05）。
- 最后一个里程碑之后没有里程碑覆盖新的改动，所以它出关时，受测提交必须与当前 HEAD 只差证据与任务状态（R3-03）。
- 当前提交的 --gates-result 只用于“出关点就是当前提交”的里程碑：里程碑出关之后接着开发，新的结果不再套到它身上。

退出码：0 有事可做；2 必须停下（停在未批准的硬检查点、授权内容违规，或当前里程碑没有依赖已满足的任务）；3 全部里程碑已出关；1 文件或用法错误。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTINUE, ERROR, STOP, DONE = 0, 1, 2, 3


def load_approvals_module():
    spec = importlib.util.spec_from_file_location('approvals', ROOT / 'scripts/approvals.py')
    module = sys.modules.setdefault('approvals', importlib.util.module_from_spec(spec))
    spec.loader.exec_module(module)
    return module


def head_commit(root: Path) -> str | None:
    proc = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else None


def is_ancestor(root: Path, commit: str, head: str) -> bool:
    proc = subprocess.run(['git', 'merge-base', '--is-ancestor', commit, head], cwd=root, capture_output=True, text=True)
    return proc.returncode == 0


CLOSING_PREFIXES = ('reports/evidence/',)
CLOSING_FILES = {'.ai/state.json', '.ai/checkpoints.json', 'tasks/BACKLOG.json', 'tasks/TASKS.md', 'docs/23_ROADMAP_TASKS.md',
                 'docs/24_REQUIREMENTS_TRACEABILITY.md', 'MANIFEST.json'}


def git_out(root: Path, *args: str) -> str | None:
    proc = subprocess.run(['git', *args], cwd=root, capture_output=True)
    return proc.stdout.decode('utf-8', 'replace') if proc.returncode == 0 else None


def same_code(root: Path, commit: str, target: str | None) -> bool:
    """commit 与 target（None 表示工作区）的内容只差证据与任务状态文件。比的是两份内容本身，不论谁先谁后（R4-01）。"""
    changed = git_out(root, 'diff', '--name-only', '-z', '--no-renames', commit, *([target] if target else []))
    if changed is None:
        return False
    return all(p.startswith(CLOSING_PREFIXES) or p in CLOSING_FILES for p in changed.split('\0') if p)


def report_commit(root: Path, milestone: str) -> str | None:
    """最后一次写入或更新里程碑报告的提交；还没提交时为 None（与工作区比较）。

    用最新的一版：硬检查点返工时，代理改代码、重跑门禁、更新报告，人对新版重新签名（收口复核 C-01）。
    """
    latest = (git_out(root, 'log', '-1', '--format=%H', '--', f'reports/evidence/milestone-{milestone}.md') or '').split()
    return latest[0] if latest else None


def recorded_results(root: Path, m: dict, head: str | None) -> tuple[dict[str, str], str | None]:
    """入库的里程碑门禁证据与它的受测提交；不满足模块说明里的条件就是 ({}, None)。批准另由 approval_covers 判断。"""
    milestone = m['id']
    path = root / f'reports/evidence/milestone-{milestone}.gates.json'
    if head is None or not path.is_file():
        return {}, None
    evidence = json.loads(path.read_text(encoding='utf-8'))
    commit = evidence.get('commit')
    if evidence.get('milestone') != milestone or not isinstance(commit, str) or not is_ancestor(root, commit, head):
        return {}, None
    gates_file = subprocess.run(['git', 'show', f'{commit}:quality/gates.json'], cwd=root, capture_output=True)
    if gates_file.returncode != 0 or hashlib.sha256(gates_file.stdout).hexdigest() != evidence.get('gates_sha256'):
        return {}, None
    if not same_code(root, commit, report_commit(root, milestone)):
        return {}, None
    return dict(evidence.get('results', {})), commit


def approval_covers(root: Path, m: dict, tested: str | None) -> bool:
    """硬检查点的批准覆盖受测代码：批准记录写明的 approved_commit 与受测提交只差证据与任务状态（ADR-021）。
    没写明、或写的提交在这个仓库里不存在，都不算。"""
    approved = m.get('approved_commit')
    if tested is None or not m.get('approved_at') or not isinstance(approved, str) or not approved:
        return False
    if (git_out(root, 'cat-file', '-t', approved) or '').strip() != 'commit':  # 树对象号也能比较内容，但它不是提交（R3-05）
        return False
    return same_code(root, tested, approved)


def read_milestones(root: Path):
    try:
        return json.loads((root / '.ai/checkpoints.json').read_text(encoding='utf-8'))['milestones']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def evaluate(root: Path, gates_result: dict | None, approvals_report) -> dict:
    head = head_commit(root)
    out = {'head': head, 'gates_result_commit': (gates_result or {}).get('commit'), 'approvals_mode': approvals_report.mode,
           'approval_violations': approvals_report.violations, 'milestones': [], 'current_milestone': None, 'allowed_tasks': [],
           'authority_digest': getattr(approvals_report, 'digest', None) or None}  # 外部驱动只用与它一致的预算（ADR-027）
    if approvals_report.violations:  # 先看违规：违规时不再遍历可能损坏的记录（R4-02）
        out.update(decision='stop', reason='授权内容违规，所有授权按否处理；先由人处理违规')
        return out
    milestones = read_milestones(root)
    verified = getattr(approvals_report, 'checkpoints', None)
    if milestones is None or (verified is not None and verified != milestones):  # 签名核验之后检查点文件又变了（R3-01）
        out.update(decision='stop', reason='签名核验之后 .ai/checkpoints.json 又变了或读不了：重新运行检查点')
        return out
    out.update(decide(root, gates_result, approvals_report, milestones, head))
    # 返回继续或完成之前再读一次：运行期间合入了撤回批准、改了预算之类，就不能按旧的记录放行（R4-02、R5-03）
    digest = getattr(approvals_report, 'digest', None)
    main_ref, main_sha = getattr(approvals_report, 'main_ref', None), getattr(approvals_report, 'main_sha', None)
    if out['decision'] != 'stop' and (head_commit(root) != head or read_milestones(root) != milestones
                                      or (digest and load_approvals_module().authority_digest(root) != digest)
                                      or (main_ref and load_approvals_module().Git(root).main_line() != (main_ref, main_sha))):
        out.update(decision='stop', reason='检查点运行期间 HEAD、授权内容或核验时的 main 变了：重新运行检查点', allowed_tasks=[])
    return out


def decide(root: Path, gates_result: dict | None, approvals_report, milestones: list[dict], head: str | None) -> dict:
    tasks = json.loads((root / 'tasks/BACKLOG.json').read_text(encoding='utf-8'))
    by_id = {t['id']: t for t in tasks}
    current_results = {}
    head_gates = subprocess.run(['git', 'show', 'HEAD:quality/gates.json'], cwd=root, capture_output=True)
    head_digest = hashlib.sha256(head_gates.stdout).hexdigest() if head_gates.returncode == 0 else None
    if (gates_result is not None and head is not None and gates_result.get('commit') == head and gates_result.get('clean') is True
            and gates_result.get('gates_file') == 'quality/gates.json' and head_digest is not None
            and gates_result.get('gates_sha256') == head_digest and gates_result.get('changed_during_run') is False):
        current_results = dict(gates_result.get('results', {}))
    rows = []
    for m in milestones:
        mine = [t for t in tasks if t['milestone'] == m['id']]
        recorded, recorded_commit = recorded_results(root, m, head)
        applies_now = bool(current_results) and same_code(root, head, report_commit(root, m['id']))
        gates = {}
        for g in m['gates']:
            gates[g] = current_results[g] if applies_now and g in current_results else recorded.get(g, 'NOT_RUN')
        tested = head if applies_now and all(g in current_results for g in m['gates']) else recorded_commit
        signed = m['checkpoint'] == 'hard' and bool(approvals_report.approved.get(m['id']))
        covered = signed and approval_covers(root, m, tested)
        row = {
            'id': m['id'],
            'checkpoint': m['checkpoint'],
            'tasks_done': sum(t['status'] == 'done' for t in mine),
            'tasks_total': len(mine),
            'gates': gates,
            'report': (root / f"reports/evidence/milestone-{m['id']}.md").is_file(),
            'tested_commit': tested,
            'approved': covered,
            'approval_stale': signed and not covered,
        }
        row['tasks_complete'] = row['tasks_done'] == row['tasks_total']
        row['gates_passed'] = all(v == 'PASS' for v in gates.values())
        # 最后一个里程碑之后没有里程碑覆盖新改动：受测的发布候选必须就是当前代码（R3-03）
        row['current_candidate'] = m is not milestones[-1] or (tested is not None and head is not None and same_code(root, head, tested))
        row['ready_for_review'] = row['tasks_complete'] and row['gates_passed'] and row['report'] and row['current_candidate']
        row['exited'] = row['ready_for_review'] and (m['checkpoint'] == 'soft' or row['approved'])
        rows.append(row)

    out = {'milestones': rows}
    current = next((r for r in rows if not r['exited']), None)
    out['current_milestone'] = current['id'] if current else None
    if current is None:
        out.update(decision='done', reason='全部里程碑已出关', allowed_tasks=[])
        return out
    order = [r['id'] for r in rows]
    open_milestones = set(order[:order.index(current['id']) + 1])
    out['allowed_tasks'] = [t['id'] for t in tasks if t['milestone'] in open_milestones and t['status'] != 'done'
                            and t['status'] != 'blocked' and all(by_id[d]['status'] == 'done' for d in t['depends_on'])]
    if current['ready_for_review'] and current['checkpoint'] == 'hard':
        why = '已有的批准写的是另一个版本，等人对这一版重新签名' if current['approval_stale'] else '等人签名批准'
        out.update(decision='stop', reason=f"{current['id']} 是硬检查点：报告已写、门禁已过，{why}；"
                                           f"批准时 approved_commit 填 {current['tested_commit']}（ADR-018、ADR-021）")
        out['allowed_tasks'] = []
    elif current['tasks_complete']:
        missing = [k for k, v in (('门禁', current['gates_passed']), ('里程碑报告', current['report']),
                                  ('当前提交上的门禁（发布候选必须就是当前代码）', current['current_candidate'])) if not v]
        out.update(decision='continue', reason=f"{current['id']} 的任务已全部完成，还差：{'、'.join(missing)}")
    elif out['allowed_tasks']:
        out.update(decision='continue', reason=f"{current['id']} 还有可以开工的任务")
    else:
        out.update(decision='stop', reason=f"{current['id']} 没有依赖已满足的任务（都受阻或互相等待）：记为 BLOCKED，等人处理")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--gates-result', type=Path)
    parser.add_argument('--summary', action='store_true', help='只输出状态；只有文件错误才以非零退出')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        gates_result = json.loads(args.gates_result.read_text(encoding='utf-8')) if args.gates_result else None
        out = evaluate(root, gates_result, load_approvals_module().check(root))
    except (OSError, ValueError, KeyError) as exc:
        print(f'无法读取检查点、任务表或门禁结果：{exc}', file=sys.stderr)
        return ERROR
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.summary:
        return CONTINUE
    return {'continue': CONTINUE, 'stop': STOP, 'done': DONE}[out['decision']]


if __name__ == '__main__':
    sys.exit(main())
