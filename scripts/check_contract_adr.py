#!/usr/bin/env python3
"""改合同必须同时写 ADR（goal.md「防走偏」，T062）。

    python scripts/check_contract_adr.py --base <提交>    默认 origin/main；比较 base 与 HEAD 的合并基点到 HEAD

合同指 contracts/ 下的全部文件、database/001_initial.sql 与 design/tokens.css。改了其中任何一个，
同一个变更里 docs/26_ADR.md 必须在末尾追加至少一条合格的决定记录：标题是 `## ADR-<三位编号>｜<标题>｜<状态>`，
编号没有用过，标题下有正文。docs/26_ADR.md 只追加：原有内容必须原样是新内容的开头，删改、插入都不行。
由 scripts/gen_docs.py 生成的区块（<!-- BEGIN:x --> 与 <!-- END:x --> 之间）不算在内，它们跟着合同重新生成。
路径按 NUL 分隔读取，中文等需要转义的文件名不会漏检。
退出码：0 通过；1 违规；2 用法或 git 错误。
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = 'docs/26_ADR.md'
CONTRACT_PREFIXES = ('contracts/',)
CONTRACT_FILES = {'database/001_initial.sql', 'design/tokens.css'}
GENERATED = re.compile(r'(<!-- BEGIN:([\w-]+) -->).*?(<!-- END:\2 -->)', re.S)
RECORD = re.compile(r'^## ADR-(\d{3})｜([^｜]+)｜(\S.*)$')
ANY_NUMBER = re.compile(r'^## ADR-(\d+)')


def is_contract(path: str) -> bool:
    return path.startswith(CONTRACT_PREFIXES) or path in CONTRACT_FILES


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}：{proc.stderr.strip()}")
    return proc.stdout


def adr_lines(root: Path, rev: str) -> list[str]:
    proc = subprocess.run(['git', 'show', f'{rev}:{ADR}'], cwd=root, capture_output=True, text=True)
    text = proc.stdout if proc.returncode == 0 else ''
    return GENERATED.sub(lambda m: f'{m.group(1)}{m.group(3)}', text).splitlines()


def new_records(appended: list[str], used: set[str]) -> tuple[list[str], list[str]]:
    """追加部分里的合格记录编号，以及不合格的原因。"""
    good, bad = [], []
    headings = [n for n, ln in enumerate(appended) if ln.startswith('## ')]
    for k, n in enumerate(headings):
        line = appended[n]
        if not line.startswith('## ADR-'):
            continue
        body = appended[n + 1:headings[k + 1] if k + 1 < len(headings) else len(appended)]
        match = RECORD.match(line)
        if not match:
            bad.append(f'标题格式不对：{line}')
        elif match.group(1) in used:
            bad.append(f'编号已经用过：{line}')
        elif not any(b.strip() for b in body):
            bad.append(f'没有正文：{line}')
        else:
            used.add(match.group(1))
            good.append(match.group(1))
    return good, bad


def violations(root: Path, base: str, head: str = 'HEAD') -> list[str]:
    merge_base = git(root, 'merge-base', base, head).strip()
    changed = [p for p in git(root, 'diff', '--name-only', '-z', '--no-renames', merge_base, head).split('\0') if p]
    out = []
    before, after = adr_lines(root, merge_base), adr_lines(root, head)
    if after[:len(before)] != before:
        out.append(f'{ADR} 只追加：已有内容被删改或在中间插入了文字（生成的区块除外）')
        appended: list[str] = []
    else:
        appended = after[len(before):]
    used = {m.group(1).zfill(3) for ln in before if (m := ANY_NUMBER.match(ln))}
    good, bad = new_records(appended, used)
    out += [f'{ADR} 新增的记录不合格：{b}' for b in bad]
    contracts = sorted(p for p in changed if is_contract(p))
    if contracts and not good:
        out.append(f'改了合同却没有在 {ADR} 追加决定记录：{contracts}')
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', default='origin/main')
    parser.add_argument('--head', default='HEAD')
    args = parser.parse_args(argv)
    try:
        found = violations(ROOT, args.base, args.head)
    except RuntimeError as exc:
        print(f'无法比较：{exc}', file=sys.stderr)
        return 2
    for v in found:
        print(f'违规：{v}')
    if not found:
        print(f'通过：{args.base}…{args.head} 的合同改动都有 ADR')
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
