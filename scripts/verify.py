#!/usr/bin/env python3
"""开发包的验证入口。

    python scripts/verify.py --profile manifest    逐个文件核对哈希
    python scripts/verify.py --profile docs        合同、文档、任务、决定之间的一致性
    python scripts/verify.py --profile reference   规则、保险箱、连接器的参考实现过全部向量
    python scripts/verify.py --profile design      界面清单、截图、令牌、对比度、JavaScript 命令核心
    python scripts/verify.py --profile prototype   在真的浏览器里操作 design/ 下的三个原型（需要 Playwright 与 Chromium 系浏览器）
    python scripts/verify.py --profile db          在真实 PostgreSQL 上执行建表脚本并检验隔离与约束
    python scripts/verify.py --profile all         以上六档
    python scripts/verify.py --profile release     产品发布门禁；应用实现并通过全部门禁之前一定是 BLOCKED

结果状态：PASS 全部通过；FAIL 有失败；PARTIAL 有用例被跳过（缺依赖），不算通过；NOT_RUN 一个用例都没跑成。
结果写到 reports/runtime/<run_id>/（与 goal.md 的原始日志目录一致，不进版本库）；入库的证据摘要在 reports/evidence/（ADR-017）。
这些档位验证的是规格与原型本身，不代表产品完成。release 档不会因为前六档通过而放行。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
PROFILES = {
    'docs': ['validation/test_contracts.py', 'validation/test_drift.py', 'validation/test_approvals.py', 'validation/test_guardrails.py'],
    'reference': ['validation/test_reference.py', 'validation/test_reference_v2.py', 'validation/test_http_probe.py',
                  'validation/test_vault.py', 'validation/test_connector.py'],
    'design': ['validation/test_design.py'],
    'prototype': ['validation/test_prototype.py'],
    'db': ['validation/test_database_live.py'],
}
EXIT = {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2, 'PARTIAL': 3, 'NOT_RUN': 3}
SKIP_DIRS = {'.git', '__pycache__', 'node_modules', '.pytest_cache', '.claude',  # .claude 是本机编程代理的配置，不属于开发包
             'dist', '.mypy_cache', '.ruff_cache'}  # 构建产物与工具缓存，不进版本库（ADR-014）
# 产品工程、构建配置与随每轮前进的代理状态不属于开发包，不进清单（ADR-017）：否则每个任务都改清单，并行的工作分支必然冲突。
PRODUCT_DIRS = {'backend', 'frontend', 'extension', 'tests', '.github'}
PRODUCT_FILES = {'package.json', 'package-lock.json', 'pyproject.toml', 'uv.lock', 'eslint.config.mjs', '.prettierrc.json', '.npmrc', '.nvmrc',
                 '.python-version', '.ai/state.json'}
# 人掌握的设置由 scripts/approvals.py 按签名核验（ADR-018），不进清单：否则人签名批准还要重新生成清单。
AUTHORITY_FILES = {'.ai/approvals.json', '.ai/approvers', '.ai/budget.json', '.ai/checkpoints.json'}


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def manifest_files() -> list[Path]:
    """清单覆盖开发包的全部文件，不含清单自身、运行时产生的报告与证据摘要、缓存、产品工程与代理状态。"""
    out = []
    for p in sorted(R.rglob('*')):
        rel = p.relative_to(R)
        if not p.is_file() or rel.as_posix() == 'MANIFEST.json':
            continue
        if SKIP_DIRS & set(rel.parts) or rel.parts[0].startswith('.venv'):
            continue
        if rel.parts[0] in PRODUCT_DIRS or rel.as_posix() in PRODUCT_FILES | AUTHORITY_FILES:
            continue
        if rel.parts[0] == 'reports' and not rel.as_posix().startswith(('reports/v1-2026-09-14/', 'reports/v2-2026-11-23/', 'reports/v2.1-2026-11-24/')):
            continue
        out.append(p)
    return out


def build_manifest() -> dict:
    files = [{'path': p.relative_to(R).as_posix(), 'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in manifest_files()]
    return {'format_version': '2.0', 'spec_version': '2.1', 'created_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'root': 'techvault-devkit', 'self_hash_excluded': True, 'file_count': len(files), 'total_bytes': sum(f['bytes'] for f in files), 'files': files}


def check_manifest() -> dict:
    """清单除 created_at 以外的每一项都要与按当前文件算出的一致：每个文件的路径、字节数、SHA-256，文件数、总字节数与
    清单头的其余各项（按 JSON 比，true 不等于 1，多出的键也不行）。只读清单列出的文件；没列出的只报路径，不读内容。"""
    want = json.loads((R / 'MANIFEST.json').read_text(encoding='utf-8'))
    same = lambda x, y: json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)
    entries = want.get('files') if isinstance(want, dict) and isinstance(want.get('files'), list) else []
    listed = {f['path']: f for f in entries if isinstance(f, dict) and isinstance(f.get('path'), str)}
    actual = {p.relative_to(R).as_posix(): p for p in manifest_files()}
    missing = sorted(set(listed) - set(actual))
    extra = sorted(set(actual) - set(listed))
    changed = sorted(k for k in set(listed) & set(actual) if not same(listed[k], {
        'path': k, 'bytes': actual[k].stat().st_size, 'sha256': hashlib.sha256(actual[k].read_bytes()).hexdigest()}))
    head = {'format_version': '2.0', 'spec_version': '2.1', 'root': 'techvault-devkit', 'self_hash_excluded': True,
            'file_count': len(actual), 'total_bytes': sum(p.stat().st_size for p in actual.values())}
    given = {k: v for k, v in want.items() if k not in ('created_at', 'files')} if isinstance(want, dict) else {}
    header = sorted(k for k in set(head) | set(given) if k not in head or k not in given or not same(head[k], given[k]))
    ok = not (missing or extra or changed or header) and len(entries) == len(listed)
    return {'status': 'PASS' if ok else 'FAIL', 'files_listed': len(listed), 'files_found': len(actual), 'missing': missing, 'unlisted': extra, 'changed': changed, 'header': header}


def classify(returncode: int, counts: dict) -> str:
    """一档的结果。pytest 非零退出（中断、内部错误）一律不算通过，哪怕已写出的用例都通过（PR #7 审核 R4-02）。"""
    passed = counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped']
    if returncode == 5:  # pytest：没有收集到用例
        return 'NOT_RUN'
    if returncode != 0 or counts['failures'] or counts['errors']:  # 包括没写出 junit 的内部错误与参数错误（收口复核 C-04）
        return 'FAIL'
    if not counts['tests'] or passed == 0:
        return 'NOT_RUN'
    if counts['skipped']:
        return 'PARTIAL'
    return 'PASS'


