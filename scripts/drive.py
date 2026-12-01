#!/usr/bin/env python3
"""外部驱动（审核报告 A4，ADR-027）：在开发虚拟机里一轮一轮启动无人值守的 Claude Code 会话，按 goal.md 的恢复提示词续做。

    python3 scripts/drive.py              按 .ai/budget.json 的上限一直跑，直到下面任一停止条件
    python3 scripts/drive.py --rounds 1   只跑一轮（试运行）
    python3 scripts/drive.py --dry-run    只做检查点判断，不启动会话

建议在 tmux 或 systemd 里运行（docs/40_AUTONOMOUS_DEV_VM.md 第 7 节）。每一轮：

1. 运行 scripts/checkpoint.py：退出码 0 继续；2 停下（未批准的硬检查点或授权违规，等人）；3 全部里程碑已出关；
   其他（1 是文件或用法错误）也停下。
2. 启动一次会话：claude -p <恢复提示词> --permission-mode bypassPermissions --output-format json，有单轮时长上限。
   权限模式沿用人在这台虚拟机上给代理的方式（人 2026-11-30 决定）；护栏是项目的 deny 规则、钩子、检查点与 CI。
3. 记录到 reports/runtime/drive/<运行编号>/round-NN.json（不入库）：检查点结论、会话退出码与时长、前后的 HEAD 与
   .ai/state.json 摘要、会话输出的 SHA-256。
4. 停止条件：检查点不是“继续”；连续 max_consecutive_no_progress_rounds 轮没有进展（HEAD 与 .ai/state.json 都没变）；
   会话连续失败（非零退出或超时）3 次，失败之间按指数退避等待；总时长超过 max_wall_clock_hours；到了 --rounds。
   停下的原因写进 stop.json 并打印。

驱动本身不改仓库里的文件，只写 reports/runtime/drive/。每轮会话的轮数预算（max_iterations_per_session）没有命令行
参数可以强制，由单轮时长上限兜底。
退出码：检查点要求停下或全部完成为 0；因没有进展、连续失败、超时或轮数用完而停为 1；用法错误为 2。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESUME_PROMPT = ('读取 AGENTS.md、goal.md、.ai/state.json、.ai/checkpoints.json 和最近一次真实验证报告。从第一个依赖已满足、尚未通过的任务'
                 '继续；保留已有改动，不降低验收标准，不重做已通过的模块；遇到硬检查点停下。')
CONTINUE, STOP, DONE = 0, 2, 3
MAX_FAILURES = 3


@dataclass
class Limits:
    wall_clock_s: float
    no_progress_rounds: int
    session_timeout_s: float
    rounds: int | None = None
    backoff_s: float = 60.0


def limits_from_budget(root: Path, rounds: int | None, session_timeout_s: float) -> Limits:
    budget = json.loads((root / '.ai/budget.json').read_text(encoding='utf-8'))
    return Limits(wall_clock_s=float(budget['max_wall_clock_hours']) * 3600,
                  no_progress_rounds=int(budget['max_consecutive_no_progress_rounds']),
                  session_timeout_s=session_timeout_s, rounds=rounds)


def snapshot(root: Path) -> dict:
    """判断有没有进展用的快照：HEAD 与 .ai/state.json 的摘要。"""
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True)
    state = root / '.ai/state.json'
    return {'head': head.stdout.strip() if head.returncode == 0 else None,
            'state_sha256': hashlib.sha256(state.read_bytes()).hexdigest() if state.is_file() else None}


def run_checkpoint(root: Path) -> int:
    return subprocess.run([sys.executable, str(root / 'scripts/checkpoint.py'), '--root', str(root)],
                          cwd=root, capture_output=True, text=True).returncode


def run_session(root: Path, timeout_s: float) -> tuple[int, str]:
    cmd = ['claude', '-p', RESUME_PROMPT, '--permission-mode', 'bypassPermissions', '--output-format', 'json']
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout_s)
        return proc.returncode, proc.stdout + proc.stderr
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b'') + (exc.stderr or b'')
        return 124, out.decode('utf-8', 'replace') if isinstance(out, bytes) else str(out)
    except FileNotFoundError:
        return 127, '找不到 claude 命令'


def drive(root: Path, limits: Limits, log_dir: Path,
          checkpoint: Callable[[Path], int] = run_checkpoint,
          session: Callable[[Path, float], tuple[int, str]] = run_session,
          clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
          dry_run: bool = False) -> dict:
    log_dir.mkdir(parents=True, exist_ok=False)
    started, rounds, no_progress, failures = clock(), 0, 0, 0

    def stop(reason: str, detail: str, ok: bool) -> dict:
        result = {'reason': reason, 'detail': detail, 'ok': ok, 'rounds': rounds, 'stopped_at': now()}
        (log_dir / 'stop.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return result

    while True:
        decision = checkpoint(root)
        if decision == STOP:
            return stop('checkpoint_stop', '检查点要求停下：未批准的硬检查点或授权违规，等人处理', True)
        if decision == DONE:
            return stop('done', '全部里程碑已出关', True)
        if decision != CONTINUE:
            return stop('checkpoint_error', f'检查点退出码 {decision}：文件或用法错误', False)
        if dry_run:
            return stop('dry_run', '检查点允许继续；--dry-run 不启动会话', True)
        if limits.rounds is not None and rounds >= limits.rounds:
            return stop('rounds', f'已跑满 {limits.rounds} 轮', False)
        if clock() - started >= limits.wall_clock_s:
            return stop('wall_clock', '总时长到了 max_wall_clock_hours', False)
        rounds += 1
        before = snapshot(root)
        t0 = clock()
        code, output = session(root, limits.session_timeout_s)
        after = snapshot(root)
        record = {'round': rounds, 'checkpoint': decision, 'exit_code': code, 'duration_s': round(clock() - t0, 3),
                  'before': before, 'after': after, 'output_sha256': hashlib.sha256(output.encode('utf-8', 'replace')).hexdigest(),
                  'finished_at': now()}
        (log_dir / f'round-{rounds:02d}.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (log_dir / f'round-{rounds:02d}.log').write_text(output, encoding='utf-8')
        if code != 0:
            failures += 1
            if failures >= MAX_FAILURES:
                return stop('failures', f'会话连续失败 {failures} 次（最后的退出码 {code}）', False)
            sleep(limits.backoff_s * 2 ** (failures - 1))
            continue
        failures = 0
        no_progress = 0 if after != before else no_progress + 1
        if no_progress >= limits.no_progress_rounds:
            return stop('no_progress', f'连续 {no_progress} 轮没有进展（HEAD 与 .ai/state.json 都没变）', False)


def now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, help='最多跑几轮会话')
    parser.add_argument('--session-timeout-minutes', type=float, default=120.0, help='单轮会话的时长上限，默认 120 分钟')
    parser.add_argument('--dry-run', action='store_true', help='只做检查点判断，不启动会话')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    if args.rounds is not None and args.rounds < 1:
        parser.error('--rounds 至少为 1')
    root = args.root.resolve()
    limits = limits_from_budget(root, args.rounds, args.session_timeout_minutes * 60)
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    result = drive(root, limits, root / 'reports/runtime/drive' / run_id, dry_run=args.dry_run)
    print(f"驱动停下：{result['detail']}（共 {result['rounds']} 轮，记录在 reports/runtime/drive/{run_id}/）")
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
