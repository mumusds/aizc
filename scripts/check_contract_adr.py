#!/usr/bin/env python3
"""改合同必须同时写 ADR（goal.md「防走偏」，T062）。

    python scripts/check_contract_adr.py --base <提交>    默认 origin/main；比较 base 与 HEAD 的合并基点到 HEAD

合同指 contracts/ 下的全部文件、database/001_initial.sql 与 design/tokens.css。改了其中任何一个，
同一个变更里 docs/26_ADR.md 必须新增一条决定记录（`## ADR-` 开头的标题）；docs/26_ADR.md 只追加，不删改已有的行。
由 scripts/gen_docs.py 生成的区块（<!-- BEGIN:x --> 与 <!-- END:x --> 之间）不算在内，它们跟着合同重新生成。
退出码：0 通过；1 违规；2 用法或 git 错误。
"""
from __future__ import annotations

import argparse
import difflib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = 'docs/26_ADR.md'
CONTRACT_PREFIXES = ('contracts/',)
CONTRACT_FILES = {'database/001_initial.sql', 'design/tokens.css'}
GENERATED = re.compile(r'(<!-- BEGIN:([\w-]+) -->).*?(<!-- END:\2 -->)', re.S)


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


def violations(root: Path, base: str, head: str = 'HEAD') -> list[str]:
    merge_base = git(root, 'merge-base', base, head).strip()
    changed = [p for p in git(root, 'diff', '--name-only', '--no-renames', merge_base, head).splitlines() if p]
    out = []
    before, after = adr_lines(root, merge_base), adr_lines(root, head)
    contracts = sorted(p for p in changed if is_contract(p))
    new_records = sum(ln.startswith('## ADR-') for ln in after) - sum(ln.startswith('## ADR-') for ln in before)
    if contracts and new_records <= 0:
        out.append(f'改了合同却没有在 {ADR} 追加决定记录：{contracts}')
    removed = sum(i2 - i1 for op, i1, i2, _, _ in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes()
                  if op in ('delete', 'replace'))
    if removed:
        out.append(f'{ADR} 只追加：这次删改了 {removed} 行已有内容（生成的区块除外）')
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
