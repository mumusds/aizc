#!/usr/bin/env python3
"""外部驱动（审核报告 A4，ADR-027）：在开发虚拟机里一轮一轮启动无人值守的 Claude Code 会话，按 goal.md 的恢复提示词续做。

    python3 scripts/drive.py              按 .ai/budget.json 的上限一直跑，直到下面任一停止条件
    python3 scripts/drive.py --rounds 1   只跑一轮（试运行）
    python3 scripts/drive.py --dry-run    只做检查点判断，不启动会话
    touch reports/runtime/drive/STOP      人叫停：驱动在下一次检查时停下；删掉这个文件才能再启动

建议在 tmux 或 systemd 里运行（docs/40_AUTONOMOUS_DEV_VM.md 第 7 节）。同一个工作树同时只能有一个驱动
（reports/runtime/drive/lock 上的进程锁）。每一轮：

1. 有 STOP 文件、轮数或总时长用完、连续没有进展、同一根因的失败次数到上限，就停。
2. 运行 scripts/checkpoint.py，解析它输出的 JSON，结论与退出码一致才算数：continue 继续；stop 停下等人（未批准的
   硬检查点、授权违规、当前里程碑的任务全部受阻或互相等待）；done 全部完成。解析不了、对不上或超时，按检查点出错停下。
   停下时把检查点的结论原样写进 stop.json。
3. 检查点通过时，工作区的授权内容就是 main 上人签名的版本（scripts/approvals.py 的核验），驱动这时才读 .ai/budget.json，
   本轮按它判断：总时长 max_wall_clock_hours、无进展轮数 max_consecutive_no_progress_rounds、同一根因的失败次数
   max_same_root_cause_attempts、单轮会话的轮数 max_iterations_per_session。预算中途收紧，下一轮按新值比较已用的量。
4. 启动一次会话：claude -p <恢复提示词> --permission-mode bypassPermissions --max-turns <max_iterations_per_session>
   --output-format json。会话在自己的进程组里运行；超时、正常结束或驱动收到终止信号时，整组终止并回收，下一轮不会与
   上一轮留下的进程同时改工作树。用完本轮的轮数（error_max_turns）是正常结束；非零退出或超时算失败，根因是退出码加
   结果的 subtype，失败之间按指数退避。
5. 记录写到 reports/runtime/drive/<运行编号>/（不入库）：round-NN.json（检查点结论、会话退出码、前后的 HEAD 与
   .ai/state.json 摘要、所用预算），round-NN.out 与 round-NN.err 是会话的输出，stop.json 是停下的原因。

所有步骤共用一个截止时间：检查点、会话与退避都按剩余时间限时，会话结束后的回收与快照用截止时间之前预留的 GRACE_S 秒。
已知限制：会话里自己另开会话（setsid）的进程不在进程组里，要整体兜底就用 systemd 运行（KillMode=control-group）。
驱动本身不改仓库里的文件，只写 reports/runtime/drive/。
退出码：检查点要求停下、全部完成、人叫停或 --dry-run 为 0；其他原因停下、或已有驱动在运行为 1；用法错误为 2。
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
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
SNAPSHOT_TIMEOUT_S = 20.0
KILL_WAIT_S = 10.0
GRACE_S = 60.0  # 会话结束后的回收（最多 2 × KILL_WAIT_S）与快照（SNAPSHOT_TIMEOUT_S），预留在截止时间之内


class Interrupted(Exception):
    """驱动收到 SIGTERM、SIGHUP 或 SIGINT。"""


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


def read_budget(root: Path) -> Budget:
    budget = json.loads((root / '.ai/budget.json').read_text(encoding='utf-8'))

    def positive(key: str, kinds: tuple[type, ...]):
        value = budget.get(key) if isinstance(budget, dict) else None
        if isinstance(value, bool) or not isinstance(value, kinds) or value <= 0:
            raise ValueError(f'{key} 必须是正数，实际是 {value!r}')
        return value
    return Budget(wall_clock_s=positive('max_wall_clock_hours', (int, float)) * 3600,
                  no_progress_rounds=positive('max_consecutive_no_progress_rounds', (int,)),
                  max_turns=positive('max_iterations_per_session', (int,)),
                  same_cause_attempts=positive('max_same_root_cause_attempts', (int,)))


def snapshot(root: Path) -> dict:
    """判断有没有进展用的快照：HEAD 与 .ai/state.json 的摘要。"""
    try:
        head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True, timeout=SNAPSHOT_TIMEOUT_S)
        head_sha = head.stdout.strip() if head.returncode == 0 else None
    except subprocess.TimeoutExpired:
        head_sha = None
    state = root / '.ai/state.json'
    return {'head': head_sha, 'state_sha256': hashlib.sha256(state.read_bytes()).hexdigest() if state.is_file() else None}


def run_checkpoint(root: Path, timeout_s: float) -> tuple[int | None, str, str]:
    """返回 (退出码, 标准输出, 标准错误)；超时时退出码为 None。"""
    try:
        proc = subprocess.run([sys.executable, '-I', str(root / 'scripts/checkpoint.py'), '--root', str(root)],
                              cwd=root, capture_output=True, text=True, timeout=max(timeout_s, 1.0))
    except subprocess.TimeoutExpired:
        return None, '', f'检查点运行超过 {timeout_s:.0f} 秒'
    return proc.returncode, proc.stdout, proc.stderr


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


def kill_group(proc: subprocess.Popen) -> bool:
    """终止并回收进程组：先 SIGTERM，等 KILL_WAIT_S 秒，再 SIGKILL。返回整组是否已经不在。"""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        deadline = time.monotonic() + KILL_WAIT_S
        while time.monotonic() < deadline:
            proc.poll()  # 回收组长，免得它的僵尸让整组看起来还在
            if not group_alive(proc.pid):
                break
            time.sleep(0.05)
    proc.poll()
    return not group_alive(proc.pid)


def run_command(cmd: list[str], cwd: Path, timeout_s: float, prefix: Path) -> dict:
    """在独立的进程组里运行命令，输出写到 prefix.out 与 prefix.err；不论超时、正常结束还是被打断，都终止并回收整组。"""
    with open(f'{prefix}.out', 'wb') as out, open(f'{prefix}.err', 'wb') as err:
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
        except FileNotFoundError:
            err.write(f'找不到命令 {cmd[0]}\n'.encode())
            return {'exit_code': 127, 'timed_out': False, 'reaped': True}
        timed_out = False
        try:
            proc.wait(timeout=max(timeout_s, 0.0))
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:  # 回收期间先挡住终止信号，回收完再处理，免得整组只杀了一半
            masked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP, signal.SIGINT})
            try:
                reaped = kill_group(proc)
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, masked)
    return {'exit_code': 124 if timed_out else proc.returncode, 'timed_out': timed_out, 'reaped': reaped}


def run_session(root: Path, timeout_s: float, max_turns: int, prefix: Path) -> dict:
    cmd = ['claude', '-p', RESUME_PROMPT, '--permission-mode', 'bypassPermissions', '--max-turns', str(max_turns),
           '--output-format', 'json']
    result = run_command(cmd, root, timeout_s, prefix)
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
          checkpoint: Callable[[Path, float], tuple[int | None, str, str]] = run_checkpoint,
          session: Callable[[Path, float, int, Path], dict] = run_session,
          budget: Callable[[Path], Budget] = read_budget,
          clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> dict:
    log_dir.mkdir(parents=True, exist_ok=False)
    stop_file = root / RUNTIME / 'STOP'
    started = clock()
    rounds = no_progress = 0
    failure: tuple[str, int] | None = None  # 连续失败的根因与次数
    backoff = 0.0
    limits: Budget | None = None  # 只用检查点核验之后读到的预算

    def stop(reason: str, detail: str, ok: bool, **extra) -> dict:
        result = {'reason': reason, 'detail': detail, 'ok': ok, 'rounds': rounds, 'stopped_at': now(), **extra}
        (log_dir / 'stop.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return result

    def remaining() -> float:
        return math.inf if limits is None else started + limits.wall_clock_s - clock()

    def exhausted() -> tuple[str, str, bool] | None:
        if stop_file.exists():
            return 'manual', f'人放了 STOP 文件（{RUNTIME}/STOP）', True
        if opts.rounds is not None and rounds >= opts.rounds:
            return 'rounds', f'已跑满 {opts.rounds} 轮', False
        if limits is None:
            return None
        if remaining() <= GRACE_S:
            return 'wall_clock', '总时长到了 max_wall_clock_hours', False
        if no_progress >= limits.no_progress_rounds:
            return 'no_progress', f'连续 {no_progress} 轮没有进展（HEAD 与 .ai/state.json 都没变）', False
        if failure and failure[1] >= limits.same_cause_attempts:
            return 'same_failure', f'会话因同一根因（{failure[0]}）连续失败 {failure[1]} 次', False
        return None

    try:
        while True:
            if hit := exhausted():
                return stop(*hit)
            if backoff:
                sleep(max(0.0, min(backoff, remaining() - GRACE_S)))
                backoff = 0.0
                continue  # 退避之后重新检查 STOP 与上限
            code, out, err = checkpoint(root, min(CHECKPOINT_TIMEOUT_S, remaining() - GRACE_S))
            decision, reason, verdict = interpret(code, out, err)
            if decision == 'stop':
                return stop('checkpoint_stop', reason, True, checkpoint=verdict)
            if decision == 'done':
                return stop('done', reason, True, checkpoint=verdict)
            if decision == 'error':
                return stop('checkpoint_error', reason, False, checkpoint=verdict, checkpoint_output=(out + err)[-4000:])
            try:
                limits = budget(root)
            except (OSError, ValueError) as exc:
                return stop('budget_error', f'读不了 .ai/budget.json：{exc}', False)
            if opts.dry_run:
                return stop('dry_run', '检查点允许继续；--dry-run 不启动会话', True, checkpoint=verdict)
            if hit := exhausted():
                return stop(*hit)
            before = snapshot(root)
            timeout = min(opts.session_timeout_s, remaining() - GRACE_S)
            if timeout <= 0:
                return stop('wall_clock', '总时长到了 max_wall_clock_hours', False)
            rounds += 1
            prefix = log_dir / f'round-{rounds:02d}'
            t0 = clock()
            result = session(root, timeout, limits.max_turns, prefix)
            after = snapshot(root)
            cause = failure_cause(result)
            failure = None if cause is None else (cause, failure[1] + 1 if failure and failure[0] == cause else 1)
            no_progress = 0 if after != before else no_progress + 1
            record = {'round': rounds, 'checkpoint': {'decision': decision, 'reason': reason}, **result,
                      'failure_cause': cause, 'duration_s': round(clock() - t0, 3), 'session_timeout_s': timeout,
                      'budget': asdict(limits), 'before': before, 'after': after, 'progress': after != before,
                      'finished_at': now()}
            prefix.with_suffix('.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            if not result['reaped']:
                return stop('session_leftover', '会话的进程组没能全部终止，不能再开下一轮：先查看并结束遗留进程', False)
            if failure:
                backoff = opts.backoff_s * 2 ** (failure[1] - 1)
    except Interrupted as exc:
        return stop('signal', f'驱动收到 {exc}；正在运行的会话已整组终止', False)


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


def _interrupt(signum, frame):
    raise Interrupted(signal.Signals(signum).name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, help='最多跑几轮会话')
    parser.add_argument('--session-timeout-minutes', type=float, default=120.0, help='单轮会话的时长上限，默认 120 分钟')
    parser.add_argument('--dry-run', action='store_true', help='只做检查点判断，不启动会话')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if args.rounds is not None and args.rounds < 1:
        parser.error('--rounds 至少为 1')
    if args.session_timeout_minutes <= 0:
        parser.error('--session-timeout-minutes 必须大于 0')
    root = args.root.resolve()
    lock = acquire_lock(root)
    if lock is None:
        print(f'这个工作树上已经有驱动在运行（{RUNTIME}/lock）：先停掉它', file=sys.stderr)
        return 1
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, _interrupt)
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