def run_pytest(profile: str, out: Path) -> dict:
    junit = out / f'junit-{profile}.xml'
    command = [sys.executable, '-m', 'pytest', *PROFILES[profile], '-q', '-p', 'no:cacheprovider', '-W', 'ignore', f'--junitxml={junit}']
    proc = subprocess.run(command, cwd=R, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=2400)
    (out / f'pytest-{profile}.log').write_text(proc.stdout, encoding='utf-8')
    counts = {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}
    if junit.exists():
        suite = ET.parse(junit).getroot()
        suite = suite if suite.tag == 'testsuite' else suite.find('testsuite')
        counts = {k: int(suite.get(k, 0)) for k in counts}
    passed = counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped']
    status = classify(proc.returncode, counts)
    tail = '\n'.join(proc.stdout.strip().splitlines()[-6:])
    return {'status': status, 'passed': passed, **counts, 'returncode': proc.returncode, 'command': command,
            'log': f'pytest-{profile}.log', 'tail': tail}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--profile', choices=['manifest', *PROFILES, 'all', 'release'])
    parser.add_argument('--run-id', default=None)
    parser.add_argument('--write-manifest', action='store_true', help='重新生成 MANIFEST.json（打包者使用）')
    args = parser.parse_args()
    if args.write_manifest:
        write(R / 'MANIFEST.json', build_manifest())
        print('MANIFEST.json 已重新生成')
        return 0
    if not args.profile:
        parser.error('需要 --profile')
    run_id = args.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + args.profile
    if not all(c.isalnum() or c in '-_.' for c in run_id) or run_id.startswith('.') or '..' in run_id:
        parser.error('run-id 只能包含字母、数字、连字符、下划线与点，不能以点开头')
    out = R / 'reports' / 'runtime' / run_id
    out.mkdir(parents=True, exist_ok=True)
    report = {'run_id': run_id, 'profile': args.profile, 'started_at': datetime.now(timezone.utc).isoformat(), 'python': platform.python_version(),
              'platform': platform.platform(), 'scope': '开发包自身的验证，不是产品验收'}
    start = time.monotonic()

    if args.profile == 'release':
        config = json.loads((R / 'quality/gates.json').read_text(encoding='utf-8'))
        missing = [{'gate': g['id'], 'missing_path': p} for g in config['gates'] for p in g['required_paths'] if not (R / p).exists()]
        if os.getenv('TECHVAULT_RUN_LIVE_TESTS') != '1':
            missing.append({'gate': 'G5', 'reason': '没有运行真实模型测试的授权'})
        # 即使路径都在，这个脚本也不给产品签发通过：M7 要实现真正的发布编排器（同一提交三轮、独立审计、证据真实性）。
        missing.append({'reason': '发布编排器与独立审计尚未实现；开发包的验证工具不能为产品签发通过'})
        report.update(status='BLOCKED', release_eligible=False, blocking_items=missing)
        print('BLOCKED：产品尚未实现或缺少授权。没有任何“生产就绪”的结论。')
    else:
        results = {}
        for profile in (['manifest', *PROFILES] if args.profile == 'all' else [args.profile]):
            results[profile] = check_manifest() if profile == 'manifest' else run_pytest(profile, out)
            r = results[profile]
            detail = f"{r['passed']} 通过，{r['failures'] + r['errors']} 失败，{r['skipped']} 跳过" if 'passed' in r else f"{r['files_found']} 个文件"
            print(f"{profile:<10} {r['status']:<8} {detail}")
            if r['status'] != 'PASS' and r.get('tail'):
                print(r['tail'])
            if r['status'] != 'PASS' and profile == 'manifest':
                print(json.dumps({k: r[k] for k in ('missing', 'unlisted', 'changed')}, ensure_ascii=False, indent=2))
        order = ['FAIL', 'NOT_RUN', 'PARTIAL', 'PASS']
        report.update(status=min((r['status'] for r in results.values()), key=order.index), results=results)
        if report['status'] == 'NOT_RUN':
            print('NOT_RUN：没有用例实际运行。db 档需要 PostgreSQL（见 database/README.md）；prototype 档需要 Playwright 与浏览器（见 validation/README.md）。')
        if report['status'] == 'PARTIAL':
            print('PARTIAL：有用例因缺少依赖被跳过，不算通过。见日志。')
    report['exit_code'] = EXIT[report['status']]
    report['duration_seconds'] = round(time.monotonic() - start, 3)
    write(out / 'result.json', report)
    return report['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
