#!/usr/bin/env python3
"""PreToolUse 钩子：在本项目里，代理不读 SSH 私钥、不发起 SSH 连接（ADR-019）。

开发虚拟机按用户决定保留一把连接用户自己服务器的私钥。这个钩子拦下工具调用里明显指向它的部分：
~/.ssh 目录、那把私钥的文件名、那台服务器的主机别名、SSH 客户端命令（ssh、scp、sftp……）、ssh:// 地址
和 git 的 SSH 设置。ssh-keygen 不拦：验证签名（scripts/approvals.py）与测试里的一次性密钥要用它。

这是防误用与防提示注入的护栏，不是沙箱：拼接字符串、编码之类的刻意绕过拦不住。读不懂输入时按拒绝处理。
退出码 2 表示拒绝，原因写到标准错误，Claude Code 会转告代理。
"""
import json
import re
import sys

PATTERNS = [
    (re.compile(r'(?<![\w.-])\.ssh(?![\w-])'), '~/.ssh 目录'),
    (re.compile(r'id_ed25520'), '私钥文件'),
    (re.compile(r'(?<![\w-])vps2(?![\w-])'), 'vps2 主机'),
    (re.compile(r'(?<![\w./=-])(ssh|scp|sftp|ssh-add|ssh-agent|ssh-copy-id|sshfs|autossh|mosh)(?=$|[\s;|&)`])'), 'SSH 客户端'),
    (re.compile(r'ssh://'), 'ssh:// 地址'),
    (re.compile(r'GIT_SSH|core\.sshCommand'), 'git 的 SSH 设置'),
]
PATH_KEYS = ('file_path', 'path', 'pattern', 'notebook_path', 'glob')


def reasons(text: str) -> list[str]:
    return [why for rx, why in PATTERNS if rx.search(text)]


def inspected_text(event: dict) -> str:
    tool_input = event.get('tool_input') or {}
    if event.get('tool_name') == 'Bash':
        return str(tool_input.get('command', ''))
    return ' '.join(str(tool_input[k]) for k in PATH_KEYS if k in tool_input)


def main() -> int:
    try:
        event = json.load(sys.stdin)
        text = inspected_text(event)
    except (ValueError, AttributeError, TypeError):
        print('protect-ssh：读不懂钩子输入，按拒绝处理', file=sys.stderr)
        return 2
    found = reasons(text)
    if found:
        print(f"protect-ssh：本项目禁止代理访问 SSH 私钥与发起 SSH 连接（命中：{'、'.join(found)}；ADR-019）。需要时由人自己操作。",
              file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
