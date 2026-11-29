#!/usr/bin/env python3
"""PreToolUse 钩子：在本项目里，代理不读 SSH 私钥、不发起 SSH 连接（ADR-019）。

开发虚拟机按用户决定保留一把连接用户自己服务器的私钥。这个钩子拦下工具调用里明显指向它的部分：
~/.ssh 目录、SSH 客户端命令（ssh、scp、sftp……，按命令名判断，带不带路径都算）、ssh:// 地址、rsync 的远程操作数、
git 的 SSH 设置，
以及 SSH 配置文件里写到的主机别名与私钥文件名。别名与文件名在运行时从配置文件读取（默认 ~/.ssh/config，
测试用环境变量 ZC_SSH_CONFIG 指定），仓库里不写具体的名字。ssh-keygen 不拦：验证签名（scripts/approvals.py）
与测试里的一次性密钥要用它。

这是防误用与防提示注入的护栏，不是沙箱：拼接字符串、编码之类的刻意绕过拦不住。
对 Bash 检查命令全文；对文件工具只检查路径与匹配模式，不检查要写入的文字；不认识的工具检查它的全部文字参数。
读不懂输入、缺必需字段、字段类型不对时按拒绝处理。退出码 2 表示拒绝，原因写到标准错误，Claude Code 会转告代理。
"""
import json
import os
import re
import sys
from pathlib import Path

CLIENTS = r'ssh|scp|sftp|ssh-add|ssh-agent|ssh-copy-id|sshfs|autossh|mosh'
PATTERNS = [
    (re.compile(r'(?<![\w.-])\.ssh(?![\w-])'), '~/.ssh 目录'),
    # 命令名位于开头、空白、shell 分隔符或引号之后，可以带路径前缀（/usr/bin/ssh、./ssh）
    (re.compile(rf'(?:^|(?<=[\s;|&(`\'"]))(?:[\w./~-]*/)?({CLIENTS})(?=$|[\s;|&)`\'"])', re.M), 'SSH 客户端'),
    (re.compile(r'ssh://'), 'ssh:// 地址'),
    # rsync 的远程 shell 操作数（[用户@]主机:路径，主机可以是方括号里的 IPv6）默认走 SSH；本地复制、
    # 守护进程的 主机::模块 与 rsync:// 不算（R4-05、收口复核 C-03）
    (re.compile(r'(?:^|(?<=[\s;|&(`\'"]))(?:[\w./~-]*/)?rsync\b[^;|&\n]*?\s[\'"]?(?:[\w.-]+@)?'
                r'(?:\[[0-9A-Fa-f:.]+\]|[\w.-]+):(?!:|//)', re.M), 'rsync 远程主机'),
    (re.compile(r'GIT_SSH|core\.sshCommand'), 'git 的 SSH 设置'),
]
# 每种工具必须有的字段（都是字符串），以及会一并检查的可选路径字段
REQUIRED = {
    'Bash': ('command',),
    'Read': ('file_path',),
    'Edit': ('file_path',),
    'MultiEdit': ('file_path',),
    'Write': ('file_path',),
    'NotebookEdit': ('notebook_path',),
    'Grep': ('pattern',),
    'Glob': ('pattern',),
}
OPTIONAL_PATHS = ('path', 'glob')


class Unreadable(ValueError):
    pass


def configured_names(path: Path) -> list[tuple[re.Pattern[str], str]]:
    """SSH 配置里的主机别名（不含通配符）与私钥文件名。文件不存在或读不了时为空。"""
    out: list[tuple[re.Pattern[str], str]] = []
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return out
    for line in lines:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith('#'):
            continue
        key = parts[0].lower()
        if key == 'host':
            for alias in parts[1:]:
                if not any(c in alias for c in '*?!') and len(alias) >= 3:
                    out.append((re.compile(rf'(?<![\w.-]){re.escape(alias)}(?![\w-])'), 'SSH 配置里的主机'))
        elif key == 'identityfile':
            name = os.path.basename(parts[1].strip('"'))
            if name:
                out.append((re.compile(re.escape(name)), 'SSH 配置里的私钥文件'))
    return out


def reasons(text: str) -> list[str]:
    config = Path(os.environ.get('ZC_SSH_CONFIG') or Path.home() / '.ssh' / 'config')
    found = [why for rx, why in PATTERNS + configured_names(config) if rx.search(text)]
    return list(dict.fromkeys(found))


def strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return []


def inspected_text(event: object) -> str:
    if not isinstance(event, dict):
        raise Unreadable('事件不是对象')
    tool, tool_input = event.get('tool_name'), event.get('tool_input')
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        raise Unreadable('事件缺少 tool_name 或 tool_input')
    if tool not in REQUIRED:
        return ' '.join(strings(tool_input))
    keys = REQUIRED[tool] + tuple(k for k in OPTIONAL_PATHS if k in tool_input and tool != 'Bash')
    for key in keys:
        if not isinstance(tool_input.get(key), str):
            raise Unreadable(f'{tool} 的 {key} 缺失或不是字符串')
    return ' '.join(tool_input[k] for k in keys)


def main() -> int:
    try:
        text = inspected_text(json.load(sys.stdin))
    except ValueError as exc:  # json 解析错误与 Unreadable 都是 ValueError
        print(f'protect-ssh：读不懂钩子输入（{exc}），按拒绝处理', file=sys.stderr)
        return 2
    found = reasons(text)
    if found:
        print(f"protect-ssh：本项目禁止代理访问 SSH 私钥与发起 SSH 连接（命中：{'、'.join(found)}；ADR-019）。需要时由人自己操作。",
              file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
