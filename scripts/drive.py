#!/usr/bin/env python3
"""外部驱动（审核报告 A4，ADR-027）：在开发虚拟机里一轮一轮启动无人值守的 Claude Code 会话，按 goal.md 的恢复提示词续做。

    python3 scripts/drive.py              按 .ai/budget.json 的上限一直跑，直到下面任一停止条件
    python3 scripts/drive.py --rounds 1   只跑一轮（试运行）
    python3 scripts/drive.py --dry-run    只做检查点判断，不启动会话
    touch reports/runtime/drive/STOP      人叫停：驱动在 POLL_S 秒内停下，正在运行的会话整组终止；删掉它才能再启动

建议在 tmux 或 systemd 里运行（docs/40_AUTONOMOUS_DEV_VM.md 第 7 节）。同一个工作树同时只能有一个驱动
（reports/runtime/drive/lock 上的进程锁）。每一轮：

1. 有 STOP 文件或收到终止信号、轮数或总时长用完、连续没有进展、同一根因的失败或同一受阻项的次数到上限，就停。
2. 运行 scripts/checkpoint.py，解析它输出的 JSON，结论与退出码一致才算数：continue 继续；stop 停下等人（未批准的
   硬检查点、授权违规、当前里程碑的任务全部受阻或互相等待）；done 全部完成。解析不了、对不上或超时，按检查点出错停下。
   停下时把检查点的结论原样写进 stop.json。
3. 预算只用检查点核验过的版本：驱动读一次授权内容，摘要与检查点输出的 authority_digest 一致，才按其中的预算办；
   不一致就停。按它判断总时长 max_wall_clock_hours、无进展轮数 max_consecutive_no_progress_rounds、同一根因的失败
   与同一受阻项的次数 max_same_root_cause_attempts、单个会话的迭代数 max_iterations_per_session。
4. 启动一次会话：claude -p <恢复提示词> --permission-mode bypassPermissions
   --max-turns <max_iterations_per_session × TURNS_PER_ITERATION> --output-format json。迭代是 goal.md 的一整轮
   开发循环，不是一次工具调用（ADR-029）；单个会话实际受 --session-timeout-minutes 与总时长约束。会话在自己的进程组
   里运行；超时、正常结束、人叫停或驱动收到终止信号时，整组终止并回收，
   下一轮不会与上一轮留下的进程同时改工作树。用完本轮的轮数（error_max_turns）是正常结束；非零退出、超时或启动
   失败算失败，根因是退出码加结果的 subtype，失败之间按指数退避。
5. 进展看三样（ADR-029）：.ai/state.json 的 last_verified_commit 变了；completed_tasks 多了任务；会话期间本地分支上
   多了非合并提交，而且改到 .ai/state.json 以外的文件。只改状态文件、只合并已有的提交、没提交的改动都不算。
   受阻项（blockers 的 task 与 reason）在没有进展的轮次里重复出现才计数；其他任务有进展时，受阻的任务不让驱动停下
   （受阻的任务记为 BLOCKED，代理转做别的独立任务）。
6. 记录写到 reports/runtime/drive/<运行编号>/（不入库）：round-NN.json（检查点结论、会话结果、前后的快照、所用预算），
   round-NN.out 与 round-NN.err 是会话的输出，stop.json 是停下的原因。

所有步骤共用一个截止时间：检查点、会话与退避都按剩余时间限时，第一次检查点按未核验的预算只缩短不放宽；会话结束后
的回收与快照用截止时间之前预留的 GRACE_S 秒。已知限制：会话里自己另开会话（setsid）的进程不在进程组里，要整体兜底
就用 systemd 运行（KillMode=control-group）。驱动本身不改仓库里的文件，只写 reports/runtime/drive/。
退出码：检查点要求停下、全部完成、人叫停或 --dry-run 为 0；其他原因停下、或已有驱动在运行为 1；用法错误为 2。
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = 'reports/runtime/drive'
RESUME_PROMPT = ('读取 AGENTS.md、goal.md、.ai/state.json、.ai/checkpoints.json 和最近一次真实验证报告。从第一个依赖已满足、尚未通过的任务'
                 '继续；保留已有改动，不降低验收标准，不重做已通过的模块；遇到硬检查点停下。')
CONTINUE, STOP, DONE = 0, 2, 3
DECISIONS = {'continue': CONTINUE, 'stop': STOP, 'done': DONE}
CHECKPOINT_TIMEOUT_S = 300.0
SNAPSHOT_TIMEOUT_S = 20.0  # 一次快照（会话之后连同新增提交的查询）的全部 git 命令共用这么长时间（ADR-029 R1-03）
KILL_WAIT_S = 10.0
POLL_S = 1.0  # 会话运行与退避期间，每隔这么久看一次 STOP 与终止信号
GRACE_S = 60.0  # 会话结束后的回收（最多 2 × KILL_WAIT_S）与快照（SNAPSHOT_TIMEOUT_S），预留在截止时间之内
TURNS_PER_ITERATION = 25  # 一个迭代（goal.md 的一整轮开发循环）给会话的工具调用步数（ADR-029）
ROUTINE_FILES = frozenset({b'.ai/state.json'})  # 只改这些文件的提交是例行更新，不算进展（R2-02、ADR-029）
monotonic = time.monotonic  # git 查询的截止时间按真实时间；单独取出，测试可以替换
SHA = re.compile(r'[0-9a-f]{40}([0-9a-f]{24})?')
GIT = 'git'  # 测试可以换成慢的替身
# 不受用户 git 配置影响的固定口径：重命名拆成删与增、根提交与空树比较、不夹带签名与颜色（R2-02、R2-03）
LOG_ARGS = ('log', '--no-merges', '--no-renames', '--root', '--no-show-signature', '--no-color', '-z', '--format=',
            '--name-only', '--stdin')
TAG_ENV = 'ZC_DRIVE_WORKTREE'  # 会话与检查点的进程都带上工作树路径；回收时按它找，另开会话（setsid）的进程也找得到（R3-02）。
# 驱动自己的只读 git 查询不带（见 git_out）
_signal_name: str | None = None  # 信号处理器只记下信号名，由主流程在安全的位置处理（R2-04）


@dataclass
class Budget:
    wall_clock_s: float
    no_progress_rounds: int
    max_turns: int
    same_cause_attempts: int


@dataclass
class Options:
    session_timeout_s: float = 7200.0
    rounds: int | None = None
    backoff_s: float = 60.0
    dry_run: bool = False


def parse_budget(budget) -> Budget:
    def positive(key: str, kinds: tuple[type, ...]):
        value = budget.get(key) if isinstance(budget, dict) else None
        if isinstance(value, bool) or not isinstance(value, kinds) or not 0 < value < math.inf:
            raise ValueError(f'{key} 必须是有限的正数，实际是 {value!r}')
        return value
    try:
        wall = positive('max_wall_clock_hours', (int, float)) * 3600.0
    except OverflowError as exc:
        raise ValueError(f'max_wall_clock_hours 太大：{exc}') from exc
    if not math.isfinite(wall):
        raise ValueError('max_wall_clock_hours 换算成秒后不是有限数')
    return Budget(wall_clock_s=wall, no_progress_rounds=positive('max_consecutive_no_progress_rounds', (int,)),
                  max_turns=positive('max_iterations_per_session', (int,)) * TURNS_PER_ITERATION,
                  same_cause_attempts=positive('max_same_root_cause_attempts', (int,)))


def unverified_budget(root: Path) -> Budget | None:
    """未经核验的预算，只用来缩短第一次检查点的时限（R2-06）。"""
    try:
        return parse_budget(json.loads((root / '.ai/budget.json').read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return None


def load_approvals():
    sys.dont_write_bytecode = True  # 驱动只写 reports/runtime/drive/（R2-08）
    spec = importlib.util.spec_from_file_location('zc_approvals', ROOT / 'scripts/approvals.py')
    module = sys.modules.setdefault('zc_approvals', importlib.util.module_from_spec(spec))
    spec.loader.exec_module(module)
    return module


def verified_budget(root: Path, digest: str | None) -> Budget:
    """读一次授权内容；摘要与检查点核验过的一致，才用其中的预算（R2-03）。"""
    approvals = load_approvals()
    auth = approvals.authority(approvals.disk_reader(root))
    if not digest or approvals.digest_of(auth) != digest:
        raise ValueError('检查点没有给出授权摘要，或核验之后授权内容变了')
    return parse_budget(auth.get('budget'))


def git_out(root: Path, deadline: float, *args: str, stdin: bytes | None = None,
            interrupted: Callable[[], str | None] = lambda: None) -> bytes | None:
    """按共用的截止时间（monotonic）运行一条 git 命令，等待期间每 POLL_S 秒问一次叫停（R3-02）。没时间了、被叫停、
    出错、超时，或退出码为 0 却有诊断输出（例如跳过了读不了的引用），都返回 None（ADR-029 R1-03、R2-01）。"""
    if interrupted() or deadline - monotonic() <= 0:
        return None
    try:  # 自己的进程组：叫停或超时时整组终止，git 运行期间还在组里的子进程一并终止（收口复核 F3）。驱动的四种只读查询
        # 本来不派生子进程（用例用 GIT_TRACE 核对），离开进程组或比 git 活得更久的进程不另外追踪（ADR-029“代价”）
        proc = subprocess.Popen([GIT, *args], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
    except OSError:
        return None
    out = err = None
    with proc:
        data = stdin or b''
        while out is None:
            left = deadline - monotonic()
            if interrupted() or left <= 0:  # 组长还没被回收，进程组号不会被别的进程重用
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(proc.pid, signal.SIGKILL)
                return None
            try:
                out, err = proc.communicate(data, timeout=min(POLL_S, left))
            except subprocess.TimeoutExpired:
                data = None  # 输入在第一次调用时已交给 communicate，重试时不再传
    return out if proc.returncode == 0 and not err.strip() else None


def read_refs(raw: bytes) -> list[tuple[str, bytes]] | None:
    """for-each-ref 的输出按 LF 字节切分（引用名可以含 U+2028 等字符，R3-03），每一行都必须是“提交号 空格 refs/…”，
    有一行不合格（含空行）就整份作废（R2-01、收口复核 F4）。没有输出表示没有引用。"""
    if not raw:
        return []
    if not raw.endswith(b'\n'):
        return None
    pairs = [line.split(b' ', 1) for line in raw[:-1].split(b'\n')]
    if not all(len(p) == 2 and SHA.fullmatch(p[0].decode('ascii', 'replace')) and p[1].startswith(b'refs/') for p in pairs):
        return None
    return [(sha.decode('ascii'), ref) for sha, ref in pairs]


def objects_present(root: Path, deadline: float, shas: list[str], interrupted: Callable[[], str | None]) -> bool:
    """快照记下的每个对象号都必须在对象库里（四种对象都可以：引用可以指向 blob 或 tree，收口复核 F2）；
    引用指向缺失的对象时快照作废（R3-01）。"""
    out = git_out(root, deadline, 'cat-file', '--batch-check=%(objectname) %(objecttype)',
                  stdin=''.join(f'{sha}\n' for sha in shas).encode(), interrupted=interrupted)
    lines = out.decode('ascii', 'replace').splitlines() if out is not None else None
    return lines is not None and len(lines) == len(shas) and all(
        line in {f'{sha} {kind}' for kind in ('commit', 'tag', 'tree', 'blob')} for sha, line in zip(shas, lines, strict=True))


def snapshot(root: Path, deadline: float, interrupted: Callable[[], str | None] = lambda: None) -> dict:
    """进展看 last_verified_commit、completed_tasks 与本地分支上新增的提交（ADR-029）。tips 是本地分支与 HEAD 的提交
    （会话后的候选），known 是全部引用与 HEAD 的提交（会话前的排除基线，R3-04）；读不全、对象缺失时两者都为 None，
    不当成空集合（R1-01、R1-02、R3-01）。HEAD 与状态文件的摘要只作记录（R2-02）。"""
    head = git_out(root, deadline, 'rev-parse', '--verify', 'HEAD', interrupted=interrupted)
    refs = git_out(root, deadline, 'for-each-ref', '--format=%(objectname) %(refname)', interrupted=interrupted) \
        if head else None
    head_sha = head.decode('ascii', 'replace').strip() if head else None
    head_sha = head_sha if head_sha and SHA.fullmatch(head_sha) else None
    pairs = read_refs(refs) if refs is not None else None
    tips = known = None
    if head_sha and pairs is not None:
        everything = sorted({sha for sha, _ in pairs} | {head_sha})
        if objects_present(root, deadline, everything, interrupted):
            tips = sorted({sha for sha, ref in pairs if ref.startswith(b'refs/heads/')} | {head_sha})
            known = everything
    shot = {'head': head_sha, 'tips': tips, 'known': known,
            'state_sha256': None, 'last_verified_commit': None, 'completed_tasks': [], 'blockers': []}
    try:
        raw = (root / '.ai/state.json').read_bytes()
        shot['state_sha256'] = hashlib.sha256(raw).hexdigest()
        state = json.loads(raw)
    except (OSError, ValueError):
        return shot
    if not isinstance(state, dict):
        return shot
    lvc, done, blockers = state.get('last_verified_commit'), state.get('completed_tasks'), state.get('blockers')
    shot['last_verified_commit'] = lvc if isinstance(lvc, str) and lvc else None
    shot['completed_tasks'] = sorted({t for t in done if isinstance(t, str)}) if isinstance(done, list) else []
    shot['blockers'] = sorted({f"{b.get('task')}：{b.get('reason')}" for b in blockers if isinstance(b, dict)}) \
        if isinstance(blockers, list) else []
    return shot


def path_record(raw: bytes) -> str | dict:
    """合法 UTF-8 的路径记成字符串，其余记成 {'bytes_hex': …}，写进 JSON 后仍能无歧义还原（R2-04）。"""
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return {'bytes_hex': raw.hex()}


def new_work(root: Path, before: dict, after: dict, deadline: float,
             interrupted: Callable[[], str | None] = lambda: None) -> list[str | dict] | None:
    """会话后本地分支与 HEAD 上、会话前任何引用都够不到的非合并提交改到的文件，例行文件除外（ADR-029）。
    前后任一快照不全、git 出错或超时，返回 None，按没有新提交处理（R1-01）。提交经标准输入传给 git，不受命令行长度
    限制；路径用 -z 按字节取，不经 git 的引号转义（R1-04）。"""
    if before.get('known') is None or after.get('tips') is None:
        return None
    revs = ''.join(f'{sha}\n' for sha in after['tips']) + ''.join(f'^{sha}\n' for sha in before['known'])
    out = git_out(root, deadline, *LOG_ARGS, stdin=revs.encode(), interrupted=interrupted)
    if out is None:
        return None
    names = {raw for raw in out.split(b'\0') if raw and raw not in ROUTINE_FILES}  # 按原始字节去重（R2-04）
    return [path_record(raw) for raw in sorted(names)]


def latch(interrupted: Callable[[], str | None]) -> Callable[[], str | None]:
    """记住第一次看到的叫停原因：STOP 随后被删也照样算叫停（ADR-027 R3-01、收口复核 F1）。"""
    seen: list[str] = []

    def check() -> str | None:
        if not seen and (why := interrupted()):
            seen.append(why)
        return seen[0] if seen else None
    return check


def observe(root: Path, before: dict, interrupted: Callable[[], str | None], *,
            work: bool = True) -> tuple[dict, list[str | dict] | None, str | None]:
    """会话之后的快照与新增提交共用一个 SNAPSHOT_TIMEOUT_S（R1-03）；work 为假（叫停已生效）时不查新增提交。
    查询期间人叫停或驱动收到信号，就不再运行 git，返回第一次看到的叫停原因（R3-02）。"""
    deadline = monotonic() + SNAPSHOT_TIMEOUT_S
    stop_seen = latch(interrupted)
    after = snapshot(root, deadline, stop_seen)
    work_files = new_work(root, before, after, deadline, stop_seen) if work and not stop_seen() else None
    return after, work_files, stop_seen()


def made_progress(before: dict, after: dict, work: list[str | dict] | None = None) -> bool:
    return ((after['last_verified_commit'] is not None and after['last_verified_commit'] != before['last_verified_commit'])
            or bool(set(after['completed_tasks']) - set(before['completed_tasks'])) or bool(work))


def run_checkpoint(root: Path, timeout_s: float, stop_requested: Callable[[], str | None], prefix: Path) -> dict:
    """与会话一样在独立进程组里运行，等待期间照样响应叫停（R3-03）。返回退出码（超时为 None）、输出、叫停原因与回收结果。"""
    result = run_command([sys.executable, '-I', '-B', str(root / 'scripts/checkpoint.py'), '--root', str(root)],
                         root, max(timeout_s, 1.0), prefix, stop_requested, tag=str(root), record=session_record(root))
    read = lambda suffix: Path(f'{prefix}{suffix}').read_text(encoding='utf-8', errors='replace')
    err = read('.err') + (f'\n检查点运行超过 {timeout_s:.0f} 秒' if result['timed_out'] else '')
    return {'exit_code': None if result['timed_out'] else result['exit_code'], 'stdout': read('.out'), 'stderr': err,
            'stopped': result['stopped'], 'reaped': result['reaped']}


def session_record(root: Path) -> Path:
    return root / RUNTIME / 'session.json'



def interpret(code: int | None, stdout: str, stderr: str) -> tuple[str, str, dict | None]:
    """检查点的结果归为 continue、stop、done 或 error，附原因与原始结论。"""
    try:
        out = json.loads(stdout)
        decision = out['decision']
        expected = DECISIONS[decision]
    except (ValueError, KeyError, TypeError) as exc:
        return 'error', f'检查点没有给出可解析的结论（退出码 {code}）：{stderr.strip()[-1000:] or exc!r}', None
    if code != expected:
        return 'error', f'检查点的结论 {decision} 与退出码 {code} 对不上', out
    return decision, str(out.get('reason', '')), out


def group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    return True


def tagged(tag: str) -> list[int]:
    """带着这个工作树标记的活进程（不含驱动自己）。读不了的进程属于别的用户，不是驱动启动的。"""
    needle, me, pids = f'{TAG_ENV}={tag}'.encode(), os.getpid(), []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit() or int(entry.name) == me:
            continue
        try:
            if needle in (entry / 'environ').read_bytes().split(b'\0'):
                pids.append(int(entry.name))
        except OSError:
            continue
    return pids


def start_time(pid: int) -> str | None:
    """进程的启动时刻（/proc/<pid>/stat 第 22 项），用来确认进程号没有被别的进程重用。"""
    try:
        return Path(f'/proc/{pid}/stat').read_text(encoding='utf-8').rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def terminate(pgid: int | None, tag: str | None, poll: Callable[[], object] = lambda: None) -> bool:
    """终止并回收：进程组 pgid，加上所有带工作树标记的进程。先 SIGTERM，等 KILL_WAIT_S 秒，再 SIGKILL。返回是否都已不在。
    poll 回收组长，免得它的僵尸让整组看起来还在。"""
    def alive() -> bool:
        poll()
        return (pgid is not None and group_alive(pgid)) or bool(tag and tagged(tag))
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if not alive():
            break
        targets = [-pgid] if pgid is not None and group_alive(pgid) else []  # 组已不在就不再按组号发信号（收口复核的后续待办）
        for pid in targets + (tagged(tag) if tag else []):
            try:
                os.kill(pid, sig)  # 负数是整个进程组
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + KILL_WAIT_S
        while time.monotonic() < deadline and alive():
            time.sleep(0.1)
    return not alive()


def write_record(record: Path, data: dict) -> None:
    """原子写入：读到的记录要么是旧的，要么是完整的新记录（R5-03）。"""
    record.parent.mkdir(parents=True, exist_ok=True)
    tmp = record.with_name(record.name + '.tmp')
    tmp.write_text(json.dumps(data), encoding='utf-8')
    os.replace(tmp, record)


def reap_recorded(record: Path, tag: str | None) -> bool:
    """回收上一个驱动留下的进程，只回收能核实归属的：带工作树标记的进程；记录里的进程组，要组长还在、启动时刻一致。
    记录读不了、还在“启动中”，或组还在而组长已不在（组号可能已被无关的进程组重用），都无法核实：保留记录、返回 False，
    由人查看（R3-02、R4-03、R5-02、R5-03）。回收干净才删掉记录。"""
    def unverifiable() -> bool:  # 带标记的进程归属明确，照样回收；归属未明的进程组不碰，保留记录等人（收口复核 F1）
        terminate(None, tag)
        return False

    pgid = None
    if record.exists():
        try:
            info = json.loads(record.read_text(encoding='utf-8'))
            pgid, recorded_start = int(info['pgid']), info['start_time']
        except (OSError, ValueError, KeyError, TypeError):
            return unverifiable()
        if not (isinstance(recorded_start, str) and recorded_start.isdigit()):
            return unverifiable()  # 没记下启动时刻，就核实不了组长身份（收口复核 F2）
        current = start_time(pgid)
        if current is None and group_alive(pgid):
            return unverifiable()
        if current != recorded_start:
            pgid = None  # 组长不在且组已空，或组长的进程号已被重用（原组还有成员时组号不会被重用）：原组已不在
    if not terminate(pgid, tag):
        return False
    record.unlink(missing_ok=True)
    return True


def run_command(cmd: list[str], cwd: Path, timeout_s: float, prefix: Path,
                stop_requested: Callable[[], str | None] = lambda: None, tag: str | None = None,
                record: Path | None = None) -> dict:
    """在独立的进程组里运行命令，输出写到 prefix.out 与 prefix.err，环境里带上工作树标记 tag。每隔 POLL_S 秒看一次叫停；
    超时、正常结束或叫停时，都终止并回收整组与带标记的进程。退出码：超时 124，找不到命令 127，其他启动失败 126，叫停时为 None。"""
    result = {'exit_code': None, 'timed_out': False, 'reaped': True, 'stopped': stop_requested()}
    with open(f'{prefix}.out', 'wb') as out, open(f'{prefix}.err', 'wb') as err:
        if result['stopped']:  # 启动前最后再看一次（R2-01）
            return result
        if record is not None:  # 先记下“启动中”：驱动在记下进程组之前被强行终止，下一个驱动也知道有一个会话归属未明（R5-03）
            write_record(record, {'state': 'starting'})
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True,
                                    env={**os.environ, TAG_ENV: tag} if tag else None)
        except OSError as exc:  # 找不到或不能执行（R2-07）
            if record is not None:
                record.unlink(missing_ok=True)
            err.write(f'启动 {cmd[0]} 失败：{exc!r}\n'.encode())
            return {**result, 'exit_code': 127 if isinstance(exc, FileNotFoundError) else 126}
        deadline = time.monotonic() + timeout_s
        try:
            started_at = start_time(proc.pid)
            if record is not None and started_at is not None:  # 驱动被强行终止时，下一个驱动凭它回收这个进程组（R4-03）
                write_record(record, {'pgid': proc.pid, 'start_time': started_at})  # 读不到启动时刻就保持“启动中”（F2）
            while True:
                try:
                    proc.wait(timeout=max(0.0, min(POLL_S, deadline - time.monotonic())))
                    result['exit_code'] = proc.returncode
                    break
                except subprocess.TimeoutExpired:
                    pass
                result['stopped'] = stop_requested()
                if result['stopped']:
                    break
                if time.monotonic() >= deadline:
                    result.update(exit_code=124, timed_out=True)
                    break
        finally:
            result['reaped'] = terminate(proc.pid, tag, proc.poll)
            if result['reaped'] and record is not None:
                record.unlink(missing_ok=True)
    return result


def run_session(root: Path, timeout_s: float, max_turns: int, prefix: Path, stop_requested: Callable[[], str | None]) -> dict:
    cmd = ['claude', '-p', RESUME_PROMPT, '--permission-mode', 'bypassPermissions', '--max-turns', str(max_turns),
           '--output-format', 'json']
    result = run_command(cmd, root, timeout_s, prefix, stop_requested, tag=str(root), record=session_record(root))
    try:
        subtype = json.loads(Path(f'{prefix}.out').read_text(encoding='utf-8')).get('subtype')
    except (OSError, ValueError, AttributeError):
        subtype = None
    return {**result, 'subtype': subtype if isinstance(subtype, str) else None}


def failure_cause(result: dict) -> str | None:
    """失败的根因；正常结束（含用完本轮轮数的 error_max_turns）返回 None。"""
    if result['timed_out']:
        return 'timeout'
    if result['exit_code'] == 0 or result.get('subtype') == 'error_max_turns':
        return None
    return f"exit {result['exit_code']}" + (f" {result['subtype']}" if result.get('subtype') else '')


def drive(root: Path, opts: Options, log_dir: Path, *,
          checkpoint: Callable[..., dict] = run_checkpoint,
          session: Callable[..., dict] = run_session,
          budget: Callable[[Path, str | None], Budget] = verified_budget,
          clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> dict:
    log_dir.mkdir(parents=True, exist_ok=False)
    stop_file = root / RUNTIME / 'STOP'
    started = clock()
    rounds = no_progress = checks = 0
    failure: tuple[str, int] | None = None  # 连续失败的根因与次数
    blocked: dict[str, int] = {}  # 没有进展的轮次里，每个受阻项连续出现的次数
    backoff = 0.0
    limits: Budget | None = None  # 会话只用检查点核验过的预算
    deadline = math.inf  # 两次核验之间只会提前：工作区的预算只能把它提前，推迟要等核验（R3-04、R5-01）

    def stop(reason: str, detail: str, ok: bool, **extra) -> dict:
        result = {'reason': reason, 'detail': detail, 'ok': ok, 'rounds': rounds, 'stopped_at': now(), **extra}
        (log_dir / 'stop.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return result

    def stop_requested() -> str | None:
        """会话、检查点与退避每秒问一次：人叫停、收到信号、总时长到了（含运行中收紧的预算，R4-02）。"""
        if stop_file_present(stop_file):
            return 'manual'
        if _signal_name:
            return 'signal'
        return 'wall_clock' if remaining() <= GRACE_S else None

    def interrupted() -> str | None:
        """会话之后的快照只问人叫停与信号：总时长的余量正是留给回收与快照的（GRACE_S）。"""
        return 'manual' if stop_file_present(stop_file) else ('signal' if _signal_name else None)

    def halt(why: str) -> dict:
        if why == 'manual':
            return stop('manual', f'人放了 STOP 文件（{RUNTIME}/STOP）', True)
        if why == 'wall_clock':
            return stop('wall_clock', '总时长到了 max_wall_clock_hours', False)
        return stop('signal', f'驱动收到 {_signal_name}；正在运行的会话已整组终止', False)

    def remaining() -> float:
        """到截止时间还剩多久。每次都看一眼工作区的预算，更严就把截止时间提前；看到过的最早截止时间一直有效，
        工作区随后改回去也不推迟（R2-06、R3-04、R5-01）。"""
        nonlocal deadline
        current = unverified_budget(root)
        if current is not None:
            deadline = min(deadline, started + current.wall_clock_s)
        return deadline - clock()

    def exhausted() -> tuple[str, str, bool] | None:
        if opts.rounds is not None and rounds >= opts.rounds:
            return 'rounds', f'已跑满 {opts.rounds} 轮', False
        if remaining() <= GRACE_S:
            return 'wall_clock', '总时长到了 max_wall_clock_hours', False
        if limits is None:
            return None
        if no_progress >= limits.no_progress_rounds:
            return 'no_progress', (f'连续 {no_progress} 轮没有进展（last_verified_commit 与 completed_tasks 都没变，'
                                   '本地分支上也没有改到状态文件以外的新提交）'), False
        if failure and failure[1] >= limits.same_cause_attempts:
            return 'same_failure', f'会话因同一根因（{failure[0]}）连续失败 {failure[1]} 次', False
        if blocked and max(blocked.values()) >= limits.same_cause_attempts:
            item = max(blocked, key=blocked.get)
            return 'same_blocker', f'受阻项（{item}）在没有进展的轮次里连续出现 {blocked[item]} 次', False
        return None

    try:
        if not reap_recorded(session_record(root), str(root)):  # 上一个驱动被强行终止时留下的进程，先回收再开始（R3-02、R4-03）
            return stop('session_leftover', f'上一个驱动留下的进程没能全部终止，或归属无法核实：查看 {RUNTIME}/session.json 与遗留进程，处理后删掉这个文件', False)
        while True:
            if why := stop_requested():
                return halt(why)
            if hit := exhausted():
                return stop(*hit)
            if backoff:  # 分段等待，每秒问一次叫停（含总时长），读到的叫停原因直接生效（R4-01、R4-02）
                end = clock() + backoff
                backoff = 0.0
                while True:
                    if why := stop_requested():
                        return halt(why)
                    left = end - clock()  # 叫停查询之后再算，只睡正数（R5-04）
                    if left <= 0:
                        break
                    sleep(min(POLL_S, left))
                continue
            checks += 1
            ran = checkpoint(root, min(CHECKPOINT_TIMEOUT_S, remaining() - GRACE_S), stop_requested, log_dir / f'checkpoint-{checks:02d}')
            if not ran['reaped']:  # 回收失败先于结论：遗留进程还在时不开会话（R4-04）
                return stop('session_leftover', '检查点的进程没能全部终止，不能开会话：先查看并结束遗留进程', False)
            if ran['stopped']:
                return halt(ran['stopped'])
            code, out, err = ran['exit_code'], ran['stdout'], ran['stderr']
            decision, reason, verdict = interpret(code, out, err)
            if decision == 'stop':
                return stop('checkpoint_stop', reason, True, checkpoint=verdict)
            if decision == 'done':
                return stop('done', reason, True, checkpoint=verdict)
            if decision == 'error':
                return stop('checkpoint_error', reason, False, checkpoint=verdict, checkpoint_output=(out + err)[-4000:])
            try:
                limits = budget(root, verdict.get('authority_digest'))
            except (OSError, ValueError) as exc:
                return stop('budget_error', f'预算不可用：{exc}', False)
            deadline = started + limits.wall_clock_s  # 核验过的预算可以推迟截止时间
            if opts.dry_run:
                return stop('dry_run', '检查点允许继续；--dry-run 不启动会话', True, checkpoint=verdict)
            if hit := exhausted():
                return stop(*hit)
            watch = latch(interrupted)
            before = snapshot(root, monotonic() + SNAPSHOT_TIMEOUT_S, watch)
            if why := watch():  # 会话前的快照期间看到叫停，不再开会话（收口复核 F1）
                return halt(why)
            timeout = min(opts.session_timeout_s, remaining() - GRACE_S)
            if timeout <= 0:
                return stop('wall_clock', '总时长到了 max_wall_clock_hours', False)
            rounds += 1
            prefix = log_dir / f'round-{rounds:02d}'
            t0 = clock()
            result = session(root, timeout, limits.max_turns, prefix, stop_requested)
            after, work, seen_stop = observe(root, before, interrupted, work=not result['stopped'])
            result['stopped'] = result['stopped'] or seen_stop  # 快照期间生效的叫停与会话里的一样处理
            progress = made_progress(before, after, work)
            cause = None if result['stopped'] else failure_cause(result)
            failure = None if cause is None else (cause, failure[1] + 1 if failure and failure[0] == cause else 1)
            no_progress = 0 if progress else no_progress + 1
            blocked = {} if progress else {item: blocked.get(item, 0) + 1 for item in after['blockers']}
            record = {'round': rounds, 'checkpoint': {'decision': decision, 'reason': reason}, **result,
                      'failure_cause': cause, 'progress': progress, 'new_work_files': work, 'duration_s': round(clock() - t0, 3),
                      'session_timeout_s': timeout, 'budget': asdict(limits), 'before': before, 'after': after,
                      'finished_at': now()}
            prefix.with_suffix('.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            if not result['reaped']:
                return stop('session_leftover', '会话的进程组没能全部终止，不能再开下一轮：先查看并结束遗留进程', False)
            if result['stopped']:  # 叫停已经生效，不因 STOP 随后被删而再开一轮（R3-01）
                return halt(result['stopped'])
            if failure:
                backoff = opts.backoff_s * 2 ** (failure[1] - 1)
    except Exception as exc:  # 驱动自身出错：留下记录再抛出，人从 stop.json 看到停在哪一轮
        stop('driver_error', repr(exc), False)
        raise


def stop_file_present(path: Path) -> bool:
    return path.exists()


def now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def acquire_lock(root: Path):
    """每个工作树一把进程锁；已被别的驱动持有时返回 None。进程退出时锁自动释放。"""
    path = root / RUNTIME / 'lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open('a')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def _on_signal(signum, frame):
    global _signal_name
    _signal_name = signal.Signals(signum).name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, help='最多跑几轮会话')
    parser.add_argument('--session-timeout-minutes', type=float, default=120.0, help='单轮会话的时长上限，默认 120 分钟')
    parser.add_argument('--dry-run', action='store_true', help='只做检查点判断，不启动会话')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if args.rounds is not None and args.rounds < 1:
        parser.error('--rounds 至少为 1')
    if not 0 < args.session_timeout_minutes * 60 < math.inf:  # 也挡住 nan 与 inf（R2-05）
        parser.error('--session-timeout-minutes 必须是有限的正数')
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, _on_signal)
    root = args.root.resolve()
    lock = acquire_lock(root)
    if lock is None:
        print(f'这个工作树上已经有驱动在运行（{RUNTIME}/lock）：先停掉它', file=sys.stderr)
        return 1
    run_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{os.getpid()}"
    opts = Options(session_timeout_s=args.session_timeout_minutes * 60, rounds=args.rounds, dry_run=args.dry_run)
    try:
        result = drive(root, opts, root / RUNTIME / run_id)
    finally:
        lock.close()
    print(f"驱动停下：{result['detail']}（共 {result['rounds']} 轮，记录在 {RUNTIME}/{run_id}/）")
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
