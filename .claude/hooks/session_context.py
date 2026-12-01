#!/usr/bin/env python3
"""SessionStart 钩子（ADR-027）：会话启动、恢复或上下文压缩之后，把当前任务、下一步、受阻项与检查点的结论注入会话。

无人值守的会话（scripts/drive.py）每轮都从这里拿到“现在该做什么”；上下文压缩之后也不靠记忆接着做。
状态文件或检查点读不到时，只在注入的文字里说明，不阻塞会话。只用标准库，用系统的 python3 -I 运行。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CHECKPOINT_TIMEOUT_S = 10  # 会话启动不等完整的检查点；超时只注明没有结论，驱动开会话前另做完整核验（R3-05）


def state_lines(root: Path) -> list[str]:
    """当前任务、下一步与受阻项；字段损坏时说明哪一项坏了，其余照常给出。"""
    try:
        state = json.loads((root / '.ai/state.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return [f'读不到 .ai/state.json：{exc}']
    if not isinstance(state, dict):
        return [f'.ai/state.json 不是 JSON 对象（是 {type(state).__name__}），按损坏处理']
    lines = [f"当前任务：{state.get('current_task')}（{state.get('status')}）", f"下一步：{state.get('next_action')}"]
    blockers = state.get('blockers') or []
    if not isinstance(blockers, list):
        return lines + [f'.ai/state.json 的 blockers 应为列表，实际是 {type(blockers).__name__}：已跳过']
    for blocker in blockers:
        if isinstance(blocker, dict):
            lines.append(f"受阻：{blocker.get('task')}：{blocker.get('reason')}；需要：{blocker.get('needs')}")
        else:
            lines.append(f'受阻（格式不对）：{blocker!r}')
    return lines


def checkpoint_line(root: Path) -> str:
    try:
        proc = subprocess.run([sys.executable, '-I', '-B', str(root / 'scripts/checkpoint.py'), '--summary', '--root', str(root)],
                              cwd=root, capture_output=True, text=True, timeout=CHECKPOINT_TIMEOUT_S)
        out = json.loads(proc.stdout)
        return (f"检查点：{out.get('decision')}；当前里程碑 {out.get('current_milestone')}；可做任务 {out.get('allowed_tasks')}；"
                f"{out.get('reason')}")
    except (OSError, ValueError, subprocess.TimeoutExpired, AttributeError) as exc:
        return f'检查点没有给出结论：{exc!r}'


def context(root: Path) -> str:
    lines = ['【知藏 · 会话上下文（.claude/hooks/session_context.py）】']
    for part in (lambda: state_lines(root), lambda: [checkpoint_line(root)]):
        try:
            lines += part()
        except Exception as exc:  # 不让一处意外丢掉其余的上下文；原因写进注入的文字
            lines.append(f'这一段没能生成：{exc!r}')
    lines.append('按 AGENTS.md 与 goal.md 继续：先读当前任务在 tasks/BACKLOG.json 里的 reads、vectors、design；检查点要求停下时停下。')
    return '\n'.join(lines)


def main() -> int:
    root = Path(os.environ.get('CLAUDE_PROJECT_DIR') or Path(__file__).resolve().parents[2])
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': context(root)}}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
