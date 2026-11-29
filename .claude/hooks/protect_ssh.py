#!/usr/bin/env python3
"""PreToolUse 钩子：在本项目里，代理不读 SSH 私钥、不发起 SSH 连接（ADR-019）。

开发虚拟机按用户决定保留一把连接用户自己服务器的私钥。这个钩子拦下工具调用里明显指向它的部分：
~/.ssh 目录、SSH 客户端命令（ssh、scp、sftp……）、ssh:// 地址、git 的 SSH 设置，以及 SSH 配置文件里
写到的主机别名与私钥文件名。别名与文件名在运行时从配置文件读取（默认 ~/.ssh/config，测试用环境变量
ZC_SSH_CONFIG 指定），仓库里不写具体的名字。ssh-keygen 不拦：验证签名（scripts/approvals.py）与测试里的
一次性密钥要用它。

这是防误用与防提示注入的护栏，不是沙箱：拼接字符串、编码之类的刻意绕过拦不住。读不懂输入时按拒绝处理。
对 Bash 检查命令全文；对文件工具只检查路径与匹配模式，不检查要写入的文字。
退出码 2 表示拒绝，原因写到标准错误，Claude Code 会转告代理。
"""
import json
import os
import re
import sys
from pathlib import Path

PATTERNS = [
    (re.compile(r'(?<![\w.-])\.ssh(?![\w-])'), '~/.ssh 目录'),
    (re.compile(r'(?<![\w./=-])(ssh|scp|sftp|ssh-add|ssh-agent|ssh-copy-id|sshfs|autossh|mosh)(?=$|[\s;|&)`])'), 'SSH 客户端'),
    (re.compile(r'ssh://'), 'ssh:// 地址'),
    (re.compile(r'GIT_SSH|core\.sshCommand'), 'git 的 SSH 设置'),
]
PATH_KEYS = ('file_path', 'path', 'pattern', 'notebook_path', 'glob')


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
